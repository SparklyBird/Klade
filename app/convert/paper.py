"""Writes the document into a PDF file, in the look of the workbook. Everything flows anew, so it looks clean but not like the
Word file. For the same look as in Word there is save_pdf in render/preview.py."""
import io
import re
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image as Picture
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFError, TTFont
from reportlab.platypus import BaseDocTemplate, CondPageBreak, Flowable, Frame, Image, KeepTogether, PageTemplate, Paragraph, Spacer, Table
from reportlab.platypus.doctemplate import LayoutError

from ..render import measure
from ..util import UserError
from .looks import Look, dark, mix, side
from .sheets import Choices, cover_lines, table_rows
from .tables import contents_pages
from .values import EMPTY

MARGIN = 50
AMOUNT = 74                                     # points for a column with numbers
_SIDES = {"left": TA_LEFT, "center": TA_CENTER, "right": TA_RIGHT, "justify": TA_JUSTIFY}
_FALLBACK = ("segoe ui", "arial", "calibri", "dejavu sans", "liberation sans", "carlito", "noto sans", "helvetica neue", "arial unicode ms")
_NAMES: dict = {}


def _register(file: str, index: int) -> str:
    """The font as reportlab knows it, or "" when it cannot use the file."""
    if (file, index) not in _NAMES:
        name = f"F{len(_NAMES) + 1}"
        try:
            pdfmetrics.registerFont(TTFont(name, file, subfontIndex=index))
        except (TTFError, OSError, ValueError, KeyError, IndexError, AssertionError):
            name = ""                                           # most .otf files
        _NAMES[file, index] = name
    return _NAMES[file, index]


@lru_cache(maxsize=64)
def _font(family: str, bold: bool) -> str:
    """The font itself, one with the same widths, or a usual one."""
    installed, wanted = measure._installed(), family.lower()
    for name in dict.fromkeys((wanted, measure._TWINS.get(wanted, ""), *_FALLBACK)):
        for b in (bold, not bold):
            if (name, b) in installed:
                known = _register(*installed[name, b])
                if known:
                    return known
    return "Helvetica-Bold" if bold else "Helvetica"


@lru_cache(maxsize=1)
def _others() -> tuple:
    """Fonts that help out with letters the chosen one does not have."""
    return tuple(dict.fromkeys(f for name in (*_FALLBACK, "segoe ui symbol", "ms gothic", "yu gothic", "microsoft yahei", "malgun gothic", "noto sans cjk sc", "droid sans fallback")
                               if (name, False) in measure._installed() and (f := _register(*measure._installed()[name, False]))))


@lru_cache(maxsize=20_000)
def _long(text: str, family: str, size: float, bold: bool = False) -> float:
    """Points of the longest line, in the very font that is drawn."""
    return max((pdfmetrics.stringWidth(x, _font(family, bold), size) for x in text.split("\n")), default=0)


def _has(font: str, sign: str) -> bool:
    face = pdfmetrics.getFont(font).face
    glyphs = getattr(face, "charToGlyph", None)
    return ord(sign) in glyphs if glyphs is not None else ord(sign) < 256


def _markup(text: str, font: str) -> str:
    """Text for reportlab. Letters that are missing in the font come from another one."""
    parts, now = [], ""
    for sign in text:
        need = "" if sign.isspace() or _has(font, sign) else next((f for f in _others() if _has(f, sign)), "")
        if need != now or not parts:
            parts.append([need, ""])
            now = need
        parts[-1][1] += sign
    return "".join(f'<font name="{f}">{escape(t)}</font>' if f else escape(t) for f, t in parts).replace("\n", "<br/>")


def _paragraph(text: str, look: Look, size: float, ink: str, bold=False, align="left", lead=1.32, **more) -> Paragraph:
    font = _font(look.font, bold)
    style = ParagraphStyle("p", fontName=font, fontSize=size, leading=size * lead, textColor="#" + ink, alignment=_SIDES[align], splitLongWords=1, **more)
    return Paragraph(_markup(text, font), style)


def _table(t, look: Look, marks: str, choices: Choices, room: float, tight) -> list:
    rows, _ = table_rows(t, look, marks, 0, replace(choices, quiet=True))
    wide, pad = len(t.columns), 5
    size = min(look.size, 10)
    numbers = [c for c, col in enumerate(t.columns) if col.kind != "text" or (c and all(b is None or b.text.strip() in EMPTY for b in (row[c] for row in rows[len(t.header):])))]

    points = lambda b, k: (size if b.size <= look.size else size * b.size / look.size) * k
    inset = lambda b: 7 * b.indent * (b.align == "left")

    def natural(k):
        """Width of the whole text and of its longest word, for every column."""
        full, word = [22.0] * wide, [16.0] * wide
        for r, row in enumerate(rows):
            for c, b in enumerate(row):
                if b is not None and b.cols == 1 and b.text:
                    if r >= len(t.header) or c not in numbers:  # names of columns may have two lines, amounts may not
                        full[c] = max(full[c], _long(b.text, look.font, points(b, k), b.bold) + inset(b))
                    word[c] = max([word[c], *(_long(w, look.font, points(b, k), b.bold) + inset(b) for w in (b.text.split() if b.pattern == "" else [b.text]))])
        return [max(f, w) + 2 * pad + 1 for f, w in zip(full, word)], [w + 2 * pad + 1 for w in word]
    k = 1.0
    full, least = natural(k)
    while sum(least) > room and size * k > 6:
        k -= 0.06
        full, least = natural(k)
    even = [AMOUNT * (0.75 if t.columns[c].code else 1) if c in numbers and wide <= 5 else 0 for c in range(wide)]         # the amounts of all tables stand below each other
    if sum(map(max, least, even)) < room:
        full, least = list(map(max, full, even)), list(map(max, least, even))
    while sum(full) > room and k > 0.84 and size * k > 7 and max(len(b.text) for r in rows for b in r if b is not None) < 70:         # a little smaller is nicer than broken lines
        k -= 0.04
        full, least = natural(k)
        if sum(map(max, least, even)) < room:
            full, least = list(map(max, full, even)), list(map(max, least, even))
    if sum(least) >= room:
        widths = [w * room / sum(least) for w in least]
    elif sum(full) <= room:                                     # every table is as wide as the text: the words get what is left
        words = [c for c in range(wide) if c not in numbers] or list(range(wide))
        first = [0] if 0 in words and numbers and full[0] >= max(full[w] for w in words) else words
        spare = room - sum(full)
        widths = [f + (spare * full[c] / sum(full[w] for w in first) if c in first else 0) for c, f in enumerate(full)]
    else:                                                       # long texts share what the others leave
        widths, left = list(least), room - sum(least)
        want = [f - w for f, w in zip(full, least)]
        short = [c for c in range(wide) if want[c] <= left / wide]
        for c in short:
            widths[c] += want[c]
        left, long = room - sum(widths), [c for c in range(wide) if c not in short]
        for c in long:
            widths[c] += left * want[c] / sum(want[x] for x in long)
    apart = {}                                                  # amounts stand in the middle below a centered year
    for c in numbers:
        head = next((r[c] for r in reversed(rows[:len(t.header)]) if r[c] is not None and r[c].cols == 1 and r[c].text), None)
        if head is not None and head.align == "center" and not t.columns[c].code:
            widest = max((_long(r[c].text, look.font, points(r[c], k), r[c].bold) for r in rows[len(t.header):] if r[c] is not None and r[c].text), default=0)
            apart[c] = max(0, (widths[c] - 2 * pad - widest) / 2)
    cells, rules = [], [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), pad), ("RIGHTPADDING", (0, 0), (-1, -1), pad),
                        ("TOPPADDING", (0, 0), (-1, -1), (2 * k + 0.4) * (0.4 + 0.6 * tight.air)), ("BOTTOMPADDING", (0, 0), (-1, -1), (3 * k + 0.4) * (0.4 + 0.6 * tight.air))]
    pens = {"thin": 0.5, "medium": 1.1, "double": 0.5}
    for r, row in enumerate(rows):
        line = []
        for c, b in enumerate(row):
            if b is None:
                line.append("")
                continue
            fill, ink = b.fill, b.ink
            if b.mark:
                fill, ink = mix(b.mark, "FFFFFF", 0.72), mix(b.mark, "000000", 0.45)
            line.append(_paragraph(b.text, look, points(b, k), ink, b.bold, b.align, leftIndent=inset(b), rightIndent=apart.get(c, 0) * (b.align == "right" and r >= len(t.header))) if b.text else "")
            end = c + b.cols - 1, r + b.rows - 1
            if b.cols > 1 or b.rows > 1:
                rules.append(("SPAN", (c, r), end))
            if fill:
                rules.append(("BACKGROUND", (c, r), end, "#" + fill))
            for name, side in (("LINEABOVE", b.top), ("LINEBELOW", b.bottom)):
                if side:
                    rules.append((name, (c, r) if name == "LINEABOVE" else (c, end[1]), end if name == "LINEBELOW" else (end[0], r), pens.get(side[0], 0.5), "#" + side[1],
                                  *(("butt", None, None, 2, 1.6) if side[0] == "double" else ())))
            for name, side, place in (("LINEBEFORE", b.left or b.side, ((c, r), (c, end[1]))), ("LINEAFTER", b.right or b.side, ((end[0], r), end))):
                if side:
                    rules.append((name, *place, pens.get(side[0], 0.5), "#" + side[1]))
        cells.append(line)
    return [Table(cells, colWidths=widths, repeatRows=len(t.header), style=rules, hAlign="LEFT", spaceBefore=3, spaceAfter=12 * tight.air)]


def _picture(data: bytes, room_w: float, room_h: float):
    try:
        with Picture.open(io.BytesIO(data)) as im:
            im.load()
            dpi = im.info.get("dpi", (96, 96))[0] or 96
            w, h = im.size
            if im.mode not in ("RGB", "L") or im.format not in ("PNG", "JPEG"):
                flat = Picture.new("RGB", im.size, "white")
                rgba = im.convert("RGBA")
                flat.paste(rgba, mask=rgba.getchannel("A"))
                buffer = io.BytesIO()
                flat.save(buffer, "PNG")
                data = buffer.getvalue()
    except Exception:  # noqa: BLE001 - a picture nobody can read is left out
        return None
    if min(w, h) < 4:
        return None
    dpi = min(max(float(dpi), 72), 330)
    k = min(1.0, room_w / (w * 72 / dpi), room_h / (h * 72 / dpi))
    return Image(io.BytesIO(data), w * 72 / dpi * k, h * 72 / dpi * k, hAlign="LEFT")


def write(content, tables: list, look: Look, marks: str, choices: Choices, out: Path) -> list:
    """Returns remarks for the user."""
    def least(t):
        """How narrow a table can get before its words break."""
        rows, _ = table_rows(t, look, marks, 0, choices)
        return sum(max([12, *(_long(w, look.font, 8, b.bold) for row in rows if (b := row[c]) is not None and b.cols == 1 for w in (b.text.split() if not b.pattern else [b.text]))]) + 11 for c in range(len(t.columns)))
    page = landscape(A4) if any(least(t) > A4[0] - 2 * MARGIN for t in tables) else A4
    wanted, best = contents_pages(content, tables), None
    for tight in TIGHT:                                         # a bit tighter, when that saves a page with two lines or brings a chapter to the page the contents say
        story, start = _story(content, tables, look, marks, choices, page, wanted, tight)
        if not story:
            raise UserError("The document has no readable content.")
        seen, file = _build(page, story, content, look, bool(start))
        off = sum(seen.pages.get(i, 0) != n for i, n in wanted.items())
        thin = sum(1 for n, part in seen.filled.items() if n > 1 and n not in seen.begun and part < 0.22)
        if best is None or (off, thin) < best[0]:
            best = (off, thin), file, seen
        if best[0] == (0, 0):
            break
    out.write_bytes(best[1])
    seen, wrong = best[2], []
    for i, n in wanted.items():
        if seen.pages.get(i, n) != n:
            wrong.append(f"\"{' '.join(content.pieces[i].text.split())[:60]}\" is on page {seen.pages[i]}, not {n}")
    return ["The contents page of the document gives other page numbers than this PDF has: " + ", ".join(wrong[:4]) + ". \"Same as the original\" keeps the pages."] if wrong else []


@dataclass(frozen=True)
class Tight:
    size: float = 1.0                                           # of the letters
    air: float = 1.0                                            # between paragraphs and rows
    lead: float = 1.32                                          # between lines


TIGHT = (Tight(), Tight(0.98, 0.8, 1.28), Tight(0.955, 0.65, 1.25), Tight(0.955, 0.45, 1.22))


class _Mark(Flowable):
    """Takes no room. Remembers on which page it lies."""

    def __init__(self, note):
        super().__init__()
        self.note = note

    def wrap(self, *_):
        return 0, 0

    def draw(self):
        self.note(self.canv.getPageNumber())


class _Break(CondPageBreak):
    """A new page, as in the document. Not when the page only holds two lines that did not fit on the one before: then it goes on
    below them."""

    def wrap(self, wide, high):
        page = self.canv.getPageNumber()
        self.height = 1e6 if page == 1 or page in self.seen.begun or high < 0.84 * self.room else 0
        return super().wrap(wide, high)

    def __init__(self, room):
        super().__init__(0)
        self.room, self.seen = room, None


@dataclass
class _Seen:
    pages: dict = field(default_factory=dict)                   # piece -> page
    begun: set = field(default_factory=set)                     # pages that begin where the document wants it
    filled: dict = field(default_factory=dict)                  # page -> how much of it is used


def _story(content, tables: list, look: Look, marks: str, choices: Choices, page: tuple, wanted: dict, tight: Tight) -> tuple:
    """(everything in its order, how many pieces the title page has)"""
    base = min(look.size, 10.5)
    places, size, air = {t.at: t for t in tables}, max(base * tight.size, min(base, 10)), tight.air
    title_ink = dark(look.title_ink)
    room_w, room_h = page[0] - 2 * MARGIN, page[1] - 2 * MARGIN - 14 - 11 * len(content.header)
    story, start = [], 0
    if content.title and not any(p.kind == "title" for p in content.pieces) and not any(" ".join(p.text.split()) == content.title for p in content.pieces[:12]):
        story.append(_paragraph(content.title, look, look.title_size + 7, title_ink, True, spaceAfter=10))
    elif start := cover_lines(content.pieces):
        story += _cover(content.pieces[:start], look, title_ink, room_h)
    held = []                                                   # headings and captions stay with what comes next
    for i, p in enumerate(content.pieces[start:], start):
        new, stay, after = [], False, content.pieces[i + 1] if i + 1 < len(content.pieces) else None
        if p.kind == "table" and i in places:
            new = _table(places[i], look, marks, choices, room_w, tight)
        elif p.kind == "title":
            new, stay = [_paragraph(p.text, look, look.title_size + 5, title_ink, True, side(look, p), spaceAfter=10 * air)], True
        elif p.kind == "heading":
            big = max(look.title_size + 1 - 2 * (p.level - 1), size + 0.5)
            new, stay = [_paragraph(f"{p.label} {p.text}".strip(), look, big, title_ink, True, side(look, p), spaceBefore=big * 0.8 * air, spaceAfter=big * 0.35 * air)], True
        elif p.kind == "bullet":
            sign = p.label if all(_has(_font(look.font, False), c) for c in p.label) else "-"
            new = [_item(sign, p, look, size, tight)]
        elif p.parts:
            new, stay = [_columns(p, look, size, room_w)], after is not None and bool(after.parts)
        elif p.kind == "text":
            before_table = after is not None and after.kind == "table"
            caption = p.bold and before_table
            stay = caption or (before_table and len(p.text) < 160) or (after is not None and bool(after.parts) and len(p.text) < 500)          # and nobody signs an empty page
            new = [_paragraph(p.text, look, size + 1.5 * caption, title_ink if caption else look.ink, p.bold, look.heading_align or side(look, p) if caption else side(look, p), lead=tight.lead, spaceBefore=(min(p.gap, 1) * 5 + 4 * caption) * air, spaceAfter=3 if stay and before_table else 6 * air)]
        elif p.kind == "picture":
            image = _picture(p.data, room_w, room_h * 0.7)
            new = [image, Spacer(1, 8)] if image is not None else []
        if not new:
            continue
        if i in wanted:
            new.insert(0, _Mark(("page", i)))
        if p.new_page and (story or held):
            story += [*held, _Break(room_h), _Mark(("begun", i))]
            held = []
        if stay:
            held += new
        else:
            story += [KeepTogether([*held, *new])] if held or len(new) > 1 or p.kind == "table" else new
            held = []
    return story + held, start


def _cover(pieces: list, look: Look, ink: str, room: float) -> list:
    """The title page, with its lines about where they were."""
    lines, biggest = [], max(p.size for p in pieces) or 0
    for p in pieces:
        big = look.title_size + 9 if p.kind == "title" or (biggest and p.size >= 0.9 * biggest) else max(p.size, 11)
        lines.append(_paragraph(p.text, look, min(big, 26), ink if big > 14 else look.ink, p.bold or p.kind == "title", p.align.replace("justify", "") or "left", spaceAfter=6))
    tall = sum(x.wrap(A4[0] - 2 * MARGIN, room)[1] + 6 for x in lines)
    gaps = [p.gap for p in pieces]
    one = min(20.0, max(0.0, room - tall - 24) / max(sum(gaps), 1))
    if len(lines) > 1 and gaps[-1] >= 6:                        # place and date at the bottom
        gaps, one = gaps[:-1], min(one, 20.0)
        rest = room - tall - 24 - one * sum(gaps)
        return [x for g, line in zip(gaps, lines) for x in (Spacer(1, g * one), line)] + [Spacer(1, max(0, rest * 0.8)), lines[-1]]
    return [x for g, line in zip(gaps, lines) for x in (Spacer(1, g * one), line)]


def _item(sign: str, p, look: Look, size: float, tight) -> Paragraph:
    font, indent = _font(look.font, p.bold), 16 + 16 * p.level
    style = ParagraphStyle("b", alignment=_SIDES[side(look, p)], fontName=font, fontSize=size, leading=size * tight.lead, textColor="#" + look.ink, leftIndent=indent + max(0, 6 * (len(sign) - 2)), bulletIndent=indent - 14, bulletFontName=font, bulletFontSize=size, spaceAfter=3 * tight.air)
    return Paragraph(_markup(p.text, font), style, bulletText=sign)


def _columns(p, look: Look, size: float, room: float) -> Table:
    """Signatures next to each other."""
    n = len(p.parts)
    return Table([[_paragraph(x, look, size, look.ink, p.bold and bool(set(x) - set("_. "))) for x in p.parts]], colWidths=[room / n] * n, hAlign="LEFT", spaceBefore=min(p.gap, 4) * 7, spaceAfter=2,
                 style=[("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("VALIGN", (0, 0), (-1, -1), "TOP")])


def _build(page: tuple, story: list, content, look: Look, cover: bool) -> tuple:
    seen, file = _Seen(), io.BytesIO()

    font, ink, title = _font(look.font, False), "#5F6B77", content.title
    name = "" if content.header else re.sub(r"\s+", " ", title)[:90]
    above = [t for t in content.header if all(c.isspace() or _has(font, c) for c in t)]
    high = 11 * len(above) + 6 if above else 0                  # what the lines on top need

    def foot(canvas, doc):
        if doc.page == 1 and (cover or content.cover):
            return
        canvas.saveState()
        canvas.setFont(font, 8)
        canvas.setFillColor(ink)
        if above:
            for i, line in enumerate(above):
                canvas.drawCentredString(page[0] / 2, page[1] - 30 - 11 * i, line)
            canvas.setStrokeColor("#C3CAD1")
            canvas.setLineWidth(0.6)
            canvas.line(MARGIN, page[1] - 26 - high, page[0] - MARGIN, page[1] - 26 - high)
        if all(c.isspace() or _has(font, c) for c in name):
            canvas.drawString(MARGIN, 26, name)
        canvas.drawRightString(page[0] - MARGIN, 26, str(doc.page))
        canvas.restoreState()
    doc = BaseDocTemplate(file, pagesize=page, title=title[:200], author="", creator="Klade", producer="Klade")

    def end(canvas, doc):
        seen.filled[doc.page] = (frame._y2 - frame._y) / frame._height

    def note(what):
        def keep(number):
            seen.pages.setdefault(what[1], number) if what[0] == "page" else seen.begun.add(number)
        return keep
    for x in story:
        if isinstance(x, _Break):
            x.seen = seen
    for mark in _marks(story):
        if isinstance(mark.note, tuple):
            mark.note = note(mark.note)
    frame = Frame(MARGIN, MARGIN - 4, page[0] - 2 * MARGIN, page[1] - 2 * MARGIN + 4 - max(0, high - 6), 0, 0, 0, 0)
    doc.addPageTemplates(PageTemplate("all", [frame], onPage=foot, onPageEnd=end))
    try:
        doc.build(story)
    except LayoutError as e:
        raise UserError("One part of the document is too tall for a page. Choose \"Same as the original\" for this one.") from e
    return seen, file.getvalue()


def _marks(story: list):
    for x in story:
        if isinstance(x, _Mark):
            yield x
        elif isinstance(x, KeepTogether):
            yield from _marks(x._content)
