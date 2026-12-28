"""Which invoices are paid. The files are sorted by what they hold: bank statements on one side, invoices or a list of invoices on
the other. A payment belongs to an invoice when it names its number, or when amount and name fit. No model decides that."""
import datetime
import re
from itertools import combinations
from pathlib import Path

from ..convert import workbook
from ..convert.suit import Read
from ..util import UserError, file_name
from . import bank, invoices
from .base import WORD, Col, Desk, Made, line, money, preview, table_sheet, totals
from .talk import Do, Talk, count, found, named, rows_of, sign
from .words import PAID

_HEAD = {"number": r"rēķin\w* ?(?:nr|num)|invoice(?: ?(?:no|nr|num|#))?$|dokument\w* ?(?:nr|num)|сч[её]т ?№|номер|^nr\.?$|^no\.?$|number|numurs", "supplier": r"piegādātāj|klient|partner|pircēj|supplier|customer|client|company|vendor|поставщик|клиент|покупател|контрагент|nosaukum|^name$",
         "date": r"^datum|rēķina datum|invoice date|^date|^дата", "due": r"apmaks\w* līdz|termiņ|due|оплатить|срок", "total": r"^kopā|summa|total|amount|gross|итого|сумма", "currency": r"valūta|currency|валюта"}
_HEAD = {k: re.compile(v, re.I) for k, v in _HEAD.items()}


def _list(desk: Desk, path: Path, ext: str, name: str) -> list:
    """A table with one invoice in each row, like the one Klade makes itself or an export of an accounting program."""
    best = []
    for t in Read.of(desk.content(path, ext, name)).tables:
        use = {}
        for want in ("due", "date", "number", "supplier", "total", "currency"):
            c = next((c for c, h in enumerate(t.heads) if c not in use.values() and _HEAD[want].search(h.strip()) and (want != "total" or t.columns[c].kind == "number")), None)
            if want == "total":                                 # net, VAT, total: the last one is what has to be paid
                c = next((c for c in reversed(range(len(t.heads))) if c not in use.values() and _HEAD[want].search(t.heads[c].strip()) and t.columns[c].kind == "number"), None)
            if c is not None:
                use[want] = c
        if not {"number", "total"} <= set(use):
            continue
        rows, sums = [], totals(t)
        for r, row in enumerate(t.body):
            get = lambda k: line(row[use[k]].text, 120) if k in use and row[use[k]] is not None else ""
            number, total = get("number"), invoices.amount(get("total"))
            if r in sums or not number or total is None:
                continue
            dates = {k: (d[0][1].isoformat() if (d := invoices.days(get(k))) else None) for k in ("date", "due")}
            rows.append({"file": name, "page": None, "supplier": get("supplier") or None, "reg": None, "number": number, **dates, "net": None, "vat": None, "total": total, "currency": get("currency") or None, "doubt": [], "made": ""})
        best = max(best, rows, key=len)
    return best


def _sorted(desk: Desk) -> tuple:
    """([bank statements], [lists of invoices], [other files, which should be invoices])"""
    statements, lists, rest = [], [], []
    for path, ext, name in desk.files:
        if ext == ".xml":
            try:
                statements.append((name, bank._one(desk, path, ext, name)))
            except UserError:
                rest.append((path, ext, name))
            continue
        if ext in (".xlsx", ".xlsm", ".csv"):
            own = _list(desk, path, ext, name)
            try:
                got = bank._one(desk, path, ext, name)
            except UserError:
                got = None
            if own and (got is None or len(own) >= len(got["rows"]) and got["start"] is None):
                lists.append((name, own))
            elif got is not None:
                statements.append((name, got))
            else:
                rest.append((path, ext, name))
            continue
        try:
            got = bank._one(desk, path, ext, name)
        except UserError:
            got = None
        if got is not None and (got["start"] is not None and got["end"] is not None or len(got["rows"]) >= 5):
            statements.append((name, got))
        else:
            rest.append((path, ext, name))
    return statements, lists, rest


# ── which payment belongs to which invoice ───────────────────────────────────────────────────────
def _plain(text) -> str:
    return re.sub(r"[\W_]+", "", str(text or "").lower())


def _names(text) -> set:
    text = bank._FORMS.sub(" ", str(text or ""))
    return {w[:6] for w in re.findall(r"[^\W\d_]{4,}", text.lower())}


def _says(payment: dict, number) -> bool:
    """Whether the payment names this invoice. "12" alone could be anything, so short numbers need a word before them."""
    text, plain = f"{payment['details']} {payment['party']}", _plain(number)
    if not plain or not re.search(r"\d", plain):
        return False
    way = r"[\W_]*".join(map(re.escape, plain))
    if len(plain) >= 4:
        return bool(re.search(rf"(?<![^\W_]){way}(?![^\W_])", text, re.I))
    return bool(re.search(rf"(?:rēķin\w*|rek\w*|invoice|inv|nr|no|сч[её]т\w*|№|#)[\W_]*(?:nr|no|№)?[\W_]*{way}(?![^\W_])", text, re.I))


def match(rows: list, payments: list) -> list:
    """[{"by": [payments], "how": number | name | amount | ""}] for every invoice"""
    out, used = [{"by": [], "how": ""} for _ in rows], set()
    due = [abs(r["total"] or 0) for r in rows]
    named = {k: [i for i, r in enumerate(rows) if _says(p, r["number"])] for k, p in enumerate(payments)}
    for k, p in enumerate(payments):                            # one payment for several invoices
        if len(named[k]) > 1 and abs(sum(due[i] for i in named[k]) - abs(p["amount"])) < 0.011:
            for i in named[k]:
                out[i] = {"by": [k], "how": "number"}
            used.add(k)
    for k, p in enumerate(payments):
        if k in used:
            continue
        for i in named[k]:
            if out[i]["how"] != "number" or sum(abs(payments[j]["amount"]) for j in out[i]["by"]) + abs(p["amount"]) <= due[i] + 0.011:
                out[i] = {"by": [*out[i]["by"], k] if out[i]["how"] == "number" else [k], "how": "number"}
                used.add(k)
                break
    for how in ("name", "amount"):
        for i, r in enumerate(rows):
            if out[i]["by"] or not due[i]:
                continue
            fits = [k for k, p in enumerate(payments) if k not in used and abs(abs(p["amount"]) - due[i]) < 0.011 and (not r["date"] or p["date"] >= r["date"] or how == "name" and p["date"] >= _before(r["date"], 14))]
            if how == "name":
                fits = [k for k in fits if _names(r["supplier"]) & _names(f"{payments[k]['party']} {payments[k]['details']}")]
            elif len(fits) > 1 or sum(abs(due[i] - d) < 0.011 for j, d in enumerate(due) if not out[j]["by"]) > 1:
                continue
            if fits:
                k = min(fits, key=lambda k: payments[k]["date"])
                out[i] = {"by": [k], "how": how}
                used.add(k)
    for i, r in enumerate(rows):                                # paid in parts, without a number
        if out[i]["by"] or not due[i]:
            continue
        same = [k for k, p in enumerate(payments) if k not in used and abs(p["amount"]) < due[i] and _names(r["supplier"]) & _names(p["party"]) and (not r["date"] or p["date"] >= r["date"])][:8]
        hit = next((c for n in (2, 3) for c in combinations(same, n) if abs(sum(abs(payments[k]["amount"]) for k in c) - due[i]) < 0.011), None)
        if hit:
            out[i] = {"by": list(hit), "how": "name"}
            used.update(hit)
    return out


def _before(day: str, n: int) -> str:
    return (datetime.date.fromisoformat(day) - datetime.timedelta(days=n)).isoformat()


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def read(desk: Desk) -> dict:
    desk.say(0.05, "Looking what the files are")
    statements, lists, rest = _sorted(desk)
    if not statements:
        raise UserError("There is no bank statement among these files. Excel, CSV or XML from the online bank works best.")
    rows, failed = [r for _, own in lists for r in own], []
    llm = desk.model() if any(ext != ".xml" for _, ext, _ in rest) else None
    if rest:
        whole, desk.files = desk.files, rest
        try:
            more, failed = invoices.collect(desk, llm)
        finally:
            desk.files = whole
        rows += more
    if not rows:
        raise UserError("There are no invoices among these files.")
    payments = sorted((p for _, s in statements for p in s["rows"]), key=lambda p: p["date"])
    return {"rows": rows, "payments": payments, "links": match(rows, payments), "failed": failed, "statements": [n for n, _ in statements], "lists": [n for n, _ in lists], "ai": llm is not None}


def _status(row: dict, link: dict, payments: list, last: str) -> tuple:
    """(paid | part | open | late | more, paid amount)"""
    due, got = abs(row["total"] or 0), round(sum(abs(payments[k]["amount"]) for k in link["by"]), 2)
    if link["by"] and len(link["by"]) == 1 and got > due + 0.011 and link.get("shared"):
        got = due
    if got > due + 0.011:
        return "more", got
    if link["by"] and got >= due - 0.011:
        return "paid", got
    if got:
        return "part", got
    return ("late" if row["due"] and row["due"] < last else "open"), 0.0


def build(desk: Desk, state: dict) -> Made:
    say, rows, payments = PAID[desk.lang], state["rows"], state["payments"]
    last = payments[-1]["date"] if payments else datetime.date.today().isoformat()
    times = {}
    for x in state["links"]:
        for k in x["by"]:
            times[k] = times.get(k, 0) + 1
    links = [{**x, "shared": any(times[k] > 1 for k in x["by"])} for x in state["links"]]
    states = [_status(r, x, payments, last) for r, x in zip(rows, links)]
    day = lambda text: datetime.date.fromisoformat(text) if text else None
    cols = [Col(say["supplier"], wide=36), Col(say["number"]), Col(say["date"], "date"), Col(say["due"], "date"), Col(say["total"], "money", total=True), Col(say["paid"], "money", total=True), Col(say["open"], "money", total=True), Col(say["on"], "date"), Col(say["state"]), Col(say["note"], wide=48)]
    table, notes, formulas = [], {}, {}
    for i, (r, x, (status, got)) in enumerate(zip(rows, links, states)):
        total = abs(r["total"] or 0)
        why = say["amount"] if x["how"] == "amount" else say["several"] if x["shared"] else say["over"].format(off=money(round(got - total, 2))) if status == "more" else ""
        table.append([r["supplier"] or r["file"], r["number"], day(r["date"]), day(r["due"]), total, got, round(total - got, 2), day(payments[x["by"][-1]]["date"]) if x["by"] else None, say[status], why])
        formulas[i, 6] = f"=E{i + 2}-F{i + 2}"
        if status in ("late", "part", "more") or x["how"] == "amount":
            notes[i, 8] = why or say[status]
    made = [table_sheet(say["sheet"], cols, table, total=say["sum"], notes=notes, formulas=formulas)]
    lost = [k for k in range(len(payments)) if k not in times]
    if lost:
        made.append(table_sheet(say["rest"], [Col(say["on"], "date"), Col(say["party"], wide=36), Col(say["details"], wide=60), Col(say["amount_"], "money")], [[day(payments[k]["date"]), payments[k]["party"], payments[k]["details"], payments[k]["amount"]] for k in lost]))
    workbook.write(made, out := desk.folder / f"paid{desk.cache.get('n', 0)}.xlsx", say["sheet"])
    view = {"rows": [{**{k: r[k] for k in ("file", "supplier", "number", "date", "due", "total", "currency")}, "status": s, "got": got, "how": x["how"], "by": x["by"]} for r, x, (s, got) in zip(rows, links, states)],
            "payments": [{**{k: p[k] for k in ("date", "party", "amount")}, "details": p["details"][:90], "used": k in times} for k, p in enumerate(payments)], "failed": state["failed"], "ai": state["ai"], "statements": state["statements"], "lists": state["lists"],
            "count": {k: sum(s == k for s, _ in states) for k in ("paid", "part", "open", "late", "more")}, "open": round(sum(abs(r["total"] or 0) - got for r, (_, got) in zip(rows, states) if got < abs(r["total"] or 0)), 2), "last": last}
    return Made(view, out, f"{file_name(say['title'], 'paid')}.xlsx", "xlsx", preview(made))


def act(desk: Desk, state: dict, a: dict) -> dict:
    i, k = a.get("row"), a.get("n")
    if not isinstance(i, int) or not 0 <= i < len(state["rows"]) or a["do"] not in ("link", "unlink"):
        raise UserError("This is not possible here.")
    links = [dict(x) for x in state["links"]]
    if a["do"] == "unlink":
        links[i] = {"by": [], "how": ""}
    elif isinstance(k, int) and 0 <= k < len(state["payments"]) and k not in links[i]["by"]:
        links[i] = {"by": sorted([*links[i]["by"], k]), "how": "hand"}
    return {**state, "links": links}

# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    payments = state["payments"]
    view = {i: r for i, r in enumerate((desk.cache.get("view") or {}).get("rows", []))}
    paid = [f"{k}. {p['party'] or line(p['details'], 40)} | {p['date']} | {sign(p['amount'])}" for k, p in enumerate(payments, 1)]

    def links(state, a):
        hits = rows_of(told, a)
        by = found(paid, a.get("payment"))
        if not by or len(by) > 12 or len(hits) > 1 and len(by) > 1:
            raise UserError("Say which payment is meant, for example with its amount or its number.")
        for i in hits:
            for k in by:
                state = act(desk, state, {"do": "link", "row": i, "n": k})
        return state, f"{named(told, hits)}: paid with {'; '.join(line(paid[k].split('. ', 1)[1], 60) for k in by[:2])}"

    def loose(state, a):
        hits = rows_of(told, a)
        for i in hits:
            state = act(desk, state, {"do": "unlink", "row": i})
        return state, f"No payment any more: {named(told, hits)}"

    def rows(state):
        return [{"text": told.rows[i], "date": r["date"] or "", "state": (view.get(i) or {}).get("status", "open"), "amounts": {"total": abs(r["total"] or 0), "paid": (view.get(i) or {}).get("got", 0.0), "open": round(abs(r["total"] or 0) - (view.get(i) or {}).get("got", 0.0), 2)}} for i, r in enumerate(state["rows"])]
    told = Talk("Invoices matched against the payments of a bank statement.", [f"{r['supplier'] or r['file']} | {r['number'] or ''} | {r['date'] or ''} | due {r['due'] or '?'} | {sign(abs(r['total'] or 0))} | {(view.get(i) or {}).get('status', '')}" for i, r in enumerate(state["rows"])],
                [Do("pay", "says that a payment belongs to an invoice", {"rows": WORD, "payment": WORD}, links, '"rows":"2","payment":"7"'), Do("unpay", "takes the payment of an invoice away again", {"rows": WORD}, loose, '"rows":"2"'),
                 count(rows, ["total", "paid", "open"], "", {"state": ["paid", "part", "open", "late", "more"]})], "PAYMENTS\n" + "\n".join(paid[:60]), file=False)
    return told
