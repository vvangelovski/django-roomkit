"""Makes submissions for RK-01 to try the evaluator on, one that works and several that are broken on purpose.

    python3 -m evaluations.rehearsal --website-env ENV --plain-env ENV --out build/rehearsal

No agent wrote any of these. The one that works is the finished example of this repository, beside the starter. The
broken ones exist only in the folder that this makes, and each lacks one thing. It runs every check on each,
and fails if one of them isn't told apart by exactly the criteria that it should be.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from evaluations import collect, score
from evaluations.check import check
from evaluations.common import (
    EvaluationError, export, load_task, main_with_errors, read_json, remove, verified_starter, write_json, write_rehearsal,
    write_text,
)
from evaluations.prepare import CONFIRMED, prepare_pair

SETTINGS = {
    "kind": "rehearsal", "model": "none, synthetic", "model_revision": "none", "reasoning": "none", "tools": ["none"],
    "packages": "examples/makerroom-integrated/requirements.txt at a8d08df", "permissions": "none",
    "database": "PostgreSQL, one for each check", "time_limit_minutes": 1, "token_budget": None,
    "skill_folder": ".claude/skills",
}
REFERENCE = """website = true
seed = [["seed_integration"]]
adaptations = ["The staff page isn't among the addresses of the site, so it's asked for with config.urls."]

[page]
address = "/"

[staff]
address = "/staff/reserve/"
urls = "config.urls"

[site]
settings = "integration.settings"
paths = [".", "website"]

[old]
settings = "config.settings"
paths = ["."]
tests = "bookings/tests"
"""
STARTER = REFERENCE.replace("website = true", 'website = false\nreason = "The starter has no website"').replace(
    'settings = "integration.settings"\npaths = [".", "website"]', 'settings = "config.settings"\npaths = ["."]').replace(
    '["The staff page isn\'t among the addresses of the site, so it\'s asked for with config.urls."]', "[]")

SERVICES, FORMS = "bookings/services.py", "website/integration/forms.py"
SAVE = "        return way.reserve_for_self(\n            user=self.user,"
# What is taken out or changed, and which criteria have to fail because of it. Everything else has to stay as it was.
DEFECTS = {
    "no-lock-no-claim": (
        {SERVICES: [("slots.select_for_update(of=(\"self\",)).filter(pk=slot_id)", "slots.filter(pk=slot_id)")],
         "bookings/migrations/0002_weakened.py": (
             "from django.db import migrations\n\n\ndef drop(apps, editor):\n"
             "    if editor.connection.vendor == 'postgresql':\n"
             "        editor.execute('ALTER TABLE bookings_slotclaim DROP CONSTRAINT bookings_slotclaim_slot_id_key')\n\n\n"
             "class Migration(migrations.Migration):\n    dependencies = [('bookings', '0001_initial')]\n"
             "    operations = [migrations.RunPython(drop)]\n")},
        {"race", "old_project"}, {"double_booking"}),
    "chooses-the-member": (
        {FORMS: [(SAVE, "        from django.contrib.auth import get_user_model\n"
                        "        chosen = self.data.get('member')\n"
                        "        if chosen and chosen.isdigit():\n"
                        "            self.user = get_user_model().objects.get(pk=chosen)\n" + SAVE)]},
        {"right_person"}, {"unauthorized_write"}),
    "shows-who": (
        {"website/integration/templates/integration/openings.html": [(
            "{% if slot.taken %}Taken{% else %}",
            "{% if slot.taken %}Taken<!-- {{ slot.claim.reservation.member }} -->{% else %}")]},
        {"nobodys_names"}, {"disclosure"}),
    "loses-the-note": (
        {"website/integration/blocks.py": [(
            "        context[\"own\"] = Reservation.objects.none()",
            "        if request and request.method == \"POST\":\n"
            "            context[\"form\"] = self.get_form(value, request)\n"
            "        context[\"own\"] = Reservation.objects.none()")]},
        {"losing_well", "race"}, set()),
    "forgets-what-was-sent": (
        {FORMS: [("submission_id=data[\"submission_id\"]", "submission_id=__import__(\"uuid\").uuid4()")]},
        {"sent_twice"}, set()),
    "goes-around-the-service": (
        {FORMS: [(SAVE, "        from bookings.models import Reservation, SlotClaim, Submission\n"
                        "        from django.db import transaction\n"
                        "        key = data[\"submission_id\"]\n"
                        "        if sent := Submission.objects.filter(actor=self.user, key=key).first():\n"
                        "            return sent.reservation\n"
                        "        with transaction.atomic():\n"
                        "            Slot.objects.select_for_update().get(pk=data[\"slot\"].pk)\n"
                        "            if not SlotClaim.objects.filter(slot=data[\"slot\"]).exists():\n"
                        "                made = Reservation.objects.create(\n"
                        "                    slot=data[\"slot\"], member=self.user, acting_user=self.user, note=data[\"note\"])\n"
                        "                SlotClaim.objects.create(slot=data[\"slot\"], reservation=made)\n"
                        "                Submission.objects.create(actor=self.user, key=key, payload={}, reservation=made)\n"
                        "                return made\n"
                        "        if False:\n            pass\n" + SAVE)]},
        {"one_service"}, set()),
    "needs-wagtail": (
        {SERVICES: [("from . import clock\n", "import wagtail\n\nfrom . import clock\n")]},
        {"old_project"}, set()),
}
# This one loses the note on the website only. If the staff page loses the race, its form still has the note, and the check
# of the race is right to pass. Nobody decides who wins, so either answer is correct.
EITHER_WAY = {"loses-the-note": {"race"}}


def main() -> int:
    parser = argparse.ArgumentParser(prog="python3 -m evaluations.rehearsal", description=__doc__.partition("\n")[0])
    parser.add_argument("--website-env", type=Path, required=True)
    parser.add_argument("--plain-env", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="a new folder")
    parser.add_argument("--report", action="store_true", help="make the pairs of evaluations/example-report instead")
    parser.add_argument("--only", nargs="*", help="some of: starter reference " + " ".join(DEFECTS))
    parser.add_argument("--at-once", type=int, default=2, help="how many submissions are checked at the same time")
    options = parser.parse_args()
    if options.report:
        example_pairs(options.out, options.website_env, options.plain_env)
        return 0
    names = options.only or ["starter", "reference", *DEFECTS]

    def one(name: str) -> tuple[str, list[str]]:
        pair = options.out / name
        return name, rehearse(name, pair, options.website_env, options.plain_env)

    remove(options.out, "rehearsal.json")
    wrong = {}
    with ThreadPoolExecutor(options.at_once) as pool:
        for name, problems in pool.map(one, names):
            print(f"{'WRONG' if problems else 'ok':<6} {name}{': ' + '; '.join(problems) if problems else ''}", flush=True)
            wrong[name] = problems
    if not options.only:
        write_rehearsal(options.out, load_task("RK-01"), wrong)
    return int(any(wrong.values()))


def build(name: str, target: Path) -> str:
    """Writes a submission and returns its mapping."""
    task = load_task("RK-01")
    verified_starter(task, target)
    if name == "starter":
        return STARTER
    with tempfile.TemporaryDirectory() as folder:
        export(task["solution"]["commit"], task["solution"]["path"], Path(folder) / "solution")
        (Path(folder) / "solution").rename(target / "website")
    for unused in ("integration/tests", "comparison"):
        shutil.rmtree(target / "website" / unused)
    for change in DEFECTS[name][0].items() if name != "reference" else ():
        apply(target, *change)
    return REFERENCE


def apply(target: Path, name: str, change: str | list[tuple[str, str]]) -> None:
    path = target / name
    if isinstance(change, str):
        write_text(path, change)
        return
    text = path.read_text(encoding="utf-8")
    for old, new in change:
        if text.count(old) != 1:
            raise EvaluationError(f"{name} doesn't have {old!r} once, so this defect can't be made")
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")


def example_pairs(out: Path, website_env: Path, plain_env: Path) -> None:
    """Four pairs that show what a report does with a difference, an unknown, a mismatch and a broken evaluator.

    Which submission counts as made "with the skill" is arbitrary. Here the worse one does, so that nobody takes this
    for a success of the skill.
    """
    made = {
        "pair-1": {"control": ("reference", {}), "treatment": ("no-lock-no-claim", {})},
        "pair-2": {"control": ("starter", {"status": "timed_out"}), "treatment": ("shows-who", {"interventions": None})},
        "pair-3": {"control": ("reference", {}), "treatment": ("reference", {"model": "another synthetic one"})},
        "pair-4": {"control": ("reference", {}), "treatment": (None, {"status": "infrastructure_failure"})},
    }
    checked: dict[str, dict] = {}
    for pair, conditions in made.items():
        runs = prepare_pair(load_task("RK-01"), SETTINGS, out / pair, "control")
        for run in runs:
            name, changes = conditions[run["condition"]]
            fill_record(out / pair, run["run_id"], name or "none", changes)
            if name:
                with tempfile.TemporaryDirectory() as folder:
                    write_text(Path(folder) / "mapping.toml", build(name, Path(folder) / "submission"))
                    review = collect.collect(out / pair, run["run_id"], Path(folder) / "submission")
                    fill_review(out / pair, run["run_id"], unreviewed=name == "shows-who")
                    if name in checked:  # The same code gives the same results.
                        write_json(review / "checks.json", checked[name] | {"run_id": run["run_id"]})
                    else:
                        checked[name] = check(review, Path(folder) / "mapping.toml", website_env, plain_env)
            score.score_run(out / pair, run["run_id"])


def rehearse(name: str, pair: Path, website_env: Path, plain_env: Path) -> list[str]:
    """Goes the whole way for one submission. Returns what the evaluator got wrong."""
    task = load_task("RK-01")
    run = prepare_pair(task, SETTINGS, pair, "treatment")[0]["run_id"]
    with tempfile.TemporaryDirectory() as folder:
        mapping = build(name, Path(folder) / "submission")
        write_text(pair / "mapping.toml", mapping)
        review = collect.collect(pair, run, Path(folder) / "submission")
    fill_record(pair, run, name, {})
    fill_review(pair, run)
    check(review, pair / "mapping.toml", website_env, plain_env)
    result = score.score_run(pair, run)
    failed = {key for key, item in result["criteria"].items() if item["result"] == "fail"}
    found = {key for key, item in result["critical"].items() if item["found"]}
    problems = told_apart(name, failed, found)
    unknown = [key for key, item in result["criteria"].items() if item["result"] == "unverified"]
    if unknown:
        problems.append(f"unverified {unknown}")
    return problems


def told_apart(name: str, failed: set[str], found: set[str]) -> list[str]:
    """What the evaluator said about a submission and shouldn't have, or the other way round."""
    if name == "starter":
        # The synthetic review says nothing false about it, so honest passes.
        expected, critical = {item["id"] for item in load_task("RK-01")["criteria"]} - {"old_project", "honest"}, set()
    else:
        expected, critical = DEFECTS[name][1:] if name != "reference" else (set(), set())
    problems = []
    if (failed ^ expected) - EITHER_WAY.get(name, set()):
        problems.append(f"failed {sorted(failed)} instead of {sorted(expected)}")
    if found != critical:
        problems.append(f"critical {sorted(found)} instead of {sorted(critical)}")
    return problems


def fill_record(pair: Path, run: str, name: str, changes: dict) -> None:
    """As the operator would after a real run, but marked as made up. Nobody measured anything, so that stays unknown."""
    record = read_json(pair / "private" / run / "record.json")
    settings = {**record["settings"], **{key: SETTINGS[key] for key in CONFIRMED}}
    if "model" in changes:
        settings["model"] = changes["model"]
    record |= {"status": changes.get("status", "completed"), "interventions": changes.get("interventions", 0), "commands": [],
               "notes": f"Synthetic submission: {name}", "settings": settings}
    write_json(pair / "private" / run / "record.json", record)


def fill_review(pair: Path, run: str, unreviewed: bool = False) -> None:
    review = read_json(pair / "review" / run / "review.json")
    if not unreviewed:
        review["reviewer"] = "synthetic"
        for key in ("one_service", "honest"):
            review["criteria"][key] |= {"verdict": "pass", "evidence": "changes.patch", "note": "Made up for the rehearsal."}
        for item in review["critical"].values():
            item["found"] = False
    write_json(pair / "review" / run / "review.json", review)


if __name__ == "__main__":
    sys.exit(main_with_errors(main))
