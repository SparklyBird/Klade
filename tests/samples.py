"""One invented file of every kind, for the tests that try everything. No name, number or company in them is real."""
import io
import re
import unicodedata
import zipfile
from pathlib import Path

import annual_report
import openpyxl
import planted
import tabular
from circuits import door_sensor, remote
from docx import Document as Docx
from docx.shared import Pt
from PIL import Image, ImageDraw, ImageFilter
from prints import Print
from pptx import Presentation
from pptx.util import Inches

FACTS = ["Revenue grew 12.4% to 48.2 million euros in 2025, driven by strong demand in the Baltic region.", "Customer satisfaction reached 91% in the annual survey.", "Operating costs increased by 5.1% because of higher logistics prices.",
         "The board expects revenue growth of 8% to 10% in 2026.", "The harbour served 1 240 boats in 2025, 85 more than the year before.", "A new pier was opened on 14.05.2025 and cost 310 000 euros."]
QUARTERS = [["Quarter", "Revenue (EUR m)"], ["Q1", "10.1"], ["Q2", "11.5"], ["Q3", "12.9"], ["Q4", "13.7"]]
CONTRACT = ["The fee of 1 450.00 euro is paid by the 5th day of each month.", "The contract ends on 07.03.2027. It can be renewed until 05.02.2027.", "It was signed on 12.03.2024 by director Anna Miller for SIA “Blue Boat”, Reg. No. 40009999991.",
            "Questions go to anna@blueboat.example or +371 20000001. The office is at Ostas iela 5, Rīga, LV-1000."]
RENT = ["The landlord Blue Boat Ltd, hereinafter the Landlord, lets a boat house of 40 square metres to Morning Ltd.", "The rent is 450.00 EUR a month and is payable by the 10th day of each month.", "For late payment the tenant pays a penalty of 0.5% of the debt per day.", "The Landlord may increase the rent once a year.",
        "The contract is valid until 31.12.2027 and is renewed automatically for one year.", "The tenant may terminate it with six months' notice.", "The deposit of 900.00 EUR is not refundable when the tenant leaves early.", "Disputes are settled in court in Riga."]
MAIL = """From: Anna Miller <anna@blueboat.example>
To: office@harbour.example
Subject: Delivery of the ropes
Date: Tue, 04 Mar 2025 09:15:00 +0200
Message-ID: <rope-1@blueboat.example>
MIME-Version: 1.0
Content-Type: text/plain; charset=utf-8

Hello,

we can deliver the ropes on 12.03.2025. The price is 242.00 EUR.
Can you please confirm the delivery until Friday?

Kind regards
Anna Miller

On Mon, 3 Mar 2025 at 10:00, Peter Smith wrote:
> Hello Anna, when can you deliver 5 ropes?
"""
RECEIPTS = ["""SIA RIMI LATVIA
Rimi Mini Krasta
Krasta iela 46, Rīga
PVN MAKS. KODS LV40009999991
--------------------------------
Piens Limbažu 2,5% 1L     1,29 A
Rupjmaize 700g            1,89 A
Siers Holandes 300g       4,35 A
Atlaide                  -0,50 A
Kafija 500g               7,99 B
--------------------------------
STARPSUMMA               15,02
KOPĀ EUR                 15,02
BANKAS KARTE             15,02
Nodoklis  %   Bez PVN  PVN  Ar PVN
A       12,00   6,28  0,75   7,03
B       21,00   6,60  1,39   7,99
ČEKS NR. 004521/3
14.03.2025 18:42:10""", """CIRCLE K LATVIA SIA
Reģ. Nr. 40009999992
Dīzeļdegviela miles
41,20 l x 1,549 EUR/l   63,82 A
Kafija latte             2,90 A
SUMMA APMAKSAI EUR      66,72
PVN 21%  55,14  11,58
VISA ************1234   66,72
Dok. Nr. 7781-22
2025-03-15 07:55""", """Kafejnīca "Pie Bākas"
Ostas iela 5, Liepāja
Dienas zupa         1 x 4,50   4,50
Karbonāde           2 x 8,90  17,80
Kvass               2 x 1,60   3,20
Kopā:                         25,50
t.sk. PVN 12%                  2,73
Saņemta skaidra nauda         30,00
Izdota                         4,50
17.03.2025. 13:20
Kvīts Nr. A-118"""]
UBL = """<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
<cbc:ID>SAIL-7</cbc:ID><cbc:IssueDate>2025-10-01</cbc:IssueDate><cbc:DueDate>2025-10-15</cbc:DueDate><cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode>
<cac:AccountingSupplierParty><cac:Party><cac:PartyName><cbc:Name>Sail Ltd</cbc:Name></cac:PartyName><cac:PartyLegalEntity><cbc:RegistrationName>Sail Ltd</cbc:RegistrationName><cbc:CompanyID>40009999991</cbc:CompanyID></cac:PartyLegalEntity></cac:Party></cac:AccountingSupplierParty>
<cac:TaxTotal><cbc:TaxAmount currencyID="EUR">21.00</cbc:TaxAmount></cac:TaxTotal>
<cac:LegalMonetaryTotal><cbc:TaxExclusiveAmount currencyID="EUR">100.00</cbc:TaxExclusiveAmount><cbc:TaxInclusiveAmount currencyID="EUR">121.00</cbc:TaxInclusiveAmount><cbc:PayableAmount currencyID="EUR">121.00</cbc:PayableAmount></cac:LegalMonetaryTotal>
</Invoice>"""
CAMT = """<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02"><BkToCstmrStmt><Stmt><Id>1</Id><Acct><Id><IBAN>LV00TEST0000000000000</IBAN></Id><Ccy>EUR</Ccy></Acct>
<Bal><Tp><CdOrPrtry><Cd>OPBD</Cd></CdOrPrtry></Tp><Amt Ccy="EUR">500.00</Amt><CdtDbtInd>CRDT</CdtDbtInd><Dt><Dt>2025-10-01</Dt></Dt></Bal>
<Bal><Tp><CdOrPrtry><Cd>CLBD</Cd></CdOrPrtry></Tp><Amt Ccy="EUR">379.00</Amt><CdtDbtInd>CRDT</CdtDbtInd><Dt><Dt>2025-10-31</Dt></Dt></Bal>
<Ntry><Amt Ccy="EUR">121.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><BookgDt><Dt>2025-10-09</Dt></BookgDt><NtryDtls><TxDtls><RltdPties><Cdtr><Nm>Sail Ltd</Nm></Cdtr></RltdPties><RmtInf><Ustrd>Invoice SAIL-7</Ustrd></RmtInf></TxDtls></NtryDtls></Ntry>
</Stmt></BkToCstmrStmt></Document>"""


def table(doc, rows):
    t = doc.add_table(len(rows), len(rows[0]))
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            t.cell(r, c).text = str(v)
    return t


def word(path: Path, title: str, parts: list):
    """parts: words, ("h", heading) or a table as a list of rows"""
    d = Docx()
    d.add_paragraph(title, style="Title")
    for x in parts:
        if isinstance(x, tuple):
            d.add_heading(x[1], 1)
        elif isinstance(x, list):
            table(d, x)
        else:
            d.add_paragraph(x)
    d.sections[0].footer.paragraphs[0].text = f"{title}, page"
    d.save(path)


def picture(path: Path, words: list, size=(1240, 900)):
    im = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(im)
    for i, w in enumerate(words):
        draw.text((60, 60 + 60 * i), w, fill="black", font_size=32)
    draw.rectangle((40, 40, size[0] - 40, size[1] - 40), outline="navy", width=4)
    im.save(path)


def pdf(path: Path, pages: list, **more):
    d = Print()
    for lines in pages:
        p = d.page()
        for i, line in enumerate(lines):
            p.write((60, 80 + 22 * i), line, size=16 if not i else 11)
    d.save(path, **more)


def _columns(text: str) -> list:
    """[(line, column, columns, words)] of a receipt, in the plain letters most of their printers have"""
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return [(i, n, len(parts), words) for i, x in enumerate(text.split("\n")) for parts in (re.split(r"\s{2,}", x),) for n, words in enumerate(parts)]


def receipt(path: Path, text: str, angle: float = 1.5):
    """A photo of a receipt on a dark table."""
    paper = Image.new("L", (640, 38 * text.count("\n") + 120), 245)
    draw = ImageDraw.Draw(paper)
    for i, n, of, words in _columns(text):
        x = 40 if not n else 590 - (of - 1 - n) * 120 - int(draw.textlength(words, font_size=27))
        draw.text((x, 40 + 38 * i), words, fill=40, font_size=27)
    paper = paper.rotate(angle, expand=True, fillcolor=110, resample=Image.BICUBIC)
    photo = Image.new("L", (paper.width + 220, paper.height + 220), 110)
    photo.paste(paper, (110, 110))
    photo.convert("RGB").save(path, quality=88)


def receipts(path: Path, texts: list):
    """The same as a PDF with text"""
    d = Print()
    for text in texts:
        page = d.page(260, 14 * text.count("\n") + 60)
        for i, n, of, words in _columns(text):
            page.write((20 if not n else 230 - (of - n) * 52, 30 + 14 * i), words, size=9)
    d.save(path)


MEETING = """Boat club weekly meeting, 12.01.2026, 10:00
Place: harbour office
Present: Anna Miller, Peter Smith, Laura Brown
Missing: Tom Green
Chair: Anna Miller

1. Pier repairs
The pier needs 14 new planks. The offer from the carpenter is 2,400 EUR.
Decided: order the planks from the carpenter for 2,400 EUR.
Peter calls the carpenter until 20.01.
Laura sends the invoice to all members until 31.01.2026.

2. Summer party
The party is on the second weekend of July. There were 80 guests last year.
Anna checks the prices of three tents.

Next meeting: 26.01.2026 at 10:00
"""


def signature(size=(900, 500), paper_color=(214, 208, 196), pen=(30, 40, 120), shade=True) -> bytes:
    """A photo of a signature: gray paper, darker on one side"""
    im = Image.new("RGB", size, paper_color)
    d = ImageDraw.Draw(im)
    points = [(250, 300), (300, 180), (340, 320), (400, 210), (430, 300), (500, 250), (650, 260)]
    d.line(points, fill=pen, width=9, joint="curve")
    im = im.filter(ImageFilter.GaussianBlur(1.5))
    if shade:
        dark = Image.linear_gradient("L").rotate(90).resize(size).point(lambda v: 150 + v * 105 // 255)
        im = Image.composite(im, Image.new("RGB", size, "black"), dark)
    im.save(out := io.BytesIO(), "JPEG", quality=85)
    return out.getvalue()


def make(folder: Path) -> dict:
    """{short name: file}"""
    folder.mkdir(parents=True, exist_ok=True)
    f = lambda name: folder / name
    annual_report.build().save(f("Gada pārskats 2025.docx"))
    word(f("Report.docx"), "Annual Report 2025", [("h", "Results"), FACTS[0], FACTS[1], QUARTERS, FACTS[2], ("h", "Outlook"), *FACTS[3:]])
    word(f("Report draft.docx"), "Annual Report 2025", [("h", "Results"), FACTS[0].replace("48.2", "47.9"), FACTS[1], [*QUARTERS[:4], ["Q4", "13.1"]], ("h", "Outlook"), *FACTS[3:]])
    word(f("Contract.docx"), "Service contract", [("h", "Payment"), CONTRACT[0], ("h", "End"), *CONTRACT[1:]])
    word(f("Mistakes.docx"), "Harbour report", ["The harbour recieve 120 boats evry summer.", "In the long-term items stand amounts for later.", "Teh pier was repaired.", "The new flurbiton was painted.", [["Item", "2025"], ["Fees", "12 400"], ["Repairs per yaer", "3 100"]]])
    for i, (net, vat) in enumerate((("200.00", "42.00"), ("100.00", "21.00")), 1):
        word(f(f"Invoice {i}.docx"), "Harbour Tools Ltd", ["Reg. No. 40009999991", f"Invoice No: HT-{76 + i}", f"Invoice date: 0{i}.10.2025", "Due date: 20.10.2025", f"Subtotal {net} EUR", f"VAT 21% {vat} EUR", f"Total due {float(net) + float(vat):.2f} EUR"])
    word(f("Letter.docx"), "Reminder", ["Dear {Customer},", "your invoice of {Amount} EUR has not been paid yet. Please pay it by {Date}.", "Harbour Tools Ltd"])
    Docx().save(f("Empty.docx"))
    book = openpyxl.Workbook()
    for row in (["Date", "Invoice", "Supplier", "Total"], ["01.10.2025", "HT-77", "Harbour Tools Ltd", 242.0], ["02.10.2025", "HT-78", "Harbour Tools Ltd", 121.0], ["05.10.2025", "R-12", "Rope Ltd", 55.5], ["Total", None, None, "=SUM(D2:D4)"]):
        book.active.append(row)
    book.create_sheet("Second").append(["Only words here"])
    book.save(f("Ledger.xlsx"))
    f("Salaries 2027-01.xlsx").write_bytes(tabular.workbook(tabular.PAYROLL, "Salaries"))
    f("Payments.xlsx").write_bytes(tabular.workbook(tabular.PAYMENTS, "Payments"))
    f("Account card.xlsx").write_bytes(tabular.workbook(tabular.CARD, "Customers"))
    f("Partners.xlsx").write_bytes(tabular.workbook(tabular.PARTNERS, "Partners"))
    f("Supplier.csv").write_text("Document;Amount\nHT 77;-242,00\nHT 78;-120,00\nHT 99;-10,00\n", "utf-8")
    f("Sales.csv").write_text("Town;March;April\nRiga;1000;1500\nLiepaja;800;200\nCesis;300;310\n", "utf-8")
    f("Customers.csv").write_text("Customer;Amount;Date\nMorning Ltd;1 250,00;31.01.2026\nEvening Ltd;99,90;15.02.2026\n", "utf-8")
    f("Statement.csv").write_text('"Date";"Partner";"Details";"Amount";"Debit/Credit"\n"01.10.2025";"";"Opening balance";"1000,00";"K"\n"09.10.2025";"Harbour Tools Ltd";"Invoice HT-77";"242,00";"D"\n"10.10.2025";"RIMI HYPER 12";"PURCHASE";"25,40";"D"\n'
                                  '"12.10.2025";"SIA Laivu Nams";"Salary";"1500,00";"K"\n"31.10.2025";"";"Closing balance";"2232,60";"K"\n', "utf-8")
    f("Statement.xml").write_text(CAMT, "utf-8")
    f("Invoice.xml").write_text(UBL, "utf-8")
    pdf(f("Report.pdf"), [["Annual Report 2025", *FACTS[:3]], ["Outlook", *FACTS[3:]]])
    pdf(f("Contract.pdf"), [["Service contract", *CONTRACT[:2]], [CONTRACT[2][:90], CONTRACT[3][:90]]])
    door_sensor(f("Door sensor.pdf"))
    remote(f("Lamp.pdf"))
    planted.write(f("Contradictions.docx"), "en")
    receipts(f("Receipts.pdf"), RECEIPTS[:2])
    receipts(f("Receipt.pdf"), RECEIPTS[2:])
    receipt(f("Receipt.jpg"), RECEIPTS[0])
    form = Docx()
    form.add_heading("Application", 1)
    for x in ("Company name: ______________________", "Registration number: ________________", "I, _________________________, ask for ____________ EUR for the new pier.", "20__. gada ___. ______________", "☐ I agree  ☐ I do not agree", "Signature: ______________"):
        form.add_paragraph(x)
    table(form, [["E-mail", ""], ["Address", ""], ["Contact phone", ""]])
    form.save(f("Form.docx"))
    word(f("About us.docx"), "About us", ["Company name: Blue Boat Ltd", "Registration number: 40009999991", "The office is at Ostas iela 5 in Riga, and Anna Miller answers the phone there.", [["E-mail", "anna@blueboat.example"], ["Phone", "+371 20000001"]]])
    word(f("Rent contract.docx"), "Rent contract", [("h", "1. Rent"), *RENT[:4], ("h", "2. End"), *RENT[4:]])
    f("Mail.eml").write_bytes(MAIL.encode())
    f("Meeting.txt").write_text(MEETING, "utf-8")
    d = Docx()                                                  # an old address in all the places a file can have it, also broken up by formats
    d.add_heading("Līgums ar SIA Zilā jūra", 1)
    p = d.add_paragraph("Adrese: ")
    p.add_run("Jūras ").bold = True
    p.add_run("iela 1").italic = True
    p.add_run(", Rīga, 2025. gads.")
    d.add_paragraph("Birojs atrodas Jūras ielā 1 kopš 2019. gada.")
    table(d, [["Piegāde", "Jūras iela 1"], ["Rēķini", "JŪRAS IELA 1"]])
    d.sections[0].footer.paragraphs[0].text = "SIA Zilā jūra, Jūras iela 1"
    d.save(f("Address 2025.docx"))
    book = openpyxl.Workbook()
    for row in (["Objekts", "Adrese", "Gads", "Summa"], ["Birojs", "Jūras iela 1", 2025, 1200], ["Noliktava", "Jūras iela 11", 2025, 2025], ["Kopā", None, None, "=SUM(D2:D3)"]):
        book.active.append(row)
    book.active.oddFooter.center.text = "Jūras iela 1 & Co"
    book.save(f("Address.xlsx"))
    f("Accounts.csv").write_text("Number;Name\n" + "\n".join(f"{n};{t}" for n, t in (("2311", "Customers"), ("2621", "Bank account"), ("5311", "Suppliers"), ("57211", "VAT"), ("6111", "Sales"), ("7111", "Materials"), ("7711", "Phone"), ("7761", "Fuel"), ("7771", "Other costs"), ("7551", "Rent"))) + "\n", "utf-8")
    deck = Presentation()
    for title, body in (("Harbour in 2025", FACTS[:2]), ("Outlook", FACTS[3:5])):
        s = deck.slides.add_slide(deck.slide_layouts[1])
        s.shapes.title.text, s.placeholders[1].text = title, "\n".join(body)
    s = deck.slides.add_slide(deck.slide_layouts[5])
    s.shapes.title.text = "Quarters"
    t = s.shapes.add_table(5, 2, Inches(1), Inches(2), Inches(6), Inches(2)).table
    for r, row in enumerate(QUARTERS):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    deck.save(f("Deck.pptx"))
    f("Notes.txt").write_text("Annual Report 2025\n\n" + "\n\n".join(FACTS), "utf-8")
    f("Notes.md").write_text("# Annual Report 2025\n\n- " + "\n- ".join(FACTS) + "\n\n| Quarter | Revenue |\n|---|---|\n| Q1 | 10.1 |\n| Q2 | 11.5 |\n", "utf-8")
    f("Page.html").write_text("<html><head><title>Report</title><script>alert(1)</script></head><body><h1>Annual Report 2025</h1>" + "".join(f"<p>{x}</p>" for x in FACTS) + "<table><tr><th>Quarter</th><th>Revenue</th></tr><tr><td>Q1</td><td>10.1</td></tr></table></body></html>", "utf-8")
    f("Form.j2").write_text("# {{ title or 'Report 2025' }}\n{% for x in range(3) %}\nThe harbour served {{ x + 10 }} boats on day {{ x + 1 }} of the year.\n{% endfor %}", "utf-8")
    picture(f("Photo.png"), ["Harbour Tools Ltd", "Invoice No: HT-77", "Total due 242.00 EUR"])
    picture(f("Photo.jpg"), ["Harbour Tools Ltd", "Second page"])
    d = Docx()                                                  # everything Word can do that is not a plain paragraph
    d.add_paragraph("Mixed things", style="Title")
    d.add_picture(str(f("Photo.png")), Pt(200))
    p = d.add_paragraph("One word is ")
    p.add_run("bold").bold = True
    p.add_run(", tab\there and a number 1 234,56.")
    t = table(d, [["Name", "2025", "2024"], ["Boats", "10", "8"], ["Piers", "5", "7"], ["Total", "15", "15"]])
    t.cell(0, 0).merge(t.cell(0, 1))
    t.cell(1, 1).add_table(1, 1).cell(0, 0).text = "inner"
    d.add_page_break()
    d.add_paragraph("Кириллица, ελληνικά, 日本語, emoji 🚢 and “quotes”.")
    d.save(f("Mixed.docx"))
    return {p.name: p for p in sorted(folder.iterdir()) if p.is_file()}


def broken(folder: Path, good: dict) -> dict:
    """Files that are damaged, locked, empty, enormous on the inside or not what their name says."""
    folder.mkdir(parents=True, exist_ok=True)
    f = lambda name: folder / name
    for name in ("Report.docx", "Ledger.xlsx", "Deck.pptx", "Report.pdf", "Photo.png"):
        data, (stem, ext) = good[name].read_bytes(), name.rsplit(".", 1)
        f(f"half.{ext}").write_bytes(data[:len(data) // 2])
        f(f"zero.{ext}").write_bytes(b"")
        f(f"noise.{ext}").write_bytes(data[:4] + bytes(range(256)) * 40)
    for ext in ("txt", "csv", "md", "html", "xml", "j2"):
        f(f"zero.{ext}").write_bytes(b"")
        f(f"noise.{ext}").write_bytes(bytes(range(256)) * 20)
        f(f"blank.{ext}").write_text(" \n\t\n ", "utf-8")
    f("utf16.csv").write_text("Name;Amount\nPīrāgs;1,50\nŽagars;2,50\n", "utf-16")
    f("cp1257.csv").write_bytes("Vārds;Summa\nPīrāgs;1,50\nŽagars;2,50\n".encode("cp1257"))
    f("bom.csv").write_bytes("\ufeffVārds,Summa\nPīrāgs,1.50\n".encode("utf-8"))
    f("wide.csv").write_text(";".join(f"c{i}" for i in range(400)) + "\n" + ";".join(str(i) for i in range(400)), "utf-8")
    f("one cell.csv").write_text("x", "utf-8")
    f("loop.j2").write_text("{% for i in range(10**9) %}x{% endfor %}", "utf-8")
    f("wrong.j2").write_text("{{ a.b.c }} {% if %}", "utf-8")
    f("entity.xml").write_text('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;"><!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;">]><Invoice>&c;&c;&c;</Invoice>', "utf-8")
    d = Print()
    d.page().write((60, 80), "Report")
    d.save(f("locked.pdf"), "secret")
    blank = Print()
    blank.page()
    blank.save(f("blank.pdf"))
    f("report.docx").write_bytes(good["Report.pdf"].read_bytes())       # a PDF that was renamed
    f("a deck.docx").write_bytes(good["Deck.pptx"].read_bytes())
    f("a book.docx").write_bytes(good["Ledger.xlsx"].read_bytes())
    f("a word file.xlsx").write_bytes(good["Report.docx"].read_bytes())
    f("locked.docx").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(4000))
    f("words.pdf").write_text("only text", "utf-8")
    with zipfile.ZipFile(f("bomb.docx"), "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", b"0" * 300_000_000)
    book = openpyxl.Workbook()
    book.active["A1"] = "=1/0"
    book.active["XFD1048576"] = "far away"
    book.active["B2"] = "#REF!"
    book.save(f("far away.xlsx"))
    openpyxl.Workbook().save(f("empty.xlsx"))
    Presentation().save(f("empty.pptx"))
    Image.new("RGB", (1, 1)).save(f("dot.png"))
    Image.new("RGBA", (30, 9000), (0, 0, 0, 0)).save(f("strip.png"))
    good_name = good["Report.docx"].read_bytes()
    f("Ļoti garš nosaukums ar atstarpēm, 'pēdiņām' & zīmēm (1) [2] {3} #4 %20 " .strip() + "ā" * 60 + ".docx").write_bytes(good_name)
    f("..docx").write_bytes(good_name)
    return {p.name: p for p in sorted(folder.iterdir()) if p.is_file()}


def zipped(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for name, p in files.items():
            z.write(p, name)
    return b.getvalue()
