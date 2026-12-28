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


RECEIPTS = {
    "en": dict(sheet="Expenses", by="By category", nr="No.", date="Date", shop="Shop", what="What", category="Category", net="Net", vat="VAT", total="Total", paid="Paid by", card="Card", cash="Cash", number="Receipt", file="File", note="Remark", sum="Total", count="Receipts",
               twice="The same receipt stands here twice", wrong="Net and VAT come to {right}", unsure="Two amounts could be the total, please look", missing="Not found"),
    "lv": dict(sheet="Izdevumi", by="Pa kategorijām", nr="Nr.", date="Datums", shop="Veikals", what="Kas pirkts", category="Kategorija", net="Bez PVN", vat="PVN", total="Kopā", paid="Samaksāts ar", card="Karte", cash="Skaidra nauda", number="Čeks", file="Fails", note="Piezīme", sum="Kopā", count="Čeki",
               twice="Šis čeks ir divreiz", wrong="Summa bez PVN un PVN kopā ir {right}", unsure="Kopsumma varētu būt viena no divām summām, lūdzu, pārbaudiet", missing="Nav atrasts"),
    "ru": dict(sheet="Расходы", by="По категориям", nr="№", date="Дата", shop="Магазин", what="Что куплено", category="Категория", net="Без НДС", vat="НДС", total="Итого", paid="Оплачено", card="Карта", cash="Наличные", number="Чек", file="Файл", note="Примечание", sum="Итого", count="Чеки",
               twice="Этот чек встречается дважды", wrong="Сумма без НДС и НДС вместе дают {right}", unsure="Итогом могут быть две суммы, проверьте", missing="Не найдено"),
}

ACCOUNTS = {
    "en": dict(sheet="Entries", by="By account", nr="No.", date="Date", party="Partner", what="Document", debit="Debit", credit="Credit", name="Name", amount="Amount", currency="Currency", note="Remark", account="Account", sum="Total", look="Proposed, please look"),
    "lv": dict(sheet="Grāmatojumi", by="Pa kontiem", nr="Nr.", date="Datums", party="Partneris", what="Dokuments", debit="Debets", credit="Kredīts", name="Nosaukums", amount="Summa", currency="Valūta", note="Piezīme", account="Konts", sum="Kopā", look="Ieteikums, lūdzu, pārbaudiet"),
    "ru": dict(sheet="Проводки", by="По счетам", nr="№", date="Дата", party="Партнёр", what="Документ", debit="Дебет", credit="Кредит", name="Название", amount="Сумма", currency="Валюта", note="Примечание", account="Счёт", sum="Итого", look="Предложено, проверьте"),
}

CONTRACT = {
    "en": dict(title="Contract in plain words", file="in plain words", note="Made by a program from the text of the contract. It is no legal advice.", look="Look at this before you sign", missing="The contract says nothing about", page="page",
               topics=dict(parties="Who", subject="What it is about", term="How long", price="Price and payment", deposit="Deposit and advance", penalty="Penalties", change="Changes of price or terms", renewal="Renewal", notice="Ending the contract", liability="Liability and guarantees", secrecy="Secrecy and exclusivity", rights="Rights and data", dispute="Disputes and law"),
               flags=dict(daily="That is {v}% a year", long="Long notice period", renewal="It goes on by itself when nobody ends it in time", change="The terms or the price can change later", lost="This money does not come back", early="Ending it early costs money", bound="It limits what you may do elsewhere")),
    "lv": dict(title="Līgums vienkāršos vārdos", file="vienkāršos vārdos", note="Sagatavojusi programma no līguma teksta. Tā nav juridiska konsultācija.", look="Pievērsiet uzmanību pirms parakstīšanas", missing="Līgumā nekas nav teikts par", page="lpp.",
               topics=dict(parties="Puses", subject="Par ko ir līgums", term="Termiņš", price="Cena un samaksa", deposit="Drošības nauda un avanss", penalty="Līgumsodi", change="Cenas vai noteikumu maiņa", renewal="Pagarināšana", notice="Līguma izbeigšana", liability="Atbildība un garantijas", secrecy="Konfidencialitāte un ekskluzivitāte", rights="Tiesības un dati", dispute="Strīdi un piemērojamie likumi"),
               flags=dict(daily="Tas ir {v} % gadā", long="Garš uzteikuma termiņš", renewal="Līgums turpinās pats, ja neviens to laikus neizbeidz", change="Cena vai noteikumi vēlāk var mainīties", lost="Šo naudu neatdod", early="Izbeigt līgumu pirms termiņa maksā naudu", bound="Tas ierobežo, ko drīkstat darīt citur")),
    "ru": dict(title="Договор простыми словами", file="простыми словами", note="Подготовлено программой по тексту договора. Это не юридическая консультация.", look="Обратите внимание до подписания", missing="В договоре ничего не сказано о", page="стр.",
               topics=dict(parties="Стороны", subject="О чём договор", term="Срок", price="Цена и оплата", deposit="Залог и аванс", penalty="Штрафы и пени", change="Изменение цены или условий", renewal="Продление", notice="Прекращение договора", liability="Ответственность и гарантии", secrecy="Конфиденциальность и эксклюзивность", rights="Права и данные", dispute="Споры и закон"),
               flags=dict(daily="Это {v} % в год", long="Долгий срок уведомления", renewal="Продолжается сам, если его вовремя не прекратить", change="Цена или условия позже могут измениться", lost="Эти деньги не возвращаются", early="Досрочное прекращение стоит денег", bound="Ограничивает, что можно делать в других местах")),
}

NAMES = {
    "en": dict(title="Sorted files", other="Other", kinds=dict(invoice="Invoice", receipt="Receipt", statement="Bank statement", report="Annual report", contract="Contract", mail="E-mail", letter="Document"), folders=dict(mail="E-mails", invoice="Invoices", receipt="Receipts", statement="Bank statements", report="Annual reports", contract="Contracts")),
    "lv": dict(title="Sakārtoti faili", other="Citi", kinds=dict(invoice="Rēķins", receipt="Čeks", statement="Konta izraksts", report="Gada pārskats", contract="Līgums", mail="E-pasts", letter="Dokuments"), folders=dict(mail="E-pasti", invoice="Rēķini", receipt="Čeki", statement="Konta izraksti", report="Gada pārskati", contract="Līgumi")),
    "ru": dict(title="Рассортированные файлы", other="Прочее", kinds=dict(invoice="Счёт", receipt="Чек", statement="Выписка", report="Годовой отчёт", contract="Договор", mail="Письмо", letter="Документ"), folders=dict(mail="Письма", invoice="Счета", receipt="Чеки", statement="Выписки", report="Годовые отчёты", contract="Договоры")),
}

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
