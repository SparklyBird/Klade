"""Carries out a calculation: takes the columns of a table, puts real cells into the formulas, calculates them, and lays out the workbook."""
import datetime
import re
from contextvars import ContextVar
from typing import Optional

from ..convert.sheets import Box, Sheet, _wide, letter
from ..convert.values import CURRENCIES, EMPTY, pattern, shown
from ..render import measure
from ..util import UserError
from . import formula as fo
from . import rates
from .kinds import CALCS, Calc, Field, Out, date, finds, off_days
from .table import MOST
from .words import FIELDS, NOTES, OUTS, PICKS, RATES, SAY, said

NEW, TINT, WRONG, WRONG_INK = "1F5F8B", "F3F8FC", "FBE3E1", "8F1D14"
DIGITS = {"money": 2, "number": 0, "percent": 1, "days": 0, "rate": 2}


class Missing(UserError):
    """A column or a value is not chosen yet"""

    def __init__(self, fields: list):
        super().__init__("Choose the columns first.")
        self.fields = fields


def label(f: str, calc: str, lang: str) -> str:
    return said(FIELDS, f"{f}:{calc}" if f"{f}:{calc}" in FIELDS else f, lang)


def pick_label(f: Field, choice: str, lang: str) -> str:
    return said(PICKS, choice if f.kind == "yes" else f"{f.id} {choice}", lang)


def cells(rows: list) -> list:
    """Dates travel as {"d": "2026-12-31"}, because the state of a job is JSON"""
    return [[datetime.date.fromisoformat(v["d"]) if isinstance(v, dict) else v for v in r] for r in rows]


def plain(v) -> str:
    return "" if v is None else v.strftime("%d.%m.%Y") if isinstance(v, datetime.date) else f"{v:g}" if isinstance(v, (int, float)) else " ".join(str(v).split())


class Case:
    """One calculation on one table. The functions in kinds.py ask it which columns there are."""

    def __init__(self, state: dict, lang: str = "en"):
        self.data, self.lang = state["tables"][state["table"]], lang
        self.calc: Calc = CALCS[state["calc"]]
        self.rows, self.heads = cells(self.data["rows"][:MOST]), self.data["heads"]
        self.given, self.own_rates, self.own = state["fields"], state.get("rates", {}), state.get("own", [])
        self.keep = bool(state.get("keep"))                     # the totals of the document are still in it, so none are added
        self.by, self.day, self.asof = state.get("by"), state["day"], date(state["day"])
        self.fields = {f.id: f for f in self.calc.fields}
        self.notes, self.unclear, self.wrong, self.special, self.fx, self.fixed = [], {}, {}, {}, [], {}
        for f in self.calc.fields:
            got = self.given.get(f.id, {})
            if got.get("value") not in (None, ""):
                self.fixed[f.id] = self.typed(f, got["value"])
        for f in self.calc.fields:                              # numbers and dates that cannot be read stop their row
            if (c := self.col(f.id)) is not None and f.kind in ("money", "number", "percent", "date"):
                self._clean(f, c)

    # ── what there is ────────────────────────────────────────────────────────────────────────────
    def active(self, f: str) -> bool:
        field = self.fields.get(f)
        if field is None:
            return False
        if not field.when:
            return True
        return self.is_yes(field.when) if self.fields[field.when].kind == "yes" else self.has(field.when)

    def col(self, f: str) -> Optional[int]:
        c = self.given.get(f, {}).get("col")
        return c if isinstance(c, int) and 0 <= c < len(self.heads) and self.active(f) else None

    def has(self, f: str) -> bool:
        return self.active(f) and (self.col(f) is not None or bool(self.fixed.get(f)))

    def choice(self, f: str) -> str:
        return str((self.fixed.get(f) if self.active(f) else None) or self.fields[f].usual)

    def is_yes(self, f: str) -> bool:
        return self.choice(f) == "yes"

    def want(self, *ids: str):
        gone = [f for f in ids if not self.has(f)]
        if gone:
            raise Missing(gone)

    def typed(self, f: Field, value):
        """What the user wrote into a field"""
        if f.kind in ("yes", "pick", "text"):
            return str(value)
        if f.kind == "date":
            return date(value)
        try:
            n = float(value) if isinstance(value, (int, float)) else float(re.sub(r"[\s\u00a0€%]|EUR", "", str(value)).replace(",", "."))
        except ValueError:
            raise UserError(f"“{str(value)[:30]}” is no number.") from None
        if not abs(n) < 1e12:
            raise UserError("This number is too large.")
        return n / 100 if f.kind == "percent" else n

    def _clean(self, f: Field, c: int):
        values = [r[c] for r in self.rows]
        if f.kind == "percent" and self.data["cols"][c]["unit"] != "%" and any(isinstance(v, (int, float)) and v > 1 for v in values):          # 21 means 21%
            for r in self.rows:
                r[c] = r[c] / 100 if isinstance(r[c], (int, float)) else r[c]
            self.data = {**self.data, "cols": [{**k, "unit": "%", "digits": max(0, k["digits"])} if i == c else k for i, k in enumerate(self.data["cols"])]}
        for i, r in enumerate(self.rows):
            if isinstance(r[c], str) and r[c].strip().lower() in EMPTY:
                r[c] = None
            good = datetime.date if f.kind == "date" else (int, float)
            if r[c] is not None and not isinstance(r[c], good):
                self.wrong.setdefault(i, (c, "no_date" if f.kind == "date" else "no_number"))

    def _means(self, f: Field, c: int) -> dict:
        """{choice: [words of the column that stand for it]}"""
        out, seen = {}, set()
        for r in self.rows:
            text = plain(r[c])
            if not text or text.lower() in seen or '"' in text:
                continue
            seen.add(text.lower())
            hit = next((k for k, look in f.picks if look and finds(look, text)), None)
            if hit is None:
                other = "no" if f.kind == "yes" else f.usual
                self.unclear[f.id, text] = said(NOTES, "unclear", self.lang).format(x=text[:40], c=self.heads[c], y=pick_label(f, other, self.lang))
                hit = other
            out.setdefault(hit, []).append(r[c])
        return out

    def pick(self, f: str, parts: dict, other: str) -> str:
        """The part of a formula that depends on a choice, row by row or for all rows"""
        c = self.col(f)
        if c is None:
            return f"({parts.get(self.choice(f), other)})"
        means, out = self._means(self.fields[f], c), other
        for k, part in reversed(list(parts.items())):
            words = means.get(k, [])
            if words:
                tests = [f"[{f}]={v:g}" if isinstance(v, (int, float)) else f'[{f}]="{plain(v)}"' for v in words[:60]]
                out = f"IF({tests[0] if len(tests) == 1 else 'OR(' + ','.join(tests) + ')'},{part},{out})"
        return f"({out})"

    # ── what the calculations ask for besides ────────────────────────────────────────────────────
    def below(self, f: str, rate: str):
        c = self.col(f)
        if c is None or self.has("worked"):
            return
        least = self.rate(rate)
        n = sum(isinstance(r[c], (int, float)) and 0 < r[c] < least for r in self.rows)
        if n:
            self.notes.append(said(NOTES, "below", self.lang).format(n=n, x=f"{least:g}"))

    def span(self, start: str, end: str) -> tuple:
        a, b = self.col(start), self.col(end)
        first = [r[a] for r in self.rows if isinstance(r[a], datetime.date)] if a is not None else [self.fixed[start]] if self.fixed.get(start) else []
        last = [r[b] if b is not None and isinstance(r[b], datetime.date) else self.asof for r in self.rows]
        return (min(first), max(last)) if first and last and max(last) > min(first) else (None, None)

    def put(self, name: str, key: str, day: str, a, b):
        """A rate of another day than the one of the calculation"""
        self.special[name] = (key, day, said(SAY, "half", self.lang).format(a=a.strftime("%d.%m.%Y"), b=b.strftime("%d.%m.%Y")))

    def exchange(self, cur: str, day: str):
        c, d = self.col(cur), self.col(day)

        def code(v):
            text = plain(v).strip()
            return CURRENCIES.get(text.lower(), text.upper())[:3] if text else ""
        wanted = [(code(r[c]) if c is not None else code(self.fixed.get(cur)), (r[d] if d is not None else self.fixed.get(day, self.asof))) for r in self.rows]
        wanted = [(k, v.isoformat()) if re.fullmatch(r"[A-Z]{3}", k) and isinstance(v, datetime.date) else None for k, v in wanted]
        got = rates.money({w for w in wanted if w})
        self.fx = [got.get(w) if w else None for w in wanted]
        foreign = {w for w in wanted if w and w[0] != "EUR"}
        if foreign and not any(w in got for w in foreign):
            raise UserError("The exchange rates could not be loaded. Check the internet connection.")

    def rate(self, name: str):
        if name == "asof":
            return self.asof
        if name.startswith("v_"):
            return self.fixed[name[2:]]
        if name == "free_days":
            days = [r[c] for f in ("first", "last") if (c := self.col(f)) is not None for r in self.rows if isinstance(r[c], datetime.date) and 1990 < r[c].year < 2100] + [v for f in ("first", "last") if isinstance(v := self.fixed.get(f), datetime.date)]
            return [d for d in off_days(min(days), max(days)) if d.weekday() < 5] if days else off_days(self.asof, self.asof)
        key, day = self.special[name][:2] if name in self.special else (name, self.day)
        got = self.own_rates[name] if name in self.own_rates else rates.at(key, day)
        return got / 100 if rates.built_in()["rates"][key]["unit"] == "%" else got


# ── calculating ──────────────────────────────────────────────────────────────────────────────────
class Result:
    def __init__(self, case: Case):
        self.case, self.outs, self.nodes, self.values, self.names = case, [], {}, {}, {}
        lang = case.lang
        need = [f.id for f in case.calc.fields if f.need and case.active(f.id) and not case.has(f.id)]
        if need:
            raise Missing(need)
        outs = case.calc.make(case)
        self.ids = {o.id for o in outs}
        for o in outs:
            self._add(o, self._free_name(said(OUTS, o.id, lang)))
        self.mine = set()
        for i, own in enumerate(case.own):
            self.mine.add(f"own{i}")
            try:
                self._add(Out(f"own{i}", typed(own["formula"]), own.get("kind", "money"), own.get("kind", "money") == "money"), self._free_name(own["name"]), True)
            except fo.FormulaError as e:
                raise UserError(str(e)) from e
        self.used = list(dict.fromkeys(n for o in self.outs for n in fo.names(self.nodes[o.id], "rate"))) if self.outs else []
        self.rates = {n: case.rate(n) for n in self.used}
        self._run()

    def _free_name(self, name: str) -> str:
        taken, n, out = {h.lower() for h in [*self.case.heads, *self.names.values()]}, 1, name
        while out.lower() in taken:
            n += 1
            out = f"{name} ({n})"
        return out

    def _column(self, name: str, own: bool):
        case = self.case
        if not own:
            if name in self.nodes:
                return ("col", name)
            field = case.fields[name]
            c = case.col(name)
            if c is not None:
                return ("col", c)
            got = case.fixed.get(name) if case.active(name) else None
            if got:
                return ("rate", f"v_{name}")
            if isinstance(field.usual, str) and field.usual.startswith("$"):
                return ("rate", field.usual[1:])
            return fo.ZERO
        low = " ".join(name.lower().split())
        for c, h in enumerate(case.heads):
            if h.lower() == low:
                return ("col", c)
        for o in self.outs:
            if self.names[o.id].lower() == low:
                return ("col", o.id)
        raise fo.FormulaError(f"There is no column “{name}”.")

    def _add(self, o: Out, name: str, own: bool = False):
        if o.values:
            self.nodes[o.id] = fo.ZERO
        else:
            node = fo.parse(o.formula)
            node = fo.simple(fo.put(node, {n: self._column(n, own) for n in fo.names(node)}))
            if own and (zero := list(dict.fromkeys(_divisors(node)))) and not any(n[1] in fo.SUMS for n in zero if n[0] == "call"):
                tests = tuple(("op", "=", d, fo.ZERO) for d in zero)
                node = ("call", "IF", (tests[0] if len(tests) == 1 else ("call", "OR", tests), ("str", ""), node))
            self.nodes[o.id] = node
        self.outs.append(o)
        self.names[o.id] = name

    def _run(self):
        case, rows = self.case, self.case.rows
        needed = [c for f in case.calc.fields if f.need and (c := case.col(f.id)) is not None]
        dates = {c for f in case.calc.fields if f.need and f.kind == "date" and (c := case.col(f.id)) is not None}
        self.skip = set(case.wrong)
        for i, r in enumerate(rows):
            if i in self.skip or not needed:
                continue
            if r[needed[0]] is None:
                self.skip.add(i)
            elif late := [c for c in dates if r[c] is None]:
                case.wrong[i] = late[0], "no_date"
                self.skip.add(i)
        numbers = lambda name: self.values[name] if name in self.values else [r[name] for r in rows]
        for o in self.outs:
            node, out, sums = self.nodes[o.id], [None] * len(rows), {}
            self.values[o.id] = out
            if o.values:
                out[:] = [None if i in self.skip else v for i, v in enumerate(case.fx)]
                for i, v in enumerate(out):
                    if v is None and i not in self.skip:
                        case.wrong[i] = case.col("currency") if case.col("currency") is not None else needed[0] if needed else 0, "no_rate"
                        self.skip.add(i)
                continue

            def total(name, down, i):
                if name not in sums:
                    sums[name], run = [], 0.0
                    for v in numbers(name):
                        run += v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0
                        sums[name].append(run)
                return (sums[name][i] if down else sums[name][-1]) if sums[name] else 0.0
            needs = fo.names(node) if o.id in self.mine else []
            for c in needs:                                     # a dash is an empty cell, words are no amount
                if isinstance(c, int) and case.data["cols"][c]["kind"] == "number":
                    for r in rows:
                        r[c] = None if isinstance(r[c], str) and r[c].strip().lower() in EMPTY else r[c]
            for i, r in enumerate(rows):
                if i in self.skip or needs and all((self.values[c][i] if c in self.values else r[c]) in (None, "") for c in needs):
                    continue
                try:
                    v = fo.value(node, lambda n: self.values[n][i] if n in self.values else r[n], self.rates.__getitem__, lambda n, down, i=i: total(n, down, i))
                    out[i] = float(v) if isinstance(v, bool) else v
                except fo.FormulaError as e:
                    if o.id in self.mine and case.keep:         # words between the numbers of a report
                        continue
                    first = next((n for n in fo.names(node) if isinstance(n, int)), 0)
                    case.wrong[i] = first, "zero" if "zero" in str(e) else "wrong"
                    self.skip.add(i)
                    for done in self.values.values():
                        done[i] = None

    def total(self, name) -> float:
        return sum(v for v in self.values[name] if isinstance(v, (int, float)))


def _divisors(node) -> list:
    """What a formula divides by, as far as a column is in it"""
    parts = node[2] if node[0] == "call" else node[2:] if node[0] == "op" else node[1:] if node[0] == "neg" else ()
    return [*([node[3]] if node[:2] == ("op", "/") and fo.names(node[3]) else []), *(d for p in parts for d in _divisors(p))]


def typed(text: str) -> str:
    """A formula as people write it: a decimal comma, and ; between the arguments"""
    return re.sub(r"(?<=\d),(?=\d)", ".", str(text).replace("×", "*").replace("÷", "/").replace("−", "-").replace("·", "*")).replace(";", ",")


# ── the workbook ─────────────────────────────────────────────────────────────────────────────────
_WORN: ContextVar = ContextVar("look", default=None)        # the look of the workbook a calculation goes into


def _look():
    from ..helpers.base import LOOK
    return _WORN.get() or LOOK


def _box(v, kind: str, marks: str, digits: Optional[int] = None, unit: str = "", grouped: bool = True, **more) -> Box:
    look = _look()
    more = {"size": look.size, "ink": look.ink, "bottom": ("thin", "E3E7EB"), **more}
    if v is None or v == "":
        return Box(**more)
    if isinstance(v, datetime.date):
        return Box(v.strftime("%d.%m.%Y"), v, "dd.mm.yyyy", align="center", **more)
    if isinstance(v, (int, float)):
        unit, d = "%" if kind == "percent" else unit, DIGITS.get(kind, 2) if digits is None else digits
        if kind == "rate" and digits is None:
            d = max(2, min(6, len(f"{v:.6f}".rstrip("0").split(".")[1])))
        return Box(shown(v * 100 if unit == "%" else v, d, unit, grouped, marks), v, pattern(d, unit, grouped), align="right", **more)
    return Box(str(v), str(v), wrap=len(str(v)) > 40, **more)


def _head(text: str, right: bool, new: bool = False, center: bool = False) -> Box:
    look = _look()
    return Box(text, text, align="center" if center else "right" if right else "left", indent=2 if right else 0, wrap=True, fill=NEW if new and not _WORN.get() else look.header_fill, ink=look.header_ink, bold=True, size=look.header_size)


def _lay(sheet: Sheet, most: int):
    """Widths of the columns and heights of the rows. Only the longest words are measured, so a list with thousands of rows does not take long."""
    size = _look().size
    sheet.widths = []
    for c in range(len(sheet.rows[0])):
        texts = sorted({b.text for r in sheet.rows[1:] if (b := r[c]) is not None and b.cols == 1 and b.text}, key=len, reverse=True)[:6]
        head = sheet.rows[0][c]
        words = max((_wide(w, sheet.font, head.size, True) for w in head.text.split()), default=0) + (5 if sheet.filter else 2)
        whole = _wide(head.text, sheet.font, head.size, True) + (5 if sheet.filter else 2)
        need = max((_wide(t, sheet.font, size, True) for t in texts), default=0) + 3
        sheet.widths.append(max(9, min(max(need, min(whole, 17)), most), words))
    sheet.heights = []
    for k, row in enumerate(sheet.rows):
        lines = 1
        for c, b in enumerate(row):
            if b is not None and b.text and (room := sum(sheet.widths[c:c + b.cols])) < len(b.text) * 1.5:
                n = measure.lines(b.text, sheet.font, b.size, max(10, (room * 7 + 5) * 0.75 * 0.98 - 5 - 7 * b.indent - (12 if not k and sheet.filter else 0)), b.bold)
                b.wrap, lines = b.wrap or n > 1, max(lines, n)
        sheet.heights.append(max(24 if not k else 19, round(lines * size * 1.3 + 5)))


def _marks(lang: str) -> str:
    return "\u00a0," if lang in ("lv", "ru") else ",."


def quoted(name: str) -> str:
    return "'" + name.replace("'", "''") + "'"


def _rate_sheet(res: Result) -> tuple:
    """(the sheet, {name: its cell})"""
    case, lang = res.case, res.case.lang
    look, marks, at = _look(), _marks(lang), {}
    sheet = Sheet(said(SAY, "rates", lang), said(SAY, "rates", lang), look.font, gridlines=False, freeze=1)
    say = lambda k: said(SAY, k, lang)
    sheet.rows.append([_head(say("what"), False), _head(say("value"), True), _head(say("since"), False, center=True), _head(say("source"), False)])
    where = quoted(sheet.name)

    def row(name, text, value, kind="rate", unit="", since=None, source="", soft=False):
        sheet.rows.append([_box(text, "text", marks, bold=soft), _box(value, kind, marks, unit=unit, digits=None if kind != "percent" else max(0, min(4, len(f"{value * 100:.4f}".rstrip("0").split(".")[1])))), _box(since, "date", marks),
                           _box(source, "text", marks, ink="1F5FBF" if source.startswith("http") else look.ink)])
        if name:
            at[name] = f"{where}!$B${len(sheet.rows)}"
    if case.calc.period or "asof" in res.used:
        row("asof", say("month" if case.calc.period == "month" else "asof"), case.asof)
    if case.calc.period == "month":
        sheet.rows[-1][1].text, sheet.rows[-1][1].pattern = case.asof.strftime("%m.%Y"), "mm.yyyy"
    for n in res.used:
        if n in ("asof", "free_days"):
            continue
        v = res.rates[n]
        if n.startswith("v_"):
            f = case.fields[n[2:]]
            row(n, label(f.id, case.calc.id, lang), v, "percent" if f.kind == "percent" else "money" if f.kind == "money" else "rate", source=say("given"))
            continue
        key, day, text = case.special.get(n, (n, case.day, said(RATES, n, lang) if n in RATES else n))
        fact = rates.about([key], day, {key: case.own_rates[n]} if n in case.own_rates else None)[0]
        row(n, text, v, "percent" if fact["unit"] == "%" else "money" if fact["unit"] == "EUR" else "rate", unit="EUR" if fact["unit"] == "EUR" else "", since=date(fact["from"]) if fact["from"] and fact["how"] != "own" else None,
            source=say("own") if fact["how"] == "own" else fact["source"])
    for r in sheet.rows[1:]:
        r[1].align = "right"
    if case.fx:
        row("", said(OUTS, "fx", lang), None, source="https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/")
    if "free_days" in res.used:
        first = len(sheet.rows) + 1
        for d in res.rates["free_days"]:
            row("", say("free_days") if len(sheet.rows) + 1 == first else "", d)
            sheet.rows[-1][1].align = "right"
        at["free_days"] = f"{where}!$B${first}:$B${len(sheet.rows)}"
    sheet.rows += [[Box() for _ in range(4)], [Box(say("remark"), say("remark"), size=look.size - 1, ink="6B7280", cols=4, wrap=True), None, None, None]]
    _lay(sheet, 78)
    return sheet, at


def on_sheet(state: dict, lang: str, look, name: str) -> Sheet:
    """A table of a document with new columns, in the look of the workbook it goes into"""
    old = _WORN.set(look)
    try:
        sheet = sheets(Result(Case(state, lang)))[0]
    finally:
        _WORN.reset(old)
    sheet.name = sheet.title = name
    return sheet


def sheets(res: Result) -> list:
    case, lang = res.case, res.case.lang
    look, marks, rows = _look(), _marks(lang), case.rows
    rate_sheet, at = _rate_sheet(res) if res.used or case.fx else (None, {})
    n, wide = len(rows), len(case.heads)
    place = {**{c: c for c in range(wide)}, **{o.id: wide + i for i, o in enumerate(res.outs)}}
    name = said(SAY, "sheet", lang)
    sheet = Sheet(name, name, look.font, gridlines=False, freeze=1)
    cols = case.data["cols"]
    sheet.rows.append([*(_head(h, k["kind"] == "number", center=k["kind"] == "date") for h, k in zip(case.heads, cols)), *(_head(res.names[o.id], o.kind != "date", True, o.kind == "date") for o in res.outs)])
    ROW = "\0"                                                  # every formula is written once, and each row puts its number in
    column = lambda c, last: f"{letter(place[c])}$2:{letter(place[c])}{last}"
    texts = {o.id: "=" + fo.excel(res.nodes[o.id], lambda c: letter(place[c]) + ROW, at.__getitem__, lambda c, down: f"SUM({column(c, ROW if down else f'${n + 1}')})") for o in res.outs if not o.values}
    for i, r in enumerate(rows):
        out = [_box(v, k["kind"], marks, k["digits"], k["unit"], k["grouped"]) for v, k in zip(r, cols)]
        for o in res.outs:
            v = res.values[o.id][i]
            b = _box(v, o.kind, marks, fill=TINT)
            if v is not None and not o.values:
                b.formula = texts[o.id].replace(ROW, str(i + 2))
                b.value = (v - datetime.date(1899, 12, 30)).days if isinstance(v, datetime.date) else v
            out.append(b)
        if i in case.wrong:
            c, why = case.wrong[i]
            out[c].note, out[c].fill, out[c].ink = said(SAY, why, lang), WRONG, WRONG_INK
            if not out[c].text:
                out[c].text = "?"
        sheet.rows.append(out)
    for c in range(1, wide):                                    # words right behind a number need some room
        if cols[c]["kind"] not in ("number", "date") and cols[c - 1]["kind"] == "number":
            for r in sheet.rows:
                r[c].indent = 1
    sums = [c for f in case.calc.fields if f.kind == "money" and f.id not in ("rate", "average", "exempt", "price", "norm", "litre_price") and (c := case.col(f.id)) is not None]
    sums += [o.id for o in res.outs if o.total]
    if case.calc.id == "currency":
        sums = [c for c in sums if isinstance(c, str)]
    if n > 1 and sums and not case.keep:
        last = []
        for c in place:
            if c in sums:
                values = [v for v in ([r[c] for r in rows] if isinstance(c, int) else res.values[c]) if isinstance(v, (int, float))]
                k = next((o.kind for o in res.outs if o.id == c), "money")
                b = _box(sum(values), k, marks, cols[c]["digits"] if isinstance(c, int) else None, cols[c]["unit"] if isinstance(c, int) else "")
                b.formula = f"=SUM({letter(place[c])}2:{letter(place[c])}{n + 1})"
            else:
                b = _box(said(SAY, "total", lang) if place[c] == 0 else "", "text", marks)
            b.bold, b.top, b.bottom = True, ("thin", look.ink), ()
            last.append(b)
        sheet.rows.append(last)
    if n > 2:
        sheet.filter = 0, 0, n, len(place) - 1
    _lay(sheet, 38)
    out = [sheet]
    if case.by is not None and 0 <= case.by < wide:
        out.append(_groups(res, sums, place, name))
    if rate_sheet is not None:
        out.append(rate_sheet)
    return out


def _groups(res: Result, sums: list, place: dict, source: str) -> Sheet:
    """Sums by the values of a column, by month when it holds dates"""
    case, lang, by = res.case, res.case.lang, res.case.by
    look, marks, n = _look(), _marks(lang), len(case.rows)
    if not sums:                                                # without a calculation all columns with amounts count
        sums = [c for c, k in enumerate(case.data["cols"]) if k["kind"] == "number" and k["unit"] != "%" and not k.get("code") and c != by]
    dates, keys = case.data["cols"][by]["kind"] == "date", {}
    for i, r in enumerate(case.rows):
        v = r[by]
        k = (v.replace(day=1) if isinstance(v, datetime.date) else None) if dates else (plain(v) or None)
        keys.setdefault(k.lower() if isinstance(k, str) else k, (k, []))[1].append(i)
    if dates:
        keys = dict(sorted(((k, v) for k, v in keys.items() if k), key=lambda x: x[0])) | ({None: keys[None]} if None in keys else {})
    title = said(SAY, "by", lang).format(x=case.heads[by])
    sheet = Sheet(re.sub(r"[\[\]:*?/\\']", " ", title)[:31].strip(), title, look.font, gridlines=False, freeze=1)
    names = [case.heads[c] if isinstance(c, int) else res.names[c] for c in sums]
    sheet.rows.append([_head(case.heads[by], False), _head(said(SAY, "count", lang), True), *(_head(x, True, isinstance(c, str)) for x, c in zip(names, sums))])
    area = lambda c: f"{quoted(source)}!${letter(place[c])}$2:${letter(place[c])}${n + 1}"
    for j, (k, (text, hits)) in enumerate(keys.items(), 2):
        months = f'{area(by)},">="&A{j},{area(by)},"<"&EDATE(A{j},1)'
        key = '""' if k is None else f"A{j}"
        row = [Box(text.strftime("%m.%Y"), text, "mm.yyyy", size=look.size, ink=look.ink, bottom=("thin", "E3E7EB")) if dates and k else _box(text or said(SAY, "empty", lang), "text", marks), _box(len(hits), "number", marks)]
        row[1].formula = f"=COUNTIFS({months})" if dates and k else f"=COUNTIF({area(by)},{key})" if k is not None else f"=COUNTBLANK({area(by)})"
        for c in sums:
            values = [v for i in hits if isinstance(v := case.rows[i][c] if isinstance(c, int) else res.values[c][i], (int, float))]
            o = next((o for o in res.outs if o.id == c), None)
            b = _box(sum(values), o.kind if o else "money", marks, None if o else case.data["cols"][c]["digits"], "" if o else case.data["cols"][c]["unit"])
            b.formula = f"=SUMIFS({area(c)},{months})" if dates and k else f"=SUMIF({area(by)},{key},{area(c)})"
            row.append(b)
        sheet.rows.append(row)
    last = [_box(said(SAY, "total", lang), "text", marks)]
    for c in range(1, len(sheet.rows[0])):
        above = [r[c] for r in sheet.rows[1:]]
        b = _box(sum(x.value or 0 for x in above), "number", marks)
        o = next((o for o in res.outs if c > 1 and o.id == sums[c - 2]), None)
        if c > 1:
            b = _box(sum(x.value or 0 for x in above), o.kind if o else "money", marks, None if o else case.data["cols"][sums[c - 2]]["digits"], "" if o else case.data["cols"][sums[c - 2]]["unit"])
        b.formula = f"=SUM({letter(c)}2:{letter(c)}{len(sheet.rows)})"
        last.append(b)
    for b in last:
        b.bold, b.top, b.bottom = True, ("thin", look.ink), ()
    sheet.rows.append(last)
    if len(keys) > 2:
        sheet.filter = 0, 0, len(keys), len(last) - 1
    _lay(sheet, 44)
    return sheet
