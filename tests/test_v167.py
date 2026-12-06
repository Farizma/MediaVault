"""1.5.10: Edit details on an actor opens again (QML's list reached actorLabels as a QJSValue, which stopped it), and a
sheet's title (an actor's name) and the line under it can be selected."""
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())

import database as db  # noqa: E402


class FromQmlTests(unittest.TestCase):
    """Called the way the app calls it: from QML, with JavaScript arrays."""
    @classmethod
    def setUpClass(cls):
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.instance() or QGuiApplication([])
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        db.init_db()
        cls.d = Dashboard(types.SimpleNamespace(engine=types.SimpleNamespace(hw=None), presence=None, play=lambda *a: None),
                          LibraryModel(), TabsModel(), FrameProvider())

    def run_qml(self, body):
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        import ui
        eng = QQmlEngine()
        eng.addImportPath(str(ROOT / "ui"))
        eng.rootContext().setContextProperty("Backend", self.d)
        eng.rootContext().setContextProperty("Theme", ui.THEME)
        c = QQmlComponent(eng)
        c.setData(("import QtQuick\nQtObject { property var out: (function() { " + body + " })() }").encode(),
                  __import__("PySide6.QtCore", fromlist=["QUrl"]).QUrl.fromLocalFile(str(ROOT / "ui" / "_t.qml")))
        o = c.create()
        self.assertIsNotNone(o, c.errorString())
        self._keep = (eng, c, o)
        return o.property("out")

    def test_labels_from_a_javascript_list(self):
        got = self.run_qml('var r = Backend.actorLabels([["Born", "1990"], ["Height", ""]]); '
                           'return r ? Array.prototype.slice.call(r).join("|") : "nothing"')
        self.assertNotIn("Born", got.split("|"))
        self.assertNotIn("Height", got.split("|"))
        self.assertIn("Birthplace", got.split("|"))

    def test_together_preview_from_javascript(self):
        got = self.run_qml('var r = Backend.combineActorValues("list", [["Runa", "Luna Sato"], ["runa"]], "Luna"); '
                           'return Array.prototype.slice.call(r).join("|")')
        self.assertEqual(got, "Runa|Luna Sato")

    def test_sheet_title_selectable(self):
        sheet = (ROOT / "ui/Sheet.qml").read_text(encoding="utf-8")
        self.assertIn("Copyable { width: parent.width; text: root.title", sheet)
        self.assertIn("Copyable { width: parent.width; visible: root.sub", sheet)
        page = (ROOT / "ui/ActorPage.qml").read_text(encoding="utf-8")
        self.assertIn("catch (e) { labelIdeas = [] }", page)          # suggestions failing never stops editing


if __name__ == "__main__":
    unittest.main()
