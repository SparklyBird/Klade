"""New names for files from what is in them. All files are invented."""
import io
import zipfile

import pytest
from samples import make
from test_helpers import act, client, got, run, with_model, word  # noqa: F401 - client is a fixture

from app import config


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    return make(tmp_path_factory.mktemp("names"))


NAMES = ("Invoice 1.docx", "Invoice.xml", "Receipt.pdf", "Statement.csv", "Contract.docx", "Gada pārskats 2025.docx")


def begin(client, files, *more, **options):
    return run(client, "names", [(f"scan{i:04}{files[n].suffix}", files[n].read_bytes()) for i, n in enumerate(NAMES)] + list(more), **options)


def test_names_and_folders(client, files):
    s = begin(client, files, ("copy.docx", files["Invoice 1.docx"].read_bytes()))
    rows = s["helper"]["rows"]
    assert [r["name"] for r in rows][:3] == ["2025-10-01 Harbour Tools 242 EUR.docx", "2025-10-01 Sail 121 EUR.xml", "2025-03-17 Kafejnica Pie Bakas 25,50.pdf"] and rows[-1]["name"] == "2025-10-01 Harbour Tools 242 EUR (2).docx" and rows[-1]["same"] == "scan0000.docx", [r["name"] for r in rows]
    assert rows[4]["name"] == "2024-03-12 Blue Boat Service contract.docx" and rows[5]["name"].startswith("2025 ")
    assert [r["kind"] for r in rows] == ["invoice", "invoice", "receipt", "statement", "contract", "report", "invoice"]
    with zipfile.ZipFile(io.BytesIO(got(client, s))) as z:
        assert z.read("2025-10-01 Harbour Tools 242 EUR.docx") == files["Invoice 1.docx"].read_bytes()
    s = act(client, s, do="folder", kind="kind")
    assert "Invoices/2025-10-01 Sail 121 EUR.xml" in zipfile.ZipFile(io.BytesIO(got(client, s))).namelist() and s["helper"]["folders"] == ["Annual reports", "Bank statements", "Contracts", "Invoices", "Receipts"]
    s = act(client, s, do="part", field="number")
    assert s["helper"]["rows"][0]["name"] == "2025-10-01 Harbour Tools HT-77 242 EUR.docx"
    s = act(client, s, do="name", n=1, text="My: own/name.xml")
    assert s["helper"]["rows"][1]["name"] == "My own name.xml"
    s = act(client, s, do="off", n=0)
    assert s["helper"]["rows"][0]["name"] == "scan0000.docx" and s["undo"] == 4


def test_saved_as_a_folder(client, files, monkeypatch, tmp_path):
    from app import server
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "Documents")
    shown = []
    monkeypatch.setattr(server, "show", lambda path, folder: shown.append(path))
    s = act(client, begin(client, files), do="folder", kind="year")
    assert client.post(f"/api/jobs/{s['id']}/open", json={}).status_code == 200
    assert shown[0].is_dir() and (shown[0] / "2025" / "2025-10-01 Harbour Tools 242 EUR.docx").is_file()


def test_letters_need_the_model(client, monkeypatch):
    letter = word("Riga clinic", "Letter of 03.02.2025 about the knee of the patient. Please come again in 2 weeks.")
    r = run(client, "names", [("a.docx", letter)])["helper"]["rows"][0]
    assert r["name"].endswith(".docx") and "Riga clinic" in r["name"]
    with_model(monkeypatch, lambda system, user: {"who": "Riga clinic", "what": "Letter about the knee", "date": "03.02.2025"})
    assert run(client, "names", [("a.docx", letter)])["helper"]["rows"][0]["name"] == "2025-02-03 Riga clinic Letter about the knee.docx"
    with_model(monkeypatch, lambda system, user: {"who": "Somebody Else Ltd", "what": "Bill of 999 EUR", "date": "01.01.1999"})
    assert "Somebody" not in (name := run(client, "names", [("a.docx", letter)])["helper"]["rows"][0]["name"]) and "999" not in name


def test_a_latvian_file_keeps_its_language_and_its_company(client):
    text = ["SIA Zilā Laiva", "Vienotais reģ. numurs 40009999991", "2025. gada pārskats", "Bilance un peļņas vai zaudējumu aprēķins ir sagatavoti eiro, un tie ir salīdzināmi ar iepriekšējo gadu.", "Neto apgrozījums pieauga, bet pašu kapitāls ir tāds pats kā gadu iepriekš. Pamatlīdzekļi ir novērtēti iegādes vērtībā."]
    s = run(client, "names", [("Pārskats.docx", word(*text))], window="en")
    assert s["helper"]["rows"][0]["name"] == "2025 Zilā Laiva Gada pārskats.docx", s["helper"]["rows"]
    s = run(client, "names", [("Pārskats.docx", word("SIA Zilā Laiva Vienotais reģ. Nr. 40009999991", *text[2:]))], window="ru")
    assert s["helper"]["rows"][0]["name"] == "2025 Zilā Laiva Gada pārskats.docx", s["helper"]["rows"]
