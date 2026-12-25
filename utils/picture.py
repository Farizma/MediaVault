"""Pictures Qt cannot decode (AVIF, and any other format only Pillow reads): a WebP copy Qt can show, made once and
kept in the cache. Qt reads by file content, so a picture whose name says .webp but is really AVIF is caught too."""
import hashlib
import logging
import os
import threading
from pathlib import Path

from PIL import Image, ImageOps
from PySide6.QtGui import QImageReader

import database as db

log = logging.getLogger(__name__)
PICTURE_EXTS = {".jpg", ".jpeg", ".jfif", ".png", ".webp", ".avif", ".bmp", ".tif", ".tiff", ".gif"}

_lock = threading.Lock()
_qt_ok: dict = {}                 # (path, mtime, size) -> bool: Qt reads it, checked once


def qt_reads(path) -> bool:
    try:
        st = os.stat(path)
    except OSError:
        return False
    key = (os.fspath(path), st.st_mtime_ns, st.st_size)
    if key not in _qt_ok:
        _qt_ok[key] = QImageReader(os.fspath(path)).canRead()
    return _qt_ok[key]


def qt_copy(path) -> Path:
    """The file itself when Qt can show it; else a WebP copy of it (made now if needed). A file that Pillow cannot
    read either is returned as it is: Qt shows nothing for it, as before."""
    p = Path(path)
    # pictures only: every image URL comes through here, and so do the video previews
    if p.suffix.lower() not in PICTURE_EXTS or not p.is_file() or qt_reads(p):
        return p
    st = p.stat()
    tag = hashlib.sha1(f"{os.path.normcase(os.fspath(p))}|{st.st_mtime_ns}|{st.st_size}".encode("utf-8")).hexdigest()[:24]
    dest = db.data_dir() / "cache" / "readable" / f"{tag}.webp"
    if dest.is_file():
        return dest
    with _lock:
        if dest.is_file():
            return dest
        try:
            with Image.open(p) as src:
                img = ImageOps.exif_transpose(src)
                img = img.convert("RGBA") if "A" in img.getbands() or img.mode in ("P", "LA") else img.convert("RGB")
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_suffix(".tmp")
                img.save(tmp, "WEBP", quality=92)
                os.replace(tmp, dest)
        except (OSError, ValueError):
            log.warning("could not read the picture %s", p, exc_info=True)
            return p
    return dest


def pillow_image(path):
    """The picture as a Pillow image (any format Pillow reads), for code that draws with it."""
    with Image.open(path) as src:
        return ImageOps.exif_transpose(src).copy()
