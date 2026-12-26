"""Library folders that live somewhere else now: a new drive, another drive letter, another computer.

A title's id is made from its path, so moving a folder means giving every title in it a new id and carrying its
tags, notes, history, cast, marks and order along. relocate() does that inside one transaction, for the library that
is open and for one waiting in a backup. The files themselves are never touched.
"""
import json
import os
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import database as db

# every column that holds a title's id, a folder or a card's key ("show:<folder>")
_KEYS = (("scanned_directories", "folder_path"), ("media_items", "file_path"), ("media_items", "uuid"),
         ("tags", "media_uuid"), ("removed_tags", "media_uuid"), ("custom_notes", "media_uuid"),
         ("watch_history", "media_uuid"), ("watch_log", "media_uuid"), ("cast_members", "owner"), ("marks", "key"),
         ("intro_marks", "show_key"), ("credit_marks", "show_key"), ("episode_gaps", "folder"),
         ("ignored_issues", "issue_key"))


def _key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _under(path: str, root: str) -> str | None:
    """`path` relative to root ("" = root itself), or None when it is not inside it."""
    p, r = _key(path), _key(root)
    if p == r:
        return ""
    r = r.rstrip(os.sep) + os.sep                    # a whole drive ("D:\\") already ends with one
    return os.path.normpath(path)[len(r):] if p.startswith(r) else None


def mover(roots: dict[str, str]):
    """path -> where it is now. roots: {old folder: new folder}; the deepest folder a path is in decides."""
    order = sorted(roots.items(), key=lambda kv: -len(_key(kv[0])))

    def move(path: str) -> str:
        for old, new in order:
            rel = _under(path, old)
            if rel is not None:
                return os.path.join(new, rel) if rel else new
        return path
    return move


# ---------------------------------------------------------------- where are they now?

def folders(c: sqlite3.Connection) -> list[dict]:
    """Each library folder of a database with its files, relative to it: {id, tab, path, files}."""
    out = []
    for i, tab, path in c.execute("SELECT id, tab_name, folder_path FROM scanned_directories ORDER BY sort_order, id").fetchall():
        rels = [_under(r[0], path) for r in c.execute("SELECT file_path FROM media_items WHERE parent_directory_id=?", (i,))]
        out.append({"id": i, "tab": tab, "path": path, "files": [r for r in rels if r]})
    return out


def count(files: list[str], place: str) -> int:
    """How many of a folder's files are in `place`."""
    if not os.path.isdir(place):
        return 0
    with ThreadPoolExecutor(16) as pool:               # a network drive answers slowly, but answers many at once
        return sum(pool.map(lambda f: os.path.isfile(os.path.join(place, f)), files))


def _best(folder: dict, places) -> dict:
    """The place that holds most of the folder's files. {place, found}: place "" when none does."""
    best, seen = {"place": "", "found": 0}, set()
    for p in places:
        if not p or _key(p) in seen:
            continue
        seen.add(_key(p))
        n = count(folder["files"], p)
        if n > best["found"] or (not folder["files"] and not best["place"] and os.path.isdir(p)):
            best = {"place": db.norm(p), "found": n}
        if n and n == len(folder["files"]):
            break
    return best


def _elsewhere(path: str) -> list[str]:
    """The same folder on this PC's other drives, and in your own user folder when it was in one."""
    out = []
    drive, rest = os.path.splitdrive(path)
    if drive and hasattr(os, "listdrives"):
        out += [d.rstrip("\\") + rest for d in os.listdrives()]
    if m := re.match(r"(?i)^(?:[a-z]:\\users|/home|/Users)[\\/][^\\/]+[\\/](.+)$", path):
        out.append(str(Path.home() / m.group(1)))
    return out


def locate(found: list[dict], also=()) -> list[dict]:
    """Fills in {place, found} for each folder: where it was, else the likeliest other place.
    also: [{tab, path}] of the library that is open now (a backup from before a move)."""
    for f in found:
        f.update(_best(f, [f["path"], *(a["path"] for a in also if a["tab"] == f["tab"]), *_elsewhere(f["path"])]))
    return found


def choose(found: list[dict], folder_id: int, picked: str) -> bool:
    """You pointed at `picked` for one folder (the folder itself, or the drive or folder it is in). Folders that are
    still missing are looked for beside it. False when none of its videos are there."""
    f = next(x for x in found if x["id"] == folder_id)
    name = os.path.basename(f["path"].rstrip("\\/"))
    got = _best(f, [picked, os.path.join(picked, name) if name else ""])
    if not got["place"]:
        return False
    f.update(got)
    old, new = f["path"], got["place"]
    pairs = [(old, new)]
    while os.path.basename(old) and _key(os.path.basename(old)) == _key(os.path.basename(new)):
        old, new = os.path.dirname(old), os.path.dirname(new)
        pairs.append((old, new))
    if (os.path.dirname(f["path"]), os.path.dirname(got["place"])) not in pairs:      # renamed: its neighbours kept their names
        pairs.append((os.path.dirname(f["path"]), os.path.dirname(got["place"])))
    for other in found:
        if other is not f and other["found"] < max(1, len(other["files"])):
            better = _best(other, [os.path.join(b, rel) if rel else b for a, b in pairs
                                   if (rel := _under(other["path"], a)) is not None])
            if better["place"] and (better["found"] > other["found"] or not other["place"]):
                other.update(better)
    return True


# ---------------------------------------------------------------- moving them

def relocate(c: sqlite3.Connection, places: dict[int, str]) -> dict[str, str]:
    """Point library folders at where they are now. places: {folder id: its new path}. Returns {old id: new id} of
    every title that moved. All of it happens, or nothing. c: an open database with foreign keys on."""
    dirs = {r[0]: r[1] for r in c.execute("SELECT id, folder_path FROM scanned_directories")}
    now = {i: db.norm(places.get(i) or p) for i, p in dirs.items()}
    taken: dict[str, int] = {}
    for i, p in now.items():
        if _key(p) in taken:
            raise ValueError(f"{p} is already another tab's folder. Remove that tab first.")
        taken[_key(p)] = i
    move = mover({p: now[i] for i, p in dirs.items() if now[i] != p} | {p: p for i, p in dirs.items() if now[i] == p})
    ids = {}
    for uid, path in c.execute("SELECT uuid, file_path FROM media_items").fetchall():
        new = move(path)
        if new != path:
            ids[uid] = db.file_id(new)

    def key(s: str) -> str:
        if s in ids:
            return ids[s]
        if s.startswith("show:"):
            return "show:" + move(s[5:])
        return move(s) if os.path.isabs(s) else s

    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}   # an older backup has fewer
    with c:
        c.execute("BEGIN")                                    # the pragma only lasts for a transaction that is open
        c.execute("PRAGMA defer_foreign_keys=ON")             # parent and children change inside one transaction
        for table, col in _KEYS:
            if table not in tables:
                continue
            olds = [r[0] for r in c.execute(f"SELECT DISTINCT {col} FROM {table} WHERE {col} IS NOT NULL").fetchall()]
            changed = [(key(o), o) for o in olds if key(o) != o]
            moving = {o for _n, o in changed}
            # something already sits at the new place (scanned there before you said where it moved): yours wins
            c.executemany(f"DELETE FROM {table} WHERE {col}=?", [(n,) for n, _o in changed if n not in moving])
            # in two steps, so folders can trade places without meeting halfway
            c.executemany(f"UPDATE {table} SET {col}='?'||? WHERE {col}=?", changed)
            c.execute(f"UPDATE {table} SET {col}=substr({col},2) WHERE substr({col},1,1)='?'")
        for name, fix in (("set_order", lambda v: {k: [ids.get(u, u) for u in us] for k, us in v.items()}),
                          ("vr_formats", lambda v: {os.path.normcase(move(k)): x for k, x in v.items()})):
            r = c.execute("SELECT value FROM settings WHERE key=?", (name,)).fetchone()
            try:
                c.execute("UPDATE settings SET value=? WHERE key=?", (json.dumps(fix(json.loads(r[0]))), name)) if r else None
            except (TypeError, ValueError, AttributeError):
                pass                                          # not readable: left as it was
    return ids


def rename_pictures(ids: dict[str, str]) -> None:
    """Pictures the app keeps itself (home videos) are named after the title's id: they follow it."""
    cache = db.data_dir() / "cache"
    for p in list(cache.iterdir()) if ids and cache.is_dir() else ():
        uid, dot, rest = p.name.partition(".")
        if dot and uid in ids and not (cache / f"{ids[uid]}.{rest}").exists():
            p.rename(cache / f"{ids[uid]}.{rest}")
