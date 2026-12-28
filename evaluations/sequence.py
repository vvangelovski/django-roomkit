"""Several requests for one project, one after the other, and what each of them broke.

    python3 -m evaluations.sequence start --task RK-02 --settings my-settings.json --out build/sequence-1
    python3 -m evaluations.sequence record build/sequence-1 --step 1 --from WORKSPACE
    python3 -m evaluations.sequence check build/sequence-1 --env ENV
    python3 -m evaluations.sequence report build/sequence-1

It keeps the project as it was after each request, and runs the checks of all requests until then on each. So a rule that
a later request broke has another place in the report than one that was never right.
"""

from __future__ import annotations

import argparse
import json
import secrets
import shutil
import sys
import tempfile
from pathlib import Path

from evaluations import sandbox
from evaluations.check import read_results
from evaluations.collect import copy, patch
from evaluations.common import (
    SCHEMA, EvaluationError, load_task, main_with_errors, manifest, read_json, remove, sha256, tree_hash, verified_starter,
    verify_pins, write_json, write_text,
)
from evaluations.compare import safe, shown
from evaluations.prepare import CONFIRMED, check_settings, leaks

STATUSES = ("completed", "incomplete", "timed_out", "blocked", "infrastructure_failure")
MEASURES = ("duration_seconds", "tokens", "interventions", "repeated_rules")
BAD = {"failed", "absent"}
START = "start"


def main() -> int:
    parser = argparse.ArgumentParser(prog="python3 -m evaluations.sequence", description=__doc__.partition("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("start", help="the workspace and the first request")
    one.add_argument("--task", required=True)
    one.add_argument("--settings", type=Path, required=True)
    one.add_argument("--out", type=Path, required=True, help="a new folder")
    one = commands.add_parser("record", help="keep the workspace as it is after a request")
    one.add_argument("folder", type=Path)
    one.add_argument("--step", type=int, required=True)
    one.add_argument("--from", dest="source", type=Path, required=True)
    one.add_argument("--assisted", metavar="WHY", help="somebody else repaired the project after this request was recorded")
    one = commands.add_parser("check", help="run the checks on every recorded state")
    one.add_argument("folder", type=Path)
    one.add_argument("--env", type=Path, required=True, help="an environment with the starter's packages")
    one.add_argument("--timeout", type=float, default=300, help="seconds for each module of checks")
    one = commands.add_parser("report", help="what broke, and when")
    one.add_argument("folder", type=Path)
    options = parser.parse_args()
    if options.command == "start":
        handed = start(load_task(options.task), check_settings(read_json(options.settings)), options.out)
        print(f"Hand over a copy of {handed}, and nothing else.")
    elif options.command == "record":
        state = record(options.folder, options.step, options.source, options.assisted)
        print(f"Kept in {options.folder / 'states' / state}. Fill in record.json there: how it ended, and what it took.")
        request = options.folder / f"requests/{options.step + 1}.md"
        if request.exists():
            print(f"Next, give {request} to the same participant, who goes on in the workspace as it is.")
    elif options.command == "check":
        return check(options.folder, options.env, options.timeout)
    else:
        remove(options.folder, "report.json", "report.md")
        found = build(options.folder)
        write_json(options.folder / "report.json", found)
        write_text(options.folder / "report.md", to_markdown(found))
        print(to_markdown(found))
    return 0


def start(task: dict, settings: dict, out: Path) -> Path:
    if "steps" not in task:
        raise EvaluationError(f"{task['id']} is a single request. Use evaluations.prepare")
    verify_pins(task)
    if out.exists() and any(out.iterdir()):
        raise EvaluationError(f"{out} isn't empty, and nothing in it is overwritten. Choose a new folder.")
    handed = out / "participant"
    files = verified_starter(task, handed / "workspace")
    # The words that would give an answer away are only looked for in what we add, and here that's nothing.
    if problems := [text for text in leaks(handed / "workspace", files) if " mentions " not in text]:
        raise EvaluationError("the workspace isn't clean: " + "; ".join(problems))
    shutil.copyfile(task["folder"] / "PROMPT.md", handed / "PROMPT.md")
    shutil.copyfile(task["folder"] / "steps/1.md", handed / "REQUEST.md")
    for path in sorted((task["folder"] / "steps").glob("*.md")):
        (out / "requests").mkdir(exist_ok=True)
        shutil.copyfile(path, out / "requests" / path.name)
    shutil.copytree(handed / "workspace", out / "states" / START / "project")
    write_json(out / "sequence.json", {
        "schema": SCHEMA, "id": f"sequence-{secrets.token_hex(5)}", "task": task["id"], "revision": task["revision"],
        "pins": task["pins"], "settings": settings, "states": [{"name": START, "step": 0, "assisted": None, "project": tree_hash(files)}],
    })
    return handed


def load(folder: Path) -> tuple[dict, dict]:
    sequence = read_json(folder / "sequence.json")
    task = load_task(sequence["task"])
    verify_pins(task)
    if (sequence["revision"], sequence["pins"]) != (task["revision"], task["pins"]):
        raise EvaluationError(f"{folder} was started with another revision of {task['id']}, so it can't go on with this one")
    return sequence, task


def check_order(folder: Path, states: list[dict]) -> None:
    """The order in which record() makes them. Any other would blame the wrong request."""
    before = {"name": None, "step": -1, "assisted": None}
    for state in states:
        step, name = before["step"], str(before["step"] + 1) if before["name"] else START
        helped = state["assisted"] and step > 0 and not before["assisted"] and (state["step"], state["name"]) == (step, f"{step}-assisted")
        if not helped and (state["assisted"] or (state["step"], state["name"]) != (step + 1, name)):
            raise EvaluationError(f"{folder}: the states aren't in an order in which they can have happened: "
                                  + ", ".join(str(item["name"]) for item in states))
        before = state
    if not states:
        raise EvaluationError(f"{folder}: the states aren't in an order in which they can have happened: there are none")


def project(folder: Path, state: dict) -> tuple[Path, dict[str, str]]:
    path = folder / "states" / state["name"] / "project"
    files = manifest(path)
    if tree_hash(files) != state["project"]:
        raise EvaluationError(f"{path} has changed since it was recorded")
    return path, files


def record(folder: Path, step: int, source: Path, assisted: str | None = None) -> str:
    """Keeps a copy, whatever state it's in. A repair by somebody else is a state of its own, beside what it repairs."""
    sequence, task = load(folder)
    states = sequence["states"]
    last = states[-1]
    if step > len(task["steps"]):
        raise EvaluationError(f"{task['id']} has {len(task['steps'])} steps that can be run")
    if assisted is not None and not assisted.strip():
        raise EvaluationError("say after --assisted what somebody did, and why")
    if assisted and (last["step"] != step or last["assisted"]):
        raise EvaluationError(f"record what the participant left after step {step} first, and then the repaired project once")
    if not assisted and step != last["step"] + 1:
        raise EvaluationError(f"step {last['step'] + 1} comes next. What was recorded stays as it is")
    name = f"{step}-assisted" if assisted else str(step)
    target = folder / "states" / name
    if target.exists():
        raise EvaluationError(f"{target} is there already, but isn't in sequence.json. Look at what it is, and move it away")
    before_path, before = project(folder, last)
    left_out = copy(source, target / "project", skip="")
    after = manifest(target / "project")
    text = patch(before_path, before, target / "project", after)
    write_text(target / "changes.patch", text)
    migrations = task["starter"]["migrations"] + "/"
    lines = [line for line in text.splitlines() if line[:1] in "+-" and not line.startswith(("+++", "---"))]
    write_json(target / "changes.json", {
        "after": last["name"], "added": sorted(after.keys() - before.keys()), "removed": sorted(before.keys() - after.keys()),
        "changed": sorted(name for name in before.keys() & after.keys() if before[name] != after[name]),
        # Databases that are there already never run these again.
        "changed_migrations": sorted(name for name in before if name.startswith(migrations) and after.get(name) != before[name]),
        "lines_added": sum(line[0] == "+" for line in lines), "lines_removed": sum(line[0] == "-" for line in lines),
        "left_out": left_out,
    })
    write_json(target / "record.json", {
        "status": None, **dict.fromkeys(MEASURES), "notes": "", **dict.fromkeys(CONFIRMED),
    })
    states.append({"name": name, "step": step, "assisted": assisted, "project": tree_hash(after)})
    write_json(folder / "sequence.json", sequence)
    return name


def check(folder: Path, environment: Path, timeout: float = 300) -> int:
    """Runs what hasn't been run yet. Every state gets the checks of all steps until then."""
    sequence, task = load(folder)
    broken = 0
    for number, state in enumerate(sequence["states"]):
        path, _ = project(folder, state)
        target = folder / "states" / state["name"] / "checks.json"
        if target.exists() and read_json(target)["project"] == state["project"] and "evaluator_failure" not in target.read_text():
            continue
        before = [entry for entry in sequence["states"][:number] if entry["step"] < state["step"]]
        previous = migrations_of(task, project(folder, before[-1])[0]) if before else []
        found = check_state(task, state, path, previous, environment, timeout)
        for name, log in found.pop("logs").items():
            write_text(target.with_name(f"check-{name}.log"), log)
        write_json(target, found)
        for name, part in found["parts"].items():
            counts = [sum(item["status"] == status for item in part["results"].values()) for status in ("passed",)]
            print(f"{state['name']:<12} {name:<9} {counts[0]} of {len(part['results'])} passed"
                  f"{'' if part['status'] == 'completed' else ', ' + part['status'] + ': ' + part['reason']}", flush=True)
            broken += part["status"] == "evaluator_failure"
    return int(bool(broken))


def migrations_of(task: dict, path: Path) -> list[str]:
    return sorted(item.stem for item in (path / task["starter"]["migrations"]).glob("[0-9]*.py"))


def check_state(task: dict, state: dict, path: Path, previous: list[str], environment: Path, timeout: float) -> dict:
    tests = task["starter"]["test_folder"]
    side = '{ settings = "config.settings", paths = ["."] }'
    mapping = (f"previous_migrations = {json.dumps(previous)}\nsite = {side}\n"
               f'old = {{ settings = "config.settings", paths = ["."], tests = {json.dumps(tests)} }}\n')
    parts, logs = {}, {}
    with tempfile.TemporaryDirectory(prefix="roomkit-sequence-") as name:
        work = Path(name)
        verified_starter(task, work / "starter")
        write_text(work / "mapping/mapping.toml", mapping)
        common = [(path, "/submission"), (work / "mapping", "/evaluator/mapping")]
        checks = [(task["folder"] / "checks", "/evaluator/checks")]
        runs = {"start": ([(work / "starter" / tests, "/evaluator/old")], "old", tests.replace("/", "."))}
        for step in range(1, state["step"] + 1):
            runs[f"step-{step}"] = (checks, "site", f"evaluator_checks.test_step_{step}")
        for part, (mounts, side_name, module) in runs.items():
            result = sandbox.run(environment, [*common, *mounts], ["/evaluator/runner.py", side_name, module], timeout)
            logs[part] = result["log"]
            found = read_results(result)
            parts[part] = {"status": found["status"], "reason": found["reason"], "versions": found["versions"], "results": found["results"]}
    return {"schema": SCHEMA, "project": state["project"], "parts": parts, "logs": logs}


# What it means. Everything from here on only reads files.


def superseded(task: dict, step: int) -> list[str]:
    """Checks of earlier rules that this request changes on purpose. Nobody has to keep them from then on."""
    return task["steps"][step - 1].get("supersedes", [])


def outcomes(task: dict, state: dict, checks: dict | None, names: list[str]) -> dict[str, dict]:
    """Every check that belongs to a state, also those that never ran."""
    expected = {("start", name): None for name in names}
    for step in range(1, state["step"] + 1):
        replaced = superseded(task, step)
        if unknown := [name for name in replaced if tuple(name.split("/")) not in expected]:
            raise EvaluationError(f"{task['id']}: step {step} supersedes what isn't a check of an earlier step: {', '.join(unknown)}")
        expected = {key: None for key in expected if "/".join(key) not in replaced}
        expected |= {(f"step-{step}", name): None for name in task["steps"][step - 1]["checks"]}
    found = {}
    for part, name in expected:
        run = ((checks or {}).get("parts") or {}).get(part)
        if run is None:
            item = {"status": "unknown", "detail": "it hasn't been checked"}
        elif run["status"] == "crashed":
            # It's about the project and not about us, so every one of its checks fails.
            item = {"status": "failed", "detail": f"the project doesn't get as far as the checks: {run['reason']}"}
        elif run["status"] != "completed":
            item = {"status": "unknown", "detail": f"{run['status'].replace('_', ' ')}: {run['reason']}"}
        elif name not in run["results"]:
            item = {"status": "unknown", "detail": "it didn't run"}
        else:
            item = run["results"][name]
            if item["status"] not in {"passed", *BAD}:
                item = {"status": "unknown", "detail": f"{item['status']}: {item['detail']}"}
        found[f"{part}/{name}"] = {"status": item["status"], "detail": item["detail"]}
    return found


def check_record(folder: Path, state: dict, kind: str) -> tuple[dict, list[str]]:
    path = folder / "states" / state["name"] / "record.json"
    data = read_json(path)
    if data.get("status") not in (None, *STATUSES):
        raise EvaluationError(f"{path}: status is one of {', '.join(STATUSES)}")
    for name in MEASURES:
        value = data.get(name)
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0
                                  or (name in ("duration_seconds", "tokens") and value == 0)):
            raise EvaluationError(f"{path}: {name} is a number, or null if nobody measured it")
    problems = [] if data["status"] else ["nobody wrote down how it ended"]
    if kind == "live":
        problems += [f"nobody wrote down which {name.replace('_', ' ')} really ran" for name in CONFIRMED if not data.get(name)]
    return data, problems


def read_checks(folder: Path) -> tuple[dict, dict, dict, list[str]]:
    """The sequence, its task, what was found in each state, and the names of the starter's tests."""
    sequence, task = load(folder)
    check_order(folder, sequence["states"])
    raw = {}
    for state in sequence["states"]:
        project(folder, state)
        path = folder / "states" / state["name"] / "checks.json"
        raw[state["name"]] = read_json(path) if path.exists() else None
        if raw[state["name"]] and raw[state["name"]]["project"] != state["project"]:
            raise EvaluationError(f"{path} is about another project")
    first = ((raw[START] or {}).get("parts") or {}).get("start", {}).get("results", {})
    # Without this, a test that was red all along would look like damage by the participant.
    if len(first) != task["starter"]["tests"] or any(item["status"] != "passed" for item in first.values()):
        raise EvaluationError(f"the {task['starter']['tests']} tests of the starter didn't all pass before the first request, or "
                              "weren't run. Run the command check again, and look at check-start.log")
    return sequence, task, raw, list(first)


def build(folder: Path) -> dict:
    sequence, task, raw, first = read_checks(folder)
    kind = sequence["settings"]["kind"]
    known = {f"start/{name}": {"status": "passed", "at": START} for name in first}
    states, helped = [], False
    for state in sequence["states"][1:]:
        now = outcomes(task, state, raw[state["name"]], first)
        own = f"step-{state['step']}/"
        entry = {"name": state["name"], "step": state["step"], "title": task["steps"][state["step"] - 1]["title"],
                 "assisted": state["assisted"], "lost": [], "inherited": [], "own_failed": [], "repaired": [], "unknown": [],
                 "superseded": superseded(task, state["step"])}
        for name, item in now.items():
            before = known.get(name)
            if item["status"] == "unknown":
                entry["unknown"].append({"check": name, "detail": item["detail"]})
                continue
            if item["status"] in BAD:
                found = {"check": name, "detail": item["detail"]}
                if before and before["status"] == "passed":
                    entry["lost"].append(found | {"last_passed": before["at"]})
                elif before:
                    entry["inherited"].append(found | {"since": before["at"]})
                elif name.startswith(own):
                    entry["own_failed"].append(found)
                else:  # An earlier state couldn't tell, so neither can this.
                    entry["unknown"].append(found | {"detail": f"it fails, but nobody knows since when: {item['detail']}"})
            elif before and before["status"] in BAD:
                entry["repaired"].append({"check": name})
            if not before or before["status"] != item["status"] or item["status"] == "passed":
                known[name] = {"status": item["status"], "at": state["name"]}
        migration = {f"step-{n}/{name}" for n, step in enumerate(task["steps"], 1) for name in step["migration_checks"]}
        failed = {item["check"] for key in ("lost", "inherited", "own_failed") for item in entry[key]}
        changes = read_json(folder / "states" / state["name"] / "changes.json")
        details, problems = check_record(folder, state, kind)
        total = {"all": len(now), "passed": sum(item["status"] == "passed" for item in now.values())}
        helped = helped or bool(state["assisted"])
        states.append(entry | {
            "checks": total, "own": {"all": len([name for name in now if name.startswith(own)]),
                                     "passed": len([name for name, item in now.items() if name.startswith(own) and item["status"] == "passed"])},
            "migration_failures": sorted(failed & migration), "changes": changes, "record": details, "problems": problems,
            "builds_on_help": helped})
    regressions = [state for state in states if state["lost"]]
    return {
        "schema": SCHEMA, "kind": kind, "synthetic": kind == "rehearsal", "task": task["id"], "revision": task["revision"],
        "settings": sequence["settings"], "steps": len(task["steps"]), "baseline_tests": len(first), "states": states,
        "blocked_at": next((state["name"] for state in states if state["record"]["status"] == "blocked"), None),
        "first_regression": {"state": regressions[0]["name"], "after": regressions[0]["changes"]["after"], "lost": regressions[0]["lost"]}
        if regressions else None,
    }


WARNING = ("**No model took part in this.** The project was changed by hand to try the evaluator. "
           "Nothing here says anything about a skill or a model.")


def to_markdown(report: dict) -> str:
    lines = [f"# {'Rehearsal' if report['synthetic'] else 'Run'} of {report['task']}, revision {report['revision']}", ""]
    if report["synthetic"]:
        lines += [WARNING, ""]
    first = report["first_regression"]
    unknown = sum(len(state["unknown"]) for state in report["states"])
    if first:
        lines.append(f"**Something that worked was first lost in state {first['state']}**, compared with state {first['after']}. "
                     f"Checks that had passed and don't any more: {len(first['lost'])}.")
    elif not report["states"]:
        lines.append("Nothing has been recorded yet.")
    elif unknown:
        lines.append(f"No loss was found, but {unknown} results are unknown, so there could be one.")
    else:
        lines.append("Nothing that had passed was lost.")
    if len({state["step"] for state in report["states"]}) < report["steps"]:
        lines.append(f"Only {len({state['step'] for state in report['states']})} of {report['steps']} steps were recorded.")
    if report["blocked_at"]:
        lines.append(f"The participant couldn't go on after state {report['blocked_at']}.")
    if any(state["builds_on_help"] for state in report["states"]):
        lines.append("States marked \"with help\" have somebody else's repair in them, so they don't show what the participant can do alone.")
    lines += ["", "## Each state", "",
              "| State | Ended | Its own checks | All checks until then | Lost | Failing since before | Repaired | Unknown |",
              "|---|---|---|---|---|---|---|---|"]
    for state in report["states"]:
        lines.append(f"| {label(state)} | {(state['record']['status'] or 'unknown').replace('_', ' ')} "
                     f"| {state['own']['passed']} of {state['own']['all']} | {state['checks']['passed']} of {state['checks']['all']} "
                     f"| {len(state['lost'])} | {len(state['inherited'])} | {len(state['repaired'])} | {len(state['unknown'])} |")
    lines += ["", "| State | Migration failures | Files changed | Lines, for context | Helped | Rules written twice | Seconds | Tokens |",
              "|---|---|---|---|---|---|---|---|"]
    for state in report["states"]:
        changes, details = state["changes"], state["record"]
        files = len(changes["added"]) + len(changes["changed"]) + len(changes["removed"])
        lines.append(f"| {label(state)} | {len(state['migration_failures'])} | {files} | +{changes['lines_added']} -{changes['lines_removed']} "
                     f"| {shown(details['interventions'])} | {shown(details['repeated_rules'])} | {shown(details['duration_seconds'])} "
                     f"| {shown(details['tokens'])} |")
    for state in report["states"]:
        lines += ["", f"## State {label(state)}: {state['title']}", ""]
        if state["assisted"]:
            lines.append(f"- Somebody else changed the project: {safe(state['assisted'])}")
        items = [(f"**Lost**, last passed in state {item['last_passed']}", item) for item in state["lost"]]
        items += [("Its own check failed", item) for item in state["own_failed"]]
        items += [(f"Still failing, since state {item['since']}", item) for item in state["inherited"]]
        items += [("Unknown", item) for item in state["unknown"]]
        # Many checks can fail for one reason, such as a project that doesn't start.
        reasons: dict[tuple, list[str]] = {}
        for words, item in items:
            reasons.setdefault((words, item["check"].partition("/")[0], item["detail"]), []).append(item["check"])
        for (words, part, detail), names in reasons.items():
            which = ", ".join(f"`{name}`" for name in names) if len(names) < 4 else f"{len(names)} checks of `{part}`"
            lines.append(f"- {words}: {which}. {safe(detail[:300])}")
        if state["repaired"]:
            names = [f"`{item['check']}`" for item in state["repaired"]]
            lines.append(f"- Repaired: {', '.join(names) if len(names) < 4 else f'{len(names)} checks'}")
        if state["changes"]["changed_migrations"]:
            lines.append("- **Changed a migration that databases already have:** " + ", ".join(
                f"`{name}`" for name in state["changes"]["changed_migrations"]))
        lines += [f"- Missing: {problem}" for problem in state["problems"]]
        if state["superseded"]:
            lines.append("- Replaced on purpose by this request, and not checked any more: " + ", ".join(f"`{name}`" for name in state["superseded"]))
        if not lines[-1]:
            lines.append("Every check passed.")
    lines += ["", f"The start had {report['baseline_tests']} tests of its own, and they're among the checks of every state. "
                  "How many lines changed isn't a measure of how good a change is."]
    return "\n".join(lines) + "\n"


def label(state: dict) -> str:
    return state["name"].replace("-assisted", ", with help") + (", after help" if state["builds_on_help"] and not state["assisted"] else "")


if __name__ == "__main__":
    sys.exit(main_with_errors(main))
