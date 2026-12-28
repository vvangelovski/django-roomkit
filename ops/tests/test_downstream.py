import contextlib
import io
import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ops import downstream as d
from ops import health
from ops.evidence import load_evidence

ROOT = Path(__file__).parents[1]
FIXTURE, GOLDEN = ROOT / "fixtures/downstream", ROOT / "golden/downstream"
OLDER = "61cc56bd7749c6f88cb00b47a963381d4764d732"
ROWS = load_evidence(FIXTURE / "evidence.toml")
GOOD = d.known_good(ROWS)


def stage(kind="tests", status="ok", output="", name=None, tests=None):
    """`tests` has pairs of a name and how it ended, or is None if nothing was collected."""
    collected = None if tests is None else {
        "ran": len(tests), "tests": [{"name": name, "id": f"x.{name}", "status": ended, "reason": ""} for name, ended in tests]}
    return {"name": name or kind, "kind": kind, "status": status, "exit": 0, "seconds": 1, "output": output, "collected": collected}


def result(*stages, complete=False, installed=None):
    return {"stages": list(stages), "complete": complete, "installed": installed}


class ClassifyTests(unittest.TestCase):
    def outcome(self, value, probe="frontroom_backroom", wanted=None):
        return d.classify(probe, value, wanted or {})["outcome"]

    def test_what_pip_says(self):
        cases = {
            "ERROR: ResolutionImpossible: for help visit": d.RESOLUTION,
            "ERROR: No matching distribution found for something-that-it-needs==9": d.RESOLUTION,
            "ERROR: Package 'x' requires a different Python: 3.10": d.RESOLUTION,
            "error: metadata-generation-failed": d.PACKAGING,
            "ERROR: Failed building wheel for x": d.PACKAGING,
            # Without a network, pip ends with "no matching distribution" too.
            "Temporary failure in name resolution\nERROR: No matching distribution found for x": d.INFRASTRUCTURE,
            "fatal: unable to access 'https://github.com/x/'\nsubprocess-exited-with-error": d.INFRASTRUCTURE,
            "fatal: remote error: upload-pack: not our ref 123\nerror: subprocess-exited-with-error": d.UNAVAILABLE,
            "something new": d.NO_EVIDENCE,
        }
        for output, expected in cases.items():
            with self.subTest(output):
                self.assertEqual(self.outcome(result(stage("install", "failed", output))), expected)

    def test_a_version_that_was_asked_for_and_isnt_there(self):
        output = "ERROR: No matching distribution found for django-backroom=={}"
        for version, more, expected in (("9", "", d.UNAVAILABLE), ("8", "", d.RESOLUTION), (
                "9", "\nERROR: Ignored the following versions that require a different python version: 9", d.RESOLUTION)):
            with self.subTest(version, more=more):
                self.assertEqual(self.outcome(result(stage("install", "failed", output.format(version) + more)), wanted={"backroom": "9"}), expected)

    def test_failures_after_the_installation(self):
        self.assertEqual(self.outcome(result(stage("tests", "failed", tests=[("test_x", "failed"), ("test_y", "passed")]))), d.BEHAVIOR)
        self.assertEqual(self.outcome(result(stage("tests", "failed", tests=[("test_x", "error")]))), d.BEHAVIOR)
        self.assertEqual(self.outcome(result(stage("tests", "failed", tests=[("test_x", "unexpected success")]))), d.BEHAVIOR)
        self.assertEqual(self.outcome(result(stage("tests", "failed", tests=[("setUpClass (x)", "error")]))), d.SETUP)
        # It broke before the tests were through, so the output is all there is.
        self.assertEqual(self.outcome(result(stage("tests", "failed", "FAIL: test_x (a.B.test_x)\nRan 3 tests in 1s\n"))), d.SETUP)
        self.assertEqual(self.outcome(result(stage("tests", "failed", "ImportError: no y"))), d.SETUP)
        self.assertEqual(self.outcome(result(stage("setup", "failed", "x"))), d.SETUP)
        self.assertEqual(self.outcome(result(stage("tests", "timed_out"))), d.TIMED_OUT)

    def test_a_test_database_that_somebody_else_uses_is_no_ones_mistake(self):
        """Two checks at once on one server, or one that was stopped halfway."""
        output = 'Got an error creating the test database: database "test_makerroom_integrated" already exists\nEOFError: EOF when reading a line'
        self.assertEqual(self.outcome(result(stage("tests", "failed", output))), d.INFRASTRUCTURE)
        self.assertEqual(self.outcome(result(stage("tests", "failed", 'relation "test_x" already exists'))), d.SETUP)

    def test_an_installation_alone_proves_nothing(self):
        self.assertEqual(self.outcome(None), d.NO_EVIDENCE)
        self.assertEqual(self.outcome(result(stage("install"))), d.NO_EVIDENCE)
        self.assertEqual(self.outcome(result(stage("install"), complete=True)), d.NO_EVIDENCE)

    def test_the_scenario_has_to_have_run(self):
        name = "test_both_directions"
        for tests, expected in (
            ([(name, "passed")], d.WORKS),
            ([(name, "skipped")], d.NO_EVIDENCE),
            ([(name, "expected failure")], d.NO_EVIDENCE),
            ([("test_another", "passed")], d.NO_EVIDENCE),
            ([], d.NO_EVIDENCE),
            # In a part of it, or in another class of that name.
            ([(name, "skipped"), (name, "passed")], d.NO_EVIDENCE),
            # The command said that all is well, and the tests didn't.
            ([(name, "passed"), ("test_another", "failed")], d.NO_EVIDENCE),
        ):
            with self.subTest(tests):
                self.assertEqual(self.outcome(result(stage(tests=tests), complete=True)), expected)

    def test_the_output_neither_proves_nor_hides_anything(self):
        # The second is what GitHub's runner showed: Python kept the "OK" of the migration until the tests were over.
        for output in ("", "  Applying website.0001_initial...test_both_directions (x) ... Unprocessable Entity: /\nok\n", "test_both_directions (x) ... skipped 'no'\n"):
            with self.subTest(output):
                self.assertEqual(self.outcome(result(stage(output=output, tests=[("test_both_directions", "passed")]), complete=True)), d.WORKS)
        output = "test_both_directions (x) ... ok\nRan 1 test in 1s\n\nOK\n"
        self.assertEqual(self.outcome(result(stage(output=output), complete=True)), d.NO_EVIDENCE)
        self.assertEqual(self.outcome(result({key: value for key, value in stage(output=output).items() if key != "collected"},
                                             complete=True)), d.NO_EVIDENCE)

    def test_a_result_of_another_form_is_no_evidence(self):
        for collected in ([], "x", {}, {"ran": 1}, {"ran": 1, "tests": ["x"]}, {"ran": 1, "tests": [{"name": "test_both_directions"}]}):
            with self.subTest(collected):
                self.assertEqual(self.outcome(result({**stage(), "collected": collected}, complete=True)), d.NO_EVIDENCE)

    def test_something_else_was_installed(self):
        ran = stage(tests=[("test_both_directions", "passed")])
        installed = {"frontroom": {"version": "0.1.0a1", "commit": "a" * 40}}
        for wanted, expected in ({"frontroom": "a" * 40}, d.WORKS), ({"frontroom": "b" * 40}, d.OTHER_VERSION), ({"frontroom": "any"}, d.WORKS):
            self.assertEqual(self.outcome(result(ran, complete=True, installed=installed), wanted=wanted), expected)


class OutputTests(unittest.TestCase):
    def test_what_a_run_printed_is_kept_and_an_older_one_isnt(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            (out / "output").mkdir()
            (out / "output/old.txt").write_text("old")
            answer = json.dumps(result(stage("install", "failed", "something new")))
            fake = 'import sys; open(sys.argv[sys.argv.index("--json") + 1], "w").write(' + repr(answer) + ")"
            (out / "python").write_text(f"#!{sys.executable}\n{fake}\n")
            (out / "python").chmod(0o755)
            runner = d.Runner(1, str(out / "python"), out / "output")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                    mock.patch.object(d, "Runner", return_value=runner), mock.patch.object(d.sys, "version_info", (3, 12)):
                self.assertEqual(d.main(["--channel", "pinned", "--out", str(out)]), 1)
            names = [run["id"] for run in json.loads((out / "downstream.json").read_text())["runs"]]
            self.assertEqual(sorted(path.stem for path in (out / "output").iterdir()), sorted(names))
            self.assertIn("something new", (out / "output" / f"{names[0]}.txt").read_text())


class ChannelTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(socket.socket, "connect", side_effect=AssertionError("network used")))
        self.stored = d.Stored(FIXTURE)

    def examine(self, channel="chosen", run=None, **changes):
        return d.examine(channel, GOOD, d.Runs(run or self.stored), lambda: {**GOOD["packages"], **changes})

    def test_the_known_good_pair_is_the_newest_row_that_works(self):
        self.assertEqual((GOOD["row"], GOOD["packages"]["backroom"]), ("RC-4", "0.1.0b9"))
        self.assertTrue(GOOD["packages"]["frontroom"].startswith("2dd068b"))
        table = load_evidence(ROOT.parent / "compatibility/evidence.toml")
        self.assertEqual(d.known_good(table, "RC-4")["packages"], GOOD["packages"])
        with self.assertRaises(d.DownstreamError):
            d.known_good([{**row, "status": "blocked"} for row in table])

    def test_a_release_is_a_version_and_anything_else_a_commit(self):
        row = {**ROWS[-1], "id": "X", "packages": {**ROWS[-1]["packages"], "frontroom": "0.1.0b1 from PyPI", "django-backroom": "0.1.0b9 from GitHub"}}
        packages = d.known_good([*ROWS, row])["packages"]
        self.assertEqual((packages["frontroom"], packages["backroom"]), ("0.1.0b1", row["revisions"]["vvangelovski/django-backroom"]))

    def test_an_older_row_can_be_the_baseline(self):
        newer = {**ROWS[-1], "id": "X"}
        self.assertEqual((d.known_good([*ROWS, newer])["row"], d.known_good([*ROWS, newer], "RC-4")["row"]), ("X", "RC-4"))
        with self.assertRaisesRegex(d.DownstreamError, "RC-9"):
            d.known_good(ROWS, "RC-9")

    def test_the_stored_results_match_the_golden_report(self):
        out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(d.main(["--probes", str(FIXTURE), "--out", str(out)]), 1)
        for name in ("downstream.json", "downstream.md"):
            self.assertEqual((out / name).read_text(), (GOLDEN / name).read_text())

    def test_the_one_change_that_breaks_it_is_found(self):
        found = d.examine("development", GOOD, d.Runs(self.stored),
                          lambda: d.resolve("development", GOOD, self.stored.release, self.stored.head))
        self.assertEqual(found["status"], "incompatible")
        small, makerroom = found["probes"]
        self.assertEqual((small["probe"], small["status"], small["changes"]), ("frontroom_backroom", "works", []))
        self.assertEqual({item["package"]: (item["alone"]["outcome"], item["reverted"]["outcome"]) for item in makerroom["changes"]},
                         {"frontroom": (d.BEHAVIOR, d.WORKS), "backroom": (d.WORKS, d.BEHAVIOR)})
        # Who wins the race is a matter of luck, and only one of the two people gets the error.
        self.assertEqual(makerroom["failed_once"], ["test_mr_02_backroom_and_the_website_race_for_one_slot"])
        self.assertEqual([(item["package"], item["complete"]) for item in found["recoveries"]], [("frontroom", True)])
        self.assertIn("only frontroom", found["statement"])

    def test_a_refusal_by_pip_isnt_called_a_change_in_behavior(self):
        found = self.examine(backroom="0.1.0b8")
        self.assertEqual((found["status"], found["probes"][0]["candidate"]["outcome"]), ("incompatible", d.RESOLUTION))

    def test_a_missing_release_is_no_regression_and_nothing_takes_its_place(self):
        run = mock.Mock()
        found = d.examine("released", GOOD, d.Runs(run), lambda: d.resolve("released", GOOD, self.stored.release, self.stored.head))
        self.assertEqual((found["status"], found["probes"]), ("unavailable", []))
        self.assertIn("no regression", found["statement"])
        run.assert_not_called()

    def test_an_unreachable_upstream_is_no_regression(self):
        def gone(slug):
            raise d.Unreachable(f"the head of {slug} couldn't be read")

        found = d.examine("development", GOOD, d.Runs(self.stored), lambda: d.resolve("development", GOOD, self.stored.release, gone))
        self.assertEqual(found["status"], "unknown")
        self.assertIn("no regression", found["statement"])
        offline = result(stage("install", "failed", "Could not resolve host: github.com"))
        self.assertEqual(self.examine(run=lambda *_: offline, frontroom=OLDER)["status"], "unknown")

    def test_if_the_known_good_pair_fails_too_nobody_is_blamed(self):
        broken = result(stage("setup", "failed", "OSError: disk"))
        for changes in ({}, {"frontroom": OLDER}):
            found = self.examine(run=lambda *_: broken, **changes)
            self.assertEqual(found["status"], "inconclusive")
            self.assertNotIn("is enough", found["statement"])

    def test_released_versions_come_from_the_index(self):
        packages = d.resolve("released", GOOD, lambda name: "1.0")
        self.assertEqual(packages, {"frontroom": "1.0", "backroom": "any", "django": "any", "wagtail": "any"})

    def test_invalid_input(self):
        for arguments in (["--try", "engineroom=1"], ["--try", "frontroom=main"], ["--probes", "/nowhere"]):
            with self.subTest(arguments), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(d.main([*arguments, "--out", "/nowhere/x"]), 2)


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def report(self, *arguments):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            status = health.main(["--fixture", str(ROOT / "fixtures/mixed"), *arguments, "--out", str(self.out)])
        return status

    def test_findings_have_their_own_place_and_change_nothing_else(self):
        self.report()
        before = json.loads((self.out / "report.json").read_text())
        self.assertNotIn("downstream", before)
        self.assertEqual(self.report("--downstream", str(GOLDEN / "downstream.json")), 0)
        after = json.loads((self.out / "report.json").read_text())
        found = after.pop("downstream")
        # It answers one of the open questions, and asks others.
        self.assertNotEqual(after.pop("open_questions"), before.pop("open_questions"))
        self.assertEqual(after, before)
        self.assertEqual([item["status"] for item in found["findings"]], ["works", "unavailable", "incompatible"])
        text = (self.out / "report.md").read_text()
        self.assertLess(text.index("### Combinations tried now"), text.index("## example/broken-tests"))
        self.assertIn("Verified recovery: frontroom from", text)
        # What pip put there, because a channel can leave that open.
        self.assertIn("Django 5.2.20, wagtail 8.1.1, django-backroom 0.1.0b9 at d3ed156, frontroom 0.1.0a1 at 61cc56b", text)
        self.assertIn("Green tests above answer neither", text)

    def test_a_report_that_cannot_be_used(self):
        (self.out / "bad.json").write_text('{"schema_version": 99}')
        self.assertEqual(self.report("--downstream", str(self.out / "bad.json")), 2)
