"""1.4.6: descriptions from .nfo files beside the videos, and Japanese descriptions put into English. No network."""
import io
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
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import database as db  # noqa: E402
import watcher  # noqa: E402
from utils import nfo, r18, translate  # noqa: E402

JA = "流暢な英語を話せることが自慢で、外資系シンクタンクのインターンをしている。"
NFO = f"""<?xml version="1.0" encoding="utf-8"?>
<movie>
  <title>ABC-123 - Rin - A Quiet Afternoon</title>
  <original_title>静かな午後</original_title>
  <plot>An intern spends a quiet afternoon.</plot>
  <original_plot>{JA}</original_plot>
  <premiered>2025-09-22</premiered>
  <genre>Drama</genre><genre>Drama</genre><genre>Romance</genre>
  <studio>Example Maker</studio>
  <label>Example Label</label>
  <set><name>Office Stories</name></set>
</movie>"""


class Answer(io.BytesIO):
    __enter__ = lambda s: s           # noqa: E731
    __exit__ = lambda s, *a: None     # noqa: E731


class NfoTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.video = self.dir / "ABC-123.mp4"
        self.video.write_bytes(b"")

    def test_read(self):
        self.assertIsNone(nfo.read(str(self.video)))
        (self.dir / "ABC-123.nfo").write_text(NFO, encoding="utf-8")
        n = nfo.read(str(self.video))
        self.assertEqual((n["title"], n["original_title"], n["plot"], n["release_date"], n["set"]),
                         ("ABC-123 - Rin - A Quiet Afternoon", "静かな午後", "An intern spends a quiet afternoon.", "2025-09-22", "Office Stories"))
        self.assertEqual(n["genres"], ["Drama", "Romance"])
        self.assertEqual(n["studios"], ["Example Maker", "Example Label"])

    def test_movie_nfo_and_bad_files(self):
        (self.dir / "movie.nfo").write_text("<movie><title>Folder film</title><year>1999</year></movie>", encoding="utf-8")
        self.assertEqual(nfo.read(str(self.video))["release_date"], "1999")
        (self.dir / "ABC-123.nfo").write_text("<movie><title>broken", encoding="utf-8")
        self.assertIsNone(nfo.read(str(self.video)))                      # its own .nfo first; unreadable: none

    def test_overlay(self):
        (self.dir / "ABC-123.nfo").write_text(NFO, encoding="utf-8")
        n = nfo.read(str(self.video))
        online = dict(nfo.EMPTY_HIT, title="ABC-123 Online", synopsis="Online text", genres=["Online"], release_date=None)
        h = nfo.overlay(online, n)
        self.assertEqual((h["title"], h["synopsis"], h["genres"], h["release_date"]),
                         ("ABC-123 Online", "An intern spends a quiet afternoon.", ["Online"], "2025-09-22"))
        alone = nfo.overlay(None, n)                                      # nothing online: the .nfo is the details
        self.assertEqual((alone["title"], alone["studios"]), ("ABC-123 - Rin - A Quiet Afternoon", ["Example Maker", "Example Label"]))
        self.assertIsNone(nfo.overlay(None, dict(n, title="")))
        self.assertIs(nfo.overlay(online, None), online)

    def test_template_round_trip(self):
        dest = self.dir / "ABC-123.nfo"
        nfo.write({}, dest, {"title": "A & B <Quiet>", "synopsis": "Text", "release_date": "2025-01-02",
                             "genres": ["Drama"], "studios": [], "code": "ABC-123"})
        n = nfo.read(str(self.video))
        self.assertEqual((n["title"], n["plot"], n["release_date"], n["genres"], n["studios"]),
                         ("A & B <Quiet>", "Text", "2025-01-02", ["Drama"], []))
        self.assertIn("<originalplot></originalplot>", dest.read_text(encoding="utf-8"))


class TranslateTests(unittest.TestCase):
    def setUp(self):
        db.init_db()
        db.set_setting("deepl_key", "")
        db.set_setting("translate_japanese", "1")

    def test_is_japanese(self):
        self.assertTrue(translate.is_japanese(JA))
        self.assertFalse(translate.is_japanese("Ayaka Kawakita (川北メイサ) in a quiet afternoon story"))
        self.assertFalse(translate.is_japanese(""))

    def test_google_without_a_key(self):
        seen = []

        def urlopen(req, timeout):
            seen.append(req.full_url)
            return Answer(json.dumps([[["She is proud of her English. ", "x"], ["She is an intern.", "y"]]]).encode())
        with mock.patch("urllib.request.urlopen", urlopen):
            self.assertEqual(translate.to_english(JA), "She is proud of her English. She is an intern.")
        self.assertTrue(seen[0].startswith("https://translate.googleapis.com/translate_a/single?client=gtx&sl=ja&tl=en"))

    def test_deepl_with_a_key(self):
        db.set_setting("deepl_key", "abc-123:fx")
        seen = []

        def urlopen(req, timeout):
            seen.append(req)
            return Answer(json.dumps({"translations": [{"text": "She is an intern."}]}).encode())
        with mock.patch("urllib.request.urlopen", urlopen):
            self.assertEqual(translate.to_english(JA), "She is an intern.")
        req = seen[0]
        self.assertEqual(req.full_url, "https://api-free.deepl.com/v2/translate")       # a free key
        self.assertEqual(req.get_header("Authorization"), "DeepL-Auth-Key abc-123:fx")
        self.assertEqual(json.loads(req.data)["target_lang"], "EN-US")

    def test_english_synopsis(self):
        with mock.patch.object(translate, "to_english", return_value="English"):
            self.assertEqual(translate.english_synopsis({"synopsis": JA})["synopsis"], "English")
            self.assertEqual(translate.english_synopsis({"synopsis": "", "_original_plot": JA})["synopsis"], "English")
            self.assertEqual(translate.english_synopsis({"synopsis": "Already English"})["synopsis"], "Already English")
            db.set_setting("translate_japanese", "0")
            self.assertEqual(translate.english_synopsis({"synopsis": JA})["synopsis"], JA)
        db.set_setting("translate_japanese", "1")
        with mock.patch.object(translate, "to_english", side_effect=translate.TranslateError("offline")):
            self.assertEqual(translate.english_synopsis({"synopsis": "", "_original_plot": JA})["synopsis"], JA)


class ScanTests(unittest.TestCase):
    def setUp(self):
        db.init_db()
        with db._tx() as c:
            for t in ("media_items", "scanned_directories", "tags"):
                c.execute(f"DELETE FROM {t}")
        db.set_setting("translate_japanese", "1")
        self.root = Path(tempfile.mkdtemp())
        (self.root / "ABC-123.mp4").write_bytes(b"")
        (self.root / "FC2-PPV-1.mp4").write_bytes(b"")
        self.d = db.get_directory(db.add_directory(str(self.root), "JAV", True, ["titles", "synopsis", "genres"], "r18"))

    def scan(self):
        with mock.patch.object(watcher, "_headless", lambda: None):
            watcher.scan_directory(self.d)
        return {Path(r["file_path"]).name: r for r in db.list_media(self.d["id"])}

    def test_nfo_wins_and_fills_when_nothing_online(self):
        (self.root / "ABC-123.nfo").write_text(NFO, encoding="utf-8")
        (self.root / "FC2-PPV-1.nfo").write_text(f"<movie><title>FC2 home film</title><original_plot>{JA}</original_plot></movie>",
                                                encoding="utf-8")
        online = dict(nfo.EMPTY_HIT, tpdb_id="r18:abc00123", title="ABC-123 Online", synopsis=None, genres=["Drama"])
        with mock.patch.object(r18, "lookup", side_effect=lambda p: online if "ABC" in p else None), \
                mock.patch.object(translate, "to_english", return_value="She is an intern.") as tr:
            rows = self.scan()
        self.assertEqual((rows["ABC-123.mp4"]["title"], rows["ABC-123.mp4"]["synopsis"]),
                         ("ABC-123 Online", "An intern spends a quiet afternoon."))       # online title, the .nfo's description
        self.assertEqual((rows["FC2-PPV-1.mp4"]["title"], rows["FC2-PPV-1.mp4"]["synopsis"]),
                         ("FC2 home film", "She is an intern."))                          # no match online: the .nfo, in English
        tr.assert_called_once_with(JA)

    def test_fetch_missing_translates_only_what_it_fills(self):
        with mock.patch.object(r18, "lookup", return_value=None):
            self.scan()
        (self.root / "ABC-123.nfo").write_text(f"<movie><title>ABC-123</title><original_plot>{JA}</original_plot></movie>", encoding="utf-8")
        with mock.patch.object(r18, "lookup", return_value=None), mock.patch.object(r18, "details", return_value=None), \
                mock.patch.object(translate, "to_english", return_value="English now") as tr:
            watcher.fetch_missing(db.get_directory(self.d["id"]))
            watcher.fetch_missing(db.get_directory(self.d["id"]))          # already has one: nothing sent again
        rows = {Path(r["file_path"]).name: r for r in db.list_media(self.d["id"])}
        self.assertEqual(rows["ABC-123.mp4"]["synopsis"], "English now")
        self.assertEqual(tr.call_count, 1)


if __name__ == "__main__":
    unittest.main()


class ViewMoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import types
        from PySide6.QtGui import QGuiApplication
        cls.qapp = QGuiApplication.instance() or QGuiApplication([])
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        db.init_db()
        cls.root = Path(tempfile.mkdtemp())
        did = db.add_directory(str(cls.root), "V151", True)
        p = cls.root / "ABC-123.mp4"
        p.write_bytes(b"")
        cls.uid = db.file_id(p)
        db.add_items([{"uuid": cls.uid, "file_path": db.norm(p), "parent_directory_id": did, "title": "ABC-123",
                       "media_type": "movie", "synopsis": JA, "release_date": "2025"}],
                     [(cls.uid, "genre:Drama")])
        app = types.SimpleNamespace(engine=types.SimpleNamespace(hw=None), presence=None, play=lambda *a: None)
        cls.d = Dashboard(app, LibraryModel(), TabsModel(), FrameProvider())

    def run_now(self):
        import types
        return mock.patch("threading.Thread", side_effect=lambda target, daemon, name: types.SimpleNamespace(start=target))

    def test_create_open_read(self):
        self.assertEqual(self.d.detail(self.uid)["nfo"], "none")
        with mock.patch.object(self.d, "openNfo") as opened:
            self.d.createNfo(self.uid)
        opened.assert_called_once_with(self.uid)
        made = self.root / "ABC-123.nfo"
        n = nfo.read(str(self.root / "ABC-123.mp4"))
        self.assertEqual((n["title"], n["plot"], n["genres"]), ("ABC-123", JA, ["Drama"]))     # prefilled
        self.assertNotIn('<uniqueid', made.read_text(encoding="utf-8"))       # 1.5.3: only fields Media Vault reads (the code is in the file name)
        self.assertEqual(self.d.detail(self.uid)["nfo"], "has")
        made.write_text("<movie><title>ABC-123 Edited</title><plot>Written by me.</plot><genre>Romance</genre>"
                        "<premiered>2024-05-06</premiered></movie>", encoding="utf-8")
        with self.run_now():
            self.d.readNfo(self.uid)
        item = db.get_media(self.uid)
        self.assertEqual((item["title"], item["synopsis"], item["release_date"]), ("ABC-123 Edited", "Written by me.", "2024-05-06"))
        self.assertIn("genre:Romance", db.tags_for(self.uid))
        self.assertEqual(self.d.detail("set:1")["nfo"] if self.d.detail("set:1") else "", "")   # no .nfo for a box set

    def test_translate_button(self):
        db.update_media(self.uid, synopsis=JA)
        db.set_synopsis_many([self.uid], JA)
        with self.run_now(), mock.patch.object(translate, "to_english", return_value="In English."):
            self.d.translateSynopsis(self.uid)
        self.assertEqual(db.get_media(self.uid)["synopsis"], "In English.")
        toasts = []
        self.d.toast.connect(toasts.append)
        self.d.translateSynopsis(self.uid)                                # already English: nothing sent
        self.assertEqual(toasts[-1], "Nothing here is in Japanese")


class TitlesAndNfoFilesTests(unittest.TestCase):
    """Titles translated too; .nfo files written from scraped data (never over yours); Fix Scraped Data's English
    preview and whole DVD cover."""

    def setUp(self):
        db.init_db()
        db.set_setting("translate_japanese", "1")

    def test_title_translated_original_kept(self):
        with mock.patch.object(translate, "to_english", side_effect=lambda t: "Quiet Afternoon" if "午後" in t else "English text"):
            h = translate.english_text({"title": "静かな午後", "synopsis": JA, "original_title": None})
        self.assertEqual((h["title"], h["original_title"], h["synopsis"]), ("Quiet Afternoon", "静かな午後", "English text"))

    def test_nfo_part_is_off_unless_ticked(self):
        d = db.get_directory(db.add_directory(tempfile.mkdtemp(), "N", True))
        self.assertNotIn("nfo", db.scrape_opts(d))
        db.set_scrape_opts(d["id"], ["titles", "nfo"])
        self.assertEqual(db.scrape_opts(db.get_directory(d["id"])), {"titles", "nfo"})

    def test_write_for_and_many(self):
        root = Path(tempfile.mkdtemp())
        did = db.add_directory(str(root), "W", True)
        rows = []
        for name, kind in (("ABC-123.mp4", "movie"), ("Mine.mp4", "movie"), ("Show S01E01.mkv", "show")):
            p = root / name
            p.write_bytes(b"")
            rows.append({"uuid": db.file_id(p), "file_path": db.norm(p), "parent_directory_id": did, "title": name[:-4],
                         "media_type": kind, "synopsis": "Text", "release_date": "2025-01-02"})
        db.add_items(rows, [(rows[0]["uuid"], "genre:Drama")])
        (root / "Mine.nfo").write_text("<movie><title>My own</title></movie>", encoding="utf-8")
        self.assertEqual(nfo.write_many(db.list_media(did)), 1)                    # not yours, not an episode
        made = nfo.read(str(root / "ABC-123.mp4"))
        self.assertEqual((made["title"], made["plot"], made["genres"]), ("ABC-123", "Text", ["Drama"]))
        self.assertEqual(nfo.read(str(root / "Mine.mp4"))["title"], "My own")
        self.assertFalse((root / "Show S01E01.nfo").exists())
        nfo.write_for(db.get_media(rows[1]["uuid"]), replace=True)                  # Update .nfo: yours, replaced
        self.assertEqual(nfo.read(str(root / "Mine.mp4"))["title"], "Mine")

    def test_scan_writes_nfo_when_ticked(self):
        root = Path(tempfile.mkdtemp())
        (root / "ABC-123.mp4").write_bytes(b"")
        d = db.get_directory(db.add_directory(str(root), "JAVN", True, ["titles", "synopsis", "nfo"], "r18"))
        hit = dict(nfo.EMPTY_HIT, tpdb_id="r18:abc00123", title="ABC-123 A Quiet Afternoon", synopsis="Online text")
        with mock.patch.object(r18, "lookup", return_value=hit), mock.patch.object(watcher, "_headless", lambda: None):
            watcher.scan_directory(d)
        n = nfo.read(str(root / "ABC-123.mp4"))
        self.assertEqual((n["title"], n["plot"]), ("ABC-123 A Quiet Afternoon", "Online text"))


class FixScrapedDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import types
        from PySide6.QtGui import QGuiApplication
        cls.qapp = QGuiApplication.instance() or QGuiApplication([])
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        db.init_db()
        cls.root = Path(tempfile.mkdtemp())
        did = db.add_directory(str(cls.root), "FSD", True)
        p = cls.root / "ABC-123.mp4"
        p.write_bytes(b"")
        cls.uid = db.file_id(p)
        db.add_items([{"uuid": cls.uid, "file_path": db.norm(p), "parent_directory_id": did, "title": "ABC-123",
                       "media_type": "movie"}])
        app = types.SimpleNamespace(engine=types.SimpleNamespace(hw=None), presence=None, play=lambda *a: None)
        cls.d = Dashboard(app, LibraryModel(), TabsModel(), FrameProvider())

    def test_english_preview_and_whole_cover(self):
        from PIL import Image
        from ui.dashboard import CUSTOM_ART, match_preview as _offer
        from utils import scraper
        sleeve = Image.new("RGB", (1500, 1000), "navy")
        hit = dict(nfo.EMPTY_HIT, tpdb_id="r18:abc00123", title="ABC-123 静かな午後", synopsis=JA,
                   sleeve_url="https://pics.example/abcpl.jpg", poster_url="https://pics.example/abcpl.jpg#front")
        self.assertEqual(_offer(hit)["boxart"], "https://pics.example/abcpl.jpg")
        self.d._match_hits[self.uid] = {"r18|r18:abc00123": hit}
        choices = {"title": "r18|r18:abc00123", "titleText": "ABC-123 A Quiet Afternoon",
                   "synopsis": "r18|r18:abc00123", "synopsisText": "She is an intern.", "boxart": "r18|r18:abc00123"}
        with mock.patch.object(scraper, "fetch_image", return_value=sleeve), mock.patch.object(scraper, "save_person_photos"):
            self.d._apply_parts(self.uid, choices, "r18|r18:abc00123")
        item = db.get_media(self.uid)
        self.assertEqual((item["title"], item["original_title"], item["synopsis"]),
                         ("ABC-123 A Quiet Afternoon", "ABC-123 静かな午後", "She is an intern."))
        self.assertTrue(all(CUSTOM_ART[f](item).exists() for f in ("front", "back", "spine")))

    def test_preview_signal(self):
        got = []
        self.d.translationReady.connect(lambda *a: got.append(a))
        with mock.patch.object(translate, "to_english", return_value="Hello"), \
                mock.patch("threading.Thread", side_effect=lambda target, daemon, name: __import__("types").SimpleNamespace(start=target)):
            self.d.previewTranslation("title|r18|x", JA)
        self.assertEqual(got, [("title|r18|x", "Hello", "")])
