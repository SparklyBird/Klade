"""The list of accounts a bookkeeper uses. Klade comes with the usual numbers of Latvia, and reads the own list of a company from a table.
What was chosen for a partner once is kept in accounts.json, so the next month begins where the last one ended."""
import json
import re

from .. import config
from ..convert.suit import Read
from ..util import swap
from .base import line

# number: names in English, Latvian and Russian
USUAL = {
    "1120": ("Licences, programs, trademarks", "Licences, datorprogrammas, preču zīmes", "Лицензии, программы, товарные знаки"), "1220": ("Equipment and machinery", "Tehnoloģiskās iekārtas un mašīnas", "Оборудование и машины"),
    "1230": ("Other fixed assets", "Pārējie pamatlīdzekļi un inventārs", "Прочие основные средства"), "2110": ("Raw materials in stock", "Izejvielas un materiāli noliktavā", "Сырьё и материалы на складе"), "2130": ("Goods in stock", "Preces noliktavā", "Товары на складе"),
    "2310": ("Customers", "Norēķini ar pircējiem un pasūtītājiem", "Расчёты с покупателями"), "2380": ("Advances to staff", "Prasības pret personālu", "Расчёты с персоналом"), "2410": ("Costs of later periods", "Nākamo periodu izdevumi", "Расходы будущих периодов"),
    "2610": ("Cash", "Kase", "Касса"), "2620": ("Bank account", "Norēķinu konts bankā", "Расчётный счёт в банке"), "2670": ("Money on its way", "Nauda ceļā", "Деньги в пути"), "5150": ("Loans from banks", "Aizņēmumi no kredītiestādēm", "Кредиты банков"),
    "5210": ("Advances from customers", "Saņemtie avansi", "Полученные авансы"), "5310": ("Suppliers", "Norēķini ar piegādātājiem un darbuzņēmējiem", "Расчёты с поставщиками"), "5540": ("Owners and other companies", "Norēķini ar dalībniekiem un citiem uzņēmumiem", "Расчёты с участниками"),
    "5610": ("Wages to pay", "Norēķini par darba algu", "Расчёты по зарплате"), "5710": ("Profit tax", "Uzņēmumu ienākuma nodoklis", "Подоходный налог с предприятий"), "5720": ("Other taxes", "Norēķini par citiem nodokļiem", "Прочие налоги"), "5721": ("VAT", "Pievienotās vērtības nodoklis", "НДС"),
    "6110": ("Sales", "Ieņēmumi no pamatdarbības", "Выручка от продаж"), "6550": ("Income from rent", "Ieņēmumi no pamatlīdzekļu nomas", "Доходы от аренды"), "7110": ("Raw materials and supplies", "Izejvielu un materiālu iepirkšana", "Закупка сырья и материалов"), "7120": ("Goods for sale", "Preču iepirkšana", "Закупка товаров"),
    "7220": ("Wages", "Darba algas", "Зарплаты"), "7310": ("Social insurance", "Sociālās apdrošināšanas iemaksas", "Социальное страхование"), "7320": ("Other costs for staff", "Citas sociālās izmaksas", "Прочие расходы на персонал"), "7540": ("Insurance", "Apdrošināšanas maksājumi", "Страхование"),
    "7550": ("Rent, utilities and other running costs", "Noma, komunālie un citi saimnieciskie izdevumi", "Аренда, коммунальные и прочие расходы"), "7560": ("Training", "Darbinieku apmācība", "Обучение работников"), "7570": ("Business trips", "Komandējumi", "Командировки"),
    "7620": ("Transport of goods", "Preču transports", "Перевозка товаров"), "7650": ("Advertising and sales costs", "Reklāma un citi pārdošanas izdevumi", "Реклама и расходы на продажу"), "7710": ("Phone, internet, post", "Sakaru izdevumi", "Связь"), "7720": ("Office supplies", "Kancelejas izdevumi", "Канцелярские расходы"),
    "7730": ("Legal services", "Juridiskie pakalpojumi", "Юридические услуги"), "7740": ("Annual report and audit", "Gada pārskata un revīzijas izdevumi", "Годовой отчёт и аудит"), "7750": ("Bank fees", "Naudas apgrozījuma blakus izdevumi", "Комиссии банка"), "7760": ("Fuel and transport", "Transporta izdevumi", "Транспортные расходы"),
    "7770": ("Other administration costs", "Pārējie administrācijas izdevumi", "Прочие административные расходы"), "8120": ("Interest received", "Saņemtie procenti", "Полученные проценты"), "8190": ("Other income", "Citi ieņēmumi", "Прочие доходы"), "8220": ("Interest paid", "Samaksātie procenti", "Уплаченные проценты"),
    "8260": ("Fines", "Samaksātās soda naudas", "Штрафы"), "8290": ("Other costs", "Citi izdevumi", "Прочие расходы"),
}
FIXED = {"bank": "2620", "suppliers": "5310", "buyers": "2310", "vat": "5721", "sales": "6110"}         # the other side of an entry
_FIND = {"bank": r"norēķinu kont|bankas kont|\bbank account|расч[её]тн\w+ сч", "suppliers": r"piegādātāj|supplier|поставщик", "buyers": r"pircēj|debitor|customer|receivable|покупател", "vat": r"\bpvn\b|pievienotās vērtības|\bvat\b|\bндс\b", "sales": r"ieņēmum\w* no (?:pamatdarb|realiz|pārdoš)|neto apgroz|\bsales\b|revenue|выручк"}
BY_CATEGORY = {"goods": "7120", "services": "7770", "wages": "5610", "taxes": "5720", "rent": "7550", "utilities": "7550", "phone": "7710", "transport": "7760", "food": "7770", "eating": "7770", "shopping": "7720", "health": "7320", "insurance": "7540", "loan": "5150", "bank": "7750", "cash": "2610", "own": "2670", "fun": "7770"}
_CODE = re.compile(r"\d{3,8}(?:[.\-/]\d{1,4})*")


def _store():
    return config.HOME / "accounts.json"


def kept() -> dict:
    """{"list": {number: name} or None, "name": of the file, "fixed": {...}, "keys": {partner: number}}"""
    try:
        d = json.loads(_store().read_text("utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    words = lambda x: {str(k): str(v) for k, v in x.items()} if isinstance(x, dict) else {}
    return {"list": words(d.get("list")) or None, "name": str(d.get("name") or ""), "fixed": {**FIXED, **{k: v for k, v in words(d.get("fixed")).items() if k in FIXED}}, "keys": words(d.get("keys"))}


def keep(d: dict):
    config.HOME.mkdir(parents=True, exist_ok=True)
    (new := _store().with_suffix(".new")).write_text(json.dumps({**d, "keys": dict(list(d["keys"].items())[-4000:])}, ensure_ascii=False, indent=1), "utf-8")
    swap(new, _store())


def learn(pairs: dict):
    d = kept()
    for k in pairs:                                             # the newest at the end
        d["keys"].pop(k, None)
    keep({**d, "keys": {**d["keys"], **pairs}})


def names(d: dict, lang: str) -> dict:
    """{number: name} of the list that is used now"""
    return d["list"] or {k: v[("en", "lv", "ru").index(lang)] for k, v in USUAL.items()}


def of_table(content) -> dict:
    """{number: name}, when a file is a list of accounts and nothing else"""
    best = {}
    for t in Read.of(content).tables:
        rows = [[line(c.text, 160) if c is not None else "" for c in r] for r in t.body]
        for c in range(len(t.columns)):
            hits = [(r[c], next((x for x in r[c + 1:] if re.search(r"[^\W\d_]{3}", x)), "")) for r in rows if c < len(r) and _CODE.fullmatch(r[c].replace(" ", ""))]
            found = {k.replace(" ", ""): v for k, v in hits if v}
            if len(found) >= 8 and len(found) > 0.6 * len(rows) and len(set(found)) > 0.9 * len(hits) and len(found) > len(best):
                best = found
    return dict(list(best.items())[:1500])


def fixed_of(found: dict) -> dict:
    """The accounts for bank, suppliers, buyers, VAT and sales in an own list"""
    out = {}
    for k, usual in FIXED.items():
        named = [n for n, name in found.items() if re.search(_FIND[k], name, re.I)]
        out[k] = usual if usual in found else min((n for n in named if n[:1] == usual[:1]), key=len, default=named[0] if named else usual)
    return out


def nearest(usual: str, d: dict) -> str:
    """The account of the own list for a usual one: the same number, or one that begins the same"""
    have = d["list"]
    if not have or usual in have:
        return usual
    return next((n for size in (4, 3) for n in sorted(have, key=len) if n.startswith(usual[:size])), "")
