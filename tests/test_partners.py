"""Partners against the public registers. The registers are played here with the answers they give, a look at the real ones is part of the checks on GitHub.
The companies in the lists are invented."""
import datetime
import json
import time
import urllib.parse

import pytest
from test_helpers import client, run, send, wait, with_model  # noqa: F401 - client is a fixture
from test_pay import book, got

from app.calc import rates
from app.helpers import partners, registers
from app.helpers.bill import _wrong_reg

D = datetime.date


RITS, VAKARS, DIENA, NAKTS, GONE, NOBODY = [x for n in range(40003999000, 40003999200) if not _wrong_reg(x := str(n))][:6]          # their last digit is right
LIST = [["Klients", "Reģ. Nr.", "PVN numurs", "Parāds"], ["SIA Rīts", RITS, f"LV{RITS}", 10], ["SIA Vakars", VAKARS, "", 20], ["Diena, SIA", "", f"LV {DIENA}", 30], ["SIA Nakts", NAKTS, "", 40], ["Müller GmbH", "", "DE 123456789", 50], ["SIA Kļūda", "", "LV40003000001", 60], ["SIA Vecā", GONE, "", 70], ["SIA Nav", NOBODY, "", 80]]
FIRMS = {RITS: 'SIA "Rīts"', VAKARS: 'Sabiedrība ar ierobežotu atbildību "Vakariņas"', DIENA: "SIA DIENA", NAKTS: "SIA NAKTS", GONE: "SIA VECĀ"}


class Web:
    """What the registers answer"""

    def __init__(self):
        self.asked, self.down, self.vies = [], set(), {}

    def __call__(self, url, body=None, headers=None, wait=6):
        self.asked.append(url)
        if any(x in url for x in self.down):
            raise OSError("no connection")
        if "vies" in url:
            cc, number = url.split("/ms/")[1].split("/vat/")
            return json.dumps(self.vies.get(cc + number, {"isValid": True, "requestDate": "2026-12-30T01:00:00Z", "userError": "VALID", "name": FIRMS.get(number, "---"), "address": "Rīga", "vatNumber": number}))
        q = dict(urllib.parse.parse_qsl(url.split("?", 1)[1]))
        (field, number), = json.loads(q["filters"]).items()
        rows = []
        if q["resource_id"] == registers.COMPANIES and number in FIRMS:
            rows = [{"regcode": int(number), "name": FIRMS[number], "address": "Rīga, Ostas iela 1", "terminated": "2014-04-10T00:00:00" if number == GONE else None, "closed": "L" if number == GONE else ""}]
        if q["resource_id"] == registers.INSOLVENCY and number == NAKTS:
            rows = [{field: float(number), "proceeding_started_on": "2020-01-01T00:00:00", "proceeding_ended_on": "2021-01-01T00:00:00"}, {field: float(number), "proceeding_started_on": "2026-05-04T00:00:00", "proceeding_ended_on": None}]
        if q["resource_id"] == registers.STOPPED and number == DIENA:
            rows = [{field: number, "Aizliegts_veikt_darijumus_no": "2019-01-01T00:00:00", "Aizliegts_veikt_darijumus_lidz": "2019-02-01T00:00:00", "Lemuma_par_atjaunosanu_datums": ""}, {field: number, "Aizliegts_veikt_darijumus_no": "2026-11-01T00:00:00", "Aizliegts_veikt_darijumus_lidz": None, "Lemuma_par_atjaunosanu_datums": None}]
        return json.dumps({"success": True, "result": {"records": [*rows, {field: "40009999999", "name": "somebody else"}]}})


@pytest.fixture
def web(monkeypatch):
    monkeypatch.setattr(rates, "today", lambda: D(2026, 12, 30))
    monkeypatch.setattr(rates, "online", lambda: True)
    monkeypatch.setattr(registers.time, "sleep", lambda s: None)
    monkeypatch.setattr(rates, "ask", web := Web())
    return web


def check(client, s):
    r = client.post(f"/api/jobs/{s['id']}/helper", json={"do": "online"})
    assert r.status_code == 200, r.text
    for _ in range(600):
        s = client.get(f"/api/jobs/{s['id']}").json()
        if s["helper"]["helping"]["status"] != "working":
            return s
        time.sleep(0.02)
    raise AssertionError("still asking")


def test_nothing_goes_online_before_the_button(client, web):
    s = run(client, "partners", [book(LIST, "Klienti.xlsx")], window="en")
    rows = s["helper"]["rows"]
    assert web.asked == [] and [r["how"] for r in rows] == ["open"] * 5 + ["bad"] + ["open"] * 2 and rows[5]["text"] == "The number has a typing mistake"
    assert (rows[0]["vat"], rows[0]["reg"], rows[2]["vat"], rows[2]["reg"], rows[4]["vat"], rows[4]["reg"]) == (f"LV{RITS}", RITS, f"LV{DIENA}", DIENA, "DE123456789", "")


def test_what_the_registers_say(client, web):
    s = check(client, run(client, "partners", [book(LIST, "Klienti.xlsx")], window="en"))
    rows = s["helper"]["rows"]
    assert [(r["how"], r["text"]) for r in rows] == [("good", ""), ("look", "The register has another name: Sabiedrība ar ierobežotu atbildību \"Vakariņas\""), ("look", "VID has stopped its business since 01.11.2026"), ("look", "Insolvency proceedings since 04.05.2026"), ("good", ""),
                                                      ("bad", "The number has a typing mistake"), ("bad", "The company is closed 10.04.2014"), ("bad", "Not in the company register")]
    assert s["helper"]["count"] == {"good": 2, "look": 3, "bad": 3, "open": 0} and s["helper"]["day"] == "2026-12-30" and rows[0]["address"] == "Rīga, Ostas iela 1"
    sent = " ".join(urllib.parse.unquote_plus(u) for u in web.asked)
    assert not any(x in sent for x in ("Rīts", "Vakars", "Müller", "LV40003000001")) and f"/ms/LV/vat/{RITS}" in sent           # only numbers
    assert got(client, s)[:2] == b"PK"


def test_no_answer_is_no_bad_number(client, web):
    web.down = {"vies"}
    web.vies = {}
    s = check(client, run(client, "partners", [book(LIST[:1] + LIST[1:2] + LIST[5:6], "a.xlsx")], window="en"))
    assert [(r["how"], r["text"]) for r in s["helper"]["rows"]] == [("open", "VIES did not answer"), ("open", "VIES did not answer")]
    web.down = {registers.INSOLVENCY}
    web.vies = {"DE123456789": {"isValid": False, "userError": "MS_UNAVAILABLE"}}
    s = check(client, s)
    assert [(r["how"], r["text"]) for r in s["helper"]["rows"]] == [("open", "A Latvian register did not answer"), ("open", "VIES of this country is busy")]
    web.down, web.vies = set(), {"DE123456789": {"isValid": False, "userError": "INVALID"}, f"LV{RITS}": {"something": "new"}}
    s = check(client, s)
    assert [r["how"] for r in s["helper"]["rows"]] == ["open", "bad"] and s["helper"]["rows"][1]["text"] == "VAT number is not valid in VIES"


def test_a_country_that_is_silent_is_left_in_peace(client, web):
    web.down = {"/ms/DE/"}
    s = check(client, run(client, "partners", [book([["Klients", "PVN numurs"], *[[f"Firma {n}", f"DE1234567{n:02}"] for n in range(40)], ["SIA Rīts", f"LV{RITS}"]], "a.xlsx")], window="en"))
    rows = s["helper"]["rows"]
    assert len(rows) == 41 and {(r["how"], r["text"]) for r in rows[:40]} == {("open", "VIES did not answer")} and rows[40]["how"] == "good"
    assert 3 <= sum("/ms/DE/" in u for u in web.asked) <= 6


def test_a_busy_register_is_asked_once_more(web, monkeypatch):
    answers = [{"isValid": False, "userError": "MS_MAX_CONCURRENT_REQ"}, {"isValid": True, "userError": "VALID", "name": "X", "address": "Y"}]
    monkeypatch.setattr(rates, "ask", lambda *a, **k: json.dumps(answers.pop(0)))
    assert registers.vies(f"LV{RITS}") == {"valid": True, "name": "X", "address": "Y", "why": ""} and not answers


def test_numbers_in_a_text_and_by_hand(client, web):
    text = f"Līgums ar SIA \"Zilais Vilnis\", reģ. Nr. {RITS}, un ar Harbour Tools Ltd, VAT IE1234567FA.\nTālrunis 67123456, konts LV44HABA0551000000001, summa {RITS},50\nUAB Vilnis LT100001919017\n{RITS}"
    s = wait(client, send(client, "partners", text=text, window="lv").json()["id"])
    rows = s["helper"]["rows"]
    assert (RITS, "") in [(r["reg"], r["vat"]) for r in rows] or rows[0]["vat"] == "IE1234567FA"
    assert "LT100001919017" in [r["vat"] for r in rows] and not any("HABA" in r["vat"] for r in rows)
    s = client.post(f"/api/jobs/{s['id']}/helper", json={"do": "number", "row": 0, "text": f"lv{VAKARS}"}).json()
    assert (s["helper"]["rows"][0]["vat"], s["helper"]["rows"][0]["how"]) == (f"LV{VAKARS}", "open")
    assert client.post(f"/api/jobs/{s['id']}/helper", json={"do": "number", "row": 0, "text": "abc"}).status_code == 400
    s = client.post(f"/api/jobs/{s['id']}/helper", json={"do": "drop", "row": 0}).json()
    assert len(s["helper"]["rows"]) == len(rows) - 1


def test_without_numbers_and_without_a_connection(client, web, monkeypatch):
    s = wait(client, send(client, "partners", text="Nothing to see here").json()["id"])
    assert s["status"] == "error" and "no VAT number" in s["error"]
    s = run(client, "partners", [book(LIST, "a.xlsx")])
    monkeypatch.setattr(rates, "online", lambda: False)
    s = check(client, s)
    assert "switched off" in s["helper"]["helping"]["error"] and all(r["how"] != "good" for r in s["helper"]["rows"])


@pytest.mark.parametrize("text, vat, reg, wrong", [("LV 4000 3999 011", None, None, True), (f"LV{RITS}", f"LV{RITS}", RITS, False), (f"Reģ.Nr.{RITS}", "", RITS, False), ("GR123456789", "EL123456789", "", False), ("PVN: LV12345678901", "LV12345678901", "", False), ("ATU12345678", "ATU12345678", "", False), ("Nr. 123456", "", "", False), (f"{RITS}-1", "", "", False)])
def test_how_numbers_look(text, vat, reg, wrong):
    got_ = partners._numbers(text)
    assert got_[2] is wrong if vat is None else got_ == (vat, reg, wrong)


def test_the_chat_cannot_go_online(client, web, monkeypatch):
    with_model(monkeypatch, lambda system, user: {"actions": [{"do": "drop", "rows": "Kļūda"}]})
    s = run(client, "partners", [book(LIST, "a.xlsx")])
    client.post(f"/api/jobs/{s['id']}/chat", json={"text": "take Kļūda out and check online"})
    for _ in range(600):
        s = client.get(f"/api/jobs/{s['id']}").json()
        if s["chat"][-1]["status"] != "working":
            break
        time.sleep(0.02)
    assert len(s["helper"]["rows"]) == 7 and web.asked == []


@pytest.mark.parametrize("text, name", [("SIA “Rīta Osta”, reģ. Nr. 40003999003", "SIA “Rīta Osta”"), ("Pircējs: AS Dienvidi Reg. No. 40003999003", "AS Dienvidi"), ("„Zvans” SIA PVN LV40003999003", "Zvans SIA"), ("Zvērināta revidente\nSIA Revidents un Co Vienot. reģ. Nr. 40003999003", "SIA Revidents un Co"), ("Reģistrācijas Nr., vieta un datums", "")])
def test_the_name_beside_a_number(text, name):
    assert partners._firm(text) == name


def test_the_first_page_of_a_report_is_no_list_of_partners(client):
    """Its labels were taken for names: "Reģistrācijas Nr., vieta un datums" """
    import io

    from docx import Document as Docx
    d, rows = Docx(), [("Sabiedrības nosaukums", "SIA “RĪTA OSTA”"), ("Juridiskais statuss", "Sabiedrība ar ierobežotu atbildību"), ("Reģistrācijas Nr., vieta un datums", "40003999003 Rīga, 22.08.2005"), ("Revidents:", "Anna Ozola\nZvērināta revidente\nSIA Vakara Revīzija\nVienot. reģ. Nr. 40003999018")]
    t = d.add_table(len(rows), 2)
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            t.cell(r, c).text = text
    d.save(out := io.BytesIO())
    s = run(client, "partners", [("Report.docx", out.getvalue())])
    assert [(r["name"], r["reg"]) for r in s["helper"]["rows"]] == [("SIA “RĪTA OSTA”", "40003999003"), ("SIA Vakara Revīzija", "40003999018")]
