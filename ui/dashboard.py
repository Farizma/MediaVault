"""Library models and the `Backend` controller that Dashboard.qml talks to."""
import base64
import io
import json
import logging
import os
import random
import re
import shutil
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import Property, QAbstractListModel, QEvent, QModelIndex, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication, QKeyEvent

import database as db
from utils import alttitles, backup_manager, cardcache, nfo, r18, translate, health, hw_accelerator, media_probe, scraper, streaming
from PIL import Image, ImageOps

from . import dvd_box, file_url, pick_folder, pick_image

log = logging.getLogger(__name__)
BILLBOARD_SIZE = 8  # titles in the recommended carousel
SETTINGS = {"tour_pending", "update_channel", "developer_mode", "components_open", "components_hide_ok", "tmdb_key", "omdb_key", "tpdb_key", "deepl_key", "translate_japanese", "folder_card_size", "night_mode", "reduce_motion", "hud_style", "upscale_level", "show_insights", "core", "theme",
            "custom_accent", "custom_highlight", "custom_page", "custom_surface", "custom_card", "custom_text",
            "custom_muted", "custom_amber", "custom_red", "auto_credits", "start_fullscreen", "player_window_size", "at_end", "auto_tags", "detail_tags", "file_tags",
            "fanart_key", "animated_theme", "hover_preview", "detail_order", "title_language", "group_collections", "discord", "discord_detail", "discord_app_id",
            "discord_details", "discord_state", "discord_paused", "discord_hide_adult", "discord_image_text",
            "discord_folders", "discord_hide_tags", "image_quality", "gpu_high_performance", "continue_watching", "lock_scope", "opensubtitles_key", "subtitlenexus_key", "subtitle_language",
            "recently_added", "resume_prompt", "auto_lock_minutes", "lock_on_minimize", "show_missing_episodes", "pip_keep_library",
            "synopsis_box_height"}


TITLE_LANGUAGES = [("english", "English"), ("romaji", "Romaji"), ("original", "Original")]


def _same(a: str, b: str) -> bool:
    simple = lambda t: re.sub(r"[^0-9a-z]+", "", (t or "").casefold())
    return simple(a) == simple(b)


def title_pref() -> str:
    """Settings > Library > Titles: english, romaji or original (english before the library exists)."""
    try:
        return db.get_setting("title_language", "english") or "english"
    except Exception:
        return "english"


def display_titles(card: dict, pref: str | None = None) -> tuple[str, str]:
    """(title, small line under it) by the Titles setting: English (the stored title), Romaji or Original (its own
    language and alphabet). The line under it is the original title, or the English one when the original is shown;
    empty when they are the same. Series use the series name (no SxxEyy)."""
    pref = pref or title_pref()
    stored = card["title"]
    if card.get("media_type") == "show" and not card.get("key", "").startswith("set:"):
        stored = db.series_title(stored)
    original, romaji = card.get("original_title") or "", card.get("romaji_title") or ""
    if card.get("key", "").startswith("set:"):
        original = romaji = ""
    main = {"romaji": romaji or stored, "original": original or stored}.get(pref, stored)
    sub = stored if pref == "original" and original else (original or "")
    if pref == "romaji" and romaji and not original:
        sub = stored
    return main, ("" if _same(sub, main) else sub)


def set_synopsis(cid, films: list[dict]) -> str:
    """A box set's synopsis: the one written for it, else the one all its films share (an OVA's episodes carry the
    series synopsis), else none."""
    own = db.collection_synopsis(cid)
    if own:
        return own
    shared = {(f.get("synopsis") or "").strip() for f in films} - {""}
    return shared.pop() if len(shared) == 1 else ""


def banner_for(card: dict):
    """The wide picture for a title or box set: its banner (the best-rated TMDB backdrop), else the best scraped
    Gallery still, else any Gallery image. A box set without its own banner borrows its first film's. None if none."""
    key = card.get("key", "")
    if key.startswith("set:"):
        own = scraper.banner_path(scraper.collection_item(key[4:]))
        if own.exists():
            return own
        films = db.films_in_set(key[4:])
        return next((b for b in (banner_for(f) for f in films) if b), None)
    try:
        own = scraper.banner_path(card)
    except (KeyError, TypeError):
        return None
    if own.exists():
        return own
    gallery = scraper.gallery_images(card)
    if gallery:
        return next((p for p in gallery if p.name.startswith("s-")), None) or gallery[0]
    thumb = scraper.thumb_path(card)            # no Gallery at all: the frame taken from the video
    return thumb if thumb.exists() else None


# Fix Scraped Data: what can be taken from which result, in the order the window lists them
MATCH_FIELDS = ("title", "year", "synopsis", "poster", "banner", "disc", "boxart", "genres", "score", "rating", "titles", "cast",
                "boxset")
MATCH_SOURCES = ("tmdb", "anilist", "omdb", "tvmaze", "mal", "kitsu", "tpdb", "r18")
SET_FIELDS = ("title", "synopsis", "poster", "banner", "disc")     # what a box set's own page can take
HIDDEN_KINDS = ("all_dirs", "all_tags", "insights_dirs", "continue_dirs", "private_dirs", "recent_dirs", "landscape_dirs",
                "nosubtab_dirs", "folders_dirs", "nowatch_dirs", "partsets_dirs")
UPLOAD_FIELDS = ("poster", "banner", "disc", "gallery")      # the "Upload file" tile in the window
PERCENT_SOURCES = ("anilist", "kitsu")                        # scores shown as a percentage
GALLERY_PICK_MAX = 40                                         # Gallery images offered per result, to pick one by one


def episode_row(e: dict) -> dict:
    """What a series' episode list shows for one episode: its number, name, synopsis, length and picture."""
    se = scraper.season_episode(e["title"])
    still = scraper.still_path(e)
    return {"season": se[0] if se else 0, "number": se[1] if se else 0, "name": e.get("episode_title") or "",
            "synopsis": e.get("episode_synopsis") or "", "length": duration_label(e["duration"]),
            "still": file_url(still) if still.exists() else ""}


GALLERY_DROP_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".avif"}
MATCH_SOURCES_LABEL = {"tmdb": "TMDB", "tmdbset": "TMDB collections", "tvmaze": "TVmaze", "omdb": "IMDb", "anilist": "AniList",
                       "mal": "MyAnimeList", "kitsu": "Kitsu", "tpdb": "ThePornDB", "r18": "r18.dev"}


def folder_favs() -> dict:
    try:
        return dict(json.loads(db.get_setting("folder_favs", "{}") or "{}"))
    except (TypeError, ValueError):
        return {}


def folder_picture_path(dir_id: int, rel: str) -> Path:
    import zlib
    return db.data_dir() / "folders" / f"{int(dir_id)}-{zlib.crc32(rel.encode()):08x}.webp"


FOLDER_COVERS = 4        # a folder card without your picture: a mosaic of its first covers
FOLDER_PICTURE = (768, 432)      # 16:9, the shape of a folder card


def save_folder_picture(path: str, x: float, y: float, w: float, h: float, turns: int, dest: Path) -> None:
    """Crop (x, y, w, h: fractions, possibly past the picture's edges) of the picture, turned a quarter `turns` times,
    as 16:9; where the frame is past the picture, a blurred and darkened copy of it fills in."""
    from PIL import ImageEnhance, ImageFilter
    with Image.open(path) as src:
        img = ImageOps.exif_transpose(src).convert("RGB")
    img.thumbnail((2048, 2048))
    W, H = img.size
    left, top, cw, ch = x * W, y * H, max(1.0, w * W), max(1.0, h * H)
    if cw < 8 or ch < 8:
        raise ValueError("the crop is too small")
    size = (round(cw), round(ch))
    fill = ImageOps.fit(img, size, Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(max(size) / 25))
    canvas = ImageEnhance.Brightness(fill).enhance(0.7)
    canvas.paste(img, (round(-left), round(-top)))
    if turns % 4:
        canvas = canvas.rotate(-90 * (turns % 4), expand=True)
    canvas = ImageOps.fit(canvas, FOLDER_PICTURE, Image.Resampling.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest, "WEBP", quality=88)


def folder_cards(dir_id: int, root: str, items: list[dict], rows: list[dict], loose: bool, sort: str) -> list[dict]:
    """The cards of a folder-cards tab: All videos, Unsorted (loose files), then one per subfolder, favourites first.
    [{rel, name, count, fav, picture, covers, kind}]"""
    files = FolderIndex()
    favs = set(folder_favs().get(str(dir_id), []))
    by_top: dict[str, list] = {}
    for it in items:
        rel = os.path.relpath(it["file_path"], root)
        by_top.setdefault(rel.split(os.sep, 1)[0] if os.sep in rel else "~", []).append(it)

    def covers(its):
        out = []
        for it in sorted(its, key=lambda i: (i.get("added_at") or "", i["title"].lower()), reverse=True):
            for p in (scraper.cover_path(it, files.has), scraper.thumb_path(it)):
                if files.has(p):
                    out.append(files.card(p))
                    break
            if len(out) >= FOLDER_COVERS:
                break
        return out

    def card(rel, name, its, kind):
        pic = folder_picture_path(dir_id, rel)
        return {"rel": rel, "name": name, "count": len(its), "fav": rel in favs, "kind": kind,
                "picture": cardcache.url(pic) if pic.exists() else "", "covers": covers(its),
                "recent": max((i.get("added_at") or "" for i in its), default="")}
    out = [card(r["rel"], r["name"], by_top.get(r["rel"], []), "folder") for r in rows]
    out.sort(key=lambda c: c["name"].casefold())
    if sort == "count":
        out.sort(key=lambda c: -c["count"])
    elif sort == "recent":
        out.sort(key=lambda c: c["recent"], reverse=True)
    out.sort(key=lambda c: not c["fav"])                 # favourites first, each group in the chosen order
    head = [card("*", "All videos", items, "all")]
    if loose:
        head.append(card("~", "Unsorted", by_top.get("~", []), "loose"))
    return head + out


def card_jobs(dpr: float, first: int = cardcache.FIRST_SCREEN) -> list[tuple]:
    """Every card picture of every tab at the size its card draws it (sourceSize x display scaling), for
    cardcache.warm: (path, mtime, w, h, into_memory). The first `first` cards of each tab go into memory."""
    land, fold = set(db.hidden("landscape_dirs")), set(db.hidden("folders_dirs"))
    files, jobs, seen = FolderIndex(), [], {}

    def add(path, w, h, keep):
        if not path or not files.has(path):
            return
        p = os.fspath(path)
        k = (p, w, h)
        if k in seen:                       # one job per picture and size; into memory if any tab wants it there
            if keep and not jobs[seen[k]][4]:
                jobs[seen[k]] = jobs[seen[k]][:4] + (True,)
            return
        seen[k] = len(jobs)
        mtime = files._listing(os.path.dirname(p)).get(os.path.normcase(os.path.basename(p)), 0)
        jobs.append((p, mtime, round(w * dpr), round(h * dpr), keep))

    index = db.search_index()
    for d in [None] + db.list_directories():
        tab = -1 if d is None else d["id"]
        cards = db.list_library(None if d is None else tab)
        if d is None:
            cards = db.visible_in_all(cards, index)
        cards = sorted(cards, key=lambda c: (c["title"] or "").casefold())   # the grid's default order (A-Z)
        if d is not None and tab in fold:   # folder cards: your picture, else a mosaic of covers
            root = d["folder_path"]
            tops = sorted({os.path.relpath(c["file_path"], root).split(os.sep, 1)[0]
                           for c in cards if os.sep in os.path.relpath(c["file_path"], root)}, key=str.casefold)
            for n, fc in enumerate(folder_cards(tab, root, cards, [{"rel": t, "name": t} for t in tops], True, "name")):
                keep = n < first
                add(cardcache.local_path(fc["picture"]), 360, 360, keep) if fc["picture"] else None
                for u in fc["covers"]:
                    add(cardcache.local_path(u), 200, 200, keep)
        for n, c in enumerate(cards):
            art, keep = art_item(c), n < first
            if tab in land:
                wide = wide_picture(c, art, files)
                if wide:
                    add(wide, 640, 360, keep)
                    continue
            poster = scraper.cover_path(art, files.has)
            if art is not c and not files.has(poster):
                poster = scraper.cover_path(c, files.has)
            add(poster, 400, 600, keep)
    return jobs


def qr_data_uri(text: str) -> str:
    """A QR code of text, as a PNG data: URL for an Image (scan it with the phone's camera). "" without segno."""
    try:
        import segno
    except ImportError:
        return ""
    return segno.make(text, error="m").png_data_uri(scale=8, border=2, dark="#000000", light="#FFFFFF")


def worth_subtabs(rows: list[dict]) -> bool:
    """Subtabs help when subfolders group videos (English, Japanese; one per artist). A folder per film
    (Movies/Avatar (2026)/Avatar.mkv) makes one subtab per film, which is just the catalog again."""
    return bool(rows) and sum(1 for r in rows if r["count"] == 1) < 0.8 * len(rows)


def subtab_rows(root: str, items: list[dict]) -> list[dict]:
    """A folder tab's subtabs: its first-level subfolders that hold titles, A to Z, with how many files each.
    [] when there are none (files only at the top: no subtabs)."""
    counts: dict[str, int] = {}
    for it in items:
        rel = os.path.relpath(it["file_path"], root)
        if os.sep in rel and not rel.startswith(".."):
            top = rel.split(os.sep, 1)[0]
            counts[top] = counts.get(top, 0) + 1
    return [{"rel": k, "name": k, "count": counts[k]} for k in sorted(counts, key=str.casefold)]


SUBFOLDER_DEPTH = 4         # Configure > Subfolders lists this deep
SUBFOLDER_ROWS = 400


def subfolder_rows(root: str, excluded: list[str]) -> list[dict]:
    """A library folder's subfolders, in tree order, with how many videos each holds (itself and below). A subfolder
    inside one that is left out is marked inherited."""
    from watcher import VIDEO_EXTS
    counts: dict[str, int] = {}
    dirs: list[str] = []
    for folder, subdirs, files in os.walk(root):
        subdirs[:] = sorted((x for x in subdirs if x != scraper.ASSET_DIR and not x.startswith(".")), key=str.casefold)
        rel = os.path.relpath(folder, root)
        n = sum(1 for f in files if os.path.splitext(f)[1].lower() in VIDEO_EXTS)
        if rel != ".":
            dirs.append(rel)
        # each video counts for its own folder and every folder above it
        parts = [] if rel == "." else rel.split(os.sep)
        for i in range(1, len(parts) + 1):
            k = os.sep.join(parts[:i])
            counts[k] = counts.get(k, 0) + n
    out = set(os.path.normpath(r) for r in excluded)
    rows = []
    for rel in dirs:
        depth = rel.count(os.sep)
        if depth >= SUBFOLDER_DEPTH:
            continue
        above = [os.sep.join(rel.split(os.sep)[:i]) for i in range(1, depth + 1)]
        rows.append({"rel": rel, "name": os.path.basename(rel), "depth": depth, "videos": counts.get(rel, 0),
                     "excluded": rel in out, "inherited": any(a in out for a in above)})
        if len(rows) >= SUBFOLDER_ROWS:
            break
    return rows


def wide_picture(card: dict, art: dict, files: "FolderIndex"):
    """What a card shows in a Landscape tab: the frame you picked (or one taken from the video), else the banner,
    else the first Gallery still, else a frame you captured in the player. None: nothing wide yet."""
    for p in (scraper.thumb_path(art), scraper.banner_path(art)):
        if files.has(p):
            return p
    if not card["key"].startswith("set:"):
        shots = scraper.gallery_images(card)
        if shots:
            return shots[0]
        if files.has(scraper.fanart_path(card)):
            return scraper.fanart_path(card)
    return None


def missing_rows(folder: str, eps: list[dict]) -> list[dict]:
    """Episodes the guide lists that are not on disk, as greyed rows of the episode list (off in Settings)."""
    if db.get_setting("show_missing_episodes", "1") == "0":
        return []
    have = {se for se in (scraper.season_episode(e["title"]) for e in eps) if se}
    return [{"uuid": "", "title": f"S{g['season']:02d}E{g['number']:02d}", "done": False, "progress": 0, "missing": True,
             "season": g["season"], "number": g["number"], "name": g["name"] or "", "synopsis": "", "length": "", "still": ""}
            for g in db.gaps(folder) if (g["season"], g["number"]) not in have]


def gallery_rows(item: dict) -> list[dict]:
    """View More's Gallery. With no images at all, the frame taken from the video stands in (auto: it cannot be
    removed or made the banner from here; Choose thumbnail changes it)."""
    rows = [{"url": file_url(p), "name": p.name, "custom": p.name.startswith("c-"), "size": image_size(p), "auto": False}
            for p in scraper.gallery_images(item)]
    thumb = scraper.thumb_path(item)
    if not rows and thumb.exists():
        rows.append({"url": file_url(thumb), "name": "", "custom": False, "size": image_size(thumb), "auto": True})
    return rows


def image_size(path) -> str:
    """"1920 \u00D7 1080" for a Gallery tile. Only the file's header is read."""
    try:
        with Image.open(path) as im:
            return f"{im.width} \u00D7 {im.height}"
    except (OSError, ValueError):
        return ""


def clock_label(seconds) -> str:
    s = int(seconds or 0)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def added_label(added_at: str, now) -> str:
    """"Added today" ... "Added 3 weeks ago"; "" once it is older than 30 days."""
    try:
        then = datetime.fromisoformat(added_at)
    except (TypeError, ValueError):
        return ""
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    days = (now - then).days
    if days > 30:
        return ""
    if days < 1:
        return "Added today"
    if days < 7:
        return f"Added {days} day{'s' if days != 1 else ''} ago"
    return f"Added {days // 7} week{'s' if days // 7 != 1 else ''} ago"


def idle_seconds() -> float:
    """How long since the last key or mouse input anywhere on this PC (Windows keeps count). 0 where unknown."""
    try:
        import ctypes

        class LastInput(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        info = LastInput(ctypes.sizeof(LastInput), 0)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000
    except (AttributeError, OSError):
        return 0.0


def _upload_path(choice) -> str | None:
    """A "file:<path>" choice from the window: the path, if it is an image file that exists, else None."""
    if not (isinstance(choice, str) and choice.startswith("file:")):
        return None
    path = choice[5:]
    return path if os.path.isfile(path) and os.path.splitext(path)[1].lower() in scraper.IMAGE_EXTS else None


def match_preview(h: dict) -> dict:
    """What one result offers for each field, for the Fix Scraped Data window (short: no full cast, no raw data)."""
    gallery = [u for u in h.get("gallery_urls") or [] if scraper.safe_url(u)]
    names = [c.get("name") for c in h.get("cast") or [] if c.get("name")]
    score = h.get("score")
    out = {
        "title": h.get("title") or "",
        "year": (h.get("release_date") or "")[:4],
        "synopsis": scraper.untag(h.get("synopsis") or ""),
        "poster": scraper.safe_url(h.get("poster_url")) or "",
        "banner": scraper.safe_url(h.get("banner_url")) or "",
        "gallery": gallery[:GALLERY_PICK_MAX], "galleryCount": len(gallery[:GALLERY_PICK_MAX]),
        "genres": ", ".join((h.get("genres") or []) + [f"{s} (studio)" for s in h.get("studios") or []]),
        "score": "" if score is None else (f"{round(score * 10)}%" if h.get("anilist_id") or h.get("score_scale") == "percent"
                                           else f"{score:.1f} / 10"),
        "disc": scraper.safe_url(h.get("disc_url")) or "",
        "boxart": scraper.safe_url(h.get("sleeve_url")) or "",       # a whole DVD sleeve: the case's three faces
        "rating": h.get("certification") or "",
        "titles": " \u00B7 ".join(t for t in (h.get("original_title"), h.get("romaji_title")) if t),
        "cast": ", ".join(names[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else ""),
        "boxset": h.get("collection_name") or "",
    }
    return out


def art_item(card: dict) -> dict:
    """What a card's box art belongs to: a box set has its own (keyed by collection), everything else its file."""
    key = card.get("key", "")
    if key.startswith("set:"):
        return scraper.collection_item(key[4:], card.get("collection_name") or card["title"])
    return card


def duration_clock(seconds) -> str:
    s = int(seconds or 0)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def duration_label(seconds) -> str:
    if not seconds:
        return ""
    h, m = divmod(int(seconds) // 60, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"


_TINTS: dict[str, str] = {}


def tint_of(path: str) -> str:
    """The most vivid strong colour of an image (for animated themes), '#RRGGBB'; '' if unreadable. Cached."""
    if path in _TINTS:
        return _TINTS[path]
    import colorsys
    try:
        with Image.open(path) as im:
            small = im.convert("RGB").resize((48, 48))
        best, score = None, -1.0
        for count, rgb in small.quantize(8).convert("RGB").getcolors(64) or []:
            h, l, sat = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
            w = count * (sat + 0.05) * (1 - abs(l - 0.5) * 1.6)   # vivid, not too dark or too light
            if w > score:
                best, score = rgb, w
        out = "#%02X%02X%02X" % best if best else ""
    except Exception:
        out = ""
    _TINTS[path] = out
    return out


def conn_has_path(path: str) -> bool:
    return bool(db.conn().execute("SELECT 1 FROM media_items WHERE file_path=?", (db.norm(path),)).fetchone())


def billboard_deck(cards: list[dict], keep: list[str], size: int = BILLBOARD_SIZE) -> dict:
    """Random picks for the recommended carousel. Unfinished titles first; finished ones only fill a short deck.
    Titles from `keep` that are still unfinished stay, in order, so a library refresh does not reshuffle."""
    pref = title_pref()
    fresh = [c for c in cards if not c["is_completed"]]
    by_key = {c["key"]: c for c in fresh}
    deck = [by_key[k] for k in keep if k in by_key][:size]
    rest = [c for c in fresh if c["key"] not in {d["key"] for d in deck}]
    deck += random.sample(rest, min(len(rest), size - len(deck)))
    if len(deck) < size:  # tab where (almost) everything is watched: still show something
        done = [c for c in cards if c["is_completed"]]
        deck += random.sample(done, min(len(done), size - len(deck)))
    items = []
    for c in deck:
        art = banner_for(c) or next((p for p in (scraper.fanart_path(c), scraper.cover_path(c)) if p.exists()), None)
        length = f"{c['episodes']} episodes" if c["episodes"] else duration_label(c["duration"])
        meta = " · ".join(x for x in ((c["release_date"] or "")[:4], c["resolution"], c["codec"],
                                      c["audio_layout"], length) if x)
        title, subtitle = display_titles(c, pref)
        items.append({"key": c["key"], "title": title, "subtitle": subtitle, "meta": meta, "synopsis": c["synopsis"] or "",
                      "art": file_url(art) if art else ""})
    return {"visible": bool(items), "items": items}


CUSTOM_ART = {"front": scraper.custom_front_path, "back": scraper.custom_back_path, "spine": scraper.custom_spine_path,
              "disc": scraper.custom_disc_path}


def save_box_art(img, items: list[dict], face: str) -> None:
    """Centre-crop to the face's shape (135:190 cover, or a 14:190 spine) and save as the custom art of each item."""
    size = scraper._sized(dvd_box.SPINE_W_H if face == "spine" else (500, 500) if face == "disc" else dvd_box.FRONT_W_H)
    img = ImageOps.exif_transpose(img).convert("RGB")
    if face == "spine" and img.width > img.height:  # spines are often scanned lying down
        img = img.rotate(-90, expand=True)
    img = ImageOps.fit(img, size, Image.Resampling.LANCZOS)
    for item in filter(None, items):
        scraper.save_webp(img, CUSTOM_ART[face](item), box=size)


# ------------------------------------------------------------------ models

SORTS = [("title", "Title"), ("added", "Recently added"), ("year", "Year"), ("rating", "Your rating"),
         ("length", "Length"), ("unwatched", "Unwatched first")]
QUALITIES = [("4k", "4K UHD"), ("1080", "1080p HD"), ("720", "720p"), ("sd", "SD")]


def quality_of(resolution: str | None) -> str:
    """'3840x1606', '1920x800', '2160p' ... -> 4k / 1080 / 720 / sd ("" if unknown). Width decides, so scope films
    (wide and short) land in the right class."""
    nums = [int(n) for n in re.findall(r"\d{3,4}", resolution or "")]
    if not nums:
        return ""
    width = nums[0] if "x" in (resolution or "").lower() and len(nums) > 1 else nums[0] * 16 // 9
    return "4k" if width >= 3200 else "1080" if width >= 1800 else "720" if width >= 1200 else "sd"


def library_view(cards: list[dict], index: dict, query: str = "", sort: str = "title", genre: str = "",
                 quality: str = "", unwatched: bool = False, marked: set | None = None) -> list[dict]:
    """Search (every word must appear in the title, synopsis, tags, genres, notes, year or format), filter, sort."""
    words = query.lower().split()
    out = []
    for c in cards:
        info = index.get(c["uuid"], {})
        if unwatched and c["is_completed"]:
            continue
        if marked is not None and c["key"] not in marked:      # the Favourites / Watchlist filter
            continue
        if genre and genre not in info.get("genres", ()):
            continue
        if quality and quality_of(c["resolution"]) != quality:
            continue
        if words:
            hay = " ".join((c["title"], c.get("original_title") or "", c.get("romaji_title") or "", alttitles.haystack(c.get("alt_titles")), c.get("synopsis") or "", " ".join(info.get("tags", ())), " ".join(info.get("genres", ())),
                            info.get("note", ""), (c.get("release_date") or "")[:4], c.get("codec") or "", c.get("resolution") or "",
                            os.path.basename(c["file_path"]))).lower()
            if not all(w in hay for w in words):
                continue
        out.append(c)
    title = lambda c: c["title"].lower()
    keys = {
        "added": lambda c: (c.get("added_at") or "", title(c)),
        "year": lambda c: ((c.get("release_date") or "")[:4], title(c)),
        "rating": lambda c: (index.get(c["uuid"], {}).get("rating", 0), title(c)),
        "length": lambda c: (c["duration"] or 0, title(c)),
    }
    if sort in keys:
        out.sort(key=keys[sort], reverse=True)   # newest, latest, highest, longest first
    elif sort == "unwatched":
        out.sort(key=lambda c: (bool(c["is_completed"]), bool(c["last_position"]), title(c)))
    return out


_NFO_LOCK = threading.Lock()                    # one writer at a time


class FolderIndex:
    """Which files exist, by listing each folder once (with each file's change time for the image URL). The grid
    asks about 4 to 13 files per card; on Windows each check is a trip to the disk, on the interface's own thread."""

    def __init__(self):
        self._dirs: dict[str, dict[str, int]] = {}

    def _listing(self, folder: str) -> dict[str, int]:
        got = self._dirs.get(folder)
        if got is None:
            got = {}
            try:
                with os.scandir(folder) as it:
                    for e in it:
                        try:
                            got[os.path.normcase(e.name)] = e.stat().st_mtime_ns    # cached by the listing on Windows
                        except OSError:
                            pass
            except OSError:          # missing folder, unplugged drive
                pass
            self._dirs[folder] = got
        return got

    def has(self, path) -> bool:
        p = os.fspath(path)
        return os.path.normcase(os.path.basename(p)) in self._listing(os.path.dirname(p))

    def card(self, path) -> str:
        """image://card/ address (a card-sized, cached copy; see utils/cardcache), from the listing."""
        p = os.fspath(path)
        return cardcache.url(p, self._listing(os.path.dirname(p)).get(os.path.normcase(os.path.basename(p)), 0))

    def url(self, path) -> str:
        """file:/// URL with ?v=<mtime>, like file_url, from the listing (no extra disk check)."""
        p = os.fspath(path)
        mtime = self._listing(os.path.dirname(p)).get(os.path.normcase(os.path.basename(p)))
        return file_url(p, bust=False) + (f"?v={mtime}" if mtime is not None else "")


class LibraryModel(QAbstractListModel):
    """One row per card. QML's GridView only creates delegates for what is on screen and recycles them."""
    KEY, TITLE, META, POSTER, PROGRESS, DONE, BADGE, VIDEO, DURATION, OFFLINE, SPINE, YEAR, DISC, SUBTITLE, FAV, WATCH, THUMB = \
        (Qt.UserRole + i for i in range(1, 18))
    NAMES = {KEY: b"key", TITLE: b"title", META: b"meta", POSTER: b"poster", PROGRESS: b"progress",
             DONE: b"done", BADGE: b"badge", VIDEO: b"videoUrl", DURATION: b"durationMs",
             OFFLINE: b"offline", SPINE: b"spine", YEAR: b"year", DISC: b"disc", SUBTITLE: b"subtitle",
             FAV: b"favourite", WATCH: b"watchlist", THUMB: b"thumb"}
    FIELDS = {KEY: "key", TITLE: "title", META: "meta", POSTER: "poster", PROGRESS: "progress", DONE: "done",
              BADGE: "badge", VIDEO: "video", DURATION: "duration_ms", OFFLINE: "offline", SPINE: "spine", YEAR: "year",
              DISC: "disc", SUBTITLE: "subtitle", FAV: "fav", WATCH: "watch", THUMB: "thumb"}

    ART = {POSTER: "poster", SPINE: "spine", DISC: "disc", THUMB: "thumb"}   # looked up when a card is first drawn

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[dict] = []
        self._art: dict[str, dict] = {}   # key -> its pictures, filled as the grid asks (GridView asks only for what it shows)
        self._files = FolderIndex()
        self.view: dict = {}           # search / sort / filters (Dashboard.setView)
        self.spines = False            # look up spine art only while the shelf view is on (it costs file checks)
        self.landscape = False         # a Landscape tab: look up each card's 16:9 thumbnail (it costs file checks)
        self.title_pref = "english"    # Settings > Library > Titles (set by reload)
        self.private_closed: set = set()   # private folders not signed in to: their titles are left out everywhere
        self.mark = ""                 # "favourite" / "watchlist": show only those
        self.under = ""                # a subtab: only cards whose file is under this folder (absolute, ends in a separator)
        self.root_only = ""            # Unsorted: only files right in this folder (its loose files)
        self.hide_all = False          # a folder-cards tab on its cards: the grid shows nothing
        self.nowatch: set = set()      # folders that do not track watched (no progress bars or ticks)
        self._marks: dict = {}

    @Slot(int, int, result="QVariantList")
    def keysBetween(self, a: int, b: int):
        """The cards from row a to row b (Shift-click selects a range)."""
        lo, hi = max(0, min(a, b)), min(len(self._rows) - 1, max(a, b))
        return [r["key"] for r in self._rows[lo:hi + 1]]

    def roleNames(self):
        return self.NAMES

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        if role in self.ART:
            return self.art_of(index.row())[self.ART[role]]
        field = self.FIELDS.get(role)
        value = self._rows[index.row()][field] if field else None
        return scraper.untag(value) if isinstance(value, str) else value     # titles from before 1.0.6 too

    def _row(self, card: dict, online: bool, files: "FolderIndex") -> dict:
        row = self._card_row(card, online, files)
        if card.get("parent_directory_id") in self.nowatch:      # this folder does not track watched
            row["progress"], row["done"] = 0.0, False
        row["fav"] = card["key"] in self._marks.get("favourite", ())
        row["watch"] = card["key"] in self._marks.get("watchlist", ())
        return row

    def art_of(self, i: int) -> dict:
        """Row i's pictures (poster, spine, disc, thumb), found on the first ask: building a 6,000-card tab no
        longer means checking 30,000 files before the grid can draw."""
        row = self._rows[i]
        if "_card" not in row:             # a row that brings its own pictures
            return {k: row.get(k) or "" for k in self.ART.values()}
        got = self._art.get(row["key"])
        if got is None:
            got = self._art[row["key"]] = self._find_art(row["_card"], not row["offline"], self._files)
        return got

    def _find_art(self, card: dict, online: bool, files: "FolderIndex") -> dict:
        if not online:
            return {"poster": "", "spine": "", "disc": "", "thumb": ""}
        art = art_item(card)
        poster = scraper.cover_path(art, files.has)
        if art is not card and not files.has(poster):
            poster = scraper.cover_path(card, files.has)        # box set without its own poster: the first film's
        spine = scraper.spine_path(art, files.has) if self.spines else None
        t = wide_picture(card, art, files) if self.landscape else None
        return {"poster": files.card(poster) if files.has(poster) else "", "spine": files.card(spine) if spine else "",
                "disc": self._disc(art, files), "thumb": files.card(t) if t else ""}

    def _card_row(self, card: dict, online: bool, files: "FolderIndex") -> dict:
        shows, films = card["episodes"], card.get("films", 0)
        if films:
            progress = card["watched"] / films
        elif card["last_position"] and card["duration"] and not card["is_completed"]:
            progress = min(1.0, card["last_position"] / card["duration"])
        else:
            progress = card["watched"] / shows if shows else 0.0
        meta = " · ".join(x for x in ((card["release_date"] or "")[:4], card["resolution"] if not films else "",
                                      duration_label(card["duration"]) if not (shows or films) else "") if x)
        title, subtitle = display_titles(card, self.title_pref)
        return {"key": card["key"], "title": title, "subtitle": subtitle, "meta": meta, "_card": card, "progress": progress,
                "done": bool(card["is_completed"]), "badge": f"{shows} episodes" if shows else f"{films} films" if films else "",
                "video": file_url(card["file_path"], bust=False), "duration_ms": int((card["duration"] or 0) * 1000),
                "offline": not online, "year": (card["release_date"] or "")[:4]}

    @staticmethod
    def _disc(card, files: "FolderIndex") -> str:
        """Disc art only (your own or scraped); the card falls back to its poster itself."""
        for p in (scraper.custom_disc_path(card), scraper.disc_path(card)):
            if files.has(p):
                return files.card(p)
        return ""

    def reload(self, dir_id, fresh: bool = False) -> list[dict]:
        """Refresh the cards (searched, filtered, sorted by `view`). Returns ALL of the tab's cards, unfiltered,
        so the billboard picks from the whole tab without a second query. fresh: rebuild the list even if the
        cards are the same (a new tab: every card plays its entrance)."""
        self.title_pref = db.get_setting("title_language", "english") or "english"
        cards = db.list_library(dir_id)
        index = db.search_index()
        if self.private_closed:            # private folders you have not signed in to
            cards = [c for c in cards if c["parent_directory_id"] not in self.private_closed]
        if dir_id is None:                 # the All tab leaves out the folders and tags you chose to hide from it
            cards = db.visible_in_all(cards, index)
        self._marks = db.marks()
        online = {d["id"]: os.path.isdir(d["folder_path"]) for d in db.list_directories()}   # one check per folder
        marked = self._marks.get(self.mark) if self.mark else None
        if self.hide_all:
            shown = []
        elif self.root_only:
            shown = [c for c in cards if os.path.dirname(c.get("file_path") or "") == self.root_only]
        else:
            shown = [c for c in cards if (c.get("file_path") or "").startswith(self.under)] if self.under else cards
        shown = library_view(shown, index, **self.view, marked=marked) if (self.view or marked is not None) else shown
        self.show_cards(shown, fresh, online)
        return cards

    def show_cards(self, shown: list[dict], fresh: bool = False, online: dict | None = None) -> None:
        """These cards in the grid (in this order): in place when they are the same cards, step by step when a few
        come or go (the grid animates them), else rebuilt."""
        if online is None:
            self._marks = db.marks()
            online = {d["id"]: os.path.isdir(d["folder_path"]) for d in db.list_directories()}
        files = FolderIndex()               # one listing per art folder instead of several file checks per card
        rows = [self._row(c, online.get(c["parent_directory_id"], True), files) for c in shown]
        old_art = self._art
        self._files, self._art = files, {}  # pictures are looked up again, as the grid draws (new art shows)
        if not fresh and [r["key"] for r in rows] == [r["key"] for r in self._rows]:
            changed = [i for i, (a, b) in enumerate(zip(rows, self._rows)) if a != b]
            self._rows = rows  # same cards: refresh in place so the grid keeps its scroll position
            # cards whose pictures were already drawn: look again, a cover may be new (only those, not all 6,000)
            changed += [i for i, r in enumerate(rows) if r["key"] in old_art and self.art_of(i) != old_art[r["key"]]]
            if changed:        # only the cards that changed redraw
                self.dataChanged.emit(self.index(min(changed)), self.index(max(changed)))
            return
        # another change while the last one is still animating: interrupted view transitions can strand cards
        # half-faded or out of place, so rebuild the list at once instead
        busy = time.monotonic() - self._stepped_at < self.SETTLE
        if not fresh and not busy and self._step_to(rows):
            self._stepped_at = time.monotonic()
            return
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    MAX_STEPS = 150      # more cards than this coming or going at once: rebuild the list instead
    SETTLE = 0.9         # seconds the grid's filter animation takes, start to finish
    _stepped_at = -1e9

    def _step_to(self, rows: list[dict]) -> bool:
        """A filter added or taken away: remove the cards that go and insert the ones that come, so the grid can
        animate them (fade out and close the gaps; open gaps and fade in). Only when the cards that stay keep their
        order (a new sort, or a different tab, rebuilds the list). Returns False when it cannot."""
        old, new = [r["key"] for r in self._rows], [r["key"] for r in rows]
        old_set, new_set = set(old), set(new)
        if [k for k in old if k in new_set] != [k for k in new if k in old_set]:
            return False
        if len(old_set - new_set) + len(new_set - old_set) > self.MAX_STEPS or not old_set & new_set:
            return False
        # the ones that go, from the end so the earlier positions stay valid; neighbours in one range together
        i = len(old) - 1
        while i >= 0:
            if old[i] in new_set:
                i -= 1
                continue
            j = i
            while j - 1 >= 0 and old[j - 1] not in new_set:
                j -= 1
            self.beginRemoveRows(QModelIndex(), j, i)
            del self._rows[j:i + 1]
            self.endRemoveRows()
            i = j - 1
        # the ones that come, in their places
        i = 0
        while i < len(new):
            if new[i] in old_set:
                i += 1
                continue
            j = i
            while j + 1 < len(new) and new[j + 1] not in old_set:
                j += 1
            self.beginInsertRows(QModelIndex(), i, j)
            self._rows[i:i] = rows[i:j + 1]
            self.endInsertRows()
            i = j + 1
        self._rows = rows          # the cards that stayed get their fresh data (progress, art)
        if rows:
            self.dataChanged.emit(self.index(0), self.index(len(rows) - 1))
        return True


class TabsModel(QAbstractListModel):
    ID, NAME, LOCKED = Qt.UserRole + 1, Qt.UserRole + 2, Qt.UserRole + 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows = [(-1, "All", False)]
        self.private_closed: set = set()

    def roleNames(self):
        return {self.ID: b"tabId", self.NAME: b"name", self.LOCKED: b"locked"}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        tab_id, name, locked = self._rows[index.row()]
        return tab_id if role == self.ID else name if role == self.NAME else locked if role == self.LOCKED else None

    def reload(self):
        rows = [(-1, "All", False)] + [(d["id"], d["tab_name"], d["id"] in self.private_closed) for d in db.list_directories()]
        if rows == self._rows:             # the tab bar is not rebuilt (and does not flicker) for nothing
            return
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()


# ------------------------------------------------------------------ controller

class Dashboard(QObject):
    """Exposed to QML as `Backend`."""
    needsSetupChanged = Signal()
    billboardChanged = Signal()
    insightsChanged = Signal()
    insightsVisibleChanged = Signal()
    libraryChanged = Signal()          # emit from any thread: the UI refreshes on the GUI thread
    toast = Signal(str)
    raiseWindow = Signal()
    recentChanged = Signal()
    controlsChanged = Signal()         # a binding changed, or a controller came or went
    layoutChanged = Signal()           # the tab shown now is a DVD tab (grid / shelf) or a Landscape one
    subfoldersReady = Signal(int, "QVariantList")    # folder id, its subfolders (Configure > Subfolders)
    subtabsChanged = Signal()                        # the subtabs under a folder tab (its first-level subfolders)
    padButton = Signal(str)            # a controller button, while Settings > Playback > Controls waits for one
    minimizeWindow = Signal()          # picture in picture: only the small video window stays on screen
    thumbnailsReady = Signal(int)
    screengrabsReady = Signal(str, "QVariantList")     # title key, [{id, at, ok}] per slot
    boxArtChanged = Signal(str)        # key whose covers changed: the open detail view reloads its textures
    offlineChanged = Signal()
    streamChanged = Signal()
    devicesFound = Signal("QVariantList")
    folderPicked = Signal(str, str)
    actorReady = Signal(float, "QVariantMap")       # person ids go past 2^31: a 32-bit int would wrap them
    boxSetsChanged = Signal()                      # the tab changed, or its Box sets pill
    whatsNew = Signal("QVariantMap")               # {mode: "preview" | "installed", version, page, versions, error}        # person id, what their site says (an actor page fills in)
    translationReady = Signal(str, str, str)     # token, English, error: a Fix Scraped Data translation preview
    artPicked = Signal(str, str, str, str)       # key, face, image url, path: View More opens its crop editor
    componentsChecked = Signal("QVariantList")   # Settings > About > Updates, after a check or an update
    updateCountChanged = Signal()                # how many things have an update (badge on Settings)
    startupReadyChanged = Signal()               # the library is loaded: the opening vault may open
    lockedChanged = Signal()                     # Privacy lock: the lock screen shows / goes away
    lockChanged = Signal()                       # a sign-in was added or removed (Settings > Privacy & Services > Lock)
    unlockResult = Signal(bool, str)             # ok, message for the lock screen
    _unlocked = Signal()                         # from a worker thread: open the library (on the main thread)
    continueChanged = Signal()                   # the Continue Watching row
    privateOpened = Signal(int)                  # signed in for a private tab: the dashboard switches to it (-1: none)
    undoOffered = Signal(str)                    # a message with an Undo button (Backend.undoLast)
    jobsChanged = Signal()                       # progress pills under the top bar (utils/progress.py)
    _progress = Signal("QVariantMap")            # from any thread: one job's new state, handled on the main thread
    _firstPictures = Signal()                    # from a worker thread: the first screen's pictures are in memory
    _quitForUpdate = Signal()                    # from a worker thread: close MediaVault so setup can replace it
    appUpdateProgress = Signal(float)            # 0..1 while the new setup.exe downloads; -1 = failed              # path, suggested tab name
    matchResults = Signal(str, "QVariantList")   # key, candidates
    matchWaiting = Signal(str, "QVariantList")   # key, the sites still answering ([] = the search is over)
    matchFailed = Signal(str, str)               # key, reason
    matchApplied = Signal(str, str)              # old key, new key (a film can join or leave a box set)
    matchDetailsReady = Signal(str, "QVariantList")   # key, every picked result's details (Fix Scraped Data, step 2)
    matchFilesPicked = Signal(str, str, "QVariantList")   # key, field, [{url, choice}] from "Upload file"
    assetsScanned = Signal("QVariantMap")                 # Settings > Storage: {total, unused, unusedCount, yours} in bytes
    _thumbnailsDone = Signal(str, object)
    _grabsDone = Signal(str, object)

    def __init__(self, app, library: LibraryModel, tabs: TabsModel, frames: dvd_box.FrameProvider, parent=None):
        super().__init__(parent)
        self.app, self.library, self.tabs, self.frames = app, library, tabs, frames
        self.search_model = LibraryModel()          # the Search page's results: apart from the tab's own grid
        self._search_spec: dict = {}
        self._needs_setup = True
        self._tab = -1
        self._subtabs: list = []
        self._folder_cards: list = []
        self._folder_mode = False
        self._subtab_of: dict[int, str] = {}        # the subtab each tab was left on (this session)
        self._billboard, self._insights = {"visible": False, "items": []}, {}
        self._bb_keys: list[str] = []  # the carousel deck; kept across refreshes so it does not reshuffle
        self._ignored_now: dict[str, set] = {}   # Library health: hidden until MediaVault restarts
        self._offline: list[str] = []
        self.stream = streaming.StreamServer()
        self._remote_info: dict = {}
        if streaming.StreamServer.remote_on():        # Remote access: your devices reach the library whenever it runs
            QTimer.singleShot(2500, lambda: self.setStreaming(True))
        self._devices: list = []
        self._insights_visible = False
        self._recent: list = []
        from utils.gamepad import Gamepad
        self.gamepad = Gamepad(self)
        self.gamepad.connectedChanged.connect(self.controlsChanged)
        self.gamepad.buttonPressed.connect(lambda b: self.gamepad.capturing and self.padButton.emit(b))
        self._idle = QTimer(self)                 # auto-lock: a look at the clock every 20 seconds, nothing per event
        self._idle.setInterval(20_000)
        self._idle.timeout.connect(lambda: self.idle_check(idle_seconds()))
        self._idle.start()
        self._thumbs: list = []
        self._thumb_lock = threading.Lock()       # the thumbnail queue: title -> item, the titles looked at this session
        self._thumb_todo, self._thumb_busy, self._thumb_tried, self._thumb_swept = {}, False, set(), None
        # a burst of changes (a scan adding files, the folder watcher) becomes one refresh, not one per event
        self._reload_soon = QTimer(self)
        self._reload_soon.setSingleShot(True)
        self._reload_soon.setInterval(80)
        self._reload_soon.timeout.connect(self.reload)
        self.libraryChanged.connect(self._reload_soon.start)
        self._thumbnailsDone.connect(self._store_thumbnails)
        self._grabsDone.connect(self._store_grabs)
        self._subs_asked = set()             # titles whose subtitle tracks were looked for this run
        self._grabs, self._grab_n, self._grab_gen = [], 0, 0          # screengrabs in RAM until added or dropped
        self._update_count = 0
        self._startup_ready = False
        self.componentsChecked.connect(self._count_updates)
        self._firstPictures.connect(self.mark_ready)
        self._quitForUpdate.connect(self._quit_for_update)     # queued: runs on the main thread
        self._restartNow.connect(self.restartApp)
        self._backing = threading.Lock()                       # one backup job at a time
        self._places: dict = {}                                # the Where your folders are window: what it is about
        self._locked = False
        self._unlocking = False
        self._match_hits: dict[str, dict] = {}                # Fix Scraped Data: key -> {pid: full details}
        self._private_open = False                            # signed in this session: private tabs show
        self._lock_reason, self._pending_tab = "app", -1
        self._continue: list = []
        self._undo = None
        self._guides: set = set()                             # series whose episode guide was asked for this session
        self.hwnd = None                                       # the library window: Windows' sign-in prompt sits on it
        self._unlocked.connect(self._set_unlocked)
        self._jobs: dict[int, dict] = {}
        self._progress.connect(self._on_progress)
        from utils import progress
        progress.subscribe(self._progress.emit)
        try:
            from utils import applock
            # "private": only the private tabs ask you to sign in; the rest of the library opens as usual
            self._locked = db.db_exists() and applock.enabled() and db.get_setting("lock_scope", "app") != "private"
        except Exception:
            log.exception("app lock")

    # -- properties
    @Property(bool, notify=startupReadyChanged)
    def startupReady(self):
        return self._startup_ready

    # -- progress pills: scraping, artwork and downloads (utils/progress.py)
    @Property("QVariantList", notify=jobsChanged)
    def jobs(self):
        return list(self._jobs.values())

    @Slot("QVariantMap")
    def _on_progress(self, event: dict):
        jid = int(event["id"])
        self._jobs[jid] = event
        if event.get("state") != "running":              # it stays a moment to show it finished, then goes
            QTimer.singleShot(1800 if event.get("state") == "done" else 4000, lambda: self._drop_job(jid))
        self.jobsChanged.emit()

    def _drop_job(self, jid: int):
        if self._jobs.pop(jid, None) is not None:
            self.jobsChanged.emit()

    # -- Privacy: the launch lock (utils/applock.py)
    @Property(bool, notify=lockedChanged)
    def locked(self):
        return self._locked

    def _set_unlocked(self):
        if self._locked:
            self._locked = False
            self._private_open = True                # one sign-in opens the private tabs too
            tab, self._pending_tab, self._lock_reason = self._pending_tab, -1, "app"
            self.lockedChanged.emit()
            if not self._needs_setup:
                self.reload()
                self.privateOpened.emit(tab)

    def private_closed(self) -> set:
        """Private folders whose titles are hidden right now."""
        if self._private_open:
            return set()
        try:
            from utils import applock
            return db.private_dirs() if applock.enabled() else set()
        except Exception:
            return set()

    @Property(str, notify=lockedChanged)
    def lockReason(self):
        return self._lock_reason

    @Slot(int)
    def requestPrivate(self, tab_id: int):
        """A private tab was clicked: ask to sign in (the lock screen, with a Cancel)."""
        if self._locked or not self.private_closed():
            return
        self._lock_reason, self._pending_tab, self._locked = "private", tab_id, True
        self.lockedChanged.emit()

    @Slot()
    def cancelLock(self):
        if self._locked and self._lock_reason == "private":
            self._locked, self._lock_reason, self._pending_tab = False, "app", -1
            self.lockedChanged.emit()

    @Slot(result="QVariantMap")
    def lockInfo(self):
        from utils import applock
        return applock.summary()

    @Slot(str)
    def unlockWithPassword(self, password: str):
        self._try_unlock(lambda a: a.check_password(password), "Wrong password")

    @Slot(str)
    def unlockWithKey(self, kind: str):
        """kind: "hello", "key", "phone", or "" for any saved one. Windows shows its own sign-in prompt."""
        self._try_unlock(lambda a: a.verify_key(kind or None, self.hwnd), "Sign-in was cancelled or not recognised")

    def _try_unlock(self, check, failed: str):
        if not self._locked or self._unlocking:
            return
        self._unlocking = True

        def work():
            from utils import applock
            try:
                ok = check(applock)
            except Exception as e:
                log.exception("unlock")
                ok, failed_msg = False, f"Could not sign in: {e}"
            else:
                failed_msg = failed
            self._unlocking = False
            if ok:
                self._unlocked.emit()
            self.unlockResult.emit(ok, "" if ok else failed_msg)
        threading.Thread(target=work, daemon=True, name="unlock").start()

    @Slot()
    def lockNow(self):
        """Settings > Privacy & Services > Lock > Lock now: stop playback and show the lock screen."""
        self._lock_now()

    def _lock_now(self, quiet: bool = False):
        """quiet: auto-lock, which does nothing when there is nothing left to lock."""
        from utils import applock
        if not applock.enabled() or self._locked:
            return
        if quiet and db.get_setting("lock_scope", "app") == "private" and not (self._private_open and db.private_dirs()):
            return
        try:
            self.app.engine.stop()
        except Exception:
            log.warning("stop before lock", exc_info=True)
        self._private_open = False
        if db.get_setting("lock_scope", "app") == "private":     # only the private tabs close
            self.reload()
            self.privateOpened.emit(-1)
            self.toast.emit("Private tabs locked")
            return
        self._locked = True
        self.lockedChanged.emit()

    @Slot(str, result=str)
    def setLockPassword(self, password: str) -> str:
        """Returns "" when saved, else what is wrong with it."""
        from utils import applock
        try:
            applock.set_password(password)
        except ValueError as e:
            return str(e)
        self.lockChanged.emit()
        self.toast.emit("Password set: MediaVault asks for it when it starts")
        return ""

    @Slot()
    def clearLockPassword(self):
        from utils import applock
        applock.clear_password()
        self.lockChanged.emit()

    @Slot(str)
    def addLockKey(self, kind: str):
        def work():
            from utils import applock
            try:
                entry = applock.add_key(kind, self.hwnd)
                self.toast.emit(f"{entry['label']} added")
            except Exception as e:
                log.info("adding a sign-in did not complete", exc_info=True)
                self.toast.emit(f"Not added: {e}" if str(e) else "Not added: cancelled")
            self.lockChanged.emit()
        threading.Thread(target=work, daemon=True, name="add-passkey").start()

    @Slot(str)
    def removeLockKey(self, key_id: str):
        from utils import applock
        applock.remove_key(key_id)
        self.lockChanged.emit()

    @Slot()
    def turnOffLock(self):
        from utils import applock
        applock.reset()
        self.lockChanged.emit()
        self.toast.emit("Lock turned off")

    @Slot()
    def mark_ready(self):
        if not self._startup_ready:
            self._startup_ready = True
            self.startupReadyChanged.emit()

    @Property(int, notify=updateCountChanged)
    def updateCount(self):
        return self._update_count

    @Slot("QVariantList")
    def _count_updates(self, rows):
        n = sum(1 for r in rows if r.get("status") == "update" and r.get("kind") not in ("bundled", "system"))
        if n != self._update_count:
            self._update_count = n
            self.updateCountChanged.emit()

    @Slot()
    def _quit_for_update(self):
        QTimer.singleShot(700, self.app.quit)

    @Property(bool, notify=needsSetupChanged)
    def needsSetup(self):
        return self._needs_setup

    @needsSetup.setter
    def needsSetup(self, value):
        if value != self._needs_setup:
            self._needs_setup = value
            self.needsSetupChanged.emit()

    @Property("QVariantMap", notify=billboardChanged)
    def billboard(self):
        return self._billboard

    @Property("QVariantMap", notify=insightsChanged)
    def insights(self):
        return self._insights

    @Property("QVariantList", notify=offlineChanged)
    def offlineFolders(self):
        """Names of watched folders that cannot be reached right now (drive unplugged, share not mounted)."""
        return self._offline

    @Property(bool, notify=insightsVisibleChanged)
    def insightsVisible(self):
        return self._insights_visible

    @Property(str, constant=True)
    def deviceInfo(self):
        h = self.app.engine.hw
        return f"{h.backend.upper()} core" + (f" ({h.gpus[0]})" if h.gpus else "")

    @Property(bool, constant=True)
    def rtx(self):
        return self.app.engine.hw.rtx

    # -- refresh
    @Slot()
    def reload(self):
        if self._needs_setup:
            return
        closed = self.private_closed()
        self.library.private_closed = self.tabs.private_closed = closed
        if self._tab in closed:
            self._tab = -1
        self.tabs.reload()
        self._apply_layout()
        self._refresh_subtabs()
        cards = self.library.reload(None if self._tab < 0 else self._tab)
        self._auto_thumbs()
        self._refresh_billboard(cards)
        self._refresh_continue(cards)
        offline = [d["tab_name"] for d in db.list_directories() if not os.path.isdir(d["folder_path"])]
        if offline != self._offline:
            self._offline = offline
            self.offlineChanged.emit()
        self._refresh_insights()

    @Slot(str, str, str, str, bool)
    def setView(self, query: str, sort: str, genre: str, quality: str, unwatched: bool):
        """Search box and filter bar. Billboard and tabs are not affected."""
        self.library.view = {"query": query[:200], "sort": sort if sort in dict(SORTS) else "title", "genre": genre,
                             "quality": quality if quality in dict(QUALITIES) else "", "unwatched": bool(unwatched)}
        self.library.reload(None if self._tab < 0 else self._tab)
        self._auto_thumbs()

    # -- a tab's layout: DVD cases (the grid or the shelf) or Landscape (16:9 thumbnails). Saved per folder; -1: All
    @Property(bool, notify=layoutChanged)
    def landscape(self):
        return self.library.landscape

    def _apply_layout(self):
        on = self._tab in set(db.hidden("landscape_dirs"))
        if on != self.library.landscape:
            self.library.landscape = on
            self.layoutChanged.emit()

    # -- subtabs: a folder tab's first-level subfolders (Movies > All, English, Japanese). Off per folder in Configure
    @Property("QVariantList", notify=subtabsChanged)
    def subtabs(self):
        return self._subtabs

    @Property(str, notify=subtabsChanged)
    def subtab(self):
        return self._subtab_of.get(self._tab, "")

    def _refresh_subtabs(self):
        d = db.get_directory(self._tab) if self._tab >= 0 else None
        folder_mode = bool(d) and self._tab in set(db.hidden("folders_dirs"))
        self.library.nowatch = set(db.hidden("nowatch_dirs"))
        items = db.list_media(self._tab) if d else []
        rows = [] if not d or (self._tab in set(db.hidden("nosubtab_dirs")) and not folder_mode) \
            else subtab_rows(d["folder_path"], items)
        if not folder_mode and not worth_subtabs(rows):       # a folder per film: no subtab row
            rows = []
        loose = bool(d) and any(os.path.dirname(it["file_path"]) == d["folder_path"] for it in items)
        rel = self._subtab_of.get(self._tab, "")
        allowed = {r["rel"] for r in rows} | ({"*"} | ({"~"} if loose else set()) if folder_mode else set())
        if rel and rel not in allowed:                         # its subfolder is gone (or left out)
            rel = self._subtab_of[self._tab] = ""
        root = d["folder_path"] if d else ""
        under = (db.norm(os.path.join(root, rel)) + os.sep) if d and rel and rel not in ("*", "~") else ""
        flags = (under, root if rel == "~" else "", folder_mode and rel == "")
        cards = folder_cards(self._tab, root, items, rows, loose, db.get_setting("folder_sort", "name") or "name") \
            if folder_mode else []
        if (rows, flags, cards, folder_mode) != (self._subtabs, (self.library.under, self.library.root_only,
                                                                  self.library.hide_all), self._folder_cards, self._folder_mode):
            self._subtabs, self._folder_cards, self._folder_mode = rows, cards, folder_mode
            self.library.under, self.library.root_only, self.library.hide_all = flags
            self.subtabsChanged.emit()

    # -- a folder-cards tab (Configure > Open on folder cards): one card per subfolder (an artist), then its videos
    @Property(bool, notify=subtabsChanged)
    def folderMode(self):
        return self._folder_mode

    @Property("QVariantList", notify=subtabsChanged)
    def folderCards(self):
        return self._folder_cards

    @Property(bool, notify=boxSetsChanged)
    def boxSetsOn(self):
        return db.sets_on(self._tab)

    @Slot(bool)
    def setBoxSets(self, on: bool):
        """The Box sets pill: on or off for this tab only (kept between sessions)."""
        db.set_sets_on(self._tab, on)
        self.boxSetsChanged.emit()
        self.reload()

    @Property(bool, notify=subtabsChanged)
    def trackWatched(self):
        return self._tab not in set(db.hidden("nowatch_dirs"))

    @Property(str, notify=subtabsChanged)
    def folderSort(self):
        return db.get_setting("folder_sort", "name") or "name"

    @Slot(str)
    def setFolderSort(self, how: str):
        if how in ("name", "count", "recent"):
            db.set_setting("folder_sort", how)
            self._refresh_subtabs()
            self.subtabsChanged.emit()

    @Slot(str)
    def toggleFolderFav(self, rel: str):
        favs = folder_favs()
        mine = set(favs.get(str(self._tab), []))
        mine.symmetric_difference_update({rel})
        favs[str(self._tab)] = sorted(mine)
        db.set_setting("folder_favs", json.dumps(favs))
        self._refresh_subtabs()

    folderPicturePicked = Signal(str, str, str)       # folder (rel), image url, path: the crop editor opens on it

    @Slot(str)
    def pickFolderPicture(self, rel: str):
        """Your own picture for a folder card (an artist's photo): choose a file, then frame it in the crop editor."""
        d = db.get_directory(self._tab) if self._tab >= 0 else None
        if not d:
            return

        def run():
            path = pick_image(os.path.join(d["folder_path"], rel), f"Choose a picture for {rel}")
            if path:
                self.folderPicturePicked.emit(rel, file_url(path, bust=False), path)
        QTimer.singleShot(0, run)

    @Slot(str, str, float, float, float, float, int)
    def saveFolderPicture(self, rel: str, path: str, x: float, y: float, w: float, h: float, turns: int):
        """The crop editor's square frame as fractions of the picture (it may reach past the edges when zoomed out
        to fit the whole picture: that space is filled with a blurred, darker copy). Saved 512 x 512."""
        if self._tab < 0:
            return
        try:
            save_folder_picture(path, x, y, w, h, turns, folder_picture_path(self._tab, rel))
        except Exception as e:
            log.warning("folder picture %s: %s", path, e)
            self.toast.emit("That file is not a picture MediaVault can read")
            return
        self._refresh_subtabs()

    folderArtReady = Signal(str, str, "QVariantList")    # folder (rel), name, its thumbnails: the generator opens on them

    @Slot(str)
    def generateFolderPicture(self, rel: str):
        """Gather the folder's thumbnails for a generated picture; the popup picks, frames and saves."""
        tab = self._tab
        d = db.get_directory(tab) if tab >= 0 else None
        if not d:
            return

        def run():
            from utils import folder_art
            thumbs = []
            try:
                for p in folder_art.candidates(db.list_media(tab), d["folder_path"], rel):
                    try:
                        with Image.open(p) as im:
                            im = ImageOps.exif_transpose(im)
                            thumbs.append({"path": str(p), "url": file_url(p), "iw": im.width, "ih": im.height})
                    except (OSError, ValueError):
                        continue
            except Exception as e:
                log.warning("folder picture for %s: %s", rel, e)
            if thumbs:
                self.folderArtReady.emit(rel, rel, thumbs)
            else:
                self.toast.emit(f"No thumbnails in {rel} yet")
        threading.Thread(target=run, daemon=True).start()

    @Slot(str, str, str)
    def saveFolderArt(self, rel: str, name: str, slices: str):
        """slices: JSON [{path, fx, fy}], left to right."""
        if self._tab < 0:
            return
        from utils import folder_art
        try:
            parts = [(Path(x["path"]), float(x["fx"]), float(x["fy"])) for x in json.loads(slices)]
            if not folder_art.make(name, parts, folder_picture_path(self._tab, rel)):
                raise ValueError("none of the thumbnails could be read")
        except Exception as e:
            log.warning("folder picture for %s: %s", rel, e)
            self.toast.emit(f"Could not make the picture: {e}")
            return
        self._refresh_subtabs()

    @Slot(str)
    def clearFolderPicture(self, rel: str):
        try:
            folder_picture_path(self._tab, rel).unlink()
        except OSError:
            pass
        self._refresh_subtabs()

    @Slot(str)
    def selectSubtab(self, rel: str):
        """"" = All (on a folder-cards tab: the cards; "*" every video, "~" the loose files). Only this tab's grid
        follows; its rows (Continue Watching, Recently Added) show the whole tab."""
        if self._tab < 0 or rel == self._subtab_of.get(self._tab, ""):
            return
        self._subtab_of[self._tab] = rel
        self._refresh_subtabs()
        self.library.reload(self._tab)
        self._auto_thumbs()

    # -- a folder's subfolders: each can be left out of the library (with everything inside it)
    @Slot(int)
    def listSubfolders(self, dir_id: int):
        """In the background (a big drive takes a moment): subfoldersReady(dir_id, rows) with rows
        [{rel, name, depth, videos, excluded, inherited}] in tree order. videos: in it and below it."""
        d = db.get_directory(dir_id)
        if not d:
            return
        out_rel = db.excluded_subfolders(dir_id)

        def work():
            self.subfoldersReady.emit(dir_id, subfolder_rows(d["folder_path"], out_rel))
        threading.Thread(target=work, daemon=True, name="subfolders").start()

    @Slot(int, str, bool)
    def setSubfolderIncluded(self, dir_id: int, rel: str, included: bool):
        """Tick: the subfolder is back (new files in it are added); untick: its titles leave the tab, the scan, scraping
        and the watcher, but keep their tags, notes and history for when you tick it again."""
        d = db.get_directory(dir_id)
        if not d or not rel or os.path.isabs(rel) or rel.startswith(".."):
            return
        rel = os.path.normpath(rel)
        now = db.excluded_subfolders(dir_id)
        if included:
            now = [r for r in now if r != rel]
        else:
            now = [r for r in now if not r.startswith(rel + os.sep)] + [rel]
        db.set_excluded_subfolders(dir_id, now)
        self.reload()
        if included:                          # files added while it was left out
            def work():
                import watcher
                try:
                    if watcher.index_paths(d, watcher.scan_paths(os.path.join(d["folder_path"], rel))):
                        self.libraryChanged.emit()
                except Exception:
                    log.warning("adding %s", rel, exc_info=True)
            threading.Thread(target=work, daemon=True, name="subfolder-scan").start()

    @Slot(int, bool)
    def setTabLandscape(self, tab: int, on: bool):
        now = set(db.hidden("landscape_dirs"))
        (now.add if on else now.discard)(int(tab))
        db.set_hidden("landscape_dirs", now)
        self.reload()

    def _auto_thumbs(self):
        """Landscape tabs: titles with no wide picture at all get a frame from their video, once, in the background. The
        cards on screen go first; then every other title of every Landscape tab, opened or not (looked through again only
        when the library, or which tabs are Landscape, changed)."""
        closed, dirs = self.private_closed(), set(db.hidden("landscape_dirs"))
        dirs -= closed
        tried = self._thumb_tried
        if self.library.landscape and self._thumb_todo:           # waiting already, and now on screen: to the front
            with self._thumb_lock:
                seen = {r["key"] for r in self.library._rows}
                self._thumb_todo = dict(sorted(self._thumb_todo.items(), key=lambda x: x[0] not in seen))
        cards = [r["_card"] for r in self.library._rows if not r["offline"] and not r["key"].startswith("set:")
                 and r["key"] not in tried] if self.library.landscape else []
        now = (sorted(dirs), sorted(closed), db.library_stamp()) if dirs else None
        sweep, self._thumb_swept = now is not None and now != self._thumb_swept, now
        if not cards and not sweep:
            return
        tried.update(c["key"] for c in cards)     # each card is checked once a session

        def find():       # thousands of file checks: off the interface's thread, so the tab opens at once
            try:
                files = FolderIndex()
                bare = lambda cs: [(c["key"], it) for c in cs if not wide_picture(c, art_item(c), files)    # noqa: E731
                                   and (it := self._target(c["key"]))]
                self._make_thumbs(bare(cards), first=True)
                online = {d["id"]: os.path.isdir(d["folder_path"]) for d in db.list_directories()} if sweep else {}
                for tab in sorted(dirs, reverse=True) if sweep else ():
                    rest = db.list_library(None if tab < 0 else tab)
                    if tab < 0:
                        rest = db.visible_in_all(rest, db.search_index())
                    rest = [c for c in rest if c["key"] not in tried and not c["key"].startswith("set:")
                            and c["parent_directory_id"] not in closed and online.get(c["parent_directory_id"])]
                    tried.update(c["key"] for c in rest)
                    self._make_thumbs(bare(rest))
            except Exception:
                log.warning("looking for missing thumbnails", exc_info=True)
        threading.Thread(target=find, daemon=True, name="thumb-check").start()

    def _make_thumbs(self, items: list, first: bool = False):
        """[(key, item)]: a frame from each video as its thumbnail, in the background, one queue for everyone who asks.
        first: before what is waiting. The library refreshes every few seconds, so they show as they are made."""
        with self._thumb_lock:
            fresh = [(k, it) for k, it in items if first or k not in self._thumb_todo]
            self._thumb_todo = {**dict(fresh), **{k: v for k, v in self._thumb_todo.items() if k not in dict(fresh)}} if first \
                else {**self._thumb_todo, **dict(fresh)}
            if not self._thumb_todo or self._thumb_busy:
                return
            self._thumb_busy = True
        threading.Thread(target=self._thumb_work, daemon=True, name="thumbs").start()

    def _thumb_next(self):
        """The next title to do; None when there are none left (the worker is then done)."""
        with self._thumb_lock:
            if not self._thumb_todo:
                self._thumb_busy = False
                return None
            key = next(iter(self._thumb_todo))
            return key, self._thumb_todo.pop(key)

    def _thumb_work(self):
        from utils import progress
        try:
            hp = media_probe.HeadlessPlayer()
        except Exception:
            log.info("no libmpv: Landscape thumbnails are not made from the videos")
            with self._thumb_lock:
                self._thumb_todo, self._thumb_busy = {}, False
            return
        done = made = 0
        shown = time.monotonic()
        try:
            with progress.task("Making thumbnails", total=len(self._thumb_todo)) as t:
                while job := self._thumb_next():
                    key, it = job
                    while (getattr(self.app.engine, "state", None) or {}).get("active") is True:       # not while something plays
                        time.sleep(2)
                    t.update(total=done + 1 + len(self._thumb_todo))
                    t.step(detail=it["title"])
                    done += 1
                    try:
                        if not hp.open(it["file_path"]):
                            continue
                        dur = it["duration"] or hp.info().get("duration") or 0
                        frame = hp.frame_at(min(dur * 0.2, 600) if dur else 30)
                        if frame is not None:
                            scraper.save_webp(frame, scraper.thumb_path(art_item({**it, "key": key})), box=scraper.THUMB_BOX)
                            made += 1
                    except Exception:
                        log.warning("thumbnail for %s", it["title"], exc_info=True)
                    if made and time.monotonic() - shown > 3:
                        made, shown = 0, time.monotonic()
                        self.libraryChanged.emit()
        except Exception:                          # never left marked as busy: nothing would be made again
            log.exception("making thumbnails")
            with self._thumb_lock:
                self._thumb_busy = False
        finally:
            hp.close()
        if made:
            self.libraryChanged.emit()

    @Slot(bool)
    def setShelf(self, on: bool):
        self.library.spines = on
        self.library.reload(None if self._tab < 0 else self._tab)

    @Slot(result="QVariantMap")
    def viewOptions(self):
        """Choices for the filter bar: sorts, qualities, and the genres found in the library."""
        genres = sorted({g for info in db.search_index().values() for g in info["genres"]}, key=str.lower)
        return {"sorts": [{"value": v, "label": l} for v, l in SORTS],
                "qualities": [{"value": "", "label": "Any quality"}] + [{"value": v, "label": l} for v, l in QUALITIES],
                "genres": [{"value": "", "label": "All genres"}] + [{"value": g, "label": g} for g in genres]}

    @Slot(int)
    def selectTab(self, tab_id: int):
        if tab_id in self.private_closed():
            return
        self._tab = tab_id
        self.boxSetsChanged.emit()
        self._bb_keys = []  # new tab, new random picks
        t = time.perf_counter()
        self._apply_layout()
        self._refresh_subtabs()
        cards = self.library.reload(None if tab_id < 0 else tab_id, fresh=True)
        self._auto_thumbs()
        self._refresh_billboard(cards)
        self._refresh_continue(cards)
        log.info("tab %s: %d cards, built in %d ms", tab_id, self.library.rowCount(), (time.perf_counter() - t) * 1000)

    # -- Continue Watching: what you stopped part-way, newest first (off in Settings, or per tab in its Configure)
    @Property("QVariantList", notify=continueChanged)
    def continueWatching(self):
        return self._continue

    def _refresh_continue(self, cards: list[dict]):
        rows = []
        if db.get_setting("continue_watching", "1") != "0" and self._tab not in set(db.hidden("continue_dirs")):
            files = FolderIndex()
            quiet = set(db.hidden("nowatch_dirs"))
            started = [c for c in cards if c.get("parent_directory_id") not in quiet and not c["is_completed"] and (
                (c["last_position"] or 0) > 10 or (c["watched"] and (c["episodes"] or c.get("films"))))]
            started.sort(key=lambda c: c.get("last_watched") or "", reverse=True)
            pref = self.library.title_pref
            for c in started[:12]:
                poster = scraper.cover_path(art_item(c), files.has)
                dur, pos = c["duration"] or 0, c["last_position"] or 0
                left = duration_label(max(0, dur - pos)) if pos > 10 and dur else ""
                what = db.episode_suffix(c["title"]).strip() if c["episodes"] else ""
                rows.append({"key": c["key"], "title": display_titles(c, pref)[0], "poster": files.card(poster) if files.has(poster) else "",
                             "progress": min(1.0, pos / dur) if dur and pos > 10 else 0.0,
                             "note": " \u00B7 ".join(x for x in (what or ("Next up" if pos <= 10 else ""), f"{left} left" if left else "") if x)})
        if rows != self._continue:
            self._continue = rows
            self.continueChanged.emit()
        self._refresh_recent(cards)

    # -- Recently Added: the newest titles in this tab (off in Settings, or per tab in its Configure)
    @Property("QVariantList", notify=recentChanged)
    def recentlyAdded(self):
        return self._recent

    def _refresh_recent(self, cards: list[dict]):
        rows = []
        if db.get_setting("recently_added", "1") != "0" and self._tab not in set(db.hidden("recent_dirs")):
            files = FolderIndex()
            pref = self.library.title_pref
            now = datetime.now(timezone.utc)
            new = sorted((c for c in cards if c.get("added_at")), key=lambda c: c["added_at"], reverse=True)
            for c in new[:12]:
                age = added_label(c["added_at"], now)
                if not age:                      # older than a month: not "recent" any more
                    break
                poster = scraper.cover_path(art_item(c), files.has)
                rows.append({"key": c["key"], "title": display_titles(c, pref)[0], "progress": 0.0, "note": age,
                             "poster": files.card(poster) if files.has(poster) else ""})
        if rows != self._recent:
            self._recent = rows
            self.recentChanged.emit()

    # -- keyboard and controller: one list of actions, each remappable in Settings > Playback > Controls (utils/controls.py)
    @Slot()
    def pressEscape(self):
        """The mouse's Back button over a window inside the app: it closes it, as Esc does."""
        win = QGuiApplication.focusWindow()
        if win:
            for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                QGuiApplication.sendEvent(win, QKeyEvent(kind, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))

    @Slot(int, int, result=str)
    def keyAction(self, key: int, modifiers: int) -> str:
        """The action a key press means ("" = none): the grid, the tab bar and View More ask this."""
        from utils import controls
        return controls.action_for_key(key, modifiers)

    @Property("QVariantList", notify=controlsChanged)
    def controlRows(self):
        from utils import controls
        return controls.rows()

    @Property("QVariantList", constant=True)
    def padButtons(self):
        from utils import controls
        return list(controls.BUTTONS)

    @Property(str, notify=controlsChanged)
    def padStatus(self):
        g = self.gamepad
        if not g.available:
            return "Controllers need Windows (XInput)"
        if not g.connected:
            return "No controller connected. Xbox controllers, and most others in their Xbox mode, work."
        return f"{g.connected} controller{'s' if g.connected != 1 else ''} connected"

    @Slot(str, int, int)
    def setKeyBinding(self, action: str, key: int, modifiers: int):
        from utils import controls
        controls.set_key(action, key, modifiers)
        self.controlsChanged.emit()

    @Slot(str, str)
    def setPadBinding(self, action: str, button: str):
        from utils import controls
        controls.set_pad(action, button)
        self.controlsChanged.emit()

    @Slot(bool)
    def capturePad(self, on: bool):
        """Settings waits for a controller button: presses are reported (padButton), not turned into keys."""
        self.gamepad.capturing = on

    @Slot()
    def resetControls(self):
        from utils import controls
        controls.reset()
        self.controlsChanged.emit()

    @Slot(result="QVariantList")
    def tabOrder(self):
        """The tab bar, left to right: [{id, name, locked}] (Tab / Shift+Tab, or the shoulder buttons, walk it)."""
        return [{"id": i, "name": n, "locked": bool(l)} for i, n, l in self.tabs._rows]

    # -- resume or start over; a random pick
    @Slot(str, result=str)
    def resumeLabel(self, key: str) -> str:
        """"42:10" when this title was stopped part-way and Settings says to ask; "" = just play."""
        if db.get_setting("resume_prompt", "1") == "0":
            return ""
        item = db.get_media(key) if ":" not in key else self._target(key)
        if not item or item["is_completed"] or (item["last_position"] or 0) <= 10:
            return ""
        return clock_label(item["last_position"])

    @Slot(result=str)
    def surprise(self) -> str:
        """A random title from what the grid shows now (tab, filters, search); one you have not finished if there is one."""
        rows = self.library._rows
        pool = [r for r in rows if not r.get("done")] or rows
        return random.choice(pool)["key"] if pool else ""

    # -- auto-lock
    @Slot()
    def windowMinimized(self):
        engine = self.app.engine
        if db.get_setting("lock_on_minimize", "0") == "1" and not getattr(engine, "pip", False) and getattr(engine, "session", None) is None:
            self._lock_now(quiet=True)

    def idle_check(self, idle_seconds: float):
        try:
            minutes = float(db.get_setting("auto_lock_minutes", "0") or 0)
        except ValueError:
            minutes = 0
        if minutes > 0 and idle_seconds >= minutes * 60 and getattr(self.app.engine, "session", None) is None:
            self._lock_now(quiet=True)             # a film playing is not "away"

    # -- rename files on disk to match their titles
    @Slot("QVariantList", result="QVariantList")
    def renamePlan(self, keys):
        from utils import rename
        items = [it for k in keys for u in db.uuids_for(str(k)) if (it := db.get_media(u))]
        return rename.plan(items)

    @Slot("QVariantList")
    def renameApply(self, rows):
        from utils import progress, rename
        rows = [dict(r) for r in rows if not dict(r).get("problem")]
        if not rows:
            return

        def work():
            try:
                with progress.task(f"Renaming {len(rows)} file{'s' if len(rows) != 1 else ''}", total=len(rows)) as t:
                    done, errors = rename.apply(rows, lambda name: t.step(detail=name))
                self.toast.emit(f"Renamed {done} file{'s' if done != 1 else ''}" + (f" \u00B7 {len(errors)} skipped: {errors[0]}" if errors else ""))
            except Exception as e:
                log.exception("rename")
                self.toast.emit(f"Rename stopped: {e}")
            self.libraryChanged.emit()
        threading.Thread(target=work, daemon=True, name="rename").start()

    # -- your own order for the films of a box set
    @Slot(str, str, int)
    def moveFilm(self, set_key: str, uuid: str, to: int):
        if not set_key.startswith("set:"):
            return
        ids = [f["uuid"] for f in db.films_in_set(set_key[4:])]
        if uuid not in ids:
            return
        ids.remove(uuid)
        ids.insert(max(0, min(len(ids), to)), uuid)
        db.set_film_order(set_key[4:], ids)
        self.reload()

    @Slot(str)
    def resetFilmOrder(self, set_key: str):
        if set_key.startswith("set:"):
            db.set_film_order(set_key[4:], [])
            self.reload()

    @Slot(int, result=str)
    def tabName(self, tab_id: int) -> str:
        d = db.get_directory(tab_id) if tab_id >= 0 else None
        return d["tab_name"] if d else "All"

    @Slot(str, str)
    def setMarkFilter(self, kind: str, _unused: str = ""):
        """The Favourites / Watchlist pills: "" shows everything."""
        self.library.mark = kind if kind in db.MARKS else ""
        self.library.reload(None if self._tab < 0 else self._tab)
        self._auto_thumbs()

    # -- things done to one card or to a selection of them (right-click menu, selection bar)
    @Slot("QVariantList", bool)
    def setWatched(self, keys, done: bool):
        db.set_watched([u for k in keys for u in db.uuids_for(str(k))], done)
        self.reload()

    @Slot("QVariantList", str, bool)
    def setMark(self, keys, kind: str, on: bool):
        db.set_mark([str(k) for k in keys], kind, on)
        self.library.reload(None if self._tab < 0 else self._tab)

    @Slot("QVariantList", str, result=str)
    def groupIntoSet(self, keys, name: str) -> str:
        """Selected films into one new box set. Returns its key ("" when fewer than two films were selected)."""
        uids = [str(k) for k in keys if not str(k).startswith(("show:", "set:"))]
        films = [u for u in uids if (db.get_media(u) or {}).get("media_type") == "movie"]
        name = name.strip()
        if len(films) < 2 or not name:
            self.toast.emit("Select two or more films to make a box set")
            return ""
        cid = db.new_set_id()
        db.add_to_set(films, cid, name)
        self.reload()
        return f"set:{cid}"

    @Slot("QVariantList")
    def fetchMissingFor(self, keys):
        """Fetch missing details for the selected titles only."""
        uids = {u for k in keys for u in db.uuids_for(str(k))}
        dirs = {(db.get_media(u) or {}).get("parent_directory_id") for u in uids} - {None}

        def work():
            from watcher import fetch_missing
            n = 0
            for did in dirs:
                d = db.get_directory(did)
                try:
                    n += fetch_missing(d, only=uids) if d else 0
                except Exception as e:
                    log.exception("fetch missing (selection)")
                    self.toast.emit(f"Could not update: {e}")
            self.toast.emit(f"Updated {n} title{'s' if n != 1 else ''}" if n else "Nothing missing in the selection")
            self.libraryChanged.emit()
        threading.Thread(target=work, daemon=True, name="fetch-selection").start()

    # -- Undo: the last removal can be taken back for a few seconds
    def _offer_undo(self, message: str, undo):
        self._undo = undo
        self.undoOffered.emit(message)

    @Slot()
    def undoLast(self):
        undo, self._undo = self._undo, None
        if undo:
            try:
                undo()
            except Exception:
                log.exception("undo")
                self.toast.emit("Could not undo that")
            self.reload()

    # -- a series' episode guide: names, synopses and pictures (TMDB, else TVmaze), fetched once when it is opened
    @Slot(str)
    def fetchEpisodeGuide(self, key: str):
        if not key.startswith("show:") or key in self._guides:
            return
        self._guides.add(key)
        eps = db.episodes_in(key[5:])
        if not eps:
            return

        def work():
            try:
                seasons = {se[0] for se in (scraper.season_episode(e["title"]) for e in eps) if se}
                guide = scraper.episode_guide(db.series_title(eps[0]["title"]), eps[0].get("tmdb_id"), seasons, scraper.api_keys())
                if not guide:
                    return
                have = {se for se in (scraper.season_episode(e["title"]) for e in eps) if se}
                missing = [(s, n, g.get("name")) for (s, n), g in sorted(guide.items()) if s in seasons and (s, n) not in have]
                changed = [(m[0], m[1]) for m in missing] != [(g["season"], g["number"]) for g in db.gaps(key[5:])]
                db.set_gaps(key[5:], missing)
                todo = [e for e in eps if not (e.get("episode_title") and scraper.still_path(e).exists())]
                if (todo and scraper.save_episode_guide(todo, guide)) or changed:
                    self.boxArtChanged.emit(key)
            except Exception:
                log.warning("episode guide for %s", key, exc_info=True)
        threading.Thread(target=work, daemon=True, name="episode-guide").start()

    def start(self):
        self._insights_visible = db.get_setting("show_insights") == "1"
        self.insightsVisibleChanged.emit()
        self.needsSetup = False  # switches Main.qml from the wizard to the dashboard
        t = time.perf_counter()
        self.reload()
        log.info("library: %d cards on screen, built in %d ms", self.library.rowCount(), (time.perf_counter() - t) * 1000)
        # the vault opens once the first screen's pictures are in memory too, or after a second at most
        QTimer.singleShot(1000, self.mark_ready)
        self.warm_cards()

    def warm_cards(self):
        """Every card picture made card-sized (once; kept in cache/cards) and the first screen of every tab loaded
        into memory, in the background, so browsing never waits for a picture to shrink."""
        if getattr(self, "_warming", False):
            return
        self._warming = True
        try:
            from PySide6.QtGui import QGuiApplication
            screen = QGuiApplication.primaryScreen()
            dpr = screen.devicePixelRatio() if screen else 1.0
        except Exception:
            dpr = 1.0

        def work():
            from utils import progress
            try:
                t = time.perf_counter()
                jobs = card_jobs(dpr)
                cardcache.warm([j for j in jobs if j[4] and cardcache.CACHE.has_copy(*j[:4])])
                self._firstPictures.emit()
                missing = sum(1 for j in jobs if not cardcache.CACHE.has_copy(*j[:4]))
                listed = time.perf_counter() - t
                if missing > 50:            # the first start after updating (or a big new folder): show it
                    with progress.task("Preparing pictures", total=len(jobs)) as task:
                        got = cardcache.warm(jobs, task)
                else:
                    got = cardcache.warm(jobs)
                log.info("card pictures ready: %s (listed in %.1f s, %d new, display scaling %.2f)", got, listed, missing, dpr)
            except Exception:
                log.warning("preparing card pictures", exc_info=True)
            finally:
                self._warming = False
        threading.Thread(target=work, daemon=True, name="warm-cards").start()

    def _refresh_billboard(self, cards: list[dict]):
        deck = billboard_deck(cards, self._bb_keys)
        self._bb_keys = [i["key"] for i in deck["items"]]
        # titles in the carousel with no wide picture at all (no banner, Gallery or fanart): a frame from the video
        tried = self._thumb_tried
        by_key = {c["key"]: c for c in cards}
        bare = [k for k in self._bb_keys if k in by_key and not k.startswith(("set:", "show:")) and k not in tried
                and not banner_for(by_key[k]) and not scraper.fanart_path(by_key[k]).exists()]
        if bare:
            tried.update(bare)
            self._make_thumbs([(k, it) for k in bare if (it := self._target(k))])
        if deck != self._billboard:         # unchanged: the carousel keeps its slide and timer
            self._billboard = deck
            self.billboardChanged.emit()

    def _refresh_insights(self):
        excluded = db.excluded_tags()
        data = db.analytics(excluded, excluded_dirs=set(db.hidden("insights_dirs")) | self.private_closed())
        h, m = divmod(data["total_minutes"], 60)
        insights = {
            "total": f"{h}h {m:02d}m",
            "streak": data["streak"], "bestStreak": data["best_streak"], "finished": data["finished"],
            "weeks": [{"label": d[5:].replace("-", "/"), "minutes": mins} for d, mins in data["weeks"]],
            "topTitles": [{"name": n, "minutes": mins} for n, mins in data["top_titles"]],
            "days": [{"label": d[8:], "minutes": mins} for d, mins in data["days"]],
            "genres": [{"name": n, "minutes": mins, "rating": r or 0} for n, mins, r in data["genres"]],
            # hidden ones first; automatic tags (from folder and file names) after yours, shown without "auto:"
            "tags": sorted(({"name": t, "hidden": t in excluded, "auto": t.startswith("auto:"),
                             "label": t[5:] if t.startswith("auto:") else t} for t in db.user_tags()),
                           key=lambda x: (not x["hidden"], x["auto"], x["label"].casefold())),
            "folders": [{"id": d["id"], "name": d["tab_name"], "hidden": d["id"] in set(db.hidden("insights_dirs"))}
                        for d in db.list_directories()],
        }
        if insights != self._insights:
            self._insights = insights
            self.insightsChanged.emit()

    @Slot()
    def refreshInsights(self):
        """The Insights window: fresh numbers each time it opens (a film watched since counts)."""
        self._refresh_insights()

    @Slot()
    def toggleInsights(self):
        self._insights_visible = not self._insights_visible
        db.set_setting("show_insights", "1" if self._insights_visible else "0")
        self.insightsVisibleChanged.emit()

    @Slot(str)
    def toggleTag(self, tag: str):
        now = set(db.excluded_tags())
        now.symmetric_difference_update({tag})
        db.set_excluded_tags(now)
        self._refresh_insights()

    # -- playing
    def _target(self, key: str) -> dict | None:
        if key.startswith("show:") or key.startswith("set:"):
            items = db.episodes_in(key[5:]) if key.startswith("show:") else db.films_in_set(key[4:])
            return db.next_up(items) if items else None
        return db.get_media(key)

    def _art_items(self, key: str) -> list[dict]:
        """Items whose box art a change applies to: the box set itself, else every file of the card."""
        if key.startswith("set:"):
            films = db.films_in_set(key[4:])
            return [scraper.collection_item(key[4:], films[0]["collection_name"] if films else "")]
        return [i for i in (db.get_media(u) for u in db.uuids_for(key)) if i]

    @Slot(str)
    def play(self, key: str):
        item = self._target(key)
        if item:
            self.app.play(item["file_path"])

    # -- detail view
    @Slot(str, result="QVariantMap")
    def detail(self, key: str):
        return scraper.untag(self._detail(key))   # scraped text is only ever shown as text

    def _detail(self, key: str):
        item = self._target(key)
        if not item:
            return {}
        eps = db.episodes_in(key[5:]) if key.startswith("show:") else []
        films = db.films_in_set(key[4:]) if key.startswith("set:") else []
        if eps:
            item = {**item, "title": db.series_title(eps[0]["title"])}
        art = item
        if films:
            name = films[0]["collection_name"] or item["title"]
            own = set_synopsis(key[4:], films)
            item = {**item, "title": name, "release_date": films[0]["release_date"],
                    "synopsis": own or " \u00B7 ".join(f'{f["title"]} ({(f["release_date"] or "")[:4]})' if f["release_date"] else f["title"]
                                             for f in films)}
            art = {**scraper.collection_item(key[4:], name), "synopsis": item["synopsis"]}
        tex = dvd_box.box_textures(art)
        facts = [{"label": l, "value": v} for l, v in (
            ("Resolution", item["resolution"]), ("Codec", item["codec"]), ("File type", os.path.splitext(item["file_path"])[1].lower()),
            ("Audio", item["audio_layout"]),
            ("Frame rate", f"{item['frame_rate']:g} fps" if item.get("frame_rate") else ""),
            ("Length", duration_label(item["duration"])), ("Rated", item.get("certification") or "")) if v]
        if films:
            facts = [{"label": "Films", "value": str(len(films))},
                     {"label": "Length", "value": duration_label(sum(f["duration"] or 0 for f in films))}]
        resume = item["last_position"] > 10 and not item["is_completed"]
        shown, disc = display_titles({**item, "key": key}), scraper.disc_art(art)
        # a film in a box set: the set's synopsis, and what its episode synopsis starts as until you write one
        in_set, episode_text = None, ""
        if not films and not eps and item.get("collection_id") is not None:
            mates = db.films_in_set(item["collection_id"])
            in_set = set_synopsis(item["collection_id"], mates)
            own = (item["synopsis"] or "").strip()
            others = {(f["synopsis"] or "").strip() for f in mates if f["uuid"] != item["uuid"]}
            # a film's own description (a TMDB collection: each film has its own) stays; a text every episode shares
            # (an OVA's series synopsis) gives way to a copy of the set's
            episode_text = own if own and own not in others and own != in_set else in_set
        return {
            "key": key, "isShow": bool(eps), "isSet": bool(films), "kind": "show" if eps or item["media_type"] == "show" else "movie",
            "canMatch": item["media_type"] != "clip", "title": shown[0] if not films else item["title"],
            # one file (not a series or a box set): View More offers its .nfo (read it, open it, or make one)
            "nfo": "" if eps or films else ("has" if nfo.find(item["file_path"]) else "none"),
            "filePath": "" if films else item["file_path"],          # Show in folder
            # a JAV film: its code (SONE-360), under the title
            "code": "" if eps or films or not ((item.get("tpdb_id") or "").startswith(r18.PREFIX)
                                                 or (db.get_directory(item["parent_directory_id"]) or {}).get("source") == "r18")
                    else (r18.code_of(item["file_path"]) or r18.cid_code((item.get("tpdb_id") or "")[len(r18.PREFIX):]) or ""),
            "subtitle": shown[1] if not films else "",
            "synopsis": (own if films else in_set if in_set is not None else item["synopsis"]) or "",
            # a film in a box set: its own episode name and synopsis (an OVA's "#2" is an episode of a series)
            "inSet": not films and not eps and item.get("collection_id") is not None,
            "episodeTitle": item.get("episode_title") or "",
            # only what you type is saved: an untouched one follows the set's synopsis
            "episodeSynopsis": item.get("episode_synopsis") or episode_text or "",
            # every other title, grouped English / Romanized / Native / Other languages (not the ones shown above)
            "altTitles": [] if films else alttitles.for_display(item.get("alt_titles"), shown),
            "banner": file_url(b) if (b := banner_for({**item, "key": key})) else "",
            "year": (item["release_date"] or "")[:4], "facts": facts, "cover": tex["front"], "back": tex["back"],
            "customFront": tex["customFront"], "customBack": tex["customBack"],
            "spine": tex["spine"], "customSpine": tex["customSpine"],
            "disc": file_url(disc) if disc else "",
            "customDisc": scraper.custom_disc_path(art).exists(),
            "rating": db.get_rating(item["uuid"]), "note": db.get_note(item["uuid"]),
            "tags": [{"name": t, "genre": t.startswith("genre:"), "auto": t.startswith("auto:"), "studio": t.startswith("studio:")}
                     for t in db.tags_for(item["uuid"])
                     if not t.startswith("rating:")],
            "playLabel": "Resume" if resume else "Play",
            "resume": resume and not films,
            "resumeAt": duration_clock(item["last_position"]) if resume else "",
            "score": item.get("score") if not films else None,
            # AniList scores in %, not stars (a score you took from TMDB or IMDb for an AniList title stays stars)
            "scoreSource": "" if films else (item.get("score_source") if item.get("score_source") is not None
                                             else "anilist" if item.get("anilist_id") else ""),
            "order": db.detail_order(),
            "slides": self._slides(key, art, films) if films else [],
            "cast": [] if films else self._cast_list(item),
            "gallery": [] if films else gallery_rows(item),
            "boxSet": ({"key": f"set:{item['collection_id']}", "name": item.get("collection_name") or ""}
                       if not films and not eps and item.get("collection_id") is not None else {}),
            "canSet": not films and item["media_type"] == "movie",
            "episodes": sorted([{"uuid": e["uuid"], "title": e["title"] + (f' \u2014 ({e["release_date"][:4]})' if films and e["release_date"] else "")
                          + (f' \u2014 {e["episode_title"]}' if films and e.get("episode_title") else ""),
                          "done": bool(e["is_completed"]),
                          **(episode_row(e) if eps else {}),
                          "progress": min(1.0, e["last_position"] / e["duration"]) if e["duration"] and not e["is_completed"] else 0}
                         for e in (eps or films)] + (missing_rows(key[5:], eps) if eps else []),
                        key=lambda r: (r.get("season", 0), r.get("number", 0)) if eps else 0),
        }

    # -- fix match: search TMDB by hand, then re-pull details and art for the chosen title
    def _source_of(self, key: str) -> str:
        item = self._target(key)
        d = db.get_directory(item["parent_directory_id"]) if item and item.get("parent_directory_id") else None
        return (d.get("source") or "tmdb") if d else "tmdb"

    def _is_anime(self, key: str) -> bool:
        return self._source_of(key) == "anilist"

    @Slot(str, str, str)
    def searchMatch(self, key: str, query: str, year: str):
        """Fix Scraped Data: ask every source that can answer (AniList, MyAnimeList, Kitsu, TVmaze always; TMDB, OMDb and ThePornDB with a key) at once.
        The folder's own source comes first; one source failing does not hide the others."""
        kind = "show" if key.startswith("show:") else "movie"
        source = self._source_of(key)
        anime = source == "anilist"
        q, y = query.strip(), year.strip()
        keys = scraper.api_keys()

        link = scraper.parse_link(q)

        def from_link():
            """A pasted TMDB / AniList / MyAnimeList / IMDb page: that exact title, as the only result."""
            from utils import anilist
            try:
                if link["source"] == "tpdb":
                    if not keys.get("tpdb"):
                        raise scraper.ScrapeError("ThePornDB links need a ThePornDB token (Settings \u203A Privacy & Services \u203A Integrations)")
                    h = self._fetch_hit(key, "tpdb", link["id"])
                    row = {"id": link["id"], "source": "tpdb"}
                elif link["source"] in ("mal", "tvmaze", "kitsu", "r18"):
                    h = self._fetch_hit(key, link["source"], link["id"])
                    row = {"id": str(link["id"]), "source": link["source"]}
                elif link["source"] == "anilist":
                    aid = int(link["id"])
                    h = anilist.details(aid)
                    row = {"id": str(aid), "source": "anilist"}
                elif link["source"] == "tmdb":
                    if not keys.get("tmdb"):
                        raise scraper.ScrapeError("TMDB links need a TMDB API key (Settings \u203A Privacy & Services \u203A Integrations)")
                    h = scraper.tmdb_details(link["kind"], int(link["id"]), keys["tmdb"])
                    row = {"id": f"{'tv' if link['kind'] == 'show' else 'movie'}:{link['id']}", "source": "tmdb"}
                else:
                    if not keys.get("omdb"):
                        raise scraper.ScrapeError("IMDb links need an OMDb API key (Settings \u203A Privacy & Services \u203A Integrations)")
                    h = scraper.omdb_details(link["id"], keys["omdb"])
                    row = {"id": link["id"], "source": "omdb"}
                row.update(title=h.get("title") or "", year=(h.get("release_date") or "")[:4],
                           overview=(h.get("synopsis") or "")[:400], thumb=scraper.safe_url(h.get("poster_url")) or "")
                self.matchResults.emit(key, [row])
            except Exception as e:
                self.matchFailed.emit(key, str(e))
            finally:
                self.matchWaiting.emit(key, [])

        def work():
            from concurrent.futures import ThreadPoolExecutor
            from utils import anilist
            from utils import sources
            jobs = {"anilist": lambda: anilist.search(q), "mal": lambda: sources.mal_search(q),
                    "kitsu": lambda: sources.kitsu_search(q)}
            if kind == "show":                           # TVmaze knows series only
                jobs["tvmaze"] = lambda: sources.tvmaze_search(q)
            if keys.get("tmdb"):
                jobs["tmdb"] = lambda: scraper.tmdb_search(kind, q, y, keys["tmdb"])
            if keys.get("omdb"):
                jobs["omdb"] = lambda: scraper.omdb_search(kind, q, y, keys["omdb"])
            if keys.get("tpdb"):         # every database at once; the folder's own source is listed first
                from utils import tpdb
                jobs["tpdb"] = lambda: tpdb.search(q, keys["tpdb"])
            from utils import r18
            if r18.code_of(q):           # r18.dev is looked up by code ("SONE-763"): asked only for a query with one
                jobs["r18"] = lambda: r18.search(q)
            order = (["anilist", "mal", "kitsu", "tmdb", "tvmaze", "omdb", "tpdb", "r18"] if anime
                     else ["tpdb", "r18", "tmdb", "tvmaze", "omdb", "anilist", "mal", "kitsu"] if source == "tpdb"
                     else ["r18", "tpdb", "tmdb", "tvmaze", "omdb", "anilist", "mal", "kitsu"] if source == "r18"
                     else ["tmdb", "tvmaze", "omdb", "anilist", "mal", "kitsu", "tpdb", "r18"])
            if key.startswith("set:") and keys.get("tmdb"):          # a box set: TMDB's collections first
                jobs["tmdbset"] = lambda: scraper.tmdb_collection_search(q, keys["tmdb"])
                order.insert(0, "tmdbset")
            from concurrent.futures import as_completed
            got, errors = {}, []
            waiting = [n for n in order if n in jobs]
            self.matchWaiting.emit(key, [MATCH_SOURCES_LABEL.get(n, n) for n in waiting])
            with ThreadPoolExecutor(len(jobs)) as pool:
                futures = {pool.submit(fn): name for name, fn in jobs.items()}
                # results show as each site answers (a slow one does not hold the rest back), in the folder's order
                for f in as_completed(futures):
                    waiting.remove(futures[f])
                    self.matchWaiting.emit(key, [MATCH_SOURCES_LABEL.get(n, n) for n in waiting])
                    try:
                        got[futures[f]] = f.result()
                    except Exception as e:   # ScrapeError, AniListError, offline
                        errors.append(str(e))
                        continue
                    shown = [r for name in order for r in got.get(name, [])]
                    if shown:
                        self.matchResults.emit(key, shown)
            self.matchWaiting.emit(key, [])
            if not got or not any(got.values()):
                if errors and not got:
                    self.matchFailed.emit(key, "; ".join(errors))
                else:
                    self.matchResults.emit(key, [])
        if q and not link and re.match(r"https?://", q, re.I):     # a page MediaVault cannot read: say so, not search its address
            self.matchFailed.emit(key, "MediaVault does not read links from that site. It reads TMDB, AniList, MyAnimeList, "
                                       "IMDb, TVmaze, Kitsu, ThePornDB (scenes, movies, JAV) and r18.dev pages")
            return
        if q:
            threading.Thread(target=from_link if link else work, daemon=True, name="match-search").start()

    def _fetch_hit(self, key: str, source: str, ident: str) -> dict:
        keys = scraper.api_keys()
        from utils import sources
        if source == "tvmaze":
            return sources.tvmaze_details(int(ident))
        if source == "mal":
            return sources.mal_details(int(ident))
        if source == "kitsu":
            return sources.kitsu_details(ident)
        if source == "fanart":                   # "movie:<TMDB id>" / "show:<TheTVDB id>"
            kind, _, num = ident.partition(":")
            return sources.fanart_details(kind, num, keys.get("fanart", "")) or {}
        if source == "anilist":
            from utils import anilist
            hit = anilist.details(int(ident))
            hit["gallery_urls"] = anilist.gallery_urls(hit)
            return hit
        if source == "omdb":
            return scraper.omdb_details(ident, keys["omdb"])
        if source == "tpdb":
            from utils import tpdb
            return tpdb.details(ident, keys["tpdb"])
        if source == "r18":
            from utils import r18
            return r18.details(ident)
        # "tv:123" / "movie:123" (a pasted link names its kind, whatever this title was)
        kind, _, num = ident.rpartition(":")
        if kind == "collection":
            return scraper.tmdb_collection_details(int(num), keys["tmdb"])
        show = key.startswith("show:")
        return scraper.tmdb_details({"tv": "show", "movie": "movie"}.get(kind, "show" if show else "movie"), int(num), keys["tmdb"])

    @Slot(str, "QVariantList")
    def matchDetails(self, key: str, picks: list):
        """Fix Scraped Data, step 2: the full details of every result you picked, all at once, so you can choose
        field by field. Emits matchDetailsReady(key, [{pid, source, title, year, fields: {...}}])."""
        picks = [p for p in picks or [] if p.get("source") in MATCH_SOURCES and p.get("id")][:6]

        def work():
            from concurrent.futures import ThreadPoolExecutor
            jobs = {f"{p['source']}|{p['id']}": p for p in picks}
            with ThreadPoolExecutor(max(1, len(jobs))) as pool:
                futures = {pid: pool.submit(self._fetch_hit, key, p["source"], str(p["id"])) for pid, p in jobs.items()}
            hits, out, errors = {}, [], []
            for pid, f in futures.items():
                try:
                    hits[pid] = f.result()
                except Exception as e:
                    errors.append(f"{jobs[pid].get('title') or pid}: {e}")
            # fanart.tv: textless posters, backgrounds and disc art for the picked films (TMDB id) and series (TheTVDB id)
            fan_key = scraper.api_keys().get("fanart", "")
            if fan_key:
                from utils import sources
                wanted = {f"fanart|movie:{h['tmdb_id']}" for h in hits.values() if h.get("tmdb_id") and h.get("kind") == "movie"}
                wanted |= {f"fanart|show:{h['tvdb_id']}" for h in hits.values() if h.get("tvdb_id")}
                for pid in sorted(wanted):
                    kind, _, num = pid.split("|")[1].partition(":")
                    art = sources.fanart_details(kind, num, fan_key)
                    if art:
                        hits[pid] = art
            self._match_hits[key] = hits
            for pid, h in hits.items():
                out.append({"pid": pid, "source": pid.split("|")[0], "title": h.get("title") or "",
                            "year": (h.get("release_date") or "")[:4], "fields": match_preview(h)})
            if out:
                self.matchDetailsReady.emit(key, out)
            else:
                self.matchFailed.emit(key, "; ".join(errors) or "Nothing came back")
        threading.Thread(target=work, daemon=True, name="match-details").start()

    def _apply_set_parts(self, key: str, choices: dict, hits: dict):
        """Fix Scraped Data on a box set's own page: its name, synopsis, poster, banner and disc. Its films are not
        touched."""
        cid = key[4:]
        films = db.films_in_set(cid)
        if not films or not hits:
            self.matchFailed.emit(key, "Search again: the results have expired")
            return
        item = scraper.collection_item(cid, films[0].get("collection_name") or "")

        def pick(field):
            pid = choices.get(field)
            return hits.get(pid) if isinstance(pid, str) else None
        try:
            if (h := pick("title")) and h.get("title"):
                db.rename_collection(cid, h["title"])
            if (h := pick("synopsis")):
                db.set_collection_synopsis(cid, h.get("synopsis") or "")
            for field, face, url_key, path, box in (("poster", "front", "poster_url", scraper.poster_path, scraper.POSTER_BOX),
                                                    ("disc", "disc", "disc_url", scraper.disc_path, (500, 500))):
                if (f := _upload_path(choices.get(field))):
                    save_box_art(Image.open(f), [item], face)
                elif (h := pick(field)) and h.get(url_key):
                    scraper.save_webp(scraper.fetch_image(h[url_key]), path(item), box=box)
            if (f := _upload_path(choices.get("banner"))):
                scraper.save_webp(ImageOps.exif_transpose(Image.open(f)), scraper.banner_path(item), box=scraper.BANNER_BOX)
            elif (h := pick("banner")):
                scraper.save_banner(item, h.get("banner_url"), force=True)
        except Exception as e:
            log.exception("fix box set")
            self.matchFailed.emit(key, f"Could not apply: {e}")
            return
        self.toast.emit("Box set updated")
        self.libraryChanged.emit()
        self.boxArtChanged.emit(key)
        self.matchApplied.emit(key, key)

    @Slot(str, str)
    def pickMatchFiles(self, key: str, field: str):
        """Fix Scraped Data > "Upload file": choose your own picture for a field (several for the Gallery).
        Emits matchFilesPicked(key, field, [{url, choice}]); choice is what applyMatchParts takes for it."""
        if field not in UPLOAD_FIELDS:
            return

        def run():
            from . import pick_image, pick_images
            start = self._media_folder(key)
            paths = pick_images(start) if field == "gallery" else [p for p in [pick_image(start, f"Choose a {field}")] if p]
            ok = [p for p in paths if _upload_path("file:" + p)]
            if ok:
                self.matchFilesPicked.emit(key, field, [{"url": file_url(p, bust=False), "choice": "file:" + p} for p in ok])
        QTimer.singleShot(0, run)

    @Slot(str, "QVariantMap", str)
    def applyMatchParts(self, key: str, choices: dict, primary: str):
        """Fix Scraped Data, step 3: choices = {field: pid or "" (keep yours), "gallery": [pid, ...]}; primary: the
        result the title is linked to from now on (its TMDB / AniList id, so Fetch missing asks the right title)."""
        threading.Thread(target=self._apply_parts, args=(key, dict(choices or {}), primary), daemon=True,
                         name="match-apply").start()

    def _apply_parts(self, key: str, choices: dict, primary: str):
        from utils import anilist, progress
        hits = self._match_hits.get(key) or {}
        if key.startswith("set:"):
            return self._apply_set_parts(key, choices, hits)
        show = key.startswith("show:")
        items = [i for i in (db.get_media(u) for u in db.uuids_for(key)) if i]
        if not items or not hits:
            self.matchFailed.emit(key, "Search again: the results have expired")
            return
        uids = [i["uuid"] for i in items]
        main = hits.get(primary) or next(iter(hits.values()))

        def pick(field):
            pid = choices.get(field)
            return hits.get(pid) if isinstance(pid, str) else None

        def upload(field):          # a file you chose with "Upload file" for this field
            return _upload_path(choices.get(field)) if field in UPLOAD_FIELDS else None
        steps = [f for f in MATCH_FIELDS if pick(f) or upload(f)] + (["gallery"] if choices.get("gallery") or "galleryKeep" in choices else [])
        with progress.task(f"Applying scraped data \u00B7 {main.get('title') or ''}", total=len(steps) + 1) as t:
            # which title this is linked to: its ids, so later lookups (Fetch missing) ask about the right one
            tmdb_id = next((h.get("tmdb_id") for h in [main, *hits.values()] if h.get("tmdb_id")), None)
            anilist_id = main.get("anilist_id")
            tpdb_id = main.get("tpdb_id")
            with db._tx() as c:
                c.executemany("UPDATE media_items SET tmdb_id=?, anilist_id=?, tpdb_id=? WHERE uuid=?",
                              [(tmdb_id, anilist_id, tpdb_id, u) for u in uids])
            db.clear_failed([db.file_hash(i["file_path"]) for i in items])
            t.step(detail="Linked")
            if (h := pick("title")):
                t.step(detail="Title")
                title = (choices.get("titleText") or "").strip() or h["title"]     # its English, when you chose that
                if show:
                    db.rename_series(key[5:], title)
                else:
                    for u in uids:
                        db.update_media(u, title=title)
                    if title != h["title"]:
                        db.set_scraped(uids, original_title=h["title"])     # the Japanese, kept
            if (h := pick("year")):
                t.step(detail="Year")
                with db._tx() as c:
                    c.executemany("UPDATE media_items SET release_date=? WHERE uuid=?", [(h.get("release_date"), u) for u in uids])
            if (h := pick("synopsis")):
                t.step(detail="Synopsis")
                db.set_synopsis_many(uids, (choices.get("synopsisText") or "").strip() or h.get("synopsis") or "")
            if (h := pick("genres")):
                t.step(detail="Genres")
                db.set_tag_group(uids, "genre:", h.get("genres") or [], asked=True)
                db.set_tag_group(uids, "studio:", h.get("studios") or [], asked=True)
            if (h := pick("score")):
                t.step(detail="Score")
                db.set_score(uids, h.get("score"))
                db.set_score_source(uids, "anilist" if h.get("anilist_id") else "kitsu" if h.get("kitsu_id") else "")
            if (h := pick("rating")):
                t.step(detail="Age rating")
                with db._tx() as c:
                    c.executemany("UPDATE media_items SET certification=? WHERE uuid=?", [(h.get("certification"), u) for u in uids])
            if (h := pick("titles")):
                t.step(detail="Other titles")
                with db._tx() as c:
                    c.executemany("UPDATE media_items SET original_title=?, romaji_title=?, alt_titles=? WHERE uuid=?",
                                  [(h.get("original_title"), h.get("romaji_title"), h.get("alt_titles"), u) for u in uids])
            if (h := pick("cast")):
                t.step(detail="Cast")
                db.set_cast(db.cast_owner(items[0]), h.get("cast") or [])
                scraper.save_person_photos(h.get("cast") or [])
            if (h := pick("boxset")) and not show:
                t.step(detail="Box set")
                own = items[0].get("collection_id") is not None and items[0]["collection_id"] < 0   # a set you made stays
                if not own:
                    with db._tx() as c:
                        c.executemany("UPDATE media_items SET collection_id=?, collection_name=? WHERE uuid=?",
                                      [(h.get("collection_id"), h.get("collection_name"), u) for u in uids])
                    if h.get("collection_id") and h.get("collection_poster_url"):
                        scraper.save_collection_poster(h["collection_id"], h["collection_poster_url"])
            if (f := upload("poster")):
                t.step(detail="Poster (your file)")
                save_box_art(Image.open(f), items, "front")              # yours: it shows over any scraped poster
            elif (h := pick("poster")):
                t.step(detail="Poster")
                try:
                    img = scraper.fetch_image(h["poster_url"])
                    for i in items:          # your own front cover (if any) still shows over it, as the window says
                        scraper.save_webp(img, scraper.poster_path(i))
                except Exception:
                    log.warning("fix match poster failed", exc_info=True)
            if (h := pick("boxart")) and h.get("sleeve_url"):
                t.step(detail="DVD case")
                try:
                    from utils import boxwrap
                    img = scraper.fetch_image(h["sleeve_url"])
                    for face, part in (boxwrap.split(img) if boxwrap.is_wrap(img) else {"front": img}).items():
                        save_box_art(part, items, face)                  # yours: it shows over the scraped poster
                except Exception:
                    log.warning("fix match DVD case failed", exc_info=True)
            if (f := upload("disc")):
                t.step(detail="Disc (your file)")
                save_box_art(Image.open(f), items, "disc")
            elif (h := pick("disc")):
                t.step(detail="Disc")
                try:
                    img = scraper.fetch_image(h["disc_url"])
                    for i in items:
                        scraper.save_webp(img, scraper.disc_path(i), box=(500, 500))
                except Exception:
                    log.warning("fix match disc failed", exc_info=True)
            if (f := upload("banner")):
                t.step(detail="Banner (your file)")
                scraper.save_webp(ImageOps.exif_transpose(Image.open(f)), scraper.banner_path(items[0]), box=scraper.BANNER_BOX)
            elif (h := pick("banner")):
                t.step(detail="Banner")
                scraper.save_banner(items[0], h.get("banner_url"), force=True)
            # the Gallery, image by image: the current ones you kept, and each image you chose from any result
            picked = choices.get("gallery") or []
            offered = {u for h in hits.values() for u in h.get("gallery_urls") or []}
            urls = list(dict.fromkeys(u for u in picked if u in offered))          # only images a result offered
            files = [f for f in (_upload_path(p) for p in picked) if f]
            keep = choices.get("galleryKeep")
            if urls or files or keep is not None:
                t.step(detail="Gallery")
                d = scraper.gallery_dir(items[0])
                if keep is not None and d.is_dir():                  # the current images you left out go
                    for p in scraper.gallery_images(items[0]):
                        if p.name not in set(keep):
                            p.unlink(missing_ok=True)
                if urls:
                    scraper.add_gallery(items[0], urls)
                stamp = int(time.time() * 1000)
                for n, f in enumerate(files):            # your files: kept as yours, through any later scrape
                    try:
                        scraper.save_webp(ImageOps.exif_transpose(Image.open(f)), d / f"c-{stamp}-{n:02d}.webp", box=scraper.GALLERY_BOX)
                    except Exception:
                        log.warning("gallery upload %s", f, exc_info=True)
        new_key = key
        if show and pick("title") is main and anilist.is_adult_ova(main):   # an adult OVA: its episodes become a box set
            import watcher
            if watcher._ova_to_set([db.get_media(u) for u in uids], main, key):
                new_key = f"set:{anilist.ova_set_id(main)}"
        self.toast.emit(f"Updated from {', '.join(sorted({p.split('|')[0].replace('omdb', 'IMDb').replace('tmdb', 'TMDB').replace('anilist', 'AniList') for p in hits}))}")
        try:     # the new age rating and titles can change computed tags
            from utils import tagrules
            d = db.get_directory(items[0]["parent_directory_id"])
            if d:
                tagrules.retag_all([d])
        except Exception:
            log.warning("retag after fix match", exc_info=True)
        self._sync_nfo(new_key)                  # Save .nfo files: what you chose goes into the .nfo
        self.libraryChanged.emit()
        self.boxArtChanged.emit(key)
        self.matchApplied.emit(key, new_key)

    @staticmethod
    def _cast_list(item) -> list[dict]:
        out = []
        for p in db.get_cast(db.cast_owner(item)):
            photo = scraper.person_photo_path(p["person_id"]) if p["person_id"] else None
            out.append({"id": p["person_id"] or 0, "name": p["name"], "role": p["role"],
                        "photo": file_url(photo) if photo and photo.exists() else ""})
        return out

    # -- what's new: before an update (preview) and once after one (MediaVault reopened on a newer version)
    @Slot()
    def previewUpdate(self):
        """The changes in the newest release since this version, from its GitHub release notes."""
        import version
        self._whats_new("preview", version.VERSION, "")

    @Slot()
    def currentNotes(self):
        """What's new for the version you have (no update waiting): its own release notes."""
        import version
        self._whats_new("current", "", version.VERSION, only=True)

    def whats_new_after_update(self):
        """Called at start: the first start on a newer version shows what changed since the last one.
        A first install shows nothing (the tour does that); the version is remembered either way."""
        import version
        from utils import components
        last = db.get_setting("last_version", "") or ""
        if last != version.VERSION:
            db.set_setting("last_version", version.VERSION)
        if not last:                       # updated from 1.4.8 or older (they did not keep the version): this one's notes
            self._whats_new("installed", "", version.VERSION, only=True)
        elif components.newer(version.VERSION, last):
            self._whats_new("installed", last, version.VERSION)

    def _whats_new(self, mode: str, since: str, upto: str, only: bool = False):
        from utils import components

        def work():
            try:
                out = components.whats_new(since or "0", upto)
                if only:
                    out["versions"] = [v for v in out["versions"] if v["version"] == upto.split("-")[0]][:1]
            except Exception as e:
                log.warning("release notes: %s", e)
                import version
                out = {"version": upto, "page": version.RELEASES_PAGE, "versions": [], "error": "Could not reach GitHub for the release notes."}
            self.whatsNew.emit({**out, "mode": mode, "since": since})
        threading.Thread(target=work, daemon=True, name="whats-new").start()

    # -- actor pages: a cast member's photo, details from their site, and the titles they are in here
    @Slot(float, str, result="QVariantMap")
    def actorPage(self, pid: float, name: str):
        """What is known now (no network): {id, name, photo, face, info (cached, or {}), titles, stats}.
        loadActor fills in the rest."""
        from utils import people
        pid = db.canonical(round(pid) or db.give_person_id(name))
        ids = db.same_person(pid, name)                 # one actor under several ids (r18.dev, TMDB, yours): all of them
        roles = db.roles_of(ids)
        everything = {c["key"]: c for c in db.list_library(None)}
        files, pref, titles = FolderIndex(), self.library.title_pref, []
        films = shows = watched = minutes = 0
        for owner, role in roles.items():
            c = everything.get(owner)
            if c is None and not owner.startswith("show:") and (it := db.get_media(owner)):
                c = {**it, "key": owner, "episodes": 0, "watched": 0, "films": 0}    # a film inside a box set
            if c is None or c.get("parent_directory_id") in self.library.private_closed:
                continue
            show = owner.startswith("show:")
            shows += show
            films += not show
            done = bool(c.get("is_completed")) or (show and c.get("episodes") and c.get("watched") == c.get("episodes"))
            watched += bool(done)
            minutes += (c.get("duration") or 0) // 60 if not show else 0
            poster = scraper.cover_path(art_item(c), files.has)
            titles.append({"key": owner, "title": display_titles(c, pref)[0], "year": (c.get("release_date") or "")[:4],
                           "role": role, "poster": files.card(poster) if files.has(poster) else "", "done": bool(done),
                           "kind": "Series" if show else "Film"})
        titles.sort(key=lambda t: t["year"] or "0000", reverse=True)
        info = people.cached(pid) or {}
        info = {**info, "facts": people.shown_facts(info.get("facts"))} if info else {}
        full = people.shown_photo(pid)
        face = scraper.person_photo_path(pid)
        stats = [["In your vault", f"{len(titles)} title{'s' if len(titles) != 1 else ''}"]]
        if films and shows:
            stats.append(["Films / series", f"{films} / {shows}"])
        if titles:
            stats.append(["Watched", f"{watched} of {len(titles)}"])
        if minutes:
            stats.append(["Running time", duration_label(minutes * 60)])
        return {"id": pid, "name": name, "photo": file_url(full) if full else "", "framed": people.own_paths(pid)["full"].exists(),
                "face": file_url(face) if face.exists() else "", "info": info, "titles": titles, "stats": stats,
                "source": people.source_of(pid), "ids": len(ids)}

    actorSearchReady = Signal(str, "QVariantMap")   # token, {results, errors}: Fix actor and Add actor
    actorDetailsReady = Signal(str, "QVariantList")  # token, what each picked match says: Fix actor's choose step

    @Slot(str, "QVariantList")
    def actorDetails(self, token: str, picks):
        """Fix actor, step 2: what every picked match says (name, photo, biography, details, other names, links),
        looked up but not kept, so you can choose each part from any of them."""
        from utils import people
        picks = [dict(p) for p in picks or []]

        def one(p):
            pid = round(p.get("pid") or 0)
            src = p.get("source") or people.source_of(pid)
            info = people.lookup(pid, p.get("name") or "") if src != "custom" else {}
            if not info and p.get("local"):
                info = people.cached(pid) or {}
            face = scraper.person_photo_path(pid)
            photo = info.get("photo_url") or p.get("photo") or (file_url(face) if face.exists() else "")
            return {"pid": pid, "name": p.get("name") or "", "source": src, "label": people.LABEL.get(src, src),
                    "local": bool(p.get("local")), "photo": photo, "bio": info.get("bio") or "",
                    "facts": info.get("facts") or [], "aliases": info.get("aliases") or [], "links": info.get("links") or []}

        def work():
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(min(6, max(1, len(picks)))) as pool:
                out = list(pool.map(one, picks))
            self.actorDetailsReady.emit(token, out)
        threading.Thread(target=work, daemon=True, name="actor-details").start()

    def _merge_actor(self, pid: int, name: str, to_pid: int, to_name: str) -> int:
        """Every id this actor has here becomes to_pid, named to_name (kept through later scrapes)."""
        from utils import people
        moved = db.merge_people(to_pid, to_name, db.same_person(pid, name) | {pid})
        own = scraper.custom_person_photo_path(pid)
        if own.exists() and not scraper.custom_person_photo_path(to_pid).exists() and pid != to_pid:
            own.replace(scraper.custom_person_photo_path(to_pid))          # a photo you chose stays theirs
        if pid != to_pid:
            new = people.own_paths(to_pid)
            for kind, old in people.own_paths(pid).items():               # and the one you framed
                if old.exists() and not new[kind].exists():
                    old.replace(new[kind])
            people.photo_path(to_pid).unlink(missing_ok=True)
        log.info("linked actor %s (%s) to %s (%s): %d cast entries", name, pid, to_name, to_pid, moved)
        return moved

    @staticmethod
    def _combined(choice: dict, name: str) -> dict:
        """Several picks in one row become one value: biographies and details joined without repeats, other names
        as one list (each name once, not their own name)."""
        from utils import people
        out = dict(choice)
        bio = choice.get("bio")
        out["bio"] = people.combine_text(bio, "\n\n") if isinstance(bio, list) else (bio or "")
        al = choice.get("aliases") or []
        out["aliases"] = people.combine_names(al if al and isinstance(al[0], list) else [al], name)
        facts = []
        for f in choice.get("facts") or []:
            label, value = f[0], f[1]
            value = people.combine_text(value) if isinstance(value, list) else value
            if value:
                facts.append([label, value])
        out["facts"] = facts
        return out

    @Slot(str, "QVariantList", str, result="QVariant")
    def combineActorValues(self, kind: str, values, name: str):
        """Fix actor's preview of a row with several picks: what they become together."""
        from utils import people
        values = list(values or [])
        if kind == "list":
            return people.combine_names([list(v or []) for v in values], name)
        return people.combine_text([str(v) for v in values], "\n\n" if kind == "long" else " / ")

    @Slot(float, str, "QVariantMap", result="QVariantMap")
    def editActor(self, pid: float, name: str, edits):
        """Your own changes to an actor's page (details, biography, other names): kept, a look-up does not
        overwrite them. Photo, links and where they are linked stay as they are."""
        from utils import people
        pid = db.canonical(round(pid) or db.give_person_id(name))
        cur = people.cached(pid) or {}
        edits = dict(edits or {})
        facts = people.stored_facts(edits.get("facts"))        # dates standardised, "?" left out
        aliases = people.combine_names([[a for a in (edits.get("aliases") or [])]], name)
        people.keep_chosen(pid, {**cur, "facts": facts, "bio": edits.get("bio", cur.get("bio", "")), "aliases": aliases,
                                 "photo_url": cur.get("photo_url") or "", "links": cur.get("links") or [],
                                 "source": cur.get("source") or people.source_of(pid)})
        self.toast.emit("Saved. Your changes are kept")
        return self.actorPage(pid, name)

    @Slot("QVariantList", result="QVariant")       # a list: QML's array arrives as one (QVariant gave a QJSValue)
    def actorLabels(self, facts):
        """Labels to suggest for a new detail: all MediaVault uses, less those already on the page being edited."""
        from utils import people
        return people.labels_for([list(f) for f in (facts or []) if f])

    @Slot(float, str, "QVariantMap", result="QVariantMap")
    def applyActor(self, pid: float, name: str, choice):
        """Fix actor, done: the actor is linked to the identity you chose (choice.pid), named choice.name, and their
        page is what you picked from each source (kept; a monthly look-up does not overwrite it)."""
        from utils import people
        choice = dict(choice or {})
        pid = db.canonical(round(pid) or db.give_person_id(name))
        to_pid = round(choice.get("pid") or pid)
        to_name = " ".join((choice.get("name") or name).split())[:120] or name
        choice = self._combined(choice, to_name)
        self._merge_actor(pid, name, to_pid, to_name)
        photo = choice.get("photo") or ""
        url = photo if photo.startswith("https://") else ""
        people.keep_chosen(to_pid, {**choice, "photo_url": url, "source": people.source_of(to_pid)})
        if photo.startswith("file:"):                                   # a picture already here (their face, yours)
            src = Path(QUrl(photo).toLocalFile())
            if src.is_file() and src != people.photo_path(to_pid):
                people.photo_path(to_pid).parent.mkdir(parents=True, exist_ok=True)
                try:
                    from PIL import Image
                    Image.open(src).convert("RGB").save(people.photo_path(to_pid), "JPEG", quality=88)
                except Exception:
                    log.warning("could not use %s as the photo", src, exc_info=True)
        if url:
            def work():
                people.save_photo(to_pid, url, to_name)
                if not scraper.custom_person_photo_path(to_pid).exists():   # the round face too, unless yours
                    (db.data_dir() / "cache" / "people" / f"{to_pid}.webp").unlink(missing_ok=True)
                    scraper.save_person_photos([{"id": to_pid, "name": to_name, "photo_url": url}])
                full = people.shown_photo(to_pid)
                got = people.cached(to_pid)
                self.actorReady.emit(to_pid, {**got, "facts": people.shown_facts(got.get("facts")), "photo": file_url(full) if full else ""})
                self.libraryChanged.emit()
            threading.Thread(target=work, daemon=True, name="actor-photo").start()
        self.toast.emit(f"{to_name}: your choices are kept")
        self.libraryChanged.emit()
        return self.actorPage(to_pid, to_name)

    @Slot(str, str, float)
    def actorSearch(self, token: str, name: str, pid: float = 0):
        """Look the name up on every site at once (TMDB, AniList, ThePornDB). With pid: the ids this actor already
        has in your library come first (an r18.dev actress can only be picked from there)."""
        from utils import people
        pid, local = round(pid), []
        if pid:
            cur = db.canonical(pid)
            for other in sorted(db.same_person(cur, name)):
                n = len(db.owners_of(other))
                if not n and other != cur:          # an id already linked away: nothing of theirs is under it now
                    continue
                face = scraper.person_photo_path(other)
                src = people.source_of(other)
                local.append({"pid": other, "name": name, "source": src, "label": people.LABEL.get(src, src),
                              "photo": file_url(face) if face.exists() else "", "local": True,
                              "detail": f"In your vault: {n} title{'s' if n != 1 else ''}"})

        def work():
            out = people.search_all(name)
            self.actorSearchReady.emit(token, {"results": local + out["results"], "errors": out["errors"]})
        threading.Thread(target=work, daemon=True, name="actor-search").start()

    @Slot(float, str, float, str, str, result="QVariantMap")
    def linkActor(self, pid: float, name: str, to_pid: float, to_name: str, photo_url: str):
        """Fix actor: this actor (every id they have here) is the person you picked from now on, also after
        later scrapes. Their details and photo come from that site. Returns the new page."""
        from utils import people
        pid, to_pid = db.canonical(round(pid) or db.give_person_id(name)), round(to_pid)
        to_name = " ".join((to_name or name).split())
        self._merge_actor(pid, name, int(to_pid), to_name)
        if photo_url.startswith("https://") and not scraper.person_photo_path(to_pid).exists():
            threading.Thread(target=lambda: (scraper.save_person_photos([{"id": to_pid, "name": to_name, "photo_url": photo_url}]),
                                             self.libraryChanged.emit()), daemon=True, name="actor-photo").start()
        self.toast.emit(f"{to_name} linked to {people.LABEL.get(people.source_of(int(to_pid)), 'their site')}")
        self.libraryChanged.emit()
        self.loadActor(int(to_pid), to_name, True)
        return self.actorPage(int(to_pid), to_name)

    @Slot(float, str, bool)
    def loadActor(self, pid: float, name: str, force: bool = False):
        """Look the actor up on their site when not done this month (or force): actorReady when it arrives."""
        from utils import people
        pid = db.canonical(round(pid) or db.give_person_id(name))
        if not force and not people.is_stale(people.cached(pid)):
            return

        def work():
            info = people.fetch(pid, name)
            full = people.shown_photo(pid)
            self.actorReady.emit(pid, {**info, "facts": people.shown_facts(info.get("facts")), "photo": file_url(full) if full else ""})
        threading.Thread(target=work, daemon=True, name="actor").start()

    # -- actors you add: to one title or many at once, with a photo you choose (shown wherever they appear)
    @Slot(str, result="QVariantList")
    def people(self, query: str):
        """Suggestions while typing an actor's name: [{id, name, titles, photo}]."""
        out = []
        for p in db.people(query, 12):
            photo = scraper.person_photo_path(p["id"])
            out.append({**p, "photo": file_url(photo) if photo.exists() else ""})
        return out

    @Slot(result=str)
    def pickActorPhoto(self) -> str:
        """A picture file for an actor, before adding them: its file:/// URL (shown as the preview), "" when cancelled."""
        path = pick_image("", "Choose a photo of the actor")
        return file_url(path, bust=False) if path else ""

    @Slot("QVariantList", str, str, str, float, str, result=int)
    def addActorAs(self, keys, name: str, role: str, photo: str, pid: float, photo_url: str) -> int:
        """Add actor with someone picked from a site (their id, so their page and photo come from there)."""
        name = " ".join((name or "").split())[:120]
        if not name or not round(pid):
            return self.addActor(keys, name, role, photo)
        pid = db.canonical(round(pid))
        if photo_url.startswith("https://") and not photo:
            threading.Thread(target=lambda: (scraper.save_person_photos([{"id": pid, "name": name, "photo_url": photo_url}]),
                                             self.libraryChanged.emit()), daemon=True, name="actor-photo").start()
        owners = []
        for k in keys or []:
            for u in db.uuids_for(str(k)):
                it = db.get_media(u)
                if it and (o := db.cast_owner(it)) not in owners:
                    owners.append(o)
        if photo.startswith("file:"):
            photo = QUrl(photo).toLocalFile()
        if photo and os.path.isfile(photo) and not self._save_actor_photo(pid, photo):
            return 0
        added = sum(db.add_cast_member(o, pid, name, (role or "").strip()[:120]) for o in owners)
        self._sync_nfo(*[str(k) for k in keys or []], cast=True)
        n = len(keys or [])
        self.toast.emit(f"Added {name} to {n} title{'s' if n != 1 else ''}" if added else f"{name} is already in the cast")
        self.libraryChanged.emit()
        return added

    @Slot("QVariantList", str, str, str, result=int)
    def addActor(self, keys, name: str, role: str, photo: str) -> int:
        """Add someone to every title in keys (a series or box set: each of its titles). A new name becomes an actor
        of your own; photo (a file path, or "") becomes their picture everywhere. Returns titles they were added to."""
        name = " ".join((name or "").split())[:120]
        if not name:
            return 0
        pid = db.give_person_id(name)
        if photo.startswith("file:"):
            photo = QUrl(photo).toLocalFile()
        if photo and os.path.isfile(photo):
            if not self._save_actor_photo(pid, photo):
                return 0
        owners = []
        for k in keys or []:
            for u in db.uuids_for(str(k)):
                it = db.get_media(u)
                if it and (o := db.cast_owner(it)) not in owners:
                    owners.append(o)
        added = sum(db.add_cast_member(o, pid, name, (role or "").strip()[:120]) for o in owners)
        self._sync_nfo(*[str(k) for k in keys or []], cast=True)
        n = len(keys or [])
        self.toast.emit(f"Added {name} to {n} title{'s' if n != 1 else ''}" if added else f"{name} is already in the cast")
        self.libraryChanged.emit()
        return added

    @Slot(str, str)
    def removeActor(self, key: str, name: str):
        for u in db.uuids_for(key):
            it = db.get_media(u)
            if it:
                db.remove_cast_member(db.cast_owner(it), name)
        self._sync_nfo(key, cast=True, drop_actor=name)
        self.libraryChanged.emit()

    @Slot(str, result="QVariantMap")
    def chooseActorPicture(self, name: str):
        """A picture file for an actor's photo: {url, path} ({} when cancelled). The photo editor frames it."""
        path = pick_image("", f"Choose a photo of {name}")
        return {"url": file_url(Path(path)), "path": path} if path else {}

    @Slot(float, str, result="QVariantMap")
    def actorPhotoSource(self, pid: float, name: str):
        """What Crop frames: the picture you chose last time (with its frames), else their photo, else their face."""
        from utils import people
        pid = db.canonical(round(pid) or db.give_person_id(name))
        own = people.own_paths(pid)
        crop = {}
        if own["crop"].exists():
            try:
                crop = json.loads(own["crop"].read_text(encoding="utf-8"))
            except ValueError:
                crop = {}
        for p in (own["src"], people.photo_path(pid), scraper.person_photo_path(pid)):
            if p.exists():
                keep = p == own["src"]
                return {"url": file_url(p), "path": str(p), "full": crop.get("full") if keep else [],
                        "face": crop.get("face") if keep else []}
        return {}

    @Slot(float, str, str, "QVariantList", "QVariantList", result="QVariantMap")
    def saveActorPhotos(self, pid: float, name: str, path: str, full_area, face_area):
        """The photo editor's Save: full_area becomes the page's photo, face_area the round face for Cast (each
        [x, y, w, h] as fractions of the picture). Both are yours: a look-up does not replace them."""
        from PIL import Image, ImageOps
        from utils import people
        pid = db.canonical(round(pid) or db.give_person_id(name))
        own = people.own_paths(pid)
        own["full"].parent.mkdir(parents=True, exist_ok=True)

        def box(img, a):
            a = [max(0.0, min(1.0, float(v))) for v in (list(a) + [0, 0, 1, 1])[:4]]
            x0, y0 = round(a[0] * img.width), round(a[1] * img.height)
            x1, y1 = round(min(1, a[0] + a[2]) * img.width), round(min(1, a[1] + a[3]) * img.height)
            if x1 - x0 < 8 or y1 - y0 < 8:
                raise ValueError("the frame is too small")
            return img.crop((x0, y0, x1, y1))
        try:
            with Image.open(path) as im:
                img = ImageOps.exif_transpose(im).convert("RGB")
            ImageOps.contain(box(img, full_area), people.PHOTO_BOX).save(own["full"], "JPEG", quality=90)
            scraper.save_round(box(img, face_area), scraper.custom_person_photo_path(pid), 256)
            if Path(path) != own["src"]:                       # kept, so Crop can frame it again
                ImageOps.contain(img, (2400, 2400)).save(own["src"], "JPEG", quality=92)
            own["crop"].write_text(json.dumps({"full": list(full_area), "face": list(face_area)}), encoding="utf-8")
        except Exception as e:
            log.warning("actor photo %s: %s", path, e)
            self.toast.emit(f"Could not use that picture: {e}")
            return {}
        self.libraryChanged.emit()
        return {"photo": file_url(own["full"]), "face": file_url(scraper.custom_person_photo_path(pid))}

    @Slot(float, str, result=str)
    def setActorPhotoFor(self, pid: float, name: str) -> str:
        """The actor page's Change photo: for this actor's own id."""
        path = pick_image("", f"Choose a photo of {name}")
        if not path:
            return ""
        pid = db.canonical(round(pid) or db.give_person_id(name))
        if not self._save_actor_photo(pid, path):
            return ""
        self.libraryChanged.emit()
        return file_url(scraper.person_photo_path(pid))

    @Slot(str, result=str)
    def setActorPhoto(self, name: str) -> str:
        """Choose a picture for an actor: it replaces their photo on every title. Returns its URL ("" if cancelled)."""
        path = pick_image("", f"Choose a photo of {name}")
        if not path:
            return ""
        pid = db.give_person_id(name)
        if not self._save_actor_photo(pid, path):
            return ""
        self.libraryChanged.emit()
        return file_url(scraper.person_photo_path(pid))

    def _save_actor_photo(self, pid: int, path: str) -> bool:
        from PIL import Image
        try:
            with Image.open(path) as img:
                img.load()
                scraper.save_round(img, scraper.custom_person_photo_path(pid), 256)
            return True
        except Exception as e:
            log.warning("actor photo %s: %s", path, e)
            self.toast.emit("That file is not a picture MediaVault can read")
            return False

    # -- box sets you edit: add a film to a set (or a new one), take it out, or ungroup a whole set
    @Slot(result="QVariantList")
    def boxSets(self):
        return [{"key": f"set:{b['id']}", "id": b["id"], "name": b["name"] or "Untitled", "films": b["films"]} for b in db.box_sets()]

    @Slot(str, int, str, result=str)
    def addToSet(self, key: str, cid: int, name: str) -> str:
        """cid 0 = a new set called `name`. Returns the set's key."""
        if key.startswith(("show:", "set:")):
            return ""
        if cid == 0:
            name = name.strip()
            if not name:
                return ""
            cid = db.new_set_id()
        else:
            name = next((b["name"] for b in db.box_sets() if b["id"] == cid), name)
        db.add_to_set([key], cid, name)
        self._sync_nfo(key)
        self.toast.emit(f"Added to {name}")
        self.libraryChanged.emit()
        return f"set:{cid}"

    @Slot(str)
    def removeFromSet(self, uuid: str):
        was = db.get_media(uuid) or {}
        db.remove_from_set([uuid])
        self._sync_nfo(uuid, clear=("set",))
        self.libraryChanged.emit()
        if was.get("collection_id") is not None:
            self._offer_undo(f"Removed from {was.get('collection_name') or 'the box set'}",
                             lambda: (db.add_to_set([uuid], was["collection_id"], was.get("collection_name") or ""), self._sync_nfo(uuid)))

    @Slot(str)
    def ungroupSet(self, key: str):
        if key.startswith("set:"):
            films = db.films_in_set(key[4:])
            db.remove_from_set(uids := [f["uuid"] for f in films])
            self._sync_nfo(*uids, clear=("set",))
            self.libraryChanged.emit()
            if films:
                name = films[0].get("collection_name") or ""
                self._offer_undo(f"Ungrouped {name or 'the box set'}",
                                 lambda: (db.add_to_set(uids, int(key[4:]), name), self._sync_nfo(*uids)))

    @staticmethod
    def _slide(key, item, label, uuid=""):
        tex = dvd_box.box_textures(item)
        disc = scraper.disc_art(item)
        return {"key": key, "uuid": uuid, "label": label, "title": display_titles({**item, "key": key})[0] if uuid else item["title"],
                "year": (item.get("release_date") or "")[:4], "cover": tex["front"], "back": tex["back"],
                "spine": tex["spine"], "disc": file_url(disc) if disc else "",
                "customFront": tex["customFront"], "customBack": tex["customBack"], "customSpine": tex["customSpine"],
                "customDisc": scraper.custom_disc_path(item).exists()}

    def _slides(self, key, art, films) -> list[dict]:
        """Box set carousel in View More: the set's own box first (it is what flew out of the card), then each film."""
        n = len(films)
        return [self._slide(key, {**art, "release_date": films[0]["release_date"]}, "Box set")] + [
            self._slide(f["uuid"], f, f"Film {i + 1} of {n}", f["uuid"]) for i, f in enumerate(films)]

    # -- Tag Manager (its own window): every tag, bulk tagging, and your rules
    @Slot(result="QVariantList")
    def tagSummary(self):
        out = []
        for t in db.tag_counts():
            name = t["name"]
            kind = "genre" if name.startswith("genre:") else "auto" if name.startswith("auto:") \
                else "studio" if name.startswith("studio:") else "user"
            out.append({"name": name, "label": name.split(":", 1)[1] if kind != "user" else name, "kind": kind, "count": t["n"]})
        return out

    @Slot(str, str, result="QVariantList")
    def taggingTitles(self, query: str, tag: str):
        """Titles for bulk tagging: one row per film, series or clip (box sets are split into their films)."""
        index = db.search_index()
        cards = db.list_library(None, sets=False)
        if query.strip():
            cards = library_view(cards, index, query=query)
        out = []
        for c in cards:
            uids = db.uuids_for(c["key"])
            tags = sorted({t for u in uids[:1] for t in db.tags_for(u) if not t.startswith("rating:")}, key=str.casefold)
            if tag and tag not in tags:
                continue
            title, subtitle = display_titles(c)
            poster = scraper.cover_path(c)
            out.append({"key": c["key"], "title": title, "subtitle": subtitle, "year": (c.get("release_date") or "")[:4],
                        "kind": c["media_type"], "poster": file_url(poster) if poster.exists() else "",
                        "tags": [t.split(":", 1)[1] if t.startswith(("auto:", "genre:", "studio:")) else t for t in tags]})
            if len(out) >= 2000:
                break
        return out

    @Slot("QVariantList", str, bool)
    def bulkTag(self, keys, tag: str, add: bool):
        tag = tag.strip()
        if not tag or tag.startswith(("auto:", "rating:")):
            return
        uids = [u for k in keys for u in db.uuids_for(str(k))]
        if add:
            db.add_tag_many(uids, tag)
        else:
            db.remove_tag_many(uids, tag)
        self._sync_nfo(*uids)
        self.toast.emit(f"{'Tagged' if add else 'Untagged'} {len(keys)} title{'s' if len(keys) != 1 else ''}: {tag}")
        self._refresh_insights()
        self.libraryChanged.emit()

    @Slot(str, str)
    def renameTag(self, old: str, new: str):
        if old.startswith(("auto:", "rating:", "studio:")) or new.strip().startswith(("auto:", "rating:", "studio:")):
            return
        uids = db.tagged(old)
        db.rename_tag(old, new)
        self._sync_nfo(*uids)
        self.libraryChanged.emit()

    @Slot(str)
    def deleteTag(self, name: str):
        if name.startswith(("auto:", "studio:")):     # computed, and studios from AniList, stay
            return        # computed: change the rule or the names instead
        uids = db.tagged(name)
        db.delete_tag(name)
        self._sync_nfo(*uids)
        self._refresh_insights()
        self.libraryChanged.emit()

    @Slot(result="QVariantMap")
    def tagRules(self):
        from utils import tagrules
        return {"rules": tagrules.load(),
                "fields": [{"value": f, "label": l, "kind": k} for f, l, k in tagrules.FIELDS],
                "tests": [{"value": t, "label": l, "kinds": k} for t, l, k in tagrules.TESTS],
                "folders": [{"id": d["id"], "name": d["tab_name"]} for d in db.list_directories()],
                "names": db.get_setting("auto_tags", "1") != "0"}

    @Slot("QVariantList", result="QVariantList")
    def saveTagRules(self, rules):
        from utils import tagrules
        return tagrules.save([dict(r) for r in rules])

    @Slot("QVariantMap", result=int)
    def previewTagRule(self, rule):
        from utils import tagrules
        return tagrules.preview(dict(rule))

    @Slot()
    def applyTagRules(self):
        """Work out every computed tag again (names, age ratings, rules), on a worker thread."""
        def work():
            from utils import tagrules
            try:
                n = tagrules.retag_all()
                self.toast.emit(f"Tags worked out again: {n} title{'s' if n != 1 else ''} have computed tags")
            except Exception as e:
                log.exception("apply rules")
                self.toast.emit(f"Could not apply the rules: {e}")
            self._refresh_insights()
            self.libraryChanged.emit()
        self.toast.emit("Applying tag rules\u2026")
        threading.Thread(target=work, daemon=True, name="tag-rules").start()

    @Slot(str, bool)
    def playFrom(self, key: str, from_start: bool):
        """Play a card, an episode or a film (uuid); from_start ignores where you stopped last time."""
        item = self._target(key)
        if item:
            self.app.play(item["file_path"], from_start)

    @Slot(result="QVariantList")
    def detailSections(self):
        names = dict(db.DETAIL_SECTIONS)
        return [{"id": k, "label": names[k]} for k in db.detail_order()]

    @Slot(str)
    def playEpisode(self, uuid: str):
        item = db.get_media(uuid)
        if item:
            self.app.play(item["file_path"])

    @Slot(str, str)
    def setTitle(self, key: str, text: str):
        text = text.strip()
        if not text:
            return
        # with Titles set to Romaji or Original, the title you see (and edit) is that one
        pref = db.get_setting("title_language", "english") or "english"
        item = None if key.startswith("set:") else self._target(key)
        column = {"romaji": "romaji_title", "original": "original_title"}.get(pref)
        if column and item and item.get(column):
            with db._tx() as c:
                c.executemany(f"UPDATE media_items SET {column}=? WHERE uuid=?", [(text, u) for u in db.uuids_for(key)])
        elif key.startswith("show:"):
            db.rename_series(key[5:], text)
        elif key.startswith("set:"):
            db.rename_collection(key[4:], text)
        else:
            db.update_media(key, title=text)
        self._sync_nfo(key)

    @Slot(str, str)
    def setSynopsis(self, key: str, text: str):
        if key.startswith("set:"):          # the box set's own page: not its films'
            db.set_collection_synopsis(key[4:], text)
            return
        db.set_synopsis_many(db.uuids_for(key), text)
        self._sync_nfo(key, clear=() if text.strip() else ("synopsis",))

    def _sync_nfo(self, *keys, **edit):
        """An edit in MediaVault goes into the .nfo beside the video straight away (the fields MediaVault keeps; the rest
        of the file stays). A title without one gets one only in a folder with Save .nfo files ticked. edit: see
        nfo._regenerate."""
        uids = list(dict.fromkeys(u for k in keys for u in db.uuids_for(k)))

        def work():
            opts = {d["id"]: "nfo" in db.scrape_opts(d) for d in db.list_directories()}
            for u in uids:
                item = db.get_media(u)
                if not item or item.get("media_type") == "show":
                    continue
                try:
                    with _NFO_LOCK:
                        if nfo.own(item["file_path"]) or (opts.get(item["parent_directory_id"]) and item.get("media_type") == "movie"):
                            nfo.update(item, self._nfo_details(u, item), **edit)
                except (OSError, SyntaxError) as e:     # SyntaxError: an .nfo that is not XML (left as it is)
                    log.warning(".nfo not updated for %s: %s", item.get("title"), e)
        if len(uids) > 1:
            threading.Thread(target=work, daemon=True, name="nfo-sync").start()
        else:
            work()

    @Slot(str)
    def translateSynopsis(self, key: str):
        """View More > Translate to English: a Japanese title and description put into English (DeepL with a key in
        Settings > Privacy & Services > Integrations, else Google Translate). The Japanese title stays, as the original title."""
        d = self._detail(key) or {}
        title, text = d.get("title") or "", d.get("synopsis") or ""
        if not (translate.is_japanese(title) or translate.is_japanese(text)):
            self.toast.emit("Nothing here is in Japanese")
            return

        def work():
            done = []
            try:
                if translate.is_japanese(title):
                    english = translate.to_english(title)
                    if not key.startswith(("show:", "set:")):
                        db.set_scraped(db.uuids_for(key), original_title=title)     # kept, unless it has one
                    self.setTitle(key, english)
                    done.append("title")
                if translate.is_japanese(text):
                    self.setSynopsis(key, translate.to_english(text))
                    done.append("description")
            except translate.TranslateError as e:
                self.toast.emit(f"Could not translate: {e}")
            if done:
                self.toast.emit(f"{' and '.join(done).capitalize()} translated to English")
                self.boxArtChanged.emit(key)                       # View More reads the title again
                self.libraryChanged.emit()
        threading.Thread(target=work, daemon=True, name="translate").start()

    @Slot(str, str)
    def previewTranslation(self, token: str, text: str):
        """Fix Scraped Data > Translate: the English of a Japanese title or description, to look at before choosing it
        (translationReady(token, english, error))."""
        def work():
            try:
                self.translationReady.emit(token, translate.to_english(text), "")
            except translate.TranslateError as e:
                self.translationReady.emit(token, "", str(e))
        threading.Thread(target=work, daemon=True, name="translate-preview").start()

    def _one_file(self, key: str) -> dict | None:
        return None if key.startswith(("show:", "set:")) else self._target(key)

    @Slot(str)
    def createNfo(self, key: str):
        """View More > Create .nfo: a template beside the video, filled with what MediaVault knows, opened in your
        text editor. Edit it, save it, then Import from .nfo."""
        item = self._one_file(key)
        if not item:
            return
        if not nfo.find(item["file_path"]):
            try:
                dest = nfo.write_for(item, info=self._nfo_details(key, item))
            except OSError as e:
                self.toast.emit(f"Could not write the .nfo: {e}")
                return
            self.toast.emit(f"Made {dest.name} beside the video: edit it, save, then Import from .nfo")
        self.openNfo(key)
        self.boxArtChanged.emit(key)

    def _nfo_details(self, key: str, item: dict) -> dict:
        d = self._detail(key) or {}
        return dict(nfo.details_of(item), title=d.get("title") or item["title"], synopsis=d.get("synopsis") or item.get("synopsis"))

    @Slot(str)
    def updateNfo(self, key: str):
        """View More > Write to .nfo: the .nfo rewritten with the details you see now (what you changed in MediaVault)."""
        item = self._one_file(key)
        if not item:
            return
        try:
            dest = nfo.update(item, self._nfo_details(key, item))
        except (OSError, SyntaxError) as e:
            self.toast.emit(f"Could not write the .nfo: {e}")
            return
        self.toast.emit(f"{dest.name} updated with these details")
        self.boxArtChanged.emit(key)

    @Slot(int)
    def createFolderNfos(self, dir_id: int):
        """A folder's Configure window > Create .nfo files: one beside every film that has none (yours are kept)."""
        def work():
            n = nfo.write_many(db.list_media(dir_id))
            self.toast.emit(f"Made {n} .nfo file{'s' if n != 1 else ''}" if n else "Every film here has a .nfo already")
        threading.Thread(target=work, daemon=True, name="nfo-files").start()

    @Slot(str)
    def rewriteNfo(self, key: str):
        """View More > Reset .nfo: one fresh .nfo with only the fields MediaVault reads, combining these details with
        every .nfo beside the video (the old ones are backed up first)."""
        item = self._one_file(key)
        if not item:
            return
        try:
            dest = nfo.rewrite(item, self._nfo_details(key, item))
        except (OSError, SyntaxError) as e:
            self.toast.emit(f"Could not write the .nfo: {e}")
            return
        self.toast.emit(f"{dest.name} reset: the old one is in MediaVault's backups")
        self.boxArtChanged.emit(key)

    @Slot(int)
    def rewriteFolderNfos(self, dir_id: int):
        """A folder's Configure window > Reset .nfo files: every film's .nfo made again and combined (see rewriteNfo)."""
        def work():
            n = nfo.rewrite_many(db.list_media(dir_id))
            self.toast.emit(f"Reset {n} .nfo file{'s' if n != 1 else ''}; the old ones are in MediaVault's backups")
        threading.Thread(target=work, daemon=True, name="nfo-rewrite").start()

    @Slot(str)
    def openNfo(self, key: str):
        item = self._one_file(key)
        path = item and nfo.find(item["file_path"])
        if path and sys.platform == "win32":
            os.startfile(str(path))                               # your text editor (Notepad, by default)

    @Slot(str)
    def readNfo(self, key: str):
        """View More > Import from .nfo: what the .nfo says becomes the title's details (title, original title, description,
        release date, age rating, genres, studios, cast, box set), over what was there."""
        item = self._one_file(key)
        n = item and nfo.read(item["file_path"])
        if not n:
            self.toast.emit("No readable .nfo beside this video")
            return

        def work():
            nfo.apply(db.uuids_for(key), n, move_set=True)     # asked for: its <set> wins over the box set it is in
            self.toast.emit("Details read from the .nfo" + (f" \u00B7 in {' '.join(n['set'].split())}" if n.get("set") else ""))
            self.boxArtChanged.emit(key)
            self.libraryChanged.emit()
        threading.Thread(target=work, daemon=True, name="read-nfo").start()

    @Slot(str, str)
    def setEpisodeTitle(self, key: str, text: str):
        if not key.startswith(("show:", "set:")):
            db.set_episode(key, title=text.strip())

    @Slot(str, str)
    def setEpisodeSynopsis(self, key: str, text: str):
        if not key.startswith(("show:", "set:")):
            db.set_episode(key, synopsis=text)

    @Slot(str, str)
    def addTag(self, key: str, name: str):
        name = " ".join(name.split())
        if not name:
            return
        db.add_tag_many(db.uuids_for(key), name)
        self._refresh_insights()
        self._sync_nfo(key)

    @Slot(str, str)
    def removeTag(self, key: str, name: str):
        uids = db.uuids_for(key)
        db.remove_tag_many(uids, name)
        self._refresh_insights()
        self._sync_nfo(key)
        shown = name.split(":", 1)[1] if name.startswith(("auto:", "genre:", "studio:")) else name
        self._offer_undo(f"Removed the tag {shown}",
                         lambda: (db.add_tag_many(uids, name), self._sync_nfo(key), self.boxArtChanged.emit(key)))

    @Slot(str, int)
    def setRating(self, key: str, stars: int):
        db.set_rating_many(db.uuids_for(key), stars)

    @Slot(str, str)
    def setNote(self, key: str, text: str):
        item = self._target(key)
        if item:
            db.set_note(item["uuid"], text)

    # -- subtitles (View More > Subtitles)
    subtitlesFound = Signal(str, "QVariantList", str)          # key, [see subtitles.find_for], what went wrong
    placesReady = Signal("QVariantMap")          # {kind: "restore" | "move", folders: [...], ...} or {error}: see _show_places
    placesProblem = Signal(str)
    placesDone = Signal()
    backupsChanged = Signal()
    _restartNow = Signal()                       # from a worker thread: a backup is ready to be swapped in
    subtitleProgress = Signal(str, str, float)                  # key, id, 0 to 1 (-1: size not known)
    subtitleDone = Signal(str, str, str)                        # key, id, what went wrong ("" = added)
    subtitlesChanged = Signal(str)

    @Slot(str, result="QVariantMap")
    def subtitles(self, key: str):
        """{known, rows: [{label, detail, path ("" = inside the video), lang}], episodes, have} (episodes: a series)."""
        from utils import subtitles
        if key.startswith("set:"):
            return {}
        if key.startswith("show:"):
            files = {}
            has = [subtitles.has_any(e, lambda f: files[f] if f in files else files.setdefault(f, subtitles._listing(f)))
                   for e in db.episodes_in(key[5:])]
            return {"known": None not in has, "rows": [], "episodes": len(has), "have": has.count(True)}
        item = self._target(key)
        if not item:
            return {}
        tracks = subtitles.tracks_in(item)
        if tracks is None and item.get("file_tags") and key not in self._subs_asked:       # read by 2.0.0, before subtitles were
            self._subs_asked.add(key)
            threading.Thread(target=self._read_subtitles, args=(key, item), daemon=True, name="read-subtitles").start()
        name = lambda lang: subtitles.LANGUAGES.get(lang, "Unknown language")           # noqa: E731
        rows = [{"label": name(f["lang"]) + (" (forced)" if f["forced"] else ""), "path": f["path"], "lang": f["lang"],
                 "detail": ("Downloaded" if f["where"] == scraper.ASSET_DIR else f"In {f['where']}" if f["where"] else "Beside the video") + " \u00B7 " + os.path.splitext(f["name"])[1][1:].upper()}
                for f in subtitles.files_for(item["file_path"])]
        rows += [{"label": name(t["lang"]) + (" (forced)" if t.get("forced") else ""), "path": "", "lang": t["lang"],
                  "detail": "In the video" + (f" \u00B7 {t['title']}" if t.get("title") else "")} for t in tracks or []]
        return {"known": tracks is not None, "rows": rows, "episodes": 0, "have": 0}

    def _read_subtitles(self, key: str, item: dict):
        try:
            found = media_probe.probe(item["file_path"])["file_tags"]
            if found:
                db.set_file_tags([(found, item["uuid"])])
                self.subtitlesChanged.emit(key)
        except Exception:
            log.warning("subtitle tracks of %s", item.get("title"), exc_info=True)

    @Slot(result="QVariantList")
    def subtitleLanguages(self):
        from utils import subtitles
        return [{"code": k, "name": v} for k, v in sorted(subtitles.LANGUAGES.items(), key=lambda x: x[1])]

    @Slot(str)
    def importSubtitles(self, key: str):
        """Subtitle files from this PC, copied beside the video. A series: each to its episode, by S01E02 in the name."""
        def run():
            from . import pick_files
            files = pick_files("Import subtitles", self._media_folder(key), "Subtitles (*.srt *.ass *.ssa *.vtt *.sub)", True)
            if files:
                self._import_subtitles(key, files)
        QTimer.singleShot(0, run)

    def _import_subtitles(self, key: str, files):
        from utils import subtitles
        episodes = {scraper.season_episode(e["title"]): e for e in db.episodes_in(key[5:])} if key.startswith("show:") else None
        item, added, wrong = (None if episodes is not None else self._target(key)), 0, []
        for f in files:
            to = item
            if episodes is not None:
                p = scraper.clean_name(f)
                to = episodes.get((p.season or 1, p.episode)) if p.episode is not None else None
            if not to:
                wrong.append(f"{os.path.basename(f)} matches no episode here")
                continue
            try:
                subtitles.add(to["file_path"], f)
                added += 1
            except (subtitles.SubtitleError, OSError) as e:
                wrong.append(str(e))
        text = f"Added {added} subtitle file{'s' if added != 1 else ''}" if added else ""
        self.toast.emit(" \u00B7 ".join(filter(None, [text, wrong[0] if wrong else "", f"{len(wrong) - 1} more not added" if len(wrong) > 1 else ""])))
        self.subtitlesChanged.emit(key)

    def _subtitle_edit(self, key: str, change, done: str):
        from utils import subtitles
        item = self._one_file(key)
        if not item:
            return
        try:
            change(item["file_path"])
            self.toast.emit(done)
        except (subtitles.SubtitleError, OSError) as e:
            self.toast.emit(str(e))
        self.subtitlesChanged.emit(key)

    @Slot(str, str)
    def removeSubtitle(self, key: str, path: str):
        from utils import subtitles
        self._subtitle_edit(key, lambda v: subtitles.remove(v, path), "Subtitle file moved to the Recycle Bin")

    @Slot(str, str, str)
    def setSubtitleLanguage(self, key: str, path: str, lang: str):
        from utils import subtitles
        self._subtitle_edit(key, lambda v: subtitles.set_language(v, path, lang), f"Marked as {subtitles.LANGUAGES.get(lang, lang)}")

    def _subtitle_lang(self) -> str:
        return (db.get_setting("subtitle_language", "en") or "en").strip().lower()

    @Slot(str)
    def findSubtitles(self, key: str):
        """What OpenSubtitles and Subtitle Nexus (each with a key) and Subtitle Cat have in your language (subtitlesFound)."""
        from utils import subtitles
        item, api = self._one_file(key), db.get_setting("opensubtitles_key", "") or ""
        if not item:
            return
        lang = self._subtitle_lang()

        def work():
            try:
                problems = []
                found = subtitles.find_for(api, item, item["file_path"], lang, problems)
                none = [] if found else [f"No {subtitles.LANGUAGES.get(subtitles.language(lang), lang)} subtitles found for this title"]
                self.subtitlesFound.emit(key, found, " \u00B7 ".join(none + problems))
            except Exception as e:
                self.subtitlesFound.emit(key, [], str(e) if isinstance(e, subtitles.SubtitleError) else "Could not get subtitles")
        threading.Thread(target=work, daemon=True, name="subtitles").start()

    @Slot(str, str)
    def downloadSubtitle(self, key: str, file_id: str):
        from utils import subtitles
        item, api, lang = self._one_file(key), db.get_setting("opensubtitles_key", "") or "", self._subtitle_lang()
        if not item:
            return

        def work():
            self.subtitleProgress.emit(key, file_id, -1.0)              # asked for: the size is not known yet
            try:
                subtitles.download_for(api, file_id, item["file_path"], lang, lambda f: self.subtitleProgress.emit(key, file_id, f))
            except Exception as e:
                if not isinstance(e, subtitles.SubtitleError):
                    log.warning("subtitle download", exc_info=True)
                self.subtitleDone.emit(key, file_id, str(e) if isinstance(e, subtitles.SubtitleError) else "Could not download this one")
                return
            self.subtitleDone.emit(key, file_id, "")
            self.subtitlesChanged.emit(key)
        threading.Thread(target=work, daemon=True, name="subtitles").start()

    # -- thumbnail picker: 4 frames, in RAM only
    @Slot(str)
    def chooseThumbnail(self, key: str):
        item = self._target(key)
        if not item:
            return

        def work():
            try:
                frames = media_probe.grab_frames(item["file_path"], item["duration"] or 0)
            except Exception:
                log.exception("frame grab failed")
                frames = []
            self._thumbnailsDone.emit(key, frames)
        threading.Thread(target=work, daemon=True, name="frame-grab").start()

    def _store_thumbnails(self, key, frames):
        self._thumbs = list(frames)
        self.frames.clear()
        for i, f in enumerate(self._thumbs):
            self.frames.set_pil(f"thumb{i}", f)
        self.thumbnailsReady.emit(len(self._thumbs))

    # Gallery > Generate screengrabs: n frames from random moments (each part of the video, never its first or last
    # 8 %), held in RAM; reroll the ones not picked (each stays in its part); the picked ones go into the Gallery.
    @Slot(str, int)
    def grabScreens(self, key: str, n: int):
        item = self._target(key)
        if not item:
            return
        n = max(1, min(24, int(n)))

        def work():
            try:
                dur = item.get("duration") or media_probe.duration_of(item["file_path"])
                frames = media_probe.frames_at(item["file_path"], media_probe.pick_times(dur, n)) if dur else []
            except Exception:
                log.exception("screengrabs failed")
                frames = []
            self._grabsDone.emit(key, ("all", n, frames))
        threading.Thread(target=work, daemon=True, name="screengrabs").start()

    @Slot(str, "QVariantList")
    def rerollScreens(self, key: str, slots):
        """New frames for these slots (the ones not picked), each from a new moment in its own part of the video."""
        item = self._target(key)
        slots = [int(i) for i in slots or [] if 0 <= int(i) < len(self._grabs)]
        if not item or not slots:
            return
        n = self._grab_n

        def work():
            try:
                dur = item.get("duration") or media_probe.duration_of(item["file_path"])
                frames = media_probe.frames_at(item["file_path"], [media_probe.slot_time(dur, n, i) for i in slots])
            except Exception:
                log.exception("screengrab reroll failed")
                frames = [None] * len(slots)
            self._grabsDone.emit(key, ("some", slots, frames))
        threading.Thread(target=work, daemon=True, name="screengrabs").start()

    def _store_grabs(self, key, result):
        what, which, frames = result
        if what == "all":
            for i in range(len(self._grabs)):
                self.frames.clear(f"grab{i}")
            self._grabs, self._grab_n = list(frames), which
            slots = range(len(frames))
        else:
            slots = which
            for i, f in zip(which, frames):
                if f is not None:                       # a frame that could not be read keeps the old one
                    self._grabs[i] = f
        self._grab_gen += 1
        for i in slots:
            if self._grabs[i] is not None:
                self.frames.set_pil(f"grab{i}", self._grabs[i])
        self.screengrabsReady.emit(key, self._grab_slots())

    def _grab_slots(self):
        out = []
        for i, f in enumerate(self._grabs):
            t = int((f.info.get("at") if f is not None else 0) or 0)
            out.append({"id": f"grab{i}?g={self._grab_gen}", "ok": f is not None,
                        "at": f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"})
        return out

    # ------------------------------------------------------------------ search (Spotlight and the Search page)
    searchCountChanged = Signal(int)

    def _search_closed(self) -> set:
        return set(self.library.private_closed)

    @Slot(result="QVariant")
    def searchFacets(self):
        """What the Search page can filter on, most used first: {tabs, genres, tags, studios, actors}: [{value, label,
        count}]; plus the sorts [{value, label}]."""
        from utils import search
        f = search.facets(self._search_closed())
        f["sorts"] = [{"value": k, "label": v} for k, v in search.SORTS.items()]
        return f

    @Slot(str, result="QVariant")
    def spotlight(self, query: str):
        """The Spotlight box as you type: titles (with their poster), actors, and filters whose name matches."""
        from utils import search
        got = search.spotlight(query, self._search_closed())
        files, out = FolderIndex(), []
        self.search_model.title_pref = db.get_setting("title_language", "english") or "english"
        for c in got["titles"]:
            row = self.search_model._card_row(c, True, files)
            art = self.search_model._find_art(c, True, files)
            out.append({"key": c["key"], "title": row["title"], "meta": row["meta"] or row["badge"], "poster": art["poster"],
                        "tab": next((d["tab_name"] for d in db.list_directories() if d["id"] == c["parent_directory_id"]), "")})
        people = [{"id": float(p["id"]), "name": p["name"], "titles": p["titles"],
                   "face": file_url(scraper.person_photo_path(p["id"])) if os.path.exists(scraper.person_photo_path(p["id"])) else ""}
                  for p in got["people"]]
        return {"titles": out, "people": people, "filters": got["filters"]}

    @Slot("QVariantMap")
    def runSearch(self, spec):
        """The Search page: these filters, this sort, into SearchResults."""
        from utils import search
        self._search_spec = dict(spec or {})
        m = self.search_model
        m.title_pref = db.get_setting("title_language", "english") or "english"
        m.private_closed = self.library.private_closed
        m.nowatch = self.library.nowatch
        found = search.run(self._search_spec, self._search_closed())
        m.show_cards(found, fresh=True)
        self.searchCountChanged.emit(len(found))

    @Slot(bool, bool)
    def searchLayout(self, spines: bool, landscape: bool):
        """The Search page's Shelf / Landscape view: those look up spine art or 16:9 pictures."""
        m = self.search_model
        if (m.spines, m.landscape) != (spines, landscape):
            m.spines, m.landscape = spines, landscape
            if self._search_spec:
                self.runSearch(self._search_spec)

    @Slot(str, "QVariantList")
    def saveScreens(self, key: str, slots):
        """The picked screengrabs into the title's Gallery as your own images."""
        item = self._target(key)
        picked = [self._grabs[int(i)] for i in slots or [] if 0 <= int(i) < len(self._grabs) and self._grabs[int(i)] is not None]
        self.discardScreens()
        if not item or not picked or key.startswith("set:"):
            return

        def work():
            d = scraper.gallery_dir(item)
            stamp, n = int(time.time() * 1000), 0
            for i, im in enumerate(sorted(picked, key=lambda f: f.info.get("at") or 0)):
                try:
                    scraper.save_webp(im, d / f"c-{stamp}-{i:02d}.webp", box=scraper.GALLERY_BOX)
                    n += 1
                except Exception:
                    log.warning("screengrab %d", i, exc_info=True)
            self.toast.emit(f"Added {n} screengrab{'s' if n != 1 else ''} to the Gallery")
            self.boxArtChanged.emit(key)
        threading.Thread(target=work, daemon=True, name="gallery-add").start()

    @Slot()
    def discardScreens(self):
        for i in range(len(self._grabs)):
            self.frames.clear(f"grab{i}")
        self._grabs, self._grab_n = [], 0

    @Slot(result="QVariant")
    def thumbnailTimes(self):
        """Where in the video each grabbed frame is from: "12:34" (or "1:02:03")."""
        out = []
        for f in self._thumbs:
            t = int(getattr(f, "info", {}).get("at") or 0)
            out.append(f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}")
        return out

    @Slot(str, int)
    def useThumbnail(self, key: str, index: int):
        item = self._target(key)
        try:
            if item and 0 <= index < len(self._thumbs) and self.library.landscape:
                # a Landscape tab: the whole frame becomes the card's thumbnail
                scraper.save_webp(self._thumbs[index], scraper.thumb_path(art_item({**item, "key": key})), box=scraper.THUMB_BOX)
                self.toast.emit("Thumbnail updated")
                self.libraryChanged.emit()
            elif item and 0 <= index < len(self._thumbs):
                img = self._thumbs[index]
                w, h = img.size
                tw = int(h * 2 / 3)
                left = (w - tw) // 2
                # kept as your own front cover, so re-downloading scraped covers never replaces it
                save_box_art(img.crop((left, 0, left + tw, h)), [item], "front")
                self.toast.emit("Box art updated")
        except Exception:
            log.exception("saving thumbnail failed")
            self.toast.emit("Could not save the thumbnail")
        finally:
            self.discardThumbnails()
        self.reload()

    @Slot()
    def discardThumbnails(self):
        self._thumbs = []  # the unused frames are dropped from memory here
        self.frames.clear()

    # -- custom DVD box art (for titles the scraper found nothing for, or art you prefer)
    def _media_folder(self, key: str) -> str:
        """Where a title's file is: the file picker for its art starts there."""
        item = self._target(key)
        return os.path.dirname(item["file_path"]) if item and item.get("file_path") else ""

    @Slot(str, str)
    def pickBoxArt(self, key: str, face: str):
        """face = front / back / spine / disc. A file dialog (starting in the title's own folder), then View More's
        crop editor (artPicked) to frame, zoom and turn it; saveCroppedArt writes it."""
        if face not in CUSTOM_ART and face != "wrap":
            return

        def run():
            path = pick_image(self._media_folder(key), "Choose a whole cover scan (back, spine and front)" if face == "wrap"
                              else f"Choose {face} art")
            if not path:
                return
            if face == "wrap" and self._apply_wrap(key, path, True):   # Front always opens the crop editor
                return
            # not a whole sleeve: the crop editor opens on it as the front
            self.artPicked.emit(key, "front" if face == "wrap" else face, file_url(path, bust=False), path)
        QTimer.singleShot(0, run)  # same reason as pickFolder: no modal dialog from inside a QML handler

    def _apply_wrap(self, key: str, path: str, asked: bool) -> bool:
        """A whole sleeve scan (back | spine | front): cut it into the three faces. Returns False when it is not
        one (then the crop editor opens on it, as the front)."""
        from utils import boxwrap
        try:
            img = Image.open(path)
            if not boxwrap.is_wrap(img):
                if asked:
                    self.toast.emit("That image is not a whole cover (it should be about 1.5 times wider than tall). Opening it as the front.")
                return False
            items = self._art_items(key)
            for face, part in boxwrap.split(img).items():
                save_box_art(part, items, face)
            self.toast.emit("Cover split into front, spine and back")
        except Exception as e:
            log.exception("cover wrap")
            self.toast.emit(f"Could not use that image: {e}")
        self.boxArtChanged.emit(key)
        return True

    @Slot(str, str, str, float, float, float, float, int)
    def saveCroppedArt(self, key: str, face: str, path: str, x: float, y: float, w: float, h: float, turns: int):
        """The crop editor's result: (x, y, w, h) as fractions of the image as it is shown (after EXIF rotation),
        then a quarter-turn count. Saved at the face's size for every file of the card (or the box set)."""
        if face not in CUSTOM_ART:
            return
        try:
            img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
            W, H = img.size
            box = (max(0, int(x * W)), max(0, int(y * H)), min(W, int((x + w) * W)), min(H, int((y + h) * H)))
            if box[2] - box[0] < 8 or box[3] - box[1] < 8:
                raise ValueError("the crop is too small")
            img = img.crop(box)
            if turns % 4:
                img = img.rotate(-90 * (turns % 4), expand=True)
            save_box_art(img, self._art_items(key), face)
            self.toast.emit(f"{face.capitalize()} art updated")
        except Exception as e:
            log.exception("box art")
            self.toast.emit(f"Could not use that image: {e}")
        self.boxArtChanged.emit(key)

    # -- Gallery: wide images for View More and the recommended carousel (scraped, or your own)
    @Slot(str)
    def addGalleryImages(self, key: str):
        def run():
            from . import pick_images
            paths = pick_images(self._media_folder(key))
            if paths:
                self._add_gallery_files(key, paths)
        QTimer.singleShot(0, run)

    dropped_image = None        # a picture dropped as pixels, with no file or address (see clickaway.DropSource)

    @Slot(str, "QVariantList")
    @Slot(str, "QVariantList", str, str)
    def dropGalleryImages(self, key: str, urls, page: str = "", text: str = ""):
        """Dropped on View More: picture files from this PC, subtitle files, or a picture from a web page. page: the bit of
        HTML a browser sends along, where the picture itself is: its url is the link's, when the picture is one. text: an
        address dragged as text. A program that sends neither: the pixels."""
        import html
        from utils import subtitles
        pixels, self.dropped_image = self.dropped_image, None
        urls = [u if isinstance(u, QUrl) else QUrl(u) for u in urls]
        local = [p for u in urls if u.isLocalFile() and os.path.isfile(p := u.toLocalFile())]
        files = [p for p in local if os.path.splitext(p)[1].lower() in GALLERY_DROP_EXTS]
        subs = [p for p in local if os.path.splitext(p)[1].lower() in subtitles.EXTS]
        if subs:
            self._import_subtitles(key, subs)
        shown = [] if local else [html.unescape(m) for m in re.findall(r"""<img\b[^>]*?\ssrc\s*=\s*["']([^"']+)""", page or "", re.I)
                                  if m.lower().startswith(("http:", "https:", "data:image/"))][:10]
        links = [] if shown or (local and page) else [u.toString() for u in urls if u.scheme() in ("http", "https")] or \
            [t for t in (text or "").split() if not local and t.lower().startswith(("https://", "http://"))]
        files += shown
        if not files and not links and not local and pixels is not None:
            files = [pixels]
        if files:
            self._add_gallery_files(key, files)
        for link in links[:10]:
            self.importGalleryImages(key, link, False)
        if not files and not links and not subs:
            self.toast.emit("Only pictures and subtitle files can be dropped here")

    @staticmethod
    def _picture(source):
        """A picture from a file, a web address, a data: address or a QImage, as a Pillow image."""
        if not isinstance(source, str):
            from PySide6.QtCore import QBuffer, QIODevice
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            source.save(buf, "PNG")
            return Image.open(io.BytesIO(bytes(buf.data())))
        if source.lower().startswith("data:"):
            return Image.open(io.BytesIO(base64.b64decode(source.partition(",")[2])))
        if source.lower().startswith(("http:", "https:")):
            return scraper.fetch_image("https:" + source.partition(":")[2])
        return Image.open(source)

    def _add_gallery_files(self, key: str, paths: list):
        """Pictures (see _picture) into a title's Gallery as your own (c-...), resized and kept as WebP like the rest."""
        item = self._target(key)
        if not item or key.startswith("set:"):          # a box set's page has no Gallery of its own
            return

        def work():
            from utils import progress
            d = scraper.gallery_dir(item)
            n, stamp = 0, int(time.time() * 1000)
            with progress.task("Adding Gallery images", total=len(paths)) as t:
                for i, p in enumerate(paths):
                    t.step(detail=os.path.basename(p)[:60] if isinstance(p, str) else "Picture")
                    try:
                        with self._picture(p) as im:
                            scraper.save_webp(im, d / f"c-{stamp}-{i:02d}.webp", box=scraper.GALLERY_BOX)
                        n += 1
                    except Exception:
                        log.warning("gallery image %.200s", p, exc_info=True)
            self.toast.emit(f"Added {n} image{'s' if n != 1 else ''} to the Gallery" if n else "That picture could not be read")
            self.boxArtChanged.emit(key)
        threading.Thread(target=work, daemon=True, name="gallery-add").start()

    @Slot(str, str, bool)
    def importGalleryImages(self, key: str, link: str, replace: bool):
        """Gallery > Import from a link (TMDB episode / season / title images, MyAnimeList, or one image). They are
        kept as your own, so a later scrape does not swap them out; replace: drop the scraped ones first. A TMDB
        episode link also fills in the film's episode name and synopsis (when you have not written them)."""
        item = self._target(key)
        if not item or key.startswith("set:"):       # a box set's page has no Gallery of its own
            return
        tmdb = scraper.api_keys().get("tmdb") or ""

        def work():
            try:
                got = scraper.gallery_link(link, tmdb)
            except Exception as e:      # ScrapeError, offline, a 404
                self.toast.emit(f"Could not import: {e}")
                return
            if not got["urls"]:
                self.toast.emit("That page has no images to import")
                return
            from utils import progress
            d = scraper.gallery_dir(item)
            n, stamp = 0, int(time.time() * 1000)
            with progress.task("Importing Gallery images", total=len(got["urls"])) as t:
                for i, url in enumerate(got["urls"]):
                    try:
                        scraper.save_webp(scraper.fetch_image(url), d / f"c-{stamp}-{i:02d}.webp", box=scraper.GALLERY_BOX)
                        n += 1
                    except Exception:
                        log.warning("gallery import %s", url, exc_info=True)
                    t.step(detail=f"{n} saved")
            if n and replace:
                for p in d.glob("s-*.webp"):
                    p.unlink(missing_ok=True)
            ep = got.get("episode")
            if ep and item.get("media_type") == "movie":
                db.set_episode(item["uuid"], title=ep["name"] or None, synopsis=ep["overview"] or None, only_empty=True)
            self.toast.emit(f"Imported {n} image{'s' if n != 1 else ''} into the Gallery" if n else "None of those images could be downloaded")
            self.boxArtChanged.emit(key)
        threading.Thread(target=work, daemon=True).start()

    @Slot(str, str, bool)
    def setBannerFromGallery(self, key: str, name: str, for_set: bool):
        """View More > Gallery > an image > "Set as banner": that image becomes the title's banner (for_set: the banner
        of the box set the film is in). It replaces the scraped one; a later scrape does not overwrite it."""
        item = self._target(key)
        if not item or not re.fullmatch(r"[cs]-[\w.-]+\.webp", name):
            return
        src = scraper.gallery_dir(item) / name
        if not src.is_file():
            return
        if for_set:
            if item.get("collection_id") is None:
                return
            owner, changed = scraper.collection_item(item["collection_id"], item.get("collection_name") or ""), f"set:{item['collection_id']}"
        else:
            owner, changed = item, key
        dest = scraper.banner_path(owner)
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
        except OSError as e:
            self.toast.emit(f"Could not set the banner: {e}")
            return
        self.toast.emit("Box set banner changed" if for_set else "Banner changed")
        self.boxArtChanged.emit(key)
        if changed != key:
            self.boxArtChanged.emit(changed)
        self.billboardChanged.emit()

    @Slot(str, str, str)
    def galleryAsBoxArt(self, key: str, name: str, face: str):
        """View More > Gallery > an image > "Use as box art": "wrap" (a whole cover: cut into back, spine and front),
        or one face (front, back, spine, disc): the crop editor opens on the image to frame it."""
        item = self._target(key)
        if not item or not re.fullmatch(r"[cs]-[\w.-]+\.webp", name) or face not in ("wrap", *CUSTOM_ART):
            return
        src = scraper.gallery_dir(item) / name
        if not src.is_file():
            return
        if face == "wrap" and self._apply_wrap(key, str(src), True):
            return
        self.artPicked.emit(key, "front" if face == "wrap" else face, file_url(src, bust=False), str(src))

    @Slot(str, str)
    def removeGalleryImage(self, key: str, name: str):
        item = self._target(key)
        if item and re.fullmatch(r"[cs]-[\w.-]+\.webp", name):
            src = scraper.gallery_dir(item) / name
            if not src.is_file():
                return
            # set aside, not deleted, until the next removal or the end of the session: Undo puts it back
            aside = db.data_dir() / "cache" / "undo.webp"
            aside.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(aside))
            self.boxArtChanged.emit(key)
            self._offer_undo("Removed the image", lambda: (shutil.move(str(aside), str(src)), self.boxArtChanged.emit(key)))

    @Slot(str, str)
    def resetBoxArt(self, key: str, face: str):
        if face not in CUSTOM_ART:
            return
        for item in self._art_items(key):
            CUSTOM_ART[face](item).unlink(missing_ok=True)
        self.boxArtChanged.emit(key)

    # -- settings, folders, backups, updates, file types
    @Slot(str, result=str)
    def setting(self, key: str) -> str:
        return db.get_setting(key, "") if key in SETTINGS else ""

    @Slot(str, str)
    def setSetting(self, key: str, value: str):
        if key not in SETTINGS:
            return
        if key.startswith("custom_") and value and not re.match(r"^#[0-9A-Fa-f]{6}$", value):   # "" = back to default
            return
        db.set_setting(key, value.strip() if key.endswith("_key") else value)
        if key == "developer_mode" and value != "1" and db.get_setting("update_channel") == "nightly":
            db.set_setting("update_channel", "stable")       # not waiting there for the next time it is turned on
        engine = self.app.engine
        if key == "night_mode":
            engine.night = value == "1"
        elif key == "upscale_level":   # "auto" or "1".."3"
            engine.level = int(hw_accelerator.resolve(value, engine.hw.level))
        elif key == "core":            # "auto", "mpv" or "vlc"
            engine.core_pref = value
        elif key == "auto_credits":
            engine.auto_credits = value != "0"
        elif key == "start_fullscreen":
            engine.start_full = value != "0"
        elif key == "player_window_size":
            engine.window_size = value
        elif key == "at_end":
            engine.at_end = value or "close"
        elif key == "hud_style":       # "glass" or "classic": the player controls change at once
            import ui
            ui.THEME["glass"] = value != "classic"
            if self.app.qml_context:
                self.app.qml_context.setContextProperty("Theme", ui.THEME)
        elif key == "gpu_high_performance":
            from utils import gpu_pref
            try:
                if gpu_pref.apply(value != "0") == "yours":
                    self.toast.emit("You chose a GPU for MediaVault in Windows' Graphics settings: change it there")
            except OSError:
                log.warning("GPU preference", exc_info=True)
        elif key in ("group_collections", "title_language"):
            self.boxSetsChanged.emit()
            self.reload()
        elif key.startswith("discord") and self.app.presence:
            self._discord_changed()
        elif key == "theme":
            self.app.set_theme(value)
        elif key.startswith("custom_"):   # picking a colour switches to the Custom theme
            self.app.set_theme("custom")

    @Slot(result="QVariantList")
    def directories(self):
        return [{"id": d["id"], "name": d["tab_name"], "path": d["folder_path"], "scrape": bool(d["should_scrape"]),
                 "parts": sorted(db.scrape_opts({**d, "should_scrape": 1})),
                 "anime": (d.get("source") or "tmdb") == "anilist",
                 "source": d.get("source") or "tmdb",
                 "inAll": d["id"] not in set(db.hidden("all_dirs")),
                 "inInsights": d["id"] not in set(db.hidden("insights_dirs")),
                 "continueRow": d["id"] not in set(db.hidden("continue_dirs")),
                 "recentRow": d["id"] not in set(db.hidden("recent_dirs")),
                 "landscape": d["id"] in set(db.hidden("landscape_dirs")),
                 "leftOut": len(db.excluded_subfolders(d["id"])),
                 "subtabs": d["id"] not in set(db.hidden("nosubtab_dirs")),
                 "folders": d["id"] in set(db.hidden("folders_dirs")),
                 "trackWatched": d["id"] not in set(db.hidden("nowatch_dirs")),
                 "partSets": d["id"] in set(db.hidden("partsets_dirs")),
                 "private": d["id"] in db.private_dirs()} for d in db.list_directories()]

    @Slot(result="QVariantList")
    def scrapeParts(self):
        return [{"id": k, "label": l} for k, l in db.SCRAPE_PARTS]

    @Slot(str, str, bool, str, bool)
    def addFolder(self, path: str, tab: str, scrape: bool, parts: str, anime: bool):
        """After the folder picker: the options sheet in QML sends the tab name, what to scrape, and whether it is anime."""
        try:
            self.app.add_directory(path, tab.strip() or None, scrape, [p for p in parts.split(",") if p],
                                   "anilist" if anime else "tmdb")
            self.toast.emit("Folder added. Scanning in the background.")
        except Exception as e:
            log.exception("add folder")
            self.toast.emit(f"Could not add folder: {e}")

    # -- keep folders / tags out of the All tab, or folders out of Insights
    @Slot(str, result="QVariantList")
    def hiddenFrom(self, kind: str):
        return db.hidden(kind) if kind in HIDDEN_KINDS else []

    @Slot(str, str)
    def toggleHidden(self, kind: str, value: str):
        if kind not in HIDDEN_KINDS:
            return
        if kind == "private_dirs":
            from utils import applock
            if not applock.enabled():
                self.toast.emit("Set a password or another sign-in first (Settings \u203A Privacy & Services \u203A Lock)")
                return
        v = int(value) if kind.endswith("dirs") else value
        now = set(db.hidden(kind))
        now.symmetric_difference_update({v})
        db.set_hidden(kind, now)
        if kind == "partsets_dirs":          # box sets from "Part 1 / Ep 1" names: make them, or undo them
            if v in now:
                n = db.group_parts(v)
                self.toast.emit(f"{n} box set{'s' if n != 1 else ''} made from part and episode numbers")
            else:
                db.ungroup_parts(v)
        if kind == "folders_dirs":
            self._subtab_of.pop(v, None)
        if kind == "insights_dirs":
            self._refresh_insights()
        else:
            self.reload()

    @Slot(result="QVariantList")
    def tagNames(self):
        """Every tag in the library, for suggestions while typing: yours first, then genres, studios and the automatic
        ones, each most used first. name: what is added; label: what is shown and matched; kind: shown beside it.
        A genre or studio is added as that genre or studio; an automatic tag ("Rated PG") as your own tag of that name."""
        order = {"": 0, "genre:": 1, "studio:": 2, "auto:": 3}
        kinds = {"": "", "genre:": "Genre", "studio:": "Studio", "auto:": "Automatic"}
        out, seen = [], set()
        tags = sorted(db.tag_counts(), key=lambda t: next((order[p] for p in ("genre:", "studio:", "auto:") if t["name"].startswith(p)), 0))
        for t in tags:                       # yours first, so a name you typed wins over the same automatic one
            name = t["name"]
            prefix = next((p for p in ("genre:", "studio:", "auto:") if name.startswith(p)), "")
            label = name[len(prefix):]
            add = label if prefix == "auto:" else name
            if not label or add.casefold() in seen:
                continue
            seen.add(add.casefold())
            out.append({"name": add, "label": label, "kind": kinds[prefix], "rank": order[prefix], "n": t["n"]})
        out.sort(key=lambda r: (r["rank"], -r["n"], r["label"].casefold()))
        return [{k: r[k] for k in ("name", "label", "kind")} for r in out]

    @Slot(result="QVariantList")
    def allTags(self):
        """Your tags and the genres, for choosing what the All tab leaves out."""
        genres = sorted({g for info in db.search_index().values() for g in info["genres"]})
        return [{"name": t, "label": t[5:] if t.startswith("auto:") else t} for t in db.user_tags()] + \
               [{"name": "genre:" + g, "label": g} for g in genres] + \
               [{"name": t["name"], "label": "Studio: " + t["name"][7:]} for t in db.tag_counts() if t["name"].startswith("studio:")]

    @Slot(int, int)
    def moveTab(self, dir_id: int, to: int):
        """A folder tab dragged to position `to` among the folder tabs (All always stays first)."""
        ids = [d["id"] for d in db.list_directories() if d["id"] != dir_id]
        ids.insert(max(0, min(len(ids), to)), dir_id)
        db.set_directory_order(ids)
        self.tabs.reload()

    @Slot(int, bool)
    def setAnime(self, dir_id: int, anime: bool):
        """An anime folder gets its details from AniList (no key needed) instead of TMDB."""
        db.set_source(dir_id, "anilist" if anime else "tmdb")

    @Slot(int, str)
    def setSource(self, dir_id: int, source: str):
        """Where a folder's details come from: "tmdb", "anilist", "tpdb" (ThePornDB, adult scenes and movies)
        or "r18" (r18.dev, JAV by the code in the file name)."""
        db.set_source(dir_id, source)

    @Slot(int)
    def retag(self, dir_id: int):
        """Tags from folders and file names, again, for every title already in the folder (-1 = every folder)."""
        def work():
            from watcher import retag
            n = sum(retag(d) for d in db.list_directories() if dir_id < 0 or d["id"] == dir_id)
            self.toast.emit(f"Tagged {n} title{'s' if n != 1 else ''} from their folders and file names")
            self.libraryChanged.emit()
        threading.Thread(target=work, daemon=True, name="retag").start()

    @Slot(int, str)
    def setScrapeParts(self, dir_id: int, parts: str):
        db.set_scrape_opts(dir_id, [p for p in parts.split(",") if p])

    # -- Settings > Library > Storage: artwork nothing uses any more, or all of it (utils/cleanup.py)
    @Slot()
    def assetUsage(self):
        def work():
            from utils import cleanup
            try:
                self.assetsScanned.emit(cleanup.usage())
            except Exception:
                log.exception("artwork usage")
        threading.Thread(target=work, daemon=True, name="asset-usage").start()

    @Slot(str, bool)
    def cleanAssets(self, mode: str, keep_own: bool):
        """mode "unused": art for titles that are gone. "all": every piece of artwork (keep_own: not the art you added)."""
        if mode not in ("unused", "all"):
            return

        def work():
            from utils import cleanup, progress
            label = "Cleaning up unused artwork" if mode == "unused" else "Clearing artwork"
            with progress.task(label) as t:
                n, freed = cleanup.run(mode, keep_own, step=lambda i, total: t.update(done=i, total=total))
            mb = freed / 1048576
            self.toast.emit(f"Moved {n} file{'s' if n != 1 else ''} ({mb:.1f} MB) to the Recycle Bin" if n else "Nothing to clean up")
            self.libraryChanged.emit()
            try:
                self.assetsScanned.emit(cleanup.usage())
            except Exception:
                log.exception("artwork usage")
        threading.Thread(target=work, daemon=True, name="asset-clean").start()

    @Slot()
    def redownloadImages(self):
        """Settings > Library > Image resolution: download every folder's scraped covers and Gallery again at the
        chosen resolution. Your own box art, Gallery images and banners are kept."""
        self._redownload(db.list_directories())

    @Slot(int)
    def redownloadFolderImages(self, dir_id: int):
        """A folder's Configure window: its scraped covers and Gallery again (yours are kept)."""
        d = db.get_directory(dir_id)
        if d:
            self._redownload([d])

    def _redownload(self, dirs: list[dict]):
        def work():
            from watcher import fetch_missing
            n = 0
            for d in dirs:
                if not d["should_scrape"]:
                    continue
                try:
                    n += fetch_missing(d, redo_images=True)
                except Exception:
                    log.exception("re-download images %s", d["tab_name"])
            self.toast.emit(f"Downloaded images again for {n} title{'s' if n != 1 else ''}")
            self.libraryChanged.emit()
        self.toast.emit("Downloading covers and Gallery images again\u2026")
        threading.Thread(target=work, daemon=True, name="redownload-images").start()

    @Slot(int)
    def fetchMissing(self, dir_id: int):
        """Scrape what this folder's titles are missing (cast, photos, covers, discs, box sets, genres, synopses)
        without touching titles or anything you edited."""
        directory = db.get_directory(dir_id)
        if not directory:
            return

        def work():
            from watcher import fetch_missing
            try:
                n = fetch_missing(directory)
                self.toast.emit(f"Updated {n} title{'s' if n != 1 else ''} in {directory['tab_name']}" if n else
                                f"Nothing missing in {directory['tab_name']}")
            except Exception as e:
                log.exception("fetch missing")
                self.toast.emit(f"Could not update: {e}")
            self.libraryChanged.emit()
        self.toast.emit(f"Looking for missing details in {directory['tab_name']}\u2026")
        threading.Thread(target=work, daemon=True, name="fetch-missing").start()

    @Slot()
    def pickFolder(self):
        # Opened from the event loop, not from inside the QML click handler: a modal dialog started
        # there can fail to appear. Errors become a toast, never silence.
        def run():
            try:
                path = pick_folder()
                if path:
                    self.folderPicked.emit(path, Path(path).name or path)   # the options sheet opens in QML
            except Exception as e:
                log.exception("add folder")
                self.toast.emit(f"Could not add folder: {e}")
        QTimer.singleShot(0, run)

    @Slot(int)
    def removeFolder(self, dir_id: int):
        self.app.remove_directory(dir_id)

    @Slot(int, str, result=str)
    def renameTab(self, dir_id: int, name: str) -> str:
        """Blank = the folder's own name again. Returns the name now shown."""
        stored = db.rename_directory(dir_id, name)
        self.tabs.reload()
        return stored

    @Slot(int, bool)
    def setScrape(self, dir_id: int, on: bool):
        db.set_scrape(dir_id, on)

    @Slot(result="QVariantList")
    def backups(self):
        return backup_manager.describe()

    @Slot(str, str, result=bool)
    def renameBackup(self, name: str, label: str) -> bool:
        try:
            backup_manager.rename(name, label)
            return True
        except (OSError, ValueError) as e:
            self.toast.emit(f"Could not rename: {e}")
            return False

    @Slot(str, result=bool)
    def deleteBackup(self, name: str) -> bool:
        try:
            backup_manager.delete(name)
            self.toast.emit("Backup deleted")
            return True
        except (OSError, ValueError) as e:
            self.toast.emit(f"Could not delete: {e}")
            return False

    @Slot(result=str)
    def lastBackup(self) -> str:
        rows = backup_manager.describe()
        return rows[0]["when"] if rows else ""

    def _away(self, what: str, work, kind: str = "") -> None:
        """Backup work on its own thread: one at a time, and what goes wrong is said. kind: "restore" or "move" when
        the Where your folders are window is what it is for (it opens at once, and says so there)."""
        if self._backing.locked():
            self.toast.emit("A backup is still being worked on")
            return

        def run():
            with self._backing:
                if kind:
                    self.placesReady.emit({"kind": kind, "busy": True})
                try:
                    work()
                except Exception as e:
                    log.exception(what)
                    said = f"Could not {what}: {e}"
                    self.placesReady.emit({"error": said}) if kind else self.toast.emit(said)
        threading.Thread(target=run, daemon=True, name="backup-work").start()

    @Slot()
    def backupNow(self):
        def work():
            backup_manager.run_backup()
            self.backupsChanged.emit()
            self.toast.emit("Backed up")
        self._away("back up", work)

    @Slot()
    def exportPortable(self):
        """Everything in one .mvault file you can carry to another PC: library, settings and every picture."""
        def run():
            from datetime import date
            from . import save_file
            dest = save_file("Save everything to a file", str(Path.home() / f"MediaVault backup {date.today()}.mvault"),
                             "MediaVault backup (*.mvault)")
            if not dest:
                return

            def work():
                from utils import progress
                with progress.task("Saving your library to a file") as t:
                    n = backup_manager.export_portable(dest, step=lambda name: t.step(detail=name))
                self.toast.emit(f"Saved with {n['files']} pictures, {n['bytes'] / 2 ** 20:.0f} MB")
            self._away("save the backup", work)
        QTimer.singleShot(0, run)

    @Slot()
    def openBackupFile(self):
        def run():
            from . import pick_files
            src = next(iter(pick_files("Open a MediaVault backup", str(Path.home()), "MediaVault backup (*.mvault *.zip)")), "")
            if src:
                self._open_backup(src)
        QTimer.singleShot(0, run)

    def _open_backup(self, src) -> None:
        def work():
            self._places = {"kind": "restore", "src": str(src), **backup_manager.inspect(src)}
            self._show_places()
        self._away("open that backup", work, "restore")

    @Slot()
    def movePlaces(self):
        """Videos moved, or a drive letter changed: the library's folders and where they are now."""
        def work():
            from utils import moving
            self._places = {"kind": "move", "folders": moving.locate(moving.folders(db.conn()))}
            self._show_places()
        self._away("look for your folders", work, "move")

    def _show_places(self) -> None:
        """What the window shows. The file lists stay here: QML only needs the counts."""
        p = self._places
        self.placesReady.emit({**{k: v for k, v in p.items() if k not in ("folders", "src")}, "folders": [
            {"id": f["id"], "tab": f["tab"], "path": f["path"], "place": f["place"], "found": f["found"], "total": len(f["files"]),
             "moved": bool(f["place"]) and f["place"] != f["path"]} for f in p["folders"]]})

    @Slot(int)
    def choosePlace(self, folder_id: int):
        def run():
            folder = next((f for f in self._places.get("folders", []) if f["id"] == folder_id), None)
            picked = pick_folder(f"Where is \u201C{folder['tab']}\u201D now?", folder["place"]) if folder else ""
            if not picked:
                return

            def work():
                from utils import moving
                if not moving.choose(self._places["folders"], folder_id, picked):
                    self.placesProblem.emit(f"None of the videos in {folder['tab']} are in {picked}")
                    return
                self._show_places()
            self._away("look there", work, self._places["kind"])
        QTimer.singleShot(0, run)

    @Slot()
    def applyPlaces(self):
        """The window's button: point the library at the new places, or restore the backup and start again."""
        p = self._places
        places = {f["id"]: f["place"] for f in p.get("folders", []) if f["place"]}

        def work():
            if p["kind"] == "move":
                n = self.app.move_folders(places)
                self.backupsChanged.emit()
                self.placesDone.emit()
                self.toast.emit(f"{n} title{'s' if n != 1 else ''} moved" if n else "Nothing had moved")
                return
            if db.db_exists():
                backup_manager.run_backup("Before restoring")
            backup_manager.import_portable(p["src"], places)
            self._restartNow.emit()
        self._away("move your folders" if p.get("kind") == "move" else "restore", work, p.get("kind", ""))

    @Slot(str)
    def restoreBackup(self, name: str):
        path = backup_manager.backup_dir() / name
        if path.parent != backup_manager.backup_dir():
            return
        if path.suffix == ".mvault":
            self._open_backup(path)
            return

        def work():                               # from before 2.2.0: titles, tags and notes, merged into the library
            backup_manager.run_backup("Before restoring")
            n = backup_manager.restore_backup(path)
            self.backupsChanged.emit()
            self.libraryChanged.emit()
            self.toast.emit(f"Restored {n['items']} titles, {n['tags']} tags, {n['notes']} notes")
        self._away("restore", work)

    @Slot(bool)
    def setFileTypes(self, on: bool):
        self.app.set_file_types(on)

    @Slot(result=bool)
    def fileTypesOn(self):
        """Whether MediaVault is offered in "Open with" right now (read from Windows, not a saved guess)."""
        import setup
        return setup.file_types_command() is not None

    @Slot()
    def installRuntime(self):
        def work():
            import setup
            try:
                left = setup.repair(log.warning)
            except Exception as e:
                log.exception("repair")
                left = [str(e)]
            self.toast.emit("Everything is installed. Restart MediaVault." if not left
                            else "Still missing: " + ", ".join(left) + ". See setup.log.")
        threading.Thread(target=work, daemon=True, name="runtime").start()

    @Slot()
    def installShader(self):
        def work():
            try:
                import setup
                from utils import writable_bin
                setup.download_shader(writable_bin())
                self.toast.emit("Upscaling shader installed. It applies from the next video.")
            except Exception as e:
                log.exception("shader download")
                self.toast.emit(f"Could not download the shader: {e}")
        threading.Thread(target=work, daemon=True, name="shader").start()

    @Slot()
    def checkUpdates(self):
        self.app.check_updates(manual=True)

    # -- Settings > About > Updates: the tools MediaVault uses, their versions, and updates (MediaVault's own from GitHub)
    @Slot(result="QVariantList")
    def components(self):
        from utils import components
        return components.inventory()

    @Slot(result="QVariantMap")
    def appInfo(self):
        import version
        from utils import components
        return {"version": version.VERSION, "repo": version.REPO, "page": version.RELEASES_PAGE, "installed": components.frozen()}

    @Slot(result="QVariantMap")
    def updateChannels(self):
        """{current, channels: [{id, name, about}]}: nightly is only offered in developer mode."""
        from utils import components
        dev = db.get_setting("developer_mode") == "1"
        return {"current": components.channel(), "channels": [c for c in components.CHANNELS if dev or c["id"] != "nightly"]}

    @Slot()
    def checkComponents(self):
        def work():
            from utils import components
            try:
                rows = components.check(components.inventory(), log.warning)
            except Exception as e:
                log.exception("components check")
                self.toast.emit(f"Could not check for updates: {e}")
                rows = components.inventory()
            self.componentsChecked.emit(rows)
        threading.Thread(target=work, daemon=True, name="components-check").start()

    @Slot(str)
    def updateComponent(self, component: str):
        def work():
            from utils import components
            try:
                self.toast.emit(components.update(component, log.warning))
            except Exception as e:
                log.exception("component update")
                self.toast.emit(f"Could not update: {e}")
            self.componentsChecked.emit(components.check(components.inventory(), log.warning))
        self.toast.emit("Downloading\u2026")
        threading.Thread(target=work, daemon=True, name="component-update").start()

    @Slot(str, str)
    def installAppUpdate(self, url: str, name: str):
        """Download a MediaVault setup from GitHub and install it without the wizard: MediaVault closes, setup
        replaces it in the same folder and starts it again. Also used to roll back (an older release's setup)."""
        from utils import components
        if not components.frozen():
            self.openLink(url or self.appInfo()["page"])
            return

        def work():
            try:
                path = components.download_setup(url, name, lambda d, t: self.appUpdateProgress.emit(d / t if t else 0.0))
                self.appUpdateProgress.emit(1.0)
                components.run_setup(path)
                self._quitForUpdate.emit()
            except Exception as e:
                log.exception("app update")
                self.appUpdateProgress.emit(-1.0)
                self.toast.emit(f"Could not install the update: {e}")
        threading.Thread(target=work, daemon=True, name="app-update").start()

    @Slot()
    def updateAll(self):
        """Update everything that has an update: the video engines, shader and packages first, MediaVault last
        (installing it closes and reopens the app)."""
        def work():
            from utils import components
            rows = components.check(components.inventory(), log.warning)
            todo = [r for r in rows if r["status"] == "update" and r["kind"] not in ("bundled", "system", "app")]
            done, failed = [], []
            for i, r in enumerate(todo, 1):
                self.toast.emit(f"Updating {r['name']} ({i} of {len(todo)})\u2026")
                try:
                    components.update(r["id"], log.warning)
                    done.append(r["name"])
                except Exception as e:
                    log.exception("update %s", r["id"])
                    failed.append(f"{r['name']} ({e})")
            app = rows[0]
            self.componentsChecked.emit(components.check(components.inventory(), log.warning))
            if failed:
                self.toast.emit("Could not update " + ", ".join(failed))
            elif done:
                self.toast.emit("Updated " + ", ".join(done) + ". Restart MediaVault to use them.")
            if app.get("status") == "update" and app.get("setup") and components.frozen():
                self.installAppUpdate(app["setup"], app["setup"].split("/")[-1])
            elif not todo:
                self.toast.emit("Everything is up to date")
        self.toast.emit("Checking for updates\u2026")
        threading.Thread(target=work, daemon=True, name="update-all").start()

    @Slot(str)
    def rollbackComponent(self, component: str):
        def work():
            from utils import components
            try:
                self.toast.emit(components.rollback_component(component, log.warning))
            except Exception as e:
                log.exception("rollback")
                self.toast.emit(f"Could not roll back: {e}")
            self.componentsChecked.emit(components.check(components.inventory(), log.warning))
        threading.Thread(target=work, daemon=True, name="rollback").start()

    @Slot()
    def windowClosing(self):
        """The library window is closing: save its size and place, then end MediaVault."""
        self.app._main_closing()

    @Slot()
    def restartApp(self):
        self.app.restart()

    @Slot(str)
    def openLink(self, url: str):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        if url.startswith("https://"):
            QDesktopServices.openUrl(QUrl(url))

    @Slot(str, result=str)
    def tintOf(self, url: str) -> str:
        """Animated themes: the colour of a poster / fanart (a file:// URL from the model)."""
        path = cardcache.local_path(url)
        return tint_of(path) if path else ""

    # -- Streaming: browsers on the Wi-Fi, Chromecast, AirPlay
    @Property(str, notify=streamChanged)
    def streamUrl(self):
        return self.stream.base_url()

    @Slot(bool)
    def setStreaming(self, on: bool):
        """Off by default and off again at every start; a new secret link each time it is switched on."""
        if on:
            try:
                self.stream.start()
            except Exception as e:
                log.exception("stream server")
                self.toast.emit(f"Could not start sharing: {e}")
        else:
            self.stream.stop()
        self.streamChanged.emit()

    # -- Remote access: your own devices anywhere, through Tailscale (Settings > Playback > Streaming, with its guide)
    remoteChanged = Signal()

    @Property("QVariantMap", notify=remoteChanged)
    def remoteInfo(self):
        return self._remote_info

    @Slot()
    def refreshRemote(self):
        """In the background (asking Tailscale takes a moment): remoteChanged when remoteInfo is fresh.
        {on, passwordSet, tailscale: {installed, running, ip, name}, url, qr, lanUrl, ffmpeg, running}"""
        def work():
            from utils import transcode
            ts = streaming.tailscale()
            host = ts["name"] or ts["ip"]
            url = f"http://{host}:{self.stream.port}/" if host else ""
            info = {"on": streaming.StreamServer.remote_on(), "wanted": db.get_setting("remote_access", "") == "1",
                    "passwordSet": bool(db.get_setting("stream_password", "")), "tailscale": ts, "url": url,
                    "qr": qr_data_uri(url) if url else "", "lanUrl": self.stream.base_url(),
                    "ffmpeg": transcode.ffmpeg_path() is not None, "running": self.stream.running}
            self._remote_info = info
            self.remoteChanged.emit()
        threading.Thread(target=work, daemon=True, name="remote-info").start()

    @Slot(str, result=str)
    def setStreamPassword(self, password: str) -> str:
        """The password your other devices sign in with. Returns "" or what is wrong with it."""
        if len(password) < 8:
            return "Use at least 8 characters"
        db.set_setting("stream_password", streaming.hash_password(password))
        self.stream.restart()
        self.refreshRemote()
        return ""

    @Slot(bool)
    def setRemoteAccess(self, on: bool):
        db.set_setting("remote_access", "1" if on else "")
        if on and not db.get_setting("stream_password", ""):
            self.toast.emit("Set a password first")
        self.stream.stop()                          # it comes back on every address (on), or this network's only (off)
        if on and streaming.StreamServer.remote_on():
            self.setStreaming(True)
        self.streamChanged.emit()
        self.refreshRemote()

    @Slot()
    def newRemoteLink(self):
        """A new secret: every device signed in until now must sign in again."""
        db.set_setting("remote_token", "")
        self.stream.restart()
        self.streamChanged.emit()
        self.refreshRemote()
        self.toast.emit("New link made. Your devices sign in again with the password.")

    @Slot(result="QVariantMap")
    def castSupport(self):
        return streaming.support()

    @Slot()
    def installCastSupport(self):
        if getattr(sys, "frozen", False):     # the installed app: they come built in (1.1.1 and later)
            self.toast.emit("AirPlay and Chromecast come built into MediaVault 1.1.1 and later: update it in Settings \u203A About \u203A Updates")
            return

        def work():
            import setup
            try:
                setup.pip_install(["pychromecast", "pyatv"], log.info)
                self.toast.emit("AirPlay and Chromecast support installed")
            except Exception as e:
                log.exception("cast support install")
                self.toast.emit(f"Could not install: {e}")
            self.streamChanged.emit()
        self.toast.emit("Installing AirPlay and Chromecast support\u2026")
        threading.Thread(target=work, daemon=True, name="cast-install").start()

    @Slot()
    def findDevices(self):
        def work():
            found = streaming.discover()
            self._devices = found
            self.devicesFound.emit(found)
        threading.Thread(target=work, daemon=True, name="cast-discover").start()

    @Slot(str, str, str, result="QVariantMap")
    def discordPreview(self, details: str, state: str, paused: str):
        """What a movie and an episode look like on Discord with these lines (for the preview in Settings)."""
        from utils.discord_presence import DEFAULTS, fill
        movie = {"title": "Blade Runner 2049", "year": "2017", "kind": "movie", "episode": ""}
        show = {"title": "Severance", "year": "", "kind": "show", "episode": "S01E02"}
        d, st = details or DEFAULTS["discord_details"], state if state is not None else DEFAULTS["discord_state"]
        return {"movie": fill(d, movie), "movieState": fill(st, movie), "show": fill(d, show), "showState": fill(st, show),
                "placeholders": "{title}  {year}  {episode}  {type}"}

    @Slot(result="QVariantMap")
    def discordPrivacy(self):
        """Per-folder Discord modes and hidden tags, for Settings and each folder's Configure window."""
        try:
            modes = json.loads(db.get_setting("discord_folders", "{}") or "{}")
            tags = json.loads(db.get_setting("discord_hide_tags", "[]") or "[]")
        except ValueError:
            modes, tags = {}, []
        return {"folders": modes, "tags": tags, "hideAdult": db.get_setting("discord_hide_adult", "1") != "0"}

    @Slot(int, str)
    def setDiscordFolder(self, dir_id: int, mode: str):
        from utils.discord_presence import FOLDER_MODES
        if mode not in FOLDER_MODES:
            return
        modes = self.discordPrivacy()["folders"]
        if mode == "show":
            modes.pop(str(dir_id), None)
        else:
            modes[str(dir_id)] = mode
        db.set_setting("discord_folders", json.dumps(modes))
        self._discord_changed()

    @Slot(str, bool)
    def setDiscordHiddenTag(self, tag: str, hidden: bool):
        tags = [t for t in self.discordPrivacy()["tags"] if t != tag]
        if hidden and tag:
            tags.append(tag)
        db.set_setting("discord_hide_tags", json.dumps(tags))
        self._discord_changed()

    def _discord_changed(self):
        if self.app.presence:
            self.app._presence_privacy_for = None       # work out the playing title's privacy again
            self.app.presence.configure()

    @Slot(result=str)
    def discordStatus(self):
        return self.app.presence.status if self.app.presence else "Off"

    @Slot(result="QVariantList")
    def devices(self):
        return self._devices

    def _cast(self, device_id: str, item: dict, start: float = 0.0):
        if not any(d["id"] == device_id for d in self._devices):
            return
        ext = os.path.splitext(item["file_path"])[1].lower()
        if ext not in streaming.CASTABLE:
            self.toast.emit(f"{ext.upper()[1:]} files may not play on that device (MP4, MOV and WebM do)")
        if not self.stream.running:
            self.stream.start()
            self.streamChanged.emit()
        url = self.stream.file_url(item["uuid"])
        name = next(d["name"] for d in self._devices if d["id"] == device_id)

        def work():
            try:
                streaming.cast(device_id, url, item["title"], streaming.MIME.get(ext, "video/mp4"))
                self.toast.emit(f"Playing on {name}")
            except Exception as e:
                log.exception("cast")
                self.toast.emit(f"Could not play on {name}: {e}")
        threading.Thread(target=work, daemon=True, name="cast").start()

    @Slot(str, str)
    def castKey(self, device_id: str, key: str):
        item = self._target(key)
        if item:
            self._cast(device_id, item)

    @Slot(str)
    def castPlaying(self, device_id: str):
        """From the player: send what is playing to the device and stop playing it here."""
        s = self.app.engine.session
        item = db.get_media(s.uuid) if s and s.uuid else None
        if not item:
            self.toast.emit("Only titles in the library can be sent to another device")
            return
        self._cast(device_id, item)
        self.app.engine.stop()

    @Slot(str)
    def copyText(self, text: str):
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setText(text)
        self.toast.emit("Link copied")

    @Slot(str)
    def copyPlain(self, text: str):
        """A right-click on text you can select: that text to the clipboard."""
        from PySide6.QtGui import QGuiApplication
        if text:
            QGuiApplication.clipboard().setText(text)
            self.toast.emit("Copied")

    @Slot()
    def openStream(self):
        if self.stream.running:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl(self.stream.base_url()))

    # -- Library health: only when you ask (Check library): on a big library with many gaps it takes a while
    healthReady = Signal("QVariantMap")

    @Slot(result="QVariantMap")
    def health(self):
        return health.report(quality_of, self._ignored_now)

    @Slot()
    def checkHealth(self):
        """In the background; healthReady(report) when done."""
        def work():
            try:
                self.healthReady.emit(health.report(quality_of, self._ignored_now))
            except Exception:
                log.exception("library status")
                self.healthReady.emit({"error": True})
        threading.Thread(target=work, daemon=True, name="health").start()

    @Slot(str, str, bool)
    def ignoreIssue(self, kind: str, key: str, forever: bool):
        """kind: duplicate | missing_episode | missing_art. For now = until restart; forever = saved."""
        if kind not in ("duplicate", "missing_episode", "missing_art"):
            return
        if forever:
            db.ignore_issue(kind, key)
        else:
            self._ignored_now.setdefault(kind, set()).add(key)

    @Slot()
    def resetIgnored(self):
        db.unignore_all()
        self._ignored_now.clear()

    @Slot(str)
    def showInFolder(self, path: str):
        """Open Explorer with the file selected. Only for files the library knows (never an arbitrary path)."""
        known = conn_has_path(path)
        if not known:
            return
        if sys.platform == "win32":
            import subprocess
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    @Slot(result="QVariantMap")
    def hardware(self):
        """What detect() found and what it recommends, for Settings > Playback."""
        h = self.app.engine.hw
        return {"gpus": list(h.gpus) or ["No display adapter reported"], "ram": h.ram_gb, "cores": h.cores,
                "core": h.backend, "level": h.level, "why": h.why, "rtx": h.rtx}

    @Slot(result="QVariantList")
    def themes(self):
        from . import THEMES
        out = [{"id": t[0], "name": t[1], "tagline": t[2], "page": t[3], "surface": t[4], "accent": t[5], "highlight": t[6]}
               for t in THEMES]
        from . import CUSTOM_COLOURS, custom_from
        mine = custom_from(db.get_setting)
        for t in out:  # the Custom swatches show the colours you picked
            if t["id"] == "custom":
                t.update(page=mine["custom_page"], surface=mine["custom_surface"], accent=mine["custom_accent"],
                         highlight=mine["custom_highlight"])
                t["colours"] = [{"key": k, "name": n, "role": r, "value": mine[k]} for k, n, r in CUSTOM_COLOURS]
        return out

    @Slot(result="QVariantList")
    def levelNames(self):
        return [hw_accelerator.LEVEL_NAMES[n] for n in (1, 2, 3)]
