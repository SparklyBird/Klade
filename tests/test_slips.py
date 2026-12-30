"""Payslips: one page for each employee, with the amounts of the calculation and what section 71 of the Labour Law asks for. All names are invented."""
import datetime
import io
import re
import zipfile

import pytest
import tabular
from docx import Document
from test_helpers import act, client, run, with_model  # noqa: F401 - client is a fixture
from test_pay import book, got

from app import pdf
from app.calc import rates

D = datetime.date


@pytest.fixture(autouse=True)
def december(monkeypatch):
    monkeypatch.setattr(rates, "today", lambda: D(2026, 12, 30))


def pages(blob: bytes) -> list:
    with pdf.Pdf(blob) as doc:
        return [" ".join(re.sub(r"[\u00a0\s]+", " ", p.text()).split()) for p in doc]


def firm(client, s):
    for k, v in {"name": "SIA Zaļā Osta", "reg": "40003000000", "city": "Rīga"}.items():
        s = act(client, s, do="firm", field=k, text=v)
    return s


def test_a_page_for_everybody(client):
    s = firm(client, run(client, "slips", [tabular.listed("salary")], window="lv"))
    h = s["helper"]
    assert h["count"] == 6 and h["calc"]["calc"] == "salary" and not h["hours"] and s["result"]["filename"] == "Algas lapiņas 2027-01.pdf"
    text = pages(got(client, s))
    assert len(text) == 6 and all("SIA Zaļā Osta" in t and "Reģ. Nr. 40003000000" in t and "Darba samaksas aprēķins 01.2027" in t for t in text)
    # Anna, 1650 with two dependants: 173.25 and 25.5% of 1650 - 173.25 - 550 - 2 * 260 = 406.75, less 200 in advance
    for part in ("Anna Bērziņa", "Bruto alga 1 650,00", "10,5 % 173,25", "25,5 % no 406,75 103,72", "Citi ieturējumi, avanss 200,00", "Ieturēts kopā 476,97", "Izmaksai 1 173,03 EUR", "23,59 % 389,24", "Darba devēja izmaksas kopā 2 039,60", "1 070,00 EUR (minimums"):
        assert part in text[0], part
    assert "9,25 %" in text[3] and "20,77 %" in text[3]                                                     # the pensioner has other rates
    for person, page in zip(h["people"], text):
        assert person["name"] in page and f"Izmaksai {person['net']:,.2f} EUR".replace(",", " ").replace(".", ",") in page
    with zipfile.ZipFile(io.BytesIO(got(client, s, "zip"))) as z:
        assert len(z.namelist()) == 6 and "Algas lapiņa 2027-01 Anna Bērziņa.pdf" in z.namelist() and "Jānis Kalns" in pages(z.read("Algas lapiņa 2027-01 Jānis Kalns.pdf"))[0]
    doc = Document(io.BytesIO(got(client, s, "word")))
    assert sum(p.paragraph_format.page_break_before is True for p in doc.paragraphs) == 5 and [c.text for c in doc.tables[1].rows[0].cells] == ["Bruto alga", "", "1\u00a0650,00"]
    assert got(client, s, "xlsx")[:2] == b"PK"


def test_hours_with_their_extras(client):
    s = run(client, "slips", [tabular.listed("hours")], window="en")
    text = pages(got(client, s))
    assert s["helper"]["hours"] and "Pay for hours 168 h" in text[1]
    for part in ("Hours in total 168", "Overtime hours 8", "Night hours 16", "Hours on public holidays 8", "Payslip 12.2026"):
        assert part in text[1], part
    nets = [p["net"] for p in s["helper"]["people"]]
    calc = run(client, "calc", [tabular.listed("hours")], window="en")["helper"]["sums"]
    assert round(sum(nets), 2) == next(x["value"] for x in calc if x["label"] == "Net")
    s = act(client, s, do="field", field="tax", text="no")
    assert s["helper"]["taxless"] and s["result"] is None


def test_codes_hours_and_who_gets_none(client):
    rows = [["Vārds, uzvārds", "Personas kods", "Amats", "Bruto alga", "Nostrādātās stundas", "Virsstundas"], ["Anna Bērziņa", "010190-12345", "Grāmatvede", 1500, 160, 0], ["Jānis Kalns", "020280-54321", "Noliktavas pārzinis", 1000, 152, 6], ["Anna Bērziņa", "030370-11111", "Apkopēja", 800, 80, None]]
    s = run(client, "slips", [book(rows, "Algas 2026-11.xlsx")], window="lv")
    h = s["helper"]
    assert {k: h["heads"][c] for k, c in h["cols"].items()} == {"name": "Vārds, uzvārds", "code": "Personas kods", "job": "Amats", "hours": "Nostrādātās stundas", "overtime": "Virsstundas"} and h["hours"]
    text = pages(got(client, s))
    assert "Personas kods 020280-54321 Noliktavas pārzinis" in text[1] and "Nostrādātās stundas kopā 152 Virsstundas 6" in text[1]
    with zipfile.ZipFile(io.BytesIO(got(client, s, "zip"))) as z:
        assert sorted(z.namelist()) == ["Algas lapiņa 2026-11 Anna Bērziņa 2.pdf", "Algas lapiņa 2026-11 Anna Bērziņa.pdf", "Algas lapiņa 2026-11 Jānis Kalns.pdf"]
    s = act(client, s, do="switch", row=1)
    assert s["helper"]["count"] == 2 and len(pages(got(client, s))) == 2
    s = act(client, s, do="column", field="code", column=-1)
    assert "Personas kods" not in pages(got(client, s))[0]
    s = act(client, s, do="lang", text="ru")
    assert "Расчётный лист 11.2026" in pages(got(client, s))[0] and s["result"]["filename"].startswith("Расчётные листы")
    net = s["helper"]["people"][0]["net"]
    s = act(client, s, do="field", field="children", text="1")
    assert round(s["helper"]["people"][0]["net"] - net, 2) == round(250 * 0.255, 2)                 # one dependant in 2026
    for body in (dict(do="column", field="shoe", column=1), dict(do="switch", row=77), dict(do="calc", text="vat"), dict(do="lang", text="xx"), dict(do="own", key="x", text="[Amats]")):
        assert client.post(f"/api/jobs/{s['id']}/helper", json=body).status_code >= 400


def test_the_firm_is_the_one_of_the_payment_file(client):
    firm(client, run(client, "slips", [tabular.listed("salary")]))
    s = run(client, "pay", [book([["Name", "IBAN", "Net"], ["Anna", "LV31UNLA0050000000002", 5]])])
    assert s["helper"]["payer"]["name"] == "SIA Zaļā Osta"


def test_a_table_without_salaries(client):
    s = run(client, "slips", [book([["Prece", "Krāsa"], ["Krēsls", "zils"], ["Galds", "balts"]], "a.xlsx")])
    assert s["helper"]["count"] == 0 and s["helper"]["calc"]["missing"] == ["gross"] and s["result"] is None


def test_the_chat(client, monkeypatch):
    says = [{"actions": [{"do": "off", "rows": "Jānis"}, {"do": "lang", "language": "en"}, {"do": "day", "day": "2026-12"}]}]
    with_model(monkeypatch, lambda system, user: says.pop(0))
    s = run(client, "slips", [tabular.listed("salary")], window="lv")
    client.post(f"/api/jobs/{s['id']}/chat", json={"text": "none for Jānis, in English, December"})
    import time
    for _ in range(600):
        s = client.get(f"/api/jobs/{s['id']}").json()
        if s["chat"][-1]["status"] != "working":
            break
        time.sleep(0.02)
    assert s["helper"]["count"] == 5 and "Payslip 12.2026" in pages(got(client, s))[0], s["chat"][-1]
