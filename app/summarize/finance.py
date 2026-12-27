"""The main statements of an annual report as slides of their own: profit statement, balance sheet and ratios. All rows and
numbers are the report's. A long balance sheet is cut to its totals, and to what stands beside them without being part of one."""
import re

from ..check.rules import Check
from ..content import STEP, Document
from ..convert.tables import Table
from ..convert.values import shown
from ..convert.words import LATVIAN, RUSSIAN
from ..render.plan import Item, Section
from .tables import amounts

_GROSS = re.compile(r"bruto peļņa|gross profit|валовая прибыль|bruttogewinn", re.I)
_NET = re.compile(r"pārskata gada peļņa|net (?:profit|income)|(?:profit|income)[^,]{0,20} (?:for|of) the (?:financial )?(?:year|period)|чистая прибыль|прибыль[^,]{0,20} (?:отч[её]тного|за) (?:года?|период)|jahresüberschuss", re.I)
_EQUITY = re.compile(r"pašu kapitāls kopā|total (?:shareholders.? )?equity(?! and)|shareholders.? funds|(?:итого |всего )?собственн\w+ капитал\w*(?: всего| итого)?$|summe eigenkapital", re.I)
_CASH = re.compile(r"^\W*(?:nauda|cash|денежные средства|kassenbestand)\b", re.I)
_OR_LOSS = re.compile(r"\s*(?:vai zaudējumi|\(?or loss\)?|/?\(loss\)|или убыток|\(убыток\))", re.I)
KEYS = {"lv": "Galvenie skaitļi {year}. gadā", "ru": "Главные цифры за {year} год", "en": "Key numbers of {year}"}
MOST = 13                                       # rows of one table on a slide
_SALES = re.compile(r"neto apgrozījum|revenue|turnover|net sales|выручк|umsatz", re.I)
_RATIOS = re.compile(r"rādītāj|koeficient|\bratios?\b|показател|коэффициент|kennzahl", re.I)


def _name(text: str) -> str:
    """'Cost of goods sold, purchase cost of goods and services' -> the part before the comma"""
    line = next((x.strip() for x in text.split("\n") if x.strip()), "")
    return line[:line.index(",")] if len(line) > 60 and 18 <= line.find(",") else line


def _cell(check: Check, t: Table, r: int, c: int) -> str:
    """12345 as 12 345, the way the other tables of the report write it"""
    v = t.values[r][c]
    if v is None or v.number is None:
        return t.body[r][c].text if t.body[r][c] is not None else ""
    return shown(v.number, t.columns[c].digits, "", True, check.read.marks, "brackets" if v.brackets else "minus", v.signed)


def _rows(check: Check, t: Table, keep) -> list:
    """Label and one column for each year. Numbers of notes are left out."""
    cols = [c for c, y in enumerate(check.years[id(t)]) if y and t.columns[c].kind == "number"]
    out = []
    for r in keep:
        cells = [_cell(check, t, r, c) for c in cols]
        if any(cells):
            first = next((c.text for c in t.body[r] if c is not None and c.text), "")
            out.append([_name(first), *[" ".join(x.split()) for x in cells]])
    return out


def _head(check: Check, t: Table) -> list:
    return ["", *[t.heads[c] for c, y in enumerate(check.years[id(t)]) if y and t.columns[c].kind == "number"]]


def _main(t: Table) -> list:
    """The totals of a statement, and rows that are added to them directly, like the cash in a balance sheet."""
    keep = set(t.totals)
    for (r, _), parts in t.sums.items():
        rows = [x for a, b in parts for x in range(a, b + 1)]
        if any(x in t.totals for x in rows):
            keep |= {x for x in rows if any(v is not None and v.number is not None for v in t.values[x])}
    out = []
    for r in sorted(keep):
        same = out and [v.number if v else None for v in t.values[out[-1]]][1:] == [v.number if v else None for v in t.values[r]][1:]
        out[-1:] = [r] if same else [*out[-1:], r]              # "Short-term creditors" and "Creditors" with the same amounts
    return out


def _percent(now: float, before: float, marks: str, spaced: bool) -> str:
    """How much an amount grew. Nothing when that says little: from a loss to a profit, or from almost nothing."""
    if before <= 0 or now < 0 or now / before > 10:
        return ""
    p = round((now / before - 1) * 100, 1)
    text = f"{abs(p):.1f}".replace(".", marks[1] if marks[1:] else ".")
    return ("+" if p > 0 else "\u2212" if p < 0 else "") + text + ("\u00a0%" if spaced else "%")


def key_numbers(check: Check, profit: Table, sides: list):
    """The first slide: turnover, profit, assets, equity and cash beside the year before. Klade calculates the change."""
    wanted = [(profit, _SALES), (profit, _GROSS), (profit, _NET), *[(t, find) for find in (check.ASSETS, _EQUITY, _CASH) for t in sides]]
    lang = "lv" if check.read.words is LATVIAN else "ru" if check.read.words is RUSSIAN else "en"
    lines, sources, seen, newest = [], [], set(), None
    for t, find in wanted:
        if t is None or find in seen:
            continue
        cols = [c for c, y in enumerate(check.years[id(t)]) if y and t.columns[c].kind == "number"]
        if len(cols) < 2:
            continue
        cols.sort(key=lambda c: -check.years[id(t)][c])
        rows = [r for r in range(len(t.body)) if find.search(t.label(r)) and all(check.number(t, r, c) is not None for c in cols[:2])]
        if not rows:
            continue
        seen.add(find)
        r, year, last = rows[-1] if find is _NET else rows[0], *(check.years[id(t)][c] for c in cols[:2])
        now, before = (check.number(t, r, c) for c in cols[:2])
        newest = newest or year
        if year != newest or not now:
            continue
        unit = t.columns[cols[0]].unit or next((u for u in ("EUR", "USD", "GBP") if u in t.heads[cols[0]]), "")
        name = _name(next((c.text for c in t.body[r] if c is not None and c.text), "")).strip(" :")
        name = _OR_LOSS.sub("", name) if now > 0 else name
        amount, old = ("\u00a0".join(shown(x, t.columns[cols[0]].digits, "", True, check.read.marks).split()) for x in (now, before))
        change = _percent(now, before, check.read.marks, lang != "en")
        lines.append(f"{name}: {amount}{' ' + unit if unit else ''}{', ' + change if change else ''} ({last}: {old})")
        sources.append({"text": lines[-1], "quote": " | ".join(" ".join(c.text.split()) for c in t.body[r] if c is not None and c.text), "page": t.page})
    if len(lines) < 3:
        return None
    return Section(KEYS[lang].format(year=newest), 1, [Item("bullet", x) for x in lines], sources=sources, form="keys")


def sections(doc: Document) -> list:
    from ..convert import pieces                                # only here, the converter needs more time to load
    from ..convert.suit import Read
    read = getattr(doc, "read", None) or (Read.of(pieces.of(doc)) if doc.kind == "pdf" and any(b.kind == "table" for b in doc.blocks) else None)
    if read is None:
        return []
    check, out = Check(read), []
    statements = check.statements or [t for t in read.tables if sum(y is not None for y in check.years[id(t)]) >= 2]          # small companies often have no notes
    profit = next((t for t in statements if t.body and any(_SALES.search(t.label(r)) for r in range(min(3, len(t.body)))) and len(t.totals) >= 2), None)
    if profit is not None:
        rows = range(len(profit.body)) if len(profit.body) <= MOST else _main(profit)
        out.append((profit, [_head(check, profit), *_rows(check, profit, rows)]))
    sides = [next((t for t in statements if any(find.search(t.label(r)) for r in t.totals)), None) for find in (check.ASSETS, check.FUNDS)]
    sides = [t for i, t in enumerate(sides) if t is not None and t not in sides[:i]]
    if sides:
        parts = [_rows(check, t, _main(t)) for t in sides]
        if sum(map(len, parts)) <= MOST and all(_head(check, t) == _head(check, sides[0]) for t in sides):
            out.append((sides[0], [_head(check, sides[0]), *[r for p in parts for r in p]]))
        else:
            out += [(t, [_head(check, t), *p[:MOST]]) for t, p in zip(sides, parts)]
    ratios = [t for t in read.tables if t.header and 2 <= len(t.body) <= 6 and 2 <= len(t.columns) <= 5 and _RATIOS.search(t.title or "") and any(c.kind == "number" for c in t.columns)]
    if ratios:
        same = [t for t in ratios if t.heads == ratios[0].heads][:3]
        rows = [[" ".join(c.text.split()) if c is not None else "" for c in r] for t in same for r in t.body]
        name = ", ".join([same[0].title, *[t.title[:1].lower() + t.title[1:] for t in same[1:]]])
        out.append((same[0], [same[0].heads, *rows], name if len(name) <= 70 else same[0].title))
    totals = {_name(next((c.text for c in t.body[r] if c is not None and c.text), "")) for t, *_ in out for r in t.totals} | {_name(t.label(r)) for t in sides for r in t.totals}
    keys = key_numbers(check, profit, sides) if profit is not None or sides else None
    made = [keys] if keys else []
    for t, rows, *name in out:
        if len(rows) < 3 or len(rows[0]) < 2:
            continue
        title = (name[0] if name else t.title or t.section).strip(" :")
        made.append(Section(title, 1, [Item("table", rows=rows, strong=[r[0] for r in rows[1:] if r[0] in totals])], sources=[{"text": title, "quote": " | ".join(x for x in rows[1] if x), "page": t.page}]))
    return made


def beyond(points: list, made: list, doc: Document) -> list:
    """The statements that say more than one row of a table which gets a slide of its own anyway."""
    shown_there = {n for s in made for it in s.items for r in it.rows or [] for c in r[1:] for n in amounts(c)}

    def repeats(p):
        found = amounts(p.text)
        return 0 <= p.at < len(doc.blocks) and doc.blocks[p.at].kind == "table" and bool(found) and found <= shown_there
    left = [p for p in points if not repeats(p)]
    return left if len(left) >= 4 else points


def of_all(doc: Document) -> list:
    """Of every file when there are several, with its name in the title."""
    if not doc.parts:
        return sections(doc)
    found = [(name, i, sections(d)) for i, (name, d) in enumerate(doc.parts, 1)]
    several, out = sum(bool(made) for _, _, made in found) > 1, []
    for name, i, made in found:
        for s in made[:3 if several else 9]:
            s.title = f"{s.title} ({name.rsplit('.', 1)[0][:40]})" if several else s.title
            for src in s.sources:
                src["page"] = src["page"] if (src["page"] or 0) >= STEP else i * STEP + (src["page"] or 0)
            out.append(s)
    return out
