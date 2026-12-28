"""Makes two fresh workspaces that differ only by a skill, and a private note of which is which.

    python3 -m evaluations.prepare --task RK-01 --settings my-settings.json --out build/evaluations/pair-1

Hand over participants/<run>, and nothing else. What's in private/ says which run had the skill.
"""

from __future__ import annotations

import argparse
import re
import secrets
import shutil
import sys
from pathlib import Path

from evaluations.common import (
    CONDITIONS, KINDS, SCHEMA, EvaluationError, files_in, git, load_task, main_with_errors, manifest, need_commit,
    read_json, sha256, tree_hash, verified_starter, verify_pins, write_json,
)

SETTINGS = {
    "kind": str, "model": str, "model_revision": str, "reasoning": str, "tools": list, "packages": str,
    "permissions": str, "database": str, "time_limit_minutes": int, "token_budget": (int, type(None)),
    "skill_folder": str,
}
# What somebody has to look up after the run, because what was asked for isn't always what ran.
CONFIRMED = ("model", "model_revision", "reasoning")
# Text that only something with the answer or the grading in it would have.
MARKERS = re.compile(
    r"makerroom-integrated|integration\.(?:tests|settings|direct_way)|MemberReservationForm|OpeningsBlock"
    r"|evaluations/|references/(?:evaluation|walkthrough)")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python3 -m evaluations.prepare", description=__doc__.partition("\n")[0])
    parser.add_argument("--task")
    parser.add_argument("--settings", type=Path, help="as in evaluations/settings.example.json, for both runs")
    parser.add_argument("--first", choices=CONDITIONS, help="which condition runs first. Alternate it between pairs")
    parser.add_argument("--out", type=Path, required=True, metavar="PAIR", help="a new folder")
    parser.add_argument("--replace", metavar="RUN", help="a fresh workspace for a run that the evaluator broke")
    options = parser.parse_args()
    if options.replace:
        new = replace_run(options.out, options.replace)
        print(f"{options.replace} stays on record. Hand over {options.out / 'participants' / new}")
        return 0
    if not options.task or not options.settings:
        parser.error("--task and --settings are needed")
    runs = prepare_pair(load_task(options.task), check_settings(read_json(options.settings)), options.out, options.first)
    print("In this order, and each on its own machine or in its own container:")
    for run in runs:
        print(f"  {options.out / 'participants' / run['run_id']}")
    return 0


def check_settings(settings: dict) -> dict:
    if settings.keys() != SETTINGS.keys():
        raise EvaluationError(f"the settings need exactly: {', '.join(SETTINGS)}")
    for name, kind in SETTINGS.items():
        value = settings[name]
        if not isinstance(value, kind) or isinstance(value, bool) or value in ("", 0, []):
            raise EvaluationError(f"settings: {name} isn't filled in")
    if settings["kind"] not in KINDS:
        raise EvaluationError(f"settings: kind is {' or '.join(KINDS)}")
    if not re.fullmatch(r"[\w.-]+(/[\w.-]+)*", settings["skill_folder"]) or ".." in settings["skill_folder"]:
        raise EvaluationError("settings: skill_folder has to be a folder in the workspace")
    return settings


def prepare_pair(task: dict, settings: dict, out: Path, first: str | None = None) -> list[dict]:
    verify_pins(task)
    if "skill" not in task:
        raise EvaluationError(f"{task['id']} isn't about one skill. Use evaluations.sequence")
    if out.exists() and any(out.iterdir()):
        raise EvaluationError(f"{out} isn't empty, and nothing in it is overwritten. Choose a new folder.")
    first = first or secrets.choice(CONDITIONS)
    order = [first, *(name for name in CONDITIONS if name != first)]
    runs = [make_run(task, settings, out, condition) for condition in order]
    write_json(out / "private/assignment.json", {
        "schema": SCHEMA, "task": task["id"], "revision": task["revision"], "settings": settings,
        "starter": task["starter"]["sha256"], "runs": runs,
    })
    return runs


def replace_run(out: Path, run_id: str) -> str:
    assignment = read_json(out / "private/assignment.json")
    task = load_task(assignment["task"])
    verify_pins(task)
    if task["revision"] != assignment["revision"]:
        raise EvaluationError("the task has a new revision, so both runs have to be made again")
    old = next((run for run in assignment["runs"] if run["run_id"] == run_id and not run["replaced_by"]), None)
    if old is None:
        raise EvaluationError(f"{run_id} isn't a current run of this pair")
    if read_json(out / "private" / run_id / "record.json").get("status") != "infrastructure_failure":
        raise EvaluationError("only a run with the status infrastructure_failure is replaced. A failed attempt is a result")
    new = make_run(task, assignment["settings"], out, old["condition"])
    old["replaced_by"] = new["run_id"]
    assignment["runs"].append(new)
    write_json(out / "private/assignment.json", assignment)
    return new["run_id"]


def make_run(task: dict, settings: dict, out: Path, condition: str) -> dict:
    run_id = f"run-{secrets.token_hex(5)}"
    participant = out / "participants" / run_id
    workspace = participant / "workspace"
    expected = verified_starter(task, workspace)
    shutil.copyfile(task["folder"] / "PROMPT.md", participant / "PROMPT.md")
    if condition == "treatment":
        name = f"{settings['skill_folder']}/{task['skill']['name']}/SKILL.md"
        text = sanitized_skill(task)
        (workspace / name).parent.mkdir(parents=True)
        (workspace / name).write_text(text, encoding="utf-8")
        expected = {**expected, name: sha256(text.encode())}
    if problems := leaks(workspace, expected):
        raise EvaluationError("the workspace isn't clean: " + "; ".join(problems))
    write_json(out / "private" / run_id / "record.json", {
        "schema": SCHEMA, "run_id": run_id, "status": None, "started_at": None, "duration_seconds": None,
        "tokens": None, "interventions": None, "commands": None, "notes": "",
        "settings": {**settings, **dict.fromkeys(CONFIRMED)},
    })
    return {"run_id": run_id, "condition": condition, "files": expected, "workspace": tree_hash(expected),
            "replaced_by": None}


def sanitized_skill(task: dict) -> str:
    """The skill at the commit that the task names, without what leads to the finished example."""
    skill = task["skill"]
    need_commit(skill["commit"])
    text = git("show", f"{skill['commit']}:{skill['path']}").decode()
    if sha256(text.encode()) != skill["source_sha256"]:
        raise EvaluationError("the skill isn't what task.toml describes")
    text, removed = re.subn(r"^## Examples\n.*?(?=^## |\Z)", "", text, flags=re.DOTALL | re.MULTILINE)
    if removed != 1:
        raise EvaluationError("the skill has no section Examples to take out, so look at what else has changed")
    # Relative links lead nowhere here. Their words stay.
    text = re.sub(r"\[([^\]]+)\]\((?![a-z]+:|#)[^)]+\)", r"\1", text).rstrip() + "\n"
    if sha256(text.encode()) != skill["sanitized_sha256"]:
        raise EvaluationError(f"the skill without its answers isn't what task.toml describes: {sha256(text.encode())}")
    return text


def leaks(workspace: Path, expected: dict[str, str]) -> list[str]:
    """Why a workspace can't be handed over: anything that isn't exactly the starter and the skill."""
    try:
        actual = manifest(workspace)
    except EvaluationError as error:
        return [str(error)]
    problems = [f"{name} shouldn't be there" for name in actual.keys() - expected.keys()]
    problems += [f"{name} is missing" for name in expected.keys() - actual.keys()]
    problems += [f"{name} has changed" for name in actual.keys() & expected.keys() if actual[name] != expected[name]]
    problems += [f"{path.relative_to(workspace)} is history" for path in workspace.rglob(".git")]
    for name, path in files_in(workspace).items():
        if found := MARKERS.search(path.read_text(encoding="utf-8", errors="replace")):
            problems.append(f"{name} mentions {found[0]}")
    return sorted(problems)


if __name__ == "__main__":
    sys.exit(main_with_errors(main))
