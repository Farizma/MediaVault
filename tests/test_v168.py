"""1.5.11: Gallery > Generate screengrabs: n frames from random moments, reroll only the ones not picked (each in its
own part of the video), the picked ones saved into the Gallery as your own images."""
import os
import random
import shutil
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())

import database as db  # noqa: E402
from utils import media_probe  # noqa: E402


def fake_frames(path, times):
    from PIL import Image
    out = []
    for t in times:
        im = Image.new("RGB", (64, 36), (int(t) % 255, 80, 120))
        im.info["at"] = t
        out.append(im)
    return out


class SlotTests(unittest.TestCase):
    def test_reroll_stays_in_its_part(self):
        for seed in range(30):
            t = media_probe.slot_time(1000, 8, 3, rng=random.Random(seed))
            step = 840 / 8
            self.assertTrue(80 + step * 3 <= t <= 80 + step * 4)


class FlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtGui import QGuiApplication
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        db.init_db()
        cls.d = Dashboard(types.SimpleNamespace(engine=types.SimpleNamespace(hw=None), presence=None, play=lambda *a: None),
                          LibraryModel(), TabsModel(), FrameProvider())

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.item = {"uuid": "u1", "file_path": str(self.dir / "film.mkv"), "duration": 1000, "title": "Film",
                     "media_type": "movie"}
        self.got = []
        self.d.screengrabsReady.connect(lambda k, s: self.got.append((k, s)))
        self.addCleanup(lambda: self.d.screengrabsReady.disconnect())
        p = [mock.patch.object(self.d, "_target", return_value=self.item),
             mock.patch.object(media_probe, "frames_at", side_effect=fake_frames),
             mock.patch("utils.scraper.gallery_dir", return_value=self.dir / "gallery")]
        for x in p:
            x.start()
            self.addCleanup(x.stop)

    def wait(self, n):
        end = time.time() + 5
        while len(self.got) < n and time.time() < end:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertGreaterEqual(len(self.got), n)
        return self.got[n - 1][1]

    def test_generate_reroll_keep(self):
        self.d.grabScreens("k", 6)
        slots = self.wait(1)
        self.assertEqual(len(slots), 6)
        self.assertTrue(all(s["ok"] for s in slots))
        before = [self.d._grabs[i].info["at"] for i in range(6)]
        self.d.rerollScreens("k", [1, 3, 4, 5])            # 0 and 2 picked
        slots2 = self.wait(2)
        after = [self.d._grabs[i].info["at"] for i in range(6)]
        self.assertEqual((after[0], after[2]), (before[0], before[2]))           # picked ones kept
        self.assertTrue(all(after[i] != before[i] for i in (1, 3, 4, 5)))        # the rest new
        self.assertNotEqual(slots[1]["id"], slots2[1]["id"])                       # a new address: no stale picture
        self.d.saveScreens("k", [0, 2])
        end = time.time() + 5
        while time.time() < end and len(list((self.dir / "gallery").glob("c-*.webp"))) < 2:
            self.app.processEvents()
            time.sleep(0.02)
        self.assertEqual(len(list((self.dir / "gallery").glob("c-*.webp"))), 2)
        self.assertEqual(self.d._grabs, [])                                       # RAM freed

    def test_count_limits(self):
        self.d.grabScreens("k", 99)
        self.assertEqual(len(self.wait(1)), 24)


class QmlTests(unittest.TestCase):
    def test_menu_and_sheet(self):
        dv = (ROOT / "ui/DetailView.qml").read_text(encoding="utf-8")
        self.assertIn("ScreengrabView { id: screengrabs", dv)
        self.assertIn("screengrabs.begin(root.infoKey", dv)


if __name__ == "__main__":
    unittest.main()
