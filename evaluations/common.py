"""What the steps of an evaluation share: tasks, hashes, and files that can't be half written or misread."""

from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS = Path(__file__).resolve().parent / "tasks"
RUNNER = Path(__file__).resolve().parent / "runner.py"
SCHEMA = 1
CONDITIONS = ("control", "treatment")
KINDS = ("rehearsal", "live")
RUN_ID = re.compile(r"run-[0-9a-f]{10}")
IGNORED = {"__pycache__", ".git", ".venv", "venv", "node_modules", ".pytest_cache", ".ruff_cache"}


class EvaluationError(Exception):
    """Something can't be used as it is. The message says what to do."""


def main_with_errors(main) -> int:
    import sys

    try:
        return main() or 0
    except EvaluationError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise EvaluationError(f"{path} can't be read: {error}") from error
    if not isinstance(data, dict):
        raise EvaluationError(f"{path} has to be a JSON object")
    return data


def write_json(path: Path, data: dict) -> None:
    write_text(path, json.dumps(data, indent=2, ensure_ascii=True) + "\n")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.new")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    temporary.replace(path)


def remove(folder: Path, *names: str) -> None:
    """Takes away older results first, so that nobody reads them as those of a command that then failed."""
    for name in names:
        (folder / name).unlink(missing_ok=True)


def write_rehearsal(folder: Path, task: dict, wrong: dict[str, list[str]]) -> None:
    """How the evaluator did with submissions made by hand. The health report shows it, and never as a result of a skill."""
    changed = git("status", "--porcelain", "--untracked-files=no", "--", "evaluations").decode().strip()
    write_json(folder / "rehearsal.json", {
        "schema": SCHEMA, "synthetic": True, "task": task["id"], "revision": task["revision"],
        "date": datetime.datetime.now(datetime.UTC).date().isoformat(),
        "roomkit": git("rev-parse", "HEAD").decode().strip() + (", with changes" if changed else ""),
        "submissions": [{"name": name, "as_expected": not problems} for name, problems in wrong.items()],
    })


def files_in(folder: Path) -> dict[str, Path]:
    """Every regular file by its relative name. A link is an error, because it can lead out of the folder."""
    found = {}
    for parent, folders, names in os.walk(folder):
        folders[:] = sorted(name for name in folders if name != "__pycache__")
        for name in [*folders, *names]:
            path = Path(parent) / name
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise EvaluationError(f"{path.relative_to(folder)} is a link or a special file")
        for name in names:
            path = Path(parent) / name
            found[path.relative_to(folder).as_posix()] = path
    return dict(sorted(found.items()))


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def manifest(folder: Path) -> dict[str, str]:
    return {name: sha256(path.read_bytes()) for name, path in files_in(folder).items()}


def tree_hash(files: dict[str, str]) -> str:
    return sha256("".join(f"{digest}  {name}\n" for name, digest in sorted(files.items())).encode())


def load_task(name: str) -> dict:
    folder = TASKS / name
    if not re.fullmatch(r"[A-Z]+-\d+", name) or not (folder / "task.toml").exists():
        raise EvaluationError(f"there's no task {name}")
    task = tomllib.loads((folder / "task.toml").read_text(encoding="utf-8"))
    task["folder"] = folder
    return task


def checks_hash(folder: Path) -> str:
    return tree_hash({**manifest(folder / "checks"), "runner.py": sha256(RUNNER.read_bytes())})


def verify_pins(task: dict) -> None:
    """The task is versioned as a whole, so nothing in it changes without a new revision."""
    actual = {"checks": checks_hash(task["folder"])}
    if (task["folder"] / "PROMPT.md").exists():
        actual["prompt"] = sha256((task["folder"] / "PROMPT.md").read_bytes())
    if (task["folder"] / "steps").exists():
        actual["steps"] = tree_hash(manifest(task["folder"] / "steps"))
    for name, digest in actual.items():
        if task["pins"].get(name) != digest:
            raise EvaluationError(
                f"{task['id']}: {name} has changed since revision {task['revision']}. Raise the revision in task.toml "
                f"and set pins.{name} to {digest}. Results of the two revisions can't be compared.")


def git(*arguments: str) -> bytes:
    result = subprocess.run(["git", "-C", str(ROOT), *arguments], capture_output=True, check=False, timeout=120)
    if result.returncode:
        raise EvaluationError(f"git {arguments[0]}: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def need_commit(commit: str) -> None:
    try:
        git("cat-file", "-e", f"{commit}^{{commit}}")
    except EvaluationError:
        raise EvaluationError(
            f"commit {commit} isn't in this checkout. This gets it, and changes no branch:\n"
            f"  git fetch --no-tags https://github.com/vvangelovski/django-roomkit {commit}") from None


def export(commit: str, folder: str, target: Path) -> None:
    """One folder of a commit, without its history. The target has to be new or empty."""
    need_commit(commit)
    unpack(git("archive", "--format=tar", f"{commit}:{folder}"), target)


def unpack(archive: bytes, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise EvaluationError(f"{target} isn't empty")
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        members = [member for member in tar.getmembers() if member.name not in ("", ".")]
        for member in members:
            if not (member.isfile() or member.isdir()):
                raise EvaluationError(f"{member.name} in the archive is a link or a special file")
        try:
            tar.extractall(target, members=members, filter="data")
        except tarfile.FilterError as error:
            raise EvaluationError(f"the archive leaves its folder: {error}") from error


def verified_starter(task: dict, target: Path) -> dict[str, str]:
    export(task["starter"]["commit"], task["starter"]["path"], target)
    files = manifest(target)
    if tree_hash(files) != task["starter"]["sha256"]:
        raise EvaluationError(f"the starter of {task['id']} isn't what task.toml describes: {tree_hash(files)}")
    return files
