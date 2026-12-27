"""The built-in designs, for when no example deck is given. Each one is drawn on real slide layouts with its own
theme colors and fonts, so the file can be changed in PowerPoint like any other template."""
import math
import random
import re
from xml.sax.saxutils import escape

from lxml import etree
from pptx import Presentation
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Inches

from . import colors as C
from .look import SMALL, TITLE, Example, Look, kind_of, ph_of, shapes_in

W, H = 13.333, 7.5

# name: heading font, text font, and color sets: deep color, paper, then six accents
DESIGNS = {
    "tide": ("Segoe UI Semibold", "Segoe UI", [
        ("0B2E3F", "FFFFFF", "0F7C90", "E8825A", "5BB8B4", "2E5E8C", "9CC5A1", "B5485D"),
        ("1B1F4B", "FFFFFF", "4453C4", "E4576E", "7FA7E8", "2BA6A0", "B0A4E3", "F08A5D"),
        ("12372A", "FFFFFF", "2B7A5B", "D9643A", "7DBB9A", "34687F", "B9CF8B", "8A5A83")]),
    "blocks": ("Franklin Gothic Medium", "Segoe UI", [
        ("16213E", "FFFFFF", "CC3A2F", "3F88C5", "44BBA4", "F4A08A", "6C5B9E", "8FA3B8"),
        ("20242C", "FFFFFF", "2F52E0", "FF6B6B", "2BB6A8", "9DB2FF", "7C4DAB", "F2A57B"),
        ("102A2A", "FFFFFF", "0B7D63", "F0725C", "3C6FB0", "9ED8C6", "B65C8F", "6F8A99")]),
    "ledger": ("Cambria", "Calibri", [
        ("1F2A37", "FFFFFF", "8C2F39", "3D5A80", "6B8F71", "98A9BC", "A9705A", "5B4B6E"),
        ("22333B", "FFFFFF", "2C5E73", "A5483B", "7C9A92", "C08A6B", "4E5D8A", "9AA7B0")]),
    "signal": ("Bahnschrift", "Segoe UI", [
        ("0E1626", "0E1626", "37C8E6", "FF7A90", "8F7BFF", "62E3A7", "5B8DEF", "C4CCD8"),
        ("0F1A18", "0F1A18", "35D6A0", "FF8A5B", "4DB2FF", "B58CFF", "8FE3C0", "C7D3CF")]),
    "meadow": ("Trebuchet MS", "Trebuchet MS", [
        ("1F3D2B", "F1F6F0", "2F855A", "E27A52", "8BC6A0", "2F7C98", "A06CA8", "B5CC8A"),
        ("27315C", "F3F5FB", "5267C9", "E8707F", "9DB4F0", "2C9C94", "B78BD0", "F0A98A")]),
    "ember": ("Palatino Linotype", "Segoe UI", [
        ("3B1730", "FFFFFF", "C8344E", "F0825F", "7A3E8E", "2F7F86", "D98CA0", "6A5A78"),
        ("33202A", "FFFFFF", "B5482F", "3E7C8C", "D98E73", "7C5A86", "8C9A5B", "A99A93")]),
}
MOODS = {"calm": "tide", "bold": "blocks", "formal": "ledger", "technical": "signal", "fresh": "meadow", "warm": "ember"}


def split(design: str) -> tuple:
    """'tide#1F4E79' -> ('tide', '1F4E79'). Both parts may be missing."""
    name, _, color = design.partition("#")
    return name if name in DESIGNS else "", color.upper() if re.fullmatch(r"[0-9A-Fa-f]{6}", color) else ""


def choose(design: str = "", mood: str = "", seed: str = "") -> tuple:
    """(design, color set, own main color). The same report always gets the same one."""
    design, color = split(design)
    n = sum((i + 1) * b for i, b in enumerate(seed.encode("utf-8")))
    name = design if design in DESIGNS else MOODS.get(mood) or list(DESIGNS)[n % len(DESIGNS)]
    return name, n // 7 % len(DESIGNS[name][2]), color


def palette(name: str, variant: int = 0, color: str = "") -> tuple:
    sets = DESIGNS[name][2]
    colors = sets[variant % len(sets)]
    return C.around(colors, color, 4.5 if name in ("signal", "blocks") else 3.6) if color else colors      # one is dark, one writes titles on it


# ── drawing ──────────────────────────────────────────────────────────────────────────────────────
def _emu(v):
    return int(round(v * 914400))


def _fill(color):
    if color is None:
        return "<a:noFill/>"
    tag = f'<a:srgbClr val="{color}"/>' if re.fullmatch(r"[0-9A-F]{6}", color) else f'<a:schemeClr val="{color}"/>'
    return f"<a:solidFill>{tag}</a:solidFill>"


def _shape(x, y, w, h, geometry, color, line=None, width=0.75):
    ln = f'<a:ln w="{int(width * 12700)}">{_fill(line)}</a:ln>' if line else "<a:ln><a:noFill/></a:ln>"
    return parse_xml(
        f'<p:sp {nsdecls("p", "a")}><p:nvSpPr><p:cNvPr id="900" name="Decoration"/><p:cNvSpPr/><p:nvPr userDrawn="1"/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{_emu(x)}" y="{_emu(y)}"/><a:ext cx="{_emu(w)}" cy="{_emu(h)}"/></a:xfrm>{geometry}{_fill(color)}{ln}</p:spPr>'
        f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>')


def rect(x, y, w, h, color, kind="rect", **more):
    return _shape(x, y, w, h, f'<a:prstGeom prst="{kind}"><a:avLst/></a:prstGeom>', color, **more)


def circle(cx, cy, r, color, **more):
    return rect(cx - r, cy - r, 2 * r, 2 * r, color, "ellipse", **more)


def path(points, color, curved=False):
    """A free shape from points in inches, straight or as a smooth closed curve."""
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    x, y, w, h = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
    pt = lambda px, py: f'<a:pt x="{_emu(px - x)}" y="{_emu(py - y)}"/>'                                       # noqa: E731
    out, n = [f"<a:moveTo>{pt(*points[0])}</a:moveTo>"], len(points)
    for i in range(n):
        a, b, before, after = points[i], points[(i + 1) % n], points[i - 1], points[(i + 2) % n]
        if curved:
            c1 = a[0] + (b[0] - before[0]) / 6, a[1] + (b[1] - before[1]) / 6
            c2 = b[0] - (after[0] - a[0]) / 6, b[1] - (after[1] - a[1]) / 6
            out.append(f"<a:cubicBezTo>{pt(*c1)}{pt(*c2)}{pt(*b)}</a:cubicBezTo>")
        else:
            out.append(f"<a:lnTo>{pt(*b)}</a:lnTo>")
    return _shape(x, y, w, h, f'<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/><a:rect l="0" t="0" r="r" b="b"/><a:pathLst>'
                              f'<a:path w="{_emu(w)}" h="{_emu(h)}">{"".join(out)}<a:close/></a:path></a:pathLst></a:custGeom>', color)


def blob(cx, cy, r, color, seed):
    rnd = random.Random(seed)
    return path([(cx + r * rnd.uniform(0.78, 1.18) * math.cos(a), cy + r * rnd.uniform(0.78, 1.12) * math.sin(a))
                 for a in (2 * math.pi * i / 7 for i in range(7))], color, curved=True)


def quarter(x, y, size, corner, color):
    """A quarter circle that fills a square tile. corner: where its center is (tl, tr, bl, br)."""
    cx, cy = x + (size if corner[1] == "r" else 0), y + (size if corner[0] == "b" else 0)
    sx, sy = (-1 if corner[1] == "r" else 1), (-1 if corner[0] == "b" else 1)
    arc = [(cx + sx * size * math.cos(t), cy + sy * size * math.sin(t)) for t in (math.pi / 2 * i / 14 for i in range(15))]
    return path([(cx, cy), *arc], color)


# ── the designs: what is drawn, and where the title goes ─────────────────────────────────────────
def _tide(p, deep):
    cover = [circle(12.5, 7.7, r, C.mix(p["accent1"], deep, share)) for r, share in ((6.3, 0.78), (4.8, 0.52), (3.3, 0.22))] + [circle(12.5, 7.7, 1.75, "accent2")]
    plain = [quarter(12.433, 6.6, 0.9, "br", "accent1")]
    return cover, plain, dict(title=(0.85, 1.7, 7.3, 2.6), sub=(0.85, 4.5, 6.6, 1.2), number=(12.62, 6.85, 0.6, 0.5), number_color="bg1", cards="panel", rounded=True)


def _blocks(p, deep):
    s, x0, cover = 1.875, 13.333 - 3 * 1.875, []
    tiles = [("tl", "tx2", None), ("br", "accent2", "accent3"), (None, None, "accent4"), (None, None, "tx2"), ("bl", "bg1", None), ("tr", "accent3", "accent2"),
             ("br", "accent4", "tx2"), ("o", "accent2", None), ("tl", "bg1", "accent3"), ("tr", "accent3", None), ("bl", "tx2", "accent2"), ("o", "bg1", "tx2")]
    for i, (form, color, back) in enumerate(tiles):
        x, y = x0 + i % 3 * s, i // 3 * s
        if back:
            cover.append(rect(x, y, s, s, back))
        if form == "o":
            cover.append(circle(x + s / 2, y + s / 2, s * 0.33, color))
        elif form:
            cover.append(quarter(x, y, s, form, color))
    # A bright color of the user's choice, like yellow, is too light for charts, so it is the second accent. Here it still fills the side, with dark titles.
    side, other = ("accent2", "accent1") if p.get("bright") else ("accent1", "accent2")
    ink = "bg1" if C.contrast("FFFFFF", p[side]) >= 3.5 else "tx1"
    plain = [rect(0, 0, 3.75, H, side), quarter(0, H - 1.875, 1.875, "bl", "tx2"), rect(1.875, H - 1.875, 1.875, 1.875, other), quarter(1.875, H - 1.875, 1.875, "tr", side)]
    return cover, plain, dict(title=(0.75, 1.5, 6.3, 3.0), title_color=ink, sub=(0.75, 4.7, 6.0, 1.2), sub_color=ink, heading=(0.45, 0.6, 2.95, 4.6), heading_color=ink, heading_size=26,
                              area=(4.35, 0.75, 8.3, 5.95), cards="line", cover_paper=side)


def _ledger(p, deep):
    cover = [rect(8.9, 0, W - 8.9, H, "tx2")]
    for i in range(23):
        t = i / 22
        cover.append(rect(8.9 + 0.55 * math.sin(math.pi * t) ** 2 * 3.2, 0.9 + 5.7 * t, W - 8.9 - 0.7 - 0.55 * math.sin(math.pi * t) ** 2 * 3.2, 0.022, C.mix("FFFFFF", deep, 0.62 - 0.4 * math.sin(math.pi * t))))
    cover.append(rect(0.85, 1.2, 0.42, 0.42, "accent1"))
    return cover, [], dict(title=(0.85, 1.9, 7.4, 2.7), title_color="tx2", sub=(0.85, 4.8, 7.0, 1.1), sub_color="tx1", cards="line", cover_paper="bg1", heading_size=33)


def _signal(p, deep):
    cover = []
    for row in range(17):
        for col in range(15):
            x, y = 7.55 + col * 0.42, 0.42 + row * 0.42
            wave = math.sin(col * 0.52 + row * 0.33) + math.cos(row * 0.47 - col * 0.18)
            r = 0.022 + 0.052 * max(0, wave) * min(1, col / 6)
            cover.append(circle(x, y, r, "accent2" if wave > 1.55 and col > 5 else "accent1" if wave > 0.2 else C.mix(p["accent1"], deep, 0.68)))
    plain = [circle(12.05 + i * 0.2, 0.42, 0.045, c) for i, c in enumerate(("accent1", "accent2", "accent3", "accent4"))]
    return cover, plain, dict(title=(0.85, 1.9, 6.5, 2.8), sub=(0.85, 4.85, 6.3, 1.1), cards="panel", dark=True)


def _meadow(p, deep):
    cover = [blob(11.6, 5.2, 3.7, C.mix(p["accent3"], p["bg1"], 0.35), 3), blob(12.6, 6.5, 2.8, "accent1", 8), blob(9.5, 6.95, 1.35, "accent2", 5), blob(11.9, 1.1, 0.75, "accent4", 2)]
    plain = [blob(13.05, 0.1, 0.95, C.mix(p["accent3"], p["bg1"], 0.35), 3), blob(12.55, 0.02, 0.36, "accent2", 5)]
    return cover, plain, dict(title=(0.85, 1.6, 7.2, 2.7), title_color="tx2", sub=(0.85, 4.5, 6.6, 1.1), sub_color="tx1", heading=(0.75, 0.45, 11.0, 1.05), cards="paper", rounded=True, cover_paper="bg1")


def _ember(p, deep):
    cover = [path([(7.6, 0), (W, 0), (W, 5.4)], C.mix(p["accent3"], deep, 0.35)), path([(9.7, 0), (W, 0), (W, 7.5), (11.2, 7.5)], C.mix(p["accent1"], deep, 0.12)),
             path([(W, 1.6), (W, 7.5), (8.3, 7.5)], "accent2"), path([(W, 4.7), (W, 7.5), (10.9, 7.5)], C.mix(p["accent2"], "FFFFFF", 0.45))]
    plain = [path([(W, 6.35), (W, 7.5), (11.75, 7.5)], "accent2"), path([(W, 6.95), (W, 7.5), (12.6, 7.5)], "accent1")]
    return cover, plain, dict(title=(0.85, 1.7, 7.0, 2.7), sub=(0.85, 4.6, 6.6, 1.1), cards="panel", number=(11.0, 6.9, 0.7, 0.35))


_DRAW = {"tide": _tide, "blocks": _blocks, "ledger": _ledger, "signal": _signal, "meadow": _meadow, "ember": _ember}


# ── the file ─────────────────────────────────────────────────────────────────────────────────────
def _theme(prs, name, fonts, colors, dark):
    deep, paper, *accents = colors
    light = "FFFFFF"
    values = {"dk1": paper if dark else "1C2430", "lt1": light if dark else paper, "dk2": C.mix(deep, "FFFFFF", 0.1) if dark else deep,
              "lt2": "D6DEE8" if dark else C.mix(paper, accents[0], 0.1), **{f"accent{i}": a for i, a in enumerate(accents, 1)},
              "hlink": accents[0], "folHlink": accents[2]}
    for rel in prs.slide_master.part.rels.values():
        if rel.reltype.endswith("/theme"):
            xml = rel.target_part.blob.decode("utf-8")
            for key, value in values.items():
                xml = re.sub(rf"(<a:{key}>).*?(</a:{key}>)", rf'\g<1><a:srgbClr val="{value}"/>\g<2>', xml, flags=re.S)
            for tag, font in zip(("majorFont", "minorFont"), fonts):
                xml = re.sub(rf'(<a:{tag}>\s*<a:latin typeface=")[^"]*', rf"\g<1>{escape(font)}", xml)
            xml = re.sub(r'(<a:theme [^>]*name=")[^"]*', rf"\g<1>Klade {name.title()}", xml)
            xml = re.sub(r'(<a:(?:clrScheme|fontScheme) name=")[^"]*', rf"\g<1>Klade {name.title()}", xml)
            rel.target_part._blob = xml.encode("utf-8")
    if dark:
        prs.slide_master._element.find(qn("p:clrMap")).attrib.update({"bg1": "dk1", "tx1": "lt1", "bg2": "dk2", "tx2": "lt2"})
    m = {"bg1": "dk1", "tx1": "lt1", "bg2": "dk2", "tx2": "lt2"} if dark else {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
    return {**values, **{k: values[v] for k, v in m.items()}}


def _level(n, size, color, bold=False, align="l", bullet=False, font="+mn-lt", gap=0):
    indent = f'marL="{_emu(0.28 + 0.3 * (n - 1))}" indent="{-_emu(0.28)}"' if bullet else 'marL="0" indent="0"'
    mark = f'<a:buClr>{_scheme("accent1")}</a:buClr><a:buFont typeface="Arial"/><a:buChar char="{"•" if n == 1 else "–"}"/>' if bullet else "<a:buNone/>"
    return (f'<a:lvl{n}pPr {indent} algn="{align}"><a:lnSpc><a:spcPct val="{95000 if font == "+mj-lt" else 100000}"/></a:lnSpc><a:spcBef><a:spcPts val="{int(gap * 100)}"/></a:spcBef>{mark}'
            f'<a:defRPr sz="{int(size * 100)}" b="{int(bold)}">{_fill(color)}<a:latin typeface="{font}"/></a:defRPr></a:lvl{n}pPr>')


def _scheme(color):
    return f'<a:srgbClr val="{color}"/>' if re.fullmatch(r"[0-9A-F]{6}", color) else f'<a:schemeClr val="{color}"/>'


def _set(sp, box, levels, anchor="t"):
    """Gives a layout placeholder its place and its text style."""
    x, y, w, h = map(_emu, box)
    pr = sp.find(qn("p:spPr"))
    for child in list(pr):
        pr.remove(child)
    pr.append(parse_xml(f'<a:xfrm {nsdecls("a")}><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'))
    body = sp.find(qn("p:txBody"))
    old = body.find(qn("a:bodyPr"))
    body.replace(old, parse_xml(f'<a:bodyPr {nsdecls("a")} lIns="0" tIns="0" rIns="0" bIns="0" anchor="{anchor}"><a:normAutofit/></a:bodyPr>'))
    style = body.find(qn("a:lstStyle"))
    body.replace(style, parse_xml(f'<a:lstStyle {nsdecls("a")}>{"".join(levels)}</a:lstStyle>'))


def make_design(name: str, variant: int = 0, color: str = "", heading: str = "", text: str = "") -> tuple:
    """(empty presentation, its Look)"""
    own_heading, own_text, _ = DESIGNS[name]
    heading, text = heading or own_heading, text or own_text
    colors = palette(name, variant, color)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    dark = name == "signal"
    p = _theme(prs, name, (heading, text), colors, dark)
    p["bright"] = bool(color) and colors[3] == color       # see colors.around
    cover, plain, spec = _DRAW[name](p, colors[0])

    keep = {0: "Title", 1: "Title and text", 2: "Section", 5: "Title only"}
    layouts = list(prs.slide_layouts)
    for i, lo in enumerate(layouts):
        if i in keep:
            lo.name = keep[i]
        else:
            prs.slide_layouts.remove(lo)
    title, content, section, only = (layouts[i] for i in keep)

    area = spec.get("area", (0.75, 1.75, 11.83, 5.0))
    head = spec.get("heading", (0.75, 0.5, 11.2 if name == "signal" else 11.83, 1.0))
    number = spec.get("number", (12.0, 6.95, 0.6, 0.3))
    on_cover = spec.get("cover_paper", "bg1" if dark else "tx2")
    light = "tx1" if dark else "bg1"
    head_style = [_level(1, spec.get("heading_size", 32), spec.get("heading_color", "tx1" if dark else "tx2"), font="+mj-lt", bold=name == "ember")]
    body_style = [_level(1, 20, "tx1", bullet=True, gap=10), _level(2, 17, "tx1", bullet=True, gap=5), _level(3, 15, "tx1", bullet=True, gap=4), _level(4, 14, "tx1", bullet=True, gap=4)]
    small = [_level(1, 11, spec.get("number_color", C.mix(p["tx1"], p["bg1"], 0.4)), align="r" if name != "tide" else "ctr")]

    for lo in (title, content, section, only):
        tree, big = lo._element.cSld.spTree, lo in (title, section)
        for sp in shapes_in(tree):
            kind = kind_of(sp)
            if kind in TITLE and big:
                _set(sp, spec["title"], [_level(1, 46 if lo is title else 40, spec.get("title_color", light), font="+mj-lt", bold=name == "ember")], "b")
            elif kind in TITLE:
                _set(sp, head, head_style, "t" if name == "blocks" else "ctr")
            elif big and (kind == "subTitle" or kind in ("body", "obj")):
                _set(sp, spec["sub"], [_level(1, 21, spec.get("sub_color", light))])
            elif kind in ("body", "obj"):
                _set(sp, area, body_style)
            elif kind == "sldNum" and not big:
                _set(sp, number, small, "ctr")
            elif kind in SMALL:
                tree.remove(sp)
        for i, sp in enumerate(cover if big else plain):
            sp = parse_xml(etree.tostring(sp))
            tree.insert(2 + i, sp)
        for i, el in enumerate(tree.iter(qn("p:cNvPr")), 1):
            el.set("id", str(i))
        if big:
            lo.background.fill.solid()
            fill = lo._element.cSld.find(f"{qn('p:bg')}/{qn('p:bgPr')}/{qn('a:solidFill')}")
            for c in list(fill):
                fill.remove(c)
            fill.append(parse_xml(f'<a:schemeClr {nsdecls("a")} val="{on_cover}"/>'))
    for sp in shapes_in(prs.slide_master._element.cSld.spTree):       # the master holds the defaults for new layouts
        kind = kind_of(sp)
        if kind in TITLE:
            _set(sp, head, head_style, "ctr")
        elif kind == "body":
            _set(sp, area, body_style)

    ex = Example(prs)
    frames = {k: ex.from_layout(lo, cover=k in ("title", "section")) for k, lo in (("title", title), ("content", content), ("section", section), ("only", only))}
    for k in ("content", "only"):
        frames[k].area = tuple(map(_emu, area))
    frames["title"].paper = frames["section"].paper = p[on_cover]
    frames["content"].number = frames["only"].number = next(s for s in shapes_in(content._element.cSld.spTree) if ph_of(s) is not None and kind_of(s) == "sldNum")
    accents = [p[f"accent{i}"] for i in range(1, 7)]
    paper = p["bg1"]
    look = Look((prs.slide_width, prs.slide_height), frames["title"], frames["content"], frames["section"], accents, p["tx1"],
                C.readable(C.mix(p["tx1"], paper, 0.4), paper), "FFFFFF" if spec["cards"] == "paper" else C.mix(paper, "FFFFFF" if dark else accents[0], 0.08),
                heading=frames["content"].title.text, own=True, cards="panel" if spec["cards"] == "paper" else spec["cards"], rounded=spec.get("rounded", False))
    look.only = frames["only"]
    return prs, look
