"""1.5.2: backups named (kept for good) and deleted; one What's new button; .nfo template with examples."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())

import database as db  # noqa: E402
from utils import backup_manager as bm  # noqa: E402


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.p = mock.patch.object(bm, "backup_dir", return_value=self.dir)
        self.p.start()
        db.init_db()

    def tearDown(self):
        self.p.stop()

    def make(self, n):
        for i in range(n):
            (self.dir / f"vault-202601{i + 1:02d}-120000.json").write_text("{}", encoding="utf-8")

    def test_rename_keeps_it_and_delete_removes_it(self):
        self.make(3)
        first = "vault-20260101-120000.json"
        bm.rename(first, "  Before   the cleanup ")
        self.assertEqual(bm.names(), {first: "Before the cleanup"})
        rows = bm.describe()
        self.assertEqual(rows[-1]["name"], "Before the cleanup")
        self.assertEqual(rows[-1]["when"], "1 Jan 2026, 12:00")
        bm.rename(first, "")                                     # no name: back to a plain backup
        self.assertEqual(bm.names(), {})
        bm.rename(first, "Keep")
        bm.delete(first)
        self.assertFalse((self.dir / first).exists())
        self.assertEqual(bm.names(), {})                         # its name goes with it

    def test_named_backups_survive_pruning(self):
        self.make(10)
        bm.rename("vault-20260101-120000.json", "Oldest but mine")
        with mock.patch.object(db, "export_user_data", return_value={}):
            bm.run_backup()
        left = sorted(p.name for p in self.dir.glob("vault-*.json"))
        self.assertIn("vault-20260101-120000.json", left)
        self.assertEqual(len(left), bm.KEEP + 1)                 # the newest 8, and the named one

    def test_only_backups_in_the_folder(self):
        for bad in ("../media_vault.db", "names.json", "vault-x.txt", "vault-missing.json"):
            with self.assertRaises(ValueError):
                bm.delete(bad)
            with self.assertRaises(ValueError):
                bm.rename(bad, "x")


class StaticTests(unittest.TestCase):
    def test_one_notes_button(self):
        qml = (ROOT / "ui/SettingsView.qml").read_text(encoding="utf-8")
        self.assertNotIn('label: "Release notes"', qml)
        self.assertIn("Backend.currentNotes()", qml)
        self.assertIn("Backend.renameBackup(", qml)
        self.assertIn("Backend.deleteBackup(", qml)
        self.assertIn('d.mode === "current"', (ROOT / "ui/Dashboard.qml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()


class NfoTemplateTests(unittest.TestCase):
    def test_examples_and_forgiving_reader(self):
        from utils import nfo
        d = Path(tempfile.mkdtemp()) / "x.nfo"
        nfo.write({}, d, {"title": "Spirited Away", "release_date": "2001-07-20", "genres": ["Animation", "Fantasy"]})
        text = d.read_text(encoding="utf-8")
        self.assertIn("YYYY-MM-DD", text)
        self.assertIn("one per tag", text)
        self.assertIn("age rating", text)
        r = nfo.read(d)                                          # the examples are comments: not read as data
        self.assertEqual((r["title"], r["release_date"], r["genres"]), ("Spirited Away", "2001-07-20", ["Animation", "Fantasy"]))
        d.write_text("<movie><premiered>2024/3/5</premiered><genre>Drama / Comedy, Romance</genre><genre>Drama</genre>"
                     "<studio>Warner Bros., Inc.</studio><studio>A / B</studio></movie>", encoding="utf-8")
        r = nfo.read(d)
        self.assertEqual(r["genres"], ["Drama", "Comedy", "Romance"])
        self.assertEqual(r["studios"], ["Warner Bros., Inc.", "A", "B"])
        self.assertEqual(r["release_date"], "2024-03-05")
        d.write_text("<movie><premiered>March 5th</premiered><year>2024</year></movie>", encoding="utf-8")
        self.assertEqual(nfo.read(d)["release_date"], "2024")     # a date it cannot read: the year instead


class NfoFullTemplateTests(unittest.TestCase):
    def test_only_used_fields_and_actors_round_trip(self):
        import xml.etree.ElementTree as ET
        from utils import nfo
        d = Path(tempfile.mkdtemp()) / "x.nfo"
        nfo.write({}, d, {"title": "Summer Wars", "release_date": "2009-08-01", "genres": ["Animation"],
                          "actors": [{"name": "Ryunosuke Kamiki", "role": "Kenji"}, {"name": "Nanami Sakuraba", "role": ""}]})
        root = ET.fromstring(d.read_bytes())                   # valid XML
        self.assertEqual({c.tag for c in root}, {"title", "originaltitle", "plot", "originalplot", "premiered", "mpaa",
                                                 "genre", "studio", "tag", "set", "actor"})       # what Media Vault reads, nothing else
        r = nfo.read(d)
        self.assertEqual([a["name"] for a in r["actors"]], ["Ryunosuke Kamiki", "Nanami Sakuraba"])
        self.assertEqual(r["actors"][0]["role"], "Kenji")
        self.assertEqual((r["title"], r["genres"], r["studios"], r["release_date"]), ("Summer Wars", ["Animation"], [], "2009-08-01"))

    def test_empty_template_reads_as_nothing(self):
        from utils import nfo
        d = Path(tempfile.mkdtemp()) / "x.nfo"
        nfo.write({}, d, {})
        r = nfo.read(d)
        self.assertEqual((r["title"], r["genres"], r["studios"], r["actors"], r["release_date"], r["set"]), ("", [], [], [], "", ""))

    def test_actor_order_and_thumbs(self):
        import xml.etree.ElementTree as ET
        from utils import nfo
        root = ET.fromstring("<movie><actor><name>B</name><order>1</order><thumb>http://x/b.jpg</thumb></actor>"
                             "<actor><name>A</name><order>0</order><thumb>https://x/a.jpg</thumb></actor>"
                             "<actor><name> </name></actor><actor><name>a</name></actor><actor><name>C</name></actor></movie>")
        self.assertEqual(nfo._actors(root), [{"name": "A", "role": "", "thumb": "https://x/a.jpg"},
                                             {"name": "B", "role": "", "thumb": ""},       # only https photos
                                             {"name": "C", "role": "", "thumb": ""}])      # "a" again: once

    def test_read_nfo_sets_the_cast(self):
        from utils import nfo
        root = Path(tempfile.mkdtemp())
        did = db.add_directory(str(root), "JAV", False, [], "r18")
        f = root / "ABC-123.mkv"
        f.write_bytes(b"")
        uid = db.file_id(f)
        db.add_items([{"uuid": uid, "file_path": db.norm(f), "parent_directory_id": did, "title": "ABC-123", "media_type": "movie"}], [])
        n = {"title": "", "original_title": "", "plot": "", "original_plot": "", "release_date": "", "genres": [], "studios": [],
             "certification": "", "set": "", "actors": [{"name": "Nfo Person", "role": "Lead", "thumb": ""}]}
        nfo.apply([uid], n)
        cast = db.get_cast(db.cast_owner(db.get_media(uid)))
        self.assertEqual([(c["name"], c["role"]) for c in cast], [("Nfo Person", "Lead")])
        self.assertIsNotNone(cast[0]["person_id"])
        self.assertEqual(nfo.details_of(db.get_media(uid))["actors"], [{"name": "Nfo Person", "role": "Lead"}])


class RewriteTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.v = self.dir / "SONE-360.mkv"
        self.v.write_bytes(b"")
        (self.dir / "SONE-360.nfo").write_text(
            "<movie><title>Javinizer Title</title><plot>Same plot.</plot><genre>Drama</genre><genre>Idol</genre>"
            "<studio>S1 NO.1 STYLE</studio><rating>7.5</rating><fileinfo><x/></fileinfo>"
            "<actor><name>Saika Kawakita</name><thumb>https://x/a.jpg</thumb></actor><actor><name>Extra</name></actor></movie>",
            encoding="utf-8")
        (self.dir / "movie.nfo").write_text("<movie><title>Folder Title</title><genre>drama</genre><mpaa>JP-18</mpaa></movie>",
                                            encoding="utf-8")
        db.init_db()

    def test_combines_everything_and_drops_unused(self):
        from utils import nfo
        info = {"title": "Media Vault Title", "synopsis": "Same plot.", "genres": ["Drama", "Romance"], "studios": [],
                "actors": [{"name": "Kawakita Saika", "role": "Lead"}]}
        out = nfo.rewrite({"file_path": str(self.v), "media_type": "movie"}, info)
        text = out.read_text(encoding="utf-8")
        self.assertNotIn("<rating>", text)
        self.assertNotIn("<fileinfo>", text)
        self.assertEqual(text.count("Same plot."), 1)                       # the same value once
        self.assertLess(text.index("Media Vault Title"), text.index("Javinizer Title"))   # yours first, theirs kept
        self.assertIn("Folder Title", text)
        r = nfo.read(str(self.v))
        self.assertEqual(r["title"], "Media Vault Title")
        self.assertEqual(r["genres"], ["Drama", "Romance", "Idol"])        # "drama" again is not added
        self.assertEqual(r["certification"], "JP-18")                       # from movie.nfo
        self.assertEqual(r["studios"], ["S1 NO.1 STYLE"])
        self.assertEqual([(a["name"], a["role"], a["thumb"]) for a in r["actors"]],
                         [("Kawakita Saika", "Lead", "https://x/a.jpg"), ("Extra", "", "")])  # one person, both details
        self.assertFalse((self.dir / "movie.nfo").exists())                 # folded in: the only video here
        backups = list((db.data_dir() / "backups" / "nfo").rglob("*.nfo"))
        self.assertTrue(any(b.name.endswith("SONE-360.nfo") for b in backups))
        self.assertTrue(any(b.name.endswith("movie.nfo") for b in backups))

    def test_a_shared_movie_nfo_stays(self):
        from utils import nfo
        (self.dir / "Other.mkv").write_bytes(b"")
        nfo.rewrite({"file_path": str(self.v), "media_type": "movie"}, {"title": "T"})
        self.assertTrue((self.dir / "movie.nfo").exists())                  # two videos here: not only this one's
        self.assertNotIn("Folder Title", (self.dir / "SONE-360.nfo").read_text(encoding="utf-8"))

    def test_buttons(self):
        self.assertIn("Backend.rewriteFolderNfos(root.folderId)", (ROOT / "ui/FolderConfig.qml").read_text(encoding="utf-8"))
        self.assertIn("Backend.rewriteNfo(root.infoKey)", (ROOT / "ui/DetailView.qml").read_text(encoding="utf-8"))
