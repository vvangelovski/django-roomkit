"""The parts of the probes that need no network. They aren't in ops/, so they're loaded from their files."""

import importlib.util
import unittest
from pathlib import Path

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
