"""MediaVault entry point.

1. setup.run_setup()             checks every requirement, installs what is missing, and refuses to
                                 start until it is all there (no skip)
2. single-instance lock          QLocalServer = a Windows named pipe. A second launch hands its file
                                 path to the first one and exits
4. QML app: wizard on first run (no media_vault.db yet), otherwise the dashboard; the player HUD is a
   second QML window that only appears during playback
"""
import atexit
import logging
import logging.handlers
import os
import sys
import threading
from pathlib import Path

import setup

PIPE_NAME = "MediaVaultSingleton"
SHOW = "\0show"  # message that means "just bring the window forward"


def restore_window(w, setting: str, show: bool = True) -> None:
    """The library window where it was last time (setting: "x,y,w,h,maximised"), if that screen is still there.
    show=False: a hidden window, which gets there when it is first shown."""
    from PySide6.QtGui import QWindow
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QGuiApplication
    try:
        x, y, width, height, maxed = (int(v) for v in setting.split(","))
    except ValueError:
        return
    g = QRect(x, y, max(width, w.minimumWidth()), max(height, w.minimumHeight()))
    if any(sc.availableGeometry().intersects(g) for sc in QGuiApplication.screens()):   # a monitor may be gone
        w.setGeometry(g)
    if maxed and show:
        w.showMaximized()
    elif maxed:
        w.setProperty("restoreTo", QWindow.Visibility.Maximized.value)


def first_frame(w) -> None:
    """Wait until the window has drawn once (the vault), so the work after this happens behind it."""
    from PySide6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    w.frameSwapped.connect(loop.quit)
    QTimer.singleShot(1500, loop.quit)          # a window that cannot draw (minimised, remote session) does not hold it up
    loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
    w.frameSwapped.disconnect(loop.quit)


class App:
    """Owns the long-lived services and connects them: watcher -> dashboard, player -> database."""

    def __init__(self, qapp, initial: str = ""):
        import database as db
        from player.player_engine import PlayerEngine
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        from ui.wizard import WizardController
        from watcher import Watcher

        self.db, self.initial, self.ready = db, initial, False
        self._closing = threading.Event()
        # started by opening a video in Windows (double-click, Open with): only the player shows; the library
        # window stays hidden and MediaVault ends with the player. Shown after all if it must be (setup, sign-in).
        self.player_only = bool(initial) and os.path.isfile(initial.strip().strip('"'))
        self.main_window = None
        self.qml_context = None
        self.frames, self.library, self.tabs = FrameProvider(), LibraryModel(), TabsModel()
        self.engine = PlayerEngine(self.resolve, self.frames)       # `engine` = the player (Dashboard reads engine.hw)
        self.engine.on_progress, self.engine.on_mark_intro = self.on_progress, self.on_mark_intro
        self.engine.on_mark_credits = lambda s, left: db.set_credits(s.credits_key, left) if s.credits_key else None
        self.engine.on_setting = db.set_setting
        self.engine.pipChanged.connect(self._pip_changed)
        self.dashboard = Dashboard(self, self.library, self.tabs, self.frames)
        self.wizard = WizardController()
        self.watcher = Watcher(lambda _ids: self.dashboard.libraryChanged.emit())
        self.updates = None
        self.presence = None        # Discord status, created once the database is open
        self._presence_item = (None, None)
        self.engine.closed.connect(self._after_playback)
        self.engine.stateChanged.connect(self._presence_tick)
        self.engine.closed.connect(lambda: self.presence and self.presence.update(None))
        self.engine.error.connect(self.dashboard.toast)
        self.engine.artChanged.connect(lambda _p: self.dashboard.libraryChanged.emit())
        self.wizard.finished.connect(self.finish_setup)
        self.dashboard.needsSetup = not db.db_exists()
        atexit.register(self.shutdown)

    # -- startup
    def attach(self, main_window, hud_window=None):
        self.main_window = main_window
        try:
            self.dashboard.hwnd = int(main_window.winId())     # Windows' sign-in prompt opens over the library
            import ui
            ui.DIALOG_OWNER = self.dashboard.hwnd               # and file choosers belong to it
        except Exception:
            pass
        self.dashboard.lockedChanged.connect(self._after_unlock)
        self.engine.hud = hud_window
        if self.player_only and not self.dashboard.needsSetup:
            main_window.setVisible(False)                 # main() never showed it
        else:
            self.player_only = False
            if not main_window.isVisible():
                main_window.show()
        if not self.dashboard.needsSetup:
            self.start_library()
        else:
            self.dashboard.mark_ready()        # first run: the vault opens onto the setup wizard

    def finish_setup(self, folders, options):
        db = self.db
        db.init_db()
        if options["tmdb_key"]:
            db.set_setting("tmdb_key", options["tmdb_key"])
        for f in folders:
            db.add_directory(f["path"], f["tab"], bool(f["scrape"]), f.get("parts"), "anilist" if f.get("anime") else "tmdb")
        if options["associate"]:
            self.set_file_types(True)
        db.set_setting("tour_pending", "1")       # the dashboard walks a new user through it once
        import version
        db.set_setting("last_version", version.VERSION)   # a new install: no "What's New" window
        self.start_library()

    def start_library(self):
        db = self.db
        db.init_db()
        from utils import hw_accelerator
        self.engine.level = int(hw_accelerator.resolve(db.get_setting("upscale_level"), self.engine.hw.level))
        self.engine.core_pref = db.get_setting("core") or "auto"
        self.engine.auto_credits = db.get_setting("auto_credits") != "0"
        self.engine.start_full = db.get_setting("start_fullscreen") != "0"
        self.engine.window_size = db.get_setting("player_window_size") or ""
        self.engine.at_end = db.get_setting("at_end") or "close"
        try:                                  # the last volume you set, whenever that was
            self.engine.volume = max(0, min(100, int(db.get_setting("volume") or 100)))
        except ValueError:
            pass
        try:
            scale, pos, box = (db.get_setting("sub_style") or "1.0,100,0").split(",")
            self.engine.sub = {"scale": float(scale), "pos": int(pos), "box": box == "1"}
        except ValueError:
            pass
        try:
            self.engine.audio_delay = max(-5.0, min(5.0, float(db.get_setting("audio_delay") or 0)))
            mode, peak, scene = (db.get_setting("hdr") or "tonemap,0,1").split(",")
            self.engine.hdr = {"mode": mode if mode in ("tonemap", "display") else "tonemap", "peak": int(peak), "scene": scene == "1"}
        except ValueError:
            pass
        self.engine.night = db.get_setting("night_mode") == "1"
        self.engine.blackout = db.get_setting("blackout") != "0"
        try:
            from PySide6.QtCore import QRect
            x, y, w, h = (int(v) for v in (db.get_setting("player_geometry") or "").split(","))
            self.engine.player_geo = QRect(x, y, w, h)
        except ValueError:
            pass
        try:                                  # "Open with" still pointing at this copy (it may have moved)
            setup.refresh_file_types()
        except Exception:
            logging.exception("file types")
        from utils.discord_presence import Presence
        self.presence = Presence(db.get_setting)
        self.ready = True
        self.dashboard.start()
        self.dashboard.whats_new_after_update()      # the first start on a newer version: what changed
        self.watcher.start()
        for d in db.list_directories():
            self.watcher.watch(d)
        threading.Thread(target=self._initial_scan, daemon=True, name="initial-scan").start()
        from utils import backup_manager
        backup_manager.start()
        self.updates = setup.UpdateDaemon(self._updates_found)
        self.updates.start()
        if self.initial:
            pending, self.initial = self.initial, None
            self.handle_arg(pending)            # kept back again (in self.initial) while MediaVault is locked

    def _presence_tick(self):
        """Feed the player state to the Discord status (it sends only real changes, rate limited)."""
        p, s, st = self.presence, self.engine.session, self.engine.state
        if not (p and p.enabled and s and st.get("active")):
            return
        if self._presence_item[0] != s.path:
            self._presence_item = (s.path, self.db.get_media(s.uuid) if s.uuid else None)
        item = self._presence_item[1] or {}
        if self._presence_item[0] != getattr(self, "_presence_privacy_for", None):   # once per file, not per tick
            import json as _json
            from utils.discord_presence import privacy
            try:
                modes = _json.loads(self.db.get_setting("discord_folders", "{}") or "{}")
                hidden = _json.loads(self.db.get_setting("discord_hide_tags", "[]") or "[]")
            except ValueError:
                modes, hidden = {}, []
            for d in self.db.private_dirs():          # a private tab never shows on Discord
                modes[str(d)] = "off"
            self._presence_privacy = privacy(item or None, self.db.tags_for(item["uuid"]) if item else (), modes,
                                             self.db.get_setting("discord_hide_adult", "1") != "0", hidden)
            self._presence_privacy_for = self._presence_item[0]
        kind = item.get("media_type", "clip")
        title = self.db.series_title(item["title"]) if kind == "show" else (item.get("title") or s.title)
        p.update({"title": title, "kind": kind, "episode": self.db.episode_suffix(item.get("title", "")).strip(),
                  "year": (item.get("release_date") or "")[:4], "position": st.get("position", 0),
                  "duration": st.get("duration", 0), "paused": st.get("paused", False), "speed": st.get("speed", 1.0),
                  "privacy": self._presence_privacy})

    def _initial_scan(self):
        from watcher import scan_directory
        changed = False
        for d in self.db.list_directories():
            try:
                changed |= bool(scan_directory(d))
            except Exception:
                logging.exception("scan failed for %s", d["folder_path"])
        # once after updating: adult OVAs already in AniList folders become box sets (episodes as films in the
        # 3D carousel), without waiting for Fetch missing. A failure (offline) leaves it for the next start.
        if self.db.get_setting("ova_sets_done") != "1":
            from watcher import convert_ova_series
            try:
                n = sum(convert_ova_series(d) for d in self.db.list_directories())
                self.db.set_setting("ova_sets_done", "1")
                if n:
                    from utils import tagrules
                    tagrules.retag_all()
                    changed = True
                    self.dashboard.toast.emit(f"{n} OVA series {'is' if n == 1 else 'are'} now box sets")
            except Exception:
                logging.warning("OVA box sets: will try again at the next start", exc_info=True)
        # once after updating to 1.5.9: MediaVault's own older .nfo files brought to today's template (in the background)
        if self.db.get_setting("nfo_template_2") != "1":
            def upgrade_nfos():
                from utils import nfo
                try:
                    n = sum(nfo.upgrade_many(self.db.list_media(d["id"])) for d in self.db.list_directories()
                            if "nfo" in self.db.scrape_opts(d))
                    self.db.set_setting("nfo_template_2", "1")
                    logging.info("%d .nfo files brought to the new template", n)
                except Exception:
                    logging.warning(".nfo upgrade: will try again at the next start", exc_info=True)
            threading.Thread(target=upgrade_nfos, daemon=True, name="nfo-upgrade").start()
        # once after updating to 1.5.13: a series split per season folder becomes one card
        if self.db.get_setting("series_regrouped") != "1":
            try:
                if self.db.regroup_series():
                    changed = True
                self.db.set_setting("series_regrouped", "1")
            except Exception:
                logging.warning("series regroup: will try again at the next start", exc_info=True)
        # once after updating to 1.5.7: names starting with a date ("25.07 Name") titled in full, not cut to "25"
        if self.db.get_setting("dated_titles_done") != "1":
            from watcher import retitle_dated
            try:
                if retitle_dated():
                    changed = True
                self.db.set_setting("dated_titles_done", "1")
            except Exception:
                logging.warning("dated titles: will try again at the next start", exc_info=True)
        # once after updating to 1.5.1: folder tags worked out again without date, code and long title folders
        if self.db.get_setting("autotag_v2_done") != "1":
            try:
                from utils import tagrules
                tagrules.retag_all()
                self.db.set_setting("autotag_v2_done", "1")
                changed = True
            except Exception:
                logging.warning("auto tags: will try again at the next start", exc_info=True)
        # once: banners for the box sets already in the library (new ones get theirs when scanned)
        if self.db.get_setting("set_banners_done") != "1":
            from watcher import fetch_set_banners
            try:
                if sum(fetch_set_banners(d) for d in self.db.list_directories() if d["should_scrape"]):
                    changed = True
                self.db.set_setting("set_banners_done", "1")
            except Exception:
                logging.warning("box set banners: will try again at the next start", exc_info=True)
        if changed:
            self.dashboard.libraryChanged.emit()
        # titles from before 2.0.0: what each file says about itself, for the automatic tags (carries on next start)
        from watcher import read_file_tags

        def wait():
            while self.engine.state.get("active") and not self._closing.wait(2):
                pass
        try:
            if read_file_tags(wait, self._closing.is_set) and not self._closing.is_set():
                self.dashboard.libraryChanged.emit()
        except Exception:
            logging.warning("reading file tags: will carry on at the next start", exc_info=True)

    # -- library
    def add_directory(self, path, tab=None, scrape=True, parts=None, source="tmdb"):
        from watcher import scan_directory
        db = self.db
        did = db.add_directory(path, tab or Path(path).name or path, scrape, parts, source)
        directory = db.get_directory(did)
        self.watcher.watch(directory)

        def scan():
            scan_directory(directory)
            self.dashboard.libraryChanged.emit()
        threading.Thread(target=scan, daemon=True, name="scan").start()
        self.dashboard.libraryChanged.emit()

    def remove_directory(self, dir_id):
        self.watcher.unwatch(dir_id)
        self.db.remove_directory(dir_id)
        self.dashboard.libraryChanged.emit()

    def move_folders(self, places):
        """Library folders that are somewhere else now ({folder id: new path}): everything in them follows. Backed up first."""
        from utils import backup_manager, moving
        from watcher import scan_directory
        before = {d["id"]: d["folder_path"] for d in self.db.list_directories()}
        places = {i: p for i, p in places.items() if p and i in before and self.db.norm(p) != before[i]}
        if not places:
            return 0
        if self.engine.state.get("active"):
            raise ValueError("stop the video first")
        backup_manager.run_backup("Before moving folders")
        ids = moving.relocate(self.db.conn(), places)
        moving.rename_pictures(ids)
        for i in places:
            self.watcher.unwatch(i)
            self.watcher.watch(self.db.get_directory(i))
        self.dashboard.libraryChanged.emit()

        def scan():
            for i in places:
                scan_directory(self.db.get_directory(i))
            self.dashboard.libraryChanged.emit()
        threading.Thread(target=scan, daemon=True, name="scan").start()
        return len(ids)

    # -- playback
    def play(self, path, from_start=False):
        self._start_over = self.db.norm(path) if from_start else None   # resolve() skips the resume point once
        self.engine.screen = self.main_window.screen() if self.main_window else None
        self.engine.play(path)

    def resolve(self, path):
        from player.player_engine import Session
        from utils import scraper
        db = self.db
        item = db.get_media_by_path(path) if self.ready else None
        if not item:  # opened from Explorer and not in the library: plays, but nothing is saved
            return Session(path=path, title=Path(path).stem)
        resume = item["last_position"] > 10 and not item["is_completed"] and getattr(self, "_start_over", None) != item["file_path"]
        self._start_over = None
        nxt = db.next_episode(item["uuid"])
        credits_key = os.path.dirname(item["file_path"]) if item["media_type"] == "show" else item["file_path"]
        return Session(path=item["file_path"], title=item["title"], uuid=item["uuid"],
                       credits=db.get_credits(credits_key), credits_key=credits_key,
                       start=max(0, item["last_position"] - 3) if resume else 0,
                       next_path=nxt["file_path"] if nxt else None, next_title=nxt["title"] if nxt else "",
                       intro=db.get_intro(os.path.dirname(item["file_path"])),
                       poster=scraper.poster_path(item), fanart=scraper.fanart_path(item))

    def on_progress(self, session, pos, dur, completed, watched):
        if session.uuid:
            self.db.save_progress(session.uuid, pos, completed)
            self.db.log_watch(session.uuid, watched)

    def on_mark_intro(self, session, start, end):
        self.db.set_intro(os.path.dirname(session.path), start, end)

    def _pip_changed(self, on: bool):
        """Picture in picture: only the small video window stays on screen; MediaVault minimises."""
        if self.player_only:
            return                                    # no library window showing: nothing to minimise
        if on and self.main_window and self.db.get_setting("pip_keep_library", "0") != "1":
            self.dashboard.minimizeWindow.emit()      # Settings > Playback can keep the library open to browse

    # -- the library window: same size and place as last time; closing it ends MediaVault, player included
    def _main_closing(self, *_):
        from PySide6.QtGui import QWindow
        w = self.main_window
        maxed = w.visibility() == QWindow.Visibility.Maximized
        g = w.property("normalGeo") if maxed else w.geometry()     # maximised: keep the size it returns to
        if not g or g.width() < 100:
            g = w.geometry()
        try:
            self.db.set_setting("window_geometry", f"{g.x()},{g.y()},{g.width()},{g.height()},{int(maxed)}")
        except Exception:
            logging.exception("save window size")
        self.quit()

    def _show_library(self):
        """The library window after all (a sign-in, or you asked for it): MediaVault no longer ends with the player."""
        self.player_only = False
        self.engine.player_only = False
        self.dashboard.raiseWindow.emit()

    def _after_playback(self):
        if self.player_only and self.main_window is not None and not self.main_window.isVisible():
            self.quit()                                   # opened from Windows: the player was all there was
            return
        self.dashboard.libraryChanged.emit()
        self.dashboard.raiseWindow.emit()

    def set_theme(self, theme_id: str) -> None:
        import ui
        db = self.db
        self.db.set_setting("theme", ui.apply_theme(theme_id, custom=ui.custom_from(db.get_setting)))
        if self.qml_context:
            self.qml_context.setContextProperty("Theme", ui.THEME)  # every binding on Theme.* updates live

    # -- upkeep
    def set_file_types(self, on: bool):
        try:
            (setup.register_file_types if on else setup.unregister_file_types)()
            self.dashboard.toast.emit("MediaVault added to \"Open with\"" if on else "File associations removed")
        except Exception as e:
            logging.exception("file types")
            self.dashboard.toast.emit(f"Could not change file associations: {e}")

    def _updates_found(self, found):
        self.dashboard.checkComponents()        # fills the update badge on Settings
        if found.get("app"):
            self.dashboard.toast.emit(f"MediaVault {found['app']} is available. Settings > About > Updates.")
            return
        names = ", ".join(found["packages"] + (["libmpv"] if found["mpv"] else []))
        self.dashboard.toast.emit(f"Updates available: {names}. Settings > About > Updates.")

    def restart(self):
        """Close and start again (to finish a rollback). The new copy starts once this one has gone."""
        import subprocess
        args = [sys.executable] + ([] if getattr(sys, "frozen", False) else [str(Path(__file__).resolve())]) + ["--restarted"]
        atexit.register(lambda: subprocess.Popen(args, close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)))
        self.quit()

    def quit(self):
        """MediaVault ends: the player and its windows go too (a picture-in-picture window never stays behind)."""
        from PySide6.QtGui import QGuiApplication
        self.shutdown()
        QGuiApplication.quit()

    def check_updates(self, manual=False):
        def work():
            try:
                found = setup.check_updates()
                if not (found["packages"] or found["mpv"] or found.get("app")):
                    self.dashboard.toast.emit("Everything is up to date")
                elif manual:  # the person asked, so apply
                    setup.apply_updates(found)
                    self.dashboard.toast.emit("Updated. Restart MediaVault to use the new versions.")
            except Exception as e:
                logging.exception("update check")
                self.dashboard.toast.emit(f"Update check failed: {e}")
        threading.Thread(target=work, daemon=True, name="update-check").start()

    # -- a second launch hands us a file
    def handle_arg(self, arg: str):
        """A file from "Open with" (or a second launch). Runs on the next event-loop pass, never inside the
        socket's signal, and never lets an error take the app down."""
        from watcher import is_video
        try:
            arg = (arg or "").strip().strip('"')
            if arg and arg != SHOW and os.path.isfile(arg) and is_video(arg):  # only ever play real video files
                if self.ready and not self.dashboard.locked:
                    self.engine.player_only = self.player_only
                    self.play(arg)                        # just the player: the library is not brought forward
                    self.engine.bring_to_front()          # over whatever you were doing when you opened it
                else:
                    self.initial = arg
                    if self.dashboard.locked:
                        self._show_library()              # sign in first, in the library window
            elif self.player_only and self.ready and self.engine.state.get("active"):
                pass                                      # a plain second launch while only the player shows
            else:
                self._show_library() if self.player_only else self.dashboard.raiseWindow.emit()
        except Exception:
            logging.exception("open with")
            self.dashboard.toast.emit("Could not open that file. Details are in media_vault.log.")

    def _after_unlock(self):
        """A file opened with "Open with" while MediaVault was locked plays once it is unlocked."""
        if not self.dashboard.locked and self.initial and self.ready:
            pending, self.initial = self.initial, None
            self.handle_arg(pending)

    def shutdown(self):
        self._closing.set()
        try:
            self.dashboard.stream.stop()
            self.engine.stop()
            if self.updates:
                self.updates.stop()
            self.watcher.stop()
        except RuntimeError:
            pass  # observer was never started (first-run wizard abandoned)


def setup_logging():
    import database as db
    handler = logging.handlers.RotatingFileHandler(db.data_dir() / "media_vault.log", maxBytes=1_000_000,
                                                   backupCount=2, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler],
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.excepthook = lambda *a: logging.critical("uncaught", exc_info=a)

    from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    levels = {QtMsgType.QtDebugMsg: logging.DEBUG, QtMsgType.QtInfoMsg: logging.INFO,
              QtMsgType.QtWarningMsg: logging.WARNING, QtMsgType.QtCriticalMsg: logging.ERROR,
              QtMsgType.QtFatalMsg: logging.CRITICAL}
    # Qt names the GPU and graphics API it draws with (QSG_INFO) as debug messages of these categories: keep them
    shown = ("qt.scenegraph.general", "qt.rhi.general")

    def handle(kind, ctx, msg):
        level = levels.get(kind, logging.INFO)
        if level == logging.DEBUG and getattr(ctx, "category", "") in shown:
            level = logging.INFO
        logging.getLogger("qt").log(level, msg)
    qInstallMessageHandler(handle)


def main() -> int:
    if "--restarted" in sys.argv:          # started by restart(): give the old copy a moment to let go of its files
        sys.argv.remove("--restarted")
        import time
        time.sleep(1.5)
    try:                                   # before any engine loads: finish updates that had to wait, delete what
        import utils                       # they moved aside, and swap in a rollback asked for last time
        setup.clean_replaced(utils.bin_dir())
        from utils import rollback
        rollback.apply_pending()
    except Exception:
        logging.exception("updates at start-up")
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if not setup.run_setup():
        return 1

    from PySide6.QtCore import QTimer, QUrl
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtWidgets import QApplication, QMessageBox

    os.environ.setdefault("QSG_INFO", "1")    # the log names the GPU and graphics API the interface draws with
    qapp = QApplication(sys.argv[:1])
    from PySide6.QtGui import QIcon
    qapp.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / "ui" / "brand" / "icon-256.png")))  # taskbar, title bars
    qapp.setApplicationName("MediaVault Collector")

    def send_to_primary() -> bool:
        sock = QLocalSocket()
        sock.connectToServer(PIPE_NAME)
        if not sock.waitForConnected(400):
            return False
        from utils import foreground
        foreground.allow()          # Explorer started this copy: let the running one come forward
        sock.write((os.path.abspath(arg) if arg else SHOW).encode("utf-8"))
        sock.waitForBytesWritten(2000)
        sock.disconnectFromServer()
        return True

    if send_to_primary():  # an instance is running: it plays the file and this process just ends
        return 0
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)  # only this Windows user may talk to us
    QLocalServer.removeServer(PIPE_NAME)
    if not server.listen(PIPE_NAME) and send_to_primary():  # lost a start-up race with another launch
        return 0

    setup_logging()

    import database as db
    import ui

    from utils import backup_manager
    restored = backup_manager.apply_pending_restore()   # a backup chosen last time: swap it in first

    if arg == "--reset-lock":              # forgot every sign-in: MediaVault.exe --reset-lock (see utils/applock.py)
        arg = ""
        if db.db_exists():
            db.init_db()
            from utils import applock
            if applock.enabled() and QMessageBox.question(
                    None, "MediaVault", "Turn off the MediaVault lock (password, Windows Hello, security keys and "
                    "passkeys)? Your library is not changed.") == QMessageBox.StandardButton.Yes:
                applock.reset()
    reduced = ui.detect_reduced_motion()  # the Windows "show animations" switch ...
    if db.db_exists():
        db.init_db()
        reduced = reduced or db.get_setting("reduce_motion") == "1"  # ... or our own setting
    ui.THEME["motion"] = 0 if reduced else 1
    ui.THEME["glass"] = not db.db_exists() or db.get_setting("hud_style") != "classic"
    try:                                   # the interface on the fast GPU of a two-GPU laptop (from the next start)
        from utils import gpu_pref
        logging.info("high-performance GPU: %s",
                     gpu_pref.apply(not db.db_exists() or db.get_setting("gpu_high_performance") != "0"))
    except Exception:
        logging.warning("could not set the GPU preference", exc_info=True)
    if db.db_exists():
        ui.apply_theme(db.get_setting("theme") or "", custom=ui.custom_from(db.get_setting))
    else:
        ui.apply_theme("")

    ui.load_fonts(qapp)
    QQuickStyle.setStyle("Basic")  # the only style that lets every control be re-skinned
    engine = QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("Theme", ui.THEME)
    engine.setInitialProperties({"visible": False})
    engine.load(QUrl.fromLocalFile(str(ui.QML_DIR / "Main.qml")))
    engine.setInitialProperties({})
    window = engine.rootObjects()[0] if engine.rootObjects() else None
    # the vault first, everything else behind it. Not for a video opened from Windows: only the player shows then
    only_player = db.db_exists() and bool(arg) and os.path.isfile(arg.strip().strip('"'))
    if window and db.db_exists():
        restore_window(window, db.get_setting("window_geometry") or "", show=not only_player)
    if window and not only_player:
        window.setVisible(True)
        first_frame(window)

    app = App(qapp, arg)
    engine.addImageProvider("frames", app.frames)
    from utils import cardcache
    engine.addImageProvider("card", cardcache.CardProvider())     # card-sized covers, cached (see utils/cardcache)
    app.qml_context = ctx
    for name, obj in (("Backend", app.dashboard), ("Library", app.library),
                      ("SearchResults", app.dashboard.search_model),
                      ("Tabs", app.tabs), ("Onboarding", app.wizard), ("Player", app.engine)):
        ctx.setContextProperty(name, obj)
    if window:
        window.setProperty("booted", True)               # builds the dashboard (or the first-start setup)
    engine.load(QUrl.fromLocalFile(str(ui.PLAYER_DIR / "Hud.qml")))
    if len(engine.rootObjects()) < 2:
        logging.critical("QML failed to load (see qt log lines above)")
        QMessageBox.critical(None, "MediaVault", "The interface failed to load. Details are in media_vault.log.")
        return 1
    qapp.setQuitOnLastWindowClosed(False)     # MediaVault ends when its library window closes (see App._main_closing)
    from ui.clickaway import ClickAway, DropSource
    app.click_away = ClickAway(qapp)                    # a click outside a text box saves it and ends the edit
    engine.rootObjects()[0].installEventFilter(app.click_away)
    app.drop_source = DropSource(app.dashboard, qapp)
    engine.rootObjects()[0].installEventFilter(app.drop_source)
    app.attach(engine.rootObjects()[0], engine.rootObjects()[1])

    def on_connection():
        while conn := server.nextPendingConnection():
            buf = bytearray()

            def done(c=conn, b=buf):                     # act on it from the event loop afterwards
                b.extend(bytes(c.readAll()))
                QTimer.singleShot(0, lambda: app.handle_arg(bytes(b).decode("utf-8", "ignore")))
                c.deleteLater()
            if conn.state() == QLocalSocket.LocalSocketState.UnconnectedState:   # sent while this copy was still starting
                done()
                continue
            conn.readyRead.connect(lambda c=conn, b=buf: b.extend(bytes(c.readAll())))
            conn.disconnected.connect(done)              # the whole message arrives before the sender disconnects
    server.newConnection.connect(on_connection)
    on_connection()                                      # a video opened while this one was still starting

    def load_engines():                                  # start-up only looked for their files (setup._looks_complete)
        broken = [n for n in ("mpv", "vlc") if not setup.has_lib(n)]
        if broken:
            logging.warning("video engine not loading: %s", ", ".join(broken))
    threading.Thread(target=load_engines, daemon=True, name="video-engines").start()
    if restored:
        app.dashboard.toast.emit("Your library is restored")
    code = qapp.exec()
    app.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
