"""Settings > Library > Storage: find and delete artwork MediaVault saved that nothing uses any more, or all of it.

Artwork lives in a hidden ".vault-assets" folder next to the videos (covers, banners, discs, Gallery images, your own
box art) and in the app cache (box sets, home videos, actor photos, the text cards drawn for the 3D box). Only those
places are ever touched: never a video, never anything else in your folders.

"Unused": art for a video that is no longer in the library (deleted, renamed, moved), a series folder with no
episodes left, a box set or home video that is gone, an actor in no title's cast, a card for a title that is gone.
Files MediaVault does not recognise are left alone. A folder whose drive is unplugged is skipped (its titles are
still in the library, so their art is not unused). Art beside a video that is still there is never unused, whatever
the library says. Everything goes to the Recycle Bin, so a clean-up can be undone.

"All": every piece of artwork, so the next Fetch missing (or Download images again) downloads it fresh; the art you
added yourself (your box art and Gallery images) can be kept.
"""
import logging
import os
import sys
from pathlib import Path

import database as db
from utils import scraper

# what follows a video's name in an artwork file name (".vault-assets/<video>.<this>")
SUFFIXES = ("still.webp", "thumb.webp", "fanart.webp", "front.webp", "back.webp", "spine.webp", "discart.webp", "disc.webp", "banner.webp", "gallery", "webp")
YOURS = ("front.webp", "back.webp", "spine.webp", "disc.webp")          # box art you chose yourself
SERIES = "_series"


def _owners(name: str) -> list[tuple[str, str]]:
    """Every way to read an artwork name: "Movie.banner.webp" is the banner of "Movie", or the cover of a video
    called "Movie.banner". Art counts as used when any reading names a video in the library. [] for a name Media
    Vault never writes."""
    if name.endswith(".srt") and name.count(".") >= 2:        # a downloaded subtitle: "<video>.<language>.srt"
        parts = name.split(".")                              # or "<video>.<language>.2.srt": the video is any beginning
        return [(".".join(parts[:i]), "srt") for i in range(len(parts) - 2, 0, -1)]
    return [(name[: -len(s) - 1], s) for s in SUFFIXES if name.endswith("." + s) and len(name) > len(s) + 1]


def _video_exts() -> set:
    from watcher import VIDEO_EXTS
    return VIDEO_EXTS


def _size(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0


def _entries(folder: Path):
    """Each artwork file in an asset folder (a Gallery folder file by file), with the videos it could belong to."""
    try:
        items = list(folder.iterdir())
    except OSError:
        return
    for p in items:
        owners = _owners(p.name)
        if not owners:
            continue
        stems, suffix = {o[0] for o in owners}, owners[0][1]
        if suffix == "gallery" and p.is_dir():
            try:
                for f in p.iterdir():
                    yield f, stems, f.name.startswith("c-")
            except OSError:
                pass
        else:
            yield p, stems, suffix in YOURS


def scan() -> list[tuple[Path, int, bool, bool]]:
    """Every piece of artwork, in one pass over the folders: [(path, bytes, used, yours)]."""
    out = []
    media = db.list_media(everything=True)
    # 1. the .vault-assets folders next to your videos. Every tab's titles count: a tab's folder can lie inside another's
    by_folder: dict[str, set] = {}
    for it in media:
        by_folder.setdefault(os.path.normcase(os.path.dirname(it["file_path"])), set()).add(os.path.normcase(Path(it["file_path"]).stem))
    seen = set()
    for d in db.list_directories():
        root = d["folder_path"]
        if not os.path.isdir(root):
            continue                         # unplugged: its titles are still in the library
        for here, dirs, files in os.walk(root):
            if scraper.ASSET_DIR not in dirs:
                continue
            dirs.remove(scraper.ASSET_DIR)    # never walk into it as a library folder
            if os.path.normcase(here) in seen:
                continue                      # already counted from the other tab
            seen.add(os.path.normcase(here))
            live = by_folder.get(os.path.normcase(here), set()) | {
                os.path.normcase(os.path.splitext(f)[0]) for f in files if os.path.splitext(f)[1].lower() in _video_exts()}
            for p, stems, own in _entries(Path(here) / scraper.ASSET_DIR):
                out.append((p, _size(p), bool({os.path.normcase(s) for s in stems} & live or (SERIES in stems and live)), own))
    # 2. the app cache: box sets, home videos, actor photos, 3D box cards
    cache = db.data_dir() / "cache"
    if cache.is_dir():
        owners = {it["uuid"] for it in media} | {f"set-{it['collection_id']}" for it in media if it.get("collection_id") is not None}
        people = {str(r[0]) for r in db.conn().execute("SELECT DISTINCT person_id FROM cast_members WHERE person_id IS NOT NULL")}
        for p, stems, own in _entries(cache):
            out.append((p, _size(p), bool(stems & owners), own))
        for p in (cache / "people").glob("*.webp") if (cache / "people").is_dir() else ():
            out.append((p, _size(p), p.stem in people, False))
        for p in (cache / "box").glob("*.png") if (cache / "box").is_dir() else ():
            out.append((p, _size(p), p.name.split("-front")[0].split("-back")[0] in owners, False))
    return out


def plan(mode: str = "unused", keep_own: bool = True, found=None) -> list[tuple[Path, int]]:
    """What would be deleted: [(path, bytes)]. mode "unused" or "all"."""
    assert mode in ("unused", "all")
    found = scan() if found is None else found
    if mode == "unused":
        return [(p, size) for p, size, used, _own in found if not used]
    return [(p, size) for p, size, _used, own in found if not (keep_own and own)]


def _allowed(p: Path) -> bool:
    """Only ever inside a .vault-assets folder or MediaVault's own cache."""
    cache = (db.data_dir() / "cache").resolve()
    try:
        rp = p.resolve()
    except OSError:
        return False
    return scraper.ASSET_DIR in rp.parts or rp.is_relative_to(cache)


def recycle(paths: list[Path]) -> None:
    """To Windows' Recycle Bin. A file it will not take stays where it is; a drive without a bin (a network share):
    Windows asks before it deletes for good. Elsewhere (tests): deleted."""
    if sys.platform != "win32":
        for p in paths:
            try:
                p.unlink()
            except OSError:
                pass
        return
    import ctypes
    from ctypes import wintypes

    class Operation(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p), ("pTo", ctypes.c_void_p),
                    ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", wintypes.LPCWSTR)]
    names = ctypes.create_unicode_buffer("\0".join(os.path.abspath(p) for p in paths) + "\0")      # ends in two NULs
    # delete; allow undo (the bin), no prompt, no progress window, no error box, but warn before deleting for good
    op = Operation(None, 3, ctypes.cast(names, ctypes.c_void_p), None, 0x0040 | 0x0010 | 0x0004 | 0x0400 | 0x4000, False, None, None)
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if code:
        logging.getLogger(__name__).warning("Recycle Bin refused some artwork (code %s)", code)


def run(mode: str = "unused", keep_own: bool = True, step=lambda n, total: None) -> tuple[int, int]:
    """Put what plan() lists in the Recycle Bin. Returns (items gone, their bytes). Empty Gallery and asset folders go too."""
    todo = [(p, size) for p, size in plan(mode, keep_own) if _allowed(p)]
    done = freed = 0
    parents = set()
    for i in range(0, len(todo), 100):
        part = todo[i:i + 100]
        there = [p for p, _ in part if p.exists()]        # one missing name and Windows refuses them all
        if there:
            recycle(there)
        for p, size in part:
            if not p.exists():
                done, freed = done + 1, freed + size
                parents.add(p.parent)
        step(min(i + 100, len(todo)), len(todo))
    for folder in sorted(parents, key=lambda x: len(x.parts), reverse=True):     # Gallery folders, then asset folders
        for f in (folder, folder.parent):
            try:
                if _allowed(f) and f.name != "cache" and f.is_dir() and not any(f.iterdir()):
                    f.rmdir()
            except OSError:
                pass
    return done, freed


def usage() -> dict:
    """Settings: how much artwork there is, how much of it is unused, how much is yours (one pass over the disk)."""
    found = scan()
    unused = [size for _p, size, used, _own in found if not used]
    return {"total": sum(f[1] for f in found), "unused": sum(unused), "unusedCount": len(unused),
            "yours": sum(size for _p, size, _used, own in found if own)}
