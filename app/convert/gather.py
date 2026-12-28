"""A table out of the words of a document. The model reads it part by part and copies, Klade looks up every cell in that part: what does
not stand there stays empty."""
import re

from ..llm import LLM
from ..summarize.verify import held, pool_of
from .pieces import Content

MOST_ROWS, MOST_PARTS = 600, 40
SYSTEM = """You make one table for the user from a document.
Rules:
- The WISH says what the rows and columns are. When it wants something "for each" thing, the first column names that thing and every row repeats it.
- Every cell is copied from the TEXT, letter by letter, and short: a name, a number with its unit, a few words. An empty string when the TEXT does not say it.
- Nothing calculated, no totals, nothing you only know from somewhere else.
- "title" is a short name for the table and "columns" are the names of the columns, both in the language of the wish.
- Reply with ONE JSON object only."""


def _lines(content: Content) -> list:
    out = []
    for p in content.pieces:
        if p.kind == "table" and p.grid:
            out += [" | ".join(" ".join(c.text.split()) if c is not None else "" for c in r) for r in p.grid.rows]
        elif p.text or p.parts:
            out.append(("## " if p.kind in ("heading", "title") else "") + f"{p.label} {p.text or ' | '.join(p.parts)}".strip())
    return [x for x in out if x.strip(" |")]


def _parts(lines: list, room: int) -> list:
    out, some, size = [], [], 0
    for x in (y[i:i + room] for y in lines for i in range(0, len(y), room)):
        if some and size + len(x) > room:
            out.append("\n".join(some))
            some, size = some[-2:] if sum(map(len, some[-2:])) < room // 6 else [], 0        # a few lines twice, so nothing is cut in two
            size = sum(map(len, some))
        some.append(x)
        size += len(x) + 1
    return [*out, "\n".join(some)] if some else out


def _words(text: str) -> list:
    return re.findall(r"[^\W_]+", text.lower())


def _stands(cell: str, pool: set, stems: set, whole: str) -> bool:
    """Whether the document says it. Words may end differently, numbers may only be written differently: 1240 for 1 240."""
    if re.search(rf"(?<!\w)(?<!\d[.,]){re.escape(' '.join(cell.lower().split()))}(?!\w)(?![.,]\d)", whole):
        return True
    if re.search(r"\d", cell) and not held(cell, pool) and not (re.fullmatch(r"-?[\d\s]+", cell) and held(f"{cell},00", pool)):
        return False
    words = [w for w in _words(cell) if not w.isdigit()]
    if not words:                                               # the 8 of U8 is no 8
        return sum(c.isdigit() for c in cell) > 2
    return sum(w[:5] in stems for w in words) >= 0.75 * len(words)


def table(content: Content, llm: LLM, wish: str, progress=lambda text: None, columns=()) -> tuple:
    """({"title", "heads", "rows"}, how many cells were left empty because the document does not say them)"""
    word = {"type": "string"}
    room = max(1500, min(14_000, int((llm.context_tokens - llm.max_output_tokens - 900) * 2.3)))
    parts = _parts(_lines(content), room)[:MOST_PARTS]
    heads, title, rows, seen, empty = list(columns), "", [], set(), 0
    for i, text in enumerate(parts, 1):
        progress(f"Reading part {i} of {len(parts)}" if len(parts) > 1 else "Reading the document")
        most = {"type": "array", "items": {"type": "array", "items": word, "maxItems": 12}, "maxItems": 120}
        shape = {"type": "object", "properties": {**({} if heads else {"title": word, "columns": {"type": "array", "items": word, "minItems": 1, "maxItems": 10}}), "rows": most}, "required": [*([] if heads else ["title", "columns"]), "rows"]}
        known = f"COLUMNS: {' | '.join(heads)}\n\n" if heads else ""
        example = '{"rows":[["...","..."]]}' if heads else '{"title":"...","columns":["...","..."],"rows":[["...","..."]]}'
        data = llm.complete_json(SYSTEM, f"TEXT\n{text}\n\nWISH: {wish}\n{known}\nJSON shape: {example}", llm.max_output_tokens, shape)
        if not heads:
            heads = [" ".join(str(h).split())[:60] for h in data.get("columns", []) if str(h).strip()][:10]
            title = " ".join(str(data.get("title", "")).split())[:80]
        pool, stems, whole = pool_of(text), {w[:5] for w in _words(text)}, " ".join(text.lower().split())
        for r in data.get("rows", []):
            cells = [" ".join(str(c).split())[:300] for c in r][:len(heads)]
            cells += [""] * (len(heads) - len(cells))
            good = [c if c and _stands(c, pool, stems, whole) else "" for c in cells]
            empty += sum(bool(c) and not g for c, g in zip(cells, good))
            if sum(map(bool, good)) < min(2, len(heads)) or tuple(good) in seen or [c.lower() for c in good] == [h.lower() for h in heads]:
                continue
            seen.add(tuple(good))
            rows.append(good)
        if len(rows) >= MOST_ROWS:
            break
    return {"title": title, "heads": heads, "rows": rows[:MOST_ROWS]}, empty
