""".nfo files beside your videos (the Kodi / Jellyfin / Javinizer format): your own details for a title.

Looked for next to the video: "<video name>.nfo", else "movie.nfo" in its folder. What it says wins for the description
(its <plot>, or its Japanese <original_plot> translated); for everything else it fills what the online source left
empty, and when no source knows the title at all it is the title's details. View More can write one for any title
(prefilled with what MediaVault knows), for you to edit; "Import from .nfo" applies it. Edits made in MediaVault go into
a .nfo that is there straight away.
"""
import logging
import re
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

log = logging.getLogger(__name__)

MAX_BYTES = 2 << 20               # an .nfo is a few kB; anything larger is not one
_written: dict[str, int] = {}     # .nfo path -> its modified time right after MediaVault wrote it


def _remember(path: Path) -> None:
    try:
        _written[os.path.normcase(str(path))] = path.stat().st_mtime_ns
    except OSError:
        pass


def ours(path) -> bool:
    """The file is as MediaVault last wrote it: the watcher must not read it back as a change of yours."""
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


def own(video: str) -> Path | None:
    """The .nfo that is this video's alone, so it may be written: a movie.nfo in a folder of several videos is not."""
    path = find(video)
    return path if path and (path == Path(video).with_suffix(".nfo") or len(videos_for(path)) == 1) else None


def _text(root, *tags) -> str:
    for t in tags:
        e = root.find(t)
        if e is not None and (e.text or "").strip():
            return e.text.strip()
    return ""


def read(video: str) -> dict | None:
    """The .nfo beside a video as {title, original_title, plot, original_plot, release_date, genres, studios,
    certification, set, actors}; None when there is none or it cannot be read."""
    return read_file(find(video))


def read_file(path) -> dict | None:
    """One .nfo file, read the same way (see read)."""
    if not path:
        return None
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        raw = path.read_bytes()
        root = ET.fromstring(raw)    # expat: no external entities, entity expansion is capped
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
            "tags": list(dict.fromkeys(" ".join(t.split()) for e in root.findall("tag") if (t := e.text or "").strip())),
            "made_here": HEADER.encode() in raw,
            "studios": list(dict.fromkeys(studios + ([label] if label and label not in studios else []))),
            "certification": _text(root, "mpaa"), "set": setname, "actors": _actors(root)}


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
    if not hit.get("cast") and n.get("actors"):
        hit["cast"] = cast_from(n["actors"])                # the .nfo's actors when the source had no cast
    hit["_original_plot"] = n["original_plot"]
    hit["_nfo_tags"] = n.get("tags") or [] if n.get("made_here") else []     # yours, saved there (a library made again)
    hit["_nfo_set"] = n.get("set") or ""                   # its box set: joined when the title is in none
    return hit


def details_of(item: dict) -> dict:
    """What MediaVault knows about a title, for a .nfo."""
    import database as db
    from utils import r18
    tags = db.tags_for(item["uuid"])
    return {"title": item.get("title"), "original_title": item.get("original_title"), "synopsis": item.get("synopsis"),
            "release_date": item.get("release_date"), "certification": item.get("certification"),
            "genres": [t[6:] for t in tags if t.startswith("genre:")], "studios": [t[7:] for t in tags if t.startswith("studio:")],
            "tags": [t for t in tags if not t.startswith(("genre:", "studio:", "rating:", "auto:"))],
            "removed": db.removed_tags(item["uuid"]),
            "set": item.get("collection_name") if item.get("collection_id") is not None else "",
            "code": r18.code_of(item["file_path"]),
            "actors": [{"name": c["name"], "role": c.get("role") or ""} for c in db.get_cast(db.cast_owner(item))]}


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


HEADER = "Made by Media Vault"
# the tags MediaVault reads (and writes); anything else in an .nfo is yours and is carried along untouched
KNOWN = {"title", "originaltitle", "original_title", "plot", "outline", "originalplot", "original_plot", "premiered",
         "releasedate", "release_date", "aired", "year", "mpaa", "genre", "studio", "label", "set", "tag", "actor"}


TEMPLATE = "template 3"          # in the header of files with today's layout; older ones are brought up to it
_FROM_FILE = {"synopsis": "plot"}  # the file's name for a field where it differs from the details'
_FIELDS = ("title", "original_title", "synopsis", "original_plot", "release_date", "certification", "genres",
           "studios", "tags", "set", "actors")
_LISTS = {"genres": "genre:", "studios": "studio:", "tags": ""}        # how each is stored as a tag


def _without_removed(key: str, names, removed) -> list[str]:
    return [n for n in names or [] if (_LISTS[key] + n).casefold() not in (removed or ())]


def _regenerate(item: dict, path: Path, info: dict | None, clear=(), cast: bool = False, drop_actor: str = "") -> None:
    """The .nfo at path written again from the template: the details given (when given) win; every field they leave
    empty keeps what the file says, and tags MediaVault does not read stay, after the template's fields.
    clear: fields you emptied. cast: the cast was edited, so its people join the file's, without drop_actor."""
    raw = path.read_bytes()
    root = ET.fromstring(raw, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    had = read_file(path) or {}
    info = info or {}
    had.update({_FROM_FILE.get(k, k): "" for k in clear})
    for k in _LISTS:                        # what you took off the title goes from the file too
        had[k] = _without_removed(k, had.get(k), info.get("removed"))
    merged = {k: info.get(k) or had.get(_FROM_FILE.get(k, k)) or ([] if k in ("genres", "studios", "tags", "actors") else "")
              for k in _FIELDS}
    merged["actors"] = had.get("actors") or info.get("actors") or []     # cast in the file is yours: kept
    if cast:
        there = {_norm(a["name"]) for a in merged["actors"]}
        merged["actors"] = [a for a in merged["actors"] + [a for a in info.get("actors") or [] if _norm(a["name"]) not in there]
                            if _norm(a["name"]) != _norm(drop_actor)]
    merged["tags"] = _joined(info.get("tags"), had.get("tags"))
    ours = HEADER.encode() in raw
    if not ours:
        _backup(path)                    # from another program: a copy first, as its layout is replaced
    # kept after the template's fields: tags MediaVault does not read, and the comments of a file from elsewhere
    # (MediaVault's own notes are written fresh)
    extra = [x for x in root if (isinstance(x.tag, str) and x.tag not in KNOWN) or (x.tag is ET.Comment and not ours)]
    write(item, path, merged, extra=extra)


def update(item: dict, info: dict | None = None, **edit) -> Path:
    """The .nfo beside a title brought up to date with its details, in MediaVault's template (title, original title,
    description, date, age rating, genres, studios, box set, actors, each with its note): the details win; what they
    leave empty keeps the file's value; actors and tags MediaVault does not read stay. A file from another program is
    backed up first. No .nfo yet: a new one. edit: what was just changed by hand (see _regenerate)."""
    info = info or details_of(item)
    path = own(item["file_path"])
    if not path:
        dest = Path(item["file_path"]).with_suffix(".nfo")
        write(item, dest, info)
        return dest
    _regenerate(item, path, info, **edit)
    return path


def outdated(path: Path) -> bool:
    """A .nfo MediaVault made with an older template (a file from another program is not: it is never changed
    unless you ask)."""
    try:
        with open(path, "rb") as f:
            head = f.read(600)
    except OSError:
        return False
    return HEADER.encode() in head and TEMPLATE.encode() not in head


def upgrade_many(items: list[dict]) -> int:
    """MediaVault's own .nfo files from older versions brought to today's template, keeping everything in them.
    Returns how many."""
    n = 0
    for it in items:
        if it.get("media_type") != "movie" or not (path := find(it["file_path"])) or not outdated(path):
            continue
        try:
            known = details_of(it)
            _regenerate(it, path, {"tags": known["tags"], "removed": known["removed"]})     # your tags: new in template 3
            n += 1
        except (OSError, ET.ParseError) as e:
            log.warning("could not bring %s up to date: %s", path, e)
    return n


def apply(uids: list[str], n: dict, move_set: bool = False) -> None:
    """What an .nfo says becomes the titles' details (title, original title, description, date, age rating, genres,
    studios, cast), over what was there. A Japanese-only description is translated when that is on.
    Its <set> puts the films in the box set of that name (made when there is none): only films in no set, unless
    move_set (Import from .nfo, which you asked for), which moves them out of the one they are in."""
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
    if n.get("set"):
        films = [u for u in uids if (it := db.get_media(u)) and it.get("media_type") == "movie"
                 and (move_set or it.get("collection_id") is None)]
        if films:
            db.add_to_set(films, *db.set_named(n["set"]))
    if n["genres"]:
        db.set_tag_group(uids, "genre:", n["genres"], asked=True)
    if n["studios"]:
        db.set_tag_group(uids, "studio:", n["studios"], asked=True)
    for u in uids if n.get("tags") else ():
        has = {t.split(":", 1)[1].casefold() if t.startswith(("auto:", "genre:")) else t.casefold() for t in db.tags_for(u)}
        for t in n["tags"]:
            if t.casefold() not in has and not t.startswith(("auto:", "rating:")):
                db.add_tag(u, t)
    if n["title"]:
        for u in uids:
            db.update_media(u, title=n["title"])
    if n.get("actors"):                                     # the .nfo's cast replaces the title's
        cast = cast_from(n["actors"])
        owners = {db.cast_owner(it) for u in uids if (it := db.get_media(u))}
        for owner in owners:
            db.set_cast(owner, cast)
        if any(c["photo_url"] for c in cast):
            import threading
            from utils import scraper
            threading.Thread(target=scraper.save_person_photos, args=(cast,), daemon=True, name="nfo-photos").start()


def _actors(root) -> list[dict]:
    """<actor> blocks in billing order: [{name, role, thumb}] (order when given, else as they come)."""
    found = []
    for i, a in enumerate(root.findall("actor")):
        name = " ".join((a.findtext("name") or "").split())
        if not name:
            continue
        try:
            order = int((a.findtext("order") or "").strip())
        except ValueError:
            order = 10_000 + i
        thumb = (a.findtext("thumb") or "").strip()
        found.append((order, i, {"name": name[:120], "role": " ".join((a.findtext("role") or "").split())[:120],
                                 "thumb": thumb if thumb.startswith("https://") else ""}))
    seen, out = set(), []
    for _, _, a in sorted(found, key=lambda x: (x[0], x[1])):
        if a["name"].casefold() not in seen:
            seen.add(a["name"].casefold())
            out.append(a)
    return out


def cast_from(actors: list[dict]) -> list[dict]:
    """An .nfo's actors as a cast list: each gets the id they already have here (same name), else a new one."""
    import database as db
    return [{"id": db.person_named(a["name"]), "name": a["name"], "role": a["role"], "photo_url": a["thumb"] or None}
            for a in actors]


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


SINGLE = (("title", "title", "the English title, e.g. Summer Wars"),
          ("originaltitle", "original_title", "the title in its own language, e.g. \u30b5\u30de\u30fc\u30a6\u30a9\u30fc\u30ba"),
          ("plot", "synopsis", "the description shown in View More (it wins over the scraped one)"),
          ("originalplot", "original_plot", "the description in its own language; translated when plot is empty"),
          ("premiered", "release_date", "release date as YYYY-MM-DD, e.g. 2024-03-15 (2024 alone works too)"),
          ("mpaa", "certification", "age rating, e.g. PG-13, R, TV-MA, 18+"))


NOTE_COLUMN = 44          # notes line up here; a longer line keeps its note two spaces after it


def _width(text: str) -> int:
    """Columns a line takes in an editor: Japanese and other full-width characters take two."""
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def write(item: dict, dest: Path, info: dict, extra: list | None = None) -> None:
    """A .nfo in Kodi's format with only what MediaVault reads (title, original title, plot, original plot, release
    date, age rating, genres, studios, box set, actors), in groups, each field with its note beside it. A field may
    hold several values (a list): every one is written, the first is the one used, so the others are easy to delete.
    extra: other tags (yours, from the file this replaces), kept at the end as they were."""
    e = lambda v: escape(str(v))                                                    # noqa: E731
    rows = []                                   # (line, note) — note None: the line alone; "" line: a blank line

    def values(key):
        v = info.get(key)
        return [x for x in (v if isinstance(v, (list, tuple)) else [v]) if x]

    def field(tag, vals, note):
        for i, v in enumerate(vals or [""]):
            rows.append((f"  <{tag}>{e(v)}</{tag}>", note if i == 0 else None))

    for group in (SINGLE[:2], SINGLE[2:4], SINGLE[4:]):
        for tag, key, note in group:
            field(tag, values(key), note)
        rows.append(("", None))
    field("genre", info.get("genres"), "one per tag, or several in one split by commas: <genre>Drama, Comedy</genre> becomes two genres on the title's page when MediaVault reads the .nfo")
    field("studio", info.get("studios"), "one studio per tag, e.g. Studio Ghibli")
    field("tag", info.get("tags"), "your own tags, one each, e.g. Rainy day")
    rows.append(("", None))
    for i, name in enumerate(values("set") or [""]):
        rows += [("  <set>", None), (f"    <name>{e(name)}</name>", "the box set it joins (made when there is none), e.g. The Lord of the Rings Collection" if i == 0 else None),
                 ("  </set>", None)]
    rows.append(("", None))
    actors = info.get("actors") or []
    rows += [("  <!-- actors: one <actor> per person, in billing order. Only name is needed -->", None)]
    ex = not actors
    for i, a in enumerate(actors or [{"name": "", "role": "", "thumb": ""}]):
        rows += [("  <actor>", None),
                 (f"    <name>{e(a.get('name') or '')}</name>", "e.g. Ryunosuke Kamiki" if ex else None),
                 (f"    <role>{e(a.get('role') or '')}</role>", "the part they play, e.g. Kenji Koiso" if ex else None),
                 (f"    <order>{i}</order>", "place in the credits, 0 = first" if ex else None),
                 (f"    <thumb>{e(a.get('thumb') or '')}</thumb>", "a link to their photo, e.g. https://image.tmdb.org/t/p/w185/abc.jpg" if ex else None),
                 ("  </actor>", None)]
    for x in extra or []:
        x.tail = None
        ET.indent(x, "  ", level=1)
        rows += [("", None)] + [(line, None) for line in ("  " + ET.tostring(x, encoding="unicode").strip()).split("\n")]
    out = ["<?xml version=\"1.0\" encoding=\"utf-8\" standalone=\"yes\"?>\n",
           f"<!-- {HEADER} ({TEMPLATE}, Kodi format): only the fields MediaVault reads. They fill what the online source left\n"
           "     empty, and <plot> wins over the scraped description. When a field appears twice, the first is used;\n"
           "     delete the one you do not want. The notes are examples; MediaVault ignores them. -->\n",
           "<movie>\n"]
    for line, note in rows:
        if note:
            line += " " * max(2, NOTE_COLUMN - _width(line)) + f"<!-- {note} -->"
        out.append(line.rstrip() + "\n")
    while out[-1] == "\n":
        out.pop()
    out.append("</movie>\n")
    dest.write_text("".join(out), encoding="utf-8")
    _remember(dest)


def _joined(*lists) -> list[str]:
    """Several lists as one, without repeats (letter case aside)."""
    out = {}
    for v in (x for names in lists for x in names or []):
        out.setdefault(_norm(v), v)
    return list(out.values())


def _norm(v) -> str:
    return " ".join(str(v or "").split()).casefold()


def combine(info: dict, files: list[dict]) -> dict:
    """MediaVault's details and every .nfo beside the video, as one: lists joined (no repeats), and for a single
    field every different value kept, MediaVault's first, so it is easy to prune the extra rather than lose one."""
    import database as db
    out = {}
    for _, key, _ in SINGLE + (("", "set", ""),):
        src = {"synopsis": "plot"}.get(key, key)
        seen, vals = set(), []
        for v in [info.get(key)] + [f.get(src) for f in files]:
            if v and _norm(v) not in seen:
                seen.add(_norm(v))
                vals.append(" ".join(str(v).split()) if key not in ("synopsis", "original_plot") else str(v).strip())
        out[key] = vals
    for key in _LISTS:
        out[key] = _joined(info.get(key), *(_without_removed(key, f.get(key), info.get("removed")) for f in files))
    actors, at = [], {}
    for a in list(info.get("actors") or []) + [x for f in files for x in f.get("actors") or []]:
        k = db.name_key(a.get("name") or "")
        if not k:
            continue
        if k in at:                                    # the same person again: keep what the first lacked
            for field in ("role", "thumb"):
                at[k][field] = at[k].get(field) or a.get(field) or ""
        else:
            at[k] = {"name": a["name"], "role": a.get("role") or "", "thumb": a.get("thumb") or ""}
            actors.append(at[k])
    out["actors"] = actors
    return out


def _backup(path: Path) -> None:
    """A copy of a .nfo about to be replaced, in MediaVault's backups (nfo/<date>/<folder> - <file>)."""
    import shutil
    from datetime import datetime
    import database as db
    folder = db.data_dir() / "backups" / "nfo" / datetime.now().strftime("%Y-%m-%d")
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{path.parent.name} - {path.name}"
    n = 2
    while dest.exists():
        dest = folder / f"{path.parent.name} - {path.stem} ({n}){path.suffix}"
        n += 1
    shutil.copy2(path, dest)


def rewrite(item: dict, info: dict | None = None) -> Path:
    """Reset a title's .nfo: MediaVault's details combined with every .nfo beside the video (<name>.nfo and
    movie.nfo) into <name>.nfo, with only the fields MediaVault reads. Replaced files are backed up first; a
    movie.nfo is folded in and removed when this is the only video in its folder."""
    video = Path(item["file_path"])
    dest = video.with_suffix(".nfo")
    folder_nfo = video.parent / "movie.nfo"
    from watcher import VIDEO_EXTS
    alone = sum(1 for v in video.parent.iterdir() if v.suffix.lower() in VIDEO_EXTS) == 1   # movie.nfo is this one's
    sources = [p for p in (dest, folder_nfo) if p.is_file() and (p == dest or alone)]
    files = [r for p in sources if (r := read_file(p))]
    merged = combine(info or details_of(item), files)
    for p in sources:
        _backup(p)
    write(item, dest, merged)
    if folder_nfo in sources and folder_nfo != dest:
        folder_nfo.unlink(missing_ok=True)
    return dest


def rewrite_many(items: list[dict]) -> int:
    """Rewrite for every film in a list (series and box sets are left alone, like write_many)."""
    n = 0
    for it in items:
        if it.get("media_type") != "movie" or not Path(it["file_path"]).is_file():
            continue
        try:
            rewrite(it)
            n += 1
        except (OSError, SyntaxError) as e:
            log.warning("could not rewrite the .nfo for %s: %s", it["file_path"], e)
    return n
