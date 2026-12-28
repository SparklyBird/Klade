"""An account for every invoice and every payment, as a journal of entries. The rules and the model only propose, the user confirms, and
Klade remembers what was chosen for a partner. Both sides of an entry come from fixed rules, so the journal always balances."""
import csv
import datetime
import re
from collections import defaultdict

from ..convert import workbook
from ..util import UserError, file_name
from . import bank, bill, chart, invoices, paid
from .base import WORD, Col, Desk, Made, line, many, obj, preview, table_sheet
from .leaves import stem_of
from .talk import Do, Talk, count, named, rows_of, sign
from .words import ACCOUNTS

SIDES = ("buy", "sell", "out", "in")                # invoice received, invoice written, money paid, money received
_SETTLES = re.compile(r"rēķin|\brek\b|faktūr|invoice|\binv\b|pavadzīm|сч[её]т|накладн", re.I)
_MOST = 140                                         # accounts the model gets to choose from

SYSTEM = """You help a bookkeeper. For every invoice or payment you choose the account it belongs to, only from the list.
Rules:
- "bought" is an invoice of a supplier: choose what kind of cost it is. "sold": what kind of income.
- "paid" and "received" are payments of the bank account: choose the account on the other side.
- Think about what the partner does: a petrol station is fuel, a phone company is communication, a court bailiff is a fine.
- "?" when it is not clear. A wrong account is worse than none.
- Reply with ONE JSON object only."""


def key_of(row: dict) -> str:
    return f"{row['side']}:{bank.key_of({'party': row['party'], 'details': row['what']})}"


def _rows(desk: Desk) -> tuple:
    """(rows, failed): what was bought, sold, paid and received"""
    statements, lists, rest = paid._sorted(desk)
    bills, failed = [r for _, own in lists for r in own], []
    if rest:
        whole, desk.files = desk.files, rest
        try:
            more, failed = invoices.collect(desk, desk.model() if any(e != ".xml" for _, e, _ in rest) else None)
        finally:
            desk.files = whole
        bills += more
    own = bill._kept().get("seller") or {}
    me = invoices._plain(bank._FORMS.sub("", str(own.get("name", ""))))
    code = re.sub(r"\D", "", str(own.get("reg", "")))
    rows = []
    for r in bills:
        sold = bool(me and len(me) > 3 and me in invoices._plain(r["supplier"] or "") or code and code in re.sub(r"\D", "", r["reg"] or ""))
        rows.append({"side": "sell" if sold else "buy", "date": r["date"], "party": r["supplier"] or r["file"], "what": f"{r['number'] or ''}", "net": r["net"], "vat": r["vat"], "total": r["total"], "currency": r["currency"] or "", "file": r["file"], "pays": None})
    payments = sorted((p for _, s in statements for p in s["rows"]), key=lambda p: p["date"])
    currency = next((s["currency"] for _, s in statements if s["currency"]), "")
    links = paid.match(bills, payments) if bills and payments else []
    belongs = {k: i for i, x in enumerate(links) if x["how"] in ("number", "name") for k in x["by"]}
    for k, p in enumerate(payments):
        rows.append({"side": "in" if p["amount"] > 0 else "out", "date": p["date"], "party": p["party"] or line(p["details"], 60), "what": line(p["details"], 160), "net": None, "vat": None, "total": abs(p["amount"]), "currency": currency, "file": "", "pays": belongs.get(k)})
    return rows, failed


def _guess(row: dict, d: dict) -> tuple:
    """(account, who says so) without the model"""
    fixed = d["fixed"]
    if row["pays"] is not None:
        return fixed["suppliers" if row["side"] == "out" else "buyers"], "paid"
    if (known := d["keys"].get(key_of(row))) and known in chart.names(d, "en"):
        return known, "user"
    if row["side"] == "sell":
        return fixed["sales"], "rules"
    if row["side"] in ("out", "in") and _SETTLES.search(row["what"]):
        return fixed["suppliers" if row["side"] == "out" else "buyers"], "rules"
    if row["side"] == "in":
        return "", ""
    cat = bank.by_rules({"party": row["party"], "details": row["what"], "amount": -1})
    found = chart.nearest(chart.BY_CATEGORY[cat], d) if cat in chart.BY_CATEGORY else ""
    if row["side"] == "buy" and found[:1] in ("2", "5"):        # an invoice is no debt and no money
        found = ""
    return (found, "rules") if found else ("", "")


def _asked(llm, rows: list, d: dict, lang: str, say, stopped):
    """The rest goes to the model, one question for each partner."""
    names, groups = chart.names(d, lang), defaultdict(list)
    for r in rows:
        if not r["account"]:
            groups[key_of(r)].append(r)
    keys = list(groups)
    if not keys:
        return
    use = sorted(names, key=lambda n: (n[:1] not in "678", n[:1] not in "125", len(n), n))[:_MOST]
    told = "\n".join(f"{n} {line(names[n], 60)}" for n in sorted(use))
    word = {"buy": "bought", "sell": "sold", "out": "paid", "in": "received"}
    for at in range(0, len(keys), 12):
        if stopped():
            return
        part = keys[at:at + 12]
        say(0.6 + 0.35 * at / len(keys), f"Looking for the accounts ({at} of {len(keys)})")
        lines = "\n".join(f"{i}. {word[groups[k][0]['side']]} | {line(groups[k][0]['party'], 60)} | {line(groups[k][0]['what'], 90)} | {sign(groups[k][0]['total'])}" for i, k in enumerate(part, 1))
        data = llm.complete_json(SYSTEM, f"ACCOUNTS\n{told}\n\nROWS\n{lines}\n\nJSON shape: {{\"items\":[{{\"n\":1,\"account\":\"7710\"}}]}}", 60 + 26 * len(part), obj(items=many(obj(n={"type": "integer"}, account={"enum": ["?", *use]}), len(part))))
        for x in data.get("items", []) if isinstance(data, dict) else []:
            if isinstance(x, dict) and isinstance(x.get("n"), int) and 1 <= x["n"] <= len(part) and x.get("account") in names:
                for r in groups[part[x["n"] - 1]]:
                    r.update(account=x["account"], by="ai")


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def read(desk: Desk) -> dict:
    d, own, whole = chart.kept(), {}, desk.files
    rest = []
    for f in whole:                                             # the own list of accounts can lie among the files
        found = chart.of_table(desk.content(*f)) if f[1] in (".xlsx", ".xlsm", ".csv", ".docx") else {}
        if found and not own:
            own = found
            d = {**d, "list": found, "name": f[2], "fixed": chart.fixed_of(found)}
            chart.keep(d)
        else:
            rest.append(f)
    if not rest:
        raise UserError("This is a list of accounts, and Klade will remember it. Now add the invoices or the bank statement too.")
    desk.files = rest
    try:
        rows, failed = _rows(desk)
    finally:
        desk.files = whole
    if not rows:
        raise UserError(failed[0][1] if len(failed) == 1 else "There are no invoices and no payments in these files.")
    for r in rows:
        r["account"], r["by"] = _guess(r, d)
    llm = desk.model() if any(not r["account"] for r in rows) else None
    if llm is not None:
        _asked(llm, rows, d, desk.lang, desk.say, desk.stopped)
    for r in rows:
        r["ok"] = r["by"] in ("user", "paid")
    order = {"": 0, "ai": 1, "rules": 2, "user": 3, "paid": 4}  # first what somebody has to look at. It stays so while they work, a row never jumps away
    return {"rows": sorted(rows, key=lambda r: (r["ok"], order[r["by"]], r["date"] or "9")), "failed": failed, "fixed": d["fixed"], "names": chart.names(d, desk.lang), "list": d["name"] if d["list"] else "", "ai": llm is not None}


def entries(state: dict) -> list:
    """[(row, debit, credit, amount)] of every row that has an account. A credit note turns the sides around."""
    f, out = state["fixed"], []
    for i, r in sorted(enumerate(state["rows"]), key=lambda x: x[1]["date"] or "9"):
        total, vat = r["total"], r["vat"] or 0
        if not r["account"] or not total:
            continue
        net = round(total - vat, 2)
        sides = {"buy": [(r["account"], f["suppliers"], net), (f["vat"], f["suppliers"], vat)], "sell": [(f["buyers"], r["account"], net), (f["buyers"], f["vat"], vat)], "out": [(r["account"], f["bank"], total)], "in": [(f["bank"], r["account"], total)]}[r["side"]]
        out += [(i, d, k, v) if v > 0 else (i, k, d, -v) for d, k, v in sides if v]
    return out


def build(desk: Desk, state: dict) -> Made:
    say, rows, names, n = ACCOUNTS[desk.lang], state["rows"], state["names"], desk.cache.get("n", 0)
    made_ = entries(state)
    day = lambda text: datetime.date.fromisoformat(text) if text else None
    title = lambda a: f"{a} {names.get(a, '')}".strip()
    table, marks = [], {}
    for k, (i, d, c, v) in enumerate(made_):
        r = rows[i]
        note = "" if r["ok"] else say["look"]
        table.append([k + 1, day(r["date"]), r["party"], r["what"], d, names.get(d, ""), c, names.get(c, ""), v, r["currency"], note])
        if note:
            marks[k, 10] = say["look"]
    cols = [Col(say["nr"], "number"), Col(say["date"], "date"), Col(say["party"], wide=34), Col(say["what"], wide=46), Col(say["debit"]), Col(say["name"], wide=34), Col(say["credit"]), Col(say["name"], wide=34), Col(say["amount"], "money", total=True), Col(say["currency"]), Col(say["note"])]
    sheets_, out = [], None
    if table:
        sheets_ = [table_sheet(say["sheet"], cols, table, total=say["sum"], notes=marks)]
        sums = {}
        for _, d, c, v in made_:
            sums.setdefault(d, [0.0, 0.0])[0] += v
            sums.setdefault(c, [0.0, 0.0])[1] += v
        order_, last, sheet = sorted(sums), len(table) + 1, say["sheet"].replace("'", "''")
        formulas = {(i, 2 + j): f"=SUMIF('{sheet}'!${c}$2:${c}${last},A{i + 2},'{sheet}'!$I$2:$I${last})" for i in range(len(order_)) for j, c in enumerate("EG")}
        sheets_.append(table_sheet(say["by"], [Col(say["account"]), Col(say["name"], wide=44), Col(say["debit"], "money", total=True), Col(say["credit"], "money", total=True)], [[a, names.get(a, ""), round(sums[a][0], 2), round(sums[a][1], 2)] for a in order_], total=say["sum"], formulas=formulas))
        workbook.write(sheets_, out := desk.folder / f"accounts{n}.xlsx", say["sheet"])
    extra = {}
    if table:                                                   # most accounting programs can read this
        with open(copy := desk.folder / f"accounts{n}.csv", "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow([say[k] for k in ("date", "party", "what", "debit", "credit", "amount", "currency")])
            w.writerows([r[1].strftime("%d.%m.%Y") if r[1] else "", r[2], r[3], r[4], r[6], f"{r[8]:.2f}".replace(".", ","), r[9]] for r in table)
        extra["csv"] = copy, f"{say['sheet']}.csv"
    view = [{**{k: r[k] for k in ("side", "date", "party", "what", "total", "vat", "currency", "account", "by", "ok", "file")}, "row": i} for i, r in enumerate(rows)]
    return Made({"rows": view, "accounts": [[a, name] for a, name in sorted(names.items())], "fixed": state["fixed"], "list": state["list"], "entries": len(made_), "open": sum(not r["account"] for r in rows), "ask": sum(not r["ok"] for r in rows),
                 "sum": round(sum(v for *_, v in made_), 2), "failed": state["failed"], "ai": state["ai"], "titles": {a: title(a) for a in {r["account"] for r in rows if r["account"]}}}, out, f"{file_name(stem_of(desk, say['sheet']), 'entries')} - {say['sheet'].lower()}.xlsx" if len(desk.files) == 1 else f"{say['sheet']}.xlsx", "xlsx" if out else "", preview(sheets_), extra=extra)


def _put(rows: list, hits: list, account: str) -> list:
    """The choice holds for the rows and for all others of these partners that nobody has looked at yet."""
    keys = {key_of(rows[i]) for i in hits}
    chart.learn({k: account for k in keys})
    return [{**r, "account": account, "by": "hand" if i in hits else "user", "ok": True} if i in hits or key_of(r) in keys and not r["ok"] and r["pays"] is None else r for i, r in enumerate(rows)]


def act(desk: Desk, state: dict, a: dict) -> dict:
    rows, i = state["rows"], a.get("row", -1)
    if a["do"] == "all":                                        # everything that has a proposal is right
        done = [k for k, r in enumerate(rows) if r["account"] and not r["ok"]]
        chart.learn({key_of(rows[k]): rows[k]["account"] for k in done})
        return {**state, "rows": [{**r, "ok": True} if k in set(done) else r for k, r in enumerate(rows)]}
    if a["do"] == "fixed" and a.get("field") in chart.FIXED and a.get("text") in state["names"]:
        d = chart.kept()
        old, fixed = state["fixed"][a["field"]], {**state["fixed"], a["field"]: a["text"]}
        chart.keep({**d, "fixed": fixed})
        return {**state, "fixed": fixed, "rows": [{**r, "account": a["text"]} if r["by"] in ("paid", "rules") and r["account"] == old else r for r in rows]}
    if a["do"] == "forget":                                     # back to the usual numbers
        d = chart.kept()
        chart.keep({**d, "list": None, "name": "", "fixed": dict(chart.FIXED)})
        names = chart.names(chart.kept(), desk.lang)
        return {**state, "list": "", "names": names, "fixed": dict(chart.FIXED), "rows": [r if r["account"] in names else {**r, "account": "", "by": "", "ok": False} for r in rows]}
    if not isinstance(i, int) or not 0 <= i < len(rows):
        raise UserError("This row is not there any more.")
    if a["do"] == "account" and a.get("text") in state["names"]:
        return {**state, "rows": _put(rows, [i], a["text"])}
    if a["do"] == "ok" and rows[i]["account"]:
        return {**state, "rows": _put(rows, [i], rows[i]["account"])} if not rows[i]["ok"] else {**state, "rows": [{**r, "ok": False} if k == i else r for k, r in enumerate(rows)]}
    if a["do"] == "side" and rows[i]["side"] in ("buy", "sell"):
        side = "sell" if rows[i]["side"] == "buy" else "buy"
        new = {**rows[i], "side": side}
        new["account"], new["by"] = _guess(new, {**chart.kept(), "fixed": state["fixed"]})
        return {**state, "rows": [{**new, "ok": False} if k == i else r for k, r in enumerate(rows)]}
    raise UserError("This is not possible here.")


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    names = state["names"]
    word = {"buy": "bought", "sell": "sold", "out": "paid", "in": "received"}

    def text_of(r) -> str:
        return f"{r['party']} | {word[r['side']]} | {r['date'] or ''} | {line(r['what'], 70)} | {sign(r['total'])} | {r['account'] or 'NO ACCOUNT'}{'' if r['ok'] else ' | not confirmed'}"

    def put(state, a):
        hits = rows_of(told, a)
        if a.get("account") not in names:
            raise UserError("This account is not in the list.")
        return {**state, "rows": _put(state["rows"], hits, a["account"])}, f"{named(told, hits)}: {a['account']} {names[a['account']]}"

    def right(state, a):
        hits = [i for i in rows_of(told, a) if state["rows"][i]["account"]]
        chart.learn({key_of(state["rows"][i]): state["rows"][i]["account"] for i in hits})
        return {**state, "rows": [{**r, "ok": True} if i in hits else r for i, r in enumerate(state["rows"])]}, f"Confirmed: {len(hits)}"

    def rows(state):
        return [{"text": f"{text_of(r)} | {names.get(r['account'], '')}", "date": r["date"] or "", "kind": word[r["side"]], "amounts": {"total": r["total"], "vat": r["vat"]}} for r in state["rows"]]
    use = sorted(names, key=lambda n: (n[:1] not in "678", n[:1] not in "125", len(n), n))[:_MOST]
    told = Talk("Invoices and payments with an account of the bookkeeping for each of them.", [text_of(r) for r in state["rows"]],
                [Do("account", "puts rows on an account", {"rows": WORD, "account": {"enum": use}}, put, f'"rows":"rimi","account":"{use[0]}"'), Do("right", "confirms the accounts of rows", {"rows": WORD}, right, '"rows":"all"'), count(rows, ["total", "vat"], "", {"kind": list(word.values())})],
                "ACCOUNTS\n" + "\n".join(f"{n} {line(names[n], 50)}" for n in sorted(use)), file=False)
    return told
