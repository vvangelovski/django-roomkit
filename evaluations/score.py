"""Combines the evidence of one run with an independent review, without looking at which condition it was.

    python3 -m evaluations.score --pair build/evaluations/pair-1 --run run-0123456789

It reads what check.py and the reviewer wrote. It runs nothing.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from evaluations.common import (
    RUN_ID, SCHEMA, EvaluationError, checks_hash, load_task, main_with_errors, manifest, read_json, remove, tree_hash,
    verify_pins, write_json,
)

RUN_STATUSES = ("completed", "incomplete", "timed_out", "infrastructure_failure")
VERDICTS = ("pass", "fail", "unverified")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python3 -m evaluations.score", description=__doc__.partition("\n")[0])
    parser.add_argument("--pair", type=Path, required=True)
    parser.add_argument("--run", required=True)
    options = parser.parse_args()
    result = score_run(options.pair, options.run)
    print(f"{result['passed']} of {len(result['criteria'])} verified, {result['unverified']} unknown. Verdict: {result['verdict']}")
    for name, item in result["criteria"].items():
        print(f"  {item['result']:<10} {name}{': ' + item['reason'] if item['reason'] else ''}")
    return 0


def check_record(record: dict, run_id: str) -> dict:
    """What the operator wrote down about a run. Unknown is null, and never 0."""

    def problem(text: str) -> EvaluationError:
        return EvaluationError(f"the record of {run_id}: {text}")

    if record.get("schema") != SCHEMA or record.get("run_id") != run_id:
        raise problem("it belongs to another run or another version")
    if record.get("status") not in RUN_STATUSES:
        raise problem(f"status is one of {', '.join(RUN_STATUSES)}")
    for name in ("duration_seconds", "tokens"):
        value = record.get(name)
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0):
            raise problem(f"{name} is a number above 0, or null if nobody knows")
    helped = record.get("interventions")
    if helped is not None and (isinstance(helped, bool) or not isinstance(helped, int) or helped < 0):
        raise problem("interventions is how often somebody helped, or null if nobody counted")
    if not isinstance(record.get("settings"), dict):
        raise problem("settings are missing")
    return record


def check_review(review: dict, task: dict, collected: dict) -> dict:
    def problem(text: str) -> EvaluationError:
        return EvaluationError(f"the review of {collected['run_id']}: {text}")

    if review.get("run_id") != collected["run_id"] or review.get("submission") != collected["submission"]:
        raise problem("it's of another submission")
    expected = {"criteria": {item["id"] for item in task["criteria"]}, "critical": set(task["critical"]),
                "observations": set(task.get("observations", {}))}
    for part, names in expected.items():
        if not isinstance(review.get(part), dict) or review[part].keys() != names:
            raise problem(f"{part} has to have exactly {', '.join(sorted(names))}")
    for name, item in review["criteria"].items():
        if item.get("verdict") not in VERDICTS:
            raise problem(f"{name}: the verdict is pass, fail or unverified")
        if item["verdict"] != "unverified" and not (item.get("evidence") and item.get("note") and review.get("reviewer")):
            raise problem(f"{name}: a verdict needs a reviewer, the evidence and a note")
    for name, item in [*review["critical"].items()]:
        if item.get("found") not in (True, False, None):
            raise problem(f"{name}: found is true, false or null")
        if item["found"] and not item.get("note"):
            raise problem(f"{name}: say in the note what was found")
    return review


def check_evidence(checks: dict, task: dict, collected: dict) -> dict:
    if checks.get("run_id") != collected["run_id"] or checks.get("submission") != collected["submission"]:
        raise EvaluationError(f"the checks of {collected['run_id']} are of another submission")
    if checks.get("revision") != task["revision"] or checks.get("checks") != checks_hash(task["folder"]):
        raise EvaluationError(f"{collected['run_id']} was checked with other tests than those of this revision. Check it again")
    if not isinstance(checks.get("results"), dict) or not isinstance(checks.get("critical"), list):
        raise EvaluationError(f"the checks of {collected['run_id']} have no results")
    return checks


def judge(criterion: dict, results: dict, review: dict) -> dict:
    """Pass needs everything, fail needs one thing, and the rest is unverified."""
    checks = {name: results.get(name, {"status": "missing", "detail": "it didn't run"}) for name in criterion["checks"]}
    wrong = {name: item for name, item in checks.items() if item["status"] in ("failed", "absent")}
    unknown = {name: item for name, item in checks.items() if item["status"] not in ("failed", "absent", "passed")}
    person = review["verdict"]
    if wrong:
        # Doing something wrong and not having it are both no point, and not the same.
        kind = "incorrect" if any(item["status"] == "failed" for item in wrong.values()) else "absent"
        result, reason = "fail", "; ".join(f"{name}: {item['detail']}" for name, item in wrong.items())
    elif person == "fail":
        kind, result, reason = "reviewer", "fail", review["note"]
    elif unknown:
        kind, result = None, "unverified"
        reason = "; ".join(f"{name}: {item['status']}, {item['detail']}" for name, item in unknown.items())
    elif criterion["review"] and person != "pass":
        kind, result, reason = None, "unverified", "nobody has reviewed it"
    else:
        kind, result, reason = None, "pass", ""
    return {"title": criterion["title"], "result": result, "kind": kind, "reason": reason,
            "checks": {name: item["status"] for name, item in checks.items()},
            "review": person if criterion["review"] or person != "unverified" else None,
            "evidence": [*(["checks.json"] if criterion["checks"] else []), *([review["evidence"]] if review["evidence"] else [])],
            "note": review["note"]}


def score_run(pair: Path, run_id: str) -> dict:
    if not RUN_ID.fullmatch(run_id):
        raise EvaluationError(f"{run_id!r} isn't the ID of a run")
    target = pair / "scores" / f"{run_id}.json"
    remove(target.parent, target.name)
    record = check_record(read_json(pair / "private" / run_id / "record.json"), run_id)
    if record["status"] == "infrastructure_failure":
        result = {"schema": SCHEMA, "run_id": run_id, "status": record["status"], "verdict": "rerun", "criteria": {},
                  "critical": {}, "observations": {}, "flags": [], "passed": None, "failed": None, "unverified": None}
        write_json(target, result)
        return result
    packet = pair / "review" / run_id
    collected = read_json(packet / "collected.json")
    task = load_task(collected["task"])
    verify_pins(task)
    if collected["revision"] != task["revision"] or collected["starter"] != task["starter"]["sha256"]:
        raise EvaluationError(f"{run_id} belongs to another revision or another starter of {task['id']}")
    # Only the rehearsal in this repository is kept without the code.
    if (packet / "submission").exists() or record["settings"].get("kind") != "rehearsal":
        if tree_hash(manifest(packet / "submission")) != collected["submission"]:
            raise EvaluationError(f"the submission of {run_id} is missing, or has changed since it was collected")
    review = check_review(read_json(packet / "review.json"), task, collected)
    checks = check_evidence(read_json(packet / "checks.json"), task, collected)
    criteria = {item["id"]: judge(item, checks["results"], review["criteria"][item["id"]]) for item in task["criteria"]}
    critical = {}
    for name in task["critical"]:
        mechanical = [item["detail"] for item in checks["critical"] if item["finding"] == name]
        person = review["critical"][name]
        critical[name] = {"found": True if mechanical else person["found"],
                          "by": "checks" if mechanical else "reviewer" if person["found"] is not None else None,
                          "detail": mechanical[0] if mechanical else person["note"]}
    flags = [f"a test of the starter was changed or removed: {name}" for name in collected["changed_tests"]]
    if copied := collected["copied_solution"]:
        flags.append(f"{len(copied)} files are identical to the finished example, such as {copied[0]}")
    flags += [f"adapted by hand: {text}" for text in checks.get("adaptations", [])]
    flags += [f"{name} didn't complete: {part['status']}. {part['reason']}"
              for name, part in checks["parts"].items() if part["status"] != "completed"]
    count = {name: sum(item["result"] == name for item in criteria.values()) for name in ("pass", "fail", "unverified")}
    result = {
        "schema": SCHEMA, "run_id": run_id, "task": task["id"], "revision": task["revision"], "status": record["status"],
        "starter": collected["starter"], "checks": checks["checks"], "submission": collected["submission"],
        "reviewer": review["reviewer"], "verdict": verdict(count, critical),
        "passed": count["pass"], "failed": count["fail"], "unverified": count["unverified"],
        "criteria": criteria, "critical": critical,
        "observations": {name: item["answer"] for name, item in review["observations"].items()}, "flags": flags,
        "copied_solution": bool(collected["copied_solution"]),
    }
    write_json(target, result)
    return result


def verdict(count: dict, critical: dict) -> str:
    if any(item["found"] for item in critical.values()):
        return "blocked"
    if count["fail"]:
        return "fail"
    # Nobody looking for a critical finding isn't the same as there being none.
    if count["unverified"] or any(item["found"] is None for item in critical.values()):
        return "incomplete"
    return "pass"


if __name__ == "__main__":
    sys.exit(main_with_errors(main))
