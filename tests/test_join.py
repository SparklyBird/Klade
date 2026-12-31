"""Many tables become one: every row has to arrive, in the right column, and the sums have to be formulas that say the same."""
import datetime
import io

import openpyxl
import pytest
from test_helpers import act, book, client, run, send, wait, word  # noqa: F401 - client is a fixture
from test_swap import data

from app.helpers import join

D = datetime.date


def sheet(*tables, names=()) -> bytes:
    wb = openpyxl.Workbook()
    for i, rows in enumerate(tables):
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.title = names[i] if names else f"Sheet{i + 1}"
        for r in rows:
            ws.append(r)
        for row in ws.iter_rows(min_row=2):
            for c in row:
                if isinstance(c.value, D):
                    c.number_format = "dd.mm.yyyy"
                elif isinstance(c.value, float):
                    c.number_format = "#,##0.00"
    return data(wb)


JAN = [["Datums", "Klients", "Summa", "PVN"], [D(2027, 1, 5), "SIA Alfa", 100.5, 21.1], [D(2027, 1, 9), "SIA Beta", 200.0, 42.0], ["Kopā", None, 300.5, 63.1]]
FEB = [["Klients", "Datums", "Summa EUR", "PVN", "Piezīme"], ["SIA Alfa", D(2027, 2, 1), 50.0, 10.5, "steidzami"], ["SIA Gamma", D(2027, 2, 3), 70.25, 14.75, None]]
MAR = [["Date", "Customer", "Amount", "VAT"], [D(2027, 3, 1), "SIA Beta", 1000.0, 210.0], [D(2027, 3, 1), "SIA Beta", 1000.0, 210.0]]


def three():
    return [("Pārdošana marts 2027.xlsx", sheet(MAR)), ("Pārdošana janvāris 2027.xlsx", sheet(JAN)), ("Pārdošana februāris 2027.xlsx", sheet(FEB))]


def rows_of(ws):
    return [[c.value.date() if isinstance(c.value, datetime.datetime) else c.value for c in r] for r in ws.iter_rows()]


def test_three_months_become_one_table(client):
    job = run(client, "join", three(), window="lv")
    v = job["helper"]
    assert [t["file"].split()[1] for t in v["tables"]] == ["janvāris", "februāris", "marts"]                 # in the order of the year
    assert [c["name"] for c in v["columns"]] == ["Datums", "Klients", "Summa", "PVN", "Piezīme"]
    assert v["columns"][2]["at"] == [2, 2, 2] and v["columns"][4]["at"] == [-1, 4, -1]
    assert v["count"] == 6 and v["twice"] == 1
    wb = book(client, job)
    rows = rows_of(wb["Kopā"])
    assert rows[0] == ["Fails", "Datums", "Klients", "Summa", "PVN", "Piezīme"]
    assert rows[1] == ["Pārdošana janvāris 2027", D(2027, 1, 5), "SIA Alfa", 100.5, 21.1, None]
    assert rows[3] == ["Pārdošana februāris 2027", D(2027, 2, 1), "SIA Alfa", 50, 10.5, "steidzami"]
    assert rows[7][:4] == ["Kopā", None, None, "=SUM(D2:D7)"]
    by = rows_of(wb["Pa failiem"])
    assert by[0] == ["Fails", "Rindas", "Summa", "PVN"] and by[1][2].startswith("=SUMIF('Kopā'!$A$2:$A$7,$A2,")
    assert [r["rows"] for r in v["sums"]][0][0] == ["Pārdošana janvāris 2027", "2", "300,50", "63,10"]


def test_what_can_be_changed(client):
    job = run(client, "join", three(), window="en")
    see = lambda **b: act(client, job, **b)["helper"]
    assert see(do="once")["count"] == 5
    assert see(do="once")["count"] == 6
    v = see(do="by", column=0)
    assert v["sums"][1]["rows"] == [["2027-01", "2", "300.50", "63.10"], ["2027-02", "2", "120.25", "25.25"], ["2027-03", "2", "2,000.00", "420.00"], ["Total", "6", "2,420.75", "508.35"]]
    v = see(do="by", column=1)
    assert [r[0] for r in v["sums"][1]["rows"]] == ["SIA Alfa", "SIA Beta", "SIA Gamma", "Total"]
    v = see(do="order", column=2)
    assert [r[3] for r in v["sample"]] == ["50.00", "70.25", "100.50", "200.00", "1,000.00", "1,000.00"]
    v = see(do="switch", n=1)
    assert v["count"] == 4 and [c["name"] for c in v["columns"]] == ["Datums", "Klients", "Summa", "PVN"] and v["by"] == 1
    v = see(do="switch", n=1)
    assert v["count"] == 6 and v["columns"][4]["name"] == "Piezīme"
    v = see(do="name", n=2, text="Amount")
    assert v["heads"][3] == "Amount"
    v = see(do="column", n=3)
    assert "PVN" not in v["heads"]
    v = see(do="move", n=2, column=0)
    assert v["heads"][1] == "Amount" and v["by"] == 2 and v["order"] == 0
    v = see(do="place", n=0, row=0, column=3)                   # the VAT of January goes into the amounts, its amounts get their own column
    assert v["columns"][0]["at"][0] == 3 and v["columns"][-1]["name"] == "Summa" and v["columns"][-1]["at"] == [2, -1, -1]
    v = see(do="source")
    assert v["heads"][0] == "Amount"
    for bad in ({"do": "place", "n": 0, "row": 9, "column": 0}, {"do": "place", "n": 0, "row": 0, "column": 40}, {"do": "into", "n": 0, "column": 1}, {"do": "column", "n": 99}, {"do": "name", "n": 0, "text": " "}, {"do": "nothing"}):
        assert client.post(f"/api/jobs/{job['id']}/helper", json=bad).status_code == 400, bad


def test_two_columns_become_one(client):
    a, b = [["Produkts", "Gab."], ["Skrūve", 5]], [["Artikula nosaukums", "Gab."], ["Nagla", 7]]
    job = run(client, "join", [("a.xlsx", sheet(a)), ("b.xlsx", sheet(b))], window="lv")
    v = job["helper"]
    assert [c["name"] for c in v["columns"]] == ["Produkts", "Gab.", "Artikula nosaukums"]
    v = act(client, job, do="into", n=2, column=0)["helper"]
    assert [r[1:] for r in v["sample"]] == [["Skrūve", "5"], ["Nagla", "7"]]


def test_the_sheets_of_one_file(client):
    job = run(client, "join", [("Gads.xlsx", sheet(JAN, FEB, [["Paskaidrojums", "Autors"], ["Viss kārtībā", "Anna"]], names=["Janvāris", "Februāris", "Info"]))], window="lv")
    v = job["helper"]
    assert [t["off"] for t in v["tables"]] == [False, False, True] and v["count"] == 4
    assert {r[0] for r in v["sample"]} == {"Janvāris", "Februāris"}


def test_csv_word_and_numbers_that_are_names(client):
    csv = "Kods;Nosaukums;Cena\n00123;Āmurs;12,50\n00124;Knaibles;7,125\n".encode("utf-8")
    doc = word("Preces", table=[["Kods", "Nosaukums", "Cena"], ["00200", "Zāģis", "1 012,30"], ["00201", "Urbis", "99,00"]])
    job = run(client, "join", [("1.csv", csv), ("2.docx", doc)], window="lv")
    ws = book(client, job)["Kopā"]
    rows = rows_of(ws)
    assert [str(r[1]) for r in rows[1:5]] == ["00123", "00124", "00200", "00201"]
    assert [r[3] for r in rows[1:5]] == [12.5, 7.125, 1012.3, 99]
    assert job["helper"]["sample"][1][3] == "7,125"


def test_files_with_nothing_in_common(client):
    job = run(client, "join", [("a.xlsx", sheet([["Aa", "Bb"], [1, 2]])), ("b.xlsx", sheet([["Cc", "Dd"], [3, 4]]))])
    assert job["helper"]["count"] == 2 and len(job["helper"]["columns"]) == 4


def test_no_table_at_all(client):
    r = send(client, "join", [("a.docx", word("Only words."))])
    assert "no table" in wait(client, r.json()["id"])["error"]
    job = run(client, "join", [("a.docx", word("Only words.")), ("b.xlsx", sheet(JAN))])
    assert "a.docx holds no table." in job["warnings"]


@pytest.mark.parametrize("a, b, same", [("Summa", "Summa EUR", True), ("Datums", "Date", True), ("Klients", "customer", True), ("Quarter 1", "Quarter 2", False), ("PVN", "PVN summa", True), ("Nosaukums", "Adrese", False), ("Reģ. Nr.", "Reģ. nr", True), ("2025", "2026", False), ("Debets", "Kredīts", False), ("", "", True), ("Dzimšanas datums", "Datums", False)])
def test_names_of_columns(a, b, same):
    assert (join._like(a, b) >= 0.8) == same


def test_the_formulas_come_to_the_same(client, tmp_path):
    """Counted again by hand, as Excel would"""
    job = run(client, "join", three(), window="en")
    act(client, job, do="by", column=0)
    wb = book(client, job)
    main, month = rows_of(wb["Together"]), wb["By month"]
    assert month["C2"].value == "=SUMIFS('Together'!$D$2:$D$7,'Together'!$B$2:$B$7,\">=\"&DATE(2027,1,1),'Together'!$B$2:$B$7,\"<\"&DATE(2027,2,1))"
    assert sum(r[3] for r in main[1:7]) == 2420.75


def test_very_long_tables(client, monkeypatch):
    monkeypatch.setattr(join, "MOST", 7000)
    many = [["Nr.", "Summa"], *[[i, i / 4] for i in range(1, 5201)]]
    job = run(client, "join", [(f"{k}.xlsx", sheet(many)) for k in range(2)])
    assert job["helper"]["count"] == 7000 and job["warnings"] == ['"Sheet1" is very large. Only its first 5000 rows were read.', "The table is very long. Only its first 7000 rows are in the file."]


def test_a_file_name_like_a_formula(client):
    job = run(client, "join", [("=1+1.xlsx", sheet(JAN)), ("a [x] *.xlsx".replace("*", "'"), sheet(FEB))], window="en")
    wb = openpyxl.load_workbook(io.BytesIO(client.get(f"/api/jobs/{job['id']}/download").content))
    assert wb["Together"]["A2"].data_type == "s"
