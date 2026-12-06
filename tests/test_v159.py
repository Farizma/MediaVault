"""1.5.4: person ids above 2^31 (r18.dev, ThePornDB, ones you added) survive the actor pages; ids already wrapped
negative are mended; cast lists of titles that are gone are cleared."""
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import database as db  # noqa: E402

BIG = 4_001_072_360          # an r18.dev actress: past 2^31


class BigIdTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtGui import QGuiApplication
        cls.qapp = QGuiApplication.instance() or QGuiApplication([])
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        db.init_db()
        app = types.SimpleNamespace(engine=types.SimpleNamespace(hw=None), presence=None, play=lambda *a: None)
        cls.d = Dashboard(app, LibraryModel(), TabsModel(), FrameProvider())
        cls.d.loadActor = lambda *a: None
        root = Path(tempfile.mkdtemp())
        did = db.add_directory(str(root), "JAV", False, [], "r18")
        cls.uids = []
        for i in range(2):
            f = root / f"ABC-{i}.mkv"
            f.write_bytes(b"")
            uid = db.file_id(f)
            db.add_items([{"uuid": uid, "file_path": db.norm(f), "parent_directory_id": did, "title": f"T{i}", "media_type": "movie"}], [])
            cls.uids.append(uid)
        db.set_cast(cls.uids[0], [{"id": BIG, "name": "Big Id"}])
        db.set_cast(cls.uids[1], [{"id": db.person_named("Big Id Two"), "name": "Big Id"}])

    def test_through_qml(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        eng = QQmlEngine()
        eng.rootContext().setContextProperty("Backend", self.d)
        c = QQmlComponent(eng)
        c.setData(b"""import QtQuick
QtObject { property var out: ({})
  function run(id) { var p = Backend.actorPage(id, "Big Id")
                     var a = Backend.linkActor(p.id, p.name, id, "Big Id", "")
                     out = { before: p.id, after: a.id, source: a.source, titles: a.titles.length } } }""", QUrl())
        o = c.create()
        self.assertIsNotNone(o, c.errors())
        o.metaObject().invokeMethod(o, "run", __import__("PySide6.QtCore", fromlist=["Q_ARG"]).Q_ARG("QVariant", BIG))
        out = o.property("out")
        out = out.toVariant() if hasattr(out, "toVariant") else out
        self.assertEqual(int(out["before"]), BIG)                  # not wrapped to -293894936
        self.assertEqual(int(out["after"]), BIG)
        self.assertEqual(out["source"], "r18")
        self.assertEqual(out["titles"], 2)
        self.assertEqual({r["person_id"] for u in self.uids for r in db.get_cast(u)}, {BIG})

    def test_signals_and_slots_take_doubles(self):
        src = (ROOT / "ui/dashboard.py").read_text(encoding="utf-8")
        self.assertIn("actorReady = Signal(float,", src)
        for slot in ("actorPage", "linkActor", "loadActor", "addActorAs", "setActorPhotoFor", "actorSearch"):
            head = src[:src.index(f"    def {slot}(")].rsplit("@Slot(", 1)[1]
            self.assertNotIn("int", head.split(")")[0].replace("result=int", ""), slot)
        self.assertIn("signal actorAsked(real id", (ROOT / "ui/DetailView.qml").read_text(encoding="utf-8"))
        self.assertIn("property real chosenPid", (ROOT / "ui/ActorSheet.qml").read_text(encoding="utf-8"))


class MendTests(unittest.TestCase):
    def test_wrapped_ids_come_back(self):
        db.init_db()
        wrapped = BIG - db.WRAP
        with db._tx() as c:
            c.execute("INSERT INTO cast_members (owner, ord, person_id, name, role) VALUES ('show:/x', 0, ?, 'W', '')", (wrapped,))
            c.execute("INSERT OR REPLACE INTO person_alias (from_id, to_id) VALUES (?, ?)", (3_000_000_001 - db.WRAP, wrapped))
        photo = db.data_dir() / "people" / f"{wrapped}.webp"
        photo.parent.mkdir(parents=True, exist_ok=True)
        photo.write_bytes(b"x")
        with db._tx() as c:
            self.assertGreaterEqual(db._unwrap_person_ids(c), 2)
        self.assertEqual(db.get_cast("show:/x")[0]["person_id"], BIG)
        self.assertEqual(db.canonical(3_000_000_001), BIG)
        self.assertTrue((db.data_dir() / "people" / f"{BIG}.webp").exists())
        self.assertFalse(photo.exists())

    def test_cast_of_gone_titles_is_cleared(self):
        db.init_db()
        db.set_cast("no-such-uuid", [{"id": 5, "name": "Ghost"}])
        db.init_db()
        self.assertEqual(db.get_cast("no-such-uuid"), [])


if __name__ == "__main__":
    unittest.main()
