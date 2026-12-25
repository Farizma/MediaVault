"""A generated folder picture: up to four vertical slices of the folder's thumbnails, side by side, with the name on a
slanted white tag bottom right. Square, like the folder cards. ui/FolderArt.qml previews the same geometry."""
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from utils.picture import pillow_image

SIZE = 1024
SLICES = 4
# the name tag, in picture pixels (FolderArt.qml uses the same numbers)
TAG_H, TAG_PAD, TAG_SLANT, TAG_FONT = 160, 40, 90, 96
TAG_FILL, TAG_INK = (255, 255, 255, 235), (22, 22, 24, 255)
BOLD = ("C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf")


def _font(size: int):
    for n in BOLD:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def top_of(item: dict, root: str) -> str:
    """The subfolder of the tab's root that a title sits in ("~" for a loose file at the root)."""
    parts = os.path.relpath(item["file_path"], root).split(os.sep, 1)
    return parts[0] if len(parts) > 1 else "~"


def candidates(items: list[dict], root: str, rel: str) -> list[Path]:
    """Every thumbnail already made for this folder's titles (the cover where a title has none), newest first."""
    from utils import scraper
    found: dict[Path, None] = {}                      # a series' episodes share one thumbnail: once is enough
    for it in sorted(items, key=lambda i: i.get("added_at") or "", reverse=True):
        if top_of(it, root) != rel:
            continue
        for p in (scraper.thumb_path(it), scraper.cover_path(it, os.path.isfile)):
            if os.path.isfile(p):
                found[Path(p)] = None
                break
    return list(found)


def make(name: str, slices: list[tuple[Path, float, float]], dest: Path) -> int:
    """Write the picture to dest (WebP). slices: (picture, fx, fy), left to right; fx / fy (0..1) say which part of the
    picture shows in its slice. Returns how many were drawn; with none, nothing is written."""
    canvas = Image.new("RGB", (SIZE, SIZE))
    ready = []
    for path, fx, fy in slices[:SLICES]:
        try:
            ready.append((pillow_image(path).convert("RGB"), min(1.0, max(0.0, fx)), min(1.0, max(0.0, fy))))
        except (OSError, ValueError):
            continue
    if not ready:
        return 0
    for n, (img, fx, fy) in enumerate(ready):
        x0, x1 = round(n * SIZE / len(ready)), round((n + 1) * SIZE / len(ready))
        canvas.paste(ImageOps.fit(img, (x1 - x0, SIZE), Image.Resampling.LANCZOS, centering=(fx, fy)), (x0, 0))
    canvas = _tag(canvas, (name or "").strip())
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest, "WEBP", quality=92)
    return len(ready)


def _tag(canvas: Image.Image, name: str) -> Image.Image:
    if not name:
        return canvas
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    room = SIZE * 0.92 - 2 * TAG_PAD - TAG_SLANT
    size = TAG_FONT
    font = _font(size)
    while size > 40 and draw.textlength(name, font=font) > room:
        size -= 4
        font = _font(size)
    while len(name) > 1 and draw.textlength(name, font=font) > room:
        name = name.rstrip("\u2026")[:-1] + "\u2026"
    left = SIZE - (draw.textlength(name, font=font) + 2 * TAG_PAD + TAG_SLANT)
    top = SIZE - TAG_H
    draw.polygon([(left + TAG_SLANT, top), (SIZE, top), (SIZE, SIZE), (left, SIZE)], fill=TAG_FILL)
    draw.text((SIZE - TAG_PAD, top + TAG_H / 2), name, font=font, fill=TAG_INK, anchor="rm")
    return Image.alpha_composite(canvas.convert("RGBA"), layer).convert("RGB")
