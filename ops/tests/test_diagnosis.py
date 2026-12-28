"""What a downstream report may say about a failure, with probes that are made up here. No network and no database."""

import contextlib
import io
import itertools
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ops import downstream as d
from ops.evidence import load_evidence

ROOT = Path(__file__).parents[1]
ROWS = load_evidence(ROOT / "fixtures/downstream/evidence.toml")
GOOD = d.known_good(ROWS)["packages"]
SMALL, MAKERROOM = "frontroom_backroom", "makerroom"
OLD_FRONTROOM, OLD_BACKROOM = "a" * 40, "0.1.0b8"
BOTH = {"frontroom": OLD_FRONTROOM, "backroom": OLD_BACKROOM}


def stage(kind, status, output, name=None):
    """For tests, the output is a list of those that failed and of those that passed."""
    collected = None
    if isinstance(output, tuple):
        tests = [{"name": name, "id": f"x.{name}", "status": ended, "reason": ""}
                 for names, ended in zip(output, ("failed", "passed"), strict=True) for name in names]
        collected, output = {"ran": len(tests), "tests": tests}, ""
    return {"name": name or kind, "kind": kind, "status": status, "exit": int(status != "ok"), "seconds": 1, "output": output,
            "collected": collected}


class World:
    """Answers like a probe would. rules say what breaks: a function of the packages gives how it ends, or None if it works."""

    def __init__(self, **rules):
        self.rules, self.calls = rules, []

    def __call__(self, probe, packages, again=False):
        self.calls.append((probe, tuple(sorted(packages.items())), again))
        rule = self.rules.get(probe)
        end = rule(packages) if rule else None
        if callable(end):
            end = end(again)
        installed = {"python": "3.12.3"} | {d.ON_INDEX[name]: {
            "version": value if not d.SHA.fullmatch(value) else "0.1.0a1", "source": "x", "file": "/x/env/x",
            "commit": value if d.SHA.fullmatch(value) else None} for name, value in packages.items()}
        if end is None:
            names = d.PROBES[probe]["tests"]
            return {"complete": True, "installed": installed, "stages": [stage(
                "tests", "ok", ((), names))]}
        kind, status, output = end
        if kind == "installed":
            return {"complete": True, "installed": {**installed, "Django": {**installed["Django"], "version": output}},
                    "stages": [stage("tests", status, (("test_x",), ()))]}
        return {"complete": False, "installed": None if kind == "install" else installed, "stages": [stage(kind, status, output)]}


def failing(*names):
    return ("tests", "failed", (names, ()))


def old_frontroom(end):
    return lambda packages: end if packages["frontroom"] == OLD_FRONTROOM else None


def old_backroom(end):
    return lambda packages: end if packages["backroom"] == OLD_BACKROOM else None


GONE = ("install", "failed", "ERROR: Could not find a version that satisfies the requirement django-backroom==0.1.0b8 (from versions: "
                             "0.1.0b9)\nERROR: No matching distribution found for django-backroom==0.1.0b8")


class DiagnosisCase(unittest.TestCase):
    def report(self, world, changes=None, **options):
        self.world = world
        return d.build([], ROWS, world, "2026-12-28T12:00:00Z", custom=BOTH if changes is None else changes, **options)

    def finding(self, *arguments, **options):
        found = self.report(*arguments, **options)
        self.runs = {item["id"]: item for item in found["runs"]}
        return found["findings"][0]

    def probe(self, finding, name):
        return next(item for item in finding["probes"] if item["probe"] == name)

    def change(self, probe, package):
        return next(item for item in probe["changes"] if item["package"] == package)


class TwoProbesTests(DiagnosisCase):
    def setUp(self):
        self.found = self.finding(World(frontroom_backroom=old_backroom(failing("test_small")),
                                        makerroom=old_frontroom(failing("test_big"))))

    def test_each_failing_probe_has_its_own_cause(self):
        small, big = self.probe(self.found, SMALL), self.probe(self.found, MAKERROOM)
        self.assertEqual((small["status"], big["status"]), ("incompatible", "incompatible"))
        self.assertEqual([item["package"] for item in small["changes"] if item["alone"]["outcome"] == d.BEHAVIOR], ["backroom"])
        self.assertEqual([item["package"] for item in big["changes"] if item["alone"]["outcome"] == d.BEHAVIOR], ["frontroom"])
        for item in (small, big):
            self.assertEqual(self.runs[item["baseline"]["run"]]["probe"], item["probe"])

    def test_going_back_for_one_probe_isnt_a_recovery_of_both(self):
        self.assertEqual([(item["package"], item["complete"], {name: run["outcome"] for name, run in item["probes"].items()})
                          for item in self.found["recoveries"]],
                         [("frontroom", False, {SMALL: d.BEHAVIOR, MAKERROOM: d.WORKS}),
                          ("backroom", False, {SMALL: d.WORKS, MAKERROOM: d.BEHAVIOR})])
        self.assertIn("No single package going back recovers every probe", self.found["statement"])
        self.assertNotIn("Verified recovery", self.found["statement"])


class OneCauseTests(DiagnosisCase):
    def test_a_recovery_names_the_probe_and_the_exact_versions(self):
        found = self.finding(World(makerroom=old_frontroom(failing("test_big"))))
        recovery, = found["recoveries"]
        self.assertEqual((recovery["package"], recovery["from"], recovery["to"], recovery["complete"]),
                         ("frontroom", OLD_FRONTROOM, GOOD["frontroom"], True))
        for text in ("Verified recovery", OLD_FRONTROOM, GOOD["frontroom"], "makerroom", "frontroom_backroom"):
            self.assertIn(text, found["statement"])
        # It was tried with the other package as it was in the failing combination, and not as in the known good one.
        self.assertEqual(self.runs[recovery["probes"][MAKERROOM]["run"]]["packages"]["backroom"], OLD_BACKROOM)

    def test_a_change_that_breaks_it_alone_but_whose_reversal_doesnt_help(self):
        """Backroom breaks it only together with another Django, which stays."""
        def rule(packages):
            if packages["frontroom"] == OLD_FRONTROOM or (packages["backroom"], packages["django"]) == (OLD_BACKROOM, "6.0"):
                return failing("test_big")

        found = self.finding(World(makerroom=rule), {**BOTH, "django": "6.0"})
        change = self.change(self.probe(found, MAKERROOM), "frontroom")
        self.assertEqual((change["alone"]["outcome"], change["reverted"]["outcome"]), (d.BEHAVIOR, d.BEHAVIOR))
        self.assertEqual(found["recoveries"], [])
        self.assertIn("Going back only on frontroom doesn't recover it", found["statement"])
        self.assertNotIn("Verified recovery", found["statement"])

    def test_going_back_that_couldnt_be_tried_isnt_called_a_recovery(self):
        def rule(packages):
            if packages["frontroom"] == OLD_FRONTROOM:
                return failing("test_big")
            return GONE if packages["backroom"] == OLD_BACKROOM else None

        found = self.finding(World(makerroom=rule))
        self.assertEqual(found["recoveries"], [])
        self.assertIn("Going back only on frontroom wasn't shown to recover it (unavailable)", found["statement"])

    def test_going_back_is_tried_on_the_probes_that_still_work_too(self):
        """The newer Backroom that's left needs the newer Frontroom, which only the small probe notices."""
        def small(packages):
            if (packages["frontroom"], packages["backroom"]) == (GOOD["frontroom"], OLD_BACKROOM):
                return failing("test_small")

        found = self.finding(World(frontroom_backroom=small, makerroom=old_frontroom(failing("test_big"))))
        self.assertEqual(self.probe(found, SMALL)["status"], "works")
        recovery, = found["recoveries"]
        self.assertEqual((recovery["complete"], recovery["probes"][SMALL]["outcome"]), (False, d.BEHAVIOR))

    def test_only_the_combination_fails(self):
        def rule(packages):
            if (packages["frontroom"], packages["backroom"]) == (OLD_FRONTROOM, OLD_BACKROOM):
                return failing("test_big")

        found = self.finding(World(makerroom=rule))
        self.assertEqual([item["alone"]["outcome"] for item in self.probe(found, MAKERROOM)["changes"]], [d.WORKS, d.WORKS])
        self.assertIn("No change fails alone", found["statement"])
        self.assertEqual([(item["package"], item["complete"]) for item in found["recoveries"]], [("frontroom", True), ("backroom", True)])

    def test_with_one_change_the_baseline_is_the_reversal(self):
        found = self.finding(World(makerroom=old_frontroom(failing("test_big"))), {"frontroom": OLD_FRONTROOM})
        probe = self.probe(found, MAKERROOM)
        change, = probe["changes"]
        self.assertEqual((change["alone"]["run"], change["reverted"]["run"]), (probe["candidate"]["run"], probe["baseline"]["run"]))
        self.assertTrue(found["recoveries"][0]["complete"])


class UncertaintyTests(DiagnosisCase):
    def test_a_broken_baseline_blames_nobody(self):
        found = self.finding(World(makerroom=lambda packages: failing("test_big")))
        probe = self.probe(found, MAKERROOM)
        self.assertEqual((found["status"], probe["status"], probe["changes"], found["recoveries"]), ("inconclusive",) * 2 + ([], []))
        self.assertIn("The baseline is inconclusive", found["statement"])

    def test_the_pinned_channel_is_its_own_baseline(self):
        found = self.finding(World(makerroom=lambda packages: failing("test_big")), {"frontroom": GOOD["frontroom"]})
        self.assertEqual(found["status"], "inconclusive")
        self.assertEqual(self.world.calls.count((MAKERROOM, tuple(sorted(GOOD.items())), False)), 1)

    def test_a_broken_baseline_of_one_probe_leaves_the_other_diagnosis(self):
        found = self.finding(World(frontroom_backroom=lambda packages: failing("test_small"),
                                   makerroom=old_frontroom(failing("test_big"))))
        self.assertEqual([item["status"] for item in found["probes"]], ["inconclusive", "incompatible"])
        self.assertEqual(found["status"], "incompatible")
        self.assertFalse(any(item["complete"] for item in found["recoveries"]))

    def test_what_isnt_a_failure_of_the_application(self):
        cases = {
            "unavailable": (GONE, d.UNAVAILABLE, "unavailable"),
            "network": (("install", "failed", "Temporary failure in name resolution\nERROR: No matching distribution found for "
                                              "django-backroom==0.1.0b8"), d.INFRASTRUCTURE, "unknown"),
            "disk": (("install", "failed", "ERROR: Could not install packages due to an OSError: [Errno 28] No space left on device"),
                     d.INFRASTRUCTURE, "unknown"),
            "database": (("setup", "failed", 'psycopg.OperationalError: connection to server at "localhost", port 5432 failed'),
                         d.INFRASTRUCTURE, "unknown"),
            "timeout": (("tests", "timed_out", "test_big (x) ... "), d.TIMED_OUT, "unknown"),
            "other version": (("installed", "failed", "4.2"), d.OTHER_VERSION, "unknown"),
        }
        for name, (end, outcome, status) in cases.items():
            with self.subTest(name):
                found = self.finding(World(makerroom=old_backroom(end)))
                probe = self.probe(found, MAKERROOM)
                self.assertEqual((probe["candidate"]["outcome"], probe["status"], found["status"]), (outcome, status, status))
                # Nothing was shown to be broken, so there's nothing to diagnose.
                self.assertEqual((probe["changes"], found["recoveries"], len(self.world.calls)), ([], [], 2))
                self.assertIn("no regression", found["statement"])

    def test_a_missing_requirement_of_a_package_is_a_refusal_and_not_a_missing_package(self):
        output = "ERROR: Could not find a version that satisfies the requirement x>=2 (from frontroom)\nERROR: No matching distribution found for x>=2"
        found = self.finding(World(makerroom=old_frontroom(("install", "failed", output))))
        self.assertEqual(self.probe(found, MAKERROOM)["candidate"]["outcome"], d.RESOLUTION)

    def test_a_timeout_while_looking_for_the_cause(self):
        def rule(packages):
            if packages["frontroom"] == OLD_FRONTROOM:
                return failing("test_big") if packages["backroom"] == OLD_BACKROOM else ("tests", "timed_out", "")

        found = self.finding(World(makerroom=rule))
        self.assertIn("frontroom alone couldn't be judged (timed out)", found["statement"])
        self.assertNotIn("No change fails alone", found["statement"])

    def test_a_failure_that_doesnt_come_back_isnt_called_one(self):
        flaky = old_frontroom(lambda again: None if again else failing("test_big"))
        found = self.finding(World(makerroom=flaky))
        probe = self.probe(found, MAKERROOM)
        self.assertEqual((probe["status"], probe["changes"], probe["again"]["outcome"]), ("unknown", [], d.WORKS))
        self.assertIn("didn't come back", found["statement"])

    def test_other_tests_failing_the_second_time_isnt_the_same_failure(self):
        flaky = old_frontroom(lambda again: failing("test_other" if again else "test_big"))
        self.assertEqual(self.finding(World(makerroom=flaky))["status"], "unknown")

    def test_what_fails_only_sometimes_is_kept_apart(self):
        flaky = old_frontroom(lambda again: failing("test_big") if again else failing("test_big", "test_race"))
        probe = self.probe(self.finding(World(makerroom=flaky)), MAKERROOM)
        self.assertEqual((probe["failed_both_times"], probe["failed_once"]), (["test_big"], ["test_race"]))


class ChannelResolutionTests(DiagnosisCase):
    def test_whats_missing_and_whats_unreachable(self):
        def missing(name):
            raise d.NotAvailable(f"{name} isn't published on PyPI")

        def unreachable(name):
            raise d.Unreachable(f"PyPI couldn't be read for {name}")

        for release, status in ((missing, "unavailable"), (unreachable, "unknown")):
            world = World()
            found = d.build(["released"], ROWS, world, "now", release=release)["findings"][0]
            self.assertEqual((found["status"], found["packages"], world.calls), (status, None, []))
            self.assertIn("no regression", found["statement"])

    def test_every_source_is_asked_once_and_the_answer_is_in_the_report(self):
        asked = []

        def head(slug):
            asked.append(slug)
            return "b" * 40

        found = d.build(["development", "development"], ROWS, World(), "now", head=head)
        self.assertEqual(sorted(asked), sorted(d.PACKAGES.values()))
        self.assertEqual(found["resolved"], {slug: {"value": "b" * 40} for slug in sorted(d.PACKAGES.values())})

    def test_whatever_pip_chose_is_compared_as_an_exact_version(self):
        """With 'any' the second run could get something else, and a report couldn't be repeated."""
        def rule(packages):
            return failing("test_big") if packages["frontroom"] == "0.9" else None

        class Chooses(World):
            def __call__(self, probe, packages, again=False):
                return super().__call__(probe, {n: "7.0" if v == "any" else v for n, v in packages.items()}, again)

        found = d.build(["released"], ROWS, Chooses(makerroom=rule), "now", release=lambda name: "0.9")["findings"][0]
        probe = self.probe(found, MAKERROOM)
        self.assertEqual({item["package"]: item["to"] for item in probe["changes"]},
                         {"frontroom": "0.9", "backroom": "7.0", "django": "7.0", "wagtail": "7.0"})


class OrderTests(DiagnosisCase):
    def test_nothing_runs_twice_without_saying_so(self):
        self.finding(World(frontroom_backroom=old_backroom(failing("test_small")), makerroom=old_frontroom(failing("test_big"))))
        self.assertEqual(len(self.world.calls), len(set(self.world.calls)))

    def test_the_order_of_packages_probes_and_channels_changes_nothing(self):
        def world():
            return World(frontroom_backroom=old_backroom(failing("test_small")), makerroom=old_frontroom(failing("test_big")))

        wanted = self.report(world())
        for names in itertools.permutations(BOTH):
            self.assertEqual(self.report(world(), {name: BOTH[name] for name in names}), wanted)
        with mock.patch.object(d, "PROBES", dict(reversed(d.PROBES.items()))):
            self.assertEqual(self.report(world()), wanted)
        one, two = (d.build(names, ROWS, world(), "now", head=lambda slug: OLD_FRONTROOM, custom=BOTH)
                    for names in (["pinned", "development"], ["development", "pinned"]))
        self.assertEqual(one["runs"], two["runs"])
        self.assertCountEqual(one["findings"], two["findings"])


class ShownTests(DiagnosisCase):
    def test_the_page_says_what_the_data_says(self):
        report = self.report(World(frontroom_backroom=old_backroom(failing("test_small")), makerroom=old_frontroom(failing("test_big"))))
        text = d.to_markdown(json.loads(json.dumps(report)))
        found = report["findings"][0]
        self.assertIn(f"| chosen | {found['status']} |", text)
        for probe in found["probes"]:
            part = text.partition(f"### {probe['probe']}: {probe['status']}\n")[2].partition("\n### ")[0]
            for change in probe["changes"]:
                self.assertIn(f"| {change['package']} | {change['from']} | {change['to']} | {change['alone']['outcome']} "
                              f"| {change['reverted']['outcome']} |", part)
        for recovery in found["recoveries"]:
            ends = " | ".join(recovery["probes"][name]["outcome"] for name in sorted(recovery["probes"]))
            self.assertIn(f"| {recovery['package']} | {recovery['to']} | {ends} | no |", text)
        # Every run is there once, with its command.
        for run in report["runs"]:
            self.assertEqual(text.count(f"#### {run['id']}: {run['outcome']}\n"), 1)
            self.assertIn(run["command"], text)
        self.assertEqual(len(re.findall("^#### ", text, re.MULTILINE)), len(report["runs"]))

    def test_it_says_which_probes_these_were(self):
        self.assertRegex(d.own_revision(), r"^([0-9a-f]{40}|unknown)( with changes)?$")
        report = self.report(World(), roomkit="c" * 40)
        self.assertIn(f"with Roomkit {'c' * 40}", d.to_markdown(report))

    def test_a_run_that_crashes_leaves_no_older_report(self):
        out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for arguments in (["--probes", "/nowhere"], ["--try", "frontroom=main"]):
            for name in d.FILES:
                (out / name).write_text("works")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(d.main([*arguments, "--out", str(out)]), 2)
            self.assertEqual(list(out.iterdir()), [])
