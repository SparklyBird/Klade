"""An empty form, filled in from other files. Everything in them is invented."""
import io

import pytest
from docx import Document as Docx
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from test_helpers import act, client, got, run, send, wait, with_model, word  # noqa: F401 - client is a fixture

from app.helpers import form


def empty_form() -> bytes:
    d = Docx()
    d.add_heading("Iesniegums", 1)
    d.add_paragraph("Uzņēmuma nosaukums: ______________________")
    p = d.add_paragraph("Reģistrācijas numurs: ")
    p.add_run("________________").bold = True
    d.add_paragraph("Es, _________________________, lūdzu piešķirt ____________ EUR.")
    d.add_paragraph("____________________")
    d.add_paragraph("(kontaktpersonas tālrunis)")
    d.add_paragraph("Liepājā, 20__. gada ___. ______________")
    d.add_paragraph("☐ Piekrītu  ☐ Nepiekrītu")
    t = d.add_table(3, 2)
    for r, a in enumerate(("E-pasts", "Adrese", "Paraksts")):
        t.cell(r, 0).text = a
    d.add_paragraph("{Projekts}")
    d.add_paragraph("Paraksts: ______________")
    d.save(out := io.BytesIO())
    return out.getvalue()


FACTS = word("# Par mums", "Uzņēmuma nosaukums: SIA “Zilā laiva”", "Reģistrācijas numurs: 40009999991", "Mūsu birojs atrodas Ostas ielā 5, Liepājā, un tur strādā Anna Kalniņa.", table=[["E-pasts", "anna@zilalaiva.example"], ["Tālrunis", "20000001"]])


def lines(client, s) -> list:
    d = Docx(io.BytesIO(got(client, s)))
    return [p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells]


def test_places_of_a_form():
    found = [(f["label"], f["kind"]) for f in form.places(Docx(io.BytesIO(empty_form())))]
    more = Docx()
    for x in ("I, ____________________, was born on ____________.", "20__. gada ___. ______________", "______________", "______________"):
        more.add_paragraph(x)
    assert [(f["label"], f["kind"]) for f in form.places(more)] == [("I, … , was born on", "text"), (", was born on".strip(", "), "text"), ("#date", "date"), ("20__. gada ___. ______________", "text")][:3]
    assert found == [("Uzņēmuma nosaukums", "text"), ("Reģistrācijas numurs", "text"), ("Es", "text"), ("lūdzu piešķirt", "text"), ("kontaktpersonas tālrunis", "text"), ("Liepājā", "date"), ("Piekrītu", "tick"), ("Nepiekrītu", "tick"), ("Projekts", "text"), ("E-pasts", "text"), ("Adrese", "text")]


def test_what_stands_beside_its_name(client):
    s = run(client, "form", [("Iesniegums.docx", empty_form()), ("Par mums.docx", FACTS)], window="lv")
    h = s["helper"]
    by = {f["label"]: f for f in h["fields"]}
    assert (by["Uzņēmuma nosaukums"]["value"], by["Reģistrācijas numurs"]["value"], by["E-pasts"]["value"]) == ("SIA “Zilā laiva”", "40009999991", "anna@zilalaiva.example")
    assert by["Uzņēmuma nosaukums"]["place"]["file"] == "Par mums.docx" and by["Adrese"]["value"] == "Ostas ielā 5, Liepājā" and h["form"] == "Iesniegums.docx" and h["left"] == 4 and h["filled"] == 5 and by["kontaktpersonas tālrunis"]["value"] == "20000001", h
    s = act(client, s, do="text", n=by["Es"]["n"], text="Anna Kalniņa")
    s = act(client, s, do="text", n=by["Liepājā"]["n"], text="28.12.2025")
    s = act(client, s, do="tick", n=by["Piekrītu"]["n"])
    s = act(client, s, do="text", n=by["Projekts"]["n"], text="Jauna laiva")
    text = lines(client, s)
    assert "Es, Anna Kalniņa, lūdzu piešķirt ____________ EUR." in text and "Liepājā, 2025. gada 28. decembrī" in text and "☒ Piekrītu  ☐ Nepiekrītu" in text and "Jauna laiva" in text and "Paraksts: ______________" in text and "anna@zilalaiva.example" in text
    d = Docx(io.BytesIO(got(client, s)))
    assert next(r for p in d.paragraphs for r in p.runs if "40009999991" in r.text).bold


def test_the_model_needs_a_sentence(client, monkeypatch):
    facts = word("# Par mums", "Uzņēmuma nosaukums: SIA “Zilā laiva”", "Mūsu birojs atrodas Ostas ielā 5, Liepājā, un tur strādā Anna Kalniņa.", "Laivas stāv Jūras ielā 1, Liepājā.")          # two addresses, so the rules leave it to the model

    def reply(system, user):
        rows = dict(reversed(x.split(". ", 1)) for x in user.split("PLACES OF THE FORM\n")[1].split("\n\n")[0].split("\n"))
        n = lambda word: next(int(v) for k, v in rows.items() if word in k)
        sentence = "Mūsu birojs atrodas Ostas ielā 5, Liepājā, un tur strādā Anna Kalniņa."
        return {"items": [{"n": n("Adrese"), "value": "Ostas ielā 5, Liepājā", "quote": sentence}, {"n": n("Es"), "value": "Jānis Bērziņš", "quote": sentence}, {"n": n("piešķirt"), "value": "5000", "quote": "Lūdzam 5000 eiro."}, {"n": 99, "value": "x", "quote": sentence}]}
    with_model(monkeypatch, reply)
    by = {f["label"]: f for f in run(client, "form", [("Iesniegums.docx", empty_form()), ("Par mums.docx", facts)], window="lv")["helper"]["fields"]}
    assert by["Adrese"]["value"] == "Ostas ielā 5, Liepājā" and by["Adrese"]["by"] == "ai" and by["Es"]["value"] == "" and by["lūdzu piešķirt"]["value"] == ""


def test_words_of_the_user_count_too(client):
    h = run(client, "form", [("Iesniegums.docx", empty_form())], window="lv", request="E-pasts: birojs@example.com\nAdrese: Jūras iela 1, Liepāja")["helper"]
    by = {f["label"]: f["value"] for f in h["fields"]}
    assert by["E-pasts"] == "birojs@example.com" and by["Adrese"] == "Jūras iela 1, Liepāja" and h["sources"] == ["Jūsu teksts"]


def test_fields_of_word(client):
    d = Docx()
    d.add_paragraph("Name:")._p.append(parse_xml(f'<w:sdt {nsdecls("w")}><w:sdtPr><w:alias w:val="Company"/><w:showingPlcHdr/></w:sdtPr><w:sdtContent><w:r><w:t>Click here to enter text.</w:t></w:r></w:sdtContent></w:sdt>'))
    p = d.add_paragraph("City: ")
    for kind, text in (("begin", None), (None, " FORMTEXT "), ("separate", None), ("", "\u2002\u2002\u2002"), ("end", None)):
        r = p.add_run()
        if kind:
            e = OxmlElement("w:fldChar")
            e.set(qn("w:fldCharType"), kind)
        else:
            e = OxmlElement("w:t" if kind == "" else "w:instrText")
            e.text = text
        r._r.append(e)
    d.save(out := io.BytesIO())
    s = run(client, "form", [("f.docx", out.getvalue())], request="Company: Boat Works\nCity: Riga")
    assert [(f["label"], f["value"]) for f in s["helper"]["fields"]] == [("Company", "Boat Works"), ("City", "Riga")]
    xml = "".join(e.text or "" for e in Docx(io.BytesIO(got(client, s))).element.body.iter(qn("w:t")))
    assert "Boat Works" in xml and "City: Riga" in xml and "Click here" not in xml


@pytest.mark.parametrize("files, why", [([("a.docx", word("Just a letter without any place."))], "found no place to fill in"), ([("a.txt", b"Name: x and more words here")], "Add the form as a Word file")])
def test_what_is_no_form(client, files, why):
    s = wait(client, send(client, "form", files).json()["id"])
    assert s["status"] == "error" and why in s["error"]


REPORT = ["# SIA Zilā Laiva", "2025. gada pārskats", "# Bilance", "# Peļņas vai zaudējumu aprēķins", "Neto apgrozījums pieauga. Pašu kapitāls ir 5 000 EUR. Pamatlīdzekļi ir uzskaitīti iegādes vērtībā.", "___________________________ ___________________________", "Anna Kalniņa Jānis Bērziņš", "Valdes loceklis Valdes loceklis", "Pārskatu sastādīja: ______________ grāmatvede Ilze Ozola"]


def test_a_report_is_no_form(client):
    table = [["Pamatlīdzekļi", "", ""], ["Sākotnējā vērtība", "", ""], ["31.12.2024", "1 200", "300"], ["Kopā", "", "1 500"]]
    doc = Docx(io.BytesIO(word(*REPORT, table=table)))
    assert form.places(doc) == []
    s = wait(client, send(client, "form", [("Pārskats.docx", word(*REPORT, table=table))]).json()["id"])
    assert s["status"] == "error"
    assert s["error"].startswith("This looks like an annual report, not like an empty form.")
    h = run(client, "form", [("Pārskats.docx", word(*REPORT, table=table)), ("Iesniegums.docx", empty_form())], window="lv")["helper"]
    assert h["form"] == "Iesniegums.docx" and h["sources"] == ["Pārskats.docx"]


def test_only_the_form(client):
    s = run(client, "form", [("Iesniegums.docx", empty_form())], window="lv")
    assert any(w.startswith("Only the form was added") for w in s["warnings"]) and s["helper"]["left"] == 9
    s = run(client, "form", [("Iesniegums.docx", empty_form()), ("Par mums.docx", FACTS)], window="lv")
    assert not any(w.startswith("Only the form was added") for w in s["warnings"])
