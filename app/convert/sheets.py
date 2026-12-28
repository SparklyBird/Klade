"""Lays tables out on sheets: every cell with its value, format and colors. The workbook, the preview in the window and the
tables of the PDF are all made from this, so they look alike."""
import math
from dataclasses import dataclass, field
from typing import Optional

from ..render import measure
from . import grid
from .book import PRINTED
from .dress import Dress
from .looks import Look, mix, on, side
from .tables import Table, contents_pages, runs, sheet_name
from .values import pattern, shown
from .words import ENGLISH, Words

WIDEST, NARROWEST = 60, 7                       # characters
GOOD, BAD, WAIT = "2E9E5B", "D64545", "E08A1E"
CHIPS = ("3B82C4", "8B5CC7", "2A9D8F", "C77D2E", "C2557A", "6B7F99")
_GOOD = ("paid", "done", "approved", "complete", "active", "apmaks", "samaks", "izpild", "pabeig", "apstiprin", "aktīv", "оплачен", "выполнен", "закрыт", "готов", "bezahlt", "erledigt")
_BAD = ("unpaid", "overdue", "cancel", "reject", "failed", "missing", "neapmaks", "nesamaks", "kavē", "atcel", "noraid", "trūkst", "не оплач", "неоплач", "просроч", "отмен", "überfällig")
_WAIT = ("pending", "partly", "partial", "in progress", "waiting", "draft", "gaid", "daļēj", "procesā", "ожида", "частич", "в работе", "teilweise")
_SHORT = {"ok": "good", "yes": "good", "closed": "good", "jā": "good", "да": "good", "ja": "good", "no": "bad", "late": "bad", "nē": "bad", "нет": "bad", "nein": "bad", "open": "wait", "offen": "wait"}      # only as the whole cell: "Jānis" is no yes


@dataclass
class Box:
    text: str = ""                              # as people see it
    value: object = None                        # str, float or date
    pattern: str = ""                           # number format
    formula: str = ""
    fill: str = ""
    ink: str = "000000"
    bold: bool = False
    italic: bool = False
    size: float = 11
    align: str = "left"
    wrap: bool = False
    high: bool = False                          # at the top of its cell
    indent: int = 0
    top: tuple = ()                             # (thin | double | medium, color)
    bottom: tuple = ()
    side: tuple = ()                            # left and right
    left: tuple = ()                            # one of them alone
    right: tuple = ()
    underline: bool = False
    font: str = ""                              # when it is not the one of the sheet
    stands: str = ""                            # top | center | bottom of its cell, "" = center
    tall: float = 0                             # points its row has at least
    above: float = 0                            # points of empty room above and below its words
    below: float = 0
    rows: int = 1
    cols: int = 1
    note: str = ""                              # what does not add up
    link: str = ""
    mark: str = ""                              # colored by a rule from the chat
    chart: dict = field(default_factory=dict)   # drawn over its cells


@dataclass
class Sheet:
    name: str
    title: str = ""
    font: str = "Calibri"
    rows: list = field(default_factory=list)    # of lists with a Box, or None under a merged one
    widths: list = field(default_factory=list)  # in characters
    heights: list = field(default_factory=list)       # in points, 0 = as Excel likes
    freeze: int = 0                             # rows that stay in sight
    filter: Optional[tuple] = None              # first row, first column, last row, last column
    gridlines: bool = True
    rules: list = field(default_factory=list)   # conditional formats: (first row, column, last row, rule)
    source: Optional[Table] = None
    header: list = field(default_factory=list)  # lines on top of every printed page
    breaks: list = field(default_factory=list)  # rows where a new page begins
    plain: bool = False                         # printed like the document: its font above, only the page number below
    scale: int = 0                              # percent it is printed in, 0 = as wide as the page
    added: bool = False                         # not from the document, the user asked for it in the chat


@dataclass
class Choices:
    """What the user wants apart from the look."""
    layout: str = "one"                         # one = everything on one sheet like in the document, tables = one sheet each
    live: bool = True                           # totals as formulas
    names: dict = field(default_factory=dict)   # sheet -> new name
    columns: dict = field(default_factory=dict)       # (sheet, column) -> {"digits": 2, "unit": "EUR"}
    marks: list = field(default_factory=list)   # {"sheet", "column", "test", "value", "color"}
    words: Words = ENGLISH                      # what Klade itself writes, like "Overview"
    brackets: bool = False                      # the document writes (12) instead of -12
    quiet: bool = False                         # totals that do not add up are not marked, for a PDF that somebody else gets


def letter(c: int) -> str:
    out = ""
    c += 1
    while c:
        c, rest = divmod(c - 1, 26)
        out = chr(65 + rest) + out
    return out


def _known(word: str) -> str:
    low = word.lower()
    return _SHORT.get(low) or next((color for words, color in ((_BAD, "bad"), (_WAIT, "wait"), (_GOOD, "good")) if any(low.startswith(w) or f" {w}" in low for w in words)), "")


def _is_status(choice: tuple) -> bool:
    """Paid, open, late. Colors for customers or towns would say nothing."""
    return 0 < len(choice) <= 3 and all(" " not in w for w in choice) or 2 * sum(bool(_known(w)) for w in choice) >= len(choice) > 0


def chip_color(word: str, choice: tuple) -> str:
    return {"good": GOOD, "bad": BAD, "wait": WAIT}.get(_known(word)) or CHIPS[choice.index(word) % len(CHIPS)]


def _wide(text: str, font: str, size: float, bold: bool) -> float:
    """In characters of Excel's own unit: the width of a zero in 11 points."""
    unit = measure.width("0", "Calibri", 11) or 5.6
    return max((measure.width(t, font, size, bold) for t in text.split("\n")), default=0) / unit


INDENT = 7                                      # points Excel moves a cell in with every step


def _worn(box: Box, cell, t: Table, c: int, look: Look, part: str, amount: bool):
    """The box as the cell in the document looks. What the user asked for in the chat is stronger. part: header | total | body"""
    d, wish = cell.look or Dress(), look.wished
    mine = {"header": ("header_fill", "header_ink", "header_bold", "header_size"), "total": ("total_fill", "total_ink", "total_bold", "size"), "body": ("paper", "ink", "", "size")}[part]
    if not box.fill and not (mine[0] in wish or part == "body" and "band" in wish and not look.band):
        box.fill = d.fill
    if mine[1] not in wish and box.ink != "C00000":
        box.ink = d.ink or "000000"
    if mine[2] not in wish and not (c == 0 and look.first_bold and part == "body"):
        box.bold = d.bold
    if mine[3] not in wish:
        box.size = d.size
    box.font = d.font if d.font != look.font and "font" not in wish and cell.text else ""
    box.italic, box.underline, box.stands, box.above, box.below, box.tall = d.italic, d.underline, d.stands, min(d.before, 40), min(d.after, 40), cell.tall / cell.rows
    if part == "header" and ("header_align" in wish or not cell.align and cell.cols == 1 and t.columns[c].kind == "number" and not t.columns[c].code and c):
        box.align = box.align if "header_align" in wish else "right"          # above its numbers
        box.indent = int(box.align == "right")
    elif amount:
        box.indent = int(box.align == "right")
    else:
        box.align = cell.align or "left"
        width = t.widths[c] if c < len(t.widths) and cell.cols == 1 else 0
        if box.align == "left" and width and d.indent > 0.25 * width and (part == "total" or d.indent + measure.width(cell.text, look.font, box.size, box.bold) > 0.75 * width):
            box.align = "right"                                 # moved there with blanks or tabs
        if box.align == "left" and not (width and d.indent > 0.6 * width):
            box.indent = _steps(d)
        box.indent += box.align in ("left", "right")            # words do not touch the lines
        if d.inner and "\n" in box.text and len(d.inner) == box.text.count("\n") + 1:
            box.text = box.value = "\n".join("\u00a0" * round(max(0, more) / (0.26 * box.size)) + line for more, line in zip(d.inner, box.text.split("\n")))
    if "lines" not in wish:
        above, below = (box.top, box.bottom) if part == "total" and "total_line" in wish else ((), ())
        box.side, box.top, box.bottom, box.left, box.right = (), above or d.top, below or d.bottom, d.left, d.right


def _middle(rows: list, t: Table, widths: list, font: str):
    """Amounts below a centered year stand in the middle of their column as one block, so their digits stay below each other."""
    unit = measure.width("0", "Calibri", 11) or 5.6
    for c, col in enumerate(t.columns):
        head = next((r[c] for r in reversed(rows[:len(t.header)]) if r[c] is not None and r[c].cols == 1 and r[c].text), None)
        if col.kind != "number" or col.code or head is None or head.align != "center":
            continue
        own = [r[c] for r in rows[len(t.header):] if r[c] is not None and r[c].cols == 1 and r[c].text and r[c].align in ("right", "center")]
        widest = max((_wide(b.text, b.font or font, b.size, b.bold) * unit for b in own), default=0)
        for b in own:
            b.align, b.indent = "right", max(0, int(((7 * widths[c] + 5) * 0.75 - widest) / 2 / INDENT))


def _steps(d) -> int:
    return min(round(d.indent / INDENT), 30) if d is not None else 0


def table_rows(t: Table, look: Look, marks: str, top: int, choices: Choices, places: tuple = ()) -> tuple:
    """(rows of boxes, rules). top: the row of the sheet where the table begins, places: the columns where its own ones begin."""
    dressed = look.doc and any(c is not None and c.look is not None for r in (*t.header, *t.body) for c in r)

    def at(c):
        return places[c] if places else c
    head, body, rules = [], [], []
    minus = look.negative or ("brackets" if choices.brackets else "minus")
    settings = [choices.columns.get((t.name, c), {}) for c in range(len(t.columns))]
    kinds = [col.kind for col in t.columns]
    for i, row in enumerate(t.header):
        line = []
        for c, cell in enumerate(row):
            if cell is None:
                line.append(None)
                continue
            align = look.header_align if look.header_align != "column" else "right" if kinds[c] == "number" and cell.cols == 1 else "center" if cell.cols > 1 or kinds[c] == "date" else "left"
            last = i + cell.rows == len(t.header)
            box = Box(cell.text, cell.text, fill=look.header_fill, ink=look.header_ink, bold=look.header_bold, size=look.header_size, align=align, wrap=True, rows=cell.rows, cols=cell.cols)
            if last and look.header_line:
                box.bottom = "medium", look.header_line
            if look.lines == "grid":
                box.side = box.top = "thin", look.line_color
                box.bottom = box.bottom or ("thin", look.line_color)
            elif not last or len(t.header) > 1:
                box.side = "thin", mix(look.header_fill, "FFFFFF", 0.35) if look.header_fill else look.line_color
                box.bottom = box.bottom or (("thin", mix(look.header_fill, "FFFFFF", 0.35)) if look.header_fill else ())
            if dressed:
                _worn(box, cell, t, c, look, "header", False)
            line.append(box)
        head.append(line)
    start, stripe, facts = top + len(t.header), 0, t.facts
    for r, row in enumerate(t.body):
        total, line = r in t.totals, []
        paper = look.total_fill if total and look.total_fill else look.band if look.band and stripe % 2 and not total else look.paper
        stripe += 1
        for c, cell in enumerate(row):
            if cell is None:
                line.append(None)
                continue
            col, v = t.columns[c], t.values[r][c]
            box = Box(cell.text, cell.text or None, fill=paper, ink=look.ink, size=look.size, rows=cell.rows, cols=cell.cols, align=cell.align or "left", bold=cell.bold and bool(t.header) or (look.first_bold and c == 0))
            if v.number is not None:
                digits, unit = settings[c].get("digits", v.digits if col.kind != "number" or v.digits > col.digits or col.own or dressed else col.digits), settings[c].get("unit", v.unit)
                grouped = col.grouped if col.kind == "number" else v.grouped or abs(v.number) >= 10000 and bool(v.digits)
                box.value = v.number / 100 if unit == "%" and v.unit == "%" else v.number
                box.pattern = pattern(digits, unit, grouped, minus, col.signed)
                box.text = shown(v.number, digits, unit, grouped, marks, minus, col.signed)
                if v.number < 0 and minus == "red":
                    box.ink = "C00000"
                box.align = "center" if col.code else "right" if col.kind == "number" else cell.align or "right"
                if choices.live and (r, c) in t.sums:
                    box.formula = "=" + "+".join(f"SUM({letter(at(c))}{start + a + 1}:{letter(at(c))}{start + b + 1})" if a != b else f"{letter(at(c))}{start + a + 1}" for a, b in t.sums[r, c])
                elif choices.live and (r, c) in t.products:
                    a, b = t.products[r, c]
                    box.formula = f"=ROUND({letter(at(a))}{start + r + 1}*{letter(at(b))}{start + r + 1},{v.digits})"
            elif v.date is not None:
                box.value, box.pattern, box.align = v.date, "dd.mm.yyyy", cell.align or ("center" if col.kind == "date" else "left")
                box.text = v.date.strftime("%d.%m.%Y")
            elif look.chips and _is_status(col.choice) and not total and " ".join(cell.text.split()) in col.choice:
                box.fill, box.align = mix(chip_color(" ".join(cell.text.split()), col.choice), "FFFFFF", 0.8), "center"
            elif col.kind == "number" and len(cell.text) <= 12:
                box.align = "center" if col.code else "right"
            if c == 0 and col.kind == "text" and t.header and any(k == "number" for k in kinds) and cell.cols == 1:
                box.align = "left"                              # subtotals moved to the right by hand never line up
                box.indent = _steps(cell.look) if not total and _steps(cell.look) <= 5 else 0
            if total:
                box.bold, box.ink = look.total_bold, look.total_ink or box.ink
                if look.total_line != "none":
                    box.top = "thin", look.total_ink or look.ink
                    if look.total_line == "double" and r == max(t.totals):
                        box.bottom = "double", look.total_ink or look.ink
            if look.lines != "none":
                box.bottom = box.bottom or ("thin", look.line_color)
                box.top = box.top or (("thin", look.line_color) if look.lines == "grid" else ())
                box.side = ("thin", look.line_color) if look.lines == "grid" else ()
            if look.doc and not dressed:
                box.indent = int(box.align in ("left", "right"))
            if dressed:
                _worn(box, cell, t, c, look, "total" if total else "body", col.kind == "number" and (v.number is not None or len(cell.text) <= 12))
            elif facts:
                box.align, box.bold, box.ink = "left", c == 0, look.title_ink if c == 0 else box.ink
            if (r, c) in t.notes and not choices.quiet:
                what, value = t.notes[r, c]
                said = shown(value, col.digits, col.unit, col.grouped, marks, minus)
                box.note = (choices.words.wrong_sum if what == "sum" else choices.words.wrong_product).format(right=said, said=box.text)
                box.fill, box.ink = "FBE3E1", "8F1D14"
            line.append(box)
        body.append(line)
    for line in head + body:                                    # words right behind a number would touch it
        for left_one, b in zip(line, line[1:]):
            if b is not None and b.align == "left" and b.text and left_one is not None and left_one.align == "right" and not (b.left or b.side):
                b.indent = max(b.indent, 1)
    lines = [r for r in range(len(t.body)) if r not in t.totals]
    lines = lines if lines and min(t.totals, default=len(t.body)) > lines[-1] else list(range(len(t.body)))         # the sum below a list is no line of it, a subtotal of a balance sheet is
    for m in choices.marks:
        if m["sheet"] not in ("", t.name):
            continue
        for c in ([m["column"]] if m["column"] is not None else range(len(t.columns))):
            if c < len(t.columns):
                hits = [r for r in lines if body[r][c] is not None and _meets(body[r][c], m)]
                for r in hits:
                    body[r][c].mark = m["color"]
                if len(t.body) and (m["test"] not in ("above", "below", "negative") or kinds[c] == "number"):
                    rules += [(start + a, at(c), start + b, m) for a, b in runs(lines)]
    return head + body, rules


def _meets(box: Box, m: dict) -> bool:
    test, wanted = m["test"], m["value"]
    if test in ("above", "below", "negative"):
        if not isinstance(box.value, (int, float)):
            return False
        limit = 0 if test == "negative" else float(wanted) / (100 if box.pattern.split(";")[0].endswith("%") else 1)
        return box.value > limit if test == "above" else box.value < limit
    if test == "empty":
        return not box.text
    text, wanted = box.text.lower(), str(wanted).lower()
    return text == wanted if test == "equals" else bool(wanted) and wanted in text


def _fit(sheet: Sheet, look: Look, least: tuple = (), most: int = WIDEST):
    """Widths of the columns, and heights where words need more than one line. least: how wide the first columns are at least."""
    wide = max((len(r) for r in sheet.rows), default=0)
    sheet.widths = []
    for c in range(wide):
        need = [_wide(b.text, b.font or sheet.font, b.size, b.bold) + (3.4 if sheet.filter and r == sheet.filter[0] else 1.6)
                for r, row in enumerate(sheet.rows) if c < len(row) and (b := row[c]) is not None and b.cols == 1 and b.text and not (b.wrap and " " in b.text and sheet.filter is None)]
        heads = [max(_wide(w, b.font or sheet.font, b.size, b.bold) for w in b.text.split()) + (3 if sheet.filter else 1.4) for row in sheet.rows if c < len(row) and (b := row[c]) is not None and b.cols == 1 and b.text.split()]
        sheet.widths.append(min(most, max([least[c] if c < len(least) else NARROWEST, *need, *heads])))
    _heights(sheet, look)


def _heights(sheet: Sheet, look: Look):
    sheet.heights = []
    for row in sheet.rows:
        tall, needs = 0.0, []
        for c, b in enumerate(row):
            if b is None or not b.text:
                continue
            room = (sum(7 * w + 5 for w in sheet.widths[c:c + b.cols]) * 0.75 - 4) * 0.975 - INDENT * b.indent         # Excel draws letters a bit wider than they are
            lines = measure.lines(b.text, b.font or sheet.font, b.size, max(room, 10), b.bold)
            b.wrap = b.wrap or lines > 1
            needs.append((b, lines * b.size * 1.28))
            tall = max(tall, (lines * b.size * 1.28 + b.above + b.below) / b.rows + ((4 if b.size > look.size else 2.5) if not look.doc else 1.5))
        given = max((b.tall for b in row if b is not None), default=0)
        free = [(b, max(tall, given) - need) for b, need in needs if b.stands == "top" and b.rows == 1 and b.cols < len(row)]
        down = [b for b, left in free if left > 6 and b.above > left / 1.5]            # empty lines above some words move them down
        near = not down and all(left < 1.7 * b.size * 1.28 for b, left in free)
        for b, left in free:
            b.stands = "bottom" if any(b is x for x in down) else "center" if near else "top"           # all the others begin in the same line
        sheet.heights.append(max(math.ceil(tall), round(given)) if look.doc and (tall or given) else max(math.ceil(tall), round(look.size * 1.36) + 1))


def on_own_sheet(t: Table, look: Look, marks: str, choices: Choices) -> Sheet:
    sheet = Sheet(choices.names.get(t.name, t.name), t.title or t.name, look.font, gridlines=look.gridlines, source=t)
    wide = len(t.columns)
    first = t.header[0][0] if t.header else None
    room = first is not None and not first.text and not any(r[0] is not None and r[0].text for r in t.header)          # an empty corner has room for the name of the table
    room = room and not look.doc                                # that corner stays empty as in the document
    if look.title or (t.title and not room and " ".join(t.title.split()) != sheet.name):       # the name of a sheet is short
        words = t.title or t.section or t.name
        sheet.rows += [[Box(words, words, size=look.title_size, bold=True, ink=look.title_ink, cols=wide)] + [None] * (wide - 1), [Box() for _ in range(wide)]]
    top = len(sheet.rows)
    rows, sheet.rules = table_rows(t, look, marks, top, choices)
    if room and t.title and not look.title:
        corner = rows[0][0]
        corner.text = corner.value = t.title
        corner.align, corner.rows = "left", len(t.header)
        for r in range(1, len(t.header)):
            rows[r][0] = None
    sheet.rows += rows
    if t.header:
        sheet.freeze = top + len(t.header) if look.freeze else 0
        ends = [r for r in range(len(t.body)) if r not in t.totals]
        if ends:
            tail = min((r for r in t.totals if r > ends[0]), default=len(t.body))
        if look.filter and not t.merged and len(t.body) > 2 and ends and tail > ends[-1]:       # no filter when there are subtotals in between
            sheet.filter = top + len(t.header) - 1, 0, top + len(t.header) + max(tail, 1) - 1, wide - 1
    _fit(sheet, look)
    _middle(rows, t, sheet.widths, look.font)
    if t.header:
        sheet.heights[top + len(t.header) - 1] = max(sheet.heights[top + len(t.header) - 1], 24)
    return sheet


def cover_lines(pieces: list) -> int:
    """How many lines stand alone on the first page. 0 = it is a page like the others."""
    n = next((i for i, p in enumerate(pieces) if i and p.new_page), 0)
    return n if 0 < n <= 14 and all(p.kind in ("title", "text", "heading") and len(p.text) <= 200 for p in pieces[:n]) else 0


PAGE = 88                                       # characters across a page


def _want(t: Table, rows: list, font: str) -> grid.Want:
    """How much room the columns of a table need."""
    least, full = [4.0] * len(t.columns), [4.0] * len(t.columns)
    for r, row in enumerate(rows):
        for c, b in enumerate(row):
            if b is not None and b.cols == 1 and b.text:
                line, moved = _wide(b.text, b.font or font, b.size, b.bold) + 1.8, b.indent * INDENT / 5.6
                word = max((_wide(w, b.font or font, b.size, b.bold) for w in b.text.split()), default=0) + 1.6
                full[c] = max(full[c], (line if r >= len(t.header) else word) + moved)
                least[c] = max(least[c], line if b.pattern and t.columns[c].kind != "text" else min(word, 24))
    number = [col.kind == "number" for col in t.columns]
    shares = [max(f, 11.6) if n or col.kind == "date" else min(max(f, 12), 44) for f, n, col in zip(full, number, t.columns)]
    return grid.Want(list(t.widths) if t.widths else shares, least, number)


def on_one_sheet(content, tables: list, look: Look, marks: str, choices: Choices) -> Sheet:
    """Headings, text and tables below each other, like in the document."""
    order = {t.at: t for t in tables}
    sheet = Sheet(choices.names.get("") or sheet_name(content.title or choices.words.document, set()), content.title, look.font, gridlines=False, header=content.header, plain=look.doc)
    columns, wants = {}, []
    for i, p in enumerate(content.pieces):
        if p.kind == "table":
            wants.append((i, _want(order[i], table_rows(order[i], look, marks, 0, choices)[0], look.font)))
        elif p.parts:
            wants.append((i, grid.Want([1.0] * len(p.parts), [8.0] * len(p.parts), [False] * len(p.parts))))
    unit, prose = measure.width("0", "Calibri", 11) or 5.6, any(len(p.text) > 60 for p in content.pieces)
    page = content.wide * 1.04 / unit if content.wide > 200 else 0          # a bit wider than on paper, so lines do not break earlier than there
    if not (look.doc and page):
        page = max(page, PAGE)
        if wants and not prose:                                 # only small tables: no wider than they need
            page = min(page, max(sum(map(max, w.shares, w.least)) if not (i in order and order[i].widths) else page for i, w in wants))
        for i, w in wants:                                      # words get the room that numbers do not need
            if i in order and not order[i].widths and any(w.number) and not all(w.number):
                first = w.number.index(False)
                w.shares[first] += max(0, page - sum(w.shares))
    sheet.widths, paths = grid.lay([w for _, w in wants], page)
    sheet.widths = sheet.widths or [page]
    columns, wide = dict(zip((i for i, _ in wants), paths)), len(sheet.widths)
    captions = {t.caption for t in tables}
    blocks, above = [], None                                    # rows that belong together: a caption and its table, a heading and the next line, signatures and the sentence before
    wanted, begun, signed = contents_pages(content, tables), {}, None
    biggest = max((p.size for p in content.pieces[:12]), default=0)
    cover = cover_lines(content.pieces) if look.doc else 0
    air = [p.air for p in content.pieces[:cover]]
    air = [x * min(1, 300 / (sum(air) or 1)) for x in air]      # less than on paper, so the title is in sight when the file is opened

    def words(text, **more):
        sheet.rows.append([Box(text, text, cols=wide, wrap=True, **{"size": look.size, "ink": look.ink, **more})] + [None] * (wide - 1))

    def own(p, size="size", ink="ink", bold=None):
        """The letters of a paragraph as in the document. The names say which wishes from the chat change them."""
        d, wish = p.look or Dress(size=look.size), look.wished
        return {"font": d.font if d.font != look.font and "font" not in wish else "", "size": getattr(look, size) if size in wish else d.size, "ink": getattr(look, ink) if ink in wish else d.ink or "000000", "bold": d.bold if bold is None else bold, "italic": d.italic,
                "underline": d.underline, "indent": _steps(d) if side(look, p) == "left" and d.indent > 11 else 0, "stands": "bottom" if d.before > d.after else "top", "above": min(d.before, 14), "below": min(d.after, 14)}

    def gap(tall=0.0):
        if sheet.rows and any(b is not None and b.text for b in sheet.rows[-1]) or tall and not sheet.rows:
            sheet.rows.append([Box(tall=tall), *(Box() for _ in range(wide - 1))])

    def spread(row, path):
        """The cells of a table on the columns of the sheet."""
        out = [None] * wide
        for c, b in enumerate(row):
            if b is not None:
                b.cols = path[c + b.cols] - path[c]
                out[path[c]] = b
        return out
    for i, p in enumerate(content.pieces):
        if above is not None and p.kind not in ("heading", "title") and i not in captions and p.kind != "table":
            blocks.append((above, len(sheet.rows) + 1))
            above = None
        if p.new_page and sheet.rows:
            gap()
            if len(sheet.rows) > sum(sheet.breaks[-1:]) + 1:
                sheet.breaks.append(len(sheet.rows))
        elif look.doc:                                          # empty lines as in the document, but not ten of them
            gap(max(3, air[i] if i < cover else min(p.air, 2.4 * look.size))) if p.gap else None
        lines = look.doc and (p.look is not None or any(q.look is not None for q in content.pieces[:20]))
        if p.kind == "table":
            t = order[i]
            if t.caption != i - 1 and not lines:
                gap()
            rows, rules = table_rows(t, look, marks, len(sheet.rows), choices, columns[i])
            _middle(rows, t, [sum(sheet.widths[a:b]) + 0.7 * (b - a - 1) for a, b in zip(columns[i], columns[i][1:])], look.font)
            begin = above if above is not None else len(sheet.rows)
            sheet.rows += [spread(r, columns[i]) for r in rows]
            sheet.rules += rules
            blocks.append((begin, len(sheet.rows)))
            above = None
            if not lines or i + 1 < len(content.pieces) and content.pieces[i + 1].kind == "table":
                gap()
        elif p.kind == "title" or (biggest >= 14 and i < 12 and p.size >= 0.9 * biggest and p.kind == "text"):
            words(p.text, **({**own(p, "title_size", "title_ink"), "align": side(look, p)} if lines else dict(size=look.title_size + 2, bold=True, ink=look.title_ink, align=side(look, p))))
        elif p.kind == "heading":
            if not lines:
                gap()
            above = len(sheet.rows) if above is None else above
            text = f"{p.label} {p.text}".strip()
            words(text, **({**own(p, "title_size", "title_ink"), "align": side(look, p)} if lines else dict(size=max(look.title_size - 1.5 * (p.level - 1), look.size + 0.5), bold=True, ink=look.title_ink, align=side(look, p))))
        elif i in captions:
            if not lines:
                gap()
            above = len(sheet.rows) if above is None else above
            words(p.text, **({**own(p, ink="title_ink"), "align": look.heading_align or side(look, p).replace("justify", "left")} if lines else dict(size=look.size + 1, bold=True, ink=look.title_ink, align=look.heading_align or side(look, p).replace("justify", "left"))))
        elif p.parts and i in columns:
            if signed is None:
                signed = next((r for r in range(len(sheet.rows) - 1, -1, -1) if any(b is not None and b.text for b in sheet.rows[r])), 0)
                signed = next((first for first, end in blocks if first <= signed < end), signed)
            if p.gap:
                gap()
            sheet.rows.append(spread([Box(x, x, wrap=True, **({**own(p), "indent": 0} if lines else dict(size=look.size, ink=look.ink))) for x in p.parts], columns[i]))
            blocks.append((signed, len(sheet.rows)))
        elif p.kind in ("text", "bullet"):
            stands, moved = side(look, p), _steps(p.look) if lines and p.look and p.look.indent > 11 else 0          # less than that is no indent, somebody moved the ruler
            if stands == "justify" and moved and (moved > 1 or len(p.text) < 100):
                stands = "left"                                 # Excel cannot do both
            blank = "\u00a0" if stands == "justify" else " "        # normal blanks get wider in justified lines, a dot would move
            if lines:
                words(p.label + "\u00a0" * (2 if len(p.label) < 3 else 1) + p.text if p.label else p.text, **{**own(p), "align": stands, "indent": moved if stands == "left" else 0})
            else:
                words(blank * 3 * p.level * (p.kind == "bullet") + (p.label + blank + p.text if p.label else p.text), bold=p.bold, align=stands)
        signed = signed if p.parts else None
        if i in wanted:
            begun[len(sheet.rows) - 1] = wanted[i]
    while sheet.rows and not any(b is not None and b.text for b in sheet.rows[-1]):
        sheet.rows.pop()
    _heights(sheet, look)
    if sheet.breaks or content.header:
        usual = print_scale(sheet)[0]
        for scale in (usual, *range(usual - 3, 74, -3)):        # a little smaller, when that keeps the chapters on the pages the contents give
            sheet.scale = scale
            breaks, off = _pages(sheet, blocks, begun)
            if scale == usual or off < best:
                best, kept = off, (scale, breaks)
            if not off:
                break
        sheet.scale, sheet.breaks = kept
    return sheet


def print_scale(sheet: Sheet) -> tuple:
    """(percent, landscape) so that all columns fit the page. Excel prints them about 7 % wider than it shows them, so some room is
    kept free. One column too many would double the pages."""
    wide = sum(7 * w + 5 for w in sheet.widths) * PRINTED
    across = sum(sheet.widths) > 145
    return sheet.scale or max(10, min(100, int(100 * (10.7 if across else 7.27) * 96 / max(1, wide)))), across


def _pages(sheet: Sheet, blocks: list, begun: dict) -> tuple:
    """(rows, how many chapters stand on another page than the contents say). Rows where a printed page begins: where the document wants it, and before rows that would be cut in two. Every page gets a
    break of its own. If some were left to Excel, it would fill its pages a bit more and all others would shift. "begun" has the pages
    the contents of the document give: {row: page}. Pages are filled a bit less when that brings the chapters there."""
    scale, across = print_scale(sheet)
    full = ((595 if across else 842) - 72 * (1.6 if sheet.header else 1.2)) / scale * 100
    ends, best = {}, None
    for first, end in blocks:
        ends[first] = max(end, ends.get(first, 0))
    empty = [not any(b is not None and (b.text or b.fill) for b in row) for row in sheet.rows]
    for share in (0.94, 0.9, 0.86, 0.82, 0.78, 0.74, 0.7):
        room, out, used, thin = full * share, [], 0.0, 0
        for r, tall in enumerate(sheet.heights):
            block = sum(sheet.heights[r:ends[r]]) if r in ends else tall
            if r and (r in sheet.breaks or (used + tall > room and not empty[r]) or (r in ends and used + block > room >= block)):
                thin += bool(out) and out[-1] not in sheet.breaks and used < 0.2 * full
                out.append(r)
                used = 0.0
            used += tall
        off = sum(1 + sum(b <= r for b in out) != page for r, page in begun.items())
        if best is None or (off, thin) < best[0]:
            best = (off, thin), out
        if best[0] == (0, 0):
            break
    return best[1], best[0][0]


def overview(content, tables: list, sheets: list, look: Look, words: Words) -> Sheet:
    """The first sheet: what is where, and which totals do not add up."""
    notes = [(s, b) for s in sheets for row in s.rows for b in row if b is not None and b.note]
    sheet = Sheet(words.overview, words.overview, look.font, gridlines=False)
    pages = any(t.page for t in tables)
    heads = [words.sheet, words.section, *([words.page] if pages else []), words.rows, words.columns, words.totals]
    wide = len(heads)
    sheet.rows.append([Box(content.title or words.overview, content.title or words.overview, size=look.title_size, bold=True, ink=look.title_ink, cols=wide)] + [None] * (wide - 1))
    sheet.rows.append([Box() for _ in range(wide)])
    look_of = dict(fill=look.header_fill, ink=look.header_ink, bold=True, size=look.header_size, bottom=("medium", look.header_line) if look.header_line else ())
    sheet.rows.append([Box(h, h, align="left" if i < 2 else "center", **look_of) for i, h in enumerate(heads)])
    for t, s in zip(tables, sheets):
        wrong, sums = sum(1 for x, _ in notes if x is s), len({r for r, _ in t.sums})
        state = words.to_check.format(n=wrong) if wrong else words.fits if sums or t.products else words.none
        fill = "FBE3E1" if wrong else mix(GOOD, "FFFFFF", 0.8) if sums or t.products else ""
        line = ("thin", look.line_color)
        row = [Box(s.name, s.name, link=s.name, ink="1F5FBF", size=look.size, bottom=line), Box(t.section, t.section, size=look.size, ink=look.ink, wrap=True, bottom=line)]
        row += [Box(str(n or ""), n or None, pattern="0", align="center", size=look.size, ink=look.ink, bottom=line) for n in ([t.page] if pages else []) + [len(t.body), len(t.columns)]]
        sheet.rows.append(row + [Box(state, state, align="center", fill=fill, size=look.size, ink="8F1D14" if wrong else look.ink, bottom=line)])
    if notes:
        sheet.rows += [[Box() for _ in range(wide)], [Box(words.please_check, words.please_check, bold=True, size=look.size + 1, ink=look.title_ink, cols=wide)] + [None] * (wide - 1)]
        for s, b in notes[:40]:
            text = f"{s.name}: {b.note}"
            sheet.rows.append([Box(text, text, size=look.size, ink=look.ink, cols=wide, wrap=True)] + [None] * (wide - 1))
    _fit(sheet, look, (24, 30, *[9] * (wide - 3), 14))
    sheet.heights[2] = max(sheet.heights[2], 22)
    return sheet


def words_sheet(content, tables: list, look: Look, words: Words) -> Optional[Sheet]:
    """The text around the tables, so nothing of the document is missing."""
    captions = {t.caption for t in tables}
    rows, section, bare = [], "", False
    for i, p in enumerate(content.pieces):
        if p.kind == "heading":
            if bare:                                            # a heading with nothing but other headings or tables below
                rows.append((section, "", False, "left"))
            section, bare = f"{p.label} {p.text}".strip(), i not in captions
        elif p.kind in ("text", "bullet") and i not in captions:
            stands = look.text_align or ("justify" if p.align == "justify" else "left")
            blank = "\u00a0" if stands == "justify" else " "
            rows.append((section, blank * 3 * p.level * (p.kind == "bullet") + (p.label + blank + p.text if p.label else p.text), p.bold, stands))
            bare = False
    if bare:
        rows.append((section, "", False, "left"))
    if not rows:
        return None
    sheet = Sheet(words.text, words.text, look.font, gridlines=look.gridlines, freeze=1)
    head = dict(fill=look.header_fill, ink=look.header_ink, bold=True, size=look.header_size, bottom=("medium", look.header_line) if look.header_line else ())
    sheet.rows.append([Box(words.section, words.section, **head), Box(words.text, words.text, **head)])
    last = None
    for s, text, bold, stands in rows:
        sheet.rows.append([Box(s if s != last else "", (s if s != last else "") or None, size=look.size, ink=look.title_ink, bold=True, wrap=True, high=True), Box(text, text or None, size=look.size, ink=look.ink, bold=bold, align=stands, wrap=True, high=True)])
        last = s
    _fit(sheet, look, (28, 100), 100)
    sheet.heights[0] = max(sheet.heights[0], 22)
    return sheet


def compose(content, tables: list, look: Look, marks: str, choices: Choices) -> list:
    if choices.layout == "one" or not tables:
        return [on_one_sheet(content, tables, look, marks, choices)]
    sheets = [on_own_sheet(t, look, marks, choices) for t in tables]
    text = words_sheet(content, tables, look, choices.words)
    first = [overview(content, tables, sheets, look, choices.words)] if len(tables) > 1 or any(t.notes for t in tables) else []
    return [*first, *sheets, *([text] if text else [])]
