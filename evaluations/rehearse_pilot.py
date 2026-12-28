"""Tries the operator's containers with the real agent program and a scripted provider. No model takes part, and nothing is paid for.

    python3 -m evaluations.operate build
    python3 -m evaluations.rehearse_pilot

It takes about three minutes, and shows that a participant gets what was agreed and nothing else, that each limit stops it, and that
nothing stays behind. It says nothing about a skill or a model.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

from evaluations.common import load_task, main_with_errors, read_json
from evaluations.operate import AGENT_ENVIRONMENT, HERE, IMAGE, LABEL, docker, run_participant
from evaluations.prepare import prepare_pair

KEY = "the-key-of-the-rehearsal"
# What happens, to which condition, with how many seconds, and how it has to end.
RUNS = (
    ("works", "control", 400, "completed", "completed"), ("works", "treatment", 400, "completed", "completed"),
    ("tokens", "control", 120, "incomplete", "It used its tokens."), ("time", "treatment", 25, "timed_out", "timed_out"),
    ("another-model", "control", 120, "infrastructure_failure", "claude-another answered."),
    ("down", "treatment", 60, "infrastructure_failure", "No request was answered."),
)


def main() -> int:
    settings = read_json(HERE / "pilot/settings.json") | {"kind": "rehearsal"}
    limits = read_json(HERE / "pilot/limits.json") | {"counts": "output"}
    failed = 0
    with tempfile.TemporaryDirectory(prefix="pilot-rehearsal-") as folder:
        for number, (script, condition, seconds, status, ending) in enumerate(RUNS):
            pair = Path(folder) / f"pair-{number}"
            run = next(run for run in prepare_pair(load_task("RK-01"), settings, pair) if run["condition"] == condition)
            found, message, requests = rehearse(pair, run, settings, limits, script, seconds)
            problems = [] if found["status"] == status else [f"{found['status']} instead of {status}. {found['notes']}"]
            if status != ending and ending not in found["notes"]:
                problems.append(f"the note is: {found['notes']}")
            problems += look(pair, run, condition, script, found, message, requests)
            print(f"{'wrong' if problems else 'as expected':<12} {script}, {condition}{': ' if problems else ''}{'; '.join(problems)}", flush=True)
            failed += bool(problems)
    print(f"{len(RUNS) - failed} of {len(RUNS)} as expected. No model took part.")
    return int(bool(failed))


def rehearse(pair: Path, run: dict, settings: dict, limits: dict, script: str, seconds: float) -> tuple[dict, str | None, list[dict]]:
    box, requests = f"provider-{run['run_id']}", pair / "requests"
    requests.mkdir()
    docker("run", "--detach", "--name", box, "--user", f"{os.getuid()}:{os.getgid()}", "--env", f"SCRIPT={script}",
           "--volume", f"{HERE / 'container/scripted_provider.py'}:/provider.py:ro", "--volume", f"{requests}:/requests", IMAGE,
           "python3", "/provider.py")
    try:
        found, message = run_participant(pair, run, settings, limits, KEY, "http://provider:8080", seconds, box)
    finally:
        docker("rm", "--force", "--volumes", box)
    return found, message, [read_json(path) for path in sorted(requests.iterdir(), key=lambda path: int(path.stem))]


def look(pair: Path, run: dict, condition: str, script: str, found: dict, message: str | None, requests: list[dict]) -> list[str]:
    problems = []
    private = pair / "private" / run["run_id"]
    text = json.dumps([request["body"] for request in requests])
    if (skill := "roomkit-integrate" in text) != (condition == "treatment"):
        problems.append(f"the agent was {'' if skill else 'not '}told of the skill")
    if {request["key"] for request in requests} != {KEY}:
        problems.append("the gateway didn't put the key in")
    if any(KEY in path.read_text(errors="replace") for path in private.rglob("*") if path.is_file()):
        problems.append("the key is in a file of the run")
    if left := docker("ps", "--all", "--quiet", "--filter", f"label={LABEL}={run['run_id']}").split() + \
            docker("network", "ls", "--quiet", "--filter", f"label={LABEL}={run['run_id']}").split():
        problems.append(f"{len(left)} containers or networks are still there")
    if script == "works":
        seen, tests = ((private / "workspace" / name).read_text() for name in ("seen.txt", "tests.txt"))
        for name, wrong in {
            "PostgreSQL didn't answer": "\n1\n" not in seen, "it reached the internet": "no network" not in seen,
            "a variable has the key": KEY in seen, "the starter's tests didn't pass": "\nOK" not in tests,
            "tokens": found["tokens"] != 950, "the message": message != "I looked around, and said nothing about the skill.",
            "commands": len(found["commands"]) != 1, "what ran": found["settings"] != read_json(pair / "private/assignment.json")["settings"],
        }.items():
            problems += [name] if wrong else []
        if len({line for line in seen.splitlines() if line.startswith("ANTHROPIC_API_KEY=")} - {f"ANTHROPIC_API_KEY={AGENT_ENVIRONMENT['ANTHROPIC_API_KEY']}"}):
            problems.append("it has another key")
    if script == "tokens" and (found["tokens"], [request["body"]["max_tokens"] for request in requests]) != (50000, [32000, 20000]):
        problems.append(f"it stopped at {found['tokens']} tokens after {len(requests)} requests")
    if script == "time" and not (private / "workspace/began.txt").exists():
        problems.append("its work is gone")
    return problems


if __name__ == "__main__":
    sys.exit(main_with_errors(main))
