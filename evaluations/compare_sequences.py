"""Puts two sequences of the same requests beside each other, request by request.

    python3 -m evaluations.compare_sequences build/sequence-1 build/sequence-2 --out build/evaluations/sequences

It reads what evaluations.sequence recorded and checked, and runs nothing. It says what each had at every request that both have
evidence for, and never which was better, or why: nobody can verify here that the two differ only by a condition.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from evaluations.common import SCHEMA, EvaluationError, main_with_errors, remove, write_json, write_text
from evaluations.compare import safe, shown
from evaluations.sequence import BAD, WARNING, build, outcomes, read_checks, superseded

FILES = ("comparison.json", "comparison.md")
SIDES = ("first", "second")
SHOWN = ("duration_seconds", "interventions")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python3 -m evaluations.compare_sequences", description=__doc__.partition("\n")[0])
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="where comparison.json and comparison.md go")
    options = parser.parse_args()
    remove(options.out, *FILES)
    report = compare(options.first, options.second)
    write_json(options.out / FILES[0], report)
    write_text(options.out / FILES[1], to_markdown(report))
    print(f"{summary(report)}\nWrote {options.out / FILES[1]}")
    return 0


def compare(*folders: Path) -> dict:
    first, second = (load(folder) for folder in folders)
    if first["id"] == second["id"]:
        raise EvaluationError(f"both folders have the same sequence, {first['id']}. It takes two that were made independently")
    if first["task"] != second["task"]:
        raise EvaluationError("the two have other tasks, revisions or requests, so their steps don't match")
    kinds = {side["sequence"]["settings"]["kind"] for side in (first, second)}
    if len(kinds) != 1:
        raise EvaluationError("a rehearsal and a live run can't be compared")
    task, checkpoints, missing = first["task"], [], []
    for step in range(1, len(task["steps"]) + 1):
        reasons = [lacking(side, step) for side in (first, second)]
        if missing and not any(reasons):
            # What broke in a step that nobody looked at would be blamed on this one.
            reasons = [f"step {missing[-1]['step']} before it has no evidence" if missing[-1][name] else None for name in SIDES]
        if any(reasons):
            missing.append({"step": step, "title": task["steps"][step - 1]["title"], **dict(zip(SIDES, reasons, strict=True))})
        else:
            checkpoints.append(checkpoint(task, step, first, second))
    last = checkpoints[-1]["step"] if checkpoints else 0
    settings = [side["sequence"]["settings"] for side in (first, second)]
    kind = kinds.pop()
    return {
        "schema": SCHEMA, "kind": kind, "synthetic": kind == "rehearsal", "descriptive_only": True,
        "task": task["id"], "revision": task["revision"], "complete": not missing,
        "other_settings": {name: [item[name] for item in settings] for name in settings[0] if settings[0][name] != settings[1][name]},
        "same_projects": [state["name"] for state in first["sequence"]["states"][1:] if state["project"] in {
            other["project"] for other in second["sequence"]["states"] if other["name"] == state["name"]}],
        **{name: {"name": folder.name, "id": side["id"], "regressions": regressions(side, last), "problems": problems(side, last),
                  "ends_with_all": None if missing else all(item["status"] == "passed" for item in side["results"][str(last)].values())}
           for name, side, folder in zip(SIDES, (first, second), folders, strict=True)},
        "checkpoints": checkpoints, "missing": missing,
    }


def load(folder: Path) -> dict:
    sequence, task, raw, names = read_checks(folder)
    if not sequence.get("id"):
        raise EvaluationError(f"{folder} has no ID, so nobody can tell it from a copy. Start it again with this version")
    return {
        "id": sequence["id"], "sequence": sequence, "raw": raw, "states": {state["name"]: state for state in build(folder)["states"]},
        "task": {key: value for key, value in task.items() if key != "folder"},
        "results": {state["name"]: outcomes(task, state, raw[state["name"]], names) for state in sequence["states"][1:]},
    }


def lacking(side: dict, step: int) -> str | None:
    """Why there's no evidence for a request, or None. It's about what the participant left, before any help."""
    state = side["states"].get(str(step))
    if state is None:
        return "it wasn't recorded"
    if side["raw"][state["name"]] is None:
        return "it wasn't checked"
    if state["record"]["status"] == "infrastructure_failure":
        return "the evaluator failed"
    return None


def checkpoint(task: dict, step: int, first: dict, second: dict) -> dict:
    name = str(step)
    one, two = first["results"][name], second["results"][name]
    unknown = [check for check in one if "unknown" in (one[check]["status"], two[check]["status"])]
    known = [check for check in one if check not in unknown]
    records = [side["states"][name]["record"] for side in (first, second)]
    return {
        "step": step, "title": task["steps"][step - 1]["title"], "checks": len(one), "superseded": superseded(task, step),
        **{side: entry(data, step) for side, data in zip(SIDES, (first, second), strict=True)},
        "only_first": [check for check in known if one[check]["status"] == "passed" and two[check]["status"] in BAD],
        "only_second": [check for check in known if two[check]["status"] == "passed" and one[check]["status"] in BAD],
        "neither": [check for check in known if one[check]["status"] in BAD and two[check]["status"] in BAD],
        "undetermined": unknown,
        "difference": {key: None if None in (records[0][key], records[1][key]) else records[1][key] - records[0][key] for key in SHOWN},
    }


def entry(side: dict, step: int) -> dict:
    state, own = side["states"][str(step)], f"step-{step}/"
    passed = [name for name, item in side["results"][str(step)].items() if item["status"] == "passed"]
    lost_before = {item["check"] for earlier in earlier_states(side, state["name"]) for item in earlier["lost"]}
    repaired = [item["check"] for item in state["repaired"]]
    return {
        "ended": state["record"]["status"], "passed": len(passed), "after_help": state["builds_on_help"],
        "newly_satisfied": [name for name in passed if name.startswith(own)],
        "retained": sum(not name.startswith(own) and name not in repaired and held_before(side, state["name"], name) for name in passed),
        "lost": [item["check"] for item in state["lost"]],
        "still_failing": [item["check"] for item in state["inherited"]],
        "recovered": [name for name in repaired if name in lost_before],
        "corrected": [name for name in repaired if name not in lost_before],
        **{key: state["record"][key] for key in SHOWN},
    }


def earlier_states(side: dict, name: str) -> list[dict]:
    names = list(side["states"])
    return [side["states"][other] for other in names[:names.index(name)]]


def held_before(side: dict, state: str, check: str) -> bool:
    """The starter's tests all passed at the start, or there would be no report."""
    return check.startswith("start/") or any(
        side["results"][earlier["name"]].get(check, {}).get("status") == "passed" for earlier in earlier_states(side, state))


def regressions(side: dict, last: int) -> list[dict]:
    """Every loss, where it happened, and where it was over. Only as far as both sequences can be compared."""
    found, previous = [], "start"
    for name, state in side["states"].items():
        if state["step"] > last:
            break
        for item in state["repaired"]:
            for loss in found:
                if loss["check"] == item["check"] and loss["recovered_in"] is None:
                    loss |= {"recovered_in": name, "by_help": bool(state["assisted"])}
        found += [{"check": item["check"], "introduced_in": name, "last_passed": item["last_passed"], "recovered_in": None, "by_help": False,
                   "or_earlier": item["last_passed"] != previous} for item in state["lost"]]
        previous = name
    return found


def problems(side: dict, last: int) -> list[str]:
    return [f"state {name}: {text}" for name, state in side["states"].items() if state["step"] <= last for text in state["problems"]]


# Showing it.


def summary(report: dict) -> str:
    if not report["checkpoints"]:
        return "There's no step that both have evidence for, so nothing is compared."
    differs = [str(step["step"]) for step in report["checkpoints"] if step["only_first"] or step["only_second"]]
    unknown = sum(len(step["undetermined"]) for step in report["checkpoints"])
    words = [f"Different checks passed at step {', '.join(differs)}." if differs
             else "No difference was found, and some results are unknown." if unknown else "The same checks passed at every step that both have."]
    if report["first"]["ends_with_all"] and report["second"]["ends_with_all"]:
        words.append("Both end with every check passing.")
        if any(report[side]["regressions"] for side in SIDES):
            words.append("On the way, something that had worked was broken for a while.")
    if report["missing"]:
        words.append(f"{len(report['missing'])} of {len(report['missing']) + len(report['checkpoints'])} steps have no evidence on one side at least.")
    return " ".join(words)


def to_markdown(report: dict) -> str:
    lines = [f"# {'Rehearsal: two' if report['synthetic'] else 'Two'} sequences of {report['task']}, revision {report['revision']}", ""]
    if report["synthetic"]:
        lines += [WARNING, ""]
    lines += [summary(report), "",
              "**Only a description.** Both were given the same folder, and nothing here verifies that they differ by one condition. "
              "So a difference can come from anything, chance included.", "",
              "| | Sequence |", "|---|---|", *(f"| {side.capitalize()} | {safe(report[side]['name'])} ({report[side]['id']}) |" for side in SIDES)]
    if report["other_settings"]:
        lines += ["", "**Their settings differ:** " + "; ".join(
            f"{name.replace('_', ' ')}: {safe(one)} and {safe(two)}" for name, (one, two) in report["other_settings"].items()) + "."]
    if report["same_projects"]:
        lines += ["", f"The projects are the same, byte for byte, in state {', '.join(report['same_projects'])}. "
                      "Look at whether these are really two attempts."]
    for step in report["checkpoints"]:
        one, two = step["first"], step["second"]
        lines += ["", f"## Step {step['step']}: {step['title']}", "", "| | First | Second |", "|---|---|---|"]
        rows = [("Ended", *((item["ended"] or "unknown").replace("_", " ") + (", after help" if item["after_help"] else "") for item in (one, two))),
                (f"Passed, of {step['checks']}", one["passed"], two["passed"]),
                ("Newly satisfied", len(one["newly_satisfied"]), len(two["newly_satisfied"])),
                ("Kept from before", one["retained"], two["retained"])]
        rows += [(title, len(one[key]), len(two[key])) for title, key in (
            ("**Lost in this step**", "lost"), ("Failing since before", "still_failing"), ("Recovered after a loss", "recovered"),
            ("Corrected, never right before", "corrected"))]
        rows += [(title, shown(one[key]), shown(two[key])) for title, key in (("Seconds", "duration_seconds"), ("Times somebody helped", "interventions"))]
        lines += [f"| {title} | {a} | {b} |" for title, a, b in rows]
        details = [("Passed only in the first", step["only_first"]), ("Passed only in the second", step["only_second"]),
                   ("Failed in both", step["neither"]), ("Unknown in one of them, so it counts for neither", step["undetermined"]),
                   ("Replaced on purpose by this request", step["superseded"])]
        lines += ["", *(f"- {title}: {listed(names)}" for title, names in details if names)] if any(names for _, names in details) else []
    for item in report["missing"]:
        why = "; ".join(f"{side}: {item[side]}" for side in SIDES if item[side])
        lines += ["", f"## Step {item['step']}: {item['title']}", "", f"**Step {item['step']} isn't compared.** {why}. That's no advantage for the other one."]
    lines += ["", "## What broke, and when", ""]
    rows = [f"| {side} | `{item['check']}` | {item['introduced_in']}{', or earlier' if item['or_earlier'] else ''} "
            f"| {item['recovered_in'] or 'not yet'}{', by somebody else' if item['by_help'] else ''} |"
            for side in SIDES for item in report[side]["regressions"]]
    many = len(rows) > 12
    lines += ["| Sequence | Check | First broken in state | Works again in state |", "|---|---|---|---|", *rows[:12]] if rows else [
        "Nothing that had passed was lost, in the steps above."]
    if many:
        lines.append(f"\n{len(rows) - 12} more are in {FILES[0]}.")
    notes = [f"- {side}, {safe(text)}" for side in SIDES for text in report[side]["problems"]]
    lines += ["", "## Not written down", "", *notes] if notes else []
    return "\n".join(lines) + "\n"


def listed(names: list[str]) -> str:
    return ", ".join(f"`{name}`" for name in names) if len(names) <= 5 else f"{len(names)} checks, such as `{names[0]}`"


if __name__ == "__main__":
    sys.exit(main_with_errors(main))
