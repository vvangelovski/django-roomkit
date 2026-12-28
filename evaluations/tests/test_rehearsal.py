import unittest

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
