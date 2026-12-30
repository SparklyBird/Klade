"""Papers with a heading, two parties, a few tables and places to sign, as PDF and as Word file. Payslips and statements are made with it."""
import io
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document as Docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table

from .. import pdf as pdfs
from ..convert.paper import _font, _markup
from .bill import INK, RULE, SOFT, _edge, _zero, fit

SIDE, ROOM = 50, A4[0] - 2 * 50


@dataclass
class Grid:
    rows: list                      # rows of words
    wide: list                      # points of each column, 0 takes what is left
    head: list = field(default_factory=list)
    right: tuple = ()               # columns with amounts
    strong: tuple = ()              # rows that are sums
    title: str = ""

    def widths(self) -> list:
        lead = 1 if self.head else 0
        return fit([self.head, *self.rows] if self.head else self.rows, self.wide, ROOM, {*range(lead), *(r + lead for r in self.strong)})


@dataclass
class Sheet:
    title: str
    name: str = ""                  # of its own file
    facts: list = field(default_factory=list)       # [(what, value)]
    parties: list = field(default_factory=list)     # [(what, name, [more lines])]
    lead: str = ""
    grids: list = field(default_factory=list)       # Grid, or (what, amount) for the line that matters most
    after: list = field(default_factory=list)       # sentences
    notes: list = field(default_factory=list)       # small ones
    signs: list = field(default_factory=list)       # [(what, name)]


# ── PDF ──────────────────────────────────────────────────────────────────────────────────────────
def _pdf(s: Sheet, page: str, author: str) -> bytes:
    plain, bold = _font("Calibri", False), _font("Calibri", True)

    def text(words, size=10, strong=False, color=INK, align=TA_LEFT, after=0):
        font = bold if strong else plain
        return Paragraph(_markup(words, font), ParagraphStyle("p", fontName=font, fontSize=size, leading=size * 1.32, textColor=f"#{color}", alignment=align, spaceAfter=after, splitLongWords=1))
    bare = [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    story = [text(s.title, 19, True, after=4)]
    if s.facts:
        story.append(text("\u00a0\u00a0\u00a0\u00a0".join(f"{k}: {v}".replace(" ", "\u00a0") for k, v in s.facts), 10, color=SOFT))
    story.append(Spacer(0, 16))
    if s.parties:
        half = (ROOM - 24) / 2
        party = lambda p: [text(p[0], 9.5, color=SOFT, after=2), text(p[1] or "\u00a0", 11.5, True, after=2), *(text(x, 10) for x in p[2])]
        story += [Table([[party(s.parties[0]), "", party(s.parties[1]) if len(s.parties) > 1 else ""]], [half, 24, half], style=bare), Spacer(0, 16)]
    if s.lead:
        story.append(text(s.lead, 10.5, after=10))
    for g in s.grids:
        if isinstance(g, tuple):
            story += [Table([[text(g[0], 13, True), text(g[1], 13, True, align=TA_RIGHT)]], [ROOM - 160, 160], style=[*bare, ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LINEABOVE", (0, 0), (-1, 0), 1.1, f"#{INK}"), ("LINEBELOW", (0, 0), (-1, 0), 1.1, f"#{INK}")]), Spacer(0, 16)]
            continue
        row = lambda cells, strong=False, soft=False: [text(c, 10, strong, SOFT if soft else INK, TA_RIGHT if i in g.right else TA_LEFT) for i, c in enumerate(cells)]       # noqa: B023
        body = [row(r, i in g.strong) for i, r in enumerate(g.rows)]
        style = [("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("LEFTPADDING", (0, 0), (0, -1), 0), ("RIGHTPADDING", (-1, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                 ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.5, f"#{RULE}")]
        first = [text(g.title, 11.5, True, after=3)] if g.title else []
        table = Table([row(g.head, True), *body] if g.head else body, g.widths(), repeatRows=1 if g.head else 0, style=[*style, *([("LINEBELOW", (0, 0), (-1, 0), 1.1, f"#{INK}")] if g.head else [("LINEABOVE", (0, 0), (-1, 0), 1.1, f"#{INK}")])])
        story += [KeepTogether([*first, table]) if len(g.rows) < 25 else table if not first else KeepTogether([*first, Spacer(0, 0)])]
        if first and len(g.rows) >= 25:
            story.append(table)
        story.append(Spacer(0, 14))
    end = [text(x, 10.5, after=6) for x in s.after]
    end += [text(x, 9, color=SOFT, after=3) for x in s.notes]
    if s.signs:
        half = (ROOM - 24) / 2
        cells = [[text(what, 10, color=SOFT, after=26), text(name or "\u00a0", 10)] for what, name in s.signs]
        end += [Spacer(0, 18), Table([[cells[0], "", cells[1] if len(cells) > 1 else ""]], [half, 24, half], style=[*bare, ("LINEBELOW", (0, 0), (0, 0), 0.7, f"#{INK}"), *([("LINEBELOW", (2, 0), (2, 0), 0.7, f"#{INK}")] if len(cells) > 1 else []), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)])]
    story.append(KeepTogether(end)) if end else None

    out = io.BytesIO()

    def build(pages: int) -> int:
        out.seek(0)
        out.truncate()
        def foot(canvas, doc):
            if pages > 1:
                canvas.setFont(plain, 9)
                canvas.setFillColor(f"#{SOFT}")
                canvas.drawRightString(A4[0] - SIDE, 28, page.format(n=doc.page, all=pages))
        doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=SIDE - 6, rightMargin=SIDE - 6, topMargin=SIDE - 6, bottomMargin=48, title=s.title, author=author, creator="Klade")
        doc.build(list(story), onFirstPage=foot, onLaterPages=foot)
        return doc.page
    if (pages := build(0)) > 1:
        build(pages)
    return out.getvalue()


def pdf(sheets: list, out: Path, page: str, author: str = "", each=lambda i, data: None):
    """All of them in one file. each(number, data) gets every single one."""
    with pdfs.Pdf() as whole:
        for i, s in enumerate(sheets):
            each(i, data := _pdf(s, page, author))
            with pdfs.Pdf(data) as one:
                whole.add(one)
        whole.save(out)


# ── Word ─────────────────────────────────────────────────────────────────────────────────────────
def word(sheets: list, out: Path, author: str = ""):
    doc = Docx()
    page = doc.sections[0]
    page.page_width, page.page_height, page.left_margin, page.right_margin, page.top_margin, page.bottom_margin = Pt(A4[0]), Pt(A4[1]), Pt(SIDE), Pt(SIDE), Pt(SIDE), Pt(54)
    st = doc.styles["Normal"]
    st.font.name, st.font.size, st.font.color.rgb = "Calibri", Pt(10), RGBColor.from_string(INK)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    st.paragraph_format.space_after, st.paragraph_format.space_before, st.paragraph_format.line_spacing = Pt(0), Pt(0), 1.1
    doc.core_properties.title, doc.core_properties.author = sheets[0].title if sheets else "", author
    if (zoom := doc.settings.element.find(qn("w:zoom"))) is not None:
        zoom.set(qn("w:percent"), "100")

    def put(where, words, size=10, strong=False, color=INK, right=False, first=True, after=0):
        p = where.add_paragraph() if where is doc or not first else where.paragraphs[0]
        r = p.add_run(words)
        r.font.size, r.bold, r.font.color.rgb = Pt(size), strong, RGBColor.from_string(color)
        p.paragraph_format.space_after = Pt(after)
        if right:
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        return p

    def grid(rows: int, wide: list):
        t = doc.add_table(rows, len(wide))
        t.autofit, t.alignment = False, WD_TABLE_ALIGNMENT.LEFT
        margins = OxmlElement("w:tblCellMar")
        for side in ("left", "right"):
            _zero(margins, side)
        look = t._tbl.tblPr.find(qn("w:tblLook"))
        look.addprevious(margins) if look is not None else t._tbl.tblPr.append(margins)
        for c, w in enumerate(wide):
            t.columns[c].width = Pt(w)
        cells = [list(r.cells) for r in t.rows]
        for r in cells:
            for cell, w in zip(r, wide):
                cell.width = Pt(w)
        return t, cells

    def gap(size):
        doc.add_paragraph().paragraph_format.line_spacing = Pt(size)
    half = (ROOM - 24) / 2
    for n, s in enumerate(sheets):
        put(doc, s.title, 19, True, after=4).paragraph_format.page_break_before = n > 0
        if s.facts:
            put(doc, "    ".join(f"{k}:\u00a0{v}" for k, v in s.facts), color=SOFT)
        gap(14)
        if s.parties:
            _, [cells] = grid(1, [half, 24, half])
            for c, (what, name, lines) in zip((0, 2), s.parties):
                put(cells[c], what, 9.5, color=SOFT, after=2)
                put(cells[c], name, 11.5, True, first=False, after=2)
                for x in lines:
                    put(cells[c], x, first=False)
            gap(14)
        if s.lead:
            put(doc, s.lead, 10.5, after=8)
        for g in s.grids:
            if isinstance(g, tuple):
                _, [cells] = grid(1, [ROOM - 160, 160])
                for c, x in enumerate(g):
                    put(cells[c], x, 13, True, right=bool(c), after=5).paragraph_format.space_before = Pt(5)
                    _edge(cells[c], top=(9, INK), bottom=(9, INK))
                gap(14)
                continue
            if g.title:
                put(doc, g.title, 11.5, True, after=3).paragraph_format.keep_with_next = True
            rows = [g.head, *g.rows] if g.head else g.rows
            t, places = grid(len(rows), g.widths())
            for r, (words, row) in enumerate(zip(rows, t.rows)):
                head = bool(g.head) and not r
                strong = head or r - bool(g.head) in g.strong
                for c, x in enumerate(words):
                    p = put(places[r][c], x, strong=strong, right=c in g.right, after=3)
                    p.paragraph_format.space_before = Pt(3)
                    if not r and not g.head:
                        _edge(places[r][c], top=(9, INK), bottom=(4, RULE))
                    else:
                        _edge(places[r][c], bottom=(9, INK) if head else (4, RULE))
                    if c:
                        places[r][c]._tc.get_or_add_tcPr().append(gaps := OxmlElement("w:tcMar"))
                        _zero(gaps, "left", 100)
                pr = row._tr.get_or_add_trPr()
                pr.append(OxmlElement("w:cantSplit"))
                if head:
                    pr.append(OxmlElement("w:tblHeader"))
            gap(12)
        for x in s.after:
            put(doc, x, 10.5, after=6)
        for x in s.notes:
            put(doc, x, 9, color=SOFT, after=3)
        if s.signs:
            gap(16)
            _, [cells] = grid(1, [half, 24, half])
            for c, (what, name) in zip((0, 2), s.signs):
                put(cells[c], what, color=SOFT, after=26)
                put(cells[c], name, first=False, after=3)
                _edge(cells[c], bottom=(6, INK))
    doc.save(str(out))
