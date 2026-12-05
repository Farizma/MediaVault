"""1.5.1: no tags from date folders, code folders or a title's long folder name; Insights' tags scroll and filter."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from utils import autotag  # noqa: E402


def folder_tag(name):
    return autotag.tags_for(f"/lib/{name}/zz video.mkv", "/lib")


class FolderTagTests(unittest.TestCase):
    def test_dates_are_not_tags(self):
        for f in ("1 Jan", "12 Dec", "01 - January", "March 2017", "2017", "2017-03", "2017.03.14", "03-2017", "Sept"):
            self.assertEqual(folder_tag(f), [], f)

    def test_codes_and_long_title_folders_are_not_tags(self):
        for f in ("SONE-360", "BIGC-005", "BIBIVR-005 - AIKA - [VR] something long"):
            self.assertEqual(folder_tag(f), [], f)
        self.assertEqual(folder_tag("Yavanna - Elf's Cave of Pleasure (25.11 - 26.03) Parts"), [])

    def test_groups_stay(self):
        for f in ("Action", "Star Wars", "2017 Vids", "GoopyR34", "TY98", "Mayhem", "Juno", "ZZZ Series", "6K Renders"):
            self.assertEqual(folder_tag(f), [f], f)

    def test_retag_once_after_update(self):
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn('get_setting("autotag_v2_done") != "1"', main)
        self.assertIn("tagrules.retag_all()", main.split("autotag_v2_done")[1])

    def test_insights_tags_scroll_and_filter(self):
        qml = (ROOT / "ui/InsightsSheet.qml").read_text(encoding="utf-8")
        self.assertIn("id: tagScroll", qml)
        self.assertIn("Math.min(tagFlow.implicitHeight, 300)", qml)
        self.assertIn("id: tagFilter", qml)


if __name__ == "__main__":
    unittest.main()
