"""1.5.13: what a video does at its end (Settings > Playback > When a video ends: close, stay on black, loop), a
video opened from Windows shows only the player (the library stays hidden, Media Vault ends with the player), and
the tabs are centred on the window."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())


class FakeCore:
    name, level = "mpv", 0

    def __init__(self):
        self.at_end, self.seeks, self.paused = True, [], True

    def state(self):
        return "eof" if self.at_end else "playing"

    def ready(self):
        pass

    def pos(self):
        return 600.0 if self.at_end else 1.0

    def dur(self):
        return 600.0

    def playing(self):
        return not self.paused

    def seek(self, t, relative=False):
        self.seeks.append(t)
        self.at_end = False

    def set_paused(self, p):
        self.paused = p

    def set_shrink(self, v):
        pass

    def chapters(self):
        return []


class AtEndTests(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from player.player_engine import PlayerEngine, Session
        self.e = PlayerEngine(lambda p: None, None)
        self.e.core = FakeCore()
        self.e.session = Session(path="x.mkv", title="Film")
        self.e._chapters_checked = True
        self.saved, self.stopped = [], []
        for name, fn in (("_hud_alive", lambda: None), ("_save", lambda done=False, final=False: self.saved.append(done)),
                         ("stop", lambda: self.stopped.append(1)), ("_publish", lambda *a: None)):
            p = mock.patch.object(self.e, name, side_effect=fn)
            p.start()
            self.addCleanup(p.stop)

    def test_close(self):
        self.e.at_end = "close"
        self.e._tick()
        self.assertEqual((self.saved, self.stopped), ([True], [1]))

    def test_black_stays_and_counts_once(self):
        self.e.at_end = "black"
        for _ in range(3):
            self.e._tick()
        self.assertEqual(self.stopped, [])
        self.assertEqual(self.saved, [True])            # watched once, not every tick
        self.assertTrue(self.e._ended)
        self.e.replay()
        self.assertEqual((self.e.core.seeks, self.e.core.paused, self.e._ended), ([0], False, False))

    def test_loop(self):
        self.e.at_end = "loop"
        self.e._tick()
        self.assertEqual((self.stopped, self.saved, self.e.core.seeks, self.e.core.paused), ([], [True], [0], False))

    def test_next_episode_still_goes_on(self):
        self.e.at_end = "black"
        self.e.session.next_path = "next.mkv"
        with mock.patch.object(self.e, "_open", return_value=True) as op:
            self.e._tick()
        op.assert_called_once_with("next.mkv")
        self.assertFalse(self.e._ended)


class AutoScrollTests(unittest.TestCase):
    """Hold the wheel down and move: the view scrolls that way, faster further out; let go and it stops."""
    def test_middle_drag_scrolls_both_ways_and_stops(self):
        import time
        from PySide6.QtCore import QPoint, Qt, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQuick import QQuickView
        from PySide6.QtTest import QTest
        import ui
        app = QGuiApplication.instance() or QGuiApplication([])
        f = ROOT / "ui" / "_v170_auto.qml"
        f.write_text("""import QtQuick
Flickable { id: fl; width: 400; height: 600; contentHeight: 20000
  SmoothWheel { view: fl }
  Rectangle { width: 400; height: 20000; color: "#222" } }""", encoding="utf-8")
        self.addCleanup(f.unlink, missing_ok=True)
        v = QQuickView()
        v.engine().rootContext().setContextProperty("Theme", ui.THEME)
        v.setSource(QUrl.fromLocalFile(str(f)))
        v.show()

        def spin(ms):
            end = time.time() + ms / 1000
            while time.time() < end:
                app.processEvents()
                time.sleep(0.005)
        spin(100)
        fl = v.rootObject()
        QTest.mousePress(v, Qt.MiddleButton, Qt.NoModifier, QPoint(200, 200))
        for y in range(205, 300, 10):
            QTest.mouseMove(v, QPoint(200, y))
            spin(10)
        spin(300)
        down = fl.property("contentY")
        self.assertGreater(down, 200)
        QTest.mouseMove(v, QPoint(200, 110))
        spin(150)
        self.assertLess(fl.property("contentY"), down)                 # above the press point: back up
        QTest.mouseRelease(v, Qt.MiddleButton, Qt.NoModifier, QPoint(200, 110))
        spin(50)
        stopped = fl.property("contentY")
        spin(200)
        self.assertEqual(round(fl.property("contentY")), round(stopped))   # let go: it stops


class BoxSetNfoTests(unittest.TestCase):
    def test_nfo_buttons_for_a_film_in_a_box_set(self):
        dv = (ROOT / "ui/DetailView.qml").read_text(encoding="utf-8")
        self.assertIn('visible: japanese || (root.info.nfo || "") !== ""', dv)            # no longer hidden with the set's synopsis
        self.assertNotIn('visible: !parent.episodeOnly && (japanese || root.info.nfo === "has")', dv)


class SearchBackToTabTests(unittest.TestCase):
    """Leaving the Search page: no recycled card from the results shows up in the tab (it kept the result it showed)."""
    def test_no_stale_cards(self):
        import time
        from PySide6.QtCore import QAbstractListModel, QByteArray, QMetaObject, QModelIndex, Qt, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQuick import QQuickView
        app = QGuiApplication.instance() or QGuiApplication([])

        class M(QAbstractListModel):
            def __init__(self, prefix, n):
                super().__init__()
                self.rows = [f"{prefix}{i}" for i in range(n)]

            def rowCount(self, p=QModelIndex()):
                return len(self.rows)

            def data(self, i, r=Qt.DisplayRole):
                return self.rows[i.row()] if r == Qt.UserRole + 1 else None

            def roleNames(self):
                return {Qt.UserRole + 1: QByteArray(b"title")}
        dash = (ROOT / "ui/Dashboard.qml").read_text(encoding="utf-8")
        self.assertIn("reuseItems: !swapping", dash)                      # the app's grid does what this one does
        self.assertIn("function exitSearch() { swapGrid(false)", dash)
        f = ROOT / "ui" / "_v170_pool.qml"
        f.write_text("""import QtQuick
GridView { id: grid; width: 400; height: 300; cellWidth: 100; cellHeight: 100; cacheBuffer: 200
  property bool search: true
  property bool swapping: false
  reuseItems: !swapping
  model: search ? SearchM : TabM
  function back() { swapping = true; search = false; Qt.callLater(function() { swapping = false }) }
  delegate: Item { width: 100; height: 100; property string shown: title; objectName: "cell" } }""", encoding="utf-8")
        self.addCleanup(f.unlink, missing_ok=True)
        v = QQuickView()
        self._models = (M("search", 3000), M("tab", 50))
        v.engine().rootContext().setContextProperty("SearchM", self._models[0])
        v.engine().rootContext().setContextProperty("TabM", self._models[1])
        v.setSource(QUrl.fromLocalFile(str(f)))
        v.show()

        def spin(ms):
            end = time.time() + ms / 1000
            while time.time() < end:
                app.processEvents()
                time.sleep(0.005)
        g = v.rootObject()
        spin(100)
        for y in range(0, 6000, 150):                    # scrolled down the results, as you do
            g.setProperty("contentY", y)
            spin(5)
        QMetaObject.invokeMethod(g, "back")
        spin(50)
        g.setProperty("contentY", 0)
        spin(200)

        def items(it):
            for c in it.childItems():
                yield c
                yield from items(c)
        shown = [c.property("shown") for c in items(g) if c.objectName() == "cell" and c.isVisible()]
        self.assertTrue(shown)
        self.assertEqual([x for x in shown if str(x).startswith("search")], [])


class VolumeTests(unittest.TestCase):
    def test_last_volume_saved_and_loaded(self):
        import time
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        from player.player_engine import PlayerEngine
        saved = {}
        e = PlayerEngine(lambda p: None, None)
        e.on_setting = lambda k, v: saved.__setitem__(k, v)
        for v in (90, 70, 42):                       # a drag: written once, when it settles
            e.setVolume(v)
        self.assertNotIn("volume", saved)
        end = time.time() + 2
        while "volume" not in saved and time.time() < end:
            app.processEvents()
            time.sleep(0.01)
        self.assertEqual(saved["volume"], "42")
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn('self.engine.volume = max(0, min(100, int(db.get_setting("volume") or 100)))', main)


class PlayerOnlyTests(unittest.TestCase):
    def fake(self, player_only=True, visible=False, locked=False):
        import types
        calls = []
        sig = lambda name: types.SimpleNamespace(emit=lambda *a: calls.append(name))     # noqa: E731
        app = types.SimpleNamespace(
            player_only=player_only, ready=True, initial=None,
            main_window=types.SimpleNamespace(isVisible=lambda: visible),
            engine=types.SimpleNamespace(player_only=False, state={"active": True}, bring_to_front=lambda: None),
            dashboard=types.SimpleNamespace(locked=locked, raiseWindow=sig("raise"), libraryChanged=sig("changed"),
                                            toast=sig("toast")),
            quit=lambda: calls.append("quit"), play=lambda a: calls.append(("play", a)))
        import main
        app._show_library = lambda: main.App._show_library(app)
        return app, calls, main

    def test_plays_without_the_library_and_ends_with_it(self):
        app, calls, main = self.fake()
        video = Path(tempfile.mkdtemp()) / "clip.mp4"
        video.write_bytes(b"")
        main.App.handle_arg(app, str(video))
        self.assertEqual(calls, [("play", str(video))])            # no raise: the library stays hidden
        self.assertTrue(app.engine.player_only)
        main.App._after_playback(app)
        self.assertEqual(calls[-1], "quit")

    def test_locked_shows_the_library_and_stays(self):
        app, calls, main = self.fake(locked=True)
        video = Path(tempfile.mkdtemp()) / "clip.mp4"
        video.write_bytes(b"")
        main.App.handle_arg(app, str(video))
        self.assertEqual(calls, ["raise"])
        self.assertFalse(app.player_only)                            # now a normal session: no quit after
        main.App._after_playback(app)
        self.assertNotIn("quit", calls)

    def test_static(self):
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("main_window.setVisible(False)", main)
        self.assertIn("self.quit()                                   # opened from Windows", main)
        self.assertNotIn("                    self.dashboard.raiseWindow.emit()\n                    self.play(arg)", main)
        hud = (ROOT / "player/Hud.qml").read_text(encoding="utf-8")
        self.assertIn('win.st.playerOnly ? "Close"', hud)
        dash = (ROOT / "ui/Dashboard.qml").read_text(encoding="utf-8")
        self.assertIn("topBar.width / 2 - dash.gutter - parent.x - width / 2", dash)


if __name__ == "__main__":
    unittest.main()
