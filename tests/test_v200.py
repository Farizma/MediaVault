"""2.0.0: MediaVault Collector. Update channels, the vault shows before the app is built, regrouped Settings."""
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())

import database as db  # noqa: E402
import setup  # noqa: E402
import version  # noqa: E402
from utils import components  # noqa: E402


def rel(tag, pre=False, draft=False):
    return {"tag_name": tag, "prerelease": pre, "draft": draft, "html_url": tag, "body": "### 2.1.0\n- New\n\n### 2.0.0\n- Old\n",
            "assets": [{"name": f"MediaVault_{tag}_setup.exe", "browser_download_url": f"u/{tag}"}]}


class ChannelTests(unittest.TestCase):
    ALL = [rel("v2.1.0-nightly.12", True), rel("v2.1.0-beta.9", True), rel("v2.1.0-beta.10", True), rel("v2.0.0"), rel("v9.0.0", draft=True)]

    def setUp(self):
        db.init_db()
        self.addCleanup(lambda: [db.set_setting(k, "") for k in ("update_channel", "developer_mode")])

    def newest(self, channel, dev="0"):
        db.set_setting("update_channel", channel)
        db.set_setting("developer_mode", dev)
        with mock.patch.object(components, "_get_json", lambda url: self.ALL if "per_page" in url else rel("v2.0.0")):
            return components.app_release()["version"]

    def test_order(self):
        up = ["1.5.14", "2.0.0-beta.3", "2.0.0-beta.10", "2.0.0-nightly.11", "2.0.0", "2.0.1-beta.12"]
        for old, new in zip(up, up[1:]):
            self.assertTrue(components.newer(new, old), (new, old))
            self.assertFalse(components.newer(old, new), (old, new))

    def test_each_channel_gets_its_own_newest(self):
        self.assertEqual(self.newest(""), "2.0.0")
        self.assertEqual(self.newest("stable"), "2.0.0")
        self.assertEqual(self.newest("beta"), "2.1.0-beta.10")
        self.assertEqual(self.newest("nightly", dev="1"), "2.1.0-nightly.12")

    def test_nightly_needs_developer_mode(self):
        self.assertEqual(self.newest("nightly"), "2.0.0")
        self.assertEqual(components.channel(), "stable")

    def test_a_betas_notes_are_its_versions(self):
        with mock.patch.object(components, "_get_json", return_value=rel("v2.1.0-beta.10")):
            out = components.whats_new("2.0.0", "2.1.0-beta.10")
        self.assertEqual([v["version"] for v in out["versions"]], ["2.1.0"])

    def test_skipped_versions_come_from_their_own_releases(self):
        def one(v, pre=False):
            return {**rel(f"v{v}", pre), "body": f"### {v}\n- Notes of {v}\n"}
        every = [one("2.2.0"), one("2.1.0"), one("2.1.5", pre=True), one("2.0.0")]
        with mock.patch.object(components, "_get_json", lambda url: every if "per_page" in url else every[0]):
            out = components.whats_new("2.0.0", "2.2.0")
        self.assertEqual([v["version"] for v in out["versions"]], ["2.2.0", "2.1.0"])

        def offline(url):
            if "per_page" in url:
                raise OSError("rate limited")
            return every[0]
        with mock.patch.object(components, "_get_json", offline):
            self.assertEqual([v["version"] for v in components.whats_new("2.0.0", "2.2.0")["versions"]], ["2.2.0"])

    def test_a_release_is_published_with_only_its_own_notes(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import latest_notes
        text = (ROOT / "RELEASE_NOTES.md").read_text(encoding="utf-8")
        out = latest_notes.latest(text, version.VERSION + "-beta.3")
        number = version.VERSION.split("-")[0]
        self.assertEqual(list(components.note_sections(out)), [number])
        self.assertIn("Install or update", out)
        self.assertNotIn("### 1.5.14", out)
        with self.assertRaises(SystemExit):
            latest_notes.latest(text, "99.0.0")

    def test_installers_only_from_this_repo_old_name_or_new(self):
        for repo in version.REPOS:
            with self.assertRaisesRegex(ValueError, "checksum"):      # address accepted; then it wants the checksum
                with mock.patch.object(components, "asset_digest", return_value=""):
                    components.download_setup(f"https://github.com/{repo}/releases/download/v9/a_setup.exe", "a_setup.exe")
        with self.assertRaisesRegex(ValueError, "unexpected address"):
            components.download_setup("https://github.com/Farizma/MediaVaultEvil/releases/download/v9/a_setup.exe", "a_setup.exe")

    def test_pre_releases_are_never_latest(self):
        yml = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        self.assertIn("branches: [main, beta, nightly]", yml)
        self.assertIn('{ "--prerelease" } else { "--latest" }', yml)


class RenameTests(unittest.TestCase):
    def test_upgrade_replaces_the_old_shortcuts(self):
        iss = (ROOT / "installer.iss").read_text(encoding="utf-8")
        self.assertIn("AppId={{6F1C2D4E-8A3B-4C7D-9E21-5B0F7A9C3D18}", iss)
        self.assertIn("AppName=MediaVault Collector", iss)
        self.assertIn(r'Type: files; Name: "{autodesktop}\Media Vault.lnk"', iss)
        self.assertIn(r'Type: files; Name: "{autoprograms}\Media Vault\Media Vault.lnk"', iss)
        self.assertIn("VersionInfoVersion={#NumericVersion}", iss)

    def test_what_older_versions_wrote_is_still_recognised(self):
        from utils import nfo
        self.assertEqual(nfo.HEADER, "Made by Media Vault")
        self.assertIn('manifest.get("app") != "Media Vault"', (ROOT / "utils/backup_manager.py").read_text(encoding="utf-8"))


class StartTests(unittest.TestCase):
    def test_nothing_reads_the_backend_before_it_exists(self):
        for n, line in enumerate((ROOT / "ui/Main.qml").read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("//")[0]
            if re.search(r"\bBackend\b", code):
                self.assertIn("booted", code, n)

    def test_complete_install_is_not_loaded_to_be_checked(self):
        b = Path(tempfile.mkdtemp())
        with mock.patch("utils.bin_dir", return_value=b), mock.patch("utils.use_bin_dir"), \
                mock.patch.object(setup, "_package_ok", return_value=True), mock.patch.object(setup, "has_lib") as load:
            self.assertFalse(setup._looks_complete())
            (b / "libmpv-2.dll").write_bytes(b"")
            (b / "libvlc.dll").write_bytes(b"")
            self.assertTrue(setup.run_setup())
            load.assert_not_called()


class SettingsTests(unittest.TestCase):
    def test_every_page_has_one_tab(self):
        qml = (ROOT / "ui/SettingsView.qml").read_text(encoding="utf-8")
        block = qml[qml.index("readonly property var sections:"):qml.index("readonly property var tabs:")]
        tabs = re.findall(r'\["[^"]+", "([^"#]+)"\]', block)
        pages = set(re.findall(r'visible: root\.sectionName === "([^"]+)"', qml))
        self.assertEqual(sorted(tabs), sorted(pages))
        self.assertEqual(len(tabs), len(set(tabs)))


if __name__ == "__main__":
    unittest.main()
