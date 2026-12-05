"""1.4.7: .nfo files kept in step both ways (a folder with Save .nfo files ticked), the JAV code under the title."""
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
import watcher  # noqa: E402
from utils import nfo  # noqa: E402

THEIRS = """<?xml version="1.0" encoding="utf-8"?>
<movie>
  <!-- made by Javinizer -->
  <title>Old title</title>
  <plot>Old plot</plot>
  <genre>Old genre</genre>
  <actor><name>Rin Example</name><role>Herself</role></actor>
  <rating>8.1</rating>
</movie>"""


class SyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtGui import QGuiApplication
        cls.qapp = QGuiApplication.instance() or QGuiApplication([])
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        db.init_db()
        app = types.SimpleNamespace(engine=types.SimpleNamespace(hw=None), presence=None, play=lambda *a: None)
        cls.d = Dashboard(app, LibraryModel(), TabsModel(), FrameProvider())

    def setUp(self):
        db.set_setting("translate_japanese", "0")
        self.root = Path(tempfile.mkdtemp())
        self.video = self.root / "SONE-360.mp4"
        self.video.write_bytes(b"")
        self.did = db.add_directory(str(self.root), "JAV", True, ["titles", "synopsis", "genres", "nfo"], "r18")
        self.uid = db.file_id(self.video)
        db.add_items([{"uuid": self.uid, "file_path": db.norm(self.video), "parent_directory_id": self.did,
                       "title": "SONE-360 A Title", "media_type": "movie", "synopsis": "Plot", "tpdb_id": "r18:sone00360"}],
                     [(self.uid, "genre:Drama")])
        self.nfo_path = self.root / "SONE-360.nfo"

    def test_update_keeps_the_rest(self):
        self.nfo_path.write_text(THEIRS, encoding="utf-8")
        nfo.update(db.get_media(self.uid))
        text = self.nfo_path.read_text(encoding="utf-8")
        n = nfo.read(str(self.video))
        self.assertEqual((n["title"], n["plot"], n["genres"]), ("SONE-360 A Title", "Plot", ["Drama"]))
        for kept in ("<actor>", "<name>Rin Example</name>", "<rating>8.1</rating>", "made by Javinizer"):
            self.assertIn(kept, text)
        self.assertNotIn("Old genre", text)
        self.assertTrue(nfo.ours(self.nfo_path))
        time.sleep(0.02)
        self.nfo_path.write_text(text.replace("SONE-360 A Title", "Edited"), encoding="utf-8")
        os.utime(self.nfo_path, ns=(time.time_ns(), time.time_ns() + 10_000_000))
        self.assertFalse(nfo.ours(self.nfo_path))                        # your edit: not Media Vault's

    def test_edits_in_media_vault_go_into_the_nfo(self):
        self.d.setTitle(self.uid, "SONE-360 New Title")
        self.assertEqual(nfo.read(str(self.video))["title"], "SONE-360 New Title")
        self.d.setSynopsis(self.uid, "New plot")
        self.assertEqual(nfo.read(str(self.video))["plot"], "New plot")
        self.d.addTag(self.uid, "genre:Romance")
        self.assertEqual(sorted(nfo.read(str(self.video))["genres"]), ["Drama", "Romance"])

    def test_not_ticked_nothing_written(self):
        db.set_scrape_opts(self.did, ["titles", "synopsis"])
        self.d.setTitle(self.uid, "Untouched")
        self.assertFalse(self.nfo_path.exists())

    def test_your_nfo_edit_is_read(self):
        self.nfo_path.write_text(THEIRS.replace("Old title", "From the file"), encoding="utf-8")
        d = db.get_directory(self.did)
        self.assertEqual(watcher.read_nfos(d, [str(self.nfo_path)]), 1)
        self.assertEqual(db.get_media(self.uid)["title"], "From the file")
        nfo.update(db.get_media(self.uid))                                # Media Vault's own write: not read back
        self.assertEqual(watcher.read_nfos(d, [str(self.nfo_path)]), 0)
        db.set_scrape_opts(self.did, ["titles"])
        self.nfo_path.write_text(THEIRS, encoding="utf-8")
        self.assertEqual(watcher.read_nfos(db.get_directory(self.did), [str(self.nfo_path)]), 0)   # not ticked

    def test_watcher_queues_nfo_files(self):
        w = mock.Mock()
        h = watcher._Handler(w, self.did)
        h._add(str(self.nfo_path), False)
        w.queue.assert_called_once_with(self.did, nfos=[str(self.nfo_path)])

    def test_videos_for(self):
        self.assertEqual(nfo.videos_for(self.nfo_path), [str(self.video)])
        self.assertEqual(nfo.videos_for(self.root / "movie.nfo"), [str(self.video)])

    def test_code_and_path_in_view_more(self):
        info = self.d.detail(self.uid)
        self.assertEqual((info["code"], info["filePath"]), ("SONE-360", db.norm(self.video)))
        other = Path(tempfile.mkdtemp())
        v = other / "Heat.mkv"
        v.write_bytes(b"")
        did = db.add_directory(str(other), "Films", True)
        u = db.file_id(v)
        db.add_items([{"uuid": u, "file_path": db.norm(v), "parent_directory_id": did, "title": "Heat", "media_type": "movie"}])
        self.assertEqual(self.d.detail(u)["code"], "")                   # not a JAV film: no code line


class MarqueeTests(unittest.TestCase):
    def test_faster(self):
        src = (ROOT / "ui" / "Marquee.qml").read_text(encoding="utf-8")
        self.assertIn("property real speed: 110", src)


if __name__ == "__main__":
    unittest.main()
