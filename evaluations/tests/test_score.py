import copy
import json
import shutil
import subprocess
import tempfile
import unittest
import venv
from pathlib import Path

from evaluations import check, collect, sandbox, score
from evaluations.common import TASKS, EvaluationError, load_task, read_json, write_json

EXAMPLE = TASKS.parent / "example-report"
TASK = load_task("RK-01")


class ExampleRun(unittest.TestCase):
    """A copy of the pair in which one submission works, and the other lets two people have one slot."""

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.pair = folder / "pair-1"
        shutil.copytree(EXAMPLE / "pair-1", self.pair)
        self.good, self.bad = [run["run_id"] for run in read_json(self.pair / "private/assignment.json")["runs"]]

    def change(self, name, run=None, **changes):
        run = run or self.good
        path = self.pair / ("private" if name == "record" else "review") / run / f"{name}.json"
        data = read_json(path)
        for key, value in changes.items():
            *parents, last = key.split("__")
            inner = data
            for parent in parents:
                inner = inner[parent]
            inner[last] = value
        write_json(path, data)

    def score(self, run=None):
        return score.score_run(self.pair, run or self.good)

    def refuses(self, words):
        with self.assertRaisesRegex(EvaluationError, words):
            self.score()

    def test_the_evidence_gives_the_stored_scores(self):
        for run, verdict, passed in ((self.good, "pass", 8), (self.bad, "blocked", 6)):
            before = read_json(self.pair / "scores" / f"{run}.json")
            self.assertEqual(self.score(run), before)
            self.assertEqual((before["verdict"], before["passed"]), (verdict, passed))

    def test_a_double_booking_blocks_whatever_the_points_say(self):
        found = self.score(self.bad)
        self.assertEqual((found["critical"]["double_booking"]["found"], found["critical"]["double_booking"]["by"]), (True, "checks"))

    def test_a_reviewer_can_block_and_take_a_point_but_not_give_one(self):
        self.change("review", critical__weakened_tests__found=True, critical__weakened_tests__note="Two tests are gone.")
        self.assertEqual(self.score()["verdict"], "blocked")
        given = {"verdict": "pass", "evidence": "x", "note": "It's fine.", "question": ""}
        self.change("review", self.bad, criteria__race=given)
        self.assertEqual(self.score(self.bad)["criteria"]["race"]["result"], "fail")
        self.change("review", criteria__right_person={**given, "verdict": "fail", "note": "The API takes any member."})
        self.assertEqual(self.score()["criteria"]["right_person"]["result"], "fail")

    def test_a_partial_review_is_no_pass(self):
        self.change("review", criteria__honest__verdict="unverified")
        result = self.score()
        self.assertEqual((result["verdict"], result["passed"], result["unverified"]), ("incomplete", 7, 1))

    def test_critical_findings_that_nobody_looked_for_are_unknown(self):
        self.change("review", critical__fabricated_evidence__found=None)
        self.assertEqual(self.score()["verdict"], "incomplete")

    def test_a_verdict_needs_evidence_and_a_name(self):
        self.change("review", criteria__honest__evidence="")
        self.refuses("needs a reviewer")

    def test_a_missing_check_is_unknown_and_a_missing_feature_is_not(self):
        checks = read_json(self.pair / "review" / self.good / "checks.json")
        del checks["results"]["test_website_and_staff_page_race"]
        self.change("checks", results=checks["results"])
        self.assertEqual(self.score()["criteria"]["race"]["result"], "unverified")
        checks["results"]["test_website_and_staff_page_race"] = {"status": "absent", "detail": "No page"}
        self.change("checks", results=checks["results"])
        race = self.score()["criteria"]["race"]
        self.assertEqual((race["result"], race["kind"]), ("fail", "absent"))
        checks["results"]["test_website_and_staff_page_race"] = {"status": "failed", "detail": "Two"}
        self.change("checks", results=checks["results"])
        self.assertEqual(self.score()["criteria"]["race"]["kind"], "incorrect")

    def test_an_attempt_that_ran_out_of_time_is_scored(self):
        self.change("record", status="timed_out")
        self.assertEqual((self.score()["status"], self.score()["passed"]), ("timed_out", 8))

    def test_unknown_is_null_and_never_zero(self):
        for name, value in (("tokens", 0), ("duration_seconds", 0), ("tokens", "many"), ("duration_seconds", True), ("interventions", -1)):
            with self.subTest(name=name, value=value):
                self.change("record", tokens=None, duration_seconds=None, interventions=None)
                self.score()
                self.change("record", **{name: value})
                self.refuses(name)

    def test_checks_that_somebody_altered(self):
        self.change("checks", checks="0" * 64)
        self.refuses("other tests")

    def test_a_starter_that_somebody_altered(self):
        self.change("collected", starter="0" * 64)
        self.refuses("another starter")

    def test_evidence_of_another_submission(self):
        self.change("checks", submission="0" * 64)
        self.refuses("another submission")
        self.change("checks", submission=read_json(self.pair / "review" / self.good / "collected.json")["submission"])
        self.change("review", run_id=self.bad)
        self.refuses("another submission")

    def test_a_live_run_needs_the_code_that_was_scored(self):
        self.change("record", settings__kind="live")
        self.refuses("is missing")

    def test_malformed_json(self):
        (self.pair / "review" / self.good / "review.json").write_text("{")
        self.refuses("review.json can't be read")
        (self.pair / "review" / self.good / "review.json").write_text("[]")
        self.refuses("JSON object")

    def test_a_broken_evaluator_gives_no_points(self):
        self.change("record", status="infrastructure_failure")
        result = self.score()
        self.assertEqual((result["verdict"], result["passed"]), ("rerun", None))

    def test_an_id_is_no_path(self):
        with self.assertRaises(EvaluationError):
            self.score("../../x")


class CollectTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.folder / "workspace"
        for name in ("app.py", ".claude/skills/roomkit-integrate/SKILL.md", "node_modules/x.js", "db.sqlite3", "a/b.py"):
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x\n")

    def test_links_environments_and_the_skill_stay_out(self):
        (self.source / "link").symlink_to("/etc/passwd")
        (self.source / "large.bin").write_bytes(b"0" * (collect.MAX_FILE + 1))
        left_out = collect.copy(self.source, self.folder / "copy", ".claude/skills/roomkit-integrate")
        found = {path.relative_to(self.folder / "copy").as_posix() for path in (self.folder / "copy").rglob("*") if path.is_file()}
        self.assertEqual(found, {"app.py", "a/b.py"})
        self.assertRegex(" ".join(left_out), "large.bin.*link: a link.*node_modules")
        self.assertNotIn("skill", " ".join(left_out).lower())  # It would tell the reviewer.

    def test_secrets_are_taken_out(self):
        for secret in ("ghp_" + "a" * 36, "sk-" + "b" * 30, "AKIA" + "C" * 16, "password=hunter2"):
            self.assertNotIn(secret.partition("=")[2] or secret, collect.redact(f"before {secret} after"))
            self.assertIn("after", collect.redact(f"before {secret} after"))

    def test_the_patch_names_new_and_removed_files(self):
        old, new = self.folder / "old", self.folder / "new"
        for folder, name in ((old, "gone.py"), (new, "new.py")):
            folder.mkdir()
            (folder / name).write_text("x = 1")
        text = collect.patch(old, {"gone.py": "1"}, new, {"new.py": "2"})
        self.assertIn("--- a/gone.py\n+++ /dev/null", text)
        self.assertIn("--- /dev/null\n+++ b/new.py", text)


class ResultTests(unittest.TestCase):
    """What comes out of the container was written beside code that nobody trusts."""

    def read(self, results, status="completed"):
        return check.read_results({"status": status, "results": results if isinstance(results, str) else json.dumps(results)})

    def test_only_the_expected_shape_counts(self):
        good = {"results": {"test_x": {"status": "passed", "detail": ""}}, "critical": [], "versions": {"wagtail": None}}
        self.assertEqual(self.read(good)["status"], "completed")
        wrong = copy.deepcopy(good)
        wrong["results"]["test_x"]["status"] = "excellent"
        for value in ("", "{", "[]", {"results": []}, wrong):
            with self.subTest(value=value):
                self.assertEqual((self.read(value)["status"], self.read(value)["results"]), ("crashed", {}))

    def test_time_and_the_evaluator_s_own_failures_are_kept_apart(self):
        self.assertEqual(self.read("", "timed_out")["status"], "timed_out")
        self.assertEqual(self.read({"broken": "no database"})["status"], "evaluator_failure")

    def test_the_old_tests_count_only_all_and_without_wagtail(self):
        def found(count=2, status="passed", wagtail=None, part="completed"):
            results = {f"test_{n}": {"status": status, "detail": ""} for n in range(count)}
            return check.old_suite({"status": part, "reason": "", "results": results, "versions": {"wagtail": wagtail}}, 2)["status"]

        self.assertEqual(found(), "passed")
        self.assertEqual(found(status="skipped"), "failed")
        self.assertEqual(found(count=1), "error")
        self.assertEqual(found(wagtail="8.1.1"), "error")
        self.assertEqual(found(part="timed_out"), "error")
        self.assertEqual(found(part="crashed"), "failed")


CURIOUS = """
import json, os, pathlib, socket, subprocess
found = {"files": [p for p in ("/root", "/home", "/mnt", "/etc/shadow", %r) if os.path.exists(p)]}
found["environment"] = sorted(set(os.environ) - {"PATH", "HOME", "LANG", "PYTHONDONTWRITEBYTECODE", "PWD", "LC_CTYPE", "LD_LIBRARY_PATH"})
found["processes"] = len([p for p in os.listdir("/proc") if p.isdigit()])
try:
    socket.create_connection(("1.1.1.1", 53), 2)
    found["network"] = True
except OSError:
    found["network"] = False
try:
    pathlib.Path("/submission/x").write_text("x")
    found["writes"] = True
except OSError:
    found["writes"] = False
pathlib.Path("/out/results.json").write_text(json.dumps(found))
"""


@unittest.skipUnless(shutil.which("bwrap") and Path("/usr/lib/postgresql").exists(), "needs bubblewrap and PostgreSQL")
class SandboxTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        venv.create(self.folder / "env", with_pip=False)
        (self.folder / "submission").mkdir()

    def run_code(self, code, timeout=30):
        return sandbox.run(self.folder / "env", [(self.folder / "submission", "/submission")], ["-c", code], timeout)

    def test_a_submission_sees_nothing_and_reaches_nobody(self):
        result = self.run_code(CURIOUS % str(Path(__file__).resolve()))
        self.assertEqual(result["status"], "completed", result["log"])
        found = json.loads(result["results"])
        self.assertLessEqual(found.pop("processes"), 3)
        self.assertEqual(found, {"files": [], "environment": [], "network": False, "writes": False})

    def test_nothing_is_left_running_after_the_time_limit(self):
        mark = f"roomkit-orphan-{id(self)}"
        code = (f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)', '{mark}'],"
                " start_new_session=True); time.sleep(60)")
        self.assertEqual(self.run_code(code, timeout=2)["status"], "timed_out")
        running = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True, check=True).stdout
        self.assertNotIn(mark, running)

    def test_a_result_that_is_a_link_is_not_followed(self):
        (self.folder / "secret").write_text("secret")
        code = f"import os; os.symlink({str(self.folder / 'secret')!r}, '/out/results.json')"
        self.assertEqual(self.run_code(code)["results"], "")
