"""Sentences whose meaning contradicts another one or a table: "The company has no loans" and "The bank loan is repaid every month". No rule can
read that, so the model does. It only names the numbers of two places. Klade puts what speaks about the same thing beside each other, throws out
what cannot be a contradiction, lets the model look at every pair once more by itself, and shows both sentences as they stand in the file."""
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Callable, Optional

from ..llm.base import LLMError
from . import drawing
from .rules import MAYBE, SENTENCES, Check, Finding

FIND = """You look for places of a document that contradict each other. You get numbered sentences and rows of tables.
Two places contradict each other only when they speak about the same thing at the same time and cannot both be true. Examples:
- "The company has no loans." and "The bank loan is repaid every month."
- "The company employed 12 people." and "All 15 employees work in Riga."
These are NO contradictions:
- the same said in other words, or one place that says more than the other
- different years, dates, places, departments or items
- this year's amount and last year's, a total and a part of it, a rounded amount
- a rule and an example of it, a plan and what was done
Most documents have none, or one or two. When you find none, the list stays empty.
"a" and "b" are the numbers of the two places. "why" says in a few words what does not fit.
Reply with ONE JSON object only."""

LOOK = """You check whether two places of a document contradict each other. Be strict: most pairs do not.
- "a_says" and "b_says": in a few words, what each place says about the thing they share.
- "same_time": "yes" when what they say is meant for the same time. A place with "never" or "always" is meant for every time.
- "both_true": "yes" when both can be true. That is so when one says more than the other, says it in other words, gives a rounded amount, a part of it, another year or an exception.
- "why": one short sentence that says what does not fit. Use only words and numbers of the two places.
Reply with ONE JSON object only."""

ROOM, READINGS, RARE, MOST, EACH = 7000, 24, 5, 14, 5      # letters of one reading, how many of them, how many for rare words, pairs that are looked at again, pairs of one reading
# what reports speak about in different words. Sentences about one of them are read together
_ABOUT = [(k, re.compile(v, re.I)) for k, v in (
    ("loans", r"\bloans?\b|credit (?:line|facility|agreement)|borrow|lender|overdraft|kredīt|aizņēm|aizdev|aizdot|overdraft|кредит(?!ор)|за[её]м|займ|овердрафт"),
    ("staff", r"employ|\bstaff|headcount|workforce|worker|darbiniek|nodarbin|personāl|darba ņēm|\bstrādā|работник|\bработал|сотрудник|персонал|штат"),
    ("owners", r"shareholder|\bowners?\b|\bowned\b|sole member|subsidiar|dalībniek|akcionār|īpašniek|kapitāla daļ|meitas|участник|акционер|собственник|владе|дочерн"),
    ("payout", r"dividend|payout|retained|distribut|dividen|izmaks[āa]t peļņ|peļņas sadal|nesadalīt|дивиденд|распредел"),
    ("events", r"after the (?:end|balance|reporting)|since the end|subsequent|pēc (?:pārskata|bilances|gada beig)|kopš pārskata|после (?:отч|оконч|даты)|событи|notikum"),
    ("pledge", r"pledge|collateral|guarant|mortgag|surety|ķīl|galvojum|garantij|hipotēk|залог|поручит|гарант|ипотек"),
    ("court", r"litigat|lawsuit|court|legal proceed|\bclaims?\b|tiesved|tiesas|prasīb|судеб|\bсуд|\bиск"),
    ("rent", r"\brent|\blease|leasing|tenant|nomā|nomas|līzing|īrē|аренд|лизинг"),
    ("place", r"branch|registered office|\boffices?\b|premises|filiāl|adrese|birojs|juridisk|филиал|адрес|офис"),
    ("customers", r"customer|\bclients?\b|\bguests?\b|abroad|foreign market|klient|pircēj|viesi|ārvalst|ārzem|клиент|покупател|\bгост|за ?границ|из-за границ|зарубеж"),
    ("abroad", r"export|abroad|foreign market|import|eksport|ārvalst|ārzem|экспорт|импорт|за рубеж|зарубеж"),
    ("currency", r"foreign currenc|exchange rate|ārvalstu valūt|valūtas kurs|иностранн\w+ валют|курс\w* валют"),
    ("future", r"going concern|continue (?:its )?(?:operations|activit)|darbības turpin|turpināt darb|liquidat|likvid[āe]|insolv|maksātnesp|непрерывн\w+ деятельн|продолж\w+ деятельн|ликвидац|банкрот"),
    ("audit", r"\baudit|revīzij|revident|аудит|ревиз"), ("tax", r"\bvat\b|\btax|nodok|\bpvn\b|налог|ндс"), ("invest", r"invest|acquir|purchase of|new (?:machine|equipment|building|vehicle)|iegād|ieguldī|инвест|приобрет"),
    ("stock", r"inventor|\bstock|warehouse|krājum|noliktav|запас|склад"), ("research", r"research|development cost|pētniecīb|izstrād|исследов|разработ"), ("sales", r"turnover|revenue|\bsales\b|apgrozījum|ieņēmum|выручк|оборот"), ("profit", r"profit|\bloss|peļņ|zaudējum|прибыл|убыт"),
)]
_COMMON = set("""the and for with that this from are was were has have had not its which been all any other than more into only their there will would also each such when where company year years report amount
uzņēmums uzņēmuma sabiedrība sabiedrības sabiedrībai sabiedrībā gada gadā gadu gads pārskata pārskats kas tiek ir nav arī par pēc līdz vai kā un tika tas šis tā tās to ar no uz pie ja lai
компания компании общество общества года году год отчёт отчёта отчет отчета это как для что при или так его она они был была было были быть также""".split())
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_WORD = re.compile(r"[^\W\d_]{4,}")
_NUMBER = re.compile(r"\d+(?:[ \u00a0\u202f.,]\d{3})*(?:[.,]\d+)?")


@dataclass
class Place:
    """One sentence, or one row of a table"""
    text: str
    row: bool = False
    head: str = ""                  # the heading or table it stands in
    mark: str = ""                  # its words on the page, for a row
    src: int = -1                   # and where that is
    page: Optional[int] = None

    @property
    def told(self) -> str:
        """For the model"""
        return f"[table] {self.head}: {self.text}" if self.row and self.head else f"[table] {self.text}" if self.row else self.text


def places(check: Check) -> list:
    """Everything a document says, in its order"""
    out, heading, by_at, seen = [], "", {t.at: t for t in check.tables}, set()
    for i, p in enumerate(check.content.pieces):
        if p.kind in ("heading", "title"):
            heading = " ".join(p.text.split())[:120]
        elif p.kind in ("text", "bullet"):
            for s in SENTENCES.split(p.text):
                s = " ".join(s.split())
                if _WORD.search(s) and len(s) > 9 and (s[-1] in ".!?;" and " " in s or len(s.split()) > 4) and s.lower() not in seen:          # no names below a line for signing
                    seen.add(s.lower())
                    out.append(Place(s[:600], False, heading, src=p.src, page=p.page))
        elif p.kind == "table" and i in by_at:
            t = by_at[i]
            for r in range(len(t.body)):
                label = " ".join(t.label(r).split())
                cells = [(" ".join(t.heads[c].split()), " ".join(x.text.split())) for c, x in enumerate(t.body[r]) if x is not None and x.text and " ".join(x.text.split()) != label]
                if len(_WORD.findall(label)) and cells:
                    said = ", ".join(f"{h}: {x}" if h else x for h, x in cells)
                    out.append(Place(f"{label} \u2013 {said}"[:400], True, " ".join(check.place(t).split())[:80], check.words(t, r, len(t.body[r]) - 1)[:300], check.src(t, r, 0), t.page))
    return out


def _stems(text: str) -> set:
    """The words without their endings, so "loans" and "loan" are the same"""
    out = set()
    for w in _WORD.findall(text.lower()):
        if w not in _COMMON:
            w = re.sub(r"(?:iem|ajā|ajai|ajiem|ām|ās|os|us|ies|as|es|is|ing|ed|ами|ями|ого|ему|ому|ыми|ими|ов|ев|ей|ах|ях|ой|ый|ая|ое|ые|ую|[aāeēiīuūošsmyаяоеиыуюьй])$", "", w)
            out.add(w[:6])
    return out


def together(all_: list, year: int = 0) -> tuple:
    """(groups by what reports speak about, groups by a rare word both sentences have), each the numbers of its places. Rows of tables only
    come along with sentences. year: the one the document is about, what is told of a later one is an event after its end."""
    by = defaultdict(list)
    for i, x in enumerate(all_):
        if year and not x.row and any(int(y) > year for y in _YEAR.findall(x.text)) and not dict(_ABOUT)["events"].search(x.text):
            by["#events"].append(i)
        for k in (*("#" + k for k, find in _ABOUT if find.search(x.text)), *_stems(x.text)):
            by[k].append(i)
    groups = defaultdict(list)
    for k, some in by.items():
        texts, rows = [i for i in some if not all_[i].row], [i for i in some if all_[i].row]
        if texts and len(some) > 1 and (k[0] == "#" or len(texts) <= 8):
            groups[k[0] == "#"].append(sorted([*texts, *rows[:12]]))
    out = []
    for about in (True, False):
        for g in sorted(groups[about], key=lambda g: (-len(g), g)):
            if not any(set(g) <= set(h) for h in out):
                out.append(g)
        if about:
            first = len(out)
    return sorted(out[:first]), sorted(out[first:])


def _parts(blocks: list, room: int) -> list:
    """Blocks of lines put together to readings of one size. A block that is too long is cut, and the pieces share a few lines."""
    out, now, size = [], [], 0
    for block in blocks:
        while block:
            some, n = [], 0
            while block and n + len(block[0]) < room:
                n += len(block[0]) + 1
                some.append(block.pop(0))
            if not some:
                some, n = [block.pop(0)[:room]], room
            if now and size + n > room:
                out.append("\n".join(now))
                now, size = [], 0
            now += ["", *some] if now else some
            size += n + 1
            if block:
                block[:0] = some[-3:] if len(some) > 6 else []
    return [*out, "\n".join(now)] if now else out


def _amounts(text: str) -> set:
    return {re.sub(r"\D", "", re.sub(r"[.,]\d{1,2}$", "", m[0])) for m in _NUMBER.finditer(text)}


def possible(a: Place, b: Place, year: int = 0) -> bool:
    """Klade's own word: these two cannot contradict each other, whatever the model says"""
    if a.row and b.row or a.text.lower() == b.text.lower():     # tables are compared by calculating
        return False
    x, y = ({int(n) for n in _YEAR.findall(p.text) if not year or int(n) <= year} for p in (a, b))
    if x and y and not x & y:                                   # each of them speaks about its own year. "Until 2030" is no such year
        return False
    if a.row or b.row:
        row, said = (a, b) if a.row else (b, a)
        amounts = {n for n in _amounts(said.text) if len(n) > 2 and not _YEAR.fullmatch(n)}
        if amounts and amounts <= _amounts(row.text):           # the sentence has the amount of the table
            return False
    return True


def _in(reading: str) -> set:
    """The places of a reading"""
    return {int(n) - 1 for n in re.findall(r"^(\d+)\. ", reading, re.M)}


def _readings(all_: list, texts: list, room: int, year: int = 0) -> list:
    """What the model gets: what reports speak about, then the text as it stands, then what shares a rare word and was not read together yet"""
    lines = lambda some: [f"{i + 1}. {all_[i].told}" for i in some]
    about, rare = together(all_, year)
    out = list(dict.fromkeys([*_parts([lines(g) for g in about], room), *_parts([lines(texts)], room)]))[:READINGS - RARE]
    seen = [_in(x) for x in out]
    rare = [g for g in sorted(rare, key=lambda g: (len(g), g)) if not any(set(g) <= x for x in seen)]
    return [*out, *_parts([lines(g) for g in rare], room)[:RARE]]


def _said(x: Place) -> dict:
    return {"text": x.text, "row": x.row, "head": x.head, "mark": x.mark or x.text}


def _year(check: Check) -> int:
    """The year a report is about: a sentence without a year means this one"""
    return max((y for t in check.tables for y in check.years[id(t)] if y), default=0)


def _again(llm, a: Place, b: Place, language: str, about: str = ""):
    """One pair by itself, strictly. The reason, or None when it is no contradiction"""
    under = lambda x: f" (below the heading \"{x.head}\")" if x.head and not x.row else ""
    fields = {"a_says": {"type": "string"}, "b_says": {"type": "string"}, "same_time": {"enum": ["yes", "no"]}, "both_true": {"enum": ["yes", "no"]}, "why": {"type": "string"}}
    data = llm.complete_json(LOOK, f"{about}PLACE A{under(a)}\n{a.told}\n\nPLACE B{under(b)}\n{b.told}\n\nWrite \"why\" in {language}.\n\nJSON shape: {{\"a_says\":\"...\",\"b_says\":\"...\",\"same_time\":\"yes\",\"both_true\":\"yes\",\"why\":\"...\"}}", 420, {"type": "object", "properties": fields, "required": list(fields)})
    if not isinstance(data, dict) or data.get("same_time") != "yes" or data.get("both_true") != "no":
        return None
    why = " ".join(str(data.get("why") or "").split())[:300]
    return why if _amounts(why) <= set().union(*(_amounts(x) for x in (a.text, b.text, a.head, b.head))) else ""       # a number of its own makes it worthless


def find(check: Check, llm, language: str, say: Callable[[float, str], None] = lambda share, text: None, stopped: Callable[[], bool] = lambda: False, known: tuple = ()) -> list:
    """[{"a", "b", "why"}] of two places each. known: sentences in which the rules have found a mistake against the tables already"""
    if check.content.plan:                                      # a circuit diagram: first its notes against its lines, then against each other
        out, half = drawing.ask(check, llm, language, lambda share, text: say(0.8 * share, text), stopped), say
        say = lambda share, text: half(0.8 + 0.2 * share, text)
        return [] if stopped() else out + _pairs(check, llm, language, say, stopped, known)
    return _pairs(check, llm, language, say, stopped, known)


def _pairs(check: Check, llm, language: str, say, stopped, known: tuple) -> list:
    all_ = places(check)
    texts = [i for i, x in enumerate(all_) if not x.row]
    if not texts or len(all_) < 2:
        return []
    room = max(2000, min(ROOM, int((llm.context_tokens - 1500) * 2)))
    year = _year(check)
    readings, about = _readings(all_, texts, room, year), f"The document is about the year {year}. A place that names no year speaks about {year}.\n\n" if year else ""
    pairs, failed, shape = {}, [], {"type": "object", "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}, "why": {"type": "string"}}, "required": ["a", "b", "why"]}
    for i, text in enumerate(readings):
        if stopped():
            return []
        say(0.05 + 0.65 * i / len(readings), f"Reading part {i + 1} of {len(readings)}")
        here = _in(text)
        try:
            data = llm.complete_json(FIND, f"{about}PLACES\n{text}\n\nWrite \"why\" in {language}.\n\nJSON shape: {{\"pairs\":[{{\"a\":3,\"b\":17,\"why\":\"...\"}}]}}", 90 + 80 * EACH, {"type": "object", "properties": {"pairs": {"type": "array", "maxItems": EACH, "items": shape}}, "required": ["pairs"]})
        except LLMError as e:
            failed.append(e)
            continue
        found = data.get("pairs") if isinstance(data, dict) else None
        for x in found if isinstance(found, list) else ():
            a, b = (x.get("a"), x.get("b")) if isinstance(x, dict) else (None, None)
            if not (isinstance(a, int) and isinstance(b, int)) or a == b or not {a - 1, b - 1} <= here:
                continue
            a, b = sorted((a - 1, b - 1))
            told = (all_[a].row or all_[b].row) and {all_[a].text[:300], all_[b].text[:300]} & set(known)
            if possible(all_[a], all_[b], year) and not told:
                pairs[a, b] = pairs.get((a, b), 0) + 1
    if len(failed) == len(readings):
        raise failed[0]
    out, often = [], defaultdict(int)
    order = sorted(pairs, key=lambda p: (-pairs[p], p))[:MOST]
    for i, (a, b) in enumerate(order):
        if stopped():
            return []
        say(0.7 + 0.28 * i / len(order), f"Looking again at place {i + 1} of {len(order)}")
        if max(often[a], often[b]) >= 2:                        # a sentence that disagrees with everything has been shown often enough
            continue
        try:
            why = _again(llm, all_[a], all_[b], language, about)
        except LLMError:
            continue
        if why is not None:
            often[a], often[b] = often[a] + 1, often[b] + 1
            out.append((a, b, why))
    return [{"a": _said(all_[a]), "b": _said(all_[b]), "why": why} for a, b, why in sorted(out)]


def findings(check: Check, pairs: list) -> list:
    """What was found, at the places where it stands now. A pair of which one place was corrected in the meantime is gone."""
    here, out, (title, detail) = {x.text: x for x in places(check)} if pairs else {}, [], check.say["clash"]
    for p in pairs:
        a, b = here.get(p["a"]["text"]), here.get(p["b"]["text"])
        if p["b"].get("part") and check.content.plan:           # a note and what the drawing says
            side = drawing.Drawing(check.content.plan).side(p["b"]["part"])
            src, page = next(((x.src, x.page) for note, _, x in drawing.notes(check) if note[:300] == p["a"]["text"]), (-1, None))
            out.append(Finding(MAYBE, "clash", title, detail.format(x=side["quote"]), p["a"]["head"], p["a"]["text"], src, page, p["a"]["mark"], values={"x": side["quote"]}, why=p["why"], pair=side))
            continue
        if a is None or b is None:
            continue
        values = {"x": b.text[:300]}
        out.append(Finding(MAYBE, "clash", title, detail.format(**values), a.head, a.text, a.src, a.page, a.mark or a.text, spots=[check.words_at(x.src, x.text) for x in (a, b) if not x.row and x.src >= 0], values=values, why=p["why"],
                           pair={"quote": b.text, "place": b.head, "src": b.src, "page": b.page, "mark": b.mark or b.text, "box": None}))
    return out
