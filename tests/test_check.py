"""Mistakes in a report. Each test puts one mistake into a report that is right."""
import io
import time
import zipfile

import pytest
from docx import Document as Docx
from fastapi.testclient import TestClient

import annual_report
from annual_report import n
from app.check.notes import Pages, contents, locate
from app.check.rules import Check, check
from app.check.words import EN, LV, RU
from prints import Print
from app.convert import pieces
from app.convert.suit import Read
from app.convert.words import ENGLISH, LATVIAN, RUSSIAN
from app.readers import read_document
from app.server import app
from app.summarize import finance

client = TestClient(app, base_url="http://127.0.0.1", headers={"X-Klade": "1"})


class Paper:
    """A small annual report in English whose numbers agree. The words in "change" are replaced."""

    def __init__(self, change=None, extra=()):
        self.change, self.extra, self.doc = change or {}, extra, Docx()

    def text(self, words, bold=False):
        self.doc.add_paragraph().add_run(self.change.get(words, words)).bold = bold

    def table(self, name, rows):
        t = self.doc.add_table(rows=len(rows), cols=len(rows[0]))
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                t.cell(r, c).text = self.change.get((name, r, c), cell)

    def build(self, folder):
        self.text("Balance sheet", True)
        self.table("assets", [["Assets", "Note", "31.12.2025", "31.12.2024"], ["Machines", "1", "40 500", "42 300"], ["Debtors", "2", "12 740", "9 815"], ["Cash", "", "8 260", "5 385"], ["Total assets", "", "61 500", "57 500"]])
        self.text("Balance sheet, second part", True)
        self.table("funds", [["Liabilities", "Note", "31.12.2025", "31.12.2024"], ["Share capital", "", "30 000", "30 000"], ["Retained earnings of earlier years", "", "11 250", "4 100"], ["Profit for the year", "", "9 875", "7 150"], ["Creditors", "3", "10 375", "16 250"], ["Total liabilities", "", "61 500", "57 500"]])
        self.text("Profit statement", True)
        self.table("profit", [["", "Note", "2025", "2024"], ["Net sales", "", "98 400", "91 200"], ["Costs", "", "(88 525)", "(84 050)"], ["Profit for the year", "", "9 875", "7 150"]])
        self.text("1. Machines", True)
        self.table("n1", [["", "2025", "2024"], ["Boats", "31 200", "33 000"], ["Tools", "9 300", "9 300"], ["Total", "40 500", "42 300"]])
        self.text("2. Debtors", True)
        self.table("n2", [["", "2025", "2024"], ["Hotels", "8 140", "6 015"], ["Schools", "4 600", "3 800"], ["Total", "12 740", "9 815"]])
        self.text("3. Creditors", True)
        self.table("n3", [["Tax", "Opening balance", "Calculated", "Paid", "Closing balance"], ["Value added tax", "2 380", "19 140", "18 760", "2 760"], ["Social tax", "1 190", "12 430", "12 290", "1 330"], ["Income tax", "445", "6 210", "6 060", "595"], ["Suppliers", "12 235", "40 125", "46 670", "5 690"],
                          ["Total", "16 250", "77 905", "83 780", "10 375"]])
        self.text("Report of the board", True)
        self.text("Net sales in 2025 were 98 400 euros.")
        self.text("The machines were built in 2019 and work well.")
        for words in self.extra:
            self.text(words)
        self.doc.save(folder / "a.docx")
        return Read.of(pieces.read(folder / "a.docx", ".docx", folder))


def found(folder, change=None, extra=()):
    return [(f.level, f.kind) if False else (f.level, f.title, f.detail) for f in check(Paper(change, extra).build(folder)).findings]


def test_a_report_that_agrees_has_no_findings(tmp_path):
    result = check(Paper().build(tmp_path))
    assert result.findings == []
    assert result.counts["balance"] == 2 and result.counts["same"] == 2 and result.counts["carried"] == 1 and result.counts["notes"] >= 6 and result.counts["rows"] == 5 and result.counts["totals"] >= 5


@pytest.mark.parametrize("change, title, words", [
    ({("n2", 1, 1): "8 410"}, "sum", "12,010|13 010|12\u00a0740"),
    ({("n3", 2, 4): "1 303"}, "line", "1\u00a0330"),
    ({("funds", 5, 2): "61 600"}, "balance", "61\u00a0600"),
    ({("profit", 3, 2): "9 785"}, "same", "9\u00a0785"),
    ({("funds", 2, 2): "10 250"}, "carried", "11\u00a0250"),
    ({("assets", 2, 2): "12 470"}, "note", "12\u00a0740"),
    ({("assets", 2, 1): "7"}, "no_note", "note 7"),
    ({"Net sales in 2025 were 98 400 euros.": "Net sales in 2026 were 98 400 euros."}, "year", "2026"),
    ({"Net sales in 2025 were 98 400 euros.": "Net sales reached 98 425 euros and costs were 88 552 euros."}, "typo", "88\u00a0525")])
def test_one_mistake_is_found(tmp_path, change, title, words):
    results = found(tmp_path, change)
    assert any(t == EN[title][0] and any(w in d for w in words.split("|")) for _, t, d in results), results


@pytest.mark.parametrize("line, title", [("Signed on 31.11.2025 in Riga.", "date"), ("The report is signed on 16 pages (from 4 to 16).", "sheets"), ("The owner is XXX and lives here.", "left"), ("The board of the the company agrees.", "twice")])
def test_small_things(tmp_path, line, title):
    assert [t for _, t, _ in found(tmp_path, extra=[line])] == [EN[title][0]]


def test_no_alarm_for_things_that_only_look_alike(tmp_path):
    assert found(tmp_path, extra=["Sales rose compared with 2024 to 98 400 euros.", "The fair had 310,000 visitors.", "On 31.12.2025 all was paid.", "Pages 4 to 16 hold the notes.", "The registration number is 40001234567.", "We knew that that was right."]) == []


def test_two_registration_numbers(tmp_path):
    assert [t for _, t, _ in found(tmp_path, extra=["Registration number 40001234567.", "Company 40001234576 in the register."])] == [EN["code"][0]]


def test_the_latvian_report(tmp_path):
    annual_report.build().save(tmp_path / "a.docx")
    result = check(Read.of(pieces.read(tmp_path / "a.docx", ".docx", tmp_path)))
    first = result.findings[0]
    assert first.level == "wrong" and first.title == LV["sum"][0] and "78\u00a0910" in first.detail and first.place.startswith("9. Pakalpojumu")
    assert {f.title for f in result.findings[1:]} <= {LV["no_note"][0], LV["note_lost"][0]}              # notes 4, 6 and 11 are left out of the example


def test_all_languages_have_all_words():
    assert set(EN) == set(LV) == set(RU)
    import re
    for key, value in EN.items():
        if isinstance(value, tuple):
            holes = [set(re.findall(r"\{(\w+)\}", w[key][1])) for w in (EN, LV, RU)]
            assert holes[0] == holes[1] == holes[2], key
    from app.check.words import of
    assert (of(ENGLISH), of(LATVIAN), of(RUSSIAN)) == (EN, LV, RU)


def pdf(path, pages):
    doc = Print()
    for lines in pages:
        page = doc.page()
        for k, line in enumerate(lines):
            page.write((72, 90 + 40 * k), line)
    doc.save(path)
    return Pages(path)


def with_contents(folder, sales):
    d = Docx()
    d.add_paragraph().add_run("Contents").bold = True
    t = d.add_table(rows=3, cols=2)
    for r, row in enumerate((("Rules", "2"), ("Sales", str(sales)), ("Outlook", "4"))):
        for c, x in enumerate(row):
            t.cell(r, c).text = x
    for name in ("Rules", "Sales", "Outlook"):
        d.add_heading(name, 1)
        d.add_paragraph(f"All about {name.lower()}.")
    d.save(folder / "c.docx")
    return Read.of(pieces.read(folder / "c.docx", ".docx", folder))


def test_page_numbers_of_the_contents(tmp_path):
    book = [["Contents", "Rules 2", "Sales 3", "Outlook 4"], ["Rules"], ["Sales"], ["Outlook"]]
    assert contents(with_contents(tmp_path, 3), pdf(tmp_path / "a.pdf", book), EN) == ([], 3)
    (one,), n_ = contents(with_contents(tmp_path, 7), pdf(tmp_path / "a.pdf", book), EN)
    assert "\"Sales\" is on page 3, the contents say 7" in one.detail and one.level == "wrong"
    later = [["Cover"], ["Contents", "Rules 2", "Sales 3", "Outlook 4"], ["Rules"], ["Sales"], ["Outlook"]]                # the cover does not count
    assert contents(with_contents(tmp_path, 3), pdf(tmp_path / "b.pdf", later), EN)[0] == []


def test_findings_know_their_place(tmp_path):
    result = check(Paper({("n2", 1, 1): "8 410"}).build(tmp_path))
    one = next(f for f in result.findings if f.title == EN["sum"][0])
    locate([one], pdf(tmp_path / "a.pdf", [["Total 12 740"], ["2. Debtors", "Hotels 8 410", "Total 12 740"]]))
    assert one.page == 2 and 0 < one.box[0] < 20 and 15 < one.box[1] < 25


def run(name, data, **options):
    import json
    r = client.post("/api/jobs", files={"source": (name, data)}, data={"options": json.dumps({"mode": "check", **options})})
    assert r.status_code == 200, r.text
    for _ in range(300):
        job = client.get(f"/api/jobs/{r.json()['id']}").json()
        if job["status"] in ("done", "error"):
            return job
        time.sleep(0.1)


def test_the_word_file_gets_comments_and_nothing_else(tmp_path):
    Paper({("n2", 1, 1): "8 410"}).build(tmp_path)
    before = Docx(str(tmp_path / "a.docx"))
    job = run("Report.docx", (tmp_path / "a.docx").read_bytes())
    assert job["status"] == "done" and job["audit"]["comments"] and job["result"]["filename"] == "Report - checked.docx" and job["mode"] == "check"
    assert {"title", "detail", "level", "place", "page"} <= set(job["audit"]["findings"][0]) and "src" not in job["audit"]["findings"][0]
    after = Docx(io.BytesIO(client.get(f"/api/jobs/{job['id']}/download").content))
    assert [c.text for c in after.comments] == [f"{f['title']}. {f['detail']}" for f in job["audit"]["findings"]] and {c.author for c in after.comments} == {"Klade"}
    assert [p.text for p in after.paragraphs] == [p.text for p in before.paragraphs]
    assert [[c.text for c in r.cells] for t in after.tables for r in t.rows] == [[c.text for c in r.cells] for t in before.tables for r in t.rows]


def test_other_files_get_a_list(tmp_path):
    csv = "Item;2025\nRent;1200\nWages;3400\nTotal;4700\n".encode()
    job = run("costs.csv", csv)
    assert job["status"] == "done" and not job["audit"]["comments"] and job["result"]["kind"] == "docx"
    words = "\n".join(p.text for p in Docx(io.BytesIO(client.get(f"/api/jobs/{job['id']}/download").content)).paragraphs)
    assert ("4" in words and "600" in words) if job["audit"]["findings"] else EN["none"] in words


# ── slides for the main statements ───────────────────────────────────────────────────────────────
def test_statements_become_slides(tmp_path):
    annual_report.build().save(tmp_path / "a.docx")
    keys, profit, balance, ratios = finance.sections(read_document(tmp_path / "a.docx", ".docx", tmp_path))
    rows = profit.items[0].rows
    assert rows[0] == ["", "2025 EUR", "2024 EUR"] and rows[1] == ["Neto apgrozījums", n(186400), n(171250)] and rows[-1][0] == "Pārskata gada peļņa vai zaudējumi" and len(rows) == 11
    names = [r[0] for r in balance.items[0].rows]
    assert {"Nauda", "Aktīvu kopsumma", "Pasīvu kopsumma"} <= set(names) and "Laivas" not in names and "Nauda" not in balance.items[0].strong and "Aktīvu kopsumma" in balance.items[0].strong
    assert ratios.title == "Likviditātes rādītāji" and len(ratios.items[0].rows) == 3
    assert keys.title == "Galvenie skaitļi 2025. gadā" and keys.form == "keys" and len(keys.sources) == len(keys.items) == 6
    assert [i.text.replace("\u00a0", " ") for i in keys.items[:3]] == ["Neto apgrozījums: 186 400 EUR, +8.8 % (2024: 171 250)", "Bruto peļņa: 65 100 EUR, +5.4 % (2024: 61 770)", "Pārskata gada peļņa: 11 905 EUR, \u221214.5 % (2024: 13 930)"]


@pytest.mark.parametrize("now, before, said", [(110, 100, "+10.0%"), (90, 100, "\u221210.0%"), (100, 100, "0.0%"), (50, -20, ""), (-5, 20, ""), (50, 0, ""), (5000, 20, "")])
def test_percent_only_where_it_says_something(now, before, said):
    assert finance._percent(now, before, " .", False) == said


def test_key_numbers_are_cards_on_the_first_slide(tmp_path):
    from pptx import Presentation
    from app.render.plan import Plan
    from app.render.pptx_builder import build_pptx
    annual_report.build().save(tmp_path / "a.docx")
    for look in ("tide", "ledger"):
        build_pptx(Plan("Report", sections=finance.sections(read_document(tmp_path / "a.docx", ".docx", tmp_path))[:1]), None, tmp_path / "a.pptx", look)
        slide = Presentation(str(tmp_path / "a.pptx")).slides[1]
        words = " ".join(s.text_frame.text for s in slide.shapes if s.has_text_frame).replace("\u00a0", " ")
        assert all(x in words for x in ("Neto apgrozījums", "186 400", "+8.8 %", "2024: 171 250", "Nauda", "+39.3 %"))


def test_other_reports_get_no_statements(tmp_path):
    d = Docx()
    d.add_heading("Visitors", 1)
    t = d.add_table(rows=3, cols=3)
    for r, row in enumerate((("", "2025", "2024"), ("Adults", "12 000", "11 000"), ("Children", "5 000", "4 100"))):
        for c, x in enumerate(row):
            t.cell(r, c).text = x
    d.save(tmp_path / "a.docx")
    assert finance.sections(read_document(tmp_path / "a.docx", ".docx", tmp_path)) == []


def test_totals_are_bold_on_the_slide(tmp_path):
    from pptx import Presentation
    from app.render.plan import Plan
    from app.render.pptx_builder import build_pptx
    annual_report.build().save(tmp_path / "a.docx")
    build_pptx(Plan("Report", sections=finance.sections(read_document(tmp_path / "a.docx", ".docx", tmp_path))), None, tmp_path / "a.pptx", "tide")
    table = next(s.table for s in Presentation(str(tmp_path / "a.pptx")).slides[3].shapes if getattr(s, "has_table", False) and s.has_table)
    bold = {r.cells[0].text: r.cells[0].text_frame.paragraphs[0].runs[0].font.bold for r in table.rows if r.cells[0].text}
    assert bold["Aktīvu kopsumma"] and not bold["Nauda"]


def test_a_mark_goes_around_the_whole_cells(tmp_path):
    doc = Print()
    page = doc.page(width=400, height=400)
    for y in (100, 120, 140):
        page.line((50, y), (350, y))
    for x in (50, 200, 280, 350):
        page.line((x, 100), (x, 140))
    page.line((60, 90), (60, 300), gray=1)                        # white, nobody sees it
    for x, y, text in ((55, 114, "Boats"), (240, 114, "7"), (55, 134, "Total"), (250, 134, "3 340"), (320, 134, "3 560"), (60, 200, "Outside of the table")):
        page.write((x, y), text, size=9)
    doc.save(pdf := tmp_path / "t.pdf")
    pages = Pages(pdf)
    where = lambda text: [round(4 * v) for v in pages.box(*pages.find(text))[1]]               # noqa: E731 - back to points
    assert where("Total 3 340") == [48, 118, 234, 24]                            # from line to line, two points more on every side
    x, y, w, h = where("Outside of the table")
    assert 55 <= x <= 58 and y < 195 and w < 100 and h < 16
    assert pages.search("3 340")[0][1][2] < 10                                   # a name inside of a cell gets a small one


def test_what_is_right_can_be_left_out(tmp_path):
    d = Docx()
    d.add_heading("Report 2025", 1)
    t = d.add_table(4, 2)
    for r, (a, b) in enumerate((("Item", "2025"), ("Boats", "1 200"), ("Cars", "2 300"), ("Total", "3 600"))):
        t.cell(r, 0).text, t.cell(r, 1).text = a, b
    d.add_paragraph("The crane was sold on 31.02.2025.")
    d.save(b := io.BytesIO())
    job = run("a.docx", b.getvalue())
    found = job["audit"]["findings"]
    assert len(found) == 2 and job["audit"]["okay"] == []
    job = client.post(f"/api/jobs/{job['id']}/okay", json={"key": found[0]["key"]}).json()
    assert [f["key"] for f in job["audit"]["findings"]] == [found[1]["key"]] and job["audit"]["okay"][0]["title"] == found[0]["title"]
    raw = client.get(f"/api/jobs/{job['id']}/download").content
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert z.read("word/comments.xml").decode().count("<w:comment ") == 1
    job = client.post(f"/api/jobs/{job['id']}/okay", json={"key": found[0]["key"], "off": True}).json()
    assert len(job["audit"]["findings"]) == 2 and client.post(f"/api/jobs/{job['id']}/okay", json={"key": "0" * 16}).status_code == 400


@pytest.mark.parametrize("last, wrong", [("Total equity and liabilities", False), ("Total liabilities and shareholders' equity", False), ("Total equity and liabilities", True), ("Sum", False)])
def test_equity_and_liabilities_of_an_english_balance_sheet(tmp_path, last, wrong):
    """Total equity and total liabilities stand there on their own too, and neither of them is the total of the assets."""
    d = Docx()
    d.add_paragraph("Balance sheet", style="Heading 1")
    rows = [["EUR", "31.12.2025", "31.12.2024"], ["Machines", "60 000", "50 000"], ["Cash", "4 000", "9 000"], ["Total assets", "64 000", "59 000"], ["Share capital", "30 000", "30 000"], ["Profit", "9 000", "4 000"], ["Total equity", "39 000", "34 000"],
            ["Loans", "20 000", "21 000"], ["Suppliers", "5 000", "4 000"], ["Total liabilities", "25 000", "25 000"], [last, "65 000" if wrong else "64 000", "59 000"]]
    t = d.add_table(len(rows), 3)
    for r, row in enumerate(rows):
        for c, x in enumerate(row):
            t.cell(r, c).text = x
    d.save(tmp_path / "a.docx")
    out = check(Read.of(pieces.read(tmp_path / "a.docx", ".docx", tmp_path)))
    assert [f.kind for f in out.findings if f.kind == "balance"] == (["balance"] if wrong else []), out.findings


def test_key_numbers_without_a_column_for_notes(tmp_path):
    """Small companies often have none. And a statement is told once, also when the model picked its table for another slide."""
    from pathlib import Path
    folder = Path(__file__).resolve().parent.parent / "examples"
    keys, profit, balance = finance.sections(read_document(folder / "Annual report 2025.docx", ".docx", tmp_path))
    assert keys.title == "Key numbers of 2025" and len(keys.items) == 6 and "286,400" in keys.items[0].text
    d = Docx(folder / "Annual report 2025.docx")
    for t in d.tables[:2]:
        for row in t.rows:
            row._tr.remove(row.cells[1]._tc)
    d.save(tmp_path / "b.docx")
    assert [s.title for s in finance.sections(read_document(tmp_path / "b.docx", ".docx", tmp_path))] == [keys.title, profit.title, balance.title]


def test_the_example_report_has_six_mistakes(tmp_path):
    from pathlib import Path
    folder = Path(__file__).resolve().parent.parent / "examples"
    kinds = [f.kind for f in check(Read.of(pieces.read(folder / "Annual report 2025.docx", ".docx", tmp_path))).findings]
    assert sorted(kinds) == ["date", "fell", "note", "spelling", "sum", "sum"]
    assert not check(Read.of(pieces.read(folder / "Annual report 2025 - draft.docx", ".docx", tmp_path))).findings
