"""1.5.9: actor details in one order, Born kept as a date with the age worked out when shown, "?" for unknowns,
labels suggested; thumbnails from 4 random spread-out moments clear of the ends."""
import os
import random
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())

from utils import people  # noqa: E402


class FactTests(unittest.TestCase):
    def test_order_age_unknowns(self):
        shown = people.shown_facts([["Known for", "Acting"], ["Height", "160 cm"], ["Hobby", "Piano"],
                                    ["Born", "14 March 1990 (age 30)"], ["Age", "30"], ["Eyes", ""]])
        labels = [f[0] for f in shown]
        self.assertEqual(labels, ["Born", "Birthplace", "Height", "Hobby"])      # ordered; Known for, Age gone
        self.assertEqual(dict(shown)["Birthplace"], "?")
        want = people.age("1990-03-14")
        self.assertEqual(dict(shown)["Born"], f"14 March 1990 (age {want})")      # today's age, not the stored one
        self.assertEqual(int(want), date.today().year - 1990 - ((date.today().month, date.today().day) < (3, 14)))

    def test_died_and_stored_dates(self):
        shown = dict(people.shown_facts([["Born", "1980-05-02"], ["Died", "January 1, 2020"]]))
        self.assertEqual(shown["Born"], "2 May 1980")
        self.assertEqual(shown["Died"], "1 January 2020 (aged 39)")
        self.assertEqual(people.stored_facts([["born", "March 14, 1990"], ["Height", "?"], ["Born", "1990 (age 3)"]]),
                         [["Born", "1990-03-14"], ["Born", "1990"]])

    def test_labels_suggested_without_ones_there(self):
        import database as db
        db.init_db()
        db.set_person_info(4000000123, '{"facts": [["Agency", "X"], ["Known for", "Acting"]]}')
        got = people.labels_for([["born", "1990"], ["Height", "?"]])
        self.assertNotIn("Born", got)
        self.assertNotIn("Height", got)
        self.assertNotIn("Known for", got)
        self.assertIn("Agency", got)
        self.assertEqual(got[:2], ["Died", "Birthplace"])


class FrameTests(unittest.TestCase):
    def test_four_spread_clear_of_the_ends(self):
        from utils import media_probe
        for seed in range(50):
            t = media_probe.pick_times(1000, rng=random.Random(seed))
            self.assertEqual(len(t), 4)
            self.assertTrue(all(80 <= x <= 920 for x in t))
            self.assertEqual(t, sorted(t))
            for i, x in enumerate(t):                         # one in each quarter of the middle
                self.assertTrue(80 + 210 * i <= x <= 80 + 210 * (i + 1))
        self.assertNotEqual(media_probe.pick_times(1000), media_probe.pick_times(1000))   # new ones every time


if __name__ == "__main__":
    unittest.main()
