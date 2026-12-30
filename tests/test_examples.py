"""What the README promises about the files in the examples folder."""
import io
import json
import os
import re
import shutil
from pathlib import Path

import openpyxl
import pytest
from docx import Document as Docx
from test_helpers import act, client, got, run  # noqa: F401 - client is a fixture

from app import config, pdf
from app.convert import pieces
from app.convert.suit import Read, Suit, make

ROOT = Path(__file__).resolve().parent.parent
README, GUIDE = (ROOT / "README.md").read_text("utf-8"), (ROOT / "docs" / "guide.md").read_text("utf-8")


def files(*names):
    return [(n, (ROOT / "examples" / n).read_bytes()) for n in names]


def pages(f):
    with pdf.open(f) as doc:
        return [p.lined_up() for p in doc]


def test_every_file_and_picture_is_there():
    for name in re.findall(r"`([^`]+\.(?:docx|csv|pdf|eml))`", README):
        assert (ROOT / "examples" / name).is_file() or f"becomes `{name}`" in README, name
    for link in re.findall(r"\]\((?!http)([^)#]+)\)", README + (ROOT / "docs" / "guide.md").read_text("utf-8").replace("../", "")):
        assert (ROOT / link).exists(), link


def test_the_examples_are_what_the_script_writes(tmp_path, monkeypatch):
    import make_examples
    monkeypatch.setattr(make_examples, "FOLDER", tmp_path / "x")
    make_examples.main()
    text = lambda f: [p.text for p in Docx(f).paragraphs] + [c.text for t in Docx(f).tables for r in t.rows for c in r.cells] if f.suffix == ".docx" else pages(f) if f.suffix == ".pdf" else [r for r in openpyxl.load_workbook(f).active.iter_rows(values_only=True)] if f.suffix == ".xlsx" else f.read_text("utf-8").split()
    made = sorted((tmp_path / "x").iterdir())
    assert [f.name for f in made] == sorted(f.name for f in (ROOT / "examples").iterdir()) and all(text(f) == text(ROOT / "examples" / f.name) for f in made)


def test_totals_become_formulas(tmp_path):
    read = Read.of(pieces.read(ROOT / "examples" / "Annual report 2025.docx", ".docx", tmp_path))
    make(read, Suit("xlsx", look="word"), None, tmp_path / "x.xlsx")
    ws = openpyxl.load_workbook(tmp_path / "x.xlsx").worksheets[0]
    assert ws["A32"].value == "Turnover" and ws["C32"].value == 286400 and ws["C33"].value == -171200 and ws["A34"].value == "Gross profit" and ws["C34"].value == "=SUM(C32:C33)" and "`=SUM(C32:C33)`" in README


def test_the_salaries(client):  # noqa: F811
    h = run(client, "calc", files("Salaries January 2027.xlsx"))["helper"]
    assert (h["calc"], h["day"], h["count"]) == ("salary", "2027-01-01", 5) and {s["label"]: s["value"] for s in h["sums"]}["Net"] == 4763.23 and "Salaries January 2027.xlsx" in README


def test_payday_and_who_owes_whom(client):  # noqa: F811
    s = run(client, "pay", files("Payments January 2027.xlsx"))
    assert s["helper"]["count"] == 3 and [r["name"] for r in s["helper"]["rows"] if r["why"]] == ["Mary Baker"] and "payment to Mary Baker stays out" in README
    s = run(client, "slips", files("Salaries January 2027.xlsx"))
    assert s["helper"]["count"] == 5 and s["result"]["filename"] == "Payslips 2027-01.pdf"
    s = run(client, "balance", files("Account card.xlsx"))
    assert {p["name"]: p["after"] for p in s["helper"]["partners"]} == {"Morning Ltd": 121, "Evening Ltd": -39.5, "Noon Ltd": 0} and "Morning Ltd owes 121.00, Evening Ltd has paid 39.50 too much" in README


def test_paid_or_not(client):  # noqa: F811
    s = run(client, "paid", files("Invoice HT-77.docx", "Invoice HT-81.docx", "Bank statement.csv"))
    text = json.dumps(s["helper"]["rows"])
    rows = {r["number"]: r for r in s["helper"]["rows"]}
    assert (rows["HT-77"]["status"], rows["HT-81"]["status"], rows["HT-81"]["total"]) == ("paid", "late", 423.5) and "2025-10-10" in json.dumps(s["helper"]), text


def test_the_bank_statement_adds_up(client):  # noqa: F811
    h = run(client, "bank", files("Bank statement.csv"))["helper"]
    assert h["count"] == 6 and "HT-77" in README


def test_letters_dates_and_private_data(client):  # noqa: F811
    s = run(client, "letters", files("Reminder letter.docx", "Customers.csv"))
    text = "\n".join(p.text for p in Docx(io.BytesIO(got(client, s))).paragraphs)
    assert text.count("Kind regards") == 3 and "your invoice BH-204 of 160,00 euro was due on 04.10.2025. Please pay it by 31.10.2025." in text and "{" not in text
    rows = json.dumps(run(client, "dates", files("Rental agreement.docx"))["helper"]["rows"])
    assert '"monthly": 5' in rows and "2027-03-07" in rows
    text = "\n".join(p.text for p in Docx(io.BytesIO(got(client, run(client, "hide", files("Rental agreement.docx"))))).paragraphs)
    assert "by director [Person 1] for [Company 1]" in text and "Anna" not in text and "20000001" not in text


def test_two_versions_and_next_year(client):  # noqa: F811
    from test_helpers import wait
    parts = files("Annual report 2025 - draft.docx", "Annual report 2025.docx")
    r = client.post("/api/jobs", data={"options": json.dumps({"mode": "compare"})}, files=[("source" if not i else "others", f) for i, f in enumerate(parts)])
    a = wait(client, r.json()["id"])["audit"]
    assert len([n for n in a["numbers"] if n["x"] != n["z"]]) == 3 and len(a["texts"]) == 9 and "Three amounts and nine sentences are different" in README
    doc = Docx(io.BytesIO(got(client, run(client, "next", files("Annual report 2025.docx")))))
    assert doc.paragraphs[0].text == "Annual report 2026" and [c.text for c in doc.tables[1].rows[1].cells] == ["Turnover", "3", "", "286,400"]


def test_the_letter_with_mistakes(client):  # noqa: F811
    s = run(client, "proof", files("Letter with typing mistakes.docx"), task="proof")
    words = {c["to"] for x in s["helper"]["items"] for c in x["changes"]}
    assert words == {"The", "every", "before", "often", "opened", "receive"}, words


def test_just_say_it(client):  # noqa: F811
    ask = lambda text, name: [(x["job"], x["language"]) for x in client.post("/api/plan", json={"text": text, "files": [{"name": name, "kind": ""}]}).json()["steps"]]
    assert ask("hide the names, then translate it into Latvian", "Rental agreement.docx") == [("hide", ""), ("translate", "Latvian")] and "**hide the names, then translate it into Latvian**" in README
    assert ask("correct the mistakes and make a PDF", "Letter with typing mistakes.docx") == [("proof", ""), ("pdf", "")] and "correct the mistakes and make a PDF" in GUIDE


def test_the_numbers_explained(client):  # noqa: F811
    h = run(client, "explain", files("Annual report 2025.docx"))["helper"]
    text = "\n".join(p["text"] for p in h["parts"]).replace("\u00a0", " ")
    quote = next(x for x in README.split("\n") if x.startswith("> In 2025 turnover"))[2:]
    assert quote in text and "[What the board proposes to do with the profit of 31,900 EUR]" in text and "The board expects turnover to grow by 5% to 7% in 2026." in text and h["result"]["shown"].replace("\u00a0", " ") == "9,500 EUR"
    assert sum(b["effect"] for b in h["bridge"]) == 9500


def test_receipts_and_accounts(client):  # noqa: F811
    h = run(client, "receipts", files("Receipts.pdf"))["helper"]
    assert [(r["date"], r["vat"], r["total"], r["paid"]) for r in h["rows"]] == [("2025-10-14", 1.99, 13.55, "card"), ("2025-10-15", 11.08, 63.82, "card"), ("2025-10-17", 2.73, 25.5, "cash")]
    h = run(client, "accounts", files("Bank statement.csv", "Invoice HT-77.docx", "Invoice HT-81.docx"))["helper"]
    names, got_ = dict(h["accounts"]), {(r["party"], r["total"], r["side"]): r["account"] for r in h["rows"]}
    for who, total, account in (("Harbour Tools Ltd", 242.0, "5310"), ("Anna Miller", 1420.0, "5610"), ("Northport Bank", 4.5, "7750")):
        assert got_[who, total, "out"] == account and f"| {total:,.2f} | {account} {names[account]} |" in README, (who, names[account])


def test_contract_form_and_names(client):  # noqa: F811
    h = run(client, "contract", files("Rental agreement.docx"))["helper"]
    assert {r["topic"] for r in h["rows"]} == {"term", "price", "deposit", "notice"} and set(h["missing"]) == {"penalty", "liability", "dispute"}
    got_ = {f["label"]: f["value"] for f in run(client, "form", files("Application form.docx", "Rental agreement.docx"))["helper"]["fields"]}
    assert [got_[k] for k in ("Company name", "Registration number", "Address", "E-mail", "Phone")] == ["Blue Harbour Ltd", "40009999982", "Harbour Street 5, Northport", "anna@blueharbour.example", "+371 20000001"]
    new = {r["old"]: r["name"] for r in run(client, "names", files(*(f.name for f in sorted((ROOT / "examples").iterdir()) if "scan" not in f.name)))["helper"]["rows"]}
    assert new["Invoice HT-77.docx"] == "2025-10-01 Harbour Tools 242 EUR.docx" and new["Invoice HT-77.docx"] in README
    assert new["Receipts.pdf"] == "2025-10-14 Receipts 102,87 EUR.pdf" and new["Customers.csv"] == "Customers.csv" and new["E-mail from a customer.eml"] == "2025-10-20 Tom Fisher Berth for next summer.eml"


def test_another_town_in_two_files(client):  # noqa: F811
    s = run(client, "swap", files("Annual report 2025.docx", "Rental agreement.docx"), request="Northport -> Southport")
    assert [f["count"] for f in s["helper"]["files"]] == [2, 1] and s["helper"]["changed"] == 2


@pytest.mark.skipif(not os.getenv("KLADE_TESSDATA"), reason="KLADE_TESSDATA is not set")
def test_the_scan_becomes_a_word_file(client):  # noqa: F811
    shutil.copytree(os.environ["KLADE_TESSDATA"], config.HOME / "tessdata", dirs_exist_ok=True)
    d = Docx(io.BytesIO(got(client, run(client, "word", files("Price list - scan.pdf")))))
    assert [p.text for p in d.paragraphs if p.style.name.startswith("Heading")] == ["Price list 2026", "How to book"]
    assert [[c.text for c in r.cells] for r in d.tables[0].rows][1:] == [["Rowing boat", "4", "12.00", "55.00"], ["Pedal boat", "4", "15.00", "70.00"], ["Sailing boat", "6", "38.00", "190.00"], ["Motor boat, 15 hp", "5", "45.00", "230.00"]]


@pytest.mark.parametrize("name", ["Klade.bat", "klade.sh", "install-local-model.bat", "test-everything.bat", "docs/guide.md"])
def test_files_the_readme_names(name):
    assert (ROOT / name).is_file() and name in README


def test_what_the_app_knew_under_its_old_name_moves_along(tmp_path, monkeypatch):
    from app import config
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert config.home() == tmp_path / ".klade" and not (tmp_path / ".klade").exists()
    (tmp_path / ".tldeck" / "recent").mkdir(parents=True)
    (tmp_path / ".tldeck" / "settings.json").write_text("{}", "utf-8")
    assert config.home() == tmp_path / ".klade" and (tmp_path / ".klade" / "settings.json").is_file() and (tmp_path / ".klade" / "recent").is_dir() and not (tmp_path / ".tldeck").exists()
    (tmp_path / ".tldeck").mkdir()                              # both are there: the new one counts, nothing is lost
    assert config.home() == tmp_path / ".klade" and (tmp_path / ".tldeck").is_dir()
    (tmp_path / ".klade").rename(tmp_path / "away")

    def busy(self, to):
        raise PermissionError("in use")
    monkeypatch.setattr(Path, "rename", busy)
    assert config.home() == tmp_path / ".tldeck"                # still open somewhere: next time


def test_nothing_is_called_by_its_old_name():
    """Only the places that take over what was there before."""
    allowed = {"app/config.py", "app/jobs.py", "frontend/src/moved.js", "tests/everything.py", "tests/test_examples.py", "tests/hands.py"}
    for f in ROOT.rglob("*"):
        name = f.relative_to(ROOT).as_posix()
        if f.is_file() and f.suffix in (".py", ".md", ".jsx", ".js", ".json", ".bat", ".sh", ".yml", ".html", ".css", ".csv") and not re.match(r"\.venv|\.git/|frontend/node_modules|app/static/assets|test-|samples", name) and name not in allowed:
            assert "tldeck" not in f.read_text("utf-8", "ignore").lower(), name
