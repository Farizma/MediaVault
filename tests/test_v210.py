"""2.0.0, second half: tags lead to the Search page and come off for good, edits go into the .nfo, subtitles, the player window's shape."""
import json
import io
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
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import database as db  # noqa: E402
from utils import cleanup, nfo, search, subtitles, tagrules  # noqa: E402


class Library(unittest.TestCase):
    def setUp(self):
        db.init_db()
        self.dir = Path(tempfile.mkdtemp())
        self.did = db.add_directory(str(self.dir), "T", False)
        self.addCleanup(db.remove_directory, self.did)

    def film(self, name="Heat", **cols):
        p = self.dir / f"{name}.mkv"
        p.write_bytes(b"")
        row = {"uuid": db.file_id(db.norm(str(p))), "file_path": db.norm(str(p)), "parent_directory_id": self.did, "title": name,
               "media_type": "movie", **cols}
        db.add_items([row])
        return row["uuid"], p


class RemovedTagTests(Library):
    def test_a_removed_tag_stays_off_until_you_add_it(self):
        u, p = self.film("Heat 1080p")
        tagrules.retag_all([db.get_directory(self.did)])
        self.assertIn("auto:1080p", db.tags_for(u))
        db.remove_tag_many([u], "auto:1080p")
        db.set_tag_group([u], "genre:", ["Drama", "Crime"])
        db.remove_tag_many([u], "genre:Crime")
        tagrules.retag_all([db.get_directory(self.did)])                 # a rescan, a rule, a scrape
        db.set_tag_group([u], "genre:", ["Drama", "Crime"])
        db.add_items([], [(u, "genre:Crime")])
        self.assertEqual(db.tags_for(u), ["genre:Drama"])
        db.add_tag(u, "genre:Crime")                                     # by hand
        db.set_tag_group([u], "genre:", ["Drama", "Crime"])
        self.assertIn("genre:Crime", db.tags_for(u))
        db.remove_tag_many([u], "genre:Drama")
        db.set_tag_group([u], "genre:", ["Drama"], asked=True)           # chosen in Fix Scraped Data
        self.assertIn("genre:Drama", db.tags_for(u))

    def test_kept_when_the_file_moves_and_in_a_backup(self):
        u, p = self.film()
        db.add_tag(u, "Loud")
        db.remove_tag_many([u], "Loud")
        self.assertIn({"media_uuid": u, "tag_name": "Loud"}, db.export_user_data()["removed_tags"])
        self.assertEqual(db.removed_tags(db.move_item(u, str(self.dir / "Heat 2.mkv"))), {"loud"})

    def test_search_takes_an_automatic_tag_by_its_name(self):
        u, _ = self.film()
        v, _ = self.film("Ronin")
        self.film("Dune")
        db.add_items([], [(u, "auto:Loud one"), (v, "Loud one")])
        self.assertEqual({c["uuid"] for c in search.run({"tags": ["Loud one"]})}, {u, v})
        self.assertIn({"value": "Loud one", "label": "Loud one", "count": 2}, search.facets()["tags"])


class NfoSyncTests(Library):
    def sync(self, u, **edit):
        item = db.get_media(u)
        nfo.update(item, nfo.details_of(item), **edit)
        return nfo.read(item["file_path"])

    def test_tags_go_in_and_come_out(self):
        u, p = self.film()
        db.add_tag(u, "Rainy day")
        db.add_items([], [(u, "auto:4K")])
        db.set_tag_group([u], "genre:", ["Crime"])
        got = self.sync(u)
        self.assertEqual((got["tags"], got["genres"]), (["Rainy day"], ["Crime"]))
        db.remove_tag_many([u], "Rainy day")
        db.remove_tag_many([u], "genre:Crime")                           # the last one: the file must not keep it
        got = self.sync(u)
        self.assertEqual((got["tags"], got["genres"]), ([], []))

    def test_another_programs_tags_stay_and_import(self):
        u, p = self.film()
        p.with_suffix(".nfo").write_text("<movie><title>Heat</title><tag>heist</tag><tag>la</tag><runtime>170</runtime></movie>", encoding="utf-8")
        db.add_tag(u, "Mine")
        self.assertEqual(self.sync(u)["tags"], ["Mine", "heist", "la"])
        self.assertIn("<runtime>170</runtime>", p.with_suffix(".nfo").read_text(encoding="utf-8"))
        nfo.apply([u], nfo.read(str(p)), move_set=True)
        self.assertEqual({t for t in db.tags_for(u)}, {"Mine", "heist", "la"})

    def test_cleared_fields_and_cast(self):
        u, p = self.film()
        db.set_synopsis_many([u], "Words")
        db.add_to_set([u], *db.set_named("My set"))
        got = self.sync(u)
        self.assertEqual((got["plot"], got["set"]), ("Words", "My set"))
        db.set_synopsis_many([u], "")
        db.remove_from_set([u])
        got = self.sync(u, clear=("synopsis", "set"))
        self.assertEqual((got["plot"], got["set"]), ("", ""))
        db.add_cast_member(u, db.give_person_id("Kai Moreno"), "Kai Moreno", "Lead")
        self.assertEqual([a["name"] for a in self.sync(u, cast=True)["actors"]], ["Kai Moreno"])
        db.remove_cast_member(u, "Kai Moreno")
        self.assertEqual(self.sync(u, cast=True, drop_actor="Kai Moreno")["actors"], [])

    def test_a_movie_nfo_of_several_videos_is_not_written(self):
        u, p = self.film()
        shared = self.dir / "movie.nfo"
        shared.write_text("<movie><title>Shared</title></movie>", encoding="utf-8")
        self.assertEqual(nfo.own(str(p)), shared)
        self.film("Ronin")
        self.assertIsNone(nfo.own(str(p)))
        self.sync(u)
        self.assertEqual(shared.read_text(encoding="utf-8"), "<movie><title>Shared</title></movie>")
        self.assertTrue(p.with_suffix(".nfo").is_file())


class ViewMoreTests(Library):
    def setUp(self):
        Library.setUp(self)
        import types
        from PySide6.QtWidgets import QApplication
        self.qt = QApplication.instance() or QApplication([])
        from ui.dashboard import Dashboard, LibraryModel, TabsModel
        from ui.dvd_box import FrameProvider
        self.d = Dashboard(types.SimpleNamespace(engine=types.SimpleNamespace(hw=None), presence=None, play=lambda *a: None),
                           LibraryModel(), TabsModel(), FrameProvider())

    def test_every_edit_goes_into_a_nfo_that_is_there(self):
        u, p = self.film()
        read = lambda: nfo.read(str(p))                                                # noqa: E731
        self.d.addTag(u, "Early")
        self.assertIsNone(read())                                                      # none is made on its own
        nfo.write_for(db.get_media(u))
        self.d.addTag(u, "Rainy day")
        self.assertEqual(read()["tags"], ["Early", "Rainy day"])
        self.d.removeTag(u, "Early")
        self.d.setSynopsis(u, "Words")
        self.assertEqual((read()["tags"], read()["plot"]), (["Rainy day"], "Words"))
        self.d.setSynopsis(u, "")
        self.d.addToSet(u, 0, "Night films")
        self.assertEqual((read()["plot"], read()["set"]), ("", "Night films"))
        self.d.removeFromSet(u)
        self.d.addActor([u], "Kai Moreno", "", "")
        self.assertEqual((read()["set"], [a["name"] for a in read()["actors"]]), ("", ["Kai Moreno"]))
        self.d.renameTag("Rainy day", "Storm")
        self.assertEqual(read()["tags"], ["Storm"])

    def test_the_import_button(self):
        import ui
        u, p = self.film()
        mine = Path(tempfile.mkdtemp()) / "mine.en.srt"
        mine.write_text("x")
        with mock.patch.object(ui, "pick_files", return_value=[str(mine)]) as picker:
            self.d.importSubtitles(u)
            self.qt.processEvents()
        self.assertEqual(os.path.normcase(picker.call_args[0][1]), os.path.normcase(str(p.parent)))        # opens in the film's folder
        self.assertTrue(p.with_name("Heat.en.srt").is_file())

    def test_subtitles_of_a_series_go_to_their_episodes(self):
        folder = self.dir / "Harbour"
        folder.mkdir()
        rows = []
        for n in (1, 2):
            f = folder / f"Harbour S01E0{n}.mkv"
            f.write_bytes(b"")
            rows.append({"uuid": db.file_id(db.norm(str(f))), "file_path": db.norm(str(f)), "parent_directory_id": self.did,
                         "title": f"Harbour S01E0{n}", "media_type": "show", "file_tags": '{"subs": []}'})
        db.add_items(rows)
        key = "show:" + os.path.dirname(rows[0]["file_path"])
        self.assertEqual(len(db.episodes_in(key[5:])), 2)
        give = Path(tempfile.mkdtemp())
        for name in ("Harbour.S01E02.en.srt", "Harbour.S01E09.en.srt"):
            (give / name).write_text("x")
        said = []
        self.d.toast.connect(said.append)
        self.d._import_subtitles(key, [str(f) for f in sorted(give.iterdir())])
        self.assertEqual(sorted(x.name for x in folder.glob("*.srt")), ["Harbour S01E02.en.srt"])
        self.assertIn("matches no episode", said[0])
        got = self.d.subtitles(key)
        self.assertEqual((got["have"], got["episodes"], got["known"]), (1, 2, True))


class SubtitleTests(Library):
    def given(self, name, text="1\n00:00:01,000 --> 00:00:02,000\nHi\n"):
        p = Path(tempfile.mkdtemp()) / name
        p.write_text(text, encoding="utf-8")
        return str(p)

    def test_names_and_languages(self):
        _, p = self.film("Dr.No")
        self.film("Ronin")                                                              # two films: only its own files
        for name in ("Dr.No.srt", "Dr.No.eng.srt", "Dr.No.pt-BR.forced.ass", "Dr.No 2.srt", "Dr.Nope.srt", "Dr.No.txt"):
            (self.dir / name).write_text("x")
        self.assertEqual([(f["name"], f["lang"], f["forced"]) for f in subtitles.files_for(str(p))],
                         [("Dr.No.eng.srt", "en", False), ("Dr.No.pt-BR.forced.ass", "pt", True), ("Dr.No.srt", "", False)])

    def test_files_beside_a_video_are_found_whatever_their_name(self):
        names = lambda p: [(f["name"], f["lang"]) for f in subtitles.files_for(str(p))]          # noqa: E731
        _, p = self.film("Paper Moons (2011) 1080p")
        (self.dir / "Subs").mkdir()
        for n in ("English.srt", "Paper.Moons.2011.WEB.fr.srt", "Subs/2_Spanish.srt"):
            (self.dir / n).write_text("x")
        self.assertEqual(names(p), [("English.srt", "en"), ("Paper.Moons.2011.WEB.fr.srt", "fr"), ("2_Spanish.srt", "es")])      # the only video here
        self.film("Ronin (1998)")
        self.assertEqual(names(p), [("Paper.Moons.2011.WEB.fr.srt", "fr")])                      # two: only the same title
        self.assertEqual(names(self.dir / "Ronin (1998).mkv"), [])
        _, e1 = self.film("Harbour S01E01")
        _, e2 = self.film("Harbour S01E02")
        (self.dir / "harbour.s01e02.web.en.srt").write_text("x")
        (self.dir / "Subs" / "Harbour S01E01").mkdir()
        (self.dir / "Subs" / "Harbour S01E01" / "2_English.srt").write_text("x")
        self.assertEqual((names(e1), names(e2)), ([("2_English.srt", "en")], [("harbour.s01e02.web.en.srt", "en")]))

    def test_the_cc_button(self):
        from player.player_engine import PlayerEngine
        e = PlayerEngine(lambda p: None, None)
        now = [2]
        tracks = lambda kind: [{"id": 0, "title": "Off", "on": now[0] == 0}] + [                 # noqa: E731
            {"id": i, "title": t, "lang": t, "on": now[0] == i} for i, t in ((1, "fre"), (2, "ger"), (3, "eng"))]
        e.core = mock.Mock(tracks=tracks, set_sub=lambda i: now.__setitem__(0, i))
        seen = []
        for _ in range(3):
            e.toggleSubs()
            seen.append(now[0])
        self.assertEqual(seen, [0, 2, 0])                                                        # the ones you had
        e._sub_last = 0
        e.toggleSubs()
        self.assertEqual(now[0], 3)                                                              # else your language
        e.core = None

    def test_the_cc_panel(self):
        from player.player_engine import MpvCore
        core = MpvCore.__new__(MpvCore)
        core.p = mock.Mock(track_list=[{"type": "sub", "id": i, "lang": lang, "title": title, "selected": i == 1}
                                       for i, (lang, title) in enumerate((("eng", "English.srt"), ("fre", None), ("en", "Heat.sdh.srt"), (None, "Signs")), 1)])
        self.assertEqual([t["title"] for t in core.tracks("sub")], ["Off", "English", "French", "English \u00B7 Heat.sdh", "Signs"])
        hud = (ROOT / "player/Hud.qml").read_text(encoding="utf-8")
        av, cc = hud[hud.index("id: panel\n"):hud.index("id: ccMenu\n")], hud[hud.index("id: ccMenu\n"):hud.index("id: vrMenu\n")]
        for moved in ("Player.setSub(", "Player.findSubtitles()", "Player.setSubDelay(", "Player.setSubStyle("):
            self.assertIn(moved, cc)
            self.assertNotIn(moved, av)

    def test_import_rename_remove(self):
        _, p = self.film()
        add = lambda n: subtitles.add(str(p), self.given(n)).name                       # noqa: E731
        self.assertEqual([add("Movie.2019.en.srt"), add("Other (English).srt"), add("x.EN.forced.srt"), add("Dr.No.srt"), add("notes.srt")],
                         ["Heat.en.srt", "Heat.en.2.srt", "Heat.en.forced.srt", "Heat.srt", "Heat.2.srt"])     # nothing replaced
        with self.assertRaises(subtitles.SubtitleError):
            add("virus.exe")
        with self.assertRaises(subtitles.SubtitleError):
            subtitles.remove(str(p), self.given("someone-elses.srt"))
        self.assertEqual(subtitles.set_language(str(p), str(p.with_name("Heat.srt")), "fr").name, "Heat.fr.srt")
        with self.assertRaises(subtitles.SubtitleError):
            subtitles.set_language(str(p), str(p.with_name("Heat.fr.srt")), "../../x")
        subtitles.remove(str(p), str(p.with_name("Heat.fr.srt")))
        self.assertFalse(p.with_name("Heat.fr.srt").exists())

    def test_known_or_not_and_the_search_filter(self):
        sub = lambda s: json.dumps({"hdr": "", "tags": [], "subs": s})                 # noqa: E731
        a, _ = self.film("A", file_tags=sub([{"lang": "jpn", "title": "", "forced": False}]))
        b, _ = self.film("B", file_tags=sub([]))
        c, p = self.film("C", file_tags=sub([]))
        n, _ = self.film("D")                                                          # not read yet: in neither
        p.with_name("C.en.srt").write_text("x")
        self.assertEqual({x["uuid"] for x in search.run({"subtitles": "with", "tabs": [self.did]})}, {a, c})
        self.assertEqual({x["uuid"] for x in search.run({"subtitles": "without", "tabs": [self.did]})}, {b})
        self.assertIn(n, [r["uuid"] for r in db.unread_files()])
        self.assertNotIn(b, [r["uuid"] for r in db.unread_files()])

    def test_clean_up_knows_a_second_download(self):
        self.assertIn("Heat (1995)", {o for o, _ in cleanup._owners("Heat (1995).en.2.srt")})

    def test_the_player_adds_what_mpv_did_not(self):
        from player.player_engine import MpvCore
        core = MpvCore.__new__(MpvCore)
        core.p = mock.Mock(path="/v/Heat.mkv", track_list=[{"type": "sub", "external-filename": "/v/Heat.en.srt"}])
        files = [{"name": n, "path": f"/v/{n}", "lang": "en"} for n in ("Heat.en.srt", "Heat.en.2.srt")]
        self.assertFalse(core.add_own_subs("/v/Next.mkv", files))                      # still the video before
        self.assertTrue(core.add_own_subs("/v/Heat.mkv", files))
        core.p.command.assert_called_once_with("sub-add", "/v/Heat.en.2.srt", "auto", "Heat.en.2.srt", "en")


class SubtitleCatTests(Library):
    LIST = """<tr><td><a href="subs/1/Paper.Moons.2011.WEB.html">Paper.Moons.2011.WEB</a> (translated from Japanese)</td><td>1,884 downloads</td><td>109 languages</td></tr>
<tr><td><a href="subs/2/Paper.Moons.2011.BluRay.html">Paper.Moons.2011.BluRay</a> (translated from English)</td><td><i class="fas fa-thumbs-up"></i></td><td>12 downloads</td></tr>
<tr><td><a href="subs/3/Paper.Moons.2.2015.html">Paper.Moons.2.2015</a> (translated from English)</td></tr>
<tr><td><a href="https://evil.example/subs/4/x.html">Paper Moons 2011</a></td></tr>"""

    def page(self, url, limit=0, step=None):
        self.asked.append(url)
        if "index.php" in url:
            return self.LIST.encode()
        n = re.search(r"subs/(\d+)/(.+)\.html", url)
        return (f'<button id="fr" class="yellow-link">Translate</button><a id="download_en"  onclick="x(1);" href="/subs/9{n[1]}/{n[2]}-en.srt" '
                'class="green-link">Download</a>').encode()

    def test_only_this_title_originals_first(self):
        self.asked = []
        u, p = self.film("Paper Moons (2011)", release_date="2011-05-01")
        db.update_media(u, title="Paper Moons")
        with mock.patch.object(subtitles, "_cat_page", self.page):
            got = subtitles.find_for("", db.get_media(u), str(p), "en")
            self.assertEqual([(g["release"], g["source"], g["downloads"], g["liked"], g["about"]) for g in got],
                             [("Paper.Moons.2011.BluRay", "Subtitle Cat", 12, True, []),
                              ("Paper.Moons.2011.WEB", "Subtitle Cat", 1884, False, ["Machine translated from Japanese"])])
            self.assertEqual(got[0]["id"], "https://www.subtitlecat.com/subs/92/Paper.Moons.2011.BluRay-en.srt")
            self.assertEqual(subtitles.find_for("", db.get_media(u), str(p), "fr"), [])          # nothing made on their server for us
        self.assertIn("search=Paper+Moons+2011", self.asked[0])

    def test_downloads_only_subtitles_and_only_from_there(self):
        _, p = self.film()
        with self.assertRaises(subtitles.SubtitleError):
            subtitles.download_for("", "https://evil.example/x.srt", str(p), "en")
        with mock.patch.object(subtitles, "_cat_page", return_value=b"<html>busy</html>"), self.assertRaises(subtitles.SubtitleError):
            subtitles.download_for("", subtitles.CAT + "subs/1/x-en.srt", str(p), "en")
        with mock.patch.object(subtitles, "_cat_page", return_value=b"1\n00:00:01,000 --> 00:00:02,000\nHi\n"):
            dest = subtitles.download_for("", subtitles.CAT + "subs/1/x-en.srt", str(p), "en")
        self.assertEqual((dest.name, [f["path"] for f in subtitles.files_for(str(p))]), ("Heat.en.srt", [str(dest)]))

    def test_the_popular_ones_are_looked_at_first(self):
        rows = "".join(f'<tr><td><a href="subs/{i}/Heat.r{i}.html">Heat</a></td><td>{n:,} downloads</td></tr>' for i, n in enumerate((3, 1, 2, 5, 4, 6, 12345)))
        asked = []

        def page(url, limit=0, step=None):
            asked.append(url)
            return rows.encode() if "index.php" in url else b""
        with mock.patch.object(subtitles, "_cat_page", page):
            subtitles.cat_search(["Heat"], lambda r: True, "en", limit=2)
        self.assertEqual(sorted(re.findall(r"r(\d)", " ".join(asked[1:]))), ["5", "6"])

    def test_progress(self):
        class Reply(io.BytesIO):
            headers = {"Content-Length": "40000"}
        steps = []
        self.assertEqual(len(subtitles._read(Reply(b"x" * 40000), 1 << 20, steps.append)), 40000)
        self.assertEqual((steps[-1], steps == sorted(steps), len(steps)), (1.0, True, 3))
        Reply.headers = {}
        steps.clear()
        subtitles._read(Reply(b"x" * 10), 1 << 20, steps.append)
        self.assertEqual(steps, [-1.0])                                                 # no size given
        self.assertEqual(len(subtitles._read(Reply(b"x" * 999), 100)), 101)            # never more than asked for

    def test_subtitle_nexus(self):
        u, p = self.film()
        p.write_bytes(bytes(range(256)) * 1024)                                         # big enough to have a fingerprint
        asked = []

        def nexus(path, key):
            asked.append((path, key))
            return {"subtitle_ids": ["aa-11"]} if "search" in path else {"download_link": "https://files.example/x.srt"}
        db.set_setting("subtitlenexus_key", "secret")
        self.addCleanup(db.set_setting, "subtitlenexus_key", "")
        reply = type("Reply", (io.BytesIO,), {"headers": {}})
        with mock.patch.object(subtitles, "_nexus", nexus), mock.patch.object(subtitles, "cat_search", return_value=[]):
            got = subtitles.find_for("", db.get_media(u), str(p), "en")
            self.assertEqual([(g["id"], g["source"], g["about"]) for g in got], [("nexus:aa-11", "Subtitle Nexus", ["AI generated"])])
            self.assertNotIn("Heat", asked[0][0])                                       # the fingerprint, never the name
            with mock.patch("urllib.request.urlopen", return_value=reply(b"1\n00:00:01,000 --> 00:00:02,000\nHi\n")):
                self.assertEqual(subtitles.download_for("", got[0]["id"], str(p), "en").name, "Heat.en.srt")
        self.assertFalse([a for a in asked if "purchase" in a[0] or "subtitle-request" in a[0]])      # nothing that costs tokens
        self.assertIn("subtitlenexus_key", db.SECRET_SETTINGS)
        problems = []
        with mock.patch.object(subtitles, "_nexus", side_effect=subtitles.SubtitleError("rejected")), \
                mock.patch.object(subtitles, "cat_search", return_value=[]):
            self.assertEqual(subtitles.find_for("", db.get_media(u), str(p), "en", problems), [])
        self.assertEqual(problems, ["rejected"])

    def test_one_source_down_is_not_the_end(self):
        u, p = self.film()
        hit = [{"file_id": 7, "release": "Heat", "downloads": 1200, "rating": 8.5, "votes": 12, "about": []}]
        down = mock.Mock(side_effect=subtitles.SubtitleError("down"))
        with mock.patch.object(subtitles, "search", return_value=hit), mock.patch.object(subtitles, "cat_search", down):
            got = subtitles.find_for("k", db.get_media(u), str(p), "en")
        self.assertEqual([(g["id"], g["source"], g["downloads"], g["rating"], g["votes"]) for g in got], [("7", "OpenSubtitles", 1200, 8.5, 12)])
        with mock.patch.object(subtitles, "cat_search", down), self.assertRaises(subtitles.SubtitleError):
            subtitles.find_for("", db.get_media(u), str(p), "en")


class DropTests(Library):
    setUp = ViewMoreTests.setUp

    def drop(self, urls=(), page="", text="", pixels=None):
        self.d.dropped_image = pixels
        with mock.patch.object(self.d, "_add_gallery_files") as files, mock.patch.object(self.d, "importGalleryImages") as links:
            self.d.dropGalleryImages("k", list(urls), page, text)
        return (files.call_args[0][1] if files.called else None), [c[0][1] for c in links.call_args_list]

    def test_the_picture_itself_whatever_the_browser_sends(self):
        page = '<a href="https://x.example/p"><img alt="a" src="https://cdn.example/i?a=1&amp;b=2"></a>'
        self.assertEqual(self.drop(["https://x.example/p"], page), (["https://cdn.example/i?a=1&b=2"], []))
        self.assertEqual(self.drop(["https://x.example/a.jpg"]), (None, ["https://x.example/a.jpg"]))
        self.assertEqual(self.drop(text="https://x.example/a.jpg"), (None, ["https://x.example/a.jpg"]))
        self.assertEqual(self.drop(pixels="PIXELS"), (["PIXELS"], []))
        self.assertIsNone(self.d.dropped_image)                                        # not kept for the next drop
        self.assertEqual(self.drop(["file:///no/such.png"]), (None, []))

    def test_pictures_are_read(self):
        from PySide6.QtGui import QImage
        im = QImage(30, 20, QImage.Format.Format_RGB32)
        im.fill(0x336699)
        self.assertEqual(self.d._picture(im).size, (30, 20))
        dot = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
        self.assertEqual(self.d._picture(dot).size, (1, 1))


class ScreengrabZoomTests(unittest.TestCase):
    def test_a_short_rest_and_clicks_go_through(self):
        qml = (ROOT / "ui/ScreengrabView.qml").read_text(encoding="utf-8")
        self.assertIn("Timer { interval: 500; running: cell.resting; onTriggered: zoom.show(cell, tile) }", qml)
        zoom = qml[qml.index("id: zoom\n"):qml.index("RowLayout {", qml.index("id: zoom\n"))]
        for catcher in ("MouseArea", "TapHandler", "HoverHandler"):
            self.assertNotIn(catcher, zoom)


class WindowShapeTests(unittest.TestCase):
    def test_every_edge_keeps_the_shape(self):
        from player.player_engine import locked_rect
        for ratio in (16 / 9, 2.39, 4 / 3, 9 / 16):
            for edge in range(1, 9):
                l, t, r, b = locked_rect(edge, (100, 100, 1000, 700), (16, 39), ratio, (480, 270), 1000)
                self.assertAlmostEqual((r - l - 16) / (b - t - 39), ratio, delta=0.01)
                self.assertEqual(r if edge in (1, 4, 7) else l, 1000 if edge in (1, 4, 7) else 100)      # the other side stays put
                self.assertEqual(b if edge in (3, 4, 5) else t, 700 if edge in (3, 4, 5) else 100)
        l, t, r, b = locked_rect(8, (0, 0, 50, 50), (0, 0), 16 / 9, (480, 270), 1000)
        self.assertEqual((r, b), (480, 270))                                            # no smaller than the controls need
        self.assertLessEqual(locked_rect(2, (0, 0, 5000, 700), (0, 0), 9 / 16, (360, 270), 1000)[3], 1000)

    def test_full_screen_never_becomes_the_size_to_go_back_to(self):
        """Windows reports the bigger window while showFullScreen is still running."""
        from PySide6.QtCore import QRect
        from PySide6.QtWidgets import QApplication
        from player.player_engine import BlackWindow, PlayerEngine
        app = QApplication.instance() or QApplication([])
        e = PlayerEngine(lambda p: None, None)
        class Window(BlackWindow):
            def showFullScreen(self):
                super().showFullScreen()
                self.setGeometry(self.screen().geometry())
                e._sync_geometry()
        e.win = Window()
        self.addCleanup(e.win.destroy)
        e.win.on_geometry = e._sync_geometry
        e.win.setGeometry(60, 70, 500, 300)
        e.win.show()
        for _ in range(3):
            e.toggleFullscreen()
            self.assertEqual(e.win.geometry(), e.win.screen().geometry())
            e.toggleFullscreen()
            app.processEvents()
            self.assertEqual(e.win.geometry(), QRect(60, 70, 500, 300))
        e.player_geo = QRect(e.win.screen().geometry())                                 # saved by 2.0.1
        self.assertNotEqual(e._window_geometry(e.win.screen()), e.win.screen().geometry())


if __name__ == "__main__":
    unittest.main()
