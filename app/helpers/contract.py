"""A contract in plain words: what it costs, how long it lasts, how one gets out of it, and what is unusual. The clauses are found by their
words, so this works without a model too. The model says them simply and looks through the rest for traps. Every point stands beside the
sentence it comes from, and a number that is not in that sentence is not said."""
import re
from pathlib import Path

from docx import Document as Docx
from docx.shared import Pt, RGBColor

from .. import kinds
from ..llm.base import LLMError
from ..summarize.verify import numbers_in
from ..util import UserError, file_name
from .ask import _files
from .base import WORD, Desk, Made, line, many, obj
from .dates import _sentences
from .talk import Do, Talk, named, rows_of
from .words import CONTRACT

MOST, EACH = 60, 6                                  # points at all, and of one topic
_NUMBER = r"\d{1,3}(?:[.,]\d+)?"
# the first that fits counts, so the special ones come first
TOPICS = [(k, re.compile(v, re.I)) for k, v in (
    ("penalty", r"līgumsod|nokavējum\w* (?:procent|naud)|soda ?naud|kavējuma (?:procent|naud)|\bpenalt|late (?:fee|payment)|default interest|liquidated damages|неустойк|пен[яюи]\b|штраф"),
    ("renewal", r"automātisk\w* pagarin|pagarin\w* automātisk|uzskatām\w* par pagarināt|tiek pagarināts|automatic\w* (?:renew|extend|prolong)|(?:renew|extend)\w* automatic|deemed (?:renewed|extended)|автоматически (?:продл|пролонг)|считается продл|пролонгир"),
    ("change", r"vienpusēj\w* (?:main|groz|palielin|paaugstin)|(?:main|groz)\w*[^.]{0,60}vienpusēj|tiesīb\w*[^.]{0,60}(?:mainīt|grozīt|paaugstināt|palielināt|pārskatīt)[^.]{0,60}(?:cen|maks|tarif|noteikum)|indeks[āa]c|may (?:change|amend|increase|revise|adjust)[^.]{0,80}(?:price|fee|rent|terms|conditions)|unilateral|index(?:ation|ed)|вправе[^.]{0,60}(?:изменить|повысить|увеличить|пересмотреть)|в одностороннем порядке[^.]{0,40}(?:измен|повы|увелич)|индексац"),
    ("notice", r"uzteik|uzteikum|izbeig\w*|atkāpt\w* no (?:šī )?līgum|pārtrauk\w* (?:šī )?līgum|brīdin\w*[^.]{0,80}(?:dien|mēnes|nedēļ)|terminat|\bnotice\b|cancel\w*|withdraw|расторг|расторж|отказ\w* от (?:исполнения )?договор|уведом\w*[^.]{0,80}(?:дн|месяц)|прекращ\w* (?:действ|договор)"),
    ("deposit", r"drošības naud|garantijas (?:depozīt|naud|summ)|\bdepozīt|\bavans|priekšapmaks|security deposit|\bdeposit\b|down ?payment|advance payment|prepay|залог|депозит|аванс|предоплат"),
    ("secrecy", r"konfidenc|komercnoslēpum|neizpau|nekonkur|ekskluz|\bconfidential|non.?disclos|non.?compet|exclusiv|конфиденц|коммерческ\w+ тайн|не разглаш|неконкур|эксклюзив"),
    ("rights", r"autortiesīb|intelektuāl\w* īpašum|īpašumtiesīb\w*[^.]{0,40}(?:pāriet|saglab)|personas dat|intellectual property|copyright|ownership[^.]{0,40}(?:pass|transfer|remain)|personal data|авторск\w+ прав|интеллектуальн\w+ собствен|персональн\w+ данн|право собственности"),
    ("liability", r"atbildīb|zaudējum\w*[^.]{0,40}(?:atlīdzin|segt|sedz)|nepārvaram\w* var|garantij|liab(?:le|ility)|indemnif|damages|force majeure|warrant|ответственност|возмеща\w+|возмест\w+|форс.?мажор|непреодолим|гаранти"),
    ("price", r"\bmaks[aāu]\b|samaks|apmaks|jāmaksā|\bcena|cenu|\brēķin|atlīdzīb|\bfees?\b|\bprice|\brent\b|pa(?:y(?:able|ment|s|\b)|id\b)|invoice|remunerat|плат[аыеу]\b|оплат|стоимост|цен[аыу]\b|сч[её]т\b|вознагражден"),
    ("term", r"spēkā (?:ar|no|līdz|stāj)|stājas spēkā|noslēgts (?:uz|līdz)|līguma (?:termiņ|darbības)|termiņš (?:ir|līdz)|\bvalid (?:from|until|for)|comes? into force|effective|\bterm\b|\bends? on\b|(?:be|is) (?:renewed|extended)|var (?:tikt )?pagarinā|\bpagarinā\w* līdz|может быть продл|срок\w* действ|вступает в силу|действует (?:до|с|в течение)|заключ[её]н на"),
    ("dispute", r"strīd|\btiesā\b|tiesību akt|piemērojam|šķīrējties|dispute|governing law|jurisdiction|\bcourt\b|arbitrat|\bспор|\bсуд\w*|законодательств|арбитраж"),
    ("parties", r"turpmāk|hereinafter|hereafter|именуем|в дальнейшем"),
    ("subject", r"līguma priekšmet|apņemas (?:sniegt|piegādāt|veikt|izpildīt|nodot|iznomāt|izīrēt)|nodod\w* (?:lieto|nom)|subject (?:matter )?of|undertakes to|agrees to (?:provide|deliver|supply|perform)|предмет\w* договор|обязуется (?:оказ|постав|выполн|передать)|переда[её]т"),
)]
ORDER = ("parties", "subject", "term", "price", "deposit", "penalty", "change", "renewal", "notice", "liability", "secrecy", "rights", "dispute")
NEEDED = ("term", "price", "notice", "penalty", "liability", "dispute")         # what a contract should say something about
_DAILY = re.compile(rf"({_NUMBER})\s?(?:%|procent\w*|percent|процент\w*)[^.]{{0,90}}?(?:par katru|dienā|ik dien|katru dien|kavē\w* dien|per (?:each )?day|(?:each|every) day|daily|a day|в день|за кажд\w+ (?:просроч\w+ )?день|ежедневн)", re.I)
_COUNT = {"divpadsmit": 12, "twelve": 12, "двенадцат": 12, "divu": 2, "divus": 2, "two": 2, "двух": 2, "два": 2, "trīs": 3, "triju": 3, "three": 3, "трёх": 3, "трех": 3, "три": 3, "četru": 4, "četrus": 4, "four": 4, "seš": 6, "six": 6, "шест": 6, "deviņ": 9, "nine": 9, "девят": 9}
_SPAN = re.compile(rf"(\d{{1,3}}|(?<!\w)(?:{'|'.join(_COUNT)})\w*)\s*(?:\([^)]{{1,30}}\)|\))?\s*(?:kalendār\w*\s*|darba\s*|calendar\s*|working\s*|business\s*|календарн\w*\s*|рабоч\w*\s*)?(dien|mēne[sš]|nedēļ|gad|day|month|week|year|дн|день|дней|месяц|недел|год|лет)", re.I)
_LOST = re.compile(r"neatmaksā|nav atgriežam|netiek atgriezt|non.?refundable|not (?:be )?refund|не (?:возвраща|подлежит возврат)", re.I)
_EARLY = re.compile(r"pirms termiņa[^.]{0,120}(?:maks|kompens|līgumsod|atlīdzin)|(?:maks|kompens|līgumsod|atlīdzin)[^.]{0,120}pirms termiņa|early terminat[^.]{0,120}(?:fee|pay|penalt|compens)|(?:fee|penalt)[^.]{0,80}early terminat|досрочн\w+[^.]{0,120}(?:уплат|оплат|штраф|компенс|неустой)", re.I)

SYSTEM = """You explain clauses of a contract to somebody who is no lawyer.
Rules:
- Every clause has a number. Say in one or two short sentences what it means in practice: who has to do what, until when, what it costs.
- Use only what stands in the clause. Copy amounts, percents and days exactly. Never calculate, never add advice.
- "unusual": "yes" only when the clause is worse than normal for one side: very high penalties, very long notice, costs one does not expect, rights only one side has. Otherwise "no".
- "why": for "yes" what is unusual about it, in a few words. Otherwise "".
- Reply with ONE JSON object only."""

TRAPS = """You look through a part of a contract for clauses that somebody should know before signing: costs, duties, limits, things only one side may do.
Rules:
- "quote": one sentence of the text, copied word for word.
- At most 4, only really important ones. An empty list is fine.
- Reply with ONE JSON object only."""


def _days(text: str) -> int:
    """The longest time span of a sentence in days"""
    size = {"dien": 1, "day": 1, "дн": 1, "день": 1, "дней": 1, "nedēļ": 7, "week": 7, "недел": 7, "mēnes": 30, "mēneš": 30, "month": 30, "месяц": 30, "gad": 365, "year": 365, "год": 365, "лет": 365}
    count = lambda n: int(n) if n.isdigit() else next(v for k, v in _COUNT.items() if n.lower().startswith(k))
    return max([count(n) * size.get(unit.lower(), 0) for n, unit in _SPAN.findall(text)], default=0)


def topic_of(text: str) -> str:
    return next((k for k, find in TOPICS if find.search(text)), "")


def flags(topic: str, text: str) -> list:
    """What stands out by rules: [(code, value)]"""
    out = []
    if m := _DAILY.search(text):
        rate = float(m[1].replace(",", "."))
        if rate >= 0.2:
            out.append(["daily", f"{round(rate * 365)}"])
    if topic == "notice" and _days(text) > 62:
        out.append(["long", ""])
    if topic == "renewal":
        out.append(["renewal", ""])
    if topic == "change":
        out.append(["change", ""])
    if _LOST.search(text):
        out.append(["lost", ""])
    if _EARLY.search(text):
        out.append(["early", ""])
    if topic == "secrecy" and re.search(r"nekonkur|non.?compet|неконкур|ekskluz|exclusiv|эксклюзив", text, re.I):
        out.append(["bound", ""])
    return out


def _found(f) -> list:
    out, counts, seen, heading = [], {}, set(), ""
    for b in f.doc.blocks:
        if b.kind == "heading":
            heading = line(b.text, 100)
            continue
        for s in _sentences(b.text) if b.text else [" | ".join(c for c in r if c) for r in b.rows]:
            s = line(re.sub(r"^\s*(?:\d+(?:\.\d+)*[.)]?|[a-z]\))\s+", "", s), 700)
            topic = topic_of(s)
            if not topic or len(s.split()) < 4 or s in seen or len(out) >= MOST:
                continue
            marks = flags(topic, s)
            if counts.get(topic, 0) >= EACH and not marks:
                continue
            seen.add(s)
            counts[topic] = counts.get(topic, 0) + 1
            out.append({"topic": topic, "quote": s, "heading": heading, "plain": "", "flags": marks, "why": "", "off": False, "hand": False})
    return out


def _more(llm, f, rows: list, say, stopped):
    """The model looks for what the words of the rules do not find."""
    known = {" ".join(r["quote"].lower().split())[:80] for r in rows}
    parts, now, size = [], [], 0
    for b in f.doc.blocks:
        text = b.text if b.text else "\n".join(" | ".join(c for c in r if c) for r in b.rows)
        if size + len(text) > 7000 and now:
            parts.append("\n".join(now))
            now, size = [], 0
        now.append(text[:7000])
        size += len(text)
    parts = [*parts, "\n".join(now)][:12]
    names = [k for k in ORDER if k not in ("parties", "subject")]
    for i, text in enumerate(parts):
        if stopped() or len(rows) >= MOST:
            break
        say(0.35 + 0.25 * i / len(parts), f"Looking for unusual terms (part {i + 1} of {len(parts)})")
        try:
            data = llm.complete_json(TRAPS, f"TEXT\n{text}\n\nJSON shape: {{\"items\":[{{\"topic\":\"liability\",\"quote\":\"...\"}}]}}", 700, obj(items=many(obj(topic={"enum": names}, quote=WORD), 4)))
        except LLMError:
            continue
        for x in data.get("items", []) if isinstance(data, dict) else []:
            quote = line(x.get("quote"), 700) if isinstance(x, dict) else ""
            if len(quote.split()) < 5 or not f.material.index.quote_found(quote) or any(quote.lower()[:80] in k or k in quote.lower() for k in known):
                continue
            known.add(quote.lower()[:80])
            topic = x["topic"] if x.get("topic") in names else "liability"
            rows.append({"topic": topic, "quote": quote, "heading": "", "plain": "", "flags": flags(topic, quote), "why": "", "off": False, "hand": False})


def _simply(llm, rows: list, language: str, say, stopped):
    for at in range(0, len(rows), 8):
        if stopped():
            return
        part = rows[at:at + 8]
        say(0.62 + 0.33 * at / len(rows), f"Putting it into plain words ({at} of {len(rows)})")
        text = "\n".join(f"{i}. {r['quote'][:600]}" for i, r in enumerate(part, 1))
        try:
            data = llm.complete_json(SYSTEM, f"CLAUSES\n{text}\n\nWrite in {language}.\n\nJSON shape: {{\"items\":[{{\"n\":1,\"plain\":\"...\",\"unusual\":\"no\",\"why\":\"\"}}]}}", 200 + 130 * len(part), obj(items=many(obj(n={"type": "integer"}, plain=WORD, unusual={"enum": ["yes", "no"]}, why=WORD), len(part))))
        except LLMError:                                        # the clause itself is still there
            continue
        for x in data.get("items", []) if isinstance(data, dict) else []:
            if not isinstance(x, dict) or not isinstance(x.get("n"), int) or not 1 <= x["n"] <= len(part):
                continue
            r, plain, why = part[x["n"] - 1], line(x.get("plain"), 500), line(x.get("why"), 200)
            if plain and numbers_in(plain, [r["quote"]]):
                r["plain"] = plain
            if x.get("unusual") == "yes" and why and numbers_in(why, [r["quote"]]):
                r["why"] = why


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def read(desk: Desk) -> dict:
    f = _files(desk)
    kinds.refuse(f.doc.plain_text(), "contract")
    desk.say(0.3, "Looking for the clauses")
    rows, llm = _found(f), desk.model()
    if not rows:
        raise UserError("This does not look like a contract. Klade found no terms, payments or duties in it.")
    if llm is not None:
        _more(llm, f, rows, desk.say, desk.stopped)
    rows.sort(key=lambda r: ORDER.index(r["topic"]))
    if llm is not None:
        _simply(llm, rows, {"lv": "Latvian", "ru": "Russian"}.get(desk.lang, "English"), desk.say, desk.stopped)
    for r in rows:
        r["place"] = f.place(r["quote"])
    have = {r["topic"] for r in rows}
    return {"rows": rows, "missing": [k for k in NEEDED if k not in have], "ai": llm is not None}


def build(desk: Desk, state: dict) -> Made:
    f, say = _files(desk), CONTRACT[desk.lang]
    out, used = None, [r for r in state["rows"] if not r["off"]]
    why = lambda r: [say["flags"][k].format(v=v) for k, v in r["flags"]] + ([r["why"]] if r["why"] else [])
    name = ""
    if used:
        doc = Docx()
        doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = "Calibri", Pt(11)
        doc.add_heading(f"{say['title']}: {f.names[0].rsplit('.', 1)[0]}", 1)
        doc.add_paragraph(say["note"]).runs[0].italic = True
        look = [r for r in used if why(r)]
        if look:
            doc.add_heading(say["look"], 2)
            for r in look:
                p = doc.add_paragraph(style="List Bullet")
                p.add_run(f"{say['topics'][r['topic']]}: ").bold = True
                p.add_run(". ".join(why(r)))
        for k in ORDER:
            own = [r for r in used if r["topic"] == k]
            if own:
                doc.add_heading(say["topics"][k], 2)
            for r in own:
                if r["plain"]:
                    doc.add_paragraph(r["plain"])
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Pt(14)
                run = p.add_run(f"\u201c{r['quote']}\u201d")
                run.italic, run.font.size, run.font.color.rgb = True, Pt(9.5), RGBColor(0x55, 0x5B, 0x66)
                if r["place"].get("page"):
                    p.add_run(f"  {say['page']} {r['place']['page']}").font.size = Pt(9)
        if state["missing"]:
            doc.add_heading(say["missing"], 2)
            for k in state["missing"]:
                doc.add_paragraph(say["topics"][k], style="List Bullet")
        doc.save(str(out := desk.folder / f"contract{desk.cache.get('n', 0)}.docx"))
        name = f"{file_name(Path(f.names[0]).stem, 'contract')} - {say['file']}.docx"
    view = [{**r, "n": i, "whys": why(r)} for i, r in enumerate(state["rows"])]
    return Made({"rows": view, "topics": say["topics"], "order": [k for k in ORDER if any(r["topic"] == k for r in state["rows"])], "missing": state["missing"], "look": sum(bool(why(r)) for r in used), "used": len(used), "ai": state["ai"], "names": f.names, "pages": f.pdf is not None,
                 "leaves": len(f.pages.sizes) if f.pages else 0}, out, name, "docx" if out else "", pdf=f.pdf)


def act(desk: Desk, state: dict, a: dict) -> dict:
    rows, n = [dict(r) for r in state["rows"]], a.get("n")
    if not isinstance(n, int) or not 0 <= n < len(rows):
        raise UserError("This is not possible here.")
    if a["do"] == "off":
        rows[n]["off"] = not rows[n]["off"]
    elif a["do"] == "text":
        rows[n].update(plain=line(a.get("text"), 1000), hand=True, off=False)
    elif a["do"] == "fine":                                     # looked at, and it is all right
        rows[n].update(flags=[], why="")
    else:
        raise UserError("This is not possible here.")
    return {**state, "rows": rows}


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    def switch(off):
        def run(state, a):
            hits = rows_of(told, a)
            return {**state, "rows": [{**r, "off": off} if i in hits else r for i, r in enumerate(state["rows"])]}, f"{'Left out' if off else 'Back in the summary'}: {named(told, hits)}"
        return run

    def fine(state, a):
        hits = rows_of(told, a)
        return {**state, "rows": [{**r, "flags": [], "why": ""} if i in hits else r for i, r in enumerate(state["rows"])]}, f"Marked as right: {named(told, hits)}"

    def words(state, a):
        hits = rows_of(told, a)
        if len(hits) != 1 or not line(a.get("text")):
            raise UserError("Say which one row is meant.")
        return act(desk, state, {"do": "text", "n": hits[0], "text": str(a["text"])}), f"New words: {line(a['text'], 80)}"
    told = Talk("Clauses of a contract, sorted by topic.", [f"{CONTRACT['en']['topics'][r['topic']]} | {line(r['plain'] or r['quote'], 110)}{' | UNUSUAL' if r['flags'] or r['why'] else ''}{' | LEFT OUT' if r['off'] else ''}" for r in state["rows"]],
                [Do("off", "leaves clauses out of the summary", {"rows": WORD}, switch(True), '"rows":"3"'), Do("on", "takes clauses in again", {"rows": WORD}, switch(False), '"rows":"3"'), Do("fine", "says that something unusual is all right", {"rows": WORD}, fine, '"rows":"4"'), Do("text", "writes one explanation as the user says", {"rows": WORD, "text": WORD}, words, '"rows":"4","text":"..."')],
                'Use "ask" for every question about the contract.')
    return told
