"""Map -> verify -> reduce summarisation. The model never gets to write free text into a slide:
slide bullets are verified points selected by id."""
import re
from dataclasses import dataclass, replace
from typing import Callable, Optional

from .. import config, spelling
from ..content import CAPTION_RE, TABLE_RE, Document
from ..llm.base import LLM, LLMError
from ..models import JobOptions
from ..render.numbers import headline_number
from ..render.plan import Item, Plan, Section
from ..util import UserError, clean_text
from . import pictures as pics
from . import finance, prompts, tables, tidy, wording
from .chunking import build_chunks
from .verify import SourceIndex, check_figure, check_point, number_variants, numbers_in, tokens


class Cancelled(Exception):
    pass


@dataclass
class Point:
    id: str
    text: str
    quote: str
    page: Optional[int]
    topic: str
    heading: str = ""              # the report's heading above the quote
    at: int = -1                   # and the block the quote is in


@dataclass
class Figure:
    id: str
    label: str
    category: str
    value: str
    unit: str
    quote: str
    page: Optional[int]


def parse_number(s: str) -> Optional[float]:
    t = re.sub(r"[^\d,.\-]", "", str(s).replace("−", "-"))
    if not re.search(r"\d", t):
        return None
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        parts = t.split(",")
        t = t.replace(",", "") if len(parts) > 1 and len(parts[-1]) == 3 else t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def _s(v) -> str:
    """One clean line of what a model wrote."""
    return " ".join(clean_text(str(v)).split()) if v is not None else ""


def _title(v) -> str:
    """Titles without a full stop or the debris of a model that did not find the end."""
    first = next((line for line in str(v or "").splitlines() if line.strip()), "")
    text = re.sub(r"[\s{}\[\]<>|\"`*#,;:]+$", "", _s(first)).lstrip("#*- ")
    text = _no_dot(text)
    return text if len(text) <= 110 else text[:110].rsplit(" ", 1)[0] + "…"


def _int(v) -> Optional[int]:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _fmt_points(points) -> str:
    return "\n".join(f"{p.id} [{'p.' + str(p.page) if p.page else '-'} · {p.topic or '-'}] {p.text}" for p in points)


def _fmt_figs(figs) -> str:
    return "\n".join(f"{f.id} {f.label} | {f.category or '-'} | {f.value}{(' ' + f.unit) if f.unit else ''}"
                     for f in figs) or "(none)"


_FILLER = {"million", "billion", "thousand", "euros", "from", "with", "about", "after", "during", "this", "that", "were", "have"}


def _telling(number: str) -> bool:
    """A number that hardly stands in two different facts by chance."""
    digits = re.sub(r"\D", "", number)
    return len(digits) >= 3 and not re.fullmatch(r"(?:19|20)\d\d", number) or bool(re.search(r"\d[.,]\d", number))


def _same_fact(a: str, b: str) -> bool:
    x, y = set(tokens(a)), set(tokens(b))
    numbers = [{t for t in s if t[0].isdigit()} for s in (x, y)]
    alike = len(x & y) / max(1, min(len(x), len(y)))
    if any(_telling(t) for t in numbers[0] & numbers[1]):       # both about "9,420 megawatt hours"
        p, q = ({t[:5] for t in s if len(t) > 3 and not t[0].isdigit() and t not in _FILLER} for s in (x, y))
        both = {w for w in p if any(w.startswith(v) or v.startswith(w) for v in q)}      # "year" and "yearly"
        if len(both) >= 0.6 * max(3, min(len(p), len(q))):
            return True
    return alike >= 0.85 and numbers[0] == numbers[1] or len(numbers[0]) >= 2 and numbers[0] == numbers[1] and alike >= 0.6


def _unit_after(value: str, quote: str) -> str:
    """'31.7 million euros' for a value of 31.7: models often leave the unit out."""
    digits = re.search(r"\d[\d.,\u00a0\u202f]*", value)
    at = quote.find(digits[0]) if digits else -1
    if at < 0 or re.search(r"[%€$£]|[^\W\d_]", value):
        return ""
    found = headline_number(quote[max(0, at - 1):at + len(digits[0]) + 40])
    if not found or digits[0] not in found[2]:
        return ""
    sign = re.sub(r"[\d.,\s]", "", found[2])
    return " ".join(x for x in (sign, found[3]) if x)[:20]


def _title_of(caption: str) -> str:
    """'Figure 4. Ground floor. Smaller rooms are not shown' -> 'Ground floor'"""
    text = CAPTION_RE.sub("", caption).strip(" .:–-") or caption
    first = re.split(r"(?<=[^\W\d]{3})\.\s+(?=[^\W\d_])", text)[0]
    return (first if len(first) >= 12 else text)[:100]


_SHORT = {"etc", "inc", "ltd", "corp", "approx", "est", "tūkst", "milj", "mlrd", "gab", "nr", "lpp", "utt", "u.c", "тыс", "млн", "млрд", "руб", "др", "usw", "mio", "mrd"}


def _no_dot(text: str) -> str:
    """Statements on slides end without a full stop, unless it belongs to an abbreviation or there are two sentences."""
    m = re.search(r"([^\W\d_]{3,}|\b(?:in|up|it|on|us|so|go|out|is|be|we|he|by|at|to|of)|\d\d|\d[.,]\d|%|\))\.$", text)
    return text[:-1] if m and m[1].lower() not in _SHORT and not re.search(r"[.!?]\s", text[:-1]) else text


def _evidence(label, value, quote, points) -> str:
    """The sentence of a verified statement that names the metric and the value. Models quote figures too briefly."""
    if len(tokens(quote)) >= 5:
        return quote
    words, wanted = {t for t in tokens(label) if len(t) > 3}, number_variants(value)
    for p in points:
        found = number_variants(p.quote)
        if words & set(tokens(p.quote + " " + p.topic)) and wanted and all(any(v & f for f in found) for v in wanted):
            return p.quote
    return quote


_ADVICE = re.compile(r"recommend|suggest|propos|advice|ieteikum|ieteica|priekšlikum|рекоменд|предлож|рекомендац|пропози|empfehl|vorschl|recommand|recomend|sugeren", re.I)
_NO_UNIT = {"", "-", "none", "null", "n/a", "count", "number", "numbers", "unit", "units", "amount", "total"}


def _plain(heading: str) -> str:
    """'2.1 Results' -> 'Results'"""
    return re.sub(r"^\d{1,2}(?:\.\d{1,2})*(?:\.\s*|(?<=\.\d)\s+|(?<=\.\d\d)\s+)", "", heading)[:80]


_CODES = "USD|GBP|SEK|NOK|DKK|PLN|CHF|RUB|UAH|JPY|CNY|CZK|HUF|TRY|AUD|CAD|BYN|GEL|INR|KZT"
_RATE = re.compile(rf"(?:EUR\s?/\s?)?(?:{_CODES})(?:\s?/\s?EUR)?(?:\W+(?:rate|kurss?|курс|kurs))?|.*(?:exchange rate|valūtas kurs|maiņas kurs|курс валют|обменный курс|wechselkurs|taux de change|tipo de cambio).*", re.I)


def _period(value, quote) -> str:
    """The year a value belongs to: '48.2 million euros in 2025'."""
    number = re.search(r"\d[\d.,]*", value)
    if not number:
        return ""
    digits, year = re.escape(number[0].rstrip(".,")), r"\b((?:19|20)\d\d)\b"
    m = re.search(rf"(?<![\d.,]){digits}(?![\d]|[.,]\d)[^\d;]{{0,30}}{year}", quote) or re.search(rf"{year}\.?[^\d;]{{0,30}}(?<![\d.,]){digits}(?![\d]|[.,]\d)", quote)
    return m[1] if m else ""


def origin(doc: Document, at: Optional[int]) -> dict:
    """Sums of a spreadsheet are not in the file, Klade calculated them. The list of sources says so."""
    return {"file": "Calculated from the sheet"} if at is not None and doc.blocks[at].role in ("calculated", "view") else {}


def _source(text, x, more: dict) -> dict:
    return {"text": text, "quote": x.quote[:400], "page": x.page, **more}


def _table_source(t, doc) -> dict:
    return {"text": t.name or t.context, "quote": " | ".join(t.rows[0])[:400], "page": t.page, **origin(doc, t.pos)}


def _distinct(figs) -> list:
    """Figures whose names tell them apart. 'Revenue 48.2' above 'Revenue 42.9' would only puzzle people."""
    names = {}
    for f in figs:
        names.setdefault((f.label.lower(), f.category.lower()), {}).setdefault(f.value, f)
    return [f for same in names.values() if len(same) == 1 for f in same.values()]


def _tidy_figures(figs) -> list:
    """The same metric gets the same unit, and "Electricity" next to "Electricity use" with the same value goes."""
    known = {f.label.lower(): f.unit for f in figs if f.unit}
    figs = [replace(f, unit=f.unit or known.get(f.label.lower(), "")) for f in figs]

    def double(f):
        return any(g is not f and (g.category, g.value) == (f.category, f.value) and set(tokens(f.label)) < set(tokens(g.label)) for g in figs)
    return [f for f in figs if not double(f)]


def _without_gaps(figs) -> list:
    """Only the metrics that have a value for every period, when there are any."""
    cats = {f.category for f in figs if f.category}
    if len(cats) < 2:
        return figs
    full = {lab for lab in {f.label for f in figs} if {f.category for f in figs if f.label == lab} == cats}
    return [f for f in figs if f.label in full] if full else figs


def _chart_or_table(title, figs, ctype):
    """Chart when the figures form one clean series set, otherwise a table. Gaps stay gaps, never zeros."""
    figs = _tidy_figures(figs)
    whole = _without_gaps(figs) if ctype == "table" or len({f.category for f in figs}) == 2 else figs
    if len(whole) < len(figs):
        figs = whole
        if len({f.label for f in figs}) == 1:           # one metric over two periods says more as bars
            ctype = "bar"
    labels = list(dict.fromkeys(f.label for f in figs))
    if all(re.search(r"\b(?:19|20)\d\d\b", f.category) for f in figs) and len({re.sub(r"\d{4}", "", f.category) for f in figs}) == 1:
        figs = sorted(figs, key=lambda f: re.search(r"\b(?:19|20)\d\d\b", f.category)[0])      # years run from left to right
    periods = cats = list(dict.fromkeys(f.category for f in figs if f.category))
    units = list(dict.fromkeys(f.unit for f in figs))         # "" counts: 855,000 visitors are not "million euros"
    values, clash = {}, False
    for f in figs:
        key, v = (f.label, f.category if len(cats) >= 2 else ""), parse_number(f.value)
        clash |= key in values and values[key] != v
        values[key] = v
    if len(cats) >= 2:
        series = [{"name": lab, "values": [values.get((lab, c)) for c in cats]} for lab in labels]
    else:
        cats = labels
        series = [{"name": units[0] if units else title, "values": [values.get((c, "")) for c in cats]}]
    if not clash and len(units) <= 1 and ctype != "table" \
            and all(sum(v is not None for v in s["values"]) >= 2 for s in series):
        ctype = ctype if ctype in ("bar", "line", "pie") else "bar"
        if ctype == "pie" and (len(series) != 1 or any((v or 0) <= 0 for v in series[0]["values"])):
            ctype = "bar"
        return Item("chart", chart={"type": ctype, "title": title, "unit": units[0] if units else "",
                                    "categories": cats, "series": series})
    if not clash and len(periods) >= 2 and all(f.category for f in figs) and len(figs) > max(len(labels), len(periods)):     # labels down, periods across
        cell = {(f.label, f.category): f"{f.value} {f.unit if len(units) > 1 else ''}".strip() for f in figs}
        return Item("table", rows=[[units[0] if len(units) == 1 else ""] + cats] + [[lab] + [cell.get((lab, c), "") for c in cats] for lab in labels])
    # No header row: the app does not know the report's words for "metric" and "value".
    return Item("table", header=False, rows=[[" ".join(dict.fromkeys(x for x in (f.label, f.category) if x)), f"{f.value} {f.unit}".strip().replace(" %", "%")] for f in figs])


def _fallback_specs(points, per_slide=5):
    groups, order = {}, []
    for p in points:
        key = p.heading or p.topic or "Key points"
        if key not in groups:
            groups[key] = []; order.append(key)
        groups[key].append(p.id)
    specs = []
    for key in order:
        ids = groups[key]
        for i in range(0, len(ids), per_slide):
            specs.append({"title": key if i == 0 else key + " (cont.)", "type": "bullets",
                          "point_ids": ids[i:i + per_slide]})
    return specs


def _cut(text: str, most: int) -> str:
    return text if len(text) <= most else text[:most].rsplit("\n", 1)[0]


def _chars_per_token(doc: Document, llm: LLM) -> float:
    """Measured with the model's own tokenizer when it runs here: Latvian or Russian text needs far more
    tokens per character than English."""
    sample = "\n".join(b.text for b in doc.blocks if b.text)[:20_000]
    n = llm.count_tokens(sample) if sample else None
    return max(0.8, min(5.0, 0.95 * len(sample) / n)) if n else config.CHARS_PER_TOKEN


def sheet_slides(doc: Document, points: list, report_tables: list, most: int) -> list:
    """One slide for every view of a spreadsheet: [(name, facts, table)]. Facts that were calculated but not picked by the
    model step in when a chart would stand alone. New ones get an id and join the points."""
    spots, sheet, name = [], "", ""
    for i, b in enumerate(doc.blocks):
        if b.kind == "heading":
            sheet, name = (b.text, b.text) if b.level == 1 else (sheet, b.text)
            spots.append((_plain(name), sheet, i))
    ends = [i for _, _, i in spots[1:]] + [len(doc.blocks)]
    out = []
    for (name, sheet, start), end in zip(spots, ends):
        table = next((t for t in report_tables if start < t.pos < end), None)
        facts = [p for p in points if p.heading == name and start <= p.at < end]
        if table and not facts:
            for b in [b for b in doc.blocks[start:end] if b.role == "calculated"][:2]:
                points.append(Point(f"p{len(points) + 1}", b.text, b.text, None, "", name, doc.blocks.index(b)))
                facts.append(points[-1])
        if facts:
            out.append((name, facts[:4 if table else 6], table, sheet))
    turn = {}                                            # more views than slides: each sheet gets its first ones in turn
    order = []
    for i, (_, _, _, sheet) in enumerate(out):
        turn[sheet] = turn.get(sheet, -1) + 1
        order.append((turn[sheet], i))
    chosen = sorted(i for _, i in sorted(order)[:most])
    return [out[i][:3] for i in chosen]


def summarize(doc: Document, llm: LLM, opts: JobOptions,
              progress: Callable[[str, float, str], None],
              cancelled: Callable[[], bool]) -> tuple:
    warnings = []
    index = SourceIndex(doc)
    chunk_tokens = 10_000 if llm.context_tokens >= 100_000 else \
        max(1500, min(10_000, llm.context_tokens - llm.max_output_tokens - 1500))
    chunks = build_chunks(doc, chunk_tokens, _chars_per_token(doc, llm))
    if not chunks:
        raise UserError("The document has no readable text.")
    # About twice as many statements as the slides need. In a long report that is few per part, which saves minutes.
    wanted = 8 * (opts.slides or 12)
    k, kf = max(6, min(20, round(wanted / len(chunks)))), max(4, min(10, round(40 / len(chunks))))
    own = "" if opts.language.strip() else wording.language(doc)       # the language of the report, when it is sure
    words = wording.Vocabulary(doc, own)
    lang = (f"Write point text in {opts.language.strip()}. Keep quotes in the original language.\n"
            if opts.language.strip() else f"The report is in {own}. Write every point text in {own}, never in English.\n" if own else "Write in the same language as the excerpt.\n")
    whole = doc.plain_text()
    into = spelling.NAMES.get(opts.language.strip().lower(), "")       # translated on the way
    source = spelling.language(whole[:60_000]) if into else ""
    own_words = {w.lower() for w in re.findall(r"[^\W\d_]+", whole)} if into or own else set()

    tongue = into or spelling.NAMES.get(own.lower(), "")

    def unfit(title: str) -> bool:
        """Another language, words that do not exist, or an example of ours."""
        return bool(wording.foreign(title, own) or words.strange(title) or wording.copied(title, whole) or tongue and spelling.unknown(title, tongue, own_words))

    def usual(text: str) -> str:
        found = spelling.terms(text, source, into)
        return "The usual words: " + "; ".join(f"{a} = {b}" for a, b in found) + ".\n" if found else ""
    if doc.kind == "sheet":
        lang += "The report is a spreadsheet. The sentences under a heading were calculated from all its rows. Quote them, they are exact.\n"

    if doc.files:
        lang += "The report was put together from several files. Say which company, year or project a statement is about when they could be mixed up.\n"

    llm.should_stop = cancelled

    def report(stage, frac, msg):
        """Progress line that also shows a local model writing, so a slow one does not look frozen."""
        progress(stage, frac, msg)
        llm.on_tokens = lambda n, rate: progress(stage, frac, f"{msg} ({n} tokens, {rate:.1f} per second)")

    points, figures, seen, removed = [], [], set(), []
    raw_points = raw_figs = repeated = 0
    for i, ch in enumerate(chunks):
        if cancelled():
            raise Cancelled()
        report("analysing", 0.05 + 0.65 * i / len(chunks), f"Reading part {i + 1} of {len(chunks)}")
        try:
            data = llm.complete_json(prompts.MAP_SYSTEM,
                                     prompts.MAP_USER.format(language=lang + usual(ch.text), k=k, kf=kf, text=ch.text),
                                     4096, prompts.map_schema(k, kf))
        except LLMError as e:
            if cancelled():
                raise Cancelled() from None
            if i == 0:
                raise
            warnings.append(f"Part {i + 1} was skipped: {e}")
            continue
        for raw in (data.get("points") or [])[:k]:
            if not isinstance(raw, dict):
                continue
            raw_points += 1
            text, quote = re.sub(r"^[•▪◦‣·*–-]\s+", "", _s(raw.get("text"))), _s(raw.get("quote"))
            key = tuple(tokens(text))
            if not key or key in seen or CAPTION_RE.match(text) or TABLE_RE.match(text) or wording.idle(text):
                repeated += 1
                continue
            made_up = own and spelling.unknown(text, spelling.NAMES.get(own.lower(), ""), own_words)
            if (wording.foreign(text, own) or made_up and " | " not in quote) and index.quote_found(quote) and len(quote.split()) <= 32:
                text = quote[:1].upper() + quote[1:]            # the report's own words instead of a translation
                key = tuple(tokens(text))
            if not check_point(index, text, quote, opts.strict_numbers):
                known = index.quote_found(quote)
                quote = index.row(text, quote) or index.support(text)
                if not quote:
                    removed.append({"text": text, "reason": "number" if known else "quote"})
                    continue
            seen.add(key)
            if any(_same_fact(text, p.text) for p in points):      # reports say important things twice
                repeated += 1
                continue
            page = index.locate_page(quote) or _int(raw.get("page"))
            points.append(Point("", text, quote, page, _s(raw.get("topic"))[:40]))
        for raw in (data.get("figures") or []) if doc.kind != "sheet" else []:       # its tables are charts already
            if not isinstance(raw, dict):
                continue
            raw_figs += 1
            label, category, value = _s(raw.get("label")), _s(raw.get("category")), _s(raw.get("value"))
            quote = _evidence(label, value, _s(raw.get("quote")), points)
            if category.lower() in ("", "-", "n/a", "none", "null", label.lower()):
                category = _period(value, quote)
            if not label or _RATE.fullmatch(label) or not check_figure(index, value, quote) \
                    or not index.numbers_known(label, category, _s(raw.get("unit"))):
                continue
            unit = "" if _s(raw.get("unit")).lower() in _NO_UNIT else _s(raw.get("unit"))[:20]
            unit = unit or _unit_after(value, quote) or ("%" if value.endswith("%") else "")
            if unit and value.lower().endswith(unit.lower()):
                value = value[:-len(unit)].strip()
            figures.append(Figure("", label[:60], category[:40], value, unit, quote,
                                  index.locate_page(quote) or _int(raw.get("page"))))

    if not points:
        raise UserError("No statement could be verified against the report. Try a stronger model, "
                        "or untick strict number checking.")
    if tongue and tongue != source and not cancelled():         # also in a report that is Latvian itself
        better = spelling.reworded([p.text for p in points], own or opts.language.strip(), llm, own_words)
        for p in points:
            p.text = better.get(p.text, p.text)
    blocks = {}

    def block_of(quote):
        if quote not in blocks:
            blocks[quote] = index.locate_block(quote)
        return blocks[quote]

    def heading_above(at):
        return next((b.text for b in reversed(doc.blocks[:at or 0]) if b.kind == "heading" and not TABLE_RE.match(b.text)), "")

    for n, p in enumerate(points, 1):
        p.id = f"p{n}"
        at = block_of(p.quote)
        heading = heading_above(at)
        said = doc.blocks[at].text if at is not None else ""
        if _ADVICE.search(heading) and said and len(said.split()) <= 32 and not _ADVICE.search(p.text):
            p.text = said                              # models turn "Raise the pay by 8%" into "The pay will rise by 8%"
        p.heading, p.at = _plain(heading), -1 if at is None else at
    points = wording.fewer_policies(points)
    statements = finance.of_all(doc) if opts.finance and doc.kind != "sheet" else []
    points = finance.beyond(points, statements, doc)
    for n, f in enumerate(figures, 1):
        f.id = f"f{n}"
    dropped = len(removed)
    if raw_points and dropped / raw_points > 0.3:
        warnings.append("Over 30% of the model's statements did not match the report. "
                        "A stronger model usually fixes this.")

    # ---- reduce -------------------------------------------------------------------------------
    report("planning", 0.72, "Designing the slides")
    budget = int(((llm.context_tokens if llm.context_tokens < 100_000 else 60_000)
                  - llm.max_output_tokens - 1200) * 3.2)
    fig_text = _fmt_figs(figures)
    fig_text = _cut(fig_text, budget // 4)
    pictures = pics.collect(doc) if opts.pictures else []
    report_tables = tables.collect(doc, parse_number)
    pic_text = "\n".join(_cut(t, budget // 6) for t in ((pics.as_text(pictures) if pictures else ""), (tables.as_text(report_tables) if report_tables else "")) if t) or "(none)"
    batches, cur, size = [], [], len(fig_text) + len(pic_text)
    for p in points:
        line = len(_fmt_points([p])) + 1
        if cur and size + line > budget:
            batches.append(cur); cur, size = [], 0
        cur.append(p); size += line
    batches.append(cur)

    target = opts.slides or max(3, min(14, round(len(points) / 3.2)))
    specs, deck_title, deck_sub, mood = [], "", "", ""
    audience = f"Audience: {opts.audience.strip()}. " if opts.audience.strip() else ""
    ready = sheet_slides(doc, points, report_tables, opts.slides or 14) if doc.kind == "sheet" else []
    if ready:
        batches, target = [], len(ready)
    try:
        if ready:                                       # a spreadsheet falls into slides by itself, the model finds the words
            listed = "\n\n".join(f"SLIDE {i} ({name})\n" + "\n".join(f"- {p.text}" for p in facts) for i, (name, facts, _) in enumerate(ready, 1))
            data = llm.complete_json(prompts.TITLE_SYSTEM, prompts.TITLE_USER.format(language=lang.replace("point text", "slide titles"), audience=audience, n=len(ready),
                                                                                     name=doc.title, slides=_cut(listed, budget)), 2000, prompts.title_schema(len(ready)))
            deck_title, deck_sub, mood = (_title(data.get(k)) for k in ("deck_title", "deck_subtitle", "mood"))
            titles = [_title(t) for t in data.get("titles") or []]
            specs = [{"type": "bullets", "point_ids": [p.id for p in facts], "title": t or name, "visual_id": table.id if table else "none"}
                     for (name, facts, table), t in zip(ready, [*titles, *[""] * len(ready)])]
        for bi, batch in enumerate(batches):
            if cancelled():
                raise Cancelled()
            part = f" This is part {bi + 1} of {len(batches)}; only part 1 needs deck_title." if len(batches) > 1 else ""
            n = max(1, min(round(target * len(batch) / len(points)), (len(batch) + 1) // 2))
            user = prompts.REDUCE_USER.format(
                language=lang.replace("point text", "slide titles"), n=n, count=len(batch),
                audience=audience,
                part=part, points=_fmt_points(batch), figures=fig_text if bi == 0 else "(none)",
                visuals=pic_text)
            schema = prompts.plan_schema(n, [p.id for p in batch], re.findall(r"^f\d+", fig_text, re.M) if bi == 0 else [],
                                         re.findall(r"^[it]\d+", pic_text, re.M), bi == 0)
            data = llm.complete_json(prompts.REDUCE_SYSTEM, user, 4096, schema)
            specs.extend(s for s in (data.get("slides") or []) if isinstance(s, dict))
            if bi == 0:
                deck_title, deck_sub, mood = (_title(data.get(k)) for k in ("deck_title", "deck_subtitle", "mood"))
            report("planning", 0.72 + 0.18 * (bi + 1) / len(batches), "Designing the slides")
    except LLMError as e:
        if cancelled():
            raise Cancelled() from None
        warnings.append(f"Slide planning failed ({e}); slides were grouped by topic instead.")
        specs = [{"type": "bullets", "point_ids": [p.id for p in facts], "title": name, "visual_id": table.id if table else "none"} for name, facts, table in ready]
    if not specs:
        specs = _fallback_specs(points)
    if llm.cut_replies:
        warnings.append("The model hit its output limit, so some statements may be missing. "
                        "A larger context size in Settings helps.")

    # ---- assemble (only verified material can reach a slide) ---------------------------------
    by_p, by_f, by_i = ({x.id: x for x in xs} for xs in (points, figures, [*pictures, *report_tables]))
    used, shown, sections, spots, members = set(), set(), [], [], []      # spots and members: blocks and facts of each section

    def ids(spec, key, known):
        raw = spec.get(key) or []
        return [known[x] for x in dict.fromkeys(str(v).strip().lower() for v in (raw if isinstance(raw, list) else [raw]))
                if x in known]

    def safe_title(title, evidence, topic):
        """Titles are the only free text the model writes on a slide, so their numbers are checked too, and in a Latvian or
        Russian report also whether their words exist in it."""
        for t in (title, topic):
            if t and unfit(t):
                continue
            years = re.compile(r"\b(?:19|20)\d\d\b")            # a table cell carries no year, so a year only has to be in the report
            if t and numbers_in(years.sub("", t), evidence) and index.numbers_known(*years.findall(t)):
                return t
        return next((p.heading for p in d.points if p.heading), "") or "Key points"

    def picture_item(p):
        shown.add(p.id)
        if isinstance(p, tables.ReportTable):
            return tables.item(p, parse_number)
        return Item("image", p.caption, image=p.data, image_ext=p.ext)

    places, at = {}, ""                                 # word -> headings it stands under
    for b in doc.blocks:
        at = b.text if b.kind == "heading" else at
        for t in tokens(b.text or ""):
            places.setdefault(t[:5], set()).add(at)
    many = max(2, 0.15 * sum(b.kind == "heading" for b in doc.blocks))

    def related(visual, sel_p) -> bool:
        """Small models pair a table about pumps with facts about seals. A visual has to come from the same section,
        show a number of the facts, or carry a word of them in its caption. A word that stands all over the report,
        like "average", is not enough unless it is half of the caption."""
        if _plain(heading_above(visual.pos)) in {p.heading for p in sel_p}:
            return True
        facts = " ".join(p.text for p in sel_p)
        if isinstance(visual, tables.ReportTable):
            same = tables.amounts(facts) & {n for r in visual.rows for c in r[1:] for n in tables.amounts(c)}
            return len(same) >= 2 or any(len(n) >= 4 for n in same)              # one "120" stands in many tables
        words = [{t[:5] for t in tokens(x) if len(t) > 4 and not t[0].isdigit()} for x in (CAPTION_RE.sub("", visual.caption), facts)]
        both = words[0] & words[1]
        return any(len(places.get(w, ())) <= many for w in both) or len(both) >= 0.5 * max(1, len(words[0]))

    big_tables = max(1, target // 5)                    # they need a slide of their own
    drafts = []
    for spec in specs:
        listed = ids(spec, "point_ids", by_p)
        sel_p = [p for p in listed if p.id not in used]
        sel_f, kind = _distinct(ids(spec, "figure_ids", by_f)), spec.get("type")
        if kind not in ("chart", "table") or len(sel_f) < 2:
            kind, sel_f = "bullets", []
        parts = [f for f in sel_f if f.category or not tables.TOTAL_RE.match(f.label)]
        if len(parts) >= 2:                             # a total beside its parts makes them look small
            sel_f = parts
        said = " ".join(p.text for p in sel_p)
        if kind == "table" and sel_p and all(numbers_in(f.value, [said]) for f in sel_f):
            kind, sel_f = "bullets", []                 # nothing in it that the statements do not say
        ctype = _s(spec.get("chart_type"))
        if sel_f and not sel_p and tidy.attach(drafts, listed, sel_f, kind, ctype):
            continue                                    # it repeats a slide that is there already
        wanted = ids(spec, "visual_id", by_i) + ids(spec, "picture_id", by_i)
        picture = next((p for p in wanted if p.id not in shown and related(p, sel_p)), None) if sel_p and not sel_f else None
        if isinstance(picture, tables.ReportTable) and picture.big and not tables.as_chart(picture.rows, parse_number):
            big_tables -= 1
            picture = picture if big_tables >= 0 else None
        if picture:
            shown.add(picture.id)
        if sel_p or sel_f:
            used.update(p.id for p in sel_p)
            drafts.append(tidy.Draft(_title(spec.get("title")), kind, sel_p, sel_f, ctype, picture))
    if len(points) <= 4 * target and not ready:         # in a long report the choice of the model counts
        tidy.add_leftovers(drafts, points, target, everything=len(points) <= 3 * target)
    tidy.once(drafts)
    if not ready:
        tidy.send_home(drafts)
    tidy.gather(drafts)
    drafts = tidy.merge(drafts, target)
    tidy.add_charts(drafts, figures, parse_number)

    for d in drafts:
        items, src, sel_f = [], [], d.figures
        evidence = [t for p in d.points for t in (p.text, p.quote)] + [t for f in sel_f for t in (f.quote, f.category, f.label)]
        if isinstance(d.picture, tables.ReportTable):
            evidence += [c for r in d.picture.rows for c in r]
            src = [_table_source(d.picture, doc)]
        title = safe_title(d.title, evidence, sel_f[0].label if sel_f else d.points[0].heading if ready else d.points[0].topic)
        earlier = [s.title for s in sections]
        if title in earlier[:-1]:                       # the model likes a title, the heading of the report says more
            title = next((p.heading for p in d.points if p.heading and p.heading not in earlier), title)
        if sel_f:
            items.append(_chart_or_table(title, sel_f, d.chart_type if d.kind == "chart" else "table"))
            src = [_source(" ".join(x for x in (f.label, f.category, f.value, f.unit) if x), f, origin(doc, block_of(f.quote))) for f in sel_f]
        items.extend(Item("bullet", wording.spaced(_no_dot(p.text)) if own else _no_dot(p.text)) for p in d.points)
        sections.append(Section(title, 1, items, sources=src + [_source(p.text, p, origin(doc, block_of(p.quote))) for p in d.points],
                                picture=picture_item(d.picture) if d.picture else None))
        spots.append([b for b in (block_of(x["quote"]) for x in sections[-1].sources) if b is not None])
        members.append(d.points)

    if not sections:
        raise UserError("Slide planning produced no usable slides.")

    # Figures with a caption belong in the summary even when the model skipped them.
    spare = max(1, round(1.3 * target) - len(sections))       # slides on top of what was asked for
    extra = {}
    for p in pictures:
        if p.id in shown or not p.caption or len(shown) >= max(3, len(sections) // 2):
            continue
        near = [(sorted(abs(b - p.pos) for b in s), i) for i, s in enumerate(spots) if s]
        near = [(not related(p, members[i]), far[len(far) // 2], far[0], i) for far, i in near if far[0] <= 12]      # where most facts stand close by
        if not near:
            continue
        _, _, far, i = min(near)
        while i + 1 < len(sections) and sections[i + 1].title == sections[i].title:         # never between two halves
            i += 1
        if sections[i].picture is None and all(it.kind == "bullet" for it in sections[i].items) and far <= 6 and related(p, members[i]):
            sections[i].picture = picture_item(p)
        elif i not in extra and len(extra) < (spare + 1) // 2:
            extra[i] = Section(_title_of(p.caption), 1, [picture_item(p)])
            extra[i].items[0].text = ""   # the caption is already the title
    for i in sorted(extra, reverse=True):
        sections.insert(i + 1, extra[i])
        spots.insert(i + 1, [])
        members.insert(i + 1, [])

    # So does a table that makes a clean chart: beside statements about the same part of the report, or alone.
    def visual(sec):
        return sec.picture is not None or any(it.kind != "bullet" for it in sec.items)

    def fits(t, i) -> int:
        """2 = the table holds a big number the slide speaks about, 1 = both are about the same thing by their headings"""
        said = {n for p in members[i] for n in tables.amounts(p.text) if len(n) >= 5}
        if said & {n for r in t.rows for c in r[1:] for n in tables.amounts(c)}:
            return 2
        return int(bool(t.caption) and _plain(t.caption).lower() in {p.heading.lower() for p in members[i]})

    room = max(1, round(len(sections) / 4)) - sum(it.kind in ("chart", "table") for s in sections for it in [*s.items, s.picture] if it)
    for i in range(len(sections)) if doc.kind != "sheet" else ():
        if room <= 0:
            break
        if visual(sections[i]) or not 1 <= len(sections[i].items) <= 4:
            continue
        best = max((t for t in report_tables if t.id not in shown and not t.appendix and len(t.rows) >= 3 and (not t.big or tables.as_chart(t.rows, parse_number))),
                   key=lambda t: (fits(t, i), len(t.rows)), default=None)
        if best is not None and fits(best, i):
            sections[i].picture = picture_item(best)
            sections[i].sources.append(_table_source(best, doc))
            room -= 1

    charts = sum(it.kind in ("chart", "table") for s in sections for it in [*s.items, s.picture] if it)
    enough, alone = len(sections) if doc.kind == "sheet" else max(1, round(len(sections) / 4)), {}
    for t in report_tables:
        if charts >= enough:
            break
        if t.id in shown or t.appendix or not t.caption or not tables.as_chart(t.rows, parse_number):
            continue
        near = sorted((min(abs(b - t.pos) for b in s), i) for i, s in enumerate(spots) if s)
        free = next((i for far, i in near if far <= 6 and not visual(sections[i]) and len(sections[i].items) <= 4 and related(t, members[i])), None)
        if free is not None:
            sections[free].picture = picture_item(t)
            sections[free].sources.append(_table_source(t, doc))
        elif near and near[0][0] <= 6 and near[0][1] not in alone and len(alone) + len(extra) < spare:
            one = picture_item(t)
            one.chart["label"] = ""                     # the name is the title already
            alone[near[0][1]] = Section(t.name[:100], 1, [one], sources=[_table_source(t, doc)])
        else:
            continue
        charts += 1
    for i in sorted(alone, reverse=True):
        sections.insert(i + 1, alone[i])

    if statements:
        shown_rows = {" | ".join(r) for s in sections for it in [*s.items, s.picture] if it is not None and it.rows for r in it.rows[1:]}
        made = [s for s in statements if s.form == "keys" or not all(" | ".join(r) in shown_rows for r in s.items[0].rows[1:])]
        sections[1:1] = [s for s in made if s.form != "keys"]          # after the first slide, which says how the year went
        sections[:0] = [s for s in made if s.form == "keys"]
        def same(rows, made_rows) -> bool:
            """The same table, maybe with a column for the notes, or with all rows where the statement has only its totals."""
            years = len(made_rows[0]) - 1
            a, b = ({(r[0], *r[-years:]) for r in x[1:] if len(r) > years} for x in (rows, made_rows))
            return bool(a and b) and (a <= b or b <= a)
        for k in [i for i, s in enumerate(sections) if s.picture is not None and s.picture.rows and any(same(s.picture.rows, m.items[0].rows) for m in made if m.form != "keys")]:
            sections[k].picture = None                  # the same ratios twice

    for s in sections:
        for src in s.sources:
            src.update({**doc.place(src["page"]), **({"file": src["file"]} if src.get("file") else {})})
    title, sub = (t if index.numbers_known(t) and not unfit(t) else "" for t in (deck_title, deck_sub))
    plan = Plan(title=title or doc.title, subtitle=sub, sections=sections, mood=mood)
    stats = {"chunks": len(chunks), "statements_extracted": raw_points, "statements_kept": len(points),
             "statements_removed": dropped, "removed": removed[:60], "figures_kept": len(figures), "pictures": sum(k.startswith("i") for k in shown), "tables": sum(k.startswith("t") for k in shown),
             "slides": len(sections)}
    progress("planning", 0.9, "Plan ready")
    return plan, stats, warnings
