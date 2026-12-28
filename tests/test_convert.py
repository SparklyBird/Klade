"""Word and other documents as Excel workbook or PDF."""
import datetime
import io
import json
import re
import time

import openpyxl
import pytest
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx import Document as Docx
from docx.enum.text import WD_BREAK
from docx.shared import Pt
from fastapi.testclient import TestClient
from openpyxl.styles import Font, PatternFill

import annual_report
from app import pdf as pdfs
from app.convert.book import fit_to_width, text as book_text
from app.convert import looks, pieces, tables, values, words
from app.convert.pieces import Cell, Content, Grid, Piece
from app.convert.suit import Read, Suit, make
from app.convert.wishes import Tailor
from app.jobs import file_name
from app.server import app
from app.util import UserError
from prints import find

NB = "\u00a0"


def grid(rows, header=0):
    return Grid([[c if isinstance(c, Cell) or c is None else Cell(str(c)) for c in r] for r in rows], header)


def table(rows, header=0, comma=True):
    return tables.build(grid(rows, header), tables.Style(comma))


@pytest.fixture(scope="module")
def report(tmp_path_factory):
    path = tmp_path_factory.mktemp("report") / "Gada pārskats.docx"
    annual_report.build().save(path)
    return path


@pytest.fixture(scope="module")
def read(report, tmp_path_factory):
    return Read.of(pieces.read(report, ".docx", tmp_path_factory.mktemp("work")))


def by_name(read, start):
    return next(t for t in read.tables if t.name.startswith(start))


# ── what a cell means ────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("text, comma, number, digits, unit", [
    ("1 234,50", True, 1234.5, 2, ""), ("1.234,50", True, 1234.5, 2, ""), ("1,234.50", False, 1234.5, 2, ""), ("(2 150)", True, -2150, 0, ""), ("−354", True, -354, 0, ""),
    ("12,50 €", True, 12.5, 2, "EUR"), ("EUR 1 000", True, 1000, 0, "EUR"), ("33.3%", False, 33.3, 1, "%"), ("+0.71", False, 0.71, 2, ""), ("5 kg", True, 5, 0, "kg")])
def test_numbers(text, comma, number, digits, unit):
    v = values.read(text, comma)
    assert (v.number, v.digits, v.unit) == (number, digits, unit)


@pytest.mark.parametrize("text", ["007", "LV40003123456", "1.2.3", "12a", "+371 20 000 000", "4-5", "Q1 2025", "3 no 5", ""])
def test_what_is_no_number_stays_text(text):
    assert values.read(text, True).number is None


@pytest.mark.parametrize("text", ["31.12.2025.", "31.12.2025", "2025-12-31", "31 December 2025", "December 31, 2025"])
def test_dates(text):
    assert values.read(text).date == datetime.date(2025, 12, 31)


def test_numbers_are_shown_like_in_the_document():
    assert values.shown(-1234.5, 2, "EUR", marks=f"{NB},") == f"−1{NB}234,50{NB}EUR"
    assert values.shown(-1234.5, 1, marks=",.", negative="brackets") == "(1,234.5)"
    assert values.shown(0.09, 2, marks=",.", signed=True) == "+0.09"
    assert values.decimal_comma(["1 234,50", "12,5"]) and values.decimal_comma(["91.30", "0.45"]) is False and values.decimal_comma(["12.10", "5"]) is None


# ── tables ───────────────────────────────────────────────────────────────────────────────────────
def test_years_in_the_header_are_no_amounts():
    t = table([["", "2025\nEUR", "2024\nEUR"], ["Rent", "100", "90"], ["Repairs", "50", "45"], ["Total", "150", "135"]])
    assert len(t.header) == 1 and t.sums == {(2, 1): [(0, 1)], (2, 2): [(0, 1)]} and not t.notes


def test_a_second_header_row_with_the_currency():
    t = table([["", "Boats", "Total"], ["", "EUR", "EUR"], ["31.12.2024", "500", "500"], ["Bought", "70", "70"], ["31.12.2025", "570", "570"]])
    assert len(t.header) == 2 and t.heads == ["", "Boats EUR", "Total EUR"] and t.sums[2, 1] == [(0, 1)]


@pytest.mark.parametrize("rows", [
    [["Supplier", "SIA Rīts"], ["Bank", "Swedbank"], ["Account", "LV00"]],
    [["Order", "01.02.2025"], ["Delivery", "05.02.2025"], ["Payment", "10.02.2025"]],
    [["Price", "120,00"], ["VAT", "25,20"], ["Total", "145,20"]]])
def test_facts_have_no_header(rows):
    t = table(rows)
    assert not t.header and t.facts


def test_subtotals_inside_subtotals():
    t = table([["Assets", "Note", "2025", "2024"], ["Boats", "", "40", "45"], ["Tools", "", "5", "6"], ["Fixed assets, total", "1", "45", "51"], ["Stock", "", "10", "9"], ["Cash", "2", "20", "12"],
               ["Current assets, total", "", "30", "21"], ["Balance, total", "", "75", "72"]])
    assert t.columns[1].code and not t.notes
    assert t.sums == {(2, 2): [(0, 1)], (2, 3): [(0, 1)], (5, 2): [(3, 4)], (5, 3): [(3, 4)], (6, 2): [(2, 2), (5, 5)], (6, 3): [(2, 2), (5, 5)]}


def test_a_profit_adds_up_without_the_word_total():
    t = table([["", "2025", "2024"], ["Revenue", "900", "800"], ["Costs", "(600)", "(550)"], ["Gross profit", "300", "250"], ["Rent", "(120)", "(110)"], ["Profit", "180", "140"]])
    assert sorted(t.totals) == [2, 4] and t.sums[4, 1] == [(2, 3)] and not t.notes


def test_one_wrong_total_is_noted_and_the_right_one_calculated():
    t = table([["", "2025", "2024"], ["Bank", "5", "5 320"], ["Other", "640", "640"], ["Total", "5 113", "5 960"]])
    assert t.notes == {(2, 1): ("sum", 645.0)} and t.sums == {(2, 2): [(0, 1)]}


def test_unrelated_numbers_are_left_alone():
    t = table([["Town", "People", "Area"], ["Riga", "605 802", "304"], ["Liepāja", "67 087", "68"], ["Largest", "605 802", "304"]])
    assert not t.sums and not t.notes and not t.totals


def test_quantity_times_price():
    t = table([["Item", "Quantity", "Price", "Amount"], ["Paper", "12", "18,50", "222,00"], ["Toner", "4", "64,90", "259,60"], ["Coffee", "6", "14,20", "85,20"], ["Soap", "3", "2,75", "9,25"]])
    assert t.products == {(0, 3): (1, 2), (1, 3): (1, 2), (2, 3): (1, 2)} and t.notes[3, 3] == ("product", 8.25)


def test_names_of_sheets():
    taken = set()
    assert tables.sheet_name("Pārskats", taken) == "Pārskats 1"
    assert tables.sheet_name("A/B: [x]?", taken) == "A B x"
    long = "1. Nemateriālo aktīvu un pamatlīdzekļu kustības pārskats"
    names = [tables.sheet_name(long, taken) for _ in range(12)]
    assert names[0] == "1. Nemateriālo aktīvu" and len(set(names)) == 12 and all(len(n) <= 31 for n in names)


def test_status_words_get_colors_but_names_do_not():
    from app.convert.sheets import _is_status, _known
    assert _is_status(("Paid", "Overdue", "Partly paid", "Open")) and not _is_status(("Jānis", "Nora", "Olga", "Dace")) and _known("Apmaksāts") == "good" and _known("Neapmaksāts") == "bad" and not _known("Nordea")


def test_words_in_the_language_of_the_document():
    assert words.of("Šis ir gada pārskats par uzņēmuma darbību un tā peļņu") is words.LATVIAN
    assert words.of("Это годовой отчёт предприятия, все суммы указаны в евро") is words.RUSSIAN
    assert words.of("Це річний звіт підприємства") is words.ENGLISH and words.of("Ein Bericht über das Jahr") is words.ENGLISH and words.of("") is words.ENGLISH


# ── an annual report ─────────────────────────────────────────────────────────────────────────────
def test_the_report_is_understood(read):
    assert read.content.title == "2025. gada pārskats" and read.marks == f"{NB}." and read.brackets and read.words is words.LATVIAN
    assert [t.name for t in read.tables] == [
        "SATURS", "Ziņas par sabiedrību", "Aktīvs – Bilance 2025. gada 31", "Pasīvs – Bilance 2025. gada 31", "Peļņas vai zaudējumu aprēķins", "1. Pamatlīdzekļu kustības", "2. Pircēju un pasūtītāju parādi",
        "3. Citi debitori", "7. Nodokļi", "8. Neto apgrozījums", "Neto apgrozījuma sadalījums", "9. Pakalpojumu pašizmaksa", "10. Pārdošanas izmaksas", "Darbinieku vidējais skaits", "Likviditātes rādītāji"]
    assert by_name(read, "7.").section == "Skaidrojumi bilances posteņiem" and by_name(read, "10.").section.startswith("Skaidrojumi peļņas")
    assert [(t.name[:2], t.notes) for t in read.tables if t.notes] == [("9.", {(2, 1): ("sum", 78910.0)})]
    assert len(by_name(read, "Aktīvs").totals) == 6 and len(by_name(read, "Peļņas").sums) == 6
    skewed = by_name(read, "Likvid")
    assert skewed.heads == ["", "Pārskata periods", "Iepriekšējais periods", "Izmaiņas (+, -)"] and skewed.columns[3].signed


def test_every_total_of_the_workbook_is_a_formula_with_its_result(read, tmp_path):
    out = tmp_path / "out.xlsx"
    view = make(read, Suit(layout="tables", look="slate"), None, out)
    formulas, results = openpyxl.load_workbook(out), openpyxl.load_workbook(out, data_only=True)
    assert formulas.sheetnames[0] == "Pārskats" and formulas.sheetnames[-1] == "Teksts" and len(formulas.sheetnames) == len(read.tables) + 2 == len(view["sheets"])
    found = 0
    for sheet in formulas:
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    found += 1
                    assert _result(cell.value, results[sheet.title]) == pytest.approx(results[sheet.title][cell.coordinate].value, abs=0.006), (sheet.title, cell.coordinate, cell.value)
    assert found == sum(len(t.sums) + len(t.products) for t in read.tables) > 30
    balance = formulas["Aktīvs – Bilance 2025. gada 31"]
    assert balance["A1"].value.endswith("2024. gada 31. decembrī") and balance["A3"].fill.fgColor.rgb == "FF2F3B52" and balance["A3"].font.color.rgb == "FFFFFFFF" and balance.freeze_panes == "A4"
    assert balance["C6"].value == 48200 and balance["C6"].number_format == "#,##0_);(#,##0)"
    wrong = formulas["9. Pakalpojumu pašizmaksa"]["B4"]
    assert wrong.value == 121300 and "78 910" in wrong.comment.text.replace(NB, " ")
    dates = formulas["1. Pamatlīdzekļu kustības"]
    assert dates["A4"].value == datetime.datetime(2024, 12, 31)


def test_everything_on_one_sheet(read, tmp_path):
    view = make(read, Suit(), None, out := tmp_path / "one.xlsx")
    formulas, results = openpyxl.load_workbook(out), openpyxl.load_workbook(out, data_only=True)
    assert formulas.sheetnames == ["2025. gada pārskats"] and len(view["sheets"]) == 1
    sheet, found = formulas.active, 0
    for row in sheet.iter_rows():
        for cell in row:
            if isinstance(cell.value, str) and cell.value.startswith("="):
                found += 1
                assert _result(cell.value, results.active) == pytest.approx(results.active[cell.coordinate].value, abs=0.006), cell.coordinate
    assert found == sum(len(t.sums) + len(t.products) for t in read.tables)
    lines = [r[0].value for r in sheet.iter_rows()]
    order = [lines.index(x) for x in ("SIA “Ziemeļu Krasts”", "SATURS", "Aktīvu kopsumma", "Pasīvu kopsumma", "1. Pamatlīdzekļu kustības pārskats", "10. Pārdošanas izmaksas")]
    assert order == sorted(order)
    assert len(sheet.row_breaks.brk) >= 3
    years = {(c.column_letter) for row in sheet.iter_rows() for c in row if str(c.value).startswith(("31.12.2024\n", "2024\n"))}
    assert len(years) == 1                                      # last year stands in the same column everywhere, except where a table is about something else


def _result(formula, sheet):
    """=SUM(C4:C5)+C9 and =ROUND(C2*D2,2)"""
    if m := re.fullmatch(r"=ROUND\((\w+)\*(\w+),(\d)\)", formula):
        return round(sheet[m[1]].value * sheet[m[2]].value, int(m[3]))
    total = 0
    for part in formula[1:].split("+"):
        m = re.fullmatch(r"SUM\((\w+:\w+)\)|(\w+)", part)
        total += sum(c.value for r in sheet[m[1]] for c in r if isinstance(c.value, (int, float))) if m[1] else sheet[m[2]].value
    return total


def test_nothing_of_the_document_is_missing(report, read, tmp_path):
    source = Docx(str(report))
    said = [p.text for p in source.paragraphs] + [p.text for t in source.tables for r in t.rows for c in r.cells for p in c.paragraphs]
    wanted = {w.strip("():.,“”") for t in said for w in t.replace(NB, " ").split() if len(w) > 3 and not any(c.isdigit() for c in w)}
    out = tmp_path / "all.xlsx"
    for layout in ("tables", "one"):
        make(read, Suit(layout=layout), None, out)
        there = " ".join(str(c.value) for s in openpyxl.load_workbook(out) for r in s.iter_rows() for c in r if c.value is not None)
        assert not {w for w in wanted if w not in there}, layout
    make(read, Suit("pdf", "own"), None, pdf := tmp_path / "all.pdf")
    with pdfs.open(pdf) as doc:
        text = " ".join(" ".join(p.text().split()) for p in doc)
    assert not {w for w in wanted if w not in text}


@pytest.mark.parametrize("look", [*looks.LOOKS, "slate#C2185B", "ledger#F2B705"])
def test_every_look_writes_both_files(read, look, tmp_path):
    for suit, layout in ((Suit(look=look), "tables"), (Suit(look=look, layout="one"), "one"), (Suit("pdf", "own", look), "")):
        out = tmp_path / f"{layout or 'paper'}.{suit.kind}"
        make(read, suit, None, out)
        assert out.stat().st_size > 5000


def test_the_pdf_keeps_the_pages_of_the_document(read, tmp_path):
    make(read, Suit("pdf", "own"), None, pdf := tmp_path / "own.pdf")
    with pdfs.open(pdf) as doc:
        pages = [" ".join(p.text().split()) for p in doc]
        first = doc[0].blocks()
    assert "2025. gada pārskats" in pages[0] and "SATURS" in pages[0] and "Ziņas par sabiedrību" not in pages[0].split("Pielikums 6")[-1]
    assert pages[1].startswith("2025. gada pārskats") or "Ziņas par sabiedrību" in pages[1]
    balance = next(p for p in pages if "Aktīvu kopsumma" in p)
    assert "Ilgtermiņa ieguldījumi" in balance and first
    assert not any("Rindu summa" in p for p in pages)            # the remark is for the user, not for the one who gets the PDF


def word(tmp_path, build):
    doc = Docx()
    build(doc)
    doc.save(path := tmp_path / "w.docx")
    return pieces.read(path, ".docx", tmp_path)


def test_cover_page_breaks_header_and_signatures(tmp_path):
    def build(d):
        for _ in range(6):
            d.add_paragraph()
        p = d.add_paragraph()
        p.add_run("Yearly report").font.size = Pt(20)
        p.alignment = 1
        for _ in range(12):
            d.add_paragraph()
        d.add_paragraph("Riga, 2025").add_run().add_break(WD_BREAK.PAGE)
        d.add_paragraph("a) first thing")
        d.add_paragraph("The company works from 01.01.2025.\t to \t31.12.2025.")
        d.add_paragraph("________\t\t________")
        d.add_paragraph("Anna Kalna\t\tJānis Ozols")
        section = d.sections[0]
        section.header.paragraphs[0].text = "Harbour Ltd & Sons"
        section.different_first_page_header_footer = True
    content = word(tmp_path, build)
    assert content.title == "Yearly report" and content.header == ["Harbour Ltd & Sons"] and content.cover
    kinds = [(p.kind, p.label, p.parts, p.new_page) for p in content.pieces]
    assert kinds == [("text", "", (), False), ("text", "", (), False), ("bullet", "a)", (), True), ("text", "", (), False), ("text", "", ("________", "________"), False), ("text", "", ("Anna Kalna", "Jānis Ozols"), False)]
    make(Read.of(content), Suit("pdf", "own"), None, pdf := tmp_path / "x.pdf")
    with pdfs.open(pdf) as doc:
        assert len(doc) == 2 and "Harbour" not in doc[0].text() and "Harbour Ltd & Sons" in doc[1].text()
        left, right = (find(doc[1], n) for n in ("Anna Kalna", "Jānis Ozols"))
        assert abs(left.y0 - right.y0) < 1 and right.x0 - left.x1 > 80
        place = find(doc[0], "Riga, 2025")
        assert place.y0 > 0.6 * doc[0].rect.height
    make(Read.of(content), Suit(), None, out := tmp_path / "x.xlsx")
    assert "Harbour Ltd && Sons" in (openpyxl.load_workbook(out).active.oddHeader.center.text or "") or "Harbour" in str(openpyxl.load_workbook(out).active.oddHeader.center.text)


def long_report(d, chapter, rules=24):
    """A title page, contents, and a chapter that should begin on page 5."""
    d.add_paragraph("Yearly report").runs[0].font.size = Pt(20)
    d.add_paragraph("Riga, 2025").add_run().add_break(WD_BREAK.PAGE)
    d.add_paragraph("Contents").runs[0].bold = True
    t = d.add_table(rows=2, cols=2)
    for r, row in enumerate((("I. Rules", "3"), ("II. Outlook", str(chapter)))):
        for c, text in enumerate(row):
            t.cell(r, c).text = text
    d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    d.add_paragraph("Rules").runs[0].bold = True
    for i in range(rules):
        d.add_paragraph(f"Rule {i}. " + "The company keeps its books in euro and counts every payment on the day it is made. " * 3)
    d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    d.add_paragraph("Outlook").runs[0].bold = True
    d.add_paragraph("It will be fine.")
    d.add_paragraph("________\t\t________")


def pages_of(content, tmp_path):
    made = make(Read.of(content), Suit("pdf", "own"), None, pdf := tmp_path / "x.pdf")
    with pdfs.open(pdf) as doc:
        return [" ".join(p.text().split()) for p in doc], made["remarks"]


def test_chapters_begin_where_the_contents_say(tmp_path):
    natural, _ = pages_of(word(tmp_path, lambda d: long_report(d, 99)), tmp_path)
    at = next(i for i, t in enumerate(natural) if "It will be fine" in t) + 1
    pages, remarks = pages_of(word(tmp_path, lambda d: long_report(d, at)), tmp_path)
    assert "It will be fine" in pages[at - 1] and not remarks
    pages, remarks = pages_of(word(tmp_path, lambda d: long_report(d, 40)), tmp_path)
    assert len(remarks) == 1 and "\"Outlook\" is on page" in remarks[0] and "not 40" in remarks[0]


def test_nobody_signs_an_empty_page(tmp_path):
    def build(d, lines):
        for i in range(lines):
            d.add_paragraph(f"Line {i} of the report.")
        d.add_paragraph("The board confirms this report.")
        d.add_paragraph("________\t\t________")
        d.add_paragraph("Anna Kalna\t\tJānis Ozols")
    for lines in range(34, 44):
        pages, _ = pages_of(word(tmp_path, lambda d: build(d, lines)), tmp_path)
        assert next(t for t in pages if "Anna Kalna" in t).count("The board confirms") == 1, lines


def test_dots_below_letters_and_decimals_of_percentages(tmp_path):
    def build(d):
        for text in ("a) first", "\u2022 below", "b) second"):
            d.add_paragraph(text)
        t = d.add_table(rows=4, cols=2)
        for r, row in enumerate((("Kind", "Rate"), ("Cars", "20%"), ("Computers", "33.3%"), ("Other", "20%"))):
            for c, text in enumerate(row):
                t.cell(r, c).text = text
    content = word(tmp_path, build)
    assert [(p.label, p.level) for p in content.pieces[:3]] == [("a)", 0), ("\u2022", 1), ("b)", 0)]
    sheet = make(Read.of(content), Suit(), None, tmp_path / "x.xlsx")["sheets"][0]
    assert [r[1]["t"] for r in sheet["rows"] if r[1] and r[1]["t"].endswith("%")] == ["20%", "33.3%", "20%"]


def test_printed_sheets_fit_and_tables_stay_whole(read, tmp_path):
    from app.convert import sheets
    from app.convert.suit import choices_of, look_of
    sheet = sheets.compose(read.content, read.tables, look_of(Suit()), read.marks, choices_of(Suit(), read))[0]
    scale, across = sheets.print_scale(sheet)
    assert not across and scale >= 72 and sum(7 * w + 5 for w in sheet.widths) * scale / 100 * 1.08 < 7.27 * 96         # measured with Excel: 1.073
    begins = [0, *sheet.breaks, len(sheet.rows)]
    texts = [next((b.text for b in r if b is not None and b.text), "") for r in sheet.rows]
    for title, last in (("3. Citi debitori", "Kopā"), ("10. Pārdošanas izmaksas", "Kopā")):
        first = texts.index(title)
        end = texts.index(last, first)
        assert not any(first < b <= end for b in begins)
    make(read, Suit(), None, out := tmp_path / "x.xlsx")
    assert openpyxl.load_workbook(out).active.page_setup.scale in (scale, None if scale == 100 else scale)          # 100 is not written


def printed(content):
    """The texts of every page of the sheet, as Excel prints it, and how full the pages are."""
    from app.convert import sheets
    from app.convert.suit import choices_of, look_of
    read = Read.of(content)
    sheet = sheets.compose(read.content, read.tables, look_of(Suit()), read.marks, choices_of(Suit(), read))[0]
    begins = [0, *sheet.breaks, len(sheet.rows)]
    room = (842 - 72 * (1.6 if sheet.header else 1.2)) / sheets.print_scale(sheet)[0] * 100
    texts = [[next((b.text for b in row if b is not None and b.text), "") for row in sheet.rows[a:b]] for a, b in zip(begins, begins[1:])]
    return texts, [sum(sheet.heights[a:b]) / room for a, b in zip(begins, begins[1:])]


def test_no_page_break_is_left_to_excel(tmp_path):
    def build(d):
        d.add_paragraph("Yearly report")
        d.add_page_break()
        for k in range(30):
            d.add_heading(f"Rule {k}", 2)
            for j in range(k % 5 + 1):
                d.add_paragraph(f"This is what rule {k}.{j} says.")
        d.add_paragraph("________\t\t________")
        d.add_paragraph("Anna Kalna\t\tJānis Ozols")
    pages, full = printed(word(tmp_path, build))
    assert len(pages) > 2 and max(full) < 0.97                   # Excel broke at 0.985, so it never has to choose a place itself
    for texts in pages:
        assert texts[0] and not [t for t in texts if t][-1].startswith("Rule")      # no heading without its text
    last = [t for t in pages[-1] if t]
    assert any("Anna Kalna" in t for t in last) and any(t.startswith("This is what") for t in last)


def test_printed_sheet_follows_the_contents_page(tmp_path):
    page_of = lambda pages: next(i for i, texts in enumerate(pages, 1) if any("It will be fine" in t for t in texts))
    natural = page_of(printed(word(tmp_path, lambda d: long_report(d, 99, 90)))[0])
    for wish in (natural, natural + 1):                          # pages are filled less, so the chapter moves to the page it should have
        assert page_of(printed(word(tmp_path, lambda d: long_report(d, wish, 90)))[0]) == wish
    pages, full = printed(word(tmp_path, lambda d: long_report(d, 40, 90)))
    assert page_of(pages) >= natural and max(full) < 0.97


def test_a_frame_around_text_is_no_table(tmp_path):
    def build(d):
        t = d.add_table(rows=1, cols=1)
        t.cell(0, 0).paragraphs[0].add_run("Related parties").bold = True
        t.cell(0, 0).add_paragraph("Nobody controls the company.")
    content = word(tmp_path, build)
    assert [(p.kind, p.text) for p in content.pieces] == [("heading", "Related parties"), ("text", "Nobody controls the company.")]


# ── Excel to PDF ─────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def ledger(tmp_path):
    book = openpyxl.Workbook()
    ws = book.active
    ws.title = "Rēķini"
    ws["A1"] = "Izrakstītie rēķini"
    ws["A1"].font = Font(size=16, bold=True)
    ws.append([])
    ws.append(["Nr.", "Datums", "Summa", "PVN likme"])
    for i in range(5):
        ws.append([f"R-{i}", datetime.datetime(2025, 3, i + 1), 1000.5 * (i + 1), 0.21])
        ws.cell(ws.max_row, 2).number_format, ws.cell(ws.max_row, 3).number_format, ws.cell(ws.max_row, 4).number_format = "dd.mm.yyyy", '#,##0.00 "EUR"', "0%"
    ws.append(["Kopā", None, 15007.5])
    ws.cell(ws.max_row, 3).number_format = '#,##0.00 "EUR"'
    wide = book.create_sheet("Pa mēnešiem")
    wide.append(["Postenis", *range(1, 21)])
    wide.append(["Noma", *[100] * 20])
    hidden = book.create_sheet("Slepens")
    hidden["A1"] = "nobody sees this"
    hidden.sheet_state = "hidden"
    book.save(path := tmp_path / "Rēķini 2025.xlsx")
    return path


def test_a_workbook_cell_by_cell(ledger, tmp_path):
    content = pieces.read(ledger, ".xlsx", tmp_path)
    assert content.title == "Izrakstītie rēķini" and [p.kind for p in content.pieces] == ["title", "table", "heading", "table"] and content.pieces[2].new_page
    row = [c.text for c in content.pieces[1].grid.rows[1]]
    assert row == ["R-0", "01.03.2025", f"1{NB}000,50{NB}EUR", "21%"]
    read = Read.of(content)
    assert read.tables[0].sums == {(5, 2): [(0, 4)]}
    make(read, Suit("pdf", "own"), ledger, pdf := tmp_path / "x.pdf")
    with pdfs.open(pdf) as doc:
        text = " ".join(p.text() for p in doc).replace(NB, " ")
    assert "15 007,50 EUR" in text and "Pa mēnešiem" in text and "nobody" not in text


@pytest.mark.parametrize("value, pattern, want", [
    (1234.5, "#,##0.00", "1,234.50"), (-5, "0;(0)", "(5)"), (0.215, "0.0%", "21.5%"), (3, "General", "3"), (0.1 + 0.2, "General", "0.3"), (7, '0" kg"', f"7{NB}kg"), (True, "", "TRUE"),
    (datetime.datetime(2025, 1, 2), "", "02.01.2025"), (datetime.time(9, 5), "", "09:05"), (12, "[$€-2] #,##0", f"12{NB}€"), (-0.001, "0.00", "0.00")])
def test_values_as_excel_shows_them(value, pattern, want):
    assert book_text(value, pattern, ",.") == want


def test_wide_sheets_fit_the_page_and_nothing_else_changes(ledger, tmp_path):
    fit_to_width(ledger, out := tmp_path / "fitted.xlsx")
    old, new = openpyxl.load_workbook(ledger), openpyxl.load_workbook(out)
    assert new.sheetnames == old.sheetnames and [[c.value for c in r] for r in new["Rēķini"]] == [[c.value for c in r] for r in old["Rēķini"]]
    for name, side in (("Rēķini", None), ("Pa mēnešiem", "landscape")):
        assert new[name].sheet_properties.pageSetUpPr.fitToPage and new[name].page_setup.fitToWidth in (1, None) and int(new[name].page_setup.fitToHeight) == 0 and new[name].page_setup.orientation == side
    old["Rēķini"].page_setup.scale = 60
    old["Pa mēnešiem"].page_setup.scale = 95                     # too big, the last months would stand alone on other pages
    old.save(ledger)
    fit_to_width(ledger, out)
    assert openpyxl.load_workbook(out)["Pa mēnešiem"].page_setup.scale < 50
    assert openpyxl.load_workbook(out)["Rēķini"].page_setup.scale == 60 and not (openpyxl.load_workbook(out)["Rēķini"].sheet_properties.pageSetUpPr or type("", (), {"fitToPage": None})).fitToPage


def test_text_that_looks_like_a_formula_stays_text(tmp_path):
    content = Content("Test", [Piece("table", grid=grid([["Name", "Remark"], ["=1+1", '=HYPERLINK("http://x")'], ["+A1", "@SUM(A1)"]], 1))])
    make(Read.of(content), Suit(), None, out := tmp_path / "x.xlsx")
    sheet = openpyxl.load_workbook(out).worksheets[0]
    assert [c.data_type for r in sheet.iter_rows(min_row=2) for c in r] == ["s"] * 4


def test_a_document_without_tables(tmp_path):
    read = Read.of(Content("Note", [Piece("heading", "Note"), Piece("text", "Only words here.")]))
    make(read, Suit(), None, out := tmp_path / "x.xlsx")
    assert "Only words here." in [c.value for r in openpyxl.load_workbook(out).active.iter_rows() for c in r]


# ── the look of an example ───────────────────────────────────────────────────────────────────────
def example(path):
    book = openpyxl.Workbook()
    ws = book.active
    ws.append(["Product", "Amount"])
    for i in range(6):
        ws.append([f"Thing {i}", 100 + i])
    for c in ws[1]:
        c.font, c.fill = Font(name="Georgia", size=12, bold=True, color="FFFFFF"), PatternFill("solid", fgColor="7A1FA2")
    for r in ws.iter_rows(min_row=2):
        for c in r:
            c.font = Font(name="Georgia", size=9)
    book.save(path)
    return path


def test_the_look_of_an_example_workbook(read, tmp_path):
    look = looks.from_example(example(tmp_path / "example.xlsx"))
    assert (look.font, look.size, look.header_fill, look.header_ink, look.header_size) == ("Georgia", 9, "7A1FA2", "FFFFFF", 12)
    make(read, Suit(example=tmp_path / "example.xlsx", layout="tables"), None, out := tmp_path / "out.xlsx")
    cell = openpyxl.load_workbook(out)["3. Citi debitori"]["B2"]
    assert cell.font.name == "Georgia" and cell.font.size == 9


# ── wishes in the chat ───────────────────────────────────────────────────────────────────────────
class Says:
    def __init__(self, *actions):
        self.actions, self.prompt = list(actions), ""

    def complete_json(self, system, user, max_tokens=0, schema=None, **_):
        self.prompt = system + user
        return {"actions": self.actions}


def test_wishes_change_the_look(read, tmp_path, monkeypatch):
    monkeypatch.setattr("app.chat.measure.families", lambda: ["Arial", "Calibri"])
    llm = Says({"do": "main", "value": "darkgreen"}, {"do": "font", "value": "Arial"}, {"do": "size", "what": "text size", "value": "10"}, {"do": "lines", "as": "grid"},
               {"do": "mark", "table": "t3", "column": "c3", "test": "above", "value": "50 000", "color": "red"}, {"do": "rename", "table": "t1", "name": "Contents"})
    out = Tailor(read, Suit(layout="tables"), llm).run("dark green, Arial 10, all lines")
    assert not out.failed and len(out.done) == 6
    make(read, out.version, None, file := tmp_path / "x.xlsx")
    book = openpyxl.load_workbook(file)
    sheet = book["Aktīvs – Bilance 2025. gada 31"]
    assert "Contents" in book.sheetnames and sheet["A3"].fill.fgColor.rgb == "FF006400" and sheet["A6"].font.name == "Arial" and sheet["A6"].font.size == 10 and sheet["A6"].border.left.style == "thin"
    assert any("C" in str(r.sqref) for r in sheet.conditional_formatting)


def test_marks_reach_subtotals_but_not_the_sum_of_a_list(read, tmp_path):
    suit = Tailor(read, Suit(layout="tables"), Says({"do": "mark", "table": "all", "column": "all", "test": "above", "value": "1000", "color": "red"})).run("above 1000 red").version
    view = {s["name"]: s for s in make(read, suit, None, tmp_path / "x.xlsx")["sheets"]}

    def red(name):
        return [r[0]["t"] for r in view[name]["rows"] if r[0] and r[-1] and r[-1].get("f") == "FFB8B8"]
    assert "Bruto peļņa vai zaudējumi" in red("Peļņas vai zaudējumu aprēķins") and red("8. Neto apgrozījums") == ["Latvija", "Igaunija", "Somija"]


def test_the_model_sees_no_amounts(read):
    llm = Says({"do": "cannot", "why": "No."})
    Tailor(read, Suit(), llm).run("What is the profit?")
    everything = {v.text for t in read.tables for r in t.values for v in r if v is not None and v.number is not None and abs(v.number) > 1000}
    assert everything and not [x for x in everything if x in llm.prompt.replace("1000", "")]


@pytest.mark.parametrize("wish, action, sent_on", [
    ("make a chart for each ic with its pin connections", {"do": "cannot", "why": "I only change the look of the workbook, I cannot draw new charts."}, True),
    ("uztaisi jaunu tabulu ar parādiem", {"do": "cannot", "why": "Nevaru."}, True), ("сделай новую таблицу", {"do": "new"}, True),
    ("change the total to 500", {"do": "cannot", "why": "I only change the look."}, False), ("fold the table", {"do": "cannot", "why": "What do you mean?"}, False)])
def test_a_wish_for_something_new_is_sent_to_the_job_that_can_do_it(read, wish, action, sent_on):
    out = Tailor(read, Suit(), Says(action)).run(wish)
    assert (out.elsewhere == "write") == sent_on and out.version is None and len(out.failed) == 1
    assert ("A new file" in out.failed[0]) == sent_on


def test_all_means_every_table(read):
    many = Read(read.content, read.tables * 4, read.marks)
    out = Tailor(many, Suit(), Says({"do": "mark", "table": "all", "column": "all", "test": "negative", "value": "", "color": "red"})).run("negative red")
    assert {m["sheet"] for m in out.version.marks} == {t.name for t in read.tables}


def test_a_wish_for_the_pdf_of_word_gives_it_an_own_style(read):
    green = Suit().with_changes(main="006400")
    out = Tailor(read, Suit("pdf", "same", changes=green.changes), Says({"do": "main", "value": "darkgreen"})).run("dark green")
    assert out.version.paper == "own" and not out.failed
    again = Tailor(read, green, Says({"do": "main", "value": "darkgreen"})).run("dark green")
    assert again.version is None and not again.done and again.failed == ["It looks like this already."]


LONG = "The company keeps its books in euro and counts every payment on the day it is made, not on the day it was agreed. " * 3


def mixed_text(d):
    d.add_heading("Rules", 1).alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    d.add_paragraph("Both. " + LONG).alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    d.add_paragraph("Plain. " + LONG)
    d.add_paragraph("\u2022 Dot. " + LONG)
    d.add_paragraph("Middle").alignment = WD_ALIGN_PARAGRAPH.CENTER
    t = d.add_table(rows=3, cols=2)
    for r, row in enumerate((("Name", "Amount"), ("Tires", "10"), ("Total", "10"))):
        for c, text in enumerate(row):
            t.cell(r, c).text = text
            t.cell(r, c).paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.JUSTIFY


def sides(read, suit, tmp_path):
    """How the texts stand in the workbook: the words of the text by their first word, and the cells of the table."""
    make(read, suit, None, out := tmp_path / "x.xlsx")
    cells = [c for s in openpyxl.load_workbook(out) for row in s.iter_rows() for c in row if isinstance(c.value, str)]
    return {c.value.strip("\u2022\u00a0 ").split(".")[0].split()[0]: c.alignment.horizontal for c in cells}


def test_text_stands_as_in_word(tmp_path):
    read = Read.of(word(tmp_path, mixed_text))
    found = sides(read, Suit(), tmp_path)
    assert [found[k] for k in ("Rules", "Both", "Plain", "Dot", "Middle", "Tires")] == ["left", "justify", "left", "left", "center", "left"]
    assert sides(read, Suit(layout="tables"), tmp_path)["Both"] == "justify"


def test_justify_the_text_but_not_the_tables(tmp_path):
    read = Read.of(word(tmp_path, mixed_text))
    llm = Says({"do": "text", "as": "justify"})
    out = Tailor(read, Suit(), llm).run("Justify all the text, not including tables")
    assert not out.failed and out.done == ["Text justified, tables stay as they are"] and "justify all the text" in llm.prompt
    before, after = sides(read, Suit(), tmp_path), sides(read, out.version, tmp_path)
    assert {k for k in after if after[k] != before[k]} == {"Plain", "Dot"} and after["Plain"] == after["Dot"] == "justify"
    back = Tailor(read, out.version, Says({"do": "text", "as": "document"})).run("as it was")
    assert sides(read, back.version, tmp_path) == before
    for suit in (Suit("pdf", "own"), Suit("pdf", "own", text="justify"), Suit("pdf", "own", text="left")):       # both edges of the lines in the PDF
        make(read, suit, None, pdf := tmp_path / "x.pdf")
        with pdfs.open(pdf) as doc:
            block = next(b for b in doc[0].blocks() if any("Plain." in line.text for line in b))
        rights = [round(line.box[2]) for line in block][:-1]
        assert (max(rights) - min(rights) <= 1) == (suit.text == "justify")


def test_headings_and_the_header_of_tables_have_their_own_wish(tmp_path):
    read = Read.of(word(tmp_path, mixed_text))
    middle = Tailor(read, Suit(), Says({"do": "headings", "as": "center"})).run("center the headings").version
    found, before = sides(read, middle, tmp_path), sides(read, Suit(), tmp_path)
    assert {k for k in found if found[k] != before[k]} == {"Rules"} and found["Rules"] == "center"
    header = Tailor(read, Suit(), Says({"do": "table_header", "as": "left"})).run("header of the tables on the left").version
    assert sides(read, header, tmp_path)["Amount"] == "left" and sides(read, header, tmp_path)["Plain"] == before["Plain"]


def test_the_preview_shows_long_paragraphs_to_the_end(tmp_path):
    read = Read.of(word(tmp_path, lambda d: d.add_paragraph(LONG * 3 + "The end.")))
    view = make(read, Suit(), None, tmp_path / "x.xlsx")["sheets"][0]
    assert any(b and b["t"].endswith("The end.") for row in view["rows"] for b in row)


def test_a_wish_for_words_of_the_document_is_refused(read):
    out = Tailor(read, Suit(), Says({"do": "cannot", "why": "I only change the look."})).run("change the total to 500")
    assert out.version is None and out.failed == ["I only change the look."]


# ── the window ───────────────────────────────────────────────────────────────────────────────────
client = TestClient(app, base_url="http://127.0.0.1")
HEAD = {"X-Klade": "1"}


def wait(job, drawn=False):
    for _ in range(600):
        now = client.get(f"/api/jobs/{job}").json()
        if now["status"] in ("done", "error") and not (drawn and now["preview"] == "working"):
            return now
        time.sleep(0.05)
    raise AssertionError("too slow")


def start(report, kind="xlsx", **sheet):
    r = client.post("/api/jobs", headers=HEAD, files={"source": ("Gada pārskats.docx", report.read_bytes())}, data={"options": json.dumps({"mode": "convert", "output": kind, "sheet": sheet})})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_convert_change_undo_download(report):
    job = start(report)
    now = wait(job)
    assert now["status"] == "done" and now["result"]["filename"] == "Gada pārskats.xlsx" and now["suit"]["check"] == 1 and now["suit"]["tables"] == 15 and now["stats"]["ai_used"] is False
    assert now["suit"]["problems"] == ["9. Pakalpojumu pašizmaksa, laivu uzturēšanas un piestātņu nomas izmaksas: Rindu summa ir 78\xa0910. Dokumentā norādīts 121\xa0300."]
    assert [s["name"] for s in client.get(f"/api/jobs/{job}/sheets").json()] == ["2025. gada pārskats"]

    def change(kind, **options):
        r = client.post(f"/api/jobs/{job}/suit", headers=HEAD, data={"options": json.dumps({"look": "slate", "paper": "same", "layout": "tables", "live": True, **options}), "kind": kind, "style_key": ""})
        assert r.status_code == 200, r.text
        return r.json()
    assert change("xlsx", look="ocean")["suit"]["look"] == "ocean"
    assert change("pdf", paper="own", look="ocean")["result"]["filename"] == "Gada pārskats.pdf"
    now = wait(job, drawn=True)
    assert now["preview"] == "ready" and now["slides"] >= 3 and client.get(f"/api/jobs/{job}/slides/1").headers["content-type"] == "image/png"
    assert client.get(f"/api/jobs/{job}/download").content[:4] == b"%PDF"
    assert client.post(f"/api/jobs/{job}/undo", headers=HEAD).json()["suit"]["kind"] == "xlsx"
    assert client.post(f"/api/jobs/{job}/undo", headers=HEAD).json()["suit"]["look"] == "word"
    openpyxl.load_workbook(io.BytesIO(client.get(f"/api/jobs/{job}/download").content))


def test_excel_to_pdf_in_the_window(ledger):
    def convert(**sheet):
        r = client.post("/api/jobs", headers=HEAD, files={"source": (ledger.name, ledger.read_bytes())}, data={"options": json.dumps({"mode": "convert", "output": "xlsx", "sheet": sheet})})
        return wait(r.json()["id"], drawn=True)
    now = convert(paper="own")
    assert now["status"] == "done" and now["result"]["filename"] == "Rēķini 2025.pdf" and now["suit"]["book"] and now["suit"]["same"] and now["suit"]["paper"] == "own"
    r = client.post(f"/api/jobs/{now['id']}/suit", headers=HEAD, data={"options": "{}", "kind": "xlsx", "style_key": ""})
    assert r.status_code == 400 and "Excel file already" in r.json()["detail"]


def test_without_office_the_pdf_gets_an_own_style(report, monkeypatch):
    def no(*_):
        raise UserError("no Office")
    monkeypatch.setattr("app.convert.suit.save_pdf", no)
    now = wait(start(report, "pdf"), drawn=True)
    assert now["status"] == "done" and now["suit"]["paper"] == "own" and any("Word or LibreOffice" in w for w in now["warnings"])


def test_an_example_in_the_window(report, tmp_path):
    data = example(tmp_path / "e.xlsx").read_bytes()
    look = client.post("/api/sheet-look", headers=HEAD, files={"style": ("e.xlsx", data)}).json()
    assert look["font"] == "Georgia" and look["header_fill"] == "7A1FA2"
    job = start(report)
    wait(job)
    r = client.post(f"/api/jobs/{job}/suit", headers=HEAD, files={"style": ("e.xlsx", data)}, data={"options": "{}", "kind": "xlsx", "style_key": "e.xlsx|1|1"})
    assert r.json()["suit"]["example"] == "e.xlsx|1|1" and r.json()["suit"]["exampleName"] == "e.xlsx"
    assert client.post("/api/sheet-look", headers=HEAD, files={"style": ("e.xlsx", b"nothing")}).status_code == 415
    assert len(client.get("/api/sheet-looks").json()) == len(looks.LOOKS)


def test_wrong_files_are_refused():
    r = client.post("/api/jobs", headers=HEAD, files={"source": ("a.doc", b"x")}, data={"options": json.dumps({"mode": "convert", "output": "xlsx"})})
    assert r.status_code == 415 and ".docx" in r.json()["detail"]


def test_file_names_keep_their_letters():
    assert file_name("Ceturkšņa pārskats: 3/2025") == "Ceturkšņa pārskats 3 2025" and file_name("Отчёт") == "Отчёт" and file_name("...", "result") == "result" and file_name("con") == "con_"
