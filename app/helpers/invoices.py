"""Invoices as one table. The model reads them, or without one the usual words around the amounts are looked for. Either way every
value has to stand in the invoice, and net plus VAT has to come to the total."""
import datetime
import re
from pathlib import Path

from lxml import etree

from .. import kinds, pdf
from ..convert import workbook
from ..convert.values import _MONTHS
from ..util import UserError, file_name
from .base import WORD, Col, Desk, Made, line, money, obj, preview, table_sheet
from .talk import FIELD, Do, Talk, count, named, order, rows_of, sign
from .words import INVOICES

FIELDS = ("supplier", "reg", "number", "date", "due", "net", "vat", "total", "currency")
AMOUNTS, DATES = ("net", "vat", "total"), ("date", "due")
_AMOUNT = r"(?<![\w.,/-])-?\d{1,3}(?:[ \u00a0\u202f'.,]\d{3})*[.,]\d{2}(?![\d]|[.,]\d)|(?<![\w.,/-])-?\d+[.,]\d{2}(?![\d]|[.,]\d)"
_DAY = re.compile(r"(?<!\d)(?:(\d{1,2})[./-](\d{1,2})[./-]((?:19|20)?\d\d)(?!\d)|((?:19|20)\d\d)[./-](\d{1,2})[./-](\d{1,2})(?!\d))")
_LONG = re.compile(r"(?<!\d)(?:((?:19|20)\d\d)\.?\s*(?:gada|g\.)\s*(\d{1,2})\.\s*([^\W\d]{3,12})|(\d{1,2})(?:st|nd|rd|th)?\.?\s+(?:de\s+)?([^\W\d]{3,12})\.?,?\s+((?:19|20)\d\d))")
_TOTAL = [re.compile(p, re.I) for p in (r"(?:kop[āa]|summa|pavisam)?\s*apmaks(?:ai|āt)(?! līdz|\w* termiņ)|amount due|balance due|total due|к оплате|zu zahlen|zahlbetrag", r"kop[āa] ar pvn|summa ar pvn|total incl|grand total|итого с ндс|всего с ндс|gesamtbetrag|gesamtsumme|bruttobetrag", r"pavisam|kopsumma|\btotal\b|всего|итого|gesamt|\bkop[āa]\b")]
_NET = re.compile(r"bez pvn|sub-?total|net (?:amount|total)|total excl|excluding vat|без ндс|netto(?:betrag|summe)?|ar pvn apliek|taxable|zwischensumme", re.I)
_VAT = re.compile(r"\bpvn\b(?!\s*(?:reģ|maks|nr|num|no\b))|\bvat\b(?!\s*(?:reg|no\b|nr|num|id|code))|\bндс\b|\bmwst\b|\bust\b(?!-?id)|value added tax|pievienotās vērtības nodoklis", re.I)
_NUMBER = re.compile(r"(?:rēķin\w*|faktūr\w*|invoice|pavadzīm\w*|сч[её]т\w*|rechnung\w*|bill)[^\n\w№#]{0,3}(?:[^\W\d]+\W{1,3}){0,2}?(?:nr|no|№|#|numur\w*|number|номер|nummer)\.?\s*[:.]?\s*([A-ZĀ-Ž0-9][\w./\-]*\d[\w/\-]*|\d+)|(?:rēķin\w*|invoice|сч[её]т\w*|rechnung\w*|pavadzīm\w*)\s*[:#№]?\s+([A-Z]{1,6}[-/ ]?\d[\w/\-]*)", re.I)
_DUE = re.compile(r"apmaks\w* (?:līdz|termiņ\w*)|(?:samaks\w*|maksājuma) (?:līdz|termiņ\w*)|due(?: date)?|pay(?:able)? by|payment date|срок оплаты|оплатить до|zahlbar bis|fällig", re.I)
_SELLER = re.compile(r"(?:piegādātājs|preču piegādātājs|pārdevējs|izpildītājs|pakalpojuma sniedzējs|rēķina izrakstītājs|izsniedzējs|supplier|seller|vendor|issued by|bill from|from|поставщик|продавец|исполнитель|lieferant|verkäufer)(?: name)?\s*[:|]\s*(.+)", re.I)
_BUYER = re.compile(r"(?:maksātājs|saņēmējs|pircējs|klients|pasūtītājs|bill(?:ed)? to|buyer|customer|client|ship to|покупатель|заказчик|плательщик|получатель|kunde|käufer|empfänger)\b", re.I)
_FIRM = re.compile(r"(?:(?<!\w)(?:SIA|AS|A/S|IK|ZS|UAB|AB|OÜ|ООО|ОАО|АО|ИП|ЗАО)\s*[\"“„«']?\s*[\w][^|\n,;]{1,60})|[\w][^|\n,]{1,50}?[\"”“»']?,?\s*(?<!\w)(?:SIA|UAB|OÜ|Ltd\.?|LLC|GmbH|Inc\.?|AG|B\.?V\.?|S\.?A\.?|Oy)(?!\w)", re.U)
_REG = re.compile(r"(?:reģ|reg|vat|pvn|рег|инн|ust)[^\n\d]{0,28}?\b((?:[A-Z]{2}[ -]?)?\d[\d ]{7,14}\d)", re.I)
_SHEET = obj(supplier=WORD, reg=WORD, number=WORD, date=WORD, due=WORD, net=WORD, vat=WORD, total=WORD, currency=WORD)

SYSTEM = """You read one invoice and copy facts from it.
Rules:
- Copy every value EXACTLY as it stands in the invoice. Never calculate and never guess. "" when it is not there.
- supplier: who wrote the invoice and gets the money, not the customer. Only the name.
- reg: registration or VAT number of the supplier.
- number: number of the invoice. date: its date. due: pay until.
- net: amount without VAT. vat: the VAT amount, not the rate. total: amount to pay with VAT.
- currency: three letters like EUR.
- Reply with ONE JSON object only."""


def amount(text) -> float | None:
    """"1 234,50 EUR" -> 1234.5"""
    m = re.search(r"-?\d[\d \u00a0\u202f'.,]*", str(text or ""))
    if not m:
        return None
    raw = re.sub(r"[ \u00a0\u202f']", "", m[0]).rstrip(".,")
    comma, dot = raw.rfind(","), raw.rfind(".")
    if comma >= 0 and dot >= 0:
        raw = raw.replace(".", "").replace(",", ".") if comma > dot else raw.replace(",", "")
    elif max(comma, dot) >= 0 and len(raw) - max(comma, dot) - 1 != 3:
        raw = raw.replace(",", ".")
        if raw.count(".") > 1:
            raw = raw.replace(".", "", raw.count(".") - 1)
    else:
        raw = raw.replace(",", "").replace(".", "")
    try:
        return round(float(raw), 2)
    except ValueError:
        return None


def days(text: str) -> list:
    """[(position, date)] of every date in a text"""
    out = []
    for m in _DAY.finditer(text):
        d, mo, y = (m[1], m[2], m[3]) if m[1] else (m[6], m[5], m[4])
        out.append((m.start(), int(y) + (2000 if len(y) == 2 else 0), int(mo), int(d)))
    for m in _LONG.finditer(text):
        y, d, name = (m[1], m[2], m[3]) if m[1] else (m[6], m[4], m[5])
        month = next((names.split().index(name[:3].lower()) + 1 for names in _MONTHS if name[:3].lower() in names.split()), 0)
        out.append((m.start(), int(y), month, int(d)))
    found = []
    for at, y, mo, d in out:
        try:
            found.append((at, datetime.date(y, mo, d)))
        except ValueError:
            continue
    return sorted(found)


def by_rules(text: str) -> dict:
    """What can be found without a model."""
    lines, out = [" ".join(x.split()) for x in text.split("\n") if x.strip()], dict.fromkeys(FIELDS, "")

    def beside(i, last=True):
        """The amount in a line, or in the one below when that is only an amount."""
        own = re.findall(_AMOUNT, lines[i])
        if own:
            return own[-1] if last else own[0]
        if i + 1 < len(lines) and (own := re.findall(_AMOUNT, lines[i + 1])) and len(re.sub(r"[\d\s.,|€$-]|EUR|USD", "", lines[i + 1])) < 4:
            return own[-1]
        return ""
    for find in _TOTAL:
        hits = [v for i, x in enumerate(lines) if (m := find.search(x)) and not _NET.search(x) and not (find is _TOTAL[2] and _VAT.search(x[m.end():m.end() + 6])) and (v := beside(i))]
        if hits:
            out["total"] = hits[-1]
            break
    nets = [v for i, x in enumerate(lines) if _NET.search(x) and (v := beside(i))]
    taxes = [v for i, x in enumerate(lines) if _VAT.search(x) and not _NET.search(x) and not re.search(r"ar pvn|incl|с ндс", x, re.I) and (v := beside(i))]
    whole = amount(out["total"])
    fit = [(n, t) for n in reversed(nets) for t in reversed(taxes) if whole is not None and abs(amount(n) + amount(t) - whole) < 0.02]
    out["net"], out["vat"] = fit[0] if fit else (nets[-1] if nets else "", taxes[-1] if taxes else "")
    m = _NUMBER.search(text)
    out["number"] = ((m[1] or m[2]) if m else "").strip(" .:-")
    known = days(text)
    if (m := _DUE.search(text)) and (after := next((d for at, d in known if 0 <= at - m.end() < 60), None)):
        out["due"] = after.isoformat()
    free = [d for _, d in known if d.isoformat() != out["due"]] or [d for _, d in known]
    out["date"] = free[0].isoformat() if free else ""
    buyer = next((i for i, x in enumerate(lines) if _BUYER.search(x)), len(lines))
    named = next((m[1] for x in lines if (m := _SELLER.search(x)) and not _BUYER.match(x)), "")
    firm = _FIRM.search(named) or next((m for i, x in enumerate(lines) if i != buyer and (m := _FIRM.search(x)) and (i < buyer or buyer < 3)), None)
    out["supplier"] = line(firm[0] if firm else named.split("|")[0], 90).strip(" ,|;:")
    at = text.find(out["supplier"].split()[0]) if out["supplier"] else 0
    if m := _REG.search(text, max(at, 0)) or _REG.search(text):
        out["reg"] = re.sub(r"\s", "", m[1])
    out["currency"] = next((c for c, find in (("EUR", r"€|\bEUR\b|\beuro\b|\beiro\b"), ("USD", r"\$|\bUSD\b"), ("GBP", r"£|\bGBP\b"), ("PLN", r"\bPLN\b|\bzł\b"), ("SEK", r"\bSEK\b"), ("RUB", r"\bруб\b|₽|\bRUB\b")) if re.search(find, text, re.I)), "")
    return out


def _plain(text: str) -> str:
    return re.sub(r"[\W_]+", "", str(text).lower())


def checked(asked: dict, text: str) -> tuple:
    """(values that stand in the text, fields that do not). Dates come out as 2025-12-31, amounts as numbers."""
    out, doubt = {}, []
    amounts = {amount(x) for x in re.findall(_AMOUNT + r"|(?<![\w.,/-])\d[\d \u00a0]*(?![\w.,])", text)}
    known, flat = {d for _, d in days(text)}, _plain(text)
    for f in FIELDS:
        raw = line(asked.get(f), 120)
        if f in AMOUNTS:
            value = amount(raw)
            ok = value is not None and (value in amounts or -value in amounts)
        elif f in DATES:
            found = days(raw)
            value = found[0][1] if found else None
            ok, value = value in known, value and value.isoformat()
        elif f == "currency":
            value = raw.upper().replace("€", "EUR").replace("$", "USD")[:3]
            ok = bool(re.fullmatch(r"[A-Z]{3}", value))
            value = value if ok else ""
            ok = True
        else:
            value, ok = raw.strip(" .,:;|"), bool(_plain(raw)) and _plain(raw) in flat
        if value not in (None, "") and not ok:
            doubt.append(f)
        out[f] = value if value not in (None, "") and ok else None
    return out, doubt


def one(text: str, llm=None) -> dict:
    """The facts of one invoice."""
    rules, _ = checked(by_rules(text), text)
    row, doubt, asked = rules, [], {}
    if llm is not None:
        room = max(2500, int((min(llm.context_tokens, 16_000) - 1400) * 2.2))
        short = text if len(text) <= room else text[:int(room * 0.6)] + "\n...\n" + text[-int(room * 0.4):]
        asked = llm.complete_json(SYSTEM, f"JSON shape: {{\"supplier\":\"...\",\"reg\":\"...\",\"number\":\"...\",\"date\":\"...\",\"due\":\"...\",\"net\":\"...\",\"vat\":\"...\",\"total\":\"...\",\"currency\":\"EUR\"}}\n\nINVOICE:\n{short}", 500, _SHEET)
        found, doubt = checked(asked if isinstance(asked, dict) else {}, text)
        row = {f: found[f] if found[f] is not None else rules[f] for f in FIELDS}
        if not _adds(row) and _adds(rules):                     # three amounts that agree are better than three that do not
            row.update({f: rules[f] for f in AMOUNTS})
        doubt = [f for f in doubt if row[f] is None or f in ("supplier", "number")]
        for f in ("supplier", "number"):                        # shown, but marked
            if row[f] is None and line(asked.get(f)):
                row[f] = line(asked[f], 90)
    row["made"] = ""
    given = [f for f in AMOUNTS if row[f] is not None]
    if len(given) == 2:
        gap = next(f for f in AMOUNTS if row[f] is None)
        row[gap] = round(row["total"] - row["vat"], 2) if gap == "net" else round(row["total"] - row["net"], 2) if gap == "vat" else round(row["net"] + row["vat"], 2)
        row["made"] = gap
    row["doubt"] = [f for f in doubt if row[f] is not None]
    return row


def _adds(row: dict) -> bool:
    return None not in (row["net"], row["vat"], row["total"]) and abs(row["net"] + row["vat"] - row["total"]) < 0.021


# ── electronic invoices ──────────────────────────────────────────────────────────────────────────
def _xml(source) -> list:
    """Invoices as XML: UBL, as Peppol uses it, and CII, which also lies inside of some PDFs. source: a file or its bytes."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    try:
        root = etree.fromstring(source, parser) if isinstance(source, bytes) else etree.parse(str(source), parser).getroot()
    except etree.XMLSyntaxError as e:
        raise UserError("This XML file is damaged.") from e

    def first(e, *ways):
        for way in ways:
            hit = e.xpath("." + "".join(f"/*[local-name()='{x}']" for x in way.split("/")))
            if hit and (hit[0].text or "").strip():
                return hit[0].text.strip()
        return ""

    def day(text):
        text = text[:10]
        return text if re.fullmatch(r"\d{4}-\d\d-\d\d", text) else f"{text[:4]}-{text[4:6]}-{text[6:8]}" if re.fullmatch(r"\d{8}.*", text) else None
    out = []
    for e in root.xpath("descendant-or-self::*[local-name()='Invoice' or local-name()='CreditNote'][*[local-name()='AccountingSupplierParty']]"):
        s, m = "AccountingSupplierParty/Party/", "LegalMonetaryTotal/"
        sign = -1 if etree.QName(e).localname == "CreditNote" else 1
        row = dict(supplier=first(e, s + "PartyLegalEntity/RegistrationName", s + "PartyName/Name"), reg=first(e, s + "PartyLegalEntity/CompanyID", s + "PartyTaxScheme/CompanyID"), number=first(e, "ID"),
                   date=day(first(e, "IssueDate")), due=day(first(e, "DueDate", "PaymentMeans/PaymentDueDate")), net=amount(first(e, m + "TaxExclusiveAmount")), vat=amount(first(e, "TaxTotal/TaxAmount")),
                   total=amount(first(e, m + "TaxInclusiveAmount", m + "PayableAmount")), currency=first(e, "DocumentCurrencyCode"))
        out.append({**row, **{f: sign * row[f] if row[f] is not None else None for f in AMOUNTS}})
    for e in root.xpath("descendant-or-self::*[local-name()='CrossIndustryInvoice']"):
        d, a, h = "ExchangedDocument/", "SupplyChainTradeTransaction/ApplicableHeaderTradeAgreement/SellerTradeParty/", "SupplyChainTradeTransaction/ApplicableHeaderTradeSettlement/"
        m = h + "SpecifiedTradeSettlementHeaderMonetarySummation/"
        out.append(dict(supplier=first(e, a + "Name"), reg=first(e, a + "SpecifiedLegalOrganization/ID", a + "SpecifiedTaxRegistration/ID"), number=first(e, d + "ID"), date=day(first(e, d + "IssueDateTime/DateTimeString")),
                        due=day(first(e, h + "SpecifiedTradePaymentTerms/DueDateDateTime/DateTimeString")), net=amount(first(e, m + "TaxBasisTotalAmount")), vat=amount(first(e, m + "TaxTotalAmount")), total=amount(first(e, m + "GrandTotalAmount")), currency=first(e, h + "InvoiceCurrencyCode")))
    return [{**{f: r[f] if r[f] != "" else None for f in FIELDS}, "doubt": [], "made": ""} for r in out]


def _inside_pdf(path: Path) -> list:
    """An invoice for people that carries the one for machines."""
    with pdf.open(path) as doc:
        for name, data in doc.attached():
            if name.lower().endswith(".xml"):
                try:
                    if rows := _xml(data):
                        return rows
                except UserError:
                    continue
    return []


def _texts(desk: Desk, path: Path, ext: str, name: str) -> list:
    """[(first page, text)]: a PDF can hold several invoices one after the other."""
    if ext == ".pdf":
        with pdf.open(path) as doc:
            pages = [p.lined_up() for p in doc]
        if sum(len(p.strip()) for p in pages) > 40:
            out, last = [], None
            for n, text in enumerate(pages, 1):
                m = _NUMBER.search(text[:3000])
                number = _plain((m[1] or m[2]) if m else "")
                if out and (not number or number == last):
                    out[-1][1] += "\n" + text
                elif text.strip():
                    out.append([n, text])
                    last = number
            return [(n, text) for n, text in out]
    content = desk.content(path, ext, name)
    lines = []
    for p in content.pieces:
        lines += [" | ".join(" ".join(c.text.split()) for c in r if c is not None and c.text) for r in p.grid.rows] if p.grid else [p.text]
    return [(None, "\n".join([*content.header, *lines]))]


def read(desk: Desk) -> dict:
    llm = desk.model() if any(ext != ".xml" for _, ext, _ in desk.files) else None
    rows, failed = collect(desk, llm)
    if not rows and failed:
        raise UserError(failed[0][1] if len(failed) == 1 else "None of these files looks like an invoice.")
    return {"rows": rows, "failed": failed, "ai": llm is not None}


def collect(desk: Desk, llm) -> tuple:
    """([invoices], [(file, why it is none)])"""
    rows, failed = [], []
    for i, (path, ext, name) in enumerate(desk.files):
        if desk.stopped():
            break
        desk.say(i / len(desk.files), f"Reading {name}")
        try:
            ready = _xml(path) if ext == ".xml" else _inside_pdf(path) if ext == ".pdf" else []
            if ready or ext == ".xml":
                rows += [{"file": name, "page": None, **r} for r in ready]
                failed += [] if ready else [[name, "This does not look like an invoice."]]
                continue
            parts = _texts(desk, path, ext, name)
        except UserError as e:
            failed.append([name, str(e)])
            continue
        for page, text in parts:
            try:
                kinds.refuse(text, "invoice")
            except UserError as e:
                failed.append([name, str(e)])
                continue
            row = one(text, llm)
            if row["total"] is None and (row["net"] is None or not row["number"]) and kinds.of_text(text) != "invoice":
                failed.append([name, "This does not look like an invoice."])
                continue
            rows.append({"file": name, "page": page if len(parts) > 1 else None, **row})
    return rows, failed


def _notes(state: dict, say: dict) -> list:
    """What to look at in every row: [{field: why}]"""
    out, seen = [], {}
    for i, r in enumerate(state["rows"]):
        why = {f: say["unsure"] for f in r["doubt"]}
        if None not in (r["net"], r["vat"], r["total"]) and not _adds(r):
            why["total"] = say["wrong"].format(right=money(round(r["net"] + r["vat"], 2)), said=money(r["total"]))
        if r["total"] is None:
            why["total"] = say["missing"]
        key = (_plain(r["supplier"] or ""), _plain(r["number"] or ""))
        if all(key):
            if key in seen:
                why["number"] = say["twice"]
                out[seen[key]].setdefault("number", say["twice"])
            seen.setdefault(key, i)
        out.append(why)
    return out


def build(desk: Desk, state: dict) -> Made:
    say, rows = INVOICES[desk.lang], state["rows"]
    notes = _notes(state, say)
    fields = ("file", "supplier", "reg", "number", "date", "due", "net", "vat", "total", "currency")
    several = len({r["currency"] for r in rows if r["currency"]}) > 1
    cols = [Col(say["nr"], "number"), *(Col(say[f], "date" if f in DATES else "money" if f in AMOUNTS else "text", 34 if f in ("file", "supplier") else 0, f in AMOUNTS and not several) for f in fields), Col(say["note"], wide=46)]
    table, marked = [], {}
    for i, r in enumerate(rows):
        values = [datetime.date.fromisoformat(r[f]) if f in DATES and r[f] else r[f] for f in fields]
        remarks = [*dict.fromkeys(notes[i].values()), *([f"{say[r['made']]}: {say['made'][0].lower()}{say['made'][1:]}"] if r["made"] else [])]
        table.append([i + 1, *values, ". ".join(remarks)])
        marked.update({(i, 1 + fields.index(f)): why for f, why in notes[i].items()})
    made = [table_sheet(say["sheet"], cols, table, total="" if several else say["sum"], notes=marked)]
    made[0].rows[-1][0].text = "" if several or not rows else made[0].rows[-1][0].text
    suppliers = {}
    for r in rows:
        suppliers.setdefault((r["supplier"] or "", r["currency"] or ""), []).append(r)
    if len(suppliers) > 1 and len(rows) > 2:
        order = sorted(suppliers.items(), key=lambda x: -sum(r["total"] or 0 for r in x[1]))
        made.append(table_sheet(say["by"], [Col(say["supplier"], wide=40), Col(say["count"], "number", total=True), *(Col(say[f], "money", total=not several) for f in AMOUNTS), Col(say["currency"])],
                                [[name, len(own), *(round(sum(r[f] or 0 for r in own), 2) for f in AMOUNTS), currency] for (name, currency), own in order], total="" if several else say["sum"]))
    workbook.write(made, out := desk.folder / f"invoices{desk.cache.get('n', 0)}.xlsx", say["sheet"])
    view = {"rows": [{**{k: r[k] for k in ("file", "page", *FIELDS, "made")}, "why": notes[i]} for i, r in enumerate(rows)], "failed": state["failed"], "ai": state["ai"], "look": sum(bool(n) for n in notes),
            "sums": [[c, round(sum(r["total"] or 0 for r in rows if (r["currency"] or "") == c), 2)] for c in dict.fromkeys(r["currency"] or "" for r in rows)]}
    name = file_name(Path(desk.files[0][2]).stem, "invoices") if len(desk.files) == 1 else say["sheet"]
    return Made(view, out, f"{name}.xlsx", "xlsx", preview(made))


def act(desk: Desk, state: dict, a: dict) -> dict:
    rows = [dict(r) for r in state["rows"]]
    i = a.get("row", -1)
    if not isinstance(i, int) or not 0 <= i < len(rows):
        raise UserError("This row is not there any more.")
    if a["do"] == "drop":
        del rows[i]
    elif a["do"] == "set" and a.get("field") in FIELDS:
        f, text = a["field"], line(a.get("text"), 120)
        if f in AMOUNTS:
            value = amount(text)
            if text and value is None:
                raise UserError("This is not an amount.")
        elif f in DATES:
            found = days(text)
            if text and not found:
                raise UserError("Write the date like 31.12.2025.")
            value = found[0][1].isoformat() if found else None
        else:
            value = text or None
        rows[i][f], rows[i]["doubt"] = value, [x for x in rows[i]["doubt"] if x != f]
        rows[i]["made"] = "" if rows[i]["made"] == f else rows[i]["made"]
    else:
        raise UserError("This is not possible here.")
    return {**state, "rows": rows}


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def text_of(r: dict) -> str:
    return " | ".join(str(x) for x in (r["supplier"] or r["file"], r["number"] or "", r["date"] or "", sign(r["total"]), r["currency"] or "", r["file"]))


def counted(state: dict) -> list:
    return [{"text": text_of(r), "date": r["date"] or "", "amounts": {k: r[k] for k in ("total", "net", "vat")}} for r in state["rows"]]


def talk(desk: Desk, state: dict) -> Talk:
    def put(state, a):
        hits = rows_of(told, a)
        if a.get("field") not in FIELDS:
            raise UserError("This is not possible here.")
        for i in hits:
            state = act(desk, state, {"do": "set", "row": i, "field": a["field"], "text": str(a.get("value", ""))})
        return state, f"{named(told, hits)}: {FIELD[a['field']]} = {line(a.get('value'), 60) or '–'}"

    def drop(state, a):
        hits = rows_of(told, a)
        return {**state, "rows": [r for i, r in enumerate(state["rows"]) if i not in hits]}, f"Taken out: {named(told, hits)}"
    by = {"date": lambda r: r["date"], "supplier": lambda r: (r["supplier"] or "").lower(), "number": lambda r: r["number"], "due": lambda r: r["due"], "total": lambda r: r["total"]}
    currencies = {r["currency"] for r in state["rows"] if r["currency"]}
    told = Talk("A table of invoices.", [text_of(r) for r in state["rows"]], [Do("set", "changes a value. Dates like 31.12.2025", {"rows": WORD, "field": {"enum": list(FIELDS)}, "value": WORD}, put, '"rows":"2","field":"supplier","value":"..."'),
                Do("drop", "takes invoices out of the table", {"rows": WORD}, drop, '"rows":"3"'), order(by), count(counted, ["total", "net", "vat"], next(iter(currencies)) if len(currencies) == 1 else "")], key="rows", file=all(e != ".xml" for _, e, _ in desk.files))
    return told
