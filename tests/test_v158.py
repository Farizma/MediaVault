"""1.5.2: backups can be named (kept for good) and deleted; one What's new button (Release notes folded in)."""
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
