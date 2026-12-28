"""Accounts for invoices and payments. The numbers and names are invented, or the usual ones of Latvia."""
import csv
import io

import pytest
from samples import make
from test_helpers import act, book, client, got, run, send, wait, with_model  # noqa: F401 - client is a fixture

from app.helpers import accounts, chart


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    return make(tmp_path_factory.mktemp("accounts"))


def begin(client, files, *names, more=()):
    return run(client, "accounts", [*((n, files[n].read_bytes()) for n in names), *more])


def test_a_statement_and_its_invoices(client, files):
    s = begin(client, files, "Statement.csv", "Invoice 1.docx", "Invoice 2.docx")
    h = s["helper"]
    by = {(r["side"], r["party"]): r for r in h["rows"]}
    assert by["out", "Harbour Tools Ltd"]["account"] == "5310" and by["out", "Harbour Tools Ltd"]["by"] == "paid" and by["out", "Harbour Tools Ltd"]["ok"]
    assert by["out", "RIMI HYPER 12"]["account"] == "7770" and not by["out", "RIMI HYPER 12"]["ok"] and by["in", "SIA Laivu Nams"]["account"] == "" and h["open"] == 3
    row = next(r["row"] for r in h["rows"] if r["side"] == "buy")
    s = act(client, s, do="account", row=row, text="7110")          # both invoices of this supplier
    assert [r["account"] for r in s["helper"]["rows"] if r["side"] == "buy"] == ["7110", "7110"] and s["undo"] == 1
    wb = book(client, s)
    rows = [[c.value for c in r] for r in wb["Entries"].iter_rows(min_row=2)]
    entries = [(r[4], r[6], r[8]) for r in rows[:-1]]
    assert ("7110", "5310", 200) in entries and ("5721", "5310", 42) in entries and ("5310", "2620", 242) in entries and ("7770", "2620", 25.4) in entries
    assert wb["By account"]["C2"].value.startswith("=SUMIF('Entries'!$E$2")
    lines = list(csv.reader(io.StringIO(got(client, s, "csv").decode("utf-8-sig")), delimiter=";"))
    assert ["01.10.2025", "Harbour Tools Ltd", "HT-77", "7110", "5310", "200,00", "EUR"] in lines
    s = act(client, s, do="all")
    assert s["helper"]["ask"] == 1                                  # the one without an account
    again = begin(client, files, "Statement.csv")
    assert next(r for r in again["helper"]["rows"] if "RIMI" in r["party"])["by"] == "user"


def test_both_sides_are_the_same(files):
    rows = [{"side": side, "date": "2025-01-01", "party": "X", "what": "", "net": None, "vat": vat, "total": total, "currency": "EUR", "file": "", "pays": None, "account": "7110", "by": "", "ok": True} for side in accounts.SIDES for total, vat in ((121.0, 21.0), (-121.0, -21.0), (50.0, None), (0, None))]
    made = accounts.entries({"rows": rows, "fixed": chart.FIXED})
    assert all(v > 0 and d != c for _, d, c, v in made)
    for i, r in enumerate(rows):
        own = [(d, c, v) for k, d, c, v in made if k == i]
        assert round(sum(v for *_, v in own), 2) == abs(r["total"] or 0)
    assert [x[1:] for x in made if x[0] == 1] == [("5310", "7110", 100.0), ("5310", "5721", 21.0)]       # a credit note


def test_the_own_list_of_a_company(client, files):
    own = "Konts;Nosaukums\n" + "\n".join(f"{n};{t}" for n, t in (("2311", "Pircēji Latvijā"), ("2621", "Norēķinu konts Swedbank"), ("5311", "Piegādātāji Latvijā"), ("57211", "PVN"), ("6111", "Ieņēmumi no pamatdarbības"), ("7111", "Materiāli"), ("7711", "Telefons"), ("7761", "Degviela"), ("7771", "Citi"), ("7551", "Noma")))
    r = send(client, "accounts", [("Kontu plāns.csv", own.encode())])
    s = wait(client, r.json()["id"])
    assert s["status"] == "error" and "will remember it" in s["error"]
    s = begin(client, files, "Statement.csv")
    h = s["helper"]
    assert h["list"] == "Kontu plāns.csv" and h["fixed"] == {"bank": "2621", "suppliers": "5311", "buyers": "2311", "vat": "57211", "sales": "6111"} and len(h["accounts"]) == 10
    assert next(r for r in h["rows"] if "RIMI" in r["party"])["account"] == "7771" and next(r for r in h["rows"] if "Harbour" in r["party"])["account"] == "5311"
    s = act(client, s, do="fixed", field="bank", text="7551")
    assert s["helper"]["fixed"]["bank"] == "7551"
    s = act(client, s, do="forget")
    assert s["helper"]["list"] == "" and len(s["helper"]["accounts"]) == len(chart.USUAL)
    assert chart.of_table.__doc__ and client.post(f"/api/jobs/{s['id']}/helper", json={"do": "account", "row": 0, "text": "99"}).status_code == 400


def test_the_model_proposes(client, files, monkeypatch):
    script = with_model(monkeypatch, lambda system, user: {"items": [{"n": 1, "account": "8190"}, {"n": 2, "account": "0000"}, {"n": 77, "account": "7110"}]} if system.startswith("You help a bookkeeper") else {})
    s = begin(client, files, "Statement.csv")
    asked = next(c for c in script.calls if c.startswith("ACCOUNTS"))
    assert "received | SIA Laivu Nams | Salary | 1500.00" in asked and "RIMI" not in asked
    r = next(r for r in s["helper"]["rows"] if "Laivu" in r["party"])
    assert (r["account"], r["by"], r["ok"]) == ("8190", "ai", False)


def test_an_own_invoice_is_a_sale(client, files, monkeypatch):
    s = run(client, "bill")
    act(client, s, do="seller", field="name", text="Harbour Tools Ltd")
    s = begin(client, files, "Invoice 1.docx")
    r = s["helper"]["rows"][0]
    if r["side"] == "buy":                                          # the seller is remembered with the first finished invoice
        s = act(client, s, do="side", row=0)
        r = s["helper"]["rows"][0]
    assert (r["side"], r["account"]) == ("sell", "6110")
    rows = [[c.value for c in x] for x in book(client, s)["Entries"].iter_rows(min_row=2)]
    assert [(x[4], x[6], x[8]) for x in rows[:2]] == [("2310", "6110", 200), ("2310", "5721", 42)]
