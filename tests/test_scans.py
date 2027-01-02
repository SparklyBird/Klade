"""Tables without lines, scans, photos, two files side by side, several files at once and saved styles. All names and numbers
are invented. Reading real scans needs the language files; set KLADE_TESSDATA to their folder to run those tests too."""
import hashlib
import io
import json
import os
import random
import shutil
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import openpyxl
import pytest
from docx import Document as Docx
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app import config, ocr, pdf as pdfs, styles
from app.check.compare import compare
from app.content import Block, Document
from app.convert import pieces
from app.convert.suit import Read
from app.readers import columns
from app.readers.pdf import _over_pages, read_pdf
from app.server import app
from app.util import UserError
from prints import Print

TESSDATA = os.getenv("KLADE_TESSDATA", "")
needs_ocr = pytest.mark.skipif(not TESSDATA, reason="KLADE_TESSDATA is not set")
SHEET = [["", "Note", "2025", "2024"], ["Boats", "1", "48 200", "52 900"], ["Other fixed assets", "", "6 350", "7 125"], ["Fixed assets", "", "54 550", "60 025"],
         ["Stock", "", "4 180", "3 960"], ["Trade debtors", "2", "12 740", "9 815"], ["Cash", "3", "31 220", "22 410"], ["Assets", "", "102 690", "96 210"]]


@pytest.fixture
def client():
    with TestClient(app, base_url="http://127.0.0.1", headers={"X-Klade": "1"}) as c:
        yield c


def pdf_page(path: Path, tables=(SHEET,), lines=False, prose=()):
    """Words at places, like an accounting program prints them."""
    c = canvas.Canvas(str(path), pagesize=A4)
    for rows in tables:
        c.setFont("Helvetica-Bold", 14)
        c.drawString(60, 780, "Balance sheet")
        c.setFont("Helvetica", 10)
        for r, row in enumerate(rows):
            y = 740 - r * 16
            c.drawString(60, y, row[0])
            c.drawString(300, y, row[1])
            c.drawRightString(420, y, row[2])
            c.drawRightString(520, y, row[3])
            if lines:
                c.line(56, y - 4, 524, y - 4)
        for i, text in enumerate(prose):
            c.drawString(60, 560 - i * 13, text)
        c.showPage()
    c.save()


def report(path: Path, year: int, sheet=SHEET, cash_note="Cash is money at the bank.", last=None):
    d = Docx()
    d.add_heading(f"Annual report {year}", 0)
    d.add_paragraph(f"This report is about the year {year}. It was signed on 31 March {year + 1}.")
    d.add_heading("Balance sheet", 1)
    t = d.add_table(len(sheet), 4)
    for r, row in enumerate(sheet):
        for c, text in enumerate(row):
            t.cell(r, c).text = {"2025": str(year), "2024": str(year - 1)}.get(text, text)
    for r, value in (last or {}).items():
        t.cell(r, 3).text = value
    d.add_heading("Notes", 1)
    d.add_paragraph(cash_note)
    d.add_paragraph("The company rents out boats on the lake.")
    d.save(path)


def read(path: Path) -> Read:
    return Read.of(pieces.read(path, path.suffix, path.parent))


def run(client, files, options, wait=60, **data):
    parts = [("source", (Path(files[0]).name, Path(files[0]).read_bytes()))] + [("others", (Path(f).name, Path(f).read_bytes())) for f in files[1:]]
    r = client.post("/api/jobs", files=parts, data={"options": json.dumps(options), **data})
    assert r.status_code == 200, r.text
    end = time.time() + wait
    while time.time() < end:
        job = client.get(f"/api/jobs/{r.json()['id']}").json()
        if job["status"] in ("done", "error") and job["preview"] != "working":
            return job
        time.sleep(0.1)
    raise AssertionError("the job did not finish")


# ── tables without lines ─────────────────────────────────────────────────────────────────────────
def test_a_table_set_with_white_space_is_a_table(tmp_path):
    pdf_page(tmp_path / "a.pdf")
    tables = [b for b in read_pdf(tmp_path / "a.pdf").blocks if b.kind == "table"]
    assert len(tables) == 1 and tables[0].rows[0] == ["", "Note", "2025", "2024"][:4]
    assert ["Trade debtors", "2", "12 740", "9 815"] in tables[0].rows and len(tables[0].rows) == len(SHEET)


def test_two_columns_of_text_are_no_table(tmp_path):
    c = canvas.Canvas(str(tmp_path / "b.pdf"), pagesize=A4)
    c.setFont("Helvetica", 9)
    words = "the boats go out every morning when the wind is low and the water is calm enough for new guests of the harbour".split()
    pick = random.Random(3)
    for r in range(30):
        for x in (60, 310):
            c.drawString(x, 760 - r * 12, " ".join(pick.choice(words) for _ in range(8)))
    c.save()
    assert not [b for b in read_pdf(tmp_path / "b.pdf").blocks if b.kind == "table"]


def test_a_foot_that_is_written_first_does_not_move_the_tables(tmp_path):
    """Excel writes the foot of a page before everything else. All tables of the page then stood before its text, and "Check for mistakes"
    compared every amount with the wrong note."""
    c = canvas.Canvas(str(tmp_path / "a.pdf"), pagesize=A4)
    for page in range(3):
        c.setFont("Helvetica", 9)
        c.drawString(60, 30, f"Harbour Tools, page {page + 1}")
        for n in range(3):
            top = 760 - 220 * n
            c.setFont("Helvetica-Bold", 14)
            c.drawString(60, top, f"{3 * page + n + 1}. Note about {['boats', 'ropes', 'oars'][n]}")
            c.setFont("Helvetica", 10)
            for r, row in enumerate([("", "2025", "2024"), (f"Kind {n}", "1 200", "900"), ("Others", "45", "50"), ("Total", "1 245", "950")]):
                for x, text in zip((60, 300, 420), row):
                    c.drawString(x, top - 30 - 16 * r, text)
        c.showPage()
    c.save()
    doc = read_pdf(tmp_path / "a.pdf")
    kinds_ = [b.kind for b in doc.blocks if b.kind in ("heading", "table")]
    assert kinds_ == ["heading", "table"] * 9, kinds_
    titles = [t.title for t in Read.of(pieces.read(tmp_path / "a.pdf", ".pdf", tmp_path, None)).tables]
    assert titles[:3] == ["1. Note about boats", "2. Note about ropes", "3. Note about oars"] and len(titles) == 9


def test_long_names_in_two_lines_stay_one_row():
    words = [(10, 10, 60, 18, "Costs"), (200, 10, 230, 18, "2025"), (10, 24, 110, 32, "Wages"), (200, 24, 230, 32, "100"), (10, 38, 150, 46, "Social security"),
             (200, 38, 230, 46, "20"), (10, 49, 120, 57, "contributions"), (10, 64, 60, 72, "Sum"), (200, 64, 230, 72, "120")]
    t = columns.find(words)[0]
    assert ["Social security contributions", "20"] in t.rows and len(t.rows) == 4


def test_the_title_of_the_next_table_ends_this_one():
    def table(y, name):
        return [(10, y, 60, y + 8, name), (200, y, 230, y + 8, "2025"), (10, y + 14, 60, y + 22, "Loans"), (200, y + 14, 230, y + 22, "10"),
                (10, y + 28, 60, y + 36, "Rent"), (200, y + 28, 230, y + 36, "20"), (10, y + 42, 60, y + 50, "Sum"), (200, y + 42, 230, y + 50, "30")]
    found = columns.find([*table(10, "Costs"), (10, 74, 80, 82, "9. Taxes"), *table(90, "Kind")])
    assert [len(t.rows) for t in found] == [4, 4]


def test_a_table_goes_on_after_the_page_break():
    head = ["", "2025", "2024"]
    first = Block("table", rows=[head, ["Loans", "10", "20"]], page=2)
    joined = _over_pages([first, Block("table", rows=[["Taxes", "3", "4"], ["Sum", "13", "24"]], page=3)])
    assert len(joined) == 1 and joined[0].rows[-1] == ["Sum", "13", "24"]
    first = Block("table", rows=[head, ["Loans", "10", "20"]], page=2)
    assert len(_over_pages([first, Block("table", rows=[head, ["Sum", "13", "24"]], page=3)])[0].rows) == 3          # the head stands there once
    first = Block("table", rows=[head, ["Loans", "10", "20"]], page=2)
    assert len(_over_pages([first, Block("table", rows=[["Staff", "Men", "Women"], ["Harbour", "3", "4"]], page=3)])) == 2


# ── scans ────────────────────────────────────────────────────────────────────────────────────────
def picture(rows=SHEET, turn=0.0, dark_head=True) -> Image.Image:
    im = Image.new("RGB", (1654, 2339), "white")
    d = ImageDraw.Draw(im)
    font = ImageFont.load_default(34)
    d.text((160, 180), "Balance sheet of the harbour", fill="black", font=ImageFont.load_default(48))
    for r, row in enumerate(rows):
        y = 320 + r * 62
        if r == 0 and dark_head:
            d.rectangle((150, y - 12, 1500, y + 50), fill=(30, 50, 90))
        for x, text, right in zip((160, 800, 1180, 1490), row, (False, False, True, True)):
            d.text((x - (d.textlength(text, font) if right else 0), y), text, fill="white" if r == 0 and dark_head else "black", font=font)
        d.line((150, y + 50, 1500, y + 50), fill="black", width=2)
    return im.rotate(turn, resample=Image.BICUBIC, fillcolor="white") if turn else im


def test_a_turned_page_is_put_straight():
    for angle in (-1.7, 0.6, 2.4):
        assert abs(ocr._askew(ocr._even(picture(turn=angle).convert("L"))) + angle) <= 0.2


def test_lines_of_a_table_are_found_and_taken_out():
    lines, clean = ocr._lines(ocr._even(picture(dark_head=False).convert("L")))
    flat = [x for x in lines if x[1] == x[3] and x[2] - x[0] > 1200]
    assert len(flat) == len(SHEET)
    assert np.asarray(clean)[366:374, 150:1500].min() > 200


def test_white_words_on_a_dark_head_become_dark_words():
    turned, bands = ocr._readable(picture().convert("L"))
    assert len(bands) == 1 and np.asarray(turned)[315, 700] > 200


def test_the_sheet_is_cut_out_of_a_photo():
    photo = Image.new("RGB", (2100, 2800), (70, 55, 40))
    photo.paste(picture(), (230, 240))
    cut = ocr._paper(photo)
    assert abs(cut.width - 1654) < 50 and abs(cut.height - 2339) < 60
    plain = picture()
    assert ocr._paper(plain) is plain


def test_which_language():
    assert ocr._languages("Pārskata gada peļņa vai zaudējumi " * 20) == "lav"
    assert ocr._languages("Прибыль отчётного года " * 20) == "rus+eng"
    assert ocr._languages("Profit of the year " * 20) == "eng"
    assert ocr._languages("short") == ocr.ALL


def test_a_scan_asks_for_the_language_files_first(client, tmp_path):
    assert not ocr.ready()
    picture().save(tmp_path / "scan.png")
    job = run(client, [tmp_path / "scan.png"], {"mode": "convert", "output": "xlsx"})
    assert job["status"] == "error" and job["need"] == "ocr"
    assert client.get("/api/ocr").json()["ready"] is False


def test_a_pdf_with_text_is_no_scan(tmp_path):
    pdf_page(tmp_path / "a.pdf")
    assert not ocr.is_scan(tmp_path / "a.pdf", ".pdf")
    scan = Print()
    data = io.BytesIO()
    picture().save(data, "JPEG")
    scan.page().picture((0, 0, 595, 842), data.getvalue())
    scan.save(tmp_path / "s.pdf")
    assert ocr.is_scan(tmp_path / "s.pdf", ".pdf")


def test_a_broken_download_is_not_used(monkeypatch):
    class Answer:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def raise_for_status(self): pass
        def iter_bytes(self, n): yield b"something else"
    monkeypatch.setattr(ocr.httpx, "stream", lambda *a, **k: Answer())
    monkeypatch.setattr(ocr.time, "sleep", lambda s: None)
    with pytest.raises(Exception, match="not complete"):
        ocr.download()
    assert not ocr.ready() and not list(ocr.folder().glob("*"))


@pytest.mark.parametrize("answers, tries, works", [([503, 503, 200], 3, True), ([200], 1, True), ([503] * 9, 4, False), ([404] * 9, 1, False), (["offline"] * 9, 1, False), (["cut", 200], 2, True)])
def test_a_busy_server_is_asked_again(monkeypatch, tmp_path, answers, tries, works):
    asked, data = [], b"language" * 1000

    @contextmanager
    def stream(method, url, **k):
        what = answers[len(asked)]
        asked.append(url)
        if what == "offline":
            raise ocr.httpx.ConnectError("no internet")
        yield ocr.httpx.Response(200 if what == "cut" else what, content=data[:50] if what == "cut" else data, request=ocr.httpx.Request(method, url))
    monkeypatch.setattr(ocr.httpx, "stream", stream)
    monkeypatch.setattr(ocr.time, "sleep", lambda s: None)
    monkeypatch.setattr(ocr, "folder", lambda: tmp_path / "t")
    monkeypatch.setattr(ocr, "FILES", {"eng": (hashlib.sha256(data).hexdigest(), len(data))})
    shares = []
    if works:
        ocr.download(shares.append)
        assert ocr.ready() and shares[-1] == 1
    else:
        with pytest.raises(UserError, match="The download did not work"):
            ocr.download()
        assert not list((tmp_path / "t").glob("*"))
    assert len(asked) == tries


@pytest.fixture
def languages():
    shutil.copytree(TESSDATA, ocr.folder(), dirs_exist_ok=True)
    yield
    shutil.rmtree(ocr.folder())


@needs_ocr
def test_a_scan_becomes_a_workbook_and_can_be_checked(client, languages, tmp_path):
    wrong = [list(r) for r in SHEET]
    wrong[3][2] = "54 650"
    picture(wrong, turn=0.8).save(tmp_path / "scan.png")
    job = run(client, [tmp_path / "scan.png"], {"mode": "convert", "output": "xlsx"}, 120)
    assert job["status"] == "done", job["error"]
    assert job["scan"] and "compare the numbers" in job["warnings"][0]
    book = openpyxl.load_workbook(io.BytesIO(client.get(f"/api/jobs/{job['id']}/download").content))
    values = [[c.value for c in r if c.value is not None] for r in book.active.iter_rows()]
    assert ["Trade debtors", 2, 12740, 9815] in values
    pdf = run(client, [tmp_path / "scan.png"], {"mode": "convert", "output": "pdf"}, 120)
    with pdfs.open(client.get(f"/api/jobs/{pdf['id']}/download").content) as d:
        assert "debtors" in d[0].text() and d[0].pictures()          # it looks as before and can be searched


@needs_ocr
def test_photos_are_the_pages_of_one_document(client, languages, tmp_path):
    picture().save(tmp_path / "page 1.jpg")
    picture().rotate(90, expand=True).save(tmp_path / "page 2.jpg")         # held sideways
    job = run(client, [tmp_path / "page 1.jpg", tmp_path / "page 2.jpg"], {"mode": "check", "joined": True}, 180)
    assert job["status"] == "done" and job["slides"] == 2, job["error"]


def landscape(seed=3) -> Image.Image:
    """Hills, a sun and a few trees: a picture without a word"""
    rnd, im = random.Random(seed), Image.new("RGB", (1400, 900), "#9fc4e8")
    d = ImageDraw.Draw(im)
    d.ellipse((1050, 80, 1210, 240), fill="#f6d365")
    for color, high in (("#7a9e7e", 480), ("#4f7a5b", 600), ("#2f5240", 740)):
        d.polygon([(0, 900), *((x, high + rnd.randint(-90, 90)) for x in range(0, 1500, 100)), (1400, 900)], fill=color)
    for _ in range(14):
        x, y, h = rnd.randint(40, 1360), rnd.randint(560, 860), rnd.randint(40, 130)
        d.line((x, y, x, y - h), fill="#3b2a1e", width=7)
        d.ellipse((x - h // 3, y - h - h // 2, x + h // 3, y - h // 3), fill="#27452f")
    return im


def test_signs_without_sense_are_no_text():
    for text, good in (("AJ \u043e \u041c wv | \u0418 A \\ a N = 7 \u0438 014 A", False), ("", False), ("| - _ . 7", False), ("Room 12", True), ("STOP", True), ("Kop\u0101 12,40 EUR", True), ("x " * 90 + "Harbour tools were sold to eleven customers this morning", True)):
        assert ocr._has_text(text) == good, text


@needs_ocr
def test_a_picture_without_text(client, languages, tmp_path):
    landscape().save(tmp_path / "hills.jpg")
    report(tmp_path / "Report.docx", 2025)
    for options in ({"mode": "convert", "output": "xlsx"}, {"mode": "dates"}, {"mode": "invoices"}, {"mode": "check"}):
        job = run(client, [tmp_path / "hills.jpg"], options, 120)
        assert (job["status"], job["error"]) == ("error", "Klade found no text in this picture."), options
    job = run(client, [tmp_path / "hills.jpg"], {"mode": "convert", "output": "pdf"}, 120)           # a picture as PDF is still useful
    assert job["status"] == "done" and not job["warnings"], job["error"]
    with pdfs.open(client.get(f"/api/jobs/{job['id']}/download").content) as d:
        assert len(d) == 1 and d[0].pictures() and not d[0].text().strip()
    job = run(client, [tmp_path / "hills.jpg", tmp_path / "Report.docx"], {"mode": "dates"}, 120)    # the other file is used
    assert job["status"] == "done" and job["source"] == "Report.docx" and not job["others"] and "Left out: hills.jpg: Klade found no text in this picture." in job["warnings"], job["error"]
    job = run(client, [tmp_path / "Report.docx", tmp_path / "hills.jpg"], {"mode": "match"}, 120)
    assert job["error"] == "hills.jpg: Klade found no text in this picture."


@needs_ocr
def test_a_photo_of_a_list_is_matched(client, languages, tmp_path):
    """The door was open for photos, and then the server did not take them."""
    picture().save(tmp_path / "photo.jpg")
    other = [list(r) for r in SHEET]
    other[4][2:] = ["4 280", "3 860"]
    report(tmp_path / "Report.docx", 2025, other)
    job = run(client, [tmp_path / "photo.jpg", tmp_path / "Report.docx"], {"mode": "match"}, 180)
    assert job["status"] == "done", job["error"]
    assert job["helper"]["count"]["other"] == 1, job["helper"]["count"]


# ── two files side by side ───────────────────────────────────────────────────────────────────────
def test_last_years_numbers_are_checked_against_last_years_report(tmp_path):
    before = [[r[0], r[1], r[3], "1 000"] for r in SHEET]
    before[0] = SHEET[0]
    report(tmp_path / "2024.docx", 2024, before)
    report(tmp_path / "2025.docx", 2025, last={5: "9 851"}, cash_note="Cash is money at the bank and in the till.")
    made = compare(read(tmp_path / "2024.docx"), read(tmp_path / "2025.docx"))
    assert made.years == (2024, 2025)
    assert [(f.quote, "9\u00a0815" in f.detail, "9\u00a0851" in f.detail) for f in made.findings if f.level == "wrong"] == [("Trade debtors", True, True)]
    assert {"row": "Boats", "a": "52\u00a0900", "b": "48\u00a0200"}.items() <= next(n for n in made.numbers if n["row"] == "Boats").items()
    assert [t["kind"] for t in made.texts] == ["changed"]                   # the years in sentences are no change

def test_a_sentence_nobody_updated(tmp_path):
    report(tmp_path / "a.docx", 2024, cash_note="The bank confirmed the amounts on 31 December 2024.")
    report(tmp_path / "b.docx", 2025, cash_note="The bank confirmed the amounts on 31 December 2024.")
    made = compare(read(tmp_path / "a.docx"), read(tmp_path / "b.docx"))
    assert [f.kind for f in made.findings if f.level == "look"] == ["old_year"]


def test_a_draft_and_the_final_report(client, tmp_path):
    changed = [list(r) for r in SHEET]
    changed[6][2] = "31 202"
    report(tmp_path / "draft.docx", 2025, changed, cash_note="Cash is money at the bank and in the till.")
    report(tmp_path / "final.docx", 2025)
    job = run(client, [tmp_path / "draft.docx", tmp_path / "final.docx"], {"mode": "compare"})
    audit = job["audit"]
    assert job["status"] == "done" and audit["names"] == ["draft.docx", "final.docx"] and audit["years"] == []
    assert [(n["row"], n["column"], n["a"], n["b"]) for n in audit["numbers"]] == [("Cash", "2025", "31\u00a0202", "31\u00a0220")]
    assert "".join(t for t, changed in audit["texts"][0]["parts"][0] if changed).strip() == "bank and in the till."
    book = openpyxl.load_workbook(io.BytesIO(client.get(f"/api/jobs/{job['id']}/download").content))
    assert book.sheetnames == ["Numbers", "Text"] and book["Numbers"]["F2"].value == "=E2-D2"
    turned = run(client, [tmp_path / "draft.docx", tmp_path / "final.docx"], {"mode": "compare", "swap": True})
    assert turned["audit"]["names"] == ["final.docx", "draft.docx"]


def test_the_older_year_comes_first_whatever_was_dropped_first(client, tmp_path):
    report(tmp_path / "new.docx", 2025)
    report(tmp_path / "old.docx", 2024)
    job = run(client, [tmp_path / "new.docx", tmp_path / "old.docx"], {"mode": "compare"})
    assert job["audit"]["names"] == ["old.docx", "new.docx"] and job["audit"]["years"] == [2024, 2025]


def test_same_files_have_no_differences(tmp_path):
    report(tmp_path / "a.docx", 2025)
    made = compare(read(tmp_path / "a.docx"), read(tmp_path / "a.docx"))
    assert not made.findings and not made.numbers and not made.texts and made.counts["numbers"] >= 14


def test_compare_needs_two_files(client, tmp_path):
    report(tmp_path / "a.docx", 2025)
    r = client.post("/api/jobs", files=[("source", ("a.docx", (tmp_path / "a.docx").read_bytes()))], data={"options": '{"mode": "compare"}'})
    assert r.status_code == 422


# ── several files ────────────────────────────────────────────────────────────────────────────────
def test_several_reports_become_one_document():
    a = Document("Report A", [Block("heading", "Report A"), Block("paragraph", "Sales grew.", page=3)], "pdf", 4)
    b = Document("Report B", [Block("paragraph", "Sales fell.")], "docx", warnings=["No pages"])
    doc = Document.together([("a.pdf", a), ("b.docx", b)])
    assert [x.text for x in doc.blocks] == ["Report A", "Sales grew.", "Report B", "Sales fell."]
    assert doc.place(doc.blocks[1].page) == {"page": 3, "file": "a.pdf"} and doc.place(doc.blocks[3].page) == {"page": None, "file": "b.docx"}
    assert doc.place(None) == {"page": None} and doc.warnings == ["b.docx: No pages"]


def test_save_all(client, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr("app.server.show", lambda path, folder: shown.append(path))
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "out")
    report(tmp_path / "a.docx", 2025)
    pdf_page(tmp_path / "a.pdf")
    ids = [run(client, [tmp_path / n], {"mode": "convert", "output": "xlsx"})["id"] for n in ("a.docx", "a.pdf")]
    r = client.post("/api/save-all", json={"ids": ids}).json()
    assert r["files"] == 2 and sorted(p.name for p in Path(r["path"]).iterdir()) == ["a-2.xlsx", "a.xlsx"] and shown == [Path(r["path"])]


# ── saved styles ─────────────────────────────────────────────────────────────────────────────────
def test_a_look_is_kept_and_used_again(client, tmp_path):
    report(tmp_path / "a.docx", 2025)
    job = run(client, [tmp_path / "a.docx"], {"mode": "convert", "output": "xlsx", "sheet": {"look": "forest"}})
    from app.jobs import manager
    now = manager.get(job["id"])
    manager._change(now, now.suit.with_changes(font="Georgia"))             # what the chat does
    kept = client.post("/api/styles", data={"name": " Mine ", "kind": "sheets", "options": '{"look": "forest", "layout": "one"}', "job_id": job["id"]}).json()
    assert kept["name"] == "Mine" and kept["changes"] == {"font": "Georgia"} and kept["colors"][0] == "#1E6B45"
    again = run(client, [tmp_path / "a.docx"], {"mode": "convert", "output": "xlsx", "sheet": {"look": "forest", "saved": kept["id"]}})
    book = openpyxl.load_workbook(io.BytesIO(client.get(f"/api/jobs/{again['id']}/download").content))
    assert {c.font.name for r in book.active.iter_rows() for c in r if c.value} == {"Georgia"}
    assert client.post("/api/styles", data={"name": "mine", "kind": "sheets", "options": '{"look": "ocean"}'}).status_code == 200
    assert [s["options"]["look"] for s in client.get("/api/styles").json()] == ["ocean"]                                            # the same name is replaced
    client.delete(f"/api/styles/{styles.listed()[0]['id']}")
    assert client.get("/api/styles").json() == []


def test_a_style_with_an_example_brings_the_file_back(client):
    book, data = openpyxl.Workbook(), io.BytesIO()
    for row in (["Name", "Price"], ["Boat", 5], ["Oar", 2]):
        book.active.append(row)
    book.save(data)
    kept = client.post("/api/styles", data={"name": "Book", "kind": "sheets"}, files={"style": ("Mine.xlsx", data.getvalue())}).json()
    assert kept["example"] == "Mine.xlsx" and client.get(f"/api/styles/{kept['id']}/example").content == data.getvalue()
    assert client.get("/api/styles/../example").status_code == 404 and client.delete("/api/styles/nothing").json() == {"deleted": False}
    client.delete(f"/api/styles/{kept['id']}")
