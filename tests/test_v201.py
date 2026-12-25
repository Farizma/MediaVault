"""2.0.1: "Clean up unused" never takes artwork that is in use, and what it takes goes to the Recycle Bin."""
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
from utils import cleanup, scraper as s  # noqa: E402

PATHS = (s.poster_path, s.fanart_path, s.custom_front_path, s.custom_back_path, s.custom_spine_path, s.disc_path,
         s.custom_disc_path, s.banner_path, s.thumb_path, s.still_path)


def touch(p) -> Path:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")
    return p


class InUseTests(unittest.TestCase):
    def setUp(self):
        db.init_db()
        with db._tx() as c:
            for t in ("media_items", "scanned_directories", "cast_members"):
                c.execute(f"DELETE FROM {t}")
        shutil.rmtree(db.data_dir() / "cache", ignore_errors=True)          # other tests' leftovers
        self.root = Path(tempfile.mkdtemp()) / "Media"
        self.items = (self.tab("All films", "", ["Heat (1995).mkv", "A/Alone.mkv"], "movie")
                      + self.tab("Inside", "Inside", ["Inner.mkv", "Deep/Deeper.mkv"], "movie")
                      + self.tab("TV", "TV", ["Show/Season 1/Show S01E01.mkv", "Show/Season 1/Show S01E02.mkv"], "show")
                      + self.tab("Clips", "Clips", ["Trip.mp4"], "clip"))
        self.art = [touch(f(i)) for i in self.items for f in PATHS]
        self.art += [touch(s.gallery_dir(i) / n) for i in self.items for n in ("c-1.webp", "s-1.webp")]
        # a video the library does not list (left out, or not scanned yet) and a clip's downloaded subtitles
        touch(self.root / "Extra.mkv")
        self.art += [touch(self.root / s.ASSET_DIR / "Extra.webp"), touch(self.root / "Clips" / s.ASSET_DIR / "Trip.en.srt"),
                     touch(db.data_dir() / "cache" / "set-77.thumb.webp"), touch(db.data_dir() / "cache" / "box" / "set-77-front-a.png")]
        self.gone = [touch(self.root / s.ASSET_DIR / "Old Film.webp"), touch(self.root / s.ASSET_DIR / "Old Film.gallery" / "s-1.webp"),
                     touch(self.root / "Inside" / s.ASSET_DIR / "Gone.thumb.webp"), touch(self.root / "Emptied" / s.ASSET_DIR / "_series.banner.webp")]

    def tab(self, name, sub, files, kind):
        folder = self.root / sub
        rows = []
        for f in files:
            touch(folder / f)
        did = db.add_directory(str(folder), name, kind != "clip")
        for f in files:
            rows.append({"uuid": db.file_id(str(folder / f)), "file_path": db.norm(str(folder / f)), "parent_directory_id": did,
                         "title": Path(f).stem, "media_type": kind, "collection_id": 77 if f == "Inner.mkv" else None})
        db.add_items(rows)
        return rows

    def test_only_what_is_unused_goes(self):
        usage = cleanup.usage()
        self.assertEqual(usage["unusedCount"], len(self.gone))
        self.assertEqual(len({p for p, *_ in cleanup.scan()}), len(cleanup.scan()))         # nothing counted from two tabs
        n, _ = cleanup.run("unused")
        self.assertEqual(n, len(self.gone))
        self.assertEqual([p for p in self.art if not p.exists()], [])
        self.assertEqual([p for p in self.gone if p.exists()], [])

    def test_everything_the_app_saves_is_recognised(self):
        for f in PATHS:
            name = f(self.items[0]).name
            self.assertIn("Heat (1995)", {stem for stem, _ in cleanup._owners(name)}, name)


class ViewMoreTests(unittest.TestCase):
    QML = (ROOT / "ui" / "DetailView.qml").read_text(encoding="utf-8")

    def test_keys_typed_in_a_box_never_reach_view_more(self):
        col = self.QML[self.QML.index("id: col\n"):self.QML.index("id: section\n")]
        keys = col[col.index("Keys.onPressed"):col.index("// with a banner")]
        self.assertIn("e.accepted = true", keys)                       # Enter does not play, arrows do not turn the set
        self.assertIn("root.forceActiveFocus()", keys)                 # Esc ends the edit

    def test_no_description_is_a_line_that_opens_the_box(self):
        self.assertIn('text: "Add description"', self.QML)
        self.assertEqual(self.QML.count("                    Synopsis {\n"), 2)       # a title's, and a film's in a box set
        self.assertIn("visible: syn.adding || editing || text !== \"\"", self.QML)


if __name__ == "__main__":
    unittest.main()
