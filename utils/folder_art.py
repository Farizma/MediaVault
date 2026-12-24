"""A generated folder picture: a title band (badge, title, accent line, count) over a grid of the folder's covers, each
tile labelled with its title, the first letter in the accent colour. Square, like the folder cards."""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from utils.picture import pillow_image

SIZE = 1024
MAX_TILES = 24
COLS = 6
HEADER = 210
BG = (20, 21, 26)
BAND = (30, 31, 38)
ACCENT = (200, 92, 232)
MUTED = (150, 152, 162)
BOLD = ("C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf")
REGULAR = ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf", "DejaVuSans.ttf", "Arial.ttf")


def _font(names, size: int):
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _fit_text(draw, text: str, font, width: int) -> str:
    """The text, cut with an ellipsis until it fits width."""
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "\u2026", font=font) > width:
        text = text[:-1]
    return text.rstrip() + "\u2026"


def _badge(canvas: Image.Image, x: int, y: int, d: int) -> None:
    """A round badge with a folder inside, in the accent colour."""
    draw = ImageDraw.Draw(canvas)
    draw.ellipse((x, y, x + d, y + d), fill=(34, 30, 42), outline=ACCENT, width=5)
    fx, fy, s = x + d * 0.24, y + d * 0.36, d / 100
    draw.rounded_rectangle((fx, fy, fx + 52 * s, fy + 8 * s + 30 * s), radius=6 * s, fill=ACCENT)
    draw.rounded_rectangle((fx, fy + 10 * s, fx + 52 * s, fy + 46 * s), radius=6 * s, fill=(34, 30, 42), outline=ACCENT, width=max(2, round(4 * s)))


def make(title: str, count: int, tiles: list[tuple[Path, str]], dest: Path) -> int:
    """Write the picture to dest (WebP). tiles: (cover file, label), in order; returns how many tiles were drawn."""
    canvas = Image.new("RGB", (SIZE, SIZE), BG)
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, SIZE, HEADER), fill=BAND)
    draw.rectangle((0, 0, SIZE, 6), fill=ACCENT)

    _badge(canvas, 40, 50, 112)
    bold, reg = _font(BOLD, 56), _font(REGULAR, 30)
    text_x, text_w = 186, SIZE - 186 - 40
    draw.text((text_x, 46), _fit_text(draw, title, bold, text_w), font=bold, fill=(255, 255, 255))
    draw.text((text_x, 116), "Collection", font=_font(BOLD, 34), fill=ACCENT)
    draw.text((text_x, 160), f"{count} title{'s' if count != 1 else ''} total", font=reg, fill=MUTED)

    tiles = tiles[:MAX_TILES]
    if tiles:
        cols = min(COLS, len(tiles))
        rows = math.ceil(len(tiles) / cols)
        cw = SIZE / cols
        ch = min((SIZE - HEADER) / rows, cw * 1.5)
        top = HEADER + ((SIZE - HEADER) - ch * rows) / 2
        label_font = _font(BOLD, 26)
        drawn = 0
        for n, (path, label) in enumerate(tiles):
            x, y = (n % cols) * cw, top + (n // cols) * ch
            try:
                art = ImageOps.fit(pillow_image(path).convert("RGB"), (round(cw), round(ch)), Image.Resampling.LANCZOS)
            except (OSError, ValueError):
                continue
            canvas.paste(art, (round(x), round(y)))
            drawn += 1
            _label(draw, label, label_font, x, y, cw, ch)
        dest.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(dest, "WEBP", quality=90)
        return drawn
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest, "WEBP", quality=90)
    return 0


def _label(draw, label: str, font, x: float, y: float, cw: float, ch: float) -> None:
    """Bottom right of a tile: the first letter in the accent colour, the rest white, with a dark outline."""
    label = (label or "").strip()
    if not label:
        return
    text = _fit_text(draw, label, font, round(cw) - 24)
    width = draw.textlength(text, font=font)
    tx, ty = x + cw - 12 - width, y + ch - 44
    first, rest = text[:1], text[1:]
    stroke = {"stroke_width": 3, "stroke_fill": (0, 0, 0)}
    draw.text((tx, ty), first, font=font, fill=ACCENT, **stroke)
    draw.text((tx + draw.textlength(first, font=font), ty), rest, font=font, fill=(255, 255, 255), **stroke)


def top_of(item: dict, root: str) -> str:
    """The subfolder of the tab's root that a title sits in ("~" for a loose file at the root)."""
    import os
    parts = os.path.relpath(item["file_path"], root).split(os.sep, 1)
    return parts[0] if len(parts) > 1 else "~"


def tiles_for(items: list[dict], root: str, rel: str) -> list[tuple[Path, str]]:
    """The covers of one folder's titles, newest first: (picture file, title). Titles with no picture are skipped."""
    import os
    from utils import scraper
    own = [it for it in items if top_of(it, root) == rel]
    own.sort(key=lambda i: (i.get("added_at") or "", i.get("title") or ""), reverse=True)
    out = []
    for it in own:
        for p in (scraper.cover_path(it, os.path.isfile), scraper.thumb_path(it)):
            if os.path.isfile(p):
                out.append((Path(p), it.get("title") or Path(it["file_path"]).stem))
                break
    return out
