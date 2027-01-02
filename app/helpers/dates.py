"""Dates and deadlines of contracts and letters, with the sentence they stand in, as entries for a calendar. The dates are found by
their form. The model only gives them a short name, and that may hold no number the sentence does not have."""
import datetime
import hashlib
import re
from pathlib import Path

from ..convert import workbook
from ..summarize.verify import numbers_in
from ..llm.base import LLMError
from ..util import UserError, file_name
from .ask import Files, _files
from .base import WORD, Col, Desk, Made, line, many, obj, table_sheet
from .talk import Do, Talk, named, rows_of
from .invoices import days
from .words import DATES

MOST = 300
_DEADLINE = re.compile(r"līdz|termiņ|ne vēlāk|beidz|spēkā|jāiesniedz|jāsamaksā|jānomaksā|apmaks|pagarin|uzteik|atkāp|due|until|\bby\b|deadline|expir|no later|terminat|ends?\b|valid|renew|pay(?:able|ment)|до\b|срок|не позднее|истека|оканчива|действ|оплат|frist|spätestens|bis zum", re.I)
_MONTHLY = [re.compile(p, re.I) for p in (r"(?:katra|katru|ik) mēneš\w*\s+(\d{1,2})\.\s?(?:datum\w*)?", r"(\d{1,2})\.\s?datum\w*\s+(?:katru|katrā|ik) mēnes\w*", r"līdz (?:tekošā |kārtējā |nākamā )?mēneša (\d{1,2})\.", r"(\d{1,2})(?:st|nd|rd|th)?(?: day)? of (?:each|every|the following) month",
                                          r"до (\d{1,2})[- ]?(?:го)? числа (?:каждого|следующего|текущего)?\s?месяца", r"(?:ежемесячно|каждый месяц) (?:до )?(\d{1,2})")]
_LAW = re.compile(r"noteikum\w* nr|likum\w*|regulation|directive|\blaw\b|закон|постановлен", re.I)

SYSTEM = """You give short names to dates from contracts and letters, for a calendar.
Rules:
- Every line has a number and the sentence with the date.
- "name": what happens or has to be done on that day, at most 7 words, in the language of the sentence. No dates in it.
- "matters": "yes" when somebody has to do something or something begins or ends on that day, "no" for dates of laws, birthdays or the date a paper was written.
- Reply with ONE JSON object only."""


def _sentences(text: str) -> list:
    return [x.strip() for x in re.split(r"(?:(?<=[^\d\s][.!?])|(?<=\d{4}\.))\s+(?=[^\W\d_a-zā-ž])|\n", text) if x.strip()]


def _found(f: Files, today: datetime.date) -> list:
    out, seen, heading = [], set(), ""
    for b in f.doc.blocks:
        if b.kind == "heading":
            heading = line(b.text, 90)
        texts = _sentences(b.text) if b.text else [" | ".join(c for c in r if c) for r in b.rows]
        for s in texts:
            hits = [(d.isoformat(), 0) for _, d in days(s)]
            hits += [("", int(m[1])) for p in _MONTHLY for m in p.finditer(s) if 1 <= int(m[1]) <= 31]
            for day, monthly in dict.fromkeys(hits):
                if (day, monthly, s) in seen or len(out) >= MOST:
                    continue
                seen.add((day, monthly, s))
                near = day >= (today - datetime.timedelta(days=1)).isoformat() if day else True
                out.append({"date": day, "monthly": monthly, "text": line(s, 500), "heading": heading, "name": "", "off": not (near and (monthly or bool(_DEADLINE.search(s)) or not _LAW.search(s))), "deadline": bool(monthly or _DEADLINE.search(s))})
    return out


def _named(llm, rows: list, say, stopped):
    for at in range(0, len(rows), 15):
        if stopped():
            break
        part = rows[at:at + 15]
        say(0.6 + 0.35 * at / len(rows), f"Naming the dates ({at} of {len(rows)})")
        lines = "\n".join(f"{i}. {r['text'][:300]} (date: {r['date'] or 'monthly'})" for i, r in enumerate(part, 1))
        try:
            data = llm.complete_json(SYSTEM, f"SENTENCES\n{lines}\n\nJSON shape: {{\"items\":[{{\"n\":1,\"name\":\"...\",\"matters\":\"yes\"}}]}}", 60 + 45 * len(part), obj(items=many(obj(n={"type": "integer"}, name=WORD, matters={"enum": ["yes", "no"]}), len(part))))
        except LLMError:                                # the sentence itself is a name too
            continue
        for x in data.get("items", []) if isinstance(data, dict) else []:
            if isinstance(x, dict) and isinstance(x.get("n"), int) and 1 <= x["n"] <= len(part):
                r, name = part[x["n"] - 1], line(x.get("name"), 90).rstrip(".").lstrip("•·-–— ")
                if name and numbers_in(name, [r["text"]]):
                    r["name"] = name
                if x.get("matters") == "no" and not r["deadline"]:
                    r["off"] = True


def _short(r: dict) -> str:
    """Without a model: the sentence itself, without its date."""
    text = re.sub(r"\s*\(?\d{1,2}[./]\d{1,2}[./]\d{4}\.?\)?|\d{4}\.\s?gada \d{1,2}\.\s?\w+", " …", r["text"])
    text = " ".join(text.split()).lstrip("•·-–— ")
    return text if len(text) <= 70 else text[:68].rsplit(" ", 1)[0] + " …"


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def read(desk: Desk) -> dict:
    f = _files(desk)
    rows = _found(f, datetime.date.today())
    if not rows:
        raise UserError("No dates were found in this file." if len(f.names) == 1 else "No dates were found in these files.")
    llm = desk.model()
    if llm is not None:
        _named(llm, [r for r in rows if not r["off"]] or rows[:30], desk.say, desk.stopped)
    for r in rows:
        r["name"] = r["name"] or _short(r)
        r["place"] = f.place(r["text"])
    return {"rows": sorted(rows, key=lambda r: (not r["monthly"], r["date"])), "before": 7, "ai": llm is not None}


def _fold(text: str) -> str:
    """Lines of a calendar file are at most 75 bytes long."""
    out, now = [], ""
    for c in text:
        if len((now + c).encode()) > 73:
            out.append(now)
            now = " "
        now += c
    return "\r\n".join([*out, now])


def _escaped(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _calendar(rows: list, before: int, source: str, stem: str) -> str:
    now = datetime.datetime.now(datetime.timezone.utc)
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Klade//Dates//EN", "CALSCALE:GREGORIAN"]
    for r in rows:
        if r["monthly"]:
            t = datetime.date.today()
            start = next(d for k in range(3) if (d := _month_day(t.year + (t.month - 1 + k) // 12, (t.month - 1 + k) % 12 + 1, r["monthly"])) >= t)
        else:
            start = datetime.date.fromisoformat(r["date"])
        place = r["place"]
        where = ", ".join(x for x in (place["file"], f"{source} {place['page']}" if place.get("page") else "") if x)
        out += ["BEGIN:VEVENT", f"UID:{hashlib.sha1((r['text'] + r['date'] + str(r['monthly']) + stem).encode()).hexdigest()[:24]}@klade", f"DTSTAMP:{now:%Y%m%dT%H%M%SZ}", f"DTSTART;VALUE=DATE:{start:%Y%m%d}", f"DTEND;VALUE=DATE:{start + datetime.timedelta(days=1):%Y%m%d}",
                *([f"RRULE:FREQ=MONTHLY;BYMONTHDAY={r['monthly'] if r['monthly'] <= 28 else -1}"] if r["monthly"] else []), f"SUMMARY:{_escaped(r['name'])}", f"DESCRIPTION:{_escaped(r['text'] + chr(10) + where)}", "TRANSP:TRANSPARENT",
                *(["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_escaped(r['name'])}", f"TRIGGER:-P{before}D", "END:VALARM"] if before else []), "END:VEVENT"]
    return "\r\n".join(map(_fold, [*out, "END:VCALENDAR"])) + "\r\n"


def _month_day(year: int, month: int, day: int) -> datetime.date:
    last = (datetime.date(year + month // 12, month % 12 + 1, 1) - datetime.timedelta(days=1)).day
    return datetime.date(year, month, min(day, last))


def build(desk: Desk, state: dict) -> Made:
    f, say, n = _files(desk), DATES[desk.lang], desk.cache.get("n", 0)
    used = [r for r in state["rows"] if not r["off"]]
    stem, extra, out = file_name(Path(f.names[0]).stem, "dates"), {}, None
    if used:
        out = desk.folder / f"dates{n}.ics"
        out.write_bytes(_calendar(used, state["before"], say["page"], stem).encode())
        table = [[datetime.date.fromisoformat(r["date"]) if r["date"] else None, r["name"], say["monthly"].format(day=r["monthly"]) if r["monthly"] else "", r["text"], r["place"]["file"], r["place"]["page"]] for r in used]
        made = [table_sheet(say["sheet"], [Col(say["date"], "date"), Col(say["name"], wide=44), Col(say["repeats"]), Col(say["text"], wide=70), Col(say["file"], wide=30), Col(say["page"], "number")], table)]
        workbook.write(made, xlsx := desk.folder / f"dates{n}.xlsx", say["sheet"])
        extra["xlsx"] = xlsx, f"{stem} - {say['sheet'].lower()}.xlsx"
    return Made({"rows": [{**r, "n": i} for i, r in enumerate(state["rows"])], "before": state["before"], "used": len(used), "ai": state["ai"], "names": f.names, "pages": f.pdf is not None, "leaves": len(f.pages.sizes) if f.pages else 0}, out, f"{stem}.ics" if out else "", "ics" if out else "", pdf=f.pdf, extra=extra)


def act(desk: Desk, state: dict, a: dict) -> dict:
    rows, n = [dict(r) for r in state["rows"]], a.get("n")
    if a["do"] == "before" and isinstance(a.get("column"), int) and 0 <= a["column"] <= 90:
        return {**state, "before": a["column"]}
    if not isinstance(n, int) or not 0 <= n < len(rows):
        raise UserError("This is not possible here.")
    if a["do"] == "off":
        rows[n]["off"] = not rows[n]["off"]
    elif a["do"] == "text" and (text := line(a.get("text"), 120)):
        rows[n].update(name=text, off=False)
    elif a["do"] == "date":
        found = days(line(a.get("text"), 40))
        if not found:
            raise UserError("Write the date like 31.12.2025.")
        rows[n].update(date=found[0][1].isoformat(), monthly=0, off=False)
    else:
        raise UserError("This is not possible here.")
    return {**state, "rows": rows}

# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    def switch(off):
        def run(state, a):
            hits = rows_of(told, a)
            return {**state, "rows": [{**r, "off": off} if i in hits else r for i, r in enumerate(state["rows"])]}, f"{'Left out' if off else 'In the calendar'}: {named(told, hits)}"
        return run

    def name(state, a):
        hits, text = rows_of(told, a), line(a.get("name"), 120)
        if len(hits) != 1 or not text:
            raise UserError("Say which one row is meant.")
        return act(desk, state, {"do": "text", "n": hits[0], "text": text}), f"New name: {text}"

    def date(state, a):
        hits = rows_of(told, a)
        if len(hits) != 1:
            raise UserError("Say which one row is meant.")
        new = act(desk, state, {"do": "date", "n": hits[0], "text": str(a.get("date", ""))})
        return new, f"{named(told, hits)}: {'.'.join(reversed(new['rows'][hits[0]]['date'].split('-')))}"

    def remind(state, a):
        days_ = a.get("days")
        return act(desk, state, {"do": "before", "column": days_ if isinstance(days_, int) else -1}), f"Reminder {days_} days before"

    def fresh(state, a):
        found_, text = days(line(a.get("date"), 40)), line(a.get("name"), 120)
        if not found_ or not text:
            raise UserError("Write the date like 31.12.2025.")
        row = {"date": found_[0][1].isoformat(), "monthly": 0, "text": text, "heading": "", "name": text, "off": False, "deadline": True, "place": {"quote": text, "file": "", "page": None, "leaf": None, "box": None, "heading": ""}}
        return {**state, "rows": sorted([*state["rows"], row], key=lambda r: (not r["monthly"], r["date"]))}, f"Added: {text}"
    told = Talk("Dates from contracts and letters, for a calendar.", [f"{r['name']} | {r['date'] or 'every month, day ' + str(r['monthly'])} | {line(r['text'], 80)}{' | LEFT OUT' if r['off'] else ''}" for r in state["rows"]],
                [Do("off", "leaves dates out", {"rows": WORD}, switch(True), '"rows":"2"'), Do("on", "takes dates in again", {"rows": WORD}, switch(False), '"rows":"2"'), Do("name", "gives one date another name", {"rows": WORD, "name": WORD}, name, '"rows":"1","name":"..."'),
                 Do("date", "changes the day of one row", {"rows": WORD, "date": WORD}, date, '"rows":"1","date":"31.12.2025"'), Do("remind", "reminds so many days before", {"days": {"type": "integer"}}, remind, '"days":14'),
                 Do("add", "adds a date of the user", {"name": WORD, "date": WORD}, fresh, '"name":"...","date":"31.12.2025"')], key="rows")
    return told
