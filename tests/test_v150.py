"""1.4.5: a tab inside another tab's folder (JAV inside IRL) gets its files; r18.dev matches Javinizer-style names."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import database as db  # noqa: E402
import watcher  # noqa: E402
from utils import r18  # noqa: E402


def hit(cid):
    return {"tpdb_id": "r18:" + cid, "tmdb_id": None, "anilist_id": None, "kind": "movie", "title": "BIGC-005 An Intern",
            "release_date": "2024-01-01", "synopsis": None, "poster_url": None, "banner_url": None, "gallery_urls": [],
            "genres": ["Drama"], "studios": ["Big Morkal"], "cast": [], "score": None, "certification": "18+",
            "collection_id": None, "collection_name": None, "collection_poster_url": None, "disc_url": None,
            "original_title": None, "romaji_title": None, "alt_titles": None}


class NestedTabTests(unittest.TestCase):
    def setUp(self):
        db.init_db()
        with db._tx() as c:
            for t in ("media_items", "scanned_directories", "tags"):
                c.execute(f"DELETE FROM {t}")
        db.set_setting("excluded_subfolders", "")
        self.root = Path(tempfile.mkdtemp()) / "4-IRL"
        self.jav = self.root / "JAV" / "BIGC-005 - Riasu Mizutani - Intern"
        self.jav.mkdir(parents=True)
        (self.jav / "BIGC00005.mkv").write_bytes(b"")
        (self.root / "scene.mp4").write_bytes(b"")
        self.irl = db.get_directory(db.add_directory(str(self.root), "IRL", False))

    def scan(self, d):
        with mock.patch.object(watcher, "_headless", lambda: None):
            watcher.scan_directory(d)

    def test_inner_tab_takes_the_files_with_their_history(self):
        self.scan(self.irl)
        film = db.norm(self.jav / "BIGC00005.mkv")
        uid = db.file_id(film)
        self.assertEqual(db.get_media(uid)["parent_directory_id"], self.irl["id"])
        db.save_progress(uid, 120, False)
        with db._tx() as c:
            c.execute("INSERT INTO tags (media_uuid, tag_name) VALUES (?, 'Favourite')", (uid,))
        jav = db.get_directory(db.add_directory(str(self.root / "JAV"), "JAV", True, ["titles", "genres"], "r18"))
        with mock.patch.object(r18, "lookup", return_value=hit("bigc00005")):
            self.scan(jav)
        item = db.get_media(uid)
        self.assertEqual(item["parent_directory_id"], jav["id"])            # the JAV tab has it now
        self.assertEqual((item["title"], item["tpdb_id"]), ("BIGC-005 An Intern", "r18:bigc00005"))   # r18.dev's details
        self.assertEqual(item["last_position"], 120)                        # its history and tags went with it
        self.assertIn("Favourite", db.tags_for(uid))
        self.assertIn("genre:Drama", db.tags_for(uid))
        self.assertEqual([r["title"] for r in db.list_media(jav["id"])], ["BIGC-005 An Intern"])
        # the outer tab leaves it alone from now on: no taking it back, no adding it again
        self.assertEqual(watcher.index_paths(db.get_directory(self.irl["id"]), watcher.scan_paths(str(self.root))), 0)
        self.assertEqual(db.get_media(uid)["parent_directory_id"], jav["id"])
        self.assertEqual([Path(r["file_path"]).name for r in db.list_media(self.irl["id"])], ["scene.mp4"])

    def test_no_match_keeps_the_old_details(self):
        self.scan(self.irl)
        uid = db.file_id(db.norm(self.jav / "BIGC00005.mkv"))
        before = db.get_media(uid)["title"]
        jav = db.get_directory(db.add_directory(str(self.root / "JAV"), "JAV", True, ["titles"], "r18"))
        with mock.patch.object(r18, "lookup", return_value=None):
            self.scan(jav)
        self.assertEqual(db.get_media(uid)["parent_directory_id"], jav["id"])
        self.assertEqual(db.get_media(uid)["title"], before)

    def test_tab_inside_is_left_out_of_the_outer_tab(self):
        jav = db.add_directory(str(self.root / "JAV"), "JAV", True, None, "r18")
        out = db.excluded_prefixes()
        self.assertIn(db.norm(self.root / "JAV") + os.sep, out[self.irl["id"]])
        self.assertNotIn(jav, out)
        self.assertTrue(db.is_excluded(self.irl["id"], str(self.jav / "BIGC00005.mkv")))
        self.assertFalse(db.is_excluded(jav, str(self.jav / "BIGC00005.mkv")))


class JavinizerNameTests(unittest.TestCase):
    def test_codes_of_content_ids(self):
        for cid, code in [("bigc00005", "BIGC-005"), ("h_1292coa00001", "COA-001"), ("sone00763", "SONE-763"),
                          ("300mium1012", "300MIUM-1012"), ("not a cid", None)]:
            self.assertEqual(r18.cid_code(cid), code, cid)

    def test_lookup_order(self):
        asked = []

        def fake_get(path):
            asked.append(path)
            return {"content_id": "h_1292coa00001", "title_en": "Boyish"} if path == "combined=h_1292coa00001" else None
        with mock.patch.object(r18, "_get", fake_get), mock.patch.object(r18, "_hi_res", lambda u: u):
            h = r18.lookup(r"E:/IRL/JAV/COA-001 - Natsukuri Rio - Boyish/h_1292coa00001.mkv")
            self.assertEqual(h["title"], "COA-001 Boyish")                  # the file name as a content id, first
            asked.clear()
            self.assertIsNone(r18.lookup(r"E:/IRL/JAV/DASS-549 - Ichika Seta - Big/video.mkv"))
        self.assertEqual(asked, ["dvd_id=dass-549"])                        # then the folder's code

    def test_no_loose_false_matches(self):
        self.assertIsNone(r18.code_of("fcz0202d.mkv"))                     # "d" after the number: not FCZ-202
        self.assertEqual(r18.code_of("sone763.mp4"), "SONE-763")


if __name__ == "__main__":
    unittest.main()


class WindowsOpenAtTheTopTests(unittest.TestCase):
    """1.4.6: a window (and View More, for each title) opens at its top; only Configure's subfolder list keeps its
    place, and only while you tick and untick."""

    def test_sources(self):
        sheet = (ROOT / "ui" / "Sheet.qml").read_text(encoding="utf-8")
        self.assertIn("toTop(panel)", sheet)
        self.assertIn("c.contentY = c.originY", sheet)
        detail = (ROOT / "ui" / "DetailView.qml").read_text(encoding="utf-8")
        self.assertEqual(detail.count("flick.contentY = 0"), 3)            # open, next film, back to the set
        cfg = (ROOT / "ui" / "FolderConfig.qml").read_text(encoding="utf-8")
        self.assertIn("var y = root.subs.length ? subList.contentY : 0", cfg)


class SideRowTests(unittest.TestCase):
    """1.4.6: sideways rows work with a plain mouse: drag them, or the ‹ › buttons."""

    def test_every_sideways_row_has_arrows(self):
        import re
        for f in ("DetailView.qml", "Dashboard.qml", "FixMatch.qml"):
            src = (ROOT / "ui" / f).read_text(encoding="utf-8")
            rows = re.findall(r"SideWheel \{ view: (\w+) \}", src)
            self.assertTrue(rows, f)
            for r in rows:
                self.assertIn(f"SideArrows {{ id: {r}Arrows; view: {r} }}", src, f"{f}: {r}")
            for r in (x for x in rows if x != "subFlick"):           # 1.4.7: its scroll bar shows while you hover the row
                self.assertIn(f"policy: {r}Arrows.hovered && {r}Arrows.more ? ScrollBar.AlwaysOn", src, f"{f}: {r}")
        arrows = (ROOT / "ui" / "SideArrows.qml").read_text(encoding="utf-8")
        # 1.4.7: nothing over the row takes clicks (a drag handler there stopped Gallery images opening and Fix Scraped
        # Data tiles being picked): only the two small buttons do
        for blocker in ("DragHandler", "MouseArea"):
            self.assertNotIn(blocker, arrows)
