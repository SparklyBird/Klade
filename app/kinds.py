"""What kind of file this is, told from its words in a moment and without a model. The first page marks the jobs that fit, and an annual
report is not turned into a table of invoices."""
import re
import zipfile
from collections import Counter
from pathlib import Path


from . import config, pdf
from .util import UserError

MOST = 60_000                                   # letters that are looked at
_REPORT = [re.compile(p, re.I) for p in (r"gada pārskat|annual report|financial statements|годов\w+ отч[её]т|jahresabschluss", r"\bbilance\b|balance sheet|statement of financial position|бухгалтерск\w+ баланс|\bbilanz\b",
                                         r"peļņas vai zaudējumu|peļņas un zaudējumu|profit (?:and|or) loss|income statement|отч[её]т о (?:прибылях|финансовых результатах)|gewinn- und verlust", r"pašu kapitāl|shareholders.? (?:equity|funds)|total equity|собственн\w+ капитал|eigenkapital",
                                         r"pamatlīdzekļ|fixed assets|property, plant|основн\w+ средств|sachanlagen", r"neto apgrozījum|net (?:turnover|sales)|revenue|выручк", r"grāmatvedības (?:politik|princip)|accounting polic|уч[её]тн\w+ политик")]
_INVOICE = re.compile(r"(?<!\w)(?:rēķin(?:s|a)|pavadzīme|preču pavadzīme-rēķins|(?:tax |pro ?forma )?invoice|credit note|кред\w+ нот\w+|сч[её]т(?:-фактура)?(?: на оплату)?|rechnung|gutschrift)(?!\w)", re.I)
_TO_PAY = re.compile(r"apmaks|kopā|summa|total|amount due|\bPVN\b|\bVAT\b|итого|к оплате|НДС|gesamt|MwSt", re.I)
_STATEMENT = re.compile(r"konta (?:izrakst|pārskat)|kont\w+ izrakst|account statement|statement of account|bank statement|выписк\w+ (?:по|со|из)\b|kontoauszug|camt\.05[23]", re.I)
_BALANCE = re.compile(r"(?:sākuma|beigu) atlikum|(?:opening|closing) balance|(?:входящ|исходящ)\w+ остат|anfangssaldo|endsaldo", re.I)
_CONTRACT = re.compile(r"līgum|agreement|\bcontract\b|договор|vertrag", re.I)
_PARTIES = re.compile(r"\bpus(?:es|ēm|ei|e)\b|izīrētāj|īrniek|nomniek|iznomātāj|pasūtītāj|izpildītāj|pārdevēj|the part(?:y|ies)|\btenant\b|\blandlord\b|supplier|сторон|арендатор|заказчик|vertragspartei|mieter", re.I)
_MOVES = [re.compile(p, re.I) for p in (r"datum|\bdate\b|дата|\bdatum\b", r"summa|amount|сумма|betrag|debet|debit|дебет", r"saņēmēj|maksātāj|partner|beneficiary|payee|payer|counterparty|maksājuma|atlikum|balance|получател|плательщик|назначени|empfänger|verwendungszweck")]
LABEL = re.compile(r"\[(?:Person|Company|Number|Account|Contact|Address|Hidden|Persona|Uzņēmums|Numurs|Konts|Kontakts|Adrese|Slēpts|Лицо|Компания|Номер|Счёт|Контакт|Адрес|Скрыто) \d{1,3}\]")
BAR = re.compile("\u2588{4,}")                # what hide.py puts there instead of a label
_YEAR = re.compile(r"(?<![\d.])(20\d\d)(?!\d)")
WRONG = {("report", "invoice"): "This looks like an annual report, not like an invoice.", ("report", "statement"): "This looks like an annual report, not like a bank statement.",
         ("report", "receipt"): "This looks like an annual report, not like a receipt.",
         ("contract", "invoice"): "This looks like a contract, not like an invoice.", ("contract", "statement"): "This looks like a contract, not like a bank statement.",
         ("statement", "invoice"): "This looks like a bank statement, not like an invoice.",
         ("report", "contract"): "This looks like an annual report, not like a contract. For a report there are Check for mistakes and Explain the numbers.", ("invoice", "contract"): "This looks like an invoice, not like a contract.", ("statement", "contract"): "This looks like a bank statement, not like a contract.",
         ("report", "form"): "This looks like an annual report, not like an empty form. Add the empty form as a Word file, and the files with the answers.", ("invoice", "form"): "This looks like an invoice, not like an empty form. Add the empty form as a Word file, and the files with the answers."}


def of_text(text: str) -> str:
    """report, invoice, statement, contract, hidden or text"""
    text = text[:MOST]
    if LABEL.search(text) or BAR.search(text):
        return "hidden"
    if _STATEMENT.search(text[:3000]) or _BALANCE.search(text) and len(re.findall(r"\d{1,2}\.\d{1,2}\.\d{4}|\d{4}-\d\d-\d\d", text)) >= 5:
        return "statement"
    if sum(bool(p.search(text)) for p in _REPORT) >= 4:
        return "report"
    start = text[:1500]
    if _INVOICE.search(start) and _TO_PAY.search(text) and not (_CONTRACT.search(text[:200]) and not _INVOICE.search(text[:200])):
        return "invoice"
    if _CONTRACT.search(text.strip()[:80]) or _CONTRACT.search(text[:700]) and _PARTIES.search(text):
        return "contract"
    return "text"


def refuse(text: str, wanted: str):
    """Stops a job for invoices or statements that got something else. Better at once than after minutes of the model."""
    kind = of_text(text)
    if (kind, wanted) in WRONG:
        raise UserError(WRONG[kind, wanted])


def _words(path: Path, ext: str) -> str:
    if ext == ".pdf":
        with pdf.open(path) as doc:
            return "\n".join(p.text() for p, _ in zip(doc, range(12)))
    if ext in (".docx", ".dotx"):
        with zipfile.ZipFile(path) as z, z.open("word/document.xml") as f:
            raw = f.read(6_000_000).decode("utf-8", "ignore")
        return re.sub(r"<[^>]+>", "", re.sub(r"</w:p>|</w:tc>|<w:(?:tab|br)\b[^>]*>", "\n", re.sub(r"<w:instrText.*?</w:instrText>", "", raw, flags=re.S)))
    if ext in (".xlsx", ".xlsm"):
        with zipfile.ZipFile(path) as z:
            return re.sub(r"<[^>]+>", "\n", z.read("xl/sharedStrings.xml")[:3_000_000].decode("utf-8", "ignore")) if "xl/sharedStrings.xml" in z.namelist() else ""
    return path.read_bytes()[:MOST * 2].decode("utf-8", "ignore")


def recognise(path: Path, ext: str) -> dict:
    """{"kind", "year"}. kind also: table, slides, scan."""
    if ext in config.PICTURES:
        return {"kind": "scan", "year": None}
    if ext in (".pptx", ".potx"):
        return {"kind": "slides", "year": None}
    if ext in (".eml", ".msg"):
        return {"kind": "mail", "year": None}
    try:
        text = _words(path, ext)
    except (OSError, KeyError, ValueError, RuntimeError, zipfile.BadZipFile):
        return {"kind": "", "year": None}
    if ext == ".xml":
        return {"kind": "statement" if "camt.05" in text else "invoice" if re.search(r"<(?:\w+:)?(?:Invoice|CreditNote|CrossIndustryInvoice)\b", text) else "", "year": None}
    if ext == ".pdf" and len(text.strip()) < 40:
        return {"kind": "scan", "year": None}
    kind = of_text(text)
    if ext in (".xlsx", ".xlsm", ".csv") and kind not in ("report", "hidden", "statement"):
        kind = "statement" if all(p.search(text[:1500]) for p in _MOVES) else "table"
    year = None
    if kind == "report":
        near = re.search(r"(20\d\d)\.?\s*gada pārskat|(?:annual report|year ended[^\n]{0,20}|financial statements)[^\n\d]{0,20}(20\d\d)|за (20\d\d) год", text, re.I)
        years = Counter(int(y) for y in _YEAR.findall(text[:20_000]))
        year = int(next(g for g in near.groups() if g)) if near else max((y for y, n in years.items() if n >= 0.5 * max(years.values())), default=None) if years else None
    return {"kind": kind, "year": year}
