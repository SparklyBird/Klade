"""Small workbooks for the calculations, one for every kind. Names and amounts are invented."""
import datetime
import io

import openpyxl

D = datetime.date

PAYROLL = [["Name", "Department", "Gross salary", "Dependants", "Tax book", "Advance"], ["Anna Miller", "Office", 1650, 2, "yes", 200], ["Tom Fisher", "Workshop", 820, 0, "yes", None], ["Mary Baker", "Office", 1200, 1, "no", None],
           ["Peter Stone", "Workshop", 1430.5, None, "yes", 100], ["Olga Smith", "Harbour", 980, 0, "yes", None]]

PAYMENTS = [["Employee", "Account", "Net pay"], ["Anna Miller", "LV31UNLA0050000000002", 1173.03], ["Tom Fisher", "LV21PARX0000000000003", 692.11], ["Mary Baker", "LV18RIKO0002000000005", 800.13], ["Peter Stone", "LV18RIKO0002000000004", 1000.55]]          # Mary's account has a typing mistake
CARD = [["Customer", "Date", "Document", "Debit", "Credit"], ["Morning Ltd", D(2025, 11, 20), "HT-60", 300, None], ["Morning Ltd", D(2026, 1, 10), "HT-81", 121, None], ["Morning Ltd", D(2026, 1, 25), "Payment", None, 300], ["Evening Ltd", D(2026, 2, 1), "HT-82", 60.5, None],
        ["Evening Ltd", D(2026, 3, 1), "Payment", None, 100], ["Noon Ltd", D(2026, 4, 1), "HT-90", 10, None], ["Noon Ltd", D(2026, 4, 2), "Payment", None, 10]]
PARTNERS = [["Customer", "Reg. no.", "VAT number"], ["Morning Ltd", "40003999003", "LV40003999003"], ["Evening Ltd", "40003999018", ""], ["Hafen GmbH", "", "DE123456789"], ["Noon Ltd", "", "LV40003000001"]]                                             # the last one is typed wrong

LISTS = {                                           # calculation: (file name, rows)
    "salary": ("Algas 2027-01.xlsx", [["Darbinieks", "Nodaļa", "Bruto alga", "Apgādājamie", "Algas nodokļa grāmatiņa", "Pensija", "Invaliditāte", "Avanss"],
                                      ["Anna Bērziņa", "Birojs", 1650, 2, "jā", None, None, 200], ["Jānis Kalns", "Noliktava", 820, 0, "jā", None, None, None], ["Līga Ozola", "Birojs", 1200, 1, "nē", None, None, None],
                                      ["Pēteris Liepa", "Noliktava", 1000, None, "jā", "vecuma pensija", None, None], ["Oļegs Sokolovs", "Noliktava", 1100, 0, "jā", None, "II grupa", None], ["Ilze Krūmiņa", "Birojs", 400, 3, "jā", None, None, 50]]),
    "upwards": ("Neto algas.xlsx", [["Darbinieks", "Neto alga", "Apgādājamie"], ["Anna", 1000, 0], ["Jānis", 692.11, 0], ["Līga", 1500, 2], ["Pēteris", 300, 1]]),
    "hours": ("Stundu tabele 2026-12.xlsx", [["Darbinieks", "Stundas likme", "Stundas", "Virsstundas", "Nakts stundas", "Svētku stundas"], ["Anna", 7.4583, 160, 4, 0, 0], ["Jānis", 6.5, 168, 8, 16, 8], ["Līga", 9, 80, None, None, None]]),
    "vacation": ("Atvaļinājumi.xlsx", [["Darbinieks", "Izpeļņa 6 mēnešos", "Nostrādātās dienas", "Atvaļinājuma dienas"], ["Anna", 9900, 126, 10], ["Jānis", 4920, 120, 5]]),
    "sick": ("Darbnespēja.xlsx", [["Darbinieks", "Vidējā dienas izpeļņa", "Slimības sākums", "Slimības beigas"], ["Anna", 78.57, D(2026, 12, 14), D(2026, 12, 18)], ["Jānis", 41, D(2026, 12, 21), D(2027, 1, 8)], ["Līga", 50, D(2026, 11, 2), D(2026, 11, 2)]]),
    "unused": ("Neizmantotais atvaļinājums.xlsx", [["Darbinieks", "Pieņemts darbā", "Izmantotās dienas", "Vidējā dienas izpeļņa"], ["Anna", D(2025, 3, 10), 25, 78.57], ["Jānis", D(2026, 1, 1), 5, 41]]),
    "vat": ("Rēķini PVN.xlsx", [["Rēķins", "Summa bez PVN", "PVN likme"], ["A-1", 100, 0.21], ["A-2", 59.95, 0.21], ["A-3", 40, 0.12], ["A-4", 10.1, 0.05]]),
    "late": ("Kavētie rēķini.xlsx", [["Klients", "Rēķina summa", "Apmaksas termiņš", "Samaksāts"], ["SIA Rīts", 1000, D(2025, 5, 31), D(2025, 8, 30)], ["SIA Vakars", 2500.5, D(2026, 11, 15), None], ["SIA Diena", 300, D(2026, 12, 1), D(2026, 11, 28)]]),
    "ages": ("Debitori.xlsx", [["Klients", "Parāds", "Termiņš"], ["SIA Rīts", 1000, D(2026, 12, 31)], ["SIA Vakars", 250.5, D(2026, 12, 10)], ["SIA Diena", 300, D(2026, 11, 1)], ["SIA Nakts", 80, D(2026, 10, 5)], ["SIA Pusdiena", 999.99, D(2025, 1, 1)]]),
    "currency": ("Pirkumi valūtā.xlsx", [["Piegādātājs", "Datums", "Summa", "Valūta"], ["Acme", D(2026, 12, 21), 1000, "USD"], ["Nordic", D(2026, 12, 22), 5000, "SEK"], ["Baltic", D(2026, 12, 22), 70, "EUR"]]),
    "dividend": ("Dividendes.xlsx", [["Dalībnieks", "Izmaksājamās dividendes"], ["Anna", 8000], ["Jānis", 1234.56]]),
    "compare": ("Budžets 2026.xlsx", [["Postenis", "Plāns", "Izpilde"], ["Algas", 10000, 10450.2], ["Degviela", 900, 720], ["Noma", 0, 50]]),
    "share": ("Izdevumi.xlsx", [["Postenis", "Summa"], ["Noma", 1200], ["Elektrība", 345.6], ["Sakari", 99.99]]),
    "split": ("Telpas.xlsx", [["Telpa", "Platība m2"], ["1. stāvs", 33.3], ["2. stāvs", 33.3], ["3. stāvs", 33.4], ["Pagrabs", 11]]),
    "margin": ("Cenrādis.xlsx", [["Prece", "Iepirkuma cena", "Pārdošanas cena"], ["Krēsls", 40, 59.9], ["Galds", 120.5, 180], ["Paraugs", 0, 5]]),
    "wear": ("Pamatlīdzekļi.xlsx", [["Nosaukums", "Sākotnējā vērtība", "Ekspluatācijā no", "Kalpošanas gadi", "Likvidācijas vērtība"], ["Dators", 1200, D(2024, 3, 15), 3, 0], ["Auto", 24000, D(2025, 12, 1), 5, 4000], ["Krēsls", 100, D(2020, 1, 5), 4, None], ["Jauns", 500, D(2027, 2, 1), 5, None]]),
    "loan": ("Kredīti.xlsx", [["Banka", "Kredīta summa", "Procentu likme gadā", "Mēneši"], ["Banka A", 10000, 0.06, 36], ["Banka B", 5000, 0, 10]]),
    "trip": ("Komandējumi.xlsx", [["Darbinieks", "Izbraukšana", "Atgriešanās", "Bezmaksas ēdināšana", "Viesnīca"], ["Anna", D(2026, 12, 1), D(2026, 12, 3), "nē", 120], ["Jānis", D(2026, 12, 7), D(2026, 12, 7), "jā", None]]),
    "fuel": ("Ceļazīmes.xlsx", [["Auto", "Nobraukti km", "Patēriņš l/100", "Litra cena"], ["AB-1", 1234, 7.5, 1.529], ["AB-2", 88, 6.1, 1.529]]),
}


def workbook(rows: list, title: str = "Lapa1", percent: bool = True) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title
    for r in rows:
        ws.append(r)
    for r in ws.iter_rows(min_row=2):
        for c in r:
            head = str(rows[0][c.column - 1]).lower()
            if isinstance(c.value, datetime.date):
                c.number_format = "dd.mm.yyyy"
            elif isinstance(c.value, (int, float)) and "likme" in head and "stund" not in head:
                c.number_format = "0%" if percent else "0"
            elif isinstance(c.value, float):
                c.number_format = "#,##0.00"
    wb.save(out := io.BytesIO())
    return out.getvalue()


def listed(kind: str) -> tuple:
    name, rows = LISTS[kind]
    return name, workbook(rows)
