"""1.5.6: gallery tiles and cast faces get hover again (the ‹ › arrows' layer took it), with a glow and a hand cursor."""
import os
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class HoverThroughArrowsTests(unittest.TestCase):
    def test_tiles_under_side_arrows_get_hover(self):
        from PySide6.QtCore import QPoint, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQuick import QQuickView
        from PySide6.QtTest import QTest
        import ui
        app = QGuiApplication.instance() or QGuiApplication([])
        test = ROOT / "ui" / "_hover_test.qml"
        test.write_text("""import QtQuick
Item { width: 600; height: 200
  ListView { id: list; anchors.fill: parent; orientation: ListView.Horizontal; model: 20; spacing: 10
    delegate: Rectangle { width: 160; height: 90; objectName: "d" + index
      property bool ma: area.containsMouse
      property bool hh: hov.hovered
      MouseArea { id: area; anchors.fill: parent; hoverEnabled: true }
      HoverHandler { id: hov } } }
  SideArrows { objectName: "arrows"; view: list } }""", encoding="utf-8")
        try:
            v = QQuickView()
            v.engine().rootContext().setContextProperty("Theme", ui.THEME)
            v.setSource(QUrl.fromLocalFile(str(test)))
            self.assertEqual(v.errors(), [])
            v.show()
            for x in (70, 75, 80):
                QTest.mouseMove(v, QPoint(x, 40))
                app.processEvents()
                time.sleep(0.03)

            def walk(it):
                for c in it.childItems():
                    yield c
                    yield from walk(c)
            items = list(walk(v.rootObject()))
            tile = [i for i in items if i.objectName() == "d0"][0]
            arrows = [i for i in items if i.objectName() == "arrows"][0]
            self.assertTrue(tile.property("ma"))           # MouseArea hover (gallery)
            self.assertTrue(tile.property("hh"))           # HoverHandler hover (cast faces)
            self.assertTrue(arrows.property("hovered"))    # and the arrows still know (scroll bars on hover)
        finally:
            test.unlink(missing_ok=True)

    def test_glow_and_cursor(self):
        dv = (ROOT / "ui/DetailView.qml").read_text(encoding="utf-8")
        self.assertEqual(dv.count("border.color: Theme.blue; opacity") + dv.count("opacity: shotArea.containsMouse ? 0.4 : 0")
                         + dv.count("opacity: faceHover.hovered ? 0.4 : 0"), 2)
        self.assertIn("cursorShape: Qt.PointingHandCursor; onClicked: lightbox.open(index)", dv)
        self.assertIn("HoverHandler { id: faceHover; cursorShape: Qt.PointingHandCursor }", dv)
        self.assertIn("HoverHandler { id: hover; parent: root.view }", (ROOT / "ui/SideArrows.qml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
