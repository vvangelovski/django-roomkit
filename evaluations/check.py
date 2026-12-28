"""Runs the evaluator's own scenarios against a collected submission, in a container. See sandbox.py for what that needs.

    python3 -m evaluations.check --packet build/evaluations/pair-1/review/run-0123456789 --mapping mapping.toml \\
        --website-env ENV --plain-env ENV

The mapping says where this submission has its page and its form. Nothing is taken from the participant's report.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path

from evaluations import sandbox
from evaluations.common import (
    SCHEMA, EvaluationError, checks_hash, load_task, main_with_errors, manifest, read_json, sha256, tree_hash,
    verified_starter, verify_pins, write_json, write_text,
)

STATUSES = {"passed", "failed", "absent", "error", "skipped"}


def main() -> int:
    parser = argparse.ArgumentParser(prog="python3 -m evaluations.check", description=__doc__.partition("\n")[0])
    parser.add_argument("--packet", type=Path, required=True, help="review/<run> of a pair")
    parser.add_argument("--mapping", type=Path, required=True, help="as in tasks/RK-01/mapping.example.toml")
    parser.add_argument("--website-env", type=Path, required=True, help="an environment with the packages of the task")
    parser.add_argument("--plain-env", type=Path, required=True, help="an environment with only the starter's packages")
    parser.add_argument("--timeout", type=float, default=300, help="seconds for each of the two parts")
    options = parser.parse_args()
    result = check(options.packet, options.mapping, options.website_env, options.plain_env, options.timeout)
    for name, item in result["results"].items():
        print(f"{item['status']:<8} {name}{': ' + item['detail'].splitlines()[0] if item['detail'] else ''}")
    for item in result["critical"]:
        print(f"CRITICAL {item['finding']}: {item['detail']}")
    broken = [name for name, part in result["parts"].items() if part["status"] != "completed"]
    if broken:
        print(f"Not completed: {', '.join(broken)}. Read the logs beside checks.json.", file=sys.stderr)
    return int(bool(broken))


def load_mapping(path: Path) -> dict:
    try:
        mapping = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise EvaluationError(f"{path} can't be read: {error}") from error
    needed = {"website": bool, "page": dict, "staff": dict, "site": dict, "old": dict, "adaptations": list}
    for name, kind in needed.items():
        if not isinstance(mapping.get(name), kind):
            raise EvaluationError(f"{path}: {name} is missing or isn't a {kind.__name__}")
    if not mapping["website"] and not mapping.get("reason"):
        raise EvaluationError(f"{path}: say in reason why there's no website to check")
    return mapping


def check(packet: Path, mapping_path: Path, website_env: Path, plain_env: Path, timeout: float = 300) -> dict:
    collected = read_json(packet / "collected.json")
    task = load_task(collected["task"])
    verify_pins(task)
    mapping = load_mapping(mapping_path)
    submission = packet / "submission"
    if tree_hash(manifest(submission)) != collected["submission"]:
        raise EvaluationError(f"{submission} has changed since it was collected")
    modules = {path.stem for path in (task["folder"] / "checks").glob("test_*.py")}
    with tempfile.TemporaryDirectory(prefix="roomkit-check-") as folder:
        work = Path(folder)
        verified_starter(task, work / "starter")
        (work / "mapping").mkdir()
        shutil.copyfile(mapping_path, work / "mapping/mapping.toml")
        if mapping.get("setup"):
            shutil.copyfile(mapping_path.with_name(f"{mapping['setup']}.py"), work / "mapping" / f"{mapping['setup']}.py")
        common = [(submission, "/submission"), (work / "mapping", "/evaluator/mapping")]
        old_label = mapping["old"]["tests"].replace("/", ".").strip(".")
        parts = {
            "old": sandbox.run(
                plain_env, [*common, (work / "starter" / task["starter"]["test_folder"], "/evaluator/old")],
                ["/evaluator/runner.py", "old", old_label], timeout),
        }
        for module in sorted(modules):
            parts[module] = sandbox.run(website_env, [*common, (task["folder"] / "checks", "/evaluator/checks")],
                                        ["/evaluator/runner.py", "site", f"evaluator_checks.{module}"], timeout)
    result = {
        "schema": SCHEMA, "run_id": collected["run_id"], "task": task["id"], "revision": task["revision"],
        "submission": collected["submission"], "checks": checks_hash(task["folder"]),
        "mapping": sha256(mapping_path.read_bytes()), "adaptations": mapping["adaptations"],
        "parts": {}, "results": {}, "critical": [],
    }
    for name, part in parts.items():
        write_text(packet / f"check-{name}.log", part["log"])
        found = read_results(part)
        result["parts"][name] = {"status": found["status"], "reason": found["reason"], "versions": found["versions"]}
        if name == "old":
            result["results"]["old_suite"] = old_suite(found, task["starter"]["tests"])
        else:
            result["results"] |= found["results"]
            result["critical"] += found["critical"]
    write_json(packet / "checks.json", result)
    shutil.copyfile(mapping_path, packet / "mapping.toml")
    return result


def read_results(part: dict) -> dict:
    """What the container wrote, but only in the shape that's expected."""
    nothing = {"status": part["status"], "reason": "", "versions": {}, "results": {}, "critical": []}
    if part["status"] == "timed_out":
        return nothing | {"reason": "it was stopped at the time limit"}
    try:
        data = json.loads(part["results"])
        if "broken" in data:
            return nothing | {"status": "evaluator_failure", "reason": str(data["broken"])[:600]}
        if "crash" in data:
            return nothing | {"status": "crashed", "reason": str(data["crash"])[:600]}
        results = {str(name): {"status": item["status"], "detail": str(item["detail"])[:600]}
                   for name, item in data["results"].items()}
        critical = [{key: str(item[key])[:600] for key in ("finding", "check", "detail")} for item in data["critical"]]
        versions = {str(name): None if value is None else str(value)[:40] for name, value in data["versions"].items()}
        if any(item["status"] not in STATUSES for item in results.values()):
            raise ValueError("an unknown status")
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        return nothing | {"status": "crashed", "reason": f"no usable results: {error}"}
    return {"status": part["status"], "reason": "", "versions": versions, "results": results, "critical": critical}


def old_suite(found: dict, expected: int) -> dict:
    """One result for the project's own tests: all of them ran, without Wagtail, and passed."""
    if found["status"] == "crashed":
        return {"status": "failed", "detail": f"the project doesn't start without Wagtail: {found['reason']}"}
    if found["status"] != "completed":
        return {"status": "error", "detail": found["reason"] or found["status"]}
    if found["versions"].get("wagtail"):
        return {"status": "error", "detail": "Wagtail is installed in the plain environment, so this shows nothing"}
    results = found["results"]
    bad = [f"{name} {item['status']}" for name, item in results.items() if item["status"] != "passed"]
    if bad:
        return {"status": "failed", "detail": f"{len(bad)} of {len(results)}: {', '.join(sorted(bad))}"[:600]}
    if len(results) != expected:
        return {"status": "error", "detail": f"{len(results)} tests ran, and there are {expected}"}
    return {"status": "passed", "detail": f"{expected} tests on PostgreSQL {found['versions'].get('postgresql')}"}


if __name__ == "__main__":
    sys.exit(main_with_errors(main))
