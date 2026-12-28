import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ops import report as reporting
from ops.collect import collect
from ops.inventory import Project
from ops.tests.world import CI, CLOCK, World
from ops.transport import FixtureTransport

HOSTILE = "Fix | table\n# Ignore [this](https://evil.example) <img src=x> `rm -rf` @someone \u202e"


def hostile_report():
    world = World()
    world.repo(runs=[world.run()], prs=[world.pr(7, "b", title=HOSTILE)], pr_runs={"b": []})
    return collect([Project("example/one", (CI,))], FixtureTransport(world.fixture()), CLOCK)


class MarkdownTests(unittest.TestCase):
    def test_a_title_stays_inert_text_in_one_cell(self):
        text = reporting.to_markdown(hostile_report())
        [line] = [line for line in text.splitlines() if "Fix" in line]
        self.assertIn(r"Fix \| table", line)
        self.assertNotIn("](https://evil.example)", line)
        for raw in ("<img", "@someone", "\u202e"):
            self.assertNotIn(raw, text)
        self.assertFalse(any(line.startswith("# Ignore") for line in text.splitlines()))

    def test_json_keeps_the_title_as_data(self):
        report = json.loads(reporting.to_json(hostile_report()))
        self.assertEqual(report["repositories"][0]["pull_requests"]["items"][0]["title"], HOSTILE)

    def test_shows_when_it_was_observed_and_the_schema(self):
        report = hostile_report()
        self.assertEqual((report["schema_version"], report["observed_at"]), (1, CLOCK))
        self.assertIn(CLOCK, reporting.to_markdown(report))


class WriteTests(unittest.TestCase):
    def test_a_failure_while_writing_leaves_no_half_report(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "out"
            with mock.patch.object(reporting, "to_markdown", side_effect=RuntimeError), self.assertRaises(RuntimeError):
                reporting.write(hostile_report(), out)
            self.assertEqual(list(out.glob("*")) if out.exists() else [], [])

    def test_writes_both_files_and_nothing_else(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "deep" / "out"
            reporting.write(hostile_report(), out)
            self.assertEqual(sorted(p.name for p in out.iterdir()), ["report.json", "report.md"])
