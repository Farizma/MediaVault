"""Search across the whole library: the Spotlight box and the Advanced search page.

Every tab at once (private folders you have not signed in to left out). Box sets are never results: their films
come one by one. A series is one result. A filter value counts when the card has it; several of one kind must all
be there (two genres: films with both); an excluded value must not be.
"""
from __future__ import annotations

import os

import database as db
from utils import alttitles

KINDS = ("tabs", "genres", "tags", "studios", "actors")          # the filters with values to pick
SORTS = {                                                          # key -> (label, sort key, newest/longest first)
    "relevance": "Best match",
    "title": "Title A–Z",
    "title_desc": "Title Z–A",
    "added": "Recently added",
    "added_old": "Oldest added",
    "released": "Newest release",
    "released_old": "Oldest release",
    "longest": "Longest",
    "shortest": "Shortest",
    "rated": "Highest rated",
    "mine": "Your rating",
    "watched": "Most watched",
}


def cards(closed: set | None = None) -> list[dict]:
    """Everything one card each: films and clips on their own (never a box set), a series as one card."""
    return [c for c in db.list_library(None, sets=False) if c["parent_directory_id"] not in (closed or set())]


def _owners_by_actor() -> dict[str, set]:
    """name key -> card keys (a film's uuid, or 'show:<folder>') they are in."""
    out: dict[str, set] = {}
    for r in db.conn().execute("SELECT owner, name FROM cast_members"):
        out.setdefault(db.name_key(r["name"]), set()).add(r["owner"])
    return out


def _studios(info: dict) -> list[str]:
    return [t[7:] for t in info.get("tags", ()) if t.startswith("studio:")]


def _tags(info: dict) -> list[str]:
    """An automatic tag ("auto:4K") and one you typed ("4K") are the same tag here."""
    return [t.removeprefix("auto:") for t in info.get("tags", ()) if not t.startswith("studio:")]


def _subtitles(c: dict, files: dict) -> bool | None:
    """A title has subtitles (a series: every episode has); None = not known yet."""
    from pathlib import Path
    from utils import subtitles

    def listing(folder: Path):                  # each folder is read once
        if folder not in files:
            files[folder] = subtitles._listing(folder)
        return files[folder]
    items = db.episodes_in(c["key"][5:]) if c["key"].startswith("show:") else [db.get_media(c["uuid"]) or c]
    got = [subtitles.has_any(i, listing) for i in items]
    return False if False in got else None if None in got else True


def facets(closed: set | None = None) -> dict:
    """What can be filtered on, most used first: {tabs: [{value, label, count}], genres: [...], tags, studios,
    actors}. Labels are what to show; value is what to filter by (a tab's id, an actor's name)."""
    cs = cards(closed)
    index = db.search_index()
    count: dict[str, dict[str, list]] = {k: {} for k in KINDS}

    def add(kind, value, label=None):
        got = count[kind].setdefault(str(value).casefold(), [value, label or str(value), 0])
        got[2] += 1
    names = {d["id"]: d["tab_name"] for d in db.list_directories()}
    keys = {c["key"] for c in cs}
    for c in cs:
        info = index.get(c["uuid"], {})
        add("tabs", c["parent_directory_id"], names.get(c["parent_directory_id"], "?"))
        for g in dict.fromkeys(info.get("genres", ())):
            add("genres", g)
        for t in dict.fromkeys(_tags(info)):
            add("tags", t)
        for s in dict.fromkeys(_studios(info)):
            add("studios", s)
    seen: dict[str, list] = {}
    for r in db.conn().execute("SELECT owner, name FROM cast_members"):
        if r["owner"] in keys:
            got = seen.setdefault(db.name_key(r["name"]), [r["name"], set()])
            got[1].add(r["owner"])
    for name, owners in seen.values():
        count["actors"][db.name_key(name)] = [name, name, len(owners)]
    out = {}
    for kind in KINDS:
        rows = sorted(count[kind].values(), key=lambda v: (-v[2], v[1].casefold()))
        out[kind] = [{"value": v, "label": label, "count": n} for v, label, n in rows]
    return out


def _words(c: dict, info: dict, cast: list[str]) -> str:
    return " ".join((c["title"], c.get("original_title") or "", c.get("romaji_title") or "",
                     alttitles.haystack(c.get("alt_titles")), c.get("synopsis") or "", " ".join(info.get("tags", ())),
                     " ".join(info.get("genres", ())), info.get("note", ""), (c.get("release_date") or "")[:4],
                     " ".join(cast), os.path.basename(c["file_path"]))).casefold()


def run(spec: dict, closed: set | None = None) -> list[dict]:
    """The cards that match spec, sorted. spec: {query, tabs, genres, tags, studios, actors (lists of values),
    not: {the same kinds: values that must not be there}, quality ("4k", "1080", "720", "sd"), unwatched (bool),
    subtitles ("with", "without"), years: [from, to], sort (a key of SORTS)}."""
    from ui.dashboard import quality_of           # the catalog's own quality buckets
    index = db.search_index()
    words = (spec.get("query") or "").casefold().split()
    want = {k: [str(v).casefold().removeprefix("auto:") for v in spec.get(k) or []] for k in KINDS}
    nope = {k: {str(v).casefold().removeprefix("auto:") for v in (spec.get("not") or {}).get(k) or []} for k in KINDS}
    by_actor = _owners_by_actor() if want["actors"] or nope["actors"] or words else {}
    cast_of: dict[str, list[str]] = {}
    if words:
        for r in db.conn().execute("SELECT owner, name FROM cast_members"):
            cast_of.setdefault(r["owner"], []).append(r["name"])
    years = spec.get("years") or []
    lo = int(years[0]) if len(years) > 0 and years[0] else 0
    hi = int(years[1]) if len(years) > 1 and years[1] else 9999
    out, files = [], {}
    for c in cards(closed):
        info = index.get(c["uuid"], {})
        have = {"tabs": {str(c["parent_directory_id"])},
                "genres": {g.casefold() for g in info.get("genres", ())},
                "tags": {t.casefold() for t in _tags(info)},
                "studios": {s.casefold() for s in _studios(info)},
                "actors": {k for k, owners in by_actor.items() if c["key"] in owners} if by_actor else set()}
        if want["tabs"] and not have["tabs"] & set(want["tabs"]):          # tabs: any of them
            continue
        if any(not all(v in have[k] for v in want[k]) for k in KINDS if k != "tabs" and k != "actors"):
            continue
        if want["actors"] and not all(db.name_key(a) in have["actors"] for a in want["actors"]):
            continue
        if any(have[k] & nope[k] for k in KINDS if k != "actors") or \
                (nope["actors"] and have["actors"] & {db.name_key(a) for a in nope["actors"]}):
            continue
        if spec.get("quality") and quality_of(c["resolution"]) != spec["quality"]:
            continue
        if spec.get("unwatched") and c["is_completed"]:
            continue
        year = int((c.get("release_date") or "0")[:4] or 0) if (c.get("release_date") or "")[:4].isdigit() else 0
        if (lo or hi < 9999) and not (year and lo <= year <= hi):
            continue
        if words:
            hay = _words(c, info, cast_of.get(c["key"], []))
            if not all(w in hay for w in words):
                continue
        if spec.get("subtitles") and _subtitles(c, files) is not (spec["subtitles"] == "with"):    # last: it reads folders
            continue
        out.append(c)
    return sort(out, spec.get("sort") or ("relevance" if words else "title"), index, words)


def _watched() -> dict[str, float]:
    return {r["media_uuid"]: r["s"] for r in db.conn().execute(
        "SELECT media_uuid, SUM(seconds) s FROM watch_log GROUP BY media_uuid")}


def sort(cs: list[dict], how: str, index: dict | None = None, words: list | None = None) -> list[dict]:
    index = index if index is not None else db.search_index()
    title = lambda c: c["title"].casefold()                         # noqa: E731
    if how == "relevance" and words:
        def score(c):                                               # title hits first, whole title best
            t = title(c)
            return (-(t == " ".join(words)), -sum(w in t for w in words), -all(t.startswith(w) for w in words[:1]), t)
        return sorted(cs, key=score)
    keys = {
        "title": (title, False), "title_desc": (title, True),
        "added": (lambda c: (c.get("added_at") or ""), True), "added_old": (lambda c: (c.get("added_at") or "~"), False),
        "released": (lambda c: (c.get("release_date") or ""), True),
        "released_old": (lambda c: (c.get("release_date") or "~"), False),
        "longest": (lambda c: c["duration"] or 0, True), "shortest": (lambda c: c["duration"] or 10 ** 9, False),
        "rated": (lambda c: c.get("score") or 0, True),
        "mine": (lambda c: index.get(c["uuid"], {}).get("rating", 0), True),
    }
    if how == "watched":
        w = _watched()
        keys["watched"] = (lambda c: w.get(c["uuid"], 0), True)
    key, rev = keys.get(how, keys["title"])
    cs = sorted(cs, key=title)                                      # ties: by title (sorted() keeps that order)
    return sorted(cs, key=key, reverse=rev)


def spotlight(query: str, closed: set | None = None, limit: int = 8) -> dict:
    """The Spotlight box as you type: {titles: cards (best match first), people: [{id, name, titles}],
    filters: [{kind, value, label, count}] (genres, tags, studios and tabs whose name matches)}."""
    q = (query or "").strip()
    if not q:
        return {"titles": [], "people": [], "filters": []}
    titles = run({"query": q, "sort": "relevance"}, closed)[:limit]
    people = db.people(q, 4)
    f = facets(closed)
    low = q.casefold()
    filters = [{"kind": k, **v} for k in ("genres", "studios", "tags", "tabs") for v in f[k] if low in v["label"].casefold()]
    filters.sort(key=lambda v: (not v["label"].casefold().startswith(low), -v["count"]))
    return {"titles": titles, "people": people, "filters": filters[:4]}
