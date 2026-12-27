"""app/pdf.py and the tables of printed pages: turned pages, forms, notes, links, many jobs at once, and heads without lines."""
import io
import random
import re
import threading
from pathlib import Path

import pytest
from PIL import Image
from reportlab.pdfgen import canvas

from app import pdf
from app.helpers import hide
from app.readers.pdf import read_pdf
from app.util import UserError
from prints import Print, find

ROOT = Path(__file__).resolve().parents[1]


def drawn(draw) -> bytes:
    out = io.BytesIO()
    p = canvas.Canvas(out, pagesize=(595, 842))
    draw(p)
    p.save()
    return out.getvalue()


def tables(path) -> list:
    return [b.rows for b in read_pdf(path).blocks if b.kind == "table"]


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_places_on_turned_pages(angle):
    def draw(p):
        p.setFont("Helvetica", 12)
        p.drawString(100, 700, "Harbour")
        p.line(90, 650, 300, 650)
    with pdf.open(drawn(draw)) as straight:
        straight[0].turn_by(angle)
        data = straight.data()
    with pdf.open(data) as doc:
        page = doc[0]
        assert (page.rect.width > page.rect.height) == (angle in (90, 270)) and page.turn * 90 == angle
        x0, y0, x1, y1, text, *_ = page.words()[0]
        assert text == "Harbour"
        ink = page.draw(dpi=72).convert("L").point(lambda v: 255 * (v < 128)).crop((x0 - 2, y0 - 2, x1 + 2, y1 + 2)).getbbox()
        assert ink and ink[2] - ink[0] > 0.5 * (x1 - x0)                    # the letters are where the words say
        down, across = page.lines()
        assert (len(down), len(across)) == ((0, 1) if angle in (0, 180) else (1, 0))


def test_a_number_stands_upright_on_a_turned_page():
    paper = Print()
    paper.page().write((60, 80), "Page")
    with pdf.open(paper.data()) as doc:
        doc[0].turn_by(90)
        doc[0].write(400, 570, "7", 10)
        with pdf.open(doc.data()) as made:
            box = find(made[0], "7")
            assert made[0].turn == 1 and abs(box.x0 - 400) < 1 and box.height > box.width and made[0].blocks()[-1][0].letters[0].font[3] == 0


def test_pages_are_copied_moved_and_joined():
    paper = Print()
    for i in range(3):
        paper.page().write((60, 80), f"Page{i}")
    with pdf.open(paper.data()) as doc, pdf.Pdf() as made:
        made.add(doc, [2, 0, 0])
        with pdf.open(made.data()) as again:
            assert [p.text().strip() for p in again] == ["Page2", "Page0", "Page0"]


def test_a_picture_with_words_behind_it():
    words = [(60, 80, 130, 95, "Rēķins"), (140, 80, 190, 95, "Счёт"), (60, 110, 200, 122, "1 240,00")]
    for mode in ("RGB", "L"):
        for sharp in (False, True):
            with pdf.open(pdf.sheet(Image.new(mode, (300, 420), "white"), pdf.A4, words=words, sharp=sharp)) as doc:
                assert doc[0].text().split() == ["Rēķins", "Счёт", "1", "240,00"] and [p[1:] for p in doc[0].pictures()] == [(300, 420)]
                box = find(doc[0], "Счёт")
                assert max(abs(a - b) for a, b in zip(box, words[1])) < 0.6
                assert doc[0].draw(dpi=40).convert("L").getextrema()[0] > 240           # nobody sees them


def test_many_at_once():
    paper, wrong = Print(), []
    for i in range(6):
        paper.page().write((60, 80), f"Number {i}\n" + "words " * 40)
    data = paper.data()

    def work(k):
        try:
            for _ in range(12):
                with pdf.open(data) as doc, pdf.Pdf() as made:
                    made.add(doc, [k % 6])
                    assert f"Number {k % 6}" in made[0].text() and doc[k % 6].draw(dpi=30).width > 100
        except Exception as e:  # noqa: BLE001
            wrong.append(repr(e))
    threads = [threading.Thread(target=work, args=(k,)) for k in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not wrong


def test_what_was_typed_into_a_form_is_read():
    data = drawn(lambda p: (p.drawString(72, 700, "Name"), p.acroForm.textfield(name="n", x=72, y=600, width=200, height=20, value="Blue Harbour")))
    with pdf.open(data) as doc:
        assert "Blue Harbour" in doc[0].text() and doc[0].draw(dpi=72).convert("L").crop((74, 224, 200, 240)).getextrema()[0] < 90


# ── hiding ───────────────────────────────────────────────────────────────────────────────────────
def test_nothing_private_stays_in_forms_notes_links_or_properties(tmp_path):
    def draw(p):
        p.setTitle("Anna Miller"), p.setAuthor("Anna Miller")
        p.setFont("Helvetica", 11)
        p.drawString(72, 760, "Director Anna Miller signs, Peter Cook reads.")
        p.acroForm.textfield(name="n", x=72, y=600, width=200, height=20, value="Anna Miller")
        p.bookmarkPage("a"), p.addOutlineEntry("Anna Miller", "a")
        p.showPage()
        p.drawString(72, 760, "A page without names.")
        p.linkURL("mailto:anna@example.com", (72, 740, 200, 755)), p.linkURL("https://example.org/", (72, 700, 200, 715))
        p.showPage()
        p.drawString(72, 760, "A page with a note.")
        p.textAnnotation("Ask Anna Miller", (300, 700, 330, 730))
        p.showPage()
    (source := tmp_path / "a.pdf").write_bytes(drawn(draw))
    cover = hide._Cover([{"text": "Anna Miller", "kind": "person", "off": False}], "bars", "en")
    places, pictures = hide._pdf(source, cover, out := tmp_path / "b.pdf")
    raw = out.read_bytes()
    assert b"Miller" not in raw and b"anna@" not in raw and "Miller".encode("utf-16-be").hex().encode() not in raw
    assert len(places["Anna Miller"]) == 2 and pictures == 0 and hide._left(out, "pdf", cover) == []
    with pdf.open(out) as doc:
        assert [len(p.pictures()) for p in doc] == [1, 0, 0]                # only the page with a name became a picture
        assert " ".join(doc[0].text().split()) == "Director signs, Peter Cook reads." and "without names" in doc[1].text()
        assert [address for _, address, _ in doc[1].extras()] == ["https://example.org/"] and not doc[2].extras()
        box = places["Anna Miller"][-1][1]
        dark = doc[0].draw(dpi=72).convert("L").crop([round(v) for v in (box[0] * 5.95 + 6, box[1] * 8.42 + 5, (box[0] + box[2]) * 5.95 - 6, (box[1] + box[3]) * 8.42 - 5)])
        assert dark.getextrema()[1] < 30


# ── tables ───────────────────────────────────────────────────────────────────────────────────────
ROWS = [["Income", "12", "3 120", "2 840"], ["Costs", "13", "(2 610)", "(2 455)"], ["Result", "", "510", "385"]]


def statement(path, down=False, head_lines=False, color=False):
    sheet = (paper := Print()).page()
    if color:
        sheet.box((60, 96, 520, 120), fill=(0.9, 0.93, 0.96))
    for x, text in zip((66, 250, 340, 440), ("Name", "Note", "2025", "2024")):
        sheet.write((x, 112), text, 10)
    for r, row in enumerate(ROWS):
        for x, text in zip((66, 250, 340, 440), row):
            sheet.write((x, 136 + 24 * r), text, 10)
    for y in ([96] if head_lines else []) + [120, 144, 168, 192]:
        sheet.line((60, y), (520, y))
    if down:
        for x in (60, 240, 330, 430, 520):
            sheet.line((x, 96 if head_lines else 120), (x, 192))
    paper.save(path)


@pytest.mark.parametrize("look", [{"down": True, "head_lines": True}, {"down": True}, {}, {"color": True}, {"head_lines": True}])
def test_the_head_belongs_to_the_table(look, tmp_path):
    statement(tmp_path / "a.pdf", **look)
    assert tables(tmp_path / "a.pdf") == [[["Name", "Note", "2025", "2024"], *ROWS]]


def test_a_name_in_two_lines_with_its_numbers_in_the_middle(tmp_path):
    sheet = (paper := Print()).page()
    for y, row in ((112, ["Name", "2025", "2024"]), (136, ["Sales", "3 120", "2 840"]), (190, ["Result", "510", "385"])):
        for x, text in zip((66, 340, 440), row):
            sheet.write((x, y), text, 10)
    sheet.write((66, 157), "Costs of goods and of all", 10), sheet.write((66, 168), "services that were bought", 10)
    sheet.write((340, 162.5), "(2 610)", 10), sheet.write((440, 162.5), "(2 455)", 10)
    for y in (96, 120, 144, 174, 198):
        sheet.line((60, y), (520, y))
    paper.save(tmp_path / "a.pdf")
    assert tables(tmp_path / "a.pdf")[0][2] == ["Costs of goods and of all services that were bought", "(2 610)", "(2 455)"]


def test_bars_of_a_chart_and_two_columns_of_text_are_no_table(tmp_path):
    sheet = (paper := Print()).page()
    for i, high in enumerate((40, 90, 60, 120)):
        sheet.box((100 + 60 * i, 400 - high, 140 + 60 * i, 400), fill=(0.2, 0.4, 0.7))
        sheet.write((110 + 60 * i, 395 - high), str(high), 8)
    for y in (280, 320, 360, 400):
        sheet.line((90, y), (340, y))
    left = ["The harbour was open", "for the whole year and", "many boats came from", "the other side of the", "sea to stay overnight"]
    right = ["In winter the piers", "were repaired, and the", "work took longer than", "anybody had thought", "when it was planned"]
    for i, (a, b) in enumerate(zip(left, right)):
        sheet.write((60, 500 + 13 * i), a, 10), sheet.write((320, 500 + 13 * i), b, 10)
    paper.save(tmp_path / "a.pdf")
    assert tables(tmp_path / "a.pdf") == []


def test_names_on_the_left_and_what_they_are_on_the_right(tmp_path):
    sheet = (paper := Print()).page()
    rows = [["Company", "Blue Harbour Ltd"], ["Address", "Pier street, Northport"], ["Director", "Anna Miller"], ["Auditor", "Peter Cook"]]
    for i, row in enumerate(rows):
        sheet.write((60, 100 + 18 * i), row[0], 10), sheet.write((220, 100 + 18 * i), row[1], 10)
    paper.save(tmp_path / "a.pdf")
    assert tables(tmp_path / "a.pdf") == [rows]


# ── the license ──────────────────────────────────────────────────────────────────────────────────
def test_nothing_in_the_code_asks_for_the_same_license():
    """Klade is not for companies. A library under the (A)GPL would not allow that rule."""
    names = {re.split(r"[^\w-]", line)[0].lower() for line in (ROOT / "requirements.txt").read_text("utf-8").splitlines() if line and line[0] != "#"}
    assert not names & {"pymupdf", "pymupdf4llm", "ghostscript", "pyqt5", "pyqt6"}
    for file in [*ROOT.glob("app/**/*.py"), *(f for f in ROOT.glob("tests/*.py") if f.name != "test_pdf.py")]:
        assert not re.search(r"\b(?:pymupdf|fitz)\b", file.read_text("utf-8"), re.I), file
    for part in ("Bricolage", "Source Serif", "React", "JSZip", "LGPL", "PDFium", "Tesseract"):
        assert part in (ROOT / "THIRD_PARTY_NOTICES.md").read_text("utf-8")


def test_damaged_files_end_in_a_message_and_not_in_a_crash(tmp_path):
    statement(tmp_path / "a.pdf", down=True)
    whole, pick = (tmp_path / "a.pdf").read_bytes(), random.Random(7)
    for _ in range(80):
        data = bytearray(whole)
        for _ in range(pick.choice([1, 5, 40, 300])):
            data[pick.randrange(len(data))] = pick.randrange(256)
        (tmp_path / "b.pdf").write_bytes(data if pick.random() < 0.7 else data[:pick.randrange(len(data))])
        try:
            read_pdf(tmp_path / "b.pdf")
        except UserError:
            pass
