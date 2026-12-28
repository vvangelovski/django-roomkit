"""The parts of the probes that need no network. They aren't in ops/, so they're loaded from their files."""

import importlib.util
import io
import json
import os
import subprocess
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


class RequirementTests(unittest.TestCase):
    def setUp(self):
        load("two_ways")  # It puts the folder of stages.py on the path.
        self.stages = sys.modules["stages"]

    def test_django_can_be_a_commit_of_its_own_repository_and_nothing_else(self):
        options = types.SimpleNamespace(frontroom="any", backroom="any", wagtail="8.1.1", django="a" * 40)
        self.assertEqual(self.stages.requirements(options)["Django"], f"Django @ git+https://github.com/django/django@{'a' * 40}")
        for value in ("main", "a" * 39, "git+https://example.com/x", "6.2; rm -rf /", "--pre"):
            options.django = value
            with self.subTest(value), self.assertRaises(ValueError):
                self.stages.requirements(options)

    def test_pins_are_replaced_by_what_was_asked_for(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "requirements.txt").write_text("# Why\nasgiref==3\nDjango==5.2.20\n")
            more = Path(folder) / "more.txt"
            more.write_text("-r requirements.txt\nengineroom @ git+https://github.com/x/y@1\n")
            self.assertEqual(self.stages.pins(more), {"asgiref": "asgiref==3", "Django": "Django==5.2.20",
                                                      "engineroom": "engineroom @ git+https://github.com/x/y@1"})


class WarningsTests(unittest.TestCase):
    """The collector runs in the Python of a probe, before anything else. Here Django is a folder with one function."""

    SCRIPT = "import web.views, warnings\nweb.views.page()\nweb.views.page()\nwarnings.warn('not of Django', DeprecationWarning)\n"

    def collect(self, **environment):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder).resolve()
            packages = work / "env/lib/python3.12/site-packages"
            for name, text in {
                "django/__init__.py": "", "django/old.py": "import warnings\nclass RemovedInDjango70Warning(DeprecationWarning): pass\n"
                                                         "def old(stacklevel=2):\n    warnings.warn('old() is deprecated', RemovedInDjango70Warning, stacklevel)\n",
                "wagtail/__init__.py": "", "wagtail/blocks.py": "from django.old import old\ndef block():\n    old()\n",
            }.items():
                (packages / name).parent.mkdir(parents=True, exist_ok=True)
                (packages / name).write_text(text)
            (work / "site/web").mkdir(parents=True)
            (work / "site/web/views.py").write_text("from wagtail.blocks import block\nfrom django.old import old\ndef page():\n    block()\n    old()\n")
            (work / "site/manage.py").write_text(self.SCRIPT)
            (work / "found").mkdir()
            env = {**os.environ, "PYTHONPATH": f"{PROBES / 'collecting_warnings'}:{packages}", "PYTHONWARNINGS": "always::DeprecationWarning",
                   "ROOMKIT_WARNINGS_FOLDER": str(work / "found"), "ROOMKIT_WARNINGS_PROJECT": str(work), **environment}
            ran = subprocess.run([sys.executable, "manage.py"], cwd=work / "site", env=env, capture_output=True, text=True, check=True)
            self.printed = ran.stderr
            return [item for file in (work / "found").iterdir() for item in json.loads(file.read_text())]

    def test_who_called_what_is_deprecated(self):
        found = {(item["package"], item["file"], item["line"]): item for item in self.collect()}
        self.assertEqual(set(found), {("wagtail", "wagtail/blocks.py", 3), ("the project", "site/web/views.py", 5)})
        item = found["wagtail", "wagtail/blocks.py", 3]
        self.assertEqual((item["class"], item["message"], item["count"]), ("RemovedInDjango70Warning", "old() is deprecated", 2))

    def test_they_are_printed_as_always(self):
        self.collect()
        self.assertIn("RemovedInDjango70Warning: old() is deprecated", self.printed)
        self.assertIn("DeprecationWarning: not of Django", self.printed)

    def test_without_a_folder_it_does_nothing(self):
        self.assertEqual(self.collect(ROOMKIT_WARNINGS_FOLDER=""), [])
