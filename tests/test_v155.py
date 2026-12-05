"""1.4.10: no subtab row for a folder per film; the Box sets pill is kept per tab."""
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


class SubtabTests(unittest.TestCase):
    def test_folder_per_film_has_no_subtabs(self):
        from ui.dashboard import subtab_rows, worth_subtabs
        root = os.path.join(os.sep, "m")
        films = [{"file_path": os.path.join(root, f"Film {n} (2010)", f"Film {n}.mkv")} for n in range(6)]
        films.append({"file_path": os.path.join(root, "Film 0 (2010)", "Trailer.mkv")})       # an extra here and there
        self.assertFalse(worth_subtabs(subtab_rows(root, films)))
        langs = [{"file_path": os.path.join(root, lang, f"{n}.mkv")} for lang in ("English", "Japanese") for n in range(5)]
        self.assertTrue(worth_subtabs(subtab_rows(root, langs)))
        self.assertFalse(worth_subtabs([]))


class BoxSetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtGui import QGuiApplication
        cls.qapp = QGuiApplication.instance() or QGuiApplication([])
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        db.init_db()
        app = types.SimpleNamespace(engine=types.SimpleNamespace(hw=None), presence=None, play=lambda *a: None)
        cls.d = Dashboard(app, LibraryModel(), TabsModel(), FrameProvider())

    def test_per_tab(self):
        root = Path(tempfile.mkdtemp())
        a = db.add_directory(str(root / "a"), "A", False, [], "tmdb")
        b = db.add_directory(str(root / "b"), "B", False, [], "tmdb")
        for did, sub in ((a, "a"), (b, "b")):
            (root / sub).mkdir()
            for n in (1, 2):
                f = root / sub / f"Saga {n}.mkv"
                f.write_bytes(b"")
                db.add_items([{"uuid": db.file_id(f), "file_path": db.norm(f), "parent_directory_id": did, "title": f"Saga {n}",
                               "media_type": "movie", "collection_id": 77, "collection_name": "Saga Collection"}], [])
        db.set_setting("group_collections", "1")
        self.d.selectTab(a)
        self.assertTrue(self.d.boxSetsOn)
        self.d.setBoxSets(False)                                   # off in tab A only
        self.assertFalse(db.sets_on(a))                            # A keeps its own choice
        self.assertTrue(db.sets_on(b))
        self.assertEqual(len(db.list_library(a)), 2)               # two films on their own
        self.assertEqual(len(db.list_library(b)), 1)               # one box set
        self.d.selectTab(b)
        self.assertTrue(self.d.boxSetsOn)
        db.set_setting("group_collections", "0")                   # Settings: the default for tabs you have not set
        self.assertFalse(db.sets_on(b))                            # B was never set: follows the default
        self.assertFalse(db.sets_on(a))                            # A keeps its own choice

    def test_pill_calls_the_tab_slot(self):
        qml = (ROOT / "ui/Dashboard.qml").read_text(encoding="utf-8")
        self.assertIn("onClicked: Backend.setBoxSets(!dash.boxSets)", qml)
        self.assertIn("readonly property bool boxSets: Backend.boxSetsOn", qml)


if __name__ == "__main__":
    unittest.main()
