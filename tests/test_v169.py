"""1.5.12: search across the library (Spotlight and the Search page): filters by tab, genre, tag, studio and actor
(all of one kind must match; excluded ones must not), quality, years, unwatched; sorts; never box sets; facets to
suggest from. And Settings > Player window size."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())

import database as db  # noqa: E402
from utils import search  # noqa: E402


class SearchTests(unittest.TestCase):
    def setUp(self):
        db.init_db()
        with db._tx() as c:
            for t in ("media_items", "scanned_directories", "tags", "cast_members", "watch_log"):
                c.execute(f"DELETE FROM {t}")
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "films").mkdir()
        (self.root / "clips").mkdir()
        self.films = db.add_directory(str(self.root / "films"), "Movies", True, [], "tmdb")
        self.clips = db.add_directory(str(self.root / "clips"), "Clips", False, [], "tmdb")
        self.ids = {}
        rows = [  # name, dir, year, minutes, resolution, set id, score, added
            ("Harbour Lights", self.films, "2019", 120, "1920x1080", 7, 7.9, "2026-01-01"),
            ("Harbour Lights 2", self.films, "2021", 95, "3840x2160", 7, 6.1, "2026-03-01"),
            ("Quiet Nights", self.films, "2010", 140, "1280x720", None, 8.4, "2025-06-01"),
            ("Tide Pools", self.clips, "2024", 12, "1920x1080", None, 0, "2026-05-01"),
        ]
        for name, d, year, mins, res, cid, score, added in rows:
            f = self.root / ("films" if d == self.films else "clips") / f"{name}.mkv"
            f.write_bytes(b"")
            uid = db.file_id(f)
            self.ids[name] = uid
            db.add_items([{"uuid": uid, "file_path": db.norm(f), "parent_directory_id": d, "title": name,
                           "media_type": "movie" if d == self.films else "clip", "release_date": f"{year}-01-01",
                           "duration": mins * 60, "resolution": res, "collection_id": cid, "added_at": added,
                           "collection_name": "Harbour Collection" if cid else None, "score": score}], [])
            with db._tx() as c:                                   # add_items stamps today; these need their own
                c.execute("UPDATE media_items SET added_at=? WHERE uuid=?", (added, uid))
        db.set_tag_group([self.ids["Harbour Lights"], self.ids["Harbour Lights 2"]], "genre:", ["Drama", "Mystery"])
        db.set_tag_group([self.ids["Quiet Nights"]], "genre:", ["Drama"])
        db.set_tag_group([self.ids["Quiet Nights"], self.ids["Tide Pools"]], "studio:", ["North Pier"])
        db.add_tag(self.ids["Tide Pools"], "beach")
        db.add_tag(self.ids["Quiet Nights"], "beach")
        with db._tx() as c:
            c.execute("INSERT INTO cast_members (owner, ord, person_id, name) VALUES (?,0,11,'Mara Ellison')", (self.ids["Harbour Lights"],))
            c.execute("INSERT INTO cast_members (owner, ord, person_id, name) VALUES (?,0,12,'ELLISON Mara')", (self.ids["Quiet Nights"],))
            c.execute("INSERT INTO cast_members (owner, ord, person_id, name) VALUES (?,1,13,'Kai Moreno')", (self.ids["Quiet Nights"],))

    def titles(self, **spec):
        return [c["title"] for c in search.run(spec)]

    def test_no_box_sets_and_every_tab(self):
        got = self.titles()
        self.assertEqual(got, ["Harbour Lights", "Harbour Lights 2", "Quiet Nights", "Tide Pools"])
        self.assertFalse(any(c["key"].startswith("set:") for c in search.run({})))

    def test_filters(self):
        self.assertEqual(self.titles(genres=["drama", "Mystery"]), ["Harbour Lights", "Harbour Lights 2"])   # all of them
        self.assertEqual(self.titles(genres=["Drama"], **{"not": {"genres": ["Mystery"]}}), ["Quiet Nights"])
        self.assertEqual(self.titles(tabs=[str(self.clips)]), ["Tide Pools"])
        self.assertEqual(self.titles(studios=["north pier"], tags=["beach"]), ["Quiet Nights", "Tide Pools"])
        self.assertEqual(self.titles(actors=["Mara Ellison"]), ["Harbour Lights", "Quiet Nights"])        # name either way round
        self.assertEqual(self.titles(actors=["Mara Ellison", "Kai Moreno"]), ["Quiet Nights"])
        self.assertEqual(self.titles(quality="4k"), ["Harbour Lights 2"])
        self.assertEqual(self.titles(years=[2015, 2022]), ["Harbour Lights", "Harbour Lights 2"])
        self.assertEqual(self.titles(query="moreno"), ["Quiet Nights"])                                 # cast is searched

    def test_sorts(self):
        self.assertEqual(self.titles(sort="longest")[0], "Quiet Nights")
        self.assertEqual(self.titles(sort="shortest")[0], "Tide Pools")
        self.assertEqual(self.titles(sort="added")[0], "Tide Pools")
        self.assertEqual(self.titles(sort="released_old")[0], "Quiet Nights")
        self.assertEqual(self.titles(sort="rated")[0], "Quiet Nights")
        self.assertEqual(self.titles(sort="title_desc")[0], "Tide Pools")
        self.assertEqual(self.titles(query="harbour lights")[0], "Harbour Lights")                     # whole title first

    def test_facets_and_spotlight(self):
        f = search.facets()
        self.assertEqual(f["genres"][0], {"value": "Drama", "label": "Drama", "count": 3})
        self.assertEqual({t["label"] for t in f["tabs"]}, {"Movies", "Clips"})
        self.assertIn({"value": "beach", "label": "beach", "count": 2}, f["tags"])
        self.assertEqual(f["actors"][0]["count"], 2)                    # Mara Ellison once, in two titles
        self.assertNotIn("studio:North Pier", [t["label"] for t in f["tags"]])
        s = search.spotlight("north")
        self.assertEqual([x["title"] for x in s["titles"]], ["Quiet Nights", "Tide Pools"])
        self.assertEqual(s["filters"][0]["kind"], "studios")
        self.assertEqual(search.spotlight("  ")["titles"], [])

    def test_dashboard_slots(self):
        import types
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.instance() or QGuiApplication([])
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        d = Dashboard(types.SimpleNamespace(engine=types.SimpleNamespace(hw=None), presence=None, play=lambda *a: None),
                      LibraryModel(), TabsModel(), FrameProvider())
        counts = []
        d.searchCountChanged.connect(counts.append)
        d.runSearch({"genres": ["Drama"], "sort": "longest"})
        m = d.search_model
        titles = [m.data(m.index(i), m.TITLE) for i in range(m.rowCount())]
        self.assertEqual(titles, ["Quiet Nights", "Harbour Lights", "Harbour Lights 2"])
        self.assertEqual(counts, [3])
        self.assertEqual(d.library.rowCount(), 0)                       # the tab's own grid untouched
        f = d.searchFacets()
        self.assertIn("sorts", f)
        sp = d.spotlight("quiet")
        self.assertEqual(sp["titles"][0]["title"], "Quiet Nights")
        self.assertEqual(sp["titles"][0]["tab"], "Movies")

    def test_private_left_out(self):
        self.assertEqual([c["title"] for c in search.run({}, closed={self.clips})][-1], "Quiet Nights")


class FilterSheetTests(unittest.TestCase):
    def test_bubbles_cycle_and_apply(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQuick import QQuickView
        import ui
        QGuiApplication.instance() or QGuiApplication([])
        f = ROOT / "ui" / "_v169_test.qml"
        f.write_text("""import QtQuick
Item { width: 1200; height: 900
  property var got: null
  FilterSheet { id: fs; objectName: "fs"; anchors.fill: parent; onApplied: (p) => parent.got = p } }""", encoding="utf-8")
        self.addCleanup(f.unlink, missing_ok=True)

        class B:                                       # what the sheet asks Backend for
            pass
        v = QQuickView()
        v.engine().rootContext().setContextProperty("Theme", ui.THEME)
        v.setSource(QUrl.fromLocalFile(str(f)))
        self.assertEqual(v.errors(), [])
        fs = v.rootObject().findChild(type(v.rootObject()), "fs") or [c for c in v.rootObject().childItems() if c.objectName() == "fs"][0]
        from PySide6.QtCore import QMetaObject, Q_ARG
        fs.setProperty("facets", {"genres": [{"value": "Drama", "label": "Drama", "count": 3}]})
        QMetaObject.invokeMethod(fs, "begin", Q_ARG("QVariant", {"genres": ["Mystery"]}), Q_ARG("QVariant", "genres"))
        state = lambda: fs.property("draft").toVariant() if hasattr(fs.property("draft"), "toVariant") else fs.property("draft")   # noqa: E731
        QMetaObject.invokeMethod(fs, "cycle", Q_ARG("QVariant", "genres"), Q_ARG("QVariant", "Drama"))
        self.assertEqual(sorted(state()["genres"]), ["Drama", "Mystery"])                  # one click: picked
        QMetaObject.invokeMethod(fs, "cycle", Q_ARG("QVariant", "genres"), Q_ARG("QVariant", "Drama"))
        self.assertEqual((state()["genres"], state()["not"]["genres"]), (["Mystery"], ["Drama"]))   # two: left out
        QMetaObject.invokeMethod(fs, "cycle", Q_ARG("QVariant", "genres"), Q_ARG("QVariant", "Drama"))
        self.assertEqual((state()["genres"], state()["not"]["genres"]), (["Mystery"], []))         # three: cleared
        self.assertIsNone(v.rootObject().property("got"))                                    # nothing until Apply


class WindowSizeTests(unittest.TestCase):
    def test_sizes(self):
        from player.player_engine import window_size
        self.assertEqual(window_size("1920x1080", 1.5, 2560, 1400), (1280, 720))     # screen pixels at 150 %
        self.assertEqual(window_size("1920x1080", 1.0, 1600, 860), (1528, 860))      # too big: shrunk, same shape
        self.assertIsNone(window_size("", 1.0, 1920, 1040))                          # Remember
        self.assertIsNone(window_size("big", 1.0, 1920, 1040))


if __name__ == "__main__":
    unittest.main()
