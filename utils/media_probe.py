"""Read-only media facts and raw frames, from a windowless libmpv (vo=null).

Not in the spec's file tree: probe and thumbnail grabber share one headless
player, so they live here instead of being written twice.
"""
import json
import logging
import re
import time
from pathlib import Path

import utils  # noqa: F401  (puts bin/ on PATH before libmpv is loaded)

log = logging.getLogger(__name__)

_CODECS = {"h264": "H.264", "hevc": "HEVC", "av1": "AV1", "vp9": "VP9", "mpeg4": "MPEG-4",
           "mpeg2video": "MPEG-2", "vc1": "VC-1", "wmv3": "WMV"}


def resolution_label(w: int, h: int) -> str | None:
    if not h:
        return None
    if w >= 3600 or h >= 2000:
        return "4K"
    if w >= 2500 or h >= 1400:
        return "1440p"
    if w >= 1800 or h >= 1000:
        return "1080p"
    if w >= 1200 or h >= 700:
        return "720p"
    return f"{h}p"


def channel_label(raw: str) -> str:
    raw = (raw or "").lower()
    for key, label in (("7.1", "7.1"), ("5.1", "5.1"), ("stereo", "Stereo"), ("mono", "Mono")):
        if raw.startswith(key):
            return label
    return raw


# what a file says about itself that makes a good tag (names as ffmpeg / mpv give them, any case). Its title,
# description, comments, dates and encoder do not.
_LISTS = ("genre", "keywords", "keyword", "tags")                                       # "Drama, Comedy" is two
_NAMES = ("artist", "album_artist", "performer", "actor", "director", "studio", "production_studio", "publisher", "network")
_JUNK = {"unknown", "other", "none", "misc", "undefined", "n/a", "various", "various artists", "video", "default"}
MAX_TAGS = 12


def embedded_tags(metadata: dict | None) -> list[str]:
    """The genres, keywords, people and studio saved inside a file, as tag names. Links, codes and long text are left out."""
    data = {str(k).casefold(): str(v) for k, v in (metadata or {}).items() if v}
    found = [t for keys, split in ((_LISTS, r"[;,|\0\n]"), (_NAMES, r"[;|\0\n]"))       # "Smith, John" stays one name
             for k in keys if k in data for t in re.split(split, data[k])]
    out = {}
    for t in (" ".join(x.split()).strip(" #\"'") for x in found):
        if 2 <= len(t) <= 40 and t.casefold() not in _JUNK and re.search(r"[^\W\d_]", t) and not re.search(r"https?:|www\.|\.com\b", t, re.I):
            out.setdefault(t.casefold(), t)
    return list(out.values())[:MAX_TAGS]


class HeadlessPlayer:
    """libmpv with no window and no sound. Reusable: open() can be called again."""

    def __init__(self):
        import mpv
        self._p = mpv.MPV(vo="null", ao="null", pause=True, hr_seek="yes", keep_open="yes")

    def open(self, path, timeout: float = 8.0) -> bool:
        p = self._p
        p.command("stop")  # clears the previous file's duration so we do not read stale values
        time.sleep(0.05)
        p.play(str(path))
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if p.duration and p.width:
                return True
            time.sleep(0.05)
        return bool(p.duration)

    def info(self) -> dict:
        p = self._p
        audio = p.audio_params or {}
        layout = " ".join(x for x in (channel_label(audio.get("channels", "")),
                                      (p.audio_codec_name or "").upper()) if x)
        fmt = p.video_format or ""
        fps = p.container_fps or p.estimated_vf_fps
        return {"duration": int(p.duration or 0),
                "frame_rate": round(float(fps), 3) if fps else None,
                "resolution": resolution_label(p.width or 0, p.height or 0),
                "codec": _CODECS.get(fmt, fmt.upper() or None),
                "audio_layout": layout or None,
                "file_tags": json.dumps({"hdr": self._hdr(), "tags": embedded_tags(p.metadata),
                                         "subs": self._subs()}, ensure_ascii=False)}

    def _subs(self) -> list[dict]:
        """The subtitle tracks inside the file (files beside it are looked up when they are shown)."""
        return [{"lang": t.get("lang") or "", "title": t.get("title") or "", "forced": bool(t.get("forced"))}
                for t in self._p.track_list or [] if t.get("type") == "sub" and not t.get("external")]

    def _hdr(self) -> str:
        v = self._p.video_params or {}
        if v.get("colormatrix") == "dolbyvision":
            return "Dolby Vision"
        return {"pq": "HDR10", "hlg": "HLG"}.get(v.get("gamma"), "")

    def frame_at(self, seconds: float):
        """Raw frame as a PIL image, straight into RAM (nothing is written to disk)."""
        p = self._p
        p.command("seek", seconds, "absolute+exact")
        time.sleep(0.05)
        for _ in range(60):
            if not p.seeking:
                break
            time.sleep(0.05)
        return p.screenshot_raw()

    def close(self) -> None:
        try:
            self._p.terminate()
        except Exception:
            log.debug("mpv terminate failed", exc_info=True)


def probe(path, player: HeadlessPlayer | None = None) -> dict:
    """Technical fields for media_items. Without libmpv only the container is known."""
    result = {"duration": None, "resolution": None, "codec": None, "audio_layout": None, "frame_rate": None, "file_tags": None,
              "container": Path(path).suffix.lower()}
    own = None
    try:
        hp = player or (own := HeadlessPlayer())
        if hp.open(path):
            result.update(hp.info())
    except Exception:
        log.warning("could not probe %s (is libmpv installed?)", path, exc_info=True)
    finally:
        if own:
            own.close()
    return result


EDGE = 0.08          # frames are never from the first or last 8 % (intros, credits, black)


def pick_times(duration: float, n: int = 4, rng=None) -> list[float]:
    """n moments to take frames at, chosen at random each time but spread out: the video between its first and last
    8 % cut in n equal parts, one moment anywhere in each."""
    import random
    rng = rng or random
    lo, hi = duration * EDGE, duration * (1 - EDGE)
    step = (hi - lo) / n
    return [lo + step * (i + rng.random()) for i in range(n)]


def slot_time(duration: float, n: int, i: int, rng=None) -> float:
    """A random moment in part i of n (as pick_times cuts the video): a reroll of one frame stays in its part."""
    import random
    rng = rng or random
    lo, hi = duration * EDGE, duration * (1 - EDGE)
    step = (hi - lo) / n
    return lo + step * (i + rng.random())


def frames_at(path, times: list[float]) -> list:
    """Frames at these moments (seconds), as PIL images held in RAM, each knowing where it is from (.info["at"]);
    None where one could not be read."""
    hp = HeadlessPlayer()
    try:
        if not hp.open(path):
            return [None] * len(times)
        out = []
        for t in times:
            f = hp.frame_at(t)
            if f is not None:
                f.info["at"] = t                     # where it is from, shown under it
            out.append(f)
        return out
    finally:
        hp.close()


def duration_of(path) -> float:
    hp = HeadlessPlayer()
    try:
        return hp.info()["duration"] if hp.open(path) else 0.0
    finally:
        hp.close()


def grab_frames(path, duration: float = 0.0, n: int = 4) -> list:
    """n frames from random moments (pick_times: new ones every time), as PIL images held in RAM."""
    duration = duration or duration_of(path)
    return [f for f in frames_at(path, pick_times(duration, n)) if f is not None] if duration else []
