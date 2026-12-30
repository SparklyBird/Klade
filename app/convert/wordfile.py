"""A Word file from the layout of a PDF. Real paragraphs, lists, headings and tables, so it can be changed like any other."""
import copy
import io
import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Pt, RGBColor

from .. import spelling
from .layout import DOTS, PAGE, PAGES, Cell, Layout, Look, Par, Picture, Prose, Tab, high

_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_TONGUES = {"lv": "lv-LV", "ru": "ru-RU", "en": "en-GB"}
_twips = lambda points: str(int(round(points * 20)))


def _e(tag: str, **attributes):
    e = OxmlElement(f"w:{tag}")
    for k, v in attributes.items():
        e.set(qn(f"w:{k}"), str(v))
    return e


class _Writer:
    def __init__(self, layout: Layout):
        self.layout, self.doc = layout, Document()
        self.font = layout.look.font or "Calibri"
        self.styles, self.pictures = {}, 0
        self._dress()

    # ── the looks ────────────────────────────────────────────────────────────────────────────────
    def _dress(self):
        """Most of the text is written in the usual style, and every level of headings has its own"""
        base = self.layout.look
        self.styles[0] = Look(base.size, False, False, base.font, "")
        self._style("Normal", self.styles[0])
        found = {}
        for leaf in self.layout.leaves:
            for p in leaf.items:
                for q in p.items if isinstance(p, Prose) else [p]:
                    for t, k in q.runs if isinstance(q, Par) and q.level else []:
                        key = Look(k.size, k.bold, k.italic, k.font, k.ink)
                        some = found.setdefault(q.level, {})
                        some[key] = some.get(key, 0) + len(t)
        for level, some in found.items():
            self.styles[level] = max(some, key=some.get)
            self._style(f"Heading {level}", self.styles[level])
        self._style("List Bullet", None)
        self._bullets()
        settings = self.doc.settings.element
        for old in settings.findall(qn("w:compat")):
            settings.remove(old)
        compat = _e("compat")                                   # as Word of today, not "Compatibility Mode"
        compat.append(_e("compatSetting", name="compatibilityMode", uri="http://schemas.microsoft.com/office/word", val="15"))
        after = [qn(f"w:{t}") for t in ("rsids", "mathPr", "attachedSchema", "themeFontLang", "clrSchemeMapping", "doNotIncludeSubdocsInStats", "shapeDefaults", "decimalSymbol", "listSeparator")] + ["{http://schemas.openxmlformats.org/officeDocument/2006/math}mathPr"]
        at = next((e for e in settings if e.tag in after), None)
        settings.append(compat) if at is None else at.addprevious(compat)

    def _bullets(self):
        """A list of its own, without tab stops that would pull the words away from where they stood"""
        numbers = self.doc.part.numbering_part.element
        most = lambda tag, key: max((int(x.get(qn(key))) for x in numbers.findall(qn(tag))), default=0) + 1
        list_, num = most("w:abstractNum", "w:abstractNumId"), most("w:num", "w:numId")
        whole = _e("abstractNum", abstractNumId=list_)
        whole.append(_e("multiLevelType", val="hybridMultilevel"))
        whole.append(level := _e("lvl", ilvl=0))
        for x in (_e("start", val=1), _e("numFmt", val="bullet"), _e("lvlText", val="\u2022"), _e("lvlJc", val="left"), pr := _e("pPr"), look := _e("rPr")):
            level.append(x)
        pr.append(_e("ind", left=280, hanging=280))
        look.append(self._fonts("Arial"))
        first = numbers.find(qn("w:num"))
        numbers.append(whole) if first is None else first.addprevious(whole)
        numbers.append(one := _e("num", numId=num))
        one.append(_e("abstractNumId", val=list_))
        for x in self.doc.styles["List Bullet"].element.iter(qn("w:numId")):
            x.set(qn("w:val"), str(num))

    def _style(self, name: str, look):
        style = self.doc.styles[name]
        f = style.paragraph_format
        f.space_before = f.space_after = Pt(0)
        f.line_spacing = 1.0
        for old in style.element.iter(qn("w:contextualSpacing")):
            old.set(qn("w:val"), "0")
        if look is None:
            return
        font = style.font
        r = style.element.get_or_add_rPr()
        for old in r.findall(qn("w:rFonts")):
            r.remove(old)
        r.insert(0, self._fonts(look.font or self.font))
        font.size, font.bold, font.italic = Pt(look.size), look.bold, look.italic
        font.color.rgb = RGBColor.from_string(look.ink or "000000")

    @staticmethod
    def _fonts(name: str):
        return _e("rFonts", ascii=name, hAnsi=name, cs=name, eastAsia=name)

    # ── words ────────────────────────────────────────────────────────────────────────────────────
    def _run(self, text: str, look: Look, base: Look) -> list:
        r, pr = _e("r"), _e("rPr")
        if look.font and look.font != (base.font or self.font):
            pr.append(self._fonts(look.font))
        if look.bold != base.bold:
            pr.append(_e("b") if look.bold else _e("b", val="0"))
        if look.italic != base.italic:
            pr.append(_e("i") if look.italic else _e("i", val="0"))
        if look.ink != base.ink:
            pr.append(_e("color", val=look.ink or "000000"))
        if look.size != base.size:
            pr.append(_e("sz", val=int(round(look.size * 2))))
        if look.under:
            pr.append(_e("u", val="single"))
        if len(pr):
            r.append(pr)
        out = []
        for part in re.split(f"([{PAGE}{PAGES}\t])", _BAD.sub("", text)):
            if part in (PAGE, PAGES):
                field = _e("fldSimple", instr=" PAGE " if part == PAGE else " NUMPAGES ")
                field.append(self._bare(r, "1"))
                out.append(field)
            elif part == "\t":
                own = self._bare(r, None)
                own.append(_e("tab"))
                out.append(own)
            elif part:
                out.append(self._bare(r, part))
        return out

    @staticmethod
    def _bare(like, text):
        import copy
        r = copy.deepcopy(like)
        if text is not None:
            t = _e("t")
            t.text = text
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            r.append(t)
        return r

    def par(self, p: Par, wide: float, after: float = 0):
        """The element of one paragraph. wide: how much room there is"""
        out, pr = _e("p"), _e("pPr")
        base = self.styles.get(p.level) or self.styles[0]
        bullet = bool(p.mark) and (p.mark in DOTS or p.mark in "-\u2013\u2014\u00b7*+")
        if p.level:
            pr.append(_e("pStyle", val=f"Heading{p.level}"))
        elif bullet:
            pr.append(_e("pStyle", val="ListBullet"))
        if p.level:
            pr.append(_e("keepNext"))
        if p.new_page:
            pr.append(_e("pageBreakBefore"))
        if p.rule or p.roof:
            pr.append(border := _e("pBdr"))
            if p.roof:
                border.append(_e("top", val="single", sz="4", space=int(p.lift), color=p.roof))
            if p.rule:
                border.append(_e("bottom", val="single", sz="4", space=int(p.away), color=p.rule))
        if p.fill:
            pr.append(_e("shd", val="clear", color="auto", fill=p.fill))
        tabs, runs, left, first = _e("tabs"), [], p.left, p.first
        mark = "" if bullet or not p.mark else p.mark
        if p.parts:
            if not p.mark:
                left = max(0, p.parts[0][1])
            for i, (some, x0, x1) in enumerate(p.parts):
                if i:
                    ends = i == len(p.parts) - 1 and wide - x1 < 6
                    tabs.append(_e("tab", val="right" if ends else "left", pos=_twips(wide if ends else x0)))
                    runs.append(("\t", some[0][1]))
                runs += some
        else:
            runs = list(p.runs)
        if p.leader:
            tabs.append(_e("tab", val="right", leader="dot", pos=_twips(wide)))
            runs += [(f"\t{p.leader}", runs[-1][1] if runs else base)]
        if mark:
            runs = [(f"{mark}\t", runs[0][1] if runs else base), *runs]
            if first >= 0:
                tabs.insert(0, _e("tab", val="left", pos=_twips(left + first + 18)))
        if len(tabs):
            tabs[:] = sorted(tabs, key=lambda t: int(t.get(qn("w:pos"))))
            pr.append(tabs)
        spacing = {k: _twips(v) for k, v in (("before", p.before), ("after", after)) if v >= 0.5}
        if abs(p.lines - 1) > 0.02:
            spacing |= {"line": str(int(round(240 * p.lines))), "lineRule": "auto"}
        if spacing:
            pr.append(_e("spacing", **spacing))
        if bullet and first >= 0:
            left, first = max(left, 14), -14
        indent = {}
        if left >= 0.5 or bullet:
            indent["left"] = _twips(left)
        if abs(p.right) >= 1:
            indent["right"] = _twips(p.right)
        if first <= -0.5:
            indent["hanging"] = _twips(-first)
        elif first >= 0.5:
            indent["firstLine"] = _twips(first)
        if indent:
            pr.append(_e("ind", **indent))
        if p.align:
            pr.append(_e("jc", val={"justify": "both"}.get(p.align, p.align)))
        if bullet and p.dot and (p.dot.ink or p.dot.size != base.size):         # a dot looks like the end of its paragraph
            pr.append(sign := _e("rPr"))
            if p.dot.ink:
                sign.append(_e("color", val=p.dot.ink))
            sign.append(_e("sz", val=int(round(p.dot.size * 2))))
        if len(pr):
            out.append(pr)
        for text, look in runs:
            out.extend(self._run(text, look, base))
        if p.picture:
            out.append(self._drawing(p.picture, min(wide - p.left, p.picture.box[2] - p.picture.box[0])))
        for x in p.extra:
            out.append(self._anchored(x))
        return out

    # ── pictures ─────────────────────────────────────────────────────────────────────────────────
    def _drawing(self, x: Picture, wide: float):
        """A run with the picture in the line"""
        self.pictures += 1
        paragraph = self.doc.add_paragraph()                    # python-docx puts it into the package, then the run moves
        run = paragraph.add_run()
        run.add_picture(io.BytesIO(x.data), width=Pt(max(4, wide)))
        r = run._r
        paragraph._p.getparent().remove(paragraph._p)
        return r

    def _anchored(self, x: Picture):
        r = self._drawing(x, x.box[2] - x.box[0])
        inline = next(r.iter(qn("wp:inline")))
        emu = lambda v: str(int(v * 12700))
        anchor = parse_xml(f'<wp:anchor {nsdecls("wp", "a", "pic", "r")} distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="{self.pictures}" behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1">'
                           f'<wp:simplePos x="0" y="0"/><wp:positionH relativeFrom="page"><wp:posOffset>{emu(x.box[0])}</wp:posOffset></wp:positionH>'
                           f'<wp:positionV relativeFrom="page"><wp:posOffset>{emu(x.box[1])}</wp:posOffset></wp:positionV></wp:anchor>')
        parts = {c.tag: c for c in inline}
        anchor.append(parts[qn("wp:extent")])
        anchor.append(parse_xml(f'<wp:wrapNone {nsdecls("wp")}/>'))
        for tag in ("wp:docPr", "wp:cNvGraphicFramePr", "a:graphic"):
            if qn(tag) in parts:
                anchor.append(parts[qn(tag)])
        inline.getparent().replace(inline, anchor)
        return r

    # ── tables ───────────────────────────────────────────────────────────────────────────────────
    def table(self, t: Tab):
        out, pr = _e("tbl"), _e("tblPr")
        pr.append(_e("tblW", w=_twips(sum(t.widths)), type="dxa"))
        pr.append(_e("tblInd", w=_twips(t.left), type="dxa"))
        pr.append(_e("tblLayout", type="fixed"))
        margin = _e("tblCellMar")
        for side in ("left", "right"):
            margin.append(_e(side, w=_twips(0 if t.plain else t.pad), type="dxa"))
        pr.append(margin)
        out.append(pr)
        out.append(grid := _e("tblGrid"))
        for w in t.widths:
            grid.append(_e("gridCol", w=_twips(w)))
        over = {}                                               # columns a cell above reaches into: {column: (rows left, how many columns, its cell)}
        for i, row in enumerate(t.rows):
            tr, trpr = _e("tr"), _e("trPr")
            trpr.append(_e("cantSplit"))
            if not t.plain and t.heights[i] > 4:
                trpr.append(_e("trHeight", val=_twips(t.heights[i]), hRule="atLeast"))
            if i == 0 and t.head:
                trpr.append(_e("tblHeader"))
            if len(trpr) and not t.plain:
                tr.append(trpr)
            c = 0
            while c < len(t.widths):
                cell = row[c] if c < len(row) else None
                if cell is not None:
                    tr.append(self._cell(t, cell, c, "restart" if cell.rows > 1 else ""))
                    if cell.rows > 1:
                        over[c] = [cell.rows - 1, cell]
                    c += cell.cols
                elif c in over:
                    below = over[c]
                    tr.append(self._cell(t, Cell(cols=below[1].cols, fill=below[1].fill, sides=below[1].sides), c, "continue"))
                    below[0] -= 1
                    if not below[0]:
                        del over[c]
                    c += below[1].cols
                else:
                    tr.append(self._cell(t, Cell(), c, ""))
                    c += 1
            out.append(tr)
        return out

    def _cell(self, t: Tab, cell: Cell, c: int, merge: str):
        tc, pr = _e("tc"), _e("tcPr")
        wide = sum(t.widths[c:c + cell.cols])
        pr.append(_e("tcW", w=_twips(wide), type="dxa"))
        if cell.cols > 1:
            pr.append(_e("gridSpan", val=cell.cols))
        if merge:
            pr.append(_e("vMerge", val=merge))
        if cell.sides:
            pr.append(border := _e("tcBorders"))
            for key, side in (("t", "top"), ("l", "left"), ("b", "bottom"), ("r", "right")):
                if key in cell.sides:
                    border.append(_e(side, val="single", sz="4", space="0", color=t.ink))
        if cell.fill:
            pr.append(_e("shd", val="clear", color="auto", fill=cell.fill))
        if cell.middle:
            pr.append(_e("vAlign", val="center"))
        tc.append(pr)
        room = wide - 2 * (0 if t.plain else t.pad)
        for p in cell.pars:
            if isinstance(p, Tab):                              # a table in a table, with the paragraph Word wants behind it
                if p.before >= 1:
                    tc.append(self._tiny(p.before))
                tc.append(self.table(p))
                tc.append(self._tiny())
            else:
                tc.append(self.par(p, room))
        if not cell.pars:
            tc.append(self._tiny(min(self.styles[0].size, 8)) if not t.plain else self._tiny())
        return tc

    def _tiny(self, size: float = 1, before: float = 0, new_page: bool = False):
        """A paragraph nobody sees. Word needs one between two tables and at the end."""
        p, pr = _e("p"), _e("pPr")
        if new_page:
            pr.append(_e("pageBreakBefore"))
        pr.append(_e("spacing", **({"before": _twips(before)} if before >= 0.5 else {}), line=_twips(max(1, size)), lineRule="exact"))
        mark = _e("rPr")
        mark.append(_e("sz", val=int(max(2, size * 2))))
        pr.append(mark)
        p.append(pr)
        return p

    # ── the whole ────────────────────────────────────────────────────────────────────────────────
    def write(self, out: Path):
        doc, body = self.doc, self.doc.element.body
        for old in [e for e in body if e.tag != qn("w:sectPr")]:
            body.remove(old)
        for n, leaf in enumerate(self.layout.leaves):
            section = doc.sections[0] if n == 0 else doc.add_section(WD_SECTION.NEW_PAGE)
            left, top, right, bottom = leaf.margins
            section.orientation = WD_ORIENT.LANDSCAPE if leaf.wide > leaf.high else WD_ORIENT.PORTRAIT
            section.page_width, section.page_height = Pt(leaf.wide), Pt(leaf.high)
            section.left_margin, section.top_margin, section.right_margin, section.bottom_margin = Pt(left), Pt(top), Pt(right), Pt(bottom)
            section.gutter = 0
            self._edges(section, leaf, n)
            wide, items, flows = leaf.wide - left - right, leaf.items, 0
            for i, x in enumerate(items):
                after = items[i + 1] if i + 1 < len(items) else None
                fresh = x.new_page or i == 0 and n > 0          # Word leaves out the room above the first line of a page
                if isinstance(x, Par):
                    if fresh and x.before >= 1:
                        self._put(self._tiny(x.before, new_page=x.new_page))
                        x = copy.copy(x)
                        x.before, x.new_page = 0, False
                    self._put(self.par(x, wide, after.before if isinstance(after, Tab) else 0))
                elif isinstance(x, Prose):
                    if i:
                        self._cut(1, x.gap)
                    for p in x.items:
                        self._put(self.par(p, (wide - (x.count - 1) * x.gap) / x.count))
                    flows = x.count, x.gap
                    if after is not None:
                        self._cut(*flows)
                        flows = 0
                else:
                    if x.new_page or i == 0 and x.before or i and isinstance(items[i - 1], Tab):
                        room = x.before if i == 0 or fresh or isinstance(items[i - 1], Tab) else 0
                        self._put(self._tiny(1 + room, new_page=x.new_page) if fresh else self._tiny(before=room))
                    self._put(self.table(x))
                    if after is None:
                        self._put(self._tiny())
            if not items:
                self._put(self._tiny())
            self._columns(doc.sections[-1]._sectPr, *(flows or (1, 36)))
        self._language()
        doc.core_properties.title = self.layout.title[:250]
        doc.core_properties.author, doc.core_properties.comments = "", ""
        doc.save(str(out))

    def _put(self, element):
        self.doc.element.body[-1].addprevious(element)          # the last one says how the pages look

    @staticmethod
    def _columns(section, count: int, gap: float):
        for old in section.findall(qn("w:cols")):
            section.remove(old)
        cols = _e("cols", **({"num": count} if count > 1 else {}), space=_twips(gap))
        at = next((e for e in section if e.tag in {qn(f"w:{t}") for t in ("formProt", "vAlign", "noEndnote", "titlePg", "textDirection", "bidi", "rtlGutter", "docGrid", "printerSettings", "sectPrChange")}), None)
        section.append(cols) if at is None else at.addprevious(cols)

    def _cut(self, count: int, gap: float):
        """What stands above gets so many columns, what follows goes on on the same page"""
        self.doc.add_section(WD_SECTION.CONTINUOUS)
        body = self.doc.element.body
        holder = body[-2]                                       # an empty paragraph with the look of the pages above. The one before it can hold it as well
        section, before = holder.find(qn("w:pPr")).find(qn("w:sectPr")), holder.getprevious()
        self._columns(section, count, gap)
        if before is not None and before.tag == qn("w:p") and before.find(".//" + qn("w:sectPr")) is None:
            pr = before.find(qn("w:pPr"))
            if pr is None:
                before.insert(0, pr := _e("pPr"))
            pr.append(section)
            body.remove(holder)

    def _edges(self, section, leaf, n: int):
        """What stands on top and below on every page"""
        section.different_first_page_header_footer = leaf.bare
        wide = leaf.wide - leaf.margins[0] - leaf.margins[2]
        heads, feet = getattr(leaf, "_spots", ([], []))
        for part, lines, spots, top in ((section.header, leaf.header, heads, True), (section.footer, leaf.footer, feet, False)):
            part.is_linked_to_previous = False
            for old in list(part._element):
                part._element.remove(old)
            last = None
            for p, base in zip(lines, spots):
                tall = p.size * high(self.font)
                p.before = max(0, base - last - tall) if last is not None else 0
                part._element.append(self.par(p, wide))
                last = base
            if not lines:
                part._element.append(self._tiny())
                if top:
                    section.header_distance = Pt(min(36, leaf.margins[1] / 2))
                else:
                    section.footer_distance = Pt(min(36, leaf.margins[3] / 2))
            elif top:
                section.header_distance = Pt(max(8, spots[0] - 0.95 * lines[0].size * 1.0))
            else:
                section.footer_distance = Pt(max(8, leaf.high - spots[-1] - 0.3 * lines[-1].size))

    def _language(self):
        text = " ".join(i.text for leaf in self.layout.leaves for i in leaf.items)[:20_000]
        tongue = _TONGUES.get(spelling.language(text), "en-GB")
        pr = self.doc.styles["Normal"].element.get_or_add_rPr()
        for old in pr.findall(qn("w:lang")):
            pr.remove(old)
        pr.append(_e("lang", val=tongue))


def write(layout: Layout, out: Path):
    _Writer(layout).write(out)
