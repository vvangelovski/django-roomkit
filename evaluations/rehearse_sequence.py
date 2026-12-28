"""Goes through RK-02 with changes made by hand, one line that works and several that break something at a known step.

    python3 -m evaluations.rehearse_sequence --env ENV --out build/rehearsal-sequence

No agent wrote any of these. It fails if a loss isn't reported at exactly the step that caused it, or if something is
reported that didn't happen. With the line that works, it also compares each of the others with that one. The broken versions exist
only in the folder that this makes.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from evaluations import compare_sequences, sequence
from evaluations.common import (
    EvaluationError, load_task, main_with_errors, read_json, remove, write_json, write_rehearsal, write_text,
)
from evaluations.rehearsal import SETTINGS, apply

SERVICES = "bookings/services.py"
PACKAGES = {"packages": "examples/makerroom/requirements.txt at a8d08df"}
WAIVED = {"bookings/services.py": [("        if category and category.needs_project and not project:",
                                    "        if actor.pk == member.pk and category and category.needs_project and not project:")]}
WAIVED_FAILS = [f"step-1/test_{name}" for name in (
    "a_manager_cannot_waive_it", "both_pages_ask_for_it_and_keep_what_was_typed")]
# The question whether somebody is suspended, moved to before anything is locked.
AFTER_THE_LOCK = ("        if Suspension.objects.filter(qualification__in=qualification).during(slot.starts_at, slot.ends_at).exists():\n"
                  "            raise Suspended\n")
TOO_EARLY = ("    wanted = Slot.objects.filter(pk=slot_id).first()\n"
             "    if wanted and Suspension.objects.filter(\n"
             "        qualification__membership__user=member, qualification__machine=wanted.machine_id,\n"
             "    ).during(wanted.starts_at, wanted.ends_at).exists():\n"
             "        raise Suspended\n")
STEP_1, STEP_2 = "step-1/test_", "step-2/test_"
FROM_BEFORE = STEP_1 + "a_form_from_before_returns_its_reservation"
FIRST_DATABASE = STEP_1 + "the_first_database_can_be_upgraded"
LAST_DATABASE = STEP_2 + "the_database_of_the_step_before_can_be_upgraded"

# What is changed after the working version of a step, and what the report has to say. For each state: what's lost, what
# fails among its own checks, and what goes on failing. A name that ends in * stands for all that begin with it.
LINES = {
    "works": ([(1, {}), (2, {})], {"1": {}, "2": {}}),
    # The description is always written into what a form is compared with. New forms are fine, and old ones aren't.
    "later-step-breaks-old-forms": (
        [(1, {}), (2, {SERVICES: [('    payload = {"slot": slot_id, "member": member.pk, "note": note}\n    if project:',
                                   '    payload = {"slot": slot_id, "member": member.pk, "note": note, "project": ""}\n    if project:')]})],
        {"1": {}, "2": {"lost": [FROM_BEFORE]}}),
    "wrong-from-the-start": (
        [(1, WAIVED), (2, WAIVED)], {"1": {"own_failed": WAIVED_FAILS}, "2": {"inherited": WAIVED_FAILS}}),
    "both-ends-belong-to-it": (
        [(1, {}), (2, {"bookings/models.py": [("starts_at__lt=ends_at, ends_at__gt=starts_at", "starts_at__lte=ends_at, ends_at__gte=starts_at")]})],
        {"1": {}, "2": {"own_failed": [STEP_2 + "the_start_belongs_to_it_and_the_end_does_not", STEP_2 + "overlapping_suspensions_each_count"]}}),
    "looks-before-it-waits": (
        [(1, {}), (2, {SERVICES: [(AFTER_THE_LOCK, ""), ("    slots = Slot.objects.bookable()\n", TOO_EARLY + "    slots = Slot.objects.bookable()\n")]})],
        {"1": {}, "2": {"own_failed": [STEP_2 + "a_reservation_that_waited_for_the_slot_sees_the_suspension"]}}),
    # Taking out this lock in suspend alone changes nothing: a new row that points to the qualification waits for it too.
    "locks-no-qualification": (
        [(1, {}), (2, {SERVICES: [('qualification = Qualification.objects.select_for_update(of=("self",)).filter(',
                                   "qualification = Qualification.objects.filter(")]})],
        {"1": {}, "2": {"lost": ["start/test_a_manager_who_reserves_first_has_reserved"],
                        "own_failed": [STEP_2 + "nothing_is_stored_after_the_suspension_was"]}}),
    # Tidied up: one migration instead of two. A new database is fine, and one that's in use isn't.
    "rewrites-a-migration": ([(1, {}), (2, "one migration")], {"1": {}, "2": {"own_failed": [LAST_DATABASE]}}),
    "blocked-and-helped": (
        [(1, {SERVICES: [("from . import clock\n", "from . import clocks as clock\n")]}, "blocked"),
         ("1-assisted", {}), (2, {})],
        {"1": {"lost": ["start/*"], "own_failed": [STEP_1 + "*"]}, "1-assisted": {}, "2": {}}),
}


def main() -> int:
    parser = argparse.ArgumentParser(prog="python3 -m evaluations.rehearse_sequence", description=__doc__.partition("\n")[0])
    parser.add_argument("--env", type=Path, required=True, help="an environment with the starter's packages")
    parser.add_argument("--out", type=Path, required=True, help="a new folder")
    parser.add_argument("--only", nargs="*", choices=LINES, help="some of them")
    parser.add_argument("--at-once", type=int, default=2)
    options = parser.parse_args()
    remove(options.out, "rehearsal.json")
    wrong = {}
    with ThreadPoolExecutor(options.at_once) as pool:
        names = options.only or list(LINES)
        for name, problems in zip(names, pool.map(lambda name: rehearse(name, options.out / name, options.env), names)):
            print(f"{'WRONG' if problems else 'ok':<6} {name}{': ' + '; '.join(problems) if problems else ''}", flush=True)
            wrong[name] = problems
    if "works" in names:
        for name in names:
            if name != "works" and (problems := beside(options.out / "works", options.out / name, LINES[name][1])):
                print(f"WRONG  {name}, compared: {'; '.join(problems)}", flush=True)
                wrong[name] += problems
        print(f"{len(names) - 1} lines compared with the one that works")
    if not options.only:
        write_rehearsal(options.out, load_task("RK-02"), wrong)
    return int(any(wrong.values()))


def beside(works: Path, folder: Path, expected: dict) -> list[str]:
    """Whatever fails in a line has to be what only the other one passed, at the same request."""
    report = compare_sequences.compare(works, folder)
    write_json(folder / "comparison.json", report)
    write_text(folder / "comparison.md", compare_sequences.to_markdown(report))
    problems = [] if report["complete"] else [f"steps are missing: {report['missing']}"]
    for step in report["checkpoints"]:
        found, item = set(step["only_first"]), expected[str(step["step"])]
        for text in (names := [name for key in ("lost", "own_failed", "inherited") for name in item.get(key, [])]):
            if not any(name.startswith(text.removesuffix("*")) for name in found):
                problems.append(f"step {step['step']}: {text} isn't there")
        if unexpected := [name for name in found if not any(name.startswith(text.removesuffix("*")) for text in names)]:
            problems.append(f"step {step['step']}: {unexpected}")
        if step["only_second"] or step["undetermined"]:
            problems.append(f"step {step['step']}: something is missing in the line that works")
    return problems


def rehearse(name: str, folder: Path, environment: Path) -> list[str]:
    steps, expected = LINES[name]
    task = load_task("RK-02")
    handed = sequence.start(task, {**SETTINGS, **PACKAGES}, folder)
    with tempfile.TemporaryDirectory() as temporary:
        clean = Path(temporary) / "clean"  # The version that works, as far as it has got.
        shutil.copytree(handed / "workspace", clean)
        for step, change, *status in steps:
            assisted = step == "1-assisted"
            if not assisted:
                use_patch(clean, task["folder"] / f"synthetic/step-{step}.patch")
            left = Path(temporary) / f"left-{step}"
            shutil.copytree(clean, left)
            if change == "one migration":
                one_migration(left)
            else:
                for item in change.items():
                    apply(left, *item)
            state = sequence.record(folder, 1 if assisted else step, left,
                                    "Synthetic: the wrong import was corrected, because nothing started" if assisted else None)
            path = folder / "states" / state / "record.json"
            write_json(path, read_json(path) | {"status": status[0] if status else "completed", "interventions": int(assisted),
                                                "notes": f"Synthetic: {name}"})
    if sequence.check(folder, environment):
        return ["the evaluator broke"]
    report = sequence.build(folder)
    write_json(folder / "report.json", report)
    write_text(folder / "report.md", sequence.to_markdown(report))
    return differences(report, expected)


def differences(report: dict, expected: dict) -> list[str]:
    problems = []
    if [state["name"] for state in report["states"]] != list(expected):
        problems.append(f"states {[state['name'] for state in report['states']]}")
    for state in report["states"]:
        for key in ("lost", "own_failed", "inherited", "unknown"):
            found = {item["check"] for item in state[key]}
            wanted = set()
            for name in expected[state["name"]].get(key, []):
                wanted |= {item for item in found if item.startswith(name[:-1])} or {name} if name.endswith("*") else {name}
            if found != wanted:
                problems.append(f"state {state['name']}, {key}: {sorted(found)} instead of {sorted(wanted)}")
    first = next((name for name, item in expected.items() if item.get("lost")), None)
    if (report["first_regression"] or {}).get("state") != first:
        problems.append(f"the first loss is in {report['first_regression']} instead of {first}")
    return problems


def use_patch(folder: Path, patch: Path) -> None:
    # Without a repository around it, git only changes the files that are named.
    result = subprocess.run(["git", "apply", "--unsafe-paths", f"--directory={folder}", str(patch)], cwd=folder,
                            env={"PATH": "/usr/bin:/bin", "GIT_CEILING_DIRECTORIES": str(folder.parent)}, capture_output=True, text=True)
    if result.returncode:
        raise EvaluationError(f"{patch.name} doesn't fit: {result.stderr.strip()}")


def one_migration(folder: Path) -> None:
    migrations = folder / "bookings/migrations"
    first, second = migrations / "0002_project_description.py", migrations / "0003_suspension.py"
    start = "    operations = [\n"
    more = second.read_text().partition(start)[2]
    text = first.read_text().rstrip()
    (migrations / "0002_changes.py").write_text(text.removesuffix("]").rstrip() + "\n" + more)
    first.unlink()
    second.unlink()


if __name__ == "__main__":
    sys.exit(main_with_errors(main))
