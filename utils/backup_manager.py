"""Backups, and moving to another computer: one kind of file for both.

A .mvault file is a zip: manifest.json, the whole database (settings included) and pictures. The ones made by
themselves each week (backups/vault-*.mvault, the newest 8) carry only the pictures you chose yourself; the one you
save to a file carries every picture. Either is restored the same way: say where the folders are now
(utils/moving.py), and the database is swapped in at the next start, so nothing changes under a running library.

A backup you name is yours: it is kept however many new ones come (names live in names.json beside them).
Backups from before 2.2.0 (vault-*.json: titles, tags, notes, history) can still be merged into the library."""
import json
import logging
import os
import shutil
import sqlite3
import tempfile
import threading
import time
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import database as db

log = logging.getLogger(__name__)
INTERVAL = timedelta(days=7)
KEEP = 8


def backup_dir() -> Path:
    return db.data_dir() / "backups"


def run_backup(why: str = "") -> Path:
    """Back up now. why: said in the list ("Before restoring"); "" for the weekly one and Back up now."""
    folder = backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"vault-{datetime.now():%Y%m%d-%H%M%S}.mvault"
    export_portable(out, everything=False, why=why)
    db.set_setting("last_backup", datetime.now(timezone.utc).isoformat())
    named = names()
    for old in [p for p in list_backups() if p.name not in named][KEEP:]:
        old.unlink()
    return out


def list_backups() -> list[Path]:
    """Newest first."""
    return sorted((p for p in backup_dir().glob("vault-*") if p.suffix in (".mvault", ".json")),
                  key=lambda p: p.stem, reverse=True)


def _names_file() -> Path:
    return backup_dir() / "names.json"


def names() -> dict:
    """file name -> the name you gave it."""
    try:
        out = json.loads(_names_file().read_text(encoding="utf-8"))
        return out if isinstance(out, dict) else {}
    except (OSError, ValueError):
        return {}


def _own(name: str) -> Path:
    """A backup in the backups folder by its file name, or ValueError (no paths from outside)."""
    p = backup_dir() / name
    if p.parent != backup_dir() or not p.name.startswith("vault-") or p.suffix not in (".mvault", ".json") or not p.is_file():
        raise ValueError(f"no backup called {name}")
    return p


def rename(name: str, label: str) -> None:
    """Give a backup a name ("Before the big cleanup"); an empty name takes it away (it can be pruned again)."""
    _own(name)
    label = " ".join((label or "").split())[:80]
    all_ = names()
    if label:
        all_[name] = label
    else:
        all_.pop(name, None)
    _names_file().write_text(json.dumps(all_, indent=1, ensure_ascii=False), encoding="utf-8")


def delete(name: str) -> None:
    _own(name).unlink()
    all_ = names()
    if all_.pop(name, None) is not None:
        _names_file().write_text(json.dumps(all_, indent=1, ensure_ascii=False), encoding="utf-8")


def describe() -> list[dict]:
    """The backups for Settings: {file, name (yours, or ""), when ("5 Dec 2026, 11:31"), size ("412 KB"),
    note}, newest first."""
    named, out = names(), []
    for p in list_backups():
        try:
            when = datetime.strptime(p.stem[6:], "%Y%m%d-%H%M%S")
            label = f"{when.day} {when:%b %Y, %H:%M}"
        except ValueError:
            label = p.stem
        note = "Titles, tags and notes only"
        if p.suffix == ".mvault":
            try:
                with zipfile.ZipFile(p) as z:
                    note = str(json.loads(z.read("manifest.json")).get("why") or "")
            except (OSError, ValueError, KeyError, zipfile.BadZipFile):
                note = "Damaged"
        kb = p.stat().st_size / 1024
        out.append({"file": p.name, "name": named.get(p.name, ""), "when": label, "note": note,
                    "size": f"{kb / 1024:.1f} MB" if kb >= 1024 else f"{max(1, round(kb))} KB"})
    return out


def restore_backup(path) -> dict:
    """Merge a .json backup (from before 2.2.0) into the library. Returns how many titles, tags, notes and history rows were applied."""
    path = Path(path)
    if path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("backup file is unexpectedly large")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("not a MediaVault backup")
    return db.import_user_data(data)


def is_due() -> bool:
    last = db.get_setting("last_backup")
    if not last:
        return True
    return datetime.now(timezone.utc) - datetime.fromisoformat(last) >= INTERVAL


def start() -> threading.Thread:
    """Daemon thread: checks every 6 hours, so a backup lands within a week even if the app stays open."""
    def loop():
        stop = threading.Event()
        while True:
            try:
                if is_due():
                    run_backup()
            except Exception:
                log.exception("backup failed")
            stop.wait(6 * 3600)

    t = threading.Thread(target=loop, daemon=True, name="backup")
    t.start()
    return t


# ------------------------------------------------------------ writing and reading .mvault files

PORTABLE_VERSION = 1
MAX_PORTABLE = 8 * 2 ** 30       # refuse anything bigger than 8 GB
_EXT = (".webp", ".png", ".jpg", ".jpeg", ".srt", ".json")
_REMADE = {"cards", "box", "readable"}      # parts of the cache made again from the other pictures
_APP = ("cache", "people", "folders")       # picture folders inside MediaVault's own data folder


def pending_restore_path() -> Path:
    return db.data_dir() / "restore-pending.db"


def _pictures(everything: bool) -> list[tuple[str, Path, list[str]]]:
    """[(kind, folder, files relative to it)]: the pictures beside your videos ("assets") and MediaVault's own.
    everything False: only the ones you chose yourself, which nothing could download again."""
    from utils import cleanup, scraper
    folders = {("assets", scraper._assets(it)) for it in db.list_media(None, everything=True) if it["media_type"] != "clip"}
    out = []
    for kind, folder in sorted(folders) + [(k, db.data_dir() / k) for k in _APP]:
        if not folder.is_dir():
            continue
        names = []
        for p in folder.iterdir():
            if p.is_dir():
                if everything and p.name not in _REMADE:       # a title's Gallery, actor photos
                    names += [f"{p.name}/{q.name}" for q in p.iterdir() if q.is_file()]
            elif everything or kind in ("people", "folders") or p.name.endswith(tuple("." + y for y in cleanup.YOURS)):
                names.append(p.name)
        names = sorted(n for n in names if Path(n).suffix.lower() in _EXT)
        if names:
            out.append((kind, folder, names))
    return out


def export_portable(dest, everything: bool = True, why: str = "", step=lambda name: None) -> dict:
    """Write a backup to `dest`. Returns counts. A backup that fails halfway leaves nothing behind."""
    from utils import secret
    dest = Path(dest)
    part = dest.with_name(dest.name + ".part")
    art = _pictures(everything)
    manifest = {"app": "Media Vault", "version": PORTABLE_VERSION, "exported": datetime.now(timezone.utc).isoformat(),
                "why": why, "seal": secret.protect(_SEAL), "art": []}
    files = 0
    try:
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "media_vault.db"
            src, out = sqlite3.connect(db.db_path()), sqlite3.connect(copy)
            with out:
                src.backup(out)          # a consistent copy, even while the library is in use
            src.close()
            out.close()
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(copy, "media_vault.db")
                for i, (kind, folder, names) in enumerate(art):
                    step(str(folder))
                    kept = []
                    for n in names:
                        try:                          # pictures are compressed already: stored as they are
                            z.write(folder / n, f"art/{i}/{n}", zipfile.ZIP_STORED)
                            kept.append(n)
                        except FileNotFoundError:
                            pass                      # deleted meanwhile
                    manifest["art"].append({"index": i, "kind": kind, "folder": str(folder), "files": kept})
                    files += len(kept)
                z.writestr("manifest.json", json.dumps(manifest, indent=1))
        os.replace(part, dest)
    finally:
        part.unlink(missing_ok=True)
    return {"folders": len(art), "files": files, "bytes": dest.stat().st_size}


_SEAL = "MediaVault"             # encrypted like an API key: unreadable means another PC (or Windows account) made it


@contextmanager
def _opened(src):
    """(zip, manifest, its database copied out and open), checked to be ours before anything is used."""
    src = Path(src)
    if src.stat().st_size > MAX_PORTABLE:
        raise ValueError("file is too large to be a MediaVault backup")
    try:
        z = zipfile.ZipFile(src)
    except zipfile.BadZipFile:
        raise ValueError("not a MediaVault backup") from None
    with z, tempfile.TemporaryDirectory() as tmp:
        if not {"manifest.json", "media_vault.db"} <= set(z.namelist()):
            raise ValueError("not a MediaVault backup")
        manifest = json.loads(z.read("manifest.json"))
        if manifest.get("app") != "Media Vault" or int(manifest.get("version", 0)) > PORTABLE_VERSION:
            raise ValueError("backup is from an unknown or newer version")
        z.extract("media_vault.db", tmp)
        c = sqlite3.connect(Path(tmp) / "media_vault.db")
        try:
            tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"media_items", "scanned_directories", "settings"} <= tables:
                raise ValueError("backup database is not a MediaVault library")
            c.execute("PRAGMA foreign_keys=ON")
            yield z, manifest, c
        finally:
            c.close()


def _keys_lost(c) -> list[str]:
    """API keys in a backup that this PC cannot read."""
    from utils import secret
    stored = {k: v for k, v in c.execute("SELECT key, value FROM settings").fetchall() if k in db.SECRET_SETTINGS and v}
    return [k for k, v in stored.items() if not secret.unprotect(v)]


def _other_pc(manifest: dict, c) -> bool:
    from utils import secret
    seal = manifest.get("seal")
    return secret.unprotect(seal) != _SEAL if seal else bool(_keys_lost(c))


def inspect(src) -> dict:
    """What is in a backup, and where its folders are on this PC: {when, titles, pictures, otherPc, keysLost, folders}."""
    from utils import moving
    with _opened(src) as (_z, manifest, c):
        found, titles = moving.folders(c), c.execute("SELECT COUNT(*) FROM media_items").fetchone()[0]
        other, lost = _other_pc(manifest, c), [k for k in _keys_lost(c) if k != "remote_token"]
    try:
        when = datetime.fromisoformat(manifest.get("exported", "")).astimezone()
        when = f"{when.day} {when:%b %Y, %H:%M}"
    except ValueError:
        when = ""
    here = [{"tab": d["tab_name"], "path": d["folder_path"]} for d in db.list_directories()] if db.db_exists() else []
    return {"when": when, "titles": titles, "pictures": sum(len(a.get("files", [])) for a in manifest.get("art", [])),
            "otherPc": other, "keysLost": lost, "folders": moving.locate(found, here)}


def _forget_other_pc(c) -> None:
    """What only worked on the PC the backup came from: its encrypted keys, its Windows Hello sign-in (it would lock
    you out here) and its window positions. A password, security keys and phone passkeys keep working."""
    drop = [*_keys_lost(c), "window_geometry", "player_geometry", "player_window_size"]
    r = c.execute("SELECT value FROM settings WHERE key='app_lock'").fetchone()
    with c:
        c.executemany("DELETE FROM settings WHERE key=?", [(k,) for k in drop])
        try:
            lock = json.loads(r[0]) if r and r[0] else None
            if isinstance(lock, dict) and lock.get("keys"):
                lock["keys"] = [k for k in lock["keys"] if k.get("kind") != "hello"]
                c.execute("UPDATE settings SET value=? WHERE key='app_lock'", (json.dumps(lock),))
        except ValueError:
            pass


def import_portable(src, places: dict | None = None) -> dict:
    """Get a backup ready: its folders pointed at `places` ({folder id: path on this PC}), its pictures put back where
    those folders exist, and its database staged to replace the current one at the next start."""
    from utils import moving
    with _opened(src) as (z, manifest, c):
        old = {i: p for i, p in c.execute("SELECT id, folder_path FROM scanned_directories")}
        ids = moving.relocate(c, places or {})
        roots = {i: p for i, p in c.execute("SELECT id, folder_path FROM scanned_directories")}
        move = moving.mover({p: roots[i] for i, p in old.items()})
        if _other_pc(manifest, c):
            _forget_other_pc(c)
        inside, restored, skipped = set(z.namelist()), 0, 0
        for entry in manifest.get("art", []):
            folder = Path(str(entry.get("folder", "")))
            kind = entry.get("kind") or ("cache" if folder.name == "cache" else "assets")     # no kind: before 2.2.0
            if kind in _APP:
                folder, ok = db.data_dir() / kind, True
            else:         # only the artwork folder of a library folder that exists on this PC
                folder = Path(move(str(folder)))
                ok = folder.name == ".vault-assets" and folder.parent.is_dir() and any(
                    moving._under(str(folder.parent), r) is not None for r in roots.values())
            for n in entry.get("files", []):
                arc, bits = f"art/{int(entry.get('index', -1))}/{n}", n.split("/")
                if not ok or len(bits) > 2 or any(b in ("", ".", "..") or "\\" in b or ":" in b for b in bits) \
                        or Path(n).suffix.lower() not in _EXT or arc not in inside:
                    skipped += 1
                    continue
                if kind == "cache":                    # a home video's pictures are named after its id
                    uid, dot, rest = bits[0].partition(".")
                    bits[0] = ids.get(uid, uid) + dot + rest
                out = folder.joinpath(*bits)
                try:
                    out.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(arc) as fin, open(out, "wb") as fout:
                        shutil.copyfileobj(fin, fout)
                    restored += 1
                except OSError:
                    log.warning("could not put back %s", out, exc_info=True)
                    skipped += 1
        half = pending_restore_path().with_suffix(".part")     # never a half-written file under the name start-up looks for
        half.unlink(missing_ok=True)
        staged = sqlite3.connect(half)
        with staged:
            c.backup(staged)
        staged.close()
        os.replace(half, pending_restore_path())
    return {"art": restored, "skipped": skipped, "moved": len(ids)}


def apply_pending_restore() -> bool:
    """At start-up, before the database is opened: swap in a staged backup. The database it replaces is kept
    (the last one only; the backup made just before restoring is in the list)."""
    staged = pending_restore_path()
    if not staged.exists():
        return False
    current = Path(db.db_path())
    if current.exists():
        backup_dir().mkdir(parents=True, exist_ok=True)
        kept = backup_dir() / f"before-restore-{datetime.now():%Y%m%d-%H%M%S}.db"
        shutil.copy2(current, kept)
        for older in backup_dir().glob("before-restore-*.db"):
            if older != kept:
                older.unlink(missing_ok=True)
    for attempt in range(20):                # the copy that asked for the restart may still be closing
        try:
            for extra in ("-wal", "-shm"):
                Path(str(current) + extra).unlink(missing_ok=True)
            os.replace(staged, current)
            return True
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.5)
