"""How a workbook looks: like the document, in one of six built-in looks, or in one copied from an example workbook."""
import re
import zipfile
from collections import Counter
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Optional

from lxml import etree
from openpyxl import load_workbook
from openpyxl.styles.colors import COLOR_INDEX

from ..render.colors import contrast
from ..util import UserError, safe_zip_check
from .tables import _TOTAL


@dataclass(frozen=True)
class Look:
    font: str = "Calibri"
    size: float = 11
    ink: str = "000000"
    paper: str = ""                 # behind all rows, "" = none
    band: str = ""                  # behind every second row
    lines: str = "none"             # none | rows | grid
    line_color: str = "D0D5DB"
    header_fill: str = "2F3B52"
    header_ink: str = "FFFFFF"
    header_bold: bool = True
    header_size: float = 11
    header_align: str = "center"    # center | left | column = like the column below
    text_align: str = ""            # of the text between the tables: left | justify | center | right, "" = as in the document
    heading_align: str = ""         # the same for headings
    header_line: str = ""           # color of a line under the header
    total_fill: str = ""
    total_ink: str = ""
    total_bold: bool = True
    total_line: str = "thin"        # none | thin | double
    first_bold: bool = False
    title: bool = False             # the name of the table above it
    title_ink: str = "2F3B52"
    title_size: float = 15
    negative: str = ""              # minus | red | brackets, "" = as in the document
    chips: bool = True              # a color for each of a few different words, like Paid and Open
    filter: bool = True
    freeze: bool = True
    gridlines: bool = True          # the gray lines of Excel itself
    doc: bool = False               # letters, borders and indents as in the Word file. The rest is for files that do not say them
    wished: tuple = ()              # what the user changed in it

    def facts(self) -> dict:
        return asdict(self)


def side(look: Look, p) -> str:
    """Where the lines of a paragraph begin and end. What the document centers or puts on the right is no running text and stays."""
    if look.doc and getattr(p, "look", None) is not None and p.kind in ("title", "heading"):
        return look.heading_align or p.look.align.replace("justify", "") or "left"
    if p.kind in ("title", "heading"):
        return look.heading_align or (p.align if p.align != "justify" else "") or "left"
    return p.align if p.align in ("center", "right") else look.text_align or p.align or "left"


LOOKS = {
    "word": ("Original", Look(font="Arial", size=10, header_fill="", header_ink="000000", header_size=10, lines="grid", line_color="000000", title_ink="000000", title_size=14, total_line="none",
                              chips=False, filter=False, gridlines=False, doc=True)),
    "slate": ("Slate", Look()),
    "ledger": ("Ledger", Look(font="Cambria", header_fill="", header_ink="1A1A1A", header_align="column", header_line="1A1A1A", lines="rows", line_color="DADADA", total_line="double", title=True,
                              title_ink="1A1A1A", title_size=16, chips=False, filter=False, gridlines=False)),
    "forest": ("Forest", Look(header_fill="1E6B45", band="EDF5F0", header_align="column", total_fill="D3E8DB", total_ink="123F29", title_ink="1E6B45", gridlines=False)),
    "ocean": ("Ocean", Look(header_fill="1F4E79", band="", lines="rows", line_color="C9D8E6", header_align="column", total_fill="E4EDF6", total_ink="163A5B", title=True, title_ink="1F4E79", negative="red", gridlines=False)),
    "amber": ("Amber", Look(header_fill="F2B705", header_ink="1F1A05", band="FFF9E6", header_align="left", total_fill="FBE7A6", title_ink="7A5B00", first_bold=True, gridlines=False)),
    "grid": ("Grid", Look(font="Arial", size=10, header_size=10, header_fill="E9ECEF", header_ink="1A1A1A", lines="grid", line_color="A9B0B7", header_align="center", chips=False, title_ink="1A1A1A", gridlines=False)),
}
HEX = re.compile(r"[0-9A-Fa-f]{6}")


def mix(color: str, other: str, part: float) -> str:
    """part 0 = the color, 1 = the other one"""
    a, b = (tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) for c in (color, other))
    return "".join(f"{round(x + (y - x) * part):02X}" for x, y in zip(a, b))


def on(fill: str) -> str:
    """Black or white, whatever is easier to read on a color."""
    return "FFFFFF" if contrast("FFFFFF", fill) >= contrast("1A1A1A", fill) else "1A1A1A"


def dark(color: str, paper: str = "FFFFFF", least: float = 4.5) -> str:
    """The same color, dark enough to read words in it."""
    other, part = ("000000" if contrast("000000", paper) > contrast("FFFFFF", paper) else "FFFFFF"), 0.0
    while contrast(mix(color, other, part), paper) < least and part < 1:
        part += 0.05
    return mix(color, other, min(part, 1))


def tinted(look: Look, color: str) -> Look:
    """The look in another main color."""
    if not color:
        return look
    color = color.upper()
    if look.doc:
        return replace(look, title_ink=dark(color), header_fill=color, header_ink=on(color), wished=tuple(dict.fromkeys((*look.wished, "title_ink", "header_fill", "header_ink"))))
    new = replace(look, title_ink=dark(color), line_color=mix(color, "FFFFFF", 0.72) if look.lines != "none" else look.line_color)
    if look.header_fill:
        new = replace(new, header_fill=color, header_ink=on(color))
    else:
        new = replace(new, header_ink=dark(color), header_line=color)
    if look.band:
        new = replace(new, band=mix(color, "FFFFFF", 0.92))
    if look.total_fill:
        new = replace(new, total_fill=mix(color, "FFFFFF", 0.8), total_ink=dark(color, mix(color, "FFFFFF", 0.8)))
    return new


def split(name: str) -> tuple:
    """"slate#1F4E79" -> ("slate", "1F4E79")"""
    look, _, color = (name or "").partition("#")
    return (look if look in LOOKS else ""), (color.upper() if HEX.fullmatch(color) else "")


def built_in(name: str) -> Look:
    look, color = split(name)
    return tinted(LOOKS[look or "word"][1], color)


def changed(look: Look, changes: dict) -> Look:
    """The wishes of the user on top. Unknown ones are left out."""
    known = {f.name: f.type for f in fields(Look)}
    found = {k: v for k, v in changes.items() if k in known}
    return replace(look, **found, wished=tuple(dict.fromkeys((*look.wished, *(k for k in found if k != "text_align")))))


# ── an example workbook ──────────────────────────────────────────────────────────────────────────
class _Colors:
    """The colors of cells. Excel writes most of them as "accent 1, 40% lighter"."""
    ORDER = ("lt1", "dk1", "lt2", "dk2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink")
    OFFICE = ("FFFFFF", "000000", "E7E6E6", "44546A", "4472C4", "ED7D31", "A5A5A5", "FFC000", "5B9BD5", "70AD47", "0563C1", "954F72")

    def __init__(self, theme: Optional[bytes]):
        self.theme = list(self.OFFICE)
        try:
            root = etree.fromstring(theme, etree.XMLParser(resolve_entities=False, no_network=True)) if theme else None
        except etree.XMLSyntaxError:
            root = None
        if root is not None:
            for i, name in enumerate(self.ORDER):
                hit = root.xpath(f"//*[local-name()='clrScheme']/*[local-name()='{name}']/*")
                value = hit and (hit[0].get("lastClr") or hit[0].get("val") or "")
                if value and HEX.fullmatch(value):
                    self.theme[i] = value.upper()

    def of(self, c) -> str:
        """"" = automatic"""
        if c is None:
            return ""
        base = ""
        if c.type == "rgb" and isinstance(c.rgb, str) and re.fullmatch(r"[0-9A-Fa-f]{8}", c.rgb):
            base = c.rgb[2:].upper()
        elif c.type == "theme" and isinstance(c.theme, int) and c.theme < len(self.theme):
            base = self.theme[c.theme]
        elif c.type == "indexed" and isinstance(c.indexed, int) and c.indexed < len(COLOR_INDEX):
            base = COLOR_INDEX[c.indexed][2:].upper()
        if base and c.tint:
            base = mix(base, "FFFFFF" if c.tint > 0 else "000000", min(abs(c.tint), 1))
        return base

    def fill(self, cell) -> str:
        f = cell.fill
        if f is None or getattr(f, "fill_type", None) is None:
            return ""
        if f.fill_type == "solid":
            color = self.of(f.fgColor)
            return "" if color == "FFFFFF" else color
        stops = getattr(f, "stop", None)                        # a gradient
        return self.of(stops[0].color) if stops else ""

    def table_style(self, name: str) -> dict:
        """The colors of Excel's own table styles, which are nowhere in the file."""
        m = re.fullmatch(r"TableStyle(Light|Medium|Dark)(\d+)", name or "")
        if not m:
            return {}
        n = int(m[2]) - 1
        main = self.theme[3 + n % 7] if n % 7 else self.theme[1]
        pale = mix(main, "FFFFFF", 0.8)
        if m[1] == "Light" and n < 7:
            return {"header_fill": "", "header_ink": dark(main), "header_line": main, "band": pale, "total_line": "thin"}
        if m[1] == "Light":
            return {"header_fill": main if n < 14 else "", "header_ink": on(main) if n < 14 else "000000", "lines": "rows" if n < 14 else "grid", "line_color": main, "band": "" if n < 14 else pale, "total_line": "double"}
        return {"header_fill": main, "header_ink": on(main), "band": pale if m[1] == "Medium" else mix(main, "FFFFFF", 0.6), "lines": "rows" if m[1] == "Medium" and n < 7 else "none", "line_color": mix(main, "FFFFFF", 0.4), "total_line": "double"}


def _most(values, default=""):
    counted = Counter(values)
    return counted.most_common(1)[0][0] if counted else default


def _side(side) -> str:
    return getattr(side, "style", None) or "" if side is not None else ""


def from_example(path: Path) -> Look:
    """The look of the biggest table in a workbook."""
    safe_zip_check(path)
    if path.stat().st_size > 25 * 1024 * 1024:
        raise UserError("This example is very large. Use a smaller workbook with the same look.")
    try:
        book = load_workbook(path)
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, etree.XMLSyntaxError) as e:
        raise UserError("Could not open the example as an Excel workbook.") from e
    colors, best = _Colors(book.loaded_theme), None
    for ws in book.worksheets:
        if ws.sheet_state != "visible" or not ws.max_row or ws.max_row < 2:
            continue
        found = _find_table(ws, colors)
        if found and (best is None or found[0] > best[0]):
            best = (*found, ws)
    if best is None:
        raise UserError("The example has no table. Klade copies the look of a table with a header.")
    _, head, first, last, ws = best
    return _look(ws, head, first, last, colors)


def _filled(row) -> list:
    return [c for c in row if c.value not in (None, "")]


def _find_table(ws, colors) -> Optional[tuple]:
    """(size, header row, first column, last column)"""
    if ws.tables:
        t = max(ws.tables.values(), key=lambda t: len(t.ref))
        cells = ws[t.ref]
        if isinstance(cells, tuple) and isinstance(cells[0], tuple):
            return len(cells) * len(cells[0]) + 10, cells[0][0].row, cells[0][0].column, cells[0][-1].column
    rows, best = list(ws.iter_rows(min_row=1, max_row=min(ws.max_row, 40), max_col=min(ws.max_column, 60))), None
    for i, row in enumerate(rows[:25]):
        own = _filled(row)
        if len(own) < 2 or sum(isinstance(c.value, str) for c in own) < 0.7 * len(own):
            continue
        below = next((_filled(r) for r in rows[i + 1:i + 3] if _filled(r)), [])
        if not below:
            continue
        special = sum(bool(colors.fill(c)) for c in own) * 2 + sum(bool(c.font and c.font.b) for c in own)
        other = sum(bool(colors.fill(c)) for c in below) + sum(bool(c.font and c.font.b) for c in below)
        score = (special > other, len(own), -i)
        if best is None or score > best[0]:
            best = score, own[0].row, own[0].column, own[-1].column
    if best is None:
        return None
    return min(ws.max_row, 500) * best[0][1], *best[1:]


def _look(ws, head: int, first: int, last: int, colors: _Colors) -> Look:
    header = [ws.cell(head, c) for c in range(first, last + 1)]
    body = []
    for row in ws.iter_rows(min_row=head + 1, max_row=min(ws.max_row, head + 400), min_col=first, max_col=last):
        if not _filled(row):
            break
        body.append(row)
    if not body:
        raise UserError("The table in the example has no rows.")
    end = body[-1] if len(body) > 2 and (_TOTAL.match(str(_filled(body[-1])[0].value)) or (all(c.font.b for c in _filled(body[-1])) and not all(c.font.b for c in _filled(body[-2])))) else None
    plain = body[:-1] if end else body
    cells = [c for r in plain[:60] for c in _filled(r)]
    out = {"font": _most((c.font.name for c in cells if c.font.name), "Calibri"), "size": float(_most((c.font.sz for c in cells if c.font.sz), 11)),
           "ink": _most(colors.of(c.font.color) for c in cells) or "000000", "chips": False, "gridlines": ws.sheet_view.showGridLines is not False,
           "freeze": ws.freeze_panes is not None or bool(ws.tables), "filter": bool(ws.auto_filter.ref or ws.tables), "band": "", "paper": ""}

    # rows in two colors in turn
    fills = [_most(colors.fill(c) for c in r) for r in plain[:60]]
    if len(set(fills)) == 1:
        out["paper"] = fills[0]
    elif len(fills) >= 3:
        even, odd = _most(fills[::2]), _most(fills[1::2])
        steady = sum(f == even for f in fills[::2]) + sum(f == odd for f in fills[1::2]) >= 0.8 * len(fills)
        if steady and even != odd:
            out["band"], out["paper"] = (odd, even) if odd else (even, "")
    if not out["band"]:
        for block in ws.conditional_formatting:
            for rule in block.rules:
                if any("ROW()" in str(f).upper() and "MOD" in str(f).upper() for f in rule.formula or []) and rule.dxf is not None and rule.dxf.fill is not None:
                    out["band"] = colors.of(rule.dxf.fill.bgColor) or colors.of(rule.dxf.fill.fgColor)

    # lines
    under, beside = [c.border.bottom for c in cells if _side(c.border.bottom)] + [c.border.top for c in cells if _side(c.border.top)], [c for c in cells if _side(c.border.left) or _side(c.border.right)]
    if len(under) >= 0.6 * len(cells):
        out["lines"] = "grid" if len(beside) >= 0.6 * len(cells) else "rows"
        out["line_color"] = _most(colors.of(s.color) for s in under) or "808080"

    # header
    words = _filled(header)
    out.update(header_fill=_most(colors.fill(c) for c in words), header_ink=_most(colors.of(c.font.color) for c in words) or "000000", header_bold=bool(_most(bool(c.font.b) for c in words)),
               header_size=float(_most((c.font.sz for c in words if c.font.sz), out["size"])))
    aligned = _most(c.alignment.horizontal or "" for c in words)
    out["header_align"] = "center" if aligned == "center" else "left" if aligned == "left" else "column"
    line = _most((colors.of(c.border.bottom.color) or "000000" for c in words if _side(c.border.bottom)), "")
    out["header_line"] = line if not out["header_fill"] else ""

    # totals
    if end:
        own = _filled(end)
        tops = {_side(c.border.top) for c in own} | {_side(c.border.bottom) for c in own if _side(c.border.bottom) == "double"} | {_side(c.border.bottom) for c in _filled(plain[-1])}
        out.update(total_fill=_most(colors.fill(c) for c in own), total_ink=_most(colors.of(c.font.color) for c in own), total_bold=bool(_most(bool(c.font.b) for c in own)),
                   total_line="double" if "double" in tops else "thin" if tops - {""} else "none")
    for t in ws.tables.values():
        if t.tableStyleInfo is not None and ws[t.ref][0][0].row == head:
            own = colors.table_style(t.tableStyleInfo.name)
            if not t.tableStyleInfo.showRowStripes:
                own.pop("band", None)
            for key, value in own.items():                      # what a cell says itself is stronger
                if key == "header_ink" and out["header_fill"]:
                    continue
                if key in ("header_ink", "total_line") or not out.get(key) or out.get(key) == "none":
                    out[key] = value
            out["header_bold"] = True

    # a title above
    for r in range(head - 1, max(0, head - 6), -1):
        own = _filled([ws.cell(r, c) for c in range(1, last + 1)])
        if len(own) == 1 and isinstance(own[0].value, str) and (own[0].font.b or (own[0].font.sz or 0) > out["size"]):
            out.update(title=True, title_ink=colors.of(own[0].font.color) or "000000", title_size=float(own[0].font.sz or 14))
            break
    formats = " ".join({c.number_format or "" for c in cells})
    out["negative"] = "red" if re.search(r"\[(?:red|color ?3)\]", formats, re.I) else "brackets" if re.search(r";[^;]*\(", formats) else ""
    firsts = [_filled(r)[0] for r in plain[:60] if _filled(r) and _filled(r)[0].column == first]
    rest = [c for r in plain[:60] for c in _filled(r)[1:]]
    out["first_bold"] = bool(firsts and all(c.font.b for c in firsts) and not all(c.font.b for c in rest))
    for column in zip(*plain[:60]):                             # Paid green, Open red: every word has its own color
        seen = {str(c.value): colors.fill(c) for c in _filled(column)}
        if 2 <= len(seen) <= 8 and len(set(seen.values()) - {"", out["band"], out["paper"]}) >= 2 and all(colors.fill(c) == seen[str(c.value)] for c in _filled(column)):
            out["chips"] = True
    if out["header_fill"] and contrast(out["header_ink"], out["header_fill"]) < 2:
        out["header_ink"] = on(out["header_fill"])
    return Look(**{**{"title_ink": out["header_fill"] or "1A1A1A"}, **out})
