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
    studios, cast), over what was there. A Japanese-only description is translated when that is on."""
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


def write(item: dict, dest: Path, info: dict) -> None:
    """A template .nfo for a title in Kodi's movie format, filled with what Media Vault knows (info: title,
    original_title, synopsis, release_date, genres, studios, certification, set, code, actors). Every block Kodi
    knows is there, empty when unknown, each with a note on its format: [used] blocks are read by Media Vault,
    the rest are for Kodi, Jellyfin, Emby or Plex. Edit it, then View More > Read .nfo."""
    e = lambda v: escape(str(v)) if v else ""                                      # noqa: E731
    out = []

    def tag(name, value="", note="", attrs="", ind="  "):
        out.append(f"{ind}<{name}{attrs}>{e(value)}</{name}>" + (f"  <!-- {note} -->" if note else "") + "\n")

    def note(text, ind="  "):
        out.append(f"{ind}<!-- {text} -->\n")

    out += ["<?xml version=\"1.0\" encoding=\"utf-8\" standalone=\"yes\"?>\n",
            "<!-- A Kodi-format .nfo, made by Media Vault. Every block Kodi knows is listed; empty ones are fine.\n"
            "     [used] blocks are read by Media Vault: they fill what the online source left empty, and <plot> wins over\n"
            "     the scraped description. The others are for Kodi, Jellyfin, Emby or Plex.\n"
            "     A block that can repeat (genre, studio, tag, country, director, credits, actor) gets one copy per value.\n"
            "     The notes like this one are examples; Media Vault ignores them, and you can delete them. -->\n",
            "<movie>\n"]
    note("TITLES")
    tag("title", info.get("title"), "[used] the English title, e.g. Summer Wars")
    tag("originaltitle", info.get("original_title"), "[used] the title in its own language, e.g. \u30b5\u30de\u30fc\u30a6\u30a9\u30fc\u30ba")
    tag("sorttitle", "", "the title to sort by, e.g. Lord of the Rings 1, The Fellowship")
    note("DESCRIPTION")
    tag("plot", info.get("synopsis"), "[used] the description shown in View More (wins over the scraped one)")
    tag("originalplot", "", "[used] the description in its own language; translated to English when plot is empty")
    tag("outline", "", "a one-line summary")
    tag("tagline", "", "the poster line, e.g. In space no one can hear you scream")
    note("DATES")
    tag("premiered", info.get("release_date"), "[used] release date as YYYY-MM-DD, e.g. 2024-03-15 (2024 alone works too)")
    tag("year", "", "[used when there is no premiered] the year alone, e.g. 2024")
    tag("dateadded", "", "when it joined your library: YYYY-MM-DD HH:MM:SS, e.g. 2024-03-15 20:30:00")
    note("RATINGS AND AGE")
    tag("mpaa", info.get("certification"), "[used] age rating, e.g. PG-13, R, TV-MA, 18+, JP-18")
    out.append("  <ratings>  <!-- scores from sites: one <rating> per site; name e.g. imdb, tmdb, themoviedb; max is the top of the scale -->\n"
               "    <rating name=\"\" max=\"10\" default=\"true\">\n"
               "      <value></value>  <!-- the score, e.g. 7.8 -->\n"
               "      <votes></votes>  <!-- how many votes, e.g. 125000 -->\n"
               "    </rating>\n"
               "  </ratings>\n")
    tag("userrating", "", "your own score, 0 to 10, e.g. 8")
    tag("top250", "", "its place in IMDb's Top 250, e.g. 42 (0 when not in it)")
    note("CATEGORIES")
    for i, g in enumerate(info.get("genres") or [""]):
        tag("genre", g, "[used] one genre per tag: copy the line for each, e.g. <genre>Drama</genre> then <genre>Comedy</genre>" if i == 0 else "")
    tag("tag", "", "a keyword of yours, one per tag, e.g. Christmas")
    tag("country", "", "country of production, one per tag, e.g. Japan")
    note("PEOPLE AND COMPANIES")
    for i, st in enumerate(info.get("studios") or [""]):
        tag("studio", st, "[used] one studio per tag, e.g. Studio Ghibli" if i == 0 else "")
    tag("label", "", "[used, as a studio] the label or brand, e.g. S1 NO.1 STYLE (JAV)")
    tag("director", "", "one director per tag, e.g. Mamoru Hosoda")
    tag("credits", "", "a writer, one per tag, e.g. Satoko Okudera")
    actors = info.get("actors") or []
    note("[used] actors: one <actor> block per person, in billing order. Only name is needed; role is the part they play,")
    note("     order their place in the credits (0 = first), thumb a link to their photo (https://...).")
    for i, a in enumerate(actors or [{"name": "", "role": ""}]):
        out.append("  <actor>\n")
        tag("name", a.get("name"), "e.g. Ryunosuke Kamiki" if not actors else "", ind="    ")
        tag("role", a.get("role"), "e.g. Kenji Koiso" if not actors else "", ind="    ")
        tag("order", str(i), ind="    ")
        tag("thumb", a.get("thumb"), "e.g. https://image.tmdb.org/t/p/w185/abc.jpg" if not actors else "", ind="    ")
        out.append("  </actor>\n")
    note("COLLECTION")
    out.append(f"  <set>  <!-- [used] the series or box set it belongs to -->\n"
               f"    <name>{e(info.get('set'))}</name>  <!-- e.g. The Lord of the Rings Collection -->\n"
               f"    <overview></overview>  <!-- a description of the whole set -->\n"
               f"  </set>\n")
    note("IDS: one <uniqueid> per site; type is the site (imdb, tmdb, code for a JAV code), default=\"true\" on the main one")
    if info.get("code"):
        tag("uniqueid", info["code"], "the code in the file name, e.g. SONE-360", attrs=' type="code" default="true"')
    tag("uniqueid", "", "an IMDb id, e.g. tt0111161", attrs=' type="imdb"' + ("" if info.get("code") else ' default="true"'))
    tag("uniqueid", "", "a TMDB id, e.g. 278", attrs=' type="tmdb"')
    note("PICTURES (Media Vault keeps its own artwork beside the video and in its cache)")
    tag("thumb", "", "a poster link (https://...); aspect can be poster, banner, clearlogo, discart, landscape", attrs=' aspect="poster"')
    out.append("  <fanart>  <!-- background pictures: one <thumb> per picture -->\n"
               "    <thumb></thumb>  <!-- e.g. https://image.tmdb.org/t/p/original/xyz.jpg -->\n"
               "  </fanart>\n")
    tag("trailer", "", "a trailer link, e.g. plugin://plugin.video.youtube/play/?video_id=abc123")
    note("PLAYBACK (Media Vault keeps its own watch history)")
    tag("runtime", "", "length in minutes, e.g. 125")
    tag("playcount", "", "times watched, e.g. 1 (0 = unwatched)")
    tag("lastplayed", "", "last watched: YYYY-MM-DD HH:MM:SS")
    out.append("  <resume>  <!-- where to carry on -->\n"
               "    <position></position>  <!-- seconds in, e.g. 1830 -->\n"
               "    <total></total>  <!-- the whole length in seconds, e.g. 7500 -->\n"
               "  </resume>\n")
    out.append("  <fileinfo>  <!-- what the file holds; Kodi usually fills this itself -->\n"
               "    <streamdetails>\n"
               "      <video>\n"
               "        <codec></codec>  <!-- e.g. hevc, h264, av1 -->\n"
               "        <aspect></aspect>  <!-- width / height, e.g. 1.78 -->\n"
               "        <width></width>  <!-- e.g. 3840 -->\n"
               "        <height></height>  <!-- e.g. 2160 -->\n"
               "        <durationinseconds></durationinseconds>  <!-- e.g. 7500 -->\n"
               "        <stereomode></stereomode>  <!-- 3D only: left_right, top_bottom -->\n"
               "        <hdrtype></hdrtype>  <!-- e.g. hdr10, dolbyvision (empty for SDR) -->\n"
               "      </video>\n"
               "      <audio>  <!-- one <audio> per track -->\n"
               "        <codec></codec>  <!-- e.g. truehd, ac3, aac -->\n"
               "        <language></language>  <!-- three letters, e.g. jpn, eng -->\n"
               "        <channels></channels>  <!-- e.g. 2, 6, 8 -->\n"
               "      </audio>\n"
               "      <subtitle>  <!-- one <subtitle> per track -->\n"
               "        <language></language>  <!-- e.g. eng -->\n"
               "      </subtitle>\n"
               "    </streamdetails>\n"
               "  </fileinfo>\n")
    note("OTHER")
    tag("showlink", "", "a TV show in your library this film belongs with, by its title")
    tag("status", "", "release status, e.g. Released")
    tag("code", "", "a production code, if the studio uses one")
    tag("aired", "", "first shown on TV: YYYY-MM-DD")
    out.append("</movie>\n")
    dest.write_text("".join(out), encoding="utf-8")
    _remember(dest)
