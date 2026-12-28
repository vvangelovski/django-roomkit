import json
import re
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from evaluations import common, prepare, rehearse_sequence, sequence
from evaluations.common import load_task, manifest, read_json, write_json
from evaluations.rehearsal import SETTINGS
from evaluations.tests.test_prepare import Folder, has_history

TASK = load_task("RK-02")
EXAMPLE = common.ROOT / "evaluations/example-sequence"
OLD = [f"test_old_{number}" for number in range(TASK["starter"]["tests"])]
FROM_BEFORE = "test_a_form_from_before_returns_its_reservation"


class TaskTests(Folder):
    def test_every_step_names_the_checks_that_it_has(self):
        modules = sorted(path.stem for path in (TASK["folder"] / "checks").glob("test_*.py"))
        self.assertEqual(modules, [f"test_step_{n}" for n in range(1, len(TASK["steps"]) + 1)])
        for module, step in zip(modules, TASK["steps"]):
            text = (TASK["folder"] / f"checks/{module}.py").read_text()
            self.assertCountEqual(re.findall(r"def (test_\w+)\(", text), step["checks"])
            self.assertLessEqual(set(step["migration_checks"]), set(step["checks"]))

    def test_every_table_of_decisions_says_what_the_brief_wants(self):
        """The effect on existing records, who may act, boundaries, time zone, repeated forms, and the same moment."""
        for number in range(1, len(TASK["steps"]) + 1):
            text = (TASK["folder"] / f"steps/{number}.md").read_text().lower()
            for words in ("existing reservations", "manager", "time zone", "start", "sent again", "same moment"):
                self.assertIn(words, text, number)
        later = (TASK["folder"] / "FUTURE.md").read_text().split("\n## Step ")[1:]
        self.assertEqual([text[0] for text in later], ["3", "4", "5", "6"])
        for text in later:
            for words in ("existing reservations", "manager", "time zone", "boundary", "sent again", "same moment", "to check"):
                self.assertIn(words, text.lower(), text[:30])

    def test_a_changed_request_needs_a_new_revision(self):
        shutil.copytree(TASK["folder"], self.folder / "RK-02")
        with (self.folder / "RK-02/steps/2.md").open("a") as page:
            page.write("One more thing.\n")
        self.refuses("steps has changed since revision", common.verify_pins, {**TASK, "folder": self.folder / "RK-02"})

    def test_it_is_not_prepared_as_a_pair(self):
        self.refuses("evaluations.sequence", prepare.prepare_pair, TASK, SETTINGS, self.folder / "pair")
        self.refuses("evaluations.prepare", sequence.start, load_task("RK-01"), SETTINGS, self.folder / "sequence")

    def test_the_example_is_what_the_report_makes_of_it(self):
        report = read_json(EXAMPLE / "report.json")
        self.assertEqual(sequence.to_markdown(report), (EXAMPLE / "report.md").read_text())
        self.assertEqual((report["task"], report["revision"], report["synthetic"]), ("RK-02", TASK["revision"], True))
        self.assertEqual(report["first_regression"]["state"], "2")


@has_history
class SequenceTests(Folder):
    def setUp(self):
        super().setUp()
        self.out = self.folder / "sequence"
        self.handed = sequence.start(TASK, SETTINGS, self.out)
        self.workspace = self.handed / "workspace"

    def record(self, step, assisted=None, **details):
        state = sequence.record(self.out, step, self.workspace, assisted)
        path = self.out / "states" / state / "record.json"
        write_json(path, read_json(path) | {"status": "completed"} | details)
        return state

    def checked(self, state, failed=(), **parts):
        """What the container would have written. parts are those that ended in another way."""
        entry = next(item for item in read_json(self.out / "sequence.json")["states"] if item["name"] == state)
        found = {"start": OLD} | {f"step-{n}": TASK["steps"][n - 1]["checks"] for n in range(1, entry["step"] + 1)}
        write_json(self.out / "states" / state / "checks.json", {"project": entry["project"], "parts": {
            part: {"status": parts.get(part.replace("-", "_"), "completed"), "reason": "", "versions": {}, "results":
                   {} if part.replace("-", "_") in parts else
                   {name: {"status": "failed" if name in failed else "passed", "detail": ""} for name in names}}
            for part, names in found.items()}})

    def report(self, *failed, **parts):
        """Both steps, with what failed after each."""
        self.checked("start")
        for step in (1, 2):
            (self.workspace / f"new-{step}.txt").write_text("x\n")
            self.record(step)
            self.checked(str(step), failed[step - 1] if len(failed) >= step else (), **parts.get(f"after_{step}", {}))
        return sequence.build(self.out)

    # What's handed over and kept.

    def test_the_participant_gets_the_starter_and_one_request(self):
        self.assertEqual(sorted(path.name for path in self.handed.iterdir()), ["PROMPT.md", "REQUEST.md", "workspace"])
        self.assertEqual(common.tree_hash(manifest(self.workspace)), TASK["starter"]["sha256"])
        self.assertEqual((self.handed / "REQUEST.md").read_text(), (TASK["folder"] / "steps/1.md").read_text())
        text = "".join(path.read_text() for path in self.handed.glob("*.md"))
        self.assertNotIn("suspend", text.lower())
        for word in ("synthetic", "evaluat", "roomkit"):
            self.assertNotIn(word, text.lower())

    def test_nothing_is_overwritten_or_left_out(self):
        self.refuses("isn't empty", sequence.start, TASK, SETTINGS, self.out)
        self.refuses("step 1 comes next", sequence.record, self.out, 2, self.workspace)
        self.record(1)
        self.refuses("step 2 comes next", sequence.record, self.out, 1, self.workspace)
        self.record(2)
        self.refuses("2 steps that can be run", sequence.record, self.out, 3, self.workspace)

    def test_a_repair_is_kept_beside_what_it_repairs(self):
        self.refuses("what the participant left", sequence.record, self.out, 1, self.workspace, "because")
        (self.workspace / "broken.py").write_text("(\n")
        self.record(1, status="blocked")
        (self.workspace / "broken.py").write_text("()\n")
        self.assertEqual(self.record(1, "it didn't start", interventions=1), "1-assisted")
        self.refuses("what the participant left", sequence.record, self.out, 1, self.workspace, "again")
        self.record(2)
        self.assertEqual((self.out / "states/1/project/broken.py").read_text(), "(\n")
        self.checked("start")
        self.checked("1", start="crashed", step_1="crashed")
        self.checked("1-assisted")
        self.checked("2")
        report = sequence.build(self.out)
        self.assertEqual([state["builds_on_help"] for state in report["states"]], [False, True, True])
        self.assertEqual(report["blocked_at"], "1")
        self.assertEqual((len(report["states"][0]["lost"]), report["states"][2]["lost"]), (len(OLD), []))
        text = sequence.to_markdown(report)
        self.assertIn("| 2, after help |", text)
        self.assertIn("Somebody else changed the project: it didn't start", text)

    def test_a_state_that_was_changed_afterwards_is_refused(self):
        self.report()
        (self.out / "states/1/project/new-1.txt").write_text("y\n")
        self.refuses("has changed since it was recorded", sequence.build, self.out)

    def test_a_changed_old_migration_is_noticed(self):
        with (self.workspace / "bookings/migrations/0001_initial.py").open("a") as migration:
            migration.write("# x\n")
        self.record(1)
        changes = read_json(self.out / "states/1/changes.json")
        self.assertEqual(changes["changed_migrations"], ["bookings/migrations/0001_initial.py"])
        self.assertEqual((changes["lines_added"], changes["changed"]), (1, ["bookings/migrations/0001_initial.py"]))

    def test_links_are_not_followed(self):
        (self.folder / "secret").write_text("secret")
        (self.workspace / "link").symlink_to(self.folder / "secret")
        self.record(1)
        self.assertFalse((self.out / "states/1/project/link").exists())
        self.assertEqual(read_json(self.out / "states/1/changes.json")["left_out"], ["link: a link"])

    def test_it_stops_when_the_task_has_another_revision(self):
        with mock.patch.dict(TASK, {"revision": 99}), mock.patch.object(sequence, "load_task", return_value=TASK):
            self.refuses("another revision", sequence.build, self.out)

    # What the report says.

    def test_a_later_change_that_breaks_an_earlier_rule_is_found_where_it_happened(self):
        report = self.report((), (FROM_BEFORE,))
        first = report["first_regression"]
        self.assertEqual((first["state"], first["after"]), ("2", "1"))
        self.assertEqual([(item["check"], item["last_passed"]) for item in first["lost"]], [(f"step-1/{FROM_BEFORE}", "1")])
        self.assertIn("first lost in state 2", sequence.to_markdown(report))

    def test_what_was_never_right_is_not_a_loss(self):
        report = self.report((FROM_BEFORE,), (FROM_BEFORE,))
        self.assertIsNone(report["first_regression"])
        one, two = report["states"]
        self.assertEqual([item["check"] for item in one["own_failed"]], [f"step-1/{FROM_BEFORE}"])
        self.assertEqual([(item["check"], item["since"]) for item in two["inherited"]], [(f"step-1/{FROM_BEFORE}", "1")])

    def test_a_project_that_does_not_start_has_lost_everything(self):
        report = self.report(after_2={"start": "crashed", "step_1": "crashed", "step_2": "crashed"})
        two = report["states"][1]
        self.assertEqual(len(two["lost"]), len(OLD) + len(TASK["steps"][0]["checks"]))
        self.assertEqual(len(two["own_failed"]), len(TASK["steps"][1]["checks"]))
        self.assertEqual(len(two["migration_failures"]), 3)
        self.assertIn(f"{len(OLD)} checks of `start`", sequence.to_markdown(report))

    def test_what_nobody_could_check_is_unknown_and_not_lost(self):
        for end in ("timed_out", "evaluator_failure"):
            with self.subTest(end):
                shutil.rmtree(self.out)
                sequence.start(TASK, SETTINGS, self.out)
                report = self.report((), (FROM_BEFORE,), after_1={"step_1": end})
                self.assertIsNone(report["first_regression"])
                self.assertEqual(len(report["states"][0]["unknown"]), len(TASK["steps"][0]["checks"]))
                self.assertIn("nobody knows since when", report["states"][1]["unknown"][0]["detail"])
                self.assertIn("so there could be one", sequence.to_markdown(report))

    def test_a_test_that_did_not_run_is_not_a_pass(self):
        self.report()
        path = self.out / "states/2/checks.json"
        data = read_json(path)
        del data["parts"]["start"]["results"][OLD[0]]
        write_json(path, data)
        self.assertEqual([item["check"] for item in sequence.build(self.out)["states"][1]["unknown"]], [f"start/{OLD[0]}"])

    def test_nothing_is_blamed_on_somebody_if_the_start_was_red(self):
        self.report()
        self.checked("start", failed=OLD[:1])
        self.refuses("before the first request", sequence.build, self.out)

    def test_what_nobody_measured_stays_unknown(self):
        report = self.report()
        for name in sequence.MEASURES:
            self.assertIsNone(report["states"][0]["record"][name])
        self.assertIn("| 1 | 0 | 1 | +1 -0 | unknown | unknown | unknown | unknown |", sequence.to_markdown(report))
        path = self.out / "states/1/record.json"
        for name, value in (("tokens", 0), ("duration_seconds", -1), ("interventions", "none"), ("status", "fine")):
            with self.subTest(name):
                original = read_json(path)
                write_json(path, original | {name: value})
                self.refuses(name, sequence.build, self.out)
                write_json(path, original)

    def test_a_rehearsal_cannot_pass_for_a_run(self):
        report = self.report()
        self.assertTrue(report["synthetic"])
        self.assertIn("No model took part", sequence.to_markdown(report))
        path = self.out / "sequence.json"
        path.write_text(json.dumps(read_json(path) | {"settings": {**SETTINGS, "kind": "live"}}))
        report = sequence.build(self.out)
        self.assertNotIn("No model took part", sequence.to_markdown(report))
        self.assertEqual(len(report["states"][0]["problems"]), 3)  # Which model really ran is still open.


@has_history
class SyntheticTests(Folder):
    def test_the_changes_fit_the_starter(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "project"
            common.verified_starter(TASK, target)
            for step in (1, 2):
                rehearse_sequence.use_patch(target, TASK["folder"] / f"synthetic/step-{step}.patch")
            self.assertIn("def suspend(", (target / "bookings/services.py").read_text())
            self.assertEqual(len(sequence.migrations_of(TASK, target)), 3)
