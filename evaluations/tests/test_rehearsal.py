import tempfile
import unittest
from pathlib import Path

from evaluations.common import ROOT, load_task, read_json, write_rehearsal
from evaluations.rehearsal import told_apart


class ToldApart(unittest.TestCase):
    def test_exactly_the_missing_thing_has_to_be_found(self):
        self.assertEqual(told_apart("reference", set(), set()), [])
        self.assertEqual(told_apart("no-lock-no-claim", {"race"}, set()), ["failed ['race'] instead of ['old_project', 'race']",
                                                                 "critical [] instead of ['double_booking']"])

    def test_a_race_that_the_other_page_loses_doesnt_show_a_lost_note(self):
        for failed in ({"losing_well"}, {"losing_well", "race"}):
            self.assertEqual(told_apart("loses-the-note", failed, set()), [])
        self.assertTrue(told_apart("loses-the-note", {"race"}, set()))
        self.assertTrue(told_apart("loses-the-note", {"losing_well", "old_project"}, set()))


class RecordTests(unittest.TestCase):
    def test_the_record_says_what_was_made_up_and_how_it_went(self):
        with tempfile.TemporaryDirectory() as folder:
            write_rehearsal(Path(folder), {"id": "RK-01", "revision": 1}, {"reference": [], "starter": ["failed"]})
            found = read_json(Path(folder) / "rehearsal.json")
        self.assertIs(found["synthetic"], True)
        self.assertEqual([item["as_expected"] for item in found["submissions"]], [True, False])
        self.assertRegex(found["roomkit"], "^[0-9a-f]{40}")
