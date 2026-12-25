"""Theater playback for Qt.

Layout of a playback session:
  * a frameless FULLSCREEN native window (BlackWindow) that mpv / VLC render into via `wid`
  * a transparent always-on-top QML window (player/Hud.qml) drawn over it: the glass HUD
  * a click-through black window on every other monitor

mpv / VLC receive no input. All keys and mouse go to the QML HUD, which calls the slots below.
Everything runs on the GUI thread (one 150 ms QTimer): no player threads, nothing blocks.

Keys (handled in Hud.qml): Space pause, Left/Right seek 10 s, Up/Down volume 5 % (also the scroll wheel), N night mode, U upscaling level,
Tab skip intro, Enter next episode, C box art, Shift+C fanart, I mark intro, V VR view, Esc back.
"""
from __future__ import annotations

import ctypes
import logging
import os
import re
import json
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import (Property, QEasingCurve, QObject, QRect, QSize, QTimer, QVariantAnimation, Qt, Signal, Slot)
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QRasterWindow, QWindow

from utils import foreground, hw_accelerator as hw, scraper
from . import vr_detector

log = logging.getLogger(__name__)
COUNTDOWN = 15  # seconds before the end of an episode
_INTRO_CHAPTER = re.compile(r"^\W*(intro|opening|op|recap|previously)\b", re.I)
_CREDITS_CHAPTER = re.compile(r"^\W*(end\s*credits|credits|ending|outro|ed)\b", re.I)
SPEEDS = (0.5, 3.0)


VR_FORMAT_ROWS = [{"code": c, "label": lab} for c, lab, _ in vr_detector.FORMATS]


def vr_formats() -> dict:
    """{file path: format code} you picked in the player."""
    import database as db
    try:
        return dict(json.loads(db.get_setting("vr_formats", "{}") or "{}"))
    except (TypeError, ValueError):
        return {}


def window_size(setting: str, dpr: float, avail_w: int, avail_h: int):
    """Settings > Player window size ("1920x1080", in screen pixels) as a window size in Qt's units (screen pixels
    over the display scaling), no larger than the screen's free area; None for "remember" or anything unreadable."""
    import re
    m = re.fullmatch(r"\s*(\d{3,5})\s*[x\u00D7]\s*(\d{3,5})\s*", setting or "")
    if not m:
        return None
    dpr = dpr or 1.0
    w, h = int(m[1]) / dpr, int(m[2]) / dpr
    k = min(1.0, avail_w / w, avail_h / h)          # too big for the screen: shrunk, same shape
    return max(480, int(w * k)), max(270, int(h * k))


def locked_rect(edge: int, rect: tuple, frame: tuple, ratio: float, smallest: tuple, tallest: int) -> tuple:
    """The window rectangle while an edge is dragged, with the picture area kept at the video's shape. edge: WM_SIZING's
    code (1 left, 2 right, 3 top, 6 bottom, corners are sums); rect: (left, top, right, bottom) Windows proposes; frame: what the title
    bar and borders add (width, height); smallest, tallest: limits for the picture area."""
    left, top, right, bottom = rect
    w, h = right - left - frame[0], bottom - top - frame[1]
    if edge in (3, 6):                                  # top or bottom: the height leads
        w = h * ratio
    elif edge > 3:                                      # a corner: whichever way it was pulled further
        w = max(w, h * ratio)
    w = min(max(w, smallest[0], smallest[1] * ratio), max(tallest * ratio, smallest[0]))
    w, h = round(w) + frame[0], round(w / ratio) + frame[1]
    return (right - w if edge in (1, 4, 7) else left, bottom - h if edge in (3, 4, 5) else top,
            right if edge in (1, 4, 7) else left + w, bottom if edge in (3, 4, 5) else top + h)


@dataclass
class Session:
    path: str
    title: str = ""
    uuid: str | None = None          # None: file is not in the library (opened from Explorer)
    start: float = 0.0
    next_path: str | None = None
    next_title: str = ""
    intro: tuple[float, float] | None = None
    credits: float | None = None     # the credits start this many seconds before the end
    credits_key: str = ""            # where a credits mark is stored: the series folder, or the file
    poster: Path | None = None
    fanart: Path | None = None


# ------------------------------------------------------------------ windows and Windows APIs

class BlackWindow(QRasterWindow):
    """A black native window: the video surface (mpv / VLC draw into it), or a blackout on another monitor.
    The video window reports its moves and resizes (so the HUD follows it), its close button (stop), and hands
    keyboard focus to the HUD, which owns all input."""
    on_geometry = None
    on_close = None
    on_focus = None
    aspect = 0.0            # the video's width / height: dragging an edge keeps this shape (0 = any shape)

    def nativeEvent(self, event_type, message):
        if self.aspect and event_type == b"windows_generic_MSG":
            from ctypes import wintypes
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0214:                       # WM_SIZING: the rectangle can still be changed
                self._keep_shape(msg.hWnd, msg.wParam, wintypes.RECT.from_address(msg.lParam))
                return True, 1
        return False, 0

    def _keep_shape(self, hwnd, edge, r):
        from ctypes import wintypes
        outer, inner, k = wintypes.RECT(), wintypes.RECT(), self.devicePixelRatio()
        ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(outer))
        ctypes.windll.user32.GetClientRect(wintypes.HWND(hwnd), ctypes.byref(inner))
        frame = (outer.right - outer.left - inner.right, outer.bottom - outer.top - inner.bottom)
        r.left, r.top, r.right, r.bottom = locked_rect(
            edge, (r.left, r.top, r.right, r.bottom), frame, self.aspect, (self.minimumWidth() * k, self.minimumHeight() * k),
            int(self.screen().availableGeometry().height() * k) - frame[1])

    def paintEvent(self, _event):
        # QWindow has no rect(): fill by width and height. Any error must still end the painter, or Qt's backing
        # store stays mid-paint and the window freezes (the stuck black picture-in-picture box) or the app crashes.
        painter = QPainter(self)
        try:
            painter.fillRect(0, 0, self.width(), self.height(), QColor(0, 0, 0))
        finally:
            painter.end()

    def moveEvent(self, e):
        super().moveEvent(e)
        if self.on_geometry:
            self.on_geometry()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.on_geometry:
            self.on_geometry()

    def closeEvent(self, e):
        if self.on_close:
            self.on_close()
        super().closeEvent(e)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        if self.on_focus:
            self.on_focus()


def _black_window(screen, passive: bool) -> BlackWindow:
    w = BlackWindow()
    flags = Qt.FramelessWindowHint
    if passive:  # blackout: on top, no focus, mouse falls through
        flags |= Qt.Tool | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
    w.setFlags(flags)
    w.setScreen(screen)
    w.setGeometry(screen.geometry())
    return w


_ES_CONTINUOUS, _ES_SYSTEM, _ES_DISPLAY = 0x80000000, 0x1, 0x2


def keep_awake(on: bool) -> None:
    """SetThreadExecutionState. Always called from the GUI thread, which owns the flag."""
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(
            ctypes.c_uint(_ES_CONTINUOUS | ((_ES_SYSTEM | _ES_DISPLAY) if on else 0)))


# ------------------------------------------------------------------ playback cores (non-blocking)
# Both expose: load, ready, state, pos, dur, playing, set_paused, seek, tracks, set_sub, set_audio,
# chapters, frame, set_night, set_level, set_vf, set_shrink, close.   state(): playing | eof | closed

class MpvCore:
    name = "mpv"

    def __init__(self, wid: int, level: int, rtx: bool, night: bool, hdr: dict | None = None):
        import mpv
        self.rtx = rtx
        opts = hw.mpv_options(level, rtx, hdr_display=bool(hdr and hdr.get("mode") == "display"))
        self._vf = opts.pop("vf", None)
        self.d3d = bool(self._vf)  # level 3 needs the d3d11 surface chosen at start
        self.level = 3 if self.d3d else (2 if opts["scale"] == "spline36" else 1)
        self.p = mpv.MPV(wid=str(wid), input_default_bindings=False, input_vo_keyboard=False, osc=False,
                         osd_level=0, keep_open="yes", cursor_autohide="no", **opts)
        self._seek_to = None
        self._vr_shader = False
        self.next_vo = opts["vo"] == "gpu-next"
        if night:
            self.set_night(True)
        if hdr:
            self.set_hdr(hdr)

    def load(self, path, start, vf):
        self.p.vf = vf or (self._vf if self.level == 3 else "")  # d3d11vpp cannot sit behind software filters
        self.p.play(str(path))
        self._seek_to = start or None

    def ready(self):  # resume seek: applied once the file reports a duration
        if self._seek_to is not None and self.dur() > 0:
            self.p.command("seek", self._seek_to, "absolute")
            self._seek_to = None

    def state(self):
        try:
            return "eof" if self.p.eof_reached else "playing"
        except Exception:  # ShutdownError when mpv went away
            return "closed"

    def pos(self):
        try:
            return float(self.p.time_pos or 0)
        except Exception:
            return 0.0

    def dur(self):
        try:
            return float(self.p.duration or 0)
        except Exception:
            return 0.0

    def playing(self):
        try:
            return not self.p.pause
        except Exception:
            return False

    def set_paused(self, paused):
        self.p.pause = bool(paused)

    def seek(self, t, relative=False):
        self.p.command("seek", t, "relative" if relative else "absolute")

    def tracks(self, kind):
        found = [t for t in (self.p.track_list or []) if t.get("type") == kind]
        out = [{"id": t["id"], "title": t.get("title") or t.get("lang") or f"Track {t['id']}", "lang": t.get("lang") or "",
                "on": bool(t.get("selected"))} for t in found]
        if kind == "sub":
            from utils.subtitles import EXTS, LANGUAGES, language
            for t in out:                       # "eng" -> "English", and what the track or file is called
                name = LANGUAGES.get(language(t["lang"]))
                if t["title"].lower().endswith(EXTS):
                    t["title"] = t["title"].rpartition(".")[0]
                if name:
                    t["title"] = name if language(t["title"]) == language(t["lang"]) else f"{name} \u00B7 {t['title']}"
            out.insert(0, {"id": 0, "title": "Off", "on": not any(t["on"] for t in out)})
        return out

    def set_sub(self, track_id):
        self.p.sid = track_id if track_id else "no"

    def add_sub(self, path: str):
        self.p.command("sub-add", path, "select")

    def add_own_subs(self, video, files) -> bool:
        """The video's subtitle files mpv did not load by itself (downloaded ones, a second one in a language). The
        first is switched on when there is nothing else, as mpv does with a file beside the video. False: mpv is still on the video before."""
        if self.p.path != str(video):
            return False
        found = [t for t in self.p.track_list or [] if t.get("type") == "sub"]
        same = lambda p: os.path.normcase(os.path.normpath(p))                  # noqa: E731
        have = {same(t["external-filename"]) for t in found if t.get("external-filename")}
        for f in files:
            if same(f["path"]) not in have:
                self.p.command("sub-add", f["path"], "auto" if found else "select", f["name"], f["lang"])
                found.append(f)
        return True

    def set_audio(self, track_id):
        self.p.aid = track_id

    def set_video(self, track_id):
        self.p.vid = track_id

    def set_volume(self, v):
        self.p.volume = v

    def set_speed(self, x):
        self.p.speed = x

    def set_sub_style(self, scale, pos, box):
        self.p.sub_scale = scale
        self.p.sub_pos = int(pos)
        self.p.sub_border_style = "opaque-box" if box else "outline-and-shadow"
        self.p.sub_back_color = "#B3000000"

    def set_sub_delay(self, seconds):
        self.p.sub_delay = seconds

    def set_audio_delay(self, seconds):
        self.p.audio_delay = seconds

    def aspect(self) -> float:
        """Width / height of the picture as it is shown; 0 until the first frame."""
        return (self.p.dwidth or 0) / (self.p.dheight or 1)

    def hdr_kind(self):
        """HDR10 (PQ) or HLG for the playing video, "" for SDR. Dolby Vision files report PQ and show as HDR10."""
        try:
            params = self.p.video_params or {}
        except Exception:
            return ""
        if not params:
            return None   # not decoded yet: ask again on the next tick
        return {"pq": "HDR10", "hlg": "HLG"}.get(params.get("gamma", ""), "")

    def set_hdr(self, hdr: dict):
        """tonemap: fit HDR into an SDR screen (per-scene peak detection, chosen brightness).
        display: send HDR to an HDR screen untouched (needs gpu-next, chosen when the player starts)."""
        display = hdr.get("mode") == "display"
        if display and not self.next_vo:
            return "HDR screen mode starts with the next video"
        p = self.p
        p.target_colorspace_hint = "yes" if display else "no"
        p.tone_mapping = "auto" if self.next_vo else "bt.2390"
        p.hdr_compute_peak = "yes" if hdr.get("scene", True) else "no"
        peak = int(hdr.get("peak") or 0)
        p.target_peak = str(peak) if peak and not display else "auto"
        return ""

    def chapters(self):
        return list(self.p.chapter_list or [])

    def frame(self):
        return self.p.screenshot_raw()

    def set_night(self, on):
        self.p.af = hw.MPV_NIGHT_FILTER if on else ""

    def set_level(self, n):
        if n == 3 and not self.d3d:
            return "AI Ultra needs an RTX GPU and level 3 chosen in Settings before playback starts"
        o = hw.mpv_options(n, self.rtx)
        self.p.scale, self.p.cscale = o["scale"], o["cscale"]
        self.level = n
        self._apply_shaders()
        return f"Upscaling: {hw.LEVEL_NAMES[n]}"

    def _apply_shaders(self):
        """The upscaling shader of this level, then the VR view's (it must see the picture the upscaler made)."""
        shaders = [x for x in [hw.mpv_options(self.level, self.rtx).get("glsl_shaders", "")] if x]
        if self._vr_shader:
            shaders.append(vr_detector.SHADER)
        self.p.glsl_shaders = os.pathsep.join(shaders)

    def set_vf(self, vf):
        self.p.vf = vf or ""

    def set_vr(self, info, view, yaw, pitch, fov, moved=False):
        """How a 3D / VR video shows. The look-around view of a VR video runs on the GPU (vr_view.glsl, needs
        gpu-next), else in software (ffmpeg's v360). moved: only the direction or zoom changed."""
        look = info is not None and view == "look" and info.projection != "flat"
        if look and self.next_vo:
            if not (moved and self._vr_shader):
                self.p.vf = self._vf if self.level == 3 else ""
                self._vr_shader = True
                self._apply_shaders()
                self.p["video-aspect-override"] = "16:9"       # the shader draws a 16:9 view of one eye
            self.p["glsl-shader-opts"] = vr_detector.shader_opts(info, yaw, pitch, fov)
            return
        if self._vr_shader:
            self._vr_shader = False
            self._apply_shaders()
            self.p["video-aspect-override"] = "no"
        if look and moved:
            try:     # turn the view without rebuilding the filter (no hitch)
                for k, v in (("yaw", yaw), ("pitch", pitch), ("h_fov", fov), ("v_fov", round(vr_detector.v_fov(fov), 2))):
                    self.p.command("vf-command", "vr", k, str(v))
                return
            except Exception:
                log.debug("vf-command refused; rebuilding the VR filter", exc_info=True)
        self.p.vf = vr_detector.mpv_filter(info, view, yaw, pitch, fov) or (self._vf if self.level == 3 else "")

    def set_shrink(self, s):
        """0 = full window, 1 = small picture in the bottom-right corner (zoom is log2)."""
        p = self.p
        p.video_zoom = -1.9 * s
        p.video_align_x = s
        p.video_align_y = s
        p.video_margin_ratio_right = 0.02 * s
        p.video_margin_ratio_bottom = 0.03 * s

    def close(self):
        try:
            self.p.terminate()
        except Exception:
            log.debug("mpv terminate failed", exc_info=True)


class VlcCore:
    """Low-power core. Night mode re-opens the file at the same position (libvlc cannot toggle
    filters live). Upscaling levels and the shrinking corner picture are MPV-only."""
    name = "vlc"
    level = 1
    d3d = False

    def __init__(self, hwnd: int, night: bool):
        import vlc
        self.vlc, self._night, self._path = vlc, night, None
        self.inst = vlc.Instance(*hw.vlc_args(night))
        self.mp = self.inst.media_player_new()
        self.mp.set_hwnd(hwnd)
        self.mp.video_set_mouse_input(False)
        self.mp.video_set_key_input(False)
        self._seek_to = None
        self._volume = None

    def load(self, path, start, vf=None):
        self._path = str(path)
        media = self.inst.media_new(self._path)
        if self._night:
            media.add_option(":audio-filter=compressor")
        self.mp.set_media(media)
        self.mp.play()
        self._seek_to = start or None

    def ready(self):
        if self._volume is not None and self.mp.get_state() == self.vlc.State.Playing:
            self.mp.audio_set_volume(self._volume)
            self._volume = None
        if self._seek_to is not None and self.dur() > 0 and self.mp.get_state() == self.vlc.State.Playing:
            self.mp.set_time(int(self._seek_to * 1000))
            self._seek_to = None

    def state(self):
        s, S = self.mp.get_state(), self.vlc.State
        if s == S.Ended:
            return "eof"
        return "closed" if s in (S.Stopped, S.Error) else "playing"

    def aspect(self) -> float:
        for t in self.mp.get_media().tracks_get() or []:
            if t.type == self.vlc.TrackType.video:
                v = t.video.contents
                a = v.width * (v.sar_num or 1) / ((v.height or 1) * (v.sar_den or 1))
                return 1 / a if a and int(getattr(v.orientation, "value", v.orientation) or 0) >= 4 else a      # 4..7: turned on its side
        return 0.0

    def pos(self):
        return max(self.mp.get_time(), 0) / 1000

    def dur(self):
        return max(self.mp.get_length(), 0) / 1000

    def playing(self):
        return bool(self.mp.is_playing())

    def set_paused(self, paused):
        self.mp.set_pause(1 if paused else 0)

    def seek(self, t, relative=False):
        self.mp.set_time(int((self.pos() + t if relative else t) * 1000))

    def _described(self, items, current, off_label=None):
        out = [{"id": i, "title": (n.decode("utf-8", "ignore") if isinstance(n, bytes) else str(n)), "on": i == current}
               for i, n in (items or []) if i != -1]
        if off_label:
            out.insert(0, {"id": 0, "title": off_label, "on": current in (-1, 0)})
        return out

    def tracks(self, kind):
        if kind == "sub":
            return self._described(self.mp.video_get_spu_description(), self.mp.video_get_spu(), "Off")
        if kind == "video":
            return self._described(self.mp.video_get_track_description(), self.mp.video_get_track())
        return self._described(self.mp.audio_get_track_description(), self.mp.audio_get_track())

    def set_sub(self, track_id):
        self.mp.video_set_spu(track_id if track_id else -1)

    def add_sub(self, path: str):
        import vlc
        self.mp.add_slave(vlc.MediaSlaveType.subtitle, Path(path).as_uri(), True)

    def add_own_subs(self, video, files) -> bool:
        import vlc
        for f in files:
            if f["where"] or not f["named"]:    # VLC finds the ones beside the video, named after it, itself
                self.mp.add_slave(vlc.MediaSlaveType.subtitle, Path(f["path"]).as_uri(), False)
        return True

    def set_audio(self, track_id):
        self.mp.audio_set_track(track_id)

    def set_video(self, track_id):
        self.mp.video_set_track(track_id)

    def set_speed(self, x):
        self.mp.set_rate(x)

    def set_sub_style(self, scale, pos, box):
        pass  # libvlc fixes subtitle styling when the player is created; timing still works

    def set_sub_delay(self, seconds):
        self.mp.video_set_spu_delay(int(seconds * 1_000_000))

    def set_audio_delay(self, seconds):
        self.mp.audio_set_delay(int(seconds * 1_000_000))

    def hdr_kind(self) -> str:
        return ""   # libvlc does not report the transfer function; it tone-maps on its own

    def set_hdr(self, hdr: dict):
        return "HDR options need the MPV core"

    def set_volume(self, v):
        self._volume = int(v)
        self.mp.audio_set_volume(self._volume)  # ignored until audio starts; ready() applies it again

    def chapters(self):
        return []

    def frame(self):
        from PIL import Image
        fd, name = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        try:
            self.mp.video_take_snapshot(0, name, 0, 0)
            time.sleep(0.3)
            with Image.open(name) as im:
                return im.copy()
        finally:
            os.unlink(name)

    def set_night(self, on):
        self._night = on
        if self._path:
            self.load(self._path, self.pos(), None)

    def set_level(self, n):
        return "Upscaling levels need the MPV core (dedicated GPU)"

    def set_vf(self, vf):
        pass

    def set_vr(self, *a, **kw):
        pass

    def set_shrink(self, s):
        pass

    def close(self):
        for fn in (self.mp.stop, self.mp.release, self.inst.release):
            try:
                fn()
            except Exception:
                log.debug("vlc close step failed", exc_info=True)


# ------------------------------------------------------------------ engine

class PlayerEngine(QObject):
    """Exposed to QML as `Player`. `state` is one map the HUD binds to (refreshed every tick)."""
    stateChanged = Signal()
    closed = Signal()
    error = Signal(str)
    artChanged = Signal(str)
    pipChanged = Signal(bool)

    def __init__(self, resolve: Callable[[str], Session], frames, parent=None):
        """frames: ui.dvd_box.FrameProvider; resolve(path) -> Session comes from the app."""
        super().__init__(parent)
        self.resolve, self.frames = resolve, frames
        self.on_progress = None     # (session, pos, dur, completed, watched_seconds)
        self.on_mark_intro = None   # (session, start, end)
        self.on_mark_credits = None  # (session, seconds_before_end)
        self.on_setting = None      # (key, value): the app saves player preferences
        self.speed = 1.0
        self.sub = {"scale": 1.0, "pos": 100, "box": False}   # restored from settings by the app
        self.sub_delay = 0.0        # per file
        self.blackout = True        # black out the other monitors while playing (HUD button, remembered)
        self.fullscreen = False     # the theater opens as a window; F / double-click / HUD button go full screen
        self.player_geo = None      # QRect of the theater window last time (remembered by the app)
        self.hud = None             # the HUD's QQuickWindow, set by the app once QML is loaded
        self.audio_delay = 0.0      # lip sync: kept from file to file (it belongs to the speakers / headphones)
        self.hdr = {"mode": "tonemap", "peak": 0, "scene": True}   # restored from settings by the app
        self.start_full = True      # a video opens full screen (Settings > Playback can open it in a window)
        self.window_size = ""       # "1280x720" (screen pixels) for the window; "" = where and how big it was last
        self.at_end = "close"       # a video with nothing after it: close, black (stay on a black screen), loop
        self._ended = False         # this one reached its end and was kept open (black)
        self.player_only = False    # opened from Windows with the library hidden: closing ends MediaVault
        self.auto_credits = True    # series: the next-episode countdown starts where the credits start
        self.pip = False
        self._full_geo = None
        self.hw = hw.detect()
        self.level, self.night = self.hw.level, False
        self.volume = 100           # 0..100: the last one set, kept from file to file and from run to run
        self.core_pref = "auto"     # Settings: "auto" (what detect() recommends), "mpv" or "vlc"
        self.screen = None
        self.session: Session | None = None
        self.core = None
        self.win = None
        self.blackouts: list = []
        self._state = {"active": False}
        self._timer = QTimer(self)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._tick)
        self._volume_save = QTimer(self)               # Settings: the last volume, once the slider stops moving
        self._volume_save.setSingleShot(True)
        self._volume_save.setInterval(500)
        self._volume_save.timeout.connect(self._save_volume)
        self._shrink = QVariantAnimation(self)
        self._shrink.setDuration(350)
        self._shrink.setEasingCurve(QEasingCurve.OutCubic)
        self._shrink.valueChanged.connect(self._on_shrink)
        self._reset_file_state()
        self._toast = (0, "")
        self._vr = None
        self._vr_view = "left"
        self._vr_look = [0.0, 0.0, vr_detector.DEFAULT_FOV]     # yaw, pitch, horizontal field of view (degrees)
        self._hud_rebuilds = 0
        self._snap = None
        self._snap_kind = ""
        self._snap_id = 0
        self._snap_was_playing = False
        self._screen_geo = None
        self._tracks = ([], [], [])
        self._tracks_at = 0.0

    @Property("QVariantMap", notify=stateChanged)
    def state(self):
        return self._state

    @property
    def running(self) -> bool:
        return self.core is not None

    def _reset_file_state(self):
        self._ended = False
        self._go_next = False
        self._subs_for = None
        self._sub_last = 0          # the subtitles the CC button switches back on
        self._mark_start = None
        self._chapters_checked = False
        self._loaded_at = time.monotonic()
        self._last_tick = 0.0
        self._last_save = time.monotonic()
        self._acc = 0.0
        self._pos = self._dur = 0.0
        self._shrink_to = 0.0
        self._shrunk = 0.0
        self._credits_at = None
        self._in_credits = False
        self._hdr_seen = None

    # -- start / stop
    @Slot(str)
    def play(self, path: str):
        if self.core:  # a second file was opened while playing: switch inside the same window
            self._save()
            self._open(path)
        else:
            self._start(path)

    def _window_geometry(self, screen):
        """Where the theater window opens: where it was last time if that is still on a screen, else centred over
        most of the screen MediaVault is on."""
        a = screen.availableGeometry()
        size = window_size(self.window_size, screen.devicePixelRatio(), a.width(), a.height())
        if size:                                    # Settings > Player window size: that size, centred
            w, h = size
            return QRect(a.x() + (a.width() - w) // 2, a.y() + (a.height() - h) // 2, w, h)
        g = self.player_geo
        full = [sc.geometry().size() for sc in QGuiApplication.screens()]     # 2.0.1 and older could save the full screen's size
        if g and g.width() >= 360 and g.size() not in full and any(sc.availableGeometry().intersects(g) for sc in QGuiApplication.screens()):
            return g
        w, h = int(a.width() * 0.8), int(a.height() * 0.8)
        return QRect(a.x() + (a.width() - w) // 2, a.y() + (a.height() - h) // 2, w, h)

    def _start(self, path):
        screen = self.screen or QGuiApplication.primaryScreen()
        self.win = BlackWindow()
        self.win.setTitle("MediaVault Collector")
        self.win.setScreen(screen)
        self.win.setMinimumSize(QSize(480, 270))
        self.win.setGeometry(self._window_geometry(screen))
        self.win.on_geometry = self._sync_geometry
        self.win.on_close = lambda: QTimer.singleShot(0, self.stop)     # the window's own close button
        self.win.on_focus = self._focus_hud
        self.fullscreen = False
        self.win.show()                       # shown as a window first, so leaving full screen has a size to go back to
        if self.start_full:
            self._enter_fullscreen(screen)
        wid = int(self.win.winId())
        if self.hud is not None:
            # a fresh native HUD window each time, owned by this video window (always above it, never behind).
            # Windows takes an owned window down with its owner, so the HUD left from the last video (or one that
            # Windows destroyed: "External WM_DESTROY") must not be reused: it would never show again.
            self.hud.destroy()
            self.hud.setTransientParent(self.win)
        self._hud_rebuilds = 0
        self.blackouts = []
        for other in QGuiApplication.screens():
            if other is not screen:
                b = _black_window(other, passive=True)
                if self.blackout:
                    b.show()
                self.blackouts.append(b)
        try:
            self.core = self._make_core(wid)
        except Exception as e:
            self._teardown()
            self.error.emit(str(e))
            return
        self._screen_geo = self.win.geometry()
        if not self._open(path):
            self.stop()
            return
        self._timer.start()
        self._raise_hud()

    def _make_core(self, wid):
        first = hw.resolve(self.core_pref, self.hw.backend)
        other = "vlc" if first == "mpv" else "mpv"
        errors = []
        for name in (first, other):  # the other core is the fallback if the first will not start
            try:
                if name == "mpv":
                    return MpvCore(wid, self.level, self.hw.rtx, self.night, self.hdr)
                return VlcCore(wid, self.night)
            except Exception as e:  # missing DLL, bad option
                errors.append(f"{name}: {e}")
                log.warning("%s core unavailable", name, exc_info=True)
        raise RuntimeError("Neither libmpv nor libvlc could be loaded. " + "; ".join(errors))

    def _open(self, path) -> bool:
        s = self.resolve(path)
        if s is None:
            return False
        self._shrink.stop()
        self.core.set_shrink(0)
        self._reset_file_state()
        self.session = s
        self._vr = vr_detector.detect(s.path)
        own = vr_formats().get(os.path.normcase(os.path.abspath(s.path)))          # a format you picked for this file in the player
        if own is not None:
            try:
                self._vr = vr_detector.by_code(own)
            except KeyError:
                pass
        self._vr_view = (vr_detector.views(self._vr) or ("left",))[0]
        self._vr_look = [0.0, 0.0, vr_detector.DEFAULT_FOV]
        self.core.load(s.path, s.start, None)
        if self._vr is not None and self.core.name == "mpv":
            try:
                self._apply_vr()
                if self._vr_view == "look":
                    self._say(vr_detector.label(self._vr) + ": drag to look around \u00B7 Ctrl + wheel to zoom \u00B7 R to face forward")
            except Exception:
                log.warning("VR view not applied", exc_info=True)
        self._apply_volume()
        self.sub_delay = 0.0
        self._credits_at = None
        for apply in (lambda: self.core.set_speed(self.speed), lambda: self.core.set_sub_delay(0.0),
                      lambda: self.core.set_audio_delay(self.audio_delay),
                      lambda: self.core.set_sub_style(self.sub["scale"], self.sub["pos"], self.sub["box"])):
            try:
                apply()
            except Exception:
                log.debug("player option not applied", exc_info=True)
        return True

    def _apply_volume(self):
        try:
            self.core.set_volume(self.volume)
        except Exception:  # VLC refuses volume until its audio output exists; the next change retries
            log.debug("volume not applied yet", exc_info=True)

    @Slot()
    def stop(self):
        if not self.core and not self.win:
            return
        if self.player_geo and self.on_setting:
            g = self.player_geo
            self.on_setting("player_geometry", f"{g.x()},{g.y()},{g.width()},{g.height()}")
        self._save_volume()
        self._timer.stop()
        self._save(final=True)
        self._teardown()
        self.session = None
        self.pip = False
        self._state = {"active": False}
        self.stateChanged.emit()
        self.closed.emit()

    def _teardown(self):
        keep_awake(False)
        if self.core:
            self.core.close()
            self.core = None
        if self.win:
            self.win.on_close = self.win.on_geometry = self.win.on_focus = None
        if self.hud is not None:
            # before its owner goes: Windows would destroy the HUD's native window along with the video window
            self.hud.destroy()
            self.hud.setTransientParent(None)
        for w in [self.win, *self.blackouts]:
            if w:
                w.close()
        self.win, self.blackouts = None, []
        self.fullscreen = False

    # -- tick
    def _hud_alive(self):
        """The HUD's native window can still be destroyed from outside (Windows does it to an owned window when
        its owner is re-created). Qt keeps the dead window and never shows it again: build a new one."""
        h = self.hud
        if h is None or self.win is None or not self._state.get("active"):
            return
        if (h.isVisible() and int(h.winId() or 0)) or self._hud_rebuilds >= 3:
            return
        self._hud_rebuilds += 1
        log.warning("HUD window was lost; making a new one")
        h.destroy()
        h.setTransientParent(self.win)
        h.setVisible(True)
        self._raise_hud()

    def _tick(self):
        c, s = self.core, self.session
        if not c or not s:
            return
        self._hud_alive()
        state = c.state()
        if state == "closed":
            return self.stop()
        c.ready()
        pos, dur, playing = c.pos(), c.dur(), c.playing()
        self._pos, self._dur = pos, dur
        now = time.monotonic()
        if playing and self._last_tick:
            self._acc += min(now - self._last_tick, 1.0)  # time really spent playing
        self._last_tick = now
        keep_awake(playing)
        if dur == 0 and now - self._loaded_at > 20:
            self.error.emit(f"Could not play {os.path.basename(s.path)}")
            return self.stop()
        if dur and not self._chapters_checked:
            self._intro_from_chapters()
        left = dur - pos
        # credits: once they start, a series counts down into the next episode right away
        credits_start = dur - s.credits if (s.credits and dur > s.credits) else None
        in_credits = credits_start is not None and pos >= credits_start
        if in_credits and self._credits_at is None:
            self._credits_at = now
        elif credits_start is not None and pos < credits_start - 2:
            self._credits_at = None          # seeked back out of the credits
        credit_count = None
        if s.next_path and self.auto_credits and self._credits_at is not None:
            credit_count = COUNTDOWN - (now - self._credits_at)
            if credit_count <= 0:
                self._go_next = True
        end_count = left if (dur > 2 * COUNTDOWN and 0 < left <= COUNTDOWN) else None
        counting = bool(s.next_path and (credit_count is not None or end_count is not None))
        remaining = min(x for x in (credit_count, end_count) if x is not None) if counting else 0
        self._in_credits = in_credits
        self._animate_shrink(1.0 if counting else 0.0)
        if state == "eof" and not s.next_path and self.at_end in ("black", "loop"):
            if not self._ended:                          # once, as it reaches the end
                self._save(done=True)
                if self.at_end == "loop":
                    self.core.seek(0)                    # from the top again, still counted as watched
                    self.core.set_paused(False)
                    self._publish(0, dur, True, 0)
                    return
                self._ended = True                       # black: the player stays, the picture goes
            self._publish(pos, dur, False, 0)
            return
        if self._ended and state != "eof":
            self._ended = False                          # seeked back in from the black end screen
        if state == "eof" or (self._go_next and s.next_path):
            self._save(done=state == "eof")
            if not s.next_path or not self._open(s.next_path):
                return self.stop()
            return
        self._go_next = False
        if now - self._last_save >= 5:
            self._save()
        self._publish(pos, dur, playing, int(max(0, remaining)) + 1 if counting else 0)

    def _animate_shrink(self, target):
        if target != self._shrink_to:
            self._shrink_to = target
            self._shrink.stop()
            self._shrink.setStartValue(float(self._shrunk))
            self._shrink.setEndValue(float(target))
            self._shrink.start()

    def _on_shrink(self, value):
        self._shrunk = float(value)
        if self.core:
            self.core.set_shrink(self._shrunk)

    def _intro_from_chapters(self):
        """Auto skip: a chapter called Intro / Opening / Recap becomes this folder's skip bookmark, and one
        called Credits / Ending / Outro (in the second half) marks where the credits start."""
        self._chapters_checked = True
        s = self.session
        chapters = self.core.chapters()
        if not s.credits:
            for ch in chapters:
                start = float(ch.get("time") or 0)
                if _CREDITS_CHAPTER.match(ch.get("title") or "") and self._dur * 0.5 < start < self._dur - 5:
                    s.credits = self._dur - start
                    if self.on_mark_credits:
                        self.on_mark_credits(s, s.credits)
                    break
        if s.intro:
            return
        for i, ch in enumerate(chapters[:-1]):
            start, end = float(ch.get("time") or 0), float(chapters[i + 1].get("time") or 0)
            if _INTRO_CHAPTER.match(ch.get("title") or "") and 10 <= end - start <= 300:
                s.intro = (start, end)
                if self.on_mark_intro:
                    self.on_mark_intro(s, start, end)
                return

    def _save(self, done=False, final=False):
        s = self.session
        if s and self.on_progress:
            try:
                credits = s.credits and self._dur > s.credits and self._pos >= self._dur - s.credits
                completed = done or bool(credits) or (self._dur > 0 and self._dur - self._pos <= COUNTDOWN)
                self.on_progress(s, self._pos, self._dur, completed, self._acc)
            except Exception:
                log.exception("saving progress failed")
        self._acc = 0.0
        self._last_save = time.monotonic()

    def _publish(self, pos, dur, playing, countdown):
        s, c, now = self.session, self.core, time.monotonic()
        if dur > 0 and self._subs_for != s.path:         # the file is open: once, its own subtitle files
            try:
                from utils import subtitles
                if c.add_own_subs(s.path, subtitles.files_for(s.path)):
                    self._subs_for, self._tracks_at = s.path, 0
            except Exception:
                self._subs_for = s.path
                log.warning("subtitle files not added", exc_info=True)
        if now - self._tracks_at > 2:
            try:
                self._tracks = (c.tracks("sub"), c.tracks("audio"), c.tracks("video"))
                self._set_aspect(c.aspect())
            except Exception:
                log.debug("track list failed", exc_info=True)
            self._tracks_at = now
        g = self._screen_geo
        intro = bool(s.intro and s.intro[0] <= pos < s.intro[1] - 1)
        self._state = {
            "active": True, "x": g.x(), "y": g.y(), "w": g.width(), "h": g.height(),
            "title": s.title, "position": pos, "duration": dur, "paused": not playing,
            "subs": self._tracks[0], "audio": self._tracks[1], "video": self._tracks[2],
            "night": self.night, "core": c.name, "level": c.level, "levelNames": hw.LEVEL_NAMES, "volume": self.volume,
            "speed": self.speed, "subScale": self.sub["scale"], "subPos": self.sub["pos"], "subBox": self.sub["box"],
            "subDelay": self.sub_delay, "subStyleOk": c.name == "mpv", "pip": self.pip,
            "audioDelay": self.audio_delay, "blackout": self.blackout, "screens": len(self.blackouts) + 1,
            "fullscreen": self.fullscreen, "hdr": self._hdr_kind(), "hdrMode": self.hdr["mode"],
            "hdrPeak": self.hdr["peak"], "hdrScene": self.hdr["scene"], "hdrOk": c.name == "mpv",
            "creditsActive": bool(self._in_credits and not s.next_path), "hasCredits": bool(s.credits),
            "introActive": intro, "autoplayLeft": countdown, "nextTitle": s.next_title,
            "shrink": self._shrunk, "vr": self._vr is not None and c.name == "mpv", "vrView": self._vr_view,
            "vrLook": self._vr_view == "look" and self._vr is not None and c.name == "mpv",
            "vrLabel": vr_detector.label(self._vr), "vrViews": list(vr_detector.views(self._vr)),
            "vrFormat": vr_detector.code_of(self._vr), "vrFormats": VR_FORMAT_ROWS, "canVr": c.name == "mpv",
            "vrYaw": self._vr_look[0], "vrPitch": self._vr_look[1], "vrFov": self._vr_look[2],
            "toastId": self._toast[0], "toast": self._toast[1],
            "snapshot": self._snap_kind, "snapId": self._snap_id,
            "ended": self._ended,                        # at the end, kept on a black screen (Settings > At the end)
            "playerOnly": self.player_only,              # no library behind: Back / Esc close MediaVault
        }
        self.stateChanged.emit()

    def _say(self, text):
        self._toast = (self._toast[0] + 1, text)

    # -- slots called by Hud.qml
    @Slot()
    def togglePause(self):
        if self.core:
            self.core.set_paused(self.core.playing())

    @Slot(float)
    def seekTo(self, seconds: float):
        if self.core:
            self.core.seek(max(0.0, seconds))

    @Slot(float)
    def seekBy(self, seconds: float):
        if self.core:
            self.core.seek(seconds, relative=True)

    _subReady = Signal(str, str)          # path, message: from the search thread back to the player's thread

    @Slot()
    def findSubtitles(self):
        """Search OpenSubtitles for the video that is playing, take the most downloaded match in your language and
        switch it on."""
        import threading

        import database as db
        from utils import subtitles
        s = self.session
        if not (self.core and s):
            return
        key = db.get_setting("opensubtitles_key", "") or ""
        lang = (db.get_setting("subtitle_language", "en") or "en").strip().lower()
        item = db.get_media(s.uuid) if s.uuid else None
        if not getattr(self, "_sub_wired", False):
            self._subReady.connect(self._sub_ready)
            self._sub_wired = True
        self._say("Looking for subtitles\u2026")
        self.stateChanged.emit()

        def work():
            try:
                found = subtitles.find_for(key, item, s.path, lang)
                if not found:
                    self._subReady.emit("", f"No {lang.upper()} subtitles found for this title")
                    return
                dest = subtitles.download_for(key, found[0]["id"], s.path, lang)
                self._subReady.emit(str(dest), f"Subtitles added from {found[0]['source']}" + (f": {found[0]['release'][:60]}" if found[0]["release"] else ""))
            except Exception as e:
                self._subReady.emit("", str(e) if isinstance(e, subtitles.SubtitleError) else "Could not get subtitles")
        threading.Thread(target=work, daemon=True, name="subtitles").start()

    def _sub_ready(self, path: str, message: str):
        if path and self.core and self.session and Path(path).stem.startswith(Path(self.session.path).stem):
            try:
                self.core.add_sub(path)
                self._tracks_at = 0
            except Exception:
                logging.getLogger(__name__).exception("adding subtitles")
                message = "The subtitles were downloaded but could not be switched on"
        self._say(message)
        self.stateChanged.emit()

    @Slot(int)
    def setSub(self, track_id: int):
        if self.core:
            self.core.set_sub(track_id)
            self._tracks_at = 0

    @Slot()
    def toggleSubs(self):
        """The Subtitles panel's switch, and S: subtitles off, or on again: the ones you had, else your language's, else the first."""
        if not self.core:
            return
        from utils.subtitles import language
        import database as db
        tracks = [t for t in self.core.tracks("sub") if t["id"] > 0]
        on = next((t["id"] for t in tracks if t["on"]), 0)
        if on:
            self._sub_last = on
            self.setSub(0)
        elif tracks:
            mine = language(db.get_setting("subtitle_language", "en") or "en")
            ids = [t["id"] for t in tracks]
            self.setSub(self._sub_last if self._sub_last in ids
                        else next((t["id"] for t in tracks if mine and language(t.get("lang") or t["title"]) == mine), ids[0]))
        self._say("No subtitles for this video" if not tracks else "Subtitles: " + ("OFF" if on else "ON"))
        self.stateChanged.emit()

    @Slot(int)
    def setAudio(self, track_id: int):
        if self.core:
            self.core.set_audio(track_id)
            self._tracks_at = 0

    @Slot(int)
    def setVideo(self, track_id: int):
        if self.core:
            self.core.set_video(track_id)
            self._tracks_at = 0

    def _save_volume(self):
        self._volume_save.stop()
        if self.on_setting:
            self.on_setting("volume", str(self.volume))

    @Slot(int)
    def setVolume(self, volume: int):
        """0..100. The HUD shows the new value itself at once; this only applies it."""
        self.volume = max(0, min(100, int(volume)))
        if self.core:
            self._apply_volume()
        self._volume_save.start()             # remembered: written once the slider settles

    @Slot()
    def toggleNight(self):
        if self.core:
            self.night = not self.night
            self.core.set_night(self.night)
            self._say("Reduce loud sounds: " + ("ON" if self.night else "OFF"))

    @Slot(int)
    def setLevel(self, level: int):
        if self.core:
            self._say(self.core.set_level(level))

    def _apply_vr(self, moved=False):
        self.core.set_vr(self._vr, self._vr_view, *self._vr_look, moved=moved)
        self._state = {**self._state, "vrView": self._vr_view, "vrLook": self._vr_view == "look",
                       "vrYaw": self._vr_look[0], "vrPitch": self._vr_look[1], "vrFov": self._vr_look[2]}
        self.stateChanged.emit()

    @Slot(str)
    def setVrFormat(self, code: str):
        """The player's 3D / VR format picker: what this file is (2D, 3D SBS, 180 SBS, 360 ...). Remembered for the file."""
        try:
            info = vr_detector.by_code(code)
        except KeyError:
            return
        if not (self.core and self.session) or self.core.name != "mpv":
            return
        self._vr = info
        self._vr_view = (vr_detector.views(info) or ("left",))[0]
        self._vr_look = [0.0, 0.0, vr_detector.DEFAULT_FOV]
        import database as db
        formats = vr_formats()
        path = os.path.normcase(os.path.abspath(self.session.path))
        if code == vr_detector.code_of(vr_detector.detect(self.session.path)):
            formats.pop(path, None)                       # back to what the name says: nothing to remember
        else:
            formats[path] = code
        db.set_setting("vr_formats", json.dumps(formats))
        try:
            self._apply_vr()
        except Exception:
            log.warning("VR format not applied", exc_info=True)
        self._state = {**self._state, "vr": info is not None, "vrFormat": code, "vrLabel": vr_detector.label(info),
                       "vrViews": list(vr_detector.views(info))}
        self.stateChanged.emit()
        self._say(dict((c, l) for c, l, _ in vr_detector.FORMATS)[code] + (": drag to look around" if self._vr_view == "look" else ""))

    @Slot()
    def cycleVrView(self):
        views = vr_detector.views(self._vr)
        if self.core and len(views) > 1 and self.core.name == "mpv":
            self._vr_view = views[(views.index(self._vr_view) + 1) % len(views) if self._vr_view in views else 0]
            self._apply_vr()
            self._say("VR view: " + {"sbs": "both eyes side by side (for a 3D display or headset)",
                                     "look": "look around (drag)", "left": "left eye, flat"}[self._vr_view])

    @Slot(float, float)
    def vrLook(self, dyaw: float, dpitch: float):
        """Turn the VR view by degrees (dragging the picture, or Shift + arrows)."""
        if self.core and self._vr_view == "look" and self.core.name == "mpv":
            y, p, f = self._vr_look
            self._vr_look = list(vr_detector.clamp_look(y + dyaw, p + dpitch, f, self._vr))
            self._apply_vr(moved=True)

    @Slot(float)
    def vrZoom(self, dfov: float):
        """Wider (more degrees) or closer (fewer): Ctrl + wheel."""
        if self.core and self._vr_view == "look" and self.core.name == "mpv":
            y, p, f = self._vr_look
            self._vr_look = list(vr_detector.clamp_look(y, p, f + dfov, self._vr))
            self._apply_vr(moved=True)

    @Slot()
    def vrReset(self):
        if self.core and self._vr_view == "look" and self.core.name == "mpv":
            self._vr_look = [0.0, 0.0, vr_detector.DEFAULT_FOV]
            self._apply_vr(moved=True)

    @Slot()
    def skipIntro(self):
        s = self.session
        if self.core and s and s.intro and s.intro[0] <= self._pos < s.intro[1]:
            self.core.seek(s.intro[1])

    @Slot()
    def replay(self):
        """The black end screen's Play again: from the start."""
        if self.core:
            self._ended = False
            self.core.seek(0)
            self.core.set_paused(False)

    @Slot()
    def nextNow(self):
        s = self.session
        if s and s.next_path and (0 < self._dur - self._pos <= COUNTDOWN or self._credits_at is not None):
            self._go_next = True

    @Slot()
    def playNext(self):
        """The Next episode button: go now, wherever this one is. It only counts as watched near its end."""
        if self.session and self.session.next_path:
            self._go_next = True

    @Slot()
    def markIntro(self):
        if not self.core:
            return
        if self._mark_start is None:
            self._mark_start = self._pos
            self._say("Intro start marked. Press I again where the intro ends.")
        elif self._pos > self._mark_start:
            self.session.intro = (self._mark_start, self._pos)
            if self.on_mark_intro:
                self.on_mark_intro(self.session, self._mark_start, self._pos)
            self._mark_start = None
            self._say("Intro saved for this folder")

    @Slot()
    def markCredits(self):
        """O: the credits start here. Saved for the whole series folder (or this film)."""
        s = self.session
        if not (self.core and s and self._dur > 0 and self._pos > self._dur * 0.3):
            self._say("Mark the credits where they start, near the end")
            return
        s.credits = self._dur - self._pos
        self._credits_at = time.monotonic()
        if self.on_mark_credits:
            self.on_mark_credits(s, s.credits)
        self._say("Credits marked" + (" for this series" if s.next_path else ""))

    @Slot()
    def finishNow(self):
        """Skip Credits on a film (no next episode): counts as watched and ends playback."""
        if self.session:
            self._save(done=True)
            self.stop()

    @Slot(float)
    def setSpeed(self, x: float):
        self.speed = round(max(SPEEDS[0], min(SPEEDS[1], float(x))), 2)
        if self.core:
            self.core.set_speed(self.speed)

    @Slot(float, int, bool)
    def setSubStyle(self, scale: float, pos: int, box: bool):
        self.sub = {"scale": round(max(0.5, min(2.5, float(scale))), 2), "pos": max(0, min(100, int(pos))), "box": bool(box)}
        if self.core:
            self.core.set_sub_style(self.sub["scale"], self.sub["pos"], self.sub["box"])
        if self.on_setting:
            self.on_setting("sub_style", f'{self.sub["scale"]},{self.sub["pos"]},{int(self.sub["box"])}')

    @Slot(float)
    def setSubDelay(self, seconds: float):
        self.sub_delay = round(max(-30.0, min(30.0, float(seconds))), 2)
        if self.core:
            self.core.set_sub_delay(self.sub_delay)

    @Slot()
    def toggleBlackout(self):
        """Black out every other monitor while playing, or leave them as they are. Remembered for next time."""
        self.blackout = not self.blackout
        if not self.pip:
            for b in self.blackouts:
                b.setVisible(self.blackout)
        self._say("Other screens blacked out" if self.blackout else "Other screens left on")
        if self.on_setting:
            self.on_setting("blackout", "1" if self.blackout else "0")

    @Slot(float)
    def setAudioDelay(self, seconds: float):
        self.audio_delay = round(max(-5.0, min(5.0, float(seconds))), 3)
        if self.core:
            self.core.set_audio_delay(self.audio_delay)
        if self.on_setting:
            self.on_setting("audio_delay", str(self.audio_delay))

    def _hdr_kind(self) -> str:
        if self._hdr_seen is None and self._dur > 0:
            self._hdr_seen = self.core.hdr_kind()
        return self._hdr_seen or ""

    @Slot(str, int, bool)
    def setHdr(self, mode: str, peak: int, scene: bool):
        self.hdr = {"mode": mode if mode in ("tonemap", "display") else "tonemap",
                    "peak": max(0, min(1000, int(peak))), "scene": bool(scene)}
        if self.core:
            note = self.core.set_hdr(self.hdr)
            if note:
                self._say(note)
        if self.on_setting:
            self.on_setting("hdr", f'{self.hdr["mode"]},{self.hdr["peak"]},{int(self.hdr["scene"])}')

    # -- the theater window: full screen, picture in picture, and the HUD laid over it
    def _set_aspect(self, ratio: float):
        """The window keeps the video's shape while you drag its edges. An upright video may get narrower than the
        controls' usual width, or it could not fit on the screen."""
        if ratio == self.win.aspect:
            return
        self.win.aspect = ratio
        self.win.setMinimumSize(QSize(480, 270) if not ratio or ratio >= 1 else QSize(360, 270))

    def _enter_fullscreen(self, screen):
        """Noted before the window grows: its new size must not be taken for the size to go back to."""
        self.player_geo = self.win.geometry()
        self.fullscreen = True
        self.win.showFullScreen()
        self.win.setGeometry(screen.geometry())

    def bring_to_front(self):
        """A video opened from Windows: the player goes over every other window, restored if it was minimised."""
        def lift():
            if not self.win:
                return
            if self.win.visibility() == QWindow.Visibility.Minimized:
                self.win.showFullScreen() if self.fullscreen else self.win.showNormal()
            self.win.raise_()
            self.win.requestActivate()
            foreground.force(int(self.win.winId()), keep_on_top=self.pip)
            self._raise_hud()
        lift()
        QTimer.singleShot(400, lift)        # again once the video output and full screen have settled

    def _focus_hud(self):
        if self.hud is not None:
            self.hud.requestActivate()

    def _raise_hud(self):
        """After the video window is shown again (new flags, full screen, PiP) it must not cover the HUD."""
        if self.hud is not None and self.win is not None:
            QTimer.singleShot(0, lambda: self.hud and self.hud.raise_())
            QTimer.singleShot(0, self._focus_hud)

    def _sync_geometry(self):
        """The video window moved or was resized: the HUD follows at once (not on the next tick)."""
        if not self.win:
            return
        g = self.win.geometry()
        if g == self._screen_geo:
            return
        self._screen_geo = g
        if not (self.pip or self.fullscreen) and self.win.isVisible():
            self.player_geo = QRect(g)
        if self._state.get("active"):
            self._state = {**self._state, "x": g.x(), "y": g.y(), "w": g.width(), "h": g.height()}
            self.stateChanged.emit()

    @Slot()
    def toggleFullscreen(self):
        if not self.win or self.pip:
            return
        if self.fullscreen:
            back = QRect(self.player_geo) if self.player_geo else self._window_geometry(self.win.screen() or QGuiApplication.primaryScreen())
            self.win.showNormal()
            self.win.setGeometry(back)
            self.player_geo = back
            self.fullscreen = False
        else:
            screen = self.win.screen() or QGuiApplication.primaryScreen()
            self._enter_fullscreen(screen)
        self._sync_geometry()
        self._state = {**self._state, "fullscreen": self.fullscreen}
        self.stateChanged.emit()
        self._raise_hud()

    @Slot()
    def togglePip(self):
        """Picture in picture: the video becomes a small always-on-top window in the corner, MediaVault
        minimises, and the HUD shows Back, Play / Pause, Skip and PiP (return). Again (or Esc) returns to the theater."""
        if not self.win:
            return
        screen = self.win.screen() or QGuiApplication.primaryScreen()
        if not self.pip:
            self._was_full = self.fullscreen
            if not self.fullscreen:
                self.player_geo = self.win.geometry()
            avail = screen.availableGeometry()
            w = max(360, int(avail.width() * 0.26))
            h = int(w * 9 / 16)
            self.pip = True
            self.fullscreen = False
            self.win.showNormal()
            self.win.setFlags(Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
            self.win.setGeometry(avail.right() - w - 24, avail.bottom() - h - 24, w, h)
            self.win.show()
            for b in self.blackouts:
                b.hide()
            self.pipChanged.emit(True)
        else:
            self.pip = False
            self.win.setFlags(Qt.Window)            # a normal window again: title bar, move, resize, close
            if getattr(self, "_was_full", False):
                self.fullscreen = True              # first: see _enter_fullscreen
                self.win.showFullScreen()
                self.win.setGeometry(screen.geometry())
            else:
                self.win.setGeometry(self._window_geometry(screen))
                self.win.showNormal()
            for b in self.blackouts:
                b.setVisible(self.blackout)
            self.pipChanged.emit(False)
        self._screen_geo = None
        self._sync_geometry()
        self._state = {**self._state, "pip": self.pip, "fullscreen": self.fullscreen}
        self.stateChanged.emit()
        self._raise_hud()

    @Slot(int, int)
    def movePip(self, dx: int, dy: int):
        """Drag the picture-in-picture window (kept on its screen); the HUD moves with it."""
        if not (self.pip and self.win):
            return
        avail = (self.win.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        g = self.win.geometry()
        x = max(avail.left(), min(avail.right() - g.width(), g.x() + dx))
        y = max(avail.top(), min(avail.bottom() - g.height(), g.y() + dy))
        self.win.setPosition(x, y)
        self._sync_geometry()

    # -- snapshot -> crop canvas -> box art / fanart
    @Slot(str)
    def captureFrame(self, kind: str):
        if not self.core or kind not in ("poster", "fanart"):
            return
        try:
            self._snap = self.core.frame()
        except Exception:
            log.exception("frame grab failed")
            self._say("Snapshot failed")
            return
        self._snap_was_playing = self.core.playing()
        self.core.set_paused(True)
        self.frames.set_pil("snap", self._snap)
        self._snap_kind, self._snap_id = kind, self._snap_id + 1

    @Slot(str, float, float, float, float)
    def saveSnapshot(self, kind: str, x: float, y: float, w: float, h: float):
        """x, y, w, h are fractions (0..1) of the captured frame."""
        s, img = self.session, self._snap
        if not (s and img):
            return
        try:
            W, H = img.size
            box = (int(max(0, x) * W), int(max(0, y) * H), int(min(1, x + w) * W), int(min(1, y + h) * H))
            crop = img.crop(box)
            if kind == "fanart":
                scraper.save_webp(crop, s.fanart, box=scraper.FANART_BOX)
            else:
                scraper.save_webp(crop, s.poster)
                s.poster.with_suffix(".front.webp").unlink(missing_ok=True)  # custom box art: the newest choice wins
            self._say("Fanart updated" if kind == "fanart" else "Box art updated")
            self.artChanged.emit(s.path)
        except Exception:
            log.exception("saving snapshot failed")
            self._say("Could not save the image")
        self.cancelSnapshot()

    @Slot()
    def cancelSnapshot(self):
        self._snap, self._snap_kind = None, ""
        self.frames.clear("snap")
        if self.core and getattr(self, "_snap_was_playing", False):
            self.core.set_paused(False)
