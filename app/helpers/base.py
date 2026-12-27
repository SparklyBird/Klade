"""What all helpers share. A helper is a module with three functions:

    read(desk) -> state          looks at the files, with the model where that is needed
    build(desk, state) -> Made   writes the result, never with the model
    act(desk, state, action) -> new state, for one click or wish of the user

state is plain JSON, so it can be kept for the list of last files and taken back with "Undo"."""
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from ..convert import looks, sheets
from ..convert.suit import _view
from ..convert.values import pattern, shown
from ..util import UserError

RIGHT, LEFT, CENTER = "right", "left", "center"


@dataclass
class Desk:
    """Everything a helper may use."""
    folder: Path
    files: list                     # [(path, extension, name)]
    options: object                 # HelperOptions
    text: Optional[str] = None      # pasted instead of a file
    model: Callable = lambda lang="": None          # loads the model, or None when none is set up. lang: "lv" for the one that writes Latvian, if there is one
    say: Callable[[float, str], None] = lambda share, text: None
    stopped: Callable[[], bool] = lambda: False
    content: Callable = None        # (path, extension, name) -> Content
    printed: Callable = None        # (path, extension) -> PDF of a Word file, or None
    cache: dict = field(default_factory=dict)       # what need not be read again for every click

    @property
    def lang(self) -> str:
        """What Klade writes itself: headers of a table, names of categories."""
        return self.options.window if self.options.window in ("lv", "ru") else "en"

    def need_model(self, lang: str = ""):
        llm = self.model(lang)
        if llm is None:
            raise UserError("This needs the AI. Open Settings and choose a model or enter an API key.")
        return llm


@dataclass
class Made:
    view: dict                      # for the window
    path: Optional[Path] = None
    filename: str = ""
    kind: str = ""
    sheets: list = field(default_factory=list)      # preview of a workbook
    pdf: Optional[Path] = None      # or of pages
    extra: dict = field(default_factory=dict)       # other downloads: {"clean": (path, file name)}
    warnings: list = field(default_factory=list)


def obj(**fields) -> dict:
    return {"type": "object", "properties": fields, "required": list(fields)}


def many(of, most: int, least: int = 0) -> dict:
    out = {"type": "array", "items": of, "minItems": least}
    return {**out, "maxItems": most} if most <= 40 else out     # the grammar of a local model has one level for each of them


WORD = {"type": "string"}


def line(text, limit: int = 400) -> str:
    return " ".join(str(text or "").split())[:limit]


_SUM = re.compile(r"\b(?:kopā|pavisam|summa kopā|total|sum|subtotal|итого|всего|gesamt|summe)\b", re.I)


def totals(t) -> set:
    """The rows of a table that are totals and nothing else. In a list the amounts of one row can by chance be the sum of the rows
    above. Such a row has a name like all others, and it must not get lost."""
    usual = sorted(sum(c is not None and bool(c.text.strip()) for c in r) for r in t.body)[len(t.body) // 2] if t.body else 0
    return {i for i in t.totals if any(c is not None and _SUM.search(c.text) for c in t.body[i]) or sum(c is not None and bool(c.text.strip()) for c in t.body[i]) < usual}


def heads_and_rows(t, limit: int = 200) -> tuple:
    """(names of the columns, rows of words) of a list. When every column holds words, nothing tells the names from the rows. In a list
    the first row names the columns, so it is taken when it has no numbers."""
    sums, heads = totals(t), [line(h, 60) for h in t.heads]
    rows = [[line(c.text, limit) if c is not None else "" for c in r] for i, r in enumerate(t.body) if i not in sums]
    rows = [r for r in rows if any(r)]
    if not any(heads) and len(rows) > 1 and all(rows[0]) and len(set(rows[0])) == len(rows[0]) and not any(re.search(r"\d", x) for x in rows[0]):
        heads, rows = [x[:60] for x in rows[0]], rows[1:]
    return [h or f"Column {i + 1}" for i, h in enumerate(heads)], rows


# ── workbooks ────────────────────────────────────────────────────────────────────────────────────
LOOK = looks.LOOKS["slate"][1]
MONEY = pattern(2, "", True)


def money(value, marks: str = "\u00a0,") -> str:
    return "" if value is None else shown(value, 2, "", True, marks)


@dataclass
class Col:
    name: str
    kind: str = "text"              # text | money | date | number
    wide: int = 0                   # characters at most, 0 = as the words need
    total: bool = False


def cell(value, kind: str = "text", marks: str = "\u00a0,", **more) -> sheets.Box:
    """One box of a sheet, as people see it and as Excel keeps it."""
    more = {"size": LOOK.size, "ink": LOOK.ink, **more}
    if value is None or value == "":
        return sheets.Box(**more)
    if kind == "money":
        return sheets.Box(money(value, marks), value, MONEY, align=RIGHT, **more)
    if kind == "number":
        return sheets.Box(shown(value, 0, "", True, marks), value, "#,##0", align=RIGHT, **more)
    if kind == "date":
        return sheets.Box(value.strftime("%d.%m.%Y"), value, "dd.mm.yyyy", align=CENTER, **more)
    return sheets.Box(str(value), str(value), wrap=len(str(value)) > 40, **more)


def table_sheet(name: str, cols: list, rows: list, marks: str = "\u00a0,", total: str = "", notes: Optional[dict] = None, formulas: Optional[dict] = None, results: Optional[dict] = None) -> sheets.Sheet:
    """A sheet with one table. rows: values in the order of cols. notes: {(row, column): why it is marked}. formulas: {(row, column): formula},
    results: what they come to. total: the word in front of the sums."""
    sheet = sheets.Sheet(name, name, LOOK.font, gridlines=False, freeze=1)
    beside = [c > 0 and col.kind == "text" and cols[c - 1].kind in ("money", "number") for c, col in enumerate(cols)]     # numbers end where these words begin
    head = dict(fill=LOOK.header_fill, ink=LOOK.header_ink, bold=True, size=LOOK.header_size, wrap=True)
    sheet.rows.append([sheets.Box(c.name, c.name, align=LEFT if c.kind == "text" else RIGHT if c.kind != "date" else CENTER, indent=2 * (len(rows) > 2 and c.kind not in ("text", "date")) or int(beside[i]), **head) for i, c in enumerate(cols)])    # indent: beside the arrow of the filter
    for r, row in enumerate(rows):
        out = []
        for c, (col, value) in enumerate(zip(cols, row)):
            b = cell(value, col.kind, marks)
            b.indent = int(beside[c])
            if formulas and (r, c) in formulas:
                b.formula = formulas[r, c]
            if notes and (r, c) in notes:
                b.note, b.fill, b.ink = notes[r, c], "FBE3E1", "8F1D14"
            b.bottom = ("thin", "E3E7EB")
            out.append(b)
        sheet.rows.append(out)
    if total and rows:
        out = []
        for c, col in enumerate(cols):
            if col.total:
                whole = round(sum(r[c] for r in rows if isinstance(r[c], (int, float))), 2)
                b = cell(whole, col.kind, marks)
                b.formula = f"=SUM({sheets.letter(c)}2:{sheets.letter(c)}{len(rows) + 1})"
            else:
                b = cell(total if c == 0 else "")
            b.bold, b.top = True, ("thin", LOOK.ink)
            out.append(b)
        sheet.rows.append(out)
    if len(rows) > 2:
        sheet.filter = 0, 0, len(rows), len(cols) - 1
    sheets._fit(sheet, LOOK, most=max([c.wide for c in cols] + [38]))
    for c, col in enumerate(cols):
        if col.wide:
            sheet.widths[c] = min(sheet.widths[c], col.wide)
        sheet.widths[c] = max(sheet.widths[c], len(col.name) + (6 if sheet.filter else 2)) + 1.5 * beside[c]          # the arrow of the filter covers the end of a name
    sheets._heights(sheet, LOOK)
    sheet.heights[0] = max(sheet.heights[0], 24)
    return sheet


def preview(made: list) -> list:
    return [_view(s) for s in made]
