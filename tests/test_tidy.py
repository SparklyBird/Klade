"""What happens to the plan of a small model before slides are made from it."""
import json
from pathlib import Path

import pytest

from app.llm.base import LLM
from app.models import JobOptions
from app.readers.textish import parse_text
from app.render.numbers import headline_number
from app.summarize import prompts, tidy
from app.summarize.pipeline import Figure, Point, _chart_or_table, _no_dot, _period, _same_fact, _title, _title_of, summarize
from app.tools.test_model import SAMPLE

FACTS = [("Revenue grew 12.4% to 48.2 million euros in 2025.", "Revenue grew 12.4% to 48.2 million euros in 2025"),
         ("Operating profit reached 5.1 million euros.", "Operating profit reached 5.1 million euros"),
         ("Road freight contributed 31.7 million euros.", "The road freight division contributed 31.7 million euros"),
         ("Warehousing contributed 16.5 million euros.", "warehousing contributed 16.5 million euros."),
         ("Two warehouses opened in Riga and Tallinn.", "The company opened two new warehouses, one in Riga in March"),
         ("On-time delivery improved from 91% to 95%.", "On-time delivery improved from 91% to 95%"),
         ("The number of employees rose from 312 to 347.", "The number of employees rose from 312 to 347 during the year."),
         ("Staff turnover fell to 8%.", "Staff turnover fell to 8%, the lowest level since 2019."),
         ("Two customers account for 34% of revenue.", "Two customers together account for 34% of revenue"),
         ("The board expects revenue between 52 and 54 million euros in 2026.", "The board expects revenue between 52 and 54 million euros in 2026.")]
FIGURES = [("Revenue", "2025", "48.2", "million euros", "Revenue grew 12.4% to 48.2 million euros in 2025"),
           ("Revenue", "2024", "42.9", "million euros", "compared with 42.9 million euros in 2024.")]


class Small(LLM):
    """Gives every fact its own slide, or uses the first two facts only."""
    context_tokens, max_output_tokens, is_local = 8192, 2500, True

    def __init__(self, slides, figures=()):
        self.slides, self.figures, self.schemas = slides, figures, []

    def complete(self, system, user, max_tokens, schema=None):
        self.schemas.append(schema)
        if "EXCERPT:" in user:
            return json.dumps({"points": [{"text": t, "quote": q, "topic": f"Topic {i}"} for i, (t, q) in enumerate(FACTS)],
                               "figures": [dict(zip(("label", "category", "value", "unit", "quote"), f)) for f in self.figures]})
        return json.dumps({"deck_title": "Year", "slides": self.slides})


def run(slides, figures=(), target=5):
    llm = Small(slides, figures)
    plan, stats, _ = summarize(parse_text(SAMPLE, "Northwind"), llm, JobOptions.model_construct(slides=target), lambda *a: None, lambda: False)
    return plan, llm


ALONE = [{"type": "bullets", "title": f"Fact {chr(65 + i)}", "point_ids": [f"p{i + 1}"]} for i in range(len(FACTS))]


def test_lonely_facts_are_put_together():
    plan, _ = run(ALONE)
    assert [s.title for s in plan.sections] == ["Results", "Operations", "People", "Fact I, fact J"]
    assert sorted(i.text for s in plan.sections for i in s.items) == sorted(t.rstrip(".") for t, _ in FACTS)


def test_forgotten_facts_come_back():
    plan, _ = run([{"type": "bullets", "title": "Growth", "point_ids": ["p1", "p2"]}])
    assert len([i for s in plan.sections for i in s.items]) == len(FACTS)
    assert [i.text[:7] for i in plan.sections[0].items] == ["Revenue", "Operati", "Road fr", "Warehou"] and plan.sections[0].title == "Growth"


def test_a_long_report_may_leave_facts_out():
    plan, _ = run([{"type": "bullets", "title": "Growth", "point_ids": ["p1", "p2"]}], target=2)
    assert len([i for s in plan.sections for i in s.items]) == 2


def test_chart_is_added_when_the_plan_has_none():
    plan, _ = run(ALONE, FIGURES)
    s = plan.sections[0]
    assert [i.kind for i in s.items] == ["chart", "bullet"] and s.title == "Revenue"
    assert s.items[0].chart["categories"] == ["2024", "2025"]                # years run from left to right
    assert s.items[0].chart["series"][0]["values"] == [42.9, 48.2]
    own = [{"type": "chart", "title": "Mine", "figure_ids": ["f1", "f2"], "point_ids": ["p1"], "chart_type": "bar"}]
    plan, _ = run(own + ALONE[1:], FIGURES)
    assert sum(i.kind == "chart" for s in plan.sections for i in s.items) == 1


def test_parts_named_in_one_sentence_make_a_chart():
    class F:
        def __init__(self, label, value, category="", unit="%", quote="same sentence here"):
            self.label, self.value, self.category, self.unit, self.quote = label, value, category, unit, quote
    assert len(tidy.find_series([F("A", "1"), F("B", "2"), F("C", "3")], float)) == 1
    assert tidy.find_series([F("A", "1"), F("A", "2")], float) == []              # the same thing twice: no way to label it
    assert tidy.find_series([F("A", "1"), F("B", "2", unit="kg")], float) == []


def test_plan_schema_limits():
    s = prompts.plan_schema(5, ["p1", "p2", "p3"], [], [])
    slides = s["properties"]["slides"]
    assert slides["maxItems"] == 6 and slides["minItems"] == 3 and len(slides["items"]["oneOf"]) == 1
    ids = slides["items"]["oneOf"][0]["properties"]["point_ids"]
    assert ids["minItems"] == 2 and ids["maxItems"] == 3 and ids["items"]["enum"] == ["p1", "p2", "p3"]
    assert len(prompts.plan_schema(5, ["p1"], ["f1", "f2"], ["i1"])["properties"]["slides"]["items"]["oneOf"]) == 3
    _, llm = run(ALONE)
    assert llm.schemas[-1]["properties"]["slides"]["maxItems"] == 6


@pytest.mark.parametrize("text, number", [
    ("The board expects revenue between 52 and 54 million euros in 2026", None),
    ("Ieņēmumi būs starp 52 un 54 miljoniem eiro", None),
    ("A 10% rise in fuel prices would reduce operating profit by 0.7 million euros", "0.7"),
    ("Sales show a 10% rise", "10%"),
])
def test_big_number_does_not_mislead(text, number):
    found = headline_number(text)
    assert (found and found[2]) == number


def test_real_answers_of_a_small_model():
    replies = json.loads((Path(__file__).parent / "data" / "gemma_replies.json").read_text("utf-8"))["replies"]

    class Replay(LLM):
        context_tokens, max_output_tokens, is_local = 8192, 2500, True

        def complete(self, *a):
            return replies.pop(0)

    plan, stats, _ = summarize(parse_text(SAMPLE, "Northwind"), Replay(), JobOptions(slides=5), lambda *a: None, lambda: False)
    assert [s.title for s in plan.sections] == ["Revenue grew 12.4% to 48.2 million euros", "New infrastructure and systems improved delivery and fuel",
                                                "Staff turnover reached its lowest level since 2019", "Risks", "Outlook"]
    first = plan.sections[0].items
    assert [i.kind for i in first] == ["chart"] + ["bullet"] * 4             # the chart moved to the slide it belongs to
    assert first[0].chart["categories"] == ["2024", "2025"] and first[0].chart["series"][0]["values"] == [42.9, 48.2]
    assert [len(s.items) for s in plan.sections[1:]] == [3, 2, 2, 2]
    assert not any(i.kind == "table" for s in plan.sections for i in s.items)


@pytest.mark.parametrize("raw, clean", [("Lowest level since 2019\n\n\n{", "Lowest level since 2019"), ("# Costs fell.", "Costs fell"),
                                        ("Costs (2025)", "Costs (2025)"), ("\n\nCosts fell\nand more", "Costs fell"), (None, "")])
def test_titles_are_one_clean_line(raw, clean):
    assert _title(raw) == clean


def test_long_titles_end_at_a_word():
    t = _title("word " * 60)
    assert len(t) <= 111 and t.endswith("word…")


@pytest.mark.parametrize("text, out", [("It went live in May.", "It went live in May"), ("It cost 5 tūkst.", "It cost 5 tūkst."), ("Up to 95%.", "Up to 95%"),
                                       ("First one. Second one.", "First one. Second one."), ("Paid by A. B.", "Paid by A. B.")])
def test_full_stops(text, out):
    assert _no_dot(text) == out


@pytest.mark.parametrize("value, year", [("48.2", "2025"), ("42.9", "2024"), ("8.2", ""), ("12.4", "2025")])
def test_period_of_a_value(value, year):
    q = "In total, revenue was 48.2 million euros in 2025, compared with 42.9 million euros in 2024. Growth in 2025 was 12.4%"
    assert _period(value, q) == year


def test_table_without_periods_lists_its_values():
    def F(label, value, category="", unit="million"):
        return Figure("", label, category, value, unit, "", None)
    item = _chart_or_table("T", [F("Profit", "5.1"), F("Freight", "31.7"), F("Storage", "16.5")], "table")
    assert item.rows == [["Profit", "5.1 million"], ["Freight", "31.7 million"], ["Storage", "16.5 million"]] and not item.header
    item = _chart_or_table("T", [F("A", "1", "2024"), F("A", "2", "2025"), F("B", "3", "2024"), F("B", "4", "2025")], "table")
    assert item.rows == [["million", "2024", "2025"], ["A", "1", "2"], ["B", "3", "4"]]


class Says(LLM):
    """Returns the given statements and one slide per pair."""
    context_tokens, max_output_tokens, is_local = 8192, 2500, True

    def __init__(self, points, slides=None, figures=()):
        self.points, self.slides, self.figures = points, slides, figures

    def complete(self, system, user, max_tokens, schema=None):
        if "EXCERPT:" in user:
            return json.dumps({"points": [{"text": t, "quote": q, "topic": "Pay"} for t, q in self.points],
                               "figures": [dict(zip(("label", "category", "value", "unit", "quote"), f)) for f in self.figures]})
        return json.dumps({"deck_title": "Year", "slides": self.slides or [{"type": "bullets", "title": "All", "point_ids": [f"p{i + 1}" for i in range(len(self.points))]}]})


PAY = """# Staff
The café had 35 employees in 2025. Half of all people who left worked there. Meals reached 318,000 and sales reached 142,000 in the same year.

# Recommendations
- Raise the hourly pay in the café by 8% to keep trained staff.
- Decide on solar panels in the autumn of 2026.
"""


def small(points, **more):
    plan, stats, _ = summarize(parse_text(PAY, "Pay"), Says(points, **more), JobOptions(slides=3), lambda *a: None, lambda: False)
    return plan, stats, [i.text for s in plan.sections for i in s.items if i.kind == "bullet"]


def test_a_recommendation_does_not_become_a_fact():
    _, _, texts = small([("The hourly pay in the café will increase by 8% to keep trained staff.", "Raise the hourly pay in the café by 8% to keep trained staff."),
                         ("The café had 35 employees in 2025.", "The café had 35 employees in 2025.")])
    assert texts == ["The café had 35 employees in 2025", "Raise the hourly pay in the café by 8% to keep trained staff"] or texts[0].startswith("Raise the hourly pay")
    assert not any("will increase" in t for t in texts)


def test_badly_quoted_statements_are_checked_again():
    plan, stats, texts = small([("The café had 35 employees in 2025.", "In 2025 there were 35 employees at the café"),                       # rephrased quote
                                ("Meals reached 318,000 and sales reached 142,000.", "Meals reached 318,000"),                               # quote too short for the second number
                                ("The café had 53 employees in 2025.", "The café had 35 employees in 2025."),                                # wrong number
                                ("Penguins love the new swimming pool very much.", "penguins love the new pool")])                           # invented
    assert texts == ["The café had 35 employees in 2025", "Meals reached 318,000 and sales reached 142,000"]
    assert [r["reason"] for r in stats["removed"]] == ["number", "quote"] and stats["statements_removed"] == 2
    assert plan.sections[0].sources[1]["quote"].startswith("Meals reached 318,000 and sales reached 142,000")


def test_repeated_statements_are_not_counted_as_removed():
    one = ("The café had 35 employees in 2025.", "The café had 35 employees in 2025.")
    _, stats, texts = small([one, one, ("Half of all people who left worked there.", "Half of all people who left worked there.")])
    assert len(texts) == 2 and stats["statements_removed"] == 0


def test_table_that_repeats_the_statements_is_dropped():
    plan, _, _ = small([("Meals reached 318,000 and sales reached 142,000.", "Meals reached 318,000 and sales reached 142,000 in the same year."),
                        ("The café had 35 employees in 2025.", "The café had 35 employees in 2025.")],
                       figures=[("Meals", "", "318,000", "count", "Meals reached 318,000 and sales reached 142,000"), ("Sales", "", "142,000", "count", "Meals reached 318,000 and sales reached 142,000")],
                       slides=[{"type": "table", "title": "Café", "figure_ids": ["f1", "f2"], "point_ids": ["p1", "p2"]}])
    assert [i.kind for i in plan.sections[0].items] == ["bullet", "bullet"]


def test_title_numbers_need_support():
    plan, _, _ = small([("The café had 35 employees in 2025.", "The café had 35 employees in 2025."), ("Half of all people who left worked there.", "Half of all people who left worked there.")],
                       slides=[{"type": "bullets", "title": "Pay rose 8% in the café", "point_ids": ["p1", "p2"]}])
    assert plan.sections[0].title == "Pay"


def test_single_leftovers_of_a_long_report_get_no_slide():
    class P:
        def __init__(self, n, heading):
            self.id, self.heading, self.topic, self.text, self.quote = f"p{n}", heading, heading, "", ""
    points = [P(n, h) for n, h in enumerate("AABBCDDE", 1)]
    def plan(everything):
        drafts = [tidy.Draft("One", points=points[:2]), tidy.Draft("Two", points=points[2:4])]
        tidy.add_leftovers(drafts, points, 4, everything)
        return [(d.title, len(d.points)) for d in drafts]
    assert plan(True) == [("One", 2), ("Two", 2), ("C", 1), ("D", 2), ("E", 1)]
    assert plan(False) == [("One", 2), ("Two", 2), ("D", 2)]


def figure(label, category, value, unit=""):
    return Figure("", label, category, value, unit, "", None)


def test_a_unit_never_covers_figures_without_it():
    """From a real run: "million euros" stood above 855,000 visitors."""
    item = _chart_or_table("Forecast", [figure("Income", "2025", "27.2", "million euros"), figure("Income", "2026", "28.4", "million euros"), figure("Visitors", "2026", "855,000")], "table")
    assert item.kind == "chart" and item.chart["unit"] == "million euros" and [s["name"] for s in item.chart["series"]] == ["Income"]
    item = _chart_or_table("Forecast", [figure("Income", "2025", "27.2", "million euros"), figure("Income", "2026", "28.4", "million euros"),
                                        figure("Visitors", "2025", "820,800"), figure("Visitors", "2026", "855,000")], "chart")
    assert item.kind == "table" and item.rows == [["", "2025", "2026"], ["Income", "27.2 million euros", "28.4 million euros"], ["Visitors", "820,800", "855,000"]]
    item = _chart_or_table("Revenue", [figure("Revenue", "2024", "42.9"), figure("Revenue", "2025", "48.2", "million euros")], "bar")
    assert item.kind == "chart" and item.chart["unit"] == "million euros"          # forgotten once, but it is the same metric


def test_half_empty_tables_are_not_shown():
    item = _chart_or_table("Energy", [figure("Electricity", "2025", "9,420", "megawatt hours"), figure("Electricity use", "2024", "11,310", "megawatt hours"),
                                      figure("Electricity use", "2025", "9,420", "megawatt hours"), figure("Gas use", "2024", "4,850", "MWh")], "table")
    assert item.kind == "chart" and item.chart["categories"] == ["2024", "2025"] and item.chart["series"] == [{"name": "Electricity use", "values": [11310, 9420]}]


@pytest.mark.parametrize("caption, title", [("Figure 4. Ground floor with the marked visitor route. Smaller rooms are not shown", "Ground floor with the marked visitor route"),
                                            ("Figure 2: Ratings", "Ratings"), ("3. attēls. Sasniegumi 2025. gadā", "Sasniegumi 2025. gadā")])
def test_picture_titles(caption, title):
    assert _title_of(caption) == title


def fact(n, heading):
    return Point(f"p{n}", f"Fact {n}", "", None, "", heading)


def test_the_same_chart_is_shown_once():
    figs = [figure("Income", "2025", "27.2", "million euros"), figure("Income", "2026", "28.4", "million euros")]
    drafts = [tidy.Draft("Income growth", "chart", [fact(1, "Outlook")], list(figs)), tidy.Draft("Other", points=[fact(2, "People"), fact(3, "People")]),
              tidy.Draft("Visitor and income forecasts", "chart", [fact(4, "Outlook")], list(figs))]
    tidy.once(drafts)
    assert [(d.title, len(d.points), len(d.figures)) for d in drafts] == [("Visitor and income forecasts", 2, 2), ("Other", 2, 0)]


def test_a_stranger_goes_home():
    drafts = [tidy.Draft("Forecast", points=[fact(1, "Outlook"), fact(2, "Outlook")]), tidy.Draft("Kelp", points=[fact(3, "Outlook"), *[fact(n, "Kelp") for n in (4, 5, 6)]]),
              tidy.Draft("Mixed", points=[fact(7, "A"), fact(8, "B"), fact(9, "B")])]
    tidy.send_home(drafts)
    assert [[p.id for p in d.points] for d in drafts] == [["p1", "p2", "p3"], ["p4", "p5", "p6"], ["p7", "p8", "p9"]]


def test_the_same_advice_in_other_words():
    assert _same_fact("Approve a yearly reserve of 0.8 million euros for replacing technical equipment starting in 2026", "Set aside 0.8 million euros every year for replacing technical equipment")
    assert not _same_fact("Online sales cost 0.4 million euros", "The new pumps cost 0.4 million euros")


def test_words_and_language_of_the_report():
    from app.content import Block, Document
    from app.summarize import wording
    text = "Sabiedrības apgrozījums 2025. gadā pieauga līdz 186 400 eiro, jo Igaunijā tika iznomātas divas jaunas laivas. Pārdošanas izmaksas samazinājās. Krājumu novērtēšana notiek pēc iegādes izmaksām."
    doc = Document("Pārskats", [Block("heading", "Rezultāti"), Block("paragraph", text)])
    lang = wording.language(doc)
    assert lang == "Latvian" and wording.language(Document("Report", [Block("paragraph", "Sales grew in the year.")])) == ""
    assert wording.foreign("The company rented out two boats in Estonia", lang) and not wording.foreign("Igaunijā iznomātas divas laivas", lang) and not wording.foreign("SIA Laiva 2025", lang)
    words = wording.Vocabulary(doc, lang)
    assert words.strange("Laivu noma palielina apgrozījumu") == [] and words.strange("Laivu īrējamība plūksmo apgrozījumu") == ["īrējamība", "plūksmo"]
    assert wording.Vocabulary(doc, "").strange("Anything goes") == []


def test_a_few_accounting_policies_are_enough():
    from app.summarize import wording
    from app.summarize.pipeline import Point
    points = [Point(f"p{i}", f"Fact {i}" + (" 20 %" if i == 7 else ""), "", None, "", "Krājumu novērtēšana" if i > 3 else "Rezultāti") for i in range(12)]
    kept = wording.fewer_policies(points)
    assert [p.id for p in kept if p.heading == "Rezultāti"] == ["p0", "p1", "p2", "p3"] and len(kept) == 8 and "p7" in [p.id for p in kept]


def test_idle_statements_and_loose_numbers():
    from app.summarize import wording
    assert all(map(wording.idle, ("Dokumentu sastādīja: ____________ vārds, uzvārds", "Kopā: 4 440 EUR", "Uzņēmums sadarbojas ar:", "PIELIKUMS NAV DERĪGS BEZ GALVENĀ DOKUMENTA")))
    assert not any(map(wording.idle, ("Aktīvi kopā: 4 440 EUR", "Total income grew to 5 million euros", "ES fondi un PVN")))
    assert wording.spaced("Preces 318452 EUR, Nr. 40009999999 Rīga, 1.25000 EUR") == "Preces 318\u00a0452 EUR, Nr. 40009999999 Rīga, 1.25000 EUR"


def test_rows_of_a_shown_statement_are_not_told_again():
    from app.content import Block, Document
    from app.render.plan import Item, Section
    from app.summarize import finance
    from app.summarize.pipeline import Point
    doc = Document("x", [Block("table", rows=[["Nauda", "21 340"]]), Block("paragraph", "Nauda 21 340 EUR ir bankā")])
    made = [Section("Bilance", 1, [Item("table", rows=[["", "2025"], ["Nauda", "21 340"]])])]
    points = [Point(f"p{i}", "Nauda: 21340 EUR" if i < 2 else f"Cits fakts {i}", "", None, "", "", 0 if i < 1 else 1) for i in range(6)]
    assert [p.id for p in finance.beyond(points, made, doc)] == ["p1", "p2", "p3", "p4", "p5"]
    assert finance.beyond(points[:3], made, doc) == points[:3]


def test_a_latvian_report_stays_latvian():
    import json

    from app.content import Block, Document
    from app.llm.base import LLM
    from app.models import JobOptions
    from app.summarize import summarize
    facts = ["Sabiedrības apgrozījums 2025. gadā pieauga līdz 186 400 eiro.", "Igaunijā tika iznomātas divas jaunas laivas.", "Pārdošanas izmaksas samazinājās par 3 procentiem.",
             "Vasarā strādāja četri darbinieki.", "Rīgas piestātnē ir vieta desmit laivām.", "Nākamajā gadā plānots iegādāties vēl vienu laivu."]
    doc = Document("Pārskats", [Block("heading", "Vadības ziņojums"), *[Block("paragraph", x) for x in facts]])

    class Mixed(LLM):
        name, context_tokens, max_output_tokens = "mixed", 8192, 2500

        def complete(self, system, user, most, schema=None, images=()):
            if "EXCERPT:" in user:
                assert "never in English" in user
                return json.dumps({"points": [{"text": "Two new boats were rented out in Estonia" if i == 1 else x, "quote": x, "topic": "The boats"} for i, x in enumerate(facts)], "figures": []})
            return json.dumps({"deck_title": "Gada pārskats", "deck_subtitle": "Laivu plūstamība", "mood": "calm", "slides": [
                {"type": "bullets", "point_ids": ["p1", "p2", "p3"], "title": "Apgrozījuma īrējamība pieaug"}, {"type": "bullets", "point_ids": ["p4", "p5", "p6"], "title": "Laivu skaits pieaug"}]})
    plan, _, _ = summarize(doc, Mixed(), JobOptions(), lambda *a: None, lambda: False)
    assert [s.title for s in plan.sections] == ["Vadības ziņojums", "Laivu skaits pieaug"] and plan.subtitle == ""
    assert [i.text for i in plan.sections[0].items][1] == "Igaunijā tika iznomātas divas jaunas laivas"


def test_a_number_is_never_split_over_two_lines(tmp_path):
    from pptx import Presentation

    from app.render import build_pptx
    from app.render.numbers import unbroken
    from app.render.plan import Item, Plan, Section
    assert unbroken("Kapitāls ir 2 800 EUR, in 2025 120 boats, 1 234 567,50 €, 5 %") == "Kapitāls ir 2\u00a0800\u00a0EUR, in 2025 120 boats, 1\u00a0234\u00a0567,50\u00a0€, 5\u00a0%"
    plan = Plan(title="Harbour", sections=[Section("Capital", items=[Item("bullet", "The capital is 2 800 EUR in 2 800 shares"), Item("bullet", "Another line without amounts")])])
    build_pptx(plan, None, tmp_path / "x.pptx", "tide")
    text = " ".join(s.text_frame.text for slide in Presentation(tmp_path / "x.pptx").slides for s in slide.shapes if s.has_text_frame)
    assert "2\u00a0800" in text and "2 800" not in text and plan.sections[0].items[0].text.count("\u00a0") == 0


def test_words_keep_a_distance_to_the_number_before_them():
    from app.helpers.base import Col, table_sheet
    sheet = table_sheet("x", [Col("Total", "money"), Col("Currency"), Col("Remark")], [[12.5, "EUR", "a"], [3.0, "EUR", "b"]])
    assert [b.indent for b in sheet.rows[1]] == [0, 1, 0] and sheet.rows[0][1].indent == 1
