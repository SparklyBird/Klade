"""Writes the sheets into an .xlsx file. Formulas are saved together with their result, so the numbers are there in every
program, also in a preview and before "Enable editing" is clicked."""
import datetime
from pathlib import Path

import xlsxwriter
from xlsxwriter.exceptions import XlsxWriterException

from ..util import UserError
from .looks import mix
from .sheets import Box, Sheet, print_scale

_LINES = {"thin": 1, "medium": 2, "double": 6, "dotted": 4, "dashed": 3}
_ALIGN = {"left": "left", "center": "center", "right": "right", "justify": "justify"}


class _Formats:
    def __init__(self, book, font: str):
        self.book, self.font, self.known = book, font, {}

    def of(self, b: Box):
        key = (b.pattern, b.fill, b.ink, b.bold, b.italic, b.size, b.align, b.wrap, b.high, b.indent, b.top, b.bottom, b.side, b.left, b.right, b.underline, b.stands, b.font, bool(b.link))
        if key not in self.known:
            f = {"font_name": b.font or self.font, "font_size": b.size, "font_color": "#" + b.ink, "bold": b.bold, "italic": b.italic, "align": _ALIGN[b.align],
                 "valign": "top" if b.high or b.stands == "top" else "bottom" if b.stands == "bottom" else "vcenter", "text_wrap": b.wrap}
            if b.indent:
                f["indent"] = b.indent
            if b.pattern:
                f["num_format"] = b.pattern
            if b.fill:
                f["bg_color"] = "#" + b.fill
            for name, line in (("top", b.top), ("bottom", b.bottom), ("left", b.left or b.side), ("right", b.right or b.side)):
                if line:
                    f[name], f[f"{name}_color"] = _LINES[line[0]], "#" + line[1]
            if b.link or b.underline:
                f["underline"] = 1
            self.known[key] = self.book.add_format(f)
        return self.known[key]


def write(sheets: list, out: Path, title: str):
    book = xlsxwriter.Workbook(str(out), {"strings_to_numbers": False, "strings_to_formulas": False, "strings_to_urls": False, "default_date_format": "dd.mm.yyyy"})
    try:
        book.set_properties({"title": title[:200], "comments": ""})
        book.set_calc_mode("auto")
        for s in sheets:
            _sheet(book, book.add_worksheet(s.name), s)
        book.close()
    except XlsxWriterException as e:
        raise UserError(f"The workbook could not be written: {e}") from e


def _sheet(book, ws, s: Sheet):
    formats = _Formats(book, s.font)
    for c, w in enumerate(s.widths):
        ws.set_column(c, c, w)
    for r, h in enumerate(s.heights):
        if h:
            ws.set_row(r, h)
    for r, row in enumerate(s.rows):
        for c, b in enumerate(row):
            if b is None or (b.value is None and not b.text and not b.fill and not b.top and not b.bottom and not b.side and not b.left and not b.right):
                continue
            f = formats.of(b)
            if b.rows > 1 or b.cols > 1:
                ws.merge_range(r, c, r + b.rows - 1, c + b.cols - 1, "", f)
            if b.link:
                ws.write_url(r, c, "internal:'" + b.link.replace("'", "''") + "'!A1", f, b.text)
            elif b.formula:
                ws.write_formula(r, c, b.formula, f, b.value)
            elif isinstance(b.value, datetime.date):
                ws.write_datetime(r, c, datetime.datetime.combine(b.value, datetime.time()), f)
            elif isinstance(b.value, (int, float)):
                ws.write_number(r, c, b.value, f)
            elif b.value:
                ws.write_string(r, c, str(b.value)[:32_000], f)
            else:
                ws.write_blank(r, c, None, f)
            if b.note:
                ws.write_comment(r, c, b.note, {"x_scale": 1.6, "author": "Klade"})
    for first, c, last, m in s.rules:
        f = book.add_format({"bg_color": "#" + mix(m["color"], "FFFFFF", 0.72), "font_color": "#" + mix(m["color"], "000000", 0.45)})
        number = m["value"]
        if m["test"] in ("above", "below") and any(s.rows[r][c] is not None and s.rows[r][c].pattern.split(";")[0].endswith("%") for r in range(first, last + 1)):
            number = float(number) / 100
        rule = {"above": {"type": "cell", "criteria": ">", "value": number}, "below": {"type": "cell", "criteria": "<", "value": number}, "negative": {"type": "cell", "criteria": "<", "value": 0},
                "equals": {"type": "cell", "criteria": "==", "value": '"' + str(m["value"]).replace('"', '""') + '"'}, "contains": {"type": "text", "criteria": "containing", "value": str(m["value"])},
                "empty": {"type": "blanks"}}[m["test"]]
        ws.conditional_format(first, c, last, c, {**rule, "format": f})
    if s.freeze:
        ws.freeze_panes(s.freeze, 0)
        ws.repeat_rows(max(0, s.freeze - 1))
    if s.filter:
        ws.autofilter(*s.filter)
    ws.ignore_errors({"number_stored_as_text": "A1:XFD1048576"})      # "2025" as the name of a column is no mistake
    if not s.gridlines:
        ws.hide_gridlines(2)
    ws.set_paper(9)                                             # A4, all columns on one page
    scale, wide = print_scale(s)
    if wide or (not s.breaks and sum(s.widths) > 95):
        ws.set_landscape()
    if s.breaks:                                                # "fit to page" would make Excel forget them
        ws.set_print_scale(scale)
        ws.set_h_pagebreaks(s.breaks[:1000])
    else:
        ws.fit_to_pages(1, 0)
    if s.plain:
        ws.center_horizontally()
    ws.set_margins(0.5, 0.5, 1.0 if s.header else 0.6, 0.6)
    if s.header:
        text = "&C" + (f'&"{s.font}"' if s.plain and '"' not in s.font else "") + "&8" + "\n".join(line.replace("&", "&&") for line in s.header)
        ws.set_header(text if len(text) <= 250 else text[:250].rstrip("&"))
    ws.set_footer("&C&9&P" if s.plain else "&L&8&A&R&8&P / &N")
