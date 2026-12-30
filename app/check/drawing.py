"""The notes of a circuit diagram against its lines: "R3 sets the input current limit", but the pin ILIM goes to R1. What a word like "reset" or
"charge current" is called on a pin is always the same few names, so Klade finds that without a model. The model reads the other notes, with the
connections of the parts they name beside them."""
import re
from collections import defaultdict

from ..llm.base import LLMError
from ..readers.circuit import CHIP, GROUND, POWER
from .rules import LOOK, Check

CLAIM = """You compare a note on a circuit diagram with its connections. The CONNECTIONS were read from the lines of the drawing by a program, so they are right. The note was written by a person and can be wrong.
- "note_says": what the note says about the parts or pins it names, in a few words.
- "drawing_says": what the connections say about the same parts or pins, in a few words.
- "fits": "no" only when the connections show that the note is wrong, for example because another part is connected there. "yes" when they agree. "unclear" when connections cannot tell, as with colors, plugs, amounts and what is only planned.
- "part": the part or pin of the note that is wrong, copied from the note.
- "why": one short sentence that says what does not fit. Use only names that stand in the note or in the connections.
Know that EN of a microcontroller is its reset, and IO0 or BOOT is for programming it.
Reply with ONE JSON object only."""

CONFIRM = """Somebody says that a note on a circuit diagram is wrong. You decide whether that is so. The CONNECTIONS are right.
- "note_can_be_right": "yes" when there is any way to read the note so that it fits the connections, or when connections cannot tell. "no" only when it is wrong for sure.
Reply with ONE JSON object only."""

MOST = 24                                       # notes the model reads
_REF = re.compile(r"(?<![\w.\-/])([A-Z]{1,4})(\d{1,3})(?![\w\-/]|\.\d)")
_PIN = re.compile(r"(?<![\w.\-])[A-Z]{1,6}\d{1,3}(?![\w\-]|\.\d)")
# what a note calls it, and the names of pins and lines for it
_FOR = [(re.compile(a, re.I), re.compile(rf"[~/#]?N?_?(?:{b})(?:_?[NB#])?\Z", re.I)) for a, b in (
    (r"\breset\b|atiestat\w*|restart\w*|сброс\w*|перезагруз\w*", r"RE?SE?T\w{0,3}|MCLR|CHIP_PU"),
    (r"boot(?:loader)? (?:button|switch|jumper|mode|pin)|(?:programming|download|flash) (?:button|switch|jumper|mode)|programmēšanas (?:pog|režīm|slēdz)\w*|(?:кнопк|режим)\w* (?:загрузк|прошивк|программирован)\w*", r"BOOT\d?|IO0|GPIO0"),
    (r"input (?:current )?limit|ieejas strāvas (?:ierobežo|limit)\w*|(?:ограничени|предел|лимит)\w* входного тока", r"I?ILIM\d?|IINDPM|IINLIM|ILIM_?HIZ|IN_?LIM"),
    (r"charg(?:e|ing) current|uzlādes strāv\w*|lādēšanas strāv\w*|ток\w* заряда", r"ICHG|ISET\d?|ICHGSET|I_?CHARGE"),
    (r"output voltage|izejas spriegum\w*|выходн\w+ напряжени\w*", r"V?FB\d?|ADJ|FEEDBACK"),
    (r"charg(?:e|ing) (?:status|state|indicator)|uzlādes (?:stāvok|indik)\w*|(?:индикатор|состояни)\w* заряда", r"STAT\d?|CHRG|CHG"),
)]
_AMOUNT = re.compile(r"(\d+(?:[.,]\d+)?)\s*([pnuµμmkKMGR]?)(\d{0,2})\s*(?:Ω|ohms?|F|H)?(?![\w.])")
_SIZE = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "": 1, "R": 1, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}


_FREE = re.compile(r"\b(?:free|unused|spare|general(?:[- ]purpose)? (?:I/?O|pins?)|any purpose|(?:broken|brought) out|not (?:used|connected)|unconnected|available)\b|(?<!\w)(?:brīv\w*|neizmanto\w*|nav (?:izmantot|pievienot|savienot)\w*|izvest\w*|свободн\w*|выведен\w*|не (?:использ|подключ|занят)\w*|незанят\w*)", re.I)
_ENGLISH = re.compile(r"\b(?:the|and|are|is|was|were|not|but|while|says|has|have)\b", re.I)


def speaks(text: str, language: str) -> bool:
    """False when a model has answered in another language than it was asked to"""
    russian = len(re.findall("[а-яё]", text, re.I)) > len(re.findall(r"[^\W\d_]", text)) / 3
    return not text or russian == (language == "Russian") and not (language == "Latvian" and _ENGLISH.search(text))


def amount(text: str):
    """"4k7" and "4.7 kΩ" are the same. None when it is no value of a part"""
    m = _AMOUNT.match(text.strip())
    if not m or m[3] and not m[2]:
        return None
    return float(f"{m[1].replace(',', '.')}{'.' + m[3] if m[3] else ''}") * _SIZE[m[2]]


class Drawing:
    def __init__(self, plan):
        self.plan, self.known, self.nets, self.pins = plan, {ref: (what, page) for ref, what, page in plan.everything()}, defaultdict(list), defaultdict(list)
        for net in plan.nets:
            for ref in dict.fromkeys([*(p.ref for p, _ in net.pins), *net.others]):
                self.nets[ref].append(net)
        for p in plan.chips:
            for q in p.pins:
                for name in q.name.split("/"):
                    if name and not name.isdigit():
                        self.pins[name.strip("#~")].append((p, q))
        self.prefixes = defaultdict(int)
        for ref in self.known:
            if m := re.fullmatch(r"([A-Z]+)\d+", ref):
                self.prefixes[m[1]] += 1

    # ── in words ─────────────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _pin(p, q) -> str:
        name = q.name.split("/")[0].split("(")[0]
        return f"{p.ref} {name}" if name and name != q.number else f"{p.ref} {q.number or name}"

    def state(self, p, q) -> str:
        """busy: something else is on its line. named: only a name, the line ends there. open: marked with a cross. Empty when the drawing does not say"""
        lines, others = self.plan.goes_to(p, q)
        if others or any(GROUND.fullmatch(x) or POWER.fullmatch(x) for x in lines):
            return "busy"
        return "named" if lines else "open" if q.open else ""

    def _line(self, net, but: str) -> str:
        """What a part is connected to by one line"""
        if any(GROUND.fullmatch(n) or POWER.fullmatch(n) for n in net.names):
            return " / ".join(net.names)
        there = [self._pin(p, q) for p, q in net.pins if p.ref != but and CHIP.fullmatch(p.ref)] or [self._pin(p, q) for p, q in net.pins if p.ref != but] or [x for x in net.others if x != but]
        there = list(dict.fromkeys(there))[:3]
        name = " / ".join(net.names)
        return f"{name} ({', '.join(there)})" if name and there else name or ", ".join(there)

    def to(self, ref: str) -> str:
        supply = lambda net: any(GROUND.fullmatch(n) or POWER.fullmatch(n) for n in net.names)
        return ", ".join(dict.fromkeys(x for net in sorted(self.nets[ref], key=supply) if (x := self._line(net, ref))))[:260]

    def about(self, ref: str) -> str:
        """One part and everything it is connected to, or one pin of a chip"""
        if ref in self.known:
            what = self.known[ref][0]
            return f"{ref}{f' ({what})' if what else ''} \u2013 {self.to(ref) or '?'}"
        p, q = self.pins[ref][0]
        names, others = self.plan.goes_to(p, q, 4)
        return f"{self._pin(p, q)} \u2013 {': '.join(x for x in (' / '.join(names), ', '.join(others)) if x) or 'not connected'}"

    def told(self, ref: str) -> str:
        """The same for the model. A name behind a pin looks like something that is connected there"""
        if ref in self.known:
            return self.about(ref)
        p, q = self.pins[ref][0]
        kind = self.state(p, q)
        return self.about(ref) if kind == "busy" else f"{self._pin(p, q)} \u2013 {self.nothing(p, q)}"

    def nothing(self, p, q) -> str:
        names = " / ".join(self.plan.goes_to(p, q)[0])
        return f"nothing is connected, its line only has the name {names}" if names else "nothing is connected"

    def side(self, ref: str) -> dict:
        """The drawing as one of the two places of a finding"""
        part = ref if ref in self.known else self.pins[ref][0][0].ref
        page, box = self.plan.spots.get(part, (self.known.get(part, ("", None))[1], None))
        return {"quote": self.about(ref), "place": "", "src": -1, "page": page, "mark": "", "box": box}

    # ── what a note names ────────────────────────────────────────────────────────────────────────
    def named(self, note: str) -> list:
        """[(name, begin, end)] of the parts in a note, in their order"""
        out = [(m[0], m.start(), m.end()) for m in re.finditer(r"(?<![\w.\-/])[A-Z][\w ]{0,14}\d{1,3}(?![\w\-/]|\.\d)|(?<![\w.\-/])[A-Z]{2,5}(?![\w\-/])", note) if m[0] in self.known]
        have = [(a, b) for _, a, b in out]
        out += [(m[0], m.start(), m.end()) for m in _REF.finditer(note) if m[0] in self.known and not any(a <= m.start() < b for a, b in have)]
        return sorted(out, key=lambda x: x[1])

    def named_pins(self, note: str) -> list:
        return [n for n in dict.fromkeys(_PIN.findall(note)) if n in self.pins and n not in self.known]


# ── the rules ────────────────────────────────────────────────────────────────────────────────────
def notes(check: Check) -> list:
    """[(text, heading, piece)]"""
    out, heading = [], ""
    for p in check.content.pieces:
        if p.kind in ("heading", "title"):
            heading = " ".join(p.text.split())[:120]
        elif p.kind in ("text", "bullet") and p.text:
            out.append((" ".join(p.text.split()), heading, p))
    return out


def _other_parts(d: Drawing, note: str) -> list:
    """[(the part of the note, the one that is connected there, the pin)]"""
    out, some = [], d.named(note)
    refs = [(r, a, b) for r, a, b in some if re.fullmatch(r"[A-Z]+\d+", r)]
    for called, pin in _FOR:
        for m in called.finditer(note):
            before = [i for i, (_, _, b) in enumerate(refs) if b <= m.start() and m.start() - b <= 60 and not re.search(r"[.!?;]\s", note[b:m.start()])]
            after = [i for i, (_, a, _) in enumerate(refs) if m.end() <= a <= m.end() + 25 and re.fullmatch(r"[\s:=–-]*(?:is|are|with|by|button|switch|resistor|jumper|set by|ar|ir|poga|slēdzis|rezistors|кнопка|резистор|это|\s)*[\s:=–-]*", note[m.end():a])]
            if not before and not after:
                continue
            i = before[-1] if before else after[0]
            group = [refs[i]]
            while i and re.fullmatch(r"\s*(?:,|/|&|and|un|и)\s*", note[refs[i - 1][2]:refs[i][1]]):
                i -= 1
                group.insert(0, refs[i])
            family = re.match(r"[A-Z]+", group[-1][0])[0]
            lines = [n for n in d.plan.nets if any(pin.match(x) for x in n.names) or any(pin.match(x) for p, q in n.pins if CHIP.fullmatch(p.ref) for x in q.name.split("/"))]
            lines = [n for n in lines if not any(GROUND.fullmatch(x) or POWER.fullmatch(x) for x in n.names)]
            there = list(dict.fromkeys(r for n in lines for r in [*n.others, *(p.ref for p, _ in n.pins)] if re.fullmatch(family + r"\d+", r)))
            if not there or len(there) > 2 or {r for r, _, _ in refs} & set(there):
                continue
            net = next(n for n in lines if there[0] in n.others or any(p.ref == there[0] for p, _ in n.pins))
            at = next((d._pin(p, q) for p, q in net.pins if CHIP.fullmatch(p.ref)), "") or net.names[0]
            out.append((" / ".join(r for r, _, _ in group), " / ".join(there), at, group[-1][0], there[0]))
            break                                               # the same is said once more in the next line
    return list(dict.fromkeys(out))


def _busy_pins(d: Drawing, note: str) -> list:
    """Pins that are told in one breath, and one of them is in use while the others are free: [(pin, the free ones, another free one or "")]"""
    names = d.named_pins(note)
    if len(names) < 3:
        return []
    chip = max((p for n in names for p, _ in d.pins[n]), key=lambda c: sum(any(p is c for p, _ in d.pins[n]) for n in names))
    state = {}
    for name, some in d.pins.items():
        for p, q in some:
            if p is chip:
                state[name] = d.state(p, q)
    kind = max(("named", "open"), key=lambda k: sum(state.get(n) == k for n in names))       # a line with a name that ends nowhere, or a cross
    free, busy = [n for n in names if state.get(n) == kind], [n for n in names if state.get(n) == "busy"]
    if len(free) < 2 or not busy or len(busy) >= len(free):
        return []
    family = re.match(r"[A-Z]+", free[0])[0]
    more = [n for n, s in state.items() if s == kind and n not in names and re.fullmatch(family + r"\d+", n)]
    return [(n, free, more[0] if len(more) == 1 and len(busy) == 1 else "") for n in busy]


def _lost(d: Drawing, note: str, told: dict) -> list:
    """Names of parts that are nowhere in the drawing"""
    kinds = " ".join(what for what, _ in d.known.values())
    out = []
    for m in _REF.finditer(note):
        if m[0] not in d.known and m[0] not in d.pins and d.prefixes[m[1]] >= 2 and m[0] not in kinds and not any(m[0] in n.names for n in d.plan.nets) and d.plan.words[m[0]] <= told.get(m[0], 0) and not re.match(r"\s*(?:19|20)\d\d", note[m.end():]):
            out.append(m[0])
    return list(dict.fromkeys(out))


def _values(d: Drawing, note: str) -> list:
    """[(part, value in the note, value in the drawing)]"""
    out = []
    for ref, _, b in d.named(note):
        m = re.match(r"\s*(?:is|=|:|\(|ir|\u2013|-)\s*(?:an? )?(\d+(?:[.,]\d+)?\s*[pnuµμkKM]\d{0,2}(?:Ω|ohms?|F|H)?|\d+(?:[.,]\d+)?\s*(?:Ω|ohms?|R\d{0,2}))(?![\w.])", note[b:])
        if m and d.known[ref][0]:
            said, drawn = amount(m[1]), amount(d.known[ref][0])
            if said is not None and drawn is not None and abs(said - drawn) > 1e-6 * max(said, drawn):
                out.append((ref, m[1].strip(), d.known[ref][0]))
    return out


def compare(check: Check):
    """Adds what the rules find to a check"""
    d, all_ = Drawing(check.content.plan), notes(check)
    told = defaultdict(int)
    for note, _, _ in all_:
        for w in re.findall(r"[^\s,;:()]+", note):
            told[w.strip(".!?")] += 1
    for note, heading, p in all_:
        some = d.named(note)
        check.count("drawn", bool(some or d.named_pins(note)))

        def add(kind, side, **values):
            check.add(LOOK, kind, heading, note, p.src, p.page, pair=side and d.side(side), **values)       # noqa: B023
        for a, b, at, one, other in _other_parts(d, note):
            add("other_part", other, a=a, b=b, pin=at, to=d.to(one) or "?")
        for a, free, c in _busy_pins(d, note):
            to = d.about(a).split(" \u2013 ", 1)[1]
            add("other_pin", a, a=a, to=to, b=", ".join(free), c=c) if c else add("pin_busy", a, a=a, to=to, b=", ".join(free))
        for x in _lost(d, note, told):
            add("no_part", "", x=x)
        for ref, said, drawn in _values(d, note):
            add("other_value", ref, a=ref, x=said, y=drawn)


# ── the model ────────────────────────────────────────────────────────────────────────────────────
def _connections(d: Drawing, some: list, pins: list, pages: set) -> str:
    out = [d.about(r) + f" (page {d.known[r][1]})" for r in some] + [d.told(n) for n in pins]
    room = 4200
    for p in d.plan.chips:
        if p.page not in pages:
            continue
        lines = []
        for q in p.pins:
            names, others = d.plan.goes_to(p, q, 3)
            if q.name and d.state(p, q) == "named":
                lines.append(f"{q.name}: {'nothing' if set(names) <= set(q.name.split('/')) else 'nothing, only the name ' + ' / '.join(names)}")
            elif q.name and (names or others) and not any(GROUND.fullmatch(n) for n in names):
                lines.append(f"{q.name}: {' / '.join(names)}{' ' if names and others else ''}{', '.join(others)}")
        text = f"{p.ref} {p.kind} (page {p.page}) has the pins {'; '.join(lines)}"[:2400]
        if lines and room > len(text):
            room -= len(text)
            out.append(text)
    return "\n".join(out)


def ask(check: Check, llm, language: str, say, stopped) -> list:
    """What the model finds in the notes no rule has found something in: [{"a", "b", "why"}] as in clash.py"""
    d, out, failed = Drawing(check.content.plan), [], []
    (rules := Check(check.read)).drawing()
    done = {f.quote for f in rules.out}
    some = [(note, heading, p, refs, pins) for note, heading, p in notes(check) if note[:300] not in done and ((refs := list(dict.fromkeys(r for r, _, _ in d.named(note)))) or d.named_pins(note)) and ((pins := d.named_pins(note)) or True)][:MOST]
    fields = {"note_says": {"type": "string"}, "drawing_says": {"type": "string"}, "fits": {"enum": ["yes", "no", "unclear"]}, "part": {"type": "string"}, "why": {"type": "string"}}
    for i, (note, heading, p, refs, pins) in enumerate(some):
        if stopped():
            return []
        say(i / len(some), f"Comparing note {i + 1} of {len(some)} with the drawing")
        pages = {p.page, *(d.known[r][1] for r in refs)}
        told = f"CONNECTIONS\n{_connections(d, refs[:12], pins[:12], pages)}\n\nNOTE (page {p.page}{f', {heading}' if heading else ''})\n{note}"
        try:
            data = llm.complete_json(CLAIM, f"{told}\n\nWrite \"why\" in {language}.\n\nJSON shape: {{\"note_says\":\"...\",\"drawing_says\":\"...\",\"fits\":\"yes\",\"part\":\"\",\"why\":\"\"}}", 420, {"type": "object", "properties": fields, "required": list(fields)})
            if not isinstance(data, dict) or data.get("fits") != "no":
                continue
            name = str(data.get("part") or "").strip()
            part = next((r for r in (*refs, *pins) if r == name), None) or next((r for r in (*refs, *pins) if r in name), None)
            why = " ".join(str(data.get("why") or "").split())[:300]
            if part is None or part in pins and _FREE.search(note) and all(d.state(*d.pins[n][0]) != "busy" for n in pins):
                continue                                        # the note calls pins free, and they are
            sure = llm.complete_json(CONFIRM, f"{told}\n\nWHAT IS SAID AGAINST IT: {why or part}\n\nJSON shape: {{\"note_can_be_right\":\"yes\"}}", 60, {"type": "object", "properties": {"note_can_be_right": {"enum": ["yes", "no"]}}, "required": ["note_can_be_right"]})
        except LLMError as e:
            failed.append(e)
            continue
        if isinstance(sure, dict) and sure.get("note_can_be_right") == "no":
            known = {*_PIN.findall(told), *d.known}
            out.append({"a": {"text": note[:300], "row": False, "head": heading, "mark": note}, "b": {"text": d.about(part), "row": True, "head": "", "mark": "", "part": part}, "why": why if set(_PIN.findall(why)) <= known and speaks(why, language) else ""})        # a reason in another language still counts for the second look
    if some and len(failed) == len(some):
        raise failed[0]
    return out
