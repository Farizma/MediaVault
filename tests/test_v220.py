"""2.2.0: one kind of backup, and folders that can move (another drive, another computer) with everything attached."""
import json
import os
import shutil
import sys
import tempfile
import time
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import database as db  # noqa: E402
from utils import backup_manager as bm, moving, secret  # noqa: E402


class Library(unittest.TestCase):
    """Two "drives": Movies and TV on the first, with a tab inside a tab."""
    def setUp(self):
        self.old_env = os.environ["LOCALAPPDATA"]
        self.pc(tempfile.mkdtemp())
        db.init_db()
        self.d = Path(tempfile.mkdtemp())
        self.films = self.d / "Movies"
        self.a = self.add(self.films, "Movies", ["A.mkv", "Sub/B.mkv"])
        self.tv = self.add(self.d / "TV", "TV", ["Show/S01E01.mkv", "Show/S01E02.mkv"], "show")
        self.inner = self.add(self.films / "Home", "Home", ["clip.mp4"], "clip")
        self.uid = db.file_id(self.films / "A.mkv")

    def tearDown(self):
        self.pc(self.old_env)

    def pc(self, folder):
        db.close_thread_connection()
        os.environ["LOCALAPPDATA"] = str(folder)

    def add(self, folder, tab, names, kind="movie"):
        did = db.add_directory(str(folder), tab, False)
        for n in names:
            p = folder / n
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"x")
            self.item(p, did, kind)
        return did

    def item(self, p, did, kind="movie"):
        db.add_items([{"uuid": db.file_id(p), "file_path": db.norm(p), "parent_directory_id": did, "title": p.stem,
                       "media_type": kind}])

    def fill(self):
        show, clip = str(self.d / "TV" / "Show"), db.file_id(self.films / "Home" / "clip.mp4")
        db.add_items([], [(self.uid, "Rainy")])
        with db._tx() as c:
            c.execute("INSERT INTO removed_tags VALUES (?,?)", (self.uid, "auto:4K"))
            c.execute("INSERT INTO custom_notes VALUES (?,?,?)", (self.uid, "my note", "2026"))
            c.execute("INSERT INTO watch_history VALUES (?,?,?,?,?)", (self.uid, "main", 42, "2026", 0))
            c.execute("INSERT INTO watch_log VALUES (?,?,?)", (self.uid, "2026-01-01", 9))
            c.execute("INSERT INTO marks VALUES (?,?)", (self.uid, "favourite"))
            c.execute("INSERT INTO marks VALUES (?,?)", ("show:" + show, "watchlist"))
            c.execute("INSERT INTO cast_members VALUES (?,0,1,'Ana','')", ("show:" + show,))
            c.execute("INSERT INTO intro_marks VALUES (?,1,2)", (show,))
            c.execute("INSERT INTO credit_marks VALUES (?,30)", (str(self.films / "A.mkv"),))
            c.execute("INSERT INTO ignored_issues VALUES ('duplicate','movie:a:2020')")
        db.set_setting("set_order", json.dumps({"7": [self.uid, "other"]}))
        db.set_setting("vr_formats", json.dumps({os.path.normcase(str(self.films / "A.mkv")): "sbs"}))
        cache = db.data_dir() / "cache"
        cache.mkdir(exist_ok=True)
        (cache / f"{clip}.front.webp").write_bytes(b"mine")
        (cache / f"{clip}.webp").write_bytes(b"scraped")
        art = self.films / ".vault-assets"
        (art / "A.gallery").mkdir(parents=True)
        for n in ("A.webp", "A.front.webp", "A.gallery/1.webp"):
            (art / n).write_bytes(n.encode())
        (db.data_dir() / "people").mkdir()
        (db.data_dir() / "people" / "3.webp").write_bytes(b"face")

    def check(self, root):
        """Everything fill() attached is attached to the same videos under `root`."""
        c, uid, show = db.conn(), db.file_id(root / "Movies" / "A.mkv"), str(root / "TV" / "Show")
        one = lambda q, *a: (c.execute(q, a).fetchone() or [None])[0]  # noqa: E731
        self.assertEqual(one("SELECT file_path FROM media_items WHERE uuid=?", uid), str(root / "Movies" / "A.mkv"))
        self.assertEqual(one("SELECT tag_name FROM tags WHERE media_uuid=?", uid), "Rainy")
        self.assertEqual(one("SELECT tag_name FROM removed_tags WHERE media_uuid=?", uid), "auto:4K")
        self.assertEqual(one("SELECT notes_text FROM custom_notes WHERE media_uuid=?", uid), "my note")
        self.assertEqual(one("SELECT last_position FROM watch_history WHERE media_uuid=?", uid), 42)
        self.assertEqual(one("SELECT seconds FROM watch_log WHERE media_uuid=?", uid), 9)
        self.assertEqual(db.marks(), {"favourite": {uid}, "watchlist": {"show:" + show}})
        self.assertEqual(one("SELECT name FROM cast_members WHERE owner=?", "show:" + show), "Ana")
        self.assertEqual(db.get_intro(show), (1, 2))
        self.assertEqual(one("SELECT left_sec FROM credit_marks WHERE show_key=?", str(root / "Movies" / "A.mkv")), 30)
        self.assertEqual(one("SELECT issue_key FROM ignored_issues"), "movie:a:2020")
        self.assertEqual(json.loads(db.get_setting("set_order")), {"7": [uid, "other"]})
        self.assertEqual(json.loads(db.get_setting("vr_formats")), {os.path.normcase(str(root / "Movies" / "A.mkv")): "sbs"})
        self.assertEqual(one("SELECT COUNT(*) FROM media_items"), 5)
        self.assertEqual(one("SELECT COUNT(*) FROM media_items WHERE file_path LIKE '?%' OR uuid LIKE '?%'"), 0)
        self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(), [])
        clip = db.file_id(root / "Movies" / "Home" / "clip.mp4")
        self.assertEqual((db.data_dir() / "cache" / f"{clip}.front.webp").read_bytes(), b"mine")

    def moved(self):
        e = Path(tempfile.mkdtemp()) / "Media"
        shutil.move(str(self.d), str(e))
        return e


class MoveTests(Library):
    def test_pick_one_folder_and_the_rest_are_found_beside_it(self):
        self.fill()
        e = self.moved()
        found = moving.locate(moving.folders(db.conn()))
        self.assertEqual([f["place"] for f in found], ["", "", ""])
        self.assertFalse(moving.choose(found, self.a, str(e / "TV")))                  # not its videos
        self.assertTrue(moving.choose(found, self.a, str(e)))                          # the folder it is in will do
        self.assertEqual({f["tab"]: f["place"] for f in found},
                         {"Movies": str(e / "Movies"), "TV": str(e / "TV"), "Home": str(e / "Movies" / "Home")})
        ids = moving.relocate(db.conn(), {f["id"]: f["place"] for f in found})
        moving.rename_pictures(ids)
        self.assertEqual(len(ids), 5)
        self.check(e)

    def test_a_renamed_folder_still_finds_its_neighbours(self):
        e = self.moved()
        (e / "Movies").rename(e / "Films")
        found = moving.locate(moving.folders(db.conn()))
        self.assertTrue(moving.choose(found, self.a, str(e / "Films")))
        self.assertEqual({f["tab"]: f["place"] for f in found},
                         {"Movies": str(e / "Films"), "TV": str(e / "TV"), "Home": str(e / "Films" / "Home")})

    def test_two_folders_trade_places(self):
        self.fill()
        a, b = str(self.films), str(self.d / "TV")
        moving.relocate(db.conn(), {self.a: b, self.tv: a})
        paths = {d["tab_name"]: d["folder_path"] for d in db.list_directories()}
        self.assertEqual((paths["Movies"], paths["TV"]), (b, a))
        uid = db.file_id(os.path.join(b, "A.mkv"))
        self.assertEqual(db.get_media(uid)["title"], "A")
        self.assertEqual(db.get_intro(os.path.join(a, "Show")), (1, 2))
        self.assertEqual(db.get_media(db.file_id(self.films / "Home" / "clip.mp4"))["parent_directory_id"], self.inner)   # not moved

    def test_scanned_at_the_new_place_already(self):
        self.fill()
        e = self.d / "New"
        other = self.add(e, "Everything", ["Movies/A.mkv"])
        db.add_items([], [(db.file_id(e / "Movies" / "A.mkv"), "stranger")])
        moving.relocate(db.conn(), {self.a: str(e / "Movies")})
        it = db.get_media(db.file_id(e / "Movies" / "A.mkv"))
        self.assertEqual(it["parent_directory_id"], self.a)                             # yours, not the fresh scan's
        self.assertEqual([r[0] for r in db.conn().execute("SELECT tag_name FROM tags")], ["Rainy"])
        with self.assertRaisesRegex(ValueError, "already another tab"):
            moving.relocate(db.conn(), {self.tv: str(e)})
        self.assertEqual(db.get_directory(self.tv)["folder_path"], str(self.d / "TV"))  # nothing half done
        db.remove_directory(other)

    @unittest.skipUnless(os.name == "nt", "Windows paths")
    def test_drive_letters(self):
        move = moving.mover({"D:\\": "E:\\", "D:\\TV": "F:\\TV"})
        self.assertEqual(move("d:\\Movies\\A.mkv"), "E:\\Movies\\A.mkv")
        self.assertEqual(move("D:\\TV\\A.mkv"), "F:\\TV\\A.mkv")

    @unittest.skipUnless(os.name == "nt", "real drive letters")
    def test_a_drive_that_changed_its_letter_is_found_by_itself(self):
        import subprocess
        free = [f"{c}:" for c in "QRSTUVW" if not os.path.exists(f"{c}:\\")][:2]
        subst = lambda *a: subprocess.run(["subst", *a], check=True)  # noqa: E731
        real = Path(tempfile.mkdtemp())
        subst(free[0], str(real))
        self.addCleanup(lambda: [subprocess.run(["subst", x, "/D"], capture_output=True) for x in free])
        root = Path(free[0] + "\\")
        did = self.add(root / "Films", "Letter", ["Z.mkv"])
        whole = self.add(root, "Whole drive", ["Y.mkv"])
        subst(free[0], "/D")
        subst(free[1], str(real))
        found = {f["id"]: f for f in moving.locate(moving.folders(db.conn()))}
        self.assertEqual((found[did]["place"], found[whole]["place"]), (free[1] + "\\Films", free[1] + "\\"))
        moving.relocate(db.conn(), {did: found[did]["place"], whole: found[whole]["place"]})
        self.assertEqual(db.get_media(db.file_id(free[1] + "\\Y.mkv"))["parent_directory_id"], whole)
        self.assertEqual(db.get_media(db.file_id(free[1] + "\\Films\\Z.mkv"))["parent_directory_id"], did)

    def test_drive_letters_anywhere(self):
        import ntpath
        with mock.patch.object(moving, "os", types.SimpleNamespace(path=ntpath, sep="\\")):
            move = moving.mover({"D:\\": "E:\\", "D:\\TV": "F:\\TV"})
            self.assertEqual(move("d:\\Movies\\A.mkv"), "E:\\Movies\\A.mkv")
            self.assertEqual(move("D:\\TV\\A.mkv"), "F:\\TV\\A.mkv")
            self.assertEqual(move("D:\\TV2\\A.mkv"), "E:\\TV2\\A.mkv")


class BackupTests(Library):
    def start_again(self):
        db.close_thread_connection()
        self.assertTrue(bm.apply_pending_restore())
        db.init_db()

    def test_to_another_computer(self):
        self.fill()
        db.set_setting("theme", "noir")
        db.set_setting("app_lock", json.dumps({"password": "p", "keys": [{"id": 1, "kind": "hello"}, {"id": 2, "kind": "key"}]}))
        with db._tx() as c:
            c.execute("INSERT OR REPLACE INTO settings VALUES ('tmdb_key', 'dpapi:AAAA')")
        out = Path(tempfile.mkdtemp()) / "all.mvault"
        with mock.patch.object(secret, "protect", lambda t: "dpapi:AAAA"):
            n = bm.export_portable(out)
        self.assertEqual(n["files"], 6)
        shutil.rmtree(self.films / ".vault-assets")
        e = self.moved()
        self.pc(tempfile.mkdtemp())                                     # nothing set up there: not even a database
        info = bm.inspect(out)
        self.assertFalse(db.db_exists())
        self.assertEqual((info["titles"], info["pictures"], info["otherPc"], info["keysLost"]), (5, 6, True, ["tmdb_key"]))
        moving.choose(info["folders"], self.a, str(e / "Movies"))
        bm.import_portable(out, {f["id"]: f["place"] for f in info["folders"]})
        self.start_again()
        self.check(e)
        self.assertEqual(db.get_setting("theme"), "noir")
        self.assertIsNone(db.get_setting("tmdb_key"))
        self.assertEqual([k["kind"] for k in json.loads(db.get_setting("app_lock"))["keys"]], ["key"])
        for f in ("A.webp", "A.front.webp", "A.gallery/1.webp"):
            self.assertEqual((e / "Movies" / ".vault-assets" / f).read_bytes(), f.encode())
        self.assertEqual((db.data_dir() / "people" / "3.webp").read_bytes(), b"face")

    def test_the_weekly_one_restores_everything_too(self):
        self.fill()
        db.set_setting("app_lock", json.dumps({"keys": [{"id": 1, "kind": "hello"}]}))
        made = bm.run_backup("Before moving folders")
        self.assertEqual(made.suffix, ".mvault")
        row = bm.describe()[0]
        self.assertEqual((row["file"], row["note"]), (made.name, "Before moving folders"))
        with zipfile.ZipFile(made) as z:
            pictures = {n.split("/", 2)[2] for n in z.namelist() if n.startswith("art/")}
        self.assertEqual({p.split(".", 1)[1] for p in pictures}, {"front.webp", "webp"})
        self.assertNotIn("A.webp", pictures)                             # scraped: can be downloaded again
        e = self.moved()
        db.remove_directory(self.a)
        info = bm.inspect(made)
        moving.choose(info["folders"], self.tv, str(e))
        bm.import_portable(made, {f["id"]: f["place"] for f in info["folders"]})
        self.start_again()
        self.check(e)
        self.assertEqual(len(json.loads(db.get_setting("app_lock"))["keys"]), 1)       # the same PC: the lock stays
        self.assertEqual(len(list(bm.backup_dir().glob("before-restore-*.db"))), 1)

    def test_a_backup_from_before_a_move_knows_where_the_folder_is_now(self):
        self.fill()
        made = bm.run_backup()
        e = self.moved()
        moving.relocate(db.conn(), {self.a: str(e / "Movies"), self.tv: str(e / "TV"), self.inner: str(e / "Movies" / "Home")})
        self.assertEqual([f["place"] for f in bm.inspect(made)["folders"]],
                         [str(e / "Movies"), str(e / "TV"), str(e / "Movies" / "Home")])

    def test_old_backups(self):
        old = bm.backup_dir() / "vault-20260101-120000.json"
        old.parent.mkdir(parents=True, exist_ok=True)
        old.write_text(json.dumps({"items": [{"uuid": self.uid, "title": "Old title"}]}), encoding="utf-8")
        self.assertEqual(bm.restore_backup(old)["items"], 1)
        self.assertEqual(bm.describe()[0]["note"], "Titles, tags and notes only")
        v1 = Path(tempfile.mkdtemp()) / "old.mvault"                     # 2.1.1's: no kind, no seal
        self.fill()
        bm.export_portable(v1)
        with zipfile.ZipFile(v1) as z:
            data = {n: z.read(n) for n in z.namelist()}
        m = json.loads(data["manifest.json"])
        m = {"app": m["app"], "version": 1, "exported": m["exported"],
             "art": [{k: a[k] for k in ("index", "folder", "files")} for a in m["art"] if a["kind"] in ("assets", "cache")]}
        with zipfile.ZipFile(v1, "w") as z:
            for n, b in {**data, "manifest.json": json.dumps(m)}.items():
                z.writestr(n, b)
        shutil.rmtree(self.films / ".vault-assets")
        bm.import_portable(v1)
        self.assertTrue((self.films / ".vault-assets" / "A.front.webp").exists())
        self.start_again()
        self.check(self.d)

    def test_restarting_while_the_old_copy_is_still_closing(self):
        import subprocess
        self.fill()
        bm.import_portable(bm.run_backup())
        db.close_thread_connection()
        hold = subprocess.Popen([sys.executable, "-c", "import sqlite3,sys,time; c=sqlite3.connect(sys.argv[1]); "
                                 "c.execute('SELECT * FROM settings').fetchall(); print('open', flush=True); time.sleep(2)",
                                 str(db.db_path())], stdout=subprocess.PIPE)
        hold.stdout.readline()
        self.start_again()
        hold.wait()
        hold.stdout.close()
        self.check(self.d)

    def test_a_made_up_backup_writes_nowhere_else(self):
        out = Path(tempfile.mkdtemp()) / "bad.mvault"
        bm.export_portable(out)
        with zipfile.ZipFile(out) as z:
            data = z.read("media_vault.db")
        away = Path(tempfile.mkdtemp())
        bad = ["../../x.webp", "..\\x.webp", "a/../x.webp", "/x.webp", "C:x.webp", "x.exe"]
        art = [{"index": 0, "kind": "people", "folder": str(away), "files": bad},
               {"index": 0, "kind": "assets", "folder": str(away / ".vault-assets"), "files": ["ok.webp"]}]
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("media_vault.db", data)
            z.writestr("manifest.json", json.dumps({"app": "Media Vault", "version": 1, "art": art}))
            for n in [*bad, "ok.webp"]:
                z.writestr(f"art/0/{n}", b"!")
        self.assertEqual(bm.import_portable(out)["art"], 0)
        self.assertEqual(list(away.rglob("*")), [])
        bm.pending_restore_path().unlink()

    def test_a_failed_save_leaves_the_last_one_alone(self):
        out = Path(tempfile.mkdtemp()) / "x.mvault"
        out.write_bytes(b"the last one")
        with mock.patch.object(zipfile.ZipFile, "writestr", side_effect=OSError("disk full")), self.assertRaises(OSError):
            bm.export_portable(out)
        self.assertEqual([p.name for p in out.parent.iterdir()], ["x.mvault"])
        self.assertEqual(out.read_bytes(), b"the last one")


class ButtonTests(Library):
    """The dashboard's side, with the real App.move_folders."""
    def setUp(self):
        super().setUp()
        from PySide6.QtWidgets import QApplication
        import main
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        self.qt = QApplication.instance() or QApplication([])
        self.app = types.SimpleNamespace(engine=types.SimpleNamespace(hw=None, state={}), presence=None, db=db,
                                         watcher=mock.Mock(), restart=mock.Mock())
        self.app.move_folders = lambda places: main.App.move_folders(self.app, places)
        self.d_ = self.app.dashboard = Dashboard(self.app, LibraryModel(), TabsModel(), FrameProvider())
        self.seen = []
        self.d_.placesReady.connect(self.seen.append)

    def until(self, ok):
        end = time.time() + 10
        while not ok() and time.time() < end:
            self.qt.processEvents()
            time.sleep(0.01)
        self.assertTrue(ok(), self.seen)

    def test_move_from_the_window(self):
        self.fill()
        e = self.moved()
        self.d_.movePlaces()
        self.until(lambda: self.seen and "folders" in self.seen[-1])
        self.assertEqual({r["place"] for r in self.seen[-1]["folders"]}, {""})
        with mock.patch("ui.dashboard.pick_folder", return_value=str(e)):
            self.d_.choosePlace(self.a)
            self.until(lambda: len(self.seen) > 2 and "folders" in self.seen[-1])
        self.assertTrue(all(r["moved"] and r["found"] == r["total"] for r in self.seen[-1]["folders"]))
        self.app.engine.state["active"] = True
        self.d_.applyPlaces()
        self.until(lambda: "error" in self.seen[-1])
        self.app.engine.state.clear()
        done = []
        self.d_.placesDone.connect(lambda: done.append(1))
        self.d_.applyPlaces()
        self.until(lambda: done)
        self.check(e)
        self.assertEqual(bm.describe()[0]["note"], "Before moving folders")

    def test_restore_from_the_list_restarts(self):
        self.fill()
        made = bm.run_backup()
        self.d_.restoreBackup(made.name)
        self.until(lambda: self.seen and "folders" in self.seen[-1])
        self.assertFalse(any(r["moved"] for r in self.seen[-1]["folders"]))
        self.d_.applyPlaces()
        self.until(lambda: self.app.restart.called)
        self.assertTrue(bm.pending_restore_path().exists())


if __name__ == "__main__":
    unittest.main()
