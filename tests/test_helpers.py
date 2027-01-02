"""Questions, invoices, statements, letters, corrected and translated files, and new files from a wish. The model is a script here.
All names and numbers are invented."""
import datetime
import io
import json
import re
import time
import zipfile

import annual_report
import openpyxl
import pytest
from docx import Document as Docx
from docx.oxml.ns import qn
from fastapi.testclient import TestClient

from app import config, jobs, pdf as pdfs, server
from app.helpers import bank, hide, invoices, language, letters, write
from app.llm.base import LLM
from app.server import app
from prints import Print


class Script(LLM):
    """Answers what a test wants. calls: every request."""
    name, context_tokens, max_output_tokens = "script", 8192, 2500

    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def complete_json(self, system, user, max_tokens=4096, schema=None, images=()):
        self.calls.append(user)
        assert max_tokens <= 5000
        return self.reply(system, user)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path / "home")
    monkeypatch.setattr(server, "_provider", lambda: server.ProviderConfig())
    with TestClient(app, base_url="http://127.0.0.1", headers={"X-Klade": "1"}) as c:
        yield c


def with_model(monkeypatch, reply) -> Script:
    script = Script(reply)
    monkeypatch.setattr(server, "_provider", lambda: server.ProviderConfig(api_key="invented-key"))
    monkeypatch.setattr(jobs, "build_llm", lambda cfg: script)
    return script


def send(client, mode, files=(), text=None, **helper):
    data = {"options": json.dumps({"mode": mode, "helper": helper})}
    if text is not None:
        data["text"] = text
    parts = [("source" if i == 0 else "others", (name, body)) for i, (name, body) in enumerate(files)]
    return client.post("/api/jobs", data=data, files=parts or None)


def wait(client, job_id, helping=False):
    for _ in range(600):
        s = client.get(f"/api/jobs/{job_id}").json()
        if s["status"] in ("done", "error") and not (helping and s["helper"] and (s["helper"]["helping"] or {}).get("status") == "working"):
            return s
        time.sleep(0.05)
    raise AssertionError(s)


def run(client, *a, **k):
    r = send(client, *a, **k)
    assert r.status_code == 200, r.text
    s = wait(client, r.json()["id"])
    assert s["status"] == "done", s["error"]
    return s


def act(client, job, **body):
    r = client.post(f"/api/jobs/{job['id']}/helper", json=body)
    assert r.status_code == 200, r.text
    return wait(client, job["id"], True)


def word(*lines, table=None) -> bytes:
    d = Docx()
    for x in lines:
        d.add_heading(x[2:], 1) if x.startswith("# ") else d.add_paragraph(x)
    if table:
        t = d.add_table(len(table), len(table[0]))
        for r, row in enumerate(table):
            for c, v in enumerate(row):
                t.cell(r, c).text = v
    d.save(out := io.BytesIO())
    return out.getvalue()


def got(client, job, format="") -> bytes:
    r = client.get(f"/api/jobs/{job['id']}/download", params={"format": format} if format else {})
    assert r.status_code == 200, r.text
    return r.content


def book(client, job):
    return openpyxl.load_workbook(io.BytesIO(got(client, job)))


# ── invoices ─────────────────────────────────────────────────────────────────────────────────────
LATVIAN = """SIA Vējrādis
Reģ. Nr. 40009999991
Rēķins Nr. VJ-104
Datums: 05.11.2025
Apmaksāt līdz: 19.11.2025
Pakalpojumi 200,00 EUR
Summa bez PVN 200,00 EUR
PVN 21% 42,00 EUR
Kopā apmaksai 242,00 EUR"""
ENGLISH = """Harbour Tools Ltd
Invoice No: HT-77
Invoice date: 3 November 2025
Subtotal USD 1,200.00
VAT 20% USD 240.00
Total due USD 1,440.00"""


def test_invoices_by_rules(client):
    s = run(client, "invoices", [("a.docx", word(*LATVIAN.split("\n"))), ("b.docx", word(*ENGLISH.split("\n"))), ("c.docx", word("A letter about nothing."))], window="lv")
    a, b = s["helper"]["rows"]
    assert (a["number"], a["date"], a["due"], a["net"], a["vat"], a["total"], a["currency"]) == ("VJ-104", "2025-11-05", "2025-11-19", 200.0, 42.0, 242.0, "EUR")
    assert "Vējrādis" in a["supplier"] and (b["number"], b["date"], b["total"], b["currency"]) == ("HT-77", "2025-11-03", 1440.0, "USD")
    assert s["helper"]["failed"] == [["c.docx", "This does not look like an invoice."]] and not s["stats"]["ai_used"]
    ws = book(client, s)["Rēķini"]
    assert [c.value for c in ws[1]][:4] == ["Nr.", "Fails", "Piegādātājs", "Reģ. Nr."] and ws["F2"].value == datetime.datetime(2025, 11, 5)
    s = act(client, s, do="set", row=0, field="total", text="250,00")
    assert s["helper"]["rows"][0]["why"]["total"] and s["undo"] == 1                 # 200 + 42 is not 250
    assert "250" in str([c.value for c in book(client, s)["Rēķini"][2]])
    s = client.post(f"/api/jobs/{s['id']}/undo").json()
    assert s["helper"]["rows"][0]["total"] == 242.0 and s["undo"] == 0
    assert client.post(f"/api/jobs/{s['id']}/helper", json={"do": "set", "row": 0, "field": "date", "text": "soon"}).status_code == 400
    s = act(client, s, do="drop", row=1)
    assert len(s["helper"]["rows"]) == 1


def test_what_the_model_reads_is_looked_up(client, monkeypatch):
    with_model(monkeypatch, lambda system, user: {"supplier": "SIA Vējrādis", "reg": "40009999991", "number": "VJ-104", "date": "2025-11-05", "due": "", "net": "200,00", "vat": "42,00", "total": "999,00", "currency": "EUR"})
    s = run(client, "invoices", [("a.docx", word(*LATVIAN.split("\n")))])
    assert s["helper"]["rows"][0]["total"] != 999.0 and s["stats"]["ai_used"]         # a sum that is not in the invoice never gets into the table


def test_the_same_invoice_twice(client):
    s = run(client, "invoices", [("a.docx", word(*LATVIAN.split("\n"))), ("copy.docx", word(*LATVIAN.split("\n")))])
    assert all("number" in r["why"] for r in s["helper"]["rows"])


def test_several_invoices_in_one_pdf(client, tmp_path):
    doc = Print()
    for n in (1, 2, 3):
        doc.page().write((72, 80), f"Harbour Tools Ltd\nInvoice No: HT-{n}\nInvoice date: 0{n}.11.2025\nTotal due EUR {n}00.00", size=11)
    s = run(client, "invoices", [("all.pdf", doc.data())])
    assert [(r["number"], r["total"], r["page"]) for r in s["helper"]["rows"]] == [("HT-1", 100.0, 1), ("HT-2", 200.0, 2), ("HT-3", 300.0, 3)]


# ── bank statements ──────────────────────────────────────────────────────────────────────────────
STATEMENT = """"Konts";"Datums";"Saņēmējs/Maksātājs";"Informācija";"Summa";"Valūta";"Debets/Kredīts"
"LV00";"01.10.2025";"";"Sākuma atlikums";"1000,00";"EUR";"K"
"LV00";"02.10.2025";"RIMI HYPER 12";"PIRKUMS 1234";"25,40";"EUR";"D"
"LV00";"05.10.2025";"SIA Laivu Nams";"Darba alga";"1500,00";"EUR";"K"
"LV00";"03.11.2025";"Rimi Hyper 7";"PIRKUMS";"44,60";"EUR";"D"
"LV00";"08.11.2025";"SIA Zvaigzne";"Rēķins 12";"100,00";"EUR";"D"
"LV00";"30.11.2025";"";"Apgrozījums";"170,00";"EUR";"D"
"LV00";"30.11.2025";"";"Beigu atlikums";"2330,00";"EUR";"K"
"""


def test_statement_from_csv(client):
    s = run(client, "bank", [("s.csv", STATEMENT.encode())], window="en")
    h = s["helper"]
    assert (h["count"], h["in"], h["out"]) == (4, 1500.0, -170.0) and h["adds"] == {"start": 1000.0, "end": 2330.0, "right": 2330.0}
    assert {g["name"]: g["category"] for g in h["groups"]} == {"RIMI HYPER 12": "food", "SIA Laivu Nams": "salary_in", "SIA Zvaigzne": "other"}
    wb = book(client, s)
    assert wb.sheetnames == ["Transactions", "Months"] and wb["Months"]["B2"].value.startswith("=SUMIFS(")
    s = act(client, s, do="category", key="zvaigzne", category="services")
    assert next(g for g in s["helper"]["groups"] if g["key"] == "zvaigzne")["by"] == "user"
    again = run(client, "bank", [("later.csv", STATEMENT.encode())], window="lv")                    # what the user chose holds for the next one
    assert next(g for g in again["helper"]["groups"] if g["key"] == "zvaigzne")["category"] == "services"


def test_statement_with_a_model(client, monkeypatch):
    script = with_model(monkeypatch, lambda system, user: {"items": [{"n": 1, "category": "services"}, {"n": 9, "category": "food"}, {"n": 1, "category": "nonsense"}]})
    s = run(client, "bank", [("s.csv", STATEMENT.encode())])
    assert len(script.calls) == 1 and "Rimi" not in script.calls[0]                                 # only what the rules do not know
    assert next(g for g in s["helper"]["groups"] if g["key"] == "zvaigzne")["category"] == "services"


def test_statement_from_xml():
    xml = """<?xml version="1.0"?><Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02"><BkToCstmrStmt><Stmt>
<Bal><Tp><CdOrPrtry><Cd>OPBD</Cd></CdOrPrtry></Tp><Amt Ccy="EUR">100.00</Amt><CdtDbtInd>CRDT</CdtDbtInd></Bal><Bal><Tp><CdOrPrtry><Cd>CLBD</Cd></CdOrPrtry></Tp><Amt Ccy="EUR">90.00</Amt><CdtDbtInd>CRDT</CdtDbtInd></Bal>
<Ntry><Amt Ccy="EUR">10.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><BookgDt><Dt>2025-10-02</Dt></BookgDt><NtryDtls><TxDtls><RltdPties><Cdtr><Nm>Circle K</Nm></Cdtr></RltdPties><RmtInf><Ustrd>Card</Ustrd></RmtInf></TxDtls></NtryDtls></Ntry>
</Stmt></BkToCstmrStmt></Document>"""
    import tempfile
    from pathlib import Path
    path = Path(tempfile.mkdtemp()) / "s.xml"
    path.write_text(xml, "utf-8")
    d = bank._camt(path)
    assert (d["start"], d["end"], d["currency"]) == (100.0, 90.0, "EUR") and d["rows"][0] == {"date": "2025-10-02", "party": "Circle K", "details": "Card", "amount": -10.0, "balance": None}
    assert bank.by_rules(d["rows"][0]) == "transport"


def test_a_file_without_payments(client):
    r = send(client, "bank", [("x.docx", word("Nothing here."))])
    s = wait(client, r.json()["id"])
    assert s["status"] == "error" and "no payments" in s["error"]


def test_statement_lines():
    rows = bank._from_lines("02.10.2025  BOATS LTD      -25,40\n03.10.2025  03.10.2025 Wages  Harbour    1500,00  2 474,60\n   for September\n04.10.2025 Internet  19,99 D")
    assert [(r["amount"], r["details"]) for r in rows] == [(-25.4, "BOATS LTD"), (1500.0, "Wages Harbour for September"), (-19.99, "Internet")]


# ── letters ──────────────────────────────────────────────────────────────────────────────────────
PEOPLE = "Klients;Adrese;Summa EUR;Termiņš\nSIA Rīts;Ostas iela 5;1 250,00;31.01.2026\nAS Vakars;;99,90;15.02.2026\nKopā;;1 349,90;\n".encode()


def test_letters_with_places(client):
    letter = Docx()
    p = letter.add_paragraph("Labdien, ")
    p.add_run("{Kli").bold = True
    p.add_run("ents}").bold = True
    letter.add_paragraph("Parāds ir {{Summa EUR}} EUR līdz «Termiņš». {Tālrunis}")
    letter.save(b := io.BytesIO())
    s = run(client, "letters", [("Atgādinājums.docx", b.getvalue()), ("p.csv", PEOPLE)])
    h = s["helper"]
    assert h["count"] == 2 and h["missing"] == ["Tālrunis"] and h["use"]["Summa EUR"] == 2                 # the row with the total is no letter
    doc = Docx(io.BytesIO(got(client, s)))
    assert [p.text for p in doc.paragraphs if p.text.strip()] == ["Labdien, SIA Rīts", "Parāds ir 1 250,00 EUR līdz 31.01.2026. {Tālrunis}", "Labdien, AS Vakars", "Parāds ir 99,90 EUR līdz 15.02.2026. {Tālrunis}"]
    assert doc.paragraphs[0].runs[1].bold
    with zipfile.ZipFile(io.BytesIO(got(client, s, "zip"))) as z:
        assert z.namelist() == ["Atgādinājums - SIA Rīts.docx", "Atgādinājums - AS Vakars.docx"]
    s = act(client, s, do="use", field="Tālrunis", column=1)
    assert s["helper"]["missing"] == [] and s["helper"]["empty"] == [["AS Vakars", "Adrese"]]
    s = act(client, s, do="skip", row=1)
    assert s["helper"]["count"] == 1


def test_a_finished_letter_as_pattern(client):
    s = run(client, "letters", [("a.docx", word("Labdien, SIA Rīts!", "Parāds ir 1 250,00 EUR līdz 31.01.2026.")), ("p.csv", PEOPLE)])
    assert s["helper"]["mode"] == "finished"
    texts = [p.text for p in Docx(io.BytesIO(got(client, s))).paragraphs]
    assert "Labdien, AS Vakars!" in texts and "Parāds ir 99,90 EUR līdz 15.02.2026." in texts


def test_merge_fields_of_word(tmp_path):
    d = Docx()
    p = d.add_paragraph("Dear ")
    from docx.oxml import OxmlElement
    for kind, text in (("begin", ""), ("", " MERGEFIELD Name \\* MERGEFORMAT "), ("separate", ""), ("t", "«Name»"), ("end", "")):
        r = p.add_run()._r
        e = OxmlElement("w:fldChar" if kind in ("begin", "separate", "end") else "w:t" if kind == "t" else "w:instrText")
        if text:
            e.text = text
        else:
            e.set(qn("w:fldCharType"), kind)
        r.append(e)
    letters._plain_fields(d)
    assert letters._text(d.paragraphs[0]._p) == "Dear {Name}"


def test_letters_need_places(client):
    s = wait(client, send(client, "letters", [("a.docx", word("Nothing")), ("p.csv", PEOPLE)]).json()["id"])
    assert s["status"] == "error" and "{Klients}" in s["error"]
    s = wait(client, send(client, "letters", [("a.docx", word("Nothing"))]).json()["id"])
    assert "Excel or CSV" in s["error"]


# ── other words, the same file ───────────────────────────────────────────────────────────────────
def texts_of(user):
    found = re.search(r"TEXTS\n(.*?)\n\n", user, re.S)
    return [(int(n), t) for n, t in re.findall(r"^(\d+)\. (.*)$", found[1], re.M)] if found else []


def changing(pairs):
    return lambda system, user: {"items": [{"n": n, "text": pairs[t]} for n, t in texts_of(user) if t in pairs]}


def mixed() -> bytes:
    d = Docx()
    p = d.add_paragraph("The compny pays ")
    p.add_run("25 000 euro").bold = True
    p.add_run(" evry year.")
    d.add_paragraph("Amount\t5 000\tper yaer")
    d.add_paragraph("All is well here.")
    d.add_paragraph("The sum of 77 is wrnog")
    d.sections[0].footer.paragraphs[0].text = "Page of the reprt"
    d.save(out := io.BytesIO())
    return out.getvalue()


FIXED = {"The compny pays 25 000 euro evry year.": "The company pays 25 000 euro every year.", "Amount<1>5 000<2>per yaer": "Amount<1>5 000<2>per year", "The sum of 77 is wrnog": "The sum of 78 is wrong", "Page of the reprt": "Page of the report"}


def test_corrections_are_tracked_changes(client, monkeypatch):
    script = with_model(monkeypatch, changing(FIXED))
    s = run(client, "proof", [("a.docx", mixed())], task="proof")
    h = s["helper"]
    assert h["used"] == 4 and h["left"] == ["The sum of 77 is wrnog"] and "77" in script.calls[-2]            # another number: asked again, then left alone
    assert not any(c.startswith("1. A: ") for c in script.calls)                 # the dictionary knows "company" and not "compny": no second look needed
    doc = Docx(io.BytesIO(got(client, s)))
    body = doc.element.body
    assert [e.text for e in body.iter(qn("w:delText"))] == ["compny", "evry", "yaer"] and all(e.get(qn("w:author")) == "Klade" for e in body.iter(qn("w:ins"), qn("w:del")))
    clean = Docx(io.BytesIO(got(client, s, "clean")))
    assert [p.text for p in clean.paragraphs] == ["The company pays 25 000 euro every year.", "Amount\t5 000\tper year", "All is well here.", "The sum of 77 is wrnog"]
    assert [r.text for r in clean.paragraphs[0].runs if r.bold] == ["25 000 euro"] and clean.sections[0].footer.paragraphs[0].text == "Page of the report"
    s = act(client, s, do="off", n=0)
    assert Docx(io.BytesIO(got(client, s, "clean"))).paragraphs[0].text.startswith("The compny")
    assert h["items"][2]["changes"] == [{"a": 17, "b": 22, "to": "wrong", "off": True, "why": language.MEANT}]          # the dictionary has an idea at least
    s = act(client, s, do="text", n=3, text="Foot of the report")
    assert Docx(io.BytesIO(got(client, s, "clean"))).sections[0].footer.paragraphs[0].text == "Foot of the report"


def test_a_reply_that_was_cut_off(client, monkeypatch):
    def reply(system, user):
        texts = texts_of(user)
        script.cut_replies += len(texts) > 1                                    # only the first correction arrived
        return {"items": [{"n": n, "text": FIXED[t]} for n, t in texts if t in FIXED][:1]}
    script = with_model(monkeypatch, reply)
    s = run(client, "proof", [("a.docx", mixed())], task="proof")
    assert s["helper"]["used"] == 4                                             # the others were asked for again


def test_translation_keeps_the_look(client, monkeypatch):
    with_model(monkeypatch, changing({"The compny pays <1>25 000 euro<2> evry year.": "Uzņēmums maksā <1>25 000 eiro <2>katru gadu.", "Amount<1>5 000<2>per yaer": "Summa<1>5 000<2>gadā", "All is well here.": "Šeit viss ir labi.",
                                     "The sum of 77 is wrnog": "Summa 77 ir nepareiza", "Page of the reprt": "Pārskata lapa"}))
    s = run(client, "proof", [("a.docx", mixed())], task="translate", language="Latvian")
    doc = Docx(io.BytesIO(got(client, s)))
    assert [p.text for p in doc.paragraphs] == ["Uzņēmums maksā 25 000 eiro katru gadu.", "Summa\t5 000\tgadā", "Šeit viss ir labi.", "Summa 77 ir nepareiza"]
    assert [r.text for r in doc.paragraphs[0].runs if r.bold] == ["25 000 eiro"] and s["result"]["filename"] == "a - Latvian.docx" and not s["helper"]["left"]


def test_pasted_text_can_be_corrected(client, monkeypatch):
    with_model(monkeypatch, changing({"A smal mistake.": "A small mistake."}))
    s = run(client, "proof", text="A smal mistake.\nNone here.", task="proof")
    assert [(c["a"], c["b"], c["to"]) for c in s["helper"]["items"][0]["changes"]] == [(2, 6, "small")] and s["helper"]["items"][0]["kind"] == "word"


def test_what_may_be_right_is_not_changed(client, monkeypatch):
    lines = {"Pašu kapitāls": "Pašs kapitāls", "Ilgtermiņa plānā ir darbi, kurus sāks pēc gada.": "Īstermiņa plānā ir darbi, kurus sāks pēc gada.", "krājumi kopā": "Krājumi kopā",
             "Drošības nauda ir 200\u00a0000 EUR, un to atdod vēlāk.": "Drošības nauda ir 200 000 EUR un to atdod vēlāk.", "Pilsētas centralā stacija  ir slēgta.": "Pilsētas centrālā stacija ir slēgta.", "Citi rādītāji par gadu un par ceturksni": "Citi rādītāji par gadu un par ceturksni.",
             "Klienti varēs maksā ar karti.": "Klienti varēs maksāt ar karti.", "Peļņa ir liela.": "Peļņa nav liela.", "Tiek plānoti jauni darbi.": "Tiek plānots jauni darbi."}
    plain = {k.replace("\u00a0", " "): v for k, v in lines.items()}

    def reply(system, user):
        if system is language.JUDGE:
            n = int(re.search(r"(\d+)\. [AB]: .*plānot", user)[1])
            return {"items": [{"n": n, "right": "both"}]}
        return {"items": [{"n": n, "text": plain[t.replace("\u00a0", " ").replace("centrālā", "centralā")]} for n, t in texts_of(user)]}      # the dictionary was here first
    with_model(monkeypatch, reply)
    s = run(client, "proof", [("a.docx", word(*lines))], task="proof")
    h = {x["old"]: x for x in s["helper"]["items"]}
    why = {k: [c["why"] for c in x["changes"] if c["why"]] for k, x in h.items()}
    assert why["Pašu kapitāls"] == [language.NO_WORD] and why["krājumi kopā"] == [language.CAPITALS] and why["Peļņa ir liela."] == [language.OTHER] and why["Tiek plānoti jauni darbi."] == [language.UNSURE]
    assert why["Ilgtermiņa plānā ir darbi, kurus sāks pēc gada."] == [language.OTHER] and not why["Pilsētas centralā stacija  ir slēgta."] and "Citi rādītāji par gadu un par ceturksni" not in h
    assert [p.text for p in Docx(io.BytesIO(got(client, s, "clean"))).paragraphs] == ["Pašu kapitāls", "Ilgtermiņa plānā ir darbi, kurus sāks pēc gada.", "krājumi kopā", "Drošības nauda ir 200\u00a0000 EUR un to atdod vēlāk.", "Pilsētas centrālā stacija ir slēgta.",
                                                                                      "Citi rādītāji par gadu un par ceturksni", "Klienti varēs maksāt ar karti.", "Peļņa ir liela.", "Tiek plānoti jauni darbi."]
    assert s["helper"]["ask"] == 5 and h["Pašu kapitāls"]["off"] and h["Drošības nauda ir 200\u00a0000 EUR, un to atdod vēlāk."]["kind"] == "mark"
    n = h["Pašu kapitāls"]["n"]
    s = act(client, s, do="off", n=n, column=0)
    assert Docx(io.BytesIO(got(client, s, "clean"))).paragraphs[0].text == "Pašs kapitāls"
    s = act(client, s, do="all", off=False)
    assert Docx(io.BytesIO(got(client, s, "clean"))).paragraphs[0].text == "Pašu kapitāls"


def test_corrections_of_an_older_klade_open_again(client, monkeypatch):
    with_model(monkeypatch, changing({"A smal mistake.": "A small mistake."}))
    s = run(client, "proof", text="A smal mistake.\nNone here.", task="proof")
    job = jobs.manager.get(s["id"]) if hasattr(jobs, "manager") else server.manager.get(s["id"])
    job.state = {**job.state, "items": [{"src": [0], "old": "A smal mistake.", "parts": ["A small mistake."], "off": False}]}
    s = act(client, s, do="off", n=0)
    assert s["helper"]["items"][0]["changes"][0]["to"] == "small" and s["helper"]["items"][0]["off"]


def test_differences_word_by_word():
    assert language.differ("a b c d", "a x y d") == [(2, 5, "x y")] and language.differ("one two", "one, two") == [(3, 3, ",")]
    assert language._fine("Pay 5 in 2025", "Zahle 5 in 2025", "translate", False) and not language._fine("Pay 5 in 2025", "Zahle 6 in 2025", "translate", False)
    assert not language._fine("The boat is in the harbour today", "Something else entirely was written now", "proof", False)


# ── questions ────────────────────────────────────────────────────────────────────────────────────
def answers(system, user):
    q = re.search(r"\nQUESTION: (.*)", user)[1]
    return {"What is the rent?": {"found": "yes", "quotes": ["The rent is 450.00 euro a month."], "answer": "450.00 euro a month"},
            "And in a year?": {"found": "yes", "quotes": ["The rent is 450.00 euro a month."], "answer": "5 400 euro"},
            "Who insures it?": {"found": "yes", "quotes": ["Made up sentence that is nowhere in there."], "answer": "Nobody knows him"},
            "When is damage paid?": {"found": "yes", "quotes": ["Damage is paid within 15 days."], "answer": "Within 15 days"}}.get(q, {"found": "no", "quotes": [], "answer": ""})


def test_answers_come_with_their_place(client, monkeypatch):
    with_model(monkeypatch, answers)
    s = run(client, "ask", [("rent.docx", word("# Rent", "The rent is 450.00 euro a month.")), ("policy.docx", word("# Damage", "Damage is paid within 15 days."))], request="What is the rent?")
    t = s["helper"]["talk"][0]
    assert t["answer"] == "450.00 euro a month" and t["places"][0]["file"] == "rent.docx" and t["places"][0]["heading"] == "Rent"
    s = act(client, s, do="ask", text="When is damage paid?")
    assert s["helper"]["talk"][1]["places"][0]["file"] == "policy.docx"
    s = act(client, s, do="ask", text="And in a year?")
    assert s["helper"]["talk"][2]["answer"] == "" and s["helper"]["talk"][2]["note"] == "number" and s["helper"]["talk"][2]["places"]           # 5 400 stands nowhere
    s = act(client, s, do="ask", text="Who insures it?")
    assert s["helper"]["talk"][3]["note"] == "none" and s["helper"]["talk"][3]["places"] == []
    saved = "\n".join(p.text for p in Docx(io.BytesIO(got(client, s))).paragraphs)
    assert "What is the rent?" in saved and "\u201cThe rent is 450.00 euro a month.\u201d" in saved
    s = act(client, s, do="drop", n=3)
    assert len(s["helper"]["talk"]) == 3


def test_long_files_are_searched_first(client, monkeypatch):
    lines = [f"# Chapter {i}\nThis chapter tells about boats number {i} and what they carry over the sea every single day." for i in range(400)]
    lines[200] += "\nThe harbour master is called Ilze Invented."

    def reply(system, user):
        if system.startswith("A document has to be searched"):
            return {"words": ["master", "called"]}
        assert "Ilze Invented" in user and len(user) < 16000
        return {"found": "yes", "quotes": ["The harbour master is called Ilze Invented."], "answer": "Ilze Invented"}
    with_model(monkeypatch, reply)
    s = run(client, "ask", [("long.md", "\n\n".join("\n\n".join(x.split("\n")) for x in lines).encode())], request="Kas ir ostas kapteinis?")
    assert s["helper"]["talk"][0]["answer"] == "Ilze Invented" and s["helper"]["talk"][0]["places"][0]["heading"] == "Chapter 200"


# ── a new file ───────────────────────────────────────────────────────────────────────────────────
PIE = {"title": "Apple pie", "subtitle": "For 8 people", "blocks": [{"kind": "heading", "text": "Ingredients:"}, {"kind": "table", "rows": [["What", "Amount", "Unit"], ["Flour", "250", "g"], ["Apples", "1.2", "kg"]]}, {"kind": "heading", "text": "Steps"},
       {"kind": "steps", "items": ["1. Make the dough.", "**Chill** it for 30 minutes.", "Bake at 180 °C."]}, {"kind": "list", "items": ["Serve warm."]}, {"kind": "nonsense"}]}


def test_a_new_file_and_a_change(client, monkeypatch):
    def reply(system, user):
        if "CHANGE:" in user:
            new = json.loads(json.dumps(PIE))
            new["subtitle"], new["blocks"][1]["rows"][1][1] = "For 12 people", "375"
            return new
        return PIE
    script = with_model(monkeypatch, reply)
    s = run(client, "write", request="Apple pie with cinnamon", output="docx")
    assert s["result"]["filename"] == "Apple pie.docx" and [b["kind"] for b in s["helper"]["blocks"]] == ["heading", "table", "heading", "steps", "list"]
    doc = Docx(io.BytesIO(got(client, s)))
    assert [p.text for p in doc.paragraphs if p.style.name == "List Number"] == ["Make the dough.", "Chill it for 30 minutes.", "Bake at 180 °C."] and doc.tables[0].cell(1, 0).text == "Flour"
    s = act(client, s, do="change", text="for 12 people")
    assert s["helper"]["blocks"][1]["rows"][1][1] == "375" and "for 12 people" in script.calls[-1] and s["helper"]["wishes"] == ["for 12 people"]
    calls = len(script.calls)
    s = act(client, s, do="output", kind="xlsx")
    ws = book(client, s).active
    assert 375 in [c.value for row in ws for c in row] and ws.title == "Apple pie"
    s = act(client, s, do="output", kind="pptx")
    assert s["result"]["filename"] == "Apple pie.pptx"
    s = act(client, s, do="text", n=1, text="What | Amount\nButter | 100")
    assert s["helper"]["blocks"][1]["rows"] == [["What", "Amount"], ["Butter", "100"]] and len(script.calls) == calls
    s = client.post(f"/api/jobs/{s['id']}/undo").json()
    assert s["helper"]["blocks"][1]["rows"][1][0] == "Flour"
    client.delete(f"/api/jobs/{s['id']}")                                       # closed, and opened again from the list
    listed = client.get("/api/recent").json()
    assert listed[0]["title"] == "Apple pie" and listed[0]["mode"] == "write"
    client.post(f"/api/recent/{listed[0]['id']}")
    s = wait(client, listed[0]["id"])
    assert s["helper"]["blocks"][1]["rows"][1][1] == "375" and s["result"]["filename"] == "Apple pie.pptx" and len(script.calls) == calls


WORDS = ("Boats", "Yachts", "Sailors", "Harbours")


def test_a_long_file_is_written_in_parts(client, monkeypatch):
    def reply(system, user):
        if system.startswith("You plan"):
            return {"title": "Boats", "subtitle": "", "parts": [{"heading": f"Part {i}", "about": "x"} for i in range(4)]}
        if "CHANGE:" in user:
            own = json.loads(re.search(r"THIS PART\n(.*)", user)[1])["blocks"]
            return {"blocks": [] if own[0]["text"] == "Part 2" else own}
        name = re.search(r"without its heading: (Part \d)", user)[1]
        return {"blocks": [{"kind": "heading", "text": name}, {"kind": "text", "text": f"All about {name}. " + f"{WORDS[int(name[-1])]} sail. " * 250}]}
    script = with_model(monkeypatch, reply)
    s = run(client, "write", request="Everything about boats", task="long", output="pdf")
    assert len(script.calls) == 5 and [b["text"] for b in s["helper"]["blocks"] if b["kind"] == "heading"] == ["Part 0", "Part 1", "Part 2", "Part 3"]
    assert got(client, s)[:4] == b"%PDF"
    s = act(client, s, do="change", text="Without part 2")
    assert [b["text"] for b in s["helper"]["blocks"] if b["kind"] == "heading"] == ["Part 0", "Part 1", "Part 3"]


def test_no_part_comes_twice(client, monkeypatch):
    """A small model wrote the whole file again in every part"""
    heads = ["Turnover and profit", "Assets", "Costs"]
    texts = {"Turnover and profit": "The company reached a turnover of 900 EUR, which is a third more than the year before.", "Assets": "At the end of the year all assets together came to 500 EUR.", "Costs": "The largest part of the costs were the boats, they took 700 EUR."}

    def reply(system, user):
        if system.startswith("You plan"):
            return {"title": "Main numbers", "subtitle": "", "parts": [{"heading": h, "about": "x"} for h in heads]}
        name = re.search(r"without its heading: (.+?)\. x", user)[1]
        whole = [b for h in heads for b in ({"kind": "heading", "text": h}, {"kind": "text", "text": texts[h]})]
        return {"blocks": [{"kind": "text", "text": texts[name]}, *whole] if name != "Assets" else [{"kind": "text", "text": texts["Turnover and profit"].replace("which is", "that is")}, {"kind": "text", "text": texts["Assets"]}]}
    with_model(monkeypatch, reply)
    blocks = run(client, "write", request="What are the main numbers?", task="long", output="docx")["helper"]["blocks"]
    assert [(b["kind"], b["text"]) for b in blocks] == [x for h in heads for x in (("heading", h), ("text", texts[h]))]
    assert write._once([{"kind": "heading", "text": "A"}, {"kind": "list", "items": ["Milk", "Eggs"]}, {"kind": "heading", "text": "B"}, {"kind": "list", "items": ["Milk", "Eggs"]}]).__len__() == 4          # short things may come again


@pytest.mark.parametrize("wish, language", [("What are the main concerns?", "English"), ("Kādas ir galvenās problēmas?", "Latvian"), ("Какие главные проблемы?", "Russian"), ("Write a letter to the tenant in Latvian", "Latvian"), ("Uzraksti vēstuli angliski", "English"), ("Напиши письмо на латышском", "Latvian"), ("Pizza", "")])
def test_a_new_file_speaks_the_language_of_the_wish(client, monkeypatch, wish, language):
    script = with_model(monkeypatch, lambda system, user: {"title": "x", "subtitle": "", "blocks": [{"kind": "text", "text": "Something useful."}]})
    run(client, "write", [("Līgums.docx", word("LĪGUMS", "Nomas maksa ir 450 eiro mēnesī.", "Līgums ir spēkā līdz 31.01.2028."))], request=wish, output="docx")
    assert (f"Write everything in {language}." in script.calls[0]) if language else ("Write everything in" not in script.calls[0])


def test_percents_are_compared_too(client, monkeypatch):
    """17.5 % is right although nobody wrote it, 44.10 % is wrong although the number is there"""
    table = [["", "2025", "2024"], ["Neto apgrozījums", "2 820", "2 400"], ["Laivu noslodzes rādītājs", "91.30", "47.20"], ["Izmaiņas", "+44.10", ""], ["Procentu likme, %", "5.25", "4.75"]]
    said = ["Neto apgrozījums bija par 17.5 % lielāks.", "Noslodzes rādītājs uzrādīja 44.10 % pieaugumu.", "Likme ir 5.25 %.", "Apgrozījums bija 2 820 EUR.", "Apgrozījums bija 2 825 EUR."]
    with_model(monkeypatch, lambda system, user: {"title": "Rādītāji", "subtitle": "", "blocks": [{"kind": "text", "text": t} for t in said]})
    s = run(client, "write", [("Skaitļi.docx", word("Rādītāji", table=table))], request="Īss kopsavilkums par rādītājiem", output="docx")
    assert s["helper"]["strange"] == [[], ["44.10 %"], [], [], ["2 825"]]


def test_a_new_file_that_turns_a_report_around(client, monkeypatch):
    table = [["", "Piezīme", "2025 EUR", "2024 EUR"], ["Neto apgrozījums", "1", "900", "700"], ["Pārdotās produkcijas pašizmaksa", "2", "(800)", "(620)"], ["Pārskata gada peļņa", "", "100", "80"]]
    said = ["Peļņa pieauga, jo samazinājās pašizmaksa.", "Apgrozījums palielinājās līdz 900 EUR."]
    with_model(monkeypatch, lambda system, user: {"title": "Rādītāji", "subtitle": "", "blocks": [{"kind": "text", "text": t} for t in said]})
    s = run(client, "write", [("Pārskats.docx", word("# Peļņas vai zaudējumu aprēķins par 2025. gadu", "EUR", table=table))], request="Īss kopsavilkums par rādītājiem", output="docx")
    assert s["helper"]["turned"] == [["Peļņa pieauga, jo samazinājās pašizmaksa."], []]


def test_the_end_of_a_long_file_is_not_lost(client, monkeypatch):
    def reply(system, user):
        if "THIS PART" in user:
            return {"blocks": json.loads(re.search(r"THIS PART\n(.*)", user)[1])["blocks"]}
        if "CHANGE:" in user:
            script.cut_replies += 1
            return {**PIE, "blocks": PIE["blocks"][:1]}
        return PIE
    script = with_model(monkeypatch, reply)
    s = run(client, "write", request="Apple pie")
    s = act(client, s, do="change", text="in short sentences")
    assert len(s["helper"]["blocks"]) == 5


def test_what_is_needed(client, monkeypatch):
    assert send(client, "write", request="Apple pie").status_code == 400                     # no model is set up
    assert send(client, "ask", [("a.docx", word("x"))]).status_code == 400
    with_model(monkeypatch, lambda s, u: {"title": "", "blocks": []})
    assert send(client, "write", request=" ").status_code == 422
    s = wait(client, send(client, "write", request="Apple pie").json()["id"])
    assert s["status"] == "error" and "nothing useful" in s["error"]
    assert send(client, "proof", [("a.pdf", b"%PDF-1.4")]).status_code == 415
    assert client.post("/api/jobs/unknown/helper", json={"do": "drop"}).status_code == 404


def test_a_model_that_fails_leaves_the_file(client, monkeypatch):
    def reply(system, user):
        if "CHANGE:" in user:
            raise jobs.LLMError("The model is gone.")
        return PIE
    with_model(monkeypatch, reply)
    s = run(client, "write", request="Apple pie")
    s = act(client, s, do="change", text="shorter")
    assert s["helper"]["helping"]["status"] == "error" and s["helper"]["helping"]["error"] == "The model is gone." and s["undo"] == 0 and got(client, s)


def test_amounts_and_dates():
    assert [invoices.amount(x) for x in ("1 250,00", "1,250.00", "1.250,00", "-5", "12", "x")] == [1250.0, 1250.0, 1250.0, -5.0, 12.0, None]
    assert invoices.days("31.12.2025")[0][1] == datetime.date(2025, 12, 31)


# ── invoices for machines, and which of them are paid ────────────────────────────────────────────
UBL = """<?xml version="1.0"?><Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" xmlns:c="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" xmlns:b="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
<b:ID>PEP-9</b:ID><b:IssueDate>2025-11-03</b:IssueDate><b:DueDate>2025-11-17</b:DueDate><b:DocumentCurrencyCode>EUR</b:DocumentCurrencyCode>
<c:AccountingSupplierParty><c:Party><c:PartyName><b:Name>Rope Shop</b:Name></c:PartyName><c:PartyLegalEntity><b:RegistrationName>Rope and Sail Ltd</b:RegistrationName><b:CompanyID>40009999992</b:CompanyID></c:PartyLegalEntity></c:Party></c:AccountingSupplierParty>
<c:TaxTotal><b:TaxAmount currencyID="EUR">21.00</b:TaxAmount></c:TaxTotal><c:LegalMonetaryTotal><b:TaxExclusiveAmount currencyID="EUR">100.00</b:TaxExclusiveAmount><b:TaxInclusiveAmount currencyID="EUR">121.00</b:TaxInclusiveAmount><b:PayableAmount currencyID="EUR">121.00</b:PayableAmount></c:LegalMonetaryTotal></Invoice>"""


def test_electronic_invoices(client):
    s = run(client, "invoices", [("a.xml", UBL.encode())])
    r = s["helper"]["rows"][0]
    assert (r["supplier"], r["number"], r["date"], r["due"], r["net"], r["vat"], r["total"], r["why"]) == ("Rope and Sail Ltd", "PEP-9", "2025-11-03", "2025-11-17", 100.0, 21.0, 121.0, {})
    doc = Print()
    doc.page().write((72, 80), "An invoice for people")
    doc.files.append(("factur-x.xml", UBL.encode()))
    assert run(client, "invoices", [("a.pdf", doc.data())])["helper"]["rows"][0]["number"] == "PEP-9"


INVOICES = "Piegādātājs;Rēķina Nr.;Datums;Apmaksāt līdz;Kopā\nSIA Laiva;A-101;01.10.2025;15.10.2025;242,00\nSIA Laiva;A-102;03.10.2025;17.10.2025;100,00\nSIA Enkurs;77/25;05.10.2025;20.10.2025;300,00\nAS Bura;B-5;06.10.2025;20.10.2025;55,50\nSIA Mols;M-1;08.10.2025;30.12.2025;80,00\nSIA Osta;O-9;09.10.2025;12.10.2025;999,00\n"
PAYMENTS = """"Konts";"Datums";"Saņēmējs/Maksātājs";"Informācija";"Summa";"Valūta";"Debets/Kredīts"
"LV00";"01.10.2025";"";"Sākuma atlikums";"5000,00";"EUR";"K"
"LV00";"10.10.2025";"SIA Laiva";"Rēķini A-101 un A-102";"342,00";"EUR";"D"
"LV00";"11.10.2025";"Enkurs SIA";"Rēķins Nr. 77/25";"100,00";"EUR";"D"
"LV00";"12.10.2025";"Enkurs SIA";"rek. 77/25, atlikums";"150,00";"EUR";"D"
"LV00";"13.10.2025";"AS Bura";"Paldies";"55,50";"EUR";"D"
"LV00";"14.10.2025";"RIMI";"Pirkums";"12,30";"EUR";"D"
"LV00";"31.10.2025";"";"Beigu atlikums";"4340,20";"EUR";"K"
"""


def test_paid_or_not(client):
    s = run(client, "paid", [("rekini.csv", INVOICES.encode()), ("izraksts.csv", PAYMENTS.encode())], window="lv")
    h = s["helper"]
    assert h["lists"] == ["rekini.csv"] and h["statements"] == ["izraksts.csv"]
    assert {r["number"]: (r["status"], r["got"], r["how"]) for r in h["rows"]} == {"A-101": ("paid", 242.0, "number"), "A-102": ("paid", 100.0, "number"), "77/25": ("part", 250.0, "number"), "B-5": ("paid", 55.5, "name"), "M-1": ("open", 0.0, ""), "O-9": ("late", 0.0, "")}
    assert h["open"] == 50 + 80 + 999 and [p["party"] for p in h["payments"] if not p["used"]] == ["RIMI"]
    wb = book(client, s)
    assert wb.sheetnames == ["Rēķini", "Citi maksājumi"] and wb["Rēķini"]["G2"].value == "=E2-F2"
    rimi = next(i for i, p in enumerate(h["payments"]) if p["party"] == "RIMI")
    row = next(i for i, r in enumerate(h["rows"]) if r["number"] == "M-1")
    s = act(client, s, do="link", row=row, n=rimi)
    assert s["helper"]["rows"][row]["status"] == "part" and s["helper"]["rows"][row]["how"] == "hand"
    s = act(client, s, do="unlink", row=row)
    assert s["helper"]["rows"][row]["status"] == "open"


def test_the_kind_of_file_does_not_matter(client):
    files = [("s.csv", PAYMENTS.replace("A-101", "VJ-104").encode()), ("a.docx", word(*LATVIAN.split("\n"))), ("b.xml", UBL.encode())]
    h = run(client, "paid", files)["helper"]
    assert {r["number"] for r in h["rows"]} == {"VJ-104", "PEP-9"} and h["statements"] == ["s.csv"]
    s = wait(client, send(client, "paid", files[1:]).json()["id"])
    assert s["status"] == "error" and "no bank statement" in s["error"]


# ── next year's report ───────────────────────────────────────────────────────────────────────────
def report() -> bytes:
    d = Docx()
    d.add_heading("Gada pārskats 2025", 1)
    d.add_paragraph("Pārskats aptver laiku no 01.01.2025. līdz 31.12.2025. Sabiedrība dibināta 2005. gadā.")
    d.add_heading("Peļņas vai zaudējumu aprēķins par 2025. un 2024. gadu", 2)

    def table(rows):
        t = d.add_table(len(rows), len(rows[0]))
        t.style = "Table Grid"
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                t.cell(r, c).text = v
                if r == len(rows) - 1 and c:
                    t.cell(r, c).paragraphs[0].runs and setattr(t.cell(r, c).paragraphs[0].runs[0], "bold", True)
    table([["", "Piezīme", "2025 EUR", "2024 EUR"], ["Ieņēmumi", "1", "50 400", "47 100"], ["Izmaksas", "2", "(20 300)", "(19 900)"], ["Peļņa", "", "30 100", "27 200"]])
    d.add_heading("Pamatlīdzekļi", 2)
    table([["", "Laivas", "Kopā"], ["Vērtība 31.12.2024.", "8 000", "8 000"], ["Iegādāts", "1 500", "1 500"], ["Vērtība 31.12.2025.", "9 500", "9 500"]])
    d.add_heading("Nodokļi", 2)
    table([["Nodoklis", "Atlikums 31.12.2024", "Aprēķināts 2025. gadā", "Kavējuma nauda", "Atlikums 31.12.2025"], ["PVN", "310", "4 400", "12", "420"], ["Kopā", "310", "4 400", "12", "420"]])
    d.add_paragraph("2025. gada peļņa ir 30 100 EUR.")
    d.add_paragraph("Nomas līgums ir spēkā līdz 30.06.2026. Pamatkapitāls ir 2 800 EUR.")
    d.sections[0].header.paragraphs[0].text = "2025. gada pārskats"
    d.save(out := io.BytesIO())
    return out.getvalue()


def cells(data: bytes) -> list:
    return [[[c.text for c in r.cells] for r in t.rows] for t in Docx(io.BytesIO(data)).tables]


def test_next_years_report(client):
    s = run(client, "next", [("Gada pārskats 2025.docx", report())])
    h, data = s["helper"], got(client, s)
    assert h["year"] == 2025 and s["result"]["filename"] == "Gada pārskats 2026.docx"
    profit, boats, taxes = cells(data)
    assert profit == [["", "Piezīme", "2026 EUR", "2025 EUR"], ["Ieņēmumi", "1", "", "50 400"], ["Izmaksas", "2", "", "(20 300)"], ["Peļņa", "", "", "30 100"]]
    assert boats == [["", "Laivas", "Kopā"], ["Vērtība 31.12.2025.", "9 500", "9 500"], ["Iegādāts", "", ""], ["Vērtība 31.12.2026.", "", ""]]
    assert taxes[1] == ["PVN", "420", "", "", ""] and taxes[0][2] == "Aprēķināts 2026. gadā"
    doc = Docx(io.BytesIO(data))
    texts = [p.text for p in doc.paragraphs]
    assert "Pārskats aptver laiku no 01.01.2026. līdz 31.12.2026. Sabiedrība dibināta 2005. gadā." in texts and "2026. gada peļņa ir ____ EUR." in texts
    assert "Nomas līgums ir spēkā līdz 30.06.2026. Pamatkapitāls ir 2 800 EUR." in texts and doc.sections[0].header.paragraphs[0].text == "2026. gada pārskats"
    assert doc.tables[0].cell(3, 3).paragraphs[0].runs[0].bold                                                 # the total is still bold
    first, look = h["texts"][0], next(t for t in h["texts"] if t["look"])
    assert first["gaps"] == ["30 100"] and "30.06.2026" in look["old"]
    s = act(client, s, do="keep", n=first["n"])
    assert "2026. gada peļņa ir 30 100 EUR." in [p.text for p in Docx(io.BytesIO(got(client, s))).paragraphs]
    s = act(client, s, do="table", n=0)
    assert cells(got(client, s))[0][1] == ["Ieņēmumi", "1", "50 400", "47 100"]


def test_next_year_with_the_new_amounts(client):
    new = "Postenis;2026\nIeņēmumi;55000\nIzmaksas;21000\n".encode()
    s = run(client, "next", [("r.docx", report()), ("new.csv", new)])
    profit = cells(got(client, s))[0]
    assert profit[1][2:] == ["55 000", "50 400"] and profit[2][2] == "(21 000)" and s["helper"]["filled"] >= 2


# ── hidden data ──────────────────────────────────────────────────────────────────────────────────
PRIVATE = ["Valdes loceklis Jānis Ozoliņš", "Līgumu ar SIA “Zilā Laiva” paraksta Jānim Ozoliņam zināmā vietā.", "Personas kods 010190-12345, konts LV80HABA0551000000001, e-pasts janis@zilalaiva.lv, tālr. +371 20000001", "Zilā Laiva atrodas Ostas iela 5, Rīga, LV-1000. Summa 1 250,00 EUR."]


def test_private_data_is_hidden_everywhere(client):
    d = Docx()
    for x in PRIVATE:
        d.add_paragraph(x)
    d.sections[0].footer.paragraphs[0].text = "SIA Zilā Laiva"
    d.core_properties.author = "Jānis Ozoliņš"
    d.save(b := io.BytesIO())
    s = run(client, "hide", [("Zilā Laiva.docx", b.getvalue())], window="lv")
    data = got(client, s)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        raw = " ".join(re.sub(r"<[^>]+>", "", z.read(n).decode("utf-8", "ignore")) for n in z.namelist() if n.endswith((".xml", ".rels")))
    assert not re.search(r"Ozoliņ|Zilā|010190|HABA|zilalaiva|20000001|Ostas", raw) and "1 250,00 EUR" in raw and s["helper"]["left"] == []
    doc = Docx(io.BytesIO(data))
    assert doc.paragraphs[0].text == "Valdes loceklis [Persona 1]" and "[Uzņēmums 1]" in doc.paragraphs[3].text and doc.sections[0].footer.paragraphs[0].text == "[Uzņēmums 1]"
    company = next(o for o in s["helper"]["items"] if o["kind"] == "company")
    s = act(client, s, do="off", n=company["n"])
    assert "Zilā Laiva" in Docx(io.BytesIO(got(client, s))).paragraphs[3].text
    s = act(client, s, do="add", text="zināmā vietā")
    assert "zināmā" not in Docx(io.BytesIO(got(client, s))).paragraphs[1].text
    s = act(client, s, do="style", kind="bars")
    assert "\u2588\u2588\u2588\u2588" in Docx(io.BytesIO(got(client, s))).paragraphs[0].text


def test_private_data_leaves_a_pdf(client):
    doc = Print()
    page = doc.page()
    for i, x in enumerate(["Director Anna Miller", "Call +371 20000001 or anna@example.com", "The rent is 450.00 euro.", "Anna Miller signs."]):
        page.write((72, 80 + 14 * i), x, size=11)
    s = run(client, "hide", [("a.pdf", doc.data())])
    with pdfs.open(got(client, s)) as out:
        text = out[0].text()
    assert "Miller" not in text and "20000001" not in text and "example" not in text and "The rent is 450.00 euro." in text and "signs." in text


@pytest.mark.parametrize("text, found", [("Drawn By: Peter Ostas", {"Peter Ostas": "person"}), ("Zīmēja: P. Krastiņš\nPārbaudīja: Anna Upe", {"P. Krastiņš": "person", "Anna Upe": "person"}), ("REV: 1.0, Company: BRIGHT, Sheet: 1/2", {"BRIGHT": "company"}), ("Company:\nBright Lamps\nDate:", {"Bright Lamps": "company"}),
                                         ("Customer: the one who pays", {}), ("Company:\nDate: 2025-04-18", {}), ("Klients: Persona, kas pērk preci un par to samaksā visu summu", {}), ("Author: see page 2", {})])
def test_names_after_their_label(text, found):
    assert dict(hide.find(text)) == found


def test_the_corner_of_a_drawing_is_hidden_too(client, tmp_path):
    from circuits import door_sensor
    door_sensor(tmp_path / "d.pdf")
    s = run(client, "hide", [("d.pdf", (tmp_path / "d.pdf").read_bytes())])
    assert [(o["text"], o["kind"]) for o in s["helper"]["items"]] == [("A. Miller", "person")]
    with pdfs.open(got(client, s)) as out:
        assert not any("Miller" in p.text() for p in out)


def test_names_from_the_model_must_stand_in_the_text(client, monkeypatch):
    with_model(monkeypatch, lambda system, user: {"people": ["Zane Upe", "Nobody Here"], "companies": [], "places": []})
    s = run(client, "hide", text="Yesterday Zane Upe came. Zanei Upei patika.")
    assert [o["text"] for o in s["helper"]["items"]] == ["Zane Upe"] and "Zan" not in s["helper"]["text"]


# ── pages of PDFs ────────────────────────────────────────────────────────────────────────────────
def numbered(name, n) -> bytes:
    doc = Print()
    for i in range(n):
        doc.page().write((72, 80), f"{name}{i + 1}")
    return doc.data()


def page_texts(data) -> list:
    with pdfs.open(data) as doc:
        return [p.text().split() for p in doc]


def test_pages_in_any_order(client):
    s = run(client, "pages", [("a.pdf", numbered("a", 3)), ("b.pdf", numbered("b", 2))])
    assert [p["p"] for p in s["helper"]["pages"]] == [1, 2, 3, 4, 5] and [p["file"] for p in s["helper"]["pages"]] == [0, 0, 0, 1, 1]
    s = act(client, s, do="move", some=[3, 4], row=1)
    assert [t[0] for t in page_texts(got(client, s))] == ["a1", "b1", "b2", "a2", "a3"]
    s = act(client, s, do="drop", some=[0])
    s = act(client, s, do="turn", n=0)
    with pdfs.open(got(client, s)) as doc:
        assert [90 * p.turn for p in doc] == [90, 0, 0, 0]
    s = act(client, s, do="cut", n=2)
    s = act(client, s, do="numbers")
    with zipfile.ZipFile(io.BytesIO(got(client, s, "zip"))) as z:
        assert [page_texts(z.read(n)) for n in z.namelist()] == [[["b1", "1"], ["b2", "2"]], [["a2", "3"], ["a3", "4"]]]
    s = act(client, s, do="each", column=1)
    assert s["helper"]["parts"] == 4


def test_a_photo_becomes_a_page(client):
    from PIL import Image
    Image.new("RGB", (600, 400), "red").save(b := io.BytesIO(), "PNG")
    s = run(client, "pages", [("a.pdf", numbered("a", 1)), ("photo.png", b.getvalue())])
    with pdfs.open(got(client, s)) as doc:
        assert len(doc) == 2 and doc[1].rect.width > doc[1].rect.height


# ── dates ────────────────────────────────────────────────────────────────────────────────────────
def test_dates_for_the_calendar(client):
    soon = datetime.date.today() + datetime.timedelta(days=60)
    text = word("# Līgums", f"Līgums ir spēkā līdz {soon:%d.%m.%Y}. Nomas maksa jāsamaksā līdz katra mēneša 5. datumam.", "Pamats: likums, 21.12.2001. pieņemts.")
    s = run(client, "dates", [("Noma.docx", text)], window="lv")
    rows = s["helper"]["rows"]
    assert [(r["date"], r["monthly"], r["off"]) for r in rows] == [("", 5, False), ("2001-12-21", 0, True), (soon.isoformat(), 0, False)]
    ics = got(client, s).decode()
    assert ics.count("BEGIN:VEVENT") == 2 and "RRULE:FREQ=MONTHLY;BYMONTHDAY=5" in ics and f"DTSTART;VALUE=DATE:{soon:%Y%m%d}" in ics and "TRIGGER:-P7D" in ics and all(len(x.encode()) <= 75 for x in ics.split("\r\n"))
    s = act(client, s, do="text", n=2, text="Beidzas noma")
    s = act(client, s, do="before", column=30)
    ics = got(client, s).decode()
    assert "SUMMARY:Beidzas noma" in ics and "TRIGGER:-P30D" in ics
    wb = openpyxl.load_workbook(io.BytesIO(got(client, s, "xlsx")))
    assert wb.active["B2"].value and wb.active["C2"].value == "Katru mēnesi, 5. datumā"
    s = act(client, s, do="off", n=0)
    assert s["helper"]["used"] == 1


def test_names_of_dates_hold_no_new_numbers(client, monkeypatch):
    day = datetime.date.today() + datetime.timedelta(days=20)
    with_model(monkeypatch, lambda system, user: {"items": [{"n": 1, "name": "Pay 900 euro", "matters": "yes"}, {"n": 2, "name": "Contract ends", "matters": "yes"}]})
    s = run(client, "dates", text=f"Pay the rent by {day:%d.%m.%Y}.\nThe contract ends on {day:%d.%m.%Y}.")
    assert sorted(r["name"] for r in s["helper"]["rows"]) == ["Contract ends", "Pay the rent by …."] or "Contract ends" in [r["name"] for r in s["helper"]["rows"]] and not any("900" in r["name"] for r in s["helper"]["rows"])


def test_findings_are_said_in_english_for_the_window():
    from app.check.rules import Finding
    f = Finding("wrong", "sum", "Summa nesakrīt", "Augstāk ...", values={"right": "10", "said": "12", "off": "2"})
    assert f.view()["title"] == "A total does not add up" and "The report says 12" in f.view()["detail"] and "values" not in f.view()


def test_a_model_without_an_answer_stops_no_job(client, monkeypatch):
    from app.llm.base import LLMError

    def silent(system, user):
        raise LLMError("The model did not return valid JSON.")
    with_model(monkeypatch, silent)
    s = run(client, "hide", text="Director Anna Miller, phone +371 20000001, lives here.\nThe rent is 450.00 euro.")
    assert s["helper"]["used"] == 2 and any("gave no answer" in w for w in s["warnings"])
    day = datetime.date.today() + datetime.timedelta(days=20)
    assert run(client, "dates", text=f"Pay the rent by {day:%d.%m.%Y}.")["helper"]["rows"][0]["name"]


# ── what kind of file it is ──────────────────────────────────────────────────────────────────────
def test_kinds_of_files(client, tmp_path):
    from app.kinds import of_text, recognise

    annual_report.build().save(report := tmp_path / "r.docx")
    assert recognise(report, ".docx") == {"kind": "report", "year": 2025}
    assert of_text("RĒĶINS Nr. 12\nPakalpojumi\nKopā apmaksai 121,00 EUR") == "invoice" and of_text("Konta izraksts\n01.01.2025 -5,00") == "statement"
    assert of_text("NOMAS LĪGUMS\nIznomātājs un nomnieks vienojas") == "contract" and of_text("Dear all, the picnic is on Friday.") == "text" and of_text("Paid by [Person 1]") == "hidden"
    (table := tmp_path / "t.csv").write_text("Date;Payer;Amount\n01.02.2025;Mill Ltd;5,00", "utf-8")
    assert recognise(table, ".csv")["kind"] == "statement"
    r = client.post("/api/recognise", files={"file": ("a.docx", word("SERVICE AGREEMENT", "between two parties"))})
    assert r.json() == {"kind": "contract", "year": None}
    s = wait(client, send(client, "invoices", [("r.docx", report.read_bytes())]).json()["id"])
    assert s["status"] == "error" and s["error"] == "This looks like an annual report, not like an invoice."
    s = wait(client, send(client, "bank", [("r.docx", report.read_bytes())]).json()["id"])
    assert s["status"] == "error" and s["error"].endswith("not like a bank statement.")


# ── hidden names come back ───────────────────────────────────────────────────────────────────────
def test_names_come_back(client):
    from app import recent
    d = word("Līgumu ar SIA “Zilā Laiva” paraksta valdes loceklis Jānis Ozoliņš.", "Transportlīdzekļa apliecības Nr. 100777001 un sertifikāts Nr.55, kurss no Eiropas Centrālās bankas.", "SIA “Zilā Laiva” un SIA “Pūce” birojs ir Ostas iela 5, Rīga, LV-1000. Pasts: Ostas iela 5.")
    s = run(client, "hide", [("Zilā Laiva.docx", d)], window="lv")
    items = {o["text"]: o for o in s["helper"]["items"]}
    assert items["SIA “Zilā Laiva”"]["label"] == "Uzņēmums 1" and items["SIA “Pūce”"]["label"] == "Uzņēmums 2" and "100777001" in items and "Nr.55" in items and items["Ostas iela 5, Rīga, LV-1000"]["count"] == 2 and len([o for o in items.values() if o["kind"] == "address"]) == 1
    assert not any("Centrāl" in t for t in items)
    copy = got(client, s, "text").decode()
    assert "Ozoliņš" not in copy and "[Uzņēmums 2]" in copy and copy.count("[Adrese 1]") == 2
    s = act(client, s, do="off", n=items["SIA “Zilā Laiva”"]["n"])
    assert "[Uzņēmums 2]" in got(client, s, "text").decode()                    # a number never moves to another name
    s = act(client, s, do="off", n=items["SIA “Zilā Laiva”"]["n"])
    hidden = Docx(io.BytesIO(got(client, s)))
    hidden.add_paragraph("Kopsavilkums: [Persona 1] vada [Uzņēmums 1]. Nezināms ir [Persona 7].")
    hidden.save(b := io.BytesIO())
    assert recent.states("hide")[0]["id"] == s["id"]
    back = run(client, "back", [("Zilā Laiva - hidden.docx", b.getvalue())], window="lv")
    lines = [p.text for p in Docx(io.BytesIO(got(client, back))).paragraphs]
    assert lines[-1] == "Kopsavilkums: Jānis Ozoliņš vada SIA “Zilā Laiva”. Nezināms ir [Persona 7]." and lines[0] == Docx(io.BytesIO(d)).paragraphs[0].text and "Persona 7" in " ".join(back["warnings"])
    said = run(client, "back", text="[Uzņēmums 2] maksā [Persona 1].", window="lv")
    assert said["helper"]["text"] == "SIA “Pūce” maksā Jānis Ozoliņš." and got(client, said).decode() == said["helper"]["text"]
    s = wait(client, send(client, "back", text="Nothing hidden here.").json()["id"])
    assert s["status"] == "error" and s["error"].startswith("Nothing is hidden in this file")
    assert client.delete("/api/recent").status_code == 200
    s = wait(client, send(client, "back", text="[Persona 1] raksta.").json()["id"])
    assert s["status"] == "error" and "does not know the names" in s["error"]


def test_names_come_back_with_their_endings(client):
    """A label stands for a name in every form. Where the sentence is as before, the same form returns"""
    from app import recent
    lines = ["Valdes loceklis Jānis Ozoliņš", "Jānim Ozoliņam pieder Zilā Laiva.", "Ozoliņa paraksts ir SIA “Zilā Laiva” līgumā.", "Bez Jāņa Ozoliņa neviens neraksta."]
    s = run(client, "hide", [("a.docx", word(*lines))], window="lv")
    raw = got(client, s)
    for _ in range(100):                                        # the list of last files is written a moment later
        if [d for d in recent.states("hide") if d["id"] == s["id"]]:
            break
        time.sleep(0.1)
    texts = [p.text for p in Docx(io.BytesIO(raw)).paragraphs]
    assert texts[1] == "[Persona 1] pieder [Uzņēmums 1]." and not re.search("Ozoli|Zil", " ".join(texts))
    back = run(client, "back", [("a - hidden.docx", raw)], window="lv")
    assert [p.text for p in Docx(io.BytesIO(got(client, back))).paragraphs] == lines
    changed = Docx(io.BytesIO(raw))                             # an AI wrote a sentence in front, and one is gone
    changed.paragraphs[0].insert_paragraph_before("[Persona 1] vada uzņēmumu.")
    gone = changed.paragraphs[3]._element
    gone.getparent().remove(gone)
    changed.save(b := io.BytesIO())
    back = run(client, "back", [("a - hidden.docx", b.getvalue())], window="lv")
    assert [p.text for p in Docx(io.BytesIO(got(client, back))).paragraphs] == ["Jānis Ozoliņš vada uzņēmumu.", lines[0], lines[1], lines[3]]
    said = run(client, "back", text="Sveiki! [Persona 1] pieder [Uzņēmums 1].", window="lv")       # pasted from a chat
    assert said["helper"]["text"] == "Sveiki! Jānim Ozoliņam pieder Zilā Laiva."


def test_names_come_back_under_black_bars(client):
    d = word("Līgumu ar SIA “Zilā Laiva” paraksta valdes loceklis Jānis Ozoliņš.", "Valdes loceklis Pēteris Krūms", "Valdes loceklis Jānis Ozoliņš", "SIA “Pūce” maksā SIA “Zilā Laiva” avansu.", "Līguma termiņš ir viens gads.")
    s = run(client, "hide", [("Zilā Laiva.docx", d)], window="lv")
    s = act(client, s, do="style", kind="bars")
    raw = got(client, s)
    back = run(client, "back", [("a - hidden.docx", raw)], window="lv")          # nothing was changed
    assert [p.text for p in Docx(io.BytesIO(got(client, back))).paragraphs] == [p.text for p in Docx(io.BytesIO(d)).paragraphs] and not back["helper"]["open"]
    hidden = Docx(io.BytesIO(raw))                              # somebody worked on it: new words, a paragraph less, an own bar
    p = hidden.paragraphs
    p[0].runs[0].text = "Jauns ievads. " + p[0].text.replace("paraksta", "šodien paraksta")
    for r in p[0].runs[1:]:
        r.text = ""
    p[1]._element.getparent().remove(p[1]._element)
    hidden.add_paragraph("Pavisam cits teikums ar \u2588\u2588\u2588\u2588\u2588\u2588\u2588 beigās.")
    hidden.save(b := io.BytesIO())
    back = run(client, "back", [("a - hidden.docx", b.getvalue())], window="lv")
    lines = [p.text for p in Docx(io.BytesIO(got(client, back))).paragraphs]
    assert lines[0] == "Jauns ievads. Līgumu ar SIA “Zilā Laiva” šodien paraksta valdes loceklis Jānis Ozoliņš." and lines[1] == "Valdes loceklis Jānis Ozoliņš" and lines[2].startswith("SIA “Pūce” maksā SIA “Zilā Laiva”")
    assert lines[-1].count("\u2588") == 7 and len(back["helper"]["open"]) == 1 and "One black bar" in " ".join(back["warnings"]) and "Pēteris Krūms" not in str(back["helper"]["rows"])


# ── a new file from a file ───────────────────────────────────────────────────────────────────────
def test_a_letter_from_a_report(client, monkeypatch):
    blocks = [{"kind": "text", "text": "The rent is 1 450 euro a month, 17 400 a year."}, {"kind": "list", "items": ["It ends on 31.01.2028."]}]
    script = with_model(monkeypatch, lambda system, user: {"title": "Letter", "subtitle": "", "blocks": blocks})
    s = run(client, "write", [("Lease.docx", word("LEASE", "The rent is 1 450 euro a month.", "It ends on 31.01.2028."))], request="Letter to the tenant", output="docx")
    assert "SOURCE\n" in script.calls[0] and "1 450 euro" in script.calls[0] and script.calls[0].index("SOURCE") < script.calls[0].index("WISH")
    assert s["helper"]["source"] == "Lease.docx" and s["helper"]["strange"] == [["17 400"], []]
    s = run(client, "write", request="Letter", output="docx")
    assert s["helper"]["source"] == "" and "strange" not in s["helper"] and "SOURCE" not in script.calls[-1]


# ── corrections that never come again ────────────────────────────────────────────────────────────
def test_a_correction_is_never_suggested_again(client, monkeypatch):
    from app.helpers import kept
    texts = ("The Kreewold Pier is opne all year.", "Teh crane was repaired.", "The boat is opne too.")
    new = {texts[0]: "The Kreewald Pier is open all year.", texts[1]: "The crane was repaired.", texts[2]: "The boat is open too."}
    with_model(monkeypatch, changing(new))
    s = run(client, "proof", [("a.docx", word(*texts))], task="proof")
    first = next(x for x in s["helper"]["items"] if "Kreewold" in x["old"])
    k = next(i for i, c in enumerate(first["changes"]) if "Kree" in first["old"][max(0, c["a"] - 6):c["b"] + 6])
    if not first["changes"][k]["off"]:
        s = act(client, s, do="off", n=first["n"], column=k)
    s = act(client, s, do="never", n=first["n"])
    assert client.get("/api/words").json() == [["Kreewold", ""]]                 # a name is right, whatever comes of it
    first = next(x for x in s["helper"]["items"] if "Kreewold" in x["old"])
    assert first["new"] == "The Kreewold Pier is open all year."
    again = run(client, "proof", [("b.docx", word(*texts))], task="proof")
    assert "Kreewald" not in str(again["helper"]["items"]) and any(x["new"] == "The crane was repaired." for x in again["helper"]["items"])
    boat = next(x for x in again["helper"]["items"] if "boat" in x["old"])
    act(client, again, do="never", n=boat["n"])
    assert client.get("/api/words").json()[0] == ["opne", "open"]                # a usual word only with this correction
    assert client.post("/api/words/forget", json={"before": "opne", "after": "open"}).json() == [["Kreewold", ""]]
    assert kept.around("the opne door", {"a": 6, "b": 8, "to": "en"}) == ("opne", "open") and not kept.add("one, two", {"a": 3, "b": 4, "to": ""})


# ── an own invoice ───────────────────────────────────────────────────────────────────────────────
SELLER = dict(name="SIA “Ziemeļu Krasts”", reg="4000 0000 000", vat="lv40000000000", street="Jūras iela 1", city="Rīga", post="LV-1010", iban="LV80 BANK 0000 4351 9500 1")
BUYER = dict(name="AS “Dienvidu Osta”", reg="50000000002", vat="LV50000000002", street="Ostas iela 15", city="Liepāja", post="LV-3401")


def billed(client, rows, **buyer):
    s = run(client, "bill", window="lv")
    for who, party in (("seller", SELLER), ("buyer", {**BUYER, **buyer})):
        for field, text in party.items():
            s = act(client, s, do=who, field=field, text=text)
    for n, row in enumerate(rows):
        s = act(client, s, do="add") if n else s
        for field, text in row.items():
            s = act(client, s, do="row", n=n, field=field, text=text)
    return s


def test_an_invoice_is_made_and_remembered(client):
    from lxml import etree
    s = run(client, "bill", window="lv")
    v, year = s["helper"], datetime.date.today().year
    assert v["number"] == f"{year}-001" and v["kind"] == "invoice" and "seller.name" in v["missing"] and "rows" in v["missing"] and "xml" not in v["extra"] and not client.get("/api/recent").json()
    s = billed(client, [dict(name="Laivu noma", unit="men", price="1 234,56"), dict(name="Remonts", unit="st", count="7,5", price="38"), dict(name="Grāmata", count="3", price="12,345", rate="5")])
    v = s["helper"]
    assert v["missing"] == [] and v["doubts"] == [] and v["lines"] == ["1234.56", "285.00", "37.04"] and v["total"] == "1877.56" and v["seller"]["vat"] == "LV40000000000"
    text = "\n".join(p.text() for p in pdfs.open(got(client, s)))
    assert f"Rēķins Nr. {year}-001" in text and "1 877,56 EUR" in text.replace("\u00a0", " ") and "319,11" in text and "Viens tūkstotis astoņi simti septiņdesmit septiņi eiro un 56 centi" in " ".join(text.split())
    doc = Docx(io.BytesIO(got(client, s, "word")))
    assert doc.tables[2].cell(3, 5).text == "37,04" and "56 centi" in doc.paragraphs[-2].text
    root = etree.fromstring(got(client, s, "xml"))
    ns = {"b": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2", "a": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"}
    say = lambda path: [e.text for e in root.findall(path, ns)]
    assert say("a:LegalMonetaryTotal/b:PayableAmount") == ["1877.56"] and say("a:TaxTotal/a:TaxSubtotal/b:TaxAmount") == ["319.11", "1.85"] and say(".//a:Party/b:EndpointID") == ["LV40000000000", "LV50000000002"]
    assert [e.get("unitCode") for e in root.iter("{%s}InvoicedQuantity" % ns["b"])] == ["MON", "HUR", "H87"]

    s = run(client, "bill", window="lv")                         # the next one knows the company, the number and the buyer
    v = s["helper"]
    assert v["number"] == f"{year}-002" and v["seller"]["name"] == SELLER["name"] and v["buyers"] == [BUYER["name"]] and "Laivu noma" in v["goods"]
    s = act(client, s, do="pick", key=BUYER["name"])
    assert s["helper"]["total"] == "1877.56" and s["helper"]["missing"] == [] and "xml" in s["helper"]["extra"]
    assert client.get("/api/recent").json()[0]["title"] == f"Rēķins Nr. {year}-002, {BUYER['name']}"
    s = act(client, s, do="forget", key=BUYER["name"])
    assert s["helper"]["buyer"]["name"] == ""


def test_an_invoice_notices_typing_mistakes(client):
    s = billed(client, [dict(name="Preces", price="10", rate="0")], vat="LV50000000003", iban="LV80BANK0000435195002")
    said = [x for _, x in s["helper"]["doubts"]]
    assert said == ["Buyer: this VAT number has a typing mistake.", "Buyer: this account number has a typing mistake."]
    s = act(client, s, do="set", field="why", text="K")
    assert b"VATEX-EU-IC" in got(client, s, "xml") and b"<cbc:Percent>0</cbc:Percent>" in got(client, s, "xml")
    s = act(client, s, do="seller", field="vat", text="")          # not registered: no VAT and no VAT numbers at all
    xml = got(client, s, "xml")
    assert not s["helper"]["taxed"] and s["helper"]["total"] == "10.00" and b"VATEX-EU-O" in xml and b"PartyTaxScheme" not in xml
    due = s["helper"]["due"]
    s = act(client, s, do="set", field="date", text="2026-03-01")
    assert s["helper"]["due"] == "2026-03-15" != due and s["helper"]["served"] == "2026-03-01"
    for body, why in ((dict(do="row", n=0, field="price", text="ten"), "This is not a number."), (dict(do="row", n=0, field="price", text="-5"), "A price cannot be below zero."), (dict(do="set", field="date", text="soon"), "This is not a date.")):
        r = client.post(f"/api/jobs/{s['id']}/helper", json=body)
        assert r.status_code == 400 and r.json()["detail"].startswith(why)


def test_amounts_in_words_and_the_next_number():
    from decimal import Decimal
    from app.helpers import bill
    from app.helpers.numerals import spoken
    assert [spoken(Decimal(x), "lv") for x in ("0", "21.21", "101000", "1000000.02")] == ["Nulle eiro un 00 centi", "Divdesmit viens eiro un 21 cents", "Viens simts viens tūkstotis eiro un 00 centi", "Viens miljons eiro un 02 centi"]
    assert spoken(Decimal("2121.04"), "ru") == "Две тысячи сто двадцать один евро 04 цента" and spoken(Decimal("1211.01"), "en") == "One thousand two hundred eleven euros and 01 cent"
    year = datetime.date.today().year
    assert bill._after("A-099") == "A-100" and bill._after(f"{year - 1}-047") == f"{year}-001" and bill._after("") == f"{year}-001" and bill._after("7") == "8"
    assert not bill._wrong_iban("LV80BANK0000435195001") and bill._wrong_iban("LV81BANK0000435195001") and not bill._wrong_reg("40000000000") and bill._wrong_reg("40000000001")
    assert [bill.number(x) for x in ("1 234,50", "1.234,50", "1,234.50", "7", "x", "")] == ["1234.5", "1234.5", "1234.5", "7", "", ""]


# ── two lists ────────────────────────────────────────────────────────────────────────────────────
def filled(*rows) -> bytes:
    b = openpyxl.Workbook()
    for r in rows:
        b.active.append(r)
    b.save(out := io.BytesIO())
    return out.getvalue()


def test_two_lists_are_matched(client):
    ledger = filled(["Date", "Invoice No.", "Supplier", "Net", "Total"], *(["01.02.2026", f"R-{100 + i}", f"Mill {i % 3}", 10.0 * i, 12.1 * i] for i in range(1, 9)))
    theirs = filled(["Document", "Amount"], *([f"r {100 + i}", -(12.1 * i + (5 if i == 4 else 0))] for i in range(2, 9)), ["r 205", -77.0], ["r 103", 10.0])
    s = run(client, "match", [("ledger.xlsx", ledger), ("theirs.xlsx", theirs)], window="en")
    v = s["helper"]
    assert (v["key"], v["sum"], v["turned"]) == ([1, 0], [4, 1], True)          # the column "Net" has numbers too
    assert v["count"] == {"same": 5, "other": 2, "a": 1, "b": 1} and {r["name"] for r in v["other"]} == {"R-103", "R-104"} and v["about"] == "Supplier"
    three = next(r for r in v["other"] if r["name"] == "R-103")
    assert three["rows"] == 2 and three["off"] == 10.0 and round(sum(v["parts"]), 2) == v["off"]
    b = openpyxl.load_workbook(io.BytesIO(got(client, s)))
    assert b.sheetnames == ["Different amounts", "Only in list 1", "Only in list 2", "The same"] and str(b["Different amounts"]["E2"].value).startswith("=C2+D2")
    s = act(client, s, do="key", n=0, column=-1)                 # by the amount alone
    assert s["helper"]["key"] == [-1, -1] and s["helper"]["count"]["same"] == 6
    s = act(client, s, do="key", n=0, column=2)
    assert s["helper"]["key"][0] == 2 and s["helper"]["key"][1] >= 0
    same = run(client, "match", [("a.xlsx", ledger), ("b.xlsx", ledger)], window="lv")
    assert same["helper"]["count"] == {"same": 8, "other": 0, "a": 0, "b": 0} and same["helper"]["off"] == 0
    s = wait(client, send(client, "match", [("a.xlsx", ledger)]).json()["id"])
    assert s["status"] == "error" and s["error"].startswith("Two lists are needed")


def test_a_row_that_is_a_sum_by_chance_is_no_total(client):
    s = run(client, "letters", [("a.docx", word("Dear {Name}, you pay {Fee} euro.")), ("b.xlsx", filled(["Name", "Fee"], ["Anna", 10], ["Peter", 20], ["Maria", 30], ["Total", 60]))])
    assert s["helper"]["count"] == 3 and "Maria" in str(s["helper"])


def test_an_address_ends_with_its_number():
    find = next(r for k, r in hide._RULES if k == "address")
    for text, want in (("The office is at Ostas iela 5 in Riga", "Ostas iela 5"), ("Ostas iela 5a, Rīga, LV-1000", "Ostas iela 5a, Rīga, LV-1000"), ("Brīvības iela 12 k-2, 14, Rīga", "Brīvības iela 12 k-2, 14, Rīga"), ("at Harbour Street 5, Northport", "Harbour Street 5, Northport")):
        assert find.search(text)[0] == want
