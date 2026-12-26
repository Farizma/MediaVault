"""SQLite interface for MediaVault.

One connection per thread (SQLite connections are not shared across threads),
WAL mode so the UI can read while the watcher writes.
"""
import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
import uuid
import zlib
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB_NAME = "media_vault.db"
PROFILE = "default"

# The six tables are the spec schema. Additions: `intro_marks` (skip-intro bookmarks), `credit_marks`
# (where the credits start), `ignored_issues` (Library health items hidden for good), `settings`,
# `watch_log` (real watched seconds per day for analytics) and media_items.frame_rate (spec lists
# frame rate as a read-only field but its CREATE TABLE has no column).
SCHEMA = """
CREATE TABLE IF NOT EXISTS scanned_directories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    folder_path TEXT UNIQUE NOT NULL,
    tab_name TEXT NOT NULL,
    should_scrape INTEGER DEFAULT 1,
    scrape_opts TEXT DEFAULT '',         -- what to scrape (comma list of SCRAPE_PARTS); '' = everything
    sort_order INTEGER DEFAULT 0,        -- tab order (drag the tabs, or Settings > Library)
    source TEXT DEFAULT 'tmdb'           -- where details come from: 'tmdb' (films and series), 'anilist' (anime), 'tpdb' (adult)
);
CREATE TABLE IF NOT EXISTS media_items (
    uuid TEXT PRIMARY KEY,
    file_path TEXT UNIQUE NOT NULL,
    parent_directory_id INTEGER,
    title TEXT NOT NULL,
    media_type TEXT CHECK(media_type IN ('movie', 'show', 'clip')) NOT NULL,
    release_date TEXT,
    synopsis TEXT,
    duration INTEGER,
    resolution TEXT,
    codec TEXT,
    container TEXT,
    audio_layout TEXT,
    frame_rate REAL,
    added_at TEXT,                      -- when MediaVault first saw the file ("recently added")
    tmdb_id INTEGER,
    collection_id INTEGER,              -- TMDB collection (box set) the film belongs to
    collection_name TEXT,
    score REAL,                         -- scraped audience rating, 0-10 (TMDB vote average / IMDb / AniList)
    certification TEXT,                 -- age rating: PG, PG-13, R, TV-MA ... (US, from TMDB / OMDb)
    original_title TEXT,                -- the title in its own language and alphabet (TMDB original title, AniList native)
    romaji_title TEXT,                  -- anime: the title in Latin letters (AniList romaji)
    alt_titles TEXT,                    -- JSON: other titles grouped english / romanized / native / other
    anilist_id INTEGER,
    file_tags TEXT,                     -- JSON read from the file: {"hdr": "HDR10", "tags": [genres, people ... saved in it]}; NULL = not read yet
    tpdb_id TEXT,                       -- the adult database's id: ThePornDB "scenes:<id>" / "movies:<id>" / "jav:<id>", r18.dev "r18:<content id>"
    FOREIGN KEY(parent_directory_id) REFERENCES scanned_directories(id)
);
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    media_uuid TEXT,
    tag_name TEXT NOT NULL,
    FOREIGN KEY(media_uuid) REFERENCES media_items(uuid) ON DELETE CASCADE
);
-- tags a person took off a title: scans, scrapes and rules do not put them back (adding one by hand does)
CREATE TABLE IF NOT EXISTS removed_tags (
    media_uuid TEXT,
    tag_name TEXT COLLATE NOCASE,
    PRIMARY KEY(media_uuid, tag_name),
    FOREIGN KEY(media_uuid) REFERENCES media_items(uuid) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS custom_notes (
    media_uuid TEXT PRIMARY KEY,
    notes_text TEXT,
    last_edited TEXT,
    FOREIGN KEY(media_uuid) REFERENCES media_items(uuid) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS watch_history (
    media_uuid TEXT PRIMARY KEY,
    profile_id TEXT NOT NULL,
    last_position INTEGER DEFAULT 0,
    last_watched TEXT NOT NULL,
    is_completed INTEGER DEFAULT 0,
    FOREIGN KEY(media_uuid) REFERENCES media_items(uuid) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS failed_scrapes (
    file_hash TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS watch_log (
    media_uuid TEXT NOT NULL,
    day TEXT NOT NULL,
    seconds REAL NOT NULL,
    PRIMARY KEY (media_uuid, day),
    FOREIGN KEY(media_uuid) REFERENCES media_items(uuid) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS intro_marks (
    show_key TEXT PRIMARY KEY,
    start_sec REAL NOT NULL,
    end_sec REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS credit_marks (
    show_key TEXT PRIMARY KEY,          -- a series folder, or a single file
    left_sec REAL NOT NULL              -- credits start this many seconds before the end
);
CREATE TABLE IF NOT EXISTS ignored_issues (
    kind TEXT NOT NULL,                 -- duplicate | missing_episode | missing_art
    issue_key TEXT NOT NULL,
    PRIMARY KEY (kind, issue_key)
);
CREATE TABLE IF NOT EXISTS cast_members (
    owner TEXT NOT NULL,                -- a film's uuid, or 'show:<folder>' for a series
    ord INTEGER NOT NULL,
    person_id INTEGER,
    name TEXT NOT NULL,
    role TEXT,
    PRIMARY KEY (owner, ord)
);
CREATE TABLE IF NOT EXISTS person_alias (     -- an actor linked to another id (Fix actor): from_id now means to_id
    from_id INTEGER PRIMARY KEY,
    to_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS person_info (      -- actor pages: what their site says (JSON), fetched once a month
    person_id INTEGER PRIMARY KEY,
    data TEXT NOT NULL,
    fetched TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS custom_people (    -- actors you added yourself (their photo: data_dir/people/<id>.webp)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE
);
CREATE TABLE IF NOT EXISTS collection_info (
    collection_id INTEGER PRIMARY KEY,  -- a box set's own page: what you wrote about the set as a whole
    synopsis TEXT
);
CREATE TABLE IF NOT EXISTS marks (
    key TEXT NOT NULL,                  -- a card: a file's uuid, 'show:<folder>' or 'set:<id>'
    kind TEXT NOT NULL,                 -- favourite | watchlist
    PRIMARY KEY (key, kind)
);
CREATE TABLE IF NOT EXISTS episode_gaps (
    folder TEXT NOT NULL,               -- a series folder: episodes the guide lists that are not on disk
    season INTEGER NOT NULL,
    number INTEGER NOT NULL,
    name TEXT,
    PRIMARY KEY (folder, season, number)
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE INDEX IF NOT EXISTS idx_media_parent ON media_items(parent_directory_id);
CREATE INDEX IF NOT EXISTS idx_tags_media ON tags(media_uuid);
"""

# Columns of media_items that the user may edit. Everything else is read-only
# (taken from the container headers) and is never touched by update_media().
EDITABLE = ("title", "synopsis", "release_date")
_TECH = ("duration", "resolution", "codec", "container", "audio_layout", "frame_rate", "file_tags")
_COLS = ("uuid", "file_path", "parent_directory_id", "title", "media_type",
         "release_date", "synopsis", "tmdb_id", "collection_id", "collection_name", "score", "anilist_id", "tpdb_id",
         "certification", "original_title", "romaji_title", "alt_titles") + _TECH

_local = threading.local()


# ---------------------------------------------------------------- paths / ids

_made_dirs: dict[str, Path] = {}


def data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    path = _made_dirs.get(base)
    if path is None:                   # made once: this is called for every picture of every card
        path = Path(base) / "MediaVault"
        path.mkdir(parents=True, exist_ok=True)
        _made_dirs[base] = path
    return path


def db_path() -> Path:
    return data_dir() / DB_NAME


def db_exists() -> bool:
    """Set up already: the file has its tables (1.4.0-1.4.7 could leave an empty one behind on a first start)."""
    if not db_path().exists():
        return False
    return conn().execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'").fetchone() is not None


def norm(path) -> str:
    return os.path.normpath(os.path.abspath(path))


def file_id(path) -> str:
    # uuid5, not uuid4: the id must be the same after every rescan so tags,
    # notes and history stay attached to the file.
    return str(uuid.uuid5(uuid.NAMESPACE_URL, os.path.normcase(norm(path))))


def file_hash(path) -> str:
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    return hashlib.sha1(f"{os.path.normcase(norm(path))}|{size}".encode()).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- connection

def conn() -> sqlite3.Connection:
    c = getattr(_local, "conn", None)
    if c is None:
        c = sqlite3.connect(db_path(), timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL;")
        c.execute("PRAGMA foreign_keys=ON;")
        c.execute("PRAGMA busy_timeout=5000;")
        _local.conn = c
    return c


def close_thread_connection() -> None:
    c = getattr(_local, "conn", None)
    if c is not None:
        c.close()
        _local.conn = None


@contextmanager
def _tx():
    c = conn()
    with c:  # commit on success, rollback on error
        yield c


def init_db() -> None:
    c = conn()
    c.executescript(SCHEMA)
    cols = {r["name"] for r in c.execute("PRAGMA table_info(media_items)")}
    if "frame_rate" not in cols:
        c.execute("ALTER TABLE media_items ADD COLUMN frame_rate REAL")  # database from an older build
    if "added_at" not in cols:
        c.execute("ALTER TABLE media_items ADD COLUMN added_at TEXT")    # older rows: left empty (sort last)
    dir_cols = {r["name"] for r in c.execute("PRAGMA table_info(scanned_directories)")}
    if "scrape_opts" not in dir_cols:
        c.execute("ALTER TABLE scanned_directories ADD COLUMN scrape_opts TEXT DEFAULT ''")
    if "source" not in dir_cols:
        c.execute("ALTER TABLE scanned_directories ADD COLUMN source TEXT DEFAULT 'tmdb'")
    if "sort_order" not in dir_cols:
        c.execute("ALTER TABLE scanned_directories ADD COLUMN sort_order INTEGER DEFAULT 0")
        c.execute("UPDATE scanned_directories SET sort_order = id")   # keep the order they were added in
    for col, kind in (("tmdb_id", "INTEGER"), ("collection_id", "INTEGER"), ("collection_name", "TEXT"), ("score", "REAL"), ("anilist_id", "INTEGER"),
                      ("certification", "TEXT"), ("original_title", "TEXT"), ("romaji_title", "TEXT"),
                      ("alt_titles", "TEXT"), ("tpdb_id", "TEXT"), ("episode_title", "TEXT"), ("episode_synopsis", "TEXT"), ("score_source", "TEXT"), ("file_tags", "TEXT")):
        if col not in cols:
            c.execute(f"ALTER TABLE media_items ADD COLUMN {col} {kind}")
    # person ids wrapped negative by 1.5.0-1.5.3 (a 32-bit int in the actor pages): back to their real ids
    _unwrap_person_ids(c)
    # cast lists left behind by titles that are gone (a moved or renamed file gets a new id): they made counts wrong
    gone = c.execute("DELETE FROM cast_members WHERE owner NOT LIKE 'show:%' AND owner NOT IN (SELECT uuid FROM media_items)").rowcount
    if gone:
        logging.getLogger(__name__).info("cleared %d cast entries of titles no longer in the library", gone)
    # OMDb dates saved as written ("04 Jun 2004") before 1.5.0: ISO, so the year reads right
    from datetime import datetime
    for uid, d in c.execute("SELECT uuid, release_date FROM media_items WHERE release_date GLOB "
                            "'[0-9][0-9] [A-Z][a-z][a-z] [0-9][0-9][0-9][0-9]'").fetchall():
        try:
            c.execute("UPDATE media_items SET release_date=? WHERE uuid=?", (datetime.strptime(d, "%d %b %Y").date().isoformat(), uid))
        except ValueError:
            pass
    # box set lookups (after the column exists in a database from an older version)
    c.execute("CREATE INDEX IF NOT EXISTS idx_media_collection ON media_items(collection_id)")
    c.commit()
    try:
        protect_secrets()          # API keys saved in plain text by an older version: encrypt them now
    except Exception:
        logging.getLogger(__name__).warning("could not encrypt saved API keys", exc_info=True)


def _rows(cursor) -> list[dict]:
    return [dict(r) for r in cursor.fetchall()]


def _one(cursor) -> dict | None:
    r = cursor.fetchone()
    return dict(r) if r else None


# ---------------------------------------------------------------- directories

# what a folder can scrape; a folder with scraping on gets all of them unless the user unticked some
SCRAPE_PARTS = (("titles", "Titles and years"), ("synopsis", "Synopsis"), ("genres", "Genres"), ("score", "Star rating"),
                ("certification", "Age rating"),
                ("poster", "Box art (front cover, or a DVD scan beside the file)"), ("disc", "Disc art"), ("sets", "Box sets"),
                ("cast", "Actors"), ("photos", "Actor photos"), ("gallery", "Gallery images"),
                ("nfo", "Save .nfo files beside the videos"))
OFF_UNLESS_CHOSEN = {"nfo"}      # writes into your folders: only when you tick it

def scrape_opts(directory: dict | None) -> set[str]:
    """The parts a folder scrapes. Empty when scraping is off."""
    if not directory or not directory.get("should_scrape"):
        return set()
    raw = directory.get("scrape_opts") or ""
    allowed = {k for k, _ in SCRAPE_PARTS}
    return allowed - OFF_UNLESS_CHOSEN if not raw else {p for p in raw.split(",") if p in allowed}


def set_scrape_opts(dir_id: int, parts) -> None:
    allowed = [k for k, _ in SCRAPE_PARTS]
    chosen = [p for p in allowed if p in set(parts)]
    with _tx() as c:
        c.execute("UPDATE scanned_directories SET scrape_opts=? WHERE id=?",
                  ("" if len(chosen) == len(allowed) else ",".join(chosen) or "none", dir_id))


SOURCES = ("tmdb", "anilist", "tpdb", "r18")


def _source(source) -> str:
    return source if source in SOURCES else "tmdb"


def set_source(dir_id: int, source: str) -> None:
    with _tx() as c:
        c.execute("UPDATE scanned_directories SET source=? WHERE id=?", (_source(source), dir_id))


def add_directory(folder_path: str, tab_name: str, should_scrape: bool = True, parts=None, source: str = "tmdb") -> int:
    folder_path = norm(folder_path)
    allowed = [k for k, _ in SCRAPE_PARTS]
    opts = "" if parts is None or set(allowed) <= set(parts) else ",".join(p for p in allowed if p in set(parts)) or "none"
    with _tx() as c:
        c.execute("INSERT OR IGNORE INTO scanned_directories (folder_path, tab_name, should_scrape, scrape_opts, sort_order, source) "
                  "VALUES (?,?,?,?, (SELECT COALESCE(MAX(sort_order), 0) + 1 FROM scanned_directories), ?)",
                  (folder_path, tab_name, int(should_scrape), opts, _source(source)))
        return c.execute("SELECT id FROM scanned_directories WHERE folder_path=?",
                         (folder_path,)).fetchone()["id"]


def list_directories() -> list[dict]:
    return _rows(conn().execute("SELECT * FROM scanned_directories ORDER BY sort_order, id"))


def set_directory_order(ids) -> None:
    """Tabs in this order (folder ids); folders not named keep their place after them."""
    rest = [d["id"] for d in list_directories() if d["id"] not in set(ids)]
    with _tx() as c:
        c.executemany("UPDATE scanned_directories SET sort_order=? WHERE id=?", [(i, d) for i, d in enumerate([*ids, *rest])])


def get_directory(dir_id: int) -> dict | None:
    return _one(conn().execute("SELECT * FROM scanned_directories WHERE id=?", (dir_id,)))


def set_scrape(dir_id: int, should_scrape: bool) -> None:
    with _tx() as c:
        c.execute("UPDATE scanned_directories SET should_scrape=? WHERE id=?", (int(should_scrape), dir_id))


def rename_directory(dir_id: int, tab_name: str) -> str:
    """Rename a folder's tab. A blank name goes back to the folder's own name. Returns the name stored."""
    d = get_directory(dir_id)
    if not d:
        return ""
    name = " ".join(tab_name.split())[:60] or os.path.basename(d["folder_path"].rstrip("\\/")) or d["folder_path"]
    with _tx() as c:
        c.execute("UPDATE scanned_directories SET tab_name=? WHERE id=?", (name, dir_id))
    return name


def remove_directory(dir_id: int) -> None:
    # Removes library entries only. Files on disk are never touched.
    with _tx() as c:
        c.execute("DELETE FROM media_items WHERE parent_directory_id=?", (dir_id,))
        c.execute("DELETE FROM scanned_directories WHERE id=?", (dir_id,))
        c.execute("DELETE FROM cast_members WHERE owner NOT LIKE 'show:%' AND owner NOT IN (SELECT uuid FROM media_items)")


# ---------------------------------------------------------------- media items

def add_items(rows: list[dict], tags=(), replace=()) -> None:
    """Insert new files and their tags in ONE transaction (the delta-queue write).

    A rescan of a known file refreshes only the read-only technical columns;
    title, synopsis and release date the user may have edited are kept.
    replace: uuids of known files whose details are this scrape's (a tab took them over): every column the scrape
    filled is written, the rest kept.
    """
    if not rows and not tags:
        return
    cols = ",".join(_COLS)
    marks = ",".join("?" * len(_COLS))
    update = ",".join(f"{c}=excluded.{c}" for c in _TECH)
    with _tx() as c:
        c.executemany(f"INSERT INTO media_items ({cols}, added_at) VALUES ({marks}, ?) "
                      f"ON CONFLICT(uuid) DO UPDATE SET {update}",
                      [tuple(r.get(k) for k in _COLS) + (_now(),) for r in rows])
        if replace:
            cols = [k for k in _COLS if k != "uuid"]
            c.executemany(f"UPDATE media_items SET {','.join(f'{k}=COALESCE(?,{k})' for k in cols)} WHERE uuid=?",
                          [tuple(r.get(k) for k in cols) + (r["uuid"],) for r in rows if r["uuid"] in replace])
        c.executemany("INSERT INTO tags (media_uuid, tag_name) SELECT ?,? "
                      "WHERE NOT EXISTS (SELECT 1 FROM tags WHERE media_uuid=? AND tag_name=?) "
                      "AND NOT EXISTS (SELECT 1 FROM removed_tags WHERE media_uuid=? AND tag_name=?)",
                      [(u, t, u, t, u, t) for u, t in tags])


def known_paths(dir_id: int) -> set[str]:
    return {r["file_path"] for r in conn().execute(
        "SELECT file_path FROM media_items WHERE parent_directory_id=?", (dir_id,))}


def remove_under(paths) -> None:
    """Remove items whose path is one of `paths` or lies inside one (folder deleted)."""
    with _tx() as c:
        for p in paths:
            p = norm(p)
            prefix = p + os.sep
            c.execute("DELETE FROM media_items WHERE file_path=? OR substr(file_path,1,?)=?",
                      (p, len(prefix), prefix))
        c.execute("DELETE FROM cast_members WHERE owner NOT LIKE 'show:%' AND owner NOT IN (SELECT uuid FROM media_items)")


_SELECT = ("SELECT m.*, COALESCE(w.last_position,0) AS last_position, "
           "COALESCE(w.is_completed,0) AS is_completed, w.last_watched AS last_watched "
           "FROM media_items m LEFT JOIN watch_history w ON w.media_uuid=m.uuid ")


def list_media(dir_id: int | None = None, everything: bool = False) -> list[dict]:
    """A folder's titles (None: every folder's), leaving out the subfolders you unticked in its Configure window.
    everything: those too (clean-up and backups must still know their artwork)."""
    where, args = ("WHERE m.parent_directory_id=? ", (dir_id,)) if dir_id is not None else ("", ())
    rows = _rows(conn().execute(_SELECT + where + "ORDER BY m.title COLLATE NOCASE, m.file_path", args))
    skip = {} if everything else excluded_prefixes()
    if not skip:
        return rows
    return [r for r in rows if not any(r["file_path"].startswith(p) for p in skip.get(r["parent_directory_id"], ()))]


# ---------------------------------------------------------------- subfolders left out of a folder's library

def excluded_subfolders(dir_id: int) -> list[str]:
    """The subfolders of a library folder you unticked, relative to it ("Extras", "Season 1/Behind the scenes")."""
    try:
        return list(json.loads(get_setting("excluded_subfolders", "{}") or "{}").get(str(int(dir_id)), []))
    except (TypeError, ValueError, AttributeError):
        return []


def set_excluded_subfolders(dir_id: int, rels) -> None:
    try:
        now = dict(json.loads(get_setting("excluded_subfolders", "{}") or "{}"))
    except (TypeError, ValueError):
        now = {}
    clean = sorted({os.path.normpath(r) for r in rels if r and not os.path.isabs(r) and not r.startswith("..")})
    # a subfolder inside one already left out says nothing more
    keep = [r for r in clean if not any(r != o and r.startswith(o + os.sep) for o in clean)]
    if keep:
        now[str(int(dir_id))] = keep
    else:
        now.pop(str(int(dir_id)), None)
    set_setting("excluded_subfolders", json.dumps(now))


def excluded_prefixes() -> dict[int, list[str]]:
    """{folder id: [absolute path + separator, ...]} of every subfolder left out: the ones you unticked, and any
    folder that is a tab of its own (JAV inside IRL: its files are the JAV tab's, the deepest tab wins)."""
    try:
        raw = json.loads(get_setting("excluded_subfolders", "{}") or "{}")
    except (TypeError, ValueError):
        raw = {}
    roots = {d["id"]: d["folder_path"] for d in list_directories()}
    out = {int(k): [norm(os.path.join(roots[int(k)], r)) + os.sep for r in v]
           for k, v in (raw or {}).items() if int(k) in roots and v}
    tops = {k: norm(v) + os.sep for k, v in roots.items()}
    for a, ra in tops.items():
        for b, rb in tops.items():
            if a != b and rb != ra and rb.startswith(ra):
                out.setdefault(a, []).append(rb)
    return out


def adopt(dir_id: int, paths) -> set[str]:
    """Files another tab already has, taken by this one (a tab added for a folder inside another tab's folder).
    Their tags, notes and watch history go with them. Returns their uuids."""
    paths, got = list(paths), set()
    with _tx() as c:
        for i in range(0, len(paths), 500):
            part = paths[i:i + 500]
            marks = ",".join("?" * len(part))
            got |= {r[0] for r in c.execute(f"SELECT uuid FROM media_items WHERE parent_directory_id!=? AND file_path IN ({marks})",
                                            (dir_id, *part))}
            c.execute(f"UPDATE media_items SET parent_directory_id=? WHERE parent_directory_id!=? AND file_path IN ({marks})",
                      (dir_id, dir_id, *part))
    return got


def is_excluded(dir_id: int, path: str) -> bool:
    p = norm(path)
    return any((p + os.sep).startswith(x) for x in excluded_prefixes().get(dir_id, ()))


def get_media(uid: str) -> dict | None:
    return _one(conn().execute(_SELECT + "WHERE m.uuid=?", (uid,)))


def get_media_by_path(path: str) -> dict | None:
    return get_media(file_id(path))


def update_media(uid: str, **fields) -> None:
    """Write user-editable fields. Anything else (resolution, codec...) is rejected."""
    bad = set(fields) - set(EDITABLE)
    if bad:
        raise ValueError(f"read-only or unknown field(s): {', '.join(sorted(bad))}")
    if not fields:
        return
    sets = ",".join(f"{k}=?" for k in fields)
    with _tx() as c:
        c.execute(f"UPDATE media_items SET {sets} WHERE uuid=?", (*fields.values(), uid))


def random_unwatched() -> dict | None:
    return _one(conn().execute(
        _SELECT + "WHERE m.media_type='movie' AND COALESCE(w.is_completed,0)=0 "
                  "AND COALESCE(w.last_position,0)=0 ORDER BY RANDOM() LIMIT 1"))


def _natkey(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def next_episode(uid: str) -> dict | None:
    cur = get_media(uid)
    if not cur or cur["media_type"] != "show":
        return None
    roots = _roots()
    folder = series_folder(cur, roots)
    rows = [r for r in _rows(conn().execute(
        "SELECT * FROM media_items WHERE media_type='show' AND parent_directory_id IS ?",
        (cur["parent_directory_id"],))) if series_folder(r, roots) == folder]
    rows.sort(key=_episode_order)
    ids = [r["uuid"] for r in rows]
    i = ids.index(uid) + 1 if uid in ids else len(ids)
    return rows[i] if i < len(rows) else None



# ---------------------------------------------------------------- shows: one card per series

_EPISODE = re.compile(r"\s+S\d{1,2}E\d{1,3}\s*$", re.I)


def series_title(title: str) -> str:
    return _EPISODE.sub("", title)


def episode_suffix(title: str) -> str:
    m = _EPISODE.search(title)
    return m.group(0) if m else ""


def next_up(episodes: list[dict]) -> dict:
    """The episode to play for a series card: the one in progress, else the first unwatched, else the first."""
    started = [e for e in episodes if e["last_position"] and not e["is_completed"]]
    if started:
        return max(started, key=lambda e: e["last_watched"] or "")
    return next((e for e in episodes if not e["is_completed"]), episodes[0])


# a season's own folder: "Season 2", "S02", "Loki (2021) Season 1 S01 (1080p)", "Show.S01E01.1080p", "Specials"
_SEASON_DIR = re.compile(r"(?:^|[\s._\-\[(])(?:season|series)[\s._]*\d{1,2}(?!\d)"
                         r"|(?:^|[\s._\-\[(])s\d{1,2}(?:e\d{1,3})?(?=$|[\s._\-\])])|^specials?$", re.I)
_SE = re.compile(r"S(\d{1,2})E(\d{1,3})\s*$", re.I)


def _roots() -> dict:
    return {d["id"]: os.path.normcase(d["folder_path"]).rstrip("\\/") for d in list_directories()}


def series_folder(item: dict, roots: dict | None = None) -> str:
    """Where a series lives: the folder above its season folders (Loki/Season 2/x.mkv -> Loki), so every season
    is one card. Never the tab's own folder: shows sitting loose in it stay apart."""
    root = (roots if roots is not None else _roots()).get(item.get("parent_directory_id"))
    folder = os.path.dirname(item["file_path"])
    while _SEASON_DIR.search(os.path.basename(folder)):
        up = os.path.dirname(folder)
        if up == folder or (root and not os.path.normcase(up).startswith(root + os.sep)):
            break
        folder = up
    return folder


def _episode_order(r: dict):
    """Season, then episode (S01E01 before S02E01, whatever the files are called), then the file name."""
    m = _SE.search(r["title"] or "")
    return (int(m[1]), int(m[2])) if m else (9999, 0), _natkey(os.path.basename(r["file_path"]))


def episodes_in(folder: str) -> list[dict]:
    prefix = folder + os.sep
    roots = _roots()
    rows = [r for r in _rows(conn().execute(_SELECT + "WHERE m.media_type='show' AND substr(m.file_path,1,?)=?",
                                            (len(prefix), prefix))) if series_folder(r, roots) == folder]
    return sorted(rows, key=_episode_order)


def _natural(text: str) -> list:
    """"Title #2" before "Title #10"."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", text.lower())]


def _by_release(films: list[dict]) -> list[dict]:
    return sorted(films, key=lambda f: (f["release_date"] or "9999", _natural(f["title"])))


def sets_on(tab: int) -> bool:
    """Box sets in this tab (-1 = All): your choice for the tab (the Box sets pill), else Settings' default."""
    try:
        mine = json.loads(get_setting("group_collections_tabs", "{}") or "{}")
    except ValueError:
        mine = {}
    if str(tab) in mine:
        return bool(mine[str(tab)])
    return get_setting("group_collections", "1") == "1"


def set_sets_on(tab: int, on: bool) -> None:
    try:
        mine = json.loads(get_setting("group_collections_tabs", "{}") or "{}")
    except ValueError:
        mine = {}
    mine[str(tab)] = bool(on)
    set_setting("group_collections_tabs", json.dumps(mine))


def list_library(dir_id: int | None = None, sets: bool | None = None) -> list[dict]:
    """Movies and clips one card each; every show folder collapses into ONE card; films of the same TMDB
    collection (two or more in this tab) collapse into ONE box-set card (unless turned off for the tab).

    Series cards carry key 'show:<folder>', box sets 'set:<collection id>'. Both play their next-up item.
    """
    if sets is None:
        sets = sets_on(-1 if dir_id is None else dir_id)
    cards, shows, boxes = [], {}, {}
    orders = set_orders() if sets else {}
    roots = _roots()
    for r in list_media(dir_id):
        if r["media_type"] == "show":
            shows.setdefault(series_folder(r, roots), []).append(r)
        elif sets and r.get("collection_id") and (r["media_type"] == "movie" or r["collection_id"] >= PART_SET_OFFSET):
            boxes.setdefault(r["collection_id"], []).append(r)
        else:
            cards.append({**r, "key": r["uuid"], "episodes": 0, "watched": 0, "films": 0})
    for folder, eps in shows.items():
        eps.sort(key=_episode_order)
        cards.append({**next_up(eps), "key": "show:" + folder, "title": series_title(eps[0]["title"]),
                      "episodes": len(eps), "watched": sum(1 for e in eps if e["is_completed"]),
                      "is_completed": all(e["is_completed"] for e in eps), "films": 0})
    for cid, films in boxes.items():
        if len(films) < 2 and cid > 0:   # a lone film of a TMDB collection stays a normal card; your own sets always show
            cards.append({**films[0], "key": films[0]["uuid"], "episodes": 0, "watched": 0, "films": 0})
            continue
        films = _in_set_order(cid, films, orders)
        cards.append({**next_up(films), "key": f"set:{cid}", "title": films[0]["collection_name"] or films[0]["title"],
                      "episodes": 0, "films": len(films), "watched": sum(1 for f in films if f["is_completed"]),
                      "is_completed": all(f["is_completed"] for f in films),
                      "release_date": films[0]["release_date"], "added_at": max(f["added_at"] or "" for f in films)})
    return sorted(cards, key=lambda c: c["title"].lower())


def set_orders() -> dict:
    """Your own order for the films of a box set (drag to reorder in View More): {set id: [uuid, ...]}."""
    try:
        return dict(json.loads(get_setting("set_order", "{}")))
    except (TypeError, ValueError):
        return {}


def set_film_order(cid, uids) -> None:
    orders = set_orders()
    if uids:
        orders[str(int(cid))] = [str(u) for u in uids]
    else:
        orders.pop(str(int(cid)), None)          # back to release order
    set_setting("set_order", json.dumps(orders))


def _in_set_order(cid, films: list[dict], orders: dict | None = None) -> list[dict]:
    """Release order, unless you dragged them into your own; films added since go to the end."""
    films = _by_release(films)
    mine = (set_orders() if orders is None else orders).get(str(cid))
    if not mine:
        return films
    place = {u: i for i, u in enumerate(mine)}
    return sorted(films, key=lambda f: place.get(f["uuid"], len(place)))     # sorted() is stable: the rest stay by release


def films_in_set(cid) -> list[dict]:
    return _in_set_order(int(cid), _rows(conn().execute(_SELECT + "WHERE m.collection_id=? AND m.media_type IN ('movie', 'clip')",
                                                        (int(cid),))))


# ---------------------------------------------------------------- box sets from names: "Title Part 1", "Title Ep 2"

PART_SET_OFFSET = 5_000_000_000      # their ids: apart from TMDB, AniList, ThePornDB and your own sets
# "Part 1", "Pt 1", "P1", "Episode 1", "Ep 1", "E1", "Chapter 1", "Ch 1" (a word of its own: "Trip 2" and "S01E02" are not)
_PART = re.compile(r"^(?P<base>.*?\w.*?)[\s._\-:,#(\[]*\b(?:part|pt|p|episode|ep|e|chapter|ch)\.?[\s._\-#]*(?P<n>\d{1,3})(?!\d)",
                   re.I)


def part_name(title: str) -> tuple[str, int] | None:
    """("Title", 2) for "Title Part 2", "Title - Ep 2", "Title Episode 02 - the end"; None otherwise."""
    m = _PART.match(title or "")
    if not m:
        return None
    base = re.sub(r"[\s._\-:,#(\[]+$", "", m["base"]).strip()
    return (base, int(m["n"])) if base else None


def group_parts(dir_id: int) -> int:
    """In a folder set to (Configure > Box sets from names): files that share a name apart from "Part 1, Part 2" or
    "Ep 1, Ep 2", in the same subfolder of the folder's top level (an artist), become one box set; two or more make
    a set. Sets made this way before and no longer right are undone. Box sets you or TMDB made are left alone.
    Returns how many sets there are."""
    d = get_directory(dir_id)
    if not d:
        return 0
    root = d["folder_path"]
    groups: dict[tuple, list] = {}
    rows = list_media(dir_id, everything=True)
    for r in rows:
        cid = r.get("collection_id")
        if r["media_type"] == "show" or (cid is not None and cid < PART_SET_OFFSET):
            continue
        # the file name: a title may have lost its "Ep 2" already (it reads as an episode number)
        name = re.sub(r"[._]+", " ", os.path.splitext(os.path.basename(r["file_path"]))[0]).strip()
        hit = part_name(name)
        if not hit:
            continue
        r["_name"] = name
        rel = os.path.relpath(r["file_path"], root)
        top = rel.split(os.sep, 1)[0] if os.sep in rel else ""
        groups.setdefault((top, re.sub(r"[^\w]+", " ", hit[0]).casefold().strip()), []).append((r, hit[0]))
    want = {}
    for (top, key), members in groups.items():
        if len(members) < 2:
            continue
        cid = PART_SET_OFFSET + zlib.crc32(f"{dir_id}|{top}|{key}".encode())
        for r, base in members:
            want[r["uuid"]] = (cid, members[0][1])
    with _tx() as c:
        for r in rows:
            cid = r.get("collection_id")
            if r["uuid"] in want and (cid, r.get("collection_name")) != want[r["uuid"]]:
                c.execute("UPDATE media_items SET collection_id=?, collection_name=? WHERE uuid=?", (*want[r["uuid"]], r["uuid"]))
                if r["title"].casefold() == want[r["uuid"]][1].casefold():   # the part number was cut from the title
                    c.execute("UPDATE media_items SET title=? WHERE uuid=?", (r["_name"], r["uuid"]))
            elif r["uuid"] not in want and cid is not None and cid >= PART_SET_OFFSET:
                c.execute("UPDATE media_items SET collection_id=NULL, collection_name=NULL WHERE uuid=?", (r["uuid"],))
    return len({v[0] for v in want.values()})


def ungroup_parts(dir_id: int) -> None:
    with _tx() as c:
        c.execute("UPDATE media_items SET collection_id=NULL, collection_name=NULL WHERE parent_directory_id=? "
                  "AND collection_id>=?", (dir_id, PART_SET_OFFSET))


def uuids_for(key: str) -> list[str]:
    if key.startswith("show:"):
        return [e["uuid"] for e in episodes_in(key[5:])]
    if key.startswith("set:"):
        return [f["uuid"] for f in films_in_set(key[4:])]
    return [key]


def box_sets() -> list[dict]:
    """Every box set in the library (from TMDB or made by you), with how many films it holds."""
    return _rows(conn().execute(
        "SELECT collection_id AS id, MAX(collection_name) AS name, COUNT(*) AS films FROM media_items "
        "WHERE collection_id IS NOT NULL AND media_type='movie' GROUP BY collection_id ORDER BY name COLLATE NOCASE"))


def new_set_id() -> int:
    """Sets you make get negative ids, so they never collide with TMDB collection ids."""
    low = conn().execute("SELECT MIN(collection_id) FROM media_items").fetchone()[0]
    return min(int(low or 0), 0) - 1


def set_named(name: str, pending: dict | None = None) -> tuple[int, str]:
    """The box set called `name` (any case or spacing): (its id, its name as the library has it); none yet: a new
    id and the name as given. pending: sets made earlier in the same run and not saved yet (name -> (id, name)),
    so two titles naming one new set share it and two new sets never share an id."""
    name = " ".join(name.split())
    key = name.casefold()
    if pending is not None and key in pending:
        return pending[key]
    found = next(((b["id"], b["name"]) for b in box_sets() if " ".join((b["name"] or "").split()).casefold() == key), None)
    if not found:
        low = min([new_set_id()] + [cid - 1 for cid, _ in (pending or {}).values()])
        found = (low, name)
    if pending is not None:
        pending[key] = found
    return found


def add_to_set(uids, cid: int, name: str) -> None:
    with _tx() as c:
        c.executemany("UPDATE media_items SET collection_id=?, collection_name=? WHERE uuid=? AND media_type='movie'",
                      [(int(cid), name, u) for u in uids])


def remove_from_set(uids) -> None:
    with _tx() as c:
        c.executemany("UPDATE media_items SET collection_id=NULL, collection_name=NULL WHERE uuid=?", [(u,) for u in uids])


WRAP = 1 << 32


def _unwrap_person_ids(c) -> int:
    """Every person id is positive; a negative one is a real id that went through a 32-bit int (1.5.0-1.5.3 actor
    pages), so 2^32 brings it back. Their photos are renamed to match. Returns rows mended."""
    n = c.execute("UPDATE cast_members SET person_id = person_id + ? WHERE person_id < 0", (WRAP,)).rowcount
    for col in ("from_id", "to_id"):
        n += c.execute(f"UPDATE OR REPLACE person_alias SET {col} = {col} + ? WHERE {col} < 0", (WRAP,)).rowcount
    c.execute("DELETE FROM person_alias WHERE from_id = to_id")
    n += c.execute("UPDATE OR REPLACE person_info SET person_id = person_id + ? WHERE person_id < 0", (WRAP,)).rowcount
    if n:
        for sub, ext in (("people", ".webp"), ("cache/people", ".webp"), ("cache/people_full", ".jpg")):
            folder = data_dir() / sub
            for f in folder.glob(f"-*{ext}") if folder.is_dir() else []:
                try:
                    good = folder / f"{int(f.stem) + WRAP}{ext}"
                    if not good.exists():
                        f.replace(good)
                    else:
                        f.unlink()
                except (ValueError, OSError):
                    pass
        logging.getLogger(__name__).info("mended %d person ids wrapped negative", n)
    return n


def name_key(name: str) -> str:
    """One person's name however it is written: case and word order apart (Saika Kawakita = KAWAKITA Saika)."""
    return " ".join(sorted((name or "").casefold().split()))


def canonical(pid):
    """The id an actor was linked to (Fix actor), else the id itself."""
    for _ in range(5):
        r = conn().execute("SELECT to_id FROM person_alias WHERE from_id=?", (pid,)).fetchone() if pid is not None else None
        if not r or r[0] == pid:
            break
        pid = r[0]
    return pid


def _linked_names() -> dict:
    """name key -> the id its actor was linked to, for cast lists scraped again later under another id."""
    return {name_key(n): t for n, t in conn().execute(
        "SELECT cm.name, a.to_id FROM person_alias a JOIN cast_members cm ON cm.person_id = a.to_id GROUP BY a.to_id, cm.name")}


def set_cast(owner: str, people: list[dict]) -> None:
    """people: [{"id", "name", "role"}] in billing order (replaces what was there). Someone you linked (Fix actor)
    keeps the id you chose, whatever id this source gives them."""
    linked = _linked_names()
    rows = [(owner, i, linked.get(name_key(p["name"])) or canonical(p.get("id")), p["name"], p.get("role") or "")
            for i, p in enumerate(people) if p.get("name")]
    with _tx() as c:
        c.execute("DELETE FROM cast_members WHERE owner=?", (owner,))
        c.executemany("INSERT INTO cast_members (owner, ord, person_id, name, role) VALUES (?,?,?,?,?)", rows)


def same_person(pid: int, name: str) -> set:
    """Every id the same actor has in your cast lists: this one, the ones linked to it, and any under the same
    name (sources give one actress several ids: r18.dev, TMDB, one you added)."""
    key, ids = name_key(name), {pid}
    for n, p in conn().execute("SELECT DISTINCT name, person_id FROM cast_members WHERE person_id IS NOT NULL"):
        if name_key(n) == key:
            ids.add(p)
    ids |= {r[0] for r in conn().execute("SELECT from_id FROM person_alias WHERE to_id=?", (pid,))}
    return ids


def merge_people(to_pid: int, name: str, from_ids) -> int:
    """Fix actor: every id in from_ids (and cast entries of the same name without one) becomes to_pid, named name.
    Later scrapes keep it (person_alias). Returns cast entries changed."""
    key, n = name_key(name), 0
    olds = [f for f in set(from_ids) if f is not None and f != to_pid]
    with _tx() as c:
        for f in olds:
            c.execute("INSERT OR REPLACE INTO person_alias (from_id, to_id) VALUES (?,?)", (f, to_pid))
            c.execute("UPDATE person_alias SET to_id=? WHERE to_id=?", (to_pid, f))
            n += c.execute("UPDATE cast_members SET person_id=?, name=? WHERE person_id=?", (to_pid, name, f)).rowcount
            c.execute("DELETE FROM person_info WHERE person_id=?", (f,))
        c.execute("DELETE FROM person_alias WHERE from_id=?", (to_pid,))
        for owner, ord_, nm in c.execute("SELECT owner, ord, name FROM cast_members WHERE person_id IS NULL").fetchall():
            if name_key(nm) == key:
                n += c.execute("UPDATE cast_members SET person_id=?, name=? WHERE owner=? AND ord=?", (to_pid, name, owner, ord_)).rowcount
        c.execute("UPDATE cast_members SET name=? WHERE person_id=?", (name, to_pid))
        c.execute("DELETE FROM person_info WHERE person_id=?", (to_pid,))     # looked up again from the chosen site
    return n


CUSTOM_PERSON_OFFSET = 4_000_000_000      # person ids of actors you added, apart from TMDB, AniList and ThePornDB


def person_named(name: str) -> int:
    """The person id for a name: someone already in a cast list (the most credited), else an actor you added,
    made now if new."""
    name = " ".join(name.split())
    r = conn().execute("SELECT person_id, COUNT(*) n FROM cast_members WHERE name=? COLLATE NOCASE AND person_id IS NOT NULL "
                       "GROUP BY person_id ORDER BY n DESC LIMIT 1", (name,)).fetchone()
    if r:
        return int(r["person_id"])
    with _tx() as c:
        c.execute("INSERT OR IGNORE INTO custom_people (name) VALUES (?)", (name,))
        return CUSTOM_PERSON_OFFSET + c.execute("SELECT id FROM custom_people WHERE name=?", (name,)).fetchone()["id"]


def people(query: str = "", limit: int = 12) -> list[dict]:
    """Actors whose name contains query: everyone in a cast list and the ones you added. [{id, name, titles}],
    most credited first."""
    q = f"%{query.strip()}%"
    raw = _rows(conn().execute(
        "SELECT person_id AS id, MAX(name) AS name, COUNT(DISTINCT owner) AS titles FROM cast_members "
        "WHERE person_id IS NOT NULL AND name LIKE ? GROUP BY person_id ORDER BY titles DESC, name COLLATE NOCASE", (q,)))
    rows, at = [], {}
    for r in raw:                      # one actor under several ids (r18.dev, TMDB, yours): one row, titles added up
        k = name_key(r["name"])
        if k in at:
            at[k]["titles"] += r["titles"]
        elif len(rows) < limit:
            at[k] = r
            rows.append(r)
    seen = {r["id"] for r in raw}
    for r in conn().execute("SELECT id, name FROM custom_people WHERE name LIKE ? ORDER BY name COLLATE NOCASE", (q,)):
        if CUSTOM_PERSON_OFFSET + r["id"] not in seen and len(rows) < limit:
            rows.append({"id": CUSTOM_PERSON_OFFSET + r["id"], "name": r["name"], "titles": 0})
    return rows


def add_cast_member(owner: str, person_id: int, name: str, role: str = "") -> bool:
    """Put someone at the end of a title's cast. False when they are in it already."""
    person_id = canonical(person_id)
    with _tx() as c:
        if c.execute("SELECT 1 FROM cast_members WHERE owner=? AND (person_id=? OR name=? COLLATE NOCASE)",
                     (owner, person_id, name)).fetchone():
            return False
        nxt = c.execute("SELECT COALESCE(MAX(ord), -1) + 1 FROM cast_members WHERE owner=?", (owner,)).fetchone()[0]
        c.execute("INSERT INTO cast_members (owner, ord, person_id, name, role) VALUES (?,?,?,?,?)",
                  (owner, nxt, person_id, name, role or ""))
    return True


def remove_cast_member(owner: str, name: str) -> None:
    with _tx() as c:
        c.execute("DELETE FROM cast_members WHERE owner=? AND name=?", (owner, name))


def give_person_id(name: str) -> int:
    """Cast entries with no id (an OMDb cast list) get one, so a photo you choose can be kept for them."""
    pid = person_named(name)
    with _tx() as c:
        c.execute("UPDATE cast_members SET person_id=? WHERE person_id IS NULL AND name=? COLLATE NOCASE", (pid, name))
    return pid


def custom_person(pid: int) -> bool:
    """An actor you added (not one from a site). r18.dev ids share the range, so the name must match too."""
    r = conn().execute("SELECT name FROM custom_people WHERE id=?", (pid - CUSTOM_PERSON_OFFSET,)).fetchone()
    if not r:
        return False
    names = {n.casefold() for (n,) in conn().execute("SELECT DISTINCT name FROM cast_members WHERE person_id=?", (pid,))}
    return not names or r["name"].casefold() in names


def owners_of(pid) -> list[str]:
    """Where someone is in a cast (one id, or a set of the same actor's ids): film uuids and 'show:<folder>'."""
    ids = list(pid) if isinstance(pid, (set, list, tuple)) else [pid]
    marks = ",".join("?" * len(ids))
    return [r[0] for r in conn().execute(f"SELECT owner FROM cast_members WHERE person_id IN ({marks}) GROUP BY owner ORDER BY MIN(rowid)", ids)]


def roles_of(pid) -> dict:
    """owner -> the part they play there (one id, or a set of the same actor's ids)."""
    ids = list(pid) if isinstance(pid, (set, list, tuple)) else [pid]
    marks = ",".join("?" * len(ids))
    out = {}
    for r in conn().execute(f"SELECT owner, role FROM cast_members WHERE person_id IN ({marks})", ids):
        out[r["owner"]] = out.get(r["owner"]) or r["role"] or ""
    return out


def person_info(pid: int) -> dict | None:
    r = conn().execute("SELECT data, fetched FROM person_info WHERE person_id=?", (pid,)).fetchone()
    return dict(r) if r else None


def set_person_info(pid: int, data: str) -> None:
    with _tx() as c:
        c.execute("INSERT OR REPLACE INTO person_info (person_id, data, fetched) VALUES (?,?,?)", (pid, data, _now()))


def get_cast(owner: str) -> list[dict]:
    return _rows(conn().execute("SELECT person_id, name, role FROM cast_members WHERE owner=? ORDER BY ord", (owner,)))


def cast_owner(item: dict) -> str:
    """Where a title's cast is kept: per series (all episodes share it), else per file."""
    return "show:" + series_folder(item) if item["media_type"] == "show" else item["uuid"]


def rename_collection(cid, name: str) -> None:
    with _tx() as c:
        c.execute("UPDATE media_items SET collection_name=? WHERE collection_id=?", (name, int(cid)))


def set_scraped(uids, **cols) -> None:
    """Fill scraped fields that are still empty (a value you or an earlier scrape set is kept)."""
    allowed = {"certification", "original_title", "romaji_title", "alt_titles", "score", "synopsis"}
    cols = {k: v for k, v in cols.items() if k in allowed and v not in (None, "")}
    if not cols:
        return
    with _tx() as c:
        for k, v in cols.items():
            c.executemany(f"UPDATE media_items SET {k}=? WHERE uuid=? AND ({k} IS NULL OR {k}='')", [(v, u) for u in uids])


def set_score_source(uids, source: str) -> None:
    """Where the score came from: "anilist" shows it as a %, anything else as stars."""
    with _tx() as c:
        c.executemany("UPDATE media_items SET score_source=? WHERE uuid=?", [(source, u) for u in uids])


def set_score(uids, score) -> None:
    with _tx() as c:
        c.executemany("UPDATE media_items SET score=? WHERE uuid=?", [(score, u) for u in uids])


# View More: the sections in the right pane, in the order shown (Settings > Appearance > View More layout)
DETAIL_SECTIONS = (("title", "Title"), ("rating", "Star ratings"), ("meta", "File details"), ("subtitles", "Subtitles"), ("synopsis", "Synopsis"),
                   ("cast", "Actors"), ("gallery", "Gallery"), ("tags", "Tags"), ("boxset", "Box set"), ("notes", "Private notes"),
                   ("list", "Episodes / films"))


def detail_order() -> list[str]:
    """The saved order, with any section it does not mention (added in a later version) kept at its default place."""
    ids = [k for k, _ in DETAIL_SECTIONS]
    saved = [k for k in (get_setting("detail_order", "") or "").split(",") if k in ids]
    for i, k in enumerate(ids):
        if k not in saved:   # goes right after the section it follows by default
            before = next((p for p in reversed(ids[:i]) if p in saved), None)
            saved.insert(saved.index(before) + 1 if before else 0, k)
    return saved


def rename_series(folder: str, name: str) -> None:
    """Rename a series: every episode keeps its own SxxEyy suffix."""
    with _tx() as c:
        for e in episodes_in(folder):
            c.execute("UPDATE media_items SET title=? WHERE uuid=?", (name + episode_suffix(e["title"]), e["uuid"]))


def collection_synopsis(cid) -> str:
    row = conn().execute("SELECT synopsis FROM collection_info WHERE collection_id=?", (int(cid),)).fetchone()
    return (row[0] or "") if row else ""


def set_collection_synopsis(cid, text: str) -> None:
    with _tx() as c:
        c.execute("INSERT INTO collection_info(collection_id, synopsis) VALUES(?, ?) "
                  "ON CONFLICT(collection_id) DO UPDATE SET synopsis=excluded.synopsis", (int(cid), text))


def set_episode(uid: str, title: str | None = None, synopsis: str | None = None, only_empty: bool = False) -> None:
    """A film's own episode name and episode synopsis (box sets of OVAs: '#1' is an episode of a series).
    only_empty: fill them in without replacing what you wrote."""
    with _tx() as c:
        for col, v in (("episode_title", title), ("episode_synopsis", synopsis)):
            if v is None:
                continue
            extra = f" AND ({col} IS NULL OR {col}='')" if only_empty else ""
            c.execute(f"UPDATE media_items SET {col}=? WHERE uuid=?{extra}", (v, uid))


def set_synopsis_many(uids, text: str) -> None:
    with _tx() as c:
        c.executemany("UPDATE media_items SET synopsis=? WHERE uuid=?", [(text, u) for u in uids])


_REMOVED = "INSERT OR IGNORE INTO removed_tags (media_uuid, tag_name) VALUES (?,?)"


def removed_tags(uid: str) -> set[str]:
    """Tags taken off this title by hand, in lower case."""
    return {r["tag_name"].casefold() for r in conn().execute("SELECT tag_name FROM removed_tags WHERE media_uuid=?", (uid,))}


def remove_tag_many(uids, name: str) -> None:
    uids = list(uids)
    with _tx() as c:
        c.executemany("DELETE FROM tags WHERE media_uuid=? AND tag_name=?", [(u, name) for u in uids])
        c.executemany(_REMOVED, [(u, name) for u in uids])


def set_rating_many(uids, stars: int) -> None:
    for u in uids:
        set_rating(u, stars)


# ---------------------------------------------------------------- tags / rating / notes

def search_index() -> dict[str, dict]:
    """uuid -> {"genres": [...], "tags": [...], "rating": n, "note": "..."} in three queries, for search and filters."""
    out: dict[str, dict] = {}
    def get(u):
        return out.setdefault(u, {"genres": [], "tags": [], "rating": 0, "note": ""})
    for r in conn().execute("SELECT media_uuid, tag_name FROM tags"):
        t = r["tag_name"]
        if t.startswith("genre:"):
            get(r["media_uuid"])["genres"].append(t[6:])
        elif t.startswith("rating:"):
            get(r["media_uuid"])["rating"] = int(t[7:] or 0)
        else:
            get(r["media_uuid"])["tags"].append(t)
    for r in conn().execute("SELECT media_uuid, notes_text FROM custom_notes"):
        get(r["media_uuid"])["note"] = r["notes_text"] or ""
    return out


def tags_for(uid: str) -> list[str]:
    return [r["tag_name"] for r in conn().execute(
        "SELECT tag_name FROM tags WHERE media_uuid=? ORDER BY tag_name COLLATE NOCASE", (uid,))]


def add_tag(uid: str, name: str) -> None:
    name = name.strip()
    if name:
        add_tag_many([uid], name)


def remove_tag(uid: str, name: str) -> None:
    remove_tag_many([uid], name)


def tag_counts() -> list[dict]:
    """Every tag with how many titles carry it (a series counts each episode file)."""
    return _rows(conn().execute("SELECT tag_name AS name, COUNT(DISTINCT media_uuid) AS n FROM tags "
                                "WHERE tag_name NOT LIKE 'rating:%' GROUP BY tag_name ORDER BY tag_name COLLATE NOCASE"))


def rename_tag(old: str, new: str) -> None:
    """Rename a tag everywhere; renaming onto a tag that exists merges the two."""
    new = new.strip()
    if not new or new == old:
        return
    with _tx() as c:
        c.execute("INSERT INTO tags (media_uuid, tag_name) SELECT media_uuid, ? FROM tags t WHERE tag_name=? "
                  "AND NOT EXISTS (SELECT 1 FROM tags x WHERE x.media_uuid=t.media_uuid AND x.tag_name=?)", (new, old, new))
        c.execute("DELETE FROM removed_tags WHERE tag_name=? AND media_uuid IN (SELECT media_uuid FROM tags WHERE tag_name=?)", (new, new))
        c.execute("INSERT OR IGNORE INTO removed_tags (media_uuid, tag_name) SELECT media_uuid, tag_name FROM tags WHERE tag_name=? "
                  "AND ? <> ? COLLATE NOCASE", (old, old, new))
        c.execute("DELETE FROM tags WHERE tag_name=?", (old,))


def delete_tag(name: str) -> None:
    with _tx() as c:
        c.execute("INSERT OR IGNORE INTO removed_tags (media_uuid, tag_name) SELECT media_uuid, tag_name FROM tags WHERE tag_name=?", (name,))
        c.execute("DELETE FROM tags WHERE tag_name=?", (name,))


def library_stamp() -> tuple:
    """Changes when titles are added to or leave the library."""
    return tuple(conn().execute("SELECT COUNT(*), MAX(added_at), TOTAL(rowid) FROM media_items").fetchone())


def tagged(name: str) -> list[str]:
    return [r["media_uuid"] for r in conn().execute("SELECT DISTINCT media_uuid FROM tags WHERE tag_name=?", (name,))]


def add_tag_many(uids, name: str) -> None:
    uids = list(uids)
    with _tx() as c:
        c.executemany("DELETE FROM removed_tags WHERE media_uuid=? AND tag_name=?", [(u, name) for u in uids])
        c.executemany("INSERT INTO tags (media_uuid, tag_name) SELECT ?,? WHERE NOT EXISTS "
                      "(SELECT 1 FROM tags WHERE media_uuid=? AND tag_name=?)", [(u, name, u, name) for u in uids])


def user_tags() -> list[str]:
    """Tags a person typed. `genre:`, `studio:` and `rating:` tags are written by the app."""
    return [r["t"] for r in conn().execute(
        "SELECT DISTINCT tag_name t FROM tags WHERE tag_name NOT LIKE 'genre:%' AND tag_name NOT LIKE 'studio:%' "
        "AND tag_name NOT LIKE 'rating:%' ORDER BY t COLLATE NOCASE")]


def set_tag_group(uids, prefix: str, names, asked: bool = False) -> None:
    """Replace one group of app-written tags (prefix "genre:" or "studio:") on these items. Your tags stay. Ones you
    took off a title stay off, unless asked (you chose these: Fix Scraped Data, Import from .nfo)."""
    uids, names = list(uids), list(dict.fromkeys(n for n in names if n))
    with _tx() as c:
        c.executemany("DELETE FROM tags WHERE media_uuid=? AND tag_name LIKE ?", [(u, prefix + "%") for u in uids])
        if asked:
            c.executemany("DELETE FROM removed_tags WHERE media_uuid=? AND tag_name=?", [(u, prefix + n) for u in uids for n in names])
        c.executemany("INSERT INTO tags (media_uuid, tag_name) SELECT ?,? WHERE NOT EXISTS "
                      "(SELECT 1 FROM removed_tags WHERE media_uuid=? AND tag_name=?)", [(u, prefix + n) * 2 for u in uids for n in names])


def set_rating(uid: str, stars: int) -> None:
    with _tx() as c:
        c.execute("DELETE FROM tags WHERE media_uuid=? AND tag_name LIKE 'rating:%'", (uid,))
        if stars:
            c.execute("INSERT INTO tags (media_uuid, tag_name) VALUES (?,?)", (uid, f"rating:{int(stars)}"))


def get_rating(uid: str) -> int:
    r = conn().execute("SELECT tag_name FROM tags WHERE media_uuid=? AND tag_name LIKE 'rating:%'",
                       (uid,)).fetchone()
    return int(r["tag_name"].split(":")[1]) if r else 0


def get_note(uid: str) -> str:
    r = conn().execute("SELECT notes_text FROM custom_notes WHERE media_uuid=?", (uid,)).fetchone()
    return r["notes_text"] or "" if r else ""


def set_note(uid: str, text: str) -> None:
    with _tx() as c:
        c.execute("INSERT INTO custom_notes (media_uuid, notes_text, last_edited) VALUES (?,?,?) "
                  "ON CONFLICT(media_uuid) DO UPDATE SET notes_text=excluded.notes_text, "
                  "last_edited=excluded.last_edited", (uid, text, _now()))


# ---------------------------------------------------------------- watch history / intro marks

def save_progress(uid: str, position: float, completed: bool) -> None:
    with _tx() as c:
        c.execute("INSERT INTO watch_history (media_uuid, profile_id, last_position, last_watched, is_completed) "
                  "VALUES (?,?,?,?,?) ON CONFLICT(media_uuid) DO UPDATE SET "
                  "last_position=excluded.last_position, last_watched=excluded.last_watched, "
                  "is_completed=excluded.is_completed",
                  (uid, PROFILE, int(position), _now(), int(completed)))


def get_intro(show_key: str) -> tuple[float, float] | None:
    r = conn().execute("SELECT start_sec, end_sec FROM intro_marks WHERE show_key=?", (show_key,)).fetchone()
    return (r["start_sec"], r["end_sec"]) if r else None


def set_intro(show_key: str, start: float, end: float) -> None:
    with _tx() as c:
        c.execute("INSERT INTO intro_marks (show_key, start_sec, end_sec) VALUES (?,?,?) "
                  "ON CONFLICT(show_key) DO UPDATE SET start_sec=excluded.start_sec, end_sec=excluded.end_sec",
                  (show_key, start, end))


def get_credits(key: str) -> float | None:
    r = conn().execute("SELECT left_sec FROM credit_marks WHERE show_key=?", (key,)).fetchone()
    return r["left_sec"] if r else None


def set_credits(key: str, left_sec: float) -> None:
    with _tx() as c:
        c.execute("INSERT INTO credit_marks (show_key, left_sec) VALUES (?,?) "
                  "ON CONFLICT(show_key) DO UPDATE SET left_sec=excluded.left_sec", (key, float(left_sec)))


def ignored(kind: str) -> set[str]:
    return {r["issue_key"] for r in conn().execute("SELECT issue_key FROM ignored_issues WHERE kind=?", (kind,))}


def ignore_issue(kind: str, key: str) -> None:
    with _tx() as c:
        c.execute("INSERT OR IGNORE INTO ignored_issues (kind, issue_key) VALUES (?,?)", (kind, key))


def unignore_all() -> None:
    with _tx() as c:
        c.execute("DELETE FROM ignored_issues")


# ---------------------------------------------------------------- failed scrapes

def is_failed(h: str) -> bool:
    return conn().execute("SELECT 1 FROM failed_scrapes WHERE file_hash=?", (h,)).fetchone() is not None


def clear_failed(hashes) -> None:
    with _tx() as c:
        c.executemany("DELETE FROM failed_scrapes WHERE file_hash=?", [(h,) for h in hashes])


def mark_failed(hashes) -> None:
    with _tx() as c:
        c.executemany("INSERT OR IGNORE INTO failed_scrapes (file_hash, timestamp) VALUES (?,?)",
                      [(h, _now()) for h in hashes])


def regroup_series() -> int:
    """Once after 1.5.13: a series split per season folder becomes one. Its favourite / watchlist marks and cast
    move to the series' folder; the old per-season episode guides are dropped (fetched again when opened)."""
    roots, moved = _roots(), {}
    for r in _rows(conn().execute("SELECT file_path, parent_directory_id, title FROM media_items WHERE media_type='show'")):
        old, new = os.path.dirname(r["file_path"]), series_folder(r, roots)
        if old != new:
            moved["show:" + old] = "show:" + new
    with _tx() as c:
        for old, new in moved.items():
            c.execute("UPDATE OR IGNORE marks SET key=? WHERE key=?", (new, old))
            c.execute("DELETE FROM marks WHERE key=?", (old,))
            c.execute("UPDATE OR IGNORE cast_members SET owner=? WHERE owner=?", (new, old))
            c.execute("DELETE FROM cast_members WHERE owner=?", (old,))
            c.execute("DELETE FROM episode_gaps WHERE folder=?", (old[5:],))
    return len(moved)


# ---------------------------------------------------------------- episodes the guide lists that you do not have

def set_gaps(folder: str, rows) -> None:
    """rows: (season, number, name). Replaces what was stored for this series."""
    with _tx() as c:
        c.execute("DELETE FROM episode_gaps WHERE folder=?", (folder,))
        c.executemany("INSERT OR REPLACE INTO episode_gaps (folder, season, number, name) VALUES (?,?,?,?)",
                      [(folder, int(s), int(n), name or "") for s, n, name in rows])


def gaps(folder: str) -> list[dict]:
    return _rows(conn().execute("SELECT season, number, name FROM episode_gaps WHERE folder=? ORDER BY season, number", (folder,)))


# ---------------------------------------------------------------- a file renamed on disk keeps everything attached

def move_item(uid: str, new_path: str) -> str:
    """The file behind `uid` now lives at new_path: its id follows the path, so tags, notes, history, cast, marks
    and credits marks move with it. Returns the new id."""
    old = get_media(uid)
    new_path = norm(new_path)
    new = file_id(new_path)
    if not old:
        return uid
    if new == uid:                       # only the letter case changed: same id, new spelling
        with _tx() as c:
            c.execute("UPDATE media_items SET file_path=? WHERE uuid=?", (new_path, uid))
        return uid
    with _tx() as c:
        c.execute("BEGIN")                                   # the pragma only lasts for a transaction that is open
        c.execute("PRAGMA defer_foreign_keys=ON")            # parent and children change inside one transaction
        c.execute("UPDATE media_items SET uuid=?, file_path=? WHERE uuid=?", (new, new_path, uid))
        for table in ("tags", "removed_tags", "custom_notes", "watch_history", "watch_log"):
            c.execute(f"UPDATE {table} SET media_uuid=? WHERE media_uuid=?", (new, uid))
        c.execute("UPDATE OR REPLACE cast_members SET owner=? WHERE owner=?", (new, uid))
        c.execute("UPDATE OR REPLACE marks SET key=? WHERE key=?", (new, uid))
        c.execute("UPDATE OR REPLACE credit_marks SET show_key=? WHERE show_key=?", (new_path, old["file_path"]))
    orders = set_orders()
    if any(uid in v for v in orders.values()):
        set_setting("set_order", json.dumps({k: [new if u == uid else u for u in v] for k, v in orders.items()}))
    return new


# ---------------------------------------------------------------- settings

SECRET_SETTINGS = {"tmdb_key", "omdb_key", "fanart_key", "opensubtitles_key", "subtitlenexus_key", "tpdb_key", "deepl_key", "remote_token"}     # API keys: encrypted with Windows DPAPI at rest


def get_setting(key: str, default=None):
    try:
        r = conn().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    except sqlite3.OperationalError:       # before setup there is no settings table yet: everything is the default
        if db_exists():
            raise
        return default
    if not r:
        return default
    if key in SECRET_SETTINGS:
        from utils import secret
        return secret.unprotect(r["value"])
    return r["value"]


def set_setting(key: str, value) -> None:
    value = str(value)
    if key in SECRET_SETTINGS:
        from utils import secret
        value = secret.protect(value)
    with _tx() as c:
        c.execute("INSERT INTO settings (key, value) VALUES (?,?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def protect_secrets() -> int:
    """Encrypt API keys an older version saved as plain text. Returns how many were changed."""
    from utils import secret
    n = 0
    if not secret.available():
        return 0
    for key in SECRET_SETTINGS:
        r = conn().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        if r and r["value"] and not r["value"].startswith(secret.PREFIX):
            set_setting(key, r["value"])
            n += 1
    return n


MARKS = ("favourite", "watchlist")


def marks() -> dict[str, set]:
    """{"favourite": {card keys}, "watchlist": {card keys}}"""
    out = {k: set() for k in MARKS}
    for r in conn().execute("SELECT key, kind FROM marks"):
        out.setdefault(r["kind"], set()).add(r["key"])
    return out


def set_mark(keys, kind: str, on: bool) -> None:
    if kind not in MARKS:
        return
    with _tx() as c:
        if on:
            c.executemany("INSERT OR IGNORE INTO marks(key, kind) VALUES(?, ?)", [(k, kind) for k in keys])
        else:
            c.executemany("DELETE FROM marks WHERE key=? AND kind=?", [(k, kind) for k in keys])


def set_watched(uids, done: bool) -> None:
    """Mark files watched (finished, position kept at 0) or unwatched (history line removed)."""
    with _tx() as c:
        if done:
            c.executemany("INSERT INTO watch_history (media_uuid, profile_id, last_position, last_watched, is_completed) "
                          "VALUES (?,?,0,?,1) ON CONFLICT(media_uuid) DO UPDATE SET last_position=0, is_completed=1",
                          [(u, PROFILE, _now()) for u in uids])
        else:
            c.executemany("DELETE FROM watch_history WHERE media_uuid=?", [(u,) for u in uids])


def private_dirs() -> set:
    """Folders (tabs) marked private: hidden until you sign in (Settings > Privacy & Services > Lock)."""
    return {int(d) for d in hidden("private_dirs")}


def excluded_tags() -> list[str]:
    try:
        return list(json.loads(get_setting("analytics_excluded_tags", "[]")))
    except (ValueError, TypeError):
        return []


def set_excluded_tags(tags) -> None:
    set_setting("analytics_excluded_tags", json.dumps(sorted(set(tags))))


# ---------------------------------------------------------------- analytics / export / restore

def log_watch(uid: str, seconds: float) -> None:
    """Add really-watched seconds (time spent playing, not the furthest point reached) to today's total."""
    if seconds < 1:
        return
    with _tx() as c:
        c.execute("INSERT INTO watch_log (media_uuid, day, seconds) VALUES (?,?,?) "
                  "ON CONFLICT(media_uuid, day) DO UPDATE SET seconds=seconds+excluded.seconds",
                  (uid, datetime.now(timezone.utc).date().isoformat(), seconds))


def analytics(excluded=(), days: int = 7, excluded_dirs=()) -> dict:
    """Minutes watched per day, and top genres: rated genres first (average stars), then by watch time.
    Items carrying an excluded tag, or in an excluded folder, are left out of everything."""
    ex = list(excluded)
    skip = ""
    if ex:
        skip = ("AND NOT EXISTS (SELECT 1 FROM tags x WHERE x.media_uuid=l.media_uuid "
                f"AND x.tag_name IN ({','.join('?' * len(ex))})) ")
    dirs = [int(d) for d in excluded_dirs]
    if dirs:
        skip += ("AND NOT EXISTS (SELECT 1 FROM media_items mx WHERE mx.uuid=l.media_uuid "
                 f"AND mx.parent_directory_id IN ({','.join(str(d) for d in dirs)})) ")
    today = datetime.now(timezone.utc).date()
    since = (today - timedelta(days=days - 1)).isoformat()
    per_day = {r["d"]: r["s"] for r in conn().execute(
        f"SELECT l.day d, SUM(l.seconds) s FROM watch_log l WHERE l.day >= ? {skip}GROUP BY d", (since, *ex))}
    series = [((today - timedelta(days=days - 1 - i)).isoformat(),
               round(per_day.get((today - timedelta(days=days - 1 - i)).isoformat(), 0) / 60)) for i in range(days)]
    genres = [(r["name"], round(r["secs"] / 60), round(r["rating"], 1) if r["rating"] else None)
              for r in conn().execute(
        f"SELECT substr(g.tag_name,7) name, SUM(l.seconds) secs, AVG(CAST(substr(r.tag_name,8) AS REAL)) rating "
        f"FROM watch_log l JOIN tags g ON g.media_uuid=l.media_uuid AND g.tag_name LIKE 'genre:%' "
        f"LEFT JOIN tags r ON r.media_uuid=l.media_uuid AND r.tag_name LIKE 'rating:%' "
        f"WHERE 1=1 {skip}GROUP BY name ORDER BY rating IS NULL, rating DESC, secs DESC LIMIT 5", ex)]
    total = conn().execute(f"SELECT COALESCE(SUM(l.seconds),0) s FROM watch_log l WHERE 1=1 {skip}", ex).fetchone()["s"]
    by_day = {r["d"]: r["s"] for r in conn().execute(
        f"SELECT l.day d, SUM(l.seconds) s FROM watch_log l WHERE 1=1 {skip}GROUP BY d", ex)}
    watched = {d for d, secs in by_day.items() if secs >= 60}
    day = today if today.isoformat() in watched else today - timedelta(days=1)     # today not watched yet: still counts
    streak = 0
    while day.isoformat() in watched:
        streak, day = streak + 1, day - timedelta(days=1)
    best, run, prev = 0, 0, None
    for d in sorted(watched):
        cur = datetime.fromisoformat(d).date()
        run = run + 1 if prev and (cur - prev).days == 1 else 1
        best, prev = max(best, run), cur
    monday = today - timedelta(days=today.weekday())
    weeks = []
    for i in range(11, -1, -1):                         # the last 12 weeks, oldest first
        start = monday - timedelta(weeks=i)
        secs = sum(by_day.get((start + timedelta(days=k)).isoformat(), 0) for k in range(7))
        weeks.append((start.isoformat(), round(secs / 60)))
    titles = [(r["title"], r["media_type"], round(r["secs"] / 60)) for r in conn().execute(
        f"SELECT m.title title, m.media_type media_type, SUM(l.seconds) secs FROM watch_log l "
        f"JOIN media_items m ON m.uuid=l.media_uuid WHERE 1=1 {skip}GROUP BY l.media_uuid", ex)]
    top: dict[str, int] = {}
    for title, kind, mins in titles:                    # a series counts as one title
        name = series_title(title) if kind == "show" else title
        top[name] = top.get(name, 0) + mins
    finished = conn().execute("SELECT COUNT(*) n FROM watch_history WHERE is_completed=1").fetchone()["n"]
    return {"days": series, "genres": genres, "total_minutes": round(total / 60), "streak": streak, "best_streak": best,
            "weeks": weeks, "top_titles": sorted(top.items(), key=lambda t: -t[1])[:5], "finished": finished}


# ---------------------------------------------------------------- what the All tab and Insights leave out

def hidden(kind: str) -> list:
    """kind: all_dirs / all_tags (kept out of the All tab), insights_dirs (out of Insights). Insights' tags use
    excluded_tags() as before."""
    try:
        return list(json.loads(get_setting(f"hidden_{kind}", "[]")))
    except (TypeError, ValueError):
        return []


def unread_files() -> list[dict]:
    """Titles whose file has not been read for its own tags yet (added before 2.0.0): uuid and path."""
    return [dict(r) for r in conn().execute("SELECT uuid, file_path FROM media_items WHERE file_tags IS NULL OR file_tags NOT LIKE '%\"subs\"%' ORDER BY added_at DESC")]


def set_file_tags(pairs) -> None:
    """[(file_tags JSON, uuid)]"""
    with _tx() as c:
        c.executemany("UPDATE media_items SET file_tags=? WHERE uuid=?", list(pairs))


def set_hidden(kind: str, values) -> None:
    set_setting(f"hidden_{kind}", json.dumps(sorted(set(values), key=str)))


def visible_in_all(cards: list[dict], index: dict) -> list[dict]:
    """The All tab without the folders and tags you chose to keep out of it (each folder's own tab still shows them)."""
    dirs, tags = set(hidden("all_dirs")), set(hidden("all_tags"))
    if not (dirs or tags):
        return cards
    def shown(c):
        if c["parent_directory_id"] in dirs:
            return False
        info = index.get(c["uuid"], {})
        return not (tags & (set(info.get("tags", ())) | {"genre:" + g for g in info.get("genres", ())}))
    return [c for c in cards if shown(c)]


def export_user_data() -> dict:
    """What a .json backup held (made before 2.2.0): titles, tags, notes, history. Kept to test reading them back."""
    c = conn()
    return {
        "exported": _now(),
        "items": _rows(c.execute("SELECT uuid, file_path, title, synopsis, release_date FROM media_items")),
        "tags": _rows(c.execute("SELECT media_uuid, tag_name FROM tags")),
        "removed_tags": _rows(c.execute("SELECT media_uuid, tag_name FROM removed_tags")),
        "notes": _rows(c.execute("SELECT media_uuid, notes_text, last_edited FROM custom_notes")),
        "history": _rows(c.execute("SELECT * FROM watch_history")),
        "watch_log": _rows(c.execute("SELECT * FROM watch_log")),
        "intro_marks": _rows(c.execute("SELECT * FROM intro_marks")),
    }


def import_user_data(data: dict) -> dict:
    """Restore a backup. Only touches files that are in the library now; nothing is deleted."""
    known = {r["uuid"] for r in conn().execute("SELECT uuid FROM media_items")}
    count = {"items": 0, "tags": 0, "notes": 0, "history": 0}
    with _tx() as c:
        for i in data.get("items", []):
            if i.get("uuid") in known:
                c.execute("UPDATE media_items SET title=?, synopsis=?, release_date=? WHERE uuid=?",
                          (str(i.get("title") or ""), i.get("synopsis"), i.get("release_date"), i["uuid"]))
                count["items"] += 1
        for t in data.get("tags", []):
            if t.get("media_uuid") in known and isinstance(t.get("tag_name"), str):
                c.execute("INSERT INTO tags (media_uuid, tag_name) SELECT ?,? WHERE NOT EXISTS "
                          "(SELECT 1 FROM tags WHERE media_uuid=? AND tag_name=?)",
                          (t["media_uuid"], t["tag_name"], t["media_uuid"], t["tag_name"]))
                count["tags"] += 1
        for t in data.get("removed_tags", []):
            if t.get("media_uuid") in known and isinstance(t.get("tag_name"), str):
                c.execute(_REMOVED, (t["media_uuid"], t["tag_name"]))
                c.execute("DELETE FROM tags WHERE media_uuid=? AND tag_name=?", (t["media_uuid"], t["tag_name"]))
        for n in data.get("notes", []):
            if n.get("media_uuid") in known:
                c.execute("INSERT INTO custom_notes (media_uuid, notes_text, last_edited) VALUES (?,?,?) "
                          "ON CONFLICT(media_uuid) DO UPDATE SET notes_text=excluded.notes_text, "
                          "last_edited=excluded.last_edited", (n["media_uuid"], n.get("notes_text"), n.get("last_edited")))
                count["notes"] += 1
        for h in data.get("history", []):
            if h.get("media_uuid") in known:
                c.execute("INSERT INTO watch_history (media_uuid, profile_id, last_position, last_watched, is_completed) "
                          "VALUES (?,?,?,?,?) ON CONFLICT(media_uuid) DO UPDATE SET last_position=excluded.last_position, "
                          "last_watched=excluded.last_watched, is_completed=excluded.is_completed",
                          (h["media_uuid"], h.get("profile_id") or PROFILE, int(h.get("last_position") or 0),
                           h.get("last_watched") or _now(), int(h.get("is_completed") or 0)))
                count["history"] += 1
        for w in data.get("watch_log", []):
            if w.get("media_uuid") in known:
                c.execute("INSERT INTO watch_log (media_uuid, day, seconds) VALUES (?,?,?) "
                          "ON CONFLICT(media_uuid, day) DO UPDATE SET seconds=excluded.seconds",
                          (w["media_uuid"], w["day"], float(w["seconds"])))
        for m in data.get("intro_marks", []):
            c.execute("INSERT INTO intro_marks (show_key, start_sec, end_sec) VALUES (?,?,?) "
                      "ON CONFLICT(show_key) DO UPDATE SET start_sec=excluded.start_sec, end_sec=excluded.end_sec",
                      (m["show_key"], float(m["start_sec"]), float(m["end_sec"])))
    return count
