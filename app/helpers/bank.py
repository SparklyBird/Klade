"""A bank statement as a workbook: every payment with its category, and what each month cost. Dates and amounts are copied. The
categories come from the names of the shops, from what the user chose before, and for the rest from the model."""
import datetime
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from lxml import etree

from .. import config, kinds, pdf
from ..convert import sheets as grid
from ..convert import workbook
from ..convert.suit import Read
from ..util import UserError, file_name
from .base import WORD, Col, Desk, Made, line, many, money, obj, preview, table_sheet
from .talk import Do, Talk, count, named, rows_of, sign
from .invoices import _AMOUNT, amount, days
from .words import BANK, CATEGORIES, category

EXTS = {".xml"}                                     # besides everything Klade reads anyway
INCOME = ("income", "salary_in")
_HEAD = {
    "date": r"datum|date|дата|valut\w* dat|grāmatoš", "party": r"partner|saņēmējs|maksātājs|sūtītājs|payee|counterpart|beneficiary|name|получател|плательщик|контрагент|empfänger|auftraggeber|vārds|nosaukums",
    "details": r"inform|mērķis|details|description|purpose|reference|apraksts|назначение|описание|verwendungszweck|darījum|transaction|paskaidroj|kods|veids|type", "in": r"\bkredīt|ieņēmum|ienāk|credit|paid in|money in|deposit|приход|поступл|зачисл|haben",
    "out": r"\bdebet|izdevum|izej|debit|paid out|money out|withdraw|расход|списан|soll", "amount": r"summa|amount|betrag|сумма", "balance": r"atlikum|bilance|balance|saldo|остаток", "sign": r"debets/kredīts|d/k|\bd[/ ]?c\b|debit/credit|deb\w*[/ ]+(?:cr|kr)\w*", "currency": r"valūta|currency|валюта|währung",
}
_HEAD = {k: re.compile(v, re.I) for k, v in _HEAD.items()}
_START = re.compile(r"(?:sākuma|sākotnējais|iepriekšējais) (?:atlikums|bilance)|(?:atlikums|bilance) (?:perioda )?sākumā|opening balance|balance (?:brought forward|at start)|входящий остаток|остаток на начало|anfangssaldo", re.I)
_END = re.compile(r"(?:beigu|gala|noslēguma) (?:atlikums|bilance)|(?:atlikums|bilance) (?:perioda )?beigās|closing balance|balance (?:carried forward|at end)|исходящий остаток|остаток на конец|endsaldo", re.I)
_TURN = re.compile(r"\W*(?:apgrozījum\w*|kopā|turnover|total|обороты|итого|всего)\W*", re.I)
_FORMS = re.compile(r"(?<!\w)(?:SIA|AS|A/S|IK|ZS|UAB|AB|OÜ|OOO|ООО|ОАО|АО|ИП|Ltd|LLC|GmbH|Inc|PJSC|SE)(?!\w)\.?", re.I)
_RULES = [(k, re.compile(v, re.I)) for k, v in (
    ("bank", r"komisij|apkalpošan|commission|service fee|account fee|monthly fee|konta uztur|cenrād|комисси|gebühr"),
    ("cash", r"bankomāt|skaidr\w* naud|\batm\b|cash|naudas (?:izņemš|iemaks)|банкомат|наличн"),
    ("taxes", r"valsts kase|\bvid\b|nodok|budžet|vsaoi|\biin\b|\btax\b|hmrc|налог|казначейств|finanzamt"),
    ("wages", r"darba alg|\balgas?\b|avanss par|payroll|wages|salary|зарплат|заработн|lohn|gehalt"),
    ("insurance", r"apdrošin|insurance|\bbta\b|balta\b|ergo\b|gjensidige|if p&c|compensa|страхов|versicherung"),
    ("loan", r"līzing|leasing|aizdevum|kredīta|\bloan\b|aizņēmum|hipotēk|mortgage|кредит(?!овый оборот)|займ|лизинг"),
    ("rent", r"\bnoma|\bīre|\bnomas\b|\brent\b|telpu|аренд|miete"),
    ("utilities", r"latvenergo|elektrum|rīgas siltums|rīgas ūdens|apsaimnieko|namu pārvald|komunāl|latvijas gāze|tet energo|enefit|sadales tīkls|electricity|water bill|heating|eco baltia|clean r|электроэнерг|отоплен|коммунальн"),
    ("phone", r"\blmt\b|tele2|\bbite\b|\btet\b|lattelecom|baltcom|internet|telecom|mobil(?:ais|o)|vodafone|связь|интернет"),
    ("transport", r"circle k|neste|viada|virši|\bkool\b|\bgotika auto|latvijas nafta|degviel|\bbolt\b|\buber\b|rīgas satiksme|pasažieru vilciens|\bvivi\b|taxi|parking|stāvviet|mobilly|fuel|shell|ryanair|air ?baltic|wizz|топлив|такси|бензин"),
    ("food", r"rimi|maxima|\blidl\b|\btop!|elvi|mego|\blats\b|\bbeta\b|citro|aibe|stockmann food|grocer|supermarket|barbora|продукт|tesco|aldi|spar\b"),
    ("eating", r"restor|kafejn|café|cafe|\bwolt\b|mcdonald|hesburger|\bkfc\b|\bpizza|lido\b|sushi|bistro|burger|ресторан|кафе"),
    ("health", r"aptiek|pharmac|benu|mēness|slimnīc|poliklīn|klīnik|zobārst|dentist|doctor|medic|аптек|клиник|больниц"),
    ("fun", r"netflix|spotify|youtube|steam|playstation|google play|apple\.com|disney|\bhbo\b|cinema|kino|forum cinemas|fitness|sporta klub|biļešu|openai|chatgpt|patreon|подписк"),
    ("shopping", r"amazon|aliexpress|\bebay\b|1a\.lv|220\.lv|euronics|rd electronics|\bikea\b|depo\b|k-senukai|zara|h&m|reserved|drogas|jysk|vinted|pigu|магазин"),
    ("goods", r"preces|materiāl|goods|materials|rēķin\w* par prec|товар|материал"),
    ("services", r"pakalpojum|\bservice|konsult|grāmatved|услуг|сервис"),
)]

SYSTEM = """You sort payments of a bank account into categories.
Rules:
- Every line has a number, + for money received or - for money paid, the name of the partner and what the payment says.
- Answer with one category for every number, only from the list.
- "other" when it is not clear. Do not guess.
- Reply with ONE JSON object only."""


# ── reading ──────────────────────────────────────────────────────────────────────────────────────
def _camt(path: Path) -> dict:
    """The XML file every European bank can export (camt.053 or camt.052)."""
    try:
        root = etree.parse(str(path), etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)).getroot()
    except etree.XMLSyntaxError as e:
        raise UserError("This XML file is damaged.") from e

    def first(e, *names):
        for n in names:
            hit = e.xpath("." + "".join(f"/*[local-name()='{x}']" for x in n.split("/")))
            if hit and (hit[0].text or "").strip():
                return hit[0].text.strip()
        return ""
    rows, out = [], {"start": None, "end": None, "currency": ""}
    for b in root.xpath("//*[local-name()='Bal']"):
        code, value = first(b, "Tp/CdOrPrtry/Cd"), amount(first(b, "Amt"))
        if value is not None and first(b, "CdtDbtInd") == "DBIT":
            value = -value
        if code in ("OPBD", "PRCD") and out["start"] is None:
            out["start"] = value
        if code == "CLBD":
            out["end"] = value
    for e in root.xpath("//*[local-name()='Ntry']"):
        sign = -1 if first(e, "CdtDbtInd") == "DBIT" else 1
        day = first(e, "BookgDt/Dt", "BookgDt/DtTm", "ValDt/Dt")[:10]
        money_ = e.xpath("./*[local-name()='Amt']")
        out["currency"] = out["currency"] or (money_[0].get("Ccy") if money_ else "") or ""
        parts = e.xpath(".//*[local-name()='TxDtls']") or [e]
        whole = amount(first(e, "Amt"))
        for t in parts:
            value = (amount(first(t, "Amt", "AmtDtls/TxAmt/Amt")) if len(parts) > 1 else None) or whole
            party = first(t, *(("RltdPties/Cdtr/Nm", "RltdPties/Cdtr/Pty/Nm") if sign < 0 else ("RltdPties/Dbtr/Nm", "RltdPties/Dbtr/Pty/Nm")))
            details = " ".join(x.text.strip() for x in t.xpath(".//*[local-name()='Ustrd']") if x.text) or first(e, "AddtlNtryInf")
            if value is not None and re.fullmatch(r"\d{4}-\d\d-\d\d", day):
                rows.append({"date": day, "party": line(party, 90), "details": line(details, 200), "amount": round(sign * abs(value), 2), "balance": None})
    if not rows:
        raise UserError("This XML file is no bank statement (camt.053).")
    return {**out, "rows": rows}


def _columns(heads: list, columns: list) -> dict:
    """Which column holds what: {"date": 0, "amount": 5, ...}"""
    found = {}
    for want in ("sign", "date", "balance", "in", "out", "amount", "currency", "party", "details"):
        for c, h in enumerate(heads):
            if c not in found.values() and _HEAD[want].search(h):
                if want in ("in", "out") and _HEAD["sign"].search(h) or want in ("in", "out", "amount", "balance") and columns[c].kind == "text" and any(col.kind == "number" for col in columns):
                    continue
                found[want] = c
                break
    if "date" not in found:
        c = next((c for c, col in enumerate(columns) if col.kind == "date"), None)
        if c is not None:
            found["date"] = c
    if not {"amount", "in", "out"} & set(found):
        numbers = [c for c, col in enumerate(columns) if col.kind == "number" and c not in found.values()]
        if numbers:
            found["amount"] = numbers[0]
    if "in" in found and "out" not in found or "out" in found and "in" not in found:
        found.setdefault("amount", found.pop("in", None) if "in" in found else found.pop("out"))
    return found


def _from_table(t) -> list:
    use = _columns(t.heads, t.columns)
    if "date" not in use or not {"amount", "in"} & set(use):
        return []
    rows, text = [], lambda r, k: line(r[use[k]].text, 200) if k in use and r[use[k]] is not None else ""
    loose = [c for c, col in enumerate(t.columns) if col.kind == "text" and c not in use.values() and len({r[c].text for r in t.body if r[c] is not None}) > 1]
    for r in t.body:
        day = days(text(r, "date"))
        if not day:
            if rows and not any(amount(text(r, k)) for k in ("amount", "in", "out") if k in use):      # the rest of a long text
                more = line(" ".join(c.text for c in r if c is not None and c.text), 200)
                if more and not _TURN.search(more) and not _START.search(more) and not _END.search(more):
                    rows[-1]["details"] = line(f"{rows[-1]['details']} {more}", 200)
            continue
        value = None
        if "in" in use:
            into, out = amount(text(r, "in")), amount(text(r, "out"))
            value = into if into else -abs(out) if out else None
        else:
            value = amount(text(r, "amount"))
            cell = text(r, "amount")
            if value is not None and (cell.startswith(("(", "\u2212", "–")) and value > 0):
                value = -value
            sign = text(r, "sign").strip().upper()[:1]
            if value is not None and sign in ("D", "Д", "-"):
                value = -abs(value)
        if not value:
            continue
        party, details = text(r, "party"), text(r, "details")
        rest = line(" ".join(r[c].text for c in loose if r[c] is not None and r[c].text), 200)
        if _START.search(f"{party} {details} {rest}") or _END.search(f"{party} {details} {rest}") or _TURN.fullmatch(party or details or "-"):
            continue
        rows.append({"date": day[0][1].isoformat(), "party": party or "", "details": line(f"{details} {rest}" if party or details else rest, 200), "amount": round(value, 2), "balance": amount(text(r, "balance")) if "balance" in use else None})
    return rows


_LINE = re.compile(r"^\s*(\d{1,2}[./-]\d{1,2}[./-](?:\d{4}|\d\d)|\d{4}-\d\d-\d\d)\.?\s+(.*?)\s+([-+−–]?\s?(?:\d{1,3}(?:[ \u00a0'.,]\d{3})+|\d+)[.,]\d{2})\s*(D|C|K|DR|CR)?(?:\s+(-?(?:\d{1,3}(?:[ \u00a0'.,]\d{3})+|\d+)[.,]\d{2}))?\s*(?:EUR|USD|GBP)?\s*$")


def _from_lines(text: str) -> list:
    """Statements without a real table: date, words, amount."""
    rows = []
    for x in text.split("\n"):
        m = _LINE.match(x)
        if m and not (_START.search(x) or _END.search(x)):
            value = amount(re.sub(r"[−–]", "-", m[3]).replace(" ", "")) or 0
            minus = m[3].strip()[:1] in "-−–" or m[4] in ("D", "DR")
            rows.append({"date": days(m[1])[0][1].isoformat() if days(m[1]) else "", "party": "", "details": line(re.sub(r"^\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\.?\s+", "", m[2]), 200), "amount": round(-abs(value) if minus else abs(value), 2), "balance": amount(m[5]) if m[5] else None})
        elif rows and x.strip() and not re.search(r"\d[.,]\d\d\b", x) and len(rows[-1]["details"]) < 140 and not _TURN.search(x):
            rows[-1]["details"] = line(f"{rows[-1]['details']} {x}", 200)
    return [r for r in rows if r["date"] and r["amount"]]


def _balances(text: str) -> tuple:
    def near(find):
        for m in find.finditer(text):
            own = re.findall(_AMOUNT, text[m.end():m.end() + 90].split("\n\n")[0])
            if own:
                return amount(own[0])
        return None
    return near(_START), near(_END)


def _one(desk: Desk, path: Path, ext: str, name: str) -> dict:
    if ext == ".xml":
        return _camt(path)
    content = desk.content(path, ext, name)
    read = Read.of(content)
    flat = "\n".join("\n".join(" ".join(" ".join(c.text.split()) for c in r if c is not None and c.text) for r in p.grid.rows) if p.grid else p.text for p in content.pieces)
    if ext == ".pdf":
        with pdf.open(path) as doc:
            flat = "\n".join(p.lined_up() for p in doc)
    if ext not in (".xlsx", ".xlsm", ".csv") or kinds.of_text(flat) == "report":         # in a table of a bank a word like "līgums" says nothing
        kinds.refuse(flat, "statement")
    rows = [r for t in read.tables for r in _from_table(t)]
    lines = _from_lines(flat)
    rows = lines if len(lines) > 1.2 * len(rows) else rows
    if not rows:
        raise UserError(f"{name} holds no payments Klade can read. Most banks can also save the statement as Excel, CSV or XML, that works best.")
    start, end = _balances(flat)
    if all(r["amount"] > 0 for r in rows) and all(r["balance"] is not None for r in rows) and len(rows) > 1:       # the balance says which way the money went
        for a, b in zip(rows, rows[1:]):
            if abs(a["balance"] - b["amount"] - b["balance"]) < 0.01:
                b["amount"] = -b["amount"]
        if start is not None and abs(start - rows[0]["amount"] - rows[0]["balance"]) < 0.01:
            rows[0]["amount"] = -rows[0]["amount"]
    currency = next((c for c in ("EUR", "USD", "GBP", "SEK", "PLN") if c in flat), "EUR" if "€" in flat else "")
    return {"rows": rows, "start": start, "end": end, "currency": currency}


# ── categories ───────────────────────────────────────────────────────────────────────────────────
def key_of(row: dict) -> str:
    """Payments of the same shop belong together: "RIMI HYPER 12 RIGA" and "Rimi Hyper 7"."""
    text = _FORMS.sub(" ", row["party"] or row["details"])
    words = [w for w in re.findall(r"[^\W\d_]{2,}", text.lower())][:3]
    return " ".join(words) or "?"


def _learned() -> dict:
    try:
        known = json.loads((config.HOME / "categories.json").read_text("utf-8"))
        return {k: v for k, v in known.items() if isinstance(v, str) and v in CATEGORIES} if isinstance(known, dict) else {}
    except (OSError, ValueError):
        return {}


def learn(key: str, cat: str):
    """What the user chose holds for the next statement too."""
    known = {**_learned(), key: cat}
    config.HOME.mkdir(parents=True, exist_ok=True)
    (config.HOME / "categories.json").write_text(json.dumps(dict(list(known.items())[-3000:]), ensure_ascii=False, indent=1), "utf-8")


def by_rules(row: dict) -> str:
    text = f"{row['party']} {row['details']}"
    if row["amount"] > 0:
        return "salary_in" if dict(_RULES)["wages"].search(text) else "cash" if dict(_RULES)["cash"].search(text) else ""
    return next((k for k, find in _RULES if find.search(text)), "")


def sort(rows: list, llm, say) -> dict:
    """{key: [category, who chose it]}"""
    groups, known, out = defaultdict(list), _learned(), {}
    for r in rows:
        groups[key_of(r) + ("+" if r["amount"] > 0 else "")].append(r)
    for k, own in groups.items():
        if k in known:
            out[k] = [known[k], "user"]
            continue
        votes = Counter(c for r in own if (c := by_rules(r)))
        if votes:
            out[k] = [votes.most_common(1)[0][0], "rules"]
    open_ = [k for k in groups if k not in out]
    if llm is not None:
        names = [k for k in CATEGORIES]
        for at in range(0, len(open_), 25):
            part = open_[at:at + 25]
            say(0.5 + 0.45 * at / max(1, len(open_)), f"Sorting payments ({at} of {len(open_)})")
            lines = "\n".join(f"{i} {'+' if k.endswith('+') else '-'} {line(groups[k][0]['party'], 50) or '?'} | {line(groups[k][0]['details'], 90)}" for i, k in enumerate(part, 1))
            told = "\n".join(f"- {k}: {CATEGORIES[k][0]}" for k in names)
            data = llm.complete_json(SYSTEM, f"CATEGORIES\n{told}\n\nPAYMENTS\n{lines}\n\nJSON shape: {{\"items\":[{{\"n\":1,\"category\":\"food\"}}]}}", 60 + 22 * len(part),
                                     obj(items=many(obj(n={"type": "integer"}, category={"enum": names}), len(part))))
            for x in data.get("items", []) if isinstance(data, dict) else []:
                if isinstance(x, dict) and isinstance(x.get("n"), int) and 1 <= x["n"] <= len(part) and x.get("category") in CATEGORIES:
                    k = part[x["n"] - 1]
                    if (x["category"] in INCOME) == k.endswith("+") or x["category"] in ("own", "cash", "other", "loan", "taxes", "insurance", "rent", "services", "goods"):
                        out[k] = [x["category"], "ai"]
    for k in groups:
        out.setdefault(k, ["income" if k.endswith("+") else "other", ""])
    return out


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def read(desk: Desk) -> dict:
    rows, start, end, currency, failed = [], None, None, "", []
    for i, (path, ext, name) in enumerate(desk.files):
        desk.say(0.4 * i / len(desk.files), f"Reading {name}")
        try:
            got = _one(desk, path, ext, name)
        except UserError as e:
            if len(desk.files) == 1:
                raise
            failed.append([name, str(e)])
            continue
        fresh = [r for r in got["rows"] if len(desk.files) == 1 or not any(all(r[k] == o[k] for k in ("date", "amount", "party", "details", "balance")) for o in rows)]          # two statements can overlap
        rows += fresh
        currency = currency or got["currency"]
        if len(desk.files) == 1:
            start, end = got["start"], got["end"]
    if not rows:
        raise UserError("None of these files holds payments Klade can read.")
    llm = desk.model()
    cats = sort(rows, llm, desk.say)
    first = [g["key"] for g in sorted(_groups({"rows": rows}), key=lambda g: (bool(cats[g["key"]][1]), -abs(g["sum"])))]  # what nobody knows comes first. The order stays while they work
    return {"rows": sorted(rows, key=lambda r: r["date"]), "first": first, "cats": cats, "start": start, "end": end, "currency": currency, "failed": failed, "ai": llm is not None}


def _side(r: dict) -> str:
    return key_of(r) + ("+" if r["amount"] > 0 else "")


def build(desk: Desk, state: dict) -> Made:
    say, rows, lang, cats = BANK[desk.lang], state["rows"], desk.lang, state["cats"]
    name = lambda r: category(cats[_side(r)][0], lang)
    balances = all(r["balance"] is not None for r in rows)
    cols = [Col(say["date"], "date"), Col(say["party"], wide=34), Col(say["details"], wide=52), Col(say["category"]), Col(say["into"], "money", total=True), Col(say["out"], "money", total=True), *([Col(say["balance"], "money")] if balances else [])]
    moves = table_sheet(say["moves"], cols, [[datetime.date.fromisoformat(r["date"]), r["party"] or line(r["details"], 60), r["details"], name(r), r["amount"] if r["amount"] > 0 else None, -r["amount"] if r["amount"] < 0 else None, *([r["balance"]] if balances else [])] for r in rows], total=say["total"])
    last, months = len(rows) + 1, sorted({r["date"][:7] for r in rows})
    ref = lambda c: f"'{say['moves']}'!${c}$2:${c}${last}"
    used = [k for k in CATEGORIES if any(cats[_side(r)][0] == k for r in rows)]

    def by(find) -> float:
        return round(sum(r["amount"] for r in rows if find(r)), 2)
    table, formulas = [], {}
    order = sorted(used, key=lambda k: (-1 if by(lambda r: cats[_side(r)][0] == k) > 0 else 1, -abs(by(lambda r: cats[_side(r)][0] == k))))
    for i, k in enumerate(order):
        table.append([category(k, lang)])
        for j, m in enumerate(months):
            y, mo = map(int, m.split("-"))
            table[-1].append(by(lambda r: cats[_side(r)][0] == k and r["date"][:7] == m))
            crit = f"{ref('D')},$A{i + 2},{ref('A')},\">=\"&DATE({y},{mo},1),{ref('A')},\"<\"&DATE({y + mo // 12},{mo % 12 + 1},1)"
            formulas[i, j + 1] = f"=SUMIFS({ref('E')},{crit})-SUMIFS({ref('F')},{crit})"
        table[-1].append(by(lambda r: cats[_side(r)][0] == k))
        formulas[i, len(months) + 1] = f"=SUM(B{i + 2}:{grid.letter(len(months))}{i + 2})"
    by_month = table_sheet(say["months"], [Col(say["category"]), *(Col(f"{m[5:]}.{m[:4]}", "money", total=True) for m in months), Col(say["total"], "money", total=True)], table, total=say["net"], formulas=formulas)
    made = [moves, by_month]
    workbook.write(made, out := desk.folder / f"bank{desk.cache.get('n', 0)}.xlsx", say["moves"])
    groups = [{**g, "category": cats[g["key"]][0], "by": cats[g["key"]][1]} for g in _groups(state)]
    into, gone = by(lambda r: r["amount"] > 0), by(lambda r: r["amount"] < 0)
    adds = None
    if state["start"] is not None and state["end"] is not None:
        adds = {"start": state["start"], "end": state["end"], "right": round(state["start"] + into + gone, 2)}
    view = {"groups": groups, "names": {k: category(k, lang) for k in CATEGORIES}, "in": into, "out": gone, "count": len(rows), "months": [[m, by(lambda r: r["date"][:7] == m and r["amount"] > 0), by(lambda r: r["date"][:7] == m and r["amount"] < 0)] for m in months],
            "cats": [[k, by(lambda r: cats[_side(r)][0] == k)] for k in order], "currency": state["currency"], "adds": adds, "failed": state["failed"], "ai": state["ai"], "open": sum(not g["by"] for g in groups)}
    return Made(view, out, f"{file_name(Path(desk.files[0][2]).stem, 'statement')}.xlsx", "xlsx", preview(made))


def act(desk: Desk, state: dict, a: dict) -> dict:
    key, cat = str(a.get("key", "")), str(a.get("category", ""))
    if a["do"] != "category" or key not in state["cats"] or cat not in CATEGORIES:
        raise UserError("This is not possible here.")
    learn(key, cat)
    return {**state, "cats": {**state["cats"], key: [cat, "user"]}}


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def _groups(state: dict) -> list:
    """The partners with the sum of their payments, in the order of the window"""
    out = {k: None for k in state.get("first", [])}
    for r in state["rows"]:
        g = out[_side(r)] = out.get(_side(r)) or {"key": _side(r), "name": r["party"] or line(r["details"], 60), "count": 0, "sum": 0.0}
        g["count"], g["sum"] = g["count"] + 1, round(g["sum"] + r["amount"], 2)
    return list(out.values())


def talk(desk: Desk, state: dict) -> Talk:
    groups, lang = _groups(state), desk.lang

    def sorted_(state, a):
        cat = a.get("category")
        if cat not in CATEGORIES:
            raise UserError("There is no such category.")
        hits = rows_of(told, a)
        for i in hits:
            learn(groups[i]["key"], cat)
        return {**state, "cats": {**state["cats"], **{groups[i]["key"]: [cat, "user"] for i in hits}}}, f"{named(told, hits)}: {category(cat, lang)}"

    def ordered(state, a):
        by = {"name": lambda g: g["name"].lower(), "amount": lambda g: g["sum"], "number": lambda g: g["count"], "category": lambda g: category(state["cats"][g["key"]][0], lang)}
        return {**state, "first": [g["key"] for g in sorted(_groups(state), key=by.get(a.get("by"), by["amount"]), reverse=a.get("way") == "down")]}, "Sorted: " + {"name": "Partner", "number": "Number", "category": "Category"}.get(a.get("by"), "Sum")

    def rows(state):
        return [{"text": f"{r['party'] or line(r['details'], 60)} | {r['details']} | {category(state['cats'][_side(r)][0], lang)}", "date": r["date"], "category": state["cats"][_side(r)][0],
                 "amounts": {"out": -r["amount"] if r["amount"] < 0 else None, "in": r["amount"] if r["amount"] > 0 else None}} for r in state["rows"]]
    told = Talk("A bank statement, sorted into categories. Each row of the list is a partner with all payments to or from it.", [f"{g['name']} | {g['count']} payments | {sign(g['sum'])} | {state['cats'][g['key']][0]}" for g in groups],
                [Do("category", "puts partners into a category", {"rows": WORD, "category": {"enum": list(CATEGORIES)}}, sorted_, '"rows":"rimi","category":"food"'), Do("order", "sorts the list of partners, up (A to Z, small to large) or down", {"by": {"enum": ["name", "amount", "number", "category"]}, "way": {"enum": ["up", "down"]}}, ordered, '"by":"amount","way":"up"'),
                 count(rows, ["out", "in"], state["currency"], {"category": list(CATEGORIES)})],
                "CATEGORIES\n" + "; ".join(f"{k} = {v[0]}" for k, v in CATEGORIES.items()), file=False)
    return told
