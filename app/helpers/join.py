"""Many tables become one: twelve monthly files, one table for the year. Columns are matched by their names, also when the names differ a
little, and the user can put every column somewhere else. Sums by file or by a column stand on a sheet of their own, as formulas."""
import datetime
import difflib
import re
from collections import Counter
from pathlib import Path

from ..calc import work
from ..calc.table import data_of
from ..convert import sheets, workbook
from ..convert.suit import Read
from ..util import UserError, file_name
from .base import LOOK, WORD, Desk, Made, line, preview, totals
from .calc import month_of
from .talk import Do, Talk, named, rows_of
from .words import JOIN

MOST, COLUMNS, SHOWN = 20_000, 60, 60
_SMALL = re.compile(r"\b(?:nr|no|n|eur|usd|par|of|the|un|and|и)\b|[^\w\s]|_")
SAME = [re.compile(x, re.I) for x in (                          # names of one and the same column
    r"^(?:datums|date|дата|day|diena)$", r"^(?:summa|sum|amount|сумма|vērtība|value)$", r"^(?:kopā|total|итого|kopsumma|всего)$", r"^(?:pvn|vat|ндс|pvn summa|vat amount|сумма ндс)$",
    r"^(?:nosaukums|name|prece|item|товар|наименование|product|preces nosaukums)$", r"^(?:daudzums|qty|quantity|count|skaits|количество|кол во)$", r"^(?:cena|price|цена|unit price|vienības cena)$",
    r"^(?:klients|customer|client|клиент|pircējs|buyer|покупатель)$", r"^(?:piegādātājs|supplier|vendor|поставщик)$", r"^(?:darbinieks|employee|сотрудник|vārds uzvārds|vārds|фио)$", r"^(?:piezīmes?|note|notes|comment|комментарий|примечание)$")]


def _bare(name: str) -> str:
    return " ".join(_SMALL.sub(" ", name.lower()).split())


def _like(a: str, b: str) -> float:
    """How well two names of columns fit together, 0 to 1"""
    if a.lower() == b.lower():
        return 1.0
    x, y = _bare(a), _bare(b)
    if not x or not y:
        return 0.0
    if x == y:
        return 0.95
    if any(s.search(x) and s.search(y) for s in SAME):
        return 0.85
    if re.findall(r"\d+", x) != re.findall(r"\d+", y):          # "Quarter 1" is not "Quarter 2"
        return 0.0
    if x.split()[0] == y.split()[0] and (len(x.split()) == 1 or len(y.split()) == 1) and len(x.split()[0]) > 3:
        return 0.8                                              # "Summa" and "Summa bez PVN" only when nothing fits better
    near = difflib.SequenceMatcher(None, x, y).ratio()
    return near if near >= 0.84 else 0.0


def _kind(a: dict, b: dict) -> bool:
    return a["kind"] == b["kind"] or "text" in (a["kind"], b["kind"])


def _place(columns: list, table: dict, t: int):
    """Every column of a table goes where it fits best, the others become new ones. columns grows."""
    fits = sorted(((_like(col["name"], h), -abs(i - c), i, c) for i, col in enumerate(columns) for c, h in enumerate(table["heads"]) if _kind(col, table["cols"][c])), reverse=True)
    used, there = set(), {}
    for score, _, i, c in fits:
        if score >= 0.8 and i not in used and c not in there:
            there[c] = i
            used.add(i)
    for c, h in enumerate(table["heads"]):
        if c in there:
            columns[there[c]]["at"][str(t)] = c
        elif len(columns) < COLUMNS:
            columns.append({"name": h, "kind": table["cols"][c]["kind"], "at": {str(t): c}, "off": False})


def _natural(name: str) -> list:
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", name.lower())]


def read(desk: Desk) -> dict:
    found = []
    for i, (path, ext, name) in enumerate(desk.files):
        desk.say(0.9 * i / max(1, len(desk.files)), f"Reading {name}")
        got = [d for t in Read.of(desk.content(path, ext, name)).tables if (d := data_of(t, line(t.title or t.name or "", 60), totals(t)))]
        if not got and len(desk.files) == 1:
            raise UserError("There is no table with columns in this file.")
        found.append((name, got))
    if not any(got for _, got in found):
        raise UserError("There is no table with columns in these files.")
    months = [month_of(n) for n, _ in found]
    if len(found) > 1 and all(months) and len(set(months)) == len(months):                   # January before February, whatever the names begin with
        found = [f for _, f in sorted(zip(months, found), key=lambda p: p[0])]
    elif len(found) > 1:
        found = sorted(found, key=lambda f: _natural(f[0]))
    tables = [{"file": name, "sheet": d["name"] if len(got) > 1 else "", "heads": [line(h, 60) for h in d["heads"]][:COLUMNS], "cols": d["cols"][:COLUMNS], "rows": [r[:COLUMNS] for r in d["rows"]], "cut": d["cut"], "off": False}
              for name, got in found for d in got]
    main = max(range(len(tables)), key=lambda t: (sum(_near(tables[t], x) for x in tables), len(tables[t]["rows"]), -t))      # the one most others look like
    for t in tables:
        t["off"] = not _near(tables[main], t)
    if sum(not t["off"] for t in tables) == 1 and len(tables) > 1:
        for t in tables:                                        # nothing alike: the user has to say
            t["off"] = len(t["heads"]) < 2 and t is not tables[main]
    state = {"tables": tables, "columns": [], "source": True, "once": False, "by": None, "order": None, "empty": [n for n, got in found if not got]}
    return {**state, "columns": _columns(tables)}


def _near(a: dict, b: dict) -> bool:
    """Two tables of the same kind: at least half of the names of the smaller one are in the other"""
    hits = sum(any(_like(x, y) >= 0.8 for y in b["heads"]) for x in a["heads"])
    return hits >= max(1, (min(len(a["heads"]), len(b["heads"])) + 1) // 2)


def _columns(tables: list) -> list:
    out = []
    for t, table in enumerate(tables):
        if not table["off"]:
            _place(out, table, t)
    return out


# ── the joined table ─────────────────────────────────────────────────────────────────────────────
def _value(v):
    return datetime.date.fromisoformat(v["d"]) if isinstance(v, dict) else v


def joined(state: dict) -> tuple:
    """(rows, how many stood there twice, how many were too many). A row: (table, [values])"""
    cols, rows, seen, twice = [c for c in state["columns"] if not c["off"]], [], Counter(), 0
    for t, table in enumerate(state["tables"]):
        if table["off"]:
            continue
        at = [c["at"].get(str(t), -1) for c in cols]
        for r in table["rows"]:
            row = [r[c] if c >= 0 else None for c in at]
            if all(v is None for v in row):
                continue
            key = tuple(v["d"] if isinstance(v, dict) else v for v in row)
            seen[key] += 1
            if seen[key] > 1:
                twice += 1
                if state["once"]:
                    continue
            rows.append((t, [_value(v) for v in row]))
    if state["order"] is not None and (i := _spot(state, state["order"])) is not None:
        rows.sort(key=lambda r: _rank(r[1][i]))
    return rows[:MOST], twice, max(0, len(rows) - MOST)


def _rank(v) -> tuple:
    """Dates, then numbers, then words, and empty cells at the end"""
    if v is None:
        return 3, 0
    return (0, v) if isinstance(v, datetime.date) else (2, _natural(v)) if isinstance(v, str) else (1, v)


def _spot(state: dict, n):
    """Where column n stands in the result, None when it is left out"""
    if not isinstance(n, int) or not 0 <= n < len(state["columns"]) or state["columns"][n]["off"]:
        return None
    return sum(not c["off"] for c in state["columns"][:n])


def _look_of(state: dict, col: dict) -> dict:
    """Digits and unit of a column, from the tables it comes from"""
    mine = [state["tables"][int(t)]["cols"][c] for t, c in col["at"].items() if not state["tables"][int(t)]["off"]]
    numbers = [k for k in mine if k["kind"] == "number"]
    unit = Counter(k["unit"] for k in numbers).most_common(1)[0][0] if numbers else ""
    digits = max((k["digits"] for k in numbers), default=0)
    return {"digits": 2 if digits == 1 and not unit else digits, "unit": unit if len({k["unit"] for k in numbers}) == 1 else "", "grouped": any(k["grouped"] for k in numbers), "code": any(k["code"] for k in numbers)}


def _names(state: dict) -> list:
    """What the column with the source says: the file, and the sheet when there are several"""
    stems = [Path(t["file"]).stem if t["file"].count(".") else t["file"] for t in state["tables"]]
    several = len({s for s, t in zip(stems, state["tables"]) if not t["off"]}) == 1 and sum(not t["off"] for t in state["tables"]) > 1
    out = [t["sheet"] if several and t["sheet"] else s + (f", {t['sheet']}" if t["sheet"] and sum(x["file"] == t["file"] and not x["off"] for x in state["tables"]) > 1 else "") for s, t in zip(stems, state["tables"])]
    seen, names = Counter(), []
    for x in out:
        seen[x] += 1
        names.append(line(x, 60) if seen[x] == 1 else f"{line(x, 60)} ({seen[x]})")
    return names


def _groups(rows: list, key, sums: list) -> list:
    """[(label, count, [sum of each column])] in the order they come"""
    out = {}
    for r in rows:
        g = out.setdefault(key(r), [0, [0.0] * len(sums)])
        g[0] += 1
        for k, i in enumerate(sums):
            v = r[1][i]
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                g[1][k] += v
    return [(k, n, [round(x, 6) for x in s]) for k, (n, s) in out.items()]


def _plain(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


def _book(state: dict, rows: list, w: dict, marks: str, lang: str) -> tuple:
    """(sheets, the sums as the window shows them)"""
    cols, names = [c for c in state["columns"] if not c["off"]], _names(state)
    looks = [_look_of(state, c) for c in cols]
    adds = [i for i, (c, k) in enumerate(zip(cols, looks)) if not k["code"] and k["unit"] != "%" and _adds(rows, i)]
    front = int(state["source"])
    main = sheets.Sheet(w["sheet"], w["sheet"], LOOK.font, gridlines=False, freeze=1)
    numeric = [any(isinstance(r[1][i], (int, float)) for r in rows[:400]) for i in range(len(cols))]
    dates = [not n and any(isinstance(r[1][i], datetime.date) for r in rows[:400]) for i, n in enumerate(numeric)]
    main.rows.append([*([work._head(w["source"], False)] if front else []), *[work._head(c["name"], numeric[i], center=dates[i]) for i, c in enumerate(cols)]])
    for t, r in rows:
        main.rows.append([*([work._box(names[t], "text", marks)] if front else []), *[work._box(v, "number", marks, _digits(v, k), k["unit"], k["grouped"]) for v, k in zip(r, looks)]])
    last = len(rows) + 1
    if adds and rows:
        out = [sheets.Box(size=LOOK.size, ink=LOOK.ink) for _ in main.rows[0]]
        for i in adds:
            at = sheets.letter(front + i)
            out[front + i] = work._box(round(sum(r[1][i] for r in rows if isinstance(r[1][i], (int, float))), 6), "number", marks, looks[i]["digits"], looks[i]["unit"], looks[i]["grouped"])
            out[front + i].formula = f"=SUM({at}2:{at}{last})"
        for b in out:
            b.bold, b.top = True, ("thin", LOOK.ink)
        if front or 0 not in adds:
            out[0].text = out[0].value = w["total"]
        main.rows.append(out)
    if len(rows) > 2:
        main.filter = 0, 0, len(rows), len(main.rows[0]) - 1
    work._lay(main, 44)
    made, shown = [main], []
    area = lambda i: f"'{w['sheet']}'!${sheets.letter(i)}$2:${sheets.letter(i)}${last}"
    parts = []
    if front and sum(not t["off"] for t in state["tables"]) > 1:
        parts.append((w["by_file"], w["source"], _groups(rows, lambda r: names[r[0]], adds), lambda g: f"{area(0)},{{x}}", False))
    if (i := _spot(state, state["by"])) is not None:
        if dates[i]:
            groups = sorted(_groups(rows, lambda r: r[1][i].strftime("%Y-%m") if isinstance(r[1][i], datetime.date) else "", adds), key=lambda g: g[0] or "9")
        else:
            groups = sorted(_groups(rows, lambda r: work.plain(r[1][i]), adds), key=lambda g: (not g[0], _natural(g[0])))
        parts.append((w["by_month"] if dates[i] else w["by"].format(x=cols[i]["name"]), w["month"] if dates[i] else cols[i]["name"], groups, None, dates[i]))
    for title, head, groups, _, by_month in parts:
        s = sheets.Sheet(line(re.sub(r"[\[\]:*?/\\']", " ", title), 31), title, LOOK.font, gridlines=False, freeze=1)
        s.rows.append([work._head(head, False), work._head(w["rows"], True), *[work._head(cols[k]["name"], True) for k in adds]])
        col = 0 if title == w["by_file"] else front + (_spot(state, state["by"]) or 0)
        for r, (label, n, values) in enumerate(groups, 2):
            safe = bool(label) and not re.search(r"[*?~]|^[<>=]", label) and len(label) < 200 and (title == w["by_file"] or by_month or not numeric[col - front])
            line_ = [work._box(label or w["none"], "text", marks), work._box(n, "number", marks, 0)]
            if safe and not by_month:
                line_[1].formula = f"=COUNTIF({area(col)},$A{r})"
            for k, v in zip(adds, values):
                b = work._box(v, "number", marks, looks[k]["digits"], looks[k]["unit"], looks[k]["grouped"])
                if safe and by_month:
                    y, m = map(int, label.split("-"))
                    b.formula = f'=SUMIFS({area(front + k)},{area(col)},">="&DATE({y},{m},1),{area(col)},"<"&DATE({y},{m + 1},1))'
                elif safe:
                    b.formula = f"=SUMIF({area(col)},$A{r},{area(front + k)})"
                line_.append(b)
            s.rows.append(line_)
        if len(groups) > 1:
            whole = [work._box(w["total"], "text", marks), work._box(sum(g[1] for g in groups), "number", marks, 0), *[work._box(round(sum(g[2][j] for g in groups), 6), "number", marks, looks[k]["digits"], looks[k]["unit"], looks[k]["grouped"]) for j, k in enumerate(adds)]]
            for c, b in enumerate(whole):
                b.bold, b.top = True, ("thin", LOOK.ink)
                if c:
                    b.formula = f"=SUM({sheets.letter(c)}2:{sheets.letter(c)}{len(groups) + 1})"
            s.rows.append(whole)
        work._lay(s, 44)
        made.append(s)
        shown.append({"title": title, "heads": [head, w["rows"], *[cols[k]["name"] for k in adds]], "rows": [[b.text for b in r] for r in s.rows[1:SHOWN + 1]], "more": max(0, len(s.rows) - 1 - SHOWN)})
    return made, shown


def _digits(v, look: dict) -> int:
    """What stands in the file must not be rounded in the window: 0.125 in a column with two digits"""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return 0
    x = v * 100 if look["unit"] == "%" else v
    own = len(f"{x:.6f}".rstrip("0").split(".")[1])
    return look["digits"] if own <= look["digits"] else own


def _adds(rows: list, i: int) -> bool:
    values = [r[1][i] for r in rows if r[1][i] is not None]
    numbers = sum(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values)
    return numbers > 0 and numbers >= 0.8 * len(values)


def build(desk: Desk, state: dict) -> Made:
    lang, n = desk.lang, desk.cache.get("n", 0)
    w, marks = JOIN[lang], ",." if lang == "en" else "\u00a0,"
    rows, twice, over = joined(state)
    on = [t for t in state["tables"] if not t["off"]]
    names, cols = _names(state), [c for c in state["columns"] if not c["off"]]
    looks = [_look_of(state, c) for c in cols]
    cell = lambda v, k: work._box(v, "number", marks, _digits(v, k), k["unit"], k["grouped"]).text
    view = {"tables": [{"file": t["file"], "sheet": t["sheet"], "rows": len(t["rows"]), "heads": t["heads"], "off": t["off"]} for t in state["tables"]],
            "columns": [{"name": c["name"], "kind": c["kind"], "off": c["off"], "at": [c["at"].get(str(t), -1) for t in range(len(state["tables"]))], "in": sum(not state["tables"][int(t)]["off"] for t in c["at"])} for c in state["columns"]],
            "count": len(rows), "files": len({t["file"] for t in on}), "on": len(on), "twice": twice, "once": state["once"], "source": state["source"], "by": state["by"], "order": state["order"],
            "heads": [*([w["source"]] if state["source"] else []), *[c["name"] for c in cols]], "right": [*([False] if state["source"] else []), *[any(isinstance(r[1][i], (int, float)) for r in rows[:SHOWN]) for i in range(len(cols))]],
            "sample": [[*([names[t]] if state["source"] else []), *[cell(v, k) for v, k in zip(r, looks)]] for t, r in rows[:SHOWN]], "sums": []}
    warnings = [f"{x} holds no table." for x in state["empty"]]
    if over:
        warnings.append(f"The table is very long. Only its first {MOST} rows are in the file.")
    if not rows or not cols:
        return Made(view, warnings=warnings)
    made, view["sums"] = _book(state, rows, w, marks, lang)
    stems = {Path(t["file"]).stem for t in on}
    title = file_name(f"{w['title']}" if len(stems) > 1 else f"{next(iter(stems))} - {w['title'].lower()}", "tables")
    workbook.write(made, out := desk.folder / f"join{n}.xlsx", title)
    return Made(view, out, f"{title}.xlsx", "xlsx", sheets=preview(made), warnings=warnings)


def act(desk: Desk, state: dict, a: dict) -> dict:
    do, n, c, tables, columns = a["do"], a.get("n"), a.get("column"), state["tables"], state["columns"]
    if do == "switch" and isinstance(n, int) and 0 <= n < len(tables):
        new = [{**t, "off": not t["off"]} if i == n else t for i, t in enumerate(tables)]
        if all(t["off"] for t in new):
            raise UserError("At least one table has to stay.")
        if new[n]["off"]:                                       # its places are forgotten, columns only it had go too
            left = [{**x, "at": {t: k for t, k in x["at"].items() if t != str(n)}} for x in columns]
            keep = [i for i, x in enumerate(left) if x["at"]]
        else:
            left = [{**x, "at": dict(x["at"])} for x in columns]
            _place(left, new[n], n)
            keep = list(range(len(left)))
        move = lambda i: keep.index(i) if i in keep else None
        return {**state, "tables": new, "columns": [left[i] for i in keep], "by": move(state["by"]), "order": move(state["order"])}
    if do in ("source", "once"):
        return {**state, do: not state[do]}
    if do in ("by", "order"):
        return {**state, do: c if isinstance(c, int) and 0 <= c < len(columns) else None}
    if not isinstance(n, int) or not 0 <= n < len(columns):
        raise UserError("This is not possible here.")
    if do == "column":
        if columns[n]["off"] is False and sum(not x["off"] for x in columns) == 1:
            raise UserError("At least one column has to stay.")
        return {**state, "columns": [{**x, "off": not x["off"]} if i == n else x for i, x in enumerate(columns)]}
    if do == "name" and (text := line(a.get("text"), 60)):
        return {**state, "columns": [{**x, "name": text} if i == n else x for i, x in enumerate(columns)]}
    if do == "place" and isinstance(t := a.get("row"), int) and 0 <= t < len(tables) and not tables[t]["off"] and isinstance(c, int) and -1 <= c < len(tables[t]["heads"]):
        key, new = str(t), [{**x, "at": dict(x["at"])} for x in columns]
        gone = new[n]["at"].pop(key, None)
        if c >= 0:
            for x in new:                                       # it cannot stand in two columns
                if x["at"].get(key) == c:
                    del x["at"][key]
            new[n]["at"][key] = c
        if gone is not None and gone != c and len(new) < COLUMNS:       # what stood here before gets a column of its own again
            new.append({"name": tables[t]["heads"][gone], "kind": tables[t]["cols"][gone]["kind"], "at": {key: gone}, "off": False})
        keep = [i for i, x in enumerate(new) if x["at"] or i == n]
        move = lambda i: keep.index(i) if i in keep else None
        return {**state, "columns": [new[i] for i in keep], "by": move(state["by"]), "order": move(state["order"])}
    if do == "into" and isinstance(c, int) and 0 <= c < len(columns) and c != n:             # two columns are one
        if set(columns[n]["at"]) & set(columns[c]["at"]):
            raise UserError("These two columns stand side by side in the same file, so they cannot become one.")
        new = [{**x, "at": {**x["at"], **columns[n]["at"]}} if i == c else x for i, x in enumerate(columns)]
        move = lambda i: None if i is None else c - (c > n) if i == n else i - (i > n)
        return {**state, "columns": [x for i, x in enumerate(new) if i != n], "by": move(state["by"]), "order": move(state["order"])}
    if do == "move" and isinstance(c, int) and 0 <= c < len(columns):
        order = [i for i in range(len(columns)) if i != n]
        order.insert(c, n)
        move = lambda i: order.index(i) if i is not None else None
        return {**state, "columns": [columns[i] for i in order], "by": move(state["by"]), "order": move(state["order"])}
    raise UserError("This is not possible here.")


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    names = [c["name"] for c in state["columns"]]
    pick = {"enum": list(dict.fromkeys(names))}

    def column(a, key="column"):
        if a.get(key) not in names:
            raise UserError("There is no such column.")
        return names.index(a[key])

    def one(do, says, **more):
        def run(state, a):
            i = column(a)
            return act(desk, state, {"do": do, **({"column": i} if do in ("by", "order") else {"n": i}), **{k: a.get(v) for k, v in more.items()}}), f"{says}: {a['column']}" + (f" → {a.get(more['text'])}" if "text" in more else "")
        return run

    def into(state, a):
        return act(desk, state, {"do": "into", "n": column(a), "column": column(a, "other")}), f"{a['column']} → {a['other']}"

    def shown(on):
        def run(state, a):
            hits = [i for i in rows_of(told, a) if state["tables"][i]["off"] is on]
            for i in hits:
                state = act(desk, state, {"do": "switch", "n": i})
            return state, f"{'Added' if on else 'Left out'}: {named(told, hits)}"
        return run

    def once(state, a):
        return {**state, "once": True}, "Rows that stand there twice are in the table once."
    told = Talk("Tables of several files that become one table.", [f"{t['file']}{', ' + t['sheet'] if t['sheet'] else ''} | {len(t['rows'])} rows" + (" | left out" if t["off"] else "") for t in state["tables"]],
                [Do("sums", "adds a sheet with sums for each value of a column, for a date for each month", {"column": pick}, one("by", "Sums by"), f'"column":"{names[0]}"'), Do("sort", "sorts the rows by a column", {"column": pick}, one("order", "Sorted by"), f'"column":"{names[0]}"'),
                 Do("rename", "gives a column another name", {"column": pick, "name": WORD}, one("name", "Renamed", text="name"), f'"column":"{names[0]}","name":"Date"'), Do("column", "leaves a column out, or takes it back in", {"column": pick}, one("column", "Changed"), f'"column":"{names[-1]}"'),
                 Do("same", "two columns with different names mean the same and become one", {"column": pick, "other": pick}, into, f'"column":"{names[-1]}","other":"{names[0]}"'), Do("without", "leaves files out", {"rows": WORD}, shown(False), '"rows":"March"'), Do("with", "takes files back in", {"rows": WORD}, shown(True), '"rows":"March"'),
                 Do("once", "takes out rows that stand there twice", {}, once)], f"COLUMNS: {' | '.join(names)}", file=False)
    return told
