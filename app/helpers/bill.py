"""An invoice from a form: as PDF, as Word file and as e-invoice in XML. No model takes part, Klade only adds up. The own company, the
buyers and the last number are kept in one file on this computer, so the second invoice needs a few clicks only."""
import datetime
import json
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

from docx import Document as Docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table

from .. import config
from ..convert.paper import _font, _markup
from ..util import UserError, file_name, swap
from .base import WORD, Desk, Made, line
from .einvoice import UNITS, address, write as write_xml
from .numerals import spoken
from .payfile import BANKS, wrong_account
from .talk import Do, Talk, found, named, rows_of

PARTY = ("name", "reg", "vat", "street", "city", "post", "country", "bank", "bic", "iban", "email", "phone")
RATES, MOST_ROWS = ("21", "12", "5", "0"), 200
WHY = ("AE", "K", "G", "E", "Z")                # reverse charge, to another EU country, export, exempt, zero rate
INK, SOFT, RULE = "1F2937", "5B6573", "C9CED4"

SAY = {
    "en": {"invoice": "Invoice", "advance": "Advance invoice", "no": "No.", "date": "Date", "due": "Pay by", "served": "Delivered", "ref": "Order or contract", "seller": "Seller", "buyer": "Buyer", "reg": "Reg. no.", "vat": "VAT no.", "bank": "Bank", "iban": "Account",
           "item": "Item", "unit": "Unit", "count": "Quantity", "price": "Price", "rate": "VAT", "sum": "Amount", "net": "Without VAT", "tax": "VAT {rate} % of {of}", "total": "To pay", "plain": "Total", "words": "In words", "note": "Prepared electronically and valid without a signature.",
           "AE": "Reverse charge", "K": "Supply to another EU country, VAT 0 %", "G": "Export, VAT 0 %", "E": "Exempt from VAT", "Z": "VAT 0 %", "O": "The seller is not registered for VAT", "page": "Page {n} of {all}", "marks": ",."},
    "lv": {"invoice": "Rēķins", "advance": "Avansa rēķins", "no": "Nr.", "date": "Datums", "due": "Apmaksāt līdz", "served": "Piegādes datums", "ref": "Pasūtījums vai līgums", "seller": "Pārdevējs", "buyer": "Pircējs", "reg": "Reģ. Nr.", "vat": "PVN Nr.", "bank": "Banka", "iban": "Konts",
           "item": "Nosaukums", "unit": "Mērv.", "count": "Daudzums", "price": "Cena", "rate": "PVN", "sum": "Summa", "net": "Summa bez PVN", "tax": "PVN {rate} % no {of}", "total": "Kopā apmaksai", "plain": "Kopā", "words": "Summa vārdiem", "note": "Rēķins sagatavots elektroniski un ir derīgs bez paraksta.",
           "AE": "Nodokļa apgrieztā maksāšana", "K": "Preču piegāde Eiropas Savienības teritorijā, PVN 0 %", "G": "Preču eksports, PVN 0 %", "E": "Darījums neapliekas ar PVN", "Z": "PVN 0 %", "O": "Pārdevējs nav reģistrēts PVN maksātājs", "page": "{n}. lapa no {all}", "marks": "\u00a0,"},
    "ru": {"invoice": "Счёт", "advance": "Авансовый счёт", "no": "№", "date": "Дата", "due": "Оплатить до", "served": "Дата поставки", "ref": "Заказ или договор", "seller": "Продавец", "buyer": "Покупатель", "reg": "Рег. №", "vat": "НДС №", "bank": "Банк", "iban": "Счёт",
           "item": "Наименование", "unit": "Ед.", "count": "Количество", "price": "Цена", "rate": "НДС", "sum": "Сумма", "net": "Сумма без НДС", "tax": "НДС {rate} % от {of}", "total": "К оплате", "plain": "Итого", "words": "Сумма прописью", "note": "Счёт подготовлен в электронном виде и действителен без подписи.",
           "AE": "Обратное начисление НДС", "K": "Поставка в другую страну ЕС, НДС 0 %", "G": "Экспорт, НДС 0 %", "E": "Не облагается НДС", "Z": "НДС 0 %", "O": "Продавец не зарегистрирован как плательщик НДС", "page": "Страница {n} из {all}", "marks": "\u00a0,"},
}


# ── what is kept for the next invoice ────────────────────────────────────────────────────────────
def _store() -> Path:
    return config.HOME / "invoices.json"


def _kept() -> dict:
    try:
        d = json.loads(_store().read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(d, dict):
        return {}
    kinds = {"seller": dict, "buyers": list, "last": str, "days": int, "note": str, "lang": str}      # somebody may have opened the file and changed it
    d = {k: v for k, v in d.items() if isinstance(v, kinds.get(k, object))}
    d["buyers"] = [{"party": _party(b["party"]), "rows": [_row_of(r) for r in b.get("rows", []) if isinstance(r, dict)]} for b in d.get("buyers", []) if isinstance(b, dict) and isinstance(b.get("party"), dict) and isinstance(b.get("rows", []), list) and b["party"].get("name")]
    return d


def _keep(d: dict):
    config.HOME.mkdir(parents=True, exist_ok=True)
    (new := _store().with_suffix(".new")).write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    swap(new, _store())


def _after(number: str) -> str:
    """"2026-009" -> "2026-010". The year in front moves too."""
    m = re.search(r"(\d+)(\D*)$", number or "")
    year = str(datetime.date.today().year)
    if not m:
        return f"{year}-001"
    front = number[:m.start()]
    old = re.search(r"(?<!\d)(20\d\d)(?!\d)", front)
    if old and old[1] < year:
        return front.replace(old[1], year) + "1".zfill(len(m[1])) + m[2]
    return front + str(int(m[1]) + 1).zfill(len(m[1])) + m[2]


def _remember(state: dict):
    """Only a whole invoice is worth remembering, not one with half a name in it."""
    d = _kept()
    buyers = [b for b in d.get("buyers", []) if b["party"]["name"].lower() != state["buyer"]["name"].lower()]
    days = (datetime.date.fromisoformat(state["due"]) - datetime.date.fromisoformat(state["date"])).days if state["due"] else 14
    last, m = d.get("last", ""), re.search(r"\d+", state["number"][::-1])
    if not last or not m or _after(state["number"]) != state["number"] and _place(state["number"]) >= _place(last):
        d["last"] = state["number"]
    new = {**d, "seller": state["seller"], "lang": state["lang"], "days": days, "note": state["note"], "buyers": [{"party": state["buyer"], "rows": state["rows"]}, *buyers][:300]}
    if new != d or d != _kept():
        _keep(new)


def _place(number: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", number)) or (0,)


# ── numbers ──────────────────────────────────────────────────────────────────────────────────────
def number(text) -> str:
    """"1 234,50" -> "1234.50", "" when it is no number"""
    raw = re.sub(r"[\s\u00a0\u202f'€]", "", str(text or "")).replace("\u2212", "-")
    if "," in raw and "." in raw:
        raw = raw.replace(".", "").replace(",", ".") if raw.rfind(",") > raw.rfind(".") else raw.replace(",", "")
    raw = raw.replace(",", ".")
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return ""
    return format(value.quantize(Decimal("0.0001")).normalize(), "f") if value.is_finite() and abs(value) < 10 ** 9 else ""


def cents(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), ROUND_HALF_UP)


def _shown(value: Decimal, marks: str, least: int = 2) -> str:
    digits = max(least, len(str(value).partition(".")[2].rstrip("0")))
    return f"{value:,.{digits}f}".translate({44: marks[0], 46: marks[1]}).replace("-", "\u2212")


def _taxed(state: dict) -> bool:
    return bool(state["seller"]["vat"])


def sums(state: dict) -> dict:
    """{"lines": [net of each row], "rates": [(rate, net, VAT)], "net", "vat", "total"}. The VAT is calculated once for each rate, as an e-invoice wants it."""
    lines, rates = [], {}
    for r in state["rows"]:
        net = cents(Decimal(r["count"] or 0) * Decimal(r["price"] or 0))
        lines.append(net)
        if not r["name"] and not r["price"]:
            continue
        rate = r["rate"] if _taxed(state) else "0"
        rates[rate] = rates.get(rate, Decimal(0)) + net
    parts = [(rate, net, cents(net * Decimal(rate) / 100)) for rate, net in sorted(rates.items(), key=lambda x: -Decimal(x[0]))]
    net, vat = sum(lines, Decimal(0)), sum((v for *_, v in parts), Decimal(0))
    return {"lines": lines, "rates": parts, "net": net, "vat": vat, "total": net + vat}


# ── typing mistakes ──────────────────────────────────────────────────────────────────────────────
def _wrong_reg(code: str) -> bool:
    """Latvian companies: the last of the 11 digits is calculated from the others."""
    if not re.fullmatch(r"[459]\d{10}", code):
        return bool(re.fullmatch(r"\d+", code)) and len(code) != 11
    rest = 3 - sum(int(a) * b for a, b in zip(code, (9, 1, 4, 8, 3, 10, 2, 5, 7, 6))) % 11
    return rest == -1 or int(code[10]) != (rest + 11 if rest < -1 else rest)


def _wrong_iban(iban: str) -> bool:
    return wrong_account(iban) == "typo"


def _doubts(state: dict) -> list:
    out = []
    for who, name in (("seller", "Seller"), ("buyer", "Buyer")):
        p = state[who]
        if p["country"] == "LV":
            if p["reg"] and re.fullmatch(r"\d+", p["reg"]) and not (len(p["reg"]) == 11 and p["reg"][0] not in "459") and _wrong_reg(p["reg"]):
                out.append([f"{who}.reg", f"{name}: this registration number has a typing mistake."])
            if p["vat"] and (not re.fullmatch(r"LV\d{11}", p["vat"]) or p["vat"][2] in "459" and _wrong_reg(p["vat"][2:])):
                out.append([f"{who}.vat", f"{name}: this VAT number has a typing mistake."])
        if p["iban"] and _wrong_iban(p["iban"]):
            out.append([f"{who}.iban", f"{name}: this account number has a typing mistake."])
    if state["due"] and state["due"] < state["date"]:
        out.append(["due", "The day to pay is before the date of the invoice."])
    return out


def _missing(state: dict) -> list:
    """What an invoice cannot do without, as names of the fields."""
    out = [] if state["number"] else ["number"]
    out += [f"seller.{k}" for k in ("name", "reg", "street", "iban") if not state["seller"][k]]
    out += [f"buyer.{k}" for k in ("name", "street") if not state["buyer"][k]]
    rows = [r for r in state["rows"] if any(r[k] for k in ("name", "price"))]
    return out + ([] if rows and all(r["name"] and r["price"] and r["count"] for r in rows) else ["rows"])


# ── the paper ────────────────────────────────────────────────────────────────────────────────────
def _day(iso: str) -> str:
    return datetime.date.fromisoformat(iso).strftime("%d.%m.%Y") if iso else ""


def _lines(party: dict, w: dict, bank: bool) -> list:
    where = ", ".join(x for x in (party["street"], party["city"], party["post"], "" if party["country"] in ("LV", "") else party["country"]) if x)
    out = [f"{w['reg']} {party['reg']}" if party["reg"] else "", f"{w['vat']} {party['vat']}" if party["vat"] else "", where, ", ".join(x for x in (party["email"], party["phone"]) if x)]
    if bank:
        four = " ".join(party["iban"][i:i + 4] for i in range(0, len(party["iban"]), 4))
        out += [f"{w['iban']} {four}" if four else "", ", ".join(x for x in (party["bank"], party["bic"]) if x)]
    return [x for x in out if x]


def _sheet(state: dict) -> dict:
    """Everything that stands on the paper, in the language of the invoice. The PDF and the Word file are made from this."""
    w, s, taxed = SAY[state["lang"]], sums(state), _taxed(state)
    show = lambda v, least=2: _shown(v, w["marks"], least)
    rows = [(r, net) for r, net in zip(state["rows"], s["lines"]) if r["name"] or r["price"]]
    body = [[r["name"], UNITS[r["unit"]][state["lang"]], show(Decimal(r["count"] or 0), 0), show(Decimal(r["price"] or 0)), *([f"{r['rate']}\u00a0%"] if taxed else []), show(net)] for r, net in rows]
    totals = [(w["net"], show(s["net"]))] + [(w["tax"].format(rate=rate, of=show(net)), show(vat)) for rate, net, vat in s["rates"]] if taxed else []
    zero = not taxed or any(r["rate"] == "0" for r, _ in rows)
    why = (state["reason"] or w[state["why"] if taxed else "O"]) if zero and rows else ""
    return {"title": f"{w[state['kind']]} {w['no']} {state['number']}".strip(), "facts": [(w[k], v) for k, v in (("date", _day(state["date"])), ("due", _day(state["due"])), ("served", _day(state["served"])), ("ref", state["ref"])) if v],
            "seller": (w["seller"], state["seller"]["name"], _lines(state["seller"], w, True)), "buyer": (w["buyer"], state["buyer"]["name"], _lines(state["buyer"], w, False)),
            "heads": [w["item"], w["unit"], w["count"], w["price"], *([w["rate"]] if taxed else []), f"{w['sum']}, EUR"], "rows": body, "totals": totals, "total": (w["total"], f"{show(s['total'])}\u00a0EUR"),
            "words": f"{w['words']}: {spoken(s['total'], state['lang'])}" if s["total"] else "", "notes": [x for x in (why, state["note"]) if x], "page": w["page"], "wide": [0, 48, 62, 66, *([42] if taxed else []), 78]}


def fit(rows: list, wide: list, room: float, strong=(0,), size=10, pad=10) -> list:
    """The widths of columns, 0 takes what is left. A date or an amount never breaks into two lines, whatever font this computer has."""
    need = list(wide)
    for r, row in enumerate(rows):
        font = _font("Calibri", r in strong)
        for c, words in enumerate(row):
            if wide[c]:
                need[c] = max(need[c], *(min(150, pdfmetrics.stringWidth(x, font, size) + pad + 1) for x in re.split(r"[ \n]", words)))
    need = need if room - sum(need) >= 70 else wide
    rest = (room - sum(need)) / max(1, wide.count(0))
    return [w or rest for w in need]


def _wide(sheet: dict, room: float) -> list:
    return fit([sheet["heads"], *sheet["rows"]], sheet["wide"], room)


def _ends(sheet: dict) -> list:
    """The sums under the lines, the last one is larger."""
    most = fit([["", sheet["total"][1]]], [0, 110], 495, size=13, pad=0)[1]
    return [150, max(most, fit([["", x] for _, x in sheet["totals"]], [0, 110], 495, (), pad=0)[1])]


def _pdf(sheet: dict, out: Path):
    plain, bold = _font("Calibri", False), _font("Calibri", True)
    room = A4[0] - 2 * 50

    def text(words, size=10, strong=False, color=INK, align=TA_LEFT, after=0):
        font = bold if strong else plain
        return Paragraph(_markup(words, font), ParagraphStyle("p", fontName=font, fontSize=size, leading=size * 1.32, textColor=f"#{color}", alignment=align, spaceAfter=after, splitLongWords=1))
    bare = [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    facts = Table([[text(k, 10, color=SOFT), text(v, 10, True, align=TA_RIGHT)] for k, v in sheet["facts"]], [104, 96], style=[*bare, ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]) if sheet["facts"] else ""
    story = [Table([[text(sheet["title"], 21, True), facts]], [room - 200, 200], style=bare), Spacer(0, 22)]
    party = lambda p: [text(p[0], 9.5, color=SOFT, after=2), text(p[1] or "\u00a0", 11.5, True, after=2), *(text(x, 10) for x in p[2])]
    story += [Table([[party(sheet["seller"]), "", party(sheet["buyer"])]], [(room - 24) / 2, 24, (room - 24) / 2], style=bare), Spacer(0, 22)]
    wide = _wide(sheet, room)
    line_ = lambda cells, strong=False: [text(c, 10, strong, align=TA_LEFT if i < 2 else TA_RIGHT) for i, c in enumerate(cells)]
    body = [line_(r) for r in sheet["rows"]] or [[text("\u00a0")] * len(wide)]
    story.append(Table([line_(sheet["heads"], True), *body], wide, repeatRows=1, style=[
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("LEFTPADDING", (0, 0), (0, -1), 0), ("RIGHTPADDING", (-1, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 1.1, f"#{INK}"), ("LINEBELOW", (0, 1), (-1, -1), 0.5, f"#{RULE}")]))
    ends = [[text(k, 10, color=SOFT), text(v, 10, align=TA_RIGHT)] for k, v in sheet["totals"]] + [[text(sheet["total"][0], 13, True), text(sheet["total"][1], 13, True, align=TA_RIGHT)]]
    last = [Spacer(0, 10), Table(ends, _ends(sheet), hAlign="RIGHT", style=[*bare, ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LINEABOVE", (0, -1), (-1, -1), 1.1, f"#{INK}"), ("TOPPADDING", (0, -1), (-1, -1), 6)]), Spacer(0, 16)]
    last += [text(sheet["words"], 10.5, after=8)] if sheet["words"] else []
    story += [KeepTogether([*last, *(text(n, 10, color=SOFT, after=4) for n in sheet["notes"])])]

    def build(pages: int) -> int:
        def foot(canvas, doc):
            if pages > 1:
                canvas.setFont(plain, 9)
                canvas.setFillColor(f"#{SOFT}")
                canvas.drawRightString(A4[0] - 50, 28, sheet["page"].format(n=doc.page, all=pages))
        doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=44, rightMargin=44, topMargin=44, bottomMargin=48, title=sheet["title"], author=sheet["seller"][1], creator="Klade")
        doc.build(list(story), onFirstPage=foot, onLaterPages=foot)
        return doc.page
    if (pages := build(0)) > 1:
        build(pages)


def _edge(cell, **sides):
    pr = cell._tc.get_or_add_tcPr()
    box = pr.find(qn("w:tcBorders"))
    if box is None:
        pr.append(box := OxmlElement("w:tcBorders"))
    for side in ("top", "bottom"):
        if side in sides:
            e = OxmlElement(f"w:{side}")
            for k, v in (("val", "single"), ("sz", str(sides[side][0])), ("space", "0"), ("color", sides[side][1])):
                e.set(qn(f"w:{k}"), v)
            box.append(e)


def _zero(parent, side: str, wide: int = 0):
    e = OxmlElement(f"w:{side}")
    e.set(qn("w:w"), str(wide))
    e.set(qn("w:type"), "dxa")
    parent.append(e)


def _word(sheet: dict, out: Path):
    doc = Docx()
    s = doc.sections[0]
    s.page_width, s.page_height, s.left_margin, s.right_margin, s.top_margin, s.bottom_margin = Pt(595.3), Pt(841.9), Pt(50), Pt(50), Pt(50), Pt(54)
    st = doc.styles["Normal"]
    st.font.name, st.font.size, st.font.color.rgb = "Calibri", Pt(10), RGBColor.from_string(INK)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    st.paragraph_format.space_after, st.paragraph_format.space_before, st.paragraph_format.line_spacing = Pt(0), Pt(0), 1.1
    doc.core_properties.title, doc.core_properties.author = sheet["title"], sheet["seller"][1]
    if (zoom := doc.settings.element.find(qn("w:zoom"))) is not None:
        zoom.set(qn("w:percent"), "100")

    def put(where, words, size=10, strong=False, color=INK, right=False, first=True, after=0):
        p = where.paragraphs[0] if first else where.add_paragraph()
        r = p.add_run(words)
        r.font.size, r.bold, r.font.color.rgb = Pt(size), strong, RGBColor.from_string(color)
        p.paragraph_format.space_after = Pt(after)
        if right:
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        return p

    def grid(rows, wide, align=None):
        t = doc.add_table(rows, len(wide))
        t.autofit = False
        t.alignment = align or WD_TABLE_ALIGNMENT.LEFT
        margins = OxmlElement("w:tblCellMar")
        for side in ("left", "right"):
            _zero(margins, side)
        look = t._tbl.tblPr.find(qn("w:tblLook"))
        look.addprevious(margins) if look is not None else t._tbl.tblPr.append(margins)
        for c, w in enumerate(wide):
            t.columns[c].width = Pt(w)
        cells = [list(r.cells) for r in t.rows]                 # asked for once, python-docx looks through the whole table each time
        for r in cells:
            for cell, w in zip(r, wide):
                cell.width = Pt(w)
        return t, cells

    def gap(size):
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing = Pt(size)
    room = 495.3
    _, [top] = grid(1, [room - 200, 104, 96])
    put(top[0], sheet["title"], 21, True)
    for i, (k, v) in enumerate(sheet["facts"]):
        put(top[1], k, color=SOFT, first=not i, after=2)
        put(top[2], v, strong=True, right=True, first=not i, after=2)
    gap(20)
    _, [two] = grid(1, [(room - 24) / 2, 24, (room - 24) / 2])
    for c, (head, name, lines) in ((0, sheet["seller"]), (2, sheet["buyer"])):
        put(two[c], head, 9.5, color=SOFT, after=2)
        put(two[c], name, 11.5, True, first=False, after=2)
        for x in lines:
            put(two[c], x, first=False)
    gap(20)
    wide = _wide(sheet, room)
    rows = [sheet["heads"], *(sheet["rows"] or [[""] * len(wide)])]
    t, places = grid(len(rows), wide)
    for r, (words, row) in enumerate(zip(rows, t.rows)):
        for c, x in enumerate(words):
            p = put(places[r][c], x, strong=not r, right=c > 1, after=4)
            p.paragraph_format.space_before = Pt(4)
            _edge(places[r][c], bottom=(9, INK) if not r else (4, RULE))
            if c:
                places[r][c]._tc.get_or_add_tcPr().append(gaps := OxmlElement("w:tcMar"))
                _zero(gaps, "left", 100)
        pr = row._tr.get_or_add_trPr()
        pr.append(OxmlElement("w:cantSplit"))
        if not r:
            pr.append(OxmlElement("w:tblHeader"))
    gap(10)
    _, ends = grid(len(sheet["totals"]) + 1, _ends(sheet), WD_TABLE_ALIGNMENT.RIGHT)
    for r, (k, v) in enumerate([*sheet["totals"], sheet["total"]]):
        last = r == len(sheet["totals"])
        for c, x in enumerate((k, v)):
            p = put(ends[r][c], x, 13 if last else 10, last, INK if last or c else SOFT, bool(c), after=3)
            p.paragraph_format.space_before, p.paragraph_format.keep_with_next = Pt(5 if last else 2), True
            if last:
                _edge(ends[r][c], top=(9, INK))
    gap(14)
    for x, color in [(sheet["words"], INK), *((n, SOFT) for n in sheet["notes"])]:
        if x:
            p = doc.add_paragraph()
            r = p.add_run(x)
            r.font.color.rgb = RGBColor.from_string(color)
            p.paragraph_format.space_after = Pt(6)
    doc.save(str(out))


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def _party(d=None) -> dict:
    return {**{k: "" for k in PARTY}, "country": "LV", **{k: str(v) for k, v in (d or {}).items() if k in PARTY}}


def _row(rate: str = "21") -> dict:
    return {"name": "", "unit": "gab", "count": "1", "price": "", "rate": rate}


def _row_of(r: dict) -> dict:
    """A row that was kept, with a usual value for everything that is not possible."""
    return {"name": line(r.get("name"), 300), "unit": r.get("unit") if r.get("unit") in UNITS else "gab", "count": number(r.get("count")) or "1", "price": number(r.get("price")), "rate": r.get("rate") if r.get("rate") in RATES else "21"}


def read(desk: Desk) -> dict:
    d, today = _kept(), datetime.date.today()
    lang = d.get("lang") if d.get("lang") in SAY else "lv"
    return {"kind": "invoice", "lang": lang, "number": _after(d.get("last", "")), "date": today.isoformat(), "due": (today + datetime.timedelta(days=min(3650, max(0, d.get("days", 14))))).isoformat(), "served": today.isoformat(),
            "seller": _party(d.get("seller")), "buyer": _party(), "rows": [_row()], "why": "AE", "reason": "", "note": d.get("note", SAY[lang]["note"]), "ref": ""}


def build(desk: Desk, state: dict) -> Made:
    n, sheet, missing, doubts = desk.cache.get("n", 0), _sheet(state), _missing(state), _doubts(state)
    name = file_name(f"{SAY[state['lang']][state['kind']]} {state['number']}".strip(), "Invoice")
    pdf, word, extra = desk.folder / f"bill{n}.pdf", desk.folder / f"bill{n}.docx", {}
    _pdf(sheet, pdf)
    _word(sheet, word)
    extra["word"] = word, f"{name}.docx"
    if not missing:
        _remember(state)
    if not missing and address(state["seller"])[0] and address(state["buyer"])[0]:
        write_xml(state, sums(state), SAY[state["lang"]], xml := desk.folder / f"bill{n}.xml")
        extra["xml"] = xml, f"{name}.xml"
    kept, s = _kept(), sums(state)
    goods = {}
    for b in kept.get("buyers", []):
        for r in b["rows"]:
            if r["name"]:
                goods.setdefault(r["name"], r)
    view = {**state, "missing": missing, "doubts": doubts, "taxed": _taxed(state), "lines": [str(x) for x in s["lines"]], "total": str(s["total"]), "buyers": [b["party"]["name"] for b in kept.get("buyers", [])], "goods": list(goods)[:300],
            "units": [[k, v[state["lang"]]] for k, v in UNITS.items()], "usual": SAY[state["lang"]][state["why"] if _taxed(state) else "O"], "title": sheet["title"], "blank": not state["buyer"]["name"] and not any(r["name"] or r["price"] for r in state["rows"])}
    return Made(view, pdf, f"{name}.pdf", "pdf", pdf=pdf, extra=extra)


def _clean(field: str, text: str) -> str:
    text = line(text, 200)
    if field in ("vat", "iban", "bic", "country"):
        return re.sub(r"[\s-]", "", text).upper()
    return re.sub(r"\s", "", text) if field == "reg" else text


def _iso(text: str) -> str:
    try:
        return datetime.date.fromisoformat(text.strip()).isoformat()
    except ValueError:
        raise UserError("This is not a date.")


def act(desk: Desk, state: dict, a: dict) -> dict:
    field, text, n, rows = a.get("field", ""), str(a.get("text", "")), a.get("n"), [dict(r) for r in state["rows"]]
    if a["do"] == "set" and field in ("number", "ref", "note", "reason"):
        return {**state, field: line(text, 500)}
    if a["do"] == "set" and field in ("date", "due", "served"):
        day = _iso(text) if text.strip() or field == "date" else ""
        if field == "date" and state["due"]:                    # the days to pay stay the same
            move = datetime.date.fromisoformat(day) - datetime.date.fromisoformat(state["date"])
            return {**state, "date": day, "due": (datetime.date.fromisoformat(state["due"]) + move).isoformat(), "served": day if state["served"] == state["date"] else state["served"]}
        return {**state, field: day}
    if a["do"] == "set" and (field, text) in [("kind", "invoice"), ("kind", "advance"), *(("lang", x) for x in SAY), *(("why", x) for x in WHY)]:
        more = {"note": SAY[text]["note"]} if field == "lang" and state["note"] == SAY[state["lang"]]["note"] else {}
        return {**state, **more, field: text}
    if a["do"] in ("seller", "buyer") and field in PARTY:
        party = {**state[a["do"]], field: _clean(field, text)}
        if field == "iban" and (known := BANKS.get(party["iban"][4:8])):
            party["bank"], party["bic"] = known
        if field == "country" and not re.fullmatch(r"[A-Z]{2}", party["country"]):
            raise UserError("Write the country with two letters, for example LV.")
        return {**state, a["do"]: party}
    if a["do"] == "pick" and (b := next((b for b in _kept().get("buyers", []) if b["party"]["name"] == a.get("key")), None)):
        empty = not any(r["name"] or r["price"] for r in rows)
        return {**state, "buyer": _party(b["party"]), "rows": [{**_row(), **r} for r in b["rows"]] if empty else rows}
    if a["do"] == "forget" and a.get("key"):
        d = _kept()
        _keep({**d, "buyers": [b for b in d.get("buyers", []) if b["party"]["name"] != a["key"]]})
        return {**state, "buyer": _party()} if state["buyer"]["name"] == a["key"] else {**state}
    if a["do"] == "add" and len(rows) < MOST_ROWS:
        return {**state, "rows": [*rows, _row(rows[-1]["rate"] if rows else "21")]}
    if isinstance(n, int) and 0 <= n < len(rows):
        if a["do"] == "drop":
            return {**state, "rows": rows[:n] + rows[n + 1:] or [_row()]}
        if a["do"] == "row" and field in ("count", "price"):
            if text.strip() and not (value := number(text)):
                raise UserError("This is not a number.")
            if field == "price" and text.strip() and Decimal(value) < 0:
                raise UserError("A price cannot be below zero. Write a minus in front of the quantity instead.")
            rows[n][field] = value if text.strip() else ""
            return {**state, "rows": rows}
        if a["do"] == "row" and (field == "unit" and text in UNITS or field == "rate" and text in RATES or field == "name"):
            rows[n][field] = line(text, 300) if field == "name" else text
            if field == "name" and not rows[n]["price"]:        # sold before
                old = next((r for b in _kept().get("buyers", []) for r in b["rows"] if r["name"] == rows[n]["name"]), None)
                rows[n].update({k: old[k] for k in ("unit", "price", "rate")} if old else {})
            return {**state, "rows": rows}
    raise UserError("This is not possible here.")

# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    kept = [b["party"]["name"] for b in _kept().get("buyers", [])]

    def party(state, a):
        if a.get("who") not in ("buyer", "seller") or a.get("field") not in PARTY:
            raise UserError("This is not possible here.")
        value = line(a.get("value"), 200)
        if a["who"] == "buyer" and a["field"] == "name" and (hits := found(kept, value, strict=True)) and len(hits) == 1:
            return act(desk, state, {"do": "pick", "key": kept[hits[0]]}), f"Buyer: {kept[hits[0]]}"
        return act(desk, state, {"do": a["who"], "field": a["field"], "text": value}), f"{'Buyer' if a['who'] == 'buyer' else 'Seller'}: {value}"

    def put(state, a, i):
        for f in ("name", "count", "price", "unit", "rate"):
            value = line(a.get(f), 300).rstrip("%").strip() if f == "rate" else line(a.get(f), 300)
            if value:
                state = act(desk, state, {"do": "row", "n": i, "field": f, "text": value})
        return state

    def fresh(state, a):
        empty = [i for i, r in enumerate(state["rows"]) if not r["name"] and not r["price"]]
        if not empty:
            state = act(desk, state, {"do": "add"})
        i = empty[0] if empty else len(state["rows"]) - 1
        if not line(a.get("name")):
            raise UserError("Say what was sold.")
        return put(state, a, i), f"Added: {line(a['name'], 80)}"

    def change(state, a):
        hits = rows_of(told, a)
        for i in hits:
            state = put(state, {k: v for k, v in a.items() if k != "rows"}, i)
        return state, f"Changed: {', '.join(line(state['rows'][i]['name'], 40) or str(i + 1) for i in hits[:3])}"

    def drop(state, a):
        hits = rows_of(told, a)
        for i in reversed(hits):
            state = act(desk, state, {"do": "drop", "n": i})
        return state, f"Taken out: {named(told, hits)}"

    def put_in(state, a):
        field, value = a.get("field"), line(a.get("value"), 500)
        if field == "days":
            if not re.fullmatch(r"\d{1,4}", value):
                raise UserError("This is not a number.")
            field, value = "due", (datetime.date.fromisoformat(state["date"]) + datetime.timedelta(days=int(value))).isoformat()
        return act(desk, state, {"do": "set", "field": field, "text": value}), f"{SHORT.get(a.get('field'), 'Changed')}: {line(a.get('value'), 80) or '–'}"
    row = {"name": WORD, "count": WORD, "unit": {"enum": ["", *UNITS]}, "price": WORD, "rate": {"enum": ["", *RATES]}}
    dates = f"DATE {_day(state['date'])}, DUE {_day(state['due'])}, NUMBER {state['number'] or '-'}, BUYER {state['buyer']['name'] or '-'}"
    told = Talk("An invoice the user writes. The list are its rows. Prices are without VAT.", [f"{r['name'] or '(empty)'} | {r['count']} {r['unit']} | {r['price'] or '?'} | VAT {r['rate']}%" for r in state["rows"]],
                [Do("add", "adds a row for something that was sold. rate is the VAT in percent", row, fresh, '"name":"Consulting","count":"3","unit":"st","price":"50","rate":""'), Do("change", "changes rows. What stays the same is left empty", {"rows": WORD, **row}, change, '"rows":"1","name":"","count":"","unit":"","price":"60","rate":""'),
                 Do("drop", "takes rows out", {"rows": WORD}, drop, '"rows":"2"'), Do("party", "who buys or sells", {"who": {"enum": ["buyer", "seller"]}, "field": {"enum": list(PARTY)}, "value": WORD}, party, '"who":"buyer","field":"name","value":"..."'),
                 Do("set", 'the rest. "days" are the days to pay, dates like 31.12.2025, "lang" is en, lv or ru', {"field": {"enum": list(SHORT)}, "value": WORD}, put_in, '"field":"days","value":"14"')],
                f"{dates}\nUNITS " + ", ".join(f"{k} = {v['en']}" for k, v in UNITS.items()) + (f"\nKNOWN BUYERS {'; '.join(kept[:30])}" if kept else ""), file=False, key="rows")
    return told


SHORT = {"number": "Number", "date": "Date", "due": "Due", "days": "Days to pay", "served": "Delivered on", "ref": "Reference", "note": "Note", "lang": "Language"}
