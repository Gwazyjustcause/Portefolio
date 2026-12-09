#!/usr/bin/env python3
"""Build responsive WebP gallery previews without modifying source images."""
from pathlib import Path
from urllib.parse import unquote, quote
from html import unescape, escape
import hashlib
import re
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "index.html"
PREVIEWS = ROOT / "assets" / "previews"
WIDTHS = (640, 1280)
TARGETS = ("assets/Photographs/", "assets/Paintings/")
IMG = re.compile(r'<img\b[^>]*>', re.I)
ATTR = lambda name: re.compile(r'\s' + re.escape(name) + r'="([^"]*)"')
total_original = 0
total_small = 0
processed = 0

def set_attr(tag, name, value):
    attr = f' {name}="{escape(str(value), quote=True)}"'
    if ATTR(name).search(tag):
        return ATTR(name).sub(lambda _: attr, tag, count=1)
    return tag[:-1] + attr + ">"

def optimize(match):
    global total_original, total_small, processed
    tag = match.group()
    src_match = ATTR("src").search(tag)
    if not src_match:
        return tag
    src = unescape(src_match.group(1))
    path = unquote(src)
    if not path.startswith(TARGETS):
        return tag
    file = ROOT / path
    if not file.is_file():
        raise FileNotFoundError(path)
    original_bytes = file.stat().st_size
    # Path and source content distinguish similarly named files and invalidate
    # preview URLs whenever the source is replaced.
    key = hashlib.sha256(path.encode() + b"\0" + file.read_bytes() + b"\0webp-q82-v1").hexdigest()[:20]
    with Image.open(file) as raw:
        image = ImageOps.exif_transpose(raw)
        width, height = image.size
        icc = image.info.get("icc_profile")
        if image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGBA" if "transparency" in image.info else "RGB")
            if raw.mode not in ("RGB", "RGBA"):
                icc = None
        candidates = []
        preview_sizes = []
        for target in sorted(set(min(w, width) for w in WIDTHS)):
            filename = PREVIEWS / f"{key}-{target}.webp"
            PREVIEWS.mkdir(parents=True, exist_ok=True)
            if not filename.exists():
                resized = image.copy()
                resized.thumbnail((target, max(1, round(height * target / width))), Image.Resampling.LANCZOS)
                options = {"format": "WEBP", "quality": 82, "method": 6}
                if icc:
                    options["icc_profile"] = icc
                resized.save(filename, **options)
            if filename.stat().st_size < original_bytes:
                candidates.append((target, filename.relative_to(ROOT).as_posix()))
                preview_sizes.append(filename.stat().st_size)
        if not candidates:
            return tag
        # The original remains available at its original URL, and is used by
        # the lightbox. Only use the original in srcset when wider than previews.
        if candidates[-1][0] < width:
            candidates.append((width, src))
        tag = set_attr(tag, "srcset", ", ".join(f"{url} {w}w" for w, url in candidates))
        tag = set_attr(tag, "sizes", "(max-width: 700px) calc(100vw - 44px), (max-width: 1000px) 46vw, 42vw")
        tag = set_attr(tag, "width", width)
        tag = set_attr(tag, "height", height)
        tag = set_attr(tag, "data-full", src)
        tag = set_attr(tag, "loading", "lazy")
        tag = set_attr(tag, "decoding", "async")
        processed += 1
        total_original += original_bytes
        total_small += min(preview_sizes)
        return tag

before = INDEX.read_text(encoding="utf-8")
after = IMG.sub(optimize, before)
if after != before:
    INDEX.write_text(after, encoding="utf-8")
print(f"Gallery images: {processed}; originals: {total_original / 1e6:.2f} MB; smallest previews: {total_small / 1e6:.2f} MB")
if not processed:
    raise RuntimeError("No gallery images were optimized; check source paths.")
