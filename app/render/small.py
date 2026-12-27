"""A small picture of a sheet for the list of last files, drawn from what the window shows of it."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import measure

WIDE, HIGH, SHARP = 480, 300, 2


def _font(family: str, bold: bool, size: int):
    fonts = measure._installed()
    for name in (family.lower(), "calibri", "carlito", "arial", "liberation sans", "dejavu sans"):
        for b in (bold, not bold):
            if (name, b) in fonts:
                return ImageFont.truetype(fonts[name, b][0], size, index=fonts[name, b][1])
    return None


def sheet(view: dict, out: Path) -> Path:
    """The upper left corner, as far as it can still be read."""
    widths = [w * 7.7 + 6 for w in view["widths"]] or [200]
    used = max((sum(widths[:c + 1]) for r in view["rows"][:14] for c, b in enumerate(r) if b and b["t"]), default=sum(widths))
    scale = WIDE * SHARP / min(max(used, 420), 900)
    im = Image.new("RGB", (WIDE * SHARP, HIGH * SHARP), "white")
    draw, y, faces = ImageDraw.Draw(im), 0.0, {}
    for r, row in enumerate(view["rows"]):
        high, x = (view["heights"][r] if r < len(view["heights"]) and view["heights"][r] else 15) * 1.24 * scale, 0.0
        if y > im.height:
            break
        for c, b in enumerate(row):
            wide = widths[c] * scale if c < len(widths) else 0
            if b:
                w = sum(widths[c:c + b.get("c", 1)]) * scale
                if b.get("f"):
                    draw.rectangle((x, y, x + w, y + high), fill=f"#{b['f']}")
                for side, line in (("T", (x, y, x + w, y)), ("B", (x, y + high, x + w, y + high)), ("L", (x, y, x, y + high)), ("R", (x + w, y, x + w, y + high)), ("S", (x, y, x, y + high))):
                    if b.get(side):
                        draw.line(line, fill=f"#{b[side][1]}", width=SHARP)
            x += wide
        x = 0.0
        for c, b in enumerate(row):
            wide = widths[c] * scale if c < len(widths) else 0
            text = " ".join(b["t"].split())[:120] if b else ""
            if text:
                w, size = sum(widths[c:c + b.get("c", 1)]) * scale, max(6, round(b["s"] * 1.2 * scale))
                key = b.get("o") or view["font"], bool(b.get("b")), size
                font = faces[key] = faces.get(key) or _font(*key)
                pad = 4 * scale
                if font is None:                                # no fonts at all: a bar for every text
                    draw.rectangle((x + pad, y + high * 0.4, x + min(w - pad, pad + 5 * scale * len(text)), y + high * 0.6), fill="#9aa5b1")
                else:
                    long = font.getlength(text)
                    left = x + (w - pad - long if b["a"] == "r" else (w - long) / 2 if b["a"] == "c" else pad)
                    room = w - pad if b.get("w") or c + 1 < len(row) and row[c + 1] and row[c + 1]["t"] else 1e9
                    while long > room and len(text) > 1:
                        text = text[:-1]
                        long = font.getlength(text)
                    draw.text((max(left, x + pad / 2), y + high / 2), text, font=font, fill=f"#{b['i']}", anchor="lm")
            x += wide
        y += high
    im.resize((WIDE, HIGH), Image.LANCZOS).save(out)
    return out
