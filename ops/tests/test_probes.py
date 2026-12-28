"""The parts of the probes that need no network. They aren't in ops/, so they're loaded from their files."""

import importlib.util
import io
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

PROBES = Path(__file__).resolve().parents[2] / "compatibility/probes"


def load(name):
    spec = importlib.util.spec_from_file_location(f"probe_{name}", PROBES / name / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TwoWaysTests(unittest.TestCase):
    def setUp(self):
        self.probe = load("two_ways")
        self.lines = [f'{{"step": {number}}}' for number in range(self.probe.OBSERVED)]

    def test_the_same_is_the_same(self):
        self.assertIsNone(self.probe.compare(self.lines, [*self.lines]))

    def test_one_difference_is_shown(self):
        problem = self.probe.compare(self.lines, [*self.lines[:-1], '{"step": "other"}'])
        self.assertIn('+{"step": "other"}', problem)
        self.assertNotIn('{"step": 0}', problem)

    def test_steps_that_are_missing_in_both_arent_the_same(self):
        for one, other in ([], []), (self.lines[1:], self.lines[1:]), (self.lines, self.lines[1:]):
            self.assertIn("There should be 30", self.probe.compare(one, other))

    def test_observations_are_whole_lines(self):
        self.assertEqual(self.probe.observations(".\nOBSERVED {1}\nx OBSERVED {2}\nOBSERVED {3}\n"), ["{1}", "{3}"])


class Example(unittest.TestCase):
    """Isn't found by itself, because its names don't begin with test."""

    def good(self):
        pass

    def bad(self):
        self.fail("no")

    def broken(self):
        raise ValueError

    def left_out(self):
        self.skipTest("later")

    def partly_left_out(self):
        with self.subTest(1):
            self.skipTest("later")

    def partly_bad(self):
        for number in 1, 2:
            with self.subTest(number):
                self.assertEqual(number, 1)

    @unittest.expectedFailure
    def known(self):
        self.fail("known")


class CollectingTests(unittest.TestCase):
    """The runner that the probes give to Django, with a stand-in for Django's own."""

    def collect(self, *names, stream=None):
        class Base:
            def get_resultclass(self):
                return None

            def run_suite(self, suite, **kwargs):
                return unittest.TextTestRunner(stream or io.StringIO(), resultclass=self.get_resultclass(), verbosity=2).run(suite)

        django = {name: types.ModuleType(name) for name in ("django", "django.conf", "django.test", "django.test.utils")}
        django["django.conf"].settings = None
        django["django.test.utils"].get_runner = lambda settings: Base
        spec = importlib.util.spec_from_file_location("roomkit_tests", PROBES / "collecting/roomkit_tests.py")
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, django):
            spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"ROOMKIT_TESTS_FILE": f"{folder}/tests.json"}):
            module.Runner().run_suite(unittest.TestSuite(map(Example, names)))
            return json.loads(Path(folder, "tests.json").read_text())

    def test_how_each_test_ended(self):
        for name, expected in {"good": ["passed"], "bad": ["failed"], "broken": ["error"], "left_out": ["skipped"],
                               "partly_bad": ["failed"], "known": ["expected failure"]}.items():
            with self.subTest(name):
                found = self.collect(name)
                self.assertEqual([(item["name"], item["status"]) for item in found["tests"]], [(name, status) for status in expected])
                self.assertEqual(found["ran"], 1)

    def test_what_was_left_out_of_a_test_stays_visible(self):
        self.assertIn(("partly_left_out", "skipped"), [(item["name"], item["status"]) for item in self.collect("partly_left_out")["tests"]])

    def test_output_in_the_same_line_changes_nothing(self):
        stream = io.StringIO()
        stream.write("a line that didn't end ")
        self.assertEqual(self.collect("good", stream=stream)["tests"][0]["status"], "passed")
        self.assertNotRegex(stream.getvalue(), "(?m)^good ")
