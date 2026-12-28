"""The chat beside every job. The model is a script that picks actions, everything else is done by Klade."""
import io
import json
import time

import openpyxl
import pytest
from samples import make
from test_helpers import act, book, client, got, run, wait, with_model, word  # noqa: F401 - client is a fixture

from app.helpers import talk
from app.util import UserError


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    return make(tmp_path_factory.mktemp("talk"))


def begin(client, files, mode, *names, **helper):
    return run(client, mode, [(n, files[n].read_bytes()) for n in names], **helper)


def says(client, monkeypatch, job, text, *actions):
    """(the job, what the chat answered, what the model saw)"""
    script = with_model(monkeypatch, lambda system, user: {"actions": list(actions)} if system.startswith(("You carry out", "You change how")) else {"found": "yes", "quotes": QUOTES, "answer": "The fee is 1 450.00 euro."})
    r = client.post(f"/api/jobs/{job['id']}/chat", json={"text": text})
    assert r.status_code == 200, r.text
    for _ in range(600):
        s = client.get(f"/api/jobs/{job['id']}").json()
        if not s["chatting"]:
            return s, s["chat"][-1], script.calls[0] if script.calls else ""
        time.sleep(0.05)
    raise AssertionError(s)


QUOTES = ["The fee of 1 450.00 euro is paid by the 5th day of each month."]


def test_words_and_numbers_name_rows():
    rows = ["RIMI HYPER 12 RĪGA | food", "Maxima Latvija | food", "SIA Ziemeļu Vārti | rent", "Elektrum 2 | power"]
    assert talk.found(rows, "rimi") == [0] and talk.found(rows, "Rimi; maxima") == [0, 1] and talk.found(rows, "ziemelu varti") == [2]
    assert talk.found(rows, "2-3") == [1, 2] and talk.found(rows, "rows 1 and 4") == [0, 3] and talk.found(rows, "all") == [0, 1, 2, 3] and talk.found(rows, "visi") == [0, 1, 2, 3]
    assert talk.found(rows, "maksima") == [1] and talk.found(rows, "lidl") == [] and talk.found(rows, "") == [] and talk.found(rows, "17") == []
    assert talk.found(rows, "elektrum 2") == [3] and talk.found(rows, "Ziemeļu Vārtiem") == [2]


def test_all_payments_of_a_shop(client, files, monkeypatch):
    s = begin(client, files, "bank", "Statement.csv")
    s, e, asked = says(client, monkeypatch, s, "all Rimi payments are office shopping", {"do": "category", "rows": "rimi", "category": "shopping"})
    assert e["status"] == "done" and e["done"] == ["RIMI HYPER 12: Shopping"], e
    assert "RIMI HYPER 12 | 1 payments | -25.40 | food" in asked and "REQUEST: all Rimi" in asked
    assert next(g for g in s["helper"]["groups"] if "RIMI" in g["name"])["category"] == "shopping" and s["undo"] == 1
    s, e, _ = says(client, monkeypatch, s, "undo")
    assert e["done"] == ["Last change undone"] and next(g for g in s["helper"]["groups"] if "RIMI" in g["name"])["category"] == "food" and s["undo"] == 0
    s, e, _ = says(client, monkeypatch, s, "how much went out in October?", {"do": "count", "rows": "all", "category": "any", "from": "2025-10-01", "to": "2025-10-31", "how": "sum", "amount": "out"})
    assert e["done"] == ["2 rows, together 267,40 (01.10.2025 – 31.10.2025)"] and s["undo"] == 0
    s, e, _ = says(client, monkeypatch, s, "largest?", {"do": "count", "rows": "", "category": "any", "from": "", "to": "", "how": "largest", "amount": "in"})
    assert e["done"] == ["Largest: SIA Laivu Nams, 1\u00a0500,00, 12.10.2025"], e
    s, e, _ = says(client, monkeypatch, s, "lidl is food", {"do": "category", "rows": "lidl", "category": "food"}, {"do": "cannot", "why": "Es to nevaru."})
    assert e["failed"] == ["Nothing in the list fits “lidl”."] and e["answer"] == "Es to nevaru."


def test_invoices_keep_their_numbers_while_rows_go(client, files, monkeypatch):
    s = begin(client, files, "invoices", "Invoice 1.docx", "Invoice 2.docx", "Invoice.xml")
    names = [r["number"] for r in s["helper"]["rows"]]
    s, e, _ = says(client, monkeypatch, s, "take out 1 and set the supplier of 3", {"do": "drop", "rows": "1"}, {"do": "set", "rows": "3", "field": "supplier", "value": "Boat Works"}, {"do": "set", "rows": "1", "field": "supplier", "value": "x"})
    assert [r["number"] for r in s["helper"]["rows"]] == names[1:] and s["helper"]["rows"][1]["supplier"] == "Boat Works" and e["failed"] == ["This row is not there any more."], e
    assert s["undo"] == 1 and book(client, s).active["C3"].value == "Boat Works"
    s, e, _ = says(client, monkeypatch, s, "small ones first", {"do": "order", "by": "total", "way": "up"})
    totals = [r["total"] for r in s["helper"]["rows"]]
    assert totals == sorted(totals) and e["done"] == ["Sorted: Total"] and "_i" not in json.dumps(s["helper"])


def test_the_other_lists(client, files, monkeypatch):
    s = begin(client, files, "paid", "Ledger.xlsx", "Statement.csv")
    s, e, asked = says(client, monkeypatch, s, "HT-78 was paid with the Rimi payment, R-12 not at all", {"do": "pay", "rows": "HT-78", "payment": "rimi"}, {"do": "unpay", "rows": "HT-77"}, {"do": "count", "rows": "all", "state": "open", "from": "", "to": "", "how": "number", "amount": "total"})
    assert [r["status"] for r in s["helper"]["rows"]][:2] == ["late" if s["helper"]["rows"][0]["status"] == "late" else "open", "part"] and "PAYMENTS" in asked and len(e["done"]) + len(e["failed"]) == 3, e
    s = begin(client, files, "letters", "Letter.docx", "Customers.csv")
    s, e, _ = says(client, monkeypatch, s, "only Morning", {"do": "only", "rows": "morning"}, {"do": "use", "place": "Date", "column": "none"})
    assert s["helper"]["skip"] == [1] and s["helper"]["use"]["Date"] == -1, e
    s, e, _ = says(client, monkeypatch, s, "nobody", {"do": "without", "rows": "all"})
    assert e["failed"] == ["Then nobody would get a letter."]
    s = begin(client, files, "match", "Ledger.xlsx", "Supplier.csv")
    s, e, asked = says(client, monkeypatch, s, "compare by the supplier", {"do": "key", "list": "first", "column": "Supplier"})
    assert s["helper"]["key"][0] == 2 and "RESULT: 1 rows are the same" in asked, asked


def test_dates_and_private_data(client, files, monkeypatch):
    s = begin(client, files, "dates", "Contract.docx")
    count = len(s["helper"]["rows"])
    s, e, _ = says(client, monkeypatch, s, "remind me two weeks before and add the birthday", {"do": "remind", "days": 14}, {"do": "add", "name": "Birthday", "date": "01.02.2030"}, {"do": "off", "rows": "1"})
    assert s["helper"]["before"] == 14 and len(s["helper"]["rows"]) == count + 1 and s["helper"]["rows"][-1]["name"] == "Birthday" and s["helper"]["rows"][0]["off"] and b"Birthday" in got(client, s), e
    s, e, _ = says(client, monkeypatch, s, "what is the fee?", {"do": "ask", "question": "What is the fee?"})
    assert "1 450.00" in e["quote"] and e["file"] == "Contract.docx" and not e["done"], e
    s = begin(client, files, "hide", "Contract.docx")
    s, e, _ = says(client, monkeypatch, s, "bars, and the word harbour", {"do": "style", "as": "bars"}, {"do": "hide", "words": "Payment"}, {"do": "show", "rows": "", "kind": "companies"}, {"do": "show", "rows": "Payment", "kind": ""})
    assert s["helper"]["style"] == "bars" and next(o for o in s["helper"]["items"] if o["text"] == "Payment")["off"] and all(o["off"] for o in s["helper"]["items"] if o["kind"] == "company"), e


def test_pages(client, files, monkeypatch):
    s = begin(client, files, "pages", "Report.pdf", "Contract.pdf")
    s, e, asked = says(client, monkeypatch, s, "last page first, page 2 out, turn 3", {"do": "move", "rows": "4", "after": 0}, {"do": "drop", "rows": "2"}, {"do": "turn", "rows": "3", "to": "left"})
    assert [(x["p"], x["turn"]) for x in s["helper"]["pages"]] == [(4, 0), (1, 0), (3, 270)] and "Annual Report 2025" in asked, e
    s, e, _ = says(client, monkeypatch, s, "one file for each", {"do": "split", "every": 1, "after": ""}, {"do": "numbers", "on": "yes"})
    assert s["helper"]["cuts"] == [1, 2] and s["helper"]["numbers"]
    s, e, _ = says(client, monkeypatch, s, "only the first", {"do": "keep", "rows": "1"})
    assert [x["p"] for x in s["helper"]["pages"]] == [4] and e["done"] == ["Only these pages are left: 1"]


def test_an_invoice_from_a_sentence(client, monkeypatch):
    s = run(client, "bill")
    s, e, _ = says(client, monkeypatch, s, "3 hours of consulting for SIA Morning at 50, 14 days", {"do": "party", "who": "buyer", "field": "name", "value": "SIA Morning"}, {"do": "add", "name": "Consulting", "count": "3", "unit": "st", "price": "50", "rate": ""},
                   {"do": "add", "name": "Travel", "count": "1", "unit": "", "price": "20,50", "rate": "12%"}, {"do": "set", "field": "days", "value": "30"}, {"do": "set", "field": "days", "value": "soon"})
    h = s["helper"]
    assert [(r["name"], r["count"], r["price"], r["rate"]) for r in h["rows"]] == [("Consulting", "3", "50", "21"), ("Travel", "1", "20.5", "12")] and h["buyer"]["name"] == "SIA Morning", h["rows"]
    assert e["failed"] == ["This is not a number."] and e["done"][0] == "Buyer: SIA Morning" and h["due"] > h["date"]
    s, e, _ = says(client, monkeypatch, s, "consulting costs 60", {"do": "change", "rows": "consulting", "name": "", "count": "", "unit": "", "price": "60", "rate": ""}, {"do": "drop", "rows": "2"})
    assert [(r["name"], r["price"]) for r in s["helper"]["rows"]] == [("Consulting", "60")], e


def test_corrections_and_next_year(client, files, monkeypatch):
    s = begin(client, files, "proof", "Mistakes.docx", task="proof")
    assert s["helper"]["items"], s["helper"]
    s, e, _ = says(client, monkeypatch, s, "nothing", {"do": "off", "rows": "all"})
    assert s["helper"]["used"] == 0, e
    s, e, _ = says(client, monkeypatch, s, "again", {"do": "on", "rows": "1"}, {"do": "swap", "old": "harbour", "new": "marina"})
    assert s["helper"]["used"] >= 1 and any("marina" in x["new"] for x in s["helper"]["items"]), e
    s = begin(client, files, "next", "Gada pārskats 2025.docx")
    s, e, asked = says(client, monkeypatch, s, "leave the first", {"do": "off", "rows": "1"}, {"do": "text", "rows": "2", "text": "Mans teikums 2026."})
    assert s["helper"]["texts"][0]["off"] or any(t["off"] for t in s["helper"]["texts"]), e
    assert any(t["new"] == "Mans teikums 2026." for t in s["helper"]["texts"]) or e["failed"], e


def test_checks_and_comparisons(client, files, monkeypatch):
    s = begin(client, files, "check", "Gada pārskats 2025.docx")
    n = len(s["audit"]["findings"])
    if n:
        s, e, _ = says(client, monkeypatch, s, "the first one is right", {"do": "right", "rows": "1"})
        assert len(s["audit"]["findings"]) == n - 1 and len(s["audit"]["okay"]) == 1, e
        s, e, _ = says(client, monkeypatch, s, "undo")
        assert len(s["audit"]["findings"]) == n, e
    s = begin(client, files, "compare", "Report.docx", "Report draft.docx")
    s, e, asked = says(client, monkeypatch, s, "what changed?", {"do": "cannot", "why": "Two numbers."})
    assert e["answer"] == "Two numbers." and "What changed between two files" in asked


def test_who_has_no_chat(client, files, monkeypatch):
    s = begin(client, files, "bank", "Statement.csv")
    assert client.post(f"/api/jobs/{s['id']}/chat", json={"text": "  "}).status_code == 422
    r = client.post(f"/api/jobs/{s['id']}/chat", json={"text": "hello"})           # no model is set up
    assert r.status_code == 200
    time.sleep(0.5)
    e = client.get(f"/api/jobs/{s['id']}").json()["chat"][-1]
    assert e["status"] == "error" and e["failed"][0].startswith("This needs the AI")


def test_new_sheets_come_back_with_the_file(client, files, monkeypatch):
    r = client.post("/api/jobs", files={"source": ("Door sensor.pdf", files["Door sensor.pdf"].read_bytes())}, data={"options": json.dumps({"mode": "convert", "output": "xlsx", "sheet": {}})})
    s = wait(client, r.json()["id"])
    assert any("circuit diagram" in w for w in s["warnings"])
    s, e, asked = says(client, monkeypatch, s, "make a chart for each ic with its pin connections", {"do": "pins", "parts": "ICs"})
    names = lambda s: [x["name"] for x in client.get(f"/api/jobs/{s['id']}/sheets").json()]
    assert e["done"] == ["The sheet “IC pins” shows this already"] and "REQUEST: make a chart for each ic" in asked and names(s)[-3:] == ["Parts", "IC pins", "Pin list"]
    s, e, _ = says(client, monkeypatch, s, "take the new sheets away", {"do": "drop"})
    assert e["done"] == ["New sheets taken away"] and "IC pins" not in names(s)
    s, e, _ = says(client, monkeypatch, s, "the pins of J2", {"do": "pins", "parts": "J2"})
    assert e["done"] == ["Pins of J2, read from the lines of the drawing"] and names(s)[-2:] == ["Pins", "Pin list"]
    s, e, _ = says(client, monkeypatch, s, "undo")
    assert "Pins" not in names(s)
    s = client.post(f"/api/jobs/{s['id']}/redo").json()
    s = wait(client, s["id"])
    assert "Pins" in names(s)
    r = client.post(f"/api/jobs/{s['id']}/suit", data={"options": json.dumps({"look": "ocean", "paper": "same", "layout": "tables", "live": True}), "kind": "xlsx", "style_key": ""})
    assert r.status_code == 200
    s = wait(client, s["id"])
    assert names(s)[-2:] == ["Pins", "Pin list"]
    time.sleep(0.3)
    client.delete(f"/api/jobs/{s['id']}")
    s = wait(client, client.post(f"/api/recent/{s['id']}").json()["id"])
    assert names(s)[-2:] == ["Pins", "Pin list"]
    book = openpyxl.load_workbook(io.BytesIO(client.get(f"/api/jobs/{s['id']}/download").content))
    assert any(c.value == "R3, U2 7 (B)" or c.value == "U2 7 (B), R3" for r in book["Pins"].iter_rows() for c in r)


def test_the_chat_comes_back_with_the_file(client, files, monkeypatch):
    s = begin(client, files, "bank", "Statement.csv")
    s, e, _ = says(client, monkeypatch, s, "rimi", {"do": "category", "rows": "rimi", "category": "fun"})
    client.delete(f"/api/jobs/{s['id']}")
    s = client.post(f"/api/recent/{s['id']}").json()
    s = wait(client, s["id"])
    assert s["chat"][-1]["done"] == e["done"] and next(g for g in s["helper"]["groups"] if "RIMI" in g["name"])["category"] == "fun"
