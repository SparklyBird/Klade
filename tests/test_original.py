"""The look "Original": the workbook looks like the Word file."""
import pytest
from docx import Document as Docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from openpyxl import load_workbook

import annual_report
from app.convert import grid, pieces
from app.convert.looks import LOOKS
from app.convert.suit import Read, Suit, make

ROWS = [["Costs", "2025", "2024"], ["Rent", "39 000", "38 000"], ["Wages:", "", ""], ["boats", "12 500", "11 000"], ["office", "7 500", "6 000"], ["Total", "59 000", "55 000"]]


def build(path, style="Table Grid", change=None):
    d = Docx()
    d.styles["Normal"].font.name, d.styles["Normal"].font.size = "Georgia", Pt(9)
    title = d.add_paragraph()
    run = title.add_run("Costs of the year")
    run.bold, run.font.size, run.font.color.rgb, title.alignment = True, Pt(16), RGBColor(0x1F, 0x4E, 0x79), WD_ALIGN_PARAGRAPH.CENTER
    t = d.add_table(rows=len(ROWS), cols=3)
    t.style = style
    for r, row in enumerate(ROWS):
        for c, text in enumerate(row):
            t.cell(r, c).text = text
    for r in (3, 4):
        t.cell(r, 0).paragraphs[0].paragraph_format.left_indent = Pt(21)
    t.cell(5, 0).paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    t.cell(5, 0).paragraphs[0].runs[0].bold = True
    if change:
        change(d, t)
    d.save(path)
    return path


def workbook(path, folder, **suit):
    read = Read.of(pieces.read(path, ".docx", folder))
    view = make(read, Suit(**suit), path, folder / "out.xlsx")
    ws = load_workbook(folder / "out.xlsx").active
    return ws, {str(c.value): c for row in ws.iter_rows() for c in row if c.value is not None}, view


def test_it_is_the_usual_look():
    assert Suit().look == "word" == next(iter(LOOKS)) and LOOKS["word"][1].doc and not any(look.doc for k, (_, look) in LOOKS.items() if k != "word")


def test_letters_borders_and_indents(tmp_path):
    ws, cell, view = workbook(build(tmp_path / "a.docx"), tmp_path)
    title = cell["Costs of the year"]
    assert (title.font.sz, title.font.b, title.font.color.rgb, title.alignment.horizontal) == (16, True, "FF1F4E79", "center")
    assert (cell["Rent"].font.name, cell["Rent"].font.sz, cell["Rent"].font.b) == ("Georgia", 9, False)
    assert all(getattr(cell["Rent"].border, side).style == "thin" for side in ("top", "bottom", "left"))
    assert cell["boats"].alignment.indent == cell["office"].alignment.indent == cell["Rent"].alignment.indent + 3
    assert cell["Total"].alignment.horizontal == "right" and cell["Total"].font.b and cell["39000"].alignment.horizontal == "right"
    assert any(str(c.value).startswith("=") for row in ws.iter_rows() for c in row)
    boxes = [b for row in view["sheets"][0]["rows"] for b in row if b]
    assert next(b for b in boxes if b["t"] == "boats")["d"] == 4 and next(b for b in boxes if b["t"] == "Rent")["L"] == ["thin", "000000"]


def test_a_table_without_lines_gets_none(tmp_path):
    _, cell, _ = workbook(build(tmp_path / "a.docx", "Normal Table"), tmp_path)
    assert all(getattr(cell["Rent"].border, side).style is None for side in ("top", "bottom", "left", "right"))


def test_colors_of_a_table_style(tmp_path):
    _, cell, _ = workbook(build(tmp_path / "a.docx", "Medium Shading 1 Accent 2"), tmp_path)
    assert cell["Costs"].fill.fgColor.rgb == "FFC0504D" and cell["Costs"].font.color.rgb == "FFFFFFFF" and cell["Costs"].font.b
    assert cell["Rent"].fill.fgColor.rgb != cell["Wages:"].fill.fgColor.rgb


def test_a_border_of_one_cell_is_stronger_than_the_table(tmp_path):
    def change(d, t):
        borders = OxmlElement("w:tcBorders")
        for side, kind in (("top", "nil"), ("bottom", "double")):
            e = OxmlElement(f"w:{side}")
            e.set(qn("w:val"), kind)
            borders.append(e)
        t.cell(5, 1)._tc.get_or_add_tcPr().append(borders)
    ws, cell, _ = workbook(build(tmp_path / "a.docx", change=change), tmp_path)
    total = ws.cell(cell["Total"].row, cell["39000"].column)
    assert total.border.bottom.style == "double" and total.border.top.style is None and total.border.left.style == "thin"


def test_wishes_are_stronger(tmp_path):
    path = build(tmp_path / "a.docx")
    _, cell, _ = workbook(path, tmp_path, changes={"main": "006400", "lines": "none", "size": 12, "header_align": "left"})
    assert cell["Costs"].fill.fgColor.rgb == "FF006400" and cell["2025"].alignment.horizontal == "left" and cell["Rent"].font.sz == 12 and cell["Rent"].border.top.style is None
    assert cell["Costs of the year"].font.color.rgb == "FF006400" and cell["boats"].alignment.indent > cell["Rent"].alignment.indent


@pytest.mark.parametrize("look", ["word", "ocean"])
def test_the_whole_report(tmp_path, look):
    annual_report.build().save(tmp_path / "a.docx")
    ws, cell, _ = workbook(tmp_path / "a.docx", tmp_path, look=look)
    ends = {r.max_col for r in ws.merged_cells.ranges if r.min_col == 1 and ws.cell(r.min_row, 1).value and r.max_col == ws.max_column}
    assert ends == {ws.max_column} and not any(r.min_col == ws.max_column or isinstance(ws.cell(r.min_row, r.min_col).value, (int, float)) for r in ws.merged_cells.ranges)


def test_empty_lines_are_as_high_as_in_the_document(tmp_path):
    def change(d, t):
        for size, words in ((2, "Right below."), (9, "One line below.")):
            d.add_paragraph().paragraph_format.element.get_or_add_pPr().append(mark(size))
            d.add_paragraph(words)
            d.paragraphs[-1].paragraph_format.space_after = d.paragraphs[-2].paragraph_format.space_after = Pt(0)
        frame = d.add_table(rows=3, cols=2)                     # only its first column has words
        frame.cell(0, 0).text = "In a frame."
        for r in range(3):
            for c in range(2):
                frame.cell(r, c).paragraphs[0].paragraph_format.space_after = Pt(0)

    def mark(size):
        props, e = OxmlElement("w:rPr"), OxmlElement("w:sz")
        e.set(qn("w:val"), str(size * 2))
        props.append(e)
        return props
    ws, cell, _ = workbook(build(tmp_path / "a.docx", change=change), tmp_path)
    above = {words: ws.row_dimensions[cell[words].row - 1].height for words in ("Right below.", "One line below.")}
    assert above["Right below."] <= 4 and 9 <= above["One line below."] <= 13
    assert cell["In a frame."].row == cell["One line below."].row + 1


def test_a_row_begins_in_one_line(tmp_path):
    def change(d, t):
        t.cell(1, 0).text = "Rent of the boathouse, the office, the pier and everything that belongs to them, for the whole year and with all taxes, as agreed with the owner of the harbour"
    ws, cell, _ = workbook(build(tmp_path / "a.docx", change=change), tmp_path)
    row = cell["39000"].row
    assert ws.row_dimensions[row].height > 35 and {ws.cell(row, c).alignment.vertical for c in (1, cell["39000"].column)} == {"top"}


# ── the columns ──────────────────────────────────────────────────────────────────────────────────
def want(*shares, words=1):
    return grid.Want(list(shares), [8.0] * len(shares), [c >= words for c in range(len(shares))])


def test_numbers_take_one_column_each_and_end_together():
    widths, places = grid.lay([want(6, 2, 2), want(2, 1, 1, 1, 1, 1, 1), want(5, 1, 1.5, 1.5), want(3, 7, words=2)], 80)
    assert len(widths) == 7 and sum(widths) == pytest.approx(80) and min(widths) >= 8
    assert places[0][1:] == [5, 6, 7] and places[2][1:] == [4, 5, 6, 7] and places[1] == list(range(8)) and places[3][0] == 0 and places[3][-1] == 7


def test_words_get_a_column_where_the_document_has_one():
    widths, places = grid.lay([want(6, 2, 2), want(3, 7, words=2)], 80)
    assert len(widths) == 4 and places == [[0, 2, 3, 4], [0, 1, 4]] and widths[0] == pytest.approx(24, abs=1)


def test_wide_numbers_make_the_sheet_wider():
    widths, _ = grid.lay([grid.Want([1, 1, 1], [30, 40, 40], [False, True, True])], 80)
    assert sum(widths) >= 110 and grid.lay([], 80) == ([], [])
