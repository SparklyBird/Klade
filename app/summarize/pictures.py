"""Pictures from the report. The model only sees caption and surrounding text and points to a picture by id;
the app copies the original image and its original caption."""
import hashlib
import io
from collections import Counter
from dataclasses import dataclass
from typing import Optional

from PIL import Image

from ..content import CAPTION_RE, Document


@dataclass
class Picture:
    id: str
    data: bytes
    ext: str
    caption: str          # verbatim from the report, "" if there is none
    context: str          # heading and nearby text, only used to choose a slide
    page: Optional[int]
    pos: int              # index in doc.blocks


def _usable(data: bytes) -> bool:
    """Skips icons, lines, banners and blank images."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            w, h = im.size
            if w < 160 or h < 110 or not 0.2 <= w / h <= 6:
                return False
            lo, hi = im.convert("L").resize((48, 48)).getextrema()
            return hi - lo >= 12
    except Exception:  # noqa: BLE001 - PIL raises many types for broken files
        return False


def caption_blocks(blocks) -> dict:
    """image index -> index of its caption. Each caption belongs to one picture: the closest, below before above."""
    pairs = []
    for i, b in enumerate(blocks):
        if b.kind != "image" or b.caption:
            continue
        for order, j in enumerate((i + 1, i - 1, i + 2, i - 2, i + 3, i - 3, i + 4, i - 4, i + 5, i - 5)):
            if 0 <= j < len(blocks) and blocks[j].page == b.page and len(blocks[j].text) <= 220 and CAPTION_RE.match(blocks[j].text) \
                    and (blocks[j].kind in ("paragraph", "heading") and order < 4 or blocks[j].kind == "bullet"):    # on slides everything is a bullet
                pairs.append((order, i, j))
    out, taken = {}, set()
    for _, i, j in sorted(pairs):
        if i not in out and j not in taken:
            out[i] = j
            taken.add(j)
    return out


def captions(blocks) -> dict:
    """image index -> caption"""
    found = {i: b.caption for i, b in enumerate(blocks) if b.kind == "image" and b.caption}
    return {**found, **{i: blocks[j].text for i, j in caption_blocks(blocks).items()}}


def collect(doc: Document, limit: int = 40) -> list:
    digests = {i: hashlib.sha1(b.image).hexdigest() for i, b in enumerate(doc.blocks) if b.kind == "image" and b.image}
    repeats, named, out, heading = Counter(digests.values()), captions(doc.blocks), [], ""
    for i, b in enumerate(doc.blocks):
        if b.kind == "heading":
            heading = b.text
        if i not in digests or repeats[digests[i]] > 1 or not _usable(b.image):   # repeated = logo or decoration
            continue
        near = next((doc.blocks[j].text for j in (i - 1, i + 1, i - 2, i + 2) if 0 <= j < len(doc.blocks)
                     and doc.blocks[j].kind in ("paragraph", "bullet") and doc.blocks[j].text), "")
        out.append(Picture(f"i{len(out) + 1}", b.image, b.image_ext, named.get(i, ""),
                           f"{heading}: {near[:90]}".strip(": "), b.page, i))
        if len(out) == limit:
            break
    return out


def as_text(pictures) -> str:
    return "\n".join(f"{p.id} [{'p.' + str(p.page) if p.page else '-'}] {p.caption or 'no caption'}"
                     + (f" (near: {p.context})" if p.context else "") for p in pictures) or "(none)"
