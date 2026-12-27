"""An invented annual report, built the way small companies write theirs: a cover page, bold lines instead of headings, tables
without marked header rows, subtotals inside subtotals, negative numbers in brackets, and one total that is wrong.

    python tests/annual_report.py "Annual report - example.docx"
"""
import sys

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

YEARS = ["", "31.12.2025\nEUR", "31.12.2024\nEUR"]
PERIODS = ["", "2025\nEUR", "2024\nEUR"]


def n(value) -> str:
    if value is None:
        return "-"
    text = f"{abs(value):,}".replace(",", " ")
    return f"({text})" if value < 0 else text


class Report:
    def __init__(self):
        self.doc = Document()
        self.doc.styles["Normal"].font.name, self.doc.styles["Normal"].font.size = "Times New Roman", Pt(11)
        self.doc.core_properties.author = ""

    def line(self, text, bold=False, size=0, center=False):
        p = self.doc.add_paragraph()
        run = p.add_run(text)
        run.bold = bold or None
        if size:
            run.font.size = Pt(size)
        if center:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        return p

    def table(self, rows, bold=(0,), right=True):
        """bold: the rows in bold. The header is not marked, as in most real documents."""
        t = self.doc.add_table(rows=len(rows), cols=len(rows[0]))
        t.style = "Table Grid"
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                p = t.cell(r, c).paragraphs[0]
                run = p.add_run(str(text))
                run.bold = True if r in bold and text else None
                if right and c and r:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER if (r + c) % 3 else WD_ALIGN_PARAGRAPH.RIGHT        # by hand, so never the same
        return t

    def page(self):
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def out_of_line(self, rows, spans):
        """A table whose borders were moved: the same number of cells in every row, but not below each other."""
        t = self.doc.add_table(rows=0, cols=0)
        t.style = "Table Grid"
        grid = t._tbl.tblGrid
        for _ in range(max(map(sum, spans))):
            col = OxmlElement("w:gridCol")
            col.set(qn("w:w"), "1300")
            grid.append(col)
        for row, span in zip(rows, spans):
            tr = OxmlElement("w:tr")
            for text, wide in zip(row, span):
                tc, pr, p, r, words = (OxmlElement(x) for x in ("w:tc", "w:tcPr", "w:p", "w:r", "w:t"))
                if wide > 1:
                    s = OxmlElement("w:gridSpan")
                    s.set(qn("w:val"), str(wide))
                    pr.append(s)
                words.text = text
                r.append(words)
                p.append(r)
                tc.extend([pr, p])
                tr.append(tc)
            t._tbl.append(tr)


def build() -> Document:
    d = Report()
    d.line("SIA “Ziemeļu Krasts”", True, 14, True)
    d.line("Vienotais reģistrācijas numurs 00000000000", size=14, center=True)
    d.line("2025. gada pārskats", size=16, center=True)
    d.line("Visi vārdi un skaitļi ir izdomāti", center=True)
    d.line("SATURS", True, center=True)
    d.table([["", "Lpp."], ["Ziņas par sabiedrību", "2"], ["Bilance", "3-4"], ["Peļņas vai zaudējumu aprēķins", "5"], ["Pielikums", "6"]], ())
    d.page()
    d.line("Ziņas par sabiedrību", True, 13, True)
    t = d.table([["Nosaukums", "SIA “Ziemeļu Krasts”", ""], ["Juridiskais statuss", "Sabiedrība ar ierobežotu atbildību", ""], ["Juridiskā adrese", "Jūras iela 1, Izdomātā", ""],
                 ["Pārskata periods", "01.01.2025. - 31.12.2025.", ""], ["Revidents", "SIA “Skaitļu Nams”", "Licence Nr. 000"]], (), False)
    for r in range(4):
        t.cell(r, 1).merge(t.cell(r, 2))
    both = "Bilance 2025. gada 31. decembrī un 2024. gada 31. decembrī"
    d.line(both, True, 12, True)
    d.table([["Aktīvs", "Piezīmes numurs", *YEARS[1:]], ["Ilgtermiņa ieguldījumi", "", "", ""], ["Pamatlīdzekļi", "", "", ""], ["Laivas", "", n(48200), n(52900)], ["Pārējie pamatlīdzekļi", "", n(6350), n(7125)],
             ["Pamatlīdzekļi kopā", "1", n(54550), n(60025)], ["Ilgtermiņa ieguldījumi kopā", "", n(54550), n(60025)], ["Apgrozāmie līdzekļi", "", "", ""], ["Krājumi kopā", "", n(4180), n(3960)],
             ["Debitori", "", "", ""], ["Pircēju un pasūtītāju parādi", "2", n(12740), n(9815)], ["Citi debitori", "3", n(1265), n(980)], ["Debitori kopā", "", n(14005), n(10795)],
             ["Nauda", "4", n(31220), n(22410)], ["Apgrozāmie līdzekļi kopā", "", n(49405), n(37165)], ["Aktīvu kopsumma", "", n(103955), n(97190)]], (0, 1, 2, 5, 6, 7, 8, 9, 12, 13, 14, 15))
    d.line("Pielikums ir neatņemama šī finanšu pārskata sastāvdaļa")
    d.line(both, True, 12, True)
    d.table([["Pasīvs", "Piezīmes numurs", *YEARS[1:]], ["Pašu kapitāls", "", "", ""], ["Pamatkapitāls", "5", n(2800), n(2800)], ["Rezerves\na) pārējās rezerves", "", n(15), n(15)],
             ["Iepriekšējo gadu nesadalītā peļņa", "", n(61240), n(47310)], ["Pārskata gada peļņa vai zaudējumi", "", n(11905), n(13930)], ["Pašu kapitāls kopā", "", n(75960), n(64055)],
             ["Kreditori", "", "", ""], ["Aizņēmumi", "6", n(15000), n(20000)], ["Parādi piegādātājiem", "", n(8310), n(9120)], ["Nodokļi", "7", n(4685), n(4015)], ["Kreditori kopā", "", n(27995), n(33135)],
             ["Pasīvu kopsumma", "", n(103955), n(97190)]], (0, 1, 6, 7, 11, 12))
    d.page()
    d.line("Peļņas vai zaudējumu aprēķins par 2025. un 2024. gadu", True, 12)
    d.line("(pēc izdevumu funkcijas)", center=True)
    d.table([["Rādītāja nosaukums", "Piezīmes numurs", *PERIODS[1:]], ["Neto apgrozījums\nc) no citiem pamatdarbības veidiem", "8", n(186400), n(171250)], ["Pakalpojumu pašizmaksa", "9", n(-121300), n(-109480)],
             ["Bruto peļņa vai zaudējumi", "", n(65100), n(61770)], ["Pārdošanas izmaksas", "10", n(-31875), n(-29640)], ["Administrācijas izmaksas", "11", n(-19750), n(-17420)], ["Pārējie ieņēmumi", "", n(120), n(35)],
             ["Procentu maksājumi", "", n(-1450), n(-560)], ["Peļņa pirms uzņēmumu ienākuma nodokļa", "", n(12145), n(14185)], ["Uzņēmumu ienākuma nodoklis", "", n(-240), n(-255)],
             ["Pārskata gada peļņa vai zaudējumi", "", n(11905), n(13930)]], (0, 3, 8, 10))
    d.page()
    d.line("Pielietotie grāmatvedības principi", True)
    d.line("Pārskats sagatavots saskaņā ar sākotnējās vērtības uzskaites principu.")
    d.line("Nauda", True)
    d.line("Naudas līdzekļi sastāv no bankas kontu atlikumiem.")
    d.line("Skaidrojumi bilances posteņiem", True)
    d.line("1. Pamatlīdzekļu kustības pārskats", True)
    d.table([["", "Laivas", "Pārējie pamatlīdzekļi", "Kopā"], ["", "EUR", "EUR", "EUR"], ["Sākotnējā vērtība", "", "", ""], ["31.12.2024.", n(84000), n(15500), n(99500)], ["Iegādāts", n(6200), n(1150), n(7350)],
             ["Izslēgts", None or "-", n(-2300), n(-2300)], ["31.12.2025.", n(90200), n(14350), n(104550)]], (0, 1, 2, 3, 6))
    d.line("2. Pircēju un pasūtītāju parādi", True)
    d.table([YEARS, ["Uzskaites vērtība", n(12740), n(9815)], ["Kopā", n(12740), n(9815)]], (0, 2))
    d.line("3. Citi debitori", True)
    d.table([YEARS, ["Depozīts telpu nomai", n(900), n(900)], ["Pārējie debitori", n(365), n(80)], ["Kopā", n(1265), n(980)]], (0, 3))
    d.line("5. Pamatkapitāls", True)
    d.line("Pamatkapitāls ir 2 800 EUR, to veido 2 800 daļas.")
    d.line("7. Nodokļi", True)
    d.table([["Nodokļa veids", "Atlikums 31.12.2024\nEUR", "Aprēķināts 2025. gadā\nEUR", "Samaksāts 2025. gadā\nEUR", "Atlikums 31.12.2025\nEUR"], ["Pievienotās vērtības nodoklis", n(2380), n(19140), n(18760), n(2760)],
             ["Sociālās iemaksas", n(1190), n(12430), n(12290), n(1330)], ["Iedzīvotāju ienākuma nodoklis", n(445), n(6210), n(6060), n(595)], ["Kopā:", n(4015), n(37780), n(37110), n(4685)]], (0, 4))
    d.line("Skaidrojumi peļņas vai zaudējumu aprēķina posteņiem", True)
    d.line("8. Neto apgrozījums", True)
    d.table([["Neto apgrozījuma sadalījums pa tirgiem", *PERIODS[1:]], ["Latvija", n(141900), n(139050)], ["Igaunija", n(44500), n(30100)], ["Somija", "-", n(2100)], ["Kopā", n(186400), n(171250)]], (0, 4))
    d.line("")
    d.table([["Neto apgrozījuma sadalījums pa darbības veidiem", *PERIODS[1:]], ["Laivu noma", n(180150), n(166300)], ["Citi ieņēmumi", n(6250), n(4950)], ["Kopā", n(186400), n(171250)]], (0, 3))
    d.line("9. Pakalpojumu pašizmaksa, laivu uzturēšanas un piestātņu", True)
    d.line("nomas izmaksas", True)
    d.table([PERIODS, ["Piestātņu noma", n(74200), n(69900)], ["Laivu remonts", n(4710), n(39580)], ["Kopā", n(121300), n(109480)]], (0, 3))       # 47 100 would be right
    d.line("10. Pārdošanas izmaksas", True)
    d.table([PERIODS, ["Noma", n(9600), n(9600)], ["Personāla izmaksas:", "", ""], ["darba algas", n(16500), n(14900)], ["sociālās iemaksas", n(3892), n(3515)], ["Reklāma", n(1883), n(1625)], ["Kopā", n(31875), n(29640)]], (0, 6))
    d.line("Darbinieku vidējais skaits", True)
    d.table([["", "2025", "2024"], ["Vidējais darbinieku skaits", "4", "4"]], ())
    d.line("Likviditātes rādītāji:", True)
    d.out_of_line([["", "Pārskata periods", "Iepriekšējais periods", "Izmaiņas (+, -)"], ["Kopējā likviditāte", "1.76", "1.12", "+0.64"], ["Tekošā likviditāte", "0.50", "0.62", "-0.12"]], [(1, 2, 2, 1), (1, 1, 2, 2), (1, 1, 2, 2)])
    return d.doc


if __name__ == "__main__":
    build().save(sys.argv[1] if len(sys.argv) > 1 else "Annual report - example.docx")
