"""1.4.9: actor pages, videos open full screen, and What's New (before and after an update)."""
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import database as db  # noqa: E402
from utils import anilist, components, people, r18, tpdb  # noqa: E402

BODY = """## Media Vault 1.4.9

**Install or update:** Settings › About & Updates.

### 1.4.9
- **Actor pages.** Click a face.

### 1.4.8: a subtitle
- Tour.

### 1.4.7
- .nfo sync.

## Media Vault 1.4.2
Old header text that is not part of 1.4.7.
"""


class NotesTests(unittest.TestCase):
    def test_sections(self):
        s = components.note_sections(BODY)
        self.assertEqual(list(s), ["1.4.9", "1.4.8", "1.4.7"])
        self.assertEqual(s["1.4.9"], "- **Actor pages.** Click a face.")
        self.assertEqual(s["1.4.8"], "- Tour.")
        self.assertEqual(s["1.4.7"], "- .nfo sync.")                 # the older header below is left out

    def test_whats_new_since_and_upto(self):
        rel = {"tag_name": "v1.4.9", "html_url": "https://x/v1.4.9", "body": BODY}
        with mock.patch.object(components, "_get_json", return_value=rel) as get:
            out = components.whats_new("1.4.7", "1.4.9")
        self.assertTrue(get.call_args[0][0].endswith("/releases/tags/v1.4.9"))
        self.assertEqual([v["version"] for v in out["versions"]], ["1.4.9", "1.4.8"])     # newest first, skipped one too
        self.assertEqual(out["page"], "https://x/v1.4.9")
        with mock.patch.object(components, "_get_json", return_value=rel) as get:
            out = components.whats_new("1.4.8")
        self.assertTrue(get.call_args[0][0].endswith("/releases/latest"))
        self.assertEqual([v["version"] for v in out["versions"]], ["1.4.9"])

    def test_notes_without_sections_still_show(self):
        rel = {"tag_name": "v2.0.0", "body": "Big release."}
        with mock.patch.object(components, "_get_json", return_value=rel):
            self.assertEqual(components.whats_new("1.9.0")["versions"], [{"version": "2.0.0", "notes": "Big release."}])


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtGui import QGuiApplication
        cls.qapp = QGuiApplication.instance() or QGuiApplication([])
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        db.init_db()
        app = types.SimpleNamespace(engine=types.SimpleNamespace(hw=None), presence=None, play=lambda *a: None)
        cls.d = Dashboard(app, LibraryModel(), TabsModel(), FrameProvider())

    def runs(self):
        calls = []
        self.d._whats_new = lambda mode, since, upto, only=False: calls.append((mode, since, upto, only))
        self.d.whats_new_after_update()
        return calls

    def test_whats_new_after_update(self):
        import version
        with mock.patch.object(version, "VERSION", "1.4.9"):
            db.set_setting("last_version", "1.4.7")
            self.assertEqual(self.runs(), [("installed", "1.4.7", "1.4.9", False)])
            self.assertEqual(db.get_setting("last_version"), "1.4.9")
            self.assertEqual(self.runs(), [])                                   # once only
            db.set_setting("last_version", "")                                  # from 1.4.8 or older: this version's notes
            self.assertEqual(self.runs(), [("installed", "", "1.4.9", True)])
            db.set_setting("last_version", "1.5.0")                             # rolled back: nothing
            self.assertEqual(self.runs(), [])
            self.assertEqual(db.get_setting("last_version"), "1.4.9")

    def test_new_install_has_no_whats_new(self):
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        setup = main.split("def finish_setup")[1].split("def start_library")[0]
        self.assertIn('db.set_setting("last_version", version.VERSION)', setup)
        self.assertLess(setup.index("last_version"), setup.index("self.start_library()"))
        self.assertIn("self.dashboard.whats_new_after_update()", main.split("def start_library")[1])

    def test_actor_page(self):
        root = Path(tempfile.mkdtemp())
        did = db.add_directory(str(root), "Films", False, [], "tmdb")
        uids = []
        for title, year in [("Old Film", "2001-03-01"), ("New Film", "2020-05-01")]:
            f = root / f"{title}.mkv"
            f.write_bytes(b"")
            uid = db.file_id(f)
            uids.append(uid)
            db.add_items([{"uuid": uid, "file_path": db.norm(f), "parent_directory_id": did, "title": title,
                           "media_type": "movie", "release_date": year, "duration": 5400}], [])
        db.set_cast(uids[0], [{"id": 287, "name": "Pat Actor", "role": "Hero"}])
        db.set_cast(uids[1], [{"id": 999, "name": "Someone", "role": ""}, {"id": 287, "name": "Pat Actor", "role": "Villain"}])
        page = self.d.actorPage(287, "Pat Actor")
        self.assertEqual([t["title"] for t in page["titles"]], ["New Film", "Old Film"])     # newest first
        self.assertEqual([t["role"] for t in page["titles"]], ["Villain", "Hero"])
        self.assertEqual(page["stats"][0], ["In your vault", "2 titles"])
        from ui.dashboard import duration_label
        self.assertIn(["Running time", duration_label(10800)], page["stats"])
        self.assertEqual(page["source"], "tmdb")
        self.assertEqual(page["info"], {})                                     # nothing fetched yet

    def test_start_fullscreen_setting(self):
        from ui.dashboard import SETTINGS
        self.assertIn("start_fullscreen", SETTINGS)
        self.d.app.engine.start_full = True
        self.d.setSetting("start_fullscreen", "0")
        self.assertFalse(self.d.app.engine.start_full)
        self.d.setSetting("start_fullscreen", "1")
        self.assertTrue(self.d.app.engine.start_full)


class PeopleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db()

    def test_source_by_id(self):
        self.assertEqual(people.source_of(287), "tmdb")
        self.assertEqual(people.source_of(anilist.PERSON_OFFSET + 5), "anilist")
        self.assertEqual(people.source_of(tpdb.PERSON_OFFSET + 5), "tpdb")
        self.assertEqual(people.source_of(r18.PERSON_OFFSET + 1044864), "r18")
        pid = db.person_named("Someone I Added")
        self.assertEqual(people.source_of(pid), "custom")

    def test_age(self):
        with mock.patch.object(people, "date", wraps=people.date) as d:
            d.today.return_value = people.date(2026, 12, 5)
            self.assertEqual(people.age("1990-12-06"), "35")
            self.assertEqual(people.age("1990-12-05"), "36")
        self.assertEqual(people.age("1950-01-01", "2000-06-01"), "50")
        self.assertEqual(people.age("1990"), "")

    def test_fetch_keeps_only_known_facts_and_caches(self):
        got = {"bio": "Hi", "facts": [["Born", "1 May 1990"], ["Birthplace", ""]], "links": [["TMDB", "https://x"], ["IMDb", ""]],
               "photo_url": ""}
        with mock.patch.dict(people.FETCH, {"tmdb": lambda pid, name: dict(got)}):
            out = people.fetch(4242, "A Person")
        self.assertEqual(out["facts"], [["Born", "1 May 1990"]])
        self.assertEqual(out["links"], [["TMDB", "https://x"]])
        cached = people.cached(4242)
        self.assertEqual(cached["bio"], "Hi")
        self.assertFalse(people.is_stale(cached))
        self.assertTrue(people.is_stale({**cached, "fetched": "2020-01-01T00:00:00+00:00"}))

    def test_a_failing_site_gives_an_empty_page(self):
        def boom(pid, name):
            raise OSError("offline")
        with mock.patch.dict(people.FETCH, {"tmdb": boom}):
            self.assertEqual(people.fetch(4343, "B Person"), {})
        self.assertIsNone(people.cached(4343))
        with mock.patch.dict(people.FETCH, {"tmdb": lambda pid, name: {}}):     # nothing found (no key yet): not kept
            self.assertEqual(people.fetch(4344, "C Person"), {})
        self.assertIsNone(people.cached(4344))

    def test_tmdb_shape(self):
        p = {"id": 287, "biography": "Bio.", "birthday": "1963-12-18", "deathday": None, "place_of_birth": "Shawnee",
             "known_for_department": "Acting", "also_known_as": ["B. P."], "profile_path": "/a.jpg",
             "external_ids": {"imdb_id": "nm0000093"}}
        with mock.patch.object(people.scraper, "api_keys", return_value={"tmdb": "k"}), \
             mock.patch.object(people.scraper, "_tmdb_json", return_value=p):
            out = people._tmdb(287)
        self.assertEqual(out["facts"][0], ["Born", "1963-12-18"])          # 1.5.9: a date; the age is added when shown
        self.assertEqual(out["photo_url"], "https://image.tmdb.org/t/p/h632/a.jpg")
        self.assertIn(["IMDb", "https://www.imdb.com/name/nm0000093/"], out["links"])
        with mock.patch.object(people.scraper, "api_keys", return_value={"tmdb": ""}):
            self.assertEqual(people._tmdb(287), {})                              # no key: nothing to look up


class StaticTests(unittest.TestCase):
    def test_player_opens_full_screen(self):
        src = (ROOT / "player/player_engine.py").read_text(encoding="utf-8")
        start = src.split("def _start(")[1].split("\n    def ")[0]
        self.assertIn("if self.start_full:", start)
        self.assertIn("self._enter_fullscreen(screen)", start)
        self.assertLess(start.index("self.win.show()"), start.index("if self.start_full:"))   # a window first (Esc goes back to it)
        self.assertIn('self.engine.start_full = db.get_setting("start_fullscreen") != "0"', (ROOT / "main.py").read_text(encoding="utf-8"))

    def test_cast_faces_open_the_actor_page(self):
        dv = (ROOT / "ui/DetailView.qml").read_text(encoding="utf-8")
        self.assertIn("onTapped: root.actorAsked(modelData.id, modelData.name, faceDisc)", dv)
        dash = (ROOT / "ui/Dashboard.qml").read_text(encoding="utf-8")
        self.assertIn("onActorAsked: (id, name, source) => actorPage.show(id, name, source)", dash)
        self.assertIn("onInstallAsked: settings.installApp()", dash)


if __name__ == "__main__":
    unittest.main()
