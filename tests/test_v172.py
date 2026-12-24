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

    def test_avif_is_a_picture_the_scraper_looks_for(self):
        self.assertIn(".avif", scraper.IMAGE_EXTS)


class FolderArtTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _cover(self, name, color):
        p = self.dir / f"{name}.png"
        Image.new("RGB", (300, 450), color).save(p)
        return p

    def test_generated_picture_is_a_square_of_the_right_size(self):
        tiles = [(self._cover(f"t{i}", (i * 9, 40, 90)), f"Title {i}") for i in range(3)]
        dest = self.dir / "out.webp"
        drawn = folder_art.make("Artists", 3, tiles, dest)
        self.assertEqual(drawn, 3)
        with Image.open(dest) as im:
            self.assertEqual(im.size, (folder_art.SIZE, folder_art.SIZE))

    def test_no_tiles_still_makes_a_header_only_picture(self):
        dest = self.dir / "empty.webp"
        self.assertEqual(folder_art.make("Empty", 0, [], dest), 0)
        self.assertTrue(dest.exists())

    def test_tiles_are_capped_and_unreadable_files_are_skipped(self):
        good = [(self._cover(f"g{i}", (30, 30, 30)), f"G{i}") for i in range(folder_art.MAX_TILES + 4)]
        bad = (self.dir / "broken.png", "Broken")
        bad[0].write_bytes(b"not an image")
        dest = self.dir / "many.webp"
        drawn = folder_art.make("Many", len(good), [bad] + good, dest)
        self.assertLessEqual(drawn, folder_art.MAX_TILES)
        self.assertGreater(drawn, 0)

    def test_top_of_splits_subfolder_and_loose_files(self):
        root = str(self.dir)
        self.assertEqual(folder_art.top_of({"file_path": os.path.join(root, "Ann", "a.mp4")}, root), "Ann")
        self.assertEqual(folder_art.top_of({"file_path": os.path.join(root, "loose.mp4")}, root), "~")


if __name__ == "__main__":
    unittest.main()
