"""1.4.8: a fresh install starts (GitHub issue #1: "no such table: settings")."""
import os
import tempfile
import types
import unittest
from unittest import mock


class FreshInstallTests(unittest.TestCase):
    def setUp(self):
        import database as db
        self.db = db
        db.close_thread_connection()
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.db.close_thread_connection()
        self.env.stop()
        self.tmp.cleanup()

    def test_dashboard_builds_before_setup(self):
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.instance() or QGuiApplication([])
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        app = types.SimpleNamespace(engine=types.SimpleNamespace(hw=None), presence=None, play=lambda *a: None)
        Dashboard(app, LibraryModel(), TabsModel(), FrameProvider())   # raised OperationalError before 1.4.8
        self.assertFalse(self.db.db_exists())                          # so setup still runs

    def test_empty_file_left_by_the_crash_still_means_setup(self):
        self.db.conn()                                  # what 1.4.0-1.4.7 left behind: a database with no tables
        self.assertTrue(self.db.db_path().exists())
        self.assertFalse(self.db.db_exists())
        self.assertEqual(self.db.get_setting("theme", "x"), "x")
        self.db.init_db()
        self.assertTrue(self.db.db_exists())


if __name__ == "__main__":
    unittest.main()


class TourTests(unittest.TestCase):
    def test_setup_asks_for_the_tour_once(self):
        from pathlib import Path
        main = Path("main.py").read_text(encoding="utf-8")
        self.assertIn('db.set_setting("tour_pending", "1")', main.split("def finish_setup")[1].split("def ")[0])
        from ui.dashboard import SETTINGS
        self.assertIn("tour_pending", SETTINGS)
        dash = Path("ui/Dashboard.qml").read_text(encoding="utf-8")
        self.assertIn('Backend.setting("tour_pending") === "1"', dash)
        self.assertIn('Backend.setSetting("tour_pending", "")', dash)          # skipped or done: not again
        self.assertIn("onTourAsked", dash)
        self.assertIn("signal tourAsked()", Path("ui/SettingsView.qml").read_text(encoding="utf-8"))

    def test_tour_steps_skip_and_keys(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        QGuiApplication.instance() or QGuiApplication([])
        import ui
        eng = QQmlEngine()
        eng.rootContext().setContextProperty("Theme", ui.THEME)
        comp = QQmlComponent(eng)
        comp.setData(b"""import QtQuick
Item { width: 800; height: 600
  property int done: 0
  Rectangle { id: a; x: 100; y: 50; width: 80; height: 30 }
  Rectangle { id: hidden; visible: false; width: 10; height: 10 }
  Tour { id: t; objectName: "tour"; anchors.fill: parent; onFinished: parent.done++ }
  function go() { t.start([{ target: null, title: "Hi", body: "" }, { target: a, title: "A", body: "" },
                           { target: hidden, title: "gone", body: "" }, { target: function() { return a }, title: "F", body: "" }]) }
}""", QUrl.fromLocalFile(str(__import__("pathlib").Path("ui/x.qml").resolve())))
        root = comp.create()
        self.assertIsNotNone(root, comp.errors())
        from PySide6.QtCore import QObject
        tour = root.findChild(QObject, "tour")
        root.metaObject().invokeMethod(root, "go")
        self.assertEqual(tour.property("steps").property("length").toInt(), 3)   # the hidden part's stop is left out
        tour.metaObject().invokeMethod(tour, "go", __import__("PySide6.QtCore", fromlist=["Q_ARG"]).Q_ARG("QVariant", 1))
        QGuiApplication.processEvents()
        self.assertEqual(tour.property("step"), 1)
        hole = tour.property("hole")
        self.assertEqual((hole.x(), hole.y(), hole.width()), (92, 42, 96))   # the part, padded by 8
        tour.metaObject().invokeMethod(tour, "close")
        self.assertEqual(root.property("done"), 1)
