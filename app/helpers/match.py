"""Two lists that should say the same: the ledger and the statement of a supplier, stock and warehouse, last month's list and this one.
Klade finds the column that names each row and the column with the amount by comparing the values, and shows what is only in one list
and where the amounts differ. No model takes part."""
from collections import Counter
from pathlib import Path

from ..convert import workbook
from ..convert.sheets import letter
from ..convert.suit import Read
from ..util import UserError, file_name
from .base import Col, Desk, Made, heads_and_rows, preview, table_sheet
from .talk import Do, Talk
from .invoices import amount
from .paid import _plain
from .words import MATCH

MOST, SHOWN, NEAR = 20_000, 300, 0.005


def _tables(desk: Desk, path: Path, ext: str, name: str) -> list:
    """[{"name", "heads", "rows": [[text]], "numbers": [columns]}], the largest first"""
    out = []
    for t in Read.of(desk.content(path, ext, name)).tables:
        if len(t.columns) < 1 or not t.body:
            continue
        heads, rows = heads_and_rows(t)
        if rows:
            out.append({"name": name, "heads": heads, "rows": rows, "numbers": [i for i, c in enumerate(t.columns) if c.kind == "number"]})
    return sorted(out, key=lambda t: -len(t["rows"]) * len(t["heads"]))


def _values(t: dict, c: int) -> list:
    return [_plain(r[c]).lstrip("0") for r in t["rows"]]


def _alike(a: str, b: str) -> bool:
    a, b = _plain(a), _plain(b)
    return bool(a and b) and (a == b or min(len(a), len(b)) >= 4 and (a.startswith(b[:6]) or b.startswith(a[:6])))


def _key(a: dict, b: dict) -> tuple:
    """The two columns whose values name the rows, or (-1, -1)"""
    best = (0.0, -1, -1)
    right = [(j, set(filter(None, v)), len(list(filter(None, v)))) for j in range(len(b["heads"])) for v in [_values(b, j)]]
    for i in range(len(a["heads"])):
        v = [x for x in _values(a, i) if x]
        left = set(v)
        if len(left) < 2:
            continue
        for j, other, count in right:
            if len(other) < 2:
                continue
            both = len(left & other) / min(len(left), len(other))
            own = min(len(left) / len(v), len(other) / count)          # a column with the same word in every row names nothing
            full = min(len(v) / len(a["rows"]), count / len(b["rows"]))
            score = both * own * full * (0.6 if i in a["numbers"] and j in b["numbers"] and any("," in r[i] or "." in r[i] for r in a["rows"]) else 1) + 0.05 * _alike(a["heads"][i], b["heads"][j])
            if both >= 0.15 and score > best[0] + 1e-9:
                best = (score, i, j)
    return best[1:]


def _amounts(a: dict, b: dict, key: tuple) -> tuple:
    """The two columns with the amounts: the ones that agree most often in rows with the same name"""
    pairs = []
    if key[0] >= 0:
        there = {}
        for r, k in enumerate(_values(b, key[1])):
            there.setdefault(k, r)
        pairs = [(r, there[k]) for r, k in enumerate(_values(a, key[0])) if k and k in there][:2000]
    left = {i: [amount(r[i]) for r in a["rows"]] for i in a["numbers"] if i != key[0]}
    right = {j: [amount(r[j]) for r in b["rows"]] for j in b["numbers"] if j != key[1]}
    best = (-1.0, -1, -1)
    for i, x in left.items():
        for j, y in right.items():
            if pairs:
                hits = sum(x[p] is not None and y[q] is not None and abs(abs(x[p]) - abs(y[q])) < NEAR for p, q in pairs) / len(pairs)
            else:
                hits = sum((Counter(abs(v) for v in x if v) & Counter(abs(v) for v in y if v)).values()) / max(1, min(len(x), len(y)))
            score = hits + 0.1 * _alike(a["heads"][i], b["heads"][j]) + 0.001 * i
            if score > best[0]:
                best = (score, i, j)
    return best[1:]


# ── the comparison ───────────────────────────────────────────────────────────────────────────────
def compare(a: dict, b: dict, key: tuple, sum_: tuple) -> dict:
    """{"same": [([rows of a], [rows of b])], "other": [...], "a": [rows only there], "b": [...], "turned": the signs are the other way round}"""
    x = [amount(r[sum_[0]]) if sum_[0] >= 0 else None for r in a["rows"]]
    y = [amount(r[sum_[1]]) if sum_[1] >= 0 else None for r in b["rows"]]
    if key[0] < 0:                                              # by the amount alone
        free, same, only = {}, [], []
        for r, v in enumerate(y):
            free.setdefault(None if v is None else round(v, 2), []).append(r)
        turned = sum(-v in free for v in {round(v, 2) for v in x if v}) > sum(v in free for v in {round(v, 2) for v in x if v})
        for r, v in enumerate(x):
            there = free.get(round(-v if turned else v, 2)) if v is not None else None
            if there:
                same.append(([r], [there.pop(0)]))
            else:
                only.append(r)
        return {"same": same, "other": [], "a": only, "b": sorted(r for rows in free.values() for r in rows), "turned": turned}
    left, right = {}, {}
    for t, c, out in ((a, key[0], left), (b, key[1], right)):
        for r, k in enumerate(_values(t, c)):
            out.setdefault(k or f"\u0000{r}{id(out)}", []).append(r)          # an empty name is no name
    both = [k for k in left if k in right]
    add = lambda values, rows: round(sum(values[r] or 0 for r in rows), 2)
    sums = {k: (add(x, left[k]), add(y, right[k])) for k in both}
    turned = sum(p and abs(p + q) < NEAR for p, q in sums.values()) > sum(bool(p) and abs(p - q) < NEAR for p, q in sums.values())
    out = {"same": [], "other": [], "a": sorted(r for k in left if k not in right for r in left[k]), "b": sorted(r for k in right if k not in left for r in right[k]), "turned": turned}
    for k in both:
        p, q = sums[k]
        fits = sum_[0] < 0 or sum_[1] < 0 or abs(p - (-q if turned else q)) < NEAR
        out["same" if fits else "other"].append((left[k], right[k]))
    return out


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def read(desk: Desk) -> dict:
    found = []
    for i, (path, ext, name) in enumerate(desk.files[:2]):
        desk.say(0.4 * i, f"Reading {name}")
        got = _tables(desk, path, ext, name)
        if not got:
            raise UserError(f"{name} holds no table.")
        found.append(got)
    if len(found) == 1:
        if len(found[0]) < 2:
            raise UserError("Two lists are needed: two files, or one file with two tables.")
        a, b = found[0][:2]
        a, b = {**a, "name": f"{a['name']} (1)"}, {**b, "name": f"{b['name']} (2)"}
    else:                                                       # of several tables the two that fit together
        a, b = max(((x, y) for x in found[0][:6] for y in found[1][:6]), key=lambda p: (_key(*p)[0] >= 0, len(p[0]["rows"]) + len(p[1]["rows"])))
    cut = max(len(a["rows"]), len(b["rows"])) > MOST
    a, b = {**a, "rows": a["rows"][:MOST]}, {**b, "rows": b["rows"][:MOST]}
    desk.say(0.9, "Comparing")
    key = _key(a, b)
    sum_ = _amounts(a, b, key)
    if key[0] < 0 and sum_[0] < 0:
        raise UserError("These two lists have no column in common, neither numbers nor names nor amounts.")
    return {"a": a, "b": b, "key": list(key), "sum": list(sum_), "cut": cut}


def build(desk: Desk, state: dict) -> Made:
    say, a, b, key, sum_ = MATCH[desk.lang], state["a"], state["b"], tuple(state["key"]), tuple(state["sum"])
    got = compare(a, b, key, sum_)
    if a["name"] == b["name"]:
        a, b = {**a, "name": f"{a['name']} (1)"}, {**b, "name": f"{b['name']} (2)"}
    names = [Path(t["name"]).stem if t["name"].count(".") else t["name"] for t in (a, b)]
    value = lambda t, c, r: amount(t["rows"][r][c]) if c >= 0 else None
    total = lambda t, c, rows: round(sum(value(t, c, r) or 0 for r in rows), 2)
    head = lambda t, c, other: t["heads"][c] if c >= 0 else other
    words = {c: sum(sum(x.isalpha() for x in r[c]) for r in a["rows"][:200]) for c in range(len(a["heads"])) if c not in (key[0], sum_[0], *a["numbers"])}
    more = [max(words, key=words.get)] if any(words.values()) else []                        # one more column, so people know what the row is about
    label = lambda i: a["rows"][i][key[0]] if key[0] >= 0 else ""
    pair = lambda left, right: [label(left[0]), *(a["rows"][left[0]][c] for c in more), total(a, sum_[0], left), total(b, sum_[1], right)]
    flip = -1 if got["turned"] else 1

    cols = [Col(head(a, key[0], say["row"]), wide=36), *(Col(a["heads"][c], wide=36) for c in more), Col(names[0][:40], "money", total=True, wide=24), Col(names[1][:40], "money", total=True, wide=24)]
    m = len(cols)
    sheets = []
    if got["other"]:
        rows = [[*(p := pair(*x)), round(p[-2] - flip * p[-1], 2)] for x in got["other"]]
        at = lambda r: f"={letter(m - 2)}{r + 2}{'+' if got['turned'] else '-'}{letter(m - 1)}{r + 2}"
        sheets.append(table_sheet(say["other"], [*cols, Col(say["off"], "money", total=True)], rows, total=say["sum"], formulas={(r, m): at(r) for r in range(len(rows))}))
    for t, side, rows, s in ((a, "a", got["a"], sum_[0]), (b, "b", got["b"], sum_[1])):
        if rows:
            columns = [Col(h, "money" if c == s else "text", total=c == s, wide=40) for c, h in enumerate(t["heads"])]
            sheets.append(table_sheet(say["only"].format(x=1 if side == "a" else 2), columns, [[value(t, c, r) if c == s else t["rows"][r][c] for c in range(len(t["heads"]))] for r in rows], total=say["sum"] if s >= 0 else ""))
    if got["same"]:
        sheets.append(table_sheet(say["same"], cols if sum_[0] >= 0 and sum_[1] >= 0 else cols[:-2], [pair(*x) if sum_[0] >= 0 and sum_[1] >= 0 else pair(*x)[:-2] for x in got["same"]], total=say["sum"] if sum_[0] >= 0 and sum_[1] >= 0 else ""))
    workbook.write(sheets, out := desk.folder / f"match{desk.cache.get('n', 0)}.xlsx", say["title"])
    whole = [total(t, c, range(len(t["rows"]))) if c >= 0 else None for t, c in ((a, sum_[0]), (b, sum_[1]))]
    view = {"names": [a["name"], b["name"]], "heads": [a["heads"], b["heads"]], "numbers": [a["numbers"], b["numbers"]], "key": list(key), "sum": list(sum_), "turned": got["turned"],
            "count": {k: len(got[k]) for k in ("same", "other", "a", "b")}, "whole": whole, "off": round(whole[0] - flip * whole[1], 2) if None not in whole else None,
            "only": [total(a, sum_[0], got["a"]) if sum_[0] >= 0 else None, total(b, sum_[1], got["b"]) if sum_[1] >= 0 else None], "about": a["heads"][more[0]] if more else "",
            "other": [{"name": label(l[0]), "more": a["rows"][l[0]][more[0]] if more else "", "a": total(a, sum_[0], l), "b": total(b, sum_[1], r), "off": round(total(a, sum_[0], l) - flip * total(b, sum_[1], r), 2), "rows": max(len(l), len(r))} for l, r in got["other"][:SHOWN]],
            "alone": [[[value(t, c, r) if c == s else x for c, x in enumerate(t["rows"][r])] for r in rows[:SHOWN]] for t, s, rows in ((a, sum_[0], got["a"]), (b, sum_[1], got["b"]))], "same": [{"name": label(l[0]), "more": a["rows"][l[0]][more[0]] if more else "", "a": total(a, sum_[0], l) if sum_[0] >= 0 else None} for l, _ in got["same"][:SHOWN]]}
    if view["off"] is not None:                                 # what the difference is made of
        view["parts"] = [round(sum(total(a, sum_[0], l) - flip * total(b, sum_[1], r) for l, r in got["other"]), 2), view["only"][0], round(-flip * view["only"][1], 2)]
    warnings = [f"Only the first {MOST} rows of each list were compared."] if state.get("cut") else []
    return Made(view, out, f"{file_name(say['title'], 'lists')}.xlsx", "xlsx", preview(sheets), warnings=warnings)


def act(desk: Desk, state: dict, a: dict) -> dict:
    side, c = a.get("n"), a.get("column")
    if a["do"] in ("key", "sum") and side in (0, 1) and isinstance(c, int) and -1 <= c < len(state["ab"[side]]["heads"]):
        new = list(state[a["do"]])
        new[side] = c
        if c < 0:
            new = [-1, -1]
        elif new[1 - side] < 0:                                 # the other list needs one too
            other = state["ab"[1 - side]]["heads"]
            new[1 - side] = next((i for i, h in enumerate(other) if _alike(h, state["ab"[side]]["heads"][c])), 0 if a["do"] == "key" else (state["ab"[1 - side]]["numbers"] or [0])[-1])
        state = {**state, a["do"]: new}
        if state["key"][0] < 0 and state["sum"][0] < 0:
            raise UserError("Choose at least one column to compare.")
        return state
    raise UserError("This is not possible here.")

# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    heads = [state["ab"[i]]["heads"] for i in (0, 1)]
    view = desk.cache.get("view") or {}

    def column(which, says):
        def run(state, a):
            side = 0 if a.get("list") == "first" else 1
            if a.get("column") not in heads[side]:
                raise UserError("This list has no such column.")
            return act(desk, state, {"do": which, "n": side, "column": heads[side].index(a["column"])}), f"{says}: {a['column']}"
        return run
    names = {"enum": list(dict.fromkeys([*heads[0], *heads[1]]))}
    count_ = view.get("count", {})
    return Talk("Two lists that are compared row by row.", [], [Do("key", "compares by this column, a number or a name", {"list": {"enum": ["first", "second"]}, "column": names}, column("key", "Compared by"), f'"list":"first","column":"{heads[0][0]}"'),
                Do("sum", "takes the amounts from this column", {"list": {"enum": ["first", "second"]}, "column": names}, column("sum", "Amounts from"), f'"list":"second","column":"{heads[1][0]}"')],
                f"FIRST LIST {state['a']['name']}: {' | '.join(heads[0])}\nSECOND LIST {state['b']['name']}: {' | '.join(heads[1])}\nRESULT: {count_.get('same', 0)} rows are the same, {count_.get('other', 0)} have different amounts, {count_.get('a', 0)} are only in the first list, {count_.get('b', 0)} only in the second")
