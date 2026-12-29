"""What the chat adds to a workbook: charts and tables on sheets of their own."""
import json
import re

import openpyxl
import pytest
from docx import Document as Docx

import annual_report
from app.convert import extra, gather, pieces
from app.convert.suit import Read, Suit, make
from app.convert.wishes import Tailor


class Says:
    context_tokens, max_output_tokens = 8192, 2500

    def __init__(self, *replies):
        self.replies, self.asked, self.schemas = list(replies), [], []

    def complete_json(self, system, user, max_tokens=0, schema=None, **_):
        self.asked.append(system + "\n" + user)
        self.schemas.append(schema)
        return self.replies.pop(0)


def do(*actions):
    return {"actions": list(actions)}


@pytest.fixture(scope="module")
def read(tmp_path_factory):
    folder = tmp_path_factory.mktemp("report")
    annual_report.build().save(folder / "Gada pārskats.docx")
    return Read.of(pieces.read(folder / "Gada pārskats.docx", ".docx", folder))


def number_of(read, start):
    return f"t{next(i for i, t in enumerate(read.tables, 1) if t.name.startswith(start))}"


def charts_in(path):
    """[(type, name, labels, values)] as they stand in the file"""
    import zipfile
    out = []
    with zipfile.ZipFile(path) as z:
        for n in sorted(x for x in z.namelist() if re.match(r"xl/charts/chart\d+\.xml", x)):
            x = z.read(n).decode("utf-8")
            out.append((re.search(r"<c:(barDir val=\"\w+|lineChart|pieChart)", x)[1], re.findall(r"<c:(?:cat|tx)>.*?<c:f>(.*?)</c:f>", x), re.findall(r"<c:val>.*?<c:f>(.*?)</c:f>", x)))
    return out


SOLD = {"do": "chart", "type": "column", "labels": "c1", "values": ["c2", "c3"], "rows": "all", "title": "Pārdošana"}


@pytest.mark.parametrize("kind, drawn", [("column", 'barDir val="col'), ("bar", 'barDir val="bar'), ("line", "lineChart"), ("pie", "pieChart")])
def test_a_real_chart_with_the_numbers_of_the_table(read, tmp_path, kind, drawn):
    t = number_of(read, "8. Neto apgrozījums")
    out = Tailor(read, Suit(), llm := Says(do({**SOLD, "table": t, "type": kind}))).run("a chart of the sales by country")
    assert out.done == ["New chart: Pārdošana"] and not out.failed and not out.elsewhere
    assert "- chart:" in llm.asked[0] and "- pins:" not in llm.asked[0] and '"pins"' not in json.dumps(llm.schemas[0]) and "a new table, a chart, a summary" not in llm.asked[0]
    made = make(read, out.version, None, file := tmp_path / "x.xlsx")
    last = made["sheets"][-1]
    assert last["kind"] == "added" and any(c and c.get("g") for r in last["rows"] for c in r)
    ws = openpyxl.load_workbook(file)[last["name"]]
    (what, names, values), = charts_in(file)
    assert what == drawn and len(values) == (1 if kind == "pie" else 2)
    first, end = map(int, re.search(r"\$(\d+):\$?\w*\$(\d+)", values[0]).groups())
    assert [ws.cell(r, 3).value for r in range(first, end + 1)] == ["Latvija", "Igaunija", "Somija"]        # the total stays out, it would make the others small
    table = next(x for x in read.tables if x.name.startswith("8. Neto"))
    assert [ws.cell(r, 4).value for r in range(first, end + 1)] == [r[1].number for r in table.values[:3]]


def test_only_some_rows(read):
    t = number_of(read, "Peļņas vai zaudējumu")
    ask = {**SOLD, "table": t, "rows": "Neto apgrozījums; Bruto peļņa"}
    table = read.tables[int(t[1:]) - 1]
    numbers = [f"c{c + 1}" for c in range(len(table.columns)) if extra.counts(table, c)]
    one = Tailor(read, Suit(), Says(do({**ask, "values": numbers}))).run("chart of turnover and gross profit").version.extras[0]
    assert len(one["labels"]) == 2 and len(one["series"]) == len(numbers) == 2 and not any(re.search("piez", s["name"], re.I) for s in one["series"])
    out = Tailor(read, Suit(), Says(do({**ask, "rows": "Atlantīda"}))).run("chart of Atlantis")
    assert out.version is None and out.failed[0].startswith("No row of")


def test_a_chart_for_each_table_and_the_look_stays_free(read, tmp_path):
    suit = Tailor(read, Suit(), Says(do({**SOLD, "table": "all"}))).run("a chart for each table").version
    assert 3 < len(suit.extras) < len(read.tables) and all(e["kind"] == "chart" for e in suit.extras) and not any(s["name"].startswith("Lpp") for e in suit.extras for s in e["series"])
    out = Tailor(read, suit, Says(do({"do": "main", "value": "darkgreen"}, {"do": "sheets", "as": "tables"}))).run("dark green, one sheet for each table")
    assert out.version.extras == suit.extras
    made = make(read, out.version, None, file := tmp_path / "x.xlsx")
    assert [s["kind"] for s in made["sheets"]].count("added") == 1 and len(charts_in(file)) == len(suit.extras)
    assert Tailor(read, out.version, Says(do({"do": "drop"}))).run("take the charts away").version.extras == ()
    assert Tailor(read, Suit(), Says(do({"do": "drop"}))).run("take the charts away").failed == ["There are no new sheets to take away."]
    assert Tailor(read, suit, Says(do({**SOLD, "table": "all"}))).run("a chart for each table").failed == ["It looks like this already."]


def test_no_pie_with_negative_slices(tmp_path):
    d = Docx()
    t = d.add_table(rows=4, cols=2)
    for r, row in enumerate((("Month", "Result"), ("May", "120"), ("June", "-40"), ("July", "75"))):
        for c, x in enumerate(row):
            t.cell(r, c).text = x
    d.save(tmp_path / "a.docx")
    read = Read.of(pieces.read(tmp_path / "a.docx", ".docx", tmp_path))
    out = Tailor(read, Suit(), Says(do({"do": "chart", "table": "t1", "type": "pie", "labels": "c1", "values": ["c2"], "rows": "all", "title": "Result"}))).run("a pie of the results")
    assert out.version.extras[0]["type"] == "bar" and out.failed == ["A pie cannot show numbers below zero, so there are bars instead."]


def test_no_chart_without_numbers(tmp_path):
    (tmp_path / "a.csv").write_text("Name,Town\nAnna,Riga\nJuris,Tartu\n", "utf-8")
    read = Read.of(pieces.read(tmp_path / "a.csv", ".csv", tmp_path))
    ask = {"do": "chart", "type": "column", "labels": "c1", "values": ["c2"], "rows": "all", "title": ""}
    assert "has no numbers for a chart" in Tailor(read, Suit(), Says(do({**ask, "table": "t1"}))).run("a chart").failed[0]
    assert Tailor(read, Suit(), Says(do({**ask, "table": "all"}))).run("charts").failed == ["The tables have no numbers for a chart."]


TEAM = ["Anna Bērziņa leads the workshop and signs the reports.", "Juris Kalns repairs engines since 2019.", "Ilze Ozola answers the phone."]


@pytest.fixture
def team(tmp_path):
    d = Docx()
    d.add_heading("Who does what", 1)
    for x in TEAM:
        d.add_paragraph(x)
    d.save(tmp_path / "team.docx")
    return Read.of(pieces.read(tmp_path / "team.docx", ".docx", tmp_path))


def test_a_table_out_of_sentences_holds_only_what_they_say(team, tmp_path):
    rows = [["Anna Bērziņa", "leads the workshop", ""], ["Juris Kalns", "repairs engines", "2019"], ["Ilze Ozola", "answers the phone", "2021"], ["Peter Pan", "flies", ""], ["Person", "Task", "Since"]]
    out = Tailor(team, Suit(), llm := Says(do({"do": "table", "about": "every person and the task"}), {"title": "People", "columns": ["Person", "Task", "Since"], "rows": rows})).run("a table of everyone and what they do")
    one, = out.version.extras
    assert one["heads"] == ["Person", "Task", "Since"] and one["rows"] == [rows[0], rows[1], ["Ilze Ozola", "answers the phone", ""]]       # 2021 and Peter Pan stand nowhere
    assert out.done == ["New sheet “People” with 3 rows from the document"] and "stayed empty" in out.failed[0] and TEAM[1] in llm.asked[1]
    made = make(team, out.version, None, tmp_path / "x.xlsx")
    ws = openpyxl.load_workbook(tmp_path / "x.xlsx")["People"]
    assert made["sheets"][-1]["name"] == "People" and "Juris Kalns" in [c.value for c in ws["A"]]


def test_a_table_about_something_that_is_not_there(team):
    out = Tailor(team, Suit(), Says(do({"do": "table", "about": "prices"}), {"title": "Prices", "columns": ["What", "Price"], "rows": [["Tires", "120"]]})).run("a table of all prices")
    assert out.version is None and out.failed == ["The document does not say anything about that, so there is no new table."]


@pytest.mark.parametrize("cell, stands", [("8", False), ("808", True), ("1240", True), ("1 240.00", True), ("124", False), ("5", False), ("Bērziņas", True), ("Riga", False), ("24 months", True), ("36 months", False)])
def test_what_stands_in_the_document(cell, stands):
    text = "The MC808 costs 1 240,00 EUR and U8 is 5.2 mm wide. Anna Bērziņa gives 24 months."
    from app.summarize.verify import pool_of
    assert gather._stands(cell, pool_of(text), {w[:5] for w in gather._words(text)}, " ".join(text.lower().split())) == stands


def test_a_long_document_is_read_in_parts(tmp_path):
    (tmp_path / "long.txt").write_text("\n\n".join(f"Station number {n} stands in village V{n} and has {n * 37} visitors, which is what the keeper wrote into the big green book in the evening." for n in range(100, 400)), "utf-8")
    read, said = Read.of(pieces.read(tmp_path / "long.txt", ".txt", tmp_path)), []

    class Copies(Says):
        def complete_json(self, system, user, max_tokens=0, schema=None, **_):
            text = user.split("TEXT\n")[1].split("\n\nWISH")[0]
            assert len(text) < 14_100
            return {"title": "Stations", "columns": ["Village", "Visitors"], "rows": [[m[1], m[2]] for m in re.finditer(r"village (V\d+) and has (\d+)", text)]}
    got, empty = gather.table(read.content, Copies(), "villages and visitors", said.append)
    assert len(got["rows"]) == 300 and not empty and got["heads"] == ["Village", "Visitors"] and said[0].startswith("Reading part 1 of ")


def test_a_pdf_gets_no_new_sheets(read):
    out = Tailor(read, Suit("pdf", "own"), llm := Says(do({"do": "new"}))).run("a chart of the sales")
    assert out.elsewhere == "write" and "NEW SHEETS" not in llm.asked[0] and "- new: it wants something" in llm.asked[0]


# ── columns that are calculated from others ──────────────────────────────────────────────────────
def test_a_new_column_from_the_numbers_of_a_table(read, tmp_path):
    t = number_of(read, "8. Neto apgrozījums")
    change = {"do": "calc", "table": t, "name": "Izmaiņas", "formula": "(c2 - c3) / c3", "show": "percent"}
    out = Tailor(read, Suit(), llm := Says(do(change))).run("how much more than the year before, in percent")
    heads = read.tables[int(t[1:]) - 1].heads
    assert not out.failed and out.done == [f"New column “Izmaiņas” = ([{heads[1]}] - [{heads[2]}]) / [{heads[2]}]"] and "Never calculate yourself" in llm.asked[0]
    more = Tailor(read, out.version, Says(do({"do": "calc", "table": t, "name": "Starpība", "formula": "c2-c3", "show": "amount"}))).run("and the difference")
    assert len(more.version.extras) == 1                        # the second column goes beside the first one
    make(read, more.version, None, tmp_path / "x.xlsx")
    ws, seen = openpyxl.load_workbook(tmp_path / "x.xlsx")["Aprēķins"], openpyxl.load_workbook(tmp_path / "x.xlsx", data_only=True)["Aprēķins"]
    assert [c.value for c in ws[1]][-2:] == ["Izmaiņas", "Starpība"]
    n = 0
    for row, values in zip(ws.iter_rows(min_row=2), seen.iter_rows(min_row=2, values_only=True)):
        if isinstance(values[1], (int, float)) and values[2]:
            assert row[-2].value == f'=IF(C{row[0].row}=0,"",(B{row[0].row}-C{row[0].row})/C{row[0].row})' and abs(values[-2] - (values[1] / values[2] - 1)) < 1e-9 and values[-1] == values[1] - values[2]
            n += 1
    assert n >= 3 and any(isinstance(r[0], str) and r[0].startswith("Kopā") for r in seen.iter_rows(values_only=True))         # the totals of the document are still there


def test_what_no_column_can_be(read):
    t = number_of(read, "8. Neto apgrozījums")
    for formula, why in (("c2 *", "Something is missing"), ("[Nowhere] * 2", "no column"), ("HYPERLINK(c1)", "does not know HYPERLINK")):
        out = Tailor(read, Suit(), Says(do({"do": "calc", "table": t, "name": "X", "formula": formula, "show": "amount"}))).run("a new column")
        assert why in out.failed[0] and not (out.version and out.version.extras)
    assert "PDF" in Tailor(read, Suit("pdf", "own"), Says(do({"do": "calc", "table": t, "name": "X", "formula": "c2*2", "show": "amount"}))).run("a new column").failed[0]


def test_a_share_leaves_the_totals_out(read):
    t = number_of(read, "8. Neto apgrozījums")
    out = Tailor(read, Suit(), Says(do({"do": "calc", "table": t, "name": "Daļa", "formula": "c2/TOTAL(c2)", "show": "percent"}))).run("the share of each country")
    from app.calc import work
    got = work.Result(work.Case(out.version.extras[0]["state"], "lv")).values["own0"]
    assert abs(sum(v for v in got if isinstance(v, float)) - 1) < 1e-9
