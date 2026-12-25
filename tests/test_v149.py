"""1.4.4: JAV details from r18.dev, by the code in the file name ("SONE-763.mp4"). No network: answers are mocked."""
import io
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
from utils import r18, scraper  # noqa: E402

BRIEF = {"content_id": "abc123", "series": {"name": "Office Stories"}}
FULL = {"content_id": "abc00123", "dvd_id": None, "title_en": "A Quiet Afternoon", "title_ja": "静かな午後",
        "release_date": "2025-06-20", "runtime_mins": 120, "comment_en": None, "series_id": 77,
        "maker_name_en": "Example Maker", "label_name_en": "Example Label",
        "jacket_full_url": "https://pics.dmm.co.jp/digital/video/abc00123/abc00123pl.jpg",
        "gallery": [{"image_full": "https://pics.dmm.co.jp/digital/video/abc00123/abc00123jp-1.jpg"},
                    {"image_full": "http://insecure/x.jpg"}],
        "actresses": [{"id": 42, "name_romaji": "Rin Example", "name_kanji": "例 凛", "image_url": "rin.jpg"}],
        "categories": [{"name_en": "Drama"}, {"name_en": "Hi-Def"}, {"name_en": "Romance"}]}


def fake_get(path):
    if path == "dvd_id=abc-123":
        return BRIEF
    if path == "combined=abc123":
        return FULL
    return None


class CodeTests(unittest.TestCase):
    def test_codes_from_file_names(self):
        for name, code in [("SONE-763.mp4", "SONE-763"), ("sone763.mp4", "SONE-763"), ("ipx-123_part2.mp4", "IPX-123"),
                           ("[S1] SONE-763-C 4K x265.mkv", "SONE-763"), ("300MIUM-1012.mp4", "300MIUM-1012"),
                           ("SSIS-001 h265 AAC20.mkv", "SSIS-001"), ("Movie 2019 1080p x264.mkv", None),
                           ("Holiday.mp4", None), ("D:/JAV/abp-05.mkv", "ABP-005")]:
            self.assertEqual(r18.code_of(name), code, name)

    def test_link(self):
        self.assertEqual(scraper.parse_link("https://r18.dev/videos/vod/movies/detail/-/id=sone00763/"),
                         {"source": "r18", "id": "r18:sone00763", "kind": "movie"})


class ShapeTests(unittest.TestCase):
    def test_lookup_like_tmdb(self):
        with mock.patch.object(r18, "_get", fake_get), mock.patch.object(r18, "_hi_res", lambda u: u):
            h = r18.lookup("D:/JAV/ABC-123.mp4")
            self.assertIsNone(r18.lookup("D:/JAV/XYZ-999.mp4"))           # not in the catalogue
            self.assertIsNone(r18.lookup("D:/JAV/holiday.mp4"))           # no code: nothing asked
        self.assertEqual((h["tpdb_id"], h["title"], h["original_title"], h["release_date"]),
                         ("r18:abc00123", "ABC-123 A Quiet Afternoon", "静かな午後", "2025-06-20"))
        self.assertEqual(h["poster_url"], FULL["jacket_full_url"] + "#front")
        self.assertEqual(h["gallery_urls"], [FULL["jacket_full_url"], FULL["gallery"][0]["image_full"]])   # sleeve, then HTTPS stills only
        self.assertEqual(h["genres"], ["Drama", "Romance"])                          # not "Hi-Def"
        self.assertEqual(h["studios"], ["Example Maker", "Example Label"])
        self.assertEqual(h["cast"], [{"id": r18.PERSON_OFFSET + 42, "name": "Rin Example", "role": "",
                                      "photo_url": "https://pics.dmm.co.jp/mono/actjpgs/rin.jpg"}])
        self.assertEqual((h["collection_id"], h["collection_name"], h["certification"]),
                         (r18.SET_OFFSET + 77, "Office Stories", "18+"))

    def test_search_needs_a_code(self):
        with mock.patch.object(r18, "_get", fake_get), mock.patch.object(r18, "_hi_res", lambda u: u):
            rows = r18.search("abc-123")
            self.assertEqual(r18.search("a quiet afternoon"), [])
        self.assertEqual((rows[0]["id"], rows[0]["source"]), ("r18:abc00123", "r18"))
        self.assertEqual(rows[0]["thumb"], FULL["jacket_full_url"])

    def test_hi_res_paths(self):
        seen = []

        class R:
            status = 200
            headers = type("H", (), {"get_content_type": staticmethod(lambda: "image/jpeg")})()
            __enter__ = lambda s: s           # noqa: E731
            __exit__ = lambda s, *a: None     # noqa: E731

        with mock.patch("urllib.request.urlopen", lambda req, timeout: seen.append(req.full_url) or R()):
            self.assertEqual(r18._hi_res("https://pics.dmm.co.jp/digital/video/a/apl.jpg"),
                             "https://awsimgsrc.dmm.co.jp/pics_dig/digital/video/a/apl.jpg")
            self.assertEqual(r18._hi_res("https://pics.dmm.co.jp/mono/movie/adult/a/apl.jpg"),
                             "https://awsimgsrc.dmm.co.jp/pics_dig/mono/movie/a/apl.jpg")
        with mock.patch("urllib.request.urlopen", side_effect=OSError("404")):
            self.assertEqual(r18._hi_res("https://pics.dmm.co.jp/digital/video/a/apl.jpg"),
                             "https://pics.dmm.co.jp/digital/video/a/apl.jpg")          # no large copy: the usual one


class FrontCoverTests(unittest.TestCase):
    def test_front_of_the_sleeve(self):
        from PIL import Image
        sleeve = Image.new("RGB", (800, 538), "blue")
        sleeve.paste((255, 0, 0), (421, 0, 800, 538))           # the front: the right-hand 47 %
        buf = io.BytesIO()
        sleeve.save(buf, "JPEG")

        class R(io.BytesIO):
            __enter__ = lambda s: s           # noqa: E731
            __exit__ = lambda s, *a: None     # noqa: E731
        with mock.patch("urllib.request.urlopen", lambda req, timeout: R(buf.getvalue())):
            front = scraper.fetch_image("https://x/apl.jpg#front")
            whole = scraper.fetch_image("https://x/apl.jpg")
        self.assertEqual(front.size, (379, 538))
        r, g, b = front.getpixel((10, 200))
        self.assertGreater(r, 200)
        self.assertEqual(whole.size, (800, 538))


class FolderTests(unittest.TestCase):
    def setUp(self):
        db.init_db()
        with db._tx() as c:
            for t in ("media_items", "scanned_directories"):
                c.execute(f"DELETE FROM {t}")
        self.root = Path(tempfile.mkdtemp())

    def test_jav_folder_scrape_needs_no_key(self):
        (self.root / "ABC-123.mp4").write_bytes(b"")
        (self.root / "holiday clip.mp4").write_bytes(b"")
        d = db.get_directory(db.add_directory(str(self.root), "JAV", True, ["titles", "synopsis", "genres", "sets"], "r18"))
        self.assertEqual(d["source"], "r18")
        db.set_setting("tpdb_key", "")
        with mock.patch.object(r18, "_get", fake_get), mock.patch.object(r18, "_hi_res", lambda u: u), \
                mock.patch.object(watcher, "_headless", lambda: None):
            watcher.scan_directory(d)
        rows = {Path(r["file_path"]).name: r for r in db.list_media(d["id"])}
        hit = rows["ABC-123.mp4"]
        self.assertEqual((hit["title"], hit["tpdb_id"], hit["collection_name"]),
                         ("ABC-123 A Quiet Afternoon", "r18:abc00123", "Office Stories"))
        self.assertIn("genre:Drama", db.tags_for(hit["uuid"]))
        self.assertIn("studio:Example Maker", db.tags_for(hit["uuid"]))
        self.assertEqual(rows["holiday clip.mp4"]["media_type"], "movie")

    def test_fetch_missing_follows_the_linked_database(self):
        keys = {"tpdb": "k"}
        with mock.patch.object(r18, "details", return_value={"via": "r18"}) as rd, \
                mock.patch("utils.tpdb.details", return_value={"via": "tpdb"}) as td, \
                mock.patch.object(r18, "lookup", return_value={"via": "r18 file"}):
            self.assertEqual(watcher.adult_hit({"tpdb_id": "r18:abc00123", "file_path": "x"}, "tpdb", keys)["via"], "r18")
            self.assertEqual(watcher.adult_hit({"tpdb_id": "scenes:1", "file_path": "x"}, "r18", keys)["via"], "tpdb")
            self.assertEqual(watcher.adult_hit({"tpdb_id": None, "file_path": "ABC-123.mp4"}, "r18", keys)["via"], "r18 file")
        rd.assert_called_once_with("r18:abc00123")
        td.assert_called_once_with("scenes:1", "k")


if __name__ == "__main__":
    unittest.main()


class PoliteTests(unittest.TestCase):
    """1.4.6: r18.dev answers a burst with HTTP 429; DVD editions list thumbnails as their stills."""

    def test_large_stills(self):
        self.assertEqual(r18._full_still("https://pics.dmm.co.jp/digital/video/sone00689/sone00689-3.jpg"),
                         "https://pics.dmm.co.jp/digital/video/sone00689/sone00689jp-3.jpg")
        keep = "https://pics.dmm.co.jp/digital/video/cawb00070/cawb00070jp-1.jpg"
        self.assertEqual(r18._full_still(keep), keep)

    def test_too_many_requests_is_waited_out(self):
        import urllib.error
        calls, slept = [], []

        class Ok(io.BytesIO):
            __enter__ = lambda s: s           # noqa: E731
            __exit__ = lambda s, *a: None     # noqa: E731

        def urlopen(req, timeout):
            calls.append(req.full_url)
            if len(calls) < 3:
                raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {"Retry-After": "7"} if len(calls) == 2 else {}, None)
            return Ok(b'{"content_id": "abc00123"}')
        import threading
        me = threading.current_thread()
        mine = lambda s: slept.append(s) if threading.current_thread() is me else None   # noqa: E731  (time.sleep is shared)
        with mock.patch("urllib.request.urlopen", urlopen), mock.patch.object(r18.time, "sleep", mine), \
                mock.patch.object(r18, "PACE", 0):
            self.assertEqual(r18._get("combined=abc00123"), {"content_id": "abc00123"})
        self.assertEqual(len(calls), 3)
        self.assertEqual(slept, [5, 7])                                   # 5 s, then what Retry-After said

    def test_gives_up_after_the_retries(self):
        import urllib.error

        def urlopen(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)
        with mock.patch("urllib.request.urlopen", urlopen), mock.patch.object(r18.time, "sleep", lambda s: None), \
                mock.patch.object(r18, "PACE", 0):
            with self.assertRaises(r18.R18Error):
                r18._get("combined=abc00123")

    def test_requests_are_spaced(self):
        slept = []
        with mock.patch.object(r18.time, "sleep", slept.append), mock.patch.object(r18.time, "monotonic", lambda: 100.0):
            r18._next = 0.0
            r18._wait_turn()
            r18._wait_turn()
            r18._wait_turn()
        self.assertEqual(slept, [r18.PACE, 2 * r18.PACE])


class FolderImagesTests(unittest.TestCase):
    def test_one_folder_only(self):
        from types import SimpleNamespace
        from ui import dashboard
        db.init_db()
        d = db.add_directory(tempfile.mkdtemp(), "JAV", True, None, "r18")
        db.add_directory(tempfile.mkdtemp(), "Other", True)
        fake = SimpleNamespace(toast=mock.Mock(), libraryChanged=mock.Mock())
        fake._redownload = lambda dirs: dashboard.Dashboard._redownload(fake, dirs)
        with mock.patch("watcher.fetch_missing", return_value=3) as fm, \
                mock.patch("threading.Thread", side_effect=lambda target, daemon, name: SimpleNamespace(start=target)):
            dashboard.Dashboard.redownloadFolderImages(fake, d)
        self.assertEqual([c.args[0]["id"] for c in fm.call_args_list], [d])
        self.assertTrue(all(c.kwargs == {"redo_images": True} for c in fm.call_args_list))
