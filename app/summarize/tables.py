"""Tables from the report. The model points to one by id and the app shows the original numbers: as a chart when the
table is one clean comparison, otherwise as the table itself."""
import re
from dataclasses import dataclass
from typing import Optional

from ..content import APPENDIX_RE, TABLE_RE, Document
from ..render.plan import Item

_NUMBER = re.compile(r"^[€$£]?\s?\d{1,3}(?:[ \u00a0\u202f.,]\d{3})*(?:[.,]\d+)?\s?%?$|^\d+(?:[.,]\d+)?\s?%?$")
_SIGNED = re.compile(r"^[+\u2212\u2013-]\s?\d")
_PERIOD = re.compile(r"\b(?:19|20)\d\d\b|^Q[1-4]\b|^[1-4]\.?\s?(?:ceturksnis|cet\.|квартал|quartal)", re.I)
_MONTH = re.compile(r"^(?:jan|feb|mar|apr|ma[iyj]|jun|j[uū]n|jul|j[uū]l|aug|sep|o[ck]t|nov|de[cz]|янв|фев|мар|апр|ма[йя]|июн|июл|авг|сен|окт|ноя|дек)", re.I)
_MONEY = re.compile(r"[\s,(]+((?:tūkst\. ?|milj\. ?|T)?(?:EUR|USD|GBP|PLN|SEK|€|\$|£))\)?$")
TOTAL_RE = re.compile(r"^(?:grand )?total\b|^sum\b|^all\b|^kop[āa]\b|^pavisam|^summa|^итого|^всего|^gesamt|^insgesamt|^summe", re.I)


@dataclass
class ReportTable:
    id: str
    rows: list
    caption: str
    context: str
    page: Optional[int]
    pos: int                 # index in doc.blocks
    appendix: bool = False

    @property
    def name(self) -> str:
        return TABLE_RE.sub("", self.caption).strip(" .:–-") or self.caption

    @property
    def big(self) -> bool:
        """Too wide to stand beside text."""
        n = max(map(len, self.rows))
        return n > 4 or sum(max(len(r[c]) for r in self.rows if c < len(r)) * 6 + 14 for c in range(n)) > 440


_AMOUNT = re.compile(r"(?<![\d.,])(?:\d{1,3}(?:[ \u00a0\u202f.,]\d{3})+|\d+)(?:[.,]\d+)?(?!\d)")


def amounts(text: str) -> set:
    """The digits of every number that hardly stands in two places by chance. "1 234 500" is one number, not three."""
    found = (re.sub(r"\D", "", m[0]) for m in _AMOUNT.finditer(text) if not re.fullmatch(r"(?:19|20)\d\d", m[0]))
    return {n for n in found if len(n) >= 3 and n.strip("0") not in ("", "1", "5")}


def _value(cell: str, number) -> Optional[float]:
    return number(cell) if _NUMBER.match(cell.strip()) else None


def as_chart(rows: list, number) -> Optional[dict]:
    """The chart a table can become without losing its meaning, or None."""
    if len(rows) < 3 or any(len(r) != len(rows[0]) for r in rows):
        return None
    head, body = rows[0], [r for r in rows[1:] if not TOTAL_RE.match(r[0].strip())]
    if len(body) == 2 and body[0][1:] == body[1][1:]:
        return None                                     # "Book value" below a single row only repeats it
    cols = [c for c in range(1, len(head)) if not any(_SIGNED.match(r[c].strip()) for r in body)]
    extra = len(head) - 1 - len(cols)
    cols = [c for c in cols if all(_value(r[c], number) is not None for r in body)]
    if not cols or len(cols) + extra < len(head) - 1 or not 2 <= len(body) <= 14 or len({r[0] for r in body}) < len(body):
        return None                                     # a column of words or gaps would get lost
    periods = all(_PERIOD.search(head[c]) for c in cols)
    if len(cols) > 1 and not periods:
        return None                                     # columns that measure different things
    values = [[_value(r[c], number) for r in body] for c in cols]
    flat = [abs(v) for s in values for v in s]
    if not any(flat) or max(flat) > 80 * min(v for v in flat if v):
        return None                                     # small bars would vanish, or the rows have different units
    units = {tuple(re.sub(r"[\d.,\s]", "", r[c]) for c in cols) for r in body}
    if len(units) > 1 or sum("," in r[0] for r in body) >= 2:       # "Income, million euros" above "Electricity, MWh"
        return None
    cats, percent = [r[0] for r in body], all("%" in r[c] for r in body for c in cols)
    in_time = len(body) >= 5 and all(_PERIOD.search(c) or _MONTH.match(c) for c in cats)
    names = [" ".join(head[c].split()) for c in cols]
    units = {m[1] if (m := _MONEY.search(n)) else "" for n in names}
    unit = units.pop() if len(units) == 1 else ""
    whole = percent and len(cols) == 1 and 99 <= sum(values[0]) <= 101 and len(body) <= 6
    gaps = any(re.search(r"\d[ \u00a0\u202f]\d{3}(?!\d)", r[c]) for r in body for c in cols)
    return {**({"gaps": True} if gaps else {}), "type": "line" if in_time else "pie" if whole else "bar", "title": "", "unit": "%" if percent else unit,
            "categories": cats, "series": [{"name": _MONEY.sub("", n) if unit else n, "values": v} for n, v in zip(names, values)]}


def _readable(rows: list) -> bool:
    return 2 <= len(rows) <= 10 and 2 <= max(map(len, rows)) <= 5 and all(len(c) <= 60 for r in rows for c in r)


def collect(doc: Document, number, limit: int = 30) -> list:
    out, heading, appendix = [], "", False
    for i, b in enumerate(doc.blocks):
        if b.kind == "heading" and not TABLE_RE.match(b.text):
            heading, appendix = b.text, bool(APPENDIX_RE.match(b.text)) or appendix and b.level > 1
        if b.kind != "table" or b.chart or b.role == "rows" or not (_readable(b.rows) or as_chart(b.rows, number)):
            continue
        near = [doc.blocks[j] for j in (i - 1, i + 1) if 0 <= j < len(doc.blocks)]
        caption = b.caption or next((x.text for x in near if x.text and len(x.text) <= 200 and TABLE_RE.match(x.text)), "")
        out.append(ReportTable(f"t{len(out) + 1}", b.rows, caption, heading, b.page, i, appendix))
        if len(out) == limit:
            break
    return out


def as_text(tables: list) -> str:
    def line(t):
        name = t.caption[:110] or f"Table in {t.context[:60]}: " + ", ".join(r[0] for r in t.rows[1:5] if r[0])[:70]
        return f"{t.id} [{'p.' + str(t.page) if t.page else '-'}] {name}"
    return "\n".join(map(line, tables)) or "(none)"


def item(t: ReportTable, number) -> Item:
    chart = as_chart(t.rows, number)
    if chart:
        name = t.name if t.caption else ""
        return Item("chart", chart={**chart, "label": name})
    return Item("table", rows=t.rows, text=t.name if t.caption else "")
