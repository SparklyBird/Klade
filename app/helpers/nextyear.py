"""Next year's report from this year's Word file. The years move on by one, the amounts of this year move into the column of last year,
and their old places are empty. No model takes part. What cannot be known, like an amount in a sentence, is emptied and listed."""
import copy
import re
from pathlib import Path

from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from ..check.compare import _main_year
from ..check.edit import _SPACE, _pieces, _spaces, _text
from ..check.rules import _AMOUNT, Check
from ..convert.suit import Read
from ..convert.values import read as read_number
from ..check.notes import Pages
from ..convert.values import shown as show_number
from ..util import UserError, file_name
from .base import WORD, Desk, Made, line
from .talk import Do, Talk, rows_of
from .language import Doc, _changes, shown

GAP = "____"
_YEAR = re.compile(r"(?<![\d\u00a0])(?<!\d )(20\d\d)(?!\d|[ \u00a0]\d{3}(?!\d)|[ \u00a0]?(?:EUR|€|eiro|USD|евро))")
_IN_CELL = re.compile(r"(?<!\d)(20\d\d)(?!\d)")                  # "2025 EUR" is the name of a column there, not an amount
_NOW = re.compile(r"pārskata (?:periods|gads)|current (?:period|year)|reporting (?:period|year)|отч[её]тн\w+ (?:период|год)", re.I)
_BEFORE = re.compile(r"iepriekšēj\w* (?:periods|gads)|(?:previous|prior|last) (?:period|year)|(?:предыдущ|прошл)\w* (?:период|год)", re.I)
_CHANGE = re.compile(r"izmaiņ|change|difference|starpība|изменен|разниц", re.I)
_DASH = re.compile(r"[-\u2013\u2014\u2212]?")


def _key(head: str) -> str:
    """"Atlikums 31.12.2025 EUR" and "Atlikums 31.12.2024 EUR" are the same column of two years."""
    return " ".join(re.sub(r"[\d./-]+", " ", _BEFORE.sub(" ", _NOW.sub(" ", head.lower()))).split())


def _partners(heads: list, now: list, before: list) -> tuple:
    """({column of this year: the one of last year}, [columns of last year without one])"""
    out, left = {}, list(before)
    for same in (lambda a, b: a == b, lambda a, b: a <= b or b <= a):
        for c in now:
            d = next((d for d in left if c not in out and same(set(_key(heads[c]).split()), set(_key(heads[d]).split()))), None)
            if d is not None:
                out[c] = d
                left.remove(d)
    return out, left


class Plan:
    """What has to happen in every table. Read from the file each time, so the state only holds what the user chose."""

    def __init__(self, read: Read, year: int = 0):
        self.read, self.check = read, Check(read)
        self.year = year or _main_year(self.check) or 0
        if not self.year:
            raise UserError("No year was found in this report.")
        self.tables = [self._table(t) for t in self.check.tables]

    def _table(self, t) -> dict:
        """{"moves": [((r, c) of this year, (r, c) of last year)], "clear": [(r, c)]}"""
        heads, years, y = t.heads, list(self.check.years[id(t)]), self.year
        if not any(years):
            years = [y if _NOW.search(h) else y - 1 if _BEFORE.search(h) else None for h in heads]
        out = {"name": line(t.title or t.section or t.name, 90), "how": "", "moves": [], "clear": [], "t": t}
        amounts = [c for c in range(len(heads)) if c != self.check.note_col[id(t)]]
        now, before = [c for c in amounts if years[c] == y], [c for c in amounts if years[c] == y - 1]
        if now:
            partner, left = _partners(heads, now, before)
            for c in now:
                d = partner.get(c)
                out["how"] = "columns"
                for r in range(len(t.body)):
                    if self._amount(t, r, c) or d is not None and self._amount(t, r, d):
                        if d is not None:
                            out["moves"].append(((r, c), (r, d)))
                        out["clear"].append((r, c))
            flows = len(partner) < len(now)           # from last year's balance to this year's: all in between is new
            for d in [*left, *(c for c in amounts if years[c] is None and (_CHANGE.search(heads[c]) or flows and t.columns[c].kind == "number"))]:
                out["clear"] += [(r, d) for r in range(len(t.body)) if self._amount(t, r, d)]
            return out
        rows = {}
        for r in range(len(t.body)):
            for m in _YEAR.findall(t.label(r)):
                rows.setdefault((_key(t.label(r)), self._block(t, r)), {})[int(m)] = r
        pairs = {(x[y], x[y - 1]) for x in rows.values() if y in x and y - 1 in x}
        if pairs:                                               # fixed assets: from the balance of last year down to the one of this year
            out["how"] = "rows"
            taken = {r for p in pairs for r in p}
            for c in [c for c in range(len(heads)) if t.columns[c].kind == "number"]:
                out["moves"] += [((a, c), (b, c)) for a, b in sorted(pairs) if self._amount(t, a, c) or self._amount(t, b, c)]
                out["clear"] += [(a, c) for a, _ in sorted(pairs) if self._amount(t, a, c)] + [(r, c) for r in range(len(t.body)) if r not in taken and self._amount(t, r, c)]
        return out

    @staticmethod
    def _block(t, r: int) -> int:
        """The same label can come again further down: cost, then depreciation, then the rest."""
        key = _key(t.label(r))
        same = [i for i in range(r + 1) if _key(t.label(i)) == key]
        return (len(same) - 1) // 2

    @staticmethod
    def _amount(t, r: int, c: int) -> bool:
        cell, v = t.body[r][c], t.values[r][c]
        return cell is not None and bool(cell.text) and (v is not None and v.number is not None or bool(_DASH.fullmatch(cell.text.strip())))

    def number(self, t, r: int, c: int):
        v = t.values[r][c]
        return v.number if v is not None else None

    def changing(self) -> set:
        """Amounts of this year that were not the same last year. In a sentence they are out of date."""
        out, keep = set(), set()
        for x in self.tables:
            for (r, c), (s, d) in x["moves"]:
                a, b = self.number(x["t"], r, c), self.number(x["t"], s, d)
                if a is not None and abs(a) >= 10:
                    (keep if a == b else out).add(round(abs(a), 2))
        return out - keep


_DATE = re.compile(r"(?<!\d)(\d{1,2})[./](\d{1,2})[./](20\d\d)(?!\d)|(?<!\d)(20\d\d)\.?\s*(?:gada|g\.)\s*(\d{1,2})\.\s?([^\W\d]{3,})|(?<!\d)(\d{1,2})(?:st|nd|rd|th)?\.?\s([^\W\d]{3,})\s(20\d\d)(?!\d)")


def _days(text: str) -> list:
    """[(year, where it stands)] of all dates with a day"""
    return [(int(m[g]), m.start(g)) for m in _DATE.finditer(text) for g in (3, 4, 9) if m[g]]


def _fixed(text: str) -> set:
    """Where the years of single days stand: "until 31.05.2026" is a promise and does not move. The first and last day of a year do."""
    out = set()
    for m, (_, at) in zip(_DATE.finditer(text), _days(text)):
        day, month = int(m[1] or m[5] or m[7]), m[2] or m[6] or m[8]
        if not (day == 1 and re.fullmatch(r"0?1|jan.*|янв.*", month, re.I) or day == 31 and re.fullmatch(r"12|de[cz].*|дек.*", month, re.I)):
            out.add(at)
    return out


def _later(text: str, year: int, result: bool = False, cell: bool = False) -> str:
    """The year of the report, the one before and the one after move on. "Since 2005" stays. result: the sentence says how this
    year ended, so a year after it can only be a mistake, and it is right for the new report."""
    stays = _fixed(text) | {at for y, at in _days(text) if y == year + 1}
    return (_IN_CELL if cell else _YEAR).sub(lambda m: str(int(m[1]) + 1) if year - 1 <= int(m[1]) <= year + (not result) and m.start() not in stays else m[0], text)


def _inside(doc: Doc, plan: Plan) -> set:
    """Paragraphs that are amounts of a table, where 2025 is no year."""
    out = set()
    for x in plan.tables:
        t = x["t"]
        for r, row in enumerate(t.body):
            for c, cell in enumerate(row):
                if cell is not None and cell.src >= 0 and t.columns[c].kind == "number" and plan.number(t, r, c) is not None:
                    out.add(cell.src)
    return out


def _sentences(doc: Doc, plan: Plan) -> list:
    """[{"src", "old", "new", "gaps": [amounts that were taken out]}]"""
    out, numbers, changing, body = [], _inside(doc, plan), plan.changing(), sum(1 for _ in doc.doc.element.body.iter(qn("w:p")))
    comma = plan.read.marks[1:] == ","
    for i, p in enumerate(doc.lines):
        old = _text(p)
        if i in numbers or not old.strip():
            continue
        gaps = []

        def gap(m):
            v = read_number(m[0].strip(), comma)
            if v is None or v.number is None or round(abs(v.number), 2) not in changing:
                return m[0]
            gaps.append(m[0].strip())
            return m[0].replace(m[0].strip(), GAP)
        in_table = any(a.tag == qn("w:tc") for a in p.iterancestors())
        middle = old if in_table else _AMOUNT.sub(gap, old)
        new, fixed = _later(middle, plan.year, bool(gaps), in_table), _fixed(old)
        look = not in_table and any(at in fixed or y == plan.year + 1 for y, at in _days(old) if y >= plan.year)
        if new != old or look:
            out.append({"src": i, "old": old, "new": new, "dated": _later(old, plan.year, bool(gaps), in_table), "gaps": gaps, "table": in_table or i >= body, "look": look and new == old})
    return out


# ── the file ─────────────────────────────────────────────────────────────────────────────────────
def _cell(doc: Doc, t, r: int, c: int):
    cell = t.body[r][c]
    if cell is None or not 0 <= cell.src < len(doc.lines):
        return None
    return next((a for a in doc.lines[cell.src].iterancestors() if a.tag == qn("w:tc")), None)


def _paragraphs(tc) -> list:
    return [x for x in tc if x.tag != qn("w:tcPr")]


def _empty(tc):
    for p in tc.iter(qn("w:p")):
        for e, _ in _pieces(p):
            if e is not None:
                e.text = ""


def _put(tc, text: str, like=None):
    """An amount into an empty cell, written like the one that was there."""
    spots = [e for p in tc.iter(qn("w:p")) for e, _ in _pieces(p) if e is not None]
    if spots:
        spots[-1].text = text
        spots[-1].set(_SPACE, "preserve")
        return
    p = next(tc.iter(qn("w:p")))
    r, t = OxmlElement("w:r"), OxmlElement("w:t")
    source = next((x for x in (like.iter(qn("w:r")) if like is not None else ()) if x.find(qn("w:rPr")) is not None), None)
    if source is not None:
        r.append(copy.deepcopy(source.find(qn("w:rPr"))))
    t.text = text
    r.append(t)
    p.append(r)


def _yellow(p):
    for e, text in _pieces(p):
        if e is not None and GAP in text:
            pr = e.getparent().find(qn("w:rPr"))
            if pr is None:
                pr = OxmlElement("w:rPr")
                e.getparent().insert(0, pr)
            if (old := pr.find(qn("w:highlight"))) is not None:
                pr.remove(old)
            mark = OxmlElement("w:highlight")
            mark.set(qn("w:val"), "yellow")
            before = next((x for x in pr if x.tag in {qn(f"w:{n}") for n in ("u", "effect", "bdr", "shd", "fitText", "vertAlign", "rtl", "cs", "em", "lang", "eastAsianLayout", "specVanish", "oMath")}), None)
            (before.addprevious if before is not None else pr.append)(mark)


# ── new amounts from an Excel file ───────────────────────────────────────────────────────────────
def _plain(text: str) -> str:
    return re.sub(r"[\W\d_]+", " ", text.lower()).strip()


def _amounts(desk: Desk, year: int) -> dict:
    """{name of a row: amount} of the Excel or CSV file. A name that has two different amounts is left out."""
    found = {}
    for path, ext, name in desk.files:
        if ext not in (".xlsx", ".xlsm", ".csv"):
            continue
        for t in Read.of(desk.content(path, ext, name)).tables:
            numbers = [c for c, col in enumerate(t.columns) if col.kind == "number"]
            col = next((c for c in numbers if str(year + 1) in t.heads[c]), numbers[-1] if len(numbers) == 1 else None)
            if col is None:
                col = next((c for c in numbers if not re.search(r"20\d\d|\bnr\b|№|kods|konts|code|account|счёт", t.heads[c], re.I)), None)
            for r, row in enumerate(t.body):
                label, v = _plain(t.label(r)), t.values[r][col] if col is not None else None
                if label and v is not None and v.number is not None:
                    found.setdefault(label, set()).add(v.number)
    return {k: next(iter(v)) for k, v in found.items() if len(v) == 1}


def _new_amounts(plan: Plan, given: dict) -> dict:
    """{(table, r, c): amount} for the empty places. Totals are added up when all of their rows are there."""
    out = {}
    for n, x in enumerate(plan.tables):
        t = x["t"]
        if x["how"] != "columns":
            continue
        cols = {c for (_, c), _ in x["moves"]}
        for r, c in x["clear"]:
            value = given.get(_plain(t.label(r))) if c in cols else None
            if value is not None:
                old = plan.number(t, r, c)
                out[n, r, c] = -abs(value) if old is not None and old < 0 < value else value       # costs in brackets stay in brackets
        for _ in range(4):
            for (r, c), parts in t.sums.items():
                if (n, r, c) in out or (r, c) not in x["clear"] or c not in cols:
                    continue
                rows = [i for a, b in parts for i in range(a, b + 1) if plan.number(t, i, c) is not None]
                if rows and all((n, i, c) in out for i in rows):
                    out[n, r, c] = round(sum(out[n, i, c] for i in rows), 2)
    return out


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def _source(desk: Desk) -> tuple:
    path, _, name = next(((p, e, n) for p, e, n in desk.files if e == ".docx"), (None, "", ""))
    if path is None:
        raise UserError("Add this year's report as a Word file.")
    return path, name


def _plan(desk: Desk, year: int = 0) -> Plan:
    if "read" not in desk.cache:
        path, name = _source(desk)
        desk.cache["read"] = Read.of(desk.content(path, ".docx", name))
    return Plan(desk.cache["read"], year)


def read(desk: Desk) -> dict:
    desk.say(0.2, "Looking for the years")
    return {"year": _plan(desk).year, "off": [], "keep": [], "own": {}, "skip": []}


def build(desk: Desk, state: dict) -> Made:
    path, name = _source(desk)
    plan, doc, year = _plan(desk, state["year"]), Doc(path, desk.folder), state["year"]
    sentences, own = _sentences(doc, plan), {int(k): v for k, v in state["own"].items()}
    given = _amounts(desk, year) if len(desk.files) > 1 else {}
    fresh, tables, filled = _new_amounts(plan, given), [], 0
    for n, x in enumerate(plan.tables):
        t, off = x["t"], n in state["skip"]
        tables.append({"n": n, "name": x["name"], "how": x["how"], "cells": len(set(x["clear"])), "off": off, "filled": sum(k[0] == n for k in fresh)})
        if off:
            continue
        cells = {at: _cell(doc, t, *at) for at in {*x["clear"], *(a for m in x["moves"] for a in m)}}
        content = {a: [copy.deepcopy(p) for p in _paragraphs(cells[a])] for a, _ in x["moves"] if cells[a] is not None}
        for a, b in x["moves"]:
            if cells[a] is None or cells[b] is None or cells[a] is cells[b]:
                continue
            for p in _paragraphs(cells[b]):
                cells[b].remove(p)
            for p in content[a]:
                cells[b].append(p)
        for at in set(x["clear"]):
            if cells[at] is not None:
                _empty(cells[at])
        for (k, r, c), value in fresh.items():
            if k == n and cells.get((r, c)) is not None:
                old = t.values[r][c]
                mark = "brackets" if old is not None and old.brackets or plan.read.brackets else "minus"
                _put(cells[r, c], _spaces(t.body[r][c].text, show_number(value, t.columns[c].digits, "", t.columns[c].grouped, plan.read.marks, mark)))
                filled += 1
    now, view = doc.lines, []                                   # the elements from before, amounts that moved are not among the sentences
    for s in sentences:
        i = s["src"]
        new = own.get(i) or (s["dated"] if i in state["keep"] else s["new"])
        view.append({"n": i, "old": line(s["old"], 600), "new": line(new, 600), "parts": shown(s["old"], new) if len(s["old"]) < 3000 else [], "gaps": s["gaps"] if i not in state["keep"] and i not in own else [], "had": len(s["gaps"]), "off": i in state["off"], "hand": i in own,
                     "tabs": bool(re.search(r"[\t\n]", s["old"])), "table": s["table"], "look": s["look"]})
        if i in state["off"] or now[i].getparent() is None:
            continue
        _write(now[i], new)
        if GAP in new:
            _yellow(now[i])
    n = desk.cache.get("n", 0)
    doc.save(out := desk.folder / f"next{n}.docx")
    stem = file_name(Path(name).stem, "report")
    title = _later(stem, year) if re.search(r"20\d\d", stem) else f"{stem} {year + 1}"
    heads = sum(v["table"] for v in view)
    view = sorted((v for v in view if not v["table"]), key=lambda v: (not v["gaps"], not v["look"], v["n"]))
    pdf = desk.printed(out, ".docx") if desk.printed else None
    if pdf is not None:                                         # where to look at it
        pages = Pages(pdf)
        for v, words in [*((v, (v["old"] if v["off"] else v["new"],)) for v in view), *((t, (_later(t["name"], year), t["name"])) for t in tables)]:
            i, count = next((hit for w in words if (hit := pages.find(w, 0, 60))[0] >= 0), (-1, 0))
            v["leaf"], v["box"] = pages.box(i, count) if i >= 0 else (None, None)
    return Made({"year": year, "texts": view, "heads": heads, "tables": tables, "filled": filled, "given": len(given), "empty": sum(t["cells"] - t["filled"] for t in tables if not t["off"])}, out, f"{title}.docx", "docx", pdf=pdf)


def _write(p, new: str):
    """Another text for a paragraph. Each change goes to the letters it belongs to, so bold words stay bold."""
    for a, b, words in reversed(_changes(_text(p), new)):
        at, put = 0, False
        for e, t in _pieces(p):
            x, y = at, at + len(t)
            at = y
            if e is None or not (max(a, x) < min(b, y) or not put and x <= a <= y and a == b):
                continue
            e.text = t[:max(0, a - x)] + ("" if put else words) + t[max(0, min(len(t), b - x)):]
            e.set(_SPACE, "preserve")
            put = True


def act(desk: Desk, state: dict, a: dict) -> dict:
    n = a.get("n")

    def turned(key):
        return {**state, key: sorted(set(state[key]) ^ {n})}
    if a["do"] == "year" and isinstance(n, int) and 2000 <= n <= 2098:
        return {**state, "year": n, "off": [], "keep": [], "own": {}, "skip": []}
    if not isinstance(n, int):
        raise UserError("This is not possible here.")
    if a["do"] in ("off", "keep"):
        return turned(a["do"])
    if a["do"] == "table":
        return turned("skip")
    if a["do"] == "text" and str(a.get("text", "")).strip():
        return {**state, "own": {**state["own"], str(n): " ".join(a["text"].split())[:5000]}, "off": [i for i in state["off"] if i != n]}
    raise UserError("This is not possible here.")

# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    texts = (desk.cache.get("view") or {}).get("texts", [])

    def switch(off):
        def run(state, a):
            hits = {texts[i]["n"] for i in rows_of(told, a)}
            return {**state, "off": sorted(set(state["off"]) | hits if off else set(state["off"]) - hits)}, f"{'Left as it was' if off else 'Changed again'}: {len(hits)}"
        return run

    def year(state, a):
        return act(desk, state, {"do": "year", "n": a.get("year")}), f"This report is now read as {a.get('year')}"

    def words(state, a):
        hits = rows_of(told, a)
        if len(hits) != 1 or texts[hits[0]]["tabs"]:
            raise UserError("Say which one row is meant.")
        return act(desk, state, {"do": "text", "n": texts[hits[0]]["n"], "text": str(a.get("text", ""))}), f"New words: {line(a.get('text'), 80)}"
    told = Talk(f"The report of {state['year']}, turned into the one of {state['year'] + 1}. Each row of the list is a sentence with a year, as it stands in the new report.", [f"{t['new']}{' | LEFT AS IT WAS' if t['off'] else ''}" for t in texts],
                [Do("off", "leaves sentences as they were", {"rows": WORD}, switch(True), '"rows":"3"'), Do("on", "moves the years of these sentences again", {"rows": WORD}, switch(False), '"rows":"3"'), Do("text", "writes one sentence anew", {"rows": WORD, "text": WORD}, words, '"rows":"3","text":"..."'),
                 Do("year", "says which year the report of the user is from", {"year": {"type": "integer"}}, year, f'"year":{state["year"]}')])
    return told
