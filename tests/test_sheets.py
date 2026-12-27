"""Excel and CSV files as the report: what Klade calculates, and the slides made from it."""
import datetime
import io
import json
import re

import openpyxl
import pytest
from pptx import Presentation

from app import jobs
from app.models import JobOptions
from app.readers import read_document
from app.summarize import summarize
from conftest import FakeLLM
from test_api import wait
from test_changes import client      # noqa: F401 - fixture

TOWNS, ITEMS = ["Riga", "Liepaja", "Cesis"], ["Kayak", "Tent"]


@pytest.fixture
def sales(tmp_path):
    """240 orders. Units: 1, 2 or 3 by town. Revenue: 100 for each unit, twice that in July."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    ws.append(["Order ID", "Date", "Town", "Item", "Units", "Revenue", "Discount"])
    for i in range(240):
        day = datetime.date(2025, i % 12 + 1, i % 28 + 1)
        units = i % 3 + 1
        ws.append([5000 + i, day, TOWNS[i % 3], ITEMS[i // 3 % 2], units, units * (200 if day.month == 7 else 100), 0.1])
    for r in ws.iter_rows(min_row=2):
        r[1].number_format, r[5].number_format, r[6].number_format = "dd.mm.yyyy", '#,##0.00 "EUR"', "0%"
    more = wb.create_sheet("Budget")
    for row in (["Item", 2024, 2025], ["Staff", 400, 440], ["Rent", 100, 90], ["Total", 500, 530]):
        more.append(row)
    wb.save(tmp_path / "sales.xlsx")
    return tmp_path / "sales.xlsx"


class Titles(FakeLLM):
    """Quotes the calculated sentences and finds a title for every slide."""

    def complete_json(self, system, user, max_tokens=4096, schema=None, images=()):
        if "titles" not in (schema or {}).get("properties", {}):
            return super().complete_json(system, user, max_tokens)
        n = schema["properties"]["titles"]["minItems"]
        return {"deck_title": "Summer sells", "deck_subtitle": "", "mood": "fresh", "titles": [f"Message {'ABCDEFGHIJKLMNOP'[i]}" for i in range(n)]}


def sentences(doc):
    return [b.text for b in doc.blocks if b.role == "calculated"]


def test_a_long_list_is_counted_not_listed(sales, tmp_path):
    doc = read_document(sales, ".xlsx", tmp_path)
    assert doc.kind == "sheet"
    said = sentences(doc)
    # by hand: 20 orders a month, months 1, 4, 7, 10 only have town 1 and so on
    totals = {m: sum((i % 3 + 1) * (200 if m == 7 else 100) for i in range(240) if i % 12 + 1 == m) for m in range(1, 13)}
    top = max(totals, key=totals.get)
    everything = sum(totals.values())
    assert f"The total for Revenue is {everything:,} EUR." in said
    assert any(t.startswith("Revenue") and f"to {totals[12]:,} EUR in Dec 2025" in t for t in said)
    if top != 12:
        assert any(f"highest in {datetime.date(2025, top, 1):%b} 2025 with {totals[top]:,} EUR" in t for t in said)
    by_town = {t: sum((i % 3 + 1) * (200 if i % 12 == 6 else 100) for i in range(240) if TOWNS[i % 3] == t) for t in TOWNS}
    best = max(by_town, key=by_town.get)
    assert f"{best} has the highest value for Revenue: {by_town[best]:,} EUR, {by_town[best] / everything * 100:.1f}% of the total." in said
    assert not any("Order ID" in t for t in said) and not any("total for" in t.lower() and "discount" in t.lower() for t in said)
    assert "Sales has 240 rows." in said
    assert "All rows together went from 500 in 2024 to 530 in 2025, a change of +6.0%." in said       # without the total row
    assert "Rent went from 100 in 2024 to 90 in 2025, a change of -10.0%." in said
    raw = next(b for b in doc.blocks if b.role == "rows")
    assert len(raw.rows) == 241 and raw.rows[1][2] == "Riga"


def test_an_excel_report_becomes_slides_with_charts(sales, tmp_path):
    doc = read_document(sales, ".xlsx", tmp_path)
    plan, stats, warnings = summarize(doc, Titles(), JobOptions(), lambda *a: None, lambda: False)
    assert plan.title == "Summer sells" and len(plan.sections) >= 4 and not warnings
    charts = [s for s in plan.sections if s.picture is not None and s.picture.kind == "chart"]
    assert len(charts) >= 3
    known = " ".join(b.text for b in doc.blocks) + " ".join(c for b in doc.blocks for r in b.rows or [] for c in r)
    for s in plan.sections:
        for item in s.items:
            for number in re.findall(r"\d[\d,.]*\d|\d", item.text):
                assert number in known, item.text
        assert all("Calculated" in str(x.get("name", x)) or x for x in s.sources)
    few = summarize(doc, Titles(), JobOptions(slides=3), lambda *a: None, lambda: False)[0]
    assert len(few.sections) <= 3


def test_an_excel_report_without_the_model_still_works(sales, tmp_path):
    from app.llm import LLMError

    class Broken(Titles):
        def complete_json(self, system, user, max_tokens=4096, schema=None, images=()):
            if "titles" in (schema or {}).get("properties", {}):
                raise LLMError("no answer")
            return super().complete_json(system, user, max_tokens, schema)
    plan, _, warnings = summarize(read_document(sales, ".xlsx", tmp_path), Broken(), JobOptions(), lambda *a: None, lambda: False)
    assert len(plan.sections) >= 4 and all(s.title for s in plan.sections) and any("no answer" in w for w in warnings)


@pytest.mark.parametrize("text, wanted", [
    ("Mēnesis;Nodaļa;Izmaksas, EUR\n" + "".join(f"{m};{n};{v}\n" for m in ("Janvāris", "Februāris", "Marts", "Aprīlis", "Maijs", "Jūnijs", "Jūlijs") for n, v in (("Serviss", "1 200,50"), ("Birojs", "800,00"))),
     ["Izmaksas was 2,001 EUR in Janvāris and in Jūlijs", "total for Izmaksas is 14,004 EUR"]),
    ("Year,Passengers\n" + "".join(f"{y},{y - 1990}.5\n" for y in range(2005, 2026)), ["Passengers went from"]),
])
def test_csv_in_other_languages_and_with_decimal_commas(tmp_path, text, wanted):
    (tmp_path / "a.csv").write_text(text, "utf-8")
    said = " ".join(sentences(read_document(tmp_path / "a.csv", ".csv", tmp_path)))
    for part in wanted:
        assert part in said, said


@pytest.mark.parametrize("rows", [
    [["A"]], [["A", "B"]], [[None, None], [None, 5]], [["x", 1], ["y", 2]], [["Name", "Value"], ["a", None], ["b", None]],
    [["Name", "Value"], *[["same", 0] for _ in range(40)]], [["Date", "Value"], *[[datetime.date(2025, 1, 1), 5] for _ in range(40)]],
    [["Name", "Value", "Value"], *[[f"n{i}", -i, 1e12 + i] for i in range(40)]], [["Name", "=1/0"], ["#DIV/0!", "#N/A"], ["a", "b"]],
])
def test_odd_sheets_do_not_break_anything(tmp_path, rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    wb.save(tmp_path / "odd.xlsx")
    doc = read_document(tmp_path / "odd.xlsx", ".xlsx", tmp_path)
    assert not any("nan" in t.lower() or "inf" in t.lower().split() for t in sentences(doc))


def test_formulas_nobody_calculated_are_mentioned(sales, tmp_path):
    wb = openpyxl.load_workbook(sales)
    wb["Budget"]["B5"] = "=SUM(B2:B4)"
    wb.save(tmp_path / "f.xlsx")
    assert "Open it in Excel" in read_document(tmp_path / "f.xlsx", ".xlsx", tmp_path).warnings[0]
    assert read_document(sales, ".xlsx", tmp_path).warnings == []


def test_excel_next_to_word_and_pdf_in_the_window(client, monkeypatch, sales, sample_docx, template_pptx):      # noqa: F811
    monkeypatch.setattr(jobs, "build_llm", lambda cfg: Titles())
    for name, data in (("sales.xlsx", sales.read_bytes()), ("r.docx", sample_docx.read_bytes())):
        job = wait(client, client.post("/api/jobs", files={"source": (name, data)}).json()["id"])
        assert job["status"] == "done", job
    r = client.post("/api/jobs", files={"source": ("sales.xlsx", sales.read_bytes()), "style": ("t.pptx", template_pptx.read_bytes())}, data={"options": json.dumps({"mode": "restyle", "output": "pptx"})})
    assert r.status_code == 200, r.text
    job = wait(client, r.json()["id"])
    assert job["status"] == "done", job
    deck = Presentation(io.BytesIO(client.get(f"/api/jobs/{job['id']}/download").content))
    text = " ".join(c.text for s in deck.slides for x in s.shapes if x.has_table for r in x.table.rows for c in r.cells)
    assert "Kayak" in text and "Calculated" not in text and len(deck.slides) < 20                       # a long list is cut, not 240 rows
    for name, data in (("a.xlsx", b"no zip"), ("a.xlsx", b"PK\x03\x04 broken"), ("a.csv", b"\xff\xfe\x00\x00")):
        r = client.post("/api/jobs", files={"source": (name, data)})
        assert r.status_code in (400, 415, 422) or wait(client, r.json()["id"])["status"] == "error", name
