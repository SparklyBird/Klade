"""What a presentation looks like: where titles and text stand, how they are set, what is drawn behind them.

A Look comes from an example deck (this file) or from one of the built-in designs (designs.py). The builder
treats both the same way.

Many decks are not built on layouts at all: every slide is blank and everything is drawn on it by hand. So the
example's own slides are read, not only its masters. The most typical slide is taken as the pattern. Its title and
text boxes are copied with their formatting, together with everything that repeats from slide to slide.
"""
from __future__ import annotations

import copy
import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Optional

from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn

from . import colors as C

IN = 914400
TITLE, BODY, SUB, SMALL = ("title", "ctrTitle"), ("body", "obj", None), ("subTitle",), ("dt", "ftr", "sldNum")
STOCK_ACCENTS = {"4F81BD", "4472C4", "5B9BD5", "156082", "18A303"}   # Office and LibreOffice themes nobody chose


@dataclass
class Text:
    font: str = "Calibri"
    size: float = 18
    color: str = "000000"
    bold: bool = False
    italic: bool = False
    align: str = "l"
    spacing: float = 1.0          # line spacing
    bullet: bool = False
    gap: bool = True              # there is space between paragraphs
    insets: tuple = (91440, 45720, 91440, 45720)
    space: float = 0              # that space in points
    forced: bool = False          # the color differs from what the deck itself would give
    chosen: bool = False          # the font was chosen by hand
    was: float = 0                # the look's own size, when another one was chosen by hand

    @property
    def exact(self) -> bool:
        return self.was > 0


@dataclass
class Slot:
    """A place for text."""
    box: tuple                    # x, y, width, height
    text: Text
    proto: object = None          # the example's own text shape, to be copied with its formatting
    idx: Optional[int] = None     # or a placeholder of the layout
    moved: bool = False           # it no longer stands where the example has it


@dataclass
class Frame:
    """One kind of slide."""
    layout: object
    title: Optional[Slot] = None
    body: Optional[Slot] = None
    sub: Optional[Slot] = None
    area: tuple = (0, 0, 0, 0)    # free space for content
    paper: str = "FFFFFF"         # the color behind the content
    decor: list = field(default_factory=list)      # (element, part it came from)
    background: object = None     # (element, part)
    number: object = None         # the layout's slide number, to be repeated on the slide
    holder: Optional[tuple] = None                 # the colored band or panel the title stands on
    title_paper: str = ""                          # and its color


@dataclass
class Look:
    size: tuple
    title: Frame
    content: Frame
    section: Frame
    accents: list
    ink: str
    muted: str
    panel: str
    heading: Text = None          # for headings the app draws itself
    own: bool = False             # one of the built-in designs
    cards: str = "panel"          # panel | line
    rounded: bool = False
    only: Frame = None            # title only, for slides the app composes itself

    def facts(self) -> dict:
        """What the window shows about it."""
        body = self.content.body.text if self.content.body else self.heading
        return {"accents": [f"#{c}" for c in self.accents], "paper": f"#{self.content.paper}", "major": self.heading.font, "minor": body.font,
                "headingSize": round(self.heading.size, 1), "headingBold": self.heading.bold, "headingItalic": self.heading.italic,
                "bodySize": round(body.size, 1) if self.content.body else None}

    def set_text(self, title, text, single=False):
        """Puts chosen formats (models.Format) in place of the look's own. single: they are meant for this slide alone,
        so a cover takes the size as well. Otherwise its title only never gets smaller than the rest."""
        def change(slot, want, sized):
            if slot is None:
                return None
            t = slot.text
            size = want.size if sized else max(want.size, t.size) if want.size and want is title and want.size > t.size else None
            return replace(slot, text=replace(t, font=want.font or t.font, chosen=bool(want.font) or t.chosen, size=size or t.size, was=t.was or t.size if size else t.was,
                                              bold=t.bold if want.bold is None else want.bold, italic=t.italic if want.italic is None else want.italic))

        for frame in filter(None, (self.title, self.content, self.section, self.only)):
            inside = single or frame is self.content or frame is self.only
            frame.title, frame.body, frame.sub = change(frame.title, title, inside), change(frame.body, text, inside), change(frame.sub, text, single)
        self.heading = replace(self.heading, font=title.font or self.heading.font)

    def copy(self):
        """For a slide with formats of its own."""
        new = replace(self)
        for name in ("title", "content", "section", "only"):
            if getattr(self, name) is not None:
                setattr(new, name, replace(getattr(self, name)))
        return new


# ── geometry ─────────────────────────────────────────────────────────────────────────────────────
def own_box(sp):
    xfrm = sp.find(qn("p:spPr") + "/" + qn("a:xfrm"))
    if xfrm is None:
        xfrm = sp.find(qn("p:grpSpPr") + "/" + qn("a:xfrm"))
    if xfrm is None:
        xfrm = sp.find(qn("p:xfrm"))
    if xfrm is None or xfrm.find(qn("a:off")) is None:
        return None
    off, ext = xfrm.find(qn("a:off")), xfrm.find(qn("a:ext"))
    return int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy"))


def ph_of(sp):
    return sp.find(".//" + qn("p:nvPr") + "/" + qn("p:ph")) if sp.tag == qn("p:sp") or sp.tag == qn("p:pic") else None


def kind_of(sp):
    """Placeholder type: 'title', 'body', ... '' when it is no placeholder. A type-less placeholder is an object."""
    ph = ph_of(sp)
    return "" if ph is None else ph.get("type", "obj")


def area_of(box):
    return max(box[2], 0) * max(box[3], 0)


def overlap(a, b):
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0


def shapes_in(tree):
    return [e for e in tree if e.tag in (qn("p:sp"), qn("p:pic"), qn("p:grpSp"), qn("p:cxnSp"), qn("p:graphicFrame"))]


def first(*lists):
    return next((x for found in lists for x in found), None)


def text_in(sp):
    return " ".join("".join(t.text or "" for t in p.iter(qn("a:t"))) for p in sp.iter(qn("a:p"))).strip()


# ── how a text is set ────────────────────────────────────────────────────────────────────────────
class Reader:
    """Follows PowerPoint's inheritance: run, shape, layout, master, defaults."""

    def __init__(self, prs):
        self.prs, self.themes = prs, {}
        self.W, self.H = prs.slide_width, prs.slide_height

    def theme(self, master):
        key = master.part.partname
        if key not in self.themes:
            self.themes[key] = C.Theme(master)
        return self.themes[key]

    def parents(self, sp, layout):
        """The same placeholder on the layout and on the master."""
        ph = ph_of(sp)
        if ph is None:
            return []
        kind, idx, found = kind_of(sp), ph.get("idx"), []
        trees = [layout._element.cSld.spTree] if layout._element.cSld.spTree is not sp.getparent() else []
        for tree in trees:
            same = [s for s in shapes_in(tree) if ph_of(s) is not None]
            hit = first([s for s in same if idx is not None and ph_of(s).get("idx") == idx],
                        [s for s in same if kind_of(s) == kind or kind in TITLE and kind_of(s) in TITLE])
            if hit is not None:
                found.append(hit)
                kind = kind_of(hit)
        group = TITLE if kind in TITLE else SMALL if kind in SMALL else ("body", "obj")
        for s in shapes_in(layout.slide_master._element.cSld.spTree):
            if (kind_of(s) == kind) if group is SMALL else kind_of(s) in group:
                found.append(s)
                break
        return found

    def box(self, sp, layout):
        return own_box(sp) or next((b for b in map(own_box, self.parents(sp, layout)) if b), None)

    def text(self, sp, layout, level=0) -> Text:
        theme, chain = self.theme(layout.slide_master), []
        body = sp.find(qn("p:txBody"))
        paragraph = None
        if body is not None:
            ps = body.findall(qn("a:p"))
            paragraph = next((p for p in ps if int((p.find(qn("a:pPr")).get("lvl") if p.find(qn("a:pPr")) is not None else 0) or 0) == level
                              and p.find(".//" + qn("a:t")) is not None), ps[0] if ps else None)
        paras, runs = [], []
        if paragraph is not None:
            paras.append(paragraph.find(qn("a:pPr")))
            runs.append(next((r.find(qn("a:rPr")) for r in paragraph if r.tag in (qn("a:r"), qn("a:fld"))), paragraph.find(qn("a:endParaRPr"))))
        parents = self.parents(sp, layout)
        tag = qn(f"a:lvl{level + 1}pPr")
        for s in [sp, *parents]:
            chain.append(s.find(f"{qn('p:txBody')}/{qn('a:lstStyle')}/{tag}"))
        styles = layout.slide_master._element.find(qn("p:txStyles"))
        if styles is not None and ph_of(sp) is not None:
            kind = kind_of(parents[0] if parents else sp)
            name = "p:titleStyle" if kind in TITLE else "p:otherStyle" if kind in SMALL else "p:bodyStyle"
            chain.append(styles.find(f"{qn(name)}/{tag}"))
        default = self.prs.part._element.find(f"{qn('p:defaultTextStyle')}/{tag}")
        if default is not None:
            chain.append(default)
        paras += chain
        runs += [c.find(qn("a:defRPr")) if c is not None else None for c in chain]
        paras, runs = [p for p in paras if p is not None], [r for r in runs if r is not None]

        def attr(nodes, name, fallback=None):
            return next((n.get(name) for n in nodes if n.get(name) is not None), fallback)

        size = int(attr(runs, "sz", 1800)) / 100
        latin = next((r.find(qn("a:latin")).get("typeface") for r in runs if r.find(qn("a:latin")) is not None), "+mn-lt")
        color = next((c for c in (theme.fill(r) for r in runs) if c), None) \
            or self._style_color(sp, theme) or theme.colors[theme.map.get("tx1", "dk1")]
        spacing = 1.0
        for p in paras:
            ln = p.find(qn("a:lnSpc") + "/" + qn("a:spcPct"))
            if ln is not None:
                spacing = int(re.sub(r"\D", "", ln.get("val")) or 100000) / 100000
                break
        bullet = False
        for p in paras:
            if p.find(qn("a:buNone")) is not None:
                break
            if any(p.find(qn(t)) is not None for t in ("a:buChar", "a:buAutoNum", "a:buBlip")):
                bullet = True
                break
        spaces = [v for p in paras for v in p.iterfind(".//" + qn("a:spcPts")) if v.getparent().tag != qn("a:lnSpc")] \
            + [v for p in paras for tag in ("a:spcBef", "a:spcAft") for v in p.iterfind(f"{qn(tag)}/{qn('a:spcPct')}")]
        gap = any(int(re.sub(r"\D", "", v.get("val") or "0") or 0) > 0 for v in spaces)
        space = 0.0
        for tag in ("a:spcBef", "a:spcAft"):
            v = next((v for p in paras for v in p.iterfind(f"{qn(tag)}/*")), None)
            if v is not None:
                amount = int(re.sub(r"\D", "", v.get("val") or "0") or 0)
                space += amount / 100 if v.tag == qn("a:spcPts") else amount / 100000 * size * 1.2
        frames = [f for f in (s.find(f"{qn('p:txBody')}/{qn('a:bodyPr')}") for s in [sp, *parents]) if f is not None]
        insets = tuple(int(attr(frames, k, d)) for k, d in (("lIns", 91440), ("tIns", 45720), ("rIns", 91440), ("bIns", 45720)))
        fit = next((f.find(qn("a:normAutofit")) for f in frames[:1] if f.find(qn("a:normAutofit")) is not None), None)
        if fit is not None and fit.get("fontScale"):
            size *= int(re.sub(r"\D", "", fit.get("fontScale"))) / 100000
        return Text(theme.font(latin), size, color, attr(runs, "b", "0") in ("1", "true"), attr(runs, "i", "0") in ("1", "true"), attr(paras, "algn", "l"), spacing, bullet, gap, insets, space)

    @staticmethod
    def _style_color(sp, theme):
        ref = sp.find(qn("p:style") + "/" + qn("a:fontRef"))
        return theme.color(ref) if ref is not None else None

    # ── what is behind the text ──────────────────────────────────────────────────────────────────
    def background(self, slide_el, layout, part=None):
        """The color of the slide itself."""
        theme = self.theme(layout.slide_master)
        for el, owner in ((slide_el, part), (layout._element, layout.part), (layout.slide_master._element, layout.slide_master.part)):
            bg = el.find(f"{qn('p:cSld')}/{qn('p:bg')}") if el is not None else None
            if bg is None:
                continue
            color = theme.fill(bg.find(qn("p:bgPr")), owner) or theme.color(bg.find(qn("p:bgRef")))
            if color:
                return color
        return theme.colors[theme.map.get("bg1", "lt1")]

    def paper(self, frame_elements, layout, box, base) -> tuple:
        """The color right behind a box: the slide's own, unless something filled lies between. And the box of that thing."""
        theme, color, holder = self.theme(layout.slide_master), base, None
        layers = []
        if layout._element.get("showMasterSp") != "0":
            layers += [(s, layout.slide_master.part) for s in shapes_in(layout.slide_master._element.cSld.spTree)]
        layers += [(s, layout.part) for s in shapes_in(layout._element.cSld.spTree)]
        for sp, part in layers + frame_elements:
            if ph_of(sp) is not None and sp.tag != qn("p:pic"):
                continue
            b = own_box(sp)
            if not b or overlap(b, box) < 0.8 * area_of(box):
                continue
            before = color
            if sp.tag == qn("p:pic"):
                color = C.picture_color(sp, part) or color
            elif sp.tag == qn("p:sp"):
                alpha = sp.find(f"{qn('p:spPr')}/{qn('a:solidFill')}//{qn('a:alpha')}")
                if alpha is None or int(alpha.get("val", "100000")) >= 60000:
                    color = theme.fill(sp.find(qn("p:spPr")), part) or color
            holder = b if color != before else holder
        return color, holder


# ── the example deck ─────────────────────────────────────────────────────────────────────────────
class Example:
    def __init__(self, prs, follow: str = ""):
        self.prs, self.r, self.follow = prs, Reader(prs), follow
        self.W, self.H = prs.slide_width, prs.slide_height
        self.slides = [s for s in prs.slides if s._element.get("show") != "0"] or list(prs.slides)
        self.layouts = [lo for m in prs.slide_masters for lo in m.slide_layouts]

    def split(self):
        """(cover, content slides)"""
        slides = self.slides
        return (slides[0], slides[1:]) if slides and (len(slides) > 1 or self.is_cover(slides[0])) else (None, slides)

    def number(self, slide) -> int:
        return next(i for i, s in enumerate(self.prs.slides, 1) if s.slide_id == slide.slide_id)

    def kinds(self) -> list:
        """[(slide number, slide, its group)] when the content slides of the example do not look alike, otherwise []."""
        groups = self.groups(self.split()[1])
        total = sum(map(len, groups))
        if len(groups) < 2 or max(map(len, groups)) >= 0.6 * total:
            return []
        return sorted((self.number(s), s, g) for g in groups for s in [max(g, key=self.usable)])[:12]

    def looks(self) -> list:
        """One look, or with follow="mix" every look of the example."""
        kinds = self.kinds()
        if self.follow == "mix" and kinds:
            return [self.look(s, g, turn=True) for _, s, g in kinds]
        chosen = next(((s, g) for n, s, g in kinds if str(n) == self.follow), None)
        return [self.look(*chosen) if chosen else self.look()]

    def look(self, pattern=None, group=None, turn=False) -> Look:
        """turn: one of several looks in one deck. They share the title slide of the example."""
        cover, rest = self.split()
        if pattern is None:
            pattern, group = self.typical(rest)
        divider = next((s for s in rest if self.type_of(s.slide_layout) == "secHead" and self.find_title(s) is not None), None)
        content = self.from_slide(pattern, group) if pattern else self.from_layout(self.pick("content", cover))
        if content.title is None:                    # a deck of pictures: at least the layout knows where a title goes
            fallback = self.from_layout(self.pick("content", pattern or cover))
            content.title = content.title or fallback.title
        title = self.from_slide(cover, [cover], cover=True) if cover else self.from_layout(self.pick("title", pattern), cover=True)
        accents = self.accents(content.paper, group if self.kinds() else self.slides, content.title.text.color if content.title else "")
        if cover is None and pattern is not None and content.title is not None and content.title.idx is None:
            title = self.plain_cover(content, accents[0])
        elif cover is not None and not turn and self.kinds() and content.title is not None and not self.goes_with(title, content, accents):
            title = self.own_cover(content, accents[0])         # the first slide belongs to another look
        section = self.from_slide(divider, [divider], cover=True) if divider else None
        if section is None:
            lo = self.pick("section")
            if cover is None and pattern is None and self.type_of(lo) == "secHead":
                section = self.from_layout(lo, cover=True)
            else:                                    # decks without a divider: like the title slide
                section = Frame(title.layout, title.title, None, None, title.area, title.paper, title.decor, title.background)
        text = content.body.text if content.body else Text(content.title.text.font, 18, content.title.text.color) if content.title else Text(size=18)
        ink = C.readable(text.color, content.paper)
        dark = C.luminance(content.paper) < 0.2
        return Look((self.W, self.H), title, content, section, accents, ink, C.readable(C.mix(ink, content.paper, 0.35), content.paper),
                    C.mix(content.paper, "FFFFFF" if dark else accents[0], 0.09), heading=content.title.text if content.title else text)

    def plain_cover(self, content, color) -> Frame:
        """The example has no title slide and no layouts worth using: a plain colored one in its fonts."""
        W, H, t = self.W, self.H, content.title.text
        ink = C.readable("FFFFFF", color)
        big = Text(t.font, max(40, 1.35 * t.size), ink, t.bold)
        small = Text(content.body.text.font if content.body else t.font, 20, C.mix(ink, color, 0.15))
        fill = parse_xml(f'<p:bg {nsdecls("p", "a")}><p:bgPr><a:solidFill><a:srgbClr val="{color}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>')
        return Frame(content.layout, Slot((int(0.08 * W), int(0.3 * H), int(0.8 * W), int(0.28 * H)), big),
                     sub=Slot((int(0.08 * W), int(0.62 * H), int(0.8 * W), int(0.12 * H)), small), paper=color, background=(fill, None))

    def goes_with(self, cover: Frame, content: Frame, accents: list) -> bool:
        """The colors of the title slide turn up again on the slide to follow."""
        def fills(frame):
            return [c for c in (self.r.theme(frame.layout.slide_master).fill(sp.find(qn("p:spPr")), part) for sp, part in frame.decor if sp.find(qn("p:spPr")) is not None) if c]
        mine = [cover.paper] if C.saturation(cover.paper) > 0.15 else [c for c in fills(cover) if C.saturation(c) > 0.15]
        known = [content.paper, content.title_paper or content.paper, content.title.text.color, *accents[:3], *fills(content)]
        fits = not mine or any(C.distance(a, b) < 45 for a in mine for b in known)
        return fits and (bool(mine) or abs(C.luminance(cover.paper) - C.luminance(content.paper)) < 0.3)

    def own_cover(self, content: Frame, color: str) -> Frame:
        """A title slide out of the slide to follow: its background and shapes, with a big title. A band or panel behind the
        title grows with it, a card moves to the middle."""
        W, H, old, t = self.W, self.H, content.title.box, content.title.text
        paper = content.title_paper or content.paper
        decor = [(copy.deepcopy(sp), part) for sp, part in content.decor if not text_in(sp) and sp.find(".//" + qn("a:fld")) is None]
        if not decor and C.saturation(content.paper) < 0.15 and C.luminance(content.paper) > 0.8 and content.holder is None:
            return self.plain_cover(content, color)              # a white slide with nothing on it makes no title slide
        size, gap, side = min(54.0, max(38.0, 1.6 * t.size)), int(0.03 * H), int(0.06 * W)
        x, w = min(old[0], int(0.3 * W)) if t.align == "l" else side, 0
        held, free = content.holder, content.area
        card = next((sp for sp, part in decor if (b := own_box(sp)) and 0.12 * W * H < area_of(b) < 0.8 * W * H and overlap(b, free) > 0.9 * area_of(free) and overlap(b, old) < 0.5 * area_of(old)), None)

        def grow(new):
            """The shape behind the title in its new size. What stood right below a band stays below it."""
            hit = next((sp for sp, _ in decor if own_box(sp) == tuple(held)), None)
            for sp, _ in decor:
                b = own_box(sp)
                if sp is not hit and b and b[2] > 0.5 * W and 0 <= b[1] - held[1] - held[3] + 0.05 * IN < 0.3 * IN and new[2] >= held[2] > 0.6 * W:
                    self.put_at(sp, (b[0], b[1] + new[3] - held[3], b[2], b[3]))
            if hit is not None:
                self.put_at(hit, new)
            else:                                               # it is part of the layout
                decor.insert(0, (parse_xml(f'<p:sp {nsdecls("p", "a")}><p:nvSpPr><p:cNvPr id="2" name="Band"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{new[0]}" y="{new[1]}"/><a:ext cx="{new[2]}" cy="{new[3]}"/></a:xfrm>'
                                           f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="{paper}"/></a:solidFill></p:spPr></p:sp>'), content.layout.part))
        below, anchor = paper, "b"                              # the color behind the subtitle
        if held and held[2] > 0.6 * W and held[3] < 0.45 * H and held[1] < 0.25 * H:                    # a band across the top
            tall = int(0.64 * H)
            grow((held[0], held[1], held[2], tall))
            w, below = W - x - side, content.paper
            place, under = (x, held[1] + int(0.14 * H), w, tall - int(0.2 * H)), (x, held[1] + tall + int(0.05 * H), w, int(0.16 * H))
        elif held and held[3] > 0.6 * H and held[2] < 0.6 * W:                                         # a panel at the side
            wide, right = int(0.62 * W), held[0] + held[2] / 2 > W / 2
            grow((held[0] + held[2] - wide if right else held[0], held[1], wide, held[3]))
            x, w = (held[0] + held[2] - wide if right else held[0]) + side, wide - int(1.6 * side)
            place, under = (x, int(0.2 * H), w, int(0.42 * H)), (x, int(0.62 * H) + gap, w, int(0.18 * H))
        elif card is not None:                                                                         # a card in the middle
            b, below = own_box(card), content.paper
            paper = content.paper
            self.put_at(card, (b[0], int(0.17 * H), b[2], int(0.66 * H)))
            x, w = b[0] + int(0.08 * b[2]), int(0.84 * b[2])
            place, under = (x, int(0.23 * H), w, int(0.32 * H)), (x, int(0.55 * H) + gap, w, int(0.18 * H))
        else:
            left, right = min(old[0], free[0]), max(free[0] + free[2], min(old[0] + old[2], free[0] + free[2]))
            x, w = left, right - left
            if self.low(old):                                                                          # a poster with its title at the bottom
                foot = old[1] + old[3]
                place, under = (x, foot - int(0.44 * H), w, int(0.44 * H)), (x, max(free[1], int(0.06 * H)), w, int(0.16 * H))
            else:
                place, under = (x, int(0.2 * H), w, int(0.38 * H)), (x, int(0.58 * H) + gap, w, int(0.18 * H))
        ink = t.color if C.contrast(t.color, paper) >= 3 else C.readable(t.color, paper)
        words = content.body.text if content.body else t
        small = replace(words, size=max(18.0, min(22.0, 0.44 * size)), bold=False, bullet=False, align=t.align, spacing=1.0, insets=t.insets,
                        color=C.readable(C.mix(ink, below, 0.2) if below == paper else words.color if C.contrast(words.color, below) >= 4.5 else ink, below))
        return Frame(content.layout, Slot(tuple(map(int, place)), replace(t, size=size, color=ink), self.enlarged(content.title.proto, size, ink if ink != t.color else "", anchor), moved=True),
                     sub=Slot(tuple(map(int, under)), small), area=free, paper=below, decor=decor, background=content.background, title_paper=paper)

    @staticmethod
    def put_at(sp, box):
        xfrm = next((e for e in (sp.find(f"{qn(tag)}/{qn('a:xfrm')}") for tag in ("p:spPr", "p:grpSpPr")) if e is not None), None)
        if xfrm is not None:
            off, ext = xfrm.find(qn("a:off")), xfrm.find(qn("a:ext"))
            off.set("x", str(int(box[0])))
            off.set("y", str(int(box[1])))
            ext.set("cx", str(int(box[2])))
            ext.set("cy", str(int(box[3])))

    @staticmethod
    def enlarged(proto, size, color, anchor):
        """The title of the example with its own effects, only bigger."""
        if proto is None or proto.find(qn("p:txBody")) is None:
            return None
        sp = copy.deepcopy(proto)
        for tag in ("a:rPr", "a:endParaRPr"):
            for pr in sp.iter(qn(tag)):
                pr.set("sz", str(int(round(size * 2)) * 50))
                for fill in pr.findall(qn("a:solidFill")) if color else []:
                    fill.getparent().replace(fill, parse_xml(f'<a:solidFill {nsdecls("a")}><a:srgbClr val="{color}"/></a:solidFill>'))
        body = sp.find(f"{qn('p:txBody')}/{qn('a:bodyPr')}")
        if body is not None:
            body.set("anchor", anchor)
        return sp

    # ── finding things on a slide ────────────────────────────────────────────────────────────────
    @staticmethod
    def type_of(layout):
        return layout._element.get("type") or ("secHead" if re.search(r"section|divider", layout.name or "", re.I) else "")

    def texts(self, slide):
        """[(shape, box, text settings)] of everything that holds text, footers left out."""
        out = []
        for sp in shapes_in(slide._element.cSld.spTree):
            if sp.tag == qn("p:sp") and kind_of(sp) not in SMALL and text_in(sp):
                box = self.r.box(sp, slide.slide_layout)
                if box:
                    out.append((sp, box, self.r.text(sp, slide.slide_layout)))
        return out

    def find_title(self, slide, cover=False):
        shapes = shapes_in(slide._element.cSld.spTree)
        holder = next((s for s in shapes if kind_of(s) in TITLE), None)
        if holder is not None and text_in(holder):
            return holder
        found = [(t.size, -box[1], sp) for sp, box, t in self.texts(slide) if t.size >= 14 and len(text_in(sp)) <= 160]
        high = [f for f in found if cover or not self.low(self.r.box(f[2], slide.slide_layout))]
        if not cover and found and len(text_in(max(found)[2] if len(found) == 1 else max(found, key=lambda x: x[:2])[2])) <= 70:
            biggest = max(found, key=lambda x: x[:2])
            if biggest not in high and biggest[0] >= 1.3 * max((f[0] for f in high), default=0):
                return biggest[2]                       # a poster slide with its title at the bottom
        return max(high, key=lambda x: x[:2])[2] if high else holder

    def low(self, box) -> bool:
        return box[1] + min(box[3], IN) / 2 >= 0.45 * self.H

    def find_body(self, slide, title):
        shapes = [s for s in shapes_in(slide._element.cSld.spTree) if s is not title]
        holders = [s for s in shapes if s.tag == qn("p:sp") and kind_of(s) in ("body", "obj")]
        if holders:
            return max(holders, key=lambda s: (area_of(self.r.box(s, slide.slide_layout) or (0, 0, 0, 0)), len(text_in(s))))
        box = self.r.box(title, slide.slide_layout) if title is not None else None
        top = box[1] if box and not self.low(box) else -1
        found = [(len(text_in(sp)), sp) for sp, box, t in self.texts(slide) if sp is not title and box[1] > top and t.size >= 9 and len(text_in(sp)) > 12]
        return max(found, key=lambda x: x[0])[1] if found else None

    def find_sub(self, slide, title):
        shapes = shapes_in(slide._element.cSld.spTree)
        holder = first([s for s in shapes if kind_of(s) in SUB], [s for s in shapes if kind_of(s) == "body" and s is not title])
        if holder is not None or title is None:
            return holder
        box = self.r.box(title, slide.slide_layout)
        found = [(b[1] < box[1], abs(b[1] - box[1] - box[3]), sp) for sp, b, t in self.texts(slide) if sp is not title and len(text_in(sp)) < 200]
        return min(found, key=lambda x: x[:2])[2] if found and not min(found, key=lambda x: x[:2])[0] else None

    def is_cover(self, slide):
        texts = self.texts(slide)
        return self.type_of(slide.slide_layout) == "title" or 0 < len(texts) <= 3 and max(t.size for _, _, t in texts) >= 32 \
            and max(len(text_in(s)) for s, _, _ in texts) < 90

    def groups(self, slides) -> list:
        """Slides that look alike: same background, title in the same place."""
        groups = {}
        for s in slides:
            title = self.find_title(s)
            if title is None or self.type_of(s.slide_layout) == "secHead":
                continue
            box, bg = self.r.box(title, s.slide_layout) or (0, 0, 0, 0), s._element.cSld.find(qn("p:bg"))
            color = self.r.background(s._element, s.slide_layout, s.part) if bg is not None else ""
            key = s.slide_layout.slide_master.part.partname, color, round(box[0] / IN, 0), round(box[1] / IN, 0)
            groups.setdefault(key, []).append(s)
        return list(groups.values())

    def usable(self, s):
        body = self.find_body(s, self.find_title(s))
        return body is not None, body is not None and len(text_in(body)) > 0, -len(shapes_in(s._element.cSld.spTree))

    def typical(self, slides):
        """The most common kind of slide, and all slides of that kind."""
        groups = self.groups(slides)
        if not groups:
            return (slides[0], slides) if slides else (None, [])
        group = max(groups, key=lambda g: (sum(self.usable(s)[0] for s in g), len(g)))
        return max(group, key=self.usable), group

    # ── repeated things ──────────────────────────────────────────────────────────────────────────
    def signature(self, sp, slide):
        """Two shapes with the same signature are the same thing, seen on two slides."""
        box = self.r.box(sp, slide.slide_layout) or (0, 0, 0, 0)
        place = tuple(round(v / IN * 8) for v in box)
        blips = [slide.part.related_part(b.get(qn("r:embed"))).blob for b in sp.iter(qn("a:blip")) if b.get(qn("r:embed"))]
        return sp.tag, place, hashlib.sha1(b"".join(blips)).hexdigest() if blips else "", re.sub(r"\d+", "#", text_in(sp))

    def decor(self, slide, group, title, others, cover):
        """What belongs to the look and not to the content of this slide."""
        layout, W, H = slide.slide_layout, self.W, self.H
        count = Counter(sig for s in group for sig in {self.signature(sp, s) for sp in shapes_in(s._element.cSld.spTree)})
        title_box = self.r.box(title, layout) if title is not None else (0, 0, W, 0)
        keep = []
        for sp in shapes_in(slide._element.cSld.spTree):
            kind, box = kind_of(sp), self.r.box(sp, layout)
            if sp is title or sp in others or box is None or sp.tag == qn("p:graphicFrame") or kind == "dt" \
                    or kind and kind not in SMALL or sp.find(".//" + qn("a:videoFile")) is not None:
                continue
            number = any((f.get("type") or "").startswith("slidenum") for f in sp.iter(qn("a:fld")))
            size, words = area_of(box) / (W * H), text_in(sp)
            repeated = len(group) > 1 and count[self.signature(sp, slide)] >= max(2, 0.5 * len(group))
            if cover:
                ok = not words and size < 0.95 or not words
            elif number:
                ok = True
            elif words:
                ok = repeated
            else:
                on_edge = box[0] <= 0.02 * W or box[1] <= 0.02 * H or box[0] + box[2] >= 0.98 * W or box[1] + box[3] >= 0.98 * H
                ok = (repeated or len(group) == 1) and (on_edge or size < 0.015 or size > 0.45 or box[1] + box[3] <= title_box[1] + title_box[3] + 0.15 * IN
                                                        or box[1] > 0.86 * H)
            if ok:
                keep.append((copy.deepcopy(sp), slide.part))
        return keep

    # ── frames ───────────────────────────────────────────────────────────────────────────────────
    def slot(self, sp, layout):
        if sp is None:
            return None
        ph, box = ph_of(sp), self.r.box(sp, layout)
        return Slot(box, self.r.text(sp, layout), copy.deepcopy(sp), int(ph.get("idx") or 0) if ph is not None else None) if box else None

    def from_slide(self, slide, group, cover=False) -> Frame:
        layout, title = slide.slide_layout, self.find_title(slide, cover)
        body = None if cover else self.find_body(slide, title)
        sub = self.find_sub(slide, title) if cover else None
        bg = slide._element.cSld.find(qn("p:bg"))
        frame = Frame(layout, self.slot(title, layout), self.slot(body, layout), self.slot(sub, layout),
                      decor=self.decor(slide, group, title, [x for x in (body, sub) if x is not None], cover),
                      background=(copy.deepcopy(bg), slide.part) if bg is not None else None)
        return self.finish(frame, slide._element, slide.part)

    def from_layout(self, layout, cover=False) -> Frame:
        shapes = shapes_in(layout._element.cSld.spTree)

        def slot(kinds):
            found = [s for s in shapes if kind_of(s) in kinds and s.tag == qn("p:sp") and self.r.box(s, layout)]
            if not found:
                return None
            sp = max(found, key=lambda s: area_of(self.r.box(s, layout)))
            return Slot(self.r.box(sp, layout), self.r.text(sp, layout), None, int(ph_of(sp).get("idx") or 0))
        frame = Frame(layout, slot(TITLE), None if cover else slot(("body", "obj")), (slot(SUB) or slot(("body",))) if cover else None)
        return self.finish(frame, None, None)

    def finish(self, frame, slide_el, part) -> Frame:
        self.clear_title(frame)
        frame.area = self.free_area(frame)
        base = self.r.background(slide_el, frame.layout, part)
        frame.paper = self.r.paper(frame.decor, frame.layout, frame.area, base)[0]
        for slot in (frame.title, frame.sub, frame.body):
            if slot:
                paper, holder = self.r.paper(frame.decor, frame.layout, slot.box, base)
                if slot is frame.title:
                    frame.title_paper = paper
                if slot is frame.title and holder and overlap(holder, frame.area) < 0.3 * area_of(frame.area):
                    frame.holder = holder
                if C.contrast(slot.text.color, paper) < 2.2:      # lost on its background: conversion leftovers
                    slot.text.color = C.readable(slot.text.color, paper, 7)
                    slot.text.forced = True
        return frame

    def clear_title(self, frame):
        """Keeps long titles away from a logo that stands on the title's line."""
        if frame.title is None:
            return
        x, y, w, h = frame.title.box
        boxes = [own_box(sp) for sp, _ in frame.decor if not sp.tag == qn("p:cxnSp")]
        for owner in (frame.layout._element, frame.layout.slide_master._element):
            boxes += [own_box(s) for s in shapes_in(owner.cSld.spTree) if ph_of(s) is None or s.tag == qn("p:pic")]
        for b in boxes:
            if not b or area_of(b) > 0.05 * self.W * self.H or overlap(b, (x, y, w, h)) == 0:
                continue
            left, right = b[0] + b[2] / 2 < self.W / 2, b[0] + b[2] / 2 > self.W / 2
            cut = int((x + w - b[0] if right else b[0] + b[2] - x) + 0.1 * IN)
            both = frame.title.text.align == "ctr"
            if 0 < cut < w * (0.3 if both else 0.5):
                x, w = (x + cut if left or both else x), w - cut * (2 if both else 1)
        frame.title.box = (x, y, w, h)

    def free_area(self, frame):
        W, H = self.W, self.H
        title, body = frame.title, frame.body
        if body and body.idx is not None:
            holders = [self.r.box(s, frame.layout) for s in shapes_in(frame.layout._element.cSld.spTree) if kind_of(s) in ("body", "obj")]
            holders = [b for b in holders if b and area_of(b) > 0.08 * W * H]
            boxes = [body.box] + [b for b in holders if abs(b[1] - body.box[1]) < 0.8 * IN and area_of(body.box) < 0.4 * W * H]
            x, y = min(b[0] for b in boxes), min(b[1] for b in boxes)
            return x, y, max(b[0] + b[2] for b in boxes) - x, max(b[1] + b[3] for b in boxes) - y
        left = title.box[0] if title else 0.06 * W
        if body:
            left = min(left, body.box[0])
        left = min(max(left, 0.035 * W), 0.45 * W)
        right = max(W - left, body.box[0] + body.box[2] if body else 0) if left < 0.2 * W else W - 0.05 * W
        top = title.box[1] + title.box[3] + 0.2 * IN if title else 0.15 * H
        if body and body.box[1] > (title.box[1] if title else 0):
            top = min(max(body.box[1], min(top, body.box[1])), max(top, 0.3 * H))
        bottom, solid = H - 0.45 * IN, []
        if title and self.low(title.box):                # the title stands below the text
            top, bottom = body.box[1] if body and body.box[1] < title.box[1] else 0.1 * H, title.box[1] - 0.15 * IN
        for sp, _ in frame.decor:
            solid.append(own_box(sp))
        for owner in (frame.layout._element, frame.layout.slide_master._element):
            solid += [own_box(s) for s in shapes_in(owner.cSld.spTree) if kind_of(s) in ("", "sldNum", "ftr")]
        for b in solid:
            if not b:
                continue
            if area_of(b) > 0.4 * W * H:
                if body is None or overlap(b, body.box) > 0.1 * area_of(body.box) or area_of(b) > 0.6 * W * H:
                    if body and area_of(b) < 0.9 * W * H and overlap(b, body.box) > 0.9 * area_of(body.box):      # a card: stay inside
                        gap = max(0.15 * IN, min(body.box[0] - b[0], 0.6 * IN))
                        left, right = max(left, b[0] + gap), min(right, b[0] + b[2] - gap)
                        top, bottom = max(top, b[1] + 0.15 * IN), min(bottom, b[1] + b[3] - 0.25 * IN)
                    continue
            if b[1] < 0.1 * H and b[2] > 0.6 * W and b[1] + b[3] < 0.35 * H:       # a band across the top
                top = max(top, b[1] + b[3] + 0.3 * IN)
            here = (left, top, right - left, bottom - top)
            if overlap(b, here) < 0.002 * W * H and not (overlap(b, here) and b[1] > 0.8 * H):
                continue
            # step aside on the side where the least space is lost
            cuts = {"top": b[1] + b[3] - top, "bottom": bottom - b[1], "left": b[0] + b[2] - left, "right": right - b[0]}
            loss = {k: v * ((right - left) if k in ("top", "bottom") else (bottom - top)) for k, v in cuts.items()}
            side = min(loss, key=loss.get)
            if loss[side] > (0.6 if area_of(b) > 0.3 * W * H else 0.4) * area_of(here):
                continue
            if side == "top":
                top = b[1] + b[3] + 0.15 * IN
            elif side == "bottom":
                bottom = b[1] - 0.12 * IN
            elif side == "left":
                left = b[0] + b[2] + 0.2 * IN
            else:
                right = b[0] - 0.2 * IN
        return int(left), int(top), int(right - left), int(bottom - top)

    def pick(self, what, near=None):
        """A layout by its role. Names are only a last hint, they come in every language."""
        home = near.slide_layout.slide_master if near is not None else None
        best, best_score = None, -99
        for i, lo in enumerate(self.layouts):
            kinds = [kind_of(s) for s in shapes_in(lo._element.cSld.spTree)]
            has_title, bodies, kind = any(k in TITLE for k in kinds), sum(k in ("body", "obj") for k in kinds), self.type_of(lo)
            score = -i * 0.01 - (home is not None and lo.slide_master is not home and lo.slide_master.part is not home.part) * 1.5
            if what == "title":
                score += 6 * (kind == "title") + 3 * ("ctrTitle" in kinds) + 2 * ("subTitle" in kinds) + has_title - 4 * (kind == "secHead")
            elif what == "section":
                score += 8 * (kind == "secHead") + has_title - 5 * (not has_title)
            else:
                score += 4 * has_title + 3 * (bodies == 1) + 3 * (kind in ("obj", "tx")) - 4 * (kind in ("title", "secHead", "vertTx", "vertTitleAndTx")) \
                    - 2 * (bodies > 1) - 2 * any(k in ("pic", "chart", "tbl", "media") for k in kinds) - 3 * (bodies == 0)
            if score > best_score:
                best, best_score = lo, score
        return best

    def sketch(self, slide, look) -> dict:
        """A slide in a few boxes, in percent of its size."""
        theme, frame = self.r.theme(slide.slide_layout.slide_master), look.content

        def pct(box):
            return [round(100 * v / full, 1) for v, full in zip(box, (self.W, self.H, self.W, self.H))]
        shapes = []
        for sp, part in frame.decor:
            box, pr = own_box(sp), sp.find(qn("p:spPr"))
            color = theme.fill(pr, part) if pr is not None else None
            if box and color and len(shapes) < 12:
                shapes.append({"box": pct(box), "color": f"#{color}"})
        title, text = frame.title, frame.body.text if frame.body else frame.title.text if frame.title else Text()
        return {**look.facts(), "paper": f"#{self.r.background(slide._element, slide.slide_layout, slide.part)}", "shapes": shapes,
                "title": {"box": pct(title.box), "color": f"#{title.text.color}"} if title else None, "text": {"box": pct(frame.area), "color": f"#{text.color}"}}

    # ── colors ───────────────────────────────────────────────────────────────────────────────────
    def accents(self, paper, slides, title_color=""):
        """The colors the deck really uses come first. A theme nobody chose (Office blue and orange) does not count."""
        used, theme = Counter(), None
        for slide in slides:
            theme = self.r.theme(slide.slide_layout.slide_master)
            for sp in slide._element.cSld.spTree.iter(qn("p:sp")):
                color, box = theme.fill(sp.find(qn("p:spPr"))), own_box(sp)
                if color and box and C.saturation(color) > 0.12:
                    used[color] += (area_of(box) / (self.W * self.H)) ** 0.5
            for r in slide._element.cSld.spTree.iter(qn("a:rPr")):
                color = theme.color(r.find(qn("a:solidFill")))
                if color and C.saturation(color) > 0.2:
                    used[color] += 0.05
        theme = theme or self.r.theme(self.prs.slide_master)
        if theme.colors["accent1"] in STOCK_ACCENTS and not used:
            used.update(self.painted())
        custom = title_color and C.distance(paper, "FFFFFF") > 40 and C.contrast(title_color, paper) >= 3
        chosen = [] if theme.colors["accent1"] in STOCK_ACCENTS and (used or custom) else theme.accents
        pool = [c for c, _ in used.most_common(8)] + chosen
        out = []
        for c in pool:
            if C.contrast(c, paper) >= 1.5 and all(C.distance(c, o) > 45 for o in out):
                out.append(c)
        if not out and title_color and C.contrast(title_color, paper) >= 3:
            out.append(title_color)
        base = out[0] if out else C.readable("4A5A6A", paper, 3)
        for step in (0.35, 0.6, 0.2, 0.75):                # too few colors: shades of the main one
            if len(out) >= 6:
                break
            shade = C.mix(base, paper, step)
            if C.contrast(shade, paper) >= 1.3 and all(C.distance(shade, o) > 30 for o in out):
                out.append(shade)
        return (out or [base])[:6]


    def painted(self):
        """Colors of the pictures and shapes drawn on masters and layouts."""
        found = Counter()
        for owner in {o.part.partname: o for lo in self.layouts for o in (lo, lo.slide_master)}.values():
            theme = self.r.theme(owner.slide_master if hasattr(owner, "slide_master") else owner)
            for fill in owner._element.cSld.iter(qn("p:spPr"), qn("p:bgPr")):
                color = theme.fill(fill)
                if color and C.saturation(color) > 0.2:
                    found[color] += 1
            for blip in owner._element.cSld.iter(qn("a:blip")):
                for color, share in C.main_colors(owner.part, blip):
                    found[color] += 2 * share
        return found


def kinds_of_example(prs) -> tuple:
    """(look, slide it comes from, [a tiny drawing of each different slide]). No drawings when the slides look alike."""
    e = Example(prs)
    kinds = e.kinds()
    if not kinds:
        return e.look(), 0, []
    return e.look(), e.number(e.typical(e.split()[1])[0]), [{"slide": n, **e.sketch(s, e.look(s, g))} for n, s, g in kinds]


def looks_from_example(prs, follow: str = "") -> list:
    """The look of an example deck. When its slides differ, follow names the slide to copy, or "mix" for all in turn."""
    return Example(prs, follow).looks()
