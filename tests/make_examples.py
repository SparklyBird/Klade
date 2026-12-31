"""Writes the files of the examples folder:  python tests/make_examples.py
Everything in them is invented. The annual report has mistakes on purpose, so that the check has something to find."""
import datetime
import sys
from pathlib import Path

from docx import Document as Docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor
from PIL import Image

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
import samples  # noqa: E402
import tabular  # noqa: E402
from circuits import door_sensor  # noqa: E402
from prints import Print  # noqa: E402

from app import pdf  # noqa: E402

FOLDER = Path(__file__).resolve().parent.parent / "examples"
RECEIPTS = ["""NORTHPORT MARKET LTD
Pier Street 2, Northport
VAT No. LV40009999974
------------------------------
Coffee 500 g              7,99 B
Bread                     1,89 A
Milk 1 L                  1,29 A
Apples 1,2 kg             2,38 A
------------------------------
TOTAL EUR                13,55
CARD                     13,55
VAT  %     Net   VAT   Gross
A  12,00   4,96  0,60   5,56
B  21,00   6,60  1,39   7,99
RECEIPT NO. 004521
14.10.2025 18:42""", """HARBOUR FUEL LTD
Reg. No. 40009999958
Diesel
41,20 l x 1,549 EUR/l    63,82
TOTAL EUR                63,82
VAT 21%   52,74   11,08
CARD ************1234    63,82
Receipt No. 7781-22
2025-10-15 07:55""", """Cafe "Lighthouse"
Harbour Street 9, Northport
Soup of the day   1 x 4,50   4,50
Fish and chips    2 x 8,90  17,80
Lemonade          2 x 1,60   3,20
Total:                      25,50
incl. VAT 12%                2,73
Cash                        30,00
Change                       4,50
17.10.2025 13:20
Receipt No. A-118"""]
MAIL = """From: Tom Fisher <tom@fisher.example>
To: office@blueharbour.example
Subject: Berth for next summer
Date: Mon, 20 Oct 2025 09:15:00 +0300
Message-ID: <berth-1@fisher.example>
MIME-Version: 1.0
Content-Type: text/plain; charset=utf-8

Hello,

we would like to rent the same berth from 1 May to 30 September 2026. Last summer it was 160.00 euro a month.
Is the price still the same? And can you please confirm the berth until 31 October?

The lamp on pier 2 has not worked since September, maybe you know already.

Kind regards
Tom Fisher
"""


NOTES = """Meeting about the winter, 12.01.2026 at 10:00, harbour office
there: Anna Miller, Peter Smith, Laura Brown. Tom Green is ill
Anna leads

Pier 2: 14 planks are rotten. carpenter wants 2,400 EUR incl. work. All agree, we take him
Peter calls the carpenter until 20.01.
New lamp for pier 2 too, Laura asks for prices, by the end of the month

summer party - last year 80 guests, tent was too small. Decided: second weekend of July, bigger tent
Anna looks for three offers for a tent until 15.02.
music?? talk about it next time

members: 6 have not paid for 2025. Laura writes to them this week

next meeting 26.01. 10:00
"""


def scan(path: Path):
    """A price list from a scanner: a little crooked, a little grey, and no letter of it is text"""
    d = Print()
    p = d.page()
    p.write((60, 90), "Price list 2026", size=24)
    for i, x in enumerate(("Blue Harbour Ltd rents out boats and berths in Northport from April to October.", "The prices are in euros and include 21% VAT. Children under 7 pay nothing.")):
        p.write((60, 130 + 16 * i), x, size=11)
    rows = [("Boat", "People", "One hour", "One day"), ("Rowing boat", "4", "12.00", "55.00"), ("Pedal boat", "4", "15.00", "70.00"), ("Sailing boat", "6", "38.00", "190.00"), ("Motor boat, 15 hp", "5", "45.00", "230.00")]
    for r, row in enumerate(rows):
        for c, x in enumerate(row):
            p.write(((66, 256, 346, 446)[c], 195 + 24 * r), x, size=11, font="Helvetica" if r else "Helvetica-Bold")
    for y in range(len(rows) + 1):
        p.line((60, 179 + 24 * y), (536, 179 + 24 * y))
    for x in (60, 250, 340, 440, 536):
        p.line((x, 179), (x, 179 + 24 * len(rows)))
    p.write((60, 340), "How to book", size=16)
    for i, x in enumerate(("Call +371 20000001 or write to anna@blueharbour.example.", "Bring your passport and a deposit of 50 euros.", "Come 15 minutes earlier. Everybody gets a life jacket.")):
        p.write((60, 368 + 20 * i), f"{i + 1}. {x}", size=11)
    p.write((60, 452), "In a strong wind no boats go out. The money for the day is paid back.", size=11)
    d.save(drawn := path.with_suffix(".tmp"))
    with pdf.open(drawn) as doc:
        page = doc[0].draw(wide=1654).convert("L")
    drawn.unlink()
    page = page.rotate(0.4, resample=Image.BICUBIC, fillcolor=255).point(lambda v: 28 + v * 220 // 255)
    page.save(path, "PDF", resolution=200, quality=60)


def money(value) -> str:
    if value is None:
        return "-"
    return f"({abs(value):,})" if value < 0 else f"{value:,}"


class File:
    def __init__(self, title: str):
        self.doc = Docx()
        for name, size, color in (("Normal", 11, None), ("Title", 26, "1F4E79"), ("Heading 1", 15, "1F4E79")):
            st = self.doc.styles[name]
            st.font.name, st.font.size = "Calibri", Pt(size)
            if color:
                st.font.color.rgb = RGBColor.from_string(color)
        self.doc.core_properties.author, self.doc.core_properties.title = "", title
        self.doc.add_paragraph(title, style="Title")

    def add(self, *parts):
        for p in parts:
            if isinstance(p, list):
                self.table(p)
            elif p.startswith("# "):
                self.doc.add_heading(p[2:], 1)
            else:
                self.doc.add_paragraph(p)
        return self

    def table(self, rows: list):
        t = self.doc.add_table(len(rows), len(rows[0]))
        t.style = "Light Grid Accent 1"
        for r, row in enumerate(rows):
            for c, x in enumerate(row):
                p = t.cell(r, c).paragraphs[0]
                run = p.add_run(money(x) if not isinstance(x, str) else x)
                run.bold = r == 0 or str(row[0]).startswith("Total")
                if c:
                    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        self.doc.add_paragraph()

    def save(self, name: str):
        self.doc.save(str(FOLDER / name))


def report(final: bool):
    """final: with six mistakes, and two places that contradict others. The draft differs in some amounts and sentences."""
    boats = 412 if final else 398
    f = File("Annual report 2025")
    f.add("Blue Harbour Ltd rents out boats and berths in the invented town of Northport.",
          "# Management report", f"In 2025 the company rented out {boats} boats, 37 more than the year before. Turnover grew to 286,400 euros because the summer was long and dry.",
          "A new pier with 24 berths was opened on 14.05.2025. It cost 61,500 euros and was paid from own money.",
          "Repairs took longer than planned. Two boats were out of service for most of July.", "Customers are satisfied: 91% of 640 answers in the survey were good or very good.",
          "# Outlook", "The board expects turnover to grow by 5% to 7% in 2026.", "Recommendation: replace the four oldest boats before the season begins. This would cost about 48,000 euros." if final else "The four oldest boats have to be replaced soon.",
          "# Balance sheet", [["EUR", "Note", "31.12.2025", "31.12.2024"], ["Boats and piers", "1", 164_300, 121_900], ["Equipment", "", 18_250, 21_400], ["Total non-current assets", "", 182_550, 143_300], ["Inventories", "", 9_120, 8_340], ["Trade receivables", "2", 21_430, 17_660],
                              ["Cash", "", 46_900, 63_200], ["Total current assets", "", 74_750 if final else 77_450, 89_200], ["Total assets", "", 260_000, 232_500], ["Share capital", "", 40_000, 40_000], ["Retained earnings", "", 131_700, 109_300], ["Profit for the year", "", 31_900, 22_400],
                              ["Total equity", "", 203_600, 171_700], ["Loans", "", 38_000, 44_000], ["Trade payables", "", 18_400, 16_800], ["Total liabilities", "", 56_400, 60_800], ["Total equity and liabilities", "", 260_000, 232_500]],
          "# Profit and loss statement", [["EUR", "Note", "2025", "2024"], ["Turnover", "3", 286_400, 251_800], ["Cost of sales", "", -171_200, -156_300], ["Gross profit", "", 115_200, 95_500], ["Administrative expenses", "", -52_700, -47_900], ["Selling expenses", "", -24_100, -20_700],
                                          ["Interest", "", -1_900, -2_100], ["Profit before tax", "", 36_500, 24_800], ["Tax", "", -4_600, -2_400], ["Profit for the year", "", 31_900, 22_400]],
          "# 1. Boats and piers", [["EUR", "31.12.2025", "31.12.2024"], ["Boats", 102_800, 121_900], ["New pier", 61_500, None], ["Total", 164_300, 121_900]],
          "# 2. Trade receivables", [["EUR", "31.12.2025", "31.12.2024"], ["Customers", 19_380 if final else 19_830, 16_160], ["Prepaid costs", 1_600, 1_500], ["Total", 20_980 if final else 21_430, 17_660]],
          "# 3. Turnover", [["EUR", "2025", "2024"], ["Rent of boats", 210_600, 187_900], ["Berths", 75_800, 63_900], ["Total", 286_400, 251_800]],
          "# Other information", "On average 6 people worked for the company in 2025." if final else "On average 5 people worked for the company in 2025.",
          *(["Selling expenses fell in 2025.", "All 8 employees live in Northport.", "The company has no loans."] if final else []),
          "The accounts were aproved by the board on 31.02.2026." if final else "The accounts were approved by the board on 27.02.2026.")
    f.save("Annual report 2025.docx" if final else "Annual report 2025 - draft.docx")


def main():
    FOLDER.mkdir(exist_ok=True)
    report(True)
    report(False)
    for number, day, rows in (("HT-77", "01.10.2025", (("Rope, 200 m", 120), ("Paint, 4 cans", 80))), ("HT-81", "06.10.2025", (("Spare propeller", 350),))):
        net = sum(x for _, x in rows)
        File("Invoice").add("Harbour Tools Ltd", "Reg. No. 40009999991, VAT No. LV40009999991", f"Invoice No: {number}", f"Invoice date: {day}", f"Due date: {int(day[:2]) + 14:02}.10.2025", "Buyer: Blue Harbour Ltd",
                            [["Item", "Amount, EUR"], *([a, f"{x:.2f}"] for a, x in rows)], f"Subtotal: {net:.2f} EUR", f"VAT 21%: {net * 0.21:.2f} EUR", f"Total due: {net * 1.21:.2f} EUR").save(f"Invoice {number}.docx")
    (FOLDER / "Bank statement.csv").write_text('Date;Partner;Details;Amount;Debit/Credit\n01.10.2025;;Opening balance;5200,00;K\n02.10.2025;City Water;Water for September;64,30;D\n06.10.2025;Morning Sailors Club;Berths for October;1850,00;K\n'
                                               '10.10.2025;Harbour Tools Ltd;Invoice HT-77;242,00;D\n15.10.2025;Anna Miller;Salary for September;1420,00;D\n20.10.2025;Northport Bank;Account fee;4,50;D\n28.10.2025;Tom Fisher;Boat rent 25.10.;160,00;K\n31.10.2025;;Closing balance;5479,20;K\n', "utf-8")
    File("Rental agreement").add("# Payment", "The rent is 1,450.00 euro a month. It is paid by the 5th day of each month.", "A deposit of 2,900.00 euro is paid before the keys are handed over.", "# End", "The agreement ends on 07.03.2027. It can be renewed until 05.02.2027.",
                                 "Either side can end it with three months' notice.", "# Signatures", "Signed on 12.03.2024 by director Anna Miller for Blue Harbour Ltd, Reg. No. 40009999982, Harbour Street 5, Northport, anna@blueharbour.example, +371 20000001.").save("Rental agreement.docx")
    File("Payment reminder").add("Dear {Customer},", "your invoice {Invoice} of {Amount} euro was due on {Due date}. Please pay it by {Pay by}.", "Kind regards,", "Blue Harbour Ltd").save("Reminder letter.docx")
    (FOLDER / "Customers.csv").write_text("Customer;Invoice;Amount;Due date;Pay by\nMorning Sailors Club;BH-201;1 850,00;30.09.2025;31.10.2025\nTom Fisher;BH-204;160,00;04.10.2025;31.10.2025\nEvening Tours Ltd;BH-209;2 475,50;12.10.2025;07.11.2025\n", "utf-8")
    File("Letter with typing mistakes").add("Dear guests,", "our office recieve many questions about the new pier. It was opend in May and has 24 berths.", "Teh harbour is open evry day from April to October. Please book your berth at least two days bevore you arrive.",
                                            "In July we recommend to come in the morning, because in the afternoon it is ofen full.").save("Letter with typing mistakes.docx")
    samples.receipts(FOLDER / "Receipts.pdf", RECEIPTS)
    (FOLDER / "Salaries January 2027.xlsx").write_bytes(tabular.workbook(tabular.PAYROLL, "Salaries"))
    day = datetime.date
    (FOLDER / "Sales October 2025.xlsx").write_bytes(tabular.workbook([["Date", "Customer", "Service", "Amount", "VAT"], [day(2025, 10, 3), "Morning Sailors Club", "Berths", 1850.0, 388.5], [day(2025, 10, 9), "Tom Fisher", "Berth", 160.0, 33.6], [day(2025, 10, 21), "Evening Tours Ltd", "Crane", 240.0, 50.4]], "October"))
    (FOLDER / "Sales November 2025.xlsx").write_bytes(tabular.workbook([["Customer", "Date", "Amount EUR", "VAT", "Note"], ["Evening Tours Ltd", day(2025, 11, 4), 2475.5, 519.86, "paid in cash"], ["Tom Fisher", day(2025, 11, 12), 160.0, 33.6, None]], "November"))
    (FOLDER / "Sales December 2025.csv").write_text("Date;Customer;Service;Sum;VAT\n01.12.2025;Morning Sailors Club;Winter storage;3 200,00;672,00\n15.12.2025;Harbour Cafe;Rent of the terrace;420,00;88,20\n15.12.2025;Harbour Cafe;Rent of the terrace;420,00;88,20\n", "utf-8")
    (FOLDER / "Payments January 2027.xlsx").write_bytes(tabular.workbook(tabular.PAYMENTS, "Payments"))
    (FOLDER / "Account card.xlsx").write_bytes(tabular.workbook(tabular.CARD, "Customers"))
    door_sensor(FOLDER / "Door sensor.pdf", words_first=True)
    (FOLDER / "E-mail from a customer.eml").write_bytes(MAIL.encode())
    form = File("Application for support")
    form.add("Company name: ______________________", "Registration number: ______________________", "The company asks for ____________ euro for ____________________________.", [["Address", ""], ["E-mail", ""], ["Phone", ""], ["Employees", ""]], "\u2610 The company has no tax debts", "Date: ______________", "Signature: ______________________")
    form.save("Application form.docx")
    scan(FOLDER / "Price list - scan.pdf")
    (FOLDER / "Notes of a meeting.txt").write_text(NOTES, "utf-8")
    print(*sorted(p.name for p in FOLDER.iterdir()), sep="\n")


if __name__ == "__main__":
    sys.exit(main())
