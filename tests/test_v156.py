"""1.5.0: one identity per actor (ids merged by name, Fix actor links them for good), search every site,
text that reads in full on hover, OMDb dates, the picked chips' own band."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import database as db  # noqa: E402
from utils import people, r18, scraper  # noqa: E402


def titles(n, root, did):
    out = []
    for i in range(n):
        f = root / f"T{i}.mkv"
        f.write_bytes(b"")
        uid = db.file_id(f)
        db.add_items([{"uuid": uid, "file_path": db.norm(f), "parent_directory_id": did, "title": f"T{i}", "media_type": "movie"}], [])
        out.append(uid)
    return out


class IdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db()

    def setUp(self):
        root = Path(tempfile.mkdtemp())
        did = db.add_directory(str(root), "JAV", False, [], "r18")
        self.u = titles(5, root, did)
        IdentityTests.n = getattr(IdentityTests, "n", 0) + 1            # each test its own actor (one database for all)
        n = IdentityTests.n
        self.name, self.tmdb = f"Saika Kawakita{n}", 3167733 + n
        self.r18 = r18.PERSON_OFFSET + 1044864 + n
        db.set_cast(self.u[0], [{"id": self.r18, "name": self.name}])
        db.set_cast(self.u[1], [{"id": self.r18, "name": self.name}])
        db.set_cast(self.u[2], [{"id": self.tmdb, "name": self.name.lower()}])            # TMDB, another case
        db.set_cast(self.u[3], [{"id": None, "name": f"Kawakita{n} Saika"}])              # no id, other word order

    def test_same_person_by_name(self):
        ids = db.same_person(self.r18, self.name)
        self.assertTrue({self.r18, self.tmdb} <= ids)
        self.assertEqual(set(db.owners_of(ids)) >= {self.u[0], self.u[1], self.u[2]}, True)
        self.assertEqual(db.name_key("Kawakita  SAIKA"), db.name_key("Saika Kawakita"))

    def test_link_merges_for_good(self):
        tp = 3_000_000_777
        moved = db.merge_people(tp, self.name, db.same_person(self.r18, self.name))
        self.assertGreaterEqual(moved, 4)                                   # both ids, and the one without
        self.assertEqual({r["person_id"] for o in self.u[:4] for r in db.get_cast(o)}, {tp})
        self.assertEqual(db.canonical(self.r18), tp)
        db.set_cast(self.u[4], [{"id": self.r18, "name": self.name}])  # scraped again later: still linked
        self.assertEqual(db.get_cast(self.u[4])[0]["person_id"], tp)
        db.set_cast(self.u[4], [{"id": 999_000, "name": self.name}])  # a new id from another site, same name
        self.assertEqual(db.get_cast(self.u[4])[0]["person_id"], tp)
        self.assertTrue(db.add_cast_member(self.u[4], self.r18, "x") is False or db.canonical(self.r18) == tp)

    def test_suggestions_add_up_one_person(self):
        rows = [r for r in db.people(self.name.split()[1], 12) if db.name_key(r["name"]) == db.name_key(self.name)]
        self.assertEqual(len(rows), 1)
        self.assertGreaterEqual(rows[0]["titles"], 3)


class SearchTests(unittest.TestCase):
    def test_every_site_exact_names_first(self):
        fake = {"tmdb": lambda n: [{"pid": 1, "name": "Saika Kawakita Fan", "source": "tmdb", "photo": "", "detail": ""}],
                "anilist": lambda n: [{"pid": 2, "name": "Saika Kawakita", "source": "anilist", "photo": "", "detail": ""}],
                "tpdb": lambda n: (_ for _ in ()).throw(OSError("refused"))}
        with mock.patch.dict(people.SEARCH, fake, clear=True):
            out = people.search_all("saika  kawakita")
        self.assertEqual([r["pid"] for r in out["results"]], [2, 1])
        self.assertEqual(out["results"][0]["label"], "AniList")
        self.assertEqual(out["errors"], ["ThePornDB: refused"])            # one site failing leaves the others


class OmdbDateTests(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(scraper._omdb_date({"Released": "04 Jun 2004", "Year": "2004"}), "2004-06-04")
        self.assertEqual(scraper._omdb_date({"Released": "N/A", "Year": "2004–2008"}), "2004")
        self.assertIsNone(scraper._omdb_date({"Released": "N/A", "Year": "N/A"}))


class HoverTextTests(unittest.TestCase):
    def test_long_text_scrolls_while_hovered(self):
        from PySide6.QtCore import QObject, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        app = QGuiApplication.instance() or QGuiApplication([])
        import ui
        eng = QQmlEngine()
        eng.rootContext().setContextProperty("Theme", ui.THEME)
        comp = QQmlComponent(eng)
        comp.setData(b"""import QtQuick
Item { width: 300; height: 100
  HoverText { objectName: "h"; width: 300; height: 60; lines: 3; speed: 400
              text: "word ".repeat(400) } }""", QUrl.fromLocalFile(str(ROOT / "ui" / "x.qml")))
        root = comp.create()
        self.assertIsNotNone(root, comp.errors())
        h = root.findChild(QObject, "h")
        full = [c for c in h.findChildren(QObject) if c.metaObject().className().startswith("QQuickText_QML") and c.property("visible")][0]
        self.assertEqual(full.property("y"), 0)
        h.setProperty("active", True)
        end = time.time() + 6
        while time.time() < end and full.property("y") > -50:
            app.processEvents()
            time.sleep(0.02)
        self.assertLessEqual(full.property("y"), -50)                     # reading down through the rest (the wait stops at -50)
        h.setProperty("active", False)
        end = time.time() + 1
        while time.time() < end:
            app.processEvents()
            time.sleep(0.02)
        self.assertEqual(round(full.property("y")), 0)                    # back to the top when the pointer leaves


class StaticTests(unittest.TestCase):
    def test_qml_wiring(self):
        fm = (ROOT / "ui/FixMatch.qml").read_text(encoding="utf-8")
        self.assertIn("HoverText {", fm)
        self.assertIn("id: pickFlow", fm)                                 # the picks wrap in their own band
        self.assertIn("verticalCenter: btnBand.verticalCenter", fm)
        page = (ROOT / "ui/ActorPage.qml").read_text(encoding="utf-8")
        self.assertIn("Backend.applyActor(", page)
        self.assertIn("Backend.actorSearch(", page)
        sheet = (ROOT / "ui/ActorSheet.qml").read_text(encoding="utf-8")
        self.assertIn("Backend.addActorAs(", sheet)
        dv = (ROOT / "ui/DetailView.qml").read_text(encoding="utf-8")
        self.assertIn("scale: shot.over ? 1.07 : 1", dv)
        self.assertIn("faceHover.hovered ? 1.08 : 1", dv)


if __name__ == "__main__":
    unittest.main()
