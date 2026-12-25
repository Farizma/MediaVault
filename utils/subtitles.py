"""A video's subtitles: what it has (tracks inside the file, files beside it, files downloaded into its hidden
.vault-assets folder), adding your own, naming their language, and taking them away.

Find subtitles online (View More > Subtitles, and the player's Audio & Subtitles panel): OpenSubtitles' REST API, with your own free API key (Settings > Privacy & Services > Integrations). One request to search, one to get the download link.
The file is saved in the hidden .vault-assets folder next to the video, never over anything of yours."""
import json
import os
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import version

API = "https://api.opensubtitles.com/api/v1"
MAX_SUB = 5 * 1024 * 1024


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


def files_for(video: str, listing=_listing) -> list[dict]:
    """The subtitle files of a video: [{path, name, lang, forced, downloaded}]."""
    from utils import scraper
    v, out = Path(video), []
    for folder in (v.parent, v.parent / scraper.ASSET_DIR):
        for name in listing(folder):
            if _belongs(name, v.stem):
                words = name[len(v.stem):].lower().strip(".").split(".")[:-1]
                out.append({"path": str(folder / name), "name": name, "lang": next((x for w in words if (x := language(w))), ""),
                            "forced": "forced" in words, "downloaded": folder != v.parent})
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
    # the last words of the name: "Movie.2019.en.forced.srt", "Movie (English).srt". "Dr.No.srt" is not Norwegian: a
    # code is written en or EN
    words = re.split(r"[ ._()\[\]]+", src.stem.strip(" )]"))[-2:]
    lang = next((x for w in reversed(words) if (w.casefold() in _NAMES or w.islower() or w.isupper()) and (x := language(w))), "")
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


def search(key: str, title: str, language: str = "en", tmdb_id=None, season=None, episode=None, show: bool = False) -> list[dict]:
    """Best first: [{file_id, release, downloads}]. By TMDB id when the title is matched, else by name."""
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
                        "downloads": at.get("download_count") or 0})
    return out


def find_for(key: str, item: dict | None, path: str, lang: str) -> list[dict]:
    """search() for a title in the library (or just a file): by its id, then by its name."""
    import database as db
    from utils import scraper
    show = bool(item) and item["media_type"] == "show"
    title = (db.series_title(item["title"]) if show else item["title"]) if item else scraper.clean_name(path).title
    season, episode = (scraper.season_episode(item["title"]) if show else None) or (None, None)
    tmdb = item.get("tmdb_id") if item else None
    return search(key, title, lang, tmdb, season, episode, show) \
        or (search(key, title, lang, None, season, episode, show) if tmdb else [])


def download_for(key: str, file_id: int, video: str, lang: str) -> Path:
    """Into the hidden folder beside the video, never over another one."""
    from utils import scraper
    folder = Path(video).parent / scraper.ASSET_DIR
    return download(key, file_id, _free(folder, Path(video).stem, lang, ".srt"))


def download(key: str, file_id: int, dest: Path) -> Path:
    link = _call("download", key, {"file_id": int(file_id)}).get("link") or ""
    if not link.startswith("https://"):
        raise SubtitleError("OpenSubtitles gave no download link")
    req = urllib.request.Request(link, headers={"User-Agent": f"MediaVault v{version.VERSION}"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read(MAX_SUB + 1)
    if len(data) > MAX_SUB:
        raise SubtitleError("that subtitle file is far too large")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return dest
