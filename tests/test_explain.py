"""Why a result changed, and the draft of a management report. The reports are invented."""
import io
import random
from types import SimpleNamespace

import openpyxl
import pytest
from docx import Document as Docx
from samples import make
from test_helpers import act, client, got, run, wait, with_model, word  # noqa: F401 - client is a fixture

from app.helpers import explain
from app.helpers.reporting import SAY
from app.helpers.sober import Truth, sentences, sober


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    return make(tmp_path_factory.mktemp("explain"))


@pytest.fixture
def report(client, files):
    return run(client, "explain", [("Gada pārskats 2025.docx", files["Gada pārskats 2025.docx"].read_bytes())], window="lv")


def text_of(client, s) -> str:
    return "\n".join(p.text for p in Docx(io.BytesIO(got(client, s))).paragraphs)


def test_every_line_that_changed_the_profit(report):
    h = report["helper"]
    facts = {f["key"]: f for f in h["facts"]}
    assert (facts["net"]["now"], facts["net"]["before"], facts["sales"]["now"], facts["short"]["now"]) == (11905, 13930, 186400, 27995)
    assert facts["grossm"]["shown"] == ["34.9\u00a0%", "36.1\u00a0%"] and facts["liquid"]["now"] == 1.76 and facts["net"]["change"].startswith("\u221214.5")
    assert round(sum(x["effect"] for x in h["bridge"]), 2) == 11905 - 13930 == h["result"]["now"] - h["result"]["before"]
    assert [x["name"] for x in h["bridge"]][:2] == ["Neto apgrozījums", "Pakalpojumu pašizmaksa"]


def test_the_draft_without_a_model(client, report):
    text = text_of(client, report)
    assert "2025. gadā neto apgrozījums bija 186\u00a0400\u00a0EUR, kas ir par 8.8\u00a0% vairāk nekā 2024. gadā (171\u00a0250\u00a0EUR)." in text and "Rezultāts samazinājās par 2\u00a0025\u00a0EUR." in text
    assert text.startswith("Vadības ziņojums") and "[Ko uzņēmums plāno nākamajā gadā]" in text and report["helper"]["gaps"] == 5
    doc = Docx(io.BytesIO(got(client, report)))
    assert any(r.font.highlight_color for p in doc.paragraphs for r in p.runs)
    wb = openpyxl.load_workbook(io.BytesIO(got(client, report, "xlsx")))
    assert wb.active["D2"].value == "=B2-C2" and wb.worksheets[1]["D3"].value == "=B3-C3"


def test_own_words(client, report):
    n = next(p["n"] for p in report["helper"]["parts"] if p["id"] == "future")
    s = act(client, report, do="text", n=n, text="Plānojam divas jaunas laivas.")
    assert s["helper"]["gaps"] == 4 and "divas jaunas laivas" in text_of(client, s)
    s = act(client, s, do="off", n=n)
    assert "divas jaunas laivas" not in text_of(client, s)
    s = act(client, s, do="back", n=n)
    assert "[Ko uzņēmums plāno nākamajā gadā]" in text_of(client, s) and s["undo"] == 3


def test_costs_written_without_a_minus(client):
    rows = [["", "Note", "2025", "2024"], ["Revenue", "1", "1 000", "900"], ["Cost of sales", "2", "600", "500"], ["Administration costs", "3", "150", "160"], ["Income tax", "4", "50", "40"], ["Net profit for the year", "", "200", "200"]]
    h = run(client, "explain", [("r.docx", word("# Profit and loss statement for 2025", "EUR", table=rows))])["helper"]
    assert {x["name"]: x["effect"] for x in h["bridge"]} == {"Revenue": 100, "Cost of sales": -100, "Administration costs": 10, "Income tax": -10}, h


def test_any_table_with_two_columns(client):
    s = run(client, "explain", [("sales.csv", "Town;March;April\nRīga;100;150\nLiepāja;80;20\nCēsis;30;31\n".encode())])
    h = s["helper"]
    assert h["heads"] == ["April", "March"] and [f["name"] for f in h["facts"]][:2] == ["Liepāja", "Rīga"] and not h["parts"] and s["result"]["kind"] == "xlsx"


def test_what_the_model_says_is_checked(client, files, monkeypatch):
    said = {"text": "Peļņa samazinājās par 2 025 EUR. Neto apgrozījums samazinājās. Izmaksas pieauga par 99 999 EUR. Pakalpojumu pašizmaksa bija lielāka par 11 820 EUR.", "quotes": ["This sentence is nowhere in the report."]}
    with_model(monkeypatch, lambda system, user: said if system.startswith("You explain to the owner") else {"text": "Neto apgrozījums 186 400 EUR."} if system.startswith("You edit") else {"found": "no", "quotes": [], "answer": "", "words": []})
    s = run(client, "explain", [("Gada pārskats 2025.docx", files["Gada pārskats 2025.docx"].read_bytes())], window="lv")
    why = s["helper"]["why"]
    assert why["text"].replace("\u00a0", " ") == "Peļņa samazinājās par 2 025 EUR. Pakalpojumu pašizmaksa bija lielāka par 11 820 EUR." and why["places"] == [] and s["warnings"], why
    n = next(p["n"] for p in s["helper"]["parts"] if p["id"] == "results")
    s = act(client, s, do="flow", n=n, text="īsāk")
    assert s["helper"]["helping"]["status"] == "done", s["helper"]["helping"]
    assert s["helper"]["parts"][n]["text"] == "Neto apgrozījums 186 400 EUR." and s["helper"]["parts"][n]["by"] == "ai"
    with_model(monkeypatch, lambda system, user: {"text": "Neto apgrozījums 777 EUR."})
    s = act(client, s, do="flow", n=n, text="īsāk")
    assert s["helper"]["helping"]["status"] == "error" and "changed a number" in s["helper"]["helping"]["error"]


def test_which_sentences_stay():
    facts = [{"name": "Sales", "row": "", "now": 100.0, "before": 90.0, "kind": "money"}, {"name": "Cash", "row": "", "now": 5.0, "before": 9.0, "kind": "money"}]
    keep = lambda text: sober(text, "100\n90\n5\n9\n10\n4", facts, [])
    assert keep("Sales rose by 10. Sales fell. Cash fell to 5. Cash increased. Sales came to 101.") == ["Sales rose by 10.", "Cash fell to 5."]
    assert keep("Sales rose while cash fell.") == ["Sales rose while cash fell."]


BIGGER = [{"key": "sales", "name": "Sales", "row": "Neto apgrozījums", "now": 900.0, "before": 700.0, "kind": "money"}, {"key": "net", "name": "Result of the year", "row": "Pārskata gada peļņa", "now": 80.0, "before": 60.0, "kind": "money"},
          {"key": "cash", "name": "Cash", "row": "Nauda", "now": 10.0, "before": 13.0, "kind": "money"}]
LINES = [{"name": "Neto apgrozījums", "effect": 200.0, "now": 900.0, "before": 700.0}, {"name": "Pārdotās produkcijas pašizmaksa", "effect": -170.0, "now": -770.0, "before": -600.0}, {"name": "Pārdošanas izmaksas", "effect": -15.0, "now": -45.0, "before": -30.0}, {"name": "Procentu maksājumi", "effect": 5.0, "now": -5.0, "before": -10.0}]


@pytest.mark.parametrize("text, true", [
    ("This growth was primarily driven by a significant increase in total revenue and a reduction in the cost of goods sold.", False),          # what a real model wrote beside costs that had grown
    ("This growth was driven by a significant increase in total revenue, while the cost of goods sold increased too.", True), ("Costs went down.", False), ("Costs grew, but sales grew more.", True), ("Higher sales raised the profit.", True), ("The cost of sales grew, which lowered the profit.", True),
    ("Lower interest payments helped the result.", True), ("Interest expenses increased.", False), ("The profit fell.", False), ("There was a drop in the profit.", False), ("Selling expenses fell and the profit rose.", False), ("Cash declined although the profit increased.", True),
    ("Peļņa pieauga, jo palielinājās apgrozījums, bet pašizmaksa samazinājās.", False), ("Peļņa pieauga, bet pašizmaksa arī palielinājās.", True), ("Visvairāk peļņu samazināja pašizmaksa.", True), ("Naudas atlikums palielinājās.", False), ("Pārdošanas izmaksas samazinājās.", False),
    ("Прибыль выросла, потому что выручка увеличилась.", True), ("Себестоимость снизилась.", False), ("Расходы сократились, а выручка выросла.", False)])
def test_what_rose_and_what_fell(text, true):
    assert bool(sober(text, "", BIGGER, LINES)) is true, Truth(BIGGER, LINES).check(text)


def test_sentences_that_say_nothing_are_left_out():
    text = "Sales grew. Overall, this means the company is generating more value from its core operations while managing its resources well."
    assert sober(text, "", BIGGER, LINES, strict=True) == ["Sales grew."] and len(sober(text, "", BIGGER, LINES)) == 2


OWN = ["# Vadības ziņojums", "SIA “Zilā laiva” pamatdarbība ir laivu noma. SIA “Zilā laiva” ir vienīgais nomas punkts Liepājā.", "# Darbība pārskata gadā", "Degvielas cenu kāpums palielināja uzņēmuma izmaksas.", "# Finanšu risku vadība", "Sabiedrība ir pakļauta kredītriskam.",
       "# Peļņas izlietojums", "Valde ierosina peļņu ieguldīt jaunās laivās.", "# Turpmākā attīstība", "2025. gadā apgrozījums bija 900 EUR. Uzņēmums plāno iegādāties divas laivas.", "# Notikumi pēc bilances datuma", "Pēc pārskata gada beigām nav bijuši būtiski notikumi.", "_________________ Anna Kalniņa"]


def test_what_the_report_says_itself_needs_no_model(client):
    table = [["", "Piezīme", "2025 EUR", "2024 EUR"], ["Neto apgrozījums", "1", "900", "700"], ["Pārdotās produkcijas pašizmaksa", "2", "(800)", "(620)"], ["Pārskata gada peļņa", "", "100", "80"]]
    h = run(client, "explain", [("Pārskats.docx", word("# Peļņas vai zaudējumu aprēķins par 2025. gadu", "EUR", *OWN, table=table))], window="en")["helper"]
    by = {p["id"]: p for p in h["parts"]}
    assert {k: by[k]["by"] for k in ("about", "risks", "events", "future", "profit")} == dict.fromkeys(("about", "risks", "events", "future", "profit"), "report") and h["gaps"] == 0, by
    assert by["about"]["text"] == "SIA “Zilā laiva” pamatdarbība ir laivu noma. SIA “Zilā laiva” ir vienīgais nomas punkts Liepājā." and by["future"]["text"] == "Uzņēmums plāno iegādāties divas laivas."
    assert h["why"]["text"].startswith("The result increased by 20") and "pašizmaksa (180" in h["why"]["text"] and [p["quote"] for p in h["why"]["places"]] == ["Degvielas cenu kāpums palielināja uzņēmuma izmaksas."]


def test_the_ai_may_not_turn_a_change_around(client, files, monkeypatch):
    with_model(monkeypatch, lambda system, user: {"text": "2025. gadā neto apgrozījums samazinājās un bija 186 400 EUR."} if system.startswith("You edit") else {"text": "", "found": "no", "quotes": [], "answer": "", "words": []})
    s = run(client, "explain", [("Gada pārskats 2025.docx", files["Gada pārskats 2025.docx"].read_bytes())], window="lv")
    n = next(p["n"] for p in s["helper"]["parts"] if p["id"] == "results")
    s = act(client, s, do="flow", n=n, text="")
    assert s["helper"]["helping"]["status"] == "error" and "turned a change around" in s["helper"]["helping"]["error"]


@pytest.mark.parametrize("lang", ["en", "lv", "ru"])
def test_sentences_of_klade_itself_are_true(lang):
    r = random.Random(7)
    rows = {"en": ("Turnover", "Cost of sales", "Selling expenses", "Interest"), "lv": ("Neto apgrozījums", "Laivu nomas pašizmaksa", "Pārdošanas izmaksas", "Procentu maksājumi"), "ru": ("Выручка", "Себестоимость", "Коммерческие расходы", "Процентные расходы")}[lang]
    for _ in range(200):
        amounts = [(r.randint(500, 900), r.randint(500, 900)), *((-r.randint(20, 200), -r.randint(20, 200)) for _ in range(3))]
        bridge = sorted(({"name": n, "now": float(a), "before": float(b), "effect": float(a - b)} for n, (a, b) in zip(rows, amounts) if a != b), key=lambda x: -abs(x["effect"]))
        net = {"key": "net", "name": SAY[lang]["facts"]["net"], "row": "", "kind": "money", "now": float(sum(a for a, _ in amounts)), "before": float(sum(b for _, b in amounts))}
        sales = {"key": "sales", "name": SAY[lang]["facts"]["sales"], "row": rows[0], "kind": "money", "now": float(amounts[0][0]), "before": float(amounts[0][1])}
        n = SimpleNamespace(money=lambda v, unit=True: f"{abs(v):.0f} EUR", lang=lang)
        text = explain._because(n, bridge, net, lang)
        assert text and not [x for x in sentences(text) if Truth([sales, net], bridge).check(x)[1]], text
