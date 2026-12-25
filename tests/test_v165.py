"""1.5.8: a file name starting with a date ("25.07 Yae Miko (Genshin)") is titled in full, not cut to "25" (the month
was read as an episode), and titles already cut are put right once, unless you renamed them."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())

import database as db  # noqa: E402
import watcher  # noqa: E402
from utils import scraper  # noqa: E402


class DatedNameTests(unittest.TestCase):
    def test_dates_in_front_stay(self):
        cases = {
            "25.07 Yae Miko (Genshin).mp4": "25.07 Yae Miko (Genshin)",
            "26.04 2B (Nier).mp4": "26.04 2B (Nier)",
            "2024.08.13 Tatsumaki.mp4": "2024.08.13 Tatsumaki",
            "2024_08_Gigi.mp4": "2024 08 Gigi",
            "2023-06-05 - Clara_On_The_Beach.mp4": "2023-06-05 - Clara On The Beach",
            "2024.08.mp4": "2024.08",
        }
        for name, title in cases.items():
            p = scraper.clean_name(name)
            self.assertEqual((p.title, p.episode), (title, None), name)

    def test_other_names_read_as_before(self):
        self.assertEqual(scraper.clean_name("The.Movie.2019.1080p.mkv")[:2], ("The Movie", "2019"))
        self.assertEqual(scraper.clean_name("12.Monkeys.1995.mkv")[:2], ("12 Monkeys", "1995"))
        self.assertEqual(scraper.clean_name("2046.2004.mkv")[:2], ("2046", "2004"))
        self.assertEqual(scraper.clean_name("[Grp] Show - 07 (1080p).mkv")[::3], ("Show", 7))
        self.assertEqual(scraper.clean_name("25.07 Show S01E02.mkv"), scraper.Parsed("25.07 Show", None, 1, 2))
        self.assertEqual(scraper.clean_name("13.45 Film.mkv").title, "13 45 Film")  # not a month: read as before


class RetitleTests(unittest.TestCase):
    def setUp(self):
        db.init_db()
        with db._tx() as c:
            for t in ("media_items", "scanned_directories"):
                c.execute(f"DELETE FROM {t}")
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.did = db.add_directory(str(self.root), "Artists", False, [], "tmdb")

    def add(self, name, title, kind="clip"):
        f = self.root / name
        f.write_bytes(b"")
        uid = db.file_id(f)
        db.add_items([{"uuid": uid, "file_path": db.norm(f), "parent_directory_id": self.did, "title": title,
                       "media_type": kind}], [])
        return uid

    def test_cut_titles_put_right_yours_kept(self):
        cut = self.add("25.07 Yae Miko (Genshin).mp4", "25")
        dotless = self.add("26.11 Mercy's Assessment.mp4", "26 11 Mercy's Assessment")
        show = self.add("25.08 Nicole (ZZZ).mp4", "25 S01E08", "show")
        yours = self.add("25.09 Kawakami (Persona).mp4", "My own name")
        plain = self.add("Plain Name.mp4", "Plain Name")
        self.assertEqual(watcher.retitle_dated(), 3)
        get = lambda u: (db.get_media(u)["title"], db.get_media(u)["media_type"])      # noqa: E731
        self.assertEqual(get(cut), ("25.07 Yae Miko (Genshin)", "clip"))
        self.assertEqual(get(dotless), ("26.11 Mercy's Assessment", "clip"))
        self.assertEqual(get(show), ("25.08 Nicole (ZZZ)", "movie"))                 # the month was no episode
        self.assertEqual(get(yours), ("My own name", "clip"))
        self.assertEqual(get(plain), ("Plain Name", "clip"))
        self.assertEqual(watcher.retitle_dated(), 0)                                 # once is enough

    def test_scan_titles_them_in_full(self):
        from unittest import mock
        (self.root / "25.07 Yae Miko (Genshin).mp4").write_bytes(b"")
        with mock.patch.object(watcher, "_headless", lambda: None):
            watcher.scan_directory(db.get_directory(self.did))
        self.assertEqual([r["title"] for r in db.list_media(self.did)], ["25.07 Yae Miko (Genshin)"])


class TpdbJavLinkTests(unittest.TestCase):
    """A theporndb.net/jav/<slug> page pasted into Fix Scraped Data is that JAV entry (it used to be searched as text)."""
    URL = "https://theporndb.net/jav/firststar-knmb-136-example-title"

    def test_link_is_read(self):
        self.assertEqual(scraper.parse_link(self.URL), {"source": "tpdb", "id": "jav:firststar-knmb-136-example-title", "kind": "movie"})

    def test_details_and_search_ask_for_jav(self):
        from unittest import mock
        from utils import tpdb
        asked = []

        def get(path, key):
            asked.append(path)
            return {"data": {"id": "u-1", "title": "KNMB-136 Example", "date": "2025-01-02", "site": {"id": 7, "name": "FIRSTSTAR"}}} \
                if "?" not in path else {"data": []}
        with mock.patch.object(tpdb, "_get", side_effect=get):
            hit = tpdb.details("jav:firststar-knmb-136-example-title", "token")
            tpdb.search("KNMB-136", "token")
        self.assertEqual(asked[0], "/jav/firststar-knmb-136-example-title")
        self.assertEqual((hit["title"], hit["tpdb_id"]), ("KNMB-136 Example", "jav:u-1"))
        self.assertTrue(any(p.startswith("/jav?") for p in asked))


class NfoUpgradeTests(unittest.TestCase):
    """1.5.9: Media Vault's own .nfo files from older versions are brought to today's template; others are not."""
    def test_old_ones_upgraded_others_left(self):
        from utils import nfo
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        old = "<?xml version='1.0'?>\n<!-- Made by Media Vault (Kodi format) -->\n<movie><title>Old</title><plot>P</plot>" \
              "<rating>7</rating><actor><name>Kai Moreno</name></actor></movie>"
        for name, text in (("a", old), ("b", "<movie><title>Theirs</title></movie>")):
            (d / f"{name}.mp4").write_bytes(b"")
            (d / f"{name}.nfo").write_text(text, encoding="utf-8")
        items = [{"uuid": n, "file_path": str(d / f"{n}.mp4"), "media_type": "movie"} for n in "ab"]
        self.assertEqual(nfo.upgrade_many(items), 1)
        a = (d / "a.nfo").read_text(encoding="utf-8")
        self.assertIn(nfo.TEMPLATE, a)
        for kept in ("<title>Old</title>", "<plot>P</plot>", "<rating>7</rating>", "<name>Kai Moreno</name>",
                     "<originaltitle></originaltitle>", "<mpaa></mpaa>", "<originalplot></originalplot>"):
            self.assertIn(kept, a)                          # nothing lost, the missing fields there to fill in
        self.assertEqual((d / "b.nfo").read_text(encoding="utf-8"), "<movie><title>Theirs</title></movie>")
        self.assertEqual(nfo.upgrade_many(items), 0)        # once


if __name__ == "__main__":
    unittest.main()
