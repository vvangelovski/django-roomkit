"""The command itself, without a network."""

import contextlib
import io
import json
import shutil
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ops import health
from ops.transport import RequestFailed

ROOT = Path(__file__).parents[1]


class HealthCommandTests(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        no_network = mock.patch.object(socket.socket, "connect", side_effect=AssertionError("network used"))
        self.enterContext(no_network)

    def run_command(self, *args):
        self.printed = io.StringIO()
        with contextlib.redirect_stdout(self.printed), contextlib.redirect_stderr(self.printed):
            return health.main([*args, "--out", str(self.out)])

    def test_the_mixed_fixture_matches_the_golden_report(self):
        self.assertEqual(self.run_command("--fixture", str(ROOT / "fixtures/mixed")), 0)
        for name in ("report.json", "report.md"):
            with self.subTest(name):
                self.assertEqual((self.out / name).read_text(), (ROOT / "golden/mixed" / name).read_text())

    def test_with_a_downstream_report_it_matches_the_golden_one_too(self):
        self.assertEqual(self.run_command("--fixture", str(ROOT / "fixtures/mixed"),
                                          "--downstream", str(ROOT / "golden/downstream/downstream.json")), 0)
        for name in ("report.json", "report.md"):
            with self.subTest(name):
                self.assertEqual((self.out / name).read_text(), (ROOT / "golden/with-downstream" / name).read_text())

    def test_invalid_input_leaves_no_older_report(self):
        damaged = self.out / "damaged.json"
        damaged.write_text("{}")
        for args in (["--fixture", "/nowhere"], ["--fixture", str(ROOT / "fixtures/mixed"), "--downstream", str(damaged)]):
            with self.subTest(args):
                for name in ("report.json", "report.md"):
                    (self.out / name).write_text("passed, long ago")
                self.assertEqual(self.run_command(*args), 2)
                self.assertEqual([path.name for path in self.out.glob("report.*")], [])

    def test_incomplete_collection_exits_1_and_still_writes(self):
        self.assertEqual(self.run_command("--fixture", str(ROOT / "fixtures/partial")), 1)
        report = json.loads((self.out / "report.json").read_text())
        self.assertFalse(report["complete"])
        self.assertIn("passed", [r["verification"]["status"] for r in report["repositories"]])

    def test_invalid_input_exits_2_and_writes_nothing(self):
        broken = self.out / "broken"
        shutil.copytree(ROOT / "fixtures/mixed", broken)
        (broken / "inventory.toml").write_text("projects = [")
        for args in (["--fixture", "/nowhere"], ["--fixture", str(broken)]):
            with self.subTest(args):
                self.assertEqual(self.run_command(*args), 2)
                self.assertFalse((self.out / "report.json").exists())

    def test_one_mode_has_to_be_chosen(self):
        for args in ([], ["--live", "--fixture", "x"]):
            with self.subTest(args), self.assertRaises(SystemExit) as caught:
                self.run_command(*args)
            self.assertEqual(caught.exception.code, 2)

    def test_an_unreachable_network_is_incomplete_and_replaces_the_old_report(self):
        (self.out / "report.json").write_text('{"observed_at": "long ago"}')
        with mock.patch("ops.transport.LiveTransport.get", side_effect=RequestFailed("network error")):
            self.assertEqual(self.run_command("--live"), 1)
        self.assertNotIn("long ago", (self.out / "report.json").read_text())

    def test_the_token_is_never_printed_or_stored(self):
        with mock.patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_secret"}), \
             mock.patch("ops.transport.LiveTransport.get", side_effect=RequestFailed("network error")):
            self.run_command("--live")
        stored = "".join(p.read_text() for p in self.out.iterdir())
        self.assertNotIn("ghp_secret", self.printed.getvalue() + stored)

    def test_a_crash_leaves_no_older_report_behind(self):
        (self.out / "report.md").write_text("old")
        with mock.patch("ops.health.collect", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.run_command("--fixture", str(ROOT / "fixtures/mixed"))
        self.assertFalse((self.out / "report.md").exists())
