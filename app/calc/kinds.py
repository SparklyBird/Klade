"""The calculations themselves. Each one says which columns it needs, how they are usually called, and which columns it makes. A formula names its
columns in brackets and its rates with a dollar sign, see formula.py. The rates are those of Latvia."""
import datetime
import re
from dataclasses import dataclass
from typing import Callable

from ..util import UserError
from . import rates


@dataclass(frozen=True)
class Field:
    id: str
    kind: str                       # money | number | percent | date | text | yes | pick
    find: str = ""                  # names of columns that fit
    need: bool = False
    usual: object = None            # when there is neither a column nor a value. "$vat" is a rate
    picks: tuple = ()               # ((choice, how its words look), ...), the first one when nothing is said
    when: str = ""                  # only while this one says "yes"
    fixed: bool = False             # a switch for all rows, no column


@dataclass(frozen=True)
class Out:
    id: str
    formula: str
    kind: str = "money"             # money | number | percent | date | days | rate
    total: bool = True
    values: tuple = ()              # looked up instead of calculated, one for each row


@dataclass
class Calc:
    id: str
    group: str                      # pay | tax | more
    fields: tuple
    make: Callable = lambda x: []
    period: str = ""                # month | day | "": what the date in the window means
    hint: str = ""                  # words in names of files and columns, or in a wish, that speak for it


MONEY_IN = r"summ|amount|total|kopā|eur|€|сумм|итог|всего"
YES, NO = r"^(?:(?:ja|jā|ir|yes|y|x|v|1|true|да|есть|д)\b.*|[✓✔+])$", r"^(?:(?:ne|nē|nav|no|n|0|false|нет|н)\b.*|[-–—])$"


def yes(id_: str, find: str = "", usual: str = "no", **more) -> Field:
    return Field(id_, "yes", find, False, usual, (("no", NO), ("yes", YES)) if usual == "no" else (("yes", YES), ("no", NO)), **more)


# ── salaries ─────────────────────────────────────────────────────────────────────────────────────
STATUS = (("normal", r"parast|vispār|standart|normal|usual|обычн|общ"), ("service", r"izdien|special|speciāl|service|выслуг|специальн"), ("pension", r"pensi|vecum|pension|old.?age|retire|пенси"))
RELIEF = (("none", r"^(?:nav|nē|no|none|нет|0|[-–—])\b|^[-–—]$"), ("dis3", r"\b(?:iii|3)\b"), ("dis12", r"\b(?:i{1,2}|1|2)\b"), ("repressed", r"repres|репресс"))


def person(when: str = "") -> tuple:
    return (yes("book", r"grāmatiņ|gramatin|nodokļu gr|tax ?(?:book|card)|книжк", "yes", when=when), Field("children", "number", r"apgādāj|apgadaj|dependant|dependent|bērn|child|иждив|дет", when=when),
            Field("status", "pick", r"statuss|kategorij|pensij|status|category|pension|статус|категор|пенси", False, "normal", STATUS, when=when),
            Field("relief", "pick", r"invalid|atvieglojum|disab|relief|инвалид|льгот", False, "none", RELIEF, when=when), Field("exempt", "money", r"neapliekam|exempt|tax.?free|необлаг", when=when))


def free(x) -> str:
    """What is not taxed: the minimum, the relief for dependants and for disability. All of it only with the tax book."""
    least = "[exempt]" if x.has("exempt") else x.pick("status", {"pension": "$exempt_pension", "service": "$exempt_pension"}, "$exempt")
    return x.pick("book", {"yes": f"{least}+[children]*$dependant+" + x.pick("relief", {"dis12": "$relief_dis12", "dis3": "$relief_dis3", "repressed": "$relief_repressed"}, "0")}, "0")


def person_rate(x) -> str:
    return x.pick("status", {"pension": "$social_pension", "service": "$social_service"}, "$social")


def firm_rate(x) -> str:
    return x.pick("status", {"pension": "$social_firm_pension", "service": "$social_firm_service"}, "$social_firm")


def taxes(x, gross: str, done: tuple = ()) -> list:
    """From gross to net, and what it costs the employer"""
    return [Out("social", f"ROUND({gross}*{person_rate(x)},2)"), *([] if "free" in done else [Out("free", free(x), total=False)]), Out("base", f"MAX(0,{gross}-[social]-[free])"),
            Out("iin", "ROUND([base]*$iin,2)"), Out("net", f"{gross}-[social]-[iin]"), *([Out("topay", "[net]-[deduct]")] if x.has("deduct") else []),
            Out("social_firm", f"ROUND({gross}*{firm_rate(x)},2)"), Out("cost", f"{gross}+[social_firm]+$risk")]


def salary(x) -> list:
    out, gross = [], "[gross]"
    if x.has("worked") or x.has("bonus"):
        x.want("worked", "norm") if x.has("worked") else None
        out, gross = [Out("pay", ("ROUND([gross]*[worked]/[norm],2)" if x.has("worked") else "[gross]") + ("+[bonus]" if x.has("bonus") else ""))], "[pay]"
    x.below("gross", "wage")
    return out + taxes(x, gross)


def upwards(x) -> list:
    """The gross pay that leaves this net pay. Below the part that is not taxed there is no income tax to add."""
    kept = f"(1-{person_rate(x)})"
    social = f"ROUND([first_try]*{person_rate(x)},2)"           # both taxes are rounded, so the first result can be a cent off
    return [Out("free", free(x), total=False), Out("first_try", f"IF([want]<=[free],ROUND([want]/{kept},2),ROUND(([want]-[free]*$iin)/({kept}*(1-$iin)),2))", total=False),
            Out("gross_of", f"[first_try]+ROUND([want]-([first_try]-{social}-ROUND(MAX(0,[first_try]-{social}-[free])*$iin,2)),2)"), *taxes(x, "[gross_of]", ("free",))]


def hours(x) -> list:
    more = "" if x.is_yes("inside") else "1+"
    parts = [Out("plain", "ROUND([rate]*[hours],2)")]
    parts += [Out(f"{k}_pay", f"ROUND([rate]*[{k}]*({more if k != 'night' else ''}${k}),2)") for k in ("overtime", "night", "holiday") if x.has(k)]
    if x.has("bonus"):
        parts.append(Out("pay", "+".join(f"[{p.id}]" for p in parts) + "+[bonus]"))
    elif len(parts) > 1:
        parts.append(Out("pay", "+".join(f"[{p.id}]" for p in parts)))
    return parts + (taxes(x, f"[{parts[-1].id}]") if x.is_yes("tax") else [])


def average(x) -> tuple:
    if x.has("average"):
        return [], "[average]"
    x.want("six", "six_days")
    return [Out("mean", "ROUND([six]/[six_days],2)", total=False)], "[mean]"


def vacation(x) -> list:
    out, mean = average(x)
    return [*out, Out("vacation_pay", f"ROUND({mean}*[days],2)"), *(taxes(x, "[vacation_pay]") if x.is_yes("tax") else [])]


def sick(x) -> list:
    """The employer pays for days 2 to 9, as far as they are working days"""
    out, mean = average(x)
    return [*out, Out("sick_a", "IF([last]<[first]+1,0,NETWORKDAYS([first]+1,MIN([last],[first]+2),$free_days))", "days"), Out("sick_b", "IF([last]<[first]+3,0,NETWORKDAYS([first]+3,MIN([last],[first]+8),$free_days))", "days"),
            Out("sick_pay", f"ROUND({mean}*[sick_a]*$sick_first,2)+ROUND({mean}*[sick_b]*$sick_later,2)"), Out("sick_state", "MAX(0,[last]-[first]-8)", "days"), *(taxes(x, "[sick_pay]") if x.is_yes("tax") else [])]


def unused(x) -> list:
    end = "($asof+1)"
    months = f"MAX(0,(YEAR{end}-YEAR([start]))*12+MONTH{end}-MONTH([start])-IF(DAY{end}<DAY([start]),1,0))"
    return [Out("months", months, "days", False), Out("earned", "ROUND([months]*[per_year]/12,2)", "rate"), Out("left", "[earned]-[used]", "rate"), *([Out("worth", "ROUND([left]*[average],2)")] if x.has("average") else [])]


# ── taxes and debts ──────────────────────────────────────────────────────────────────────────────
def vat(x) -> list:
    if x.choice("way") == "out":
        return [Out("without", "ROUND([amount]/(1+[vat_rate]),2)"), Out("vat_sum", "[amount]-[without]")]
    return [Out("vat_sum", "ROUND([amount]*[vat_rate],2)"), Out("with", "[amount]+[vat_sum]")]


def halves(first: datetime.date, last: datetime.date) -> list:
    """The half-years between two days: [(first day, last day)]"""
    out, at = [], datetime.date(first.year, 1 if first.month < 7 else 7, 1)
    while at <= last:
        nxt = datetime.date(at.year + (at.month > 6), 7 if at.month < 7 else 1, 1)
        out.append((at, nxt - datetime.timedelta(days=1)))
        at = nxt
    return out


def late(x) -> list:
    """By law 8 points above the rate the ECB had before the half-year began, between companies. By contract so much a day."""
    out = [Out("until", 'IF([paid]="",$asof,[paid])' if x.has("paid") else "$asof", "date", False), Out("late_days", "MAX(0,[until]-[due])", "days", False)]
    if x.has("daily"):
        sum_ = "[amount]*[late_days]*[daily]"
        return [*out, Out("interest", f"ROUND(MIN({sum_},[amount]*[cap]),2)" if x.has("cap") else f"ROUND({sum_},2)"), Out("together", "[amount]+[interest]")]
    if x.choice("party") == "private":
        return [*out, Out("interest", "ROUND([amount]*[late_days]*$late_private/365,2)"), Out("together", "[amount]+[interest]")]
    start, end = x.span("due", "paid")
    if start is None:
        return [*out, Out("interest", "0"), Out("together", "[amount]+[interest]")]
    parts, spans = [], halves(start + datetime.timedelta(days=1), end)
    for a, b in spans:
        name, before = f"ecb{a.year}{'a' if a.month < 7 else 'b'}", a - datetime.timedelta(days=1)
        x.put(name, "ecb", before.isoformat(), a, b)
        date = lambda d: f"DATE({d.year},{d.month},{d.day})"
        parts.append(f"MAX(0,MIN([until],{date(b)})-MAX([due],{date(before)}))*(${name}+$late_points)" if len(spans) > 1 else f"[late_days]*(${name}+$late_points)")
    return [*out, Out("interest", f"ROUND([amount]*({'+'.join(parts) or '0'})/365,2)"), Out("together", "[amount]+[interest]")]


def ages(x) -> list:
    days = 'IF([paid]="",MAX(0,$asof-[due]),0)' if x.has("paid") else "MAX(0,$asof-[due])"
    open_ = 'IF([paid]="",[amount],0)' if x.has("paid") else "[amount]"
    part = lambda a, b: f"IF(AND([age]>={a},[age]<={b}),{'[open]' if x.has('paid') else '[amount]'},0)"
    return [*([Out("open", open_)] if x.has("paid") else []), Out("age", days, "days", False), Out("age0", part(0, 0)), Out("age30", part(1, 30)), Out("age60", part(31, 60)), Out("age90", part(61, 90)),
            Out("older", f"IF([age]>90,{'[open]' if x.has('paid') else '[amount]'},0)")]


def currency(x) -> list:
    way = x.choice("direction")
    x.exchange("currency", "day")
    return [Out("fx", "", "rate", False, ("fx",)), Out("in_euro", "ROUND([amount]/[fx],2)") if way == "to" else Out("from_euro", "ROUND([amount]*[fx],2)", total=False)]


def dividend(x) -> list:
    if x.choice("system") == "new":
        return [Out("uin", "ROUND([payout]*$uin_new/(1-$uin_new),2)"), Out("iin", "ROUND([payout]*$iin_new,2)"), Out("net", "[payout]-[iin]"), Out("spent", "[payout]+[uin]")]
    return [Out("uin", "ROUND([payout]*$uin/(1-$uin),2)"), Out("spent", "[payout]+[uin]")]


# ── more ─────────────────────────────────────────────────────────────────────────────────────────
def wear(x) -> list:
    """The same amount every month, from the month after the start"""
    whole, life = "([cost_of]-[rest])" if x.has("rest") else "[cost_of]", "[years]*12"
    months = lambda y, m: f"MAX(0,MIN({life},({y}-YEAR([start]))*12+{m}-MONTH([start])))"
    so_far = lambda n: f"IF({n}>={life},{whole},[monthly]*{n})"
    before = months("YEAR($asof)-1", "12")
    return [Out("monthly", f"ROUND({whole}/({life}),2)"), Out("used_months", months("YEAR($asof)", "MONTH($asof)"), "days", False), Out("worn", so_far("[used_months]")), Out("worn_year", f"[worn]-{so_far(before)}"), Out("value", "[cost_of]-[worn]")]


def loan(x) -> list:
    return [Out("instalment", "ROUND(-PMT([yearly]/12,[term],[loan]),2)"), Out("repaid", "ROUND([instalment]*[term],2)"), Out("interest", "[repaid]-[loan]")]


def margin(x) -> list:
    if x.has("price"):
        return [Out("profit", "[price]-[cost_of]"), Out("markup_of", "IF([cost_of]=0,0,[profit]/[cost_of])", "percent", False), Out("margin_of", "IF([price]=0,0,[profit]/[price])", "percent", False)]
    x.want("markup")
    return [Out("price_of", "ROUND([cost_of]*(1+[markup]),2)"), Out("profit", "[price_of]-[cost_of]"), Out("margin_of", "IF([price_of]=0,0,[profit]/[price_of])", "percent", False)]


def compare(x) -> list:
    return [Out("off", "[now]-[plan]"), Out("change", "IF([plan]=0,0,[off]/ABS([plan]))", "percent", False), Out("done", "IF([plan]=0,0,[now]/[plan])", "percent", False)]


def share(x) -> list:
    return [Out("part", "[amount]/TOTAL([amount])", "percent")]


def split(x) -> list:
    """The parts give exactly the whole: every row gets what the sum down to it comes to, less what the rows above have"""
    return [Out("part", "[basis]/TOTAL([basis])", "percent"), Out("piece", "ROUND([whole]*SOFAR([basis])/TOTAL([basis]),2)-ROUND([whole]*(SOFAR([basis])-[basis])/TOTAL([basis]),2)")]


def trip(x) -> list:
    norm = x.pick("meals", {"yes": "[norm]*$trip_meals"}, "[norm]")
    return [Out("trip_days", "[last]-[first]+1", "days"), Out("allowance", f"ROUND([trip_days]*{norm},2)"), *([Out("spent", "[allowance]+[other]")] if x.has("other") else [])]


def fuel(x) -> list:
    return [Out("litres", "ROUND([km]*[per100]/100,2)", "rate"), Out("fuel_cost", "ROUND([litres]*[litre_price],2)")]


SIX = (Field("average", "money", r"vidēj\w*[^|]*(?:dien|izpeļ)|dienas vid|average (?:daily|pay)|средн\w*[^|]*(?:дн|зараб)"), Field("six", "money", r"6 ?mēn|sešu mēn|six months|6 months|6 мес|шест|izpeļņa|earnings|заработ"),
       Field("six_days", "number", r"(?:nostrād|worked|отработ)\w*.*(?:dien|days?|дн)|dien\w* .*(?:nostrād|6 mēn)"))
CALCS = {c.id: c for c in (
    Calc("salary", "pay", (Field("gross", "money", r"^(?!.*(?:neto|\bnet\b|нетто|uz rok|на руки)).*(?:bruto|gross|brutto|брутто|(?:mēneš|darba ?)alg|aprēķināt|\balga\b|salary|wage|оклад|зарплат|начислен|darba samaksa)", True), Field("worked", "number", r"nostrād|worked|отработ"),
                           Field("norm", "number", r"\bnorma\b|darba dien\w* mēn|working days|норма|рабоч\w* дн"), Field("bonus", "money", r"prēmij|piemaks|bonus|premium|преми|надбав|доплат"), *person(),
                           Field("deduct", "money", r"ietur|avans|deduct|advance|удерж|аванс")), salary, "month", r"(?:mēneš|pamat)?alg[uai]|salar|payroll|wages|зарплат"),
    Calc("upwards", "pay", (Field("want", "money", r"neto|\bnet\b|uz rok|izmaks|нетто|на руки", True), *person()), upwards, "month", r"net to gross|neto uz bruto|из нетто|neto|\bnet\b|uz rok|нетто"),
    Calc("hours", "pay", (Field("rate", "money", r"likme|stundas (?:likme|algas)|hourly|rate|ставк|€/h|eur/h", True), Field("hours", "number", r"stund|hours|\bh\b|час", True), Field("overtime", "number", r"virsstund|overtime|сверхуроч"),
                          Field("night", "number", r"nakt|night|ночн"), Field("holiday", "number", r"svētk|svētdien|holiday|празд"), yes("inside", usual="yes", fixed=True), Field("bonus", "money", r"prēmij|piemaks|bonus|преми|надбав|доплат"),
                          yes("tax", usual="yes", fixed=True), *person("tax")), hours, "month", r"stund|hour|tabel|timesheet|час"),
    Calc("vacation", "pay", (*SIX, Field("days", "number", r"atvaļ\w*.*dien|dien\w*.*atvaļ|vacation|holiday|leave|отпуск", True), yes("tax", fixed=True), *person("tax")), vacation, "month", r"atvaļ|vacation|leave|отпуск"),
    Calc("sick", "pay", (*SIX, Field("first", "date", r"slim\w*.*(?:no|sāk)|\bno\b|sāk|from|start|first|начал|с\b", True), Field("last", "date", r"līdz|beig|\bto\b|end|last|until|по\b|конец|оконч", True), yes("tax", fixed=True), *person("tax")), sick, "month",
         r"slim|darbnesp|sick|больнич"),
    Calc("unused", "pay", (Field("start", "date", r"pieņem|sāk|darbā no|hired|start|since|принят|начал", True), Field("used", "number", r"izmant|used|taken|использ"), Field("per_year", "number", r"gadā|per year|в год", False, "$vacation"),
                           Field("average", "money", r"vidēj|average|средн")), unused, "day", r"atvaļ\w* (?:atlik|uzkr)|unused|neizmant|остат\w* отпуск"),
    Calc("vat", "tax", (Field("amount", "money", MONEY_IN, True), Field("vat_rate", "percent", r"pvn|vat|likme|rate|ндс|ставк", False, "$vat"), Field("way", "pick", "", False, "add", (("add", ""), ("out", "")), fixed=True)), vat, "day", r"pvn|vat\b|ндс"),
    Calc("late", "tax", (Field("amount", "money", MONEY_IN + r"|parād|debt|долг", True), Field("due", "date", r"termiņ|apmaks\w* līdz|due|срок|оплатить до|jāsamaksā", True), Field("paid", "date", r"samaks|apmaksāts|paid|оплачен|дата оплаты"),
                         Field("party", "pick", "", False, "firm", (("firm", ""), ("private", "")), fixed=True), Field("daily", "percent", r"dienā|per day|в день"), Field("cap", "percent", r"maks|nepārsn|\bcap\b|макс", when="daily")), late, "day",
         r"kavēj|nokav|soda|late|interest|penalt|пен[ия]|просроч"),
    Calc("ages", "tax", (Field("amount", "money", MONEY_IN + r"|parād|debt|долг", True), Field("due", "date", r"termiņ|apmaks\w* līdz|due|срок|оплатить до|jāsamaksā", True), Field("paid", "date", r"samaks|apmaksāts|paid|оплачен|дата оплаты")), ages, "day", r"parād|debt|debitor|kreditor|долг|дебитор"),
    Calc("currency", "tax", (Field("amount", "money", MONEY_IN, True), Field("currency", "text", r"valūt|currency|валют", True), Field("day", "date", r"datum|date|дата", False, "$asof"), Field("direction", "pick", "", False, "to", (("to", ""), ("from", "")), fixed=True)), currency,
         "day", r"valūt|currency|kurs|валют"),
    Calc("dividend", "tax", (Field("payout", "money", r"dividend|izmaks|payout|summ|amount|дивиденд|сумм", True), Field("system", "pick", "", False, "old", (("old", ""), ("new", "")), fixed=True)), dividend, "day", r"dividend|дивиденд"),
    Calc("compare", "more", (Field("plan", "money", r"plān|plan|budžet|budget|iepriekš|previous|before|план|бюджет|прошл", True), Field("now", "money", r"fakt|actual|izpild|tagad|now|this|факт|текущ", True)), compare, "", r"budž|budget|plān|бюджет|план"),
    Calc("share", "more", (Field("amount", "money", MONEY_IN, True),), share),
    Calc("split", "more", (Field("basis", "number", r"m2|m²|platīb|area|skait|count|площад|колич", True), Field("whole", "money", "", True, fixed=True)), split),
    Calc("margin", "more", (Field("cost_of", "money", r"iepirk|pašizmaks|cost|purchase|закуп|себестоим", True), Field("price", "money", r"pārdoš|cena|price|sale|продаж|цена"), Field("markup", "percent", r"uzcen|markup|нацен")), margin, "", r"uzcen|markup|margin|cenrād|нацен"),
    Calc("wear", "more", (Field("cost_of", "money", r"iegād\w* vērt|sākotn|vērtīb|cost|value|стоимост", True), Field("start", "date", r"ekspluat|iegād\w* dat|datum|date|дата|ввод", True), Field("years", "number", r"gad|years|life|лет|срок", True),
                          Field("rest", "money", r"atlikus|likvid|residual|ликвид")), wear, "day", r"pamatlīdz|nolietoj|deprec|fixed asset|амортиз|основн"),
    Calc("loan", "more", (Field("loan", "money", r"aizdev|aizņēm|kredīt|loan|summ|amount|кредит|займ|сумм", True), Field("yearly", "percent", r"likme|procent|rate|interest|ставк|процент", True), Field("term", "number", r"mēneš|termiņ|months|term|месяц|срок", True)), loan, "",
         r"aizdev|aizņēm|kredīt|līzing|loan|leasing|кредит|лизинг"),
    Calc("trip", "more", (Field("first", "date", r"\bno\b|sāk|izbrauk|from|start|depart|начал|с\b", True), Field("last", "date", r"līdz|beig|atgrie|\bto\b|until|end|return|по\b|конец|возвращ", True), Field("norm", "money", r"norma|dienas nauda|per day|daily|суточн|норма", False, "$trip"),
                          yes("meals", r"ēdin|meals|питан"), Field("other", "money", r"viesnīc|biļet|cit[iu]|hotel|ticket|other|гостин|билет|друг")), trip, "day", r"komandēj|business trip|командиров"),
    Calc("fuel", "more", (Field("km", "number", r"\bkm\b|nobrauk|distance|mileage|пробег|км", True), Field("per100", "number", r"patēriņ|l/100|consumption|расход", True), Field("litre_price", "money", r"cena|price|цена", True)), fuel, "", r"degviel|fuel|ceļazīm|топлив|путев"),
    Calc("sum", "more", (), hint=r"totals? by|grouped|summas pa|по группам|по отделам"), Calc("own", "more", ()))}


def date(value) -> datetime.date:
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        raise UserError("This date is not clear. Write it like 31.12.2026.") from None


def off_days(first: datetime.date, last: datetime.date) -> list:
    return [d for y in range(first.year, last.year + 1) for d in rates.holidays(y)]


def finds(pattern: str, text: str) -> bool:
    return bool(pattern) and re.search(pattern, text, re.I) is not None
