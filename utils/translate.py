"""Japanese descriptions in English: DeepL when you have a key (Settings > Integrations & APIs), else Google Translate.

Only text that is mostly Japanese is sent, and only the text: nothing about your library. Google's endpoint is the
free one its web page uses: it can change or refuse without warning, so a failure just leaves the Japanese.
"""
import json
import logging
import re
import urllib.parse
import urllib.request

import database as db

log = logging.getLogger(__name__)

MAX_CHARS = 5000                   # a description; longer text is cut, not sent whole
_JA = re.compile(r"[぀-ヿ㐀-䶿一-鿿ｦ-ﾟ]")


class TranslateError(Exception):
    pass


def is_japanese(text: str | None) -> bool:
    """Mostly Japanese (kana and kanji), not an English text with a name in it."""
    chars = [c for c in (text or "") if not c.isspace() and c.isalnum() or _JA.match(c)]
    return len(chars) >= 4 and sum(1 for c in chars if _JA.match(c)) / len(chars) > 0.3


def enabled() -> bool:
    return db.get_setting("translate_japanese", "1") != "0"


def _deepl(text: str, key: str) -> str:
    host = "api-free.deepl.com" if key.strip().endswith(":fx") else "api.deepl.com"   # free keys end in ":fx"
    req = urllib.request.Request(f"https://{host}/v2/translate", method="POST",
                                 data=json.dumps({"text": [text], "source_lang": "JA", "target_lang": "EN-US"}).encode(),
                                 headers={"Authorization": f"DeepL-Auth-Key {key.strip()}", "Content-Type": "application/json",
                                          "User-Agent": "MediaVault/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read(1 << 20))["translations"][0]["text"]


def _google(text: str) -> str:
    q = urllib.parse.urlencode({"client": "gtx", "sl": "ja", "tl": "en", "dt": "t", "q": text})
    req = urllib.request.Request(f"https://translate.googleapis.com/translate_a/single?{q}",
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        parts = json.loads(r.read(1 << 20))[0]
    return "".join(p[0] for p in parts if p and p[0])


def to_english(text: str) -> str:
    """The English of a Japanese text. Raises TranslateError (no network, quota used up, Google refusing)."""
    text = (text or "").strip()[:MAX_CHARS]
    if not text:
        return ""
    key = db.get_setting("deepl_key", "") or ""
    try:
        out = _deepl(text, key) if key.strip() else _google(text)
    except Exception as e:
        raise TranslateError(f"{'DeepL' if key.strip() else 'Google Translate'}: {e}") from None
    if not out.strip():
        raise TranslateError("the translation came back empty")
    return out.strip()


def english_synopsis(hit: dict | None) -> dict | None:
    """A scraped answer with its description in English when the setting is on: a Japanese synopsis is translated,
    and a missing one comes from the .nfo's Japanese description. Failures keep what there was."""
    if not hit or not enabled():
        return hit
    src = hit.get("synopsis") if is_japanese(hit.get("synopsis")) else None
    if not hit.get("synopsis") and is_japanese(hit.get("_original_plot")):
        src = hit["_original_plot"]
    if not src:
        return hit
    try:
        return dict(hit, synopsis=to_english(src))
    except TranslateError as e:
        log.warning("translation skipped for %s: %s", hit.get("title"), e)
        return dict(hit, synopsis=hit.get("synopsis") or src)
