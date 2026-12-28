"""One letter for every row of a table: a Word file with places to fill in, and an Excel or CSV file with the values. No model takes
part, so every name and amount in the letters is the one of the table. A place is written {Name}, {{Name}}, [Name], «Name» or as a merge field
of Word. A finished letter works too: what stands in one row of the table is then replaced by the values of the others."""
import copy
import re
import unicodedata
import zipfile
from pathlib import Path

from docx import Document as Docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from ..check.edit import Paper, _pieces
from ..convert.suit import Read
from ..util import UserError, file_name, normalize_ooxml
from .base import WORD, Desk, Made, heads_and_rows, line
from .talk import Do, Talk, named, rows_of

_FIELD = re.compile(r"\{\{\s*([^{}\n]{1,60}?)\s*\}\}|\{\s*([^{}\n]{1,60}?)\s*\}|«\s*([^«»\n]{1,60}?)\s*»|\[\s*([^\W\d][^\[\]\n]{0,58}?)\s*\]")
MOST = 500


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return re.sub(r"[\W_]+", "", "".join(c for c in text if not unicodedata.combining(c)))


def _parts(doc) -> list:
    """The body, and every header and footer."""
    out = [doc.element.body]
    for s in doc.sections:
        for x in (s.header, s.footer, s.first_page_header, s.first_page_footer, s.even_page_header, s.even_page_footer):
            if not x.is_linked_to_previous:
                out.append(x._element)
    return out


def _plain_fields(doc):
    """Merge fields of Word become {Name}, so there is only one kind of place."""
    for part in _parts(doc):
        for e in list(part.iter(qn("w:fldSimple"))):
            m = re.match(r'\s*MERGEFIELD\s+"?([^"\\]+?)"?\s*(?:\\|$)', e.get(qn("w:instr")) or "")
            if m:
                texts = list(e.iter(qn("w:t")))
                if texts:
                    texts[0].text = "{" + m[1].strip() + "}"
                    for t in texts[1:]:
                        t.text = ""
                parent, at = e.getparent(), e.getparent().index(e)
                for child in list(e):
                    parent.insert(at, child)
                    at += 1
                parent.remove(e)
        for p in part.iter(qn("w:p")):
            name, state, shown = "", "", False
            for r in list(p.iter(qn("w:r"))):
                mark = r.find(qn("w:fldChar"))
                kind = mark.get(qn("w:fldCharType")) if mark is not None else ""
                if kind == "begin":
                    name, state, shown = "", "code", False
                elif kind == "separate":
                    m = re.match(r'\s*MERGEFIELD\s+"?([^"\\]+?)"?\s*(?:\\|$)', name)
                    name, state = (m[1].strip(), "text") if m else ("", "")
                elif state == "code":
                    name += "".join(t.text or "" for t in r.iter(qn("w:instrText")))
                if state == "text" and not kind:
                    for t in r.iter(qn("w:t")):
                        t.text, shown = "" if shown else "{" + name + "}", True
                if name and state == "text" and kind == "end":
                    state = ""


def _lines(doc) -> list:
    return [p for part in _parts(doc) for p in part.iter(qn("w:p"))]


def _text(p) -> str:
    return "".join(t for _, t in _pieces(p))


class _Sheet(Paper):
    """Paragraphs of an open document that can be changed letter by letter."""

    def __init__(self, lines: list):                            # noqa: super().__init__ opens a file, here it is open already
        self.lines = lines


def _table(desk: Desk) -> tuple:
    """(names of the columns, rows as people see them) of the first real table"""
    path, ext, name = next(((p, e, n) for p, e, n in desk.files if e in (".xlsx", ".xlsm", ".csv")), (None, "", ""))
    if path is None:
        raise UserError("Add an Excel or CSV file with one row for each letter.")
    tables = Read.of(desk.content(path, ext, name)).tables
    good = [t for t in tables if t.header and len(t.body) and len(t.columns) > 1] or tables
    if not good:
        raise UserError(f"{name} holds no table.")
    t = max(good, key=lambda t: len(t.body) * len(t.columns))
    heads, rows = heads_and_rows(t, 600)
    if not rows:
        raise UserError(f"{name} holds no rows below the names of the columns.")
    return heads, rows[:MOST], len(rows) > MOST


def _match(field: str, heads: list) -> int:
    want, have = _plain(field), [_plain(h) for h in heads]
    if want in have:
        return have.index(want)
    close = [i for i, h in enumerate(have) if h and want and (h.startswith(want) or want.startswith(h)) and min(len(h), len(want)) >= 3]
    return close[0] if len(close) == 1 else -1


def read(desk: Desk) -> dict:
    path, _, name = next(((p, e, n) for p, e, n in desk.files if e == ".docx"), (None, "", ""))
    if path is None:
        raise UserError("Add the letter as a Word file.")
    desk.say(0.2, "Looking for the places to fill in")
    heads, rows, cut = _table(desk)
    doc = Docx(str(normalize_ooxml(path, desk.folder)))
    _plain_fields(doc)
    texts, fields = [_text(p) for p in _lines(doc)], {}
    for t in texts:
        for m in _FIELD.finditer(t):
            fields.setdefault(next(g for g in m.groups() if g), []).append(m[0])
    spots = {f: sorted(set(ways)) for f, ways in fields.items()}
    use = {f: _match(f, heads) for f in fields}
    if any(i >= 0 for i in use.values()) or fields and not _finished(texts, rows):
        for f in [f for f, i in use.items() if i < 0 and spots[f][0].startswith("[")]:           # [1] or [signature] can be ordinary text
            if not any(i >= 0 and spots[g][0].startswith("[") for g, i in use.items()):
                use.pop(f)
        return {"mode": "places", "heads": heads, "rows": rows, "spots": spots, "use": use, "skip": [], "cut": cut}
    found = _finished(texts, rows)
    if not found:
        raise UserError("The letter has no places to fill in. Write the name of a column in braces where its value belongs, for example {" + heads[0] + "}.")
    row, cols = found
    return {"mode": "finished", "heads": heads, "rows": rows, "spots": {heads[c]: [rows[row][c]] for c in cols}, "use": {heads[c]: c for c in cols}, "skip": [], "cut": cut}


def _finished(texts: list, rows: list):
    """(the row whose values stand in the letter, the columns)"""
    whole, best = "\n".join(" ".join(t.split()) for t in texts), (0, 0, ())
    for r, row in enumerate(rows):
        cols = tuple(c for c, v in enumerate(row) if len(v) >= 3 and re.search(rf"(?<!\w){re.escape(v)}(?!\w)", whole))
        if len(cols) > best[0]:
            best = len(cols), r, cols
    return (best[1], list(best[2])) if best[0] >= 2 or best[0] == 1 and len(rows[0]) == 1 else None


def _fill(doc, state: dict, row: list):
    lines = _lines(doc)
    sheet = _Sheet(lines)
    ways = sorted(((w, c) for f, c in state["use"].items() if c >= 0 for w in state["spots"][f] if w), key=lambda x: -len(x[0]))
    if not ways:
        return
    if state["mode"] == "places":
        find = re.compile("|".join(re.escape(w) for w, _ in ways))
    else:
        find = re.compile("|".join(rf"(?<!\w){re.escape(w)}(?!\w)" for w, _ in ways))
    column = dict(ways)
    for i, p in enumerate(lines):
        text = _text(p)
        for m in reversed(list(find.finditer(text))):           # one after the other, so every place keeps its own letters
            value = row[column[m[0]]]
            now = _text(p)
            if now[m.start():m.end()] == m[0]:
                sheet.change(i, now[:m.start()] + value.replace("\n", " ") + now[m.end():])


def _opened(desk: Desk):
    path = next(p for p, e, _ in desk.files if e == ".docx")
    doc = Docx(str(normalize_ooxml(path, desk.folder)))
    _plain_fields(doc)
    return doc


def _name(state: dict, i: int) -> str:
    row = state["rows"][i]
    named = next((c for c, h in enumerate(state["heads"]) if re.search(r"name|vārds|uzņēm|klients|nosaukum|имя|фамил|клиент|назван|company|customer", h, re.I) and row[c]), None)
    text = row[named] if named is not None else next((v for v in row if v and re.search(r"[^\W\d]{2}", v)), row[0])
    return file_name(text, f"letter {i + 1}")[:80]


def build(desk: Desk, state: dict) -> Made:
    path, _, name = next((p, e, n) for p, e, n in desk.files if e == ".docx")
    chosen = [i for i in range(len(state["rows"])) if i not in state["skip"]]
    if not chosen:
        raise UserError("Leave at least one row in.")
    n, stem = desk.cache.get("n", 0), file_name(Path(name).stem, "letter")
    whole = _opened(desk)
    body, end = whole.element.body, whole.element.body.find(qn("w:sectPr"))
    outside = any(_FIELD.search(_text(p)) or state["mode"] == "finished" for part in _parts(whole)[1:] for p in part.iter(qn("w:p")) if _text(p).strip())
    _fill(whole, state, state["rows"][chosen[0]])
    singles = desk.folder / f"letters{n}.zip"
    taken = set()
    with zipfile.ZipFile(singles, "w", zipfile.ZIP_DEFLATED) as z:
        for k, i in enumerate(chosen):
            if desk.stopped():
                break
            one = _opened(desk)
            _fill(one, state, state["rows"][i])
            one.save(str(single := desk.folder / "single.docx"))
            own, at = _name(state, i), 1
            while own.lower() in taken:
                at += 1
                own = f"{_name(state, i)} {at}"
            taken.add(own.lower())
            z.write(single, f"{stem} - {own}.docx")
            if k:                                               # and all of them in one file, for the printer
                body.insert(list(body).index(end) if end is not None else len(body), _page_break())
                for x in one.element.body:
                    if x.tag != qn("w:sectPr"):
                        body.insert(list(body).index(end) if end is not None else len(body), copy.deepcopy(x))
    whole.save(str(out := desk.folder / f"letters{n}.docx"))
    warnings = []
    if outside and len(chosen) > 1:
        warnings.append("The header or footer has places to fill in. In the file with all letters they show the first row, the single files are right.")
    missing = [f for f, c in state["use"].items() if c < 0]
    empty = [[_name(state, i), state["heads"][c]] for i in chosen for f, c in state["use"].items() if c >= 0 and not state["rows"][i][c]][:20]
    view = {"heads": state["heads"], "rows": state["rows"], "use": state["use"], "mode": state["mode"], "skip": state["skip"], "missing": missing, "empty": empty, "count": len(chosen), "cut": state["cut"], "names": [_name(state, i) for i in range(len(state["rows"]))]}
    return Made(view, out, f"{stem} - {len(chosen)}.docx", "docx", pdf=desk.printed(out, ".docx") if desk.printed else None, extra={"zip": (singles, f"{stem}.zip")}, warnings=warnings)


def _page_break():
    p, r, b = OxmlElement("w:p"), OxmlElement("w:r"), OxmlElement("w:br")
    b.set(qn("w:type"), "page")
    r.append(b)
    p.append(r)
    return p


def act(desk: Desk, state: dict, a: dict) -> dict:
    if a["do"] == "use" and a.get("field") in state["use"] and isinstance(a.get("column"), int) and -1 <= a["column"] < len(state["heads"]):
        return {**state, "use": {**state["use"], a["field"]: a["column"]}}
    if a["do"] == "skip" and isinstance(a.get("row"), int) and 0 <= a["row"] < len(state["rows"]):
        skip = set(state["skip"]) ^ {a["row"]}
        return {**state, "skip": sorted(skip)}
    raise UserError("This is not possible here.")

# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    heads, rows = state["heads"], state["rows"]

    def only(state, a):
        hits = set(rows_of(told, a))
        return {**state, "skip": [i for i in range(len(rows)) if i not in hits]}, f"Letters only for: {named(told, sorted(hits))}"

    def without(state, a):
        hits = set(rows_of(told, a))
        if len(hits | set(state["skip"])) >= len(rows):
            raise UserError("Then nobody would get a letter.")
        return {**state, "skip": sorted(hits | set(state["skip"]))}, f"No letter for: {named(told, sorted(hits))}"

    def back(state, a):
        hits = set(rows_of(told, a))
        return {**state, "skip": [i for i in state["skip"] if i not in hits]}, f"A letter again for: {named(told, sorted(hits))}"

    def use(state, a):
        if a.get("place") not in state["use"] or a.get("column") not in [*heads, "none"]:
            raise UserError("This is not possible here.")
        return {**state, "use": {**state["use"], a["place"]: heads.index(a["column"]) if a["column"] in heads else -1}}, f"{a['place']}: {a['column'] if a['column'] in heads else '–'}"
    dos = [Do("only", "writes letters only for these rows", {"rows": WORD}, only, '"rows":"riga"'), Do("without", "leaves these rows out", {"rows": WORD}, without, '"rows":"3"'), Do("again", "takes rows in again", {"rows": WORD}, back, '"rows":"3"')]
    if state["use"]:
        dos.append(Do("use", "says which column goes into a place of the letter", {"place": {"enum": list(state["use"])}, "column": {"enum": [*dict.fromkeys(heads), "none"]}}, use, f'"place":"{next(iter(state["use"]))}","column":"{heads[0]}"'))
    told = Talk("One letter for each row of a table. The rows have these columns: " + " | ".join(heads), [" | ".join(r) + (" | LEFT OUT" if i in state["skip"] else "") for i, r in enumerate(rows)], dos)
    return told
