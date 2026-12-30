"""Reconciliation statements ("salīdzināšanas akts"): for every customer or supplier the invoices and payments of a period, what was open before and what
is open now, ready to be signed by both sides. The entries come from an account card of the bookkeeping, or from invoices and a bank statement. Everything
is added up by Klade, no model takes part except to read invoices that are no table."""
import datetime
import re
import zipfile
from decimal import Decimal

from ..calc import rates
from ..convert import workbook
from ..convert.suit import Read
from ..util import UserError, file_name
from . import bank, firm, invoices, paid, papers
from .base import WORD, Col, Desk, Made, line, money, preview, table_sheet, totals
from .numerals import spoken
from .talk import Do, Talk, count, named, rows_of
from .words import BALANCE

MOST = 300                                      # partners
HEAD = {k: re.compile(v, re.I) for k, v in {
    "debit": r"^deb[ei]t|\bdebets\b|дебет", "credit": r"^[ck]redit|\bkredīts\b|кредит", "paid_on": r"samaks\w* (?:dat|dien)|apmaks\w* dat|paid on|payment date|дата оплаты|оплачено (?:дата|\d)",
    "paid": r"^(?:sa|ap)maksāt|^paid$|paid amount|amount paid|^оплачено|^samaksa$", "due": r"termiņ|līdz|due|срок|оплатить до", "date": r"dat[ue]m?|^date|дата",
    "partner": r"klient|pircēj|piegādātāj|partner|debitor|kreditor|customer|supplier|vendor|client|company|контрагент|клиент|покупател|поставщик|uzņēmum|firma", "doc": r"rēķin|dokument|invoice|document|number|numurs|^nr\.?$|№|номер|документ|сч[её]т",
    "currency": r"valūt|currency|валют", "total": r"^kopā|summa|total|amount|gross|итого|сумма"}.items()}
_BANK = re.compile(r"mērķ|maksājuma inform|details|purpose|назначен|\biban\b|bilance|\bbalance", re.I)          # columns only a bank statement has
BUY, SELL = re.compile(r"piegādātāj|kreditor|supplier|vendor|поставщик|кредитор", re.I), re.compile(r"klient|pircēj|debitor|customer|client|клиент|покупател|дебитор", re.I)


def _words(name: str) -> frozenset:
    return frozenset(w for w in re.findall(r"\w{2,}", re.sub(r"[\"“”„«»']", " ", bank._FORMS.sub(" ", str(name or ""))).lower()))


def _same(a: frozenset, b: frozenset) -> bool:
    """"SIA Rīts" and "Rīts, SIA Rīga"."""
    return any(some and some <= other and any(len(w) > 2 for w in some) for some, other in ((a, b), (b, a)))


# ── what the files hold ──────────────────────────────────────────────────────────────────────────
def _card(t) -> tuple:
    """([{"partner", "date", "doc", "debit", "credit", "currency"}], sells) of a table with debit and credit, or with invoices and what was paid of them"""
    use = {}
    for k, look in HEAD.items():
        c = next((c for c, h in enumerate(t.heads) if c not in use.values() and look.search(h.strip()) and (k not in ("debit", "credit", "paid", "total") or t.columns[c].kind == "number")), None)
        if k == "total":                                        # net, VAT, total: the last one is what has to be paid
            c = next((c for c in reversed(range(len(t.heads))) if c not in use.values() and look.search(t.heads[c].strip()) and t.columns[c].kind == "number" and not re.search(r"open|atlik|остат|pvn|vat|ндс", t.heads[c], re.I)), None)
        if c is not None:
            use[k] = c
    both = {"debit", "credit"} <= set(use)
    heads = " ".join(t.heads)
    if not both and (not {"total", "partner", "doc"} <= set(use) or _BANK.search(heads)) or not {"date", "doc"} & set(use):
        return [], None
    sells = True if SELL.search(heads) else False if BUY.search(heads) else None
    out, sums, last = [], totals(t), ""
    for r, row in enumerate(t.body):
        text = lambda k: line(row[use[k]].text, 120) if k in use and row[use[k]] is not None else ""        # noqa: B023
        value = lambda k: invoices.amount(text(k)) if text(k) else None     # noqa: B023
        day = lambda k: (d[0][1].isoformat() if (d := invoices.days(text(k))) else "")      # noqa: B023
        if r in sums:
            continue
        partner = text("partner") or (last if both else "")
        base = {"partner": partner, "date": day("date"), "doc": text("doc"), "currency": text("currency").upper()}
        if both:
            debit, credit = value("debit") or 0, value("credit") or 0
            if debit or credit:
                out.append({**base, "debit": debit, "credit": credit})
                last = partner
            continue
        total = value("total")
        if not total or not partner:
            continue
        out.append({**base, "due": total})
        if got := value("paid"):
            out.append({**base, "date": day("paid_on") or base["date"], "got": got})
    return (out if any(x["partner"] for x in out) else []), sells


def read(desk: Desk) -> dict:
    desk.say(0.05, "Looking what the files are")
    entries, sells, votes, rest, cards = [], None, 0, [], []
    for path, ext, name in desk.files:
        found, side = [], None
        if ext in (".xlsx", ".xlsm", ".csv"):
            for t in Read.of(desk.content(path, ext, name)).tables:
                got, s = _card(t)
                if len(got) > len(found):
                    found, side = got, s
        if found:
            cards.append((path, ext, name, found, side))
        else:
            rest.append((path, ext, name))
    ready = [c for c in cards if not any("debit" in e for e in c[3])]
    for path, ext, name, found, side in cards:                  # debit and credit beside a list of invoices: that is the bank
        if ready and any("debit" in e for e in found) and len(cards) > 1 and side is None:
            rest.append((path, ext, name))
        else:
            entries += found
            sells = side if sells is None else sells
    payments, failed = [], []
    if rest:
        whole, desk.files = desk.files, rest
        try:
            statements, lists, papers_ = paid._sorted(desk)
            payments = [p for _, s in statements for p in s["rows"]]
            more = [r for _, own in lists for r in own]
            if papers_:
                desk.files = papers_
                got, failed = invoices.collect(desk, desk.model() if any(ext != ".xml" for _, ext, _ in papers_) else None)
                more += got
        finally:
            desk.files = whole
        entries += [{"partner": r["supplier"] or r["file"], "date": r["date"] or "", "doc": r["number"] or "", "currency": (r["currency"] or "").upper(), "due": abs(r["total"])} for r in more if r["total"]]
    if not entries:
        raise UserError("Klade found no invoices and no account card with debit and credit in these files.")
    foreign = sum(e["currency"] not in ("", "EUR", "€") for e in entries)
    entries = [e for e in entries if e["currency"] in ("", "EUR", "€")]
    partners, keys, rows = [], [], []

    def place(name: str) -> int:
        key = _words(name)
        i = next((i for i, k in enumerate(keys) if k == key), None)
        if i is None:
            partners.append(line(name, 90))
            keys.append(key)
            i = len(keys) - 1
        return i
    for e in entries:
        i = place(e["partner"] or "?")
        for k in ("debit", "credit", "due", "got"):
            if e.get(k):
                rows.append({"p": i, "date": e["date"], "doc": e["doc"], k: round(float(e[k]), 2)})
    loose = []
    for p in sorted(payments, key=lambda p: p["date"]):
        own = _words(p["party"])
        hits = {r["p"] for r in rows if "due" in r and r["doc"] and paid._says(p, r["doc"])} or {i for i, k in enumerate(keys) if own and _same(own, k)}
        row = {"date": p["date"], "doc": line(p["details"], 70), "amount": round(p["amount"], 2), "party": line(p["party"], 70)}
        if len(hits) == 1:
            rows.append({"p": hits.pop(), "date": row["date"], "doc": row["doc"], "amount": row["amount"]})
            votes += 1 if p["amount"] > 0 else -1
        else:
            loose.append(row)
    if sells is None or votes:
        sells = votes > 0 if votes else True if sells is None else sells
    days = sorted(r["date"] for r in rows if r["date"])
    last = datetime.date.fromisoformat(days[-1]) if days else rates.today()
    end = datetime.date(last.year, 12, 31) if last.year < rates.today().year else max(last, rates.today())
    return {"partners": partners[:MOST], "rows": [r for r in rows if r["p"] < MOST], "loose": loose[:500], "sells": sells, "start": f"{last.year}-01-01", "end": end.isoformat(), "before": {}, "firm": firm.kept(), "lang": desk.lang, "off": [], "theirs": False, "failed": failed, "foreign": foreign}


# ── adding up ────────────────────────────────────────────────────────────────────────────────────
def _sides(r: dict, sells: bool) -> tuple:
    """(debit, credit) in the own books. A customer owes an invoice, to a supplier we owe it"""
    if "amount" in r:                                           # of the bank: what came in is on the credit side
        return (0.0, r["amount"]) if r["amount"] > 0 else (-r["amount"], 0.0)
    if "due" in r or "got" in r:
        v = r.get("due", r.get("got"))
        if ("due" in r) == (v > 0):                             # a credit note is the other way round
            return (abs(v), 0.0) if sells else (0.0, abs(v))
        return (0.0, abs(v)) if sells else (abs(v), 0.0)
    return r.get("debit", 0.0), r.get("credit", 0.0)


def _accounts(state: dict) -> list:
    """For every partner {"before", "rows": [(date, document, debit, credit)], "debit", "credit", "after"}. Above zero they owe us"""
    out = []
    cent = lambda v: Decimal(repr(round(v, 2)))
    for i, name in enumerate(state["partners"]):
        before, rows = cent(state["before"].get(str(i), 0.0)), []
        for r in sorted((r for r in state["rows"] if r["p"] == i), key=lambda r: r["date"] or state["start"]):
            debit, credit = map(cent, _sides(r, state["sells"]))
            if r["date"] and r["date"] < state["start"]:
                before += debit - credit
            elif not r["date"] or r["date"] <= state["end"]:
                rows.append((r["date"], r["doc"], debit, credit))
        debit, credit = sum((x[2] for x in rows), Decimal(0)), sum((x[3] for x in rows), Decimal(0))
        out.append({"name": name, "before": before, "rows": rows, "debit": debit, "credit": credit, "after": before + debit - credit})
    return out


def _day(iso: str) -> str:
    return ".".join(reversed(iso.split("-"))) if iso else ""


def _page(state: dict, a: dict) -> papers.Sheet:
    lang, w, f = state["lang"], BALANCE[state["lang"]], state["firm"]
    show = lambda v, always=False: money(float(v), ",." if lang == "en" else "\u00a0,") if v or always else ""
    two = lambda v: [show(v) if v > 0 else "", show(-v) if v < 0 else ""] if v else [show(v, True), ""]
    extra = ["", ""] if state["theirs"] else []
    rows = [["", w["before"].format(day=_day(state["start"])), *two(a["before"]), *extra], *[[_day(d), line(doc, 120), show(x), show(y), *extra] for d, doc, x, y in a["rows"]],
            ["", w["turnover"], show(a["debit"], True), show(a["credit"], True), *extra], ["", w["after"].format(day=_day(state["end"])), *two(a["after"]), *extra]]
    wide = [62, 0, 72, 72, *([72, 72] if extra else [])]
    head = [w["date"], w["doc"], w["debit"], w["credit"], *([w["their_debit"], w["their_credit"]] if extra else [])]
    v = a["after"]
    owes, gets = (a["name"], f["name"] or w["us"]) if v > 0 else (f["name"] or w["us"], a["name"])
    said = w["owes"].format(day=_day(state["end"]), a=owes, b=gets, x=f"{show(abs(v))}\u00a0EUR", words=(said_ := spoken(abs(v), lang))[:1].lower() + said_[1:]) if v else w["even"].format(day=_day(state["end"]))
    mine = [x for x in (f"{w['reg']} {f['reg']}" if f["reg"] else "", ", ".join(y for y in (f["street"], f["city"]) if y)) if x]
    return papers.Sheet(w["title"], a["name"], [(w["period"], f"{_day(state['start'])}\u2013{_day(state['end'])}")], [(w["side_a"], f["name"], mine), (w["side_b"], a["name"], [])], w["lead"],
                        [papers.Grid(rows, wide, head, right=tuple(range(2, len(head))), strong=(0, len(rows) - 2, len(rows) - 1))], [said], [w["ask"]], [(f["name"] or w["side_a"], w["sign"]), (a["name"], w["sign"])])


def build(desk: Desk, state: dict) -> Made:
    lang, n, w = state["lang"], desk.cache.get("n", 0), BALANCE[state["lang"]]
    all_ = _accounts(state)
    alive = [i for i, a in enumerate(all_) if a["rows"] or a["before"]]
    chosen = [i for i in alive if i not in state["off"]]
    warnings = []
    if state["foreign"]:
        warnings.append("Rows in other currencies are left out.")
    if state["start"] > state["end"]:
        warnings.append("The first day is after the last one.")
    view = {"partners": [{"n": i, "name": a["name"], "before": float(a["before"]), "own": state["before"].get(str(i)), "debit": float(a["debit"]), "credit": float(a["credit"]), "after": float(a["after"]), "count": len(a["rows"]), "off": i in state["off"]} for i, a in enumerate(all_) if i in alive],
            "names": state["partners"], "loose": [{"n": k, **r} for k, r in enumerate(state["loose"])][:200], "sells": state["sells"], "start": state["start"], "end": state["end"], "firm": state["firm"], "lang": lang, "theirs": state["theirs"], "failed": state["failed"],
            "count": len(chosen), "owed": float(sum((a["after"] for i, a in enumerate(all_) if i in alive and a["after"] > 0), Decimal(0))), "owing": float(-sum((a["after"] for i, a in enumerate(all_) if i in alive and a["after"] < 0), Decimal(0)))}
    if not chosen:
        return Made(view, warnings=warnings)
    firm.keep(state["firm"])
    sheets = [_page(state, all_[i]) for i in chosen]
    stem, taken = file_name(f"{w['file']} {state['end']}{' ' + all_[chosen[0]]['name'] if len(chosen) == 1 else ''}", "statement"), set()
    with zipfile.ZipFile(singles := desk.folder / f"balance{n}.zip", "w", zipfile.ZIP_DEFLATED) as z:
        def each(k, data: bytes):
            first = own = file_name(f"{w['file']} {state['end']} {sheets[k].name}", "statement")
            at = 1
            while own.lower() in taken:
                at += 1
                own = f"{first} {at}"
            taken.add(own.lower())
            z.writestr(f"{own}.pdf", data)
        papers.pdf(sheets, out := desk.folder / f"balance{n}.pdf", w["page"], state["firm"]["name"], each)
    papers.word(sheets, doc := desk.folder / f"balance{n}.docx", state["firm"]["name"])
    cols = [Col(w["partner"], wide=44), Col(w["before"].format(day=_day(state["start"])), "money", total=True), Col(w["debit"], "money", total=True), Col(w["credit"], "money", total=True), Col(w["after"].format(day=_day(state["end"])), "money", total=True)]
    some = [all_[i] for i in alive]
    made = [table_sheet(w["sheet"], cols, [[a["name"], *(float(a[k]) for k in ("before", "debit", "credit", "after"))] for a in some], total=w["total"], formulas={(r, 4): f"=B{r + 2}+C{r + 2}-D{r + 2}" for r in range(len(some))})]
    listed = [[a["name"], datetime.date.fromisoformat(d) if d else None, doc_, float(x) or None, float(y) or None] for a in some for d, doc_, x, y in a["rows"]]
    made.append(table_sheet(w["entries"], [Col(w["partner"], wide=44), Col(w["date"], "date"), Col(w["doc"], wide=50), Col(w["debit"], "money", total=True), Col(w["credit"], "money", total=True)], listed, total=w["total"]))
    workbook.write(made, book := desk.folder / f"balance{n}.xlsx", w["sheet"])
    return Made(view, out, f"{stem}.pdf", "pdf", preview(made), pdf=out, extra={"zip": (singles, f"{stem}.zip"), "word": (doc, f"{stem}.docx"), "xlsx": (book, f"{stem}.xlsx")}, warnings=warnings)


# ── clicks ───────────────────────────────────────────────────────────────────────────────────────
def act(desk: Desk, state: dict, a: dict) -> dict:
    do, text, i = a["do"], line(a.get("text"), 120), a.get("n")
    if do == "firm" and a.get("field") in firm.FIELDS:
        return {**state, "firm": firm.changed(state["firm"], a["field"], text)}
    if do == "lang" and text in BALANCE:
        return {**state, "lang": text}
    if do in ("start", "end"):
        try:
            return {**state, do: datetime.date.fromisoformat(text).isoformat()}
        except ValueError:
            raise UserError("This date is not clear. Write it like 31.12.2026.") from None
    if do == "side" and text in ("sells", "buys"):
        return {**state, "sells": text == "sells"}
    if do == "theirs":
        return {**state, "theirs": a.get("off") is False}
    if isinstance(i, int) and 0 <= i < len(state["partners"]):
        if do == "switch":
            return {**state, "off": [x for x in state["off"] if x != i] if i in state["off"] else sorted([*state["off"], i])}
        if do == "only":
            return {**state, "off": [x for x in range(len(state["partners"])) if x != i]}
        if do == "name" and text:
            return {**state, "partners": [text[:90] if k == i else p for k, p in enumerate(state["partners"])]}
        if do == "before":
            v = invoices.amount(text) if text else None
            if text and v is None:
                raise UserError("This is no number.")
            return {**state, "before": {**{k: x for k, x in state["before"].items() if k != str(i)}, **({str(i): v} if v else {})}}
        if do == "give" and isinstance(a.get("row"), int) and 0 <= a["row"] < len(state["loose"]):
            p = state["loose"][a["row"]]
            return {**state, "loose": [x for k, x in enumerate(state["loose"]) if k != a["row"]], "rows": [*state["rows"], {"p": i, "date": p["date"], "doc": p["doc"], "amount": p["amount"]}]}
    if do == "all":
        return {**state, "off": []}
    raise UserError("This is not possible here.")


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    some = (desk.cache.get("view") or {}).get("partners", [])

    def switch(off):
        def run(s, a):
            hits = rows_of(told, a)
            for k in hits:
                if (some[k]["n"] in s["off"]) != off:
                    s = act(desk, s, {"do": "switch", "n": some[k]["n"]})
            return s, f"{'Left out' if off else 'With a statement'}: {named(told, hits)}"
        return run

    def only(s, a):
        hits = {some[k]["n"] for k in rows_of(told, a)}
        return {**s, "off": [i for i in range(len(s["partners"])) if i not in hits]}, f"Only: {', '.join(s['partners'][i] for i in sorted(hits))[:200]}"

    def day(which):
        def run(s, a):
            new = act(desk, s, {"do": which, "text": str(a.get("day") or "")})
            return new, f"{'From' if which == 'start' else 'To'} {_day(new[which])}"
        return run

    def lang(s, a):
        return act(desk, s, {"do": "lang", "text": a.get("language")}), {"en": "English", "lv": "Latviešu", "ru": "Русский"}[a["language"]]
    rows = lambda s: [{"text": told.rows[k], "date": "", "amounts": {"open": p["after"], "before": p["before"]}} for k, p in enumerate(some)]
    told = Talk("Reconciliation statements, one for each partner. The program adds up, never you. Above zero the partner owes money, below zero the own company does.", [f"{p['name']} | open {p['after']:.2f} EUR{' | LEFT OUT' if p['off'] else ''}" for p in some],
                [Do("only", "makes statements only for these partners", {"rows": WORD}, only, '"rows":"2"'), Do("off", "leaves partners out", {"rows": WORD}, switch(True), '"rows":"2"'), Do("on", "takes partners in again", {"rows": WORD}, switch(False), '"rows":"2"'),
                 Do("from", "first day of the period", {"day": WORD}, day("start"), '"day":"2026-01-01"'), Do("to", "last day of the period, the day of the balance", {"day": WORD}, day("end"), '"day":"2026-12-31"'),
                 Do("lang", "the language of the statements", {"language": {"enum": ["lv", "en", "ru"]}}, lang, '"language":"lv"'), count(rows, ["open", "before"], "EUR")])
    return told
