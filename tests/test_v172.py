"""v1.5.14: AVIF (and other formats Qt cannot read) show as a WebP copy; folder pictures can be generated from covers."""
import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from utils import folder_art, picture, scraper


def _avif(path: Path, color=(200, 60, 40)) -> Path:
    Image.new("RGB", (64, 48), color).save(path, "AVIF")
    return path


class AvifReadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_qt_cannot_read_avif_but_a_copy_is_readable(self):
        try:
            src = _avif(self.dir / "cover.avif")
        except (OSError, KeyError, ValueError):
            self.skipTest("this Pillow build cannot write AVIF")
        if picture.qt_reads(src):
            self.skipTest("this Qt build reads AVIF itself")
        copy = picture.qt_copy(src)
        self.assertNotEqual(copy, src)
        self.assertTrue(picture.qt_reads(copy))
        self.assertTrue(str(copy).endswith(".webp"))

    def test_readable_pictures_are_used_as_they_are(self):
        src = self.dir / "cover.png"
        Image.new("RGB", (8, 8), (1, 2, 3)).save(src)
        self.assertEqual(picture.qt_copy(src), src)

    def test_videos_are_never_converted(self):
        video = self.dir / "clip.mp4"
        video.write_bytes(b"not a picture")
        with self.assertNoLogs("utils.picture"):
            self.assertEqual(picture.qt_copy(video), video)

    def test_avif_is_a_picture_the_scraper_looks_for(self):
        self.assertIn(".avif", scraper.IMAGE_EXTS)


class FolderArtTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _wide(self, name, left, right):
        p = self.dir / f"{name}.png"
        im = Image.new("RGB", (800, 450), left)
        im.paste(right, (400, 0, 800, 450))
        im.save(p)
        return p

    def _pixel(self, path, x, y):
        with Image.open(path) as im:
            self.assertEqual(im.size, (folder_art.W, folder_art.H))
            return im.convert("RGB").getpixel((x, y))

    def test_each_slice_shows_the_part_it_was_moved_to(self):
        src = self._wide("a", (255, 0, 0), (0, 0, 255))
        dest = self.dir / "out.webp"
        drawn = folder_art.make("", [(src, 0, 0.5), (src, 1, 0.5), (src, 0, 0.5), (src, 1, 0.5)], dest)
        self.assertEqual(drawn, 4)
        for n, want_red in enumerate((True, False, True, False)):
            r, _, b = self._pixel(dest, 160 + 320 * n, 300)
            self.assertEqual(r > b, want_red, n)

    def test_name_tag_is_drawn_bottom_right_only_when_named(self):
        src = self._wide("a", (20, 20, 20), (20, 20, 20))
        dest = self.dir / "out.webp"
        folder_art.make("Demo", [(src, 0.5, 0.5)], dest)
        self.assertGreater(min(self._pixel(dest, 1270, 600)), 200)
        self.assertLess(max(self._pixel(dest, 40, 700)), 60)
        folder_art.make("  ", [(src, 0.5, 0.5)], dest)
        self.assertLess(max(self._pixel(dest, 1270, 600)), 60)

    def test_a_very_long_name_is_cut_to_fit(self):
        src = self._wide("a", (20, 20, 20), (20, 20, 20))
        dest = self.dir / "out.webp"
        folder_art.make("A very long folder name " * 10, [(src, 0.5, 0.5)], dest)
        self.assertLess(max(self._pixel(dest, 10, 600)), 60)

    def test_nothing_readable_writes_nothing(self):
        bad = self.dir / "broken.png"
        bad.write_bytes(b"not an image")
        dest = self.dir / "out.webp"
        self.assertEqual(folder_art.make("X", [(bad, 0.5, 0.5)], dest), 0)
        self.assertFalse(dest.exists())

    def test_candidates_are_all_of_this_folders_pictures(self):
        root = self.dir
        items = []
        for folder in ("Ann", "Bo"):
            (root / folder).mkdir()
            for i in range(6):
                item = {"file_path": str(root / folder / f"{i}.mp4"), "media_type": "movie", "title": str(i)}
                items.append(item)
                t = scraper.thumb_path(item)
                t.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (16, 9)).save(t)
        got = folder_art.candidates(items, str(root), "Ann")
        self.assertEqual(len(set(got)), 6)
        self.assertTrue(all(root / "Ann" in p.parents for p in got))

    def test_top_of_splits_subfolder_and_loose_files(self):
        root = str(self.dir)
        self.assertEqual(folder_art.top_of({"file_path": os.path.join(root, "Ann", "a.mp4")}, root), "Ann")
        self.assertEqual(folder_art.top_of({"file_path": os.path.join(root, "loose.mp4")}, root), "~")


class OpenFromWindowsTests(unittest.TestCase):
    def test_a_video_from_windows_is_brought_forward(self):
        root = Path(__file__).resolve().parent.parent
        main = (root / "main.py").read_text(encoding="utf-8")
        self.assertLess(main.index("foreground.allow()"), main.index("sock.write("))
        self.assertIn("self.engine.bring_to_front()", main)


if __name__ == "__main__":
    unittest.main()
