"""Excel and CSV files that become a PDF. "Same as the original" lets Excel save it, after wide sheets were told to fit the page.
For the looks of Klade the sheets are read cell by cell, as Excel shows them."""
import csv
import datetime
import io
import re
import shutil
import zipfile
from pathlib import Path

from lxml import etree

from ..readers.sheets import _delimiter
from ..readers.textish import decode_bytes
from ..util import UserError, clean_text, safe_zip_check
from . import words

EXTS = {".xlsx", ".xlsm", ".csv"}
MOST_ROWS, MOST_COLUMNS = 5000, 40
PRINTED = 1.1                                   # Excel prints columns about 7 % wider than it shows them
_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_BEFORE_SETUP = ("sheetPr", "dimension", "sheetViews", "sheetFormatPr", "cols", "sheetData", "sheetCalcPr", "sheetProtection", "protectedRanges", "scenarios", "autoFilter", "sortState", "dataConsolidate",
                 "customSheetViews", "mergeCells", "phoneticPr", "conditionalFormatting", "dataValidations", "hyperlinks", "printOptions", "pageMargins")


# ── same as the original ─────────────────────────────────────────────────────────────────────────
def fit_to_width(source: Path, out: Path):
    """A copy whose sheets fit the width of a page. Without that Excel cuts wide tables into strips. Sheets for which somebody chose
    a print size already stay as they are. Only the settings in the file are changed, so charts and pictures survive."""
    safe_zip_check(source)
    try:
        with zipfile.ZipFile(source) as old, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new:
            for item in old.infolist():
                data = old.read(item)
                if re.fullmatch(r"xl/worksheets/[^/]+\.xml", item.filename):
                    data = _fitted(data)
                new.writestr(item, data)
    except (zipfile.BadZipFile, etree.XMLSyntaxError, KeyError, ValueError) as e:
        shutil.copyfile(source, out)
        if isinstance(e, zipfile.BadZipFile):
            raise UserError("Could not open the Excel file. Is it damaged or protected with a password?") from e


def _fitted(xml: bytes) -> bytes:
    root = etree.fromstring(xml, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
    _lonely(root)
    setup, props = root.find(f"{_MAIN}pageSetup"), root.find(f"{_MAIN}sheetPr")
    fit = props.find(f"{_MAIN}pageSetUpPr") if props is not None else None
    if root.tag != f"{_MAIN}worksheet" or root.find(f"{_MAIN}colBreaks") is not None or (fit is not None and fit.get("fitToPage") in ("1", "true")):
        return xml
    if setup is not None and setup.get("scale", "100") != "100":        # a chosen size stays, unless a column falls off the page
        margins = root.find(f"{_MAIN}pageMargins")
        sides = sum(float(margins.get(k, 0.7)) for k in ("left", "right")) if margins is not None else 1.4
        room = ((11 if setup.get("orientation") == "landscape" else 8.27) - sides) * 96
        most = int(100 * room / max(1.0, 7 * _wide(root) * PRINTED))
        if most >= int(setup.get("scale")) or most < 10:
            return xml
        setup.set("scale", str(most))
        return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    if props is None:
        props = etree.Element(f"{_MAIN}sheetPr")
        root.insert(0, props)
    if fit is None:
        fit = etree.SubElement(props, f"{_MAIN}pageSetUpPr")
    fit.set("fitToPage", "1")
    if setup is None:
        setup = etree.Element(f"{_MAIN}pageSetup")
        at = max((i for i, e in enumerate(root) if isinstance(e.tag, str) and etree.QName(e).localname in _BEFORE_SETUP), default=-1)
        root.insert(at + 1, setup)
        setup.set("paperSize", "9")
    if setup.get("orientation", "default") == "default" and _wide(root) > 110:
        setup.set("orientation", "landscape")
    setup.set("fitToWidth", "1")
    setup.set("fitToHeight", "0")
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _lonely(root):
    """One forgotten cell in the last row of Excel would be thousands of empty pages."""
    data = root.find(f"{_MAIN}sheetData")
    cells = [(int(m[2]), m[1], c.get("r")) for c in (data.iter(f"{_MAIN}c") if data is not None else ()) if len(c) and (m := re.fullmatch(r"([A-Z]+)(\d+)", c.get("r", "")))]
    if cells and max(cells)[0] > 5000 + 20 * len(cells) or any(len(col) > 2 for _, col, _ in cells) and len(cells) < 2000:
        far = next((ref for _, col, ref in cells if len(col) > 2), max(cells)[2])
        raise UserError(f"Cell {far} is filled, far away from all others. That would be thousands of empty pages. Empty that cell in Excel, or choose \"Klade style\".")


def _wide(root) -> float:
    """How wide the filled columns are, in characters."""
    form = root.find(f"{_MAIN}sheetFormatPr")
    usual = float(form.get("defaultColWidth", 8.43)) if form is not None else 8.43
    last = 0
    for c in root.iter(f"{_MAIN}c"):
        if len(c) and (m := re.match(r"[A-Z]+", c.get("r", ""))):
            n = 0
            for sign in m[0]:
                n = n * 26 + ord(sign) - 64
            last = max(last, n)
    own = {}
    for col in root.iter(f"{_MAIN}col"):
        for n in range(int(col.get("min", 1)), min(int(col.get("max", 1)), last) + 1):
            own[n] = 0 if col.get("hidden") in ("1", "true") else float(col.get("width", usual))
    return sum(own.get(n, usual) for n in range(1, last + 1))


# ── cell by cell ─────────────────────────────────────────────────────────────────────────────────
def read(path: Path):
    from .pieces import Content, Piece
    sheets, title = _csv(path) if path.suffix.lower() == ".csv" else _workbook(path)
    out, warnings = [], []
    for name, rows, cut in sheets:
        made = _blocks(rows)
        if not made:
            continue
        if len(sheets) > 1 and made[0].kind != "title":
            made.insert(0, Piece("heading", name, 1))
        made[0].new_page = bool(out)
        out += made
        if cut:
            warnings.append(f"\"{name}\" is very large. The PDF shows its first {MOST_ROWS} rows and {MOST_COLUMNS} columns. \"Same as the original\" shows all of them.")
    if not out:
        raise UserError("The Excel file has no filled cells.")
    return Content(title or next((p.text for p in out if p.kind == "title"), "") or sheets[0][0], out, warnings)


def _csv(path: Path) -> tuple:
    from .pieces import Cell
    text = decode_bytes(path.read_bytes())
    lines = list(csv.reader(io.StringIO(text), delimiter=_delimiter(text)))
    rows, cut = [[Cell(clean_text(v)) for v in row[:MOST_COLUMNS]] for row in lines], any(any(row[MOST_COLUMNS:]) for row in lines)
    wide = max(map(len, rows), default=0)
    for r in rows:
        r += [Cell() for _ in range(wide - len(r))]
    return [("", rows[:MOST_ROWS], len(rows) > MOST_ROWS or cut)], ""


def _workbook(path: Path) -> tuple:
    import openpyxl
    safe_zip_check(path)
    try:
        shown = openpyxl.load_workbook(path, data_only=True)
    except Exception as e:  # noqa: BLE001 - openpyxl raises all kinds of errors for broken files
        raise UserError("Could not open the Excel file. Is it damaged or protected with a password?") from e
    visible = [ws for ws in shown.worksheets if ws.sheet_state == "visible"]
    said = " ".join(str(c) for ws in visible for r in ws.iter_rows(max_row=300, max_col=MOST_COLUMNS, values_only=True) for c in r if isinstance(c, str))
    marks = "\u00a0," if words.of(said) in (words.LATVIAN, words.RUSSIAN) else ",."
    return [(ws.title, *_cells(ws, marks)) for ws in visible], clean_text(shown.properties.title or "")


def _cells(ws, marks: str) -> tuple:
    """(rows, whether some were left out)"""
    from .pieces import Cell
    filled = [at for at, c in ws._cells.items() if c.value is not None and at[0] <= MOST_ROWS and at[1] <= MOST_COLUMNS]       # one forgotten cell far away is no reason to draw thousands of empty rows
    last_r, last_c = max((r for r, _ in filled), default=0), max((c for _, c in filled), default=0)
    off_r = {r for r, d in ws.row_dimensions.items() if d.hidden}
    off_c = {n for d in ws.column_dimensions.values() if d.hidden and d.min for n in range(d.min, (d.max or d.min) + 1)}
    grid = {}
    for row in ws.iter_rows(max_row=last_r, max_col=last_c):
        for c in row:
            if c.value is not None:
                side = c.alignment.horizontal if c.alignment is not None else None
                grid[c.row, c.column] = Cell(text(c.value, c.number_format or "", marks), 1, 1, bool(c.font and c.font.b), side if side in ("center", "right") else "left" if side == "left" else "")
                if isinstance(c.value, (int, float)) and not isinstance(c.value, bool):
                    grid[c.row, c.column].raw = c.value
                if c.font and c.font.sz and c.font.sz >= 14:
                    grid[c.row, c.column].big = True
    rows, keep_r, keep_c = [], [r for r in range(1, last_r + 1) if r not in off_r], [c for c in range(1, last_c + 1) if c not in off_c]
    covered = {}
    for area in ws.merged_cells.ranges:
        top = grid.get((area.min_row, area.min_col))
        if top is not None:
            top.rows, top.cols = max(1, sum(area.min_row <= r <= area.max_row for r in keep_r)), max(1, sum(area.min_col <= c <= area.max_col for c in keep_c))
        for r in range(area.min_row, min(area.max_row, last_r) + 1):
            for c in range(area.min_col, min(area.max_col, last_c) + 1):
                if (r, c) != (area.min_row, area.min_col):
                    covered[r, c] = top is not None
    for r in keep_r:
        rows.append([None if covered.get((r, c)) else grid.get((r, c)) or Cell() for c in keep_c])
    return rows, any(c.value is not None and (r > MOST_ROWS or n > MOST_COLUMNS) for (r, n), c in ws._cells.items())


def text(value, pattern: str, marks: str) -> str:
    """A value as Excel shows it."""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime.datetime):
        return value.strftime("%d.%m.%Y") if value.time() == datetime.time() else value.strftime("%d.%m.%Y %H:%M")
    if isinstance(value, datetime.date):
        return value.strftime("%d.%m.%Y")
    if isinstance(value, datetime.time):
        return value.strftime("%H:%M")
    if isinstance(value, datetime.timedelta):
        minutes = round(value.total_seconds() / 60)
        return f"{minutes // 60}:{minutes % 60:02d}"
    if not isinstance(value, (int, float)):
        return "\n".join(clean_text(line) for line in str(value).split("\n")).strip()
    sections = pattern.split(";")
    first = sections[1] if value < 0 and len(sections) > 1 else sections[0]
    plain = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.|_.', "", first)
    if first in ("", "@") or "general" in first.lower():
        number = f"{abs(round(value, 9)):.11g}"
        number = number.replace(".", marks[1]) if "e" not in number else number
        return f"-{number}" if value < 0 else number
    percent = "%" in plain
    after = plain.replace("%", "").split(".", 1)
    digits = sum(c in "0#?" for c in after[1]) if len(after) > 1 else 0
    number = f"{abs(value) * (100 if percent else 1):,.{digits}f}".translate({44: marks[0] if "," in after[0] or " " in after[0].strip() else None, 46: marks[1]})
    unit = "%" if percent else _unit(first)
    number = number + unit if unit == "%" else f"{number}\u00a0{unit}" if unit else number
    if value >= 0 or not re.search(r"[1-9]", number):
        return ("+" if plain.strip().startswith("+") and value > 0 else "") + number
    return f"({number})" if "(" in plain else f"-{number}"


def _unit(pattern: str) -> str:
    m = re.search(r"\[\$([^\-\]]+)", pattern) or re.search(r"([€$£₽])", pattern) or re.search(r'"\s*([^\W\d_]{1,8}[²³]?|[€$£₽])\.?\s*"', pattern)
    return m[1].strip() if m else ""


def _blocks(rows: list) -> list:
    """Tables and lines of text. An empty row ends a table."""
    from .pieces import Grid, Piece, _straight, _without_empty
    out, block, first, gap = [], [], True, 0

    def filled(row):
        return [c for c in row if c is not None and c.text]

    def close():
        nonlocal first
        while block and len(filled(block[0])) == 1 and block[0][0] is not None and not (len(block) > 1 and len(filled(block[1])) == 1 and any(len(filled(r)) > 1 for r in block[1:]) and not filled(block[0])[0].bold):
            c = filled(block.pop(0))[0]
            big = first and (getattr(c, "big", False) or c.bold)
            out.append(Piece("title" if big else "text", c.text, bold=c.bold, align="" if c.align == "left" else c.align))
            first = False
        tail = []
        while block and len(filled(block[-1])) == 1 and len(filled(block[-1])[0].text) > 40:         # a remark below a table
            tail.insert(0, filled(block.pop())[0])
        if block:
            grid = _straight(_without_empty(Grid([list(r) for r in block], 0)))
            if max(len(filled(r)) for r in grid.rows) > 1:
                out.append(Piece("table", grid=grid))
            else:
                out.extend(Piece("text", filled(r)[0].text, bold=filled(r)[0].bold) for r in grid.rows if filled(r))
        out.extend(Piece("text", c.text, bold=c.bold) for c in tail)
        block.clear()
        first = False
    for row in rows:
        if filled(row):
            block.append(row)
        else:
            gap += 1
            if block and not any(c is not None and c.rows > 1 for r in block[-3:] for c in r):
                close()
    close()
    return out
