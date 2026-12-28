"""An empty Word form, filled in from other files. Places are lines of underscores or dots, {Name} and [Name], empty cells beside a label, and
the fields of Word itself. What stands in the files as "Label: value" is copied by rules. The rest is looked for by the model, and an answer
counts only with the sentence it was found in. Signatures stay empty."""
import copy
import dataclasses
import datetime
import re
from pathlib import Path

from docx import Document as Docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from .. import kinds
from ..chat import passages
from ..check.notes import Pages
from ..llm.base import LLMError
from ..summarize.verify import numbers_in, tokens
from ..util import UserError, file_name, normalize_ooxml
from . import bill, hide
from .ask import Files, _start
from .base import WORD, Desk, Made, line, many, obj
from .invoices import days
from .letters import _FIELD, _lines, _plain_fields, _Sheet, _text
from .talk import Do, Talk, named, plain, rows_of

MOST = 150
_LINE = re.compile(r"_{2,}|\.{6,}|…{3,}|(?<=[\s:])-{6,}")
_DAY = re.compile(r"(?:20_{1,3}|20\d\d|_{4})\.?\s?(?:gada|g\.)\s*[„\"“«]?_{1,}[\"”“»]?\.?\s*_{2,}|[„\"“«]?_{2,}[\"”“»]?\.?\s*_{3,}\s*20(?:_{1,3}|\d\d)")
_SIGN = re.compile(r"parakst|signature|signed|подпис|z\. ?v\.|\bstamp\b|zīmog|печать|м\. ?п\.", re.I)
_BY = re.compile(r"^\W*(?:\w+ )?(?:valdes (?:loce|priekš)|direktor|grāmatved|prokūrist|board member|director|accountant|manager|chair|директор|бухгалтер|член правления|председатель)", re.I)          # who signs stands beside or below the line
_AMOUNT = re.compile(r"[-+(−–]?\s?\d[\d\s\u00a0.,–-]*\)?\s?(?:%|€|EUR)?")
_BOX = re.compile(r"[☐□❑❏]")
_MONTHS = {"lv": "janvārī februārī martā aprīlī maijā jūnijā jūlijā augustā septembrī oktobrī novembrī decembrī".split(), "ru": "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()}
_OWN = (("name", r"^(?:uzņēmum\w*|sabiedrīb\w*|firm\w*|company|organi[sz]ation|компани\w+|организаци\w+)(?: \w+)?(?: nosaukum\w*| name)?$|^nosaukums$|(?:pretendent|iesniedzēj|klient)\w* nosaukum|company name|название (?:компании|организации)"), ("vat", r"\bpvn\b|\bvat\b|\bндс\b"), ("reg", r"re[gģ]\w*\.? ?(?:nr|num|kods|no)|registration|vienotais reģ|рег\w*\.? ?(?:№|номер)"),
        ("iban", r"\biban\b|kont[as]\w* (?:nr|num)|norēķinu kont|account n|номер сч"), ("bic", r"\bbic\b|swift|bankas kods|bank code|код банка"), ("bank", r"\bbank\w*|банк"), ("email", r"e-?pas|e-?mail|эл\w*\.? ?почт"), ("phone", r"tālr|telef|mobil|phone|телефон"), ("address", r"adres|address|адрес"))
_OWN = tuple((k, re.compile(v, re.I)) for k, v in _OWN)

SYSTEM = """You fill in a form from documents.
Rules:
- Every place of the form has a number and the words beside it.
- "value": what belongs there, copied from the DOCUMENTS. Short, only the value itself, no explanation.
- "quote": the sentence or row of the DOCUMENTS where it stands, copied word for word.
- Leave out every place the documents say nothing about. Never guess, never invent names, numbers or dates.
- Reply with ONE JSON object only."""


# ── the places of a form ─────────────────────────────────────────────────────────────────────────
def _opened(path: Path, folder: Path):
    """The form with one kind of place: its own fields that are still empty become lines."""
    doc = Docx(str(normalize_ooxml(path, folder)))
    _plain_fields(doc)
    body = doc.element.body
    for sdt in list(body.iter(qn("w:sdt"))):
        pr = sdt.find(qn("w:sdtPr"))
        hint = pr.find(qn("w:showingPlcHdr")) if pr is not None else None
        texts = list(sdt.iter(qn("w:t")))
        if hint is None or not texts or sdt.find(f".//{qn('w:sdt')}") is not None:
            continue
        name = next((e.get(qn("w:val")) for k in ("alias", "tag") if (e := pr.find(qn(f"w:{k}"))) is not None and e.get(qn("w:val"))), "")
        texts[0].text = "{" + re.sub(r"[{}\n]", " ", name)[:58] + "}" if name.strip() else "_____"
        for t in texts[1:]:
            t.text = ""
        pr.remove(hint)
        for style in list(sdt.iter(qn("w:rStyle"))):            # gray, because it was only a hint
            style.getparent().remove(style)
    for p in body.iter(qn("w:p")):                              # fields of older forms
        code, inside, first = "", "", True
        for r in p.iter(qn("w:r")):
            mark = r.find(qn("w:fldChar"))
            kind = mark.get(qn("w:fldCharType")) if mark is not None else ""
            if kind == "begin":
                code, inside, first = "", "code", True
            elif kind == "separate":
                inside = "text" if "FORMTEXT" in code else ""
            elif kind == "end":
                inside = ""
            elif inside == "code":
                code += "".join(t.text or "" for t in r.iter(qn("w:instrText")))
            elif inside == "text":
                for t in r.iter(qn("w:t")):
                    if not (t.text or "").strip():
                        t.text, first = "_____" if first else "", False
    return doc


def _tidy(text: str) -> str:
    return line(re.sub(r"^[\s\d.,;)(*•–-]+(?=[^\W\d_])|[\s:;,(*–-]+$", "", " ".join(text.split())), 160)


def _between(text: str) -> str:
    """The words right before a line: the last piece of a longer text"""
    piece = re.split(r"\t|(?<=[^\d\s]{3})[.;]\s", text)[-1]
    return _tidy(piece if len(re.findall(r"[^\W\d_]", piece)) > 1 else text)


def places(doc) -> list:
    """[{"at": ("p", paragraph, number there) or ("c", cell), "label", "kind": text | date | tick}]"""
    lines, out, blank = _lines(doc), [], 0
    texts = [_text(p) for p in lines]
    heading = ""
    for i, text in enumerate(texts):
        spots = []
        for find in (_DAY, _FIELD, _LINE):
            spots += [m for m in find.finditer(text) if not any(m.start() < s.end() and s.start() < m.end() for s in spots)]
        spots.sort(key=lambda m: m.start())
        last = 0
        for k, m in enumerate(spots):
            before, after = text[last:m.start()], text[m.end():spots[k + 1].start() if k + 1 < len(spots) else len(text)]
            last = m.end()
            if m.re is _FIELD:
                label = next(g for g in m.groups() if g)
            else:
                label = _between(before)
                if len(re.findall(r"[^\W\d_]", label)) < 2:
                    near = re.match(r"\s*\(([^)]{2,120})\)", after) or re.match(r"\s*\(([^)]{2,120})\)", texts[i + 1] if i + 1 < len(texts) and k == len(spots) - 1 else "")
                    label = _tidy(near[1]) if near else _tidy(texts[i - 1]) if i and 2 < len(texts[i - 1]) < 90 and not _LINE.search(texts[i - 1]) else ""
                if len(re.findall(r"[^\W\d_]", label)) < 2 and m.re is not _DAY and len(re.findall(r"[^\W\d_]", before + after)) > 2:
                    label = line(f"{before[-40:]} … {re.split(_LINE, after)[0][:40]}", 100)         # "I, … , ask for"
                if out and not label and m.re is not _DAY and out[-1]["at"][0] == "p" and not before.strip() and not re.search(r"\w", text[:m.start()]):          # a second line for the same answer
                    continue
            if m.re is not _FIELD and (_SIGN.search(f"{label} {after[:30]}") or _BY.search(after) or not re.search(r"[^\W\d_]", text) and any(_BY.search(x) for x in [x for x in texts[i + 1:i + 5] if x.strip()][:2])):
                continue
            if m.re is _LINE and label and not re.search(r"[^\W\d_]", label):
                continue
            if not label:
                blank += m.re is not _DAY
                label = "#date" if m.re is _DAY else f"#{blank}"
            out.append({"at": ["p", i, k], "label": label, "kind": "date" if m.re is _DAY else "text", "heading": heading})
        for k, m in enumerate(_BOX.finditer(text)):
            rest = _BOX.split(text[m.end():])[0]
            label = _tidy(rest) or _tidy(_BOX.split(text[:m.start()])[-1])
            if label:
                out.append({"at": ["t", i, k], "label": label, "kind": "tick", "heading": heading})
        if text.strip() and not spots and len(text) < 90:
            heading = _tidy(text)
    n = -1
    for table in doc.element.body.iter(qn("w:tbl")):
        rows = [[c for c in r.iter(qn("w:tc")) if _table_of(c) is table] for r in table.iter(qn("w:tr")) if _table_of(r) is table]
        words = [[" ".join(_text(p) for p in c.iter(qn("w:p"))).strip() for c in r] for r in rows]
        full = [r for r in words if r and all(r)]
        named = [r for r in words if len(r) > 1 and r[0]]
        closed = sum(bool(_AMOUNT.fullmatch(c)) for r in words for c in r[1:]) > 2 or len(named) > 2 and sum(not any(r[1:]) for r in named) < 0.34 * len(named) and not any(all(r) for r in words[:1])     # amounts, or filled in long ago: that is no form
        for y, r in enumerate(rows):
            for x, c in enumerate(r):
                n += 1
                if closed or words[y][x] or c.find(f".//{qn('w:drawing')}") is not None:
                    continue
                left = words[y][x - 1] if x else ""
                top = words[y - 1][x] if y and x < len(words[y - 1]) else ""
                if left and not _LINE.search(left) and len(left) < 160 and not (len(r) > 2 and full and y > 0 and all(words[0])):
                    label = _tidy(left)
                elif len(rows) == 2 and y == 1 and top and not any(words[1]):              # names above, one empty row below
                    label = _tidy(top)
                else:
                    continue
                if re.search(r"[^\W\d_]", label) and not _SIGN.search(label):
                    out.append({"at": ["c", n, 0], "label": label, "kind": "text", "heading": ""})
    return out[:MOST]


def _table_of(e):
    e = e.getparent()
    while e is not None and e.tag != qn("w:tbl"):
        e = e.getparent()
    return e


def _cells(doc) -> list:
    return [c for t in doc.element.body.iter(qn("w:tbl")) for r in t.iter(qn("w:tr")) if _table_of(r) is t for c in r.iter(qn("w:tc")) if _table_of(c) is t]


def _date(value: str, text: str) -> str:
    """31.12.2025 in the words of the form: "2025. gada 31. decembrī" """
    found = days(value)
    if not found:
        return value
    d = found[0][1]
    if re.search(r"gada|\bg\.", text):
        return f"{d.year}. gada {d.day}. {_MONTHS['lv'][d.month - 1]}"
    return f"«{d.day:02}» {_MONTHS['ru'][d.month - 1]} {d.year}" if "«" in text else f"{d.day:02}.{d.month:02}.{d.year}"


def fill(doc, fields: list):
    """Writes the values. Places in one paragraph are changed from the last to the first, so the others keep their number."""
    lines, cells = _lines(doc), _cells(doc)
    sheet, by = _Sheet(lines), {}
    for f in fields:
        if f["at"][0] in ("p", "t") and f["value"]:
            by.setdefault(f["at"][1], []).append(f)
    for i, own in by.items():
        text = _text(lines[i])
        spots = []
        for find in (_DAY, _FIELD, _LINE):
            spots += [m for m in find.finditer(text) if not any(m.start() < s.end() and s.start() < m.end() for s in spots)]
        spots.sort(key=lambda m: m.start())
        boxes = list(_BOX.finditer(text))
        changes = []
        for f in own:
            some = boxes if f["at"][0] == "t" else spots
            if f["at"][2] < len(some):
                m = some[f["at"][2]]
                changes.append((m.start(), m.end(), "☒" if f["at"][0] == "t" else _date(f["value"], m[0]) if m.re is _DAY else f["value"]))
        for a, b, new in sorted(changes, reverse=True):
            now = _text(lines[i])
            beside = " " if a and now[a - 1:a] not in (" ", "\t", "\u00a0", "(", "„", "“", "«", '"', "") and now[a:a + 1] in "_.…-" else ""
            sheet.change(i, now[:a] + beside + new + now[b:])
    for f in fields:
        if f["at"][0] == "c" and f["value"] and f["at"][1] < len(cells):
            _write(cells[f["at"][1]], cells[f["at"][1] - 1] if f["at"][1] else None, f["value"])


def _write(cell, label, value: str):
    p = next(cell.iter(qn("w:p")), None)
    if p is None:
        p = OxmlElement("w:p")
        cell.append(p)
    look = next((r.find(qn("w:rPr")) for r in label.iter(qn("w:r")) if r.find(qn("w:rPr")) is not None), None) if label is not None else None
    run = Paragraph(p, None).add_run(value)
    if look is not None:                                        # the letters of the label, but not bold
        own = copy.deepcopy(look)
        for tag in ("b", "bCs", "i", "iCs", "rStyle", "highlight"):
            for e in own.findall(qn(f"w:{tag}")):
                own.remove(e)
        if run._r.find(qn("w:rPr")) is not None:
            run._r.remove(run._r.find(qn("w:rPr")))
        run._r.insert(0, own)


# ── where the answers come from ──────────────────────────────────────────────────────────────────
def _pairs(doc) -> list:
    """[(label, value, quote)]: "Label: value" and rows of tables"""
    out = []
    for b in doc.blocks:
        for r in b.rows or []:
            cells = [line(c, 300) for c in r if c and c.strip()]
            out += [(a, v, " | ".join(cells)) for a, v in zip(cells, cells[1:]) if re.search(r"[^\W\d_]{2}", a) and len(a) < 90]
        for text in (b.text or "").split("\n"):
            for m in re.finditer(r"(?:^|[;,.]\s+|\s{2,})([^\W\d_][^:;.|\n]{1,70}?)\s*:\s*([^;\n|]{1,200}?)(?=$|;|\s{2,}|[.,]\s+[^\W\d_][^:;.,|\n]{1,40}:)", text):
                out.append((m[1], m[2].strip(" .,"), line(text, 400)))
    return out


def _alike(a: str, b: str) -> float:
    """How well two labels fit"""
    a, b = plain(a), plain(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    x, y = {w[:6] for w in a.split() if len(w) > 1}, {w[:6] for w in b.split() if len(w) > 1}
    both = len(x & y)
    return 0.0 if not both else 0.95 * both / max(len(x), len(y)) if min(len(x), len(y)) < 2 else both / len(x | y)


def _kind(label: str) -> str:
    return next((k for k, find in _OWN if find.search(label)), "")


def _best(label: str, pairs: list):
    """The pair that answers a label: the same words, or the only phone number there is"""
    best = max(pairs, key=lambda p: _alike(label, p[0]), default=None)
    if best and _alike(label, best[0]) >= 0.66:
        return best
    kind = _kind(label)
    same = [p for p in pairs if kind and kind != "name" and _kind(p[0]) == kind]
    return same[0] if same and len({plain(p[1]) for p in same}) == 1 else None


def _alone(label: str, f: Files):
    """(value, sentence) when all files together have only one e-mail address, one phone number or one company, and the form asks for it"""
    kind = _kind(label)
    fits = {"email": ("contact", lambda v: "@" in v), "phone": ("contact", lambda v: "@" not in v), "iban": ("account", lambda v: v[:2].isalpha()), "reg": ("code", lambda v: re.fullmatch(r"[459]0\d{9}", v)), "vat": ("code", lambda v: v.startswith("LV")),
            "address": ("address", lambda v: any(c.isdigit() for c in v) and not v.startswith("LV-")), "name": ("company", lambda v: True)}.get(kind)
    if not fits:
        return None
    found = {}
    for b in f.doc.blocks:
        for text in [*(b.text or "").split("\n"), *(" | ".join(c for c in r if c) for r in b.rows or [])]:
            for k, find in hide._RULES:
                for m in find.finditer(text) if k == fits[0] else ():
                    if fits[1](value := m[0].strip(" .,")):
                        key = re.sub(r"\D", "", value)[-8:] if kind == "phone" else plain(value)
                        found.setdefault(key, (value, line(text, 400)))
    return next(iter(found.values())) if len(found) == 1 else None


def _own(label: str) -> str:
    """What Klade knows about the user's company from the invoices it wrote"""
    seller = bill._kept().get("seller") or {}
    kind = _kind(label)
    if kind == "address":
        return ", ".join(x for x in (seller.get("street"), seller.get("city"), seller.get("post")) if x)
    return str(seller.get(kind) or "")


def _sources(desk: Desk, form: Path) -> Files:
    if "sources" not in desk.cache:
        rest, extra = [f for f in desk.files if f[0] != form], None
        if wish := desk.options.request.strip():
            (extra := desk.folder / "said.txt").write_text(re.sub(r"\s*\n\s*", "\n\n", wish), "utf-8")
            rest.append((extra, ".txt", {"lv": "Jūsu teksts", "ru": "Ваш текст"}.get(desk.lang, "Your words")))
        desk.cache["sources"] = Files(dataclasses.replace(desk, files=rest, text=None, cache={})) if rest else None
    return desk.cache["sources"]


def _form(desk: Desk) -> tuple:
    """(path, name): of several Word files the one with the most places"""
    if "form" not in desk.cache:
        found, other = [], ""
        for path, ext, name in desk.files:
            if ext == ".docx":
                doc = _opened(path, desk.folder)
                text = "\n".join(_text(p) for p in _lines(doc))
                if (kinds.of_text(text), "form") in kinds.WRONG:
                    other = text                                # an annual report has empty cells too
                    continue
                found.append((len(places(doc)), path, name))
        if other and not found:
            kinds.refuse(other, "form")
        best = max(found, key=lambda x: x[0], default=(0, None, ""))
        if not best[0]:
            raise UserError("Klade found no place to fill in. Places are lines like ______, names in braces like {Name}, or empty cells beside a label." if found else "Add the form as a Word file.")
        desk.cache["form"] = best[1:]
    return desk.cache["form"]


def _asked(llm, f: Files, fields: list, say, stopped):
    todo = [x for x in fields if not x["value"] and x["kind"] != "tick"]
    whole, room = f.doc.plain_text(), max(1500, int((min(llm.context_tokens, 40_000) - 2600) * 2.3))
    for at in range(0, len(todo), 10):
        if stopped():
            return
        part = todo[at:at + 10]
        say(0.4 + 0.55 * at / len(todo), f"Looking for the answers ({at} of {len(todo)})")
        under = [f" (in: {x['heading']})" if x["heading"] and x["heading"] != x["label"] else "" for x in part]
        listed = "\n".join(f"{i}. {x['label']}{more}" for i, (x, more) in enumerate(zip(part, under), 1))
        text = whole if len(whole) <= room else passages(f.material, " ".join(x["label"] for x in part), room) or _start(f.doc, room)
        try:
            data = llm.complete_json(SYSTEM, f"DOCUMENTS\n{text}\n\nPLACES OF THE FORM\n{listed}\n\nJSON shape: {{\"items\":[{{\"n\":1,\"value\":\"...\",\"quote\":\"...\"}}]}}", 160 + 110 * len(part), obj(items=many(obj(n={"type": "integer"}, value=WORD, quote=WORD), len(part))))
        except LLMError:
            continue
        for x in data.get("items", []) if isinstance(data, dict) else []:
            if not isinstance(x, dict) or not isinstance(x.get("n"), int) or not 1 <= x["n"] <= len(part):
                continue
            value, quote, own = line(x.get("value"), 300).strip(" ."), line(x.get("quote"), 500), part[x["n"] - 1]
            if not value or own["value"] or re.fullmatch(r"[\W_]*(?:not (?:found|given|stated)|n/?a|unknown|nav|none|-)?[\W_]*", value, re.I):
                continue
            there = f.material.index.quote_found(quote) or f" {' '.join(tokens(quote))} " in f.material.index.joined and len(tokens(quote)) > 1
            words = [w[:5] for w in plain(value).split() if len(w) > 2]
            if there and numbers_in(value, [quote]) and sum(w in plain(quote) for w in words) >= 0.7 * len(words):
                own.update(value=value, by="ai", place=f.place(quote))


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def read(desk: Desk) -> dict:
    path, name = _form(desk)
    fields = [{**x, "value": "", "by": "", "place": None} for x in places(_opened(path, desk.folder))]
    f, llm = _sources(desk, path), None
    if f is None:                                               # only the form: at least the own company is known
        for x in fields:
            if x["kind"] == "text" and (value := _own(x["label"])):
                x.update(value=value, by="own")
    else:
        desk.say(0.3, "Looking for the answers")
        pairs = _pairs(f.doc)
        for x in fields:
            if x["kind"] == "tick":
                continue
            best = _best(x["label"], pairs)
            if best and best[1] and not _LINE.search(best[1]):
                x.update(value=line(best[1], 300), by="rules", place=f.place(best[2]))
            elif x["kind"] == "text" and (one := _alone(x["label"], f)):
                x.update(value=one[0], by="rules", place=f.place(one[1]))
        if any(not x["value"] and x["kind"] != "tick" for x in fields):
            llm = desk.model()
        if llm is not None:
            _asked(llm, f, fields, desk.say, desk.stopped)
    return {"fields": fields, "name": name, "sources": f.names if f else [], "ai": llm is not None}


def build(desk: Desk, state: dict) -> Made:
    path, name = _form(desk)
    doc, n = _opened(path, desk.folder), desk.cache.get("n", 0)
    fill(doc, state["fields"])
    doc.save(str(out := desk.folder / f"filled{n}.docx"))
    pdf = desk.printed(out, ".docx") if desk.printed else None
    pages = Pages(pdf) if pdf is not None else None
    view, last = [], 0
    for i, x in enumerate(state["fields"]):
        leaf = box = None
        if pages is not None:
            for words in (f"{x['label']} {x['value']}" if x["value"] else x["label"], x["value"], x["label"]):
                at, count = pages.find(words, last if words else 0, 40) if words else (-1, 0)
                if at < 0 and words:
                    at, count = pages.find(words, 0, 40)
                if at >= 0:
                    (leaf, box), last = pages.box(at, count), at
                    break
        view.append({**{k: x[k] for k in ("label", "kind", "value", "by", "place", "heading")}, "n": i, "leaf": leaf, "box": box})
    left = sum(not x["value"] and x["kind"] != "tick" for x in state["fields"])
    return Made({"fields": view, "left": left, "filled": sum(bool(x["value"]) and x["kind"] != "tick" for x in state["fields"]), "sources": state["sources"], "ai": state["ai"], "form": name}, out, f"{file_name(Path(name).stem, 'form')} - {'filled in' if desk.lang == 'en' else 'aizpildīts' if desk.lang == 'lv' else 'заполнено'}.docx", "docx", pdf=pdf,
                warnings=[] if state["sources"] else ["Only the form was added, so there was nowhere to look for the answers. Add the other files too, or fill the places in here."])


def act(desk: Desk, state: dict, a: dict) -> dict:
    fields, i = [dict(x) for x in state["fields"]], a.get("n")
    if not isinstance(i, int) or not 0 <= i < len(fields):
        raise UserError("This place is not in the document any more.")
    if a["do"] == "text" and fields[i]["kind"] != "tick":
        value = line(a.get("text"), 1000)
        fields[i].update(value=value, by="hand" if value else "", place=None)
        for x in fields:                                        # the same question once more in the form
            if value and not x["value"] and x["kind"] == fields[i]["kind"] and plain(x["label"]) == plain(fields[i]["label"]) and not x["label"].startswith("#"):
                x.update(value=value, by="hand")
    elif a["do"] == "tick" and fields[i]["kind"] == "tick":
        fields[i].update(value="" if fields[i]["value"] else "x", by="hand")
    else:
        raise UserError("This is not possible here.")
    return {**state, "fields": fields}


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    f = _sources(desk, _form(desk)[0])

    def put(state, a):
        hits, value = rows_of(told, a), str(a.get("value", ""))
        for i in hits:
            if state["fields"][i]["kind"] == "tick":
                state = act(desk, state, {"do": "tick", "n": i}) if bool(state["fields"][i]["value"]) != bool(value.strip() and value.strip().lower() not in ("no", "nē", "нет", "-")) else state
            else:
                state = act(desk, state, {"do": "text", "n": i, "text": value})
        return state, f"{named(told, hits)}: {line(value, 80) or '–'}"

    def today(state, a):
        hits = rows_of(told, a)
        for i in hits:
            state = act(desk, state, {"do": "text", "n": i, "text": datetime.date.today().strftime("%d.%m.%Y")})
        return state, f"{named(told, hits)}: {datetime.date.today().strftime('%d.%m.%Y')}"
    return (told := Talk("A form that is being filled in. Each row of the list is a place of the form with its answer.", [f"{x['label']} | {x['value'] or 'EMPTY'}" for x in state["fields"]],
                         [Do("fill", 'writes an answer of the user, exactly as said. An empty value takes it out. For a box to tick "yes" or "no"', {"rows": WORD, "value": WORD}, put, '"rows":"1","value":"..."'), Do("today", "writes the date of today", {"rows": WORD}, today, '"rows":"2"')],
                         f"DOCUMENTS\n{passages(f.material, ' '.join(x['label'] for x in state['fields'] if not x['value'])[:600], 2500) or _start(f.doc, 2500)}" if f else "", file=False))
