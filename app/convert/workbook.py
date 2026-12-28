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


def _chart(book, ws, s: Sheet, r: int, c: int, b: Box):
    """A real chart of Excel, made of the cells beside it"""
    d = b.chart
    made = book.add_chart({"type": d["type"]})
    top, end, left = d["top"], d["top"] + d["rows"], d["left"]
    pie, small = d["type"] == "pie", {"name": s.font, "size": 9, "color": "#4B5563"}
    for i, one in enumerate(d["series"]):
        color = lambda k: {"color": "#" + d["colors"][k % len(d["colors"])]}
        facts = {"name": [s.name, top, left + i + 1], "categories": [s.name, top + 1, left, end, left], "values": [s.name, top + 1, left + i + 1, end, left + i + 1]}
        if pie:
            facts |= {"points": [{"fill": color(k)} for k in range(d["rows"])], "data_labels": {"percentage": True, "font": {**small, "color": "#FFFFFF", "bold": True}}}
        elif d["type"] == "line":
            facts |= {"line": {**color(i), "width": 2.25}, "marker": {"type": "circle", "size": 5, "fill": color(i), "border": color(i)}}
        else:
            facts |= {"fill": color(i), "gap": 60, "overlap": -5 if len(d["series"]) > 1 else 0}
            below = any(v is not None and v < 0 for s_ in d["series"] for v in s_["values"])
            if not (below and d["type"] == "bar") and d["rows"] * len(d["series"]) <= (14 if d["type"] == "bar" or len(d["series"]) == 1 else 8):
                facts["data_labels"] = {"value": True, "font": small}
        made.add_series(facts)
    made.set_title({"none": True})
    made.set_legend({"position": "right" if pie else "bottom", "font": small} if pie or len(d["series"]) > 1 else {"none": True})
    if not pie:
        names, numbers = {"num_font": small, "line": {"color": "#C9CED6"}, "major_tick_mark": "none", "label_position": "low"}, {"num_font": small, "major_gridlines": {"visible": True, "line": {"color": "#E3E6EB", "width": 0.75}}, "line": {"none": True}}
        numbers["num_format"] = "0%" if d["series"][0]["pattern"].endswith("%") else "#,##0" if max((abs(v) for one in d["series"] for v in one["values"] if v is not None), default=0) >= 100 else "General"
        if d["type"] == "bar":                                  # there the names stand on the left, the first one on top like in the table
            made.set_y_axis({**names, "reverse": True})
            made.set_x_axis({**numbers, "label_position": "high"})
        else:
            made.set_x_axis(names)
            made.set_y_axis(numbers)
    made.set_chartarea({"border": {"color": "#D7DBE1"}})
    made.set_size({"width": int(7 * s.widths[c] + 5), "height": int(sum(h or 15 for h in s.heights[r:r + b.rows]) * 96 / 72)})
    ws.insert_chart(r, c, made, {"object_position": 1})


def _sheet(book, ws, s: Sheet):
    formats = _Formats(book, s.font)
    for c, w in enumerate(s.widths):
        ws.set_column(c, c, w)
    for r, h in enumerate(s.heights):
        if h:
            ws.set_row(r, h)
    for r, row in enumerate(s.rows):
        for c, b in enumerate(row):
            if b is None or not b.chart and (b.value is None and not b.text and not b.fill and not b.top and not b.bottom and not b.side and not b.left and not b.right):
                continue
            f = formats.of(b)
            if b.chart:
                _chart(book, ws, s, r, c, b)
                continue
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
