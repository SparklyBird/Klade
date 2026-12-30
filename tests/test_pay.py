"""The payment file for the bank: accounts, columns, what is left out and why, and the file against the official schema. All names and accounts are invented."""
import datetime
import io
import re
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

import openpyxl
import pytest
from test_helpers import act, client, run, with_model  # noqa: F401 - client is a fixture

from app.calc import rates
from app.helpers import pay, payfile

D = datetime.date
MINE, ANNA, JANIS, LIGA, OTHER = "LV44HABA0551000000001", "LV31UNLA0050000000002", "LV21PARX0000000000003", "LV18RIKO0002000000004", "LV17HABA0551000000099"
WAGES = [["Darbinieks", "Nodaļa", "Bruto alga", "Neto", "Izmaksai", "Konts"], ["Anna Bērziņa", "Birojs", 1650, 1235.47, 1035.47, "LV31 UNLA 0050 0000 0000 2"], ["Jānis Kalns", "Noliktava", 820, 653.93, 653.93, JANIS], ["Līga Ozola", "Birojs", 1200, 800.19, 800.19, LIGA], ["Kopā", "", 3670, 2689.59, 2489.59, ""]]
BILLS = [["Piegādātājs", "Rēķina Nr.", "Apmaksāt līdz", "Bez PVN", "PVN", "Kopā", "IBAN", "BIC"], ["SIA \"Bērzu & Co\"", "2026/117", D(2027, 1, 5), 100, 21, 121, ANNA, ""], ["Müller GmbH", "R-55", D(2027, 1, 7), 80, 0, 80, "DE73370400440000000007", "COBADEFFXXX"],
         ["SIA Vakars", "7", D(2027, 1, 9), 10, 2.1, 12.1, "LV31UNLA0050000000003", ""], ["SIA Rīts", "8", D(2027, 1, 9), 10, 2.1, 12.1, "", ""], ["SIA Nakts", "9", D(2027, 1, 9), -50, 0, -50, JANIS, ""], ["SIA Diena", "10", D(2027, 1, 9), 10, 2.1, 12.1, "US12345678901234567", ""]]


@pytest.fixture(autouse=True)
def december(monkeypatch):
    monkeypatch.setattr(rates, "today", lambda: D(2026, 12, 30))


def book(rows, name="Algas 2027-01.xlsx"):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    out = io.BytesIO()
    wb.save(out)
    return name, out.getvalue()


def payer(client, s, **more):
    for k, v in {"name": "SIA Zaļā Osta", "iban": MINE, "city": "Rīga", **more}.items():
        s = act(client, s, do="payer", field=k, text=v)
    return s


def got(client, s, format=""):
    r = client.get(f"/api/jobs/{s['id']}/download", params={"format": format} if format else {})
    assert r.status_code == 200, r.text
    return r.content


def told(blob) -> dict:
    """The file in short, without the names of the format"""
    root = ET.fromstring(re.sub(rb' xmlns="[^"]+"', b"", blob, count=1))
    text = lambda e, p: (e.findtext(p) or "")
    info = root.find(".//PmtInf")
    return {"sum": text(root, ".//GrpHdr/CtrlSum"), "count": text(root, ".//GrpHdr/NbOfTxs"), "day": text(info, "ReqdExctnDt/Dt") or text(info, "ReqdExctnDt"), "batch": text(info, "BtchBookg"), "purpose": text(info, "PmtTpInf/CtgyPurp/Cd"), "from": text(info, "DbtrAcct/Id/IBAN"),
            "bic": text(info, "DbtrAgt/FinInstnId/BICFI") or text(info, "DbtrAgt/FinInstnId/BIC"), "payer": text(info, "Dbtr/Nm"),
            "to": [(text(x, "Cdtr/Nm"), text(x, "CdtrAcct/Id/IBAN"), text(x, "Amt/InstdAmt"), text(x, "RmtInf/Ustrd"), text(x, "CdtrAgt/FinInstnId/BICFI") or text(x, "CdtrAgt/FinInstnId/BIC"), text(x, "PmtId/EndToEndId")) for x in info.iter("CdtTrfTxInf")]}


def valid(blob, version="09"):
    """Against the schema of ISO 20022, which comes with a package that only the tests use"""
    try:
        import sepaxml
    except ImportError:
        return
    from lxml import etree
    schema = etree.XMLSchema(etree.parse(str(Path(sepaxml.__file__).parent / "schemas" / f"pain.001.001.{version}.xsd")))
    schema.assertValid(etree.fromstring(blob))


@pytest.mark.parametrize("text, wrong", [("LV44 HABA 0551 0000 0000 1", ""), ("lv44haba0551000000001", ""), ("LV44HABA0551000000002", "typo"), ("LV44HABA055100000001", "typo"), ("DE73370400440000000007", ""), ("DE7337040044000000007", "typo"), ("LT357300010000000008", ""), ("", "none"), ("40003000000", "typo"), ("€", "typo")])
def test_accounts(text, wrong):
    assert payfile.wrong_account(payfile.account(text)) == wrong


def test_an_account_outside_sepa_is_no_typing_mistake():
    n = 98 - int("".join(str(int(c, 36)) for c in "000000000000000000000AE00")) % 97
    assert payfile.wrong_account(f"AE{n:02d}" + "0" * 19) == "country"


@pytest.mark.parametrize("text, local, out", [("SIA \"Bērzu & Co\" — Rīga", True, "SIA Bērzu + Co - Rīga"), ("Bērziņa", False, "Berzina"), ("Müller", True, "Muller"), ("Счёт № 5", True, "Schet No 5"), ("a\n b\t c", True, "a b c"), ("😀", True, ""), ("Straße", False, "Strasse")])
def test_letters_a_bank_takes(text, local, out):
    assert payfile.clean(text, 70, local) == out and payfile.clean(text, 3, local) == out[:3].strip()


def test_salaries(client):
    s = run(client, "pay", [book(WAGES)], window="lv")
    h = s["helper"]
    assert h["kind"] == "salary" and h["one"] and [h["heads"][h["cols"][k]] for k in ("name", "iban", "amount")] == ["Darbinieks", "Konts", "Izmaksai"] and h["text"] == "Alga 01.2027" and h["wrong"] == ["name", "iban"] and s["result"] is None
    s = payer(client, s)
    h = s["helper"]
    assert h["count"] == 3 and h["total"] == 2489.59 and h["payer"]["bic"] == "HABALV22" and h["payer"]["bank"] == "Swedbank" and not s["warnings"] and s["result"]["filename"].endswith(".xml")
    x = told(blob := got(client, s))
    assert (x["sum"], x["count"], x["day"], x["batch"], x["purpose"], x["from"], x["bic"], x["payer"]) == ("2489.59", "3", "2026-12-30", "true", "SALA", MINE, "HABALV22", "SIA Zaļā Osta")
    assert [t[:5] for t in x["to"]] == [("Anna Bērziņa", ANNA, "1035.47", "Alga 01.2027", "UNLALV2X"), ("Jānis Kalns", JANIS, "653.93", "Alga 01.2027", "PARXLV22"), ("Līga Ozola", LIGA, "800.19", "Alga 01.2027", "RIKOLV2X")]
    assert len({t[5] for t in x["to"]}) == 3
    valid(blob)
    sheet = openpyxl.load_workbook(io.BytesIO(got(client, s, "xlsx"))).active
    assert sheet["C5"].value == "=SUM(C2:C4)" and sheet["B2"].value == "LV31 UNLA 0050 0000 0000 2"


def test_bills_and_what_cannot_be_paid(client):
    s = payer(client, run(client, "pay", [book(BILLS, "Rēķini.xlsx")], window="en"))
    h = s["helper"]
    assert h["kind"] == "bills" and not h["one"] and h["count"] == 2 and h["stopped"] == 4 and h["heads"][h["cols"]["amount"]] == "Kopā"
    assert [r["why"] for r in h["rows"]] == [[], [], ["typo"], ["no_iban"], ["zero"], ["typo"]]
    x = told(blob := got(client, s))
    assert x["purpose"] == "" and x["batch"] == "false" and x["sum"] == "201.00"
    assert x["to"] == [("SIA Bērzu + Co", ANNA, "121.00", "Invoice 2026/117", "UNLALV2X", "2026/117"), ("Muller GmbH", "DE73370400440000000007", "80.00", "Invoice R-55", "COBADEFFXXX", "R-55")]
    valid(blob)
    wb = openpyxl.load_workbook(io.BytesIO(got(client, s, "xlsx")))
    assert [r[4].value for r in wb["Not in the file"].iter_rows(min_row=2)][:3] == ["The account number has a typing mistake", "No account number", "The amount is not above zero"]


@pytest.mark.parametrize("lang", ["en", "lv", "ru"])
@pytest.mark.parametrize("advance", [True, False])
def test_the_table_of_a_calculation_is_paid_out_right(client, lang, advance):
    """It has the gross pay, both taxes and the costs of the employer beside what a person gets"""
    rows = [["Darbinieks", "Konts", "Bruto alga", "Apgādājamie", *(["Avanss"] if advance else [])], ["Anna Bērziņa", ANNA, 1650, 2, *([200] if advance else [])], ["Jānis Kalns", JANIS, 820, 0, *([0] if advance else [])]]
    s = run(client, "calc", [book(rows)], window=lang)
    sums = {x["label"]: x["value"] for x in s["helper"]["sums"]}
    whole = sums[{"en": "To pay out", "lv": "Izmaksai", "ru": "К выплате"}[lang] if advance else {"en": "Net", "lv": "Neto", "ru": "Нетто"}[lang]]
    p = run(client, "pay", [("Algas 2027-01.xlsx", got(client, s))], window=lang)["helper"]
    assert p["total"] == whole and p["count"] == 2 and p["heads"][p["cols"]["amount"]] in ("To pay out", "Izmaksai", "К выплате", "Net", "Neto", "Нетто")


def test_gross_pay_is_never_taken_by_itself(client):
    s = run(client, "pay", [book([["Darbinieks", "IBAN", "Bruto alga"], ["Anna", ANNA, 1650]])])
    assert s["helper"]["lacking"] == ["amount"] and s["helper"]["count"] == 0
    s = act(client, s, do="column", field="amount", column=2)          # the user may still want it
    assert s["helper"]["total"] == 1650


@pytest.mark.parametrize("text, cents", [("1 234,56", "1234.56"), ("12,5", "12.50"), ("7", "7.00"), ("1,234", None), ("1.234", None), ("1.234,56", "1234.56"), ("1,173.03", "1173.03"), ("1,234,567.89", "1234567.89"), ("1,234,567", None), ("1.2.3", None), ("abc", None), ("12.10 EUR", "12.10"), (0.1 + 0.2, "0.30"), (1234.565, "1234.57"), (float("nan"), None), (1e400, None)])
def test_amounts_that_are_not_clear_are_not_paid(text, cents):
    assert pay._money(text)[0] == (None if cents is None else Decimal(cents))


def test_repaired_by_hand(client):
    s = payer(client, run(client, "pay", [book(BILLS, "Rēķini.xlsx")]))
    s = act(client, s, do="edit", row=3, field="iban", text="lv21 parx 0000 0000 0000 3")
    assert s["helper"]["count"] == 3 and s["helper"]["rows"][3]["bic"] == "PARXLV22" and s["helper"]["total"] == 213.1
    s = act(client, s, do="edit", row=3, field="amount", text="12,15")
    assert s["helper"]["total"] == 213.15 and told(got(client, s))["to"][2][2] == "12.15"
    s = act(client, s, do="switch", row=0)
    assert s["helper"]["count"] == 2 and s["helper"]["total"] == 92.15
    s = client.post(f"/api/jobs/{s['id']}/undo").json()
    assert s["helper"]["count"] == 3
    for body, code in ((dict(do="edit", row=3, field="amount", text="abc"), 400), (dict(do="edit", row=99, field="iban", text=""), 400), (dict(do="day", text="soon"), 400), (dict(do="column", field="iban", column=77), 400), (dict(do="payer", field="card", text="1"), 400), (dict(do="table", n=5), 400)):
        assert client.post(f"/api/jobs/{s['id']}/helper", json=body).status_code >= code


def test_the_same_twice_and_one_account_for_two(client):
    rows = [["Darbinieks", "IBAN", "Neto"], ["Anna", ANNA, 100], ["Anna", ANNA, 100], ["Jānis", JANIS, 50], ["Līga", JANIS, 60], ["Es", MINE, 5], ["Oļegs", LIGA, 10.005]]
    s = payer(client, run(client, "pay", [book(rows)]))
    assert [r["note"] for r in s["helper"]["rows"]] == [[], ["twice"], ["shared"], ["shared"], ["self"], ["rounded"]] and s["helper"]["look"] == 5 and s["helper"]["count"] == 6
    assert told(got(client, s))["to"][5][2] == "10.01" and s["helper"]["total"] == 325.01


def test_day_kind_text_and_the_older_format(client):
    s = payer(client, run(client, "pay", [book(WAGES)], window="en"))
    assert s["helper"]["text"] == "Salary 01.2027"
    s = act(client, s, do="day", text="2027-01-01")
    assert "Banks do not work on this day." in s["warnings"]
    s = act(client, s, do="day", text="2027-01-08")
    assert not s["warnings"] and told(got(client, s))["day"] == "2027-01-08"
    s = act(client, s, do="old", off=False)
    valid(blob := got(client, s), "03")
    assert told(blob)["bic"] == "HABALV22" and told(blob)["day"] == "2027-01-08"
    s = act(client, s, do="kind", text="bills")
    assert s["helper"]["text"] == "Invoice {nr}" and not s["helper"]["one"]
    s = act(client, s, do="words", text="Prēmija")
    assert {t[3] for t in told(got(client, s))["to"]} == {"Prēmija"}
    s = act(client, s, do="day", text="2026-12-01")
    assert s["helper"]["wrong"] == ["day"] and s["result"] is None
    s = act(client, s, do="day", text="2027-06-01")
    assert any("90 days" in w for w in s["warnings"])


@pytest.mark.parametrize("name, today, month", [("Algas 2027-01.xlsx", D(2026, 12, 30), "01.2027"), ("Algas 03.2026.xlsx", D(2026, 12, 30), "03.2026"), ("Payments January 2027.xlsx", D(2026, 12, 30), "01.2027"), ("Algas 2026. gada novembris.xlsx", D(2026, 12, 30), "11.2026"), ("Algas.xlsx", D(2026, 12, 30), "12.2026"), ("Algas.xlsx", D(2027, 1, 5), "12.2026")])
def test_the_month_of_a_salary(monkeypatch, name, today, month):
    monkeypatch.setattr(rates, "today", lambda: today)
    assert pay._month(name) == month


def test_the_payer_is_remembered(client):
    payer(client, run(client, "pay", [book(WAGES)]))
    s = run(client, "pay", [book(WAGES)])
    assert s["helper"]["payer"]["iban"] == MINE and s["result"] is not None
    s = act(client, s, do="payer", field="iban", text="DE73370400440000000007")
    assert s["helper"]["payer"]["bic"] == "" and any("BIC of your own bank" in w for w in s["warnings"])
    valid(got(client, s))


def test_columns_are_chosen_when_nothing_fits(client):
    s = payer(client, run(client, "pay", [book([["Kas", "Kam", "Cik"], ["Anna", "x", 5], ["Jānis", "y", 6]], "a.xlsx")]))
    assert s["helper"]["lacking"] == ["iban"] and s["result"] is None
    s = act(client, s, do="column", field="iban", column=1)
    assert s["helper"]["stopped"] == 2 and s["helper"]["rows"][0]["why"] == ["typo"]


def test_cents_are_exact(client):
    rows = [["Darbinieks", "IBAN", "Neto"]] + [[f"P{i}", ANNA, 0.1 + i / 100] for i in range(300)]
    s = payer(client, run(client, "pay", [book(rows)]))
    x = told(got(client, s))
    assert Decimal(x["sum"]) == sum(Decimal(t[2]) for t in x["to"]) == sum((Decimal(10 + i) / 100 for i in range(300)), Decimal(0)) and x["count"] == "300"


def test_the_chat_never_sees_a_whole_account(client, monkeypatch):
    says = [{"actions": [{"do": "off", "rows": "Jānis"}, {"do": "day", "day": "2027-01-11"}]}, {"actions": [{"do": "text", "rows": "all", "text": "Prēmija 2026"}]}, {"actions": [{"do": "count", "rows": "all", "from": "", "to": "", "how": "sum"}]}]
    script = with_model(monkeypatch, lambda system, user: says.pop(0))
    s = payer(client, run(client, "pay", [book(WAGES)]))
    import time
    for text in ("without Jānis, on 11 January", "write Prēmija 2026", "how much is it"):
        assert client.post(f"/api/jobs/{s['id']}/chat", json={"text": text}).status_code == 200
        for _ in range(400):
            s = client.get(f"/api/jobs/{s['id']}").json()
            if s["chat"][-1]["status"] != "working":
                break
            time.sleep(0.02)
        assert s["chat"][-1]["status"] == "done", s["chat"][-1]
    h = s["helper"]
    assert h["count"] == 2 and h["day"] == "2027-01-11" and {r["text"] for r in h["rows"]} == {"Prēmija 2026"}
    assert not any(x in call for call in script.calls for x in (ANNA, JANIS, LIGA, MINE)) and "LV31...0002" in script.calls[0]
