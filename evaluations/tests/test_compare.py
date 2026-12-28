import json
import shutil
import tempfile
import unittest
from pathlib import Path

from evaluations.common import EvaluationError, load_task, read_json, write_json
from evaluations.compare import GROUPS, by_criterion, by_group, compare, conclude, interval, to_markdown
from evaluations.tests.test_score import EXAMPLE


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def pair(self, name, source="pair-1", ids="a", kind="rehearsal", swap=False, run=None):
        """A copy with IDs of its own. `run` changes the score and the record of each run."""
        target = self.folder / name
        text = {}
        old = [item["run_id"] for item in read_json(EXAMPLE / source / "private/assignment.json")["runs"]]
        for path in (EXAMPLE / source).rglob("*.json"):
            relative, content = path.relative_to(EXAMPLE / source).as_posix(), path.read_text()
            for number, run_id in enumerate(old):
                new = f"run-{ids * 9}{number}"
                relative, content = relative.replace(run_id, new), content.replace(run_id, new)
            text[relative] = content.replace('"kind": "rehearsal"', f'"kind": "{kind}"')
        for relative, content in text.items():
            data = json.loads(content)
            if relative == "private/assignment.json" and swap:
                a, b = data["runs"]
                a["condition"], b["condition"] = b["condition"], a["condition"]
                a["files"], b["files"] = b["files"], a["files"]
            if relative.startswith("scores/"):
                data["copied_solution"] = kind != "live" and data.get("copied_solution")
            for change in run or ():
                change(relative, data)
            write_json(target / relative, data)
        return target

    def reasons(self, *folders, number=0):
        return "; ".join(compare(list(folders))["pairs"][number]["reasons"])

    def test_the_example_report_comes_from_its_evidence(self):
        report = compare(sorted(EXAMPLE.glob("pair-*")))
        self.assertEqual(report, read_json(EXAMPLE / "report.json"))
        self.assertEqual(to_markdown(report), (EXAMPLE / "report.md").read_text())

    def test_a_rehearsal_says_so_everywhere(self):
        report = compare([self.pair("one")])
        text = to_markdown(report)
        self.assertTrue(report["synthetic"])
        self.assertIn("synthetic", report["title"].lower())
        self.assertIn("synthetic", text.splitlines()[0])
        self.assertIn("No model took part", text)
        self.assertIn("nothing to conclude", report["conclusion"])

    def test_rehearsals_and_live_runs_do_not_mix(self):
        with self.assertRaisesRegex(EvaluationError, "can't be in one report"):
            compare([self.pair("one"), self.pair("two", ids="b", kind="live")])

    def test_every_attempt_is_shown_also_the_failed_ones(self):
        report = compare(sorted(EXAMPLE.glob("pair-*")))
        text = to_markdown(report)
        shown = [run["run_id"] for pair in report["pairs"] for run in pair["runs"]]
        self.assertEqual(len(shown), 8)
        for run_id in shown:
            self.assertIn(run_id, text)
        for words in ("timed out", "infrastructure failure", "doesn't count", "another model"):
            self.assertIn(words, text)

    def test_missing_measurements_are_unknown(self):
        report = compare([self.pair("one")])
        self.assertIsNone(report["pairs"][0]["difference"]["tokens"])
        self.assertEqual(report["summary"]["differences"]["tokens"]["unknown"], 1)
        self.assertIn("tokens unknown", to_markdown(report))

    def test_the_same_run_twice(self):
        one = self.pair("one")
        shutil.copytree(one, self.folder / "again")
        report = compare([one, self.folder / "again"])
        self.assertEqual([pair["counts"] for pair in report["pairs"]], [False, False])
        self.assertIn("more than once", report["pairs"][0]["reasons"][0])

    def test_a_model_that_nobody_confirmed(self):
        def forget(name, data):
            if name.endswith("0/record.json"):
                data["settings"]["model"] = None

        self.assertIn("nobody wrote down which model", self.reasons(self.pair("one", run=[forget])))

    def test_another_starter(self):
        def alter(name, data):
            if name == "private/assignment.json":
                data["runs"][1]["files"]["bookings/services.py"] = "0" * 64

        self.assertIn("more than the skill", self.reasons(self.pair("one", run=[alter])))

    def test_other_checks(self):
        def alter(name, data):
            if name.startswith("scores/") and name.endswith("1.json"):
                data["checks"] = "0" * 64

        self.assertIn("different tests", self.reasons(self.pair("one", run=[alter])))

    def test_a_solution_that_was_copied_does_not_count_in_a_live_run(self):
        def copied(name, data):
            if name.startswith("scores/"):
                data["copied_solution"] = True

        self.assertIn("finished example", self.reasons(self.pair("one", kind="live", run=[copied])))

    def test_a_pair_with_other_settings_than_the_rest(self):
        def slower(name, data):
            if name.startswith("private/"):
                data["settings"]["time_limit_minutes"] = 9

        self.assertIn("differ from those of the first", self.reasons(self.pair("one"), self.pair("two", ids="b", run=[slower]), number=1))

    def live(self, count, swapped=0, run=None):
        return compare([self.pair(f"pair-{n}", ids="abcdef0123"[n], kind="live", swap=n < swapped, run=run) for n in range(count)])

    def test_few_pairs_have_no_winner(self):
        self.assertIn("at least 5 are needed", self.live(4, 4)["conclusion"])

    def test_five_that_agree_are_still_no_proof(self):
        report = self.live(5, 5)
        self.assertEqual((report["summary"]["better"]["with"], report["summary"]["sign_test"]), (5, 0.0625))
        self.assertIn("No winner", report["conclusion"])

    def test_eight_that_agree_are_said_with_their_limits(self):
        self.assertIn("8 of 8 pairs. That's for this task", self.live(8, 8)["conclusion"])
        self.assertIn("No winner", self.live(8, 6)["conclusion"])

    def test_ties_decide_nothing(self):
        def equal(name, data):
            if name.startswith("scores/"):
                data["passed"], data["failed"] = 8, 0

        report = self.live(6, run=[equal])
        self.assertEqual((report["summary"]["better"]["tie"], report["summary"]["sign_test"]), (6, None))
        self.assertIn("No winner", report["conclusion"])

    def test_unverified_criteria_could_go_either_way(self):
        def unsure(name, data):
            if name.startswith("scores/") and data["passed"] == 6:
                data["failed"], data["unverified"] = 0, 2

        report = self.live(8, 8, run=[unsure])
        found = report["pairs"][0]["difference"]
        self.assertEqual((found["passed_at_least"], found["passed_at_most"], found["better"]), (0, 2, "undetermined"))
        self.assertIn("nobody could verify", report["conclusion"])

    def test_more_points_with_more_critical_findings_win_nothing(self):
        def worse(name, data):
            if name.startswith("scores/"):
                data["critical"]["disclosure"]["found"] = data["passed"] == 8
                data["critical"]["double_booking"]["found"] = False

        self.assertIn("more critical findings", self.live(8, 8, run=[worse])["conclusion"])


class GroupTests(unittest.TestCase):
    def test_each_criterion_of_the_task_is_in_one_group(self):
        members = [key for group in GROUPS["RK-01"].values() for key in group]
        self.assertEqual(sorted(members), sorted(item["id"] for item in load_task("RK-01")["criteria"]))

    def pair(self, control=(), treatment=(), unknown=()):
        """The criteria that failed in each run, and those that nobody could verify with the skill."""
        def score(failed, unverified):
            criteria = {item["id"]: {"title": item["title"], "result": "fail" if item["id"] in failed else
                                     "unverified" if item["id"] in unverified else "pass"} for item in load_task("RK-01")["criteria"]}
            return {"criteria": criteria}
        return {"task": "RK-01", "runs": [
            {"condition": "control", "replaced_by": None, "score": score(control, ())},
            {"condition": "treatment", "replaced_by": None, "score": score(treatment, unknown)}]}

    def test_following_the_advice_isnt_a_better_application(self):
        groups = by_group([self.pair(control={"one_service", "losing_well"}) for _ in range(5)])
        self.assertEqual(groups["advice"]["better"], {"with": 5, "without": 0, "tie": 0, "undetermined": 0})
        self.assertEqual(groups["advice"]["sign_test"], 0.0625)
        self.assertEqual(groups["application"]["better"]["tie"], 5)
        self.assertIsNone(groups["application"]["sign_test"])

    def test_points_for_advice_alone_name_no_winner(self):
        better = {"with": 6, "without": 0, "tie": 0, "undetermined": 0}
        summary = {"pairs": 6, "better": better, "sign_test": 0.03, "runs_with_critical_findings": {"control": 0, "treatment": 0},
                   "groups": {"application": {"better": better}}}
        self.assertIn("More criteria held with", conclude("live", summary))
        summary["groups"]["application"] = {"better": better | {"with": 0, "tie": 6}}
        self.assertIn("No winner", conclude("live", summary))

    def test_raw_counts_keep_what_nobody_verified(self):
        found = by_criterion([self.pair(control={"race"}), self.pair(treatment={"race"}), self.pair(unknown={"race"}),
                              self.pair(control={"race"}, treatment={"race"}), self.pair()])["race"]
        self.assertEqual(found, {"title": "Race", "with_only": 1, "without_only": 1, "both": 1, "neither": 1, "unknown": 1})
        self.assertEqual(by_group([self.pair(unknown={"race"})])["application"]["better"]["undetermined"], 1)

    def test_five_that_agree_still_leave_half_open(self):
        self.assertEqual(interval(5, 5), [0.478, 1.0])
        self.assertEqual(interval(0, 5), [0.0, 0.522])
        self.assertEqual(interval(3, 5), [0.147, 0.947])
