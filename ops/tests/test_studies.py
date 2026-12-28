"""What the health report says about skills and compatibility, apart from the tests of each repository."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from ops import report as reporting
from ops.collect import compatibility
from ops.studies import StudiesError, compatibility_history, load_studies, moved, open_questions

FIXTURE = Path(__file__).parents[1] / "fixtures/mixed/evaluations"
OLD, NEW = "a" * 40, "b" * 40


class StudiesTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "evaluations"
        shutil.copytree(FIXTURE, self.folder)

    def edit(self, name, change):
        path = self.folder / name
        data = json.loads(path.read_text())
        change(data)
        path.write_text(json.dumps(data))

    def pairs(self, count, reviewer="somebody", revision=1, counts=True, name="one", kind="live", start=0):
        run = lambda i, k: {"run_id": f"run-{i}{k}", "replaced_by": None, "score": {"reviewer": reviewer}}
        path = self.folder / "results" / name / "report.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"schema": 1, "kind": kind, "pairs": [
            {"task": "EX-01", "revision": revision, "counts": counts, "runs": [run(i, "a"), run(i, "b")]}
            for i in range(start, start + count)]}))

    def task(self):
        return load_studies(self.folder)[0]

    def test_a_rehearsal_is_never_a_pair(self):
        task = self.task()
        self.assertEqual((task["pairs"], task["pairs_valid"], task["pairs_reviewed"]), (0, 0, 0))
        self.assertEqual(task["rehearsal"]["as_expected"], task["rehearsal"]["submissions"])
        self.pairs(1, kind="rehearsal")
        with self.assertRaisesRegex(StudiesError, "real"):
            self.task()

    def test_counts_what_is_valid_and_reviewed_apart(self):
        self.pairs(3)
        self.pairs(2, reviewer=None, name="two", start=3)
        self.pairs(1, counts=False, name="three", start=5)
        task = self.task()
        self.assertEqual((task["pairs"], task["pairs_valid"], task["pairs_reviewed"]), (6, 5, 3))

    def test_the_same_pair_in_two_reports_is_one(self):
        self.pairs(3)
        self.pairs(5, name="later")
        self.assertEqual(self.task()["pairs_reviewed"], 5)

    def test_pairs_of_an_older_revision_are_history(self):
        self.pairs(5, revision=0)
        task = self.task()
        self.assertEqual((task["pairs"], task["pairs_of_other_revisions"]), (0, 5))

    def test_an_older_or_failed_rehearsal_says_so(self):
        self.edit("example-report/rehearsal.json", lambda data: data.update(revision=0))
        self.assertFalse(self.task()["rehearsal"]["current"])
        self.edit("example-report/rehearsal.json", lambda data: data["submissions"][0].update(as_expected=False))
        self.assertEqual(self.task()["rehearsal"]["as_expected"], self.task()["rehearsal"]["submissions"] - 1)

    def test_damaged_evidence_is_an_error_and_not_zero_pairs(self):
        self.pairs(1)
        path = self.folder / "results/one/report.json"
        for text in ("{", "[]", '{"kind": "live"}', '{"kind": "live", "pairs": [{}]}'):
            with self.subTest(text), self.assertRaises(StudiesError):
                path.write_text(text)
                self.task()


class CurrentTests(unittest.TestCase):
    def row(self, name, sha, status="integration-verified"):
        return {"id": name, "date": "2026-01-01", "status": status, "summary": "It worked", "database": "PostgreSQL 16",
                "roomkit_commit": OLD, "revisions": {"vvangelovski/frontroom": sha}}

    def test_only_a_row_at_todays_commits_is_current(self):
        heads = {"vvangelovski/frontroom": NEW}
        rows = compatibility_history([self.row("A", OLD), self.row("B", NEW), self.row("C", NEW, "blocked")], heads)
        self.assertEqual([(row["id"], row["current"]) for row in rows], [("C", True), ("B", True), ("A", False)])

    def test_a_head_that_nobody_could_read_makes_no_row_history(self):
        row = self.row("A", OLD)
        self.assertIsNone(compatibility_history([row], {"vvangelovski/frontroom": None})[0]["current"])
        self.assertIsNone(compatibility_history([row | {"revisions": {}}], {})[0]["current"])
        found = compatibility("vvangelovski/frontroom", {"vvangelovski/frontroom": None}, [row])
        self.assertEqual((found["evidence"], found["moved_since"]), ("A", []))

    def test_a_downstream_run_ages_when_a_branch_moves(self):
        finding = {"channel": "development", "packages": {"frontroom": OLD, "backroom": NEW, "django": "5.2"}}
        heads = {"vvangelovski/frontroom": NEW, "vvangelovski/django-backroom": NEW}
        self.assertEqual(moved(finding, heads), ["frontroom"])
        self.assertIsNone(moved(finding, {}))
        self.assertEqual(moved(finding | {"channel": "pinned"}, heads), [])

    def test_what_nobody_tried_is_open(self):
        report = {"studies": [
            {"id": "EX-01", "skill": "example", "pairs_reviewed": 4, "rehearsal": None}]}
        text = "\n".join(open_questions(report))
        self.assertIn("4 of 5", text)
        self.assertIn("No downstream report", text)
        self.assertIn("rehearsal", text)
        report["studies"][0]["pairs_reviewed"] = 5
        self.assertNotIn("of 5", "\n".join(open_questions(report)))

    def test_hostile_text_stays_text(self):
        report = {"compatibility_rows": [self.row("A", OLD) | {"current": False, "summary": "a | b\n# c @x"}], "studies": [], "open_questions": []}
        lines = reporting.evidence_section(report)
        self.assertFalse(any(line.startswith("# c") or "@x" in line for line in lines))
