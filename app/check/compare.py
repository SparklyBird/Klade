"""Two reports side by side. Of two years: last year's numbers in the new report against last year's own report, and sentences
that nobody updated. Of the same year, like a draft and the final one: every number and sentence that changed."""
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional

import xlsxwriter

from ..convert.suit import Read
from ..models import CompareOptions
from . import words as W
from .rules import _YEAR, LOOK, WRONG, Check, Finding

MOST = 3000                                     # sentences of one report


@dataclass
class Compared:
    years: tuple = ()                           # (year of the first, year of the second) when they are of different years
    findings: list = field(default_factory=list)
    numbers: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)

    def view(self) -> dict:
        """For the window. The workbook has everything."""
        return {"years": list(self.years), "findings": [f.view() for f in self.findings[:300]], "counts": {k: v for k, v in self.counts.items() if v},
                "numbers": self.numbers[:1500], "texts": [{**t, **({"parts": _marked(t["a"], t["b"])} if t["kind"] == "changed" else {})} for t in self.texts[:500]],
                "all": [len(self.numbers), len(self.texts)]}


def _marked(a: str, b: str) -> list:
    """Which words changed: [[(text, changed)] of the first, of the second]"""
    x, y = re.findall(r"\S+\s*", a), re.findall(r"\S+\s*", b)
    out = [[], []]
    for kind, i0, i1, k0, k1 in SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
        for side, words in ((0, x[i0:i1]), (1, y[k0:k1])):
            if words:
                out[side].append(["".join(words), kind != "equal"])
    return out


def year_of(read: Read) -> Optional[int]:
    return _main_year(Check(read))


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[\W\d_]+", " ", text.lower()).split())


def _main_year(check: Check) -> Optional[int]:
    """The year a report is about: the newest one its tables have, otherwise the newest its text has often."""
    from_tables = [y for t in check.tables for y in check.years[id(t)] if y]
    if from_tables:
        return max(y for y in set(from_tables) if from_tables.count(y) >= 0.2 * max(map(from_tables.count, set(from_tables))))
    said = [int(y) for p in check.content.pieces for y in _YEAR.findall(p.text)]
    often = [y for y in set(said) if said.count(y) >= 3]
    return max(often, default=None)


def _pairs(a: Check, b: Check) -> list:
    """Tables that belong together: the same name, or mostly the same rows."""
    def labels(t):
        return {x for r in range(len(t.body)) if (x := _plain(t.label(r)))}
    sets, scores = {id(t): labels(t) for c in (a, b) for t in c.tables}, []
    for i, t in enumerate(a.tables):
        for k, u in enumerate(b.tables):
            x, y = sets[id(t)], sets[id(u)]
            rows = len(x & y) / max(1, min(len(x), len(y)))
            name = SequenceMatcher(None, _plain(t.title), _plain(u.title)).ratio() if t.title and u.title else 0
            heads = SequenceMatcher(None, _plain(" ".join(t.heads)), _plain(" ".join(u.heads))).ratio()
            if rows >= 0.5 or name > 0.85 and rows >= 0.2:
                scores.append((rows + name + 0.4 * heads - 0.01 * abs(i / len(a.tables) - k / len(b.tables)), i, k))
    used, out = (set(), set()), []
    for _, i, k in sorted(scores, reverse=True):
        if i not in used[0] and k not in used[1]:
            used[0].add(i)
            used[1].add(k)
            out.append((a.tables[i], b.tables[k]))
    return sorted(out, key=lambda p: p[1].at)


def _rows(a: Check, t, b: Check, u) -> list:
    """[(row of the first or None, row of the second or None)] in the order of the second"""
    seen, where = {}, {}
    for r in range(len(t.body)):
        key = _plain(t.label(r))
        if key:
            where.setdefault((key, seen.setdefault(key, 0)), r)
            seen[key] += 1
    out, seen, left = [], {}, dict(where)
    for r in range(len(u.body)):
        key = _plain(u.label(r))
        if key:
            out.append((left.pop((key, seen.setdefault(key, 0)), None), r))
            seen[key] += 1
    gone = sorted(left.values())
    for r in list(gone):                                        # a row with another name: "Loans" and "Loans from banks"
        name = _plain(t.label(r))
        best = max(((SequenceMatcher(None, name, _plain(u.label(s))).ratio(), n) for n, (q, s) in enumerate(out) if q is None), default=(0, 0))
        if best[0] > 0.8:
            out[best[1]] = r, out[best[1]][1]
            gone.remove(r)
    return out + [(r, None) for r in gone]


def _columns(a: Check, t, b: Check, u, shift: int) -> list:
    """[(column, column, year or name)]. shift: how many years lie between the two reports."""
    def numbers(check, x):
        return [c for c, col in enumerate(x.columns) if col.kind == "number" and not col.code and c != check.note_col[id(x)]]
    left, right = numbers(a, t), numbers(b, u)
    if any(a.years[id(t)][c] for c in left) and any(b.years[id(u)][c] for c in right):
        out = []
        for year in sorted({y for y in b.years[id(u)] if y}):   # "owed at the start", "worked out", "paid": three columns of one year
            x, y = [c for c in left if a.years[id(t)][c] == year], [d for d in right if b.years[id(u)][d] == year]
            if len(x) == len(y) and (not shift or len(x) == 1):
                out += [(c, d, year) for c, d in zip(x, y)]
            elif len(x) > 1 or len(y) > 1:
                names = {_plain(t.heads[c]): c for c in x if _plain(t.heads[c])}
                out += [(names[k], d, year) for d in y if (k := _plain(u.heads[d])) in names]
        return out
    if shift:
        return []                                               # "this year" means something else in each of them
    if len(left) == len(right):
        return [(c, d, u.heads[d]) for c, d in zip(left, right)]
    names = {_plain(t.heads[c]): c for c in left}
    return [(names[k], d, u.heads[d]) for d in right if (k := _plain(u.heads[d])) in names]


def _sentences(check: Check) -> list:
    """[(sentence, heading above it, page)]"""
    out, heading = [], ""
    for p in check.content.pieces:
        if p.kind in ("heading", "title"):
            heading = p.text
        if p.kind in ("heading", "title", "text", "bullet") and p.text:
            for part in re.split(r"(?<=[^\W\d]{3}[.!?;])\s+(?=[^\W\d_a-zа-яāčēģīķļņšūž])", " ".join(p.text.split())):
                if re.search(r"[^\W\d_]{2}", part):
                    out.append((part, heading, p.page, p.src))
    return out[:MOST]


def _slight(x, z, most: float, share: float = 0) -> bool:
    """Whether two amounts differ so little that nobody wants to read it. A new amount and one that is gone always count."""
    return bool(most or share) and x is not None and z is not None and abs(z - x) <= max(most, share / 100 * abs(x)) + 0.005


def compare(first: Read, second: Read, o: CompareOptions = CompareOptions(), slack: float = 0) -> Compared:
    """first: last year's report, or the draft. slack: how far last year's amounts may be apart, because of rounding"""
    a, b, say = Check(first), Check(second), W.of(second.words)
    ya, yb = _main_year(a), _main_year(b)
    out = Compared((ya, yb) if ya and yb and ya != yb and o.how != "versions" else ())
    share, most = (float(o.skip[:-1]), 0) if o.skip.endswith("%") else (0, float(o.skip or 0))
    slack = max(slack, most)                                    # last year's amounts have to be the same, not nearly
    shift = yb - ya if out.years else 0
    pairs = _pairs(a, b) if o.numbers else []
    for t, u in pairs:
        place = " ".join(b.place(u).split())
        cols = _columns(a, t, b, u, shift)
        rows = _rows(a, t, b, u)
        for r, s in rows:
            label = " ".join((u.label(s) if s is not None else t.label(r)).split())
            for c, d, year in cols:
                x, z = (a.number(t, r, c) if r is not None else None), (b.number(u, s, d) if s is not None else None)
                if x is None and z is None:
                    continue
                out.counts["numbers"] = out.counts.get("numbers", 0) + 1
                digits, same = max(t.columns[c].digits, u.columns[d].digits), x is not None and z is not None and abs(x - z) < 0.005
                if same:
                    continue
                if _slight(x, z, slack) if shift else _slight(x, z, most, share):
                    out.counts["slight"] = out.counts.get("slight", 0) + 1
                    continue
                if shift and x is not None and z is not None:
                    title, detail = say["last_year"]
                    values = dict(year=year, x=b.show(x, digits), y=b.show(z, digits), off=b.show(abs(x - z), digits))
                    out.findings.append(Finding(WRONG, "last_year", title, detail.format(**values), place[:120], label, b.src(u, s, d), u.page, " ".join(k.text for k in u.body[s][:d + 1] if k is not None and k.text), spots=[p for p in [b.spot(u, s, d, x)] if p], values=values))
                elif not shift and (x or z):
                    out.numbers.append({"table": place, "row": label, "column": str(year), "a": b.show(x, digits), "b": b.show(z, digits), "x": x, "z": z})
        if shift:                                               # how much every amount grew
            now = [d for d, y in enumerate(b.years[id(u)]) if y == yb and u.columns[d].kind == "number"]
            before = [c for c, y in enumerate(a.years[id(t)]) if y == ya and t.columns[c].kind == "number"]
            for r, s in rows if len(now) == len(before) == 1 else ():
                x, z = (a.number(t, r, before[0]) if r is not None else None), (b.number(u, s, now[0]) if s is not None else None)
                if _slight(x, z, most, share):
                    out.counts["slight"] = out.counts.get("slight", 0) + 1
                elif x is not None or z is not None:
                    digits = max(t.columns[before[0]].digits, u.columns[now[0]].digits)
                    out.numbers.append({"table": place, "row": " ".join((u.label(s) if s is not None else t.label(r)).split()), "column": f"{ya} \u2192 {yb}", "a": b.show(x, digits), "b": b.show(z, digits), "x": x, "z": z})
    out.counts["tables"] = len(pairs)
    if o.texts:
        _texts(a, b, out, shift, say, o.digits)
    if not o.numbers:
        return out
    paired = {id(u) for _, u in pairs}, {id(t) for t, _ in pairs}
    out.counts["new"] = sum(id(u) not in paired[0] for u in b.tables)
    out.counts["gone"] = sum(id(t) not in paired[1] for t in a.tables)
    return out


def _wordy(text: str) -> str:
    """Without its numbers and dates"""
    return " ".join(re.sub(r"\d[\d\s\u00a0\u202f.,/:-]*", " 0 ", text.lower()).split())


def _texts(a: Check, b: Check, out: Compared, shift: int, say: dict, digits: bool = True):
    left, right = _sentences(a), _sentences(b)
    out.counts["sentences"] = len(right)

    def key(text):                                              # "31.12.2024" in last year's report is "31.12.2025" in this one
        return _YEAR.sub(lambda m: str(int(m[0]) + shift), text) if shift else text
    x, y = [" ".join(key(t[0]).lower().split()) for t in left], [" ".join(t[0].lower().split()) for t in right]
    for kind, i0, i1, k0, k1 in SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
        if kind == "equal":
            continue
        old, new = list(range(i0, i1)), list(range(k0, k1))
        for k in list(new):
            best = max(((SequenceMatcher(None, x[i], y[k]).ratio(), i) for i in old), default=(0, 0))
            if best[0] > 0.6:
                i = best[1]
                old.remove(i)
                new.remove(k)
                before, after = left[i], right[k]
                if shift and before[0].lower() == after[0].lower() and _YEAR.search(after[0]) and not {int(m) for m in _YEAR.findall(after[0])} & {out.years[1]}:
                    if max(int(m) for m in _YEAR.findall(after[0])) == out.years[0]:            # "since 2005" stays the same for ever
                        title, detail = say["old_year"]
                        out.findings.append(Finding(LOOK, "old_year", title, detail.format(x=out.years[0]), " ".join(after[1].split())[:120], after[0][:300], after[3], after[2], values={"x": out.years[0]}))
                    continue
                if re.sub(r"\d", "", x[i]) == re.sub(r"\d", "", y[k]) and shift and not re.search(r"\d", _YEAR.sub("", after[0])):
                    continue
                if not digits and _wordy(before[0]) == _wordy(after[0]):
                    out.counts["digits"] = out.counts.get("digits", 0) + 1
                    continue
                out.texts.append({"kind": "changed", "a": before[0], "b": after[0], "place": after[1]})
        out.texts += [{"kind": "gone", "a": left[i][0], "b": "", "place": left[i][1]} for i in old] + [{"kind": "new", "a": "", "b": right[k][0], "place": right[k][1]} for k in new]


def workbook(names: tuple, made: Compared, say: dict, out: Path, o: CompareOptions = CompareOptions()):
    """Everything in Excel: what does not match, all numbers with their difference, and the text."""
    book = xlsxwriter.Workbook(str(out), {"strings_to_numbers": False, "strings_to_formulas": False, "strings_to_urls": False})
    head = book.add_format({"bold": True, "bg_color": "#2F3B52", "font_color": "#FFFFFF", "text_wrap": True, "valign": "vcenter", "border": 1, "border_color": "#D0D5DB"})
    base = {"text_wrap": True, "valign": "top", "border": 1, "border_color": "#D0D5DB"}
    cell, number, share = book.add_format(base), book.add_format({**base, "num_format": "#,##0.##"}), book.add_format({**base, "num_format": "0.0%"})
    red, green = book.add_format({**base, "font_color": "#A8231B", "font_strikeout": True}), book.add_format({**base, "font_color": "#17785A"})

    def sheet(name, columns, widths):
        ws = book.add_worksheet(name[:31])
        ws.write_row(0, 0, columns, head)
        for c, w in enumerate(widths):
            ws.set_column(c, c, w)
        ws.freeze_panes(1, 0)
        ws.set_landscape()
        ws.set_paper(9)
        ws.fit_to_pages(1, 0)
        ws.repeat_rows(0)
        return ws
    if made.findings:
        ws = sheet(say["look"], [say["where"], say["row"], say["what"]], (44, 50, 70))
        for r, f in enumerate(made.findings, 1):
            ws.write_row(r, 0, [f.place, f.quote, f"{f.title}. {f.detail}"], cell)
    if o.numbers:
        ws = sheet(say["numbers"], [say["where"], say["row"], say["column"], names[0][:60], names[1][:60], say["off"], "%"], (44, 50, 18, 18, 18, 16, 10))
        for r, n in enumerate(made.numbers, 1):
            ws.write_row(r, 0, [n["table"], n["row"], n["column"]], cell)
            for c, v in ((3, n["x"]), (4, n["z"])):
                ws.write_number(r, c, v, number) if v is not None else ws.write_blank(r, c, None, cell)
            x, z = n["x"] or 0, n["z"] or 0
            ws.write_formula(r, 5, f"=E{r + 1}-D{r + 1}", number, z - x)
            ws.write_formula(r, 6, f'=IF(D{r + 1}=0,"",(E{r + 1}-D{r + 1})/ABS(D{r + 1}))', share, (z - x) / abs(x) if x else "")
        if made.numbers:
            ws.autofilter(0, 0, len(made.numbers), 6)
    if o.texts:
        ws = sheet(say["sentences"], [say["where"], names[0][:60], names[1][:60]], (40, 70, 70))
        for r, t in enumerate(made.texts, 1):
            ws.write_string(r, 0, t["place"], cell)
            ws.write_string(r, 1, t["a"], red if t["kind"] == "gone" else cell)
            ws.write_string(r, 2, t["b"], green if t["kind"] == "new" else cell)
    book.close()
