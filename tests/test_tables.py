"""Tables of the report on slides, contents pages, and paragraphs that run over a page break."""
import io
import json

import pytest
from PIL import Image

from app.content import Block, Document
from app.llm.base import LLM
from app.models import JobOptions
from app.readers import drop_contents
from app.readers.pdf import _Hyphens, _over_pages
from app.summarize import tables
from app.summarize.pipeline import _no_dot, parse_number, summarize

INCOME = [["Source", "2024", "2025", "Change"], ["Tickets", "13.1", "14.8", "+13.0%"], ["Events", "1.9", "1.7", "\u221210.5%"], ["Total", "15.0", "16.5", "+10.0%"]]


def png():
    out = io.BytesIO()
    Image.effect_noise((600, 400), 60).save(out, "PNG")
    return out.getvalue()


def chart(*rows):
    return tables.as_chart(list(rows), parse_number)


def test_a_clean_comparison_becomes_a_chart():
    c = chart(*INCOME)
    assert c["type"] == "bar" and c["categories"] == ["Tickets", "Events"]             # neither the change nor the total is a bar
    assert c["series"] == [{"name": "2024", "values": [13.1, 1.9]}, {"name": "2025", "values": [14.8, 1.7]}]
    months = [[m, "1,040", "985"] for m in ("January", "February", "March", "April", "May", "June")]
    c = chart(["Month", "2024", "2025"], *months)
    assert c["type"] == "line" and c["series"][0]["values"][0] == 1040
    c = chart(["Group", "Share"], ["Adults", "60%"], ["Children", "40%"])
    assert c["type"] == "pie" and c["unit"] == "%"


@pytest.mark.parametrize("rows", [
    [["", "2024", "2025"], ["Income, million euros", "24.4", "27.2"], ["Electricity, MWh", "11.3", "9.4"]],        # different units
    [["", "2024", "2025"], ["Visitors", "764,500", "820,800"], ["Employees", "203", "214"]],                       # one bar would vanish
    [["Group", "Species", "Animals"], ["Fish", "268", "893"], ["Birds", "13", "61"]],                              # columns measure different things
    [["Project", "2025", "Status"], ["Lagoon", "2.9", "open"], ["Pumps", "0.6", "late"]],                          # words would get lost
    [["Exhibit", "2024", "2025"], ["Lagoon", "new", "4.8"], ["Seals", "4.5", "4.6"]],                              # a gap
    [["Time", "Event"], ["01:40", "Pump breaks"], ["02:32", "Backup stops"]],
])
def test_other_tables_stay_tables(rows):
    assert chart(*rows) is None


class Plain(LLM):
    """Two facts, one slide, and whatever visual the test wants."""
    context_tokens, max_output_tokens, is_local = 8192, 2500, True

    def __init__(self, visual):
        self.visual = visual

    def complete(self, system, user, max_tokens, schema=None):
        if "EXCERPT:" in user:
            return json.dumps({"points": [{"text": t, "quote": t, "topic": "Money"} for t in ("Income reached 16.5 million euros in 2025.", "Costs rose by 5.1% in the same year.")], "figures": []})
        self.request, self.schema = user, schema
        return json.dumps({"deck_title": "Year", "slides": [{"type": "bullets", "point_ids": ["p1", "p2"], "title": "Income rose to 16.5 million euros", "visual_id": self.visual}]})


def report():
    return Document("Year", [Block("heading", "Finances"), Block("paragraph", "Income reached 16.5 million euros in 2025. Costs rose by 5.1% in the same year."),
                             Block("paragraph", "Table 1. Income in million euros"), Block("table", rows=INCOME),
                             Block("heading", "People"), Block("paragraph", "Table 2. Team"), Block("table", rows=[["Name", "Task"], ["Ann", "Seals"], ["Bo", "Rays"]])])


@pytest.mark.parametrize("visual, kind", [("t1", "chart"), ("t2", "chart"), ("none", "chart"), ("t9", "chart")])      # t2 is about other things
def test_table_of_the_report_beside_its_facts(visual, kind):
    llm = Plain(visual)
    plan, stats, _ = summarize(report(), llm, JobOptions(slides=3), lambda *a: None, lambda: False)
    assert "t1 [-] Table 1. Income in million euros" in llm.request and "t2 [-] Table 2. Team" in llm.request
    assert llm.schema["properties"]["slides"]["items"]["oneOf"][0]["properties"]["visual_id"]["enum"] == ["none", "t1", "t2"]
    s = plan.sections[0]
    assert s.picture.kind == kind and stats["tables"] == 1 and len(s.items) == 2
    if kind == "chart":
        assert s.picture.chart["label"] == "Income in million euros" and any("Source | 2024" in x["quote"] for x in s.sources)


def test_contents_page_is_dropped():
    heads = ["1. Visitors", "2. Finances", "3. People"]
    doc = Document("R", [Block("paragraph", "Contents"), *[Block("paragraph", f"{h}{sep}{n}") for h, sep, n in zip(heads, (" ", "........", "\t"), (3, 5, 12))],
                         *[b for h in heads for b in (Block("heading", h), Block("paragraph", "There were 12 people in 2025"))]])
    assert [b.text for b in drop_contents(doc).blocks if b.kind == "paragraph"] == ["There were 12 people in 2025"] * 3


def test_sentences_over_a_page_break():
    out = _over_pages([Block("paragraph", "With the heat", page=1), Block("paragraph", "pumps running, use fell.", page=2), Block("paragraph", "next one", page=3), Block("paragraph", "Another", page=4)])
    assert [b.text for b in out] == ["With the heat pumps running, use fell.", "next one", "Another"]


def test_hyphens_at_the_end_of_a_line():
    few = _Hyphens(["Plant-", "based meals and self-", "service counters", *["a line of text"] * 300, "information"])
    assert few.join("Plant-", "based meals") == "Plant-based meals" and few.join("a 30-", "minute window") == "a 30-minute window"
    assert few.join("more infor-", "mation") == "more information"                       # the word stands elsewhere in full
    many = _Hyphens(["the infor-", "mation about the deve-", "lopment of the orga-", "nisation and self-", "service with service"] * 5)
    assert many.join("the infor-", "mation") == "the information" and many.join("self-", "service") == "self-service"


@pytest.mark.parametrize("text, out", [("It came last with 3.4.", "It came last with 3.4"), ("6,214 people came in.", "6,214 people came in"), ("See chapter 3.", "See chapter 3.")])
def test_full_stops_after_numbers_and_short_words(text, out):
    assert _no_dot(text) == out


def test_a_wide_table_follows_its_statements_under_its_own_name(tmp_path):
    from pptx import Presentation
    from app.render.plan import Item, Plan, Section
    from app.render.pptx_builder import build_pptx
    rows = [["Project", "Budget, million euros", "Spent, million euros", "Status"], ["Lagoon", "3.0", "2.9", "Finished in November, not planned"], ["Pumps", "0.0", "0.6", "Running since the sixth of May"]]
    plan = Plan("Year", sections=[Section("Strong investments", 1, [Item("bullet", "The aquarium invested 5.3 million euros"), Item("bullet", "It held 3.7 million euros in cash")],
                                          picture=Item("table", "Investments in 2025", rows=rows))])
    build_pptx(plan, None, tmp_path / "a.pptx", "ledger")
    slides = list(Presentation(str(tmp_path / "a.pptx")).slides)
    assert [s.shapes.title.text_frame.text for s in slides] == ["Year", "Strong investments", "Investments in 2025"]
    assert any(s.has_table for s in slides[2].shapes) and not any(getattr(s, "has_table", False) for s in slides[1].shapes)


def test_chart_labels_do_not_wrap(tmp_path):
    from pptx import Presentation
    from app.render.plan import Item, Plan, Section
    from app.render.pptx_builder import build_pptx
    chart = {"type": "bar", "title": "", "unit": "", "categories": ["2025", "2026"], "series": [{"name": "Visitors", "values": [820800, 855000]}]}
    build_pptx(Plan("Year", sections=[Section("Visitors", 1, [Item("chart", chart=chart)])]), None, tmp_path / "a.pptx", "blocks")
    shape = next(s for s in Presentation(str(tmp_path / "a.pptx")).slides[1].shapes if getattr(s, "has_chart", False))
    assert 'wrap="none"' in shape.chart._chartSpace.xml.split("dLbls")[1]


@pytest.mark.parametrize("a, b, same", [
    ("Electricity use fell 16.7% to 9,420 megawatt hours due to new heat pumps and LED lamps", "Electricity use fell from 11,310 to 9,420 megawatt hours", True),
    ("The kelp forest project requires 7.8 million euros in financing, decided by March 2026", "The kelp forest project cost is estimated at 7.8 million euros", True),
    ("Income reached 27.2 million euros, with tickets providing 14.8 million euros", "Tickets remain the primary source with 14.8 million euros or 54% of income", False),
    ("The hospital treated 87 stranded seals and 71 returned to the sea", "The kitchen served 87 dishes in 2025", False),
    ("Visitors rose to 820,800 in 2025", "Visitors are expected to reach 855,000 in 2026", False)])
def test_the_same_fact_in_other_words(a, b, same):
    from app.summarize.pipeline import _same_fact
    assert _same_fact(a, b) is same


def test_a_common_word_does_not_tie_a_picture_to_facts():
    """"Average" stands in every part, so a rating chart does not belong to an average waiting time."""
    parts = [b for i in range(8) for b in (Block("heading", f"Part {i}"), Block("paragraph", f"The average of group {chr(65 + i)} was fine."))]
    doc = Document("Year", [Block("heading", "Tickets"), Block("paragraph", "Income reached 16.5 million euros in 2025. Costs rose by 5.1% in the same year."), Block("paragraph", "The average waiting time fell."), *parts,
                            Block("heading", "Survey"), Block("image", image=png(), image_ext="png"), Block("paragraph", "Figure 1. Average rating of each exhibit in the survey")])

    class Waiting(Plain):
        def complete(self, system, user, max_tokens, schema=None):
            return super().complete(system, user, max_tokens, schema).replace("Costs rose by 5.1% in the same year.", "The average waiting time fell.")
    plan, _, _ = summarize(doc, Waiting("i1"), JobOptions(slides=3), lambda *a: None, lambda: False)
    first = next(s for s in plan.sections if any("Income" in i.text for i in s.items))
    assert first.picture is None
