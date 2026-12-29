"""The few words Klade adds itself, like "Overview", in the language of the document."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Words:
    overview: str = "Overview"
    sheet: str = "Sheet"
    section: str = "Section"
    page: str = "Page"
    rows: str = "Rows"
    columns: str = "Columns"
    totals: str = "Totals"
    fits: str = "Add up"
    none: str = "None"
    to_check: str = "{n} to check"
    please_check: str = "Please check"
    text: str = "Text"
    document: str = "Document"
    wrong_sum: str = "The rows above add up to {right}. The document says {said}."
    wrong_product: str = "Multiplied it would be {right}. The document says {said}."
    ic_pins: str = "IC pins"
    pins: str = "Pins"
    pin_list: str = "Pin list"
    part: str = "Part"
    type: str = "Type"
    pin: str = "Pin"
    name: str = "Name"
    line: str = "Line"
    connected: str = "Connected to"
    not_connected: str = "not connected"
    unclear: str = "not clear in the drawing"
    charts: str = "Charts"
    parts: str = "Parts"
    value: str = "Value or type"
    notes: str = "Notes"
    calculation: str = "Calculation"
    code: str = "en"


ENGLISH = Words()
LATVIAN = Words("Pārskats", "Lapa", "Sadaļa", "Lappuse", "Rindas", "Kolonnas", "Summas", "Sakrīt", "Nav", "Jāpārbauda: {n}", "Lūdzu, pārbaudiet", "Teksts", "Dokuments",
                "Rindu summa ir {right}. Dokumentā norādīts {said}.", "Reizinājums ir {right}. Dokumentā norādīts {said}.",
                "Mikroshēmu izvadi", "Izvadi", "Izvadu saraksts", "Detaļa", "Tips", "Izvads", "Nosaukums", "Līnija", "Savienots ar", "nav savienots", "zīmējumā nav skaidrs", "Diagrammas", "Detaļas", "Vērtība vai tips", "Piezīmes", calculation="Aprēķins", code="lv")
RUSSIAN = Words("Обзор", "Лист", "Раздел", "Страница", "Строки", "Столбцы", "Итоги", "Сходятся", "Нет", "Проверить: {n}", "Проверьте, пожалуйста", "Текст", "Документ",
                "Сумма строк: {right}. В документе указано {said}.", "Произведение: {right}. В документе указано {said}.",
                "Выводы микросхем", "Выводы", "Список выводов", "Деталь", "Тип", "Вывод", "Название", "Линия", "Соединён с", "не подключён", "по чертежу не ясно", "Диаграммы", "Детали", "Номинал или тип", "Заметки", calculation="Расчёт", code="ru")
RESERVED = {"history", *(w.lower() for own in (ENGLISH, LATVIAN, RUSSIAN) for w in (own.overview, own.text))}        # names of sheets


def of(text: str) -> Words:
    letters = re.findall(r"[^\W\d_]", text.lower()[:60_000])
    if not letters:
        return ENGLISH
    share = lambda some: sum(c in some for c in letters) / len(letters)        # noqa: E731
    if share("абвгдежзийклмнопрстуфхцчшщъыьэюяё") > 0.5 and share("ыэ") > 0.004 and not share("іїєґўј"):
        return RUSSIAN
    if share("āīķļņģ") > 0.02:
        return LATVIAN
    return ENGLISH
