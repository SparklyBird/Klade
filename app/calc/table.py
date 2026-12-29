"""Tables of documents, ready to calculate with"""
import re
from typing import Optional

MOST = 5000                                         # rows


def _line(text, limit: int) -> str:
    return " ".join(str(text or "").split())[:limit]


def data_of(t, name: str, gone=()) -> Optional[dict]:
    """A table as plain JSON: {"name", "heads", "cols": [{"kind", "digits", "unit", "grouped"}], "rows"}. gone: rows that are left out, like totals"""
    heads = [_line(h, 60) for h in t.heads]
    where = [i for i in range(len(t.body)) if i not in gone and any(c is not None and c.text.strip() for c in t.body[i])]
    if not any(heads) and len(where) > 1 and all(c is not None and c.text.strip() and not re.search(r"\d", c.text) for c in t.body[where[0]]):
        heads, where = [_line(c.text, 60) for c in t.body[where[0]]], where[1:]
    if not where or len(heads) < 1:
        return None

    def cell(r, c):
        box, v = t.body[r][c], t.values[r][c]
        if box is None:                                         # merged downwards: a department beside all its people
            up = next((k for k in range(r - 1, -1, -1) if t.body[k][c] is not None), None)
            return cell(up, c) if up is not None and t.body[up][c].rows > r - up and t.values[up][c].number is None else None
        if v is not None and v.number is not None:
            raw = box.raw if isinstance(box.raw, (int, float)) else None
            return raw if raw is not None else v.number / 100 if v.unit == "%" else v.number
        if v is not None and v.date is not None:
            return {"d": v.date.isoformat()}
        return _line(box.text, 500) or None
    rows = [[cell(r, c) for c in range(len(heads))] for r in where[:MOST]]
    names, out = set(), []
    for i, h in enumerate(heads):
        h, n = h.replace("[", "(").replace("]", ")") or f"Column {i + 1}", 1
        first = h
        while h.lower() in names:
            n += 1
            h = f"{first} ({n})"
        names.add(h.lower())
        out.append(h)
    cols = [{"kind": k.kind, "digits": min(k.digits, 6), "unit": k.unit, "grouped": k.grouped and not k.code, "code": k.code} for k in t.columns]
    return {"name": name, "heads": out, "cols": cols, "rows": rows, "cut": len(where) > MOST}


def by_numbers(formula: str, heads: list) -> str:
    """The model names columns as c1, c2: they get their real names"""
    return re.sub(r"\bc(\d+)\b", lambda m: f"[{heads[int(m[1]) - 1]}]" if 0 < int(m[1]) <= len(heads) else m[0], re.sub(r"\[c(\d+)\]", r"c\1", formula))
