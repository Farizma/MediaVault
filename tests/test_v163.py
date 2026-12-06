"""1.5.7: an actor's details edited on their page; several sources combined without saying anything twice."""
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
from utils import people, r18  # noqa: E402


class CombineTests(unittest.TestCase):
    def test_text(self):
        c = people.combine_text
        self.assertEqual(c(["Tokyo", "Tokyo, Japan", "tokyo"]), "Tokyo, Japan")            # the fuller one
        self.assertEqual(c(["14 March 1990 (age 36)", "1990-03-14", "March 14, 1990"]), "14 March 1990 (age 36)")   # one date
        self.assertEqual(c(["168 cm", "168cm", "5 ft 6 in"]), "168 cm / 5 ft 6 in")       # different: both
        self.assertEqual(c(["Bio one.", "Bio one. And more.", "Another."], "\n\n"), "Bio one. And more.\n\nAnother.")
        self.assertEqual(c(["", None, " "]), "")

    def test_names(self):
        self.assertEqual(people.combine_names([["M. Ellison", "Mara J. Ellison"], ["mara j.  ellison", "Ellison Mara", "Mara E"]],
                                              "Mara Ellison"), ["M. Ellison", "Mara J. Ellison", "Mara E"])


class PageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.instance() or QGuiApplication([])
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        db.init_db()
        cls.d = Dashboard(types.SimpleNamespace(engine=types.SimpleNamespace(hw=None), presence=None, play=lambda *a: None),
                          LibraryModel(), TabsModel(), FrameProvider())
        cls.d.loadActor = lambda *a: None

    def test_apply_with_several_picks(self):
        pid = r18.PERSON_OFFSET + 888_001
        page = self.d.applyActor(float(pid), "Luna", {
            "pid": float(pid), "name": "Luna", "photo": "",
            "bio": ["Short bio.", "Short bio. With more detail."],
            "aliases": [["Runa", "LUNA"], ["runa", "Luna Sato"]],
            "facts": [["Birthplace", ["Tokyo", "Tokyo, Japan"]], ["Born", ["2001-09-14", "14 September 2001"]], ["Hair", []]]})
        info = page["info"]
        self.assertEqual(info["bio"], "Short bio. With more detail.")
        self.assertEqual(info["aliases"], ["Runa", "Luna Sato"])                 # her own name and repeats left out
        self.assertEqual(info["facts"], people.shown_facts([["Birthplace", "Tokyo, Japan"], ["Born", "2001-09-14"]]))   # 1.5.9: as shown

    def test_edit_on_the_page(self):
        pid = r18.PERSON_OFFSET + 888_002
        people.keep_chosen(pid, {"facts": [["Born", "2001"]], "links": [["r18.dev", "https://r18.dev"]], "photo_url": "https://x/p.jpg"})
        page = self.d.editActor(float(pid), "Luna", {"facts": [["Birthplace", " Osaka,  Japan "], ["Born", "2001"], ["Empty", " "]],
                                                     "bio": "Mine.", "aliases": ["Runa", "luna"]})
        info = page["info"]
        self.assertEqual(info["facts"], people.shown_facts([["Birthplace", "Osaka, Japan"], ["Born", "2001"]]))
        self.assertEqual((info["bio"], info["aliases"]), ("Mine.", ["Runa"]))
        self.assertEqual(info["links"], [["r18.dev", "https://r18.dev"]])       # the rest stays
        self.assertTrue(info["chosen"])

    def test_preview(self):
        self.assertEqual(self.d.combineActorValues("text", ["Tokyo", "Tokyo, Japan"], "x"), "Tokyo, Japan")
        self.assertEqual(self.d.combineActorValues("list", [["A", "B"], ["b", "C"]], "C"), ["A", "B"])


if __name__ == "__main__":
    unittest.main()


class FaceSelectTests(unittest.TestCase):
    def test_circle_area_round_trip_and_bounds(self):
        import time
        from PIL import Image
        from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject, QObject, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        app = QGuiApplication.instance() or QGuiApplication([])
        import ui
        pic = Path(tempfile.mkdtemp()) / "p.png"
        Image.new("RGB", (800, 1200), (10, 20, 30)).save(pic)
        eng = QQmlEngine()
        eng.rootContext().setContextProperty("Theme", ui.THEME)
        c = QQmlComponent(eng)
        c.setData(f"""import QtQuick
Item {{ width: 400; height: 400
  FaceSelect {{ objectName: "f"; anchors.fill: parent; source: "{QUrl.fromLocalFile(str(pic)).toString()}" }} }}""".encode(),
                  QUrl.fromLocalFile(str(ROOT / "ui" / "x.qml")))
        root = c.create()
        self.assertIsNotNone(root, c.errors())
        f = root.findChild(QObject, "f")
        end = time.time() + 5
        while not f.property("ready") and time.time() < end:
            app.processEvents()
            time.sleep(0.02)

        def area():
            v = QMetaObject.invokeMethod(f, "area", Q_RETURN_ARG("QVariant"))
            return v.toVariant() if hasattr(v, "toVariant") else v
        QMetaObject.invokeMethod(f, "setArea", Q_ARG("QVariant", [0.2, 0.1, 0.4, 0.2667]))
        a = area()
        self.assertAlmostEqual(a[0], 0.2, places=2)
        self.assertAlmostEqual(a[1], 0.1, places=2)
        self.assertAlmostEqual(a[2] * 800, a[3] * 1200, delta=2)        # a square of the picture: a circle
        f.setProperty("cx", 0.99)                                       # pushed past the edge
        QMetaObject.invokeMethod(f, "clampAll")
        a = area()
        self.assertLessEqual(a[0] + a[2], 1.0001)                       # stays on the picture
        f.setProperty("size", 5.0)
        QMetaObject.invokeMethod(f, "clampAll")
        self.assertLessEqual(f.property("size"), 1.0)
