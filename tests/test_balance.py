"""Reconciliation statements: account cards, lists of invoices, bank statements, and who owes whom. All companies are invented."""
import datetime
import io
import random
import zipfile
from decimal import Decimal

import openpyxl
import pytest
from docx import Document
from test_helpers import act, client, run, with_model  # noqa: F401 - client is a fixture
from test_pay import book, got
from test_slips import pages

from app.calc import rates
from app.helpers import balance

D = datetime.date
CARD = [["Klients", "Datums", "Dokuments", "Debets", "Kredīts"], ["SIA Rīts", D(2025, 11, 20), "R-1", 300, None], ["SIA Rīts", D(2026, 1, 10), "R-2", 121, None], ["SIA Rīts", D(2026, 1, 25), "Maksājums", None, 300], ["Vakars, SIA", D(2026, 2, 1), "R-3", 60.5, None],
        ["SIA \"Vakars\"", D(2026, 3, 1), "Maksājums", None, 100], ["SIA Diena", D(2026, 4, 1), "R-4", 10, None], ["SIA Diena", D(2026, 4, 2), "Maksājums", None, 10], ["Kopā", None, None, 491.5, 410]]
SALES = [["Pircējs", "Rēķina Nr.", "Datums", "Summa bez PVN", "PVN", "Kopā"], ["SIA Rīts", "2026-101", D(2026, 10, 1), 100, 21, 121], ["SIA Vakars", "2026-102", D(2026, 10, 5), 200, 42, 242], ["SIA Rīts", "2026-103", D(2026, 11, 1), 50, 10.5, 60.5]]
BANK = [["Datums", "Partneris", "Maksājuma mērķis", "Summa"], [D(2026, 10, 10), "Rīts SIA", "Rēķins 2026-101", 121], [D(2026, 10, 20), "Jānis Kalns", "par rēķinu 2026-102", 100], [D(2026, 11, 3), "SIA Elektrība", "Rēķins 77", -45.2], [D(2026, 12, 3), "SIA Vakars", "daļēji", 42]]


@pytest.fixture(autouse=True)
def december(monkeypatch):
    monkeypatch.setattr(rates, "today", lambda: D(2026, 12, 30))


@pytest.mark.parametrize("a, b, same", [("SIA Rīts", "Rīts, SIA", True), ("SIA Rīts", "SIA Vakars", False), ("Harbour Tools Ltd", "Harbour Ropes Ltd", False), ("SIA Rīts", "SIA Rīts un dēli", True), ("SIA \"Rīts\"", "rīts sia", True), ("", "SIA Rīts", False), ("SIA", "AS", False), ("AB", "AB CD", False)])
def test_the_same_partner(a, b, same):
    assert balance._same(balance._words(a), balance._words(b)) is same and balance._same(balance._words(b), balance._words(a)) is same


def balances(s) -> dict:
    return {p["name"]: (p["before"], p["debit"], p["credit"], p["after"]) for p in s["helper"]["partners"]}


def test_an_account_card(client):
    s = run(client, "balance", [book(CARD, "Konts 2310.xlsx")], window="lv")
    assert s["helper"]["start"] == "2026-01-01" and s["helper"]["end"] == "2026-12-30" and s["helper"]["sells"]
    assert balances(s) == {"SIA Rīts": (300, 121, 300, 121), "Vakars, SIA": (0, 60.5, 100, -39.5), "SIA Diena": (0, 10, 10, 0)} and (s["helper"]["owed"], s["helper"]["owing"]) == (121, 39.5)
    for k, v in {"name": "SIA Zaļā Osta", "reg": "40003000000"}.items():
        s = act(client, s, do="firm", field=k, text=v)
    text = pages(got(client, s))
    assert len(text) == 3 and "Atlikums uz 01.01.2026 300,00" in text[0] and "10.01.2026 R-2 121,00" in text[0] and "Perioda apgrozījums 121,00 300,00" in text[0] and "Atlikums 30.12.2026 dienas beigās 121,00" in text[0]
    assert "parāds ir 121,00 EUR (viens simts divdesmit viens eiro un 00 centi)" in text[0] and "Parādnieks: SIA Rīts. Saņēmējs: SIA Zaļā Osta." in text[0]
    assert "Parādnieks: SIA Zaļā Osta. Saņēmējs: Vakars, SIA." in text[1] and "savstarpēju parādu nav" in text[2]
    with zipfile.ZipFile(io.BytesIO(got(client, s, "zip"))) as z:
        assert "Salīdzināšanas akts 2026-12-30 SIA Rīts.pdf" in z.namelist() and len(z.namelist()) == 3
    wb = openpyxl.load_workbook(io.BytesIO(got(client, s, "xlsx")))
    assert wb["Atlikumi"]["E2"].value == "=B2+C2-D2" and wb["Ieraksti"].max_row == 8 and wb["Atlikumi"]["E5"].value == "=SUM(E2:E4)"
    doc = Document(io.BytesIO(got(client, s, "word")))
    assert [c.text for c in doc.tables[1].rows[0].cells] == ["Datums", "Dokuments", "Debets", "Kredīts"] and any("Parādnieks: SIA Rīts" in p.text for p in doc.paragraphs)


def test_invoices_and_the_bank(client):
    s = run(client, "balance", [book(SALES, "Rēķini.xlsx"), book(BANK, "Izraksts.xlsx")], window="lv")
    h = s["helper"]
    assert h["sells"] and balances(s) == {"SIA Rīts": (0, 181.5, 121, 60.5), "SIA Vakars": (0, 242, 142, 100)}           # the number of the invoice says for whom somebody else has paid
    assert [(r["party"], r["amount"]) for r in h["loose"]] == [("SIA Elektrība", -45.2)]
    s = act(client, s, do="give", n=0, row=0)
    assert balances(s)["SIA Rīts"] == (0, 226.7, 121, 105.7) and not s["helper"]["loose"]


def test_a_supplier_is_the_other_way_round(client):
    rows = [["Piegādātājs", "Rēķina Nr.", "Datums", "Kopā", "Samaksāts", "Samaksas datums"], ["SIA Rīts", "77", D(2026, 5, 1), 121, 100, D(2026, 5, 9)], ["SIA Rīts", "78-K", D(2026, 6, 1), -21, None, None]]
    s = run(client, "balance", [book(rows, "Saņemtie.xlsx")], window="en")
    assert not s["helper"]["sells"] and balances(s) == {"SIA Rīts": (0, 121, 121, 0)}                                       # paid 100, and a credit note of 21
    assert "neither side owes" in pages(got(client, s))[0]
    s = act(client, s, do="side", text="sells")
    assert balances(s) == {"SIA Rīts": (0, 121, 121, 0)}
    s = act(client, s, do="before", n=0, text="50,5")
    assert balances(s)["SIA Rīts"] == (50.5, 121, 121, 50.5) and "SIA Rīts owes our company 50.50 EUR (" in pages(got(client, s))[0]


def test_period_who_and_the_partners_columns(client):
    s = run(client, "balance", [book(CARD, "a.xlsx")], window="en")
    s = act(client, s, do="end", text="2026-01-15")
    assert balances(s) == {"SIA Rīts": (300, 121, 0, 421)}
    s = act(client, s, do="start", text="2025-01-01")
    s = act(client, s, do="end", text="2026-12-31")
    assert balances(s)["SIA Rīts"] == (0, 421, 300, 121)
    s = act(client, s, do="only", n=1)
    assert s["helper"]["count"] == 1 and s["result"]["filename"] == "Reconciliation statement 2026-12-31 Vakars, SIA.pdf"
    s = act(client, s, do="theirs", off=False)
    assert "Your debit Your credit" in pages(got(client, s))[0]
    s = act(client, s, do="name", n=1, text="SIA Vakars un dēli")
    assert "SIA Vakars un dēli" in pages(got(client, s))[0]
    s = act(client, s, do="all")
    assert s["helper"]["count"] == 3
    s = act(client, s, do="lang", text="ru")
    assert "Акт сверки взаимных расчётов" in pages(got(client, s))[0]
    for body in (dict(do="end", text="soon"), dict(do="switch", n=99), dict(do="before", n=0, text="much"), dict(do="give", n=0, row=5), dict(do="side", text="x")):
        assert client.post(f"/api/jobs/{s['id']}/helper", json=body).status_code >= 400


def test_long_accounts_go_over_several_pages(client):
    r = random.Random(4)
    rows, whole = [["Customer", "Date", "Document", "Debit", "Credit"]], Decimal(0)
    for i in range(140):
        v = Decimal(r.randint(1, 99999)) / 100
        up = r.random() < 0.6
        whole += v if up else -v
        rows.append(["Harbour Tools Ltd", D(2026, 1, 1) + datetime.timedelta(days=i), f"No {i}", float(v) if up else None, None if up else float(v)])
    s = run(client, "balance", [book(rows, "card.xlsx")], window="en")
    text = pages(got(client, s))
    assert Decimal(str(balances(s)["Harbour Tools Ltd"][3])) == whole and len(text) > 2 and all(f"Page {n} of {len(text)}" in t for n, t in enumerate(text, 1)) and "Date Document Debit Credit" in text[1]


def test_only_a_bank_statement_is_not_enough(client):
    from test_helpers import send, wait
    r = send(client, "balance", [("a.csv", "Datums;Informācija;Summa\n01.10.2026;Kafija;-5,00\n02.10.2026;Alga;100,00\n".encode())])
    s = wait(client, r.json()["id"])
    assert s["status"] == "error" and "no invoices" in s["error"]


def test_the_chat(client, monkeypatch):
    says = [{"actions": [{"do": "only", "rows": "Rīts"}, {"do": "to", "day": "2026-01-31"}]}]
    with_model(monkeypatch, lambda system, user: says.pop(0))
    s = run(client, "balance", [book(CARD, "a.xlsx")], window="lv")
    client.post(f"/api/jobs/{s['id']}/chat", json={"text": "tikai Rīts uz 31. janvāri"})
    import time
    for _ in range(600):
        s = client.get(f"/api/jobs/{s['id']}").json()
        if s["chat"][-1]["status"] != "working":
            break
        time.sleep(0.02)
    assert s["helper"]["count"] == 1 and s["helper"]["end"] == "2026-01-31" and "Parādnieks: SIA Rīts" in pages(got(client, s))[0], s["chat"][-1]
