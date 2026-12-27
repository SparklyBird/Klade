"""Excel and CSV files. Every sheet becomes a heading with its tables. Long lists are summed up, see views.py."""
import csv
import datetime
import io
import re
import zipfile
from collections import Counter
from pathlib import Path

from ..content import Block, Document
from ..util import UserError, clean_text, safe_zip_check
from .textish import decode_bytes
from .views import Cell, Views, shown

MOST_ROWS, MOST_COLUMNS = 20_000, 30
KEPT_ROWS = 400                        # of a long list, for questions in the chat. The sums count all rows


def _cell(value, pattern: str = "") -> Cell:
    """A cell as Excel shows it, near enough: percentages, dates, no endless decimals."""
    if value is None:
        return Cell()
    if isinstance(value, bool):
        return Cell("yes" if value else "no")
    if isinstance(value, datetime.datetime):
        return Cell(value.strftime("%Y-%m-%d") if value.time() == datetime.time() else value.strftime("%Y-%m-%d %H:%M"), date=value.date())
    if isinstance(value, datetime.date):
        return Cell(value.isoformat(), date=value)
    if isinstance(value, datetime.time):
        return Cell(value.isoformat())
    if isinstance(value, (int, float)):
        first = pattern.split(";")[0]
        percent, named = "%" in first, first not in ("", "General", "@")
        number = value * 100 if percent else value
        if named:
            after = re.sub(r'"[^"]*"|\[[^\]]*\]', "", first).split(".", 1)
            digits = sum(c in "0#?" for c in after[1].split("%")[0].split(" ")[0]) if len(after) > 1 else 0
        else:
            text = f"{round(number, 6):.10g}"
            digits = len(text.split(".")[1]) if "." in text and "e" not in text else 0
        sign = "%" if percent else next((s for s in "€$£" if s in first), "")
        text = shown(number, digits, sign)
        if "," not in first and not sign:
            text = text.replace(",", "")
        unit = re.search(r'"\s*([^\W\d_]{1,8}[²³]?)\s*"|\[\$([A-Z]{3})\b', first)
        return Cell(text, float(number), None, digits, sign, (unit[1] or unit[2]) if unit and not sign else "")
    return _typed(clean_text(str(value)))


_NUMBER = re.compile(r"([€$£]?)\s?(-?)\s?(\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{1,3}(?:\.\d{3})+,\d+|\d+(?:[.,]\d+)?)\s?([%€$£]?)")
_DATE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T].*)?|(\d{1,2})\.(\d{1,2})\.(\d{4})\.?|(\d{4})-(\d{1,2})")


def _typed(text: str) -> Cell:
    """Numbers and dates that were stored as text, and everything in a CSV file."""
    t = text.strip()
    m = _DATE.fullmatch(t)
    if m:
        y, mo, d = (int(m[1]), int(m[2]), int(m[3])) if m[1] else (int(m[6]), int(m[5]), int(m[4])) if m[4] else (int(m[7]), int(m[8]), 1)
        try:
            return Cell(t, date=datetime.date(y, mo, d))
        except ValueError:
            return Cell(text)
    m = _NUMBER.fullmatch(t)
    if not m or re.match(r"0\d", m[3]):                    # 007 is a code
        return Cell(text)
    raw = re.sub(r"[ \u00a0\u202f]", "", m[3])
    if "," in raw and "." in raw:
        raw = raw.replace(".", "").replace(",", ".") if raw.rfind(",") > raw.rfind(".") else raw.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(?:,\d{3})+", raw):
        raw = raw.replace(",", "")
    else:
        raw = raw.replace(",", ".")
    return Cell(text, -float(raw) if m[2] else float(raw), None, len(raw.split(".")[1]) if "." in raw else 0, m[4] or m[1])


def _sheet(name: str, rows: list, views: Views):
    """Empty rows part tables. A line with one filled cell above a table is its title."""
    table, title = [], ""
    if name:
        views.blocks.append(Block("heading", name, 1))

    def close():
        nonlocal title
        if not table:
            return
        used = [c for c in range(max(map(len, table))) if any(c < len(r) and r[c].text for r in table)]
        body = [[r[c] if c < len(r) else Cell() for c in used] for r in table]
        if len(body) == 1 or len(used) == 1:
            views.blocks += [Block("paragraph", " ".join(c.text for c in r if c.text)) for r in body]
        else:
            views.add(name, title, body)
        table.clear()
        title = ""
    for row in rows:
        filled = [c for c in row if c.text]
        if not filled:
            close()
        elif len(filled) == 1 and not table and len(filled[0].text) > 3:
            if title:
                views.blocks.append(Block("paragraph", title))
            title = filled[0].text if len(filled[0].text) <= 90 else ""
            if not title:
                views.blocks.append(Block("paragraph", filled[0].text))
        else:
            table.append(row[:MOST_COLUMNS])
    if title and not table:
        views.blocks.append(Block("paragraph", title))
    close()


def _document(name: str, sheets: list, warnings: list) -> Document:
    """sheets: [(name, rows of cells)]"""
    words = " ".join(c.text for _, rows in sheets for r in rows[:12] for c in r if c.value is None)
    views = Views(plain=words.isascii())
    for sheet, rows in sheets:
        at = len(views.blocks)
        _sheet(sheet, rows, views)
        if len(views.blocks) == at + 1:
            views.blocks.pop()                             # an empty sheet
    for b in views.blocks:
        if b.role == "rows" and len(b.rows) > KEPT_ROWS + 1:
            b.rows = b.rows[:KEPT_ROWS + 1]
    return Document(name, views.blocks, "sheet", warnings=warnings)


_EMPTY_FORMULA = re.compile(rb"</f>\s*(?:<v\s*/>|<v>\s*</v>)?\s*</c>|<f[^>]*/>\s*</c>")


def _formulas_without_results(path: Path) -> bool:
    """Excel saves the result next to each formula. Files written by scripts often have the formula alone."""
    try:
        with zipfile.ZipFile(path) as z:
            return any(_EMPTY_FORMULA.search(z.read(n)) for n in z.namelist() if n.startswith("xl/worksheets/") and n.endswith(".xml") and z.getinfo(n).file_size < 60_000_000)
    except (OSError, zipfile.BadZipFile, KeyError):
        return False


def read_sheets(path: Path) -> Document:
    try:
        import openpyxl
    except ImportError:
        raise UserError("Excel files need one more package. Close Klade and start it again with Klade.bat, it installs what is missing.")
    safe_zip_check(path)
    try:
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception:  # noqa: BLE001 - whatever openpyxl stumbles over, the file cannot be used
        raise UserError("This Excel file cannot be read. Old .xls files: save them as .xlsx first.") from None
    sheets, warnings = [], []
    try:
        for sheet in book.worksheets:
            if sheet.sheet_state != "visible":
                continue
            sheet.reset_dimensions()                       # some programs write a wrong size into the file
            rows = [[_cell(c.value, c.number_format or "") for c in row] for row in sheet.iter_rows(max_row=MOST_ROWS + 1, max_col=MOST_COLUMNS + 1)]
            if any(len(r) > MOST_COLUMNS and r[MOST_COLUMNS].text for r in rows):
                warnings.append(f"Only the first {MOST_COLUMNS} columns of sheet \"{sheet.title}\" were read.")
            rows = [r[:MOST_COLUMNS] for r in rows]
            if len(rows) > MOST_ROWS:
                rows = rows[:MOST_ROWS]
                warnings.append(f"Only the first {MOST_ROWS:,} rows of sheet \"{sheet.title}\" were read.")
            sheets.append((sheet.title, rows))
    finally:
        book.close()
    if _formulas_without_results(path):
        warnings.append("Some formulas in this file have no saved result, so their cells count as empty. Open it in Excel, save it once and try again.")
    return _document(path.stem, sheets, warnings)


def _delimiter(text: str) -> str:
    """The sign that cuts most lines into the same number of cells. Commas come last: many countries write 1,5 for 1.5."""
    lines = [line for line in text[:20_000].splitlines()[:-1] or [text] if line.strip()][:60]
    best, found = 0, ","
    for sign in "\t;|,":
        counts = Counter(len(r) for r in csv.reader(lines, delimiter=sign))
        cells, same = max(counts.items(), key=lambda c: (c[1], c[0]), default=(1, 0))
        if cells > 1 and same / len(lines) > best + 0.1:
            best, found = same / len(lines), sign
    return found


def read_csv(path: Path) -> Document:
    text = decode_bytes(path.read_bytes())
    rows = []
    for row in csv.reader(io.StringIO(text), delimiter=_delimiter(text)):
        rows.append([_typed(clean_text(c)) for c in row])
        if len(rows) > MOST_ROWS:
            break
    warnings = [f"Only the first {MOST_ROWS:,} rows were read."] if len(rows) > MOST_ROWS else []
    return _document(path.stem, [(path.stem, rows[:MOST_ROWS])], warnings)
