"""Writes a Plan into a .pptx, in the look of an example deck or in one of the built-in designs."""
import copy
import hashlib
import io
import logging
import math
import re
from dataclasses import replace
from pathlib import Path
from typing import Optional

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Emu, Pt

from ..models import Format
from ..util import UserError
from . import colors as C
from . import designs, measure
from .logo import add_logo
from .look import IN, Frame, Look, Slot, Text, kind_of, kinds_of_example, looks_from_example, own_box, ph_of, shapes_in
from .numbers import headline_number, unbroken
from .plan import Item, Plan, Section

log = logging.getLogger("klade.render")
PT = 12700                    # EMU per point
SMALLEST_TEXT = 13
_FILLS = tuple(qn(f"a:{t}") for t in ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill"))
GAP = int(0.3 * IN)
_KEY = re.compile(r"(?P<name>[^:]{2,80}): (?P<amount>[-\u2212(]?[€$£]?\d[\d.,\u00a0\u202f ]*\)?)(?: (?P<unit>[^\W\d_]{2,12}))?(?:, (?P<change>[+\u2212-]?\d[\d.,]*\s?%))?(?: \((?P<rest>[^)]{3,40})\))?")       # the form "keys"


def _clean(s) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s or "")


def _rgb(hex6):
    return RGBColor.from_string(hex6)


def drop_slides(prs) -> None:
    """Removes every slide but keeps masters, layouts and theme."""
    ids = prs.slides._sldIdLst
    for sld in list(ids):
        prs.part.drop_rel(sld.rId)
        ids.remove(sld)
    root = prs.part._element
    for ext in root.xpath("p:extLst/p:ext[*[local-name()='sectionLst']]"):
        ext.getparent().remove(ext)
    for el in root.xpath("p:custShowLst"):
        root.remove(el)


def open_deck(path: Path):
    try:
        return Presentation(str(path))
    except Exception as e:
        raise UserError("Could not open the style file as a PowerPoint document.") from e


def _looks(prs, follow="") -> list:
    try:
        return looks_from_example(prs, follow)
    except Exception as e:
        log.exception("reading the look failed")
        raise UserError("Klade could not read the look of this presentation. Try another one, or a built-in design.") from e


def read_kinds(path: Path) -> tuple:
    try:
        return kinds_of_example(open_deck(path))
    except UserError:
        raise
    except Exception as e:
        log.exception("reading the look failed")
        raise UserError("Klade could not read the look of this presentation. Try another one, or a built-in design.") from e


class DeckWriter:
    def __init__(self, template: Optional[Path], seed: str = "", design: str = "", mood: str = "", follow: str = "", formats: Optional[dict] = None):
        self.warnings, self.n, self.last, self.formats = [], 0, "", formats or {}
        self.key, self.parts, self.form = "cover", [], ""  # which formats count now, what stands where on every slide, and the arrangement the user chose
        self.strong = set()                                # tables print these rows in bold
        self.item = 0                                      # which picture, chart or table of the section is drawn
        everywhere = self.formats.get("all", {})
        title, text = everywhere.get("title", Format()), everywhere.get("text", Format())
        self.small_titles = self.small_text = 0            # what did not fit in the size that was asked for
        if template is not None:
            self.prs = open_deck(template)
            self.looks = _looks(self.prs, follow)
            drop_slides(self.prs)
        else:
            self.prs, look = designs.make_design(*designs.choose(design, mood, seed), title.font, text.font)
            self.looks = [look]
        for look in self.looks:
            look.set_text(title, text)
        self.scales, self.seconds = {}, {}
        self.use(0)
        self.W, self.H = self.look.size

    def use(self, i: int, key: str = "all", heading: str = ""):
        """An example with several looks: slides take turns. key: whose formats count, see models.Formats."""
        self.look: Look = self.looks[i % len(self.looks)]
        self.key = key
        self.title_scale, self.second_scale = self.scales.get(i % len(self.looks), 1.0), self.seconds.get(i % len(self.looks), 1.0)
        own = {} if key == "all" else self.formats.get(key, {})
        if "title" in own or "text" in own:
            self.look = self.look.copy()
            self.look.set_text(own.get("title", Format()), own.get("text", Format()), single=True)
            if own.get("title", Format()).size:
                self.title_scale = self.second_scale = 1.0
                if self.look.content.title is not None:
                    for frame in filter(None, (self.look.content, self.look.only)):
                        self.make_room(frame, [heading])
        want = self.want("text")
        self.body = self.look.content.body.text if self.look.content.body else Text(want.font or "Calibri", want.size or 20, self.look.ink, was=20 if want.size else 0)

    def want(self, part: str, paper: str = "") -> Format:
        """The chosen format of one kind of text on this slide. A color for all slides is left out where it could not be read."""
        everywhere, own = (self.formats.get(k, {}).get(part, Format()) for k in ("all", self.key))
        if everywhere.color and paper and C.contrast(everywhere.color, paper) < 2.5:
            everywhere = everywhere.model_copy(update={"color": ""})
        return own.over(everywhere)

    def paint(self, element, part: str, box, font, size, color, paper, bold=False, italic=False, align="l"):
        """Gives finished text its chosen format, and notes for the window what stands where."""
        f = self.want(part, paper)
        for rpr in element.iter(qn("a:rPr"), qn("a:defRPr")):
            self.dress(rpr, f, font=part not in ("title", "text"))
        if f.align:
            for p in element.iter(qn("a:p")):
                if p.find(qn("a:pPr")) is None:
                    p.insert(0, parse_xml(f'<a:pPr {nsdecls("a")}/>'))
                p.find(qn("a:pPr")).set("algn", f.align)
        self.note(part, box, f, font, size, color, paper, bold, italic, align)

    def note(self, part, box, f, font, size, color, paper, bold=False, italic=False, align="l"):
        self.parts[-1]["parts"].append({
            "part": part, "box": [round(100 * v / full, 2) for v, full in zip(box, (self.W, self.H, self.W, self.H))], "font": f.font or font, "size": round(size, 1),
            "color": f"#{f.color or color}", "paper": f"#{paper}", "bold": bool(bold if f.bold is None else f.bold), "italic": bool(italic if f.italic is None else f.italic),
            "underline": bool(f.underline), "align": f.align or align})

    def dress(self, rpr, f: Format, font=True):
        if f.bold is not None:
            rpr.set("b", str(int(f.bold)))
        if f.italic is not None:
            rpr.set("i", str(int(f.italic)))
        if f.underline is not None:
            rpr.set("u", "sng" if f.underline else "none")
        if f.color:
            for e in [e for e in rpr if e.tag in _FILLS]:
                rpr.remove(e)
            rpr.insert(int(rpr.find(qn("a:ln")) is not None), parse_xml(f'<a:solidFill {nsdecls("a")}><a:srgbClr val="{f.color}"/></a:solidFill>'))
        if f.font and font:
            self.typeface(rpr, f.font)

    def sizes(self, biggest, smallest) -> tuple:
        """The sizes to try for statements. One that was chosen by hand is the only one."""
        return (self.body.size, self.body.size) if self.body.exact else (biggest, smallest)

    def too_big(self, texts, size, room) -> bool:
        """A chosen size may be too big for the longest word."""
        return self.body.exact and any(measure.width(w, self.body.font, size, self.body.bold) > 0.97 * room for t in texts for w in t.split())

    # ══ building blocks ══════════════════════════════════════════════════════════════════════════
    def new_slide(self, frame: Frame):
        self.n += 1
        slide = self.prs.slides.add_slide(frame.layout)
        self.parts.append({"key": self.key, "colors": [f"#{c}" for c in dict.fromkeys([frame.title.text.color if frame.title else self.look.ink, self.look.ink, frame.paper, *self.look.accents])][:7], "parts": []})
        for ph in list(slide.placeholders):
            ph._element.getparent().remove(ph._element)
        if frame.background is not None:
            el, part = frame.background
            slide._element.cSld.insert(0, self.adopt(copy.deepcopy(el), part, slide))
        for el, part in frame.decor:
            sp = self.insert(slide, self.adopt(copy.deepcopy(el), part, slide))
            words = [t for t in sp.iter(qn("a:t")) if (t.text or "").strip()]
            if len(words) == 1 and re.fullmatch(r"\s*\d{1,3}\s*", words[0].text):       # a slide number typed by hand
                words[0].text = str(self.n)
        if frame.number is not None:
            self.insert(slide, parse_xml(
                f'<p:sp {nsdecls("p", "a")}><p:nvSpPr><p:cNvPr id="2" name="Slide number"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldNum" sz="quarter" '
                f'idx="{ph_of(frame.number).get("idx")}"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:fld id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" '
                f'type="slidenum"><a:rPr lang="en-US"/><a:t>{self.n}</a:t></a:fld></a:p></p:txBody></p:sp>'))
        for field in slide._element.iter(qn("a:fld")):
            if (field.get("type") or "").startswith("slidenum"):
                field.find(qn("a:t")).text = str(self.n)
        return slide

    @staticmethod
    def insert(slide, element):
        tree = slide._element.cSld.spTree
        top = max((int(e.get("id")) for e in tree.iter(qn("p:cNvPr"))), default=1)
        for i, e in enumerate(element.iter(qn("p:cNvPr")), 1):
            e.set("id", str(top + i))
        tree.append(element)
        return element

    @staticmethod
    def adopt(element, part, slide):
        """Copied shapes point to pictures by number. The numbers mean something else on the new slide."""
        for node in element.iter():
            for name, value in list(node.attrib.items()):
                if name.startswith("{" + node.nsmap.get("r", "http://schemas.openxmlformats.org/officeDocument/2006/relationships") + "}"):
                    rel = part.rels[value] if value in part.rels else None
                    if rel is not None and not rel.is_external and rel.reltype == RT.IMAGE:
                        node.set(name, slide.part.relate_to(rel.target_part, rel.reltype))
                    else:
                        del node.attrib[name]
        for link in [n for n in element.iter(qn("a:hlinkClick"), qn("a:hlinkHover"))]:
            link.getparent().remove(link)
        for tags in [n for n in element.iter(qn("p:custDataLst"))]:
            tags.getparent().remove(tags)
        return element

    def put(self, slide, slot: Slot, paragraphs, frame: Frame, box=None, scale=1.0, name="Text", bullets=True):
        """Writes text into a place of the look. paragraphs: [(text, level)]"""
        part, paper = ("title", frame.title_paper or frame.paper) if name == "Title" else ("text", frame.paper)
        if slot.proto is not None:
            sp = self.adopt(copy.deepcopy(slot.proto), slide.part, slide)
        elif slot.idx is not None:
            source = next(s for s in shapes_in(slide.slide_layout._element.cSld.spTree) if ph_of(s) is not None and int(ph_of(s).get("idx") or 0) == slot.idx and kind_of(s) not in ("dt", "ftr", "sldNum"))
            ph = copy.deepcopy(ph_of(source))
            sp = parse_xml(f'<p:sp {nsdecls("p", "a")}><p:nvSpPr><p:cNvPr id="2" name="{name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr/></p:nvSpPr>'
                           f'<p:spPr/><p:txBody><a:bodyPr><a:normAutofit/></a:bodyPr><a:lstStyle/><a:p/></p:txBody></p:sp>')
            sp.find(".//" + qn("p:nvPr")).append(ph)
        else:
            t, (x, y, w, h) = slot.text, box or slot.box
            return self.text(slide, (x + t.insets[0], y, w - t.insets[0] - t.insets[2], h), [[(line, {})] for line, _ in paragraphs], t.size * scale, t.color, t.bold, t.font,
                             align=t.align if t.align in ("l", "ctr", "r") else "l", anchor="b" if name == "Title" else "t", part=part, paper=paper)
        body = sp.find(qn("p:txBody"))
        patterns = {}
        for p in body.findall(qn("a:p")):
            ppr = p.find(qn("a:pPr"))
            run = next((r.find(qn("a:rPr")) for r in p if r.tag in (qn("a:r"), qn("a:fld")) and r.find(qn("a:rPr")) is not None), p.find(qn("a:endParaRPr")))
            patterns.setdefault(int((ppr.get("lvl") if ppr is not None else 0) or 0), (ppr, run))
            body.remove(p)
        fit = body.find(f"{qn('a:bodyPr')}/{qn('a:normAutofit')}")
        if fit is not None:
            fit.attrib.clear()
        many = len(paragraphs) > 1 and bullets
        for text, level in paragraphs:
            level = min(level, 4)
            ppr, run = patterns.get(level) or patterns.get(0) or (None, None)
            p = parse_xml(f'<a:p {nsdecls("a")}/>')
            ppr = copy.deepcopy(ppr) if ppr is not None else parse_xml(f'<a:pPr {nsdecls("a")}/>')
            if level:
                ppr.set("lvl", str(level))
                if level not in patterns and slot.proto is not None and slot.idx is None:       # the example shows no second level
                    ppr.set("marL", str(int(ppr.get("marL") or 0.28 * IN) + int(0.3 * IN * level)))
            if many and not slot.text.bullet:
                self._bullet(ppr, level)
            if many and not slot.text.gap and p_index(body) and ppr.find(qn("a:spcBef")) is None:
                space = parse_xml(f'<a:spcBef {nsdecls("a")}><a:spcPts val="{int(slot.text.size * scale * 45)}"/></a:spcBef>')
                ppr.insert(1 if ppr.find(qn("a:lnSpc")) is not None else 0, space)
            if ppr.attrib or len(ppr):
                p.append(ppr)
            r = parse_xml(f'<a:r {nsdecls("a")}><a:rPr/><a:t/></a:r>')
            if run is not None:
                new = parse_xml(f'<a:rPr {nsdecls("a")}/>')
                new.attrib.update({k: v for k, v in run.attrib.items() if k not in ("err", "dirty", "smtClean", "lang", "altLang")})
                new.extend(copy.deepcopy(c) for c in run)
                r.replace(r.find(qn("a:rPr")), new)
            rpr = r.find(qn("a:rPr"))
            if slot.text.chosen:
                self.typeface(rpr, slot.text.font)
            if scale < 0.995 or slot.text.exact:
                rpr.set("sz", str(int(round(slot.text.size * (1 if not level else 0.88) * scale * 2)) * 50))
            if slot.text.forced and rpr.find(qn("a:solidFill")) is None:
                rpr.insert(0, parse_xml(f'<a:solidFill {nsdecls("a")}><a:srgbClr val="{slot.text.color}"/></a:solidFill>'))
            r.find(qn("a:t")).text = _clean(text)
            p.append(r)
            body.append(p)
        if many and box is not None and box[3] > 1.3 * slot.box[3]:        # a small centered text in the example, a high box here
            body.find(qn("a:bodyPr")).set("anchor", "t")
        self.insert(slide, sp)
        if box is not None and box != slot.box or slot.proto is not None or slot.moved:
            self.place(sp, box or slot.box)
        t = slot.text
        x, y, w, h = box or slot.box
        if part == "text" and body.find(qn("a:bodyPr")).get("anchor", "t") == "t":         # the window marks the text, not the whole empty box
            h = min(h, int(self.list_height(paragraphs, t.size * scale, w - t.insets[0] - t.insets[2], t)) + t.insets[1] + t.insets[3])
        self.paint(sp, part, (x, y, w, h), t.font, t.size * scale, t.color, paper, t.bold, t.italic, t.align)
        return sp

    @staticmethod
    def typeface(rpr, font):
        for tag in ("a:latin", "a:ea", "a:cs", "a:sym"):
            for e in rpr.findall(qn(tag)):
                rpr.remove(e)
        late = [e for e in rpr if e.tag in (qn("a:hlinkClick"), qn("a:hlinkMouseOver"), qn("a:rtl"), qn("a:extLst"))]
        for tag in ("latin", "cs"):
            e = parse_xml(f'<a:{tag} {nsdecls("a")} typeface=""/>')
            e.set("typeface", font)
            rpr.insert(list(rpr).index(late[0]) if late else len(rpr), e)

    @staticmethod
    def _bullet(ppr, level):
        for tag in ("a:buNone", "a:buChar", "a:buAutoNum", "a:buFont"):
            for e in ppr.findall(qn(tag)):
                ppr.remove(e)
        ppr.set("marL", str(int((0.28 + 0.3 * level) * IN)))
        ppr.set("indent", str(-int(0.28 * IN)))
        if ppr.find(qn("a:spcBef")) is None and ppr.find(qn("a:spcAft")) is None:
            gap = parse_xml(f'<a:spcBef {nsdecls("a")}><a:spcPts val="700"/></a:spcBef>')
            ppr.insert(1 if ppr.find(qn("a:lnSpc")) is not None else 0, gap)
        late = [e for e in ppr if e.tag in (qn("a:tabLst"), qn("a:defRPr"), qn("a:extLst"))]
        for i, e in enumerate((parse_xml(f'<a:buFont {nsdecls("a")} typeface="Arial"/>'), parse_xml(f'<a:buChar {nsdecls("a")} char="•"/>'))):
            ppr.insert(list(ppr).index(late[0]) if late else len(ppr), e)

    @staticmethod
    def place(sp, box):
        pr = sp.find(qn("p:spPr"))
        old = pr.find(qn("a:xfrm"))
        x, y, w, h = map(int, box)
        new = parse_xml(f'<a:xfrm {nsdecls("a")}><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>')
        if old is not None:
            if old.get("rot"):
                new.set("rot", old.get("rot"))
            pr.replace(old, new)
        else:
            pr.insert(0, new)

    def text(self, slide, box, paragraphs, size, color, bold=False, font=None, align="l", anchor="t", gap=0, spacing=None, part="text", paper=""):
        """A text box drawn by the app. paragraphs: [[(text, {size, color, bold})]]"""
        tb = slide.shapes.add_textbox(*map(int, box))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "ctr": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
        for i, runs in enumerate(paragraphs):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = {"l": PP_ALIGN.LEFT, "ctr": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
            if gap and i:
                p.space_before = Pt(gap)
            if spacing:
                p.line_spacing = spacing
            for content, how in runs:
                r = p.add_run()
                r.text = _clean(content)
                f = r.font
                f.size, f.bold, f.name = Pt(round(how.get("size", size) * 2) / 2), how.get("bold", bold), how.get("font", font or self.body.font)
                f.color.rgb = _rgb(how.get("color", color))
        self.paint(tb._element, part, box, font or self.body.font, size, color, paper or self.look.content.paper, bold, False, align)
        return tb

    def shape(self, slide, box, color, rounded=False, line=None):
        x, y, w, h = map(int, box)
        sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE, x, y, w, h)
        if rounded:
            sh.adjustments[0] = min(0.12 * IN / max(min(w, h), 1), 0.5)
        style = sh._element.find(qn("p:style"))
        if style is not None:
            sh._element.remove(style)
        if color:
            sh.fill.solid()
            sh.fill.fore_color.rgb = _rgb(color)
        else:
            sh.fill.background()
        if line:
            sh.line.color.rgb, sh.line.width = _rgb(line), Pt(0.75)
        else:
            sh.line.fill.background()
        return sh

    def rule(self, slide, x, y, w):
        self.shape(slide, (x, y, w, int(0.75 * PT)), C.mix(self.look.ink, self.look.content.paper, 0.78))

    def title_size(self, title, frame: Frame):
        """The size at which a title fits its place."""
        t, (_, _, w, h) = frame.title.text, frame.title.box
        if t.exact:
            air = -1 if frame in (self.look.content, self.look.only) else 8            # a subtitle follows closely on title slides
            return measure.fit(title, t.font, t.size, min(t.size, 12), (w - t.insets[0] - t.insets[2]) / PT, (h - t.insets[1] - t.insets[3]) / PT - air, t.bold, t.spacing)
        room_h = max((h - t.insets[1] - t.insets[3]) / PT, t.size * measure.LINE * t.spacing)      # some boxes are drawn too low for their own text
        return measure.fit(title, t.font, t.size, max(12, 0.45 * t.size), (w - t.insets[0] - t.insets[2]) / PT, room_h, t.bold, t.spacing)

    def same_titles(self, titles):
        """One size for all slide titles, so they do not jump. A single very long one may still be smaller. In a size
        that was chosen by hand there can be two: that one, and one for all titles that are too long for it."""
        for i, look in enumerate(self.looks):
            slot, mine = look.content.title, titles[i::len(self.looks)]
            if slot is not None and slot.text.exact:
                for frame in filter(None, (look.content, look.only)):
                    self.make_room(frame, mine)
                long = sorted(s for s in (self.title_size(t, look.content) for t in mine) if s < slot.text.size)
                if long:
                    self.seconds[i] = max(long[len(long) // 8], 0.6 * slot.text.size) / slot.text.size
            elif slot is not None and mine:
                sizes = sorted(self.title_size(t, look.content) for t in mine)
                self.scales[i] = max(sizes[max(len(sizes) // 8, int(len(sizes) > 3))], 0.6 * slot.text.size) / slot.text.size
        self.use(0)

    def make_room(self, frame: Frame, titles):
        """A title in a chosen size gets the height it needs: inside the band it stands on, otherwise taken from the content."""
        t, (x, y, w, h), (ax, ay, aw, ah) = frame.title.text, frame.title.box, frame.area
        inner = (w - t.insets[0] - t.insets[2]) / PT
        rows = max((min(measure.lines(title, t.font, t.size, inner * 0.985, t.bold), 2 if inner > 300 else 4) for title in titles), default=1)
        need = int(rows * t.size * measure.LINE * t.spacing * PT) + t.insets[1] + t.insets[3]
        if need <= h:
            return
        if frame.holder is not None:
            _, top, _, tall = frame.holder
            top, bottom = max(top, 0) + int(0.05 * IN), min(top + tall, self.H) - int(0.05 * IN)
            new = max(h, min(need, bottom - top))
            y = y + (h - new) // 2 if tall < 0.4 * self.H else y          # centered in a band, downwards in a side panel
            y = max(top, min(y, bottom - new))
        elif x + w <= ax or ax + aw <= x:                                  # beside the content
            new = max(h, min(need, self.H - int(0.4 * IN) - y))
        else:
            new, gap = max(h, min(need, h + int(0.35 * ah))), int(0.2 * IN)
            if y > ay:                                                     # below the content
                y -= new - h
                ah = min(ah, y - gap - ay)
            else:
                shapes = [own_box(sp) for sp, _ in frame.decor] + [own_box(s) for s in shapes_in(frame.layout._element.cSld.spTree) if ph_of(s) is None]
                below = min((b[1] for b in shapes if b and b[1] >= y + 0.6 * h and b[0] < x + w and b[0] + b[2] > x and b[2] > 0.3 * self.W and b[3] > 0.3 * IN), default=self.H)
                if y + new + gap // 2 > below:                             # a card for the text stands in the way: first up, then smaller
                    y = max(min(y, int(0.3 * IN)), below - gap // 2 - new)
                    new = max(h, min(new, below - gap // 2 - y))
                cut = max(0, y + new + gap - ay) if below == self.H else 0
                ay, ah = ay + cut, ah - cut
        frame.title.box, frame.title.moved, frame.area = (x, y, w, new), True, (ax, ay, aw, ah)

    def heading(self, slide, title, frame: Frame):
        slot = frame.title
        if slot is None:
            want = self.want("title")
            size = want.size or 28
            box = (int(0.06 * self.W), int(0.05 * self.H), int(0.88 * self.W), int(0.11 * self.H))
            return self.text(slide, box, [[(title, {})]], measure.fit(title, self.look.heading.font, size, min(size, 16), box[2] / PT, box[3] / PT, True), self.look.ink, True, self.look.heading.font, anchor="ctr", part="title", paper=frame.paper)
        scale = self.title_size(title, frame) / slot.text.size
        if frame in (self.look.content, self.look.only):
            scale = min(scale, self.title_scale if scale > 0.995 else self.second_scale)
            self.small_titles += slot.text.exact and scale < 0.995
        return self.put(slide, slot, [(title, 0)], frame, scale=scale, name="Title")

    # ══ slides ═══════════════════════════════════════════════════════════════════════════════════
    def title_slide(self, title, subtitle, notes=""):
        frame = self.look.title
        s = self.new_slide(frame)
        self.notes(s, notes)
        self.heading(s, title, frame)
        if subtitle and frame.sub is not None:
            t, box = frame.sub.text, frame.sub.box
            size = measure.fit(subtitle, t.font, t.size, 11, (box[2] - t.insets[0] - t.insets[2]) / PT, max((box[3] - t.insets[1] - t.insets[3]) / PT, t.size * 1.25), t.bold)
            self.put(s, frame.sub, [(line, 0) for line in subtitle.split("\n")], frame, scale=size / t.size, name="Subtitle", bullets=False)
        elif subtitle and frame.title is not None:
            x, y, w, h = frame.title.box
            t = frame.title.text
            self.text(s, (x + t.insets[0], y + h + int(0.1 * IN), w, int(0.7 * IN)), [[(line, {})] for line in subtitle.split("\n")], max(14, min(22, t.size * 0.5)), t.color, font=self.body.font, align=t.align if t.align in ("l", "ctr", "r") else "l", paper=frame.paper)

    def section_slide(self, title, notes=""):
        s = self.new_slide(self.look.section)
        self.heading(s, title, self.look.section)
        self.notes(s, notes)

    @staticmethod
    def notes(slide, notes):
        if notes:
            slide.notes_slide.notes_text_frame.text = _clean(notes)

    def content(self, title, notes="", composed=True):
        frame = self.look.only if composed and self.look.only is not None else self.look.content
        s = self.new_slide(frame)
        self.heading(s, title, frame)
        self.notes(s, notes)
        return s, tuple(self.look.content.area)

    # ── text ─────────────────────────────────────────────────────────────────────────────────────
    def list_height(self, items, size, width, text: Text):
        total = 0.0
        for i, (t, level) in enumerate(items):
            s = size * (1 if not level else 0.88)
            total += measure.height(t, text.font, s, width / PT - 21 - 21 * level, text.bold, text.spacing) + (max(0.55 * s, text.space) if i else 0)
        return total * PT

    def list_pages(self, items, box, text: Text, biggest, smallest):
        """[(items, font size)]. One page if any readable size allows it, otherwise evenly filled pages."""
        if text.exact:
            size = next((z for z in _sizes(smallest, min(smallest, 12)) if all(self.list_height([it], z, box[2], text) <= box[3] for it in items)
                         and not self.too_big([t for t, _ in items], z, box[2] / PT - 21)), min(smallest, 12))
            self.small_text += size < smallest
            biggest = smallest = size
        for size in _sizes(biggest, smallest):
            if self.list_height(items, size, box[2], text) <= box[3]:
                return [(items, size)]
        items = [piece for it in items for piece in self._pieces(it, box, text, smallest)]
        for n in range(2, len(items) + 1):
            pages = _even(items, n, lambda it: self.list_height([it], smallest, box[2], text))
            if all(self.list_height(p, smallest, box[2], text) <= box[3] for p in pages):
                size = next(z for z in _sizes(biggest, smallest) if all(self.list_height(p, z, box[2], text) <= box[3] for p in pages))
                return [(p, size) for p in pages]
        return [([it], smallest) for it in items]

    def _pieces(self, item, box, text, size):
        """Cuts a paragraph that is longer than a whole slide at its sentences."""
        whole, level = item
        if self.list_height([item], size, box[2], text) <= box[3]:
            return [item]
        out, cur = [], ""
        for part in re.split(r"(?<=[.!?;])\s+|(?<=\S{40})", whole):
            if cur and self.list_height([(cur + " " + part, level)], size, box[2], text) > box[3]:
                out.append((cur, level))
                cur = part
            else:
                cur = f"{cur} {part}".strip()
        return out + [(cur, level)] if cur else out

    def list_slide(self, slide, items, size, box):
        slot = self.look.content.body
        if slot is not None and (slot.proto is not None or slot.idx is not None):
            pad = slot.text.insets
            outer = (box[0] - pad[0], box[1] - pad[1], box[2] + pad[0] + pad[2], box[3] + pad[1] + pad[3])
            return self.put(slide, slot, items, self.look.content, box=outer, scale=size / slot.text.size, name="Text")
        tb = self.text(slide, box, [[(t, {"size": size * (1 if not lvl else 0.88)})] for t, lvl in items], size, self.look.ink, gap=size * 0.55)
        for p, (_, lvl) in zip(tb.text_frame.paragraphs, items):
            self._bullet(p._p.get_or_add_pPr(), lvl)

    def text_box_area(self, area):
        """The content area without the inner margins that the deck's text box adds."""
        slot = self.look.content.body
        pad = slot.text.insets if slot is not None else (0, 0, 0, 0)
        return area[0] + pad[0], area[1] + pad[1], area[2] - pad[0] - pad[2], area[3] - pad[1] - pad[3]

    def text_slides(self, title, items, notes=""):
        """Statements without a picture or chart."""
        area = self.text_box_area(self.look.content.area)
        if (self.look.own or self.form) and self.form != "list" and all(k == "bullet" and lvl == 0 for _, lvl, k in items) and len(items) <= 8 and max(len(t) for t, _, _ in items) < 260:
            if self.composed_slide(title, [t for t, _, _ in items], notes):
                return
        pairs = [(t, lvl) for t, lvl, _ in items]
        base = self.body.size if self.look.content.body else 20
        pages = self.list_pages(pairs, area, self.body, *self.sizes(min(base, 28), min(base, max(14, 0.66 * base))))
        for i, (page, size) in enumerate(pages):
            s, _ = self.content(_part(title, i, len(pages)), notes if i == 0 else "", composed=False)
            self.list_slide(s, page, size, area)

    def composed_slide(self, title, texts, notes) -> bool:
        """Built-in designs only: big numbers, cards or rows instead of plain bullets."""
        x, y, w, h = self.look.content.area
        numbers = [headline_number(t) for t in texts]
        n = len(texts)
        all_numbers = all(numbers) and len({v[2:] for v in numbers}) == n      # the same big number twice looks like a mistake
        ways = []
        if n == 1:
            ways = ["statement"]
        elif all_numbers and n <= 4:
            ways = ["figures", "lines"] if self.last != "figures" else ["lines", "figures"]
        elif all_numbers and n <= 5:
            ways = ["lines"]
        elif n <= 3:
            ways = ["cards", "rows"] if self.last != "cards" else ["rows", "cards"]
        ways += ["rows"] if n > 1 else []
        if self.form:
            wanted = [self.form] if self.form in ("cards", "rows", "columns", "keys") and n > 1 or self.form in ("figures", "lines") and all(numbers) else []
            ways = wanted + (ways if self.look.own else [])
        for way in ways:
            draw = getattr(self, "_" + way)(texts, numbers, (x, y, w, h))
            if draw:
                s, _ = self.content(title, notes)
                draw(s)
                self.last = way
                return True
        return False

    def _statement(self, texts, numbers, area):
        x, y, w, h = area
        text, number, accent = texts[0], numbers[0], C.readable(self.look.accents[0], self.look.content.paper, 3)

        def draw(s):
            top = y
            if number:
                size = measure.fit(number[2] + " " + number[3], self.number_font, *self.number_sizes(96, 40), w / PT, 130, True)
                self.text(s, (x, top, w, int(size * 1.2 * PT)), [self._number(number, size, accent)], size, accent, font=self.number_font, part="number")
                top += int(size * 1.35 * PT)
            room = y + h - top
            size = measure.fit(text, self.body.font, *self.sizes(28 if number else 38, 16), 0.85 * w / PT, room / PT)
            self.text(s, (x, top, int(0.85 * w), room), [self._marked(text, None if number else numbers[0], size)], size, self.look.ink)
        return draw

    @property
    def number_font(self):
        return self.want("number").font or self.look.heading.font

    @property
    def paper_of_cards(self):
        return self.look.panel if self.look.cards == "panel" else self.look.content.paper

    def number_sizes(self, biggest, smallest) -> tuple:
        size = self.want("number").size
        return (size, min(size, 12)) if size else (biggest, smallest)

    def _number(self, number, size, color):
        """'17.6 million' with the unit set smaller."""
        _, _, main, unit = number
        runs = [(main, {"size": size, "color": color})]
        return runs + [(" " + unit, {"size": size * 0.45, "color": color})] if unit else runs

    @staticmethod
    def _number_size(number, font, biggest, smallest, room):
        """The size at which number and unit (set at 45 percent) stay on one line."""
        _, _, main, unit = number
        size = biggest
        while size > smallest and measure.width(main, font, size, True) + (measure.width(" " + unit, font, size * 0.45, True) if unit else 0) > 0.95 * room:
            size -= 1
        return size

    def _marked(self, text, number, size):
        """A sentence with its key number in color."""
        if not number:
            return [(text, {"size": size})]
        a, b = number[:2]
        accent = C.readable(self.look.accents[0], self.look.panel if self.look.cards == "panel" else self.look.content.paper)
        return [(t, how) for t, how in ((text[:a], {"size": size}), (text[a:b], {"size": size, "bold": True, "color": accent}), (text[b:], {"size": size})) if t]

    def _figures(self, texts, numbers, area):
        """Columns, each with a big number and its statement."""
        x, y, w, h = area
        n, font, head = len(texts), self.body.font, self.number_font
        gap, panel = GAP if self.look.cards == "panel" else int(0.45 * IN), self.look.cards == "panel"
        cw = (w - gap * (n - 1)) // n
        pad = int(0.28 * IN) if panel else 0
        inner = cw - 2 * pad
        big = min(self._number_size(v, head, *self.number_sizes(80 if n == 2 else 64, 24), inner / PT) for v in numbers)
        if big < 28 and not self.want("number").size:
            return None
        size = min(measure.fit(t, font, *self.sizes(26 if n == 2 else 23, SMALLEST_TEXT), inner / PT, 0.8 * h / PT - big * 1.5) for t in texts)
        needed = max(measure.height(t, font, size, inner / PT) for t in texts) + big * 1.5
        if needed * PT > h - 2 * pad or size < 14 and not self.body.exact or self.too_big(texts, size, inner / PT):
            return None
        height = min(h, int(max(needed * PT + 2 * pad + 0.35 * IN, 0.66 * h)))
        y += 0 if panel else int((h - needed * PT) * 0.3)

        def draw(s):
            for i, (t, num) in enumerate(zip(texts, numbers)):
                left, color = x + i * (cw + gap), self.look.accents[i % 3]
                paper = self.look.panel if panel else self.look.content.paper
                if panel:
                    self.shape(s, (left, y, cw, height), self.look.panel, self.look.rounded)
                else:
                    self.rule(s, left, y, cw)
                color = C.readable(color, paper, 3)
                top = y + (pad if panel else int(0.25 * IN))
                self.text(s, (left + pad, top, inner, int(big * 1.25 * PT)), [self._number(num, big, color)], big, color, font=head, part="number", paper=paper)
                self.text(s, (left + pad, top + int(big * 1.5 * PT), inner, height - (top - y) - int(big * 1.5 * PT) - pad), [[(t, {})]], size, self.look.ink, paper=paper)
        return draw

    def _keys(self, texts, numbers, area):
        """Cards with a name, its amount, and below it how much that changed: "Turnover: 1 234 500 EUR, +12.0% (2024: 1 102 300)"."""
        found = [_KEY.fullmatch(" ".join(t.split(" "))) for t in texts]
        if not all(found) or not 2 <= len(texts) <= 6:
            return None
        x, y, w, h = area
        n, font, head, panel = len(texts), self.body.font, self.number_font, self.look.cards == "panel"
        gap, pad = GAP if panel else int(0.45 * IN), int(0.26 * IN) if panel else 0
        values, best = [(0, 0, m["amount"], m["unit"] or "") for m in found], None
        for columns in (3, 2) if n in (3, 5, 6) else (2,):
            rows = math.ceil(n / columns)
            cw, ch = (w - gap * (columns - 1)) // columns, min((h - gap * (rows - 1)) // rows, int(2.6 * IN))
            inner = (cw - 2 * pad) / PT
            big = min(self._number_size(v, head, *self.number_sizes(min(50, 0.36 * ch / PT), 18), inner) for v in values)
            size = min(measure.fit(m["name"], font, *self.sizes(20, SMALLEST_TEXT), inner, 0.3 * (ch - 2 * pad) / PT) for m in found)
            small = max(SMALLEST_TEXT - 1, min(size, 16))
            while small > 10 and any(measure.width(f"{m['change'] or ''}  {m['rest'] or ''}", font, small, True) > inner for m in found):
                small -= 1
            tall = max(measure.height(m["name"], font, size, inner) for m in found)
            if (tall + 1.3 * big + 1.6 * small) * PT <= ch - 2 * pad and small > 10 and not self.too_big([m["name"] for m in found], size, inner) and (best is None or big > best[0]):
                best = big, columns, cw, ch, inner, size, small, tall
        if best is None:
            return None
        big, columns, cw, ch, inner, size, small, tall = best
        top, middle = pad or int(0.16 * IN), int(tall * PT)
        paper = self.look.panel if panel else self.look.content.paper

        def draw(s):
            for i, (m, v) in enumerate(zip(found, values)):
                left, up = x + i % columns * (cw + gap), y + i // columns * (ch + gap)
                if panel:
                    self.shape(s, (left, up, cw, ch), self.look.panel, self.look.rounded)
                else:
                    self.rule(s, left, up, cw)
                color = C.readable(self.look.accents[0], paper, 3)
                box = (left + pad, int(inner * PT))
                self.text(s, (box[0], up + top, box[1], middle), [[(m["name"], {})]], size, self.look.ink, paper=paper)
                self.text(s, (box[0], up + top + middle, box[1], int(1.3 * big * PT)), [self._number(v, big, color)], big, color, font=head, anchor="ctr", part="number", paper=paper)
                change = [(m["change"], {"size": small, "bold": True})] if m["change"] else []
                rest = [(("  " if change else "") + m["rest"], {"size": small})] if m["rest"] else []
                if change or rest:
                    self.text(s, (box[0], up + top + middle + int(1.3 * big * PT), box[1], int(1.6 * small * PT)), [change + rest], small, self.look.ink, anchor="ctr", paper=paper)
        return draw

    def _lines(self, texts, numbers, area):
        """Rows with the number on the left and the statement on the right."""
        x, y, w, h = area
        head, font, n = self.number_font, self.body.font, len(texts)
        panel = self.look.cards == "panel"
        gap, pad = (int(0.16 * IN), int(0.3 * IN)) if panel else (0, 0)
        row = min((h - gap * (n - 1)) // n, int(1.45 * IN))
        left = int(min(0.34 * w, 3.3 * IN))
        big = min(self._number_size(v, head, *self.number_sizes(min(48 if n <= 3 else 40, 0.7 * row / PT), 20), (left - pad) / PT - 8) for v in numbers)
        room = w - left - 2 * pad
        size = min(measure.fit(t, font, *self.sizes(24 if n <= 3 else 21, SMALLEST_TEXT), room / PT, row / PT - 12) for t in texts)
        if any(measure.height(t, font, size, room / PT) * PT > row - 8 * PT for t in texts) or size < 14 and not self.body.exact or self.too_big(texts, size, room / PT):
            return None

        def draw(s):
            for i, (t, num) in enumerate(zip(texts, numbers)):
                top = y + i * (row + gap)
                if panel:
                    self.shape(s, (x, top, w, row), self.look.panel, self.look.rounded)
                elif i:
                    self.rule(s, x, top, w)
                color = C.readable(self.look.accents[0], self.look.panel if panel else self.look.content.paper, 3)
                self.text(s, (x + pad, top, left - pad, row), [self._number(num, big, color)], big, color, font=head, anchor="ctr", part="number", paper=self.paper_of_cards)
                self.text(s, (x + left + pad, top, room, row), [[(t, {})]], size, self.look.ink, anchor="ctr", paper=self.paper_of_cards)
        return draw

    def _cards(self, texts, numbers, area):
        x, y, w, h = area
        n, font, panel = len(texts), self.body.font, self.look.cards == "panel"
        gap = GAP if panel else int(0.45 * IN)
        cw, pad = (w - gap * (n - 1)) // n, int(0.3 * IN) if panel else 0
        size = min(measure.fit(t, font, *self.sizes(30 if n == 2 else 26, SMALLEST_TEXT), (cw - 2 * pad) / PT, 0.75 * h / PT) for t in texts)
        needed = max(measure.height(t, font, size, (cw - 2 * pad) / PT) for t in texts) * PT + 2 * pad
        if needed > h or size < 15 and not self.body.exact or self.too_big(texts, size, (cw - 2 * pad) / PT):
            return None
        height = int(min(h, max(needed + 0.4 * IN, 0.6 * h)))
        y += 0 if panel else int((h - needed) * 0.25)

        def draw(s):
            for i, t in enumerate(texts):
                left = x + i * (cw + gap)
                if panel:
                    self.shape(s, (left, y, cw, height), self.look.panel, self.look.rounded)
                else:
                    self.rule(s, left, y, cw)
                self.text(s, (left + pad, y + (pad or int(0.25 * IN)), cw - 2 * pad, height - 2 * pad), [self._marked(t, numbers[i], size)], size, self.look.ink, paper=self.paper_of_cards)
        return draw

    def _columns(self, texts, numbers, area):
        return self._rows(texts, numbers, area, columns=2)

    def _rows(self, texts, numbers, area, columns=None, biggest=22):
        x, y, w, h = area
        n, font, panel = len(texts), self.body.font, self.look.cards == "panel"
        columns = columns or (2 if n >= 6 else 1)
        gap, pad = (int(0.16 * IN), int(0.28 * IN)) if panel else (0, 0)
        side = GAP if panel else int(0.5 * IN)
        rows = math.ceil(n / columns)
        cw = (w - side * (columns - 1)) // columns
        row = min((h - gap * (rows - 1)) // rows, int(1.5 * IN))
        size = min(measure.fit(t, font, *self.sizes(biggest, SMALLEST_TEXT), (cw - 2 * pad) / PT, row / PT - 12) for t in texts)
        if any(measure.height(t, font, size, (cw - 2 * pad) / PT) * PT > row - 6 * PT for t in texts) \
                or size < (14 if biggest > 18 else SMALLEST_TEXT) and not self.body.exact or self.too_big(texts, size, (cw - 2 * pad) / PT):
            return None

        def draw(s):
            for i, t in enumerate(texts):
                left, top = x + i // rows * (cw + side), y + i % rows * (row + gap)
                if panel:
                    self.shape(s, (left, top, cw, row), self.look.panel, self.look.rounded)
                elif i % rows:
                    self.rule(s, left, top, cw)
                self.text(s, (left + pad, top, cw - 2 * pad, row), [self._marked(t, numbers[i], size)], size, self.look.ink, anchor="ctr", paper=self.paper_of_cards)
        return draw

    # ── something to look at, with or without text beside it ─────────────────────────────────────
    def visual_slide(self, title, item: Item, texts, notes="") -> list:
        """Picture, chart or small table with statements beside it. Returns the statements that found no room."""
        area = self.look.content.area
        x, y, w, h = area
        if item.kind == "image":
            try:
                with Image.open(io.BytesIO(item.image)) as im:
                    shape = im.width / im.height
            except Exception:  # noqa: BLE001 - PIL raises many types for broken files
                self.warnings.append(f"An embedded image ({item.image_ext}) could not be read and was skipped.")
                return texts
        texts, rest = list(texts), []
        if texts and self.form == "below":
            for top in (int(0.56 * h), int(0.48 * h)):
                draw = self._cards(texts, [headline_number(t) for t in texts], (x, y + top + int(0.2 * IN), w, h - top - int(0.2 * IN)))
                if draw:
                    break
            if draw:
                s, _ = self.content(title, notes, composed=True)
                draw(s)
                self.draw_visual(s, item, (x, y, w, top))
                return rest
        if texts and not self.form and self.look.own and item.kind == "image" and w < 1.6 * h and shape > 1.5 and len(texts) <= 3:
            top = min(int(0.5 * h), int(w / shape) + int(0.4 * IN))      # a narrow slide: the picture above, the text below
            draw = self._cards(texts, [headline_number(t) for t in texts], (x, y + top + int(0.2 * IN), w, h - top - int(0.2 * IN)))
            if draw:
                s, _ = self.content(title, notes, composed=True)
                draw(s)
                self.draw_visual(s, item, (x, y, w, top))
                return rest
        if texts and not self.form and not self.look.own and item.kind != "table" and w < min(7.5 * IN, 1.9 * h) and (item.kind == "chart" or shape > 1.2):
            room = self.text_box_area(area)              # a narrow example: the text above, the picture below
            size = next((z for z in _sizes(*self.sizes(min(self.body.size, 20), 12)) if self.list_height([(t, 0) for t in texts], z, room[2], self.body) <= (0.62 if self.body.exact else 0.5) * h), None)
            if size is not None:
                top = int(self.list_height([(t, 0) for t in texts], size, room[2], self.body) + 0.12 * IN)
                s, _ = self.content(title, notes)
                self.list_slide(s, [(t, 0) for t in texts], size, (room[0], room[1], room[2], top))
                self.draw_visual(s, item, (x, y + top + int(0.15 * IN), w, h - top - int(0.15 * IN)))
                return rest
        if texts:
            few = item.kind == "chart" and len(item.chart["series"]) == 1 and len(item.chart["categories"]) <= 3
            share = 0.42 if few else 0.52
            if item.kind == "image":
                share = min(0.56, max(0.3, shape * h * 0.9 / w))
            if self.body.exact and item.kind != "table":     # a chosen size stays, so the picture gives way
                share = next((v for v in (share, share - 0.08, share - 0.16) if self.fits_left(texts, area, v)), share)
            if self.form == "big" and w > 8 * IN:
                share = min(0.7, share + 0.15)
            side = int(w * share)
            other = self.form == "left"                  # the picture stands left of the text
            left = (x + (side + int(0.45 * IN)) * other, y, w - side - int(0.45 * IN), h)
            room = self.text_box_area(left) if not self.look.own else left
            base = min(self.body.size, 20)
            while texts:
                if self.look.own:
                    draw = self._rows(texts, [headline_number(t) for t in texts], left, columns=1, biggest={1: 24, 2: 22, 3: 20}.get(len(texts), 18))
                    ok = draw is not None
                else:
                    size = next((z for z in _sizes(*self.sizes(base, max(12, min(SMALLEST_TEXT, base)))) if self.list_height([(t, 0) for t in texts], z, room[2], self.body) <= room[3]
                                 and not self.too_big(texts, z, room[2] / PT - 21)), None)
                    ok = size is not None
                if ok:
                    break
                rest.insert(0, texts.pop())
            if texts:
                s, _ = self.content(title, notes, composed=self.look.own)
                if self.look.own:
                    draw(s)
                else:
                    self.list_slide(s, [(t, 0) for t in texts], size, room)
                self.draw_visual(s, item, (x if other else x + w - side, y, side, h))
                return rest
        s, _ = self.content(title, notes)
        self.draw_visual(s, item, area)
        return rest

    def fits_left(self, texts, area, share) -> bool:
        """Do all statements fit beside a visual with this share of the width?"""
        x, y, w, h = area
        left = (x, y, w - int(w * share) - int(0.45 * IN), h)
        size = self.body.size
        if self.look.own:
            return self._rows(texts, [None] * len(texts), left, columns=1) is not None
        room = self.text_box_area(left)
        return self.list_height([(t, 0) for t in texts], size, room[2], self.body) <= room[3] and not self.too_big(texts, size, room[2] / PT - 21)

    def draw_visual(self, slide, item, box):
        self.mark(item.kind, box, item.chart["type"] if item.kind == "chart" else "")
        if item.kind == "chart":
            self.chart(slide, item.chart, box)
        elif item.kind == "table":
            self.table(slide, item.rows, box, None, item.header)
        else:
            self.picture(slide, item, box)

    def mark(self, kind, box, type=""):
        """Notes for the window where the picture, chart or table stands, so a click can swap it."""
        self.parts[-1]["visual"] = {"kind": kind, "type": type, "at": self.item, "box": [round(100 * v / full, 2) for v, full in zip(box, (self.W, self.H, self.W, self.H))]}

    def picture(self, slide, item, box):
        x, y, w, h = box
        with Image.open(io.BytesIO(item.image)) as im:
            iw, ih = im.size
        want = self.want("caption")
        font, small = want.font or self.body.font, want.size or 12
        cap = int(measure.height(item.text, font, small, w / PT) * PT + 0.12 * IN) if item.text else 0
        scale = min(w / iw, (h - cap) / ih)
        pw, ph = int(iw * scale), int(ih * scale)
        left = x + (w - pw) // 2
        top = y + max(0, (h - cap - ph) // 2) // (1 if w > 0.8 * self.W else 3)
        try:
            slide.shapes.add_picture(io.BytesIO(item.image), left, top, pw, ph)
        except Exception:  # noqa: BLE001 - a format PowerPoint does not take, like WebP
            out = io.BytesIO()
            with Image.open(io.BytesIO(item.image)) as im:
                im.convert("RGBA").save(out, "PNG")
            slide.shapes.add_picture(out, left, top, pw, ph)
        if item.text:
            self.text(slide, (x, top + ph + int(0.08 * IN), w, cap), [[(item.text, {})]], small, self.look.muted, font=font, align="ctr" if pw < 0.95 * w else "l", part="caption")

    # ── tables ───────────────────────────────────────────────────────────────────────────────────
    def table_plan(self, rows, box):
        """[(font size, column widths, row heights, rows)], one entry per slide."""
        x, y, w, h = box
        want, most = self.want("table"), max(map(len, rows))
        rows = [[*r, *[""] * (most - len(r))] for r in rows]            # merged cells can leave a row with fewer
        ncols, font = len(rows[0]), want.font or self.body.font
        pad = 14                                       # points left and right of a cell's text together
        biggest = 16 if ncols <= 5 else 14
        if want.size:
            biggest = want.size
        elif self.body.exact:                          # cells never bigger than the statements
            biggest = max(9, min(biggest, self.body.size))
        for size in _sizes(biggest, min(biggest, 9 if ncols > 6 else 11)):
            want = [max(measure.width(r[c], font, size, True) for r in rows) * 1.05 + pad for c in range(ncols)]
            word = [max((measure.width(t, font, size, True) for r in rows for t in r[c].split()), default=10) * 1.05 + pad for c in range(ncols)]
            total, room = sum(want), w / PT
            if total <= room:
                widths = [v * (room / total if total > 0.6 * room else 1.0) for v in want]
                if total <= 0.6 * room:
                    widths = [v + (max(total, 0.75 * room) - total) / ncols for v in want]
            else:                                      # long columns share what the short ones leave
                widths = [min(v, room / ncols) for v in want]
                spare, hungry = room - sum(widths), [max(0, v - u) for v, u in zip(want, widths)]
                widths = [u + spare * g / (sum(hungry) or 1) for u, g in zip(widths, hungry)]
                least = [min(k, room / 3) for k in word]
                widths = [max(u, k) for u, k in zip(widths, least)]
                over, loose = sum(widths) - room, [u - k for u, k in zip(widths, least)]
                if over > 0:                           # taken from columns that still have room to wrap
                    widths = [u - over * g / sum(loose) for u, g in zip(widths, loose)] if sum(loose) > over else [u * room / sum(widths) for u in widths]
            heights = [max(measure.height(r[c], font, size, widths[c] - pad, i == 0) for c in range(ncols)) + 0.75 * size for i, r in enumerate(rows)]
            if sum(heights) <= h / PT:
                return [(size, widths, heights, rows)]
            if size <= 12 and len(rows) > 12:
                break
        pages, cur, used = [], [], heights[0]
        for r, height in zip(rows[1:], heights[1:]):
            if cur and used + height > h / PT:
                pages.append(cur)
                cur, used = [], heights[0]
            cur.append((r, height))
            used += height
        pages.append(cur)
        if len(pages) > 1 and len(pages[-1]) < len(pages[-2]) // 2:      # no lonely row on the last slide
            pages[-2:] = _even(pages[-2] + pages[-1], 2, lambda p: p[1])
        return [(size, widths, [heights[0]] + [v for _, v in p], [rows[0]] + [r for r, _ in p]) for p in pages]

    def table_slides(self, title, rows, notes="", header=True):
        ncols = min(max(len(r) for r in rows), 15)
        if max(len(r) for r in rows) > 15:
            self.warnings.append("A table with more than 15 columns was cut to its first 15 columns.")
        rows = [[_clean(c) for c in (r + [""] * ncols)[:ncols]] for r in rows]
        area = self.look.content.area
        pages = self.table_plan(rows, area)
        for i, plan in enumerate(pages):
            s, _ = self.content(_part(title, i, len(pages)), notes if i == 0 else "")
            self.mark("table", area)
            self.table(s, rows, area, plan, header)

    def table(self, slide, rows, box, plan=None, header=True):
        size, widths, heights, rows = plan or self.table_plan(rows, box)[0]
        ncols = len(rows[0])
        frame = slide.shapes.add_table(len(rows), ncols, int(box[0]), int(box[1]), int(sum(widths) * PT), int(sum(heights) * PT))
        tbl = frame.table
        properties = tbl._tbl.tblPr
        properties.set("bandRow", "0")
        properties.set("firstRow", str(int(header)))
        properties.find(qn("a:tableStyleId")).text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"       # "no style, no grid"
        paper, accent = self.look.content.paper, self.look.accents[0]
        want, font = self.want("table", paper), self.want("table").font or self.body.font
        solid = header and (not (self.look.own and self.look.cards == "line") or bool(want.fill))
        head_color = want.fill or (accent if C.contrast(accent, paper) >= 2 else self.look.ink) if solid else None
        if solid:                                      # white where it reads well, otherwise the darkest or lightest color of the deck
            head_text = "FFFFFF" if C.contrast("FFFFFF", head_color) >= 4 else max((paper, self.look.ink), key=lambda v: C.contrast(v, head_color))
        else:
            head_text = C.readable(accent, paper)
        line = C.mix(self.look.ink, paper, 0.8)
        numeric = [sum(bool(re.search(r"\d", r[c])) and not re.search(r"[^\W\d_]{4,}", r[c]) for r in rows[1:]) > 0.6 * max(len(rows) - 1, 1) for c in range(ncols)]
        for c, v in enumerate(widths):
            tbl.columns[c].width = Emu(int(v * PT))
        for i, row in enumerate(rows):
            tbl.rows[i].height = Emu(int(heights[i] * PT))
            for c, text in enumerate(row):
                cell = tbl.cell(i, c)
                cell.margin_left = cell.margin_right = Emu(7 * PT)
                cell.margin_top = cell.margin_bottom = Emu(int(0.3 * size * PT))
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                p = cell.text_frame.paragraphs[0]
                p.alignment = PP_ALIGN.RIGHT if numeric[c] and c else PP_ALIGN.LEFT
                r = p.add_run()
                r.text = text
                top = header and i == 0
                r.font.size, r.font.name, r.font.bold = Pt(size), font, top or not header and c > 0 or bool(row) and row[0] in self.strong
                r.font.color.rgb = _rgb(head_text if top or not header and c else self.look.ink)
                self.dress(r._r.get_or_add_rPr(), want.model_copy(update={"color": ""}) if top and solid else want)      # the header keeps its readable color
                if want.align:
                    p.alignment = {"l": PP_ALIGN.LEFT, "ctr": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[want.align]
                if i == 0 and head_color:
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = _rgb(head_color)
                else:
                    cell.fill.background()
                if i or not solid:
                    pr = cell._tc.get_or_add_tcPr()
                    pr.insert(0, parse_xml(f'<a:lnB {nsdecls("a")} w="{9525 if i or not header else 19050}"><a:solidFill><a:srgbClr val="{line if i or not header else head_text}"/></a:solidFill></a:lnB>'))

        self.note("table", (box[0], box[1], int(sum(widths) * PT), int(sum(heights) * PT)), want, font, size, self.look.ink, paper)

    # ── charts ───────────────────────────────────────────────────────────────────────────────────
    def chart(self, slide, spec, box):
        x, y, w, h = map(int, box)
        look, kind, series, cats = self.look, spec["type"], spec["series"], [_clean(str(c)) for c in spec["categories"]]
        paper, unit, want = look.content.paper, _clean(spec.get("unit") or ""), self.want("chart", look.content.paper)
        font, whole, accents = want.font or self.body.font, (x, y, w, h), look.accents
        if want.fill:
            accents = [want.fill] + [c for c in accents if C.distance(c, want.fill) > 60]
        percent = unit.strip() == "%"
        name = _clean(spec.get("label") or "")
        above = f"{name}, {unit}" if name and unit and not percent and len(name) <= 60 and unit.lower() not in name.lower() else name or ("" if percent else unit)      # the unit stands above the chart, where people look first
        if above:
            self.text(slide, (x, y, w, int(0.3 * IN)), [[(above, {})]], measure.fit(above, font, want.size or 13, min(want.size or 10, 10), w / PT, 60, max_lines=1), look.muted, font=font, part="chart")
            self.parts[-1]["parts"].pop()              # it counts as a piece of the chart
            top = int(max(0.34 * IN, 1.5 * (want.size or 0) * PT))
            y, h = y + top, h - top
        data = CategoryChartData()
        data.categories = cats
        for ser in series:
            data.add_series(_clean(ser["name"]), ser["values"])
        long_names = max(len(c) for c in cats) * len(cats) * 7 > w / PT * 0.95
        flat = kind == "bar" and (long_names or len(cats) > 9) and len(cats) * len(series) <= 24
        kinds = {"bar": XL_CHART_TYPE.BAR_CLUSTERED if flat else XL_CHART_TYPE.COLUMN_CLUSTERED, "line": XL_CHART_TYPE.LINE_MARKERS, "pie": XL_CHART_TYPE.DOUGHNUT}
        chart = slide.shapes.add_chart(kinds[kind], x, y, w, h, data).chart
        chart.has_title = False
        chart.font.size, chart.font.name, chart.font.color.rgb = Pt(13), font, _rgb(look.ink)
        chart.has_legend = kind == "pie" or len(series) > 1
        if chart.has_legend:
            chart.legend.position = XL_LEGEND_POSITION.RIGHT if kind == "pie" and w > 6 * IN else XL_LEGEND_POSITION.BOTTOM if kind == "pie" else XL_LEGEND_POSITION.TOP
            chart.legend.include_in_layout = False
            chart.legend.font.size = Pt(15 if kind == "pie" else 14)
        plot = chart.plots[0]
        digits = max((len(str(v).split(".")[1]) if v is not None and "." in str(v) and not str(v).endswith(".0") else 0 for s in series for v in s["values"]), default=0)
        rest = ("." + "0" * min(digits, 3) if digits else "") + ('"%"' if percent else "")
        number = f"#,##0{rest}"
        if spec.get("gaps") and not any(v is not None and v < 0 for s in series for v in s["values"]):         # 12 345 like in the report, whatever Windows does
            number = f"[>=1000000]#\\ ###\\ ##0{rest};[>=1000]#\\ ##0{rest};0{rest}"
        labels = kind == "pie" or len(cats) * len(series) <= (16 if w > 6 * IN else 10) and not (kind == "line" and len(cats) > 8)      # the line would run through them
        if labels:
            plot.has_data_labels = True
            dl = plot.data_labels
            dl.number_format, dl.number_format_is_linked = number, False
            dl.show_value, dl.font.size, dl.font.name = True, Pt(12 if len(cats) * len(series) > 8 else 13), font
            dl.font.color.rgb = _rgb(look.ink)
            if kind == "bar":
                dl.position = XL_LABEL_POSITION.OUTSIDE_END
            elif kind == "line":
                dl.position = XL_LABEL_POSITION.ABOVE
            dl._element.find(qn("c:txPr")).find(qn("a:bodyPr")).set("wrap", "none")       # PowerPoint would break "820,800" in two
        if kind == "pie":
            total = len(cats)
            shades = [accents[i % len(accents)] if i < len(accents) else C.mix(accents[i % len(accents)], paper, 0.45) for i in range(total)]
            for i, color in enumerate(shades):
                pt = plot.series[0].points[i]
                pt.format.fill.solid()
                pt.format.fill.fore_color.rgb = _rgb(color)
                pt.format.line.color.rgb = _rgb(paper)
                pt.data_label.font.color.rgb = _rgb(C.readable("FFFFFF", color, 3))
                pt.data_label.font.size, pt.data_label.font.bold = Pt(13), True
                label = pt.data_label._dLbl                # a label with its own color forgets the number format
                if label.find(qn("c:numFmt")) is None:
                    label.insert(1, parse_xml(f'<c:numFmt {nsdecls("c")} formatCode="{number.replace(chr(34), "&quot;")}" sourceLinked="0"/>'))
            hole = plot._element.find(qn("c:holeSize"))
            if hole is not None:
                hole.set("val", "52")
            return self.letter_chart(chart, want, font, whole, paper)
        for i, ser in enumerate(plot.series):
            color = accents[i % len(accents)]
            if kind == "line":
                ser.smooth = False
                ser.format.line.color.rgb, ser.format.line.width = _rgb(color), Pt(2.5)
                ser.marker.format.fill.solid()
                ser.marker.format.fill.fore_color.rgb = _rgb(color)
                ser.marker.format.line.color.rgb = _rgb(color)
            else:
                ser.format.fill.solid()
                ser.format.fill.fore_color.rgb = _rgb(color)
                ser.invert_if_negative = False
        if kind == "bar":
            plot.gap_width, plot.overlap = 60 if len(series) == 1 else 70, -5 if len(series) > 1 else 0
        grid = _rgb(C.mix(look.ink, paper, 0.85))
        value, category = chart.value_axis, chart.category_axis
        value.has_major_gridlines = not labels
        if labels:
            value.visible = False
        else:
            value.major_gridlines.format.line.color.rgb = grid
            value.format.line.fill.background()
            biggest = max((abs(v) for s in series for v in s["values"] if v is not None), default=0)
            value.tick_labels.number_format, value.tick_labels.number_format_is_linked = (re.sub(r"\.0+", "", number) if biggest >= 10 else number), False
            value.tick_labels.font.size = Pt(12)
        if kind == "bar" and all((v or 0) >= 0 for s in series for v in s["values"]):
            value.minimum_scale = 0
        category.format.line.color.rgb = _rgb(C.mix(look.ink, paper, 0.6))
        category.major_tick_mark = XL_TICK_MARK.NONE
        category.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        category.tick_labels.font.size = Pt(13)
        category.has_major_gridlines = False
        if flat:
            category.reverse_order = True
        return self.letter_chart(chart, want, font, whole, paper)

    def letter_chart(self, chart, want, font, box, paper):
        """All words and numbers of a chart in the chosen format."""
        kept = {id(e) for label in chart._chartSpace.iter(qn("c:dLbl")) for e in label.iter(qn("a:defRPr"))}      # numbers inside a pie keep their readable color
        for rpr in chart._chartSpace.iter(qn("a:defRPr")):
            self.dress(rpr, want.model_copy(update={"color": ""}) if id(rpr) in kept else want)
            if want.size:
                rpr.set("sz", str(int(want.size * 100)))
        self.note("chart", box, want, font, want.size or 13, self.look.ink, paper)
        self.parts[-1]["parts"][-1]["fill"] = f"#{want.fill or self.look.accents[0]}"

    # ══ a section of the plan ════════════════════════════════════════════════════════════════════
    def add_section(self, sec: Section):
        if not sec.items and sec.picture is None:
            return self.section_slide(sec.title, sec.notes)
        start, notes, count = self.n, [sec.notes], [0]

        def note():
            n, notes[0] = notes[0], ""
            return n

        items = list(sec.items)
        visuals = [i for i in items if i.kind in ("chart", "image") or i.kind == "table" and i.rows]
        words = [i for i in items if i.kind in ("bullet", "para") and i.text.strip()]
        if sec.picture is not None:
            visuals.insert(0, sec.picture)
        self.form, self.item = sec.form, 0
        simple = all(i.kind == "bullet" and i.level == 0 for i in words)
        if len(visuals) == 1 and simple and self._fits_beside(visuals[0]):
            rest = self.visual_slide(sec.title, visuals[0], [i.text for i in words], note())
            if rest:
                self.text_slides(sec.title, [(t, 0, "bullet") for t in rest])
        else:                                             # keep the order of the document
            buf = []

            def flush():
                if buf:
                    self.text_slides(sec.title, [(i.text, i.level if i.kind == "bullet" else 0, i.kind) for i in buf], note())
                    buf.clear()
            own = [sec.picture] if sec.picture is not None else []
            table = own and own[0].kind == "table"        # a big table follows the statements, under its own name
            for it in items + own if table else own + items:
                if it.kind in ("bullet", "para"):
                    if it.text.strip():
                        buf.append(it)
                    continue
                flush()
                self.item = next((n for n, v in enumerate(visuals) if v is it), 0)
                if it.kind == "table" and it.rows:
                    self.table_slides(it.text or sec.title, it.rows, note(), it.header)
                elif it.kind == "chart" and it.chart or it.kind == "image" and it.image:
                    self.visual_slide(sec.title, it, [], note())
            flush()
        count[0] = self.n - start
        return None

    def _fits_beside(self, item):
        if item.kind != "table":
            return True
        x, y, w, h = self.look.content.area
        n = max(len(r) for r in item.rows)
        rows, side = [[_clean(c) for c in (r + [""] * n)[:n]] for r in item.rows], int(w * 0.52)
        if n == 4 and sum(max(measure.width(r[c], self.body.font, 12, True) for r in rows) + 14 for c in range(n)) > side / PT:
            return False
        return n <= 4 and len(self.table_plan(rows, (x, y, side, h))) == 1


def _sizes(biggest, smallest):
    size = biggest
    while size > smallest:
        yield size
        size -= 1
    yield smallest


def _even(items, n, weight):
    """n groups of about the same weight, in order."""
    weights = [weight(i) for i in items]
    goal, groups, cur, used = sum(weights) / n, [], [], 0.0
    for i, (it, v) in enumerate(zip(items, weights)):
        left = len(items) - i
        if cur and len(groups) < n - 1 and (used + v / 2 > goal or left <= n - 1 - len(groups)):
            groups.append(cur)
            cur, used = [], 0.0
        cur.append(it)
        used += v
    return groups + [cur]


def p_index(body):
    return len(body.findall(qn("a:p")))


def _part(title, i, n):
    return f"{title} ({i + 1}/{n})" if n > 1 else title


def build_pptx(plan: Plan, template: Optional[Path], out: Path, design: str = "", follow: str = "", formats: Optional[dict] = None) -> dict:
    """Writes the file. Returns what stands where on each slide and a fingerprint of how it looks."""
    plan = replace(plan, title=unbroken(plan.title), subtitle=unbroken(plan.subtitle), sections=[
        replace(s, title=unbroken(s.title), items=[replace(i, text=unbroken(i.text)) if i.kind in ("bullet", "para") else i for i in s.items]) for s in plan.sections])
    w = DeckWriter(template, plan.title, design, plan.mood, follow, formats)
    w.same_titles([s.title for s in plan.sections if s.items or s.picture is not None])
    w.use(0, "cover", plan.title)
    w.title_slide(plan.title, plan.subtitle, plan.notes)
    turn = 0
    for i, sec in enumerate(plan.sections):
        w.use(turn, str(i), sec.title)
        w.strong = {x for it in [*sec.items, sec.picture] if it is not None for x in it.strong}
        w.add_section(sec)
        turn += bool(sec.items or sec.picture is not None)
    if w.small_titles:
        w.warnings.append(f"{'One title does' if w.small_titles == 1 else f'{w.small_titles} titles do'} not fit in the chosen size and {'is' if w.small_titles == 1 else 'are'} smaller.")
    if w.small_text:
        w.warnings.append("Some text does not fit in the chosen size and is smaller.")
    if plan.logo:
        missing = add_logo(w.prs, plan.logo)
        if missing:
            w.warnings.append(f"No free corner for the logo on slide{'s' if len(missing) > 1 else ''} {', '.join(map(str, missing))}.")
    w.prs.save(str(out))
    return {"slides": w.n, "warnings": w.warnings, "parts": w.parts, "prints": fingerprints(w.prs)}


def fingerprints(prs) -> list:
    """Two slides with the same fingerprint look the same, so one picture is enough for both."""
    def of(part, seen):
        if part.partname in seen or part.partname.endswith(".xlsx"):
            return b""
        seen.add(part.partname)
        inner = [r.rId.encode() + of(r.target_part, seen) for r in sorted(part.rels.values(), key=lambda r: r.rId) if not r.is_external and not r.reltype.endswith(("/slideLayout", "/slideMaster", "/notesSlide", "/slide", "/package"))]
        return hashlib.sha1(b"".join([part.blob, *inner])).digest()

    backs, out = {}, []
    for slide in prs.slides:
        layout = slide.slide_layout
        key = layout.part.partname
        if key not in backs:
            backs[key] = of(layout.part, set()) + of(layout.slide_master.part, set())
        out.append(hashlib.sha1(of(slide.part, set()) + backs[key]).hexdigest())
    return out
