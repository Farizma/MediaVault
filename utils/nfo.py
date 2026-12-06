""".nfo files beside your videos (the Kodi / Jellyfin / Javinizer format): your own details for a title.

Looked for next to the video: "<video name>.nfo", else "movie.nfo" in its folder. What it says wins for the description
(its <plot>, or its Japanese <original_plot> translated); for everything else it fills what the online source left
empty, and when no source knows the title at all it is the title's details. View More can write one for any title
(prefilled with what Media Vault knows), for you to edit; "Read .nfo" applies it.
"""
import logging
import re
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

log = logging.getLogger(__name__)

MAX_BYTES = 2 << 20               # an .nfo is a few kB; anything larger is not one
_written: dict[str, int] = {}     # .nfo path -> its modified time right after Media Vault wrote it


def _remember(path: Path) -> None:
    try:
        _written[os.path.normcase(str(path))] = path.stat().st_mtime_ns
    except OSError:
        pass


def ours(path) -> bool:
    """The file is as Media Vault last wrote it: the watcher must not read it back as a change of yours."""
    try:
        return _written.get(os.path.normcase(str(path))) == Path(path).stat().st_mtime_ns
    except OSError:
        return False


def videos_for(path) -> list[str]:
    """The videos an .nfo belongs to: "<name>.nfo" -> "<name>.<video>"; "movie.nfo" -> the folder's one video."""
    from watcher import VIDEO_EXTS
    p = Path(path)
    if p.name.lower() == "movie.nfo":
        vids = [str(v) for v in p.parent.iterdir() if v.suffix.lower() in VIDEO_EXTS]
        return vids if len(vids) == 1 else []
    return [str(v) for v in p.parent.glob(p.stem + ".*") if v.suffix.lower() in VIDEO_EXTS]


def find(video: str) -> Path | None:
    p = Path(video)
    for cand in (p.with_suffix(".nfo"), p.parent / "movie.nfo"):
        if cand.is_file():
            return cand
    return None


def _text(root, *tags) -> str:
    for t in tags:
        e = root.find(t)
        if e is not None and (e.text or "").strip():
            return e.text.strip()
    return ""


def read(video: str) -> dict | None:
    """The .nfo beside a video as {title, original_title, plot, original_plot, release_date, genres, studios,
    certification, set}; None when there is none or it cannot be read."""
    path = find(video)
    if not path:
        return None
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        root = ET.fromstring(path.read_bytes())    # expat: no external entities, entity expansion is capped
    except (OSError, ET.ParseError) as e:
        log.warning(".nfo not readable: %s (%s)", path, e)
        return None
    date = _date(_text(root, "premiered", "releasedate", "release_date", "aired"))
    year = _text(root, "year")
    setname = _text(root, "set/name") or _text(root, "set")
    studios = _list(root, "studio")
    label = _text(root, "label")
    return {"title": _text(root, "title"),
            "original_title": _text(root, "originaltitle", "original_title"),
            "plot": _text(root, "plot", "outline"),
            "original_plot": _text(root, "originalplot", "original_plot"),
            "release_date": date[:10] or (year[:4] if year.isdigit() else ""),
            "genres": _list(root, "genre"),
            "studios": list(dict.fromkeys(studios + ([label] if label and label not in studios else []))),
            "certification": _text(root, "mpaa"), "set": setname}


EMPTY_HIT = {"tmdb_id": None, "anilist_id": None, "tpdb_id": None, "kind": "movie", "title": None, "release_date": None,
             "synopsis": None, "poster_url": None, "banner_url": None, "gallery_urls": [], "genres": [], "studios": [],
             "cast": [], "score": None, "certification": None, "collection_id": None, "collection_name": None,
             "collection_poster_url": None, "disc_url": None, "original_title": None, "romaji_title": None,
             "alt_titles": None}


def overlay(hit: dict | None, n: dict | None) -> dict | None:
    """An online answer with the .nfo laid over it: the .nfo's description wins; the rest only fills gaps. No online
    answer: the .nfo alone (when it names the title). Its Japanese description rides along as "_original_plot",
    for translating when it has no English one."""
    if not n:
        return hit
    if not hit:
        if not n["title"]:
            return None
        hit = dict(EMPTY_HIT, title=n["title"])
    else:
        hit = dict(hit)
    if n["plot"]:
        hit["synopsis"] = n["plot"]
    for key in ("original_title", "release_date", "certification"):
        if not hit.get(key) and n[key]:
            hit[key] = n[key]
    for key in ("genres", "studios"):
        if not hit.get(key) and n[key]:
            hit[key] = n[key]
    hit["_original_plot"] = n["original_plot"]
    return hit


def details_of(item: dict) -> dict:
    """What Media Vault knows about a title, for a .nfo."""
    import database as db
    from utils import r18
    tags = db.tags_for(item["uuid"])
    return {"title": item.get("title"), "original_title": item.get("original_title"), "synopsis": item.get("synopsis"),
            "release_date": item.get("release_date"), "certification": item.get("certification"),
            "genres": [t[6:] for t in tags if t.startswith("genre:")], "studios": [t[7:] for t in tags if t.startswith("studio:")],
            "set": item.get("collection_name") if (item.get("collection_id") or 0) > 0 else "",
            "code": r18.code_of(item["file_path"])}


def write_for(item: dict, replace: bool = False, info: dict | None = None) -> Path | None:
    """The .nfo beside a title's video, from its details. Without replace, a .nfo that is already there (yours, or
    one you edited) is left alone. Returns the file written, or None."""
    dest = Path(item["file_path"]).with_suffix(".nfo")
    if not replace and find(item["file_path"]):
        return None
    write(item, dest, info or details_of(item))
    return dest


def write_many(items: list[dict]) -> int:
    """.nfo files for titles that have none (a series' episodes, and clips, are skipped: one file per film)."""
    n = 0
    for it in items:
        if it.get("media_type") != "movie":
            continue
        try:
            n += bool(write_for(it))
        except OSError as e:
            log.warning(".nfo not written for %s: %s", it.get("title"), e)
    return n


def update(item: dict, info: dict | None = None) -> Path:
    """The .nfo beside a title brought up to date with its details: only the tags Media Vault keeps (title, original
    title, description, date, age rating, genres, studios, box set) change; everything else in it (actors, ratings,
    ids, your notes) stays as it is. No .nfo yet: a new one."""
    info = info or details_of(item)
    path = find(item["file_path"])
    if not path:
        dest = Path(item["file_path"]).with_suffix(".nfo")
        write(item, dest, info)
        return dest
    root = ET.fromstring(path.read_bytes(), parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))

    def put(names, value):
        e = next((root.find(n) for n in names if root.find(n) is not None), None)
        if e is None:
            if not value:
                return
            e = ET.SubElement(root, names[0])
        e.text = str(value or "")
    put(("title",), info.get("title"))
    put(("originaltitle", "original_title"), info.get("original_title"))
    put(("plot",), info.get("synopsis"))
    put(("premiered", "releasedate"), info.get("release_date"))
    put(("mpaa",), info.get("certification"))
    for name, values in (("genre", info.get("genres") or []), ("studio", info.get("studios") or [])):
        for e in root.findall(name):
            root.remove(e)
        for v in values:
            ET.SubElement(root, name).text = v
    if info.get("set"):
        s = root.find("set")
        if s is None:
            s = ET.SubElement(root, "set")
        n = s.find("name")
        if n is None and not (s.text or "").strip():
            n = ET.SubElement(s, "name")
        if n is not None:
            n.text = info["set"]
        else:
            s.text = info["set"]
    ET.indent(root, "  ")
    path.write_bytes(b'<?xml version="1.0" encoding="utf-8" standalone="yes"?>\n' + ET.tostring(root, encoding="utf-8") + b"\n")
    _remember(path)
    return path


def apply(uids: list[str], n: dict) -> None:
    """What an .nfo says becomes the titles' details (title, original title, description, date, age rating, genres,
    studios), over what was there. A Japanese-only description is translated when that is on."""
    import database as db
    from utils import translate
    plot = n["plot"]
    if not plot and n["original_plot"]:
        plot = n["original_plot"]
        if translate.enabled() and translate.is_japanese(plot):
            try:
                plot = translate.to_english(plot)
            except translate.TranslateError as e:
                log.warning("kept the Japanese description: %s", e)
    with db._tx() as c:
        c.executemany("UPDATE media_items SET original_title=COALESCE(?, original_title), "
                      "release_date=COALESCE(?, release_date), certification=COALESCE(?, certification) WHERE uuid=?",
                      [(n["original_title"] or None, n["release_date"] or None, n["certification"] or None, u) for u in uids])
    if plot:
        db.set_synopsis_many(uids, plot)
    if n["genres"]:
        db.set_tag_group(uids, "genre:", n["genres"])
    if n["studios"]:
        db.set_tag_group(uids, "studio:", n["studios"])
    if n["title"]:
        for u in uids:
            db.update_media(u, title=n["title"])


def _list(root, name: str) -> list[str]:
    """Every <genre> (or <studio>): one per tag is the standard, but "Drama / Comedy" or "Drama, Comedy" in one tag
    is read as two. Studios split on / and ; only ("Warner Bros., Inc." is one)."""
    split = r"\s*(?:/|,|;|\|)\s*" if name == "genre" else r"\s+/\s+|\s*;\s*"
    out = []
    for e in root.findall(name):
        out += [v.strip() for v in re.split(split, e.text or "") if v.strip()]
    return list(dict.fromkeys(out))


def _date(text):
    """premiered as written by hand: 2024-03-15 (the standard), 2024/03/15, 2024.03.15 or just 2024."""
    if not text:
        return ""
    m = re.fullmatch(r"(\d{4})(?:[-/.](\d{1,2})(?:[-/.](\d{1,2}))?)?", text.strip())
    if not m:
        log.info(".nfo date not understood (write it as YYYY-MM-DD): %s", text)
        return ""
    y, mo, d = m.groups()
    return y if not mo else f"{y}-{int(mo):02d}" if not d else f"{y}-{int(mo):02d}-{int(d):02d}"


def write(item: dict, dest: Path, info: dict) -> None:
    """A template .nfo for a title, filled with what Media Vault knows (info: title, original_title, synopsis,
    release_date, genres, studios, certification, set, code). Edit it, then View More > Read .nfo."""
    def tag(name, value, example=""):
        line = f"  <{name}>{escape(str(value))}</{name}>" if value else f"  <{name}></{name}>"
        return line + (f"  <!-- {example} -->" if example else "") + "\n"
    genres, studios = info.get("genres") or [], info.get("studios") or []
    body = ["<?xml version=\"1.0\" encoding=\"utf-8\" standalone=\"yes\"?>\n",
            "<!-- Media Vault reads this file: <plot> is the description shown in View More (it wins over the scraped\n"
            "     one). <originalplot> is the description in its own language; when <plot> is empty it is translated to\n"
            "     English (Settings > Integrations & APIs). Every other tag fills what the online source left empty.\n"
            "     The notes after each tag are examples; Media Vault ignores them, and you can delete them. -->\n",
            "<movie>\n",
            tag("title", info.get("title"), "the English title, e.g. Summer Wars"),
            tag("originaltitle", info.get("original_title"), "the title in its own language, e.g. \u30b5\u30de\u30fc\u30a6\u30a9\u30fc\u30ba"),
            tag("plot", info.get("synopsis"), "the description shown in View More"),
            tag("originalplot", "", "the description in its own language (translated when plot is empty)"),
            tag("premiered", info.get("release_date"), "release date as YYYY-MM-DD, e.g. 2024-03-15 (2024 alone works too)"),
            tag("mpaa", info.get("certification"), "age rating, e.g. PG-13, R, TV-MA, 18+")]
    note = "one genre per tag: copy the line for each, e.g. <genre>Drama</genre> then <genre>Comedy</genre>"
    body += [tag("genre", g, note if i == 0 else "") for i, g in enumerate(genres or [""])]
    body += [tag("studio", s, "one studio per tag, like genre" if i == 0 else "") for i, s in enumerate(studios or [""])]
    body += [f"  <set>\n    <name>{escape(info.get('set') or '')}</name>  <!-- a series or box set, e.g. The Lord of the Rings Collection -->\n  </set>\n"]
    if info.get("code"):
        body.append(f"  <uniqueid type=\"code\" default=\"true\">{escape(info['code'])}</uniqueid>\n")
    body.append("</movie>\n")
    dest.write_text("".join(body), encoding="utf-8")
    _remember(dest)
