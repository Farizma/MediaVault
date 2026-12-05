"""JAV details from r18.dev (https://r18.dev): free, no key. Looked up by the code in the file name ("SONE-763.mp4").

r18.dev serves DMM / FANZA's catalogue as JSON:
  /videos/vod/movies/detail/-/dvd_id=<code>/json     code -> content id (404: not in the catalogue)
  /videos/vod/movies/detail/-/combined=<id>/json      the full entry: titles, actresses, studio, genres, pictures
The cover is the whole sleeve (back, spine, front); the poster is its front half (scraper.fetch_image "#front").
Answers come back in the same shape as a TMDB hit (scraper._lookup), with the id kept in the tpdb_id column as
"r18:<content id>" (that column holds the id in the folder's adult database).
"""
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from utils import scraper

API = "https://r18.dev/videos/vod/movies/detail/-"
PREFIX = "r18:"
PERSON_OFFSET = 4_000_000_000      # actress ids, apart from TMDB, AniList and ThePornDB people in the shared photo cache
SET_OFFSET = 4_000_000_000         # series, apart from TMDB collections, AniList OVA sets and ThePornDB sites
SKIP_GENRES = {"Hi-Def", "4K", "Sample Video", "Exclusive Distribution", "Featured Actress", "VR Exclusive",
               "Digital Mosaic", "Subtitles", "Delivery-Only", "AV OPEN 2014 Heavy Weight"}

# "SONE-763", "sone763", "300MIUM-1012", "[S1] SONE-763-C 4K" -> ("SONE", "763"); not "x264", "1080p", "H265"
_CODE = re.compile(r"(?<![A-Za-z0-9])(\d{0,4}[A-Za-z]{2,8})[-_]?(\d{2,6})(?![0-9])")
_NOT_CODES = {"x", "h", "hevc", "fhd", "uhd", "hd", "dts", "aac", "ac", "mp", "ddp", "dd", "av", "vp", "ep", "part", "cd", "s", "e"}


# DMM content ids, as Javinizer and similar tools name files: "sone00763", "bigc00005", "h_1292coa00001", "1sdde00672"
_CID = re.compile(r"(?:[a-z0-9]{1,6}_)?(\d{0,4})([a-z]{2,10})(\d{2,6})([a-z]?)")


PACE = 1.0                         # seconds between r18.dev requests: a burst (Fetch missing on 50 titles) gets HTTP 429
RETRIES = 4                        # a 429 is waited out (Retry-After, else 5, 10, 20 s) this many times
_lock = threading.Lock()
_next = 0.0


class R18Error(scraper.ScrapeError):
    pass


def _wait_turn() -> None:
    """One r18.dev request at a time, PACE apart, whichever thread asks."""
    global _next
    with _lock:
        now = time.monotonic()
        at = max(now, _next)
        _next = at + PACE
    if at > now:
        time.sleep(at - now)


def code_of(text: str) -> str | None:
    """The JAV code in a file name or a query, as "SONE-763"; None when there is none."""
    stem = os.path.splitext(os.path.basename(text or ""))[0]
    hyphen = [m for m in _CODE.finditer(stem) if stem[m.end(1):m.start(2)] in ("-", "_")]
    # without a hyphen ("sone763") the number must end the word: "fcz0202d" is not FCZ-202
    loose = [m for m in _CODE.finditer(stem) if not stem[m.end():m.end() + 1].isalpha()]
    for m in hyphen or loose:
        prefix = m.group(1)
        if prefix.lower().lstrip("0123456789") in _NOT_CODES or prefix.isdigit():
            continue
        return f"{prefix.upper()}-{int(m.group(2)):03d}"
    return None


def cid_code(cid: str) -> str | None:
    """The code of a content id: "h_1292coa00001" -> "COA-001", "sone00763" -> "SONE-763"."""
    m = _CID.fullmatch((cid or "").lower())
    if not m:
        return None
    lead = "" if "_" in cid else m.group(1)       # "h_1292": a label prefix; "300mium": part of the code
    return f"{(lead + m.group(2)).upper()}-{int(m.group(3)):03d}"


def _get(path: str) -> dict | None:
    """One r18.dev answer; None when it does not have that title."""
    import json
    req = urllib.request.Request(f"{API}/{path}/json", headers={"User-Agent": "MediaVault/1.0", "Accept": "application/json"})
    for attempt in range(RETRIES + 1):
        _wait_turn()
        try:
            with urllib.request.urlopen(req, timeout=12) as r:
                return json.loads(r.read(scraper.MAX_JSON + 1)[:scraper.MAX_JSON]) or None
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code == 429 and attempt < RETRIES:          # too many requests: wait it out, then ask again
                after = (e.headers or {}).get("Retry-After", "")
                time.sleep(min(60, int(after)) if after.isdigit() else 5 * 2 ** attempt)
                continue
            raise R18Error(f"r18.dev: HTTP {e.code}") from None
        except Exception as e:
            raise R18Error(f"r18.dev: {e}") from None
    return None


def _full_still(url: str | None) -> str | None:
    """The large sample still: DVD editions list the 120 x 90 thumbnail ("sone00689-1.jpg") as their full image;
    the large one is "sone00689jp-1.jpg"."""
    if not url:
        return url
    return re.sub(r"/(\w+?)-(\d+)\.jpg$", r"/\1jp-\2.jpg", url) if not re.search(r"jp-\d+\.jpg$", url) else url


def _hi_res(url: str | None) -> str | None:
    """DMM's large copy of a picture (a 2184 px sleeve instead of 800), when it has one."""
    if not url:
        return url
    if "://pics.dmm.co.jp/digital/" in url:          # streaming edition
        big = url.replace("://pics.dmm.co.jp/digital/", "://awsimgsrc.dmm.co.jp/pics_dig/digital/")
    elif "://pics.dmm.co.jp/mono/movie/adult/" in url:   # DVD edition
        big = url.replace("://pics.dmm.co.jp/mono/movie/adult/", "://awsimgsrc.dmm.co.jp/pics_dig/mono/movie/")
    else:
        return url
    try:
        req = urllib.request.Request(big, method="HEAD", headers={"User-Agent": "MediaVault/1.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return big if r.status == 200 and r.headers.get_content_type().startswith("image/") else url
    except Exception:
        return url


@scraper._plain
def _shape(d: dict, code: str | None = None, series: str | None = None) -> dict:
    """An r18.dev entry in the shape of a TMDB hit."""
    cid = d.get("content_id") or ""
    code = d.get("dvd_id") or code or cid_code(cid) or cid.upper()
    name = d.get("title_en") or d.get("title_ja") or ""
    sleeve = _hi_res(scraper.safe_url(d.get("jacket_full_url")))
    shots = [u for g in d.get("gallery") or [] if (u := scraper.safe_url(_full_still(g.get("image_full") or g.get("image_thumb"))))]
    studios = [n for n in (d.get("maker_name_en"), d.get("label_name_en")) if n]
    cast = [{"id": PERSON_OFFSET + int(a["id"]) if str(a.get("id", "")).isdigit() else None,
             "name": a.get("name_romaji") or a.get("name_kanji") or "", "role": "",
             "photo_url": f"https://pics.dmm.co.jp/mono/actjpgs/{a['image_url']}" if a.get("image_url") else None}
            for a in d.get("actresses") or []]
    sid = d.get("series_id")
    return {"tpdb_id": PREFIX + cid, "tmdb_id": None, "anilist_id": None, "kind": "movie",
            "title": f"{code} {name}".strip(), "release_date": d.get("release_date") or None,
            "synopsis": (d.get("comment_en") or "").strip() or None,
            "poster_url": f"{sleeve}#front" if sleeve else None, "sleeve_url": sleeve,
            # the whole sleeve first in the Gallery: "Use as box art > Whole cover" turns it into the case's three faces
            "banner_url": shots[0] if shots else sleeve, "gallery_urls": ([sleeve] if sleeve else []) + shots[:11],
            "genres": [g for c in d.get("categories") or [] if (g := c.get("name_en")) and g not in SKIP_GENRES][:15],
            "studios": list(dict.fromkeys(studios)), "cast": [c for c in cast if c["name"]][:15],
            "score": None, "certification": "18+",
            "collection_id": SET_OFFSET + int(sid) if str(sid or "").isdigit() and series else None,
            "collection_name": series if str(sid or "").isdigit() else None, "collection_poster_url": None,
            "disc_url": None, "original_title": d.get("title_ja") or None, "romaji_title": None, "alt_titles": None}


def by_code(code: str) -> dict | None:
    """The entry for a code ("SONE-763"), or None."""
    brief = _get("dvd_id=" + urllib.parse.quote(code.lower()))
    if not brief or not brief.get("content_id"):
        return None
    full = _get("combined=" + urllib.parse.quote(brief["content_id"]))
    if not full:
        return None
    return _shape(full, code, (brief.get("series") or {}).get("name"))


def lookup(path: str) -> dict | None:
    """The entry for a file; None when r18.dev has no such title. Tried in turn: the file name as a content id
    ("BIGC00005.mkv", as Javinizer names files), the code in the file name ("SONE-763.mp4"), then the code in the
    folder's name ("BIGC-005 - Riasu Mizutani - .../video.mkv")."""
    stem = os.path.splitext(os.path.basename(path))[0].lower()
    if _CID.fullmatch(stem) and (d := _get("combined=" + urllib.parse.quote(stem))):
        return _shape(d)
    tried = set()
    for code in (code_of(path), code_of(os.path.basename(os.path.dirname(path)))):
        if code and code not in tried:
            tried.add(code)
            if hit := by_code(code):
                return hit
    return None


def details(ident: str) -> dict:
    """ident: "r18:<content id>" (or a bare content id)."""
    cid = ident[len(PREFIX):] if ident.startswith(PREFIX) else ident
    d = _get("combined=" + urllib.parse.quote(cid))
    if not d:
        raise R18Error("r18.dev has no entry with that id")
    return _shape(d)


def search(query: str) -> list[dict]:
    """Fix Scraped Data candidates: r18.dev is looked up by code, so a query without one finds nothing."""
    code = code_of(query)
    hit = by_code(code) if code else None
    if not hit:
        return []
    return [{"id": hit["tpdb_id"], "source": "r18", "title": hit["title"], "year": (hit["release_date"] or "")[:4],
             "overview": ", ".join(c["name"] for c in hit["cast"][:4]) + (f" · {hit['studios'][0]}" if hit["studios"] else ""),
             "thumb": (hit["poster_url"] or "").split("#")[0]}]
