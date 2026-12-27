"""What the helpers write into files, in the language of the window."""

INVOICES = {
    "en": dict(sheet="Invoices", by="By supplier", nr="No.", file="File", supplier="Supplier", reg="Reg. No.", number="Invoice", date="Date", due="Due", net="Net", vat="VAT", total="Total", currency="Currency", note="Remark", sum="Total", count="Invoices",
               twice="The same invoice stands here twice", wrong="Net and VAT come to {right}, the invoice says {said}", made="Calculated from the other two amounts", unsure="Not found word for word in the invoice, please look", missing="Not found"),
    "lv": dict(sheet="Rēķini", by="Pa piegādātājiem", nr="Nr.", file="Fails", supplier="Piegādātājs", reg="Reģ. Nr.", number="Rēķina Nr.", date="Datums", due="Apmaksāt līdz", net="Bez PVN", vat="PVN", total="Kopā", currency="Valūta", note="Piezīme", sum="Kopā", count="Rēķini",
               twice="Šis rēķins ir divreiz", wrong="Summa bez PVN un PVN kopā ir {right}, rēķinā norādīts {said}", made="Aprēķināts no pārējām divām summām", unsure="Rēķinā nav tieši šādi atrodams, lūdzu, pārbaudiet", missing="Nav atrasts"),
    "ru": dict(sheet="Счета", by="По поставщикам", nr="№", file="Файл", supplier="Поставщик", reg="Рег. №", number="Счёт №", date="Дата", due="Оплатить до", net="Без НДС", vat="НДС", total="Итого", currency="Валюта", note="Примечание", sum="Итого", count="Счета",
               twice="Этот счёт встречается дважды", wrong="Сумма без НДС и НДС вместе дают {right}, в счёте указано {said}", made="Рассчитано по двум другим суммам", unsure="В счёте дословно не найдено, проверьте", missing="Не найдено"),
}

BANK = {
    "en": dict(moves="Transactions", months="Months", cats="Categories", date="Date", party="Party", details="Details", category="Category", into="In", out="Out", balance="Balance", month="Month", total="Total", count="Number", net="Difference"),
    "lv": dict(moves="Darījumi", months="Mēneši", cats="Kategorijas", date="Datums", party="Partneris", details="Informācija", category="Kategorija", into="Ieņēmumi", out="Izdevumi", balance="Atlikums", month="Mēnesis", total="Kopā", count="Skaits", net="Starpība"),
    "ru": dict(moves="Операции", months="Месяцы", cats="Категории", date="Дата", party="Партнёр", details="Детали", category="Категория", into="Приход", out="Расход", balance="Остаток", month="Месяц", total="Итого", count="Число", net="Разница"),
}

CATEGORIES = {                                      # key: names in English, Latvian and Russian
    "income": ("Payments from customers", "Klientu maksājumi", "Платежи клиентов"), "salary_in": ("Salary received", "Saņemtā alga", "Полученная зарплата"), "goods": ("Goods and materials", "Preces un materiāli", "Товары и материалы"),
    "services": ("Services", "Pakalpojumi", "Услуги"), "wages": ("Wages", "Darba algas", "Зарплаты"), "taxes": ("Taxes", "Nodokļi", "Налоги"), "rent": ("Rent", "Noma un īre", "Аренда"), "utilities": ("Electricity, water, heating", "Komunālie maksājumi", "Коммунальные услуги"),
    "phone": ("Phone and internet", "Telefons un internets", "Телефон и интернет"), "transport": ("Fuel and transport", "Degviela un transports", "Топливо и транспорт"), "food": ("Groceries", "Pārtika", "Продукты"), "eating": ("Cafés and restaurants", "Kafejnīcas un restorāni", "Кафе и рестораны"),
    "shopping": ("Shopping", "Pirkumi", "Покупки"), "health": ("Health", "Veselība", "Здоровье"), "insurance": ("Insurance", "Apdrošināšana", "Страхование"), "loan": ("Loans and leasing", "Kredīti un līzings", "Кредиты и лизинг"), "bank": ("Bank fees", "Bankas komisijas", "Комиссии банка"),
    "cash": ("Cash", "Skaidra nauda", "Наличные"), "own": ("Between own accounts", "Starp saviem kontiem", "Между своими счетами"), "fun": ("Leisure and subscriptions", "Izklaide un abonementi", "Развлечения и подписки"), "other": ("Other", "Cits", "Прочее"),
}


def category(key: str, lang: str) -> str:
    return CATEGORIES.get(key, CATEGORIES["other"])[("en", "lv", "ru").index(lang)]


PAID = {
    "en": dict(title="Paid or not", sheet="Invoices", rest="Other payments", supplier="Company", number="Invoice", date="Date", due="Due", total="Total", paid="Paid", open="Open", on="Paid on", state="State", note="Remark", sum="Total", party="Party", details="Details", amount_="Amount",
               late="Overdue", part="Paid in part", more="Paid too much", amount="Only the amount fits, please look", several="One payment for several invoices", over="{off} too much"),
    "lv": dict(title="Apmaksātie rēķini", sheet="Rēķini", rest="Citi maksājumi", supplier="Uzņēmums", number="Rēķina Nr.", date="Datums", due="Apmaksāt līdz", total="Kopā", paid="Samaksāts", open="Atlikums", on="Samaksāts datumā", state="Statuss", note="Piezīme", sum="Kopā", party="Partneris", details="Informācija", amount_="Summa",
               late="Kavēts", part="Samaksāts daļēji", more="Pārmaksāts", amount="Sakrīt tikai summa, lūdzu, pārbaudiet", several="Viens maksājums par vairākiem rēķiniem", over="Par {off} vairāk"),
    "ru": dict(title="Оплаченные счета", sheet="Счета", rest="Другие платежи", supplier="Компания", number="Счёт №", date="Дата", due="Оплатить до", total="Итого", paid="Оплачено", open="Остаток", on="Дата оплаты", state="Статус", note="Примечание", sum="Итого", party="Партнёр", details="Детали", amount_="Сумма",
               late="Просрочен", part="Оплачен частично", more="Переплата", amount="Совпадает только сумма, проверьте", several="Один платёж за несколько счетов", over="Больше на {off}"),
}

MATCH = {
    "en": dict(title="Two lists compared", other="Different amounts", only="Only in list {x}", same="The same", row="Row", off="Difference", sum="Total"),
    "lv": dict(title="Divu sarakstu salīdzinājums", other="Atšķirīgas summas", only="Tikai {x}. sarakstā", same="Sakrīt", row="Rinda", off="Starpība", sum="Kopā"),
    "ru": dict(title="Сравнение двух списков", other="Разные суммы", only="Только в списке {x}", same="Совпадает", row="Строка", off="Разница", sum="Итого"),
}

DATES = {
    "en": dict(sheet="Dates", date="Date", name="What", repeats="Repeats", monthly="Every month, day {day}", text="Sentence", file="File", page="Page"),
    "lv": dict(sheet="Termiņi", date="Datums", name="Kas", repeats="Atkārtojas", monthly="Katru mēnesi, {day}. datumā", text="Teikums", file="Fails", page="Lappuse"),
    "ru": dict(sheet="Сроки", date="Дата", name="Что", repeats="Повтор", monthly="Каждый месяц, {day} числа", text="Предложение", file="Файл", page="Страница"),
}
