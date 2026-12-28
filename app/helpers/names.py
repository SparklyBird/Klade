"""Files with names that say what is in them: "scan0042.pdf" becomes "2026-03-12 Harbour Tools 242 EUR.pdf". Dates, names and amounts come
from the file and are checked against it. The result are copies, sorted into folders if the user wants that; the files themselves stay."""
import hashlib
import re
import unicodedata
import zipfile
from pathlib import Path

from .. import config, kinds, pdf, spelling
from ..llm.base import LLMError
from ..readers import read_document
from ..summarize.verify import numbers_in
from ..util import UserError, file_name
from . import bank, invoices, letter_box, receipts
from .base import WORD, Desk, Made, line, obj
from .talk import FIELD, Do, Talk, named, plain, rows_of, sign
from .words import NAMES

PARTS = ("date", "kind", "who", "what", "number", "amount")
FOLDERS = ("", "kind", "month", "year", "who")
BY = {"kind": "By kind", "month": "By month", "year": "By year", "who": "By partner"}
USUAL = ["date", "who", "what", "amount"]

SYSTEM = """You give a file a short, clear name.
Rules:
- "who": the company or person the document comes from, or it is about. Copied from the text. "" when there is none.
- "what": what kind of document it is and about what, in 2 to 6 words, in the language of the document, like "Doctor's letter about the knee". No dates, no names of files.
- "date": the date of the document, copied exactly from the text. "" when there is none.
- Reply with ONE JSON object only."""


def _text(desk: Desk, path: Path, ext: str, name: str) -> str:
    if ext == ".pdf":
        with pdf.open(path) as doc:
            return "\n".join(p.lined_up() for p, _ in zip(doc, range(6)))
    if ext in (".xlsx", ".xlsm", ".csv"):
        c = desk.content(path, ext, name)
        return "\n".join([*c.header, *(" ".join(" ".join(x.text.split()) for x in r if x is not None and x.text) for p in c.pieces for r in (p.grid.rows if p.grid else []))])[:20_000]
    (folder := desk.folder / f"{path.stem}read").mkdir(exist_ok=True)
    return read_document(path, ext, folder).plain_text()


_BEFORE = re.compile(r"(?<!\w)(?:SIA|AS|A/S|IK|ZS|UAB|AB|OÜ|ООО|ОАО|АО|ИП|ЗАО)\s*(?:[\"“„«‚'](?P<said>[^\"”“»'\n]{2,60})[\"”“»']|(?P<bare>[A-ZĀ-ŽА-ЯЁ][\w&.-]*(?:[ \u00a0](?!(?:Vienot|Reģ|Reg|Pārskat|Gada|Juridisk|Adres|PVN|Nr|Рег|ИНН|Адрес)[\w.]*)[A-ZĀ-ŽА-ЯЁ][\w&.-]*){0,3}))")
_AFTER = re.compile(r"(?<!\w)((?:[A-ZĀ-Ž][\w&'.-]*\s){1,4})(?:Ltd|LLC|GmbH|Inc|Plc|PLC|Oy|B\.?V|S\.?A)(?!\w)")


def _firm(text: str) -> str:
    """The first company in a text"""
    hits = [(m.start(), m["said"] or m["bare"]) for m in [_BEFORE.search(text)] if m] + [(m.start(), m[1]) for m in [_AFTER.search(text)] if m]
    return _short(min(hits)[1]) if hits else ""


def _short(name: str) -> str:
    """"Harbour Tools" for SIA "Harbour Tools" """
    text = re.sub(r"[\"“”„«»'’]", "", bank._FORMS.sub(" ", name or ""))
    text = line(re.sub(r"^\W+|[\s,.;:-]+$", "", text), 50)
    return " ".join(w.capitalize() if len(w) > 3 and w.isalpha() else w for w in text.split()) if text.isupper() else text


def _title(text: str) -> str:
    """The first line that reads like one"""
    for x in text.split("\n")[:12]:
        x = line(re.sub(r"^[#\s*|-]+", "", x), 90)
        if 3 < len(x) < 70 and len(re.findall(r"[^\W\d_]", x)) > 0.6 * len(x.replace(" ", "")) and not re.search(r"@|www\.|https?:", x):
            return x.strip(" .,:;")
    return ""


def _written(text: str, days: list) -> str:
    """The day a paper was written, not one that is still to come in it"""
    near = lambda at: text[max(0, at - 40):at]
    signed = [d for at, d in days if re.search(r"signed|dated|\bdate\b|noslēgt|parakstīt|sastādīt|datums|дата|подписан|заключ|\bот\s*$", near(at), re.I)]
    free = [d for at, d in days if at < 700 and not re.search(r"until|\bby\b|ends?\b|\bdue|līdz|beidz|termiņ|\bдо\b|срок", near(at), re.I)]
    return (signed or free)[0].isoformat() if signed or free else ""


def _tongue(text: str) -> str:
    """The language of a file, or nothing when it has too few sentences to be sure, like a receipt"""
    lang = spelling.language(text)
    return lang if len({w.lower() for w in re.findall(r"[^\W\d_]+", text)} & set(spelling._COMMON.get(lang, ()))) >= 3 else ""


def _known(kind: str, text: str, path: Path, ext: str) -> dict:
    """What the rules find"""
    out = {"kind": kind, "date": "", "who": "", "what": "", "number": "", "amount": None, "currency": ""}
    days = invoices.days(text)
    if kind == "invoice":
        ready = invoices._xml(path) if ext == ".xml" else invoices._inside_pdf(path) if ext == ".pdf" else []
        r = ready[0] if ready else invoices.one(text)
        out.update(date=r["date"] or "", who=_short(r["supplier"] or ""), number=r["number"] or "", amount=r["total"], currency=r["currency"] or "")
    elif kind == "receipt":
        r = receipts.one(text)
        out.update(date=r["date"] or "", who=_short(r["shop"] or ""), amount=r["total"], number=r["number"] or "", currency="EUR" if re.search(r"€|\beur\b", text, re.I) else "")
    elif kind == "statement":
        if days:
            out["date"] = max(d for _, d in days).isoformat()[:7]
        out["who"] = next((b for b in ("Swedbank", "SEB", "Citadele", "Luminor", "Industra", "BluOr", "Revolut", "Rietumu", "Wise") if re.search(rf"\b{b}\b", text[:4000], re.I)), "")
    elif kind == "report":
        year = re.search(r"(20\d\d)\.?\s*(?:gada|g\.)|(?:year|report|год)\D{0,20}(20\d\d)", text[:6000], re.I)
        out["date"] = next((g for g in year.groups() if g), "") if year else ""
        out["who"] = _firm(text[:3000])
    elif kind in ("contract", "letter"):
        out["date"] = _written(text, days)
        out["who"] = _firm(text[:4000])
        out["what"] = _title(text)
    return out


def _kind_of(text: str) -> str:
    kind = kinds.of_text(text)
    if kind in ("invoice", "statement", "report", "contract"):
        return kind
    r = receipts.by_rules(text)
    if r["total"] is not None and len(text) < 4000 and (r["paid"] or r["vat"]) and r["date"]:
        return "receipt"
    return "letter"


def _asked(llm, text: str, row: dict):
    data = llm.complete_json(SYSTEM, f"DOCUMENT\n{text[:5000]}\n\nJSON shape: {{\"who\":\"...\",\"what\":\"...\",\"date\":\"...\"}}", 200, obj(who=WORD, what=WORD, date=WORD))
    if not isinstance(data, dict):
        return
    who, what, flat = _short(line(data.get("who"), 80)), line(data.get("what"), 70).strip(" ."), plain(text)
    if who and plain(who) in flat:
        row["who"] = who
    if what and row["kind"] in ("letter", "contract") and numbers_in(what, [text]) and not re.search(r"\.\w{3,4}$", what):
        row["what"] = what
    found, known = invoices.days(line(data.get("date"), 40)), {d for _, d in invoices.days(text)}
    if found and found[0][1] in known and (not row["date"] or row["kind"] in ("letter", "contract")):
        row["date"] = found[0][1].isoformat()


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def read(desk: Desk) -> dict:
    rows, llm, prints = [], desk.model(), {}
    for i, (path, ext, name) in enumerate(desk.files):
        if desk.stopped():
            break
        desk.say(i / len(desk.files), f"Reading {name}")
        row = {"file": i, "own": "", "off": False, "same": None, "kind": "", "date": "", "who": "", "what": "", "number": "", "amount": None, "currency": "", "lang": ""}
        same = prints.setdefault(hashlib.sha1(path.read_bytes()).hexdigest(), i)
        row["same"] = same if same != i else None
        try:
            text = "" if ext in (*config.PICTURES, ".xml", ".eml", ".msg") else _text(desk, path, ext, name)
            if ext == ".xml":
                row.update(_known("invoice" if invoices._xml(path) else "statement", path.read_bytes()[:60_000].decode("utf-8", "ignore"), path, ext))
            elif ext in (".eml", ".msg"):
                m = letter_box.opened(path, ext)
                row.update(kind="mail", date=m["date"][:10], who=_short(m["from"]), what=line(re.sub(r"^(?:(?:re|fw|fwd|atb|pārsūtīt)\s*:\s*)+", "", m["subject"], flags=re.I), 60))
            elif len(text.strip()) > 20:
                row.update(_known(_kind_of(text), text, path, ext), lang=_tongue(text[:20_000]))
                if row["kind"] == "receipt" and ext == ".pdf" and len(some := [receipts.by_rules(t) for _, t in receipts._parts(desk, path, ext, name)]) > 1:
                    shops, sums = {_short(r["shop"] or "") for r in some}, [r["total"] for r in some]
                    row.update(date=min((r["date"] for r in some if r["date"]), default=""), who=shops.pop() if len(shops) == 1 else "", what=NAMES.get(row["lang"] or desk.lang, NAMES[desk.lang])["folders"]["receipt"], number="", amount=round(sum(sums), 2) if None not in sums else None)
                if ext in (".xlsx", ".xlsm", ".csv") and (row["kind"] in ("contract", "letter") or row["kind"] == "invoice" and row["amount"] is None):                 # a table: what stands in its rows is not what it is about
                    row.update(kind="letter", date="", who="", what="", number="")
                if llm is not None and (row["kind"] in ("letter", "contract") or not row["who"]):
                    try:
                        _asked(llm, text, row)
                        if ext in (".xlsx", ".xlsm", ".csv") and row["kind"] == "letter":
                            row.update(date="", who="")
                    except LLMError:                            # the rules have found something too
                        if desk.stopped():
                            break
        except UserError:                                       # it keeps its name
            pass
        rows.append(row)
    if not rows:
        raise UserError("None of these files could be read.")
    return {"rows": rows, "parts": USUAL, "folder": "", "ai": llm is not None}


def name_of(row: dict, parts: list, old: str, lang: str) -> str:
    """The new name without its ending"""
    if row["own"]:
        return row["own"]
    say, out = NAMES.get(row.get("lang")) or NAMES[lang], []           # a Latvian report is a "Gada pārskats" in every window
    for p in PARTS:
        if p not in parts:
            continue
        if p == "date" and row["date"]:
            out.append(row["date"])
        elif p == "kind" and row["kind"] and row["kind"] != "letter":
            out.append(say["kinds"][row["kind"]])
        elif p == "who" and row["who"]:
            out.append(row["who"])
        elif p == "what":
            what = row["what"] or (say["kinds"][row["kind"]] if row["kind"] in ("statement", "report", "contract") and "kind" not in parts else "")
            if what and plain(what) not in plain(" ".join(out)):
                out.append(what)
        elif p == "number" and row["number"]:
            out.append(row["number"])
        elif p == "amount" and row["amount"] is not None:
            out.append(f"{abs(row['amount']):.2f}".removesuffix(".00").replace(".", ",") + (f" {row['currency']}" if row["currency"] else ""))
    text = " ".join(" ".join(out).split())
    return file_name(text, "")[:110].strip() if len(out) > 1 or row["what"] or row["who"] else Path(old).stem


def _folder(row: dict, by: str, lang: str) -> str:
    say = NAMES[lang]
    return {"kind": say["folders"].get(row["kind"], say["other"]), "month": row["date"][:7] if len(row["date"]) >= 7 else say["other"], "year": row["date"][:4] or say["other"], "who": file_name(row["who"], say["other"])}.get(by, "")


def plan(state: dict, files: list, lang: str) -> list:
    """[(folder, name)] of every file, each name only once"""
    out, taken = [], set()
    for r in state["rows"]:
        path, ext, old = files[r["file"]]
        end = Path(old).suffix or ext                           # a scan became a PDF with text inside, its name is still the old one
        stem = name_of(r, state["parts"], old, lang) if not r["off"] else Path(old).stem
        folder, name, n = _folder(r, state["folder"], lang), f"{stem}{end}", 1
        while (key := unicodedata.normalize("NFC", f"{folder}/{name}").lower()) in taken:
            n += 1
            name = f"{stem} ({n}){end}"
        taken.add(key)
        out.append((folder, name))
    return out


def build(desk: Desk, state: dict) -> Made:
    say, made = NAMES[desk.lang], plan(state, desk.files, desk.lang)
    own = {Path(p).name: p for p in desk.folder.glob("source*")}
    out = desk.folder / f"names{desk.cache.get('n', 0)}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for r, (folder, name) in zip(state["rows"], made):
            path, _, old = desk.files[r["file"]]
            first = own.get(f"source{'' if r['file'] == 0 else r['file'] + 1}{Path(old).suffix.lower()}", path)           # the photo itself, not the copy that was read
            z.write(first, f"{folder}/{name}" if folder else name)
    view = [{**{k: r[k] for k in ("kind", "date", "who", "what", "number", "amount", "currency", "off")}, "n": i, "old": desk.files[r["file"]][2], "folder": f, "name": name, "same": desk.files[r["same"]][2] if r["same"] is not None else "", "changed": name != desk.files[r["file"]][2], "hand": bool(r["own"])}
            for i, (r, (f, name)) in enumerate(zip(state["rows"], made))]
    return Made({"rows": view, "parts": state["parts"], "folder": state["folder"], "kinds": say["kinds"], "ai": state["ai"], "changed": sum(v["changed"] for v in view), "folders": sorted({f for f, _ in made if f})}, out, f"{say['title']}.zip", "zip")


def act(desk: Desk, state: dict, a: dict) -> dict:
    if a["do"] == "part" and a.get("field") in PARTS:
        parts = [p for p in PARTS if (p in state["parts"]) != (p == a["field"])]
        if not parts:
            raise UserError("Leave at least one part in.")
        return {**state, "parts": parts}
    if a["do"] == "folder" and a.get("kind", "") in FOLDERS:
        return {**state, "folder": a.get("kind", "")}
    rows, n = [dict(r) for r in state["rows"]], a.get("n")
    if not isinstance(n, int) or not 0 <= n < len(rows):
        raise UserError("This is not possible here.")
    if a["do"] == "name":
        text = str(a.get("text", "")).strip()
        end = Path(desk.files[rows[n]["file"]][2]).suffix
        rows[n].update(own=file_name(text.removesuffix(end), "")[:150] if text else "", off=False)
    elif a["do"] == "off":
        rows[n]["off"] = not rows[n]["off"]
    else:
        raise UserError("This is not possible here.")
    return {**state, "rows": rows}


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    made = plan(state, desk.files, desk.lang)

    def pattern(state, a):
        parts = [p for p in PARTS if p in (a.get("parts") or [])]
        if not parts:
            raise UserError("Leave at least one part in.")
        return {**state, "parts": parts}, "The names have other parts now"

    def folder(state, a):
        by = "" if a.get("by") == "none" else a.get("by", "")
        return act(desk, state, {"do": "folder", "kind": by}), "No folders" if not by else f"Folders: {BY[by]}"

    def name(state, a):
        hits = rows_of(told, a)
        if len(hits) != 1:
            raise UserError("Say which one row is meant.")
        return act(desk, state, {"do": "name", "n": hits[0], "text": str(a.get("name", ""))}), f"New name: {line(a.get('name'), 100)}"

    def field(state, a):
        hits, f, value = rows_of(told, a), a.get("field"), line(a.get("value"), 100)
        rows = [dict(r) for r in state["rows"]]
        for i in hits:
            if f == "date":
                found = invoices.days(value)
                if value and not found:
                    raise UserError("Write the date like 31.12.2025.")
                rows[i]["date"] = found[0][1].isoformat() if found else ""
            elif f in ("who", "what"):
                rows[i][f] = value
            else:
                raise UserError("This is not possible here.")
            rows[i]["own"] = ""
        return {**state, "rows": rows}, f"{named(told, hits)}: {FIELD[f]} = {value or '–'}"

    def keep(state, a):
        hits = rows_of(told, a)
        return {**state, "rows": [{**r, "off": True} if i in hits else r for i, r in enumerate(state["rows"])]}, f"Keeps the old name: {named(told, hits)}"
    told = Talk("Files that get new names from what is in them.", [f"{name_} | was {desk.files[r['file']][2]} | {r['kind']} | {r['date']} | {r['who']} | {sign(r['amount']) if r['amount'] is not None else ''}" for r, (_, name_) in zip(state["rows"], made)],
                [Do("pattern", "says which parts the names have", {"parts": {"type": "array", "items": {"enum": list(PARTS)}, "minItems": 1, "maxItems": 6}}, pattern, '"parts":["date","who","amount"]'), Do("folder", "sorts the files into folders", {"by": {"enum": ["none", *FOLDERS[1:]]}}, folder, '"by":"month"'),
                 Do("name", "gives one file a name of the user", {"rows": WORD, "name": WORD}, name, '"rows":"2","name":"..."'), Do("field", "corrects the date, who it is from, or what it is", {"rows": WORD, "field": {"enum": ["date", "who", "what"]}, "value": WORD}, field, '"rows":"2","field":"who","value":"..."'), Do("keep", "leaves files with their old name", {"rows": WORD}, keep, '"rows":"3"')], file=False)
    return told
