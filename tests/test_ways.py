"""A sentence says that something fell, and the tables show that it rose. Found for sure, and nothing is found that is only a part, a plan or
another year."""
import pytest
from docx import Document

from app.check import rules, ways
from app.check.edit import Paper, fill
from app.convert import pieces
from app.convert.suit import Read

HEADS = {'en': ('Profit statement', 'Balance sheet'), 'lv': ('Peļņas vai zaudējumu aprēķins', 'Bilance'), 'ru': ('Отчёт о прибыли', 'Баланс')}
TABLES = {'en': ([('Net turnover', 1240500, 1010300),
         ('Cost of sales', -700100, -600050),
         ('Gross profit', 540400, 410250),
         ('Selling expenses', -90100, -95200),
         ('Administrative expenses', -110000, -104850),
         ('Profit for the year', 340300, 210200)],
        [('Trade receivables', 80000, 95000), ('Cash', 120000, 60000), ('Total assets', 900000, 800000)],
        [('Average number of employees', 15, 12)]),
 'lv': ([('Neto apgrozījums', 1240500, 1010300),
         ('Pārdotās produkcijas ražošanas pašizmaksa', -700100, -600050),
         ('Bruto peļņa', 540400, 410250),
         ('Pārdošanas izmaksas', -90100, -95200),
         ('Administrācijas izmaksas', -110000, -104850),
         ('Pārskata gada peļņa', 340300, 210200)],
        [('Pircēju un pasūtītāju parādi', 80000, 95000), ('Nauda', 120000, 60000), ('Aktīvu kopsumma', 900000, 800000)],
        [('Vidējais darbinieku skaits', 15, 12)]),
 'ru': ([('Чистая выручка', 1240500, 1010300),
         ('Себестоимость продаж', -700100, -600050),
         ('Валовая прибыль', 540400, 410250),
         ('Коммерческие расходы', -90100, -95200),
         ('Административные расходы', -110000, -104850),
         ('Чистая прибыль', 340300, 210200)],
        [('Дебиторская задолженность покупателей', 80000, 95000), ('Денежные средства', 120000, 60000), ('Итого активы', 900000, 800000)],
        [('Среднесписочная численность работников', 15, 12)])}
BAD = {'en': ['Turnover fell in 2025.',
        "In 2025 the company's net turnover decreased by 18.6%.",
        'Compared with 2024, turnover declined.',
        'The annual profit has fallen significantly.',
        'Selling expenses rose slightly.',
        'Total assets decreased to 900 000 EUR.',
        'The average number of employees fell from 12 to 15.',
        'Turnover fell, but profit grew.',
        'The company increased its selling expenses.',
        'Costs fell in 2025 compared to 2024.',
        'There was a decrease in turnover during the year.',
        'Cash dropped.',
        'Trade receivables increased.',
        'The number of employees decreased.',
        'Gross profit margin fell.',
        'Turnover fell because of fewer customers.'],
 'lv': ['Neto apgrozījums 2025. gadā samazinājās.',
        '2025. gadā uzņēmuma neto apgrozījums, salīdzinot ar 2024. gadu, samazinājās par 18%.',
        'Pārskata gada peļņa ir samazinājusies.',
        'Pārdošanas izmaksas pieauga.',
        'Samazinājās uzņēmuma apgrozījums.',
        'Darbinieku skaits samazinājās.',
        'Apgrozījums pieauga, bet peļņa samazinājās.',
        'Izmaksas samazinājās.',
        'Pārskata gadā bija vērojams apgrozījuma samazinājums.',
        'Pircēju un pasūtītāju parādi palielinājās.',
        'Administrācijas izmaksas ir samazinājušās.',
        'Bruto peļņa salīdzinājumā ar iepriekšējo gadu kritās.'],
 'ru': ['Выручка в 2025 году снизилась.',
        'По сравнению с 2024 годом чистая прибыль уменьшилась.',
        'Коммерческие расходы увеличились.',
        'Численность работников сократилась.',
        'Чистая выручка компании упала на 18%.',
        'Расходы снизились.',
        'Выручка выросла, а прибыль снизилась.']}
GOOD = {'en': ['Turnover rose in 2025.',
        'Turnover fell in 2023.',
        'Turnover in Germany fell.',
        'In Latvia turnover fell.',
        'Turnover did not fall.',
        'Export turnover fell.',
        'The company expects that turnover fell short.',
        'In 2024 turnover fell.',
        'Turnover fell in the second quarter.',
        'Selling expenses fell, while administrative expenses rose.',
        'Staff costs fell.',
        'Turnover from services decreased.',
        'Turnover is less than expected.',
        'If turnover fell, costs would rise.',
        'Turnover fell in December.',
        'Compared with 2022, turnover fell.',
        'Turnover of the branch decreased.',
        'Turnover fell at the Riga shop.',
        'Interest rates fell and turnover rose.',
        'The fall in turnover of competitors was larger.',
        'The price of materials fell, so turnover rose.',
        'Turnover growth slowed.',
        'Profit before tax fell.',
        'Operating profit fell.',
        'Turnover per employee fell.',
        'Turnover decreased compared with the budget.',
        'Turnover fell by less than expected.'],
 'lv': ['Neto apgrozījums 2025. gadā pieauga.',
        'Apgrozījums 2023. gadā samazinājās.',
        'Apgrozījums Vācijā samazinājās.',
        'Apgrozījums samazinājās Vācijā.',
        'Apgrozījums nesamazinājās.',
        'Plānots, ka apgrozījums samazināsies.',
        'Eksporta apgrozījums samazinājās.',
        'Personāla izmaksas samazinājās.',
        'Decembrī apgrozījums samazinājās.',
        'Otrajā ceturksnī peļņa samazinājās.',
        'Samazinājās apgrozījums no kokmateriālu pārdošanas.',
        'Uzņēmuma peļņa pirms nodokļiem samazinājās.',
        'Peļņa samazinājās 2024. gadā.',
        'Izmaksu samazinājums ir galvenais mērķis.',
        'Kreditoru parādi samazinājās.'],
 'ru': ['Выручка в 2025 году выросла.',
        'Выручка в 2023 году снизилась.',
        'Экспортная выручка снизилась.',
        'Выручка не снизилась.',
        'Расходы на персонал снизились.',
        'Выручка в Германии снизилась.',
        'В декабре выручка снизилась.',
        'Прибыль до налогов снизилась.',
        'Планируется, что выручка увеличится.',
        'Себестоимость увеличилась.']}


def found(folder, lang, texts):
    doc = Document()
    doc.add_heading(HEADS[lang][0], 1)
    for rows in TABLES[lang]:
        t = doc.add_table(rows=len(rows) + 1, cols=3)
        for r, row in enumerate([("", "2025", "2024"), *rows]):
            for c, x in enumerate(row):
                t.cell(r, c).text = x if isinstance(x, str) else (f"({abs(x):,})" if x < 0 else f"{x:,}").replace(",", " ")
        doc.add_heading(HEADS[lang][1], 1)
    for x in texts:
        doc.add_paragraph(x)
    doc.save(path := folder / "report.docx")
    got = rules.check(Read.of(pieces.read(path, ".docx", folder)))
    fill(got.findings, Paper(path, folder))
    return {f.quote: f for f in got.findings if f.kind in ("rose", "fell")}, got.counts.get("ways", 0)


@pytest.mark.parametrize("lang", BAD)
def test_every_wrong_way_is_found(tmp_path, lang):
    got, seen = found(tmp_path, lang, BAD[lang])
    assert [x for x in BAD[lang] if x not in got] == []
    assert seen >= len(BAD[lang])
    assert sum(f.level == rules.WRONG for f in got.values()) >= len(BAD[lang]) - 4


@pytest.mark.parametrize("lang", GOOD)
def test_nothing_is_said_about_parts_plans_and_other_years(tmp_path, lang):
    got, seen = found(tmp_path, lang, GOOD[lang])
    assert got == {} and seen >= 1


def test_both_amounts_and_a_proposal(tmp_path):
    got, _ = found(tmp_path, "en", ["Net turnover fell in 2025."])
    f = got["Net turnover fell in 2025."]
    assert f.detail.replace("\u00a0", " ") == 'The text says it fell. In the tables "Net turnover" is 1 010 300 for 2024 and 1 240 500 for 2025, so it rose.'
    assert f.spots[0]["suggest"] == "Net turnover rose in 2025."


def test_the_same_item_twice_are_two_places(tmp_path):
    assert len(found(tmp_path, "en", ["Net turnover fell in 2025.", "Compared with 2024, turnover declined."])[0]) == 2


def test_every_word_has_its_opposite():
    for word, other in ways._OTHER_WAY.items():
        up, down = ways._UP.fullmatch(word), ways._DOWN.fullmatch(word)
        assert up or down, word
        assert (ways._DOWN if up else ways._UP).fullmatch(other), (word, other)
