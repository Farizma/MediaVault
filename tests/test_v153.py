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
