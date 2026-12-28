import tempfile
import unittest
from pathlib import Path

from ops.evidence import EvidenceError, load_evidence

ROW = """
[[rows]]
id = "RC-1"
roomkit_commit = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
status = "integration-verified"
date = 2026-01-10
summary = "One and two in one project."
scenarios = ["RC-1"]
python = "3.12.1"
django = "5.2.1"
database = "SQLite"
packages = { one = "1.0" }
revisions = { "example/one" = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
command = "python probe.py"
evidence = "compatibility/README.md"
limitations = "One browserless request."
"""


class EvidenceTests(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "evidence.toml"
            path.write_text(text)
            return load_evidence(path)

    def test_reads_a_row(self):
        [row] = self.load(ROW)
        self.assertEqual((row["id"], row["date"]), ("RC-1", "2026-01-10"))

    def test_refuses_claims_that_cant_be_checked(self):
        for old, new, expected in [
            ('command = "python probe.py"\n', "", "command"),
            ('"integration-verified"', '"works"', "status"),
            ("a" * 40, "main", "full SHA"),
            ("b" * 40, "main", "roomkit_commit"),
            ('"One browserless request."', '""', "limitations"),
            ("2026-01-10", '"today"', "date"),
        ]:
            with self.subTest(expected), self.assertRaisesRegex(EvidenceError, expected):
                self.load(ROW.replace(old, new))
        with self.assertRaisesRegex(EvidenceError, "same id"):
            self.load(ROW + ROW)

    def test_the_real_table_is_valid(self):
        load_evidence(Path(__file__).parents[2] / "compatibility/evidence.toml")
