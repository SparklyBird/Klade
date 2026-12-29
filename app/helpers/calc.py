"""Calculations from the columns of a table: salaries, vacation and sick pay, VAT, late interest, exchange rates, depreciation and more. Klade finds the
columns by their names, calculates with the rates that are valid on the day, and writes everything as live formulas. No model takes part, and in the chat
the model only chooses the calculation and the columns."""
import datetime
import re
from pathlib import Path

from ..calc import rates, work
from ..calc.formula import FormulaError, parse
from ..calc.kinds import CALCS, date, finds
from ..calc.table import by_numbers, data_of
from ..calc.words import CALCS as NAMES
from ..calc.words import NOTES, RATES, SAY, said
from ..convert import workbook
from ..convert.suit import Read
from ..util import UserError, file_name
from .base import WORD, Desk, Made, line, preview, totals
from .talk import Do, Talk, count

MOST_TABLES, MOST_OWN = 12, 12
_MONTHS = (r"jan\w*|янв\w*", r"feb\w*|фев\w*", r"mar\w*|март\w*", r"apr\w*|апр\w*", r"ma[yi]\w*|ма[йя]", r"j[uū]n\w*|июн\w*", r"j[uū]l\w*|июл\w*", r"aug\w*|авг\w*", r"sep\w*|сен\w*", r"o[ck]t\w*|окт\w*", r"nov\w*|ноя\w*", r"de[cz]\w*|дек\w*")


# ── which column is what ────────────────────────────────────────────────────────────────────────
def _fits(f, k: dict, head: str) -> bool:
    if f.kind in ("money", "number"):
        return k["kind"] == "number" and k["unit"] != "%"
    if f.kind == "percent":
        return k["kind"] == "number"
    if f.kind == "date":
        return k["kind"] == "date"
    return k["kind"] != "date" and k["unit"] in ("", None) if f.kind in ("yes", "pick") else k["kind"] == "text"


def columns(calc: str, data: dict) -> dict:
    """{field: {"col": n}} as the names of the columns say. A column is used only once, and the longest name that fits comes first."""
    found = []
    for n, f in enumerate(CALCS[calc].fields):
        if f.find and not f.fixed:
            for c, (h, k) in enumerate(zip(data["heads"], data["cols"])):
                m = re.search(f.find, h, re.I)
                if m and _fits(f, k, h):
                    found.append((-len(m[0]) / max(len(h), 1) - (0.5 if f.need else 0), n, c, f.id))
    out, used = {}, set()
    for _, _, c, f in sorted(found):
        if f not in out and c not in used:
            out[f] = {"col": c}
            used.add(c)
    if calc == "currency" and "currency" not in out:            # USD, SEK, PLN: the values say it
        for c, k in enumerate(data["cols"]):
            words = [r[c] for r in data["rows"][:50] if isinstance(r[c], str)]
            if c not in used and words and all(re.fullmatch(r"[A-Z]{3}|[$€£]", w) for w in words):
                out["currency"] = {"col": c}
                break
    return out


def suggest(data: dict, name: str = "") -> str:
    """The calculation that fits the columns, or "" when none does"""
    said_, best = f"{name} {data['name']} {' '.join(data['heads'])}", (0.0, "")
    for c in CALCS.values():
        need = [f for f in c.fields if f.need]
        got = columns(c.id, data)
        if not need or any(f.id not in got for f in need):
            continue
        score = len(got) + (2 if c.hint and finds(rf"(?<!\w)(?:{c.hint})", said_) else 0) + 0.5 * len(need)
        if (len(need) > 1 or len(got) > 2 or c.hint and finds(rf"(?<!\w)(?:{c.hint})", said_)) and score > best[0]:
            best = (score, c.id)
    return best[1]


def month_of(text: str) -> str:
    """"Algas 2027-01.xlsx", "2027. gada janvāris" -> 2027-01-01"""
    if m := re.search(r"(?<!\d)(20[2-4]\d)[-._ /]?(0[1-9]|1[0-2])(?!\d)", text):
        return f"{m[1]}-{m[2]}-01"
    if m := re.search(r"(?<!\d)(0[1-9]|1[0-2])[-._ /](20[2-4]\d)(?!\d)", text):
        return f"{m[2]}-{m[1]}-01"
    year = re.search(r"(?<!\d)(20[2-4]\d)(?!\d)", text)
    for n, look in enumerate(_MONTHS, 1):
        if year and re.search(rf"(?<!\w)(?:{look})(?!\w)", text, re.I):
            return f"{year[1]}-{n:02d}-01"
    return ""


_EMPTY = re.compile(r"\b(?:please|calculate|compute|work out|the|a|an|for|of|in|on|with|from|rates?|this|table|file|taxes|pay|list|by law|"
                    r"procent\w*|percent\w*|процент\w*|atvaļin\w*|vacation|leave|отпуск\w*|days?|dien\w*|naud\w*|деньги|employees?|darbinie\w*|сотрудник\w*|invoices?|rēķin\w*|сч[её]т\w*|"
                    r"lūdzu|aprēķin\w*|izrēķin\w*|sarēķin\w*|par|no|ar|likm\w*|šo|šīs|tabul\w*|nodokļ\w*|gada?|gadā|"
                    r"пожалуйста|рассчита\w*|посчита\w*|вычисли\w*|за|по|из|на|в|с|ставк\w*|таблиц\w*|эту?|налог\w*|год[ау]?)\b|[.,!:;%]", re.I)
_ORDER = ("upwards", "unused", "vacation", "sick", "hours", "late", "vat", "ages", "currency", "dividend", "wear", "loan", "trip", "fuel", "margin", "compare", "sum", "salary")


_ASKS = {"upwards": r"net to gross|gross from net|(?:no )?neto uz bruto|(?:из )?нетто в брутто", "salary": rf"{CALCS['salary'].hint}|net pay|net\b|neto|нетто"}


def _asks(calc: str) -> str:
    return rf"(?<!\w)(?:{_ASKS.get(calc, CALCS[calc].hint)})"


def heard(wish: str) -> tuple:
    """(calculation, first day of the month, whether that was all) of a short wish like "calculate the salaries for January 2027", without the model"""
    wish = line(wish, 400)
    calc = next((k for k in _ORDER if finds(_asks(k), wish)), "")
    day, rest = month_of(wish), wish
    if calc:
        rest = re.sub(rf"{_asks(calc)}\w*", " ", rest, flags=re.I)
    if day:
        rest = re.sub(rf"(?<!\w)(?:{'|'.join(_MONTHS)})(?!\w)|\b20\d\d\b\.?|\b(?:0[1-9]|1[0-2])\b", " ", rest, flags=re.I)
    return calc, day, not _EMPTY.sub(" ", rest).strip()


def read(desk: Desk) -> dict:
    tables, words = [], []
    for i, (path, ext, name) in enumerate(desk.files):
        desk.say(0.5 * i / max(1, len(desk.files)), f"Reading {name}")
        content = desk.content(path, ext, name)
        words.append(name)
        words += [p.text for p in content.pieces[:6] if p.text]
        for t in Read.of(content).tables:
            got = data_of(t, t.title or t.section or Path(name).stem, totals(t))
            if got and len(got["heads"]) > 1:
                tables.append(got)
    if not tables:
        raise UserError("There is no table with columns in this file.")
    tables = sorted(tables, key=lambda t: -len(t["rows"]) * len(t["heads"]))[:MOST_TABLES]
    desk.say(0.6, "Checking the rates")
    rates.check()
    said_ = " ".join(words)[:2000]
    wish, month, all_ = heard(desk.options.request) if desk.options.request.strip() else ("", "", False)
    at = next((i for i, t in enumerate(tables) if (wish and len(columns(wish, t)) >= sum(f.need for f in CALCS[wish].fields)) or not wish and suggest(t, said_)), 0)
    calc = wish or suggest(tables[at], said_)
    state = {"tables": tables, "table": at, "calc": calc, "fields": {}, "day": rates.today().isoformat(), "rates": {}, "own": [], "by": None, "heard": all_}
    if calc:
        state["fields"] = columns(calc, tables[at])
        if CALCS[calc].period == "month":
            state["day"] = month or month_of(said_) or state["day"][:8] + "01"
        elif month:
            state["day"] = month
    return state


# ── the result ───────────────────────────────────────────────────────────────────────────────────
def _fields(case: work.Case) -> list:
    out, lang = [], case.lang
    for f in case.calc.fields:
        if f.when and not case.active(f.id):
            continue
        given = case.given.get(f.id, {})
        usual = ""
        if isinstance(f.usual, str) and f.usual.startswith("$"):
            v = case.asof if f.usual == "$asof" else case.rate(f.usual[1:])
            usual = v.strftime("%d.%m.%Y") if isinstance(v, datetime.date) else f"{v * 100:g}%" if f.kind == "percent" else f"{v:g}"
        value = given.get("value")
        out.append({"id": f.id, "label": work.label(f.id, case.calc.id, lang), "kind": f.kind, "need": f.need, "fixed": f.fixed, "col": case.col(f.id), "value": value if value is not None else "", "usual": usual,
                    "choice": case.choice(f.id) if f.kind in ("yes", "pick") else "", "picks": [[k, work.pick_label(f, k, lang)] for k, _ in f.picks],
                    "fits": [c for c, (h, k) in enumerate(zip(case.heads, case.data["cols"])) if _fits(f, k, h)]})
    return out


def _notes(case: work.Case, res: work.Result) -> list:
    lang, calc = case.lang, case.calc.id
    say = lambda k, **v: said(NOTES, k, lang).format(**v)
    out = [*case.notes, *case.unclear.values()]
    if case.wrong:
        out.append(say("skipped", n=len(case.wrong)))
    if case.data.get("cut"):
        out.append(say("cut", n=work.MOST))
    if "iin" in res.ids and "base" in res.ids:
        out.append(say("salary", iin=f"{case.rate('iin') * 100:g}".replace(".", "," if lang != "en" else ".")))
        if calc in ("vacation", "sick"):
            out.append(say("vacation"))
    if calc in ("sick", "currency") or calc == "late" and not case.has("daily") and case.choice("party") == "firm" or calc == "trip" and "trip" in res.used:
        out.append(say(calc))
    return out


def _rates(case: work.Case, res) -> list:
    out = []
    for n in res.used:
        if n in ("asof", "free_days") or n.startswith("v_"):
            continue
        key, day, text = case.special.get(n, (n, case.day, said(RATES, n, case.lang) if n in RATES else n))
        fact = rates.about([key], day, {key: case.own_rates[n]} if n in case.own_rates else None)[0]
        out.append({**fact, "key": n, "label": text})
    return out


def build(desk: Desk, state: dict) -> Made:
    lang, n = desk.lang, desk.cache.get("n", 0)
    checked = rates._kept()
    data = state["tables"][state["table"]]
    view = {"calcs": [{"id": c.id, "group": c.group, "name": said(NAMES, c.id, lang)[0], "about": said(NAMES, c.id, lang)[1]} for c in CALCS.values()], "calc": state["calc"], "best": suggest(data), "tables": [t["name"] for t in state["tables"]],
            "table": state["table"], "heads": data["heads"], "kinds": [k["kind"] for k in data["cols"]], "rows": len(data["rows"]), "day": state["day"], "period": "", "by": state["by"], "own": state["own"], "fields": [], "rates": [], "notes": [], "sums": [], "missing": [],
            "error": "", "names": list(data["heads"]), "at": checked.get("at", ""), "offline": not checked.get("at") or bool(checked.get("failed")), "heard": state.get("heard", False)}
    case = None
    try:
        case = work.Case({**state, "calc": state["calc"] or "own"}, lang)
        view |= {"period": case.calc.period, "fields": _fields(case)}
        res = work.Result(case)
        if not res.outs and case.by is None:
            raise work.Missing([])
        made = work.sheets(res)
    except work.Missing as e:
        view["missing"] = e.fields
    except (UserError, FormulaError) as e:
        view["error"] = str(e)
    else:
        view |= {"rates": _rates(case, res), "notes": _notes(case, res), "names": [*data["heads"], *res.names.values()], "count": len(case.rows) - len(res.skip), "wrong": len(case.wrong),
                 "sums": [{"label": res.names[o.id], "value": round(res.total(o.id), 2), "kind": o.kind} for o in res.outs if o.total and o.kind != "percent"]}
        workbook.write(made, out := desk.folder / f"calc{n}.xlsx", said(SAY, "sheet", lang))
        desk.cache["calc"] = [{"text": " | ".join(work.plain(v) for v in r if isinstance(v, str))[:200], "date": next((v.isoformat() for v in r if isinstance(v, datetime.date)), ""),
                               "amounts": {**{h: v for h, v in zip(case.heads, r) if isinstance(v, (int, float))}, **{res.names[o.id]: res.values[o.id][i] for o in res.outs if isinstance(res.values[o.id][i], (int, float))}}} for i, r in enumerate(case.rows)]
        stem = Path(desk.files[0][2]).stem if desk.files else said(SAY, "sheet", lang)
        return Made(view, out, f"{file_name(stem + ' ' + said(SAY, 'sheet', lang).lower(), 'calculation')}.xlsx", "xlsx", preview(made))
    empty = work.Case({**state, "calc": "own", "own": [], "by": None, "fields": {}}, lang)          # the table as it is, so people see what they choose from
    return Made(view, sheets=preview(work.sheets(work.Result(empty))))


# ── clicks ───────────────────────────────────────────────────────────────────────────────────────
def _choose(state: dict, calc: str) -> dict:
    if calc not in CALCS:
        raise UserError("This is not possible here.")
    data, old = state["tables"][state["table"]], {k: v for k, v in state["fields"].items() if v.get("value") not in (None, "")}
    known = {f.id for f in CALCS[calc].fields}
    new = {**state, "calc": calc, "fields": {**{k: v for k, v in old.items() if k in known}, **columns(calc, data)}, "rates": {}}
    if CALCS[calc].period == "month" and (not state["calc"] or CALCS[state["calc"]].period != "month"):
        new["day"] = (month_of(data["name"]) or state["day"][:8] + "01")
    elif CALCS[calc].period == "day" and state["calc"] and CALCS[state["calc"]].period == "month":
        new["day"] = rates.today().isoformat()
    if calc == "sum" and state["by"] is None:
        new["by"] = next((c for c, k in enumerate(data["cols"]) if k["kind"] == "text" and len({str(r[c]) for r in data["rows"]}) < len(data["rows"])), next((c for c, k in enumerate(data["cols"]) if k["kind"] == "date"), None))
    return new


def act(desk: Desk, state: dict, a: dict) -> dict:
    data, do = state["tables"][state["table"]], a["do"]
    if do == "calc":
        return _choose(state, str(a.get("text") or ""))
    if do == "table" and isinstance(a.get("n"), int) and 0 <= a["n"] < len(state["tables"]):
        new = {**state, "table": a["n"], "own": [], "by": None, "fields": {}}
        calc = suggest(state["tables"][a["n"]]) or state["calc"]
        return _choose(new, calc) if calc else new
    if do == "field" and state["calc"]:
        f = next((f for f in CALCS[state["calc"]].fields if f.id == a.get("field")), None)
        if f is None:
            raise UserError("This is not possible here.")
        c, value = a.get("column"), str(a.get("text") or "").strip()
        if isinstance(c, int) and 0 <= c < len(data["heads"]) and not f.fixed:
            fields = {k: v for k, v in state["fields"].items() if v.get("col") != c}          # one column, one meaning
            return {**state, "fields": {**fields, f.id: {"col": c}}}
        if value in (None, ""):
            return {**state, "fields": {k: v for k, v in state["fields"].items() if k != f.id}}
        if f.kind in ("yes", "pick") and value not in [k for k, _ in f.picks]:
            raise UserError("This is not possible here.")
        work.Case(state, desk.lang).typed(f, value)             # says what is wrong with it
        return {**state, "fields": {**state["fields"], f.id: {"value": value}}}
    if do == "day":
        day = date(a.get("text"))
        if not 2000 <= day.year < 2100:
            raise UserError("This date is not clear. Write it like 31.12.2026.")
        return {**state, "day": day.isoformat()}
    if do == "rate" and a.get("field"):
        key, value = str(a["field"]), str(a.get("text") or "").strip()
        if value in (None, ""):
            return {**state, "rates": {k: v for k, v in state["rates"].items() if k != key}}
        if key not in RATES and not re.fullmatch(r"ecb\d{4}[ab]", key):
            raise UserError("This is not possible here.")
        try:
            n = float(re.sub(r"[\s\u00a0€%]|EUR", "", str(value)).replace(",", "."))
        except ValueError:
            raise UserError(f"“{str(value)[:30]}” is no number.") from None
        if not 0 <= n < 1e9:
            raise UserError("A rate cannot be negative.")
        return {**state, "rates": {**state["rates"], key: n}}
    if do == "own":
        name, text = line(a.get("key"), 40).replace("[", "(").replace("]", ")"), line(a.get("text"), 400).lstrip("=").strip()
        if not text:
            raise UserError("Write a formula, for example [Price] * [Quantity].")
        one = {"name": name or said(SAY, "column", desk.lang).format(n=len(data["heads"]) + len(state["own"]) + 1), "formula": text, "kind": "percent" if a.get("kind") == "percent" else "money"}
        own = list(state["own"])
        if isinstance(a.get("n"), int) and 0 <= a["n"] < len(own):
            own[a["n"]] = one
        elif len(own) >= MOST_OWN:
            raise UserError("There are many own columns already. Take some away first.")
        else:
            own.append(one)
        new = {**state, "own": own}
        try:
            parse(work.typed(text))
            work.Result(work.Case({**new, "calc": state["calc"] or "own"}, desk.lang))
        except work.Missing:
            pass
        except FormulaError as e:
            raise UserError(str(e)) from e
        return new
    if do == "drop" and isinstance(a.get("n"), int) and 0 <= a["n"] < len(state["own"]):
        new = {**state, "own": [o for i, o in enumerate(state["own"]) if i != a["n"]]}
        try:
            work.Result(work.Case({**new, "calc": state["calc"] or "own"}, desk.lang))
        except work.Missing:
            pass
        return new
    if do == "by":
        c = a.get("column")
        return {**state, "by": c if isinstance(c, int) and 0 <= c < len(data["heads"]) else None}
    if do == "check":
        got = rates.check(force=True)
        if len(got["failed"]) == len(rates.SOURCES):
            raise UserError("The official sources could not be reached. Klade goes on with the rates it knows.")
        return {**state, "seen": state.get("seen", 0) + 1}
    raise UserError("This is not possible here.")


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    data = state["tables"][state["table"]]
    heads, calc = data["heads"], CALCS.get(state["calc"])
    ids = [f.id for f in calc.fields] if calc and calc.fields else sorted({f.id for c in CALCS.values() for f in c.fields})
    label = lambda s, f: work.label(f, s["calc"], desk.lang)
    try:                                                        # "5% more than the net salary": what Klade has calculated can be used too
        mine = list(work.Result(work.Case({**state, "calc": state["calc"] or "own"}, desk.lang)).names.values())
    except (work.Missing, UserError, FormulaError):
        mine = []

    def choose(s, a):
        return _choose(s, a["calc"]), said(NAMES, a["calc"], desk.lang)[0]

    def use(s, a):
        if a.get("column") not in heads:
            raise UserError("The table has no such column.")
        if not s["calc"]:
            raise UserError("Choose a calculation first.")
        return act(desk, s, {"do": "field", "field": a.get("field"), "column": heads.index(a["column"])}), f"{label(s, a['field'])}: {a['column']}"

    def fix(s, a):
        if not s["calc"]:
            raise UserError("Choose a calculation first.")
        value = str(a.get("value") or "").strip()
        f = next((f for f in CALCS[s["calc"]].fields if f.id == a.get("field")), None)
        if f is not None and f.kind in ("yes", "pick"):
            value = next((k for k, look in f.picks if value.lower() == k or look and finds(look, value)), value)
        return act(desk, s, {"do": "field", "field": a.get("field"), "text": value}), f"{label(s, a['field'])}: {value}"

    def day(s, a):
        text = str(a.get("day") or "")
        text = f"{text}-01" if re.fullmatch(r"\d{4}-\d\d", text) else text
        return act(desk, s, {"do": "day", "text": text}), ".".join(reversed(text.split("-")))

    def rate(s, a):
        return act(desk, s, {"do": "rate", "field": a.get("rate"), "text": a.get("value")}), f"{said(RATES, a['rate'], desk.lang)}: {a['value']}"

    def add(s, a):
        text = by_numbers(str(a.get("formula") or ""), [*heads, *mine])
        return act(desk, s, {"do": "own", "key": a.get("name"), "text": text, "kind": "percent" if a.get("show") == "percent" else "money"}), f"{line(a.get('name'), 40)} = {text}"

    def drop(s, a):
        n = next((i for i, o in enumerate(s["own"]) if o["name"].lower() == str(a.get("name")).lower()), None)
        if n is None:
            raise UserError("There is no such own column.")
        return act(desk, s, {"do": "drop", "n": n}), f"Taken away: {a['name']}"

    def by(s, a):
        if a.get("column") not in heads:
            raise UserError("The table has no such column.")
        return act(desk, s, {"do": "by", "column": heads.index(a["column"])}), f"Totals by {a['column']}"
    results = desk.cache.get("calc") or []
    names = list(dict.fromkeys(k for r in results[:200] for k in r["amounts"]))
    column = {"enum": heads}
    dos = [Do("calc", "chooses the calculation: " + "; ".join(f"{k} = {v[0][1].lower() if k != 'own' else 'only own columns'}" for k, v in NAMES.items()), {"calc": {"enum": list(CALCS)}}, choose, '"calc":"salary"'),
           Do("use", "takes a field of the calculation from a column of the table", {"field": {"enum": ids}, "column": column}, use, f'"field":"{ids[0]}","column":"{heads[0]}"'),
           Do("set", "gives a field the same value in all rows, like 21 for a percent, 2 for a number, yes or no", {"field": {"enum": ids}, "value": WORD}, fix, f'"field":"{ids[0]}","value":"21"'),
           Do("day", "the month or day the rates are taken of", {"day": WORD}, day, '"day":"2027-01"'),
           Do("rate", "uses another rate than the official one", {"rate": {"enum": list(RATES)}, "value": WORD}, rate, '"rate":"iin","value":"25.5"'),
           Do("add", "adds a column that Klade calculates from others. The formula names columns as c1, c2 and uses + - * / ( ) and ROUND, IF, MAX, MIN. show: percent for shares", {"name": WORD, "formula": WORD, "show": {"enum": ["amount", "percent"]}}, add,
              '"name":"Profit","formula":"c2 - c3","show":"amount"'),
           Do("by", "adds a sheet with totals for every value of a column", {"column": column}, by, f'"column":"{heads[0]}"')]
    if state["own"]:
        dos.append(Do("drop", "takes an own column away", {"name": {"enum": [o["name"] for o in state["own"]]}}, drop, f'"name":"{state["own"][0]["name"]}"'))
    if names:
        dos.append(count(lambda s: desk.cache.get("calc") or [], names[:40]))
    asks = "; ".join(f"{f.id} = {said(work.FIELDS, f.id, 'en')}" for f in calc.fields) if calc else ""
    more = f"COLUMNS {', '.join(f'c{i + 1} {h}' for i, h in enumerate(heads))}\n" + (f"CALCULATED BY THE PROGRAM, only for \"add\": {', '.join(f'c{len(heads) + i + 1} {h}' for i, h in enumerate(mine))}\n" if mine else "") + f"CALCULATION {calc.id if calc else 'none yet'}\n" + (f"FIELDS {asks}" if asks else "")
    return Talk("A table, and a calculation an accountant makes with its columns. The program calculates, never you.", [r["text"] for r in results[:400]], dos, more)
