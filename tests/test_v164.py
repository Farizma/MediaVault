"""1.5.7: gallery delete X shows on a tile that slid under a still mouse, and a delete keeps the row where it was;
the wheel over a long synopsis scrolls its text; .nfo notes stay beside their fields and Update never reflows a file
Media Vault made; "Drama, Comedy" in one <genre> is two genres."""
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())

INFO = {"title": "The Long Quiet", "original_title": "静かな夜", "synopsis": "A keeper maps the coast.",
        "release_date": "2026-10-03", "certification": "18+", "genres": ["Drama"], "studios": ["North Pier"], "set": "",
        "actors": []}


def walk(it):
    for c in it.childItems():
        yield c
        yield from walk(c)


def spin(app, ms):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


class NfoLayoutTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.video = self.dir / "x.mp4"
        self.video.write_bytes(b"")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_notes_beside_fields_and_lined_up(self):
        from utils import nfo
        nfo.write({}, self.dir / "x.nfo", INFO)
        lines = (self.dir / "x.nfo").read_text(encoding="utf-8").splitlines()
        noted = [ln for ln in lines if "<!--" in ln and ln.lstrip().startswith("<") and not ln.lstrip().startswith("<!--")]
        self.assertGreater(len(noted), 8)
        short = [ln for ln in noted if nfo._width(ln[:ln.index("<!--")].rstrip()) < nfo.NOTE_COLUMN]
        self.assertEqual({nfo._width(ln[:ln.index("<!--")]) for ln in short}, {nfo.NOTE_COLUMN})   # Japanese counts as 2
        for ln in lines:                                   # no note sits alone on a line under a field
            s = ln.strip()
            if s.startswith("<!--") and s.endswith("-->"):
                self.assertIn("actors:", s)
        self.assertIn("<genre>Drama, Comedy</genre> becomes two genres", "\n".join(lines))

    def test_update_keeps_layout_and_your_additions(self):
        from utils import nfo
        nfo.write({}, self.dir / "x.nfo", INFO)
        p = self.dir / "x.nfo"
        t = p.read_text(encoding="utf-8")
        t = t.replace("<originalplot></originalplot>", "<originalplot>灯台</originalplot>")
        t = t.replace("<actor>\n    <name></name>", "<actor>\n    <name>Mara Ellison</name>")
        t = t.replace("</movie>", "  <rating>8.1</rating>\n</movie>")
        p.write_text(t, encoding="utf-8")
        item = {"file_path": str(self.video)}
        new = dict(INFO, genres=["Drama", "Mystery"])
        nfo.update(item, new)
        once = p.read_text(encoding="utf-8")
        nfo.update(item, new)
        self.assertEqual(once, p.read_text(encoding="utf-8"))          # the same file every time: nothing drifts
        r = nfo.read_file(p)
        self.assertEqual(r["genres"], ["Drama", "Mystery"])
        self.assertEqual(r["original_plot"], "灯台")
        self.assertEqual([a["name"] for a in r["actors"]], ["Mara Ellison"])
        self.assertIn("<rating>8.1</rating>", once)
        self.assertLess(once.index("<genre>Mystery</genre>"), once.index("<actor>"))

    def test_foreign_file_gets_the_template(self):
        """1.5.9: Update writes Media Vault's template for any .nfo (a backup of the old one first), keeping its
        cast, the fields the details leave empty, and tags Media Vault does not read."""
        from utils import nfo
        p = self.dir / "x.nfo"
        p.write_text("<movie><title>a</title><genre>Old</genre><studio>S</studio><mpaa>R</mpaa>"
                     "<actor><name>B</name></actor><fanart>f</fanart></movie>", encoding="utf-8")
        nfo.update({"file_path": str(self.video)}, dict(INFO, genres=["Drama", "Mystery"], certification=""))
        t = p.read_text(encoding="utf-8")
        self.assertIn(nfo.HEADER, t)
        self.assertIn("<genre>Mystery</genre>", t)
        self.assertIn("<mpaa>R</mpaa>", t)                          # the details had none: the file's stays
        self.assertIn("<name>B</name>", t)
        self.assertIn("<fanart>f</fanart>", t)
        self.assertNotIn("<genre>Old</genre>", t)

    def test_commas_in_one_genre_are_split(self):
        from utils import nfo
        p = self.dir / "x.nfo"
        p.write_text("<movie><title>a</title><genre>Drama, Comedy</genre><genre>Drama</genre></movie>", encoding="utf-8")
        self.assertEqual(nfo.read_file(p)["genres"], ["Drama", "Comedy"])


class NfoBoxSetTests(unittest.TestCase):
    """<set><name> puts a film in the box set of that name, made when there is none."""
    def setUp(self):
        import database as db
        db.init_db()
        with db._tx() as c:
            for t in ("media_items", "scanned_directories", "tags"):
                c.execute(f"DELETE FROM {t}")
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)

    def add(self, name, did, cid=None, cname=None):
        import database as db
        f = self.root / name
        f.write_bytes(b"")
        uid = db.file_id(f)
        db.add_items([{"uuid": uid, "file_path": db.norm(f), "parent_directory_id": did, "title": f.stem,
                       "media_type": "movie", "collection_id": cid, "collection_name": cname}], [])
        return uid

    def n(self, set_name):
        return {"title": "", "original_title": "", "plot": "", "original_plot": "", "release_date": "", "genres": [],
                "studios": [], "certification": "", "set": set_name, "actors": []}

    def test_set_named(self):
        import database as db
        did = db.add_directory(str(self.root), "Movies", False, [], "tmdb")
        self.add("a.mkv", did, 10, "Quiet Nights")
        self.assertEqual(db.set_named("  quiet   NIGHTS "), (10, "Quiet Nights"))       # the library's own, any case
        pending = {}
        one, two = db.set_named("Harbour", pending), db.set_named("Lighthouse", pending)
        self.assertLess(one[0], 0)
        self.assertNotEqual(one[0], two[0])                                              # new sets never share an id
        self.assertEqual(db.set_named("harbour", pending), one)                          # one name, one set

    def test_read_fills_and_read_nfo_moves(self):
        import database as db
        from utils import nfo
        did = db.add_directory(str(self.root), "Movies", False, [], "tmdb")
        loose = self.add("a.mkv", did)
        other = self.add("b.mkv", did)
        in_tmdb = self.add("c.mkv", did, 10, "TMDB Set")
        nfo.apply([loose], self.n("Quiet Nights"))
        nfo.apply([other], self.n("quiet nights"))
        nfo.apply([in_tmdb], self.n("Quiet Nights"))                                     # automatic: fills only
        a, b, c = (db.get_media(u) for u in (loose, other, in_tmdb))
        self.assertEqual((a["collection_name"], b["collection_id"]), ("Quiet Nights", a["collection_id"]))
        self.assertEqual(c["collection_id"], 10)
        nfo.apply([in_tmdb], self.n("Quiet Nights"), move_set=True)                      # Read .nfo: the .nfo wins
        self.assertEqual(db.get_media(in_tmdb)["collection_id"], a["collection_id"])

    def test_scan_makes_the_sets(self):
        from unittest import mock
        import database as db
        import watcher
        from utils import r18
        d = db.get_directory(db.add_directory(str(self.root), "JAV", True, ["titles", "sets"], "r18"))
        for code, name in (("ABC-001", "Office Stories"), ("ABC-002", "office stories"), ("ABC-003", "Harbour Tales")):
            (self.root / f"{code}.mp4").write_bytes(b"")
            (self.root / f"{code}.nfo").write_text(f"<movie><title>{code}</title><set><name>{name}</name></set></movie>",
                                                    encoding="utf-8")
        with mock.patch.object(r18, "lookup", return_value=None), mock.patch.object(watcher, "_headless", lambda: None):
            watcher.scan_directory(d)
        rows = {Path(r["file_path"]).stem: r for r in db.list_media(d["id"])}
        self.assertEqual(rows["ABC-001"]["collection_id"], rows["ABC-002"]["collection_id"])
        self.assertNotEqual(rows["ABC-001"]["collection_id"], rows["ABC-003"]["collection_id"])
        self.assertEqual({b["name"] for b in db.box_sets()}, {"Office Stories", "Harbour Tales"})


class WheelAndHoverTests(unittest.TestCase):
    def view(self, qml):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQuick import QQuickView
        import ui
        app = QGuiApplication.instance() or QGuiApplication([])
        f = ROOT / "ui" / "_v164_test.qml"
        f.write_text(qml, encoding="utf-8")
        self.addCleanup(f.unlink, missing_ok=True)
        v = QQuickView()
        v.engine().rootContext().setContextProperty("Theme", ui.THEME)
        v.setSource(QUrl.fromLocalFile(str(f)))
        self.assertEqual(v.errors(), [])
        v.show()
        spin(app, 100)
        return app, v

    def wheel(self, app, v, x, y, dy=-120):
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtTest import QTest
        QTest.mouseMove(v, QPoint(x, y))
        spin(app, 50)
        ev = QWheelEvent(QPointF(x, y), QPointF(v.mapToGlobal(QPoint(x, y))), QPoint(0, 0), QPoint(0, dy),
                         Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
        app.sendEvent(v, ev)
        spin(app, 400)

    def test_wheel_over_long_text_scrolls_the_text(self):
        long_text = "\\n".join("line %d" % i for i in range(60))
        app, v = self.view("""import QtQuick
Item { width: 400; height: 600
  Flickable { id: page; objectName: "page"; anchors.fill: parent; contentHeight: 2000
    SmoothWheel { view: page }
    Area { objectName: "long"; y: 20; width: 300; height: 104; text: "%s" }
    Area { objectName: "short"; y: 200; width: 300; height: 104; text: "one line" } } }""" % long_text)
        items = {i.objectName(): i for i in walk(v.rootObject())}
        page, long_box = items["page"], items["long"]
        self.wheel(app, v, 100, 60)
        self.assertGreater(long_box.property("contentItem").property("contentY"), 0)   # the text moved
        self.assertEqual(page.property("contentY"), 0)                                  # the page did not
        self.wheel(app, v, 100, 240)
        self.assertGreater(page.property("contentY"), 0)       # a box whose text fits leaves the wheel to the page

    def test_gallery_row_logic(self):
        dv = (ROOT / "ui/DetailView.qml").read_text(encoding="utf-8")
        self.assertIn("HoverHandler { id: galleryHover }   // inside a ListView it sits on the moving contents: use its window position", dv)
        self.assertIn("visible: shot.over", dv)
        self.assertIn("galleryList.keepX = galleryList.contentX; Backend.removeGalleryImage", dv)
        # the same row logic, live: a rebuilt row under a still mouse shows the tile as hovered, and keeps its place
        app, v = self.view("""import QtQuick
Item { width: 600; height: 200
  ListView { id: galleryList; objectName: "row"; anchors.fill: parent; orientation: ListView.Horizontal; spacing: 10
    property var items: [1,2,3,4,5,6,7,8,9,10]
    model: items
    property real keepX: -1
    property bool reloaded: false
    function restore() {
        if (keepX < 0 || !reloaded || count === 0) return
        contentX = Math.max(originX, Math.min(originX + Math.max(0, contentWidth - width), keepX))
        keepX = -1; reloaded = false
    }
    onModelChanged: { reloaded = true; Qt.callLater(restore) }
    onContentWidthChanged: Qt.callLater(restore)
    HoverHandler { id: galleryHover }   // inside a ListView it sits on the moving contents: use its window position
    delegate: Rectangle { id: shot; width: 160; height: 90; objectName: "t" + modelData
      readonly property bool over: {
          if (!galleryHover.hovered) return false
          var p = galleryHover.point.scenePosition, cx = galleryList.contentX, mx = x
          var q = shot.mapFromItem(null, p.x, p.y)
          return cx === cx && mx === mx && q.x >= 0 && q.y >= 0 && q.x < width && q.y < height
      }
      MouseArea { id: area; anchors.fill: parent; hoverEnabled: true } } } }""")
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest
        row = [i for i in walk(v.rootObject()) if i.objectName() == "row"][0]
        row.setProperty("contentX", 340)
        spin(app, 50)
        QTest.mouseMove(v, QPoint(80, 40))
        spin(app, 50)
        row.setProperty("keepX", 340)
        row.setProperty("items", [1, 2, 4, 5, 6, 7, 8, 9, 10])          # one deleted: the row is rebuilt
        spin(app, 150)
        self.assertAlmostEqual(row.property("contentX"), 340, delta=1)
        tiles = [i.objectName() for i in walk(row) if i.objectName().startswith("t") and i.property("over")]
        # mouse at 80 + scrolled 340 = 420 into the row: the third tile (0-160, 170-330, 340-500) is "t4" now
        self.assertEqual(tiles, ["t4"])
        QTest.mouseMove(v, QPoint(560, 40))          # near the right edge: 900 into the row, the sixth tile ("t7")
        spin(app, 50)
        tiles = [i.objectName() for i in walk(row) if i.objectName().startswith("t") and i.property("over")]
        self.assertEqual(tiles, ["t7"])


if __name__ == "__main__":
    unittest.main()
