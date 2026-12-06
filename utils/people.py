"""Actor pages: who someone is, from the site their id came from (TMDB, AniList, ThePornDB or r18.dev).

Fetched once and kept in the database (person_info), with a full-size photo in the cache, so an actor page
opens at once the next time and works offline. Actors you added yourself have no site: their page shows
your photo and the titles they are in.
"""
import json
import logging
import re
import urllib.parse
from datetime import date, datetime, timezone

import database as db
from utils import anilist, r18, scraper, tpdb

log = logging.getLogger(__name__)
STALE_DAYS = 30                    # look again after this long (a new film, a changed biography)
PHOTO_BOX = (900, 1350)            # the full-size photo: at most this big on disk


def source_of(pid: int) -> str:
    """Which site a person id came from (each keeps its ids in its own range)."""
    if pid >= r18.PERSON_OFFSET:
        return "custom" if db.custom_person(pid) else "r18"
    if pid >= tpdb.PERSON_OFFSET:
        return "tpdb"
    if pid >= anilist.PERSON_OFFSET:
        return "anilist"
    return "tmdb" if pid > 0 else "custom"


def photo_path(pid: int):
    """The full-size photo from their site (a cache: a look-up may replace it)."""
    return db.data_dir() / "cache" / "people_full" / f"{int(pid)}.jpg"


def own_paths(pid: int) -> dict:
    """A photo you framed (Change photo / Crop): full = the page's photo, src = the picture you chose (to frame it
    again), crop = where the two frames were. Kept beside your faces, out of the cache."""
    base = db.data_dir() / "people"
    return {"full": base / f"{int(pid)}-full.jpg", "src": base / f"{int(pid)}-src.jpg", "crop": base / f"{int(pid)}-crop.json"}


def shown_photo(pid: int):
    """The photo an actor page shows: yours when you framed one, else their site's. None when there is neither."""
    for p in (own_paths(pid)["full"], photo_path(pid)):
        if p.exists():
            return p
    return None


def age(born: str, died: str = "") -> str:
    """'34', or '' when the birthday is not a full date."""
    try:
        b = date.fromisoformat(born[:10])
        end = date.fromisoformat(died[:10]) if died else date.today()
    except (TypeError, ValueError):
        return ""
    return str(end.year - b.year - ((end.month, end.day) < (b.month, b.day)))


def nice_date(iso: str) -> str:
    try:
        d = date.fromisoformat(iso[:10])
    except (TypeError, ValueError):
        return iso or ""
    return f"{d.day} {d.strftime('%B')} {d.year}"


def _born(born: str, died: str = "") -> list:
    """Born and Died as dates (1990-03-14): the age is worked out when the page is shown, so it never goes stale."""
    return ([["Born", born]] if born else []) + ([["Died", died]] if died else [])


# the order an actor's details are shown in; labels not here follow, in the order they came
ORDER = ("Born", "Died", "Birthplace", "Hometown", "Nationality", "Ethnicity", "Gender", "Height", "Weight",
         "Measurements", "Cup size", "Hair", "Eyes", "Blood type", "Tattoos", "Piercings", "Occupation", "Career",
         "Active since", "Japanese name", "Native name", "Reading")
ALWAYS = ("Born", "Birthplace", "Height")       # shown even when unknown, as "?"
DROPPED = {"known for", "age"}                   # not shown: a department, and an age the Born date gives
UNKNOWN = "?"


def store_date(value: str) -> str:
    """A date as Media Vault keeps it: 1990-03-14, or 1990 alone; anything else as it was written."""
    v = " ".join(str(value or "").split())
    key = _date_key(v)
    if key:
        return key
    m = re.fullmatch(r"(\d{4})(?:\s*\(age \d+\))?", v)
    return m[1] if m else v


def stored_facts(facts) -> list:
    """Details as kept: label and value tidied, dates standardised, "?" and empty values and dropped labels out."""
    out = []
    for f in facts or []:
        if len(f) != 2:
            continue
        label, value = " ".join(str(f[0]).split())[:40], " ".join(str(f[1]).split())[:300]
        if not label or not value or value == UNKNOWN or label.casefold() in DROPPED:
            continue
        if label.casefold() in ("born", "died"):
            label, value = label.capitalize(), store_date(value)
        out.append([label, value])
    return out


def shown_facts(facts) -> list:
    """Details as an actor's page shows them: in ORDER, Born with today's age (Died with the age they reached),
    Born, Birthplace and Height always there ("?" when unknown), "Known for" left out."""
    kept = stored_facts(facts)
    labels = {f[0].casefold() for f in kept}
    kept += [[a, ""] for a in ALWAYS if a.casefold() not in labels]
    born = next((store_date(v) for k, v in kept if k == "Born"), "")
    died = next((store_date(v) for k, v in kept if k == "Died"), "")
    out = []
    for label, value in kept:
        if label == "Born" and value:
            a = age(value, died)
            value = nice_date(value) + (f" (age {a})" if a and not died else "")
        elif label == "Died" and value:
            a = age(born, value)
            value = nice_date(value) + (f" (aged {a})" if a else "")
        out.append([label, value or UNKNOWN])
    rank = {k.casefold(): i for i, k in enumerate(ORDER)}
    return [f for _, f in sorted(enumerate(out), key=lambda x: (rank.get(x[1][0].casefold(), len(ORDER)), x[0]))]


def labels_for(facts) -> list:
    """Labels to suggest when adding a detail: every one Media Vault uses (its own and any on an actor's page),
    in ORDER, without those this actor already has."""
    import database as db
    seen = {k.casefold() for k in ORDER} | DROPPED
    extra = []
    for (data,) in db.conn().execute("SELECT data FROM person_info").fetchall():
        try:
            for f in (json.loads(data) or {}).get("facts") or []:
                k = " ".join(str(f[0]).split())
                if k and k.casefold() not in seen:
                    seen.add(k.casefold())
                    extra.append(k)
        except (ValueError, TypeError, IndexError):
            continue
    have = {" ".join(str(f[0]).split()).casefold() for f in facts or [] if f}
    return [k for k in list(ORDER) + sorted(extra, key=str.casefold) if k.casefold() not in have]


def _tmdb(pid: int) -> dict:
    key = scraper.api_keys().get("tmdb")
    if not key:
        return {}
    p = scraper._tmdb_json(f"person/{pid}", key, append_to_response="external_ids")
    if not p.get("id"):
        return {}
    facts = [*_born(p.get("birthday") or "", p.get("deathday") or ""),
             ["Birthplace", p.get("place_of_birth") or ""]]
    imdb = (p.get("external_ids") or {}).get("imdb_id") or p.get("imdb_id")
    links = [["TMDB", f"https://www.themoviedb.org/person/{pid}"]] + ([["IMDb", f"https://www.imdb.com/name/{imdb}/"]] if imdb else [])
    return {"bio": (p.get("biography") or "").strip(), "facts": facts, "aliases": (p.get("also_known_as") or [])[:6],
            "photo_url": f"{scraper.IMG}h632{p['profile_path']}" if p.get("profile_path") else "", "links": links}


_STAFF = """query ($id: Int) { Staff(id: $id) { name { full native alternative } image { large } description(asHtml: false)
  primaryOccupations gender age yearsActive homeTown bloodType siteUrl
  dateOfBirth { year month day } dateOfDeath { year month day } } }"""


def _fuzzy(d: dict | None) -> str:
    if not d or not d.get("year"):
        return ""
    if d.get("month") and d.get("day"):
        return f"{d['year']:04d}-{d['month']:02d}-{d['day']:02d}"
    return str(d["year"])


def _plain_md(text: str) -> str:
    """AniList writes biographies in Markdown: links become their text, bold and italic marks go."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text or "")
    text = re.sub(r"(\*\*|__|~!|!~)", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _anilist(pid: int) -> dict:
    s = (anilist._post(_STAFF, {"id": pid - anilist.PERSON_OFFSET}) or {}).get("Staff")
    if not s:
        return {}
    born, died = _fuzzy(s.get("dateOfBirth")), _fuzzy(s.get("dateOfDeath"))
    years = s.get("yearsActive") or []
    facts = [["Native name", (s.get("name") or {}).get("native") or ""], ["Occupation", ", ".join(s.get("primaryOccupations") or [])],
             *_born(born, died), ["Hometown", s.get("homeTown") or ""], ["Gender", s.get("gender") or ""],
             ["Blood type", s.get("bloodType") or ""], ["Active since", str(years[0]) if years else ""]]
    if born and len(born) == 4 and s.get("age"):
        facts.append(["Age", str(s["age"])])
    return {"bio": _plain_md(anilist._clean(s.get("description"))), "facts": facts,
            "aliases": ((s.get("name") or {}).get("alternative") or [])[:6],
            "photo_url": (s.get("image") or {}).get("large") or "", "links": [["AniList", s.get("siteUrl") or ""]]}


def _tpdb_performer(pid: int, name: str, key: str) -> dict:
    """The performer by id, else by name (an id made from a name has nothing to look up)."""
    p = (tpdb._get(f"/performers/{pid - tpdb.PERSON_OFFSET}", key) or {}).get("data") or {}
    if p.get("name"):
        return p
    found = (tpdb._get("/performers?" + urllib.parse.urlencode({"q": name}), key) or {}).get("data") or []
    return next((f for f in found if (f.get("name") or "").casefold() == name.casefold()), {})


def _tpdb(pid: int, name: str) -> dict:
    key = scraper.api_keys().get("tpdb")
    if not key:
        return {}
    p = _tpdb_performer(pid, name, key)
    if not p:
        return {}
    x = p.get("extras") or {}
    start, end = x.get("career_start_year"), x.get("career_end_year")
    facts = [*_born(x.get("birthday") or "", x.get("deathday") or ""), ["Birthplace", x.get("birthplace") or ""],
             ["Nationality", x.get("nationality") or ""], ["Ethnicity", x.get("ethnicity") or ""],
             ["Height", x.get("height") or ""], ["Weight", x.get("weight") or ""], ["Measurements", x.get("measurements") or ""],
             ["Cup size", x.get("cupsize") or ""], ["Hair", x.get("hair_colour") or ""], ["Eyes", x.get("eye_colour") or ""],
             ["Career", f"{start}–{end or 'now'}" if start else ""], ["Tattoos", x.get("tattoos") or ""],
             ["Piercings", x.get("piercings") or ""]]
    posters = [u for q in p.get("posters") or [] if (u := tpdb._url(q))]
    slug = p.get("slug") or p.get("id")
    return {"bio": (p.get("bio") or "").strip(), "facts": facts, "aliases": (p.get("aliases") or [])[:6],
            "photo_url": (posters[0] if posters else None) or tpdb._url(p.get("image")) or "",
            "links": [["ThePornDB", f"https://theporndb.net/performers/{slug}"]] if slug else []}


def _r18(pid: int) -> dict:
    """r18.dev has no actress pages: her names and photo come from a title she is in."""
    for owner in db.owners_of(pid):
        it = db.get_media(owner) if not owner.startswith("show:") else None
        tid = (it or {}).get("tpdb_id") or ""
        if not tid.startswith(r18.PREFIX):
            continue
        d = r18._get("combined=" + urllib.parse.quote(tid[len(r18.PREFIX):])) or {}
        for a in d.get("actresses") or []:
            if str(a.get("id")) == str(pid - r18.PERSON_OFFSET):
                return {"bio": "", "facts": [["Japanese name", a.get("name_kanji") or ""], ["Reading", a.get("name_kana") or ""]],
                        "aliases": [], "links": [],
                        "photo_url": f"https://pics.dmm.co.jp/mono/actjpgs/{a['image_url']}" if a.get("image_url") else ""}
        break
    return {}


FETCH = {"tmdb": lambda pid, name: _tmdb(pid), "anilist": lambda pid, name: _anilist(pid),
         "tpdb": _tpdb, "r18": lambda pid, name: _r18(pid)}


def cached(pid: int) -> dict | None:
    row = db.person_info(pid)
    if not row:
        return None
    try:
        return {**json.loads(row["data"]), "fetched": row["fetched"]}
    except ValueError:
        return None


def is_stale(info: dict | None) -> bool:
    """Time to look again: never fetched, or a month ago. A page you put together (Fix actor) is never stale."""
    if not info:
        return True
    if info.get("chosen"):
        return False
    try:
        then = datetime.fromisoformat(info["fetched"])
    except (KeyError, TypeError, ValueError):
        return True
    return (datetime.now(timezone.utc) - then).days >= STALE_DAYS


def lookup(pid: int, name: str) -> dict:
    """What the person's site says, without keeping it: {source, bio, facts, aliases, photo_url, links}, only the
    known facts. {} when the site has nothing, no key is set, or it fails (logged)."""
    src = source_of(pid)
    if src not in FETCH:
        return {}
    try:
        info = FETCH[src](pid, name) or {}
    except Exception:
        log.warning("actor details failed for %s (%s)", name, src, exc_info=True)
        return {}
    if not info:
        return {}
    info["facts"] = [list(f) for f in info.get("facts", []) if f[1]]
    info["links"] = [list(lk) for lk in info.get("links", []) if lk[1]]
    info["source"] = src
    return info


def save_photo(pid: int, url: str, name: str = "") -> bool:
    """The full-size photo for an actor page, from a link (resized to fit PHOTO_BOX)."""
    if not url or not scraper.safe_url(url):
        return False
    try:
        from PIL import ImageOps
        img = ImageOps.contain(scraper.fetch_image(url).convert("RGB"), PHOTO_BOX)
        dest = photo_path(pid)
        dest.parent.mkdir(parents=True, exist_ok=True)
        img.save(dest, "JPEG", quality=88)
        return True
    except Exception:
        log.warning("actor photo failed for %s", name, exc_info=True)
        return False


def fetch(pid: int, name: str) -> dict:
    """Look the person up now (network), keep it, and save the full-size photo. {} when the site has nothing
    (or no key is set): not kept, so adding a key works at once. A page never fails to open."""
    info = lookup(pid, name)
    if not info:
        return {}
    save_photo(pid, info.get("photo_url") or "", name)
    db.set_person_info(pid, json.dumps(info))
    return {**info, "fetched": datetime.now(timezone.utc).isoformat()}


def keep_chosen(pid: int, info: dict) -> dict:
    """Fix actor's choices as the person's page: kept as they are (no monthly look-up overwrites them; the refresh
    button still can). info: {name, bio, facts, aliases, photo_url, links, source}."""
    info = {"bio": (info.get("bio") or "").strip(), "facts": stored_facts(info.get("facts")),
            "aliases": [a for a in info.get("aliases") or [] if a][:12],
            "links": [list(lk) for lk in info.get("links") or [] if lk and lk[1]],
            "photo_url": info.get("photo_url") or "", "source": info.get("source") or source_of(pid), "chosen": True}
    db.set_person_info(pid, json.dumps(info))
    return {**info, "fetched": datetime.now(timezone.utc).isoformat()}


LABEL = {"tmdb": "TMDB", "anilist": "AniList", "tpdb": "ThePornDB", "r18": "r18.dev", "custom": "Added by you"}

_STAFF_SEARCH = """query ($q: String) { Page(perPage: 6) { staff(search: $q) {
  id name { full native } image { large } primaryOccupations dateOfBirth { year month day } } } }"""


def _search_tmdb(name: str) -> list[dict]:
    key = scraper.api_keys().get("tmdb")
    if not key:
        return []
    out = []
    for p in (scraper._tmdb_json("search/person", key, query=name).get("results") or [])[:8]:
        known = ", ".join(k.get("title") or k.get("name") or "" for k in (p.get("known_for") or [])[:3])
        out.append({"pid": int(p["id"]), "name": p.get("name") or "", "source": "tmdb",
                    "photo": f"{scraper.IMG}w185{p['profile_path']}" if p.get("profile_path") else "",
                    "detail": " · ".join(x for x in (p.get("known_for_department") or "", known) if x)})
    return out


def _search_anilist(name: str) -> list[dict]:
    out = []
    for s in ((anilist._post(_STAFF_SEARCH, {"q": name}) or {}).get("Page") or {}).get("staff") or []:
        nm = s.get("name") or {}
        born = _fuzzy(s.get("dateOfBirth"))
        out.append({"pid": anilist.PERSON_OFFSET + int(s["id"]), "name": nm.get("full") or "", "source": "anilist",
                    "photo": (s.get("image") or {}).get("large") or "",
                    "detail": " · ".join(x for x in (nm.get("native") or "", ", ".join(s.get("primaryOccupations") or []),
                                                          f"born {born}" if born else "") if x)})
    return out


def _search_tpdb(name: str) -> list[dict]:
    key = scraper.api_keys().get("tpdb")
    if not key:
        return []
    out = []
    for p in ((tpdb._get("/performers?" + urllib.parse.urlencode({"q": name}), key) or {}).get("data") or [])[:8]:
        x = p.get("extras") or {}
        out.append({"pid": tpdb._person_id(p), "name": p.get("name") or "", "source": "tpdb",
                    "photo": tpdb._url(p.get("face")) or tpdb._url(p.get("image")) or "",
                    "detail": " · ".join(v for v in (x.get("nationality") or "", f"born {x['birthday']}" if x.get("birthday") else "",
                                                          ", ".join((p.get("aliases") or [])[:2])) if v)})
    return out


SEARCH = {"tmdb": _search_tmdb, "anilist": _search_anilist, "tpdb": _search_tpdb}


def search_all(name: str) -> dict:
    """The same name on every site at once: {"results": [...], "errors": ["ThePornDB: ..."]}. A site without a key
    is skipped. r18.dev has no actress search: her r18.dev entries come from your own titles (see Backend)."""
    from concurrent.futures import ThreadPoolExecutor
    name = " ".join((name or "").split())
    if not name:
        return {"results": [], "errors": []}
    results, errors = [], []
    with ThreadPoolExecutor(len(SEARCH)) as pool:
        jobs = {src: pool.submit(fn, name) for src, fn in SEARCH.items()}
        for src, job in jobs.items():
            try:
                results += job.result(timeout=30)
            except Exception as e:
                log.warning("actor search on %s failed: %s", src, e)
                errors.append(f"{LABEL[src]}: {e}")
    key = db.name_key(name)
    results.sort(key=lambda r: db.name_key(r["name"]) != key)     # exact names first, each site's order kept
    for r in results:
        r["label"] = LABEL[r["source"]]
    return {"results": [r for r in results if r["name"]], "errors": errors}


# ---- combining what several sources say (Fix actor, step 2) without saying anything twice

_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def _date_key(text: str) -> str | None:
    """The date in a value, however it is written (1990-03-14, 14 March 1990 (age 36), March 14, 1990), else None."""
    t = (text or "").casefold()
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        return f"{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}"
    m = re.search(r"(\d{1,2})\s+([a-z]{3})[a-z]*\.?,?\s+(\d{4})", t) or re.search(r"([a-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", t)
    if m:
        a, b, y = m.groups()
        day, mon = (a, b) if a.isdigit() else (b, a)
        if mon[:3] in _MONTHS:
            return f"{int(y):04d}-{_MONTHS[mon[:3]]:02d}-{int(day):02d}"
    return None


def _key(text: str) -> str:
    return re.sub(r"[\W_]+", "", (text or "").casefold())


def combine_text(values: list, sep: str = " / ") -> str:
    """Several sources' text as one: a value that says the same as one already kept (any case, spacing or
    punctuation; the same date written another way) is dropped, a fuller one replaces a shorter one it contains
    ("Tokyo" then "Tokyo, Japan" keeps "Tokyo, Japan"), and different ones are kept side by side."""
    kept = []
    for v in values or []:
        v = " ".join(str(v or "").split()) if sep != "\n\n" else str(v or "").strip()
        k, d = _key(v), _date_key(v)
        if not k:
            continue
        same = next((i for i, x in enumerate(kept) if (d and d == _date_key(x)) or k in _key(x) or _key(x) in k), None)
        if same is None:
            kept.append(v)
        elif len(k) > len(_key(kept[same])) and not (d and d == _date_key(kept[same])):
            kept[same] = v                                  # the fuller one says more
    return sep.join(kept)


def combine_names(lists: list, skip: str = "") -> list[str]:
    """Several sources' other names as one list: each name once (any case or word order), not the actor's own name."""
    seen = {db.name_key(skip)} if skip else set()
    out = []
    for names in lists or []:
        for n in names or []:
            n = " ".join(str(n or "").split())
            k = db.name_key(n)
            if n and k not in seen:
                seen.add(k)
                out.append(n)
    return out
