"""1.5.6: an actor's photo framed twice: the page's photo (2:3) and the face for Cast; kept as yours, framed again."""
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import database as db  # noqa: E402
from utils import people, r18, scraper  # noqa: E402


class SaveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PIL import Image
        from PySide6.QtGui import QGuiApplication
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        db.init_db()
        cls.d = Dashboard(types.SimpleNamespace(engine=types.SimpleNamespace(hw=None), presence=None, play=lambda *a: None),
                          LibraryModel(), TabsModel(), FrameProvider())
        cls.d.loadActor = lambda *a: None
        cls.pic = Path(tempfile.mkdtemp()) / "luna.png"
        Image.new("RGB", (1200, 900), (200, 120, 90)).save(cls.pic)

    def test_both_frames_saved_and_kept(self):
        from PIL import Image
        pid = r18.PERSON_OFFSET + 777_001                      # an id past 2^31, as the page passes it
        out = self.d.saveActorPhotos(float(pid), "Luna", str(self.pic), [0.3, 0.0, 0.5, 1.0], [0.4, 0.1, 0.2, 0.2667])
        own = people.own_paths(pid)
        self.assertIn(f"{pid}-full.jpg", out["photo"])                                # (with ?v= so it reloads)
        with Image.open(own["full"]) as full:
            self.assertAlmostEqual(full.width / full.height, 600 / 900, places=2)     # the frame's shape
        self.assertTrue(scraper.custom_person_photo_path(pid).exists())               # the round face for Cast
        self.assertTrue(own["src"].exists())                                          # kept, to frame again
        src = self.d.actorPhotoSource(float(pid), "Luna")
        self.assertEqual(Path(src["path"]), own["src"])
        self.assertEqual(src["face"], [0.4, 0.1, 0.2, 0.2667])                        # where the frames were
        self.assertEqual(people.shown_photo(pid), own["full"])                        # the page shows yours
        people.photo_path(pid).parent.mkdir(parents=True, exist_ok=True)
        people.photo_path(pid).write_bytes(b"site")                                   # a later look-up's photo
        self.assertEqual(people.shown_photo(pid), own["full"])                        # still yours

    def test_a_frame_too_small_is_refused(self):
        out = self.d.saveActorPhotos(1234.0, "Tiny", str(self.pic), [0, 0, 0.001, 0.001], [0, 0, 1, 1])
        self.assertEqual(out, {})

    def test_linking_takes_the_framed_photo_along(self):
        a, b = r18.PERSON_OFFSET + 777_101, 3_000_777_101
        self.d.saveActorPhotos(float(a), "Moves", str(self.pic), [0.3, 0, 0.5, 1], [0.4, 0.1, 0.2, 0.27])
        self.d._merge_actor(a, "Moves", b, "Moves")
        self.assertTrue(people.own_paths(b)["full"].exists())
        self.assertFalse(people.own_paths(a)["full"].exists())


class FrameTests(unittest.TestCase):
    def test_area_round_trip(self):
        from PySide6.QtCore import QObject, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from PIL import Image
        app = QGuiApplication.instance() or QGuiApplication([])
        import ui
        pic = Path(tempfile.mkdtemp()) / "p.png"
        Image.new("RGB", (1000, 800), (10, 20, 30)).save(pic)
        eng = QQmlEngine()
        eng.rootContext().setContextProperty("Theme", ui.THEME)
        c = QQmlComponent(eng)
        c.setData(f"""import QtQuick
Item {{ width: 400; height: 400
  CropFrame {{ objectName: "f"; width: 200; height: 300; aspect: 2 / 3; source: "{QUrl.fromLocalFile(str(pic)).toString()}" }} }}""".encode(),
                  QUrl.fromLocalFile(str(ROOT / "ui" / "x.qml")))
        root = c.create()
        self.assertIsNotNone(root, c.errors())
        f = root.findChild(QObject, "f")
        end = time.time() + 5
        while not f.property("ready") and time.time() < end:
            app.processEvents()
            time.sleep(0.02)
        from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject

        def area():
            v = QMetaObject.invokeMethod(f, "area", Q_RETURN_ARG("QVariant"))
            return v.toVariant() if hasattr(v, "toVariant") else v
        a = area()
        self.assertAlmostEqual(a[2] * 1000 / (a[3] * 800), 2 / 3, places=2)      # a 2:3 piece of the picture
        self.assertAlmostEqual(a[1], 0, places=3)                                  # covers the full height, centred
        self.assertAlmostEqual(a[0] + a[2] / 2, 0.5, places=2)
        QMetaObject.invokeMethod(f, "setArea", Q_ARG("QVariant", [0.1, 0.2, 0.2, 0.3]))
        app.processEvents()
        b = area()
        self.assertAlmostEqual(b[0] + b[2] / 2, 0.2, places=2)                     # centred where it was
        self.assertAlmostEqual(b[1] + b[3] / 2, 0.35, places=2)
        self.assertAlmostEqual(b[2], 0.2, places=2)


if __name__ == "__main__":
    unittest.main()
