"""1.5.5: Fix actor like Fix Scraped Data: pick several matches, choose each part of the page from any of them."""
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import database as db  # noqa: E402
from utils import people, r18, tpdb  # noqa: E402


class ChooseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtGui import QGuiApplication
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        db.init_db()
        cls.d = Dashboard(types.SimpleNamespace(engine=types.SimpleNamespace(hw=None), presence=None, play=lambda *a: None),
                          LibraryModel(), TabsModel(), FrameProvider())
        cls.d.loadActor = lambda *a: None
        root = Path(tempfile.mkdtemp())
        did = db.add_directory(str(root), "JAV", False, [], "r18")
        f = root / "ABC-1.mkv"
        f.write_bytes(b"")
        cls.uid = db.file_id(f)
        db.add_items([{"uuid": cls.uid, "file_path": db.norm(f), "parent_directory_id": did, "title": "T", "media_type": "movie"}], [])
        cls.r18id = r18.PERSON_OFFSET + 555_001
        db.set_cast(cls.uid, [{"id": cls.r18id, "name": "Choose Me"}])

    def test_details_for_every_pick(self):
        tp = tpdb.PERSON_OFFSET + 42
        fake = {"tpdb": lambda pid, name: {"bio": "From TPDB", "facts": [["Height", "160 cm"], ["Hair", ""]], "photo_url": "https://x/p.jpg",
                                           "aliases": ["CM"], "links": [["ThePornDB", "https://t/1"]]}}
        got = []
        self.d.actorDetailsReady.connect(lambda token, out: got.append((token, out)))
        with mock.patch.dict(people.FETCH, fake):
            self.d.actorDetails("t1", [{"pid": float(tp), "name": "Choose Me", "source": "tpdb"},
                                       {"pid": float(self.r18id), "name": "Choose Me", "source": "custom", "local": True}])
            end = time.time() + 5
            while not got and time.time() < end:
                self.app.processEvents()
                time.sleep(0.02)
        token, out = got[0]
        self.assertEqual(token, "t1")
        self.assertEqual(out[0]["pid"], tp)
        self.assertEqual(out[0]["facts"], [["Height", "160 cm"]])          # only what is known
        self.assertEqual(out[0]["label"], "ThePornDB")
        self.assertEqual(out[1]["bio"], "")                                 # one you added: nothing to look up

    def test_apply_links_and_keeps_the_choices(self):
        tp = tpdb.PERSON_OFFSET + 43
        choice = {"pid": float(tp), "name": "Choose Me", "photo": "", "bio": "Mine now", "aliases": ["CM"],
                  "facts": [["Height", "160 cm"], ["Born", "1 May 2000 (age 26)"]], "links": [["ThePornDB", "https://t/1"]]}
        page = self.d.applyActor(float(self.r18id), "Choose Me", choice)
        self.assertEqual(int(page["id"]), tp)
        self.assertEqual(page["source"], "tpdb")
        self.assertEqual(db.get_cast(self.uid)[0]["person_id"], tp)          # every title linked to the chosen identity
        self.assertEqual(db.canonical(self.r18id), tp)
        kept = people.cached(tp)
        self.assertEqual((kept["bio"], kept["facts"][0], kept["aliases"]), ("Mine now", ["Height", "160 cm"], ["CM"]))
        self.assertTrue(kept["chosen"])
        self.assertFalse(people.is_stale({**kept, "fetched": "2001-01-01T00:00:00+00:00"}))   # no monthly overwrite

    def test_qml(self):
        page = (ROOT / "ui/ActorPage.qml").read_text(encoding="utf-8")
        self.assertIn("Backend.actorDetails(token, picks)", page)
        self.assertIn("root.togglePick(modelData)", page)
        self.assertIn("ActorChoose {", page)
        choose = (ROOT / "ui/ActorChoose.qml").read_text(encoding="utf-8")
        self.assertIn("root.apply(root.result())", choose)


class ChooseViewTests(unittest.TestCase):
    def test_rows_defaults_and_result(self):
        from PySide6.QtCore import QObject, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        QGuiApplication.instance() or QGuiApplication([])
        import ui
        eng = QQmlEngine()
        eng.rootContext().setContextProperty("Theme", ui.THEME)
        c = QQmlComponent(eng)
        c.setData(b"""import QtQuick
Item { width: 900; height: 900
  ActorChoose { objectName: "c"; width: 900
    sources: [ { pid: 1, name: "A B", label: "Now", now: true, local: true, source: "custom", photo: "", bio: "", facts: [["Born", "1990"]], aliases: [], links: [] },
               { pid: 5, name: "a b", label: "TMDB", source: "tmdb", photo: "https://x/1.jpg", bio: "Bio one", facts: [["Born", "1990"], ["Height", "170 cm"]], aliases: ["X", "Y"], links: [["TMDB", "https://t"]] },
               { pid: 9, name: "B A", label: "AniList", source: "anilist", photo: "", bio: "Bio two", facts: [], aliases: ["Y", "X"], links: [["AniList", "https://a"]] } ] } }""",
                  QUrl.fromLocalFile(str(ROOT / "ui" / "x.qml")))
        root = c.create()
        self.assertIsNotNone(root, c.errors())
        ch = root.findChild(QObject, "c")
        rows = ch.property("rows").toVariant()
        keys = [r["key"] for r in rows]
        self.assertEqual(keys[:5], ["pid", "name", "photo", "bio", "aliases"])
        self.assertIn("fact:Height", keys)
        name_row = rows[1]
        self.assertEqual(len(name_row["options"]), 2)                       # "A B" and "a b" are one; "B A" another
        aliases = [r for r in rows if r["key"] == "aliases"][0]
        self.assertEqual(len([o for o in aliases["options"] if not o.get("none")]), 1)    # same names, any order: one
        from PySide6.QtCore import Q_RETURN_ARG, QMetaObject
        out = QMetaObject.invokeMethod(ch, "result", Q_RETURN_ARG("QVariant"))
        out = out.toVariant() if hasattr(out, "toVariant") else out
        self.assertEqual(int(out["pid"]), 5)                                # the first site match, not the one you added
        self.assertEqual(list(out["bio"]), ["Bio one"])                     # 1.5.7: picks are lists, joined on apply
        facts = {f[0]: list(f[1]) for f in out["facts"]}
        self.assertEqual(facts["Born"], ["1990"])
        self.assertEqual(facts["Height"], ["170 cm"])
        self.assertEqual(len(out["links"]), 2)                              # every match's links


if __name__ == "__main__":
    unittest.main()
