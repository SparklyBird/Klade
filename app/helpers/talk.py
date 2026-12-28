"""The chat beside every helper. The model only chooses among things the user could click as well, and names rows by their words or numbers.
Klade finds the rows, carries it out and says what it did. Sums and counts are calculated here, never by the model.

A helper takes part with a function talk(desk, state) -> Talk."""
import datetime
import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable

from ..llm.base import LLMError
from ..util import UserError
from .base import WORD, Desk, line, many, money, obj

MOST = 12                                           # actions of one request
SYSTEM = """You carry out what the user wants inside an office program. You only choose from ACTIONS, the program does the work.
Rules:
- Answer with the actions that do exactly what was asked, nothing more. Usually that is one.
- "rows" says which rows of the LIST are meant: words that stand in them, like "rimi", or their numbers, like "2, 5-7", or "all". Several names: "rimi; maxima".
- Copy names, words and amounts of the user exactly. Never calculate anything yourself.
- When no action fits, use "cannot" and say in one short sentence, in the language of the user, why.
- Reply with ONE JSON object only."""


@dataclass
class Do:
    """One thing the chat can do. run(state, arguments) -> (new state, what was done), or raises UserError."""
    name: str
    text: str                       # for the model
    fields: dict                    # name -> schema
    run: Callable
    shape: str = ""                 # an example of the arguments


@dataclass
class Talk:
    about: str                      # what this is, for the model
    rows: list = field(default_factory=list)        # the numbered list, one text for each row
    dos: list = field(default_factory=list)
    more: str = ""                  # what the model has to know besides
    file: bool = True               # questions about the text of the files make sense
    key: str = ""                   # the list of the state the rows stand for, when an action can move or remove some of them


def plain(text) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return " ".join(re.findall(r"\w+", "".join(c for c in text if not unicodedata.combining(c))))


_NUMBERS = re.compile(r"\s*(?:(?:rows?|no|nr|number|rinda\w*|строк\w*)\.?\s*)?#?\d+(?:\s*[-–]\s*\d+)?(?:\s*(?:,|and|un|и|&)\s*#?\d+(?:\s*[-–]\s*\d+)?)*\s*\.?\s*", re.I)
_ALL = ("all", "all rows", "everything", "every", "visi", "visas", "viss", "все", "всё", "*")


def numbered(text: str, count: int) -> list:
    """"2, 5-7" -> [1, 4, 5, 6]"""
    out = []
    for a, b in re.findall(r"(\d+)(?:\s*[-–]\s*(\d+))?", text):
        a, b = int(a), int(b or a)
        out += range(min(a, b) - 1, min(max(a, b), count))
    return [i for i in dict.fromkeys(out) if 0 <= i < count]


def found(texts: list, words: str, strict: bool = False) -> list:
    """The rows that are meant. Words have to begin a word of the row. With a typing mistake the closest ones count."""
    words = str(words or "").strip()
    if words.lower().strip(" .") in _ALL:
        return list(range(len(texts)))
    if _NUMBERS.fullmatch(words) and (hits := numbered(words, len(texts))):
        return hits
    out, bare = [], [f" {plain(t)} " for t in texts]
    for one in re.split(r"[;\n]|,(?!\d)", words):
        want = plain(one)
        if not want:
            continue
        hits = [i for i, t in enumerate(bare) if f" {want} " in t] or [i for i, t in enumerate(bare) if f" {want}" in t]
        if not hits:
            parts = [w for w in want.split() if len(w) > 2 or w.isdigit()]
            hits = [i for i, t in enumerate(bare) if parts and all(f" {w[:max(4, len(w) - 2)]}" in t for w in parts)]         # "Rimi veikala" is "Rimi veikals"
        if not hits and not strict and len(want) > 3 and not re.search(r"\d", want):
            known = {w: i for i, t in enumerate(bare) for w in t.split()}
            close = {m for w in want.split() if len(w) > 3 for m in difflib.get_close_matches(w, known, 2, 0.76)}
            hits = [i for i, t in enumerate(bare) if any(f" {m} " in t for m in close)]
        out += hits
    return sorted(dict.fromkeys(out))


def sign(value) -> str:
    """An amount for the model: -1250.40"""
    return "?" if value is None else f"{value:.2f}"


def rows_of(talk: Talk, a: dict) -> list:
    hits = found(talk.rows, a.get("rows"))
    if not hits:
        raise UserError(f"Nothing in the list fits “{line(a.get('rows'), 60)}”.")
    return hits


def named(talk: Talk, hits: list, most: int = 3) -> str:
    """How the rows are called in the answer."""
    names = list(dict.fromkeys(talk.rows[i].split(" | ")[0] for i in hits))
    return ", ".join(line(n, 40) for n in names[:most]) + (f" +{len(names) - most}" if len(names) > most else "")


# what the columns are called in the window
FIELD = {"supplier": "Supplier", "reg": "Reg. No.", "number": "Number", "date": "Date", "due": "Due", "net": "Net", "vat": "VAT", "total": "Total", "currency": "Currency", "shop": "Shop", "what": "What", "paid": "Paid by", "who": "Partner", "category": "Category"}


# ── what tables have in common ───────────────────────────────────────────────────────────────────
HOW = ("sum", "number", "largest", "smallest", "average")


def day(text) -> str:
    """A date as the model writes it: 2025-03-12, 03.2025, March is not known here."""
    text = line(text, 40)
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?", text):
        y, mo, d = int(m[1]), int(m[2]), int(m[3] or 1)
    elif m := re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})\.?", text):
        y, mo, d = int(m[3]), int(m[2]), int(m[1])
    else:
        return ""
    try:
        return datetime.date(y, mo, d).isoformat()
    except ValueError:
        return ""


def count(rows: Callable, amounts: list, currency: str = "", extra: dict | None = None) -> Do:
    """"How much did we pay to Rimi in March?" rows(state) -> [{"text", "date", "amounts": {name: value}, **extra}]"""
    extra = extra or {}

    def run(state, a):
        all_, col = rows(state), a.get("amount") if a.get("amount") in amounts else amounts[0]
        words = line(a.get("rows"), 200)
        hits = [all_[i] for i in found([r["text"] for r in all_], words)] if words and words.lower() not in _ALL else all_
        for k in extra:
            if a.get(k) and a[k] != "any":
                hits = [r for r in hits if r.get(k) == a[k]]
        start, end = day(a.get("from")), day(a.get("to"))
        if start:
            hits = [r for r in hits if (r["date"] or "") >= start]
        if end:
            hits = [r for r in hits if r["date"] and r["date"] <= end]
        have = [r for r in hits if r["amounts"].get(col) is not None]
        if not hits:
            raise UserError("Nothing in the list fits that question.")
        when = f" ({'.'.join(reversed(start.split('-'))) if start else '…'} – {'.'.join(reversed(end.split('-'))) if end else '…'})" if start or end else ""
        head = f"{words}: " if words and words.lower() not in _ALL else ""
        many_ = "1 row" if len(have or hits) == 1 else f"{len(have or hits)} rows"
        if a.get("how") == "number" or not have:
            return state, f"{head}{'1 row' if len(hits) == 1 else f'{len(hits)} rows'}{when}"
        values, unit = [r["amounts"][col] for r in have], f" {currency}" if currency else ""
        if a.get("how") in ("largest", "smallest"):
            r = (max if a["how"] == "largest" else min)(have, key=lambda r: abs(r["amounts"][col]))
            return state, f"{'Largest' if a['how'] == 'largest' else 'Smallest'}: {line(r['text'].split(' | ')[0], 60)}, {money(r['amounts'][col])}{unit}{', ' + '.'.join(reversed(r['date'].split('-'))) if r['date'] else ''}"
        if a.get("how") == "average":
            return state, f"{head}{many_}, {money(round(sum(values) / len(values), 2))}{unit}{when} on average"
        return state, f"{head}{many_}, together {money(round(sum(values), 2))}{unit}{when}"
    shape = ", ".join(['"rows":"rimi"', *(f'"{k}":"any"' for k in extra), '"from":""', '"to":""', '"how":"sum"', *([f'"amount":"{amounts[0]}"'] if len(amounts) > 1 else [])])
    fields = {"rows": WORD, **{k: {"enum": ["any", *v]} for k, v in extra.items()}, "from": WORD, "to": WORD, "how": {"enum": list(HOW)}, **({"amount": {"enum": amounts}} if len(amounts) > 1 else {})}
    return Do("count", 'answers how much or how many. "from" and "to" are dates like 2025-03-31 and stay empty when no time was named, "rows" is "all" when no name was', fields, run, shape)


def order(by: dict) -> Do:
    """by: {name: key(row)} for state["rows"]"""

    def run(state, a):
        if a.get("by") not in by:
            raise UserError("This is not possible here.")
        key = by[a["by"]]
        rows = sorted([r for r in state["rows"] if key(r) not in (None, "")], key=key, reverse=a.get("way") == "down")
        return {**state, "rows": rows + [r for r in state["rows"] if key(r) in (None, "")]}, f"Sorted: {FIELD.get(a['by'], a['by'])}"
    return Do("order", "sorts the list, up (A to Z, small to large, old to new) or down", {"by": {"enum": list(by)}, "way": {"enum": ["up", "down"]}}, run, f'"by":"{next(iter(by))}","way":"up"')


# ── a request ────────────────────────────────────────────────────────────────────────────────────
def _asks(desk: Desk, llm) -> Do:
    from .ask import _files, answer

    def run(state, a):
        got = answer(_files(desk), llm, line(a.get("question"), 1000), [])
        run.answer = got
        if not got["places"]:
            run.answer = None
            raise UserError("The file does not say this.")
        return state, ""
    run.answer = None
    return Do("ask", "looks a question up in the text of the file", {"question": WORD}, run, '"question":"..."')


def _list(talk: Talk, request: str, room: int) -> str:
    """The rows for the model. When they are too many, those that share words with the request come first."""
    lines = [f"{i}. {line(t, 150)}" for i, t in enumerate(talk.rows, 1)]
    if sum(map(len, lines)) + len(lines) <= room:
        return "\n".join(lines)
    said = {w[:5] for w in plain(request).split() if len(w) > 2}
    near = [i for i, t in enumerate(talk.rows) if said & {w[:5] for w in plain(t).split()}]
    out, size = [], 0
    for i in [*near, *(i for i in range(len(lines)) if i not in set(near))]:
        if size + len(lines[i]) > room:
            break
        out.append(i)
        size += len(lines[i]) + 1
    return "\n".join([*(lines[i] for i in sorted(out)), f"({len(lines) - len(out)} more rows are not shown, but can be named by their words)"])


def _marked(state: dict, key: str) -> dict:
    """Every row gets its number of now, so "remove 2 and 5" still means the same rows after the first one is gone."""
    return {**state, key: [{**r, "_i": i} for i, r in enumerate(state[key])]} if key else state


def _bare(state: dict, key: str) -> dict:
    return {**state, key: [{k: v for k, v in r.items() if k != "_i"} for r in state[key]]} if key else state


def _now(state: dict, talk: Talk, words) -> str:
    """The rows that were meant, as numbers of the list as it is by now."""
    hits = found(talk.rows, words)
    if not hits or not talk.key:
        return ", ".join(str(i + 1) for i in hits) or str(words or "")
    at = {r["_i"]: n for n, r in reversed(list(enumerate(state[talk.key], 1))) if "_i" in r}
    if not any(i in at for i in hits):
        raise UserError("This row is not there any more.")
    return ", ".join(str(at[i]) for i in hits if i in at)


def run(desk: Desk, talk_of: Callable, state, request: str, earlier: list) -> tuple:
    """(new state, {"done", "failed", "answer", "quote", "page", "file"}). talk_of(state) -> Talk, asked again after every action, because rows move."""
    llm, talk = desk.need_model(), talk_of(state)
    dos = [*talk.dos, *([_asks(desk, llm)] if talk.file else [])]
    kinds = [*(obj(do={"const": d.name}, **d.fields) for d in dos), obj(do={"const": "cannot"}, why=WORD)]
    told = "\n".join(f"- {{\"do\":\"{d.name}\"{',' if d.shape else ''}{d.shape}}} {d.text}" for d in dos)
    before = "".join(f"EARLIER REQUEST: {e['text'][:200]}\nDONE: {'; '.join(e['done'])[:200] or e['answer'][:200] or '-'}\n" for e in earlier[-3:])
    rest = f"{talk.about}\n{talk.more}\n\nACTIONS\n{told}\n- {{\"do\":\"cannot\",\"why\":\"...\"}} when nothing else fits\n\n{before}TODAY: {datetime.date.today().isoformat()}\nREQUEST: {request}\n\nJSON shape: {{\"actions\":[{{\"do\":\"...\"}}]}}"
    room = max(800, int((min(llm.context_tokens, 40_000) - 900) * 2.3) - len(rest) - len(SYSTEM))
    listed = f"LIST\n{_list(talk, request, room)}\n\n" if talk.rows else ""
    desk.say(0.5, "Reading your request")
    data = llm.complete_json(SYSTEM, listed + rest, 700, obj(actions=many({"oneOf": kinds}, MOST, 1)))
    out = {"done": [], "failed": [], "answer": "", "quote": "", "page": None, "file": ""}
    actions = [a for a in data.get("actions", []) if isinstance(a, dict)] if isinstance(data, dict) else []
    names, seen, state = {d.name for d in dos}, [], _marked(state, talk.key)
    for a in actions[:MOST]:
        if desk.stopped():
            break
        if a in seen:                                           # a model that goes in circles
            continue
        seen.append(a)
        if a.get("do") not in names:
            if a.get("do") == "cannot" and not out["answer"]:
                out["answer"] = line(a.get("why"), 400)
            continue
        dos = [*talk_of(state).dos, *(d for d in dos if d.name == "ask")]
        d = next((d for d in dos if d.name == a["do"]), None)
        try:
            if d is None:
                raise UserError("This is not possible here.")
            given = {k: v for k, v in a.items() if k != "do"}
            if "rows" in given and d.name != "count":
                given["rows"] = _now(state, talk, given["rows"])
            state, text = d.run(state, given)
            if text:
                out["done"].append(text)
        except (UserError, LLMError) as e:
            out["failed"].append(str(e))
        got = getattr(d.run, "answer", None) if d else None
        if got:
            p = (got["places"] or [{"quote": "", "page": None, "file": ""}])[0]
            out.update(answer=got["answer"], quote=p["quote"], page=p["page"], file=p["file"])
            d.run.answer = None
    if not any((out["done"], out["failed"], out["answer"])):
        out["failed"].append("The AI did not find out what to do. Say it in other words.")
    return _bare(state, talk.key), out


# ── checks and comparisons, which are no helpers ─────────────────────────────────────────────────
def of_audit(audit: dict, look: Callable = None) -> Callable:
    """state: {"okay": [keys], "doubts": what the model found}. look: reads the text for sentences that contradict each other"""
    found_ = audit["findings"]
    texts = [f"{f['title']} | {f.get('text') or ''}" for f in found_]

    def talk_of(state) -> Talk:
        def right(state, a):
            hits = [i for i in rows_of(told, a) if found_[i].get("key")]
            return {**state, "okay": [*state["okay"], *(k for i in hits if (k := found_[i]["key"]) not in state["okay"])]}, f"Marked as right: {named(told, hits)}"

        def clash(state, a):
            pairs = look()
            return {**state, "doubts": pairs}, f"Places that may contradict each other: {len(pairs)}" if pairs else "The AI found no sentences that contradict each other"
        about = f"What changed between two files: {' and '.join(audit['names'])}." if audit.get("names") else "Mistakes found in a report by its own numbers."
        told = Talk(about, texts, [] if audit.get("names") else [Do("right", "says that findings are right as they are, so they leave the list", {"rows": WORD}, right, '"rows":"2"'), *([Do("clash", "reads the whole text and looks for sentences that contradict each other", {}, clash)] if look else [])])
        return told
    return talk_of
