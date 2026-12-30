"""The same change in many files. Only the words may change, everything else has to stay as it was."""
import io
import re
import zipfile

import openpyxl
import pytest
from docx import Document as Docx
from docx.shared import RGBColor
from openpyxl.chart import BarChart, Reference
from openpyxl.worksheet.table import Table
from pptx import Presentation
from test_helpers import act, client, got, run, send, wait, with_model, word  # noqa: F401 - client is a fixture

from app.helpers import swap


def data(x) -> bytes:
    x.save(out := io.BytesIO())
    return out.getvalue()


def contract() -> bytes:
    d = Docx()
    p = d.add_paragraph("Adrese: ")
    p.add_run("Jūras ").bold = True
    p.add_run("iela 1").font.color.rgb = RGBColor(200, 0, 0)
    p.add_run(", Rīga. Birojs atrodas Jūras ielā 1.")
    d.add_table(1, 1).cell(0, 0).text = "JŪRAS IELA 1"
    d.sections[0].footer.paragraphs[0].text = "Jūras iela 1, 2025"
    return data(d)


def book() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Gads 2025"
    for row in (["Gads 2025", "Summa"], ["Jūras iela 1", 2025], ["Jūras iela 11", 40]):
        ws.append(row)
    ws["D1"], ws["D2"] = "=SUM(B2:B3)", "='Gads 2025'!B2"
    ws.add_table(Table(displayName="T1", ref="A1:B3"))
    ws.oddFooter.center.text = "Jūras iela 1"
    chart = BarChart()
    chart.title = "Pārdots 2025"
    chart.add_data(Reference(ws, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    ws.add_chart(chart, "F2")
    return data(wb)


def deck() -> bytes:
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text, s.placeholders[1].text = "Jūras iela 1", "Plāns 2025"
    s.notes_slide.notes_text_frame.text = "Teikt: Jūras iela 1"
    return data(p)


@pytest.mark.parametrize("text, pairs", [("Old street 1 -> New street 5", [("Old street 1", "New street 5")]), ("2025→2026; A => B", [("2025", "2026"), ("A", "B")]), ('change "Anna Miller" to "Anna Smith"', [("Anna Miller", "Anna Smith")]), ("nomaini „Zilais” uz „Baltais”", [("Zilais", "Baltais")]),
                                         ("замени «Старая» на «Новая»", [("Старая", "Новая")]), ("Nomaini 2025 -> 2026", [("2025", "2026")]), ("nothing to see", []), ("same -> same", []), ("", [])])
def test_what_somebody_wants(text, pairs):
    assert [(p["old"], p["new"]) for p in swap.pairs_in(text)] == pairs


def spots(text, *pairs, whole=True, case=False):
    return [(text[a:b], akin) for a, b, _, akin in swap._spots(text, swap._finders({"pairs": [{"old": x, "new": "NEW"} for x in pairs], "whole": whole, "case": case}))]


def test_what_is_found():
    assert spots("Jūras iela 1 un Jūras iela 11, JŪRAS  IELA 1", "Jūras iela 1") == [("Jūras iela 1", False), ("JŪRAS  IELA 1", False)]
    assert spots("Jūras iela 11", "Jūras iela 1", whole=False) == [("Jūras iela 1", False)]
    assert spots("Birojs Jūras ielā 1", "Jūras iela 1") == [("Jūras ielā 1", True)] and spots("Zilajam Vilnim", "Zilais Vilnis") == [("Zilajam Vilnim", True)]
    assert spots("the art of it", "art") == [("art", False)] and spots("party artist", "art") == []                 # too short for other endings
    assert spots("SIA Bāka", "sia bāka", case=True) == [] and spots("New Harbour Street, Harbour", "Harbour", "Harbour Street") == [("Harbour Street", False), ("Harbour", False)]


def test_everything_else_stays(client):
    s = run(client, "swap", [("Līgums 2025.docx", contract()), ("Tabula.xlsx", book()), ("Slaidi.pptx", deck()), ("saraksts.csv", 'A;"Jūras iela 1"\r\nB;2025\r\n'.encode("cp1257"))], request="Jūras iela 1 -> Brīvības iela 25 & 27\n2025 -> 2026")
    h = s["helper"]
    assert h["changed"] == 4 and not h["failed"] and not s["stats"].get("ai_used")
    z = zipfile.ZipFile(io.BytesIO(got(client, s)))
    assert sorted(z.namelist()) == ["Līgums 2026.docx", "Slaidi.pptx", "Tabula.xlsx", "saraksts.csv"]
    d = Docx(io.BytesIO(z.read("Līgums 2026.docx")))
    p = d.paragraphs[0]
    assert p.text == "Adrese: Brīvības iela 25 & 27, Rīga. Birojs atrodas Jūras ielā 1." and next(r for r in p.runs if "Brīv" in r.text).bold
    assert d.tables[0].cell(0, 0).text == "BRĪVĪBAS IELA 25 & 27" and d.sections[0].footer.paragraphs[0].text == "Brīvības iela 25 & 27, 2026"
    old, new = openpyxl.load_workbook(io.BytesIO(book())), openpyxl.load_workbook(io.BytesIO(z.read("Tabula.xlsx")))
    ws = new.active
    assert ws.title == "Gads 2025" and [[c.value for c in r] for r in ws["A1:B3"]] == [["Gads 2026", "Summa"], ["Brīvības iela 25 & 27", 2025], ["Jūras iela 11", 40]] and (ws["D1"].value, ws["D2"].value) == ("=SUM(B2:B3)", "='Gads 2025'!B2")
    assert ws.tables["T1"].tableColumns[0].name == "Gads 2026" and len(ws._charts) == len(old.active._charts) == 1          # otherwise Excel wants to repair the file
    raw = zipfile.ZipFile(io.BytesIO(z.read("Tabula.xlsx")))
    assert "&amp;CBrīvības iela 25 &amp;&amp; 27" in raw.read("xl/worksheets/sheet1.xml").decode() and "Pārdots 2026" in raw.read("xl/charts/chart1.xml").decode()
    slide = Presentation(io.BytesIO(z.read("Slaidi.pptx"))).slides[0]
    assert (slide.shapes.title.text, slide.placeholders[1].text, slide.notes_slide.notes_text_frame.text) == ("Brīvības iela 25 & 27", "Plāns 2026", "Teikt: Brīvības iela 25 & 27")
    assert z.read("saraksts.csv") == 'A;"Brīvības iela 25 & 27"\r\nB;2026\r\n'.encode("cp1257")
    changes = openpyxl.load_workbook(io.BytesIO(got(client, s, "xlsx"))).active
    assert changes.max_row == h["all"] - h["akin"] + 1


def test_a_number_can_be_an_amount(client):
    s = run(client, "swap", [("Tabula.xlsx", book())], request="2025 -> 2026")
    cell = next(r for r in s["helper"]["rows"] if r["number"])
    assert cell["off"] and s["helper"]["count"] == 2
    s = act(client, s, do="off", key=cell["key"])
    assert openpyxl.load_workbook(io.BytesIO(got(client, s))).active["B2"].value == 2026
    s = act(client, s, do="new", n=0, text="next year")
    assert not any(r["number"] for r in s["helper"]["rows"])                # words cannot stand in a cell with a number


def test_places_and_endings(client):
    s = run(client, "swap", [("a.docx", contract())])
    assert not s["helper"]["ready"] and s["result"] is None
    s = act(client, act(client, s, do="old", n=0, text="Jūras iela 1"), do="new", n=0, text="Brīvības iela 25")
    rows = s["helper"]["rows"]
    akin = next(r for r in rows if r["akin"])
    assert [r["off"] for r in rows] == [False, False, False, True] and s["helper"]["count"] == 3
    s = act(client, s, do="text", key=akin["key"], text="Brīvības ielā 25")
    assert "atrodas Brīvības ielā 25." in Docx(io.BytesIO(got(client, s))).paragraphs[0].text
    s = act(client, s, do="off", key=rows[0]["key"])
    assert Docx(io.BytesIO(got(client, s))).paragraphs[0].text.startswith("Adrese: Jūras iela 1, Rīga. Birojs atrodas Brīvības ielā 25.")
    s = act(client, act(client, s, do="add"), do="drop", n=1)
    assert len(s["helper"]["pairs"]) == 1


def test_links_follow_their_words(client):
    d = Docx()
    p = d.add_paragraph("Raksti: ")
    for text, target in (("info@veca.lv", "mailto:info@veca.lv?subject=2025"), (" the page of 2025", "https://other.example/2025/list")):
        link = p._p.makeelement("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}hyperlink", {"{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id": d.part.relate_to(target, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)})
        r = p.add_run(text)
        link.append(r._r)
        p._p.append(link)
    wb = openpyxl.Workbook()
    wb.active["A1"], wb.active["A2"] = "info@veca.lv", "list"
    wb.active["A1"].hyperlink = "mailto:info@veca.lv"
    wb.active["A2"].hyperlink = "https://other.example/2025"
    s = run(client, "swap", [("a.docx", data(d)), ("b.xlsx", data(wb))], request="info@veca.lv -> birojs@jauna.lv; 2025 -> 2026")
    z = zipfile.ZipFile(io.BytesIO(got(client, s)))
    new = Docx(io.BytesIO(z.read("a.docx")))
    assert new.paragraphs[0].text == "Raksti: birojs@jauna.lv the page of 2026"
    assert sorted(r._target for r in new.part.rels.values() if r.is_external) == ["https://other.example/2025/list", "mailto:birojs@jauna.lv?subject=2025"]
    assert [openpyxl.load_workbook(io.BytesIO(z.read("b.xlsx"))).active[c].hyperlink.target for c in ("A1", "A2")] == ["mailto:birojs@jauna.lv", "https://other.example/2025"]


def test_a_damaged_file_does_not_stop_the_others(client):
    s = run(client, "swap", [("a.docx", contract()), ("b.xlsx", b"PK\x03\x04" + bytes(500))], request="2025 -> 2026")
    assert s["helper"]["count"] == 1 and (any("b.xlsx" in w for w in s["warnings"]) or any(f["why"] for f in s["helper"]["files"]))
    r = send(client, "swap", [("a.pdf", b"%PDF-1.4")])
    assert r.status_code == 415


def test_the_chat(client, monkeypatch):
    with_model(monkeypatch, lambda system, user: {"actions": [{"do": "pair", "old": "Rīga", "new": "Liepāja"}]})
    s = run(client, "swap", [("a.docx", contract())])
    r = client.post(f"/api/jobs/{s['id']}/chat", json={"text": "Rīga is Liepāja now"})
    assert r.status_code == 200
    for _ in range(200):
        s = wait(client, s["id"])
        if not s["chatting"]:
            break
    assert s["helper"]["pairs"] == [{"old": "Rīga", "new": "Liepāja"}] and ", Liepāja." in Docx(io.BytesIO(got(client, s))).paragraphs[0].text and not re.search("error", str(s["chat"][-1]["status"]))
