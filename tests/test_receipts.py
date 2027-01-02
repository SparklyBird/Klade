"""Receipts of shops: from their words, from a PDF, and from photos. All of them are invented."""
from pathlib import Path

import pytest
from samples import RECEIPTS, make, receipt
from test_helpers import act, book, client, run, with_model  # noqa: F401 - client is a fixture
from test_scans import TESSDATA, needs_ocr

from app import ocr
from app.helpers import receipts


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    return make(tmp_path_factory.mktemp("receipts"))


def test_what_stands_on_a_receipt():
    a, b, c = map(receipts.one, RECEIPTS)
    assert (a["date"], a["shop"], a["net"], a["vat"], a["total"], a["paid"], a["category"], a["number"]) == ("2025-03-14", "SIA RIMI LATVIA", 12.88, 2.14, 15.02, "card", "food", "004521/3")
    assert a["what"].startswith("Kafija 500g, Siers Holandes") and "Atlaide" not in a["what"]
    assert (b["date"], b["net"], b["vat"], b["total"], b["paid"], b["category"], b["what"]) == ("2025-03-15", 55.14, 11.58, 66.72, "card", "transport", "Dīzeļdegviela miles, Kafija latte")
    assert (c["date"], c["shop"], c["net"], c["vat"], c["total"], c["paid"], c["category"], c["number"]) == ("2025-03-17", "Kafejnīca Pie Bākas", 22.77, 2.73, 25.5, "cash", "eating", "A-118")


@pytest.mark.parametrize("text, total, vat", [
    ("Harbour Hardware Ltd\nRope 12.50\nHammer 9.99\nSubtotal 22.49\nTOTAL GBP 22.49\nVAT 20% included 3.75\nCARD 22.49\n18/03/2025 10:05", 22.49, 3.75),
    ("ООО Маяк\nХлеб 2,00\nСыр 7,00\nИТОГ 9,00\nНДС 12% 0,96\nНАЛИЧНЫМИ 10,00\nСДАЧА 1,00\n18.03.2025", 9.0, 0.96),
    ("Veikals\nMaize 1,20\nKOPĀ PVN 0,13\nKOPĀ 1,20\nDatums 01.02.2025", 1.2, 0.13),
    ("Shop\nBread 3.00\n01.02.2025 10:00\nVISA 3.00", 3.0, None),
])
def test_totals_in_other_words(text, total, vat):
    row = receipts.one(text)
    assert (row["total"], row["vat"]) == (total, vat), row


def test_the_table(client, files):
    s = run(client, "receipts", [("Receipts.pdf", files["Receipts.pdf"].read_bytes()), ("Receipt.pdf", files["Receipt.pdf"].read_bytes()), ("Notes.txt", b"Only a letter about boats, without any amount in it at all.")])
    h = s["helper"]
    assert [(r["date"], r["total"], r["file"], r["leaf"]) for r in h["rows"]] == [("2025-03-14", 15.02, "Receipts.pdf", 1), ("2025-03-15", 66.72, "Receipts.pdf", 2), ("2025-03-17", 25.5, "Receipt.pdf", 3)]
    assert h["total"] == 107.24 and h["vat"] == 16.45 and all(r["box"] for r in h["rows"]) and h["failed"][0][0] == "Notes.txt" and h["pages"] and h["leaves"] == 3
    wb = book(client, s)
    assert wb.sheetnames == ["Expenses", "By category"] and wb["Expenses"]["H5"].value == "=SUM(H2:H4)" and wb["By category"]["A2"].value == "Fuel and transport"
    s = act(client, s, do="category", row=2, category="fun")
    assert s["helper"]["rows"][2]["category"] == "fun" and s["undo"] == 1
    s = act(client, s, do="set", row=0, field="total", text="16,02")
    assert s["helper"]["rows"][0]["net"] == 13.88 and s["helper"]["total"] == 108.24
    s = act(client, s, do="drop", row=1)
    assert len(s["helper"]["rows"]) == 2
    again = run(client, "receipts", [("Receipt.pdf", files["Receipt.pdf"].read_bytes())])
    assert again["helper"]["rows"][0]["category"] == "fun" and again["helper"]["rows"][0]["by"] == "user"          # remembered for this shop


def test_the_model_only_helps_with_words(client, files, monkeypatch):
    with_model(monkeypatch, lambda system, user: {"shop": "Kafejnīca “Pie Bākas”", "date": "01.01.2020", "total": "999,00", "vat": "1,00", "what": "pusdienas diviem", "category": "eating"})
    r = run(client, "receipts", [("Receipt.pdf", files["Receipt.pdf"].read_bytes())])["helper"]["rows"][0]
    assert (r["what"], r["total"], r["vat"], r["date"], r["category"]) == ("pusdienas diviem", 25.5, 2.73, "2025-03-17", "eating")


def test_the_same_receipt_twice(client, files):
    one = files["Receipt.pdf"].read_bytes()
    h = run(client, "receipts", [("a.pdf", one), ("b.pdf", one)])["helper"]
    assert h["look"] == 2 and all("twice" in r["why"]["shop"] for r in h["rows"])


@needs_ocr
@pytest.mark.parametrize("n, angle", [(0, 1.5), (1, -2), (2, 3)])
def test_photos(client, tmp_path, monkeypatch, n, angle):
    monkeypatch.setattr(ocr, "folder", lambda: Path(TESSDATA))
    receipt(photo := tmp_path / "photo.jpg", RECEIPTS[n], angle)
    r = run(client, "receipts", [("photo.jpg", photo.read_bytes())])["helper"]["rows"][0]
    want = receipts.one(RECEIPTS[n])
    assert [r[k] for k in ("date", "total", "vat", "category")] == [want[k] for k in ("date", "total", "vat", "category")], r


@pytest.mark.parametrize("mode, error", [("receipts", "This looks like an annual report, not like a receipt."), ("bank", "This looks like an annual report, not like a bank statement."), ("invoices", "This looks like an annual report, not like an invoice.")])
def test_a_report_is_none_of_these_in_any_format(client, files, mode, error):  # noqa: F811
    """As Excel a loan with its rate and its last day was taken for a payment of 5 euros."""
    report = files["Gada pārskats 2025.docx"]
    s = run(client, "convert", [(report.name, report.read_bytes())])
    sheet = client.get(f"/api/jobs/{s['id']}/download").content
    for name, data in (("Gada pārskats.xlsx", sheet), (report.name, report.read_bytes())):
        job = client.post("/api/jobs", data={"options": f'{{"mode": "{mode}"}}'}, files=[("source", (name, data))]).json()["id"]
        from test_helpers import wait
        s = wait(client, job)
        assert s["status"] == "error" and s["error"] == error, (name, s["error"])
