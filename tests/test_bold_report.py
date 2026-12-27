"""A report whose headings are only bold lines, made into slides: every table has to stand beside the facts it belongs to."""
import json
import re
from pathlib import Path

import pytest
from pptx import Presentation

import annual_report
from app.llm.base import LLM
from app.models import JobOptions
from app.readers import read_document
from app.render.plan import Item, Plan, Section
from app.render.pptx_builder import build_pptx
from app.summarize import tables, tidy
from app.summarize.pipeline import _RATE, Figure, parse_number, summarize
from test_look import mixed_deck


@pytest.fixture(scope="module")
def doc(tmp_path_factory):
    folder = tmp_path_factory.mktemp("report")
    annual_report.build().save(folder / "report.docx")
    return read_document(folder / "report.docx", ".docx", folder)


def test_bold_lines_are_headings_and_captions(doc):
    heads = [b.text for b in doc.blocks if b.kind == "heading"]
    assert {"Pielietotie grāmatvedības principi", "3. Citi debitori", "10. Pārdošanas izmaksas"} <= set(heads) and "SATURS" not in heads
    assert "9. Pakalpojumu pašizmaksa, laivu uzturēšanas un piestātņu nomas izmaksas" in heads                # it stands on two lines
    found = {t.caption: t for t in tables.collect(doc, parse_number)}
    assert found["Citi debitori"].rows[1][0] == "Depozīts telpu nomai" and found["Citi debitori"].context == "3. Citi debitori"
    assert len(doc.warnings) == 1 and "9. Pakalpojumu" in doc.warnings[0]                                      # the total that is wrong on purpose


def test_a_report_with_real_headings_stays_as_it_is(tmp_path):
    from docx import Document as Docx
    d = Docx()
    for i in range(8):
        d.add_heading(f"Part {i}", 1)
        d.add_paragraph("A bold remark").runs[0].bold = True
        d.add_paragraph("A sentence of this part that is long enough to be one.")
    d.save(tmp_path / "a.docx")
    blocks = read_document(tmp_path / "a.docx", ".docx", tmp_path).blocks
    assert [b.text for b in blocks if b.kind == "heading"] == [f"Part {i}" for i in range(8)]


class Careless(LLM):
    """Pairs the facts with the wrong tables, and takes an exchange rate for an amount in euro."""
    context_tokens, max_output_tokens, is_local = 16000, 2500, True
    facts = ["Pārskats sagatavots saskaņā ar sākotnējās vērtības uzskaites principu.", "Naudas līdzekļi sastāv no bankas kontu atlikumiem.",
             "Pamatkapitāls ir 2 800 EUR, to veido 2 800 daļas.", "Laivu noma ienesa 180 150 EUR."]

    def complete(self, system, user, max_tokens, schema=None):
        if "EXCERPT:" in user:
            quotes = [*self.facts[:3], "Laivu noma | 180\u00a0150"]
            return json.dumps({"points": [{"text": t, "quote": q, "topic": "x"} for t, q in zip(self.facts, quotes)],
                               "figures": [{"label": "USD", "category": y, "value": v, "unit": "EUR", "quote": "Kopējā likviditāte | 1.76 | 1.12 | +0.64"} for y, v in (("2025", "1.76"), ("2024", "1.12"))]})
        self.figures = re.findall(r"^f\d+", user, re.M)
        ids = {t: i for i, t in re.findall(r"^(p\d+) \[[^\]]*\] (.*)$", user, re.M)}
        debtors = next(i for i, name in re.findall(r"^(t\d+) \[-\] (.*)$", user, re.M) if name == "Citi debitori")
        a, b, c, d = (ids[t] for t in self.facts)
        return json.dumps({"deck_title": "Pārskats", "deck_subtitle": "", "mood": "calm", "slides": [
            {"type": "bullets", "title": "Principi", "point_ids": [a, b], "visual_id": debtors}, {"type": "bullets", "title": "Kapitāls un noma", "point_ids": [c, d], "visual_id": "none"}]})


def test_only_tables_that_belong_to_the_facts(doc):
    llm = Careless()
    plan, _, _ = summarize(doc, llm, JobOptions(), lambda *a: None, lambda: False)
    assert not llm.figures                                       # a rate is no amount
    one, two = (next(s for s in plan.sections if s.title == t) for t in ("Principi", "Kapitāls un noma"))
    assert one.picture is None                                   # "2 800" and "900" have nothing to do with each other
    assert two.picture is not None and any("Laivu noma" in str(x) for x in (two.picture.rows or two.picture.chart["categories"]))       # the table with 180 150


@pytest.mark.parametrize("label, rate", [("USD", True), ("EUR/USD", True), ("USD kurss", True), ("Valūtas kurss gada beigās", True), ("Sales in USD", False), ("Neto apgrozījums", False), ("CHF 5 note", False)])
def test_exchange_rates(label, rate):
    assert bool(_RATE.fullmatch(label)) is rate


def test_numbers_with_spaces_are_one_number():
    assert tables.amounts("Apgrozījums 1 234 500 EUR, 64\u00a0310 un 9,420, 2025. gadā 12") == {"1234500", "64310", "9420"}


def test_chart_of_a_small_table():
    head = ["", "31.12.2025\nEUR", "31.12.2024\nEUR"]
    assert tables.as_chart([head, ["Debts of buyers", "120 400", "150 800"], ["Book value", "120 400", "150 800"]], parse_number) is None        # the same twice
    chart = tables.as_chart([head, ["Rent", "41 200", "40 700"], ["Wages", "15 600", "12 100"], ["Kopa", "56 800", "52 800"]], parse_number)
    assert chart["unit"] == "EUR" and [s["name"] for s in chart["series"]] == ["31.12.2025", "31.12.2024"] and chart["categories"] == ["Rent", "Wages"]


def test_slides_with_one_metric_become_one_table():
    def draft(title, *rows):
        return tidy.Draft(title, "table", figures=[Figure(f"f{title}{n}{y}", n, y, v, "EUR", "", None) for n, *values in rows for y, v in zip(("2024", "2025"), values)])
    shown = tidy.Draft("Other", points=["p"], picture=tables.ReportTable("t1", [["", "2024"], ["Total", "5 960"], ["", "5 113"]], "", "", None, 1))
    drafts = [shown, draft("Income", ("Income", "420", "3"), ("Costs", "640", "640")), draft("Interest", ("Interest", "6 150", "9 340")), draft("Total", ("Total", "5\u00a0960", "5\u00a0113"))]
    tidy.gather(drafts)
    assert [d.title for d in drafts] == ["Other", "Income"] and [f.label for f in drafts[1].figures[::2]] == ["Income", "Costs", "Interest"]


# ── the title slide in the look of the slide to follow ───────────────────────────────────────────
def cover(example, out, follow):
    build_pptx(Plan("Report of the year", "A subtitle", [Section("Topic", 1, [Item("bullet", "A fact about lamps")])]), example, out, "", follow)
    slide = Presentation(str(out)).slides[0]
    find = lambda text: next(s for s in slide.shapes if s.has_text_frame and s.text_frame.text.startswith(text))
    return slide, find("Report"), find("A sub")


@pytest.mark.parametrize("follow, back, font", [("2", "FFFFFF", "Arial"), ("3", "FFD400", "Arial Black"), ("4", "FFFFFF", "Calibri"), ("mix", "2B1B4D", "Georgia")])
def test_title_slide_follows_the_look(tmp_path, follow, back, font):
    slide, title, sub = cover(mixed_deck(tmp_path / "m.pptx"), tmp_path / "out.pptx", follow)
    run = title.text_frame.paragraphs[0].runs[0]
    assert str(slide.background.fill.fore_color.rgb) == back and run.font.name == font and run.font.size.pt >= 38
    inch = 914400
    if follow == "2":                                            # the band grows, the title stays on it and the subtitle below
        band = next(s for s in slide.shapes if not s.has_text_frame or not s.text_frame.text)
        assert band.height > 4 * inch and title.top + title.height <= band.top + band.height <= sub.top
    if follow == "3":                                            # its title stands at the bottom, as in the example
        assert sub.top + sub.height <= title.top
    if follow == "4":
        assert title.left + title.width <= 7.6 * inch and sub.left + sub.width <= 7.6 * inch


def test_title_slide_in_the_same_colors_stays(tmp_path):
    deck = Presentation(str(mixed_deck(tmp_path / "m.pptx")))
    deck.slides[0].background.fill.fore_color.rgb = deck.slides[1].shapes[0].fill.fore_color.rgb             # now the cover is as blue as the band
    deck.save(str(tmp_path / "same.pptx"))
    slide, title, _ = cover(tmp_path / "same.pptx", tmp_path / "out.pptx", "2")
    assert str(slide.background.fill.fore_color.rgb) == "0B5CAD" and title.text_frame.paragraphs[0].runs[0].font.name == "Georgia"
