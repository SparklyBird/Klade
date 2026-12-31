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

PAY = {
    "en": dict(sheet="Payments", rest="Not in the file", file="Payments", name="Receiver", iban="Account", amount="Amount, EUR", text="Details", state="Remark", total="Total", wage="Salary {month}", bill="Invoice {nr}", off="Left out by you",
               no_iban="No account number", typo="The account number has a typing mistake", country="This country does not take part in SEPA", no_amount="No amount", zero="The amount is not above zero", no_name="No name of the receiver", no_text="No details of the payment",
               bic="The BIC of the bank is not right", rounded="Rounded to whole cents", self="This is your own account", twice="The same payment stands here twice", shared="Several people have this account", bare="The details do not say what is paid"),
    "lv": dict(sheet="Maksājumi", rest="Nav failā", file="Maksājumi", name="Saņēmējs", iban="Konts", amount="Summa, EUR", text="Maksājuma mērķis", state="Piezīme", total="Kopā", wage="Alga {month}", bill="Rēķins {nr}", off="Jūs to izņēmāt",
               no_iban="Nav konta numura", typo="Konta numurā ir kļūda", country="Šī valsts nepiedalās SEPA", no_amount="Nav summas", zero="Summa nav lielāka par nulli", no_name="Nav saņēmēja vārda", no_text="Nav maksājuma mērķa",
               bic="Bankas BIC kods nav pareizs", rounded="Noapaļots līdz centiem", self="Tas ir jūsu pašu konts", twice="Šis maksājums ir divreiz", shared="Šis konts ir vairākiem saņēmējiem", bare="Maksājuma mērķis nepasaka, par ko maksā"),
    "ru": dict(sheet="Платежи", rest="Не в файле", file="Платежи", name="Получатель", iban="Счёт", amount="Сумма, EUR", text="Назначение", state="Примечание", total="Итого", wage="Зарплата {month}", bill="Счёт {nr}", off="Вы это убрали",
               no_iban="Нет номера счёта", typo="В номере счёта ошибка", country="Эта страна не участвует в SEPA", no_amount="Нет суммы", zero="Сумма не больше нуля", no_name="Нет имени получателя", no_text="Нет назначения платежа",
               bic="BIC банка неверный", rounded="Округлено до центов", self="Это ваш собственный счёт", twice="Этот платёж встречается дважды", shared="Этот счёт у нескольких получателей", bare="Назначение не говорит, за что платёж"),
}

SLIPS = {
    "en": dict(title="Payslip", file="Payslips", one="Payslip", page="Page {n} of {all}", employer="Employer", employee="Employee", reg="Reg. no.", code="Personal code", row="Row {n}", earned="Earned", withheld="Withheld", firm="Paid by the employer on top", time="Hours worked",
               agreed="Agreed pay", days="{a} of {b} working days", bonus="Bonus", gross="Gross pay", times="{n} h", of="{a} of {b}", deduct="Other deductions, advance", held="Withheld together", cost="Costs of the employer in total", paid="Paid out",
               hours="Hours in total", overtime="Overtime hours", night="Night hours", holiday="Hours on public holidays", free="Not taxed with IIN this month: {a} EUR (minimum and reliefs)."),
    "lv": dict(title="Darba samaksas aprēķins", file="Algas lapiņas", one="Algas lapiņa", page="{n}. lapa no {all}", employer="Darba devējs", employee="Darbinieks", reg="Reģ. Nr.", code="Personas kods", row="{n}. rinda", earned="Aprēķināts", withheld="Ieturēts", firm="Darba devējs maksā papildus",
               time="Nostrādātais laiks", agreed="Nolīgtā alga", days="{a} no {b} darba dienām", bonus="Prēmija", gross="Bruto alga", times="{n} st.", of="{a} no {b}", deduct="Citi ieturējumi, avanss", held="Ieturēts kopā", cost="Darba devēja izmaksas kopā", paid="Izmaksai",
               hours="Nostrādātās stundas kopā", overtime="Virsstundas", night="Nakts stundas", holiday="Stundas svētku dienās", free="Šajā mēnesī ar IIN neapliek: {a} EUR (minimums un atvieglojumi)."),
    "ru": dict(title="Расчётный лист", file="Расчётные листы", one="Расчётный лист", page="Страница {n} из {all}", employer="Работодатель", employee="Работник", reg="Рег. №", code="Персональный код", row="Строка {n}", earned="Начислено", withheld="Удержано", firm="Работодатель платит сверх этого",
               time="Отработанное время", agreed="Оклад по договору", days="{a} из {b} рабочих дней", bonus="Премия", gross="Зарплата брутто", times="{n} ч", of="{a} от {b}", deduct="Другие удержания, аванс", held="Удержано всего", cost="Расходы работодателя всего", paid="К выплате",
               hours="Всего отработано часов", overtime="Сверхурочные часы", night="Ночные часы", holiday="Часы в праздничные дни", free="В этом месяце IIN не облагается: {a} EUR (минимум и льготы)."),
}

BALANCE = {
    "en": dict(title="Reconciliation statement", file="Reconciliation statement", page="Page {n} of {all}", sheet="Balances", entries="Entries", partner="Partner", total="Total", period="Period", side_a="Company", side_b="Partner", reg="Reg. no.", us="our company",
               lead="Both sides have compared their accounts for this period. According to our books:", date="Date", doc="Document", debit="Debit", credit="Credit", their_debit="Your debit", their_credit="Your credit", before="Opening balance {day}", turnover="Turnover of the period", after="Closing balance {day}",
               owes="On {day} {a} owes {b} {x} ({words}).", even="On {day} neither side owes the other anything.", ask="Please sign and return one copy, or tell us where your books say something else.", sign="Name, signature, date"),
    "lv": dict(title="Savstarpējo norēķinu salīdzināšanas akts", file="Salīdzināšanas akts", page="{n}. lapa no {all}", sheet="Atlikumi", entries="Ieraksti", partner="Partneris", total="Kopā", period="Periods", side_a="Uzņēmums", side_b="Partneris", reg="Reģ. Nr.", us="mūsu uzņēmums",
               lead="Puses ir salīdzinājušas savstarpējos norēķinus par šo periodu. Pēc mūsu grāmatvedības datiem:", date="Datums", doc="Dokuments", debit="Debets", credit="Kredīts", their_debit="Jūsu debets", their_credit="Jūsu kredīts", before="Atlikums uz {day}", turnover="Perioda apgrozījums", after="Atlikums {day} dienas beigās",
               owes="Uz {day} parāds ir {x} ({words}). Parādnieks: {a}. Saņēmējs: {b}.", even="Uz {day} savstarpēju parādu nav.", ask="Lūdzam parakstīt un nosūtīt atpakaļ vienu eksemplāru vai norādīt, kur jūsu dati atšķiras.", sign="Vārds, uzvārds, paraksts, datums"),
    "ru": dict(title="Акт сверки взаимных расчётов", file="Акт сверки", page="Страница {n} из {all}", sheet="Остатки", entries="Записи", partner="Партнёр", total="Итого", period="Период", side_a="Компания", side_b="Партнёр", reg="Рег. №", us="наша компания",
               lead="Стороны сверили взаимные расчёты за этот период. По данным нашего учёта:", date="Дата", doc="Документ", debit="Дебет", credit="Кредит", their_debit="Ваш дебет", their_credit="Ваш кредит", before="Остаток на {day}", turnover="Обороты за период", after="Остаток на конец дня {day}",
               owes="На {day} долг составляет {x} ({words}). Должник: {a}. Получатель: {b}.", even="На {day} взаимной задолженности нет.", ask="Просим подписать и вернуть один экземпляр или указать, где ваши данные отличаются.", sign="Имя, фамилия, подпись, дата"),
}

PARTNERS = {
    "en": dict(sheet="Partners", name="Name in your list", vat="VAT number", reg="Reg. no.", state="Result", remark="Remark", real="Name in the register", address="Address", is_good="In order", is_look="Look at it", is_bad="Not in order", is_open="Not checked",
               typo="The number has a typing mistake", invalid="VAT number is not valid in VIES", ended="The company is closed {d}", insolvent="Insolvency proceedings since {d}", stopped="VID has stopped its business since {d}", unknown="Not in the company register", other_name="The register has another name: {x}",
               offline="VIES did not answer", busy="VIES of this country is busy", refused="VIES cannot check this number", gap="A Latvian register did not answer"),
    "lv": dict(sheet="Partneri", name="Nosaukums jūsu sarakstā", vat="PVN numurs", reg="Reģ. Nr.", state="Rezultāts", remark="Piezīme", real="Nosaukums reģistrā", address="Adrese", is_good="Kārtībā", is_look="Pārbaudiet", is_bad="Nav kārtībā", is_open="Nav pārbaudīts",
               typo="Numurā ir kļūda", invalid="PVN numurs VIES sistēmā nav derīgs", ended="Uzņēmums ir slēgts {d}", insolvent="Maksātnespējas process kopš {d}", stopped="VID ir apturējis saimniecisko darbību kopš {d}", unknown="Nav Uzņēmumu reģistrā", other_name="Reģistrā ir cits nosaukums: {x}",
               offline="VIES neatbildēja", busy="Šīs valsts VIES ir aizņemta", refused="VIES nevar pārbaudīt šo numuru", gap="Kāds Latvijas reģistrs neatbildēja"),
    "ru": dict(sheet="Партнёры", name="Название в вашем списке", vat="Номер НДС", reg="Рег. №", state="Результат", remark="Примечание", real="Название в реестре", address="Адрес", is_good="В порядке", is_look="Проверьте", is_bad="Не в порядке", is_open="Не проверено",
               typo="В номере ошибка", invalid="Номер НДС недействителен в VIES", ended="Компания закрыта {d}", insolvent="Процесс неплатёжеспособности с {d}", stopped="СГД приостановила деятельность с {d}", unknown="Нет в Регистре предприятий", other_name="В реестре другое название: {x}",
               offline="VIES не ответил", busy="VIES этой страны перегружен", refused="VIES не может проверить этот номер", gap="Один из реестров Латвии не ответил"),
}
WORDFILE = {"en": dict(files="Word files"), "lv": dict(files="Word faili"), "ru": dict(files="Файлы Word")}
SWAP = {
    "en": dict(files="Changed files", sheet="Changes", file="File", place="Place", old="Before", fresh="Now", text="Text", where={"header": "Header or footer", "table": "Table", "cell": "Cell", "number": "Number in cell", "slide": "Slide", "notes": "Notes of slide", "drawing": "Drawing", "link": "Link", "name": "File name"}),
    "lv": dict(files="Mainīti faili", sheet="Izmaiņas", file="Fails", place="Vieta", old="Bija", fresh="Tagad", text="Teksts", where={"header": "Galvene vai kājene", "table": "Tabula", "cell": "Šūna", "number": "Skaitlis šūnā", "slide": "Slaids", "notes": "Slaida piezīmes", "drawing": "Zīmējums", "link": "Saite", "name": "Faila nosaukums"}),
    "ru": dict(files="Изменённые файлы", sheet="Изменения", file="Файл", place="Место", old="Было", fresh="Стало", text="Текст", where={"header": "Колонтитул", "table": "Таблица", "cell": "Ячейка", "number": "Число в ячейке", "slide": "Слайд", "notes": "Заметки к слайду", "drawing": "Рисунок", "link": "Ссылка", "name": "Имя файла"}),
}
DIGEST = {
    "en": dict(title="Summary", points="Most important", page="p.", file="summary"),
    "lv": dict(title="Kopsavilkums", points="Svarīgākais", page="lpp.", file="kopsavilkums"),
    "ru": dict(title="Краткое содержание", points="Самое важное", page="стр.", file="кратко"),
}
MINUTES = {
    "en": dict(title="Minutes of the meeting", date="Date", place="Place", chair="Chair", secretary="Secretary", people="Present", absent="Absent", topics="What was discussed", decisions="Decisions", tasks="Tasks", what="What", who="Who", due="Until", next="Next meeting"),
    "lv": dict(title="Sapulces protokols", date="Datums", place="Vieta", chair="Sapulci vada", secretary="Protokolē", people="Piedalās", absent="Nepiedalās", topics="Apspriestie jautājumi", decisions="Nolēma", tasks="Uzdevumi", what="Kas jādara", who="Atbildīgais", due="Termiņš", next="Nākamā sapulce"),
    "ru": dict(title="Протокол собрания", date="Дата", place="Место", chair="Председатель", secretary="Секретарь", people="Присутствовали", absent="Отсутствовали", topics="Что обсуждали", decisions="Решили", tasks="Задачи", what="Что сделать", who="Кто", due="Срок", next="Следующее собрание"),
}

HOURS = {
    "en": dict(title="Timesheet", sheet="Timesheet", sums="Sums", total="Total", employee="Employee", days="Days", hours="Hours", norm="Planned", overtime="Overtime", night="Night hours", rest="Rest day hours", holiday="Holiday hours", absent="Absent", reg="Reg. No.",
               whole="{x}, calendar days", norm_is="Normal working time of this month: {d} working days, {h} hours", made="Prepared by", checked="Approved by", week=("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"),
               months=tuple(f"{m} {{y}}" for m in "January February March April May June July August September October November December".split()),
               codes={"vacation": "V", "sick": "S", "trip": "T", "unpaid": "U", "away": "O"}, named={"vacation": "vacation", "sick": "sick leave", "trip": "business trip", "unpaid": "unpaid leave", "away": "other absence"}),
    "lv": dict(title="Darba laika uzskaite", sheet="Darba laiks", sums="Kopsavilkums", total="Kopā", employee="Darbinieks", days="Dienas", hours="Stundas", norm="Norma", overtime="Virsstundas", night="Nakts stundas", rest="Stundas brīvdienās", holiday="Stundas svētkos", absent="Prombūtne", reg="Reģ. Nr.",
               whole="{x}, kalendāra dienas", norm_is="Mēneša normālais darba laiks: {d} darba dienas, {h} stundas", made="Sagatavoja", checked="Apstiprināja", week=("P", "O", "T", "C", "Pk", "S", "Sv"),
               months=tuple(f"{{y}}. gada {m}" for m in "janvāris februāris marts aprīlis maijs jūnijs jūlijs augusts septembris oktobris novembris decembris".split()),
               codes={"vacation": "A", "sick": "S", "trip": "K", "unpaid": "B", "away": "C"}, named={"vacation": "atvaļinājums", "sick": "slimība", "trip": "komandējums", "unpaid": "bezalgas atvaļinājums", "away": "cita prombūtne"}),
    "ru": dict(title="Табель рабочего времени", sheet="Табель", sums="Итоги", total="Итого", employee="Сотрудник", days="Дни", hours="Часы", norm="Норма", overtime="Сверхурочные часы", night="Ночные часы", rest="Часы в выходные", holiday="Часы в праздники", absent="Отсутствие", reg="Рег. №",
               whole="{x}, календарные дни", norm_is="Нормальное рабочее время месяца: {d} рабочих дней, {h} часов", made="Подготовил", checked="Утвердил", week=("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"),
               months=tuple(f"{m} {{y}} года" for m in "январь февраль март апрель май июнь июль август сентябрь октябрь ноябрь декабрь".split()),
               codes={"vacation": "О", "sick": "Б", "trip": "К", "unpaid": "Н", "away": "Д"}, named={"vacation": "отпуск", "sick": "больничный", "trip": "командировка", "unpaid": "отпуск без оплаты", "away": "другое отсутствие"}),
}

JOIN = {
    "en": dict(title="Tables together", sheet="Together", source="File", total="Total", rows="Rows", by_file="By file", by="By {x}", by_month="By month", month="Month", none="(empty)"),
    "lv": dict(title="Apvienotā tabula", sheet="Kopā", source="Fails", total="Kopā", rows="Rindas", by_file="Pa failiem", by="{x}, summas", by_month="Pa mēnešiem", month="Mēnesis", none="(tukšs)"),
    "ru": dict(title="Общая таблица", sheet="Вместе", source="Файл", total="Итого", rows="Строки", by_file="По файлам", by="{x}, суммы", by_month="По месяцам", month="Месяц", none="(пусто)"),
}

STAMP = {
    "en": dict(kinds={"copy": "TRUE COPY", "paid": "PAID", "received": "RECEIVED", "approved": "APPROVED", "booked": "ENTERED"}, water="DRAFT", file={"stamp": "stamped", "sign": "signed", "other": "copy"}, day="{d} {m} {y}", at="{x}, {day}", number="No. ____________", booked="Dr ________  Cr ________",
               months="January February March April May June July August September October November December".split()),
    "lv": dict(kinds={"copy": "KOPIJA PAREIZA", "paid": "APMAKSĀTS", "received": "SAŅEMTS", "approved": "APSTIPRINU", "booked": "IEGRĀMATOTS"}, water="PROJEKTS", file={"stamp": "ar zīmogu", "sign": "ar parakstu", "other": "kopija"}, day="{y}. gada {d}. {m}", at="{x}, {day}", number="Nr. ____________", booked="D ________  K ________",
               months="janvārī februārī martā aprīlī maijā jūnijā jūlijā augustā septembrī oktobrī novembrī decembrī".split()),
    "ru": dict(kinds={"copy": "КОПИЯ ВЕРНА", "paid": "ОПЛАЧЕНО", "received": "ПОЛУЧЕНО", "approved": "УТВЕРЖДАЮ", "booked": "ПРОВЕДЕНО"}, water="ЧЕРНОВИК", file={"stamp": "со штампом", "sign": "с подписью", "other": "копия"}, day="{d} {m} {y} года", at="{x}, {day}", number="№ ____________", booked="Дт ________  Кт ________",
               months="января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()),
}

FIND = {
    "en": dict(title="Found", sheet="Found", file="File", folder="Folder", day="Changed", place="Where", text="Text", page="Page {n}", slide="Slide {n}", row="{s}, row {n}", line="Row {n}"),
    "lv": dict(title="Atrasts", sheet="Atrasts", file="Fails", folder="Mape", day="Mainīts", place="Vieta", text="Teksts", page="{n}. lappuse", slide="{n}. slaids", row="{s}, {n}. rinda", line="{n}. rinda"),
    "ru": dict(title="Найдено", sheet="Найдено", file="Файл", folder="Папка", day="Изменён", place="Место", text="Текст", page="Страница {n}", slide="Слайд {n}", row="{s}, строка {n}", line="Строка {n}"),
}
