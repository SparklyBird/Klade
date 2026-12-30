"""A PDF as a Word file: whether the words, the tables, the order and the look are those of the page."""
import io
import re
import zipfile

import pytest
from docx import Document as Docx
from prints import Print
from test_helpers import act, client, got, run, send, wait  # noqa: F401 - client is a fixture

from app.convert import layout, wordfile
from app.helpers import toword

LINES = ["The harbour office is open every day from eight in the morning until six in the evening, also on", "public holidays. In winter it closes two hours earlier, and on the last day of the year it stays", "closed the whole day."]


def page(d, words, x=60, y=80, step=14, size=11, **more):
    p = d.page() if isinstance(d, Print) else d
    for i, w in enumerate(words):
        p.write((x, y + step * i), w, size=size, **more)
    return p


def made(tmp_path, d: Print) -> tuple:
    d.save(tmp_path / "a.pdf")
    whole = layout.read(tmp_path / "a.pdf")
    wordfile.write(whole, tmp_path / "a.docx")
    return whole, Docx(str(tmp_path / "a.docx"))


def texts(doc) -> list:
    return [p.text for p in doc.paragraphs if p.text.strip()]


def test_lines_become_paragraphs_again(tmp_path):
    d = Print()
    p = page(d, ["Opening hours"], size=20)
    page(p, LINES, y=110)
    page(p, ["Dogs are welcome in the office."], y=170)
    _, doc = made(tmp_path, d)
    assert texts(doc) == ["Opening hours", " ".join(LINES), "Dogs are welcome in the office."]
    assert doc.paragraphs[0].style.name == "Heading 1" and toword.lost(tmp_path / "a.pdf", tmp_path / "a.docx") == []


def test_a_word_cut_at_the_end_of_a_line(tmp_path):
    d = Print()
    page(d, ["The harbour office is open every day from eight in the morning until six, and the harbour mas-", "ter lives beside it. A well-known painter has his long-term studio on the same pier, two houses", "further down."])
    assert "harbour master lives" in texts(made(tmp_path, d)[1])[0]


def test_lists_keep_their_marks(tmp_path):
    d = Print()
    p = page(d, ["Bring these things along:"])
    for i, x in enumerate(("a passport", "a life jacket", "50 euros")):
        p.write((66, 104 + 16 * i), "\u2022", size=11)
        p.write((80, 104 + 16 * i), x, size=11)
    _, doc = made(tmp_path, d)
    marked = [q for q in doc.paragraphs if q.style.name == "List Bullet"]
    assert [q.text for q in marked] == ["a passport", "a life jacket", "50 euros"]


def grid(p, rows, x=(60, 260, 400, 535), y=200, step=24):
    for r, row in enumerate(rows):
        for c, w in enumerate(row):
            if w:
                p.write((x[c] + 6, y + 16 + step * r), w, size=11, font="Helvetica" if r else "Helvetica-Bold")
    for r in range(len(rows) + 1):
        p.line((x[0], y + step * r), (x[-1], y + step * r))
    for a in x:
        p.line((a, y), (a, y + step * len(rows)))


def test_a_table_with_lines(tmp_path):
    d, rows = Print(), [["Boat", "One hour", "One day"], ["Rowing boat", "12.00", "55.00"], ["Sailing boat", "38.00", "190.00"], ["Motor boat", "", "230.00"]]
    p = page(d, ["Prices"], size=18)
    grid(p, rows)
    whole, doc = made(tmp_path, d)
    assert len(doc.tables) == 1 and [[c.text for c in r.cells] for r in doc.tables[0].rows] == rows
    assert doc.tables[0].cell(0, 0).paragraphs[0].runs[0].bold and not doc.tables[0].cell(1, 0).paragraphs[0].runs[0].bold
    assert toword._count(whole) == {"pages": 1, "tables": 1, "pictures": 0}


def test_a_table_without_lines(tmp_path):
    d, rows = Print(), [["Town", "March", "April"], ["Riga", "1 000", "1 500"], ["Liepaja", "800", "200"], ["Cesis", "300", "310"], ["Jelmala", "410", "95"]]
    p = page(d, ["Sales by town"], size=18)
    for r, row in enumerate(rows):
        for x, w in zip((60, 260, 400), row):
            p.write((x, 130 + 18 * r), w, size=11)
    doc = made(tmp_path, d)[1]
    assert len(doc.tables) == 1 and [[c.text for c in r.cells] for r in doc.tables[0].rows] == rows


def test_headers_and_numbers_of_pages_are_said_once(tmp_path):
    d = Print()
    for n in range(1, 5):
        p = page(d, [f"Chapter {n}"], size=20, y=110)
        page(p, LINES, y=140)
        p.write((60, 40), "Harbour rules 2026", size=9)
        p.write((280, 810), f"Page {n} of 4", size=9)
    _, doc = made(tmp_path, d)
    assert not any("Harbour rules" in t or t.startswith("Page") for t in texts(doc))
    s = doc.sections[0]
    assert s.header.paragraphs[0].text == "Harbour rules 2026" and " PAGE" in s.footer._element.xml
    assert texts(doc).count(" ".join(LINES)) == 4 and doc.element.xml.count("w:pageBreakBefore") == 3


def test_the_places_are_those_of_the_page(tmp_path):
    """Also after lines with much room between them: Word puts that room below a line."""
    d = Print()
    p = page(d, ["Title"], size=16)
    page(p, LINES, y=102, step=22)
    p.write((60, 190), "The next one stands here.", size=11)
    whole = made(tmp_path, d)[0]
    title, text, after = whole.leaves[0].items
    high = layout.high(title._font)
    assert text.lines == pytest.approx(22 / (11 * high), abs=0.03) and text.before == pytest.approx(22 - 0.8 * 11 * high - 0.2 * 16 * high, abs=0.6)
    assert after.before == pytest.approx(190 - 146 - 0.8 * 11 * high - (text.lines - 0.8) * 11 * high, abs=0.6)


def test_a_drawing_stays_a_picture(tmp_path):
    from circuits import door_sensor
    door_sensor(tmp_path / "a.pdf")
    whole = layout.read(tmp_path / "a.pdf")
    wordfile.write(whole, tmp_path / "a.docx")
    assert whole.warnings and "Drawings stay pictures" in whole.warnings[0] and [n for n in zipfile.ZipFile(tmp_path / "a.docx").namelist() if n.startswith("word/media/")]


# ── the job ──────────────────────────────────────────────────────────────────────────────────────
def pdf_of(*pages) -> bytes:
    d = Print()
    for words in pages:
        page(d, words)
    return d.data()


def test_the_job(client):
    s = run(client, "word", [("Rules.pdf", pdf_of(LINES, ["Second page"]))])
    h = s["helper"]
    assert s["result"]["filename"] == "Rules.docx" and h["files"][0]["pages"] == 2 and h["files"][0]["lost"] == [] and not s["stats"].get("ai_used")
    assert " ".join(LINES) in [p.text for p in Docx(io.BytesIO(got(client, s))).paragraphs]
    s = act(client, s, do="simple", off=True)
    assert s["helper"]["simple"] and Docx(io.BytesIO(got(client, s))).styles["Normal"].font.name == "Calibri"
    r = client.post(f"/api/jobs/{s['id']}/undo")
    assert r.status_code == 200 and not r.json()["helper"]["simple"]


def test_several_files_and_one_that_is_locked(client):
    d = Print()
    d.page().write((60, 80), "Secret")
    s = run(client, "word", [("A.pdf", pdf_of(["First file"])), ("B.pdf", d.data("secret")), ("A.PDF", pdf_of(["Third file"]))])
    z = zipfile.ZipFile(io.BytesIO(got(client, s)))
    assert sorted(z.namelist()) == ["A (2).docx", "A.docx"] and Docx(io.BytesIO(z.read("A (2).docx"))).paragraphs[0].text == "Third file"
    assert any("B.pdf" in w for w in s["warnings"]) and s["helper"]["count"] == 2


def test_only_pdfs(client):
    r = send(client, "word", [("a.docx", b"PK\x03\x04")])
    assert r.status_code == 415


def test_missing_words_are_named(tmp_path):
    d = Print()
    page(d, ["The harbour office is open", "every day of the week"])
    d.save(tmp_path / "a.pdf")
    out = Docx()
    out.add_paragraph("The harbour is open every day of the week")
    out.save(tmp_path / "a.docx")
    assert toword.lost(tmp_path / "a.pdf", tmp_path / "a.docx") == [("office", 1)]


def test_what_people_type_in(tmp_path):
    """A paragraph is one paragraph and a table a table, so typing moves the rest along. No text frames, no empty lines."""
    d = Print()
    p = page(d, ["Rules"], size=20)
    page(p, LINES, y=110)
    grid(p, [["Boat", "One hour", "One day"], ["Rowing boat", "12.00", "55.00"]])
    xml = made(tmp_path, d)[1].element.xml
    assert "w:framePr" not in xml and "txbxContent" not in xml and not re.search(r"<w:p>\s*</w:p>", xml)


# ── what an annual report has ────────────────────────────────────────────────────────────────────
def test_a_header_with_a_line_below_it(tmp_path):
    """Its second line begins with a small letter, and still it is no text."""
    d = Print()
    for n in range(1, 5):
        p = page(d, LINES, y=120)
        p.write((250, 40), "Zila Laiva", size=9)
        p.write((240, 51), "reg. No. 40009999991", size=9)
        p.line((60, 62), (535, 62))
        p.write((295, 812), str(n), size=9)
    whole, doc = made(tmp_path, d)
    s = doc.sections[0]
    assert [q.text for q in s.header.paragraphs] == ["Zila Laiva", "reg. No. 40009999991"] and "w:bottom" in s.header.paragraphs[1]._p.xml and texts(doc) == [" ".join(LINES)] * 4
    assert whole.leaves[0].header[-1].away == pytest.approx(62 - 51 - 0.24 * 9, abs=0.6)


def test_a_wide_table_does_not_move_the_margin(tmp_path):
    from reportlab.pdfbase.pdfmetrics import stringWidth
    words = [f"This line has the number {n} and it reaches the end of the text on the right side" for n in range(12)]
    d = Print()
    p = d.page()
    for i, x in enumerate(words):                               # justified, so all of them end at 500
        p.write((60, 80 + 14 * i), x, size=440 / stringWidth(x, "Helvetica", 1))
    grid(p, [["a", "b", "c"], ["1", "2", "3"]], x=(60, 260, 400, 560), y=300)
    left, _, right, _ = made(tmp_path, d)[0].leaves[0].margins
    assert left == pytest.approx(60, abs=1) and right == pytest.approx(95, abs=3)


def test_hanging_lines_belong_together(tmp_path):
    d = Print()
    p = d.page()
    for y, x, w in ((80, 60, "a) " + LINES[0][:94]), (94, 75, "throughout the whole year;"), (108, 60, "b) in winter it closes two hours earlier.")):
        p.write((x, y), w, size=11)
    page(p, LINES, y=150)
    assert texts(made(tmp_path, d)[1])[:2] == ["a) " + LINES[0][:94] + "throughout the whole year;", "b) in winter it closes two hours earlier."]


def test_a_line_right_above_a_table_without_lines(tmp_path):
    d = Print()
    p = page(d, ["Boats:"], y=100)
    for r, row in enumerate((("Rowing boat", "20%"), ("Sailing boat", "33.3%"), ("Motor boat", "20%"), ("All others", "10%"))):
        for x, w in zip((90, 450), row):
            p.write((x, 112 + 12 * r), w, size=11)
    page(p, LINES, y=190)
    body = [("".join(t.text or "" for t in e.iter() if t.tag.endswith("}t")))[:11] for e in made(tmp_path, d)[1].element.body]
    assert body[0] == "Boats:" and body[1].startswith("Rowing boat")


def test_two_lines_in_the_middle_of_a_cell(tmp_path):
    from reportlab.pdfbase.pdfmetrics import stringWidth
    d = Print()
    p = page(d, ["Money"], size=18)
    grid(p, [["", "", ""], ["Boats", "120", "80"]], step=34)
    for x0, x1, year in ((260, 400, "31.12.2025"), (400, 535, "2024")):
        for i, w in enumerate((year, "EUR")):
            p.write(((x0 + x1 - stringWidth(w, "Helvetica-Bold", 11)) / 2, 213 + 13 * i), w, size=11, font="Helvetica-Bold")
    cells = made(tmp_path, d)[1].tables[0].rows[0].cells
    assert [[q.text for q in c.paragraphs] for c in cells[1:]] == [["31.12.2025", "EUR"], ["2024", "EUR"]]


def test_a_page_that_begins_lower(tmp_path):
    """Word leaves out the room above the first line of a page, so an empty line holds it."""
    d = Print()
    page(d, LINES, y=80)
    page(page(d, ["Prices"], size=20, y=140), LINES, y=170)
    doc = made(tmp_path, d)[1]
    empty = next(q for q in doc.paragraphs if "w:pageBreakBefore" in q._p.xml)
    assert empty.text == "" and empty.paragraph_format.line_spacing.pt == pytest.approx(140 - 0.8 * 20 * 1.15 - (80 - 0.8 * 11 * 1.15), abs=4)
