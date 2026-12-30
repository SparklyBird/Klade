"""A payment file for the internet bank, from a list of salaries or of bills to pay. Klade finds the columns, checks every account and writes the file.
It never sends anything: the file is uploaded and signed in the bank by a person. No model takes part."""
import datetime
import hashlib
import json
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from ..calc import rates
from ..calc.table import data_of
from ..convert import workbook
from ..convert.suit import Read
from ..util import UserError, file_name
from . import firm, payfile
from .base import WORD, Col, Desk, Made, line, money, preview, table_sheet, totals
from .calc import month_of
from .talk import Do, Talk, count, named, rows_of
from .words import PAY

MOST = 2000                                     # payments in one file, more is not taken by every bank
FIND = {k: re.compile(v, re.I) for k, v in {
    "iban": r"iban|\bkont[as]\b|konta (?:nr|num)|norēķinu kont|account|сч[её]т(?!-)|р/с", "bic": r"\bbic\b|swift|bankas kods|бик",
    "name": r"saņēmēj|darbiniek|vārds|uzvārds|piegādātāj|nosaukum|klient|partner|beneficiar|payee|employee|supplier|\bname|получател|сотрудник|работник|фио|поставщик|имя|назван",
    "text": r"mērķ|maksājuma inform|detaļ|informācij|details|purpose|reference|descr|назначен|детал|основан",
    "number": r"rēķin\w* ?(?:nr|num)|dokument\w* ?(?:nr|num)|invoice|bill|numurs|number|^nr\.?$|^no\.?$|сч[её]т.?фактур|номер|№"}.items()}
AMOUNTS = [re.compile(x, re.I) for x in (r"izmaksai|izmaksāj|izmaksāt|to pay(?: out)?|jāmaksā|apmaksai|к выплате|к оплате", r"^neto\b|^net\b|neto alga|net (?:pay|salary)|на руки|нетто", r"atlikum|open|остаток", r"kopā|total|gross amount|итого|всего", r"summ|amount|сумм|eur")]
NEVER = re.compile(r"devēj|employer|работодат|bruto|gross (?:pay|salary|wage)|брутто|оклад|vsaoi|\biin\b|pvn|\bvat\b|ндс|nodokl|\btax|налог|social|bez pvn|without vat|без ндс|izmaksas\b|costs?\b|расход", re.I)       # an amount nobody is paid
WAGES = re.compile(r"\balg[aāu]|darbiniek|salar|payroll|wage|employee|зарплат|сотрудник|работник|оклад", re.I)
FIELDS = ("name", "iban", "bic", "amount", "text")


# ── the list ─────────────────────────────────────────────────────────────────────────────────────
def _is_account(v) -> bool:
    return isinstance(v, str) and bool(re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", payfile.account(v)))


def _columns(t: dict) -> dict:
    heads, rows, out = t["heads"], t["rows"], {}
    filled = lambda c: [r[c] for r in rows if r[c] not in (None, "")]
    ibans = [(sum(map(_is_account, v)) / len(v) if (v := filled(c)) else 0, bool(FIND["iban"].search(h)), -c) for c, h in enumerate(heads)]
    if ibans and max(ibans)[0] >= 0.4:
        out["iban"] = -max(ibans)[2]
    elif (c := next((c for c, h in enumerate(heads) if re.search(r"iban", h, re.I)), None)) is not None:
        out["iban"] = c
    numbers = [c for c, k in enumerate(t["cols"]) if k["kind"] == "number" and k["unit"] != "%" and not k.get("code") and c != out.get("iban") and not NEVER.search(heads[c])]
    for way in AMOUNTS:
        fits = [c for c in numbers if way.search(heads[c])]
        if fits:
            out["amount"] = fits[-1]
            break
    else:
        if len(numbers) == 1:
            out["amount"] = numbers[0]
    for k in ("bic", "text", "number", "name"):
        fits = [c for c, h in enumerate(heads) if c not in out.values() and FIND[k].search(h) and (k == "number" or t["cols"][c]["kind"] != "number")]
        if fits:
            out[k] = fits[0]
    if "name" not in out:
        words = [c for c, k in enumerate(t["cols"]) if c not in out.values() and k["kind"] == "text" and sum(isinstance(v, str) and bool(re.search(r"[^\W\d_]{2}", v)) for v in filled(c)) > len(rows) / 2]
        if words:
            out["name"] = words[0]
    return out


def _next_day(day: datetime.date) -> datetime.date:
    """This day, or the next one the banks work"""
    while day.weekday() > 4 or day in rates.holidays(day.year):
        day += datetime.timedelta(days=1)
    return day


def read(desk: Desk) -> dict:
    desk.say(0.1, "Reading the table")
    tables = []
    for path, ext, name in desk.files:
        for t in Read.of(desk.content(path, ext, name)).tables:
            d = data_of(t, line(t.title or name, 60), totals(t))
            if d and len(d["heads"]) > 1:
                tables.append(d)
    if not tables:
        raise UserError("There is no table in this file.")
    found = [_columns(t) for t in tables]
    at = max(range(len(tables)), key=lambda i: (2 * ("iban" in found[i]) + ("amount" in found[i]) + ("name" in found[i]), len(tables[i]["rows"])))
    words = " ".join([*(n for *_, n in desk.files), *tables[at]["heads"], desk.options.request])
    kind = "salary" if WAGES.search(words) else "bills"
    month = _month(words)
    say = PAY[desk.lang]
    return {"tables": tables[:12], "table": at if at < 12 else 0, "cols": found[at], "payer": firm.kept(), "day": _next_day(rates.today()).isoformat(), "kind": kind, "one": kind == "salary", "old": False,
            "text": say["wage"].format(month=month) if kind == "salary" else say["bill"], "edits": {}, "off": []}


def _month(words: str) -> str:
    """"Algas 2027-01.xlsx" and "Payments January 2027.xlsx" are January 2027. Otherwise it is this month from the 20th on, and the month that is over before that"""
    if found := month_of(words):
        return f"{found[5:7]}.{found[:4]}"
    today = rates.today()
    return (today if today.day >= 20 else today.replace(day=1) - datetime.timedelta(days=1)).strftime("%m.%Y")


# ── every payment, and what is wrong with it ─────────────────────────────────────────────────────
def _money(v):
    """(cents, whether something was rounded)"""
    if isinstance(v, str):
        v = re.sub(r"[\s\u00a0€]|EUR", "", v)
        if re.fullmatch(r"-?\d{1,3}[.,]\d{3}", v):              # 1,234 can be a thousand or a bit more than one
            return None, False
        if m := re.fullmatch(r"(-?\d{1,3}(?:([.,])\d{3})(?:\2\d{3})*)(?!\2)[.,](\d{1,2})", v):       # 1,234.56 and 1.234,56
            v = re.sub(r"[.,]", "", m[1]) + "." + m[3]
        v = v.replace(",", ".")
    try:
        d = Decimal(repr(v) if isinstance(v, float) else str(v))
    except InvalidOperation:
        return None, False
    if not d.is_finite():
        return None, False
    cents = d.quantize(Decimal("0.01"), ROUND_HALF_UP)
    return cents, abs(cents - d) > Decimal("0.0001")


def payments(state: dict) -> list:
    """[{"row", "name", "iban", "bic", "amount", "text", "ref", "off", "why": [what stops it], "note": [what to look at]}]"""
    t, cols, out = state["tables"][state["table"]], state["cols"], []
    for i, r in enumerate(t["rows"]):
        own = state["edits"].get(str(i), {})
        get = lambda k: own[k] if k in own else r[cols[k]] if k in cols else None      # noqa: B023
        words = lambda v: "" if v is None or isinstance(v, dict) else f"{v:g}" if isinstance(v, float) else line(v, 300)
        if not own and all(get(k) in (None, "") for k in ("iban", "amount")):
            continue                                            # a heading between the rows
        amount, rounded = _money(get("amount")) if get("amount") not in (None, "") else (None, False)
        iban, number = payfile.account(words(get("iban"))), words(get("number"))
        text = words(get("text")) or state["text"].replace("{nr}", number)
        p = {"row": i, "name": words(get("name")), "iban": iban, "bic": payfile.account(words(get("bic"))) or payfile.bank_of(iban)[1], "amount": amount, "text": line(text, 300), "ref": number, "off": i in state["off"], "why": [], "note": []}
        if bad := payfile.wrong_account(iban):
            p["why"].append({"none": "no_iban", "typo": "typo", "country": "country"}[bad])
        if amount is None:
            p["why"].append("no_amount")
        elif amount <= 0:
            p["why"].append("zero")
        if not payfile.clean(p["name"], 70):
            p["why"].append("no_name")
        if not payfile.clean(p["text"], 140):
            p["why"].append("no_text")
        if p["bic"] and not re.fullmatch(r"[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?", p["bic"]):
            p["why"].append("bic")
        if rounded:
            p["note"].append("rounded")
        if state["kind"] == "bills" and not number and "text" not in own and get("text") in (None, ""):
            p["note"].append("bare")
        if iban and iban == state["payer"]["iban"]:
            p["note"].append("self")
        out.append(p)
    same, holds = {}, {}
    for p in out:
        if p["iban"] and not p["off"]:
            same.setdefault((p["iban"], p["amount"], p["text"]), []).append(p)
            holds.setdefault(p["iban"], {}).setdefault(re.sub(r"\W+", "", p["name"].lower()), []).append(p)
    for some in same.values():
        for p in some[1:]:
            p["note"].append("twice")
    for names in holds.values():
        if len(names) > 1:                                      # copied one row too far
            for p in (p for some in names.values() for p in some):
                p["note"].append("shared")
    return out


def _wrong(state: dict) -> list:
    """What is missing about the payer: names of fields"""
    p = state["payer"]
    out = [] if payfile.clean(p["name"], 70) else ["name"]
    if payfile.wrong_account(p["iban"]):
        out.append("iban")
    if p["bic"] and not re.fullmatch(r"[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?", p["bic"]):
        out.append("bic")
    if state["day"] < rates.today().isoformat():
        out.append("day")
    return out


def build(desk: Desk, state: dict) -> Made:
    say, n, t = PAY[desk.lang], desk.cache.get("n", 0), state["tables"][state["table"]]
    lacking = [k for k in ("iban", "amount") if k not in state["cols"]]
    rows = [] if lacking and not state["edits"] else payments(state)
    good = [p for p in rows if not p["off"] and not p["why"]]
    wrong, whole = _wrong(state), sum((p["amount"] for p in good), Decimal(0))
    day = datetime.date.fromisoformat(state["day"])
    warnings = []
    if len(good) > MOST:
        warnings.append("There are more than 2000 payments. Many banks take only 2000 in one file.")
    if (day - rates.today()).days > 90:
        warnings.append("The day is more than 90 days ahead. Some banks do not take that.")
    if not state["payer"]["bic"] and "iban" not in wrong:
        warnings.append("Write the BIC of your own bank. Most banks in Latvia ask for it.")
    if day != _next_day(day) and "day" not in wrong:
        warnings.append("Banks do not work on this day.")
    view = {"tables": [x["name"] for x in state["tables"]], "table": state["table"], "heads": t["heads"], "cols": state["cols"], "payer": {**state["payer"], "bank": payfile.bank_of(state["payer"]["iban"])[0]}, "wrong": wrong, "lacking": lacking,
            "day": state["day"], "kind": state["kind"], "one": state["one"], "old": state["old"], "text": state["text"], "count": len(good), "stopped": sum(bool(p["why"]) and not p["off"] for p in rows), "look": sum(bool(p["note"]) and not p["off"] and not p["why"] for p in rows),
            "total": float(whole), "all": len(rows),
            "rows": [{**p, "amount": None if p["amount"] is None else float(p["amount"]), "bank": payfile.bank_of(p["iban"])[0] or (p["iban"][:2] if p["iban"] else ""), "sent": payfile.clean(p["name"], 70, state["payer"]["iban"][:2] == "LV" == p["iban"][:2])} for p in rows[:600]]}
    if not good or wrong:
        return Made(view, warnings=warnings)
    firm.keep(state["payer"])
    now = datetime.datetime.now()
    mark = hashlib.sha1(json.dumps([state["payer"], state["day"], [[p["iban"], str(p["amount"]), p["text"]] for p in good]]).encode()).hexdigest()[:6].upper()
    payfile.write(out := desk.folder / f"pay{n}.xml", state["payer"], good, day, now, f"KLADE-{now:%Y%m%d%H%M%S}-{mark}", state["kind"] == "salary", state["one"], state["old"])
    cols = [Col(say["name"], wide=36), Col(say["iban"]), Col(say["amount"], "money", total=True), Col(say["text"], wide=50), Col(say["state"], wide=50)]
    why = lambda p: "; ".join(say[k] for k in (*p["why"], *p["note"])) or ("" if not p["off"] else say["off"])
    made = [table_sheet(say["sheet"], cols, [[p["name"], _pretty(p["iban"]), float(p["amount"]), p["text"], "; ".join(say[k] for k in p["note"])] for p in good], total=say["total"])]
    if rest := [p for p in rows if p["off"] or p["why"]]:
        made.append(table_sheet(say["rest"], [Col(c.name, c.kind, c.wide) for c in cols], [[p["name"], _pretty(p["iban"]), None if p["amount"] is None else float(p["amount"]), p["text"], why(p)] for p in rest]))
    workbook.write(made, book := desk.folder / f"pay{n}.xlsx", say["sheet"])
    name = file_name(f"{say['file']} {state['day']} {money(float(whole), ' .').replace(' ', '')} EUR", "payments")
    return Made(view, out, f"{name}.xml", "xml", preview(made), extra={"xlsx": (book, f"{name}.xlsx")}, warnings=warnings)


def _pretty(iban: str) -> str:
    return " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))


# ── clicks ───────────────────────────────────────────────────────────────────────────────────────
def act(desk: Desk, state: dict, a: dict) -> dict:
    do, text = a["do"], line(a.get("text"), 300)
    t = state["tables"][state["table"]]
    if do == "payer" and a.get("field") in ("name", "iban", "bic", "city"):
        return {**state, "payer": firm.changed(state["payer"], a["field"], text)}
    if do == "table" and isinstance(a.get("n"), int) and 0 <= a["n"] < len(state["tables"]):
        return {**state, "table": a["n"], "cols": _columns(state["tables"][a["n"]]), "edits": {}, "off": []}
    if do == "column" and a.get("field") in ("name", "iban", "bic", "amount", "text", "number") and isinstance(a.get("column"), int) and -1 <= a["column"] < len(t["heads"]):
        cols = {k: c for k, c in state["cols"].items() if k != a["field"] and c != a["column"]}
        return {**state, "cols": {**cols, **({a["field"]: a["column"]} if a["column"] >= 0 else {})}}
    if do == "day":
        try:
            day = datetime.date.fromisoformat(text)
        except ValueError:
            raise UserError("This date is not clear. Write it like 31.12.2026.") from None
        return {**state, "day": day.isoformat()}
    if do == "kind" and text in ("salary", "bills"):
        say, old = PAY[desk.lang], state["text"]
        usual = {PAY[x]["bill"] for x in PAY} | {PAY[x]["wage"].split("{")[0] for x in PAY}
        if any(old == u or u and old.startswith(u) for u in usual):
            old = say["wage"].format(month=_month(t["name"])) if text == "salary" else say["bill"]
        return {**state, "kind": text, "one": text == "salary", "text": old}
    if do == "words":
        return {**state, "text": text[:140]}
    if do in ("one", "old"):
        return {**state, do: bool(a.get("off") is False)}
    i = a.get("row")
    if do == "switch" and isinstance(i, int) and 0 <= i < len(t["rows"]):
        return {**state, "off": [x for x in state["off"] if x != i] if i in state["off"] else sorted([*state["off"], i])}
    if do == "edit" and isinstance(i, int) and 0 <= i < len(t["rows"]) and a.get("field") in FIELDS:
        k = a["field"]
        value = payfile.account(text) if k in ("iban", "bic") else text
        if k == "amount" and value and _money(value)[0] is None:
            raise UserError("This is no number.")
        return {**state, "edits": {**state["edits"], str(i): {**state["edits"].get(str(i), {}), k: value}}}
    raise UserError("This is not possible here.")


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    some = payments(state) if {"iban", "amount"} <= set(state["cols"]) else []

    def switch(off):
        def run(s, a):
            hits = rows_of(told, a)
            for i in hits:
                if (some[i]["row"] in s["off"]) != off:
                    s = act(desk, s, {"do": "switch", "row": some[i]["row"]})
            return s, f"{'Left out' if off else 'In the file'}: {named(told, hits)}"
        return run

    def day(s, a):
        new = act(desk, s, {"do": "day", "text": str(a.get("day") or "")})
        return new, ".".join(reversed(new["day"].split("-")))

    def words(s, a):
        hits = rows_of(told, a) if str(a.get("rows") or "").strip().lower() not in ("", "all") else None
        text = line(a.get("text"), 140)
        if hits is None:
            return {**act(desk, s, {"do": "words", "text": text}), "cols": {k: c for k, c in s["cols"].items() if k != "text"}}, f"Text of all payments: {text}"
        for i in hits:
            s = act(desk, s, {"do": "edit", "row": some[i]["row"], "field": "text", "text": text})
        return s, f"{named(told, hits)}: {text}"

    def kind(s, a):
        return act(desk, s, {"do": "kind", "text": a.get("kind")}), "Salaries" if a.get("kind") == "salary" else "Bills"
    rows = lambda s: [{"text": told.rows[i], "date": "", "amounts": {"amount": float(p["amount"] or 0)}} for i, p in enumerate(some)]
    told = Talk("Payments for a bank file. Account numbers and amounts are changed by the user in the window, never by you.", [f"{p['name']} | {p['iban'][:4]}...{p['iban'][-4:]} | {p['amount']} EUR | {line(p['text'], 60)}{' | LEFT OUT' if p['off'] else ''}{' | NOT POSSIBLE' if p['why'] else ''}" for p in some],
                [Do("off", "leaves payments out", {"rows": WORD}, switch(True), '"rows":"2"'), Do("on", "takes payments in again", {"rows": WORD}, switch(False), '"rows":"2"'), Do("day", "the day the bank pays", {"day": WORD}, day, '"day":"2027-01-08"'),
                 Do("text", "the text the receivers see. rows: all, or some", {"rows": WORD, "text": WORD}, words, '"rows":"all","text":"Salary 01.2027"'), Do("kind", "salary or bills", {"kind": {"enum": ["salary", "bills"]}}, kind, '"kind":"salary"'),
                 count(rows, ["amount"], "EUR")])
    return told
