"""Folder watcher: queues file events, waits for a quiet second, then does ONE batch write.

Also holds the indexer (probe -> clean name -> scrape -> single DB write), because the
watcher and the first scan of a new folder must run the exact same pipeline.
"""
import asyncio
import logging
import os
import re
import threading
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

import database as db
from utils import autotag, boxart, media_probe, nfo, progress, r18, scraper, tagrules, tpdb, translate

log = logging.getLogger(__name__)

VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".m4v", ".wmv", ".webm"}
QUIET = 1.0  # seconds without events before a batch is processed


def is_video(path) -> bool:
    p = Path(path)
    return p.suffix.lower() in VIDEO_EXTS and scraper.ASSET_DIR not in p.parts


def scan_paths(root, skip=()):
    """Every video under root, leaving out our artwork folders and the subfolders in skip (absolute + separator)."""
    for folder, subdirs, files in os.walk(root):
        subdirs[:] = [d for d in subdirs if d != scraper.ASSET_DIR
                      and not (db.norm(os.path.join(folder, d)) + os.sep) in skip]
        for f in files:
            if is_video(f):
                yield os.path.join(folder, f)


# ------------------------------------------------------------------ indexer

def _headless():
    try:
        return media_probe.HeadlessPlayer()
    except Exception:
        log.warning("libmpv unavailable: files are indexed without resolution/codec/duration")
        return None


def index_paths(directory: dict, paths) -> int:
    """Add files not yet in the library. Returns how many were new."""
    known = db.known_paths(directory["id"])
    skip = db.excluded_prefixes().get(directory["id"], ())      # subfolders left out (the folder's Configure window)
    found = {db.norm(p) for p in paths if os.path.isfile(p)}
    new = sorted({p for p in found if not any(p.startswith(x) for x in skip)} - known)
    if not new:
        return 0
    taken = db.adopt(directory["id"], new)     # already another tab's (this folder is inside that tab's folder)
    if taken:
        log.info("%s: took over %d files another tab had", directory.get("tab_name"), len(taken))
    with progress.task(f"Adding {len(new)} file{'s' if len(new) != 1 else ''} \u00B7 {directory.get('tab_name') or 'library'}",
                       total=len(new)) as t:
        return _index(directory, new, t, taken)


def _index(directory: dict, new: list, t, taken=frozenset()) -> int:
    scrape = bool(directory["should_scrape"])
    source = directory.get("source") or "tmdb"
    adult = source in ADULT                    # scenes and movies (ThePornDB), JAV (r18.dev): each file is its own title
    parts = directory["id"] in set(db.hidden("partsets_dirs"))   # "Title Ep 2" is part of a box set, not an episode
    auto = tagrules.sources()                  # automatic tags: names, video details, saved in the file (Settings > Library)
    hp = _headless()
    rows, tags = [], []
    try:
        for p in new:
            t.step(detail=Path(p).name)
            parsed = scraper.clean_name(p, fallback=Path(p).parent.name)
            kind = "clip" if not scrape else "show" if parsed.episode is not None and not (adult or parts) else "movie"
            title = parsed.title
            if kind == "show":
                title += f" S{parsed.season or 1:02d}E{parsed.episode:02d}"
            elif adult:                            # until the database answers: the code ("SONE-763"), or the cleaned name
                title = (source == "r18" and r18.code_of(p)) or tpdb.query_name(p).replace(".", " ").strip() or title
            if parts and db.part_name(name := re.sub(r"[._]+", " ", Path(p).stem).strip()):
                title = name                       # keep "Ep 2" in the title: it tells the parts of a set apart
            row = {"uuid": db.file_id(p), "file_path": p, "parent_directory_id": directory["id"],
                   "title": title, "media_type": kind, "release_date": parsed.year}
            row.update(media_probe.probe(p, hp) if hp else {"container": Path(p).suffix.lower()})
            rows.append((row, parsed))
            if kind == "clip":
                tags.append((row["uuid"], "Personal"))  # lets analytics hide home video with one tag toggle
    finally:
        if hp:
            hp.close()
    if scrape:
        _scrape_into(rows, tags, db.scrape_opts(directory), directory.get("source") or "tmdb", t,
                     directory.get("tab_name") or "library")
    # computed tags (folder and file names, age rating, your rules) once the scrape has filled in what it found
    rules = tagrules.load()
    for row, _ in rows:
        info = {"genres": [t[6:] for u, t in tags if u == row["uuid"] and t.startswith("genre:")],
                "tags": [t for u, t in tags if u == row["uuid"] and ":" not in t]}
        tags.extend((row["uuid"], autotag.PREFIX + t)
                    for t in tagrules.computed_tags(row, info, directory["folder_path"], rules, **auto))
    # files taken from another tab get this tab's details where its database found them
    found = {r["uuid"] for r, _ in rows if r["uuid"] in taken and (r.get("tmdb_id") or r.get("anilist_id") or r.get("tpdb_id"))}
    db.add_items([r for r, _ in rows], tags, found)  # the one collective write
    if parts:
        db.group_parts(directory["id"])
    if scrape and "nfo" in db.scrape_opts(directory):        # Save .nfo files: one beside each new film (never over yours)
        nfo.write_many([i for i in (db.get_media(r["uuid"]) for r, _ in rows) if i])
        nfo.upgrade_many(db.list_media(directory["id"]))     # its own older .nfo files to today's template
    if scrape and "poster" in db.scrape_opts(directory):      # a DVD / Blu-ray scan kept beside the new files
        try:
            boxart.scan(directory, only={r["uuid"] for r, _ in rows})
        except Exception:
            log.warning("box art scan", exc_info=True)
    return len(rows)


def _scrape_into(rows, tags, opts=None, source: str = "tmdb", task=None, tab: str = "library") -> None:
    """Fill rows from TMDB / OMDb, or AniList for an anime folder. opts: which parts this folder wants
    (database.SCRAPE_PARTS); None = all."""
    opts = {k for k, _ in db.SCRAPE_PARTS} if opts is None else opts
    keys = scraper.api_keys()
    if not opts or (source == "tpdb" and not keys["tpdb"]) or (source == "tmdb" and not (keys["tmdb"] or keys["omdb"])):
        return  # nothing to ask; do not mark files as failed
    todo = [(r, p) for r, p in rows if not db.is_failed(db.file_hash(r["file_path"]))]
    if not todo:
        return
    task = task or progress.Task("")             # a caller without a progress pill: report to nobody
    task.update(label=f"Looking up titles \u00B7 {tab}", done=0, total=0, detail="")
    if source == "tpdb":            # by file: its name and its hash
        answers = _adult_many([r["file_path"] for r, _ in todo], lambda p: tpdb.lookup(p, keys["tpdb"]), task)
    elif source == "r18":           # by file: the code in its name
        answers = _adult_many([r["file_path"] for r, _ in todo], r18.lookup, task)
    else:
        answers = asyncio.run(scraper.scrape_many([(r["media_type"], p) for r, p in todo], keys, source, task=task))
    answers = [_local(r["file_path"], h) for (r, _), h in zip(todo, answers)]
    task.update(label=f"Downloading artwork \u00B7 {tab}", done=0, total=len(todo), detail="")
    gallery_done = set()
    images, missed, cast_done = {}, [], set()
    nfo_sets = {}                       # box sets this scan makes from .nfo files, before they are saved
    for (row, parsed), hit in zip(todo, answers):
        task.step(detail=parsed.title)
        if isinstance(hit, Exception):
            log.warning("scrape skipped for %s: %s", parsed.title, hit)
        elif hit is None:
            missed.append(db.file_hash(row["file_path"]))
        else:
            from utils import anilist
            ova = anilist.is_adult_ova(hit)
            if ova:                     # each episode is its own film in a box set: "Title #2", its own cover
                row["media_type"] = "movie"
                row["collection_id"], row["collection_name"] = anilist.ova_set_id(hit), hit["title"]
            if "titles" in opts:
                row["title"] = hit["title"] + (f" #{parsed.episode}" if ova and parsed.episode is not None
                                               else f" S{parsed.season or 1:02d}E{parsed.episode:02d}"
                                               if row["media_type"] == "show" else "")
                row["release_date"] = hit["release_date"] or row["release_date"]
            if "titles" in opts:
                row["original_title"], row["romaji_title"] = hit.get("original_title"), hit.get("romaji_title")
                row["alt_titles"] = hit.get("alt_titles")
            if "certification" in opts:
                row["certification"] = hit.get("certification")
            if "synopsis" in opts:
                row["synopsis"] = hit["synopsis"]
            row["tmdb_id"] = hit.get("tmdb_id")
            row["anilist_id"] = hit.get("anilist_id")
            row["tpdb_id"] = hit.get("tpdb_id")
            if "gallery" in opts and hit.get("banner_url"):
                scraper.save_banner(row, hit["banner_url"])
            if "gallery" in opts and hit.get("collection_id") and hit.get("collection_banner_url"):
                scraper.save_banner(scraper.collection_item(hit["collection_id"]), hit["collection_banner_url"])
            if "gallery" in opts and (hit.get("gallery_urls") or hit.get("mal_id")):
                owner = db.cast_owner(row)
                if owner not in gallery_done:            # a series' episodes share one Gallery
                    gallery_done.add(owner)
                    scraper.save_gallery(row, anilist.gallery_urls(hit) if hit.get("anilist_id") else hit["gallery_urls"])
            if "score" in opts:
                row["score"] = hit.get("score")
            if "sets" in opts and not ova:
                row["collection_id"], row["collection_name"] = hit.get("collection_id"), hit.get("collection_name")
                if hit.get("collection_id") and hit.get("collection_poster_url") and "poster" in opts:
                    scraper.save_collection_poster(hit["collection_id"], hit["collection_poster_url"], images)
            if hit.get("_nfo_set") and not row.get("collection_id") and row["media_type"] == "movie":
                row["collection_id"], row["collection_name"] = db.set_named(hit["_nfo_set"], nfo_sets)   # its .nfo's <set>
            if ova and hit.get("poster_url") and "poster" in opts:
                scraper.save_collection_poster(row["collection_id"], hit["poster_url"], images)
            if "genres" in opts:
                tags.extend((row["uuid"], f"genre:{g}") for g in hit["genres"])
            tags.extend((row["uuid"], t) for t in hit.get("_nfo_tags") or [])
            tags.extend((row["uuid"], f"studio:{st}") for st in hit.get("studios") or [])   # AniList: who made it
            if "cast" in opts and hit.get("cast"):
                owner = db.cast_owner(row)
                if owner not in cast_done:      # a series' episodes share one cast list
                    cast_done.add(owner)
                    db.set_cast(owner, hit["cast"])
                    if "photos" in opts:
                        scraper.save_person_photos(hit["cast"])
            if hit["poster_url"] and "poster" in opts:
                try:
                    img = images.get(hit["poster_url"]) or images.setdefault(
                        hit["poster_url"], scraper.fetch_image(hit["poster_url"]))
                    scraper.save_webp(img, scraper.poster_path(row))
                except Exception:
                    log.warning("poster failed for %s", row["title"], exc_info=True)
            if hit.get("disc_url") and "disc" in opts:
                try:
                    scraper.save_webp(scraper.fetch_image(hit["disc_url"]), scraper.disc_path(row), box=(500, 500))
                except Exception:
                    log.warning("disc art failed for %s", row["title"], exc_info=True)
    if missed:
        db.mark_failed(missed)


ADULT = ("tpdb", "r18")             # sources that match file by file (database.SOURCES)


def _adult_many(paths: list[str], lookup, task=None) -> list:
    """ThePornDB or r18.dev answers for files (a hit, None, or the error), a few at a time."""
    from concurrent.futures import ThreadPoolExecutor
    if task is not None:
        task.update(done=0, total=len(paths))

    def one(p):
        try:
            return lookup(p)
        except (tpdb.TPDBError, scraper.ScrapeError) as e:
            return e
        finally:
            if task is not None:
                task.step(detail=Path(p).name)
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(one, paths))


def _local(path: str, hit, english: bool = True):
    """An online answer finished on this PC: the .nfo beside the video laid over it (its description wins; no
    online answer and the .nfo is the title's details), then a Japanese description put into English (english:
    only when the description is going to be used, so no title is sent to a translator for nothing)."""
    if isinstance(hit, Exception):
        n = nfo.read(path)
        if not (n and n["title"]):
            return hit
        hit = None
    else:
        n = nfo.read(path)
    hit = nfo.overlay(hit, n)
    return translate.english_text(hit) if english else hit


def adult_hit(item: dict, source: str, keys: dict) -> dict | None:
    """The adult database's entry for a title: by the id it is linked to, else by its file."""
    ident = item.get("tpdb_id") or ""
    if ident.startswith(r18.PREFIX):
        return r18.details(ident)
    if ident:
        return tpdb.details(ident, keys["tpdb"])
    return r18.lookup(item["file_path"]) if source == "r18" else tpdb.lookup(item["file_path"], keys["tpdb"])


def retitle_dated() -> int:
    """Once after updating to 1.5.7: titles of files whose names start with a date ("25.07 Name") were cut to the
    year, or read the month as an episode ("25 S01E07"). Each is titled again from its name, but only while its
    title is still exactly what the old reading gave: one you renamed is left alone. Returns titles changed."""
    changed = 0
    adult = {d["id"] for d in db.list_directories() if (d.get("source") or "tmdb") in ADULT}
    with db._tx() as c:
        for r in c.execute("SELECT uuid, file_path, title, media_type, parent_directory_id FROM media_items "
                           "WHERE media_type IN ('clip', 'movie', 'show')").fetchall():
            fp = r["file_path"]
            if r["parent_directory_id"] in adult or not scraper._DATED.match(Path(fp).stem):
                continue
            fallback = Path(fp).parent.name
            old, new = scraper._clean(fp, fallback), scraper.clean_name(fp, fallback)
            if old == new:
                continue
            was = old.title + (f" S{old.season or 1:02d}E{old.episode:02d}" if r["media_type"] == "show" and old.episode is not None else "")
            if r["title"] != was:
                continue
            kind = r["media_type"]
            if kind == "show" and new.episode is None:
                kind = "movie"                          # the month was taken for an episode: it is a film
            title = new.title + (f" S{new.season or 1:02d}E{new.episode:02d}" if kind == "show" else "")
            c.execute("UPDATE media_items SET title=?, media_type=? WHERE uuid=?", (title, kind, r["uuid"]))
            changed += 1
    if changed:
        log.info("titled %d dated file names again", changed)
    return changed


def read_file_tags(wait=lambda: None, stopped=lambda: False) -> int:
    """Titles added before subtitles were read: read the HDR kind, the tags and the subtitle tracks saved inside each file, once. In the background, newest
    first; wait() holds it while something plays. Files on a drive that is not there are read another time."""
    todo = [r for r in db.unread_files() if os.path.isfile(r["file_path"])]
    hp = _headless() if todo else None
    if not hp:
        return 0
    done = []
    try:
        with progress.task("Reading what your videos say about themselves", total=len(todo)) as t:
            for r in todo:
                wait()
                if stopped():
                    break
                t.step(detail=Path(r["file_path"]).name)
                done.append((media_probe.probe(r["file_path"], hp)["file_tags"] or '{"subs": null}', r["uuid"]))   # null: unreadable, not asked again
                if len(done) % 25 == 0:
                    db.set_file_tags(done[-25:])
    finally:
        hp.close()
        db.set_file_tags(done)
    if done and not stopped():
        tagrules.retag_all()
    return len(done)


def retag(directory: dict) -> int:
    """Computed tags (folder and file names, age rating, your rules) worked out again for every title in a folder.
    Only "auto:" tags change; yours stay. Returns titles tagged."""
    return tagrules.retag_all([directory])


def _ova_to_set(items: list[dict], hit: dict, owner: str) -> bool:
    """An adult OVA indexed as a series before 1.0.6: make each episode a film of one box set ("Title #2")."""
    from utils import anilist
    if not anilist.is_adult_ova(hit):
        return False
    cid, name = anilist.ova_set_id(hit), hit["title"]
    cast = db.get_cast(owner)
    with db._tx() as c:
        for it in items:
            m = re.search(r"E(\d+)\s*$", it["title"])
            title = f"{name} #{int(m[1])}" if m else name
            c.execute("UPDATE media_items SET media_type='movie', title=?, collection_id=?, collection_name=?, anilist_id=? "
                      "WHERE uuid=?", (title, cid, name, hit["anilist_id"], it["uuid"]))
    for it in items:                       # films keep their own cast list (a series kept one per folder)
        if cast:
            db.set_cast(it["uuid"], [{"id": p["person_id"], "name": p["name"], "role": p["role"]} for p in cast])
    if hit.get("poster_url"):
        try:
            scraper.save_collection_poster(cid, hit["poster_url"])
        except Exception:
            log.warning("box set cover failed for %s", name, exc_info=True)
    set_banner(cid, hit)
    return True


def set_banner(cid: int, hit: dict, force: bool = False) -> bool:
    """A box set's banner: the best-rated TMDB backdrop of the series (found by its English, romaji or original
    name when it was scraped from AniList), else AniList's own banner."""
    item = scraper.collection_item(cid)
    if scraper.banner_path(item).exists() and not force:
        return True
    key = scraper.api_keys().get("tmdb")
    url = hit.get("collection_banner_url") or hit.get("banner_url")
    if not url and key and hit.get("anilist_id"):
        titles = [hit.get("title")]
        try:
            from utils import alttitles
            alts = alttitles.loads(hit.get("alt_titles"))
            titles += alts["english"] + alts["romanized"] + alts["native"]
        except Exception:
            pass
        url = scraper.tmdb_banner_for(titles + [hit.get("romaji_title"), hit.get("original_title")],
                                      (hit.get("release_date") or "")[:4] or None, key)
    url = url or next(iter(hit.get("gallery_urls") or []), None)       # AniList's banner
    return scraper.save_banner(item, url, force)


def convert_ova_series(directory: dict) -> int:
    """For an AniList folder: every series that AniList says is an adult OVA becomes a box set (one AniList
    question per series, nothing else is fetched). Runs once after updating to 1.0.7. Returns series converted."""
    if (directory.get("source") or "tmdb") != "anilist":
        return 0
    groups: dict[str, list[dict]] = {}
    for it in db.list_media(directory["id"]):
        if it["media_type"] == "show" and it.get("anilist_id"):
            groups.setdefault(db.cast_owner(it), []).append(it)
    done = 0
    if not groups:
        return 0
    with progress.task(f"Checking OVAs \u00B7 {directory.get('tab_name') or 'library'}", total=len(groups)) as t:
        for owner, items in groups.items():
            t.step(detail=db.series_title(items[0]["title"]))
            done += _ova_one(owner, items)
    return done


def _ova_one(owner, items) -> int:
    from utils import anilist
    try:
        hit = anilist.details(items[0]["anilist_id"])
    except Exception as e:        # offline, rate limited: the next start tries again
        log.warning("OVA check skipped for %s: %s", items[0]["title"], e)
        raise
    if _ova_to_set(items, hit, owner):
        db.set_tag_group([i["uuid"] for i in items], "studio:", hit.get("studios") or [])
        return 1
    return 0


def fetch_set_banners(directory: dict) -> int:
    """Banners for this folder's box sets that have none (one TMDB lookup each; AniList sets are looked up by name).
    Returns how many were added."""
    done, seen, todo = 0, set(), []
    for it in db.list_media(directory["id"]):
        cid = it.get("collection_id")
        if cid is None or cid < 0 or cid in seen:        # your own sets keep what you give them
            continue
        seen.add(cid)
        if not scraper.banner_path(scraper.collection_item(cid)).exists():
            todo.append((cid, it))
    if not todo:
        return 0
    with progress.task(f"Box set banners \u00B7 {directory.get('tab_name') or 'library'}", total=len(todo)) as t:
        for cid, it in todo:
            t.step(detail=it.get("collection_name") or "")
            done += _set_banner_one(cid, it)
    return done


def _set_banner_one(cid, it) -> int:
    from utils import anilist
    try:
        if cid >= anilist.OVA_SET_OFFSET and it.get("anilist_id"):
            hit = anilist.details(it["anilist_id"])
        elif it.get("tmdb_id") and scraper.api_keys().get("tmdb"):
            hit = scraper.tmdb_details("movie", it["tmdb_id"], scraper.api_keys()["tmdb"])
        else:
            return 0
    except Exception as e:
        log.warning("box set banner skipped for %s: %s", it.get("collection_name"), e)
        return 0
    return int(bool(set_banner(cid, hit)))


def fetch_missing(directory: dict, redo_images: bool = False, only: set | None = None) -> int:
    """Fill gaps for titles already in a folder, by what the folder scrapes: cast and photos, cover, disc art,
    box set, genres, synopsis. Titles, and anything you set yourself, are never touched. Returns titles updated."""
    opts = db.scrape_opts(directory)
    keys = scraper.api_keys()
    source = directory.get("source") or "tmdb"
    anime = source == "anilist"
    found = 0
    if "poster" in opts and not redo_images:         # box art beside the files: needs no key and no network
        try:
            found = boxart.scan(directory, only)
        except Exception:
            log.warning("box art scan", exc_info=True)
    if not opts or (source == "tmdb" and not keys["tmdb"]) or (source == "tpdb" and not keys["tpdb"]):
        return found
    groups: dict[str, list[dict]] = {}          # one lookup per film, and per series
    for it in db.list_media(directory["id"]):
        if it["media_type"] != "clip" and (only is None or it["uuid"] in only):     # only: just the selected titles
            groups.setdefault(db.cast_owner(it), []).append(it)
    updated = 0
    tab = directory.get("tab_name") or "library"
    t = progress.Task(f"{'Downloading images again' if redo_images else 'Fetching missing details'} \u00B7 {tab}", len(groups))
    t._send(force=True)
    try:
        updated = _fetch_groups(directory, groups, opts, keys, anime, redo_images, t, adult=source if source in ADULT else None)
    except BaseException:
        t.finish(ok=False)
        raise
    t.finish()
    if updated:
        tagrules.retag_all([directory])     # new age ratings and titles can change computed tags
    if "nfo" in opts and not redo_images:   # Save .nfo files: a film that has none gets one, with what it has now
        nfo.write_many([i for i in (db.get_media(it["uuid"]) for g in groups.values() for it in g) if i])
    return updated + found


def _fetch_groups(directory, groups, opts, keys, anime, redo_images, t, adult: str | None = None) -> int:
    updated = 0
    for owner, items in groups.items():
        t.step(detail=items[0]["title"])
        first = items[0]
        kind = first["media_type"]
        tags = set(db.tags_for(first["uuid"]))
        need = {
            "cast": "cast" in opts and not db.get_cast(owner),
            "photos": "photos" in opts and any(p["person_id"] and not scraper.person_photo_path(p["person_id"]).exists()
                                               for p in db.get_cast(owner)),
            "poster": "poster" in opts and not all(scraper.cover_path(i).exists() for i in items),
            "disc": "disc" in opts and kind == "movie" and not scraper.disc_art(first),
            "sets": "sets" in opts and kind == "movie" and first.get("collection_id") is None,
            # anime: AniList's tags became genres in 1.0.6, so a lone genre ("Hentai") is filled out too
            "genres": "genres" in opts and sum(t.startswith("genre:") for t in tags) < (2 if anime else 1),
            "studio": (anime or adult) and not any(t.startswith("studio:") for t in tags),
            "alt": "titles" in opts and not first.get("alt_titles"),
            "synopsis": "synopsis" in opts and not first.get("synopsis"),
            "score": "score" in opts and first.get("score") is None,
            "certification": "certification" in opts and not first.get("certification"),
            "gallery": "gallery" in opts and not scraper.gallery_images(first),
            "ova": anime and kind == "show",     # an adult OVA kept as a series: becomes a box set
        }
        if "photos" in opts and need["cast"]:
            need["photos"] = True
        if redo_images:          # a new image resolution: scraped covers and Gallery again (yours are kept)
            matched = bool(first.get("tmdb_id") or first.get("anilist_id") or first.get("tpdb_id"))
            need = {k: False for k in need}
            need["poster"] = "poster" in opts and matched and not all(scraper.custom_front_path(i).exists() for i in items)
            need["gallery"] = "gallery" in opts and matched and not any(p.name.startswith("c-") for p in scraper.gallery_images(first))
        if not any(need.values()):
            continue
        title = db.series_title(first["title"]) if kind == "show" else first["title"]
        year = (first.get("release_date") or "")[:4] or None
        hit, tid = None, None
        try:
            if adult:
                hit = adult_hit(first, adult, keys)
            elif anime:
                from utils import anilist
                hit = anilist.details(first["anilist_id"]) if first.get("anilist_id") else anilist.lookup(title, year)
            else:
                tid = first.get("tmdb_id")
                if not tid and keys["tmdb"]:
                    found = scraper._tmdb(kind, scraper.Parsed(title, year, None, None), keys["tmdb"])
                    tid = found and found.get("tmdb_id")
                if tid:
                    hit = scraper.tmdb_details(kind, tid, keys["tmdb"])
        except Exception as e:   # ScrapeError, AniListError, offline
            log.warning("fetch missing skipped %s: %s", first["title"], e)
        hit = _local(first["file_path"], hit, english=need["synopsis"])     # its .nfo; English only when wanted
        if not hit:
            continue
        uids = [i["uuid"] for i in items]
        with db._tx() as c:
            if tid:
                c.executemany("UPDATE media_items SET tmdb_id=? WHERE uuid=? AND tmdb_id IS NULL", [(tid, u) for u in uids])
            if hit.get("anilist_id"):
                c.executemany("UPDATE media_items SET anilist_id=? WHERE uuid=? AND anilist_id IS NULL", [(hit["anilist_id"], u) for u in uids])
            if hit.get("tpdb_id"):
                c.executemany("UPDATE media_items SET tpdb_id=? WHERE uuid=? AND tpdb_id IS NULL", [(hit["tpdb_id"], u) for u in uids])
            if need["synopsis"] and hit.get("synopsis"):
                c.executemany("UPDATE media_items SET synopsis=? WHERE uuid=? AND (synopsis IS NULL OR synopsis='')",
                              [(hit["synopsis"], u) for u in uids])
        if need["genres"] and hit.get("genres"):
            db.set_tag_group(uids, "genre:", hit["genres"])
        if need["studio"] and hit.get("studios"):
            db.set_tag_group(uids, "studio:", hit["studios"])
        if need["score"] and hit.get("score") is not None:
            db.set_score(uids, hit["score"])
        db.set_scraped(uids, certification=hit.get("certification") if "certification" in opts else None,
                       original_title=hit.get("original_title") if "titles" in opts else None,
                       romaji_title=hit.get("romaji_title") if "titles" in opts else None,
                       alt_titles=hit.get("alt_titles") if "titles" in opts else None)
        if kind == "movie" and first.get("collection_id") is None and hit.get("_nfo_set") and not hit.get("collection_id"):
            db.add_to_set(uids, *db.set_named(hit["_nfo_set"]))                   # its .nfo's <set>
        elif need["sets"] and hit.get("collection_id"):
            db.add_to_set(uids, hit["collection_id"], hit["collection_name"])
            if hit.get("collection_poster_url"):
                scraper.save_collection_poster(hit["collection_id"], hit["collection_poster_url"])
        cast = hit.get("cast") or []
        if need["cast"] and cast:
            db.set_cast(owner, cast)
        if need["photos"] and cast:
            scraper.save_person_photos(cast)
        if need["poster"] and hit.get("poster_url"):
            try:
                img = scraper.fetch_image(hit["poster_url"])
                for i in items:
                    if redo_images and not scraper.custom_front_path(i).exists() or not scraper.cover_path(i).exists():
                        scraper.save_webp(img, scraper.poster_path(i))
            except Exception:
                log.warning("poster failed for %s", first["title"], exc_info=True)
        if redo_images and first.get("collection_id") is not None and hit.get("collection_poster_url") \
                and not scraper.custom_front_path(scraper.collection_item(first["collection_id"])).exists():
            scraper.save_collection_poster(first["collection_id"], hit["collection_poster_url"], force=True)
        if "gallery" in opts and hit.get("banner_url") and not scraper.banner_path(first).exists():
            scraper.save_banner(first, hit["banner_url"])
        if "gallery" in opts and first.get("collection_id") is not None and first["collection_id"] > 0:
            set_banner(first["collection_id"], hit)
        if need["gallery"] and (hit.get("gallery_urls") or hit.get("mal_id")):
            from utils import anilist
            scraper.save_gallery(first, anilist.gallery_urls(hit) if hit.get("anilist_id") else hit["gallery_urls"], replace=redo_images)
        if need["disc"] and tid:
            url = scraper.disc_url(tid, keys.get("fanart", ""))
            if url:
                try:
                    scraper.save_webp(scraper.fetch_image(url), scraper.disc_path(first), box=(500, 500))
                except Exception:
                    log.warning("disc art failed for %s", first["title"], exc_info=True)
        if anime and kind == "show":
            _ova_to_set(items, hit, owner)          # an adult OVA kept as a series becomes a box set
        updated += 1
    return updated


def scan_directory(directory: dict) -> int:
    root = directory["folder_path"]
    if not os.path.isdir(root):
        return 0  # drive unplugged: keep the library entries
    skip = db.excluded_prefixes().get(directory["id"], [])
    found = {db.norm(p) for p in scan_paths(root, set(skip))}
    # Prune only when something was found: an empty result usually means a share that did not mount. Titles in a
    # subfolder you left out are kept (hidden), so their tags and history are there if you tick it again.
    gone = {p for p in db.known_paths(directory["id"]) - found if not any(p.startswith(x) for x in skip)} if found else set()
    if gone:
        db.remove_under(gone)
    return index_paths(directory, found)


# ------------------------------------------------------------------ watcher

def read_nfos(directory: dict, paths) -> int:
    """.nfo files that changed on disk, read into their titles (a folder with Save .nfo files ticked). MediaVault's
    own writes are skipped, so its edits do not come back round. Returns how many titles changed."""
    if "nfo" not in db.scrape_opts(directory):
        return 0
    n_done = 0
    for p in paths:
        if nfo.ours(p) or not os.path.isfile(p):
            continue
        for video in nfo.videos_for(p):
            item = db.get_media(db.file_id(db.norm(video)))
            if not item or item["parent_directory_id"] != directory["id"]:
                continue
            n = nfo.read(video)
            if n:
                nfo.apply([item["uuid"]], n)
                n_done += 1
                log.info("read %s", os.path.basename(p))
    return n_done


class _Handler(FileSystemEventHandler):
    def __init__(self, watcher, dir_id):
        self.w, self.dir_id = watcher, dir_id

    def _add(self, path, is_dir):
        if scraper.ASSET_DIR in Path(path).parts:  # our own poster writes must not trigger a rescan
            return
        if db.is_excluded(self.dir_id, path):     # a subfolder you left out (the folder's Configure window)
            return
        if is_dir:
            self.w.queue(self.dir_id, scan=[path])
        elif is_video(path):
            self.w.queue(self.dir_id, add=[path])
        elif path.lower().endswith(".nfo"):        # an .nfo you made or edited: read when the folder syncs them
            self.w.queue(self.dir_id, nfos=[path])

    def on_created(self, e):
        self._add(e.src_path, e.is_directory)

    def on_modified(self, e):  # a file that is still being copied keeps firing this, which resets the timer
        if not e.is_directory:
            self._add(e.src_path, False)

    def on_moved(self, e):
        if scraper.ASSET_DIR not in Path(e.src_path).parts:
            self.w.queue(self.dir_id, delete=[e.src_path])
        self._add(e.dest_path, e.is_directory)

    def on_deleted(self, e):
        if scraper.ASSET_DIR not in Path(e.src_path).parts:
            self.w.queue(self.dir_id, delete=[e.src_path])


class Watcher:
    """on_change(set_of_directory_ids) runs after each batch; the UI uses it to refresh tabs."""

    def __init__(self, on_change, quiet: float = QUIET):
        self.on_change, self.quiet = on_change, quiet
        self._obs = Observer()
        self._watches = {}
        self._pending = {}
        self._lock = threading.Lock()
        self._run = threading.Lock()
        self._timer = None

    def start(self):
        self._obs.start()

    def stop(self):
        with self._lock:
            if self._timer:
                self._timer.cancel()
        self._obs.stop()

    def watch(self, directory: dict):
        if directory["id"] in self._watches or not os.path.isdir(directory["folder_path"]):
            return
        self._watches[directory["id"]] = self._obs.schedule(
            _Handler(self, directory["id"]), directory["folder_path"], recursive=True)

    def unwatch(self, dir_id: int):
        if w := self._watches.pop(dir_id, None):
            self._obs.unschedule(w)

    def queue(self, dir_id, add=(), delete=(), scan=(), nfos=()):
        with self._lock:
            q = self._pending.setdefault(dir_id, {"add": set(), "delete": set(), "scan": set(), "nfos": set()})
            q["add"].update(add)
            q["delete"].update(delete)
            q["scan"].update(scan)
            q["nfos"].update(nfos)
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(self.quiet, self._flush)
            self._timer.daemon = True
            self._timer.start()

    def _flush(self):
        with self._run:  # a second flush waits for the first; events keep queueing meanwhile
            with self._lock:
                batch, self._pending = self._pending, {}
            changed = set()
            for dir_id, q in batch.items():
                try:
                    directory = db.get_directory(dir_id)
                    if not directory:
                        continue
                    if q["delete"]:
                        db.remove_under(q["delete"])
                    paths = set(q["add"])
                    for folder in q["scan"]:
                        paths.update(scan_paths(folder))
                    index_paths(directory, paths)
                    if q["nfos"] and read_nfos(directory, q["nfos"]):
                        changed.add(dir_id)
                    changed.add(dir_id)
                except Exception:
                    log.exception("batch failed for directory %s", dir_id)
            if changed:
                self.on_change(changed)
