"""2.1.1: Landscape thumbnails are made for every title, without opening its folder or changing the layout."""
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import database as db  # noqa: E402


class ThumbnailTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        from PySide6.QtWidgets import QApplication
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        self.qt = QApplication.instance() or QApplication([])
        db.init_db()
        self.dir = Path(tempfile.mkdtemp())
        self.did = db.add_directory(str(self.dir), "Clips", False)
        self.addCleanup(db.remove_directory, self.did)
        self.addCleanup(db.set_hidden, "landscape_dirs", [])
        self.addCleanup(db.set_hidden, "folders_dirs", [])
        self.keys = [self.clip(f"{who} {n}", who) for who in ("Ana", "Ben") for n in (1, 2)]
        db.set_hidden("landscape_dirs", [self.did])
        self.engine = types.SimpleNamespace(hw=None, state={})
        self.d = Dashboard(types.SimpleNamespace(engine=self.engine, presence=None, play=lambda *a: None),
                           LibraryModel(), TabsModel(), FrameProvider())
        self.player = mock.MagicMock()
        self.player.open.side_effect = lambda p: self.opened.append(Path(p).stem) or True
        self.player.frame_at.return_value = Image.new("RGB", (640, 360), "red")
        self.opened = []
        self.later = []                                         # threads that were started, run by hand
        for p in (mock.patch("utils.media_probe.HeadlessPlayer", return_value=self.player),
                  mock.patch("threading.Thread", side_effect=lambda target, **k: mock.Mock(start=lambda: self.later.append((k.get("name"), target))))):
            p.start()
            self.addCleanup(p.stop)

    def clip(self, name, folder):
        p = self.dir / folder / f"{name}.mp4"
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(b"")
        row = {"uuid": db.file_id(db.norm(str(p))), "file_path": db.norm(str(p)), "parent_directory_id": self.did, "title": name,
               "media_type": "clip", "duration": 100}
        db.add_items([row])
        return row["uuid"]

    def run_threads(self):
        while todo := [x for x in self.later if x[0] in ("thumb-check", "thumbs")]:
            self.later.remove(todo[0])
            todo[0][1]()

    def test_a_landscape_tab_nobody_opened(self):
        self.d._needs_setup = False
        self.d._tab = -1                                        # All is showing, as DVD cases
        self.d.reload()
        self.run_threads()
        self.assertEqual(sorted(self.opened), ["Ana 1", "Ana 2", "Ben 1", "Ben 2"])
        self.d.reload()
        self.run_threads()
        self.assertEqual(len(self.opened), 4)                   # once each
        self.clip("Cy 1", "Cy")
        self.d.reload()                                         # a new file
        self.run_threads()
        self.assertEqual(self.opened[4:], ["Cy 1"])

    def test_the_folder_you_open_goes_first(self):
        db.set_hidden("folders_dirs", [self.did])
        self.d.selectTab(self.did)                              # folder cards: no video is on screen
        check = [x for x in self.later if x[0] == "thumb-check"]
        self.assertEqual(len(check), 1)
        self.later.remove(check[0])
        check[0][1]()                                           # everything is waiting in the queue
        self.d.selectSubtab("Ben")
        self.run_threads()
        self.assertEqual((sorted(self.opened[:2]), sorted(self.opened)), (["Ben 1", "Ben 2"], ["Ana 1", "Ana 2", "Ben 1", "Ben 2"]))

    def test_asked_while_another_job_runs(self):
        items = [(k, db.get_media(k)) for k in self.keys]
        self.later.clear()
        self.d._make_thumbs(items[:1])                          # the banner's title
        self.d._make_thumbs(items[1:])                          # used to be thrown away
        self.assertEqual([x[0] for x in self.later], ["thumbs"])        # still one job
        self.run_threads()
        self.assertEqual(len(self.opened), 4)
        self.assertFalse(self.d._thumb_busy)
        self.d._make_thumbs(items[:1])
        self.run_threads()
        self.assertEqual(len(self.opened), 5)                   # and it starts again afterwards

    def test_they_show_as_they_are_made(self):
        shown = []
        self.d.libraryChanged.connect(lambda: shown.append(len(self.opened)))
        clock = iter(range(0, 10_000, 4))
        self.d._make_thumbs([(k, db.get_media(k)) for k in self.keys])
        with mock.patch("ui.dashboard.time.monotonic", side_effect=lambda: next(clock)):
            self.run_threads()
        self.assertEqual(shown, [1, 2, 3, 4])

    def test_private_tabs_that_are_locked_are_left_alone(self):
        self.d._needs_setup = False
        with mock.patch.object(self.d, "private_closed", return_value={self.did}):
            self.d.reload()
            self.run_threads()
        self.assertEqual(self.opened, [])


if __name__ == "__main__":
    unittest.main()
