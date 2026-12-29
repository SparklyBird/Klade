"""Sentences whose meaning contradicts another one or a table: "The company has no loans" and "The bank loan is repaid every month". No rule can
read that, so the model does. It only names the numbers of two places. Klade puts what speaks about the same thing beside each other, throws out
what cannot be a contradiction, lets the model look at every pair once more by itself, and shows both sentences as they stand in the file."""
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Callable, Optional

from .. import spelling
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
- "why": one short sentence that says what does not fit. Use only words and numbers of the two places, and do not call them A and B.
Reply with ONE JSON object only."""

# "never paid" and "paid in June 2024": Klade knows that the time does not matter here, and the question about it only confuses
LOOK_ANY_TIME = """You check whether two places of a document contradict each other. Be strict: most pairs do not. One of them speaks about every time, or about all the time after the end of the year. So a date or year in the other one does not make them fit.
- "a_says" and "b_says": in a few words, what each place says about the thing they share.
- "both_true": "yes" when both can be true. That is so when they speak about different things, when one says more than the other, says it in other words, or gives a part of it. "no" when one place says that something never happened or does not exist, and the other one names it.
- "why": one short sentence that says what does not fit. Use only words and numbers of the two places, and do not call them A and B.
Reply with ONE JSON object only."""

SURE = """Somebody compared two places of a document, and the answer was not clear. You decide.
- "one_is_wrong": "yes" when the two places cannot both be true, so one of them has to be corrected. "no" when both can stay as they are.
Reply with ONE JSON object only."""

ROOM, READINGS, RARE, MOST, EACH, OWN = 7000, 24, 5, 14, 5, 10      # letters of one reading, how many of them, how many for rare words, pairs that are looked at again, pairs of one reading, pairs Klade adds
# what reports speak about in different words. Sentences about one of them are read together
_ABOUT = [(k, re.compile(v, re.I)) for k, v in (
    ("loans", r"\bloans?\b|credit (?:line|facility|agreement)|borrow|lender|overdraft|kredīt|aizņēm|aizdev|aizdot|overdraft|кредит(?!ор)|за[её]м|займ|овердрафт"),
    ("staff", r"employ|\bstaff|headcount|workforce|worker|\bpeople work|\bwork(?:s|ed|ing)? (?:for|at|in) |darbiniek|nodarbin|personāl|darba ņēm|\bstrādā|работник|\bработал|сотрудник|персонал|штат"),
    ("owners", r"shareholder|\bowners?\b|\bowned\b|sole member|subsidiar|dalībniek|akcionār|īpašniek|kapitāla daļ|meitas|участник|акционер|собственник|владе|дочерн"),
    ("payout", r"dividend|payout|retained|distribut|dividen|izmaks[āa]t peļņ|peļņas sadal|nesadalīt|дивиденд|распредел"),
    ("events", r"after the (?:end|balance|reporting)|since the end|subsequent|pēc (?:pārskata|bilances|gada beig)|kopš pārskata|после (?:отч|оконч|даты)|событи|notikum"),
    ("pledge", r"pledge|collateral|guarant|mortgag|surety|ķīl|galvojum|garantij|hipotēk|залог|поручит|гарант|ипотек"),
    ("court", r"litigat|lawsuit|court|legal proceed|\bclaims?\b|tiesved|tiesas|prasīb|судеб|\bсуд|\bиск"),
    ("rent", r"\brent|\blease|leasing|tenant|nomā|nomas|līzing|īrē|аренд|лизинг"),
    ("place", r"branch|registered office|\boffices?\b|premises|filiāl|adrese|birojs|juridisk|филиал|адрес|офис"),
    ("customers", r"customer|\bclients?\b|\bguests?\b|abroad|foreign market|klient|pircēj|viesi|ārvalst|ārzem|клиент|покупател|\bгост|за ?границ|из-за границ|зарубеж"),
    ("abroad", r"export|abroad|(?:foreign|home|domestic) market|import(?!an)|eksport|ārvalst|ārzem|(?:vietēj|iekšēj|Latvijas )\w* ?tirg|внутренн\w+ рын|экспорт|импорт|за рубеж|зарубеж"),
    ("currency", r"foreign currenc|exchange rate|ārvalstu valūt|valūtas kurs|иностранн\w+ валют|курс\w* валют"),
    ("future", r"going concern|continue (?:its )?(?:operations|activit)|darbības turpin|turpināt darb|liquidat|likvid[āe]|insolv|maksātnesp|непрерывн\w+ деятельн|продолж\w+ деятельн|ликвидац|банкрот"),
    ("audit", r"\baudit|revīzij|revident|аудит|ревиз"), ("tax", r"\bvat\b|\btax|nodok|\bpvn\b|налог|ндс"), ("invest", r"invest|acquir|purchase of|new (?:machine|equipment|building|vehicle)|iegād|ieguldī|инвест|приобрет"),
    ("stock", r"inventor|\bstock|warehouse|krājum|noliktav|запас|склад"), ("research", r"research|development cost|pētniecīb|izstrād|исследов|разработ"), ("sales", r"turnover|revenue|\bsales\b|apgrozījum|ieņēmum|выручк|оборот"), ("profit", r"profit|\bloss|peļņ|zaudējum|прибыл|убыт"),
)]
_WIDE = {"events", "future", "currency", "tax", "sales", "profit"}          # half of a report is about them, so sharing one of these says nothing
_PAGE = re.compile(r"\u2013 (?:page|lpp|стр)\w*\.?:", re.I)                  # a list of contents
_COMMON = set("""the and for with that this from are was were has have had not its which been all any other than more into only their there will would also each such when where company year years report amount
uzņēmums uzņēmuma sabiedrība sabiedrības sabiedrībai sabiedrībā gada gadā gadu gads pārskata pārskats kas tiek ir nav arī par pēc līdz vai kā un tika tas šis tā tās to ar no uz pie ja lai
компания компании общество общества года году год отчёт отчёта отчет отчета это как для что при или так его она они был была было были быть также""".split())
# words that leave no room: what they say is wrong as soon as there is one other case
_NOT = re.compile(r"\b(?:not|never|none|nobody|nothing|without)\b|n't\b|(?<!\w)(?:nekad|nav|nekād\w*|nevien\w*|bez|ne(?:bij|būs|tiek|tik[au]|veic|veik|nodarb|sniedz|saņ|pieder|strād|izmant|izmaks|pastāv|piedal|notik)\w*|не|никогда|нет|ни|никак\w*|без|отсутств\w*)(?!\w)", re.I)
_ALL = re.compile(r"(?<!\w)(?:all|every|only|sole|solely|exclusively|always|vis[iaāuē]\w{0,2}|tikai|vienīg\w*|vienmēr|все|всех|всё|вся|весь|только|единственн\w*|исключительно|всегда)(?!\w)(?!\s+(?:year|month|week|day|quarter|time|gad|mēne|laik|dien|год|месяц|день|дня|врем|недел|квартал))", re.I)      # not "every month"
_EVER = re.compile(r"\b(?:never|always)\b|(?<!\w)(?:nekad|vienmēr|никогда|всегда)(?!\w)", re.I)
_PLAN = re.compile(r"\b(?:plan|will|intend|expect|until|by the end|due|term\b|matur|expir)|(?<!\w)(?:plāno|paredz|līdz|gatavojas|termiņ|beigu dat|планир|намерен|будет|будут|ожида|до (?:конца )?20|срок)", re.I)
_BUT = re.compile(r"\b(?:but|while|although|yet)\b|(?<!\w)(?:bet|taču|kaut gan|savukārt|но|однако|хотя|тогда как|а)(?!\w)", re.I)
_CALLED = re.compile(r"\b(?i:places?|viet\w*|мест\w*) [ABАВ]\b|(?<!\w)[ABАВ] (?:saka|min|norāda|rāda|teikts|говорит|указывает|пишет|says|states|shows|claims)|^[ABАВ][,:]|\d+\. (?:punkt|viet|пункт|мест)|\b(?i:places?|sentences?|points?) \d")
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


def denies(text: str, latvian: bool = False) -> bool:
    """It says that there is none of something. The Latvian word "no" only means "from"."""
    return bool(_NOT.search(text) or not latvian and re.search(r"\bno\b", text, re.I))


def _latvian(all_: list) -> bool:
    return spelling.language(" ".join(x.text for x in all_ if not x.row)[:6000]) == "lv"


def any_time(a: Place, b: Place, year: int = 0, latvian: bool = False) -> bool:
    """One place speaks about every time, so the year of the other one is no excuse: "never paid dividends", "no events after the end of the year\""""
    for x, y in ((a, b), (b, a)):
        later = bool(year) and any(int(n) > year for n in _YEAR.findall(y.text))
        if _EVER.search(x.text) and not later or later and not y.row and denies(x.text, latvian) and dict(_ABOUT)["events"].search(x.text) and not _PLAN.search(y.text):
            return True
    return False


def _empty(row: Place, year: int) -> bool:
    """A dash or a zero for the year of the report: "no loans" is right"""
    now = re.search(rf"{year}\D{{0,6}}: ([^,]*)", row.text) if year else None
    return not re.search("[1-9]", now[1] if now else re.sub(r"\b(?:19|20)\d\d\b", "", row.text))


def own(all_: list, year: int = 0) -> list:
    """Pairs Klade has looked at again although the model did not name them: a short sentence with "no", "never" or "all" close to what it is about,
    beside another one that speaks about the same thing. The best ones come first."""
    find, out, lv = dict(_ABOUT), {}, _latvian(all_)
    topics, stems = [{k for k in find if k not in _WIDE and find[k].search(x.text)} for x in all_], [_stems(x.text) for x in all_]
    for i, x in enumerate(all_):
        if x.row or len(x.text) > 170:                          # long ones are explanations of how something is accounted for
            continue
        words = [*_NOT.finditer(x.text), *(re.finditer(r"\bno\b", x.text, re.I) if not lv else ())]
        no, near = bool(words), lambda k, some: any(-45 < m.start() - w.start() < 45 for m in find[k].finditer(x.text) for w in some)       # noqa: B023
        whole = list(_ALL.finditer(x.text))
        about = {k for k in topics[i] if near(k, words + whole)}
        events = no and near("events", words)
        if not about and not events:
            continue
        for j, y in enumerate(all_):
            if i == j or len(y.text) > 260 or no and denies(y.text, lv) or not possible(x, y, year):
                continue
            after = events and not y.row and any_time(x, y, year, lv) and not find["events"].search(y.text)
            same = about & topics[j]
            if not (same or after) or y.row and (not no or _empty(y, year) or _PAGE.search(y.text)):
                continue
            if year and not after and not _EVER.search(x.text) and not y.row and not _YEAR.search(x.text) and str(year) not in y.text and any(int(n) != year for n in _YEAR.findall(y.text)) and not _PLAN.search(y.text):
                continue                                        # "all 15 employees" is told of this year, "9 employees in 2024" is not
            pair, score = (min(i, j), max(i, j)), 3 * after + 2 * no + len(same) + min(2, len(stems[i] & stems[j])) + bool(_NUMBER.search(y.text)) - (len(x.text) + len(y.text)) / 120
            out[pair] = max(out.get(pair, -9), score)
    best, often = [], defaultdict(int)
    for a, b in sorted(out, key=lambda p: (-out[p], p)):
        if max(often[a], often[b]) < 3:
            often[a], often[b] = often[a] + 1, often[b] + 1
            best.append((a, b))
    return best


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


def _reason(why, a: Place, b: Place, language: str) -> str:
    """What the model gives as the reason, or "" when it is worth nothing: numbers of its own, another language, or only "A says"."""
    why = " ".join(str(why or "").split())[:300]
    if not _amounts(why) <= set().union(*(_amounts(x) for x in (a.text, b.text, a.head, b.head))) or _CALLED.search(why):
        return ""
    return why if drawing.speaks(why, language) else ""


def _again(llm, a: Place, b: Place, language: str, about: str = "", year: int = 0, latvian: bool = False):
    """One pair by itself, strictly. The reason, or None when it is no contradiction"""
    under = lambda x: f" (below the heading \"{x.head}\")" if x.head and not x.row else ""
    ever = any_time(a, b, year, latvian)
    fields = {"a_says": {"type": "string"}, "b_says": {"type": "string"}, **({} if ever else {"same_time": {"enum": ["yes", "no"]}}), "both_true": {"enum": ["yes", "no"]}, "why": {"type": "string"}}
    if ever:                                                    # "never" is not meant for the year of the document only
        about = about.replace(f" A place that names no year speaks about {year}.", "")
    told = f"{about}PLACE A{under(a)}\n{a.told}\n\nPLACE B{under(b)}\n{b.told}"
    shape = '{"a_says":"...","b_says":"...",' + ("" if ever else '"same_time":"yes",') + '"both_true":"yes","why":"..."}'
    data = llm.complete_json(LOOK_ANY_TIME if ever else LOOK, f"{told}\n\nWrite \"a_says\", \"b_says\" and \"why\" in {language}.\n\nJSON shape: {shape}", 420, {"type": "object", "properties": fields, "required": list(fields)})
    if not isinstance(data, dict) or not ever and data.get("same_time") != "yes":
        return None
    why = " ".join(str(data.get("why") or "").split())[:300]
    if data.get("both_true") == "yes" and why and _BUT.search(why):     # "it never paid any, but in 2024 it did", and both are true: one more question
        data = llm.complete_json(SURE, f"{told}\n\nWHAT WAS SAID: {why}\n\nJSON shape: {{\"one_is_wrong\":\"no\"}}", 60, {"type": "object", "properties": {"one_is_wrong": {"enum": ["yes", "no"]}}, "required": ["one_is_wrong"]})
        if not isinstance(data, dict) or data.get("one_is_wrong") != "yes":
            return None
    elif data.get("both_true") != "no":
        return None
    return _reason(why, a, b, language)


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
    year, latvian = _year(check), _latvian(all_)
    readings, about = _readings(all_, texts, room, year), f"The document is about the year {year}. A place that names no year speaks about {year}.\n\n" if year else ""
    pairs, whys, failed, shape = {}, {}, [], {"type": "object", "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}, "why": {"type": "string"}}, "required": ["a", "b", "why"]}
    told = lambda a, b: (all_[a].row or all_[b].row) and {all_[a].text[:300], all_[b].text[:300]} & set(known)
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
            if possible(all_[a], all_[b], year) and not told(a, b):
                pairs[a, b] = pairs.get((a, b), 0) + 1
                whys[a, b] = whys.get((a, b)) or _reason(x.get("why"), all_[a], all_[b], language)
    if len(failed) == len(readings):
        raise failed[0]
    out, often = [], defaultdict(int)
    order = sorted(pairs, key=lambda p: (-pairs[p], p))[:MOST]
    order += [p for p in own(all_, year) if p not in pairs and not told(*p)][:OWN]
    for i, (a, b) in enumerate(order):
        if stopped():
            return []
        say(0.7 + 0.28 * i / len(order), f"Looking again at place {i + 1} of {len(order)}")
        if max(often[a], often[b]) >= 2:                        # a sentence that disagrees with everything has been shown often enough
            continue
        try:
            why = _again(llm, all_[a], all_[b], language, about, year, latvian)
        except LLMError:
            continue
        if why is not None:
            often[a], often[b] = often[a] + 1, often[b] + 1
            out.append((a, b, why or whys.get((a, b), "")))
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
