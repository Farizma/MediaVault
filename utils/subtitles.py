"""A video's subtitles: what it has (tracks inside the file, files beside it, files downloaded into its hidden
.vault-assets folder), adding your own, naming their language, and taking them away.

Find subtitles online (View More > Subtitles, and the player's Audio & Subtitles panel): Subtitle Cat's pages (no key;
many of its files are machine translations, and say so), Subtitle Nexus (your key; made for the exact file) and OpenSubtitles' REST API, with your own free API key (Settings > Privacy & Services > Integrations). One request to search, one to get the download link.
The file is saved in the hidden .vault-assets folder next to the video, never over anything of yours."""
import html
import json
import os
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import version

API = "https://api.opensubtitles.com/api/v1"
MAX_SUB = 5 * 1024 * 1024
CAT = "https://www.subtitlecat.com/"
NEXUS = "https://api.subtitlenexus.com/v1/"
NEXUS_MODEL = "lulu-2605"             # what Subtitle Nexus' own add-ons ask for


EXTS = (".srt", ".ass", ".ssa", ".vtt", ".sub")        # .sub: with its .idx beside it when it is a picture subtitle
MAX_FILE = 64 * 1024 * 1024
LANGUAGES = {"en": "English", "es": "Spanish", "fr": "French", "de": "German", "it": "Italian", "pt": "Portuguese",
             "ja": "Japanese", "ko": "Korean", "zh": "Chinese", "ru": "Russian", "ar": "Arabic", "hi": "Hindi",
             "nl": "Dutch", "sv": "Swedish", "no": "Norwegian", "da": "Danish", "fi": "Finnish", "pl": "Polish",
             "cs": "Czech", "hu": "Hungarian", "ro": "Romanian", "el": "Greek", "tr": "Turkish", "he": "Hebrew",
             "th": "Thai", "vi": "Vietnamese", "id": "Indonesian", "uk": "Ukrainian", "bg": "Bulgarian", "hr": "Croatian"}
_ISO3 = {"eng": "en", "spa": "es", "fre": "fr", "fra": "fr", "ger": "de", "deu": "de", "ita": "it", "por": "pt", "jpn": "ja",
         "kor": "ko", "chi": "zh", "zho": "zh", "rus": "ru", "ara": "ar", "hin": "hi", "dut": "nl", "nld": "nl", "swe": "sv",
         "nor": "no", "nob": "no", "nb": "no", "dan": "da", "fin": "fi", "pol": "pl", "cze": "cs", "ces": "cs", "hun": "hu",
         "rum": "ro", "ron": "ro", "gre": "el", "ell": "el", "tur": "tr", "heb": "he", "tha": "th", "vie": "vi", "ind": "id",
         "ukr": "uk", "bul": "bg", "hrv": "hr"}
_NAMES = {v.casefold(): k for k, v in LANGUAGES.items()}


class SubtitleError(Exception):
    pass


def language(code: str) -> str:
    """"eng", "en-US", "English" -> "en"; "" when it is no language known here."""
    c = (code or "").strip().casefold()
    c = _NAMES.get(c) or _ISO3.get(c) or c
    base = re.split(r"[-_]", c)[0]
    base = _ISO3.get(base, base)
    return base if base in LANGUAGES else ""


def _listing(folder: Path) -> list[str]:
    try:
        return sorted(os.listdir(folder))
    except OSError:
        return []


def _belongs(name: str, stem: str) -> bool:
    """"Heat.srt", "Heat.en.srt" and "Heat.en.2.srt" are Heat's; "Heat 2.srt" is not."""
    return os.path.splitext(name)[1].lower() in EXTS and name[:len(stem)].casefold() == stem.casefold() and name[len(stem):len(stem) + 1] == "."


SUB_FOLDERS = ("subs", "subtitles", "sub")


@lru_cache(4096)
def _title_key(name: str) -> tuple:
    """What a file name says it is of: (title, year, season, episode)."""
    from utils import scraper
    p = scraper.clean_name(name)
    return re.sub(r"[\W_]+", "", p.title.casefold()), p.year, p.season, p.episode


def _same_title(name: str, video: str) -> bool:
    """Another release's name for the same thing: "Paper.Moons.2011.WEB.en.srt" for "Paper Moons (2011).mkv"."""
    (t, y, s, e), (vt, vy, vs, ve) = _title_key(name), _title_key(video)
    if (e is None) != (ve is None) or (t and t != vt) or (y and vy and y != vy):
        return False
    return (s or 1, e) == (vs or 1, ve) if e is not None else bool(t)


def _name_language(stem: str) -> str:
    """The language a file's own name ends with: "Movie.2019.en.forced", "2_English". "Dr.No" is not Norwegian: a code is
    written en or EN."""
    words = re.split(r"[ ._()\[\]-]+", stem.strip(" )]"))[-2:]
    return next((x for w in reversed(words) if (w.casefold() in _NAMES or w.islower() or w.isupper()) and (x := language(w))), "")


def files_for(video: str, listing=_listing) -> list[dict]:
    """The subtitle files of a video: [{path, name, lang, forced, where, named}]. Beside it or in a Subs folder there: named
    after it (named), of the same title or episode, or any at all when it is the folder's only video."""
    from utils import scraper
    from watcher import VIDEO_EXTS
    v, out = Path(video), []
    beside = listing(v.parent)
    videos = [n for n in beside if os.path.splitext(n)[1].lower() in VIDEO_EXTS]
    others = [os.path.splitext(n)[0] for n in videos if n.casefold() != v.name.casefold()]
    places = [(v.parent, "", beside)]
    for name in beside:
        if name.casefold() in SUB_FOLDERS:
            inside = listing(v.parent / name)
            places.append((v.parent / name, name, inside))
            places += [(v.parent / name / n, name, None) for n in inside if n.casefold() == v.stem.casefold()]    # Subs/<video>/2_English.srt
    places.append((v.parent / scraper.ASSET_DIR, scraper.ASSET_DIR, None))
    for folder, where, names in places:
        own = names is None and where != scraper.ASSET_DIR                    # a folder of this video's alone
        for name in listing(folder) if names is None else names:
            stem, ext = os.path.splitext(name)
            if ext.lower() not in EXTS:
                continue
            named = _belongs(name, v.stem)
            if not named and (where == scraper.ASSET_DIR or any(_belongs(name, o) for o in others)
                              or not (own or not others or _same_title(name, v.name))):
                continue
            words = name[len(v.stem):].lower().strip(".").split(".")[:-1] if named else []
            lang = next((x for w in words if (x := language(w))), "") if named else _name_language(stem)
            out.append({"path": str(folder / name), "name": name, "lang": lang, "forced": "forced" in re.split(r"[\W_]+", stem.lower()),
                        "where": where, "named": named})
    return out


def tracks_in(item: dict) -> list[dict] | None:
    """The subtitle tracks inside the file: [{lang, title, forced}]. None: the file was not read yet."""
    try:
        tracks = json.loads(item.get("file_tags") or "{}")["subs"]
        return [{**t, "lang": language(t.get("lang") or "")} for t in tracks or []]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def has_any(item: dict, listing=_listing) -> bool | None:
    """None: no files, and what is inside the video is not known yet."""
    if files_for(item["file_path"], listing):
        return True
    tracks = tracks_in(item)
    return None if tracks is None else bool(tracks)


def _free(folder: Path, stem: str, lang: str, ext: str) -> Path:
    base, n = f"{stem}.{lang}" if lang else stem, 1
    while (dest := folder / (f"{base}.{n}{ext}" if n > 1 else f"{base}{ext}")).exists():
        n += 1
    return dest


def add(video: str, source: str) -> Path:
    """A copy of your subtitle file beside the video, named so every player finds it; the language comes from the
    file's name ("... .en.srt", "English.srt"). Nothing is replaced."""
    src, v = Path(source), Path(video)
    if src.suffix.lower() not in EXTS:
        raise SubtitleError(f"{src.name} is not a subtitle file MediaVault can use")
    if src.stat().st_size > MAX_FILE:
        raise SubtitleError(f"{src.name} is far too large for a subtitle file")
    if any(os.path.normcase(f["path"]) == os.path.normcase(str(src)) for f in files_for(video)):
        raise SubtitleError(f"{src.name} is already this video's")
    lang = _name_language(src.stem)
    kind = ".".join(filter(None, (lang, "forced" if "forced" in src.stem.lower().split(".") else "")))
    dest = _free(v.parent, v.stem, kind, src.suffix.lower())
    shutil.copyfile(src, dest)
    idx = src.with_suffix(".idx")
    if src.suffix.lower() == ".sub" and idx.is_file():
        shutil.copyfile(idx, dest.with_suffix(".idx"))
    return dest


def _mine(video: str, path: str) -> Path:
    """Only a file files_for lists may be renamed or removed."""
    if not any(f["path"] == path for f in files_for(video)):
        raise SubtitleError("That subtitle file is not there any more")
    return Path(path)


def set_language(video: str, path: str, lang: str) -> Path:
    src = _mine(video, path)
    if language(lang) != lang:
        raise SubtitleError("That language is not known here")
    now = next(f for f in files_for(video) if f["path"] == path)
    if now["lang"] == lang:
        return src
    dest = _free(src.parent, Path(video).stem, lang + (".forced" if now["forced"] else ""), src.suffix)
    os.rename(src, dest)
    if src.with_suffix(".idx").is_file() and src.suffix.lower() == ".sub":
        os.rename(src.with_suffix(".idx"), dest.with_suffix(".idx"))
    return dest


def remove(video: str, path: str) -> None:
    """To the Recycle Bin."""
    from utils import cleanup
    src = _mine(video, path)
    idx = src.with_suffix(".idx")
    cleanup.recycle([src] + ([idx] if src.suffix.lower() == ".sub" and idx.is_file() else []))
    if src.exists():
        raise SubtitleError(f"Windows did not let go of {src.name}")


def _call(path: str, key: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(f"{API}/{path}", data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Api-Key": key, "User-Agent": f"MediaVault v{version.VERSION}",
                                          "Accept": "application/json", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read(2 << 20))
    except urllib.error.HTTPError as e:
        why = {401: "OpenSubtitles rejected the API key", 403: "OpenSubtitles rejected the API key",
               406: "OpenSubtitles' download limit for today is used up", 429: "OpenSubtitles is busy: try again in a moment"}
        raise SubtitleError(why.get(e.code, f"OpenSubtitles answered {e.code}")) from None
    except Exception as e:
        raise SubtitleError(f"OpenSubtitles could not be reached ({type(e).__name__})") from None


def _read(r, limit: int, step=None) -> bytes:
    """A download in pieces, at most limit + 1 bytes. step(done): 0 to 1, or -1 when the server gives no size."""
    total, parts, done = int(r.headers.get("Content-Length") or 0), [], 0
    while done <= limit and (piece := r.read(min(1 << 14, limit + 1 - done))):
        parts.append(piece)
        done += len(piece)
        if step:
            step(min(1.0, done / total) if total else -1.0)
    return b"".join(parts)


def _cat_page(url: str, limit: int = 2 << 20, step=None) -> bytes:
    """One page or file of subtitlecat.com, and of nowhere else."""
    url = urllib.parse.quote(url, safe=":/?&=%+")
    if not url.startswith(CAT):
        raise SubtitleError("That is not a Subtitle Cat address")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": f"MediaVault v{version.VERSION}"}), timeout=15) as r:
            if not r.geturl().startswith(CAT):
                raise SubtitleError("Subtitle Cat sent the request somewhere else")
            data = _read(r, limit, step)
    except urllib.error.HTTPError as e:
        raise SubtitleError(f"Subtitle Cat answered {e.code}") from None
    except OSError as e:
        raise SubtitleError(f"Subtitle Cat could not be reached ({type(e).__name__})") from None
    if len(data) > limit:
        raise SubtitleError("Subtitle Cat sent far more than a subtitle file")
    return data


_CAT_ROW = re.compile(r'<a href="/?(subs/\d+/[^"<>]+\.html)">([^<]+)</a>\s*(?:\(translated from ([^<)]+)\))?')
_CAT_COUNT = re.compile(r"<td>\s*([\d,]+) downloads")
_CAT_FILE = re.compile(r'<a id="download_([\w-]+)"[^>]*? href="/?(subs/\d+/[^"<>]+\.srt)"')


def cat_search(names: list[str], fits, lang: str, limit: int = 6) -> list[dict]:
    """Subtitle Cat's files in one language: [found (see find_for)]. names: what to search for, tried in order until one
    finds something; fits(release): whether a result is this title."""
    want = language(lang) or lang
    rows = []
    for name in names:
        page = _cat_page(CAT + "index.php?" + urllib.parse.urlencode({"search": name})).decode("utf-8", "replace")
        rows = []
        for tr in page.split("<tr")[1:]:
            if (m := _CAT_ROW.search(tr)) and fits(release := html.unescape(m[2]).strip()):
                n = _CAT_COUNT.search(tr)
                rows.append((m[1], release, html.unescape(m[3] or ""), int(n[1].replace(",", "")) if n else 0, "fa-thumbs-up" in tr))
        rows.sort(key=lambda r: -r[3])                      # the site's own order can put the popular ones far down
        if rows:
            break

    def one(row):
        link, release, source, downloads, liked = row
        try:
            files = dict(_CAT_FILE.findall(_cat_page(CAT + html.unescape(link)).decode("utf-8", "replace")))
        except SubtitleError:
            return None
        code = next((c for c in files if c.lower() == lang), None) or next((c for c in files if language(c) == want), None)
        original = language(source) == want
        return code and {"id": CAT + html.unescape(files[code]), "release": release, "original": original, "source": "Subtitle Cat",
                         "downloads": downloads, "rating": 0.0, "votes": 0, "liked": liked,
                         "about": [] if original or not source else [f"Machine translated from {source}"]}
    with ThreadPoolExecutor(3) as pool:                    # a result says which languages it has on its own page
        found = [r for r in pool.map(one, rows[:limit]) if r]
    return sorted(found, key=lambda r: not r["original"])


def _nexus(path: str, key: str):
    """Subtitle Nexus' API, the way its own add-ons use it (github.com/subtitlenexus). Only what is free is asked for:
    MediaVault never buys a subtitle or has one made."""
    req = urllib.request.Request(NEXUS + path, headers={"X-API-Key": key, "Accept": "application/json", "User-Agent": f"MediaVault v{version.VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read(2 << 20) or b"null")
    except urllib.error.HTTPError as e:
        why = {401: "Subtitle Nexus rejected the API key", 403: "Subtitle Nexus rejected the API key",
               402: "Subtitle Nexus' free downloads for today are used up", 429: "Subtitle Nexus is busy: try again in a moment"}
        raise SubtitleError(why.get(e.code, f"Subtitle Nexus answered {e.code}")) from None
    except (OSError, ValueError) as e:
        raise SubtitleError(f"Subtitle Nexus could not be reached ({type(e).__name__})") from None


def nexus_search(key: str, video: str, lang: str) -> list[dict]:
    """Subtitles already made for this very file, found by its fingerprint (its name is not sent)."""
    from utils import tpdb
    mark = tpdb.oshash(video)
    if not mark:                    # a file too small, or on a drive that is not there
        return []
    q = {"file_hash": mark, "version": NEXUS_MODEL, "language": lang, "scope": "all"}
    ids = (_nexus("subtitle/search/?" + urllib.parse.urlencode(q), key) or {}).get("subtitle_ids") or []
    return [{"id": f"nexus:{i}", "release": "Made for this exact file" + (f" ({n})" if len(ids) > 1 else ""), "source": "Subtitle Nexus",
             "downloads": -1, "rating": 0.0, "votes": 0, "liked": False, "about": ["AI generated"]} for n, i in enumerate(ids[:6], 1)]


def nexus_download(key: str, ident: str, dest: Path, step=None) -> Path:
    link = (_nexus("subtitle/download/?" + urllib.parse.urlencode({"subtitle_id": ident, "expiration_s": 600}), key) or {}).get("download_link") or ""
    return _save(link, "Subtitle Nexus", dest, step)


def search(key: str, title: str, language: str = "en", tmdb_id=None, season=None, episode=None, show: bool = False) -> list[dict]:
    """Best first: [{file_id, release, downloads, rating (of 10), votes, about}]. By TMDB id when the title is matched, else by name."""
    q = {"languages": language, "order_by": "download_count", "order_direction": "desc"}
    if tmdb_id:
        q["parent_tmdb_id" if show else "tmdb_id"] = int(tmdb_id)
    else:
        q["query"] = title
    if season is not None and episode is not None:
        q["season_number"], q["episode_number"] = int(season), int(episode)
    data = _call("subtitles?" + urllib.parse.urlencode(sorted(q.items())), key).get("data") or []
    out = []
    for d in data:
        at = d.get("attributes") or {}
        files = at.get("files") or []
        if files and files[0].get("file_id"):
            out.append({"file_id": files[0]["file_id"], "release": at.get("release") or files[0].get("file_name") or "",
                        "downloads": at.get("download_count") or 0, "rating": float(at.get("ratings") or 0), "votes": int(at.get("votes") or 0),
                        "about": [text for name, text in (("from_trusted", "Trusted uploader"), ("ai_translated", "AI translated"),
                                                          ("machine_translated", "Machine translated"),
                                                          ("hearing_impaired", "For the hard of hearing")) if at.get(name)]})
    return out


def find_for(key: str, item: dict | None, path: str, lang: str, problems: list | None = None) -> list[dict]:
    """Best first, for a title in the library (or just a file): [{id, release, source, downloads, rating (of 10),
    votes, liked, about: [notes]}]. OpenSubtitles (with a key) by the
    title's id, then its name; Subtitle Nexus (with a key) by the file; then Subtitle Cat. Raises only when no source
    could be asked; problems: what went wrong with the others is added to it."""
    import database as db
    from utils import r18, scraper
    show = bool(item) and item["media_type"] == "show"
    title = (db.series_title(item["title"]) if show else item["title"]) if item else scraper.clean_name(path).title
    season, episode = (scraper.season_episode(item["title"]) if show else None) or (None, None)
    tmdb = item.get("tmdb_id") if item else None
    out, failed, asked = [], [], 0
    try:
        found = key and (search(key, title, lang, tmdb, season, episode, show)
                         or (search(key, title, lang, None, season, episode, show) if tmdb else []))
        asked += bool(key)
        out += [{"liked": False, **f, "id": str(f["file_id"]), "source": "OpenSubtitles"} for f in found or []][:8]
    except SubtitleError as e:
        failed.append(e)
    nexus = db.get_setting("subtitlenexus_key", "") or ""
    try:
        out += nexus_search(nexus, path, language(lang) or lang) if nexus else []
        asked += bool(nexus)
    except SubtitleError as e:
        failed.append(e)
    code = r18.code_of(path) if not show else ""
    year = ((item or {}).get("release_date") or scraper.clean_name(path).year or "")[:4]
    if code:
        names, fits = [code], lambda r: re.sub(r"\W", "", code).casefold() in re.sub(r"[\W_]", "", r).casefold()
    elif episode is not None:
        names, of = [f"{title} S{season:02d}E{episode:02d}"], f"{title} S{season:02d}E{episode:02d}.mkv"
        fits = lambda r: _same_title(r + ".srt", of)                                    # noqa: E731
    else:
        names, of = ([f"{title} {year}"] if year else []) + [title], f"{title} ({year}).mkv" if year else f"{title}.mkv"
        fits = lambda r: _same_title(r + ".srt", of)                                    # noqa: E731
    try:
        out += cat_search(names, fits, lang)
        asked += 1
    except SubtitleError as e:
        failed.append(e)
    if not asked:
        raise failed[-1]
    if problems is not None:
        problems += [str(e) for e in failed]
    return out


def download_for(key: str, file_id: str, video: str, lang: str, step=None) -> Path:
    """Into the hidden folder beside the video, never over another one."""
    from utils import scraper
    folder = Path(video).parent / scraper.ASSET_DIR
    dest = _free(folder, Path(video).stem, lang, ".srt")
    if str(file_id).startswith("nexus:"):
        import database as db
        return nexus_download(db.get_setting("subtitlenexus_key", "") or "", file_id[6:], dest, step)
    if not str(file_id).startswith("http"):
        return download(key, int(file_id), dest, step)
    data = _cat_page(file_id, MAX_SUB, step)
    if b"-->" not in data:
        raise SubtitleError("Subtitle Cat sent something that is not a subtitle file")
    folder.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return dest


def download(key: str, file_id: int, dest: Path, step=None) -> Path:
    return _save(_call("download", key, {"file_id": int(file_id)}).get("link") or "", "OpenSubtitles", dest, step)


def _save(link: str, source: str, dest: Path, step=None) -> Path:
    if not link.startswith("https://"):
        raise SubtitleError(f"{source} gave no download link")
    req = urllib.request.Request(link, headers={"User-Agent": f"MediaVault v{version.VERSION}"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = _read(r, MAX_SUB, step)
    if len(data) > MAX_SUB:
        raise SubtitleError("that subtitle file is far too large")
    if b"-->" not in data:
        raise SubtitleError(f"{source} sent something that is not a subtitle file")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return dest
