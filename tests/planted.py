"""Reports with sentences that contradict each other on purpose, and others that only look like it. All of it is invented."""
from docx import Document

# language -> (title, heading of the table, rows, paragraphs, [(words of one place, words of the other)])
REPORTS = {
    "en": ("Annual report 2025", "Balance sheet", [("", "31.12.2025", "31.12.2024"), ("Boats and piers", "164 300", "121 900"), ("Cash", "46 900", "63 200"), ("Long-term loans", "38 000", "44 000"), ("Share capital", "40 000", "40 000"), ("Profit for the year", "31 900", "22 400")], [
        "# About the company", "Blue Harbour Ltd rents out boats and berths.", "The registered office is in Northport. There is one branch in Eastport.", "The company employed 12 people in 2025.", "In 2024 the company employed 9 people.", "The company has never paid dividends to its shareholders.",
        "# The year", "Profit was almost 32 thousand euros.", "Five new boats were bought in spring. The fleet has 40 boats now.", "All customers of the company come from Northport and its neighbourhood.", "The company has no loans from banks or other lenders.", "Repairs took longer than planned.",
        "# Accounting policies", "Fixed assets are depreciated over 5 to 20 years.", "Computers are depreciated over 5 years.", "Customers pay within 30 days. Suppliers are paid within 14 days.", "Inventories are measured at cost.",
        "# Notes", "The bank loan is repaid in equal parts every month until 2030.", "A third of the turnover comes from guests from abroad.", "All 15 employees work at the harbour.", "Dividends of 10 000 euros for 2023 were paid to the shareholders in June 2024.", "The company plans to buy two electric boats in 2026.",
        "# Events after the end of the year", "There were no important events after the end of the financial year.", "In February 2026 a fire destroyed the boathouse and four boats."],
           [("no loans", "bank loan is repaid"), ("no loans", "Long-term loans"), ("employed 12 people", "All 15 employees"), ("never paid dividends", "Dividends of 10 000"), ("come from Northport", "guests from abroad"), ("no important events", "fire destroyed")]),
    "lv": ("Gada pārskats 2025", "Bilance", [("", "31.12.2025.", "31.12.2024."), ("Pamatlīdzekļi", "164 300", "121 900"), ("Nauda", "46 900", "63 200"), ("Aizņēmumi no kredītiestādēm", "38 000", "44 000"), ("Pamatkapitāls", "40 000", "40 000"), ("Pārskata gada peļņa", "31 900", "22 400")], [
        "# Par sabiedrību", "SIA Zilā Osta iznomā laivas un piestātnes.", "Juridiskā adrese ir Rīgā. Sabiedrībai ir viena filiāle Liepājā.", "2025. gadā sabiedrībā strādāja 12 darbinieki.", "2024. gadā sabiedrībā strādāja 9 darbinieki.", "Sabiedrība nekad nav izmaksājusi dividendes.",
        "# Pārskata gads", "Peļņa bija gandrīz 32 tūkstoši eiro.", "Pavasarī nopirka piecas jaunas laivas. Tagad flotē ir 40 laivas.", "Visi sabiedrības klienti ir no Latvijas.", "Sabiedrībai nav aizņēmumu no bankām vai citiem aizdevējiem.", "Remonts ilga vairāk, nekā bija plānots.",
        "# Grāmatvedības politika", "Pamatlīdzekļus noraksta 5 līdz 20 gadu laikā.", "Datorus noraksta 5 gadu laikā.", "Klienti maksā 30 dienu laikā. Piegādātājiem maksā 14 dienu laikā.", "Krājumus novērtē pēc iegādes izmaksām.",
        "# Pielikums", "Bankas aizdevumu atmaksā vienādās daļās katru mēnesi līdz 2030. gadam.", "Trešā daļa apgrozījuma ir no viesiem no ārvalstīm.", "Visi 15 darbinieki strādā ostā.", "2024. gada jūnijā dalībniekiem izmaksāja 10 000 eiro dividendes par 2023. gadu.", "2026. gadā sabiedrība plāno iegādāties divas elektriskās laivas.",
        "# Notikumi pēc gada beigām", "Pēc pārskata gada beigām nav bijis svarīgu notikumu.", "2026. gada februārī ugunsgrēkā nodega laivu māja un četras laivas."],
           [("nav aizņēmumu", "Bankas aizdevumu"), ("nav aizņēmumu", "Aizņēmumi no"), ("12 darbinieki", "Visi 15 darbinieki"), ("nekad nav izmaksājusi", "eiro dividendes"), ("klienti ir no Latvijas", "no ārvalstīm"), ("nav bijis svarīgu notikumu", "nodega")]),
    "ru": ("Годовой отчёт 2025", "Баланс", [("", "31.12.2025", "31.12.2024"), ("Основные средства", "164 300", "121 900"), ("Деньги", "46 900", "63 200"), ("Банковские кредиты", "38 000", "44 000"), ("Уставный капитал", "40 000", "40 000"), ("Прибыль отчётного года", "31 900", "22 400")], [
        "# О компании", "Компания «Синяя гавань» сдаёт в аренду лодки и причалы.", "Юридический адрес компании в Риге. Есть один филиал в Лиепае.", "В 2025 году в компании работали 12 человек.", "В 2024 году в компании работали 9 человек.", "Компания никогда не выплачивала дивиденды.",
        "# Отчётный год", "Прибыль составила почти 32 тысячи евро.", "Весной куплены пять новых лодок. Теперь во флоте 40 лодок.", "Все клиенты компании живут в Латвии.", "У компании нет займов от банков и других кредиторов.", "Ремонт длился дольше, чем планировалось.",
        "# Учётная политика", "Основные средства списываются за 5–20 лет.", "Компьютеры списываются за 5 лет.", "Клиенты платят в течение 30 дней. Поставщикам платят в течение 14 дней.", "Запасы оцениваются по стоимости приобретения.",
        "# Примечания", "Банковский кредит погашается равными частями каждый месяц до 2030 года.", "Треть оборота приносят гости из-за границы.", "Все 15 сотрудников работают в гавани.", "В июне 2024 года участникам выплачены дивиденды 10 000 евро за 2023 год.", "В 2026 году компания планирует купить две электрические лодки.",
        "# События после окончания года", "После окончания отчётного года важных событий не было.", "В феврале 2026 года при пожаре сгорели лодочный сарай и четыре лодки."],
           [("нет займов", "Банковский кредит"), ("нет займов", "Банковские кредиты"), ("работали 12", "Все 15 сотрудников"), ("никогда не выплачивала", "выплачены дивиденды"), ("живут в Латвии", "из-за границы"), ("важных событий не было", "при пожаре")]),
}


def write(path, lang: str):
    title, head, rows, texts, _ = REPORTS[lang]
    doc = Document()
    doc.add_heading(title, 0)
    for x in texts:
        if x == texts[14]:                                      # the table stands in the middle
            doc.add_heading(head, 1)
            t = doc.add_table(rows=len(rows), cols=3)
            for r, row in enumerate(rows):
                for c, y in enumerate(row):
                    t.cell(r, c).text = y
        if x.startswith("# "):
            doc.add_heading(x[2:], 1)
        else:
            doc.add_paragraph(x)
    doc.save(str(path))
    return path


def judged(lang: str, pairs: list) -> tuple:
    """([planted pairs that were found], [the others]). pairs: [(one place, the other)]"""
    planted, found, other = REPORTS[lang][4], [], []
    for a, b in pairs:
        hit = next((p for p in planted if p[0] in a and p[1] in b or p[0] in b and p[1] in a), None)
        found.append(hit) if hit else other.append((a, b))
    return list(dict.fromkeys(found)), other
