"""Are the partners still there, and are their VAT numbers valid? Klade finds the numbers in a list or a text and sees typing mistakes by itself. The registers
are asked only when the user presses the button, and they get nothing but the numbers."""
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from ..calc import rates
from ..convert import workbook
from ..convert.suit import Read
from ..util import UserError
from . import registers
from .balance import _same, _words
from .base import WORD, Col, Desk, Made, line, preview, table_sheet, totals
from .bill import _wrong_reg
from .talk import Do, Talk, count, named, rows_of
from .words import PARTNERS

MOST = 300
_VAT = re.compile(rf"(?<![A-Z0-9])(?:{'|'.join(f'{k}[ .-]?{v}' for k, v in registers.VAT.items())}|GR[ .-]?\d{{9}})(?![A-Z0-9])")
_ROUGH = re.compile(r"(?<![A-Z0-9])(LV)[ .-]?(\d[\d ]{5,14}\d)(?![A-Z0-9])")
_REG = re.compile(r"(?<![\dA-Z,/-])(?<!\d\.)([459]0\d{9})(?![\d/-]|[.,]\d)")
_NAME = re.compile(r"nosaukum|klient|pircēj|piegādātāj|partner|uzņēmum|firma|\bname|customer|supplier|company|vendor|назван|клиент|поставщик|покупател|контрагент|компани", re.I)
_FORM = re.compile(r"(?:(?<!\w)(?:SIA|AS|IK|ZS|UAB|AB|OÜ|GmbH|Ltd|LLC|ООО)\b\.?\s*[\"“„«]?[^\W\d_][^\n,;|:()]{1,60}|[^\W\d_][^\n,;|:()]{1,60}?,?\s(?:SIA|AS|UAB|AB|OÜ|GmbH|Ltd\.?|LLC)(?!\w))")

_LABEL = re.compile(r":\s*$|\breģ|numur|\bnr\b|\breg\.?\s?(?:no|nr|code)|regist|\bvat\b|\bpvn\b|адрес|\bрег|\bндс\b|номер", re.I)            # "Reg. No.", and not a name


def _firm(text: str) -> str:
    """The first company with its legal form in a text, or nothing"""
    for x in text.split("\n"):
        if (m := _FORM.search(x)) and not _LABEL.search(name := re.split(r"\s+(?=(?:vienot\w*\.?\s)?(?:reģ|reg|рег)\b|\d{6,}|PVN\b|VAT\b)", m[0], maxsplit=1, flags=re.I)[0]):
            return _clean(name)
    return ""


def _clean(name: str) -> str:
    """Without what stands around it. Quotation marks stay when both are there: SIA “Morning”"""
    name = name.strip(" ,;|:–-")
    if len(re.findall("[\"“”„«»]", name)) % 2:
        name = re.sub("[\"“”„«»]", "", name)
    return name[1:-1] if name[:1] in "\"“„«" and name[-1:] in "\"”“»" else name


def _numbers(text: str) -> tuple:
    """(VAT number, registration number, whether it is written wrong)"""
    up = text.upper().replace("\u00a0", " ")
    vat = re.sub(r"[ .-]", "", m[0]) if (m := _VAT.search(up)) else ""
    if vat.startswith("GR"):                                    # Greece is EL there
        vat = "EL" + vat[2:]
    if not vat and (m := _ROUGH.search(up)):
        return "LV" + m[2].replace(" ", ""), "", True
    reg = m[1] if (m := _REG.search(up)) else ""
    if vat[:2] == "LV" and vat[2] in "459":
        reg = reg or vat[2:]
    return vat, reg, bool(vat[:2] == "LV" and vat[2] in "459" and _wrong_reg(vat[2:]) or reg and _wrong_reg(reg))


def read(desk: Desk) -> dict:
    desk.say(0.1, "Looking for the numbers")
    rows, seen = [], {}

    def add(name: str, text: str):
        vat, reg, wrong = _numbers(text)
        if not vat and not reg:
            return
        key = reg or vat
        if key in seen:
            seen[key]["name"] = seen[key]["name"] or name
            seen[key]["vat"] = seen[key]["vat"] or vat
            return
        seen[key] = row = {"name": line(name, 90), "vat": vat, "reg": reg, "typo": wrong, "said": None}
        rows.append(row)

    def lines(text: str):
        for x in text.split("\n"):
            hits = [m.start() for m in _VAT.finditer(x.upper())] + [m.start() for m in _REG.finditer(x)] or ([0] if _ROUGH.search(x.upper()) else [])
            if hits:
                add(_firm(x) or _clean(x[:min(hits)]), x)
    if desk.text:
        lines(desk.text)
    for path, ext, name in desk.files:
        content = desk.content(path, ext, name)
        tables = Read.of(content).tables
        before = len(rows)
        for t in tables:
            sums = totals(t)
            c = next((c for c, h in enumerate(t.heads) if _NAME.search(h) and not re.search(r"\bnr\b|numur|kod|code|number|№|номер", h, re.I)), None)
            if c is None:
                c = next((c for c, k in enumerate(t.columns) if k.kind == "text" and sum(bool(r[c] and re.search(r"[^\W\d_]{3}", r[c].text)) for r in t.body) > len(t.body) / 2), None)
            named = c is not None and bool(_NAME.search(t.heads[c]))
            whole = ["\n".join(x.text for x in r if x is not None and x.text) for r in t.body]
            for i, r in enumerate(t.body):
                if i not in sums:
                    name = r[c].text if c is not None and r[c] is not None else ""
                    if not named and (not name.strip() or _LABEL.search(name)):                # no list, but a page about one company: its name stands above the number
                        name = next((n for k in range(i, max(-1, i - 7), -1) if (n := _firm(whole[k]))), "")
                    add(name, " | ".join(" ".join(x.text.split()) for x in r if x is not None and x.text))
        if len(rows) == before:
            lines("\n".join(p.text for p in content.pieces if p.text))
    if not rows:
        raise UserError("Klade found no VAT number and no registration number here.")
    return {"rows": rows[:MOST], "cut": len(rows) > MOST, "day": ""}


# ── what the registers said, in one word ─────────────────────────────────────────────────────────
def judged(r: dict) -> tuple:
    """(good | look | bad | open, [why])"""
    if r["typo"]:
        return "bad", ["typo"]
    s = r["said"]
    if s is None:
        return "open", []
    why, vat, firm = [], s.get("vat"), s.get("firm")
    if vat and vat["valid"] is False:
        why.append("invalid")
    if firm:
        why += [k for k in ("ended", "insolvent", "stopped") if firm[k]]
        if firm["known"] is False:
            why.append("unknown")
    bad = bool({"invalid", "ended", "unknown"} & set(why))
    real = firm and firm["name"] or vat and vat["name"] or ""
    if r["name"] and real and not _same(_words(r["name"]), _words(real)):
        why.append("other_name")
    gaps = ([vat["why"]] if vat and vat["valid"] is None else []) + (["gap"] if firm and (firm["gaps"] or firm["known"] is None) else [])
    return ("bad" if bad else "look" if why else "open" if gaps else "good"), why + gaps


def online(desk: Desk, state: dict, only=None) -> dict:
    if not registers.online():
        raise UserError("Going online is switched off.")
    todo = [i for i, r in enumerate(state["rows"]) if not r["typo"] and (only is None or i in only)]
    done, said, silent = [0], {}, Counter()                     # after three numbers without an answer a country is left in peace

    def one(i):
        r = state["rows"][i]
        if desk.stopped():
            return
        vat = r["vat"] and (registers.vies(r["vat"]) if silent[r["vat"][:2]] < 3 else {"valid": None, "name": "", "address": "", "why": "offline"})
        if vat:
            silent[r["vat"][:2]] = silent[r["vat"][:2]] + 1 if vat["why"] == "offline" else 0
        said[i] = {**({"vat": vat} if vat else {}), **({"firm": registers.company(r["reg"])} if r["reg"] else {})}
        done[0] += 1
        desk.say(done[0] / len(todo), f"Asking the registers, {done[0]} of {len(todo)}")
    with ThreadPoolExecutor(3) as pool:                         # not more at once, they are for everybody
        list(pool.map(one, todo))
    return {**state, "rows": [{**r, "said": said[i]} if i in said else r for i, r in enumerate(state["rows"])], "day": rates.today().isoformat()}


def build(desk: Desk, state: dict) -> Made:
    w, n, rows = PARTNERS[desk.lang], desk.cache.get("n", 0), []
    day = lambda iso: ".".join(reversed(iso.split("-")))
    for r in state["rows"]:
        how, why = judged(r)
        s = r["said"] or {}
        vat, firm = s.get("vat") or {}, s.get("firm") or {}
        said = "; ".join(w[k].format(d=day(firm.get(k, "")) if firm.get(k) not in ("?", "", None) else "", x=firm.get("name") or vat.get("name", "")).strip() for k in why)
        rows.append({"name": r["name"], "vat": r["vat"], "reg": r["reg"], "how": how, "why": why, "valid": vat.get("valid"), "real": firm.get("name") or vat.get("name", ""), "address": firm.get("address") or vat.get("address", ""), "text": said})
    cols = [Col(w["name"], wide=36), Col(w["vat"]), Col(w["reg"]), Col(w["state"]), Col(w["remark"], wide=48), Col(w["real"], wide=36), Col(w["address"], wide=48)]
    notes = {(i, 3): r["text"] for i, r in enumerate(rows) if r["how"] in ("bad", "look")}
    made = [table_sheet(w["sheet"], cols, [[r["name"], r["vat"], r["reg"], w[f"is_{r['how']}"], r["text"], r["real"], r["address"]] for r in rows], notes=notes)]
    workbook.write(made, out := desk.folder / f"partners{n}.xlsx", w["sheet"])
    view = {"rows": rows, "day": state["day"], "cut": state["cut"], "count": {k: sum(r["how"] == k for r in rows) for k in ("good", "look", "bad", "open")}}
    return Made(view, out, f"{w['sheet']}{' ' + state['day'] if state['day'] else ''}.xlsx", "xlsx", preview(made))


def act(desk: Desk, state: dict, a: dict) -> dict:
    i = a.get("row")
    if a["do"] == "online":
        return online(desk, state)
    if isinstance(i, int) and 0 <= i < len(state["rows"]):
        if a["do"] == "drop" and len(state["rows"]) > 1:
            return {**state, "rows": [r for k, r in enumerate(state["rows"]) if k != i]}
        if a["do"] == "number":
            vat, reg, wrong = _numbers(line(a.get("text"), 60))
            if not vat and not reg:
                raise UserError("This is no VAT number and no registration number.")
            return {**state, "rows": [{**r, "vat": vat, "reg": reg, "typo": wrong, "said": None} if k == i else r for k, r in enumerate(state["rows"])]}
    raise UserError("This is not possible here.")


def talk(desk: Desk, state: dict) -> Talk:
    view = (desk.cache.get("view") or {}).get("rows", [])

    def drop(s, a):
        hits = rows_of(told, a)
        if len(hits) >= len(s["rows"]):
            raise UserError("At least one row has to stay.")
        return {**s, "rows": [r for i, r in enumerate(s["rows"]) if i not in hits]}, f"Left out: {named(told, hits)}"
    words = {"good": "in order", "look": "look at it", "bad": "NOT in order", "open": "not checked"}
    rows = lambda s: [{"text": told.rows[i], "date": "", "state": r["how"], "amounts": {}} for i, r in enumerate(view)]
    return (told := Talk("Business partners with their VAT and registration numbers, checked in public registers. The user presses \"Check online\", you cannot.", [f"{r['name']} | {r['vat'] or r['reg']} | {words[r['how']]}{' | ' + r['text'] if r['text'] else ''}" for r in view],
                         [Do("drop", "takes partners out of the list", {"rows": WORD}, drop, '"rows":"2"'), count(rows, ["none"], "", {"state": ["good", "look", "bad", "open"]})], key="rows"))
