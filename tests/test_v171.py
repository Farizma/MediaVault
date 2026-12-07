"""1.5.13: a series kept in one folder per season (Show/Season 1, Show/Show S02 (1080p)/...) is one card, its
episodes in season order; shows loose in the tab's own folder stay apart."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())

import database as db  # noqa: E402

SEASONS = {  # folder (inside the tab) -> episodes
    "Loki (2021)/Loki (2021) Season 1 S01 (1080p BluRay)/Loki (2021) Season 1 S01 (1080p BluRay)": [(1, 1), (1, 2)],
    "Loki (2021)/Loki (2021) Season 2 S02 (1080p WEB-DL)": [(2, 1), (2, 2)],
    "Harbour/Season 1": [(1, 1)],
    "Harbour/Specials": [(0, 1)],
    "Tide S01": [(1, 1)],          # loose in the tab's folder: its own card
    "Reef S01": [(1, 1)],
}


class SeasonFolders(unittest.TestCase):
    def setUp(self):
        db.init_db()
        with db._tx() as c:
            for t in ("media_items", "scanned_directories", "tags", "cast_members", "marks", "episode_gaps"):
                c.execute(f"DELETE FROM {t}")
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.tab = db.add_directory(str(self.root), "TV Shows", True, [], "tmdb")
        self.ids = {}
        for folder, eps in SEASONS.items():
            (self.root / folder).mkdir(parents=True)
            for s, e in reversed(eps):
                f = self.root / folder / f"z{e} - S{s:02d}E{e:02d}.mkv"   # names that sort the wrong way
                f.write_bytes(b"")
                name = folder.split("/")[0].split(" ")[0]
                self.ids[(name, s, e)] = db.file_id(f)
                db.add_items([{"uuid": db.file_id(f), "file_path": db.norm(f), "parent_directory_id": self.tab,
                               "title": f"{name} S{s:02d}E{e:02d}", "media_type": "show"}], [])

    def shows(self):
        return {c["title"]: c for c in db.list_library(self.tab) if c["key"].startswith("show:")}

    def test_one_card_per_series(self):
        cards = self.shows()
        self.assertEqual(sorted(cards), ["Harbour", "Loki", "Reef", "Tide"])
        self.assertEqual(cards["Loki"]["episodes"], 4)
        self.assertEqual(cards["Loki"]["key"], "show:" + db.norm(self.root / "Loki (2021)"))
        self.assertEqual(cards["Harbour"]["episodes"], 2)
        self.assertEqual(cards["Tide"]["key"], "show:" + db.norm(self.root / "Tide S01"))

    def test_season_order_and_next_episode(self):
        eps = db.episodes_in(self.shows()["Loki"]["key"][5:])
        self.assertEqual([e["title"] for e in eps], ["Loki S01E01", "Loki S01E02", "Loki S02E01", "Loki S02E02"])
        self.assertEqual(db.next_episode(self.ids[("Loki", 1, 2)])["title"], "Loki S02E01")
        self.assertIsNone(db.next_episode(self.ids[("Loki", 2, 2)]))
        self.assertEqual(db.cast_owner(db.get_media(self.ids[("Loki", 2, 1)])), self.shows()["Loki"]["key"])

    def test_old_season_marks_and_cast_move_to_the_series(self):
        s1 = "show:" + db.norm(self.root / "Loki (2021)" / "Loki (2021) Season 2 S02 (1080p WEB-DL)")
        with db._tx() as c:
            c.execute("INSERT INTO marks (key, kind) VALUES (?, 'favourite')", (s1,))
            c.execute("INSERT INTO cast_members (owner, ord, person_id, name) VALUES (?,0,5,'Ada North')", (s1,))
        self.assertEqual(db.regroup_series(), 4)   # Loki x2, Harbour x2
        key = self.shows()["Loki"]["key"]
        self.assertEqual([r["name"] for r in db.get_cast(key)], ["Ada North"])
        self.assertEqual(db.conn().execute("SELECT COUNT(*) FROM marks WHERE key=?", (key,)).fetchone()[0], 1)
        self.assertEqual(db.conn().execute("SELECT COUNT(*) FROM marks WHERE key=?", (s1,)).fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
