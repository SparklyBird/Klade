"""Receipts of shops, mostly photos, as one table of expenses. A receipt has its own way to say things: the total is the last big amount, the
VAT stands in a small table under it, and the name of the shop on top. Every value has to stand on the receipt, and the parts have to add up."""
import datetime
import re

from .. import kinds, pdf
from ..convert import workbook
from ..ocr import PICTURES
from ..util import UserError, file_name
from . import bank
from .base import WORD, Col, Desk, Made, line, money, obj, preview, table_sheet
from .invoices import _AMOUNT, _FIRM, _plain, amount, days
from .leaves import amount_pattern, leaves, stem_of, words_pattern
from .talk import FIELD, Do, Talk, count, named, order, rows_of, sign
from .words import CATEGORIES, RECEIPTS, category

FIELDS, AMOUNTS = ("date", "shop", "what", "number", "net", "vat", "total", "paid"), ("net", "vat", "total")
SPENT = [k for k in CATEGORIES if k not in ("income", "salary_in")]
_TOTAL = [re.compile(p, re.I) for p in (r"(?:kop[āaä]|summa|pavisam)?\s*(?:apmaks|samaks)(?:ai|āt|at|a)\b|amount due|total due|to pay|к оплате|zu zahlen",
                                        r"\bkop(?:[āaä]|summa)\W{0,3}(?:eur|€|\(eur\))|total\W{0,3}(?:eur|€|usd|gbp)|итог\W{0,3}(?:eur|руб)?|summe eur", r"\bkop(?:[āaä]|summa)\b|\bpavisam\b|\btotal\b|всего|итого?|\bsumme\b|\bgesamt\b|\bsumma\b")]
_NOT_TOTAL = re.compile(r"star?psumm|subtotal|sub total|atlaid|discount|ietaup|saved|скидк|punkt|bonus|\bp[vu]n\b|\bvat\b|\bндс\b|mwst|bez nod|ar nod|gab\b|preces|items|atlikum|izdot|change|сдача", re.I)
_CARD = re.compile(r"bankas karte|maks\w* karte|karti|kartes? maks|\bkarte\b|visa|mastercard|maestro|contactless|bezkontakt|\bcard\b|картой|карта", re.I)
_CASH = re.compile(r"skaidr\w* naud|skaidrā|\bcash\b|izdot[aā]|наличн", re.I)
_TAX = re.compile(r"\bp[vu]n\b|\bvat\b|\bндс\b|\bmwst\b|\bust\b|nodok", re.I)
_RATE = re.compile(r"(?<!\d)(\d{1,2})(?:[.,]\d{1,2})?\s?%")
_NUMBER = re.compile(r"(?:[čc][ea]k\w*|kvīt\w*|kases? (?:ček\w*|kvīt\w*)|dok(?:uments?)?\.?|receipt|ticket|чек\w*)\s*(?:nr|no|№|#|numurs|number)?\.?\s*[:#№]?\s*([A-Z]{0,4}[-/]?\d[\w/\-]{1,24})", re.I)
_GOODS = re.compile(rf"^(.{{3,60}}?)\s+(?:\d+(?:[.,]\d+)?\s*(?:gab|kg|l|pcs|st|шт|x|\*)?\s*[x*×]?\s*)?({_AMOUNT})\s*[A-E]?\s*$", re.I)
_ROOF = 60                                          # receipts at once

SYSTEM = """You read one receipt of a shop and copy facts from it. The text was read from a photo, so some letters can be wrong.
Rules:
- shop: the name of the shop or company, written properly. Not its address.
- date: the day of the purchase, copied exactly.
- total: what was paid in the end, copied exactly. vat: the VAT amount, not the rate. "" when it is not there. Never calculate.
- what: what was bought, in 2 to 5 words, in the language of the receipt, for example "degviela" or "coffee and sandwiches".
- category: one of the list.
- Reply with ONE JSON object only."""


def _of(text: str) -> list:
    """All amounts in a line, right to left mistakes of the text recognition allowed: "12, 77" """
    text = re.sub(r"(?<=\d)([.,]) (?=\d\d(?!\d))", r"\1", text)
    return [v for x in re.findall(_AMOUNT, text) if (v := amount(x)) is not None]


def _taxes(lines: list, total) -> tuple:
    """(net, vat): from lines like "A 21,00% 10,55 2,22 12,77", added up over all rates"""
    seen, net, vat = set(), 0.0, 0.0
    for i, x in enumerate(lines):
        near = " ".join(lines[max(0, i - 3):i + 1])
        if not (_TAX.search(near) or _RATE.search(x)):
            continue
        values = [abs(v) for v in _of(x) if v]
        rates = [int(r) for r in _RATE.findall(x) if 0 < int(r) < 30]
        for a in values:                                        # the rate itself can look like an amount: 21,00
            for b in values:
                if a > b and (a, b) not in seen and any(abs(a * r / 100 - b) < 0.02 for r in rates or (21, 12, 5)) and (total is None or a + b <= total + 0.02):
                    if not any(abs(a - p) < 0.005 and abs(b - q) < 0.005 for p, q in seen):
                        seen.add((a, b))
                        net, vat = round(net + a, 2), round(vat + b, 2)
                    break
    if seen and (total is None or net + vat <= total + 0.021):
        return (net, vat) if total is None or abs(net + vat - total) < 0.021 else (round(total - vat, 2), vat)
    if total is not None:                                       # only the VAT is named
        for x in lines:
            if _TAX.search(x):
                rates = [int(r) for r in _RATE.findall(x) if 0 < int(r) < 30] or [21, 12, 5]
                for v in _of(x):
                    if 0 < v < total and any(abs(total * r / (100 + r) - v) < 0.02 for r in rates):
                        return round(total - v, 2), v
    return None, None


def _clean(text: str) -> str:
    """Without the specks beside the words that the text recognition took for signs: "~~ Rupjmaize", "Pie Bākas i" """
    text = re.sub(r"^(?:(?:[^\w\"“„«(]+|[\da-z])\s+)+(?=\S*[^\W\d_]{2})", "", text.strip())
    return re.sub(r"(?:\s+(?:[^\w\s]+|[a-z]))+$", "", text).strip(" .,-*|;:=_~")


def _shop(lines: list) -> str:
    for x in lines[:12]:
        if (m := _FIRM.search(x)) and len(re.sub(r"\W|\d", "", m[0])) > 4:
            return line(re.split(r"\s{2,}|,|\bPVN\b|\bReģ\b|\bVAT\b", _clean(m[0]), flags=re.I)[0], 60).strip(" .,|;:")
    for x in lines[:6]:
        words = re.sub(r"[^\w\s&.'’-]", " ", x)
        if len(re.findall(r"[^\W\d_]", words)) >= 4 and len(re.findall(r"\d", words)) < 3:
            return line(_clean(words), 60)
    return ""


def _goods(lines: list, end: int) -> str:
    """What was bought: the dearest things of the list"""
    found = []
    for above, x in zip(lines, lines[1:end]):
        if re.match(r"[\d.,]+\s*(?:\S{1,4}\s*)?[x*×х]\s*[\d.,]+", x, re.I) and not _of(above) and re.search(r"[^\W\d_]{3}", above):          # "41,20 l x 1,549" belongs to the line above
            x = f"{above} {(re.findall(_AMOUNT, x) or [''])[-1]}"
        m = _GOODS.match(x)
        if m and not _NOT_TOTAL.search(x) and not _TAX.search(x) and len(re.findall(r"[^\W\d_]", m[1])) > 3 and (v := amount(m[2])) and v > 0:
            found.append((v, line(_clean(re.sub(r"\s+\d+(?:[.,]\d+)?\s*(?:gab|kg|[x*×х]).*$", "", m[1], flags=re.I)), 32)))
    return ", ".join(dict.fromkeys(name for _, name in sorted(found, key=lambda f: -f[0])[:3]))


def by_rules(text: str) -> dict:
    lines = [" ".join(x.split()) for x in text.split("\n") if x.strip()]
    total, at = None, len(lines)
    for find in _TOTAL:
        hits = [(i, v) for i, x in enumerate(lines) if find.search(x) and not _NOT_TOTAL.search(x) and (v := (_of(x) or (_of(lines[i + 1]) if i + 1 < len(lines) and len(re.findall(r"[^\W\d_]", lines[i + 1])) < 5 else []) or [None])[-1])]
        if hits:
            at, total = max(hits, key=lambda h: h[1])
            break
    if total is None:                                           # a slip of the card terminal, or the word was not readable
        hits = [(i, v) for i, x in enumerate(lines) if _CARD.search(x) and (v := (_of(x) or [None])[-1])]
        at, total = hits[-1] if hits else (len(lines), None)
    known = days(text)
    timed = [d for a, d in known if re.search(r"\d{1,2}:\d\d", text[max(0, a - 14):a + 28])]
    today = datetime.date.today()
    day = next((d for d in [*timed, *(d for _, d in known)] if datetime.date(2000, 1, 1) <= d <= today + datetime.timedelta(days=1)), None)
    net, vat = _taxes(lines, total)
    m = _NUMBER.search(text)
    card, cash = _CARD.search(text), _CASH.search(text)
    return {"date": day.isoformat() if day else None, "shop": _shop(lines) or None, "what": _goods(lines, at) or None, "number": m[1] if m else None, "net": net, "vat": vat, "total": total,
            "paid": "card" if card else "cash" if cash else None}


def one(text: str, llm=None) -> dict:
    """The facts of one receipt. What the model says about amounts and the date has to stand there."""
    row, doubt, cat = by_rules(text), [], ""
    if llm is not None:
        names = {k: CATEGORIES[k][0] for k in SPENT}
        asked = llm.complete_json(SYSTEM, "CATEGORIES\n" + "; ".join(f"{k} = {v}" for k, v in names.items()) + f"\n\nRECEIPT\n{text[:5000]}\n\nJSON shape: {{\"shop\":\"...\",\"date\":\"...\",\"total\":\"...\",\"vat\":\"...\",\"what\":\"...\",\"category\":\"food\"}}", 260,
                                  obj(shop=WORD, date=WORD, total=WORD, vat=WORD, what=WORD, category={"enum": SPENT}))
        asked = asked if isinstance(asked, dict) else {}
        amounts, known = {abs(v) for v in _of(text)}, {d for _, d in days(text)}
        total, found = amount(line(asked.get("total"), 40)), days(line(asked.get("date"), 40))
        if total in amounts and (row["total"] is None or total != row["total"] and row["vat"] is None):
            row["total"] = total
            row["net"], row["vat"] = _taxes([" ".join(x.split()) for x in text.split("\n") if x.strip()], total)
        elif row["total"] is not None and total is not None and total != row["total"]:
            doubt.append("total")
        if row["date"] is None and found and found[0][1] in known:
            row["date"] = found[0][1].isoformat()
        vat = amount(line(asked.get("vat"), 40))
        if row["vat"] is None and vat and row["total"] and vat in amounts and vat < 0.2 * row["total"]:
            row["net"], row["vat"] = round(row["total"] - vat, 2), vat
        shop, what = line(asked.get("shop"), 60), line(asked.get("what"), 60)
        if shop and (set(_plain(w)[:4] for w in shop.split() if len(w) > 2) & {_plain(w)[:4] for w in text.split()}):
            row["shop"] = shop
        if what and not re.search(r"\d{3}", what):
            row["what"] = what
        cat = asked.get("category") if asked.get("category") in SPENT else ""
    row["doubt"] = doubt
    return {**row, **_sorted(row, text, cat)}


def _key(row: dict) -> str:
    return bank.key_of({"party": row["shop"] or "", "details": row["what"] or ""})


def _sorted(row: dict, text: str, asked: str) -> dict:
    """The category: what the user chose for this shop before, then a rule for its name, then the model, then a rule for its words."""
    if (known := bank._learned().get(_key(row))) in SPENT:
        return {"category": known, "by": "user"}
    rule = lambda words: next((k for k, find in bank._RULES if k in SPENT and k not in ("bank", "cash", "taxes", "wages", "goods", "services") and find.search(words)), "")
    if cat := rule(row["shop"] or ""):                          # a shop everybody knows
        return {"category": cat, "by": "rules"}
    if asked and asked != "other":
        return {"category": asked, "by": "ai"}
    cat = rule(f"{row['shop']} {row['what']}") or rule(text[:600])
    return {"category": cat or "other", "by": "rules" if cat else ""}


def _parts(desk: Desk, path, ext: str, name: str) -> list:
    """[(page, text)]: a PDF of a scanner has a receipt on every page, a long one has a page without a total"""
    if ext != ".pdf":
        c = desk.content(path, ext, name)
        rows = [" ".join(" ".join(x.text.split()) for x in r if x is not None and x.text) for p in c.pieces for r in (p.grid.rows if p.grid else [])] if any(p.grid for p in c.pieces) else [p.text for p in c.pieces]
        return [(1, "\n".join([*c.header, *rows]))]
    out = []
    with pdf.open(path) as doc:
        for n, page in enumerate(doc, 1):
            text = page.lined_up()
            if out and by_rules(out[-1][1])["total"] is None:
                out[-1] = (out[-1][0], f"{out[-1][1]}\n{text}")
            elif text.strip():
                out.append((n, text))
    return out


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def read(desk: Desk) -> dict:
    llm, rows, failed = desk.model(), [], []
    for i, (path, ext, name) in enumerate(desk.files):
        if desk.stopped():
            break
        desk.say(i / len(desk.files), f"Reading {name}")
        try:
            parts = _parts(desk, path, ext, name)
        except UserError as e:
            failed.append([name, str(e)])
            continue
        got = 0
        whole = [t for _, t in parts] + ([p.text for p in desk.content(path, ext, name).pieces if p.text] if ext != ".pdf" else [])
        if kinds.of_text("\n".join(whole)) == "report":         # the slides or pages of a report, each on its own, look like nothing
            failed.append([name, kinds.WRONG["report", "receipt"]])
            continue
        for page, text in parts:
            if kinds.of_text(text) in ("report", "statement", "contract") or len(rows) >= _ROOF:
                continue
            row = one(text, llm)
            if row["total"] is None and (row["date"] is None or len(text) > 6000) and ext not in PICTURES and not (row["date"] and row["shop"] and len(text) < 3000):
                continue
            rows.append({"file": i, "page": page, **row})
            got += 1
        if not got:
            failed.append([name, "This does not look like a receipt."])
    if not rows:
        raise UserError(failed[0][1] if len(failed) == 1 else "None of these files looks like a receipt.")
    return {"rows": sorted(rows, key=lambda r: r["date"] or "9"), "failed": failed, "ai": llm is not None}


def _notes(rows: list, say: dict) -> list:
    out, seen = [], {}
    for i, r in enumerate(rows):
        why = {"total": say["unsure"]} if "total" in r["doubt"] else {}
        why.update({f: say["missing"] for f in ("date", "shop", "total") if r[f] is None})
        if None not in (r["net"], r["vat"], r["total"]) and abs(r["net"] + r["vat"] - r["total"]) > 0.021:
            why["total"] = say["wrong"].format(right=money(round(r["net"] + r["vat"], 2)))
        key = (_plain(r["shop"] or ""), r["date"], r["total"])
        if all(key):
            if key in seen:
                why["shop"] = say["twice"]
                out[seen[key]].setdefault("shop", say["twice"])
            seen.setdefault(key, i)
        out.append(why)
    return out


def build(desk: Desk, state: dict) -> Made:
    say, rows, lang = RECEIPTS[desk.lang], state["rows"], desk.lang
    notes, names = _notes(rows, say), [n for _, _, n in desk.files]
    fields = ("date", "shop", "what", "category", "net", "vat", "total", "paid", "number", "file")
    cols = [Col(say["nr"], "number"), *(Col(say[f], "date" if f == "date" else "money" if f in AMOUNTS else "text", 40 if f in ("shop", "what", "file") else 0, f in AMOUNTS) for f in fields), Col(say["note"], wide=44)]
    table, marked = [], {}
    for i, r in enumerate(rows):
        shown = {**r, "date": datetime.date.fromisoformat(r["date"]) if r["date"] else None, "category": category(r["category"], lang), "paid": say.get(r["paid"] or "", ""), "file": names[r["file"]]}
        table.append([i + 1, *(shown[f] for f in fields), ". ".join(dict.fromkeys(notes[i].values()))])
        marked.update({(i, 1 + fields.index(f)): why for f, why in notes[i].items()})
    made = [table_sheet(say["sheet"], cols, table, total=say["sum"], notes=marked)]
    if made[0].rows and len(rows):
        made[0].rows[-1][0].text = say["sum"]
    by = {}
    for r in rows:
        by.setdefault(r["category"], []).append(r)
    order_ = sorted(by, key=lambda k: -sum(r["total"] or 0 for r in by[k]))
    last, sheet = len(rows) + 1, say["sheet"].replace("'", "''")
    if len(rows) > 1:
        formulas = {(i, 2 + j): f"=SUMIF('{sheet}'!$E$2:$E${last},$A{i + 2},'{sheet}'!${c}$2:${c}${last})" for i in range(len(order_)) for j, c in enumerate("FGH")}
        made.append(table_sheet(say["by"], [Col(say["category"], wide=34), Col(say["count"], "number", total=True), *(Col(say[f], "money", total=True) for f in AMOUNTS)],
                                [[category(k, lang), len(by[k]), *(round(sum(r[f] or 0 for r in by[k]), 2) for f in AMOUNTS)] for k in order_], total=say["sum"], formulas=formulas))
    workbook.write(made, out := desk.folder / f"receipts{desk.cache.get('n', 0)}.xlsx", say["sheet"])
    own, view = leaves(desk), []
    for i, r in enumerate(rows):
        leaf = own.leaf(r["file"], r["page"])
        view.append({**{k: r[k] for k in (*FIELDS, "category", "by", "page")}, "file": names[r["file"]], "why": notes[i], "leaf": leaf, "box": own.box(leaf, rf"(?:kop\w*|apmaks\w*|total|итог\w*|к оплате)\D{{0,24}}{amount_pattern(r['total'])}" if r["total"] is not None else "", amount_pattern(r["total"]), words_pattern(r["shop"]))})
    days_ = sorted(r["date"] for r in rows if r["date"])
    return Made({"rows": view, "names": {k: category(k, lang) for k in SPENT}, "failed": state["failed"], "ai": state["ai"], "look": sum(bool(n) for n in notes), "total": round(sum(r["total"] or 0 for r in rows), 2), "vat": round(sum(r["vat"] or 0 for r in rows), 2),
                 "cats": [[k, round(sum(r["total"] or 0 for r in by[k]), 2)] for k in order_], "from": days_[0] if days_ else "", "to": days_[-1] if days_ else "", "pages": own.pdf is not None, "leaves": len(own.pages.sizes) if own.pages else 0},
                out, f"{file_name(stem_of(desk, say['sheet']), 'receipts')}.xlsx", "xlsx", preview(made), own.pdf)


def act(desk: Desk, state: dict, a: dict) -> dict:
    rows, i = [dict(r) for r in state["rows"]], a.get("row", -1)
    if not isinstance(i, int) or not 0 <= i < len(rows):
        raise UserError("This row is not there any more.")
    r = rows[i]
    if a["do"] == "drop":
        if len(rows) == 1:
            raise UserError("Leave at least one row in.")
        del rows[i]
    elif a["do"] == "category" and a.get("category") in SPENT:
        bank.learn(_key(r), a["category"])
        for x in rows:                                          # the same shop, and nobody has chosen something else there
            if x is r or _key(x) == _key(r) and x["by"] != "hand":
                x.update(category=a["category"], by="user")
        r["by"] = "hand"
    elif a["do"] == "set" and a.get("field") in FIELDS:
        f, text = a["field"], line(a.get("text"), 120)
        if f in AMOUNTS:
            value = amount(text)
            if text and value is None:
                raise UserError("This is not an amount.")
            r[f] = value
            if f != "net" and r["total"] is not None and r["vat"] is not None:
                r["net"] = round(r["total"] - r["vat"], 2)
        elif f == "date":
            found = days(text)
            if text and not found:
                raise UserError("Write the date like 31.12.2025.")
            r[f] = found[0][1].isoformat() if found else None
        elif f == "paid":
            r[f] = text if text in ("card", "cash") else None
        else:
            r[f] = text or None
        r["doubt"] = [x for x in r["doubt"] if x != f]
    else:
        raise UserError("This is not possible here.")
    return {**state, "rows": rows}


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    lang = desk.lang

    def text_of(r) -> str:
        return " | ".join((r["shop"] or "?", r["date"] or "", r["what"] or "", sign(r["total"]), category(r["category"], lang)))

    def put(state, a):
        hits = rows_of(told, a)
        if a.get("field") not in ("date", "shop", "what", "vat", "total", "paid", "number"):
            raise UserError("This is not possible here.")
        for i in hits:
            state = act(desk, state, {"do": "set", "row": i, "field": a["field"], "text": str(a.get("value", ""))})
        return state, f"{named(told, hits)}: {FIELD[a['field']]} = {line(a.get('value'), 60) or '–'}"

    def into(state, a):
        hits, cat = rows_of(told, a), a.get("category")
        if cat not in SPENT:
            raise UserError("There is no such category.")
        rows = [dict(r) for r in state["rows"]]
        for i in hits:
            rows[i].update(category=cat, by="hand")
        if len({_key(rows[i]) for i in hits}) < len(hits) or len(hits) == 1:
            bank.learn(_key(rows[hits[0]]), cat)
        return {**state, "rows": rows}, f"{named(told, hits)}: {category(cat, lang)}"

    def drop(state, a):
        hits = rows_of(told, a)
        if len(hits) >= len(state["rows"]):
            raise UserError("Leave at least one row in.")
        return {**state, "rows": [r for i, r in enumerate(state["rows"]) if i not in hits]}, f"Taken out: {named(told, hits)}"

    def rows(state):
        return [{"text": text_of(r), "date": r["date"] or "", "category": r["category"], "paid": r["paid"] or "", "amounts": {k: r[k] for k in ("total", "vat", "net")}} for r in state["rows"]]
    told = Talk("Receipts of shops as a table of expenses.", [text_of(r) for r in state["rows"]],
                [Do("category", "puts receipts into a category", {"rows": WORD, "category": {"enum": SPENT}}, into, '"rows":"rimi","category":"food"'), Do("set", "changes a value. Dates like 31.12.2025, paid is card or cash", {"rows": WORD, "field": {"enum": ["date", "shop", "what", "vat", "total", "paid", "number"]}, "value": WORD}, put, '"rows":"2","field":"shop","value":"..."'),
                 Do("drop", "takes receipts out of the table", {"rows": WORD}, drop, '"rows":"3"'), order({"date": lambda r: r["date"], "shop": lambda r: (r["shop"] or "").lower(), "category": lambda r: r["category"], "total": lambda r: r["total"]}),
                 count(rows, ["total", "vat", "net"], "", {"category": SPENT, "paid": ["card", "cash"]})], "CATEGORIES\n" + "; ".join(f"{k} = {CATEGORIES[k][0]}" for k in SPENT), key="rows", file=False)
    return told
