"""Reads colors out of PowerPoint XML and picks readable ones."""
import colorsys
import io
import math
import re

from pptx.oxml.ns import qn

_MAP = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
_PRESET = {"white": "FFFFFF", "black": "000000", "red": "FF0000", "blue": "0000FF", "green": "008000", "yellow": "FFFF00",
           "gray": "808080", "orange": "FFA500"}


def rgb(hex6):
    return tuple(int(hex6[i:i + 2], 16) for i in (0, 2, 4))


def to_hex(r, g, b):
    return "".join(f"{max(0, min(255, round(v))):02X}" for v in (r, g, b))


def mix(a, b, share):
    """share = how much of b"""
    return to_hex(*(x + (y - x) * share for x, y in zip(rgb(a), rgb(b))))


def luminance(hex6):
    parts = [v / 255 for v in rgb(hex6)]
    r, g, b = (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def readable(color, paper, least=4.5):
    """The color itself if it can be read on this paper, otherwise pushed towards black or white until it can."""
    goal = "FFFFFF" if contrast("FFFFFF", paper) > contrast("111111", paper) else "111111"
    for step in range(0, 11):
        shade = mix(color, goal, step / 10)
        if contrast(shade, paper) >= least:
            return shade
    return goal


def saturation(hex6):
    r, g, b = (v / 255 for v in rgb(hex6))
    return colorsys.rgb_to_hls(r, g, b)[2] * (1 - abs(2 * colorsys.rgb_to_hls(r, g, b)[1] - 1))


def _to_lch(hex6):
    """OKLCH: lightness, strength and hue the way people see them. A turned hue looks as light as before."""
    r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (x / 255 for x in rgb(hex6)))
    long, mid, short = ((x * r + y * g + z * b) ** (1 / 3) for x, y, z in ((0.4122214708, 0.5363325363, 0.0514459929), (0.2119034982, 0.6806995451, 0.1073969566), (0.0883024619, 0.2817188376, 0.6299787005)))
    light = 0.2104542553 * long + 0.7936177850 * mid - 0.0040720468 * short
    a, b = 1.9779984951 * long - 2.4285922050 * mid + 0.4505937099 * short, 0.0259040371 * long + 0.7827717662 * mid - 0.8086757660 * short
    return light, math.hypot(a, b), math.atan2(b, a)


def _from_lch(light, strength, hue):
    """The nearest color a screen can show: hue and lightness stay, strength gives way."""
    while True:
        a, b = strength * math.cos(hue), strength * math.sin(hue)
        long, mid, short = ((light + x * a + y * b) ** 3 for x, y in ((0.3963377774, 0.2158037573), (-0.1055613458, -0.0638541728), (-0.0894841775, -1.2914855480)))
        out = (4.0767416621 * long - 3.3077115913 * mid + 0.2309699292 * short, -1.2684380046 * long + 2.6097574011 * mid - 0.3413193965 * short,
               -0.0041960863 * long - 0.7034186147 * mid + 1.7076147010 * short)
        if strength < 0.002 or all(-0.001 <= v <= 1.001 for v in out):
            return to_hex(*(255 * (12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055) for v in (min(1, max(0, x)) for x in out)))
        strength *= 0.95


def with_contrast(color, paper, least):
    """The same hue, as light as it was, or just so much darker or lighter that it stands out from the paper."""
    light, strength, hue = _to_lch(color)
    step = -0.01 if luminance(paper) > 0.18 else 0.01
    while contrast(color, paper) < least and 0 < light + step < 1:
        light += step
        color = _from_lch(light, strength, hue)
    return color


def around(palette, main, least=3.6):
    """A color set turned towards another main color. palette: deep color, paper, then the accents, of which the first is
    the main one. Backgrounds take its hue. The other accents keep their lightness and their distance on the color wheel, so
    they go together as before.
    A color that is too light or too dark for bars and headers is adjusted for them, and the exact one becomes the second accent."""
    deep, paper, first, *others = palette
    _, had, old = _to_lch(first)
    _, has, new = _to_lch(main)
    strong = min(1.1, max(0.12 if has < 0.02 else 0.4, has / had))

    def turn(color):
        light, strength, hue = _to_lch(color)
        return _from_lch(light, strength * strong, hue + new - old)
    deep, paper = (c if c == "FFFFFF" else _from_lch(_to_lch(c)[0], _to_lch(c)[1] * strong, new) for c in (deep, paper))
    strongest = with_contrast(main, paper, least)
    others = [turn(c) for c in others]
    if distance(strongest, main) > 40 and contrast(main, paper) > 1.15:
        others[0] = main
    return deep, paper, strongest, *others


def distance(a, b):
    return sum((x - y) ** 2 for x, y in zip(rgb(a), rgb(b))) ** 0.5


class Theme:
    """Theme colors and fonts of one slide master."""

    def __init__(self, master):
        self.colors, self.fonts, self.map = {}, {"+mj-lt": "Calibri", "+mn-lt": "Calibri"}, dict(_MAP)
        xml = next((r.target_part.blob for r in master.part.rels.values() if r.reltype.endswith("/theme")), b"")
        text = xml.decode("utf-8", "replace")
        self.name = (re.search(r'<a:clrScheme name="([^"]*)"', text) or [None, ""])[1]
        for key in ("dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink"):
            m = re.search(rf"<a:{key}>.*?(?:srgbClr val|lastClr)=\"([0-9A-Fa-f]{{6}})\"", text, re.S)
            self.colors[key] = m[1].upper() if m else {"dk1": "000000", "lt1": "FFFFFF"}.get(key, "808080")
        for key, tag in (("+mj-lt", "majorFont"), ("+mn-lt", "minorFont")):
            m = re.search(rf"<a:{tag}>.*?<a:latin typeface=\"([^\"]+)\"", text, re.S)
            if m:
                self.fonts[key] = m[1]
        clr_map = master._element.find(qn("p:clrMap"))
        if clr_map is not None:
            self.map.update({k: v for k, v in clr_map.attrib.items()})

    @property
    def accents(self):
        return [self.colors[f"accent{i}"] for i in range(1, 7)]

    def font(self, name):
        return self.fonts.get(name, self.fonts["+mj-lt" if (name or "").startswith("+mj") else "+mn-lt"] if (name or "+").startswith("+") else name)

    def color(self, element):
        """Hex color of an <a:solidFill>-like element, None if it has none."""
        if element is None:
            return None
        node = next((c for c in element.iter() if c.tag in (qn("a:srgbClr"), qn("a:schemeClr"), qn("a:sysClr"), qn("a:prstClr"))), None)
        if node is None:
            return None
        if node.tag == qn("a:srgbClr"):
            base = node.get("val").upper()
        elif node.tag == qn("a:sysClr"):
            base = (node.get("lastClr") or "000000").upper()
        elif node.tag == qn("a:prstClr"):
            base = _PRESET.get(node.get("val"), "808080")
        else:
            name = node.get("val")
            base = self.colors.get(self.map.get(name, name), "808080")
        h, light, s = colorsys.rgb_to_hls(*(v / 255 for v in rgb(base)))
        for change in node:
            amount = int(re.sub(r"\D", "", change.get("val") or "100000") or 100000) / 100000
            kind = change.tag.rsplit("}", 1)[-1]
            if kind == "lumMod":
                light *= amount
            elif kind == "lumOff":
                light += amount
            elif kind == "shade":
                light *= amount
            elif kind == "tint":
                light = 1 - (1 - light) * amount
            elif kind == "satMod":
                s *= amount
        return to_hex(*(255 * v for v in colorsys.hls_to_rgb(h, min(max(light, 0), 1), min(max(s, 0), 1))))

    def fill(self, holder, part=None):
        """The color someone sees when looking at a filled thing: solid, average of a gradient, average of a picture."""
        if holder is None:
            return None
        for child in holder:
            if child.tag == qn("a:solidFill"):
                return self.color(child)
            if child.tag == qn("a:gradFill"):
                stops = [self.color(gs) for gs in child.iter(qn("a:gs"))]
                stops = [s for s in stops if s]
                return to_hex(*(sum(rgb(s)[i] for s in stops) / len(stops) for i in range(3))) if stops else None
            if child.tag == qn("a:blipFill") and part is not None:
                return picture_color(child, part)
        return None


def picture_color(element, part):
    from PIL import Image
    try:
        blip = next(element.iter(qn("a:blip")))
        blob = part.related_part(blip.get(qn("r:embed"))).blob
        with Image.open(io.BytesIO(blob)) as im:
            im = im.convert("RGB")
            w, h = im.size
            return to_hex(*im.crop((w // 8, h // 4, w - w // 8, h - h // 6)).resize((1, 1), Image.Resampling.BOX).getpixel((0, 0)))
    except Exception:  # noqa: BLE001 - no picture, no color
        return None


def main_colors(part, blip):
    """[(color, share)] of the vivid colors in a picture."""
    from PIL import Image
    try:
        with Image.open(io.BytesIO(part.related_part(blip.get(qn("r:embed"))).blob)) as im:
            small = im.convert("RGB").resize((60, 40)).quantize(6)
            palette, total = small.getpalette(), 2400
            found = [(to_hex(*palette[3 * i:3 * i + 3]), n / total) for n, i in small.getcolors()]
        return [(c, share) for c, share in found if saturation(c) > 0.2]
    except Exception:  # noqa: BLE001 - no picture, no colors
        return []
