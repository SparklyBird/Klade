"""Why the profit changed, and a draft of the management report. Klade calculates everything from the statements of the report: what each line
of the profit statement did to the result, margins, equity, liquidity. The model only puts that into words and looks into the notes for
reasons. A sentence of it that has a number Klade does not know, or says "rose" where it fell, is left out."""
import re
from pathlib import Path

from docx import Document as Docx
from docx.enum.text import WD_COLOR_INDEX

from ..check.rules import Check
from ..convert import workbook
from ..convert.suit import Read
from ..convert.values import shown
from ..convert.words import LATVIAN, RUSSIAN
from ..llm.base import LLMError
from ..summarize import finance
from ..summarize.verify import _years, held, pool_of
from ..util import UserError, file_name
from . import write
from .ask import _files, _look_up, answer
from .base import WORD, Col, Desk, Made, line, obj, table_sheet
from .own_words import own_words
from .reporting import PARTS, SAY
from .sober import Truth, sentences, sober
from .talk import Do, Talk, found, named

_CURRENT = re.compile(r"apgrozāmie līdzekļi kopā|(?:total )?current assets(?: total)?$|оборотн\w+ (?:активы|средства)[^|]{0,12}(?:итого|всего)?|umlaufvermögen", re.I)
_SHORT = re.compile(r"īstermiņa (?:kreditori|parādi|saistības)\s*(?:kopā)?|(?:total )?(?:current liabilities|creditors[^|]{0,40}within one year|short.term (?:liabilities|creditors))|краткосрочн\w+ (?:обязательства|кредиторы)|kurzfristige verbindlichkeiten", re.I)
_LONG = re.compile(r"ilgtermiņa (?:kreditori|parādi|saistības)|non.?current liabilities|long.term (?:liabilities|creditors)|more than one year|долгосрочн", re.I)
_DEBTS = re.compile(r"^kreditori kopā$|^(?:total )?(?:liabilities|creditors)(?: total)?$|^кредиторы (?:итого|всего)$", re.I)
_LOANS = re.compile(r"aizņēmum|\bloans?\b|borrowings|займ|кредиты банк|darlehen", re.I)
_DEBTORS = re.compile(r"pircēju un pasūtītāju parādi|trade (?:debtors|receivables)|покупател\w+[^|]{0,20}(?:долг|задолж)|(?:долг|задолж)\w+ покупател", re.I)
_COST = re.compile(r"izmaks|izdevum|nodok|maksājum|nolietoj|\bcosts?\b|expens|\btax\b|depreciation|расход|затрат|себестоим|налог|aufwand|steuer", re.I)
_MOST = 8                                           # lines of a table without statements

WHY = """You explain to the owner of a small company, in plain words, why the result changed.
Rules:
- You get NUMBERS that a program calculated, and passages of the report. Every number you write must be one of these, copied exactly. Never calculate.
- "text": 2 to 4 short sentences: first what happened to the profit, then the two or three things that did most. No headings, no lists, no praise and no general remarks.
- "quotes": up to 3 sentences of the PASSAGES, copied word for word, that give a reason for a change. Empty when the report gives none.
- Whether an amount grew or fell stands beside it. Costs that grew lower the result.
- Reply with ONE JSON object only."""

FLOW = """You edit a part of a management report.
Rules:
- Keep every number, name and year exactly as it is. Add no numbers and no facts.
- Formal, clear, complete sentences. Keep the language of the text.
- Reply with ONE JSON object only."""

QUESTIONS = {"about": "What does the company do, what is its main business?", "events": "Were there important events after the end of the financial year?", "future": "What does the company plan for the future?", "risks": "Which risks does the company face?"}


def _label(text: str) -> str:
    text = re.sub(r"\s+[a-zā-žа-я]\)\s.*$", "", finance._name(text).strip(" :"))
    return re.sub(r"^(?:\d+|[IVX]+)\.\s*", "", text)


class Numbers:
    """The statements of a report as this year and last year."""

    def __init__(self, read: Read):
        self.check = check = Check(read)
        self.marks, self.lang = read.marks if len(read.marks or "") == 2 and (read.marks[0].isspace() or read.marks[0] in ",.'’") else "\u00a0" + ((read.marks or "")[1:] or ","), "lv" if read.words is LATVIAN else "ru" if read.words is RUSSIAN else "en"
        tables = check.statements or [t for t in read.tables if sum(y is not None for y in check.years[id(t)]) >= 2]
        self.profit = next((t for t in tables if t.body and any(finance._SALES.search(t.label(r)) for r in range(min(3, len(t.body)))) and self.columns(t)), None)
        self.sides = [t for find in (check.ASSETS, check.FUNDS) for t in [next((t for t in tables if self.columns(t) and any(find.search(t.label(r)) for r in range(len(t.body)))), None)] if t is not None]
        first = self.profit or (self.sides[0] if self.sides else None)
        self.year, self.last = [check.years[id(first)][c] for c in self.columns(first)] if first else (None, None)
        c = self.columns(first)[0] if first else 0
        self.unit = (first.columns[c].unit or next((u for u in ("EUR", "USD", "GBP") if u in first.heads[c]), "") or next((u for u in ("EUR", "USD", "GBP", "€") if any(u in (x or "") for x in (*first.heads, first.title, first.section))), "")) if first else ""
        self.unit = self.unit or ("EUR" if first and self.lang == "lv" else "")

    def columns(self, t) -> list:
        """[this year, last year]"""
        cols = [c for c, y in enumerate(self.check.years[id(t)]) if y and t.columns[c].kind == "number"] if t is not None else []
        cols.sort(key=lambda c: -self.check.years[id(t)][c])
        return cols[:2] if len(cols) >= 2 else []

    def pair(self, t, r) -> tuple:
        a, b = (self.check.number(t, r, c) for c in self.columns(t))
        return (a or 0.0, b or 0.0) if a is not None or b is not None else (None, None)

    def row(self, tables, find, last=False):
        """(table, row) of a line"""
        for t in tables:
            if t is None:
                continue
            hits = [r for r in range(len(t.body)) if find.search(t.label(r)) and self.pair(t, r)[0] is not None]
            if hits:
                return t, hits[-1 if last else 0]
        return None

    def leaves(self, net: int) -> list:
        """[(row, now, before)]: what the result is made of. The report's own sums say it, otherwise all lines above that are no totals."""
        t, cols = self.profit, self.columns(self.profit)
        sales = next((r for r in range(net) if finance._SALES.search(t.label(r)) and self.pair(t, r)[0] is not None), None)

        def under(r, seen=()):
            parts = t.sums.get((r, cols[0])) or t.sums.get((r, cols[1]))
            if not parts or r in seen:
                return [r]
            return [x for a, b in parts for i in range(a, b + 1) if self.pair(t, i)[0] is not None for x in under(i, (*seen, r))]
        for rows in (under(net), [r for r in range(net) if r not in t.totals and self.pair(t, r)[0] is not None]):
            for sign in (lambda r: 1, lambda r: -1 if _COST.search(t.label(r)) else 1):
                made = [(r, sign(r) * self.pair(t, r)[0], sign(r) * self.pair(t, r)[1]) for r in dict.fromkeys(rows)]
                if len(made) > 1 and (sales is None or sales in [x[0] for x in made]) and all(abs(sum(x[k] for x in made) - self.pair(t, net)[k - 1]) <= 0.51 * len(made) for k in (1, 2)):
                    return made
        return []

    def money(self, v, unit=True) -> str:
        return shown(abs(v), 0 if float(v).is_integer() else 2, "", True, self.marks) + (f"\u00a0{self.unit}" if unit and self.unit else "")

    def percent(self, v, digits=1) -> str:
        return shown(abs(v), digits, "", True, self.marks) + ("%" if self.lang == "en" else "\u00a0%")


def _facts(n: Numbers) -> list:
    """[{"key", "name", "now", "before", "kind": money | percent | times, "quote"}]"""
    out, names = [], SAY[n.lang]["facts"]
    quote = lambda at: " | ".join(" ".join(c.text.split()) for c in at[0].body[at[1]] if c is not None and c.text)

    def add(key, at):
        if at is not None:
            now, before = n.pair(*at)
            out.append({"key": key, "name": names[key], "row": _label(at[0].label(at[1])), "now": now, "before": before, "kind": "money", "quote": quote(at)})
        return at

    def share(key, a, b, kind="percent"):
        x, y = (next((f for f in out if f["key"] == k), None) for k in (a, b))
        if x and y and y["now"] and y["before"]:
            k = 100 if kind == "percent" else 1
            out.append({"key": key, "name": names[key], "row": "", "now": round(k * x["now"] / y["now"], 1 if k == 100 else 2), "before": round(k * x["before"] / y["before"], 1 if k == 100 else 2), "kind": kind, "quote": ""})
    if n.profit is not None:
        for key, find, last in (("sales", finance._SALES, False), ("gross", finance._GROSS, False), ("net", finance._NET, True)):
            add(key, n.row([n.profit], find, last))
        if not any(f["key"] == "net" for f in out) and n.profit.totals:
            add("net", (n.profit, max(n.profit.totals)))
        share("grossm", "gross", "sales")
        share("netm", "net", "sales")
    sides = n.sides
    for key, find in (("assets", n.check.ASSETS), ("equity", finance._EQUITY), ("current", _CURRENT), ("short", _SHORT), ("cash", finance._CASH), ("loans", _LOANS), ("debtors", _DEBTORS)):
        at = n.row(sides, find, key in ("current", "short"))
        if key == "short" and at is None and n.row(sides, _LONG) is None:           # a small report does not split its creditors
            at = n.row(sides, _DEBTS, True)
        add(key, at)
    share("equityr", "equity", "assets")
    share("liquid", "current", "short", "times")
    return out


def _bridge(n: Numbers) -> list:
    """[{"name", "effect", "now", "before", "quote"}]: what every line did to the result, the strongest first"""
    if n.profit is None:
        return []
    at = n.row([n.profit], finance._NET, True) or (n.profit, max(n.profit.totals)) if n.profit.totals else None
    if at is None:
        return []
    t = n.profit
    out = [{"name": _label(t.label(r)), "effect": round(a - b, 2), "now": a, "before": b, "quote": " | ".join(" ".join(c.text.split()) for c in t.body[r] if c is not None and c.text)} for r, a, b in n.leaves(at[1])]
    return sorted((x for x in out if x["effect"]), key=lambda x: -abs(x["effect"]))


def _plain_table(read: Read) -> dict:
    """For a table that is no statement: the lines that moved most between its last two columns of numbers"""
    best = None
    for t in read.tables:
        cols = [c for c, x in enumerate(t.columns) if x.kind == "number" and not x.code and x.unit != "%"]
        if len(cols) >= 2 and len(t.body) >= 2 and (best is None or len(t.body) > len(best[0].body)):
            best = t, cols
    if best is None:
        raise UserError("Klade found no table with two years or two months to compare.")
    t, cols = best
    check = Check(read)
    years = {c: check.years[id(t)][c] for c in cols if check.years[id(t)][c]}
    now, before = sorted(years, key=lambda c: -years[c])[:2] if len(set(years.values())) >= 2 else (cols[-1], cols[-2])
    rows = [(t.label(r), check.number(t, r, now) or 0.0, check.number(t, r, before) or 0.0, " | ".join(" ".join(c.text.split()) for c in t.body[r] if c is not None and c.text)) for r in range(len(t.body)) if check.number(t, r, now) is not None or check.number(t, r, before) is not None]
    rows = [r for r in rows if r[0]]
    if not rows:
        raise UserError("Klade found no table with two years or two months to compare.")
    order = sorted(rows, key=lambda r: -abs(r[1] - r[2]))[:_MOST]
    return {"heads": [line(t.heads[now], 40), line(t.heads[before], 40)], "facts": [{"key": f"row{i}", "name": line(a, 80), "row": "", "now": x, "before": y, "kind": "money", "quote": q} for i, (a, x, y, q) in enumerate(order)]}


# ── words ────────────────────────────────────────────────────────────────────────────────────────
def _say(n: Numbers, facts: list, bridge: list) -> dict:
    """{part: sentences} without a model"""
    w, f, y, l = SAY[n.lang], {x["key"]: x for x in facts}, n.year, n.last
    m, p = n.money, n.percent
    way = lambda x, a, b: w[a] if x["now"] >= x["before"] else w[b]
    results, position, risks = [], [], []
    if x := f.get("sales"):
        name = x["row"] or x["name"]
        name = (name[:1].lower() if n.lang != "ru" else name[:1]) + name[1:]
        change = 100 * (x["now"] / x["before"] - 1) if x["before"] > 0 else None
        results.append(w["sales"].format(y=y, l=l, name=name, n=m(x["now"]), b=m(x["before"]), p=p(change), way=way(x, "more", "less")) if change is not None and 0.05 <= abs(change) < 1000 else w["sales_"].format(y=y, l=l, name=name, n=m(x["now"]), b=m(x["before"])))
        if change is not None and change <= -20:
            risks.append(w["risk_sales"].format(p=p(change)))
    if (x := f.get("gross")) and (r := f.get("grossm")) and x["now"] > 0 < x["before"]:
        results.append(w["gross"].format(l=l, n=m(x["now"]), b=m(x["before"]), r=p(r["now"]), s=p(r["before"])))
    if x := f.get("net"):
        a, b = x["now"], x["before"]
        results.append(w["won" if a >= 0 and b >= 0 else "lost" if a < 0 and b < 0 else "turned" if a >= 0 else "fell"].format(l=l, n=m(a), b=m(b)))
        if (r := f.get("netm")) and a > 0 < b:
            results.append(w["margin"].format(l=l, r=p(r["now"]), s=p(r["before"])))
        if bridge and round(a - b, 2):
            listed = lambda some: ", ".join(f"{x['name'][:1].lower() if n.lang != 'ru' else x['name'][:1]}{x['name'][1:]} ({m(x['effect'])})" for x in some[:3])
            least = 0.05 * abs(bridge[0]["effect"])             # trifles are no reason
            down, up = [x for x in bridge if x["effect"] <= -least], [x for x in bridge if x["effect"] >= least]
            results.append(w["because"].format(way=way(x, "up", "down"), d=m(a - b)))
            order = [("worse", down), ("better", up)] if a < b else [("better", up), ("worse", down)]
            results += [w[k].format(x=listed(some)) for k, some in order if some]
        if a < 0 and b < 0:
            risks.append(w["risk_loss"])
    if x := f.get("assets"):
        position.append(w["assets"].format(l=l, n=m(x["now"]), b=m(x["before"])))
    if x := f.get("equity"):
        if x["now"] < 0:
            position.append(w["minus"].format(n="\u2212" + m(x["now"])))
            risks.append(w["risk_minus"])
        elif r := f.get("equityr"):
            position.append(w["equity"].format(l=l, n=m(x["now"]), r=p(r["now"]), s=p(r["before"])))
    if x := f.get("liquid"):
        position.append(w["liquid"].format(l=l, r=shown(x["now"], 2, "", True, n.marks), s=shown(x["before"], 2, "", True, n.marks)))
        if x["now"] < 1:
            risks.append(w["risk_liquid"])
    if x := f.get("cash"):
        position.append(w["cash"].format(l=l, n=m(x["now"]), b=m(x["before"])))
    return {"results": " ".join(results), "position": " ".join(position), "risks": " ".join(risks)}


def _known(n: Numbers, facts: list, bridge: list) -> str:
    """Every number that may be said, as text"""
    out = [str(n.year or ""), str(n.last or "")]
    for x in [*facts, *bridge]:
        kind = x.get("kind", "money")
        for v in (x["now"], x["before"], x.get("effect", round(x["now"] - x["before"], 2))):
            out.append(n.money(v) if kind == "money" else shown(abs(v), 1 if kind == "percent" else 2, "", True, n.marks))
        if kind == "money" and x["before"]:
            change = abs(100 * (x["now"] / x["before"] - 1))
            out += [shown(change, 1, "", True, n.marks), shown(change, 0, "", True, n.marks)]
    return "\n".join(out)


def _told(n: Numbers, facts: list, bridge: list) -> str:
    """The numbers for the model"""
    lines = []
    for x in facts:
        show = n.money if x["kind"] == "money" else lambda v, k=x["kind"]: n.percent(v) if k == "percent" else shown(v, 2, "", True, n.marks)
        minus = lambda v: ("minus " if v < 0 else "") + show(v)
        change = f", change {'+' if x['now'] >= x['before'] else '-'}{n.money(x['now'] - x['before'])}" if x["kind"] == "money" else ""
        change += f" ({'+' if x['now'] >= x['before'] else '-'}{n.percent(100 * (x['now'] / x['before'] - 1))})" if x["kind"] == "money" and x["before"] > 0 < x["now"] else ""
        lines.append(f"{x['name']}: {n.year or 'now'} {minus(x['now'])}, {n.last or 'before'} {minus(x['before'])}{change}")
    if bridge:
        lines.append("WHAT CHANGED THE RESULT")                # in words: a minus beside the costs was read as "they fell"
        lines += [f"{x['name']}: this amount {'grew' if abs(x['now']) > abs(x['before']) else 'fell'} from {n.money(x['before'])} to {n.money(x['now'])}, that {'raised' if x['effect'] > 0 else 'lowered'} the result by {n.money(x['effect'])}" for x in bridge[:8]]
    return "\n".join(lines)


def _neat(text: str, n: Numbers, facts: list, bridge: list) -> str:
    """The amounts written like in the report: 12,345 becomes 12 345 beside a table that has it so"""
    known = {str(abs(int(v))): n.money(v, False) for x in [*facts, *bridge] if x.get("kind", "money") == "money" for v in (x["now"], x["before"], x.get("effect", x["now"] - x["before"])) if float(v).is_integer() and abs(v) >= 1000}
    return re.sub(r"(?<![\d.,])\d{1,3}(?:[ \u00a0\u202f.,]\d{3})+(?![\d]|[.,]\d)|(?<![\d.,])\d{4,}(?![\d]|[.,]\d)", lambda m: known.get(re.sub(r"\D", "", m[0]), m[0]), text)


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def _read(desk: Desk) -> tuple:
    """(Numbers, facts, bridge, heads) of the first file that has them"""
    if "numbers" in desk.cache:
        return desk.cache["numbers"]
    reads = [Read.of(desk.content(*f)) for f in desk.files]
    for read in reads:
        n = Numbers(read)
        facts = _facts(n) if n.year else []
        if len(facts) >= 3:
            desk.cache["numbers"] = n, facts, _bridge(n), [str(n.year), str(n.last)]
            return desk.cache["numbers"]
    read = max(reads, key=lambda r: sum(len(t.body) for t in r.tables))
    made, n = _plain_table(read), Numbers(read)
    n.year = n.last = None
    n.unit = ""
    desk.cache["numbers"] = n, made["facts"], [], made["heads"]
    return desk.cache["numbers"]


def _why(desk: Desk, llm, n: Numbers, facts: list, bridge: list) -> dict:
    f = _files(desk)
    names = " ".join(x["name"] for x in bridge[:5]) or " ".join(x["name"] for x in facts[:5])
    text = _look_up(f, llm, f"Why did these change: {names}", names)
    language = {"lv": "Latvian", "ru": "Russian"}.get(desk.lang, "English")
    data = llm.complete_json(WHY, f"NUMBERS\n{_told(n, facts, bridge)}\n\nPASSAGES\n{text}\n\nWrite in {language}.\n\nJSON shape: {{\"text\":\"...\",\"quotes\":[\"...\"]}}", 700, obj(text=WORD, quotes={"type": "array", "items": WORD, "maxItems": 3}))
    all_, known = sentences(str(data.get("text", ""))), _known(n, facts, bridge)
    said, true = (sober(" ".join(all_), known, facts, bridge, strict) for strict in (True, False))
    quotes = [q for q in (line(q, 500) for q in data.get("quotes", []) if isinstance(q, str)) if len(q.split()) > 3 and f.material.index.quote_found(q)]
    return {"text": _neat(" ".join(said)[:2000], n, facts, bridge), "places": [f.place(q) for q in dict.fromkeys(quotes)], "cut": len(true) < len(all_)}


def _because(n: Numbers, bridge: list, net, lang: str) -> str:
    """Why the result changed, in the language of the window and without a model"""
    if not net or not bridge or not round(net["now"] - net["before"], 2):
        return ""
    w, least, up = SAY[lang], 0.05 * abs(bridge[0]["effect"]), net["now"] >= net["before"]
    some = lambda sign: ", ".join(f"{x['name'][:1].lower()}{x['name'][1:]} ({n.money(x['effect'])})" for x in [x for x in bridge if sign * x["effect"] >= least][:3])
    order = [("better", 1), ("worse", -1)] if up else [("worse", -1), ("better", 1)]
    return " ".join([w["because"].format(way=w["up" if up else "down"], d=n.money(net["now"] - net["before"])), *(w[k].format(x=said) for k, sign in order if (said := some(sign)))])


def _from_report(p: dict, own: list, places: list, says: dict):
    text = " ".join(x for x in (*dict.fromkeys(own), says.get(p["id"], "")) if x)
    p.update(text=text, made=text, by="report", places=places)


def read(desk: Desk) -> dict:
    desk.say(0.2, "Reading the statements")
    n, facts, bridge, heads = _read(desk)
    w, says = SAY[n.lang], _say(n, facts, bridge) if n.year else {}
    net = next((x for x in facts if x["key"] == "net"), None)
    parts = []
    for k in PARTS if n.year else ():
        name = w["loss"] if k == "profit" and net and net["now"] < 0 else w[k]
        gap = w["open"].get("loss" if k == "profit" and net and net["now"] < 0 else k, "").format(n=n.money(net["now"]) if net else "")
        if k == "profit" and not net:
            continue
        text = " ".join(x for x in (says.get(k, ""), gap) if x)
        if text:
            parts.append({"id": k, "title": name, "text": text, "made": text, "by": "gap" if not says.get(k) else "klade", "places": [], "off": False})
    f = _files(desk)
    said = own_words(f.doc)
    for p in parts:                                             # what the report says itself needs not be written again
        if own := said.get(p["id"]):
            _from_report(p, own, [f.place(x) for x in own], says)
    state = {"parts": parts, "why": {"text": _because(n, bridge, net, desk.lang), "by": "klade", "places": [f.place(x) for x in said.get("why", [])], "cut": False}, "ai": False}
    llm = desk.model()
    if llm is None:
        return state
    desk.say(0.5, "Looking for the reasons")
    try:
        why = _why(desk, llm, n, facts, bridge)
        state["why"] = {**why, "text": why["text"] or state["why"]["text"], "by": "ai" if why["text"] else "klade", "places": why["places"] or state["why"]["places"]}
        for i, p in enumerate(parts):                           # the rules did not find it, but it can be there in other words
            if p["id"] in QUESTIONS and p["by"] != "report" and not desk.stopped():
                desk.say(0.6 + 0.05 * i, "Looking for the reasons")
                got = answer(f, llm, QUESTIONS[p["id"]], [])
                own = [x["quote"] for x in got["places"] if len(x["quote"].split()) > 4 and "|" not in x["quote"]]
                if own:
                    _from_report(p, own, got["places"], says)
    except LLMError as e:
        if desk.stopped():
            raise
        state["failed"] = [["", str(e)]]
    return {**state, "ai": True}


def _yellow(path: Path):
    """What the user has to write is marked, so nobody sends it like that."""
    doc = Docx(str(path))
    for p in doc.paragraphs:
        parts = re.split(r"(\[[^\[\]]{3,}\])", p.text)
        if len(parts) < 2 or p.style.name.startswith("Head"):
            continue
        for r in list(p.runs):
            r._r.getparent().remove(r._r)
        for i, text in enumerate(parts):
            if text:
                run = p.add_run(text)
                if i % 2:
                    run.font.highlight_color = WD_COLOR_INDEX.YELLOW
    doc.save(str(path))


def build(desk: Desk, state: dict) -> Made:
    n, facts, bridge, heads = _read(desk)
    w, f, v = SAY[n.lang], _files(desk), desk.cache.get("n", 0)
    own = SAY[desk.lang]
    if "places" not in desk.cache:
        desk.cache["places"] = [f.place(x["quote"]) if x["quote"] else None for x in [*facts, *bridge]]
    places = desk.cache["places"]
    show = {"money": lambda x: ("\u2212" if x < 0 else "") + n.money(x, False), "percent": lambda x: ("\u2212" if x < 0 else "") + n.percent(x), "times": lambda x: shown(x, 2, "", True, n.marks)}
    named_ = lambda x: own["facts"].get(x["key"], x["name"])
    rows = [{**{k: x[k] for k in ("key", "now", "before", "kind")}, "name": named_(x), "row": x["row"], "shown": [show[x["kind"]](x["now"]), show[x["kind"]](x["before"])], "change": _change(n, x), "up": x["now"] > x["before"], "place": places[i]} for i, x in enumerate(facts)]
    steps = [{"name": x["name"], "effect": x["effect"], "shown": ("+" if x["effect"] > 0 else "\u2212") + n.money(x["effect"], False), "place": places[len(facts) + i]} for i, x in enumerate(bridge)]
    out, used = None, [p for p in state["parts"] if not p["off"]]
    stem = file_name(Path(desk.files[0][2]).stem, "report")
    if used:
        blocks = [b for p in used for b in ({"kind": "heading", "text": p["title"]}, *({"kind": "text", "text": x} for x in p["text"].split("\n") if x.strip()))]
        write._word({"title": w["title"], "subtitle": w["year"].format(y=n.year), "blocks": blocks}, out := desk.folder / f"explained{v}.docx")
        _yellow(out)
    table = [[named_(x), x["now"], x["before"], round(x["now"] - x["before"], 2) if x["kind"] == "money" else None, round(100 * (x["now"] / x["before"] - 1), 1) if x["kind"] == "money" and x["before"] > 0 and x["now"] >= 0 else None] for x in facts]
    formulas = {(i, 3): f"=B{i + 2}-C{i + 2}" for i, x in enumerate(facts) if x["kind"] == "money"} | {(i, 4): f"=ROUND((B{i + 2}/C{i + 2}-1)*100,1)" for i, r in enumerate(table) if r[4] is not None}
    made = [table_sheet(own["sheet"], [Col(own["name"], wide=44), Col(heads[0], "money"), Col(heads[1], "money"), Col(own["diff"], "money"), Col(own["percent"], "money")], table, formulas=formulas)]
    if steps:
        made.append(table_sheet(own["bridge"][:31], [Col(own["name"], wide=44), Col(heads[0], "money"), Col(heads[1], "money"), Col(own["effect"], "money", total=True)], [[x["name"], x["now"], x["before"], x["effect"]] for x in bridge], total=own["diff"], formulas={(i, 3): f"=B{i + 2}-C{i + 2}" for i in range(len(bridge))}))
    workbook.write(made, book := desk.folder / f"numbers{v}.xlsx", own["sheet"])
    net = next((x for x in facts if x["key"] == "net"), None)
    view = {"heads": heads, "unit": n.unit, "facts": rows, "bridge": steps, "result": net and {"now": net["now"], "before": net["before"], "shown": n.money(net["now"] - net["before"])}, "why": state["why"], "parts": [{**p, "n": i, "gaps": re.findall(r"\[[^\[\]]{3,}\]", p["text"])} for i, p in enumerate(state["parts"])],
            "gaps": sum(len(re.findall(r"\[[^\[\]]{3,}\]", p["text"])) for p in used), "ai": state["ai"], "pages": f.pdf is not None, "leaves": len(f.pages.sizes) if f.pages else 0}
    warnings = ["The AI wrote a sentence that does not fit the numbers, so it is left out."] if state["why"].get("cut") else []
    if out is None:
        return Made(view, book, f"{stem} - {own['sheet'].lower()}.xlsx", "xlsx", pdf=f.pdf, warnings=warnings)
    return Made(view, out, f"{w['title']} {n.year}.docx", "docx", pdf=f.pdf, extra={"xlsx": (book, f"{stem} - {own['sheet'].lower()}.xlsx")}, warnings=warnings)


def _change(n: Numbers, x: dict) -> str:
    if x["kind"] != "money":
        return ""
    if x["before"] > 0 and x["now"] >= 0 and x["now"] / x["before"] <= 10:
        p = 100 * (x["now"] / x["before"] - 1)
        return ("+" if p > 0 else "\u2212" if p < 0 else "") + n.percent(p)
    return ("+" if x["now"] > x["before"] else "\u2212") + n.money(x["now"] - x["before"], False)


def _flow(desk: Desk, text: str, wish: str) -> str:
    n = _read(desk)[0]
    llm = desk.need_model("lv" if n.lang == "lv" else "")
    desk.say(0.4, "Writing")
    got = llm.complete_json(FLOW, f"TEXT\n{text}\n\nWISH: {wish or 'Make it read well, as one text.'}\n\nJSON shape: {{\"text\":\"...\"}}", 300 + len(text), obj(text=WORD))
    new = "\n".join(line(x) for x in str(got.get("text", "")).split("\n") if x.strip())[:6000]
    digits = lambda t: sorted(re.findall(r"\d+", re.sub(r"(?<=\d)[ \u00a0\u202f](?=\d{3}(?!\d))", "", t)))
    if not new or set(digits(new)) - set(digits(text)) - set(digits(wish)):
        raise UserError("The AI changed a number in this text, so nothing was changed.")
    truth = Truth(*_read(desk)[1:3])
    if any(truth.check(x)[1] for x in sentences(new)) and not any(truth.check(x)[1] for x in sentences(text)):
        raise UserError("The AI turned a change around in this text, so nothing was changed.")
    for gap in re.findall(r"\[[^\[\]]{3,}\]", text):            # what is still to be written stays visible
        if gap not in new:
            new += f" {gap}"
    return new


def act(desk: Desk, state: dict, a: dict) -> dict:
    parts, i = [dict(p) for p in state["parts"]], a.get("n")
    if not isinstance(i, int) or not 0 <= i < len(parts):
        raise UserError("This is not possible here.")
    p = parts[i]
    if a["do"] == "text" and str(a.get("text", "")).strip():
        p.update(text="\n".join(line(x, 6000) for x in str(a["text"]).split("\n") if x.strip())[:12000], by="user", off=False)
    elif a["do"] == "off":
        p["off"] = not p["off"]
    elif a["do"] == "back":
        p.update(text=p["made"], by="klade", off=False)
    elif a["do"] == "flow":
        p.update(text=_flow(desk, p["text"], line(a.get("text"), 400)), by="ai", off=False)
    else:
        raise UserError("This is not possible here.")
    return {**state, "parts": parts}


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    n, facts, bridge, _ = _read(desk)
    known = _known(n, facts, bridge)

    def part(state, a) -> int:
        hits = found([p["title"] for p in state["parts"]], a.get("rows"))
        if len(hits) != 1:
            raise UserError("Say which part of the report is meant.")
        return hits[0]

    def words(state, a):
        i, text = part(state, a), str(a.get("text", "")).strip()
        old = state["parts"][i]["text"]
        if a.get("how") == "add":
            text = " ".join((re.sub(r"\[[^\[\]]{3,}\]", "", old).strip(), text)).strip()
        return act(desk, state, {"do": "text", "n": i, "text": text}), f"Written: {state['parts'][i]['title']}"

    def flow(state, a):
        i = part(state, a)
        return act(desk, state, {"do": "flow", "n": i, "text": a.get("wish", "")}), f"Written anew: {state['parts'][i]['title']}"

    def switch(state, a):
        i = part(state, a)
        p = state["parts"][i]
        return {**state, "parts": [{**x, "off": a.get("to") == "out"} if k == i else x for k, x in enumerate(state["parts"])]}, f"{'Left out' if a.get('to') == 'out' else 'In the report'}: {p['title']}"

    def says(state, a):
        good = sober(str(a.get("text", "")), known, facts, bridge)
        if not good:
            raise UserError("The answer of the AI does not fit the numbers, so it is left out.")
        says.answer = {"answer": " ".join(good), "places": []}
        return state, ""
    says.answer = None
    dos = [Do("say", "answers a question about these numbers in one to three sentences. Copy numbers exactly, never calculate", {"text": WORD}, says, '"text":"..."')]
    if state["parts"]:
        dos += [Do("text", 'writes what the user says into a part of the report, "add" keeps what is there', {"rows": WORD, "how": {"enum": ["add", "instead"]}, "text": WORD}, words, f'"rows":"{state["parts"][0]["title"]}","how":"add","text":"..."'),
                Do("flow", "words a part anew, for example shorter or more formal", {"rows": WORD, "wish": WORD}, flow, f'"rows":"{state["parts"][0]["title"]}","wish":"shorter"'), Do("part", "takes a part out of the report or in again", {"rows": WORD, "to": {"enum": ["out", "in"]}}, switch, f'"rows":"{state["parts"][-1]["title"]}","to":"out"')]
    return Talk("A draft of a management report, made from the numbers of an annual report." if state["parts"] else "Two columns of a table compared.", [f"{p['title']} | {line(p['text'], 120)}{' | LEFT OUT' if p['off'] else ''}" for p in state["parts"]], dos, f"NUMBERS\n{_told(n, facts, bridge)}")
