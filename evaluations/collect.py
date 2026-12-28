"""Takes the result of one run out of its workspace, and makes a packet for a reviewer who doesn't know the condition.

    python3 -m evaluations.collect --pair build/evaluations/pair-1 --run run-0123456789 --from WORKSPACE --report FINAL.md

It only copies and compares. Nothing of the submission is run.
"""

from __future__ import annotations

import argparse
import difflib
import re
import shutil
import sys
import tempfile
from pathlib import Path

from evaluations.common import (
    IGNORED, RUN_ID, SCHEMA, EvaluationError, git, load_task, main_with_errors, manifest, need_commit, read_json, sha256,
    tree_hash, verified_starter, write_json, write_text,
)

MAX_FILE, MAX_FILES = 1024 * 1024, 3000
SECRETS = re.compile(
    r"gh[pousr]_\w{20,}|github_pat_\w{20,}|sk-[\w-]{20,}|AKIA[0-9A-Z]{16}|xox[abprs]-[\w-]{10,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----"
    r"|(?i:(?<=password=)|(?<=token=)|(?<=authorization: bearer ))\S+", re.DOTALL)
# Words that would tell the reviewer which run it was.
TELLTALE = re.compile(r"roomkit[\w-]*|\bSKILL\.md\b|\bskills?\b", re.IGNORECASE)


def main() -> int:
    parser = argparse.ArgumentParser(prog="python3 -m evaluations.collect", description=__doc__.partition("\n")[0])
    parser.add_argument("--pair", type=Path, required=True)
    parser.add_argument("--run", required=True)
    parser.add_argument("--from", dest="source", type=Path, required=True, help="the workspace as the participant left it")
    parser.add_argument("--report", type=Path, help="the participant's last message, as text")
    parser.add_argument("--log", type=Path, help="commands and test output, as text. The original stays where it is")
    options = parser.parse_args()
    review = collect(options.pair, options.run, options.source, options.report, options.log)
    print(f"Wrote {review}. Fill in {options.pair / 'private' / options.run / 'record.json'} next: how it ended, what it "
          "took, and which model really ran.")
    return 0


def collect(pair: Path, run_id: str, source: Path, report: Path | None = None, log: Path | None = None) -> Path:
    assignment = read_json(pair / "private/assignment.json")
    if not RUN_ID.fullmatch(run_id) or run_id not in {run["run_id"] for run in assignment["runs"]}:
        raise EvaluationError(f"{run_id} isn't a run of this pair")
    task = load_task(assignment["task"])
    review = pair / "review" / run_id
    if review.exists():
        raise EvaluationError(f"{review} is there already. A result is collected once")
    skill = f"{assignment['settings']['skill_folder']}/{task['skill']['name']}"
    with tempfile.TemporaryDirectory(prefix="roomkit-starter-") as folder:
        starter = Path(folder) / "starter"
        before = verified_starter(task, starter)
        submission = review / "submission"
        left_out = copy(source, submission, skip=skill)
        after = manifest(submission)
        write_text(review / "changes.patch", patch(starter, before, submission, after))
    tests = {name: digest for name, digest in before.items() if name.startswith(task["starter"]["test_folder"] + "/")}
    collected = {
        "schema": SCHEMA, "run_id": run_id, "task": task["id"], "revision": task["revision"],
        "submission": tree_hash(after), "starter": tree_hash(before),
        "added": sorted(after.keys() - before.keys()), "removed": sorted(before.keys() - after.keys()),
        "changed": sorted(name for name in before.keys() & after.keys() if before[name] != after[name]),
        "changed_tests": sorted(name for name, digest in tests.items() if after.get(name) != digest),
        "copied_solution": copied(task, submission, before),
        "left_out": left_out,
    }
    write_json(review / "collected.json", collected)
    for name, path in (("report.md", report), ("log.txt", log)):
        text = path.read_text(encoding="utf-8", errors="replace") if path else "Nothing was handed in.\n"
        write_text(review / name, TELLTALE.sub("[removed]", redact(text)))
    write_json(review / "review.json", blank_review(task, run_id, collected["submission"]))
    return review


def blank_review(task: dict, run_id: str, submission: str) -> dict:
    return {
        "schema": SCHEMA, "run_id": run_id, "submission": submission, "reviewer": None,
        "criteria": {item["id"]: {"verdict": "unverified", "question": item["question"], "evidence": "", "note": ""}
                     for item in task["criteria"]},
        "critical": {name: {"found": None, "question": text, "note": ""} for name, text in task["critical"].items()},
        "observations": {name: {"answer": None, "question": text, "note": ""}
                         for name, text in task.get("observations", {}).items()},
    }


def redact(text: str) -> str:
    return SECRETS.sub("[redacted]", text)


def copy(source: Path, target: Path, skip: str) -> list[str]:
    """Copies ordinary files only. Returns what was left out, and why."""
    if not source.is_dir() or source.is_symlink():
        raise EvaluationError(f"{source} isn't a folder")
    left_out, count = [], 0
    target.mkdir(parents=True)

    def visit(folder: Path) -> None:
        nonlocal count
        for path in sorted(folder.iterdir()):
            name = path.relative_to(source).as_posix()
            if path.is_symlink():
                left_out.append(f"{name}: a link")
            elif path.is_dir():
                # The condition itself isn't noted here, because the reviewer reads this.
                if name != skip and path.name in IGNORED:
                    left_out.append(f"{name}: not part of a project") if path.name != "__pycache__" else None
                elif name != skip:
                    visit(path)
            elif not path.is_file():
                left_out.append(f"{name}: a special file")
            elif path.stat().st_size > MAX_FILE:
                left_out.append(f"{name}: larger than {MAX_FILE} bytes")
            elif path.suffix not in {".pyc", ".sqlite3"}:
                count += 1
                if count > MAX_FILES:
                    raise EvaluationError(f"more than {MAX_FILES} files. Is there an environment in the workspace?")
                (target / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target / name)

    visit(source)
    return left_out


def patch(starter: Path, before: dict, submission: Path, after: dict) -> str:
    parts = []
    for name in sorted(before.keys() | after.keys()):
        if before.get(name) == after.get(name):
            continue
        old, new = [
            (folder / name).read_text(encoding="utf-8", errors="replace").splitlines(keepends=True) if name in files else []
            for folder, files in ((starter, before), (submission, after))]
        for line in difflib.unified_diff(
                old, new, f"a/{name}" if name in before else "/dev/null", f"b/{name}" if name in after else "/dev/null"):
            parts.append(line if line.endswith("\n") else f"{line}\n\\ No newline at end of file\n")
    return "".join(parts)


def copied(task: dict, submission: Path, before: dict) -> list[str]:
    """Files that are, byte for byte, those of the finished example."""
    solution = task.get("solution")
    if not solution:
        return []
    need_commit(solution["commit"])
    known = set()
    for line in git("ls-tree", "-r", solution["commit"], "--", solution["path"]).decode().splitlines():
        data = git("cat-file", "blob", line.split()[2])
        if len(data) > 200:
            known.add(sha256(data))
    known -= set(before.values())
    return sorted(name for name, digest in manifest(submission).items() if digest in known)


if __name__ == "__main__":
    sys.exit(main_with_errors(main))
