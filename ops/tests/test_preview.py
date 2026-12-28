"""What a preview of the next Django may say, with probes and sources that are made up here. No network and no database."""

import contextlib
import io
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ops import downstream as d
from ops import health
from ops import preview as p
from ops.evidence import load_evidence

ROOT = Path(__file__).parents[1]
ROWS = load_evidence(ROOT / "fixtures/downstream/evidence.toml")
GOOD = d.known_good(ROWS)["packages"]
SMALL, MAKERROOM = "frontroom_backroom", "makerroom"
HEAD, LATER = "d" * 40, "e" * 40
ENGINEROOM, FIELDROOM = "1" * 40, "2" * 40


def releases(*versions, yanked=()):
    return {version: [{"yanked": version in yanked}] for version in versions}


class Sources:
    """PyPI and Django's repository. The branch moves each time somebody asks."""

    def __init__(self, versions=("5.2.20", "6.1.4"), branches=None):
        self.versions, self.branches, self.asked = releases(*versions), branches or {"main": HEAD}, 0

    def releases(self):
        return self.versions

    def heads(self):
        self.asked += 1
        return self.branches if self.asked == 1 else {name: LATER for name in self.branches}


class World:
    """Answers like a probe would. `ends` gives, for a probe, a function of the packages and of whether it's a second run."""

    def __init__(self, version=(6, 2, 0, "alpha", 0), file="/tmp/roomkit-probe-x/env/lib/python3.12/site-packages/django/__init__.py",
                 freeze=None, warnings=None, **ends):
        self.version, self.file, self.freeze, self.warnings, self.ends, self.calls = version, file, freeze, warnings, ends, []

    def __call__(self, probe, packages, again=False):
        self.calls.append((probe, dict(packages), again))
        new = packages["django"] != GOOD["django"]
        end = self.ends[probe](packages, again) if probe in self.ends else None
        installed = {"python": "3.12.3"}
        for name, value in packages.items():
            commit = value if d.SHA.fullmatch(value) else None
            installed[d.ON_INDEX[name]] = {"version": ("6.2.dev1" if name == "django" else "0.1.0a1") if commit else value, "commit": commit,
                                             "source": "https://github.com/x/y" if commit else "package index", "file": "/x"}
        installed["Django"] |= {"file": self.file, "VERSION": list(self.version) if new else [5, 2, 20, "final", 0]}
        for name, owner, sha in ("engineroom", "two_ways", ENGINEROOM), ("django-fieldroom", "fieldroom_snapshot", FIELDROOM):
            if probe == owner:
                installed[name] = {"version": "0", "commit": sha, "source": "https://github.com/x/y", "file": "/x"}
        stages = [{"name": "resolved packages", "kind": "setup", "status": "ok", "seconds": 1,
                   "output": (self.freeze or (lambda new: "asgiref==3.14.0\nDjango==x\n"))(new)}]
        if end and end[0] == "install":
            return {"complete": False, "installed": None, "stages": [stage("install", "failed", end[1])]}
        if end and end[0] == "missing":
            return None
        names = [test for test in d.described(probe)["tests"] if not (end and end[0] == "skipped" and test == end[1])]
        tests = [{"name": name, "status": "passed"} for name in names]
        if end and end[0] == "skipped":
            tests.append({"name": end[1], "status": "skipped"})
        if end and end[0] == "failed":
            tests.append({"name": end[1], "status": "failed"})
        output = "  Applying website.0001_initial...test_both_directions (x) ... Not Found: /x\nok\n"
        last = stage("tests", "failed" if end and end[0] == "failed" else "ok", output, {"ran": len(tests), "tests": tests})
        if self.warnings:
            last["warnings"] = self.warnings(new)
        return {"complete": last["status"] == "ok", "installed": installed, "stages": [*stages, last]}


def stage(kind, status, output, collected=None):
    return {"name": kind, "kind": kind, "status": status, "exit": 0, "seconds": 1, "output": output, "collected": collected}


def with_new(*end):
    """Only the new Django ends like this."""
    return lambda packages, again: end if packages["django"] != GOOD["django"] else None


WAGTAIL_REFUSES = (
    "ERROR: Cannot install django 6.2.dev1 (from /root/.cache/pip/wheels/django.whl) and wagtail==8.1.1 because these package versions have "
    "conflicting dependencies.\n\nThe conflict is caused by:\n    The user requested django 6.2.dev1 (from /root/x.whl)\n"
    "    wagtail 8.1.1 depends on Django<6.2 and >=5.2\n\nERROR: ResolutionImpossible: for help visit https://pip.pypa.io\n")


class PreviewCase(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(socket.socket, "connect", side_effect=AssertionError("network used")))

    def report(self, world=None, asked="latest", sources=None, **options):
        self.world, self.sources = world or World(), sources or Sources()
        return p.build(asked, ROWS, self.world, "2026-12-28T12:00:00Z", releases=self.sources.releases, heads=self.sources.heads, **options)

    def finding(self, *arguments, **options):
        self.found = self.report(*arguments, **options)
        self.runs = {run["id"]: run for run in self.found["runs"]}
        return self.found["findings"][0]


class SourceTests(PreviewCase):
    def test_the_newest_prerelease_comes_before_the_branch(self):
        sources = Sources(("6.1.4", "6.2a1", "6.2b1", "6.2rc1", "6.3a1"))
        report = self.report(sources=sources)
        self.assertEqual((report["source"]["value"], report["source"]["from"], sources.asked), ("6.2rc1", "PyPI", 0))
        self.assertEqual(p.newest_prerelease(releases("6.2a2", "6.2a10", "6.2b1", yanked=("6.2b1",))), "6.2a10")

    def test_without_one_the_branch_is_looked_up_once_and_stays_what_it_was(self):
        finding = self.finding()
        self.assertEqual((self.found["source"]["value"], self.found["source"]["from"], self.sources.asked), (HEAD, "django/django main", 1))
        self.assertEqual({packages["django"] for _, packages, _ in self.world.calls}, {GOOD["django"], HEAD})
        self.assertEqual((finding["status"], finding["packages"]), ("works", {**GOOD, "django": HEAD}))

    def test_the_branch_of_the_series_comes_before_main(self):
        report = self.report(sources=Sources(branches={"main": LATER, "stable/6.2.x": HEAD}))
        self.assertEqual((report["source"]["value"], report["source"]["from"]), (HEAD, "django/django stable/6.2.x"))

    def test_an_explicit_choice_asks_nobody(self):
        for asked in (HEAD, "6.2b1"):
            with self.subTest(asked):
                self.assertEqual(self.report(asked=asked)["source"]["value"], asked)
                self.assertEqual(self.sources.asked, 0)

    def test_anything_else_isnt_a_choice(self):
        for asked in ("6.1.4", "6.2", "6.2.1", "6.3a1", "main", "a" * 39, "https://example.com/x", "6.2a1; rm -rf /", "--pre", ""):
            with self.subTest(asked), self.assertRaises(d.DownstreamError):
                self.report(asked=asked)

    def test_once_the_series_is_released_there_is_nothing_to_preview(self):
        for versions in (("6.2rc1", "6.2"), ("6.2.1",)):
            finding = self.finding(sources=Sources(versions))
            self.assertEqual((finding["status"], self.world.calls), ("unavailable", []))
            self.assertIn("--try django=", finding["statement"])

    def test_a_source_that_doesnt_answer_is_no_regression(self):
        def unreachable():
            raise d.Unreachable("PyPI couldn't be read for Django")

        report = p.build("latest", ROWS, World(), "now", releases=unreachable, heads=dict)
        self.assertEqual((report["findings"][0]["status"], report["source"]["value"]), ("unknown", None))
        self.assertIn("no regression", report["findings"][0]["statement"])

    def test_a_prerelease_that_isnt_there(self):
        gone = "ERROR: Could not find a version that satisfies the requirement Django==6.2b1\nERROR: No matching distribution found for Django==6.2b1"
        finding = self.finding(World(**{name: with_new("install", gone) for name in (SMALL, MAKERROOM)}), "6.2b1")
        self.assertEqual((finding["status"], finding["probes"][0]["candidate"]["outcome"]), ("unavailable", d.UNAVAILABLE))


class InstalledTests(PreviewCase):
    def test_another_series_is_never_a_pass(self):
        finding = self.finding(World(version=(6, 3, 0, "alpha", 0)))
        self.assertEqual((finding["status"], finding["probes"][0]["candidate"]["outcome"]), ("unknown", d.OTHER_VERSION))
        self.assertIn("6.3", finding["statement"])

    def test_a_released_django_in_its_place_is_never_a_pass(self):
        class Falls(World):
            def __call__(self, probe, packages, again=False):
                result = super().__call__(probe, packages, again)
                if packages["django"] != GOOD["django"]:
                    result["installed"]["Django"] |= {"version": "6.1.4", "commit": None, "VERSION": [6, 1, 4, "final", 0]}
                return result

        for asked in (HEAD, "6.2a1"):
            with self.subTest(asked):
                self.assertEqual(self.finding(Falls(), asked)["probes"][0]["candidate"]["outcome"], d.OTHER_VERSION)

    def test_a_django_from_elsewhere_on_the_computer_is_never_a_pass(self):
        finding = self.finding(World(file="/home/ana/django/django/__init__.py"))
        self.assertEqual(finding["probes"][0]["candidate"]["outcome"], d.OTHER_VERSION)
        self.assertNotIn("ana", json.dumps(self.found))

    def test_a_probe_that_doesnt_say_what_it_imported_is_no_evidence(self):
        class Silent(World):
            def __call__(self, *arguments):
                result = super().__call__(*arguments)
                del result["installed"]["Django"]["VERSION"]
                return result

        self.assertEqual(self.finding(Silent())["status"], "unknown")


class DiagnosisTests(PreviewCase):
    def test_the_control_runs_first_and_only_django_changes(self):
        finding = self.finding()
        self.assertEqual([(probe, packages["django"]) for probe, packages, _ in self.world.calls],
                         [(SMALL, GOOD["django"]), (SMALL, HEAD), (MAKERROOM, GOOD["django"]), (MAKERROOM, HEAD)])
        self.assertEqual(finding["changed"], {"django": {"from": GOOD["django"], "to": HEAD}})
        self.assertEqual([item["baseline"]["outcome"] for item in finding["probes"]], [d.WORKS, d.WORKS])

    def test_wagtail_that_excludes_it_is_named_with_its_limit(self):
        finding = self.finding(World(**{name: with_new("install", WAGTAIL_REFUSES) for name in (SMALL, MAKERROOM)}))
        self.assertEqual((finding["status"], finding["blocked_by"]), ("blocked", [
            {"package": "wagtail", "version": "8.1.1", "constraint": "Django<6.2 and >=5.2"}]))
        self.assertIn("wagtail 8.1.1 asks for Django<6.2 and >=5.2", finding["statement"])
        self.assertNotIn("/root", json.dumps(self.found))
        self.assertNotIn("..", finding["statement"])

    def test_with_another_wagtail_the_limit_can_be_about_wagtail(self):
        self.assertEqual(p.blockers("Collecting x\n  x 1 depends on y\nThe conflict is caused by:\n    The user requested wagtail==6.0\n"
                                    "    frontroom 0.1.0b1 depends on wagtail>=8.1\n"),
                         [{"package": "frontroom", "version": "0.1.0b1", "constraint": "wagtail>=8.1"}])

    def test_without_the_reason_of_pip_nobody_is_named(self):
        finding = self.finding(World(makerroom=with_new("install", WAGTAIL_REFUSES.replace("depends on", "has something against"))))
        self.assertEqual((finding["status"], finding["blocked_by"]), ("blocked", []))
        self.assertIn("conflicting dependencies. Nothing is known", finding["statement"])

    def test_a_package_that_cant_be_built_isnt_called_a_regression(self):
        finding = self.finding(World(makerroom=with_new("install", "error: metadata-generation-failed")))
        self.assertEqual((finding["status"], finding["recoveries"]), ("install failed", []))
        self.assertNotIn("regression:", finding["statement"])

    def test_a_missing_or_skipped_required_test_is_no_pass(self):
        for end in (("skipped", "test_both_directions"), ("missing",)):
            with self.subTest(end):
                finding = self.finding(World(frontroom_backroom=with_new(*end)))
                self.assertEqual((finding["status"], finding["probes"][0]["candidate"]["outcome"]), ("unknown", d.NO_EVIDENCE))

    def test_output_joined_to_that_of_a_migration_hides_nothing(self):
        self.assertEqual(self.finding()["status"], "works")  # World prints it that way each time.

    def test_a_control_that_fails_blames_nobody(self):
        finding = self.finding(World(makerroom=lambda packages, again: ("failed", "test_x")))
        self.assertEqual(finding["status"], "inconclusive")
        self.assertNotIn("is enough", finding["statement"])

    def test_a_pass_beside_a_control_that_fails_is_inconclusive_too(self):
        finding = self.finding(World(makerroom=lambda packages, again: ("failed", "test_x") if packages == GOOD else None))
        self.assertEqual((finding["status"], finding["probes"][0]["status"]), ("inconclusive", "works"))

    def test_a_failure_that_comes_back_is_a_regression_and_going_back_is_run_anew(self):
        finding = self.finding(World(makerroom=with_new("failed", "test_x")))
        self.assertEqual((finding["status"], finding["probes"][1]["failed_both_times"]), ("regression", ["test_x"]))
        recovery, = finding["recoveries"]
        self.assertEqual((recovery["package"], recovery["from"], recovery["to"], recovery["complete"]), ("django", HEAD, GOOD["django"], True))
        # After the failure, and not the control that ran before it.
        self.assertEqual(self.world.calls[-2:], [(SMALL, GOOD, True), (MAKERROOM, GOOD, True)])
        self.assertTrue(all(run["run"].endswith("-again") for run in recovery["probes"].values()))
        self.assertIn("Verified recovery", finding["statement"])

    def test_going_back_that_fails_is_no_recovery(self):
        world = World(makerroom=lambda packages, again: ("failed", "test_x") if packages != GOOD or again else None)
        finding = self.finding(world)
        self.assertFalse(finding["recoveries"][0]["complete"])
        self.assertNotIn("Verified recovery", finding["statement"])

    def test_a_failure_that_doesnt_come_back_isnt_one(self):
        flaky = World(makerroom=lambda packages, again: ("failed", "test_x") if packages != GOOD and not again else None)
        self.assertEqual(self.finding(flaky)["status"], "unknown")

    def test_other_packages_that_moved_along_are_named(self):
        finding = self.finding(World(freeze=lambda new: f"asgiref=={'3.15' if new else '3.14.0'}\nDjango==x\npip-only @ git+https://x\n",
                                     makerroom=with_new("failed", "test_x")))
        self.assertEqual(finding["moved_along"][MAKERROOM], ["asgiref 3.14.0 to 3.15"])
        self.assertIn("so Django alone wasn't shown to be the reason", finding["statement"])

    def test_another_wagtail_is_a_finding_of_its_own(self):
        report = self.report(World(makerroom=with_new("failed", "test_x")), wagtail="8.2")
        primary, exploratory = report["findings"]
        self.assertEqual((primary["name"], exploratory["name"], set(exploratory["changed"])), ("primary", "exploratory", {"django", "wagtail"}))
        self.assertEqual(primary["packages"]["wagtail"], GOOD["wagtail"])
        self.assertIn("Django and Wagtail both changed", exploratory["statement"])
        with self.assertRaises(d.DownstreamError):
            self.report(wagtail="main")


class MoreProbesTests(PreviewCase):
    def test_engineroom_and_fieldroom_run_if_they_have_a_commit(self):
        finding = self.finding(more={"engineroom": ENGINEROOM, "fieldroom": FIELDROOM})
        self.assertEqual([item["probe"] for item in finding["probes"]], [SMALL, MAKERROOM, "two_ways", "fieldroom_snapshot"])
        commands = {run["probe"]: run["command"] for run in self.found["runs"]}
        self.assertIn(f"--engineroom {ENGINEROOM}", commands["two_ways"])
        self.assertIn(f"--fieldroom {FIELDROOM} --details --django", commands["fieldroom_snapshot"])
        self.assertNotIn("--wagtail", commands["fieldroom_snapshot"])

    def test_what_wasnt_tried_is_in_the_report(self):
        report = self.report()
        for name in ("Engineroom", "Fieldroom"):
            self.assertTrue(any(name in text for text in report["not_covered"]))
        report = self.report(more={"engineroom": ENGINEROOM})
        self.assertFalse(any("Engineroom wasn't" in text for text in report["not_covered"]))

    def test_another_commit_of_them_is_no_pass(self):
        finding = self.finding(more={"engineroom": LATER})
        self.assertEqual(finding["probes"][-1]["candidate"]["outcome"], d.OTHER_VERSION)

    def test_they_dont_belong_to_the_stable_channels(self):
        self.assertEqual(sorted(d.PROBES), [SMALL, MAKERROOM])


def warning(message, name="RemovedInDjango2029Warning", package="wagtail", file="wagtail/x.py", line=1, count=1):
    return {"class": name, "package": package, "file": file, "line": line, "message": message, "count": count}


class WarningsTests(PreviewCase):
    def test_new_ones_are_kept_apart_from_old_ones(self):
        def given(new):
            old = warning("x() is deprecated and goes in Django 7.0", "RemovedInDjango70Warning")
            renamed = warning("x() is deprecated and goes in Django 2028", "RemovedInDjango2028Warning", line=9)
            return [renamed, warning("cached_property", line=5), warning("cached_property", line=7, count=2)] if new else [old, warning("gone")]

        found = self.finding(World(warnings=given))["warnings"][SMALL]
        self.assertEqual([(item["message"], item["first"], item["places"], item["times"]) for item in found["only_preview"]],
                         [("cached_property", "wagtail/x.py:5", 2, 3)])
        self.assertEqual([item["class"] for item in found["both"]], ["RemovedInDjango2028Warning"])
        self.assertEqual([item["message"] for item in found["only_control"]], ["gone"])

    def test_they_never_change_the_result_and_the_report_stays_short(self):
        finding = self.finding(World(warnings=lambda new: [warning(f"old {number}") for number in range(500)] if new else []))
        found = finding["warnings"][SMALL]
        self.assertEqual((finding["status"], len(found["only_preview"]), found["kinds"]),
                         ("works", p.MOST_WARNINGS, {"only_preview": 500, "both": 0, "only_control": 0}))
        self.assertIn(f"{500 - p.MOST_WARNINGS} left out here", p.to_markdown(self.found))

    def test_not_collected_isnt_none(self):
        self.assertIsNone(self.finding()["warnings"][SMALL])
        self.assertIn("weren't collected", p.to_markdown(self.found))


class RedactingTests(unittest.TestCase):
    def test_paths_and_credentials(self):
        text = p.redact("from /home/ana/x/y.whl and /tmp/roomkit-probe-1/env/lib/a.py at https://me:secret@example.com/x "
                        "token ghp_abcdefghijklmnopqrstuvwxyz0123456789 PGPASSWORD=hunter2 /Users/ana/z File \"/root/.cache/pip/q\"")
        for private in ("ana", "secret", "ghp_", "hunter2", "/root", "/tmp"):
            self.assertNotIn(private, text)
        for useful in ("y.whl", "env/lib/a.py", "example.com/x"):
            self.assertIn(useful, text)


class CommandTests(PreviewCase):
    def setUp(self):
        super().setUp()
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def run_command(self, *arguments, world=None):
        world = world or World()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                mock.patch.object(p, "Runner", return_value=world), mock.patch.object(p.sys, "version_info", (3, 12)):
            return p.main([*arguments, "--baseline", "RC-4", "--out", str(self.out)])

    def test_an_older_report_never_stays(self):
        for name in p.FILES:
            (self.out / name).write_text("works, long ago")
        self.assertEqual(self.run_command("--django", "main"), 2)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_a_failed_preview_leaves_a_stable_report_alone(self):
        for name in (*d.FILES, "output/a.txt"):
            (self.out / name).parent.mkdir(exist_ok=True)
            (self.out / name).write_text("stable")
        self.assertEqual(self.run_command("--django", HEAD, world=World(makerroom=with_new("failed", "test_x"))), 1)
        for name in (*d.FILES, "output/a.txt"):
            self.assertEqual((self.out / name).read_text(), "stable")
        self.assertEqual(json.loads((self.out / "preview.json").read_text())["findings"][0]["status"], "regression")

    def test_exit_status(self):
        self.assertEqual(self.run_command("--django", HEAD), 0)
        blocked = World(**{name: with_new("install", WAGTAIL_REFUSES) for name in (SMALL, MAKERROOM)})
        self.assertEqual(self.run_command("--django", HEAD, world=blocked), 1)
        self.assertEqual(self.run_command("--django", HEAD, "--engineroom", "main"), 2)

    def test_what_a_run_printed_is_kept_without_private_paths(self):
        self.run_command("--django", HEAD, world=World(makerroom=with_new("install", "something new in /home/ana/x")))
        text = "".join(path.read_text() for path in (self.out / p.OUTPUT).iterdir())
        self.assertIn("something new in", text)
        self.assertNotIn("ana", text)

    def test_the_command_to_repeat_it_has_the_exact_django(self):
        report = self.report(more={"engineroom": ENGINEROOM}, baseline="RC-4")
        self.assertTrue(report["command"].endswith(f"python3.12 -m ops.preview --django {HEAD} --baseline RC-4 --engineroom {ENGINEROOM} "
                                                   "--out build/preview"))
        self.assertIn(report["command"], p.to_markdown(report))


class GoldenTests(PreviewCase):
    """A made-up failure of Django's branch, from the stored results in ops/fixtures/preview."""

    def test_the_stored_results_match_the_golden_reports(self):
        out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        golden = ROOT / "golden"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(p.main(["--probes", str(ROOT / "fixtures/preview"), "--out", str(out)]), 1)
            self.assertEqual(health.main(["--fixture", str(ROOT / "fixtures/mixed"), "--downstream", str(golden / "downstream/downstream.json"),
                                          "--preview", str(out / "preview.json"), "--out", str(out)]), 0)
        for name, folder in (("preview.json", "preview"), ("preview.md", "preview"), ("report.json", "with-preview"), ("report.md", "with-preview")):
            with self.subTest(name):
                self.assertEqual((out / name).read_text(), (golden / folder / name).read_text())


class HealthTests(PreviewCase):
    def setUp(self):
        super().setUp()
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def health(self, *arguments):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            status = health.main(["--fixture", str(ROOT / "fixtures/mixed"), *arguments, "--out", str(self.out)])
        return json.loads((self.out / "report.json").read_text()) if status == 0 else status

    def give(self, world=None, observed_at="2026-12-28T12:00:00Z", **changes):
        report = {**self.report(world), "observed_at": observed_at, **changes}
        (self.out / "preview.json").write_text(json.dumps(report))
        return "--preview", str(self.out / "preview.json")

    def test_a_working_stable_check_beside_a_failed_preview(self):
        stable = d.build(["pinned"], ROWS, d.Stored(ROOT / "fixtures/downstream"), "2026-12-28T12:00:00Z")
        (self.out / "downstream.json").write_text(json.dumps(stable))
        report = self.health("--downstream", str(self.out / "downstream.json"), *self.give(World(makerroom=with_new("failed", "test_x"))))
        self.assertEqual([item["status"] for item in report["downstream"]["findings"]], ["works"])
        self.assertEqual([item["status"] for item in report["preview"]["findings"]], ["regression"])
        text = (self.out / "report.md").read_text()
        self.assertLess(text.index("### Combinations tried now"), text.index("### Django 6.2, before its release"))
        self.assertIn("doesn't change what is said about released versions", text)

    def test_no_preview_is_a_question_and_no_result(self):
        report = self.health()
        self.assertNotIn("preview", report)
        self.assertTrue(any("next Django" in text for text in report["open_questions"]))

    def test_an_old_one_is_history(self):
        """The time that counts is that of the health report, and the fixture's is January 2026."""
        self.assertEqual(self.health(*self.give())["preview"]["stale"], [])
        found = self.health(*self.give(observed_at="2025-10-01T00:00:00Z"))
        self.assertIn("days old", found["preview"]["stale"][0])
        self.assertTrue(any("still" in text for text in found["open_questions"]))

    def test_one_that_cannot_be_used(self):
        for changes in ({"schema_version": 99}, {"kind": "downstream"}, {"findings": [{}]}):
            with self.subTest(changes):
                self.assertEqual(self.health(*self.give(**changes)), 2)


if __name__ == "__main__":
    unittest.main()
