"""1.5.15: the banner about the new name, and updates from the repository's old or new address."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())

import latest_notes  # noqa: E402
import version  # noqa: E402
from utils import components  # noqa: E402


class NewNameTests(unittest.TestCase):
    def test_installers_from_the_old_address_or_the_new(self):
        for repo in version.REPOS:
            with mock.patch.object(components, "asset_digest", return_value=""), self.assertRaisesRegex(ValueError, "checksum"):
                components.download_setup(f"https://github.com/{repo}/releases/download/v9/a_setup.exe", "a_setup.exe")
        with self.assertRaisesRegex(ValueError, "unexpected address"):
            components.download_setup("https://github.com/Farizma/MediaVaultOther/releases/download/v9/a_setup.exe", "a_setup.exe")

    def test_banner_links_to_the_latest_release(self):
        qml = (ROOT / "ui" / "Main.qml").read_text(encoding="utf-8")
        self.assertIn('Backend.openLink(Backend.appInfo().page + "/latest")', qml)
        self.assertIn("visible: out && !closed", qml)              # only when there is something newer to get
        self.assertIn("topMargin: moved.height", qml)              # pushes the library down, covers nothing

    def test_release_notes_are_this_versions_only(self):
        out = latest_notes.latest((ROOT / "RELEASE_NOTES.md").read_text(encoding="utf-8"), version.VERSION)
        self.assertEqual(list(components.note_sections(out)), [version.VERSION])


if __name__ == "__main__":
    unittest.main()
