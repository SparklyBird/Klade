"""Commands in plain words for finished slides: "make the titles dark red", "shorten slide 4", "add a slide about energy".

The model only turns a request into actions from a fixed list. The app carries them out, so nothing can happen that is
not on that list. Text the model writes has to pass the same checks as the first draft: facts need a quote from the
report, and rewritten lines may only use numbers that were there before."""
import copy
import difflib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional

from PIL import ImageColor

from .content import APPENDIX_RE, Document
from .llm import LLM, LLMError
from .models import Format
from .render import Item, Plan, Section, designs, measure
from .render.plan import FORMS
from .render import colors as C
from .summarize import pictures as pics
from .summarize import tables
from .summarize.pipeline import _no_dot, _same_fact, _title, _title_of, parse_number
from .summarize.verify import SourceIndex, check_point, number_variants, numbers_in, tokens
from .util import UserError

if TYPE_CHECKING:
    from .attach import Attachment

PARTS = {"title": "Title", "text": "Text", "number": "Big number", "table": "Table", "chart": "Chart", "caption": "Caption"}
PROPERTIES = ["color", "size", "font", "bold", "italic", "underline", "align", "bar color", "header color"]
MOST_LINES = 12
MOST_FILES, MOST_SEEN = 6, 3                # attached files the model is told about, pictures it looks at in one go

SYSTEM = """You are the editor inside Klade, an app that makes slides. The user asks for a change to the finished slides. Answer with the list of actions that does exactly what was asked, nothing more. The app carries them out.

ACTIONS
- format: how text looks. slides: slide numbers, or "all". part: title, text, number, table, chart, caption, or "all". set: color, size, font, bold, italic, underline, align, "bar color" or "header color". value: a color as hex or English name; a size in points, "bigger" or "smaller"; a font name; "yes" or "no"; "left", "center" or "right". "default" takes a change back. One action for each property.
- text: puts words the user gave into a line. line "title", or a line number. The number after the last line adds a new line.
- rework: lets a writer change the wording: shorter, simpler, another language, another tone. what: lines, title or both. how: the instruction, in English.
- remove: takes lines off a slide.
- delete: deletes whole slides.
- move: puts a slide to another place. after: the slide it follows then. After slide 1 is the beginning, after the last one is the end.
- merge: puts the lines of several slides on the first of them.
- show: what stands beside the text: "none", "bar", "line", "pie" or "table" to turn a chart or table into another form, or the id of a picture or table of the report.
- arrange: how a slide is laid out. as: "cards", "rows", "columns", "figures" (big numbers), "keys" (numbers with their change), "lines" (number left, text right) or "list" for text. With a picture, chart or table: "left" or "right" is the side of the picture, "big" makes it larger, "below" puts the text under it.
- add: looks something up in the report and writes it. about: the topic, in the language of the report. slide: "new" or a slide number. after: the slide a new one follows. lines: how many facts.
- new: a new slide with words the user gave. show: a picture, chart or table on it, or "none".
- design: another built-in design.
- color: another main color for the built-in design: its shapes, headers and charts. value: hex or English name, "default" for the original one. For titles or text only, use format.
- follow: another slide of the example deck to copy the look from, or "mix" for all in turn.
- undo: takes the last change back.
- answer: the user asks a question about the report or the slides and wants no change.
- cannot: nothing above fits, or the request is unclear. why: one short sentence.

RULES
- "This slide", "here" or "it" means the slide that is open.
- "All slides" for a format is slides ["all"].
- Text in quotation marks is copied exactly.
- Never invent facts. For new facts use add, never text.
- Slide 1 is the cover.
- Requests come in any language.

EXAMPLES
make all titles dark red -> {"actions":[{"do":"format","slides":["all"],"part":"title","set":"color","value":"darkred"}]}
title here bold and bigger (slide 4 is open) -> {"actions":[{"do":"format","slides":["4"],"part":"title","set":"bold","value":"yes"},{"do":"format","slides":["4"],"part":"title","set":"size","value":"bigger"}]}
rename slide 3 to "Money" -> {"actions":[{"do":"text","slide":"3","line":"title","text":"Money"}]}
slide 5 is too long, make it shorter -> {"actions":[{"do":"rework","slides":["5"],"what":"lines","how":"Shorter, at most 9 words per line"}]}
translate everything to German -> {"actions":[{"do":"rework","slides":["all"],"what":"both","how":"Translate into German"}]}
delete slide 7 and put slide 9 right after the cover -> {"actions":[{"do":"delete","slides":["7"]},{"do":"move","slide":"9","after":"1"}]}
remove the second line on slide 6 -> {"actions":[{"do":"remove","slide":"6","lines":["2"]}]}
add a slide about staff after slide 4 -> {"actions":[{"do":"add","about":"staff, employees","slide":"new","after":"4","lines":"4"}]}
how much did the project cost? -> {"actions":[{"do":"answer","question":"how much did the project cost?"}]}"""

# Only sent when files are attached. Small models follow short instructions better.
FILES_SYSTEM = """

ATTACHED FILES
The user gave files, named f1, f2 and so on. "This picture", "the file" or "this" can mean the newest one.
- show: "f1" puts the attached picture beside the text. "f2.t1" is table 1 of file f2, shown as a chart when it can be one.
- add: from: "report" or the file to take the facts from. When a file is attached with the request, the user usually means that file.
- answer: from: "report", or the file the question is about. Also for "what is in this picture".
- style: file: an attached presentation whose look the slides should get.
- logo: file: a small picture for the same corner of every slide. "none" takes it away.
- For "use the colors of this picture" write a color action with the first color listed for that file.
{eyes}

EXAMPLES WITH FILES
put this picture on slide 3 -> {{"actions":[{{"do":"show","slide":"3","what":"f1"}}]}}
make a slide "Costs" with the table from this file after slide 5 -> {{"actions":[{{"do":"new","title":"Costs","lines":[],"after":"5","show":"f1.t1"}}]}}
add what this document says about safety after slide 2 -> {{"actions":[{{"do":"add","about":"safety","from":"f1","slide":"new","after":"2","lines":"4"}}]}}
what does the chart in this picture show? -> {{"actions":[{{"do":"answer","from":"f1","question":"what does the chart show?"}}]}}"""

EYES = "You can see the pictures that are attached to this request. Use what they show, but never guess what you cannot read."
NO_EYES = "You cannot see pictures yourself. You only know their name, size and colors. To find out what a picture shows, use answer or add with its file."

REQUEST = """{state}

{before}OPEN SLIDE: {open}

REQUEST: {request}

Reply with ONE JSON object only: {{"actions":[...]}}"""

REWORK_SYSTEM = """You change the wording of one slide.
Rules:
- Follow the instruction. Change nothing else.
- Keep every fact, name and number. Copy numbers exactly. Never add information.
- One line stays one line, in the same order.
- Lines are short statements for a slide, without a full stop.
- Reply with ONE JSON object only."""

ADD_SYSTEM = """You write facts for one slide from passages of a report.
Rules:
- Use ONLY what the passages say. Never add outside knowledge, estimates or conclusions.
- Each point is one statement of at most 22 words. It is read without the report, so name the thing instead of "it" or "this".
- "quote" is a fragment of at most 30 words, copied EXACTLY from the passages, character for character. It must support the point, with every number in it.
- A recommendation, plan or condition stays one.
- "title" says the main message in at most 8 words, without numbers.
- Reply with ONE JSON object only."""

SEE_SYSTEM = """You look at a picture for somebody who makes slides.
Rules:
- Say only what the picture really shows. Copy words and numbers from it exactly.
- What is too small or unclear to read, leave out. If the picture does not hold what is asked for, "found" is "no".
- Short statements without a full stop, in the language the user writes in.
- Reply with ONE JSON object only."""

ANSWER_SYSTEM = """You answer a question from passages of a report.
Rules:
- Use ONLY the passages. If they do not hold the answer, "found" is "no".
- "answer" is one or two short sentences in the language of the question. Copy numbers exactly.
- "quote" is the sentence of the passages that holds the answer, copied EXACTLY.
- Reply with ONE JSON object only."""


class Refused(Exception):
    """An action that cannot be done. The message is for the user."""


@dataclass
class Version:
    """Everything that makes up the finished slides. The history is a list of these."""
    plan: Plan
    design: str = ""
    follow: str = ""
    formats: dict = field(default_factory=dict)
    style: Optional[Path] = None
    style_key: str = ""

    def copy(self) -> "Version":
        return copy.deepcopy(self)              # pictures are bytes and stay shared


@dataclass
class Material:
    """The report behind the slides."""
    doc: Document
    index: SourceIndex
    pictures: list
    tables: list

    @classmethod
    def of(cls, doc: Document) -> "Material":
        return cls(doc, SourceIndex(doc), pics.collect(doc), tables.collect(doc, parse_number))


@dataclass
class Outcome:
    version: Optional[Version] = None           # None: the slides stay as they are
    undo: bool = False
    done: list = field(default_factory=list)
    failed: list = field(default_factory=list)
    answer: str = ""
    quote: str = ""
    page: Optional[int] = None
    file: str = ""                              # the attached file the quote is from
    touched: list = field(default_factory=list)      # sections that changed, to show them afterwards
    elsewhere: str = ""                         # another job of Klade that can do it


def _object(**fields) -> dict:
    return {"type": "object", "properties": fields, "required": list(fields)}


def _list(of, least=1, most=8) -> dict:
    return {"type": "array", "items": of, "minItems": least, "maxItems": most}


def actions_schema(slides: int, visuals: list, looks: list, files: tuple = (), decks: tuple = (), logos: tuple = (), logo: bool = False) -> dict:
    """The only things the model can write. Slide numbers that do not exist are not among them."""
    word, one = {"type": "string"}, {"enum": [str(n) for n in range(1, slides + 1)]}
    some, line = {"enum": ["all", *one["enum"]]}, {"enum": [str(n) for n in range(1, MOST_LINES + 1)]}
    kinds = {
        "format": dict(slides=_list(some, 1, 20), part={"enum": [*PARTS, "all"]}, set={"enum": PROPERTIES}, value=word),
        "text": dict(slide=one, line={"enum": ["title", *line["enum"]]}, text=word),
        "rework": dict(slides=_list(some, 1, 20), what={"enum": ["lines", "title", "both"]}, how=word),
        "remove": dict(slide=one, lines=_list(line)),
        "delete": dict(slides=_list(one, 1, 20)),
        "move": dict(slide=one, after=one),
        "merge": dict(slides=_list(one, 2, 5)),
        "show": dict(slide=one, what={"enum": ["none", "bar", "line", "pie", "table", *visuals]}),
        "add": dict(about=word, slide={"enum": ["new", *one["enum"]]}, after=one, lines={"enum": ["1", "2", "3", "4", "5", "6"]}),
        "new": dict(title=word, lines=_list(word, 0, 8), after=one, show={"enum": ["none", *visuals]}),
        "design": dict(name={"enum": list(designs.DESIGNS)}), "color": dict(value=word),
        "arrange": dict(slide=one, **{"as": {"enum": list(FORMS)}}),
        "undo": {}, "answer": dict(question=word), "cannot": dict(why=word)}
    if looks:
        kinds["follow"] = dict(slide={"enum": [*looks, "mix"]})
    if files:
        for name in ("add", "answer"):
            kinds[name] = {**kinds[name], "from": {"enum": ["report", *files]}}
    if decks:
        kinds["style"] = dict(file={"enum": list(decks)})
    if logos or logo:
        kinds["logo"] = dict(file={"enum": ["none", *logos]})
    return _object(actions=_list({"oneOf": [_object(do={"const": name}, **fields) for name, fields in kinds.items()]}))


def _color(value: str) -> str:
    """'dark red', '#C00', 'C00000' -> 'C00000'"""
    text = value.strip().lower().replace("grey", "gray")
    for v in (text, text.replace(" ", ""), "#" + text, text.replace("bright ", "").replace("deep ", "dark").replace(" ", "")):
        try:
            return "".join(f"{x:02X}" for x in ImageColor.getrgb(v)[:3])
        except ValueError:
            continue
    raise Refused(f"I do not know the color \"{value[:40]}\". Try a name like \"dark blue\" or a code like #1F4E79.")


_WITH_SIZE = re.compile(r"(.*?[^\W\d].*?)[\s,]+(?:size\s*)?(\d{1,3}(?:[.,]\d)?)\s*(?:pt|points?)?\W*", re.I)


def _font_size(value: str) -> tuple:
    """"Arial 10" is a font and a size, "Bodoni 72" can be the name of one. (font, points or None)"""
    both = _WITH_SIZE.fullmatch(value.strip().strip("\"'"))
    if not both or value.strip().lower() in {f.lower() for f in measure.families()}:
        return _font(value), None
    return _font(both[1]), float(both[2].replace(",", "."))


def _font(value: str) -> str:
    known = {f.lower(): f for f in measure.families()}
    name = value.strip().strip("\"'").lower()
    if not known or name in known:
        return known.get(name, value.strip()[:64])
    near = difflib.get_close_matches(name, list(known), 1, 0.86) or sorted((k for k in known if k.startswith(name)), key=len)
    if not near:
        raise Refused(f"The font \"{value[:40]}\" is not installed on this PC.")
    return known[near[0]]


def _numbers(keys) -> str:
    """[2, 3, 4, 7] -> 'slides 2-4 and 7'"""
    runs = []
    for n in sorted(set(keys)):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    words = [w for a, b in runs for w in ([f"{a}-{b}"] if b > a + 1 else [str(a)] if a == b else [str(a), str(b)])]
    return ("slide " if len(runs) == 1 and runs[0][0] == runs[0][1] else "slides ") + (", ".join(words[:-1]) + " and " + words[-1] if len(words) > 1 else words[0])


def _upper(text: str) -> str:
    return text[:1].upper() + text[1:]


def passages(material: Material, query: str, room: int) -> str:
    """The parts of the report that speak about something, in their own order. Rare words count more than common ones."""
    blocks, wanted = material.doc.blocks, {t[:5] for t in tokens(query) if len(t) > 2}
    if not wanted:
        return ""
    texts, heading = [], ""
    for b in blocks:
        heading = b.text if b.kind == "heading" else heading
        rows = b.rows
        if len(rows) > 30:                                # of a long list the rows that hold most of what was asked for
            hits = {i: len(wanted & {t[:5] for t in tokens(" ".join(r))}) for i, r in enumerate(rows) if i}
            rows = [rows[0], *[rows[i] for i in sorted(sorted((i for i, n in hits.items() if n), key=lambda i: -hits[i])[:25])]]
        body = b.text or "\n".join(" | ".join(r) for r in rows)
        texts.append((heading, body, {t[:5] for t in tokens(body)}, {t[:5] for t in tokens(heading)}))
    spread = Counter(w for _, _, own, head in texts for w in own | head)
    score = [sum(math.log(1 + len(blocks) / spread[w]) * ((w in own) + 0.7 * (w in head)) for w in wanted if spread[w]) for _, _, own, head in texts]
    best = sorted((i for i, s in enumerate(score) if s > 0 and texts[i][1]), key=lambda i: -score[i])
    if not best or score[best[0]] <= 0:
        return ""
    chosen, used = set(), 0
    for i in best:
        if score[i] < 0.35 * score[best[0]]:
            break
        for j in (i, i + 1):                              # the next sentence often says more
            if j < len(texts) and j not in chosen and texts[j][0] == texts[i][0] and used + len(texts[j][1]) <= room:
                chosen.add(j)
                used += len(texts[j][1]) + 2
    out, last = [], None
    for i in sorted(chosen):
        head, body = texts[i][:2]
        if head != last and blocks[i].kind != "heading":
            out.append(f"## {head}")
        last = head
        out.append(("## " if blocks[i].kind == "heading" else "") + body)
    return "\n".join(out)


class Editor:
    """Carries out one request on a copy of the slides."""

    def __init__(self, material: Material, version: Version, layout: list, llm: LLM, looks: Optional[list] = None,
                 history: Optional[list] = None, progress: Callable[[str], None] = lambda m: None, strict: bool = True, fixed: bool = False,
                 files: Optional[dict] = None, new: tuple = (), by_hand: bool = False):
        """files: everything attached in this chat, by its name for the model ("f1"). new: those that came with this request."""
        self.m, self.v, self.llm, self.layout = material, version.copy(), llm, layout
        self.looks, self.history, self.progress, self.strict = looks or [], history or [], progress, strict
        self.fixed = fixed                                      # the look comes from a style document and stays
        self.before = list(self.v.plan.sections)                # to find out where each one went
        self.at = [None if p["key"] == "cover" else self.before[int(p["key"])] for p in layout]      # slide number - 1 -> section, None = cover
        self.out, self.changed = Outcome(), False
        self.request = ""
        self.files, self.new, self.seen = dict(files or {}), list(new), []
        self.by_hand = by_hand                                  # the user changes something in the window, without the model

    # ── what the model gets to see ───────────────────────────────────────────────────────────────
    @staticmethod
    def lines(sec: Section) -> list:
        return [i for i in sec.items if i.kind in ("bullet", "para") and i.text.strip()]

    @staticmethod
    def visual(sec: Section) -> Optional[Item]:
        return sec.picture or next((i for i in sec.items if i.kind in ("chart", "table", "image")), None)

    def numbers_of(self, sec) -> list:
        return [n for n, s in enumerate(self.at, 1) if s is sec]

    def describe(self, n: int, full: bool) -> list:
        sec, parts = self.at[n - 1], {p["part"]: p for p in reversed(self.layout[n - 1]["parts"])}

        def look(part):
            p = parts.get(part)
            return f" [{p['font']} {p['size']:g} {p['color']}{' bold' if p['bold'] else ''}{' italic' if p['italic'] else ''}]" if p and full else ""
        if sec is None:
            return [f"{n} cover: {self.v.plan.title}{look('title')}"] + ([f"  subtitle: {self.v.plan.subtitle}{look('text')}"] if self.v.plan.subtitle else [])
        if self.at.index(sec) != n - 1:
            return [f"{n} continues slide {self.at.index(sec) + 1}"]
        out = [f"{n} title: {sec.title}{look('title')}"]
        if full:
            out += [f"  {i}. {item.text[:220]}{look('text') if i == 1 else ''}" for i, item in enumerate(self.lines(sec)[:MOST_LINES], 1)]
        visual = self.visual(sec)
        if visual is not None:
            kind = visual.chart["type"] + " chart" if visual.kind == "chart" else "table" if visual.kind == "table" else "picture"
            name = visual.text or (visual.chart or {}).get("label", "") or ", ".join(str(c) for c in (visual.chart["categories"] if visual.chart else visual.rows[0] if visual.rows else [])[:4])
            out.append(f"  {kind}{': ' + name[:90] if name else ''}")
        return out

    # ── attached files ───────────────────────────────────────────────────────────────────────────
    def open_files(self):
        """Reads the documents among the files. One that cannot be read is reported and left out."""
        for key in list(self.files)[:-MOST_FILES]:
            del self.files[key]
        for key, f in list(self.files.items()):
            try:
                if f.kind == "document":
                    if f.material is None:
                        self.progress(f"Reading {f.name[:50]}")
                    f.read()
                else:
                    f.facts()
            except UserError as e:
                if key in self.new:
                    self.failed(str(e))
                del self.files[key]

    def visuals(self) -> dict:
        """Everything that can stand beside the text: name for the model -> picture or table"""
        out = {x.id: x for x in [*self.m.pictures, *self.m.tables]}
        for key, f in self.files.items():
            if f.kind == "image":
                out[key] = f
            else:
                out.update({f"{key}.{x.id}": x for x in [*f.material.tables[:12], *f.material.pictures[:12]]})
        return out

    def describe_files(self) -> str:
        out = []
        for key, f in self.files.items():
            now = " (attached with this request)" if key in self.new else ""
            if f.kind == "image":
                w, h, colors = f.facts()
                out.append(f"{key} {f.name[:60]}{now}: picture, {w} x {h}, colors {' '.join(colors)}")
                continue
            m = f.material
            heads = [b.text for b in m.doc.blocks if b.kind == "heading" and b.text][:10]
            about = "headings: " + "; ".join(h[:50] for h in heads) if len(heads) > 1 else "text: " + m.doc.plain_text()[:200].replace("\n", " ")
            out.append(f"{key} {f.name[:60]}{now}: {'presentation' if f.is_style else 'spreadsheet' if m.doc.kind == 'sheet' else 'document'}, {about}")
            out += [f"  {key}.{t.id} table: {(t.name or t.context)[:50]}, columns {', '.join(t.rows[0])[:80]}, {len(t.rows) - 1} rows" for t in m.tables[:12]]
            out += [f"  {key}.{x.id} picture: {(x.caption or x.context)[:80]}" for x in m.pictures[:12]]
        return "\n".join(out)

    def state(self, opened: Optional[int], request: str, room: int) -> str:
        """The slides as text. In a long deck only those that may be meant are written out."""
        plan = self.v.plan
        look = f"the example deck, slide {self.v.follow or 'typical'}" if self.v.style else f"design \"{designs.choose(self.v.design, plan.mood, plan.title)[0]}\""
        looks = f" Its slides to follow: {', '.join(self.looks)}, or mix." if self.looks else ""
        head = f"LOOK: {look}.{looks} Built-in designs: {', '.join(f'{d} ({mood})' for mood, d in designs.MOODS.items())}."
        free = [f"{p.id} {p.caption[:80]}" for p in self.m.pictures if p.caption] + [f"{t.id} {(t.name or t.context if self.m.doc.kind == 'sheet' else t.caption or t.context)[:80]}" for t in self.m.tables if not t.appendix]
        if plan.logo:
            head += "\nLOGO: on every slide. The action logo with file \"none\" takes it away."
        foot = "PICTURES AND TABLES OF THE REPORT\n" + "\n".join(free[:24]) if free else ""
        if self.files:
            foot += "\n\nATTACHED FILES\n" + self.describe_files()
        meant = {int(d) for d in re.findall(r"\d+", request)} | ({opened} if opened else set())
        for full in (lambda n: True, lambda n: n in meant or n - 1 in meant or n + 1 in meant, lambda n: n in meant):
            text = "\n".join([head, "SLIDES", *(line for n in range(1, len(self.at) + 1) for line in self.describe(n, full(n))), foot])
            if len(text) <= room:
                return text
        return text[:max(200, room - len(foot))] + "\n" + foot[:room // 2]

    # ── the request ──────────────────────────────────────────────────────────────────────────────
    def run(self, request: str, opened: Optional[int] = None, part: str = "") -> Outcome:
        self.request = request
        self.open_files()
        look_at = [self.files[k] for k in self.new if k in self.files and self.files[k].kind == "image"][:MOST_SEEN]
        try:
            data = self.plan_actions(request, opened, part, look_at if not self.llm.blind else [])
            self.seen = look_at if not self.llm.blind else []
        except LLMError as e:
            if not look_at or self.llm.blind or self.llm.should_stop and self.llm.should_stop():
                raise
            self.llm.blind = str(e)                       # the model takes no pictures. Many wishes do not need its eyes
            data = self.plan_actions(request, opened, part, [])
        return self.carry_out([a for a in data.get("actions") or [] if isinstance(a, dict)][:12])

    def carry_out(self, actions: list) -> Outcome:
        for a in actions:
            work = getattr(self, "do_" + str(a.get("do")), None)
            if work is None:
                continue
            try:
                work(a)
            except Refused as e:
                if self.by_hand:
                    raise
                self.failed(str(e))
        out = self.out
        if not (out.done or out.failed or out.answer or out.undo):
            self.failed("I did not understand that. Say what to change and on which slide.")
        if self.changed:
            self.v.formats = self.moved_formats()
            out.version = self.v
        return out

    def plan_actions(self, request: str, opened: Optional[int], part: str, look_at: list) -> dict:
        system = SYSTEM + (FILES_SYSTEM.format(eyes=EYES if look_at else NO_EYES) if self.files else "")
        said = "".join(f"- {h['text'][:200]} -> {'; '.join(h.get('done') or h.get('failed') or [h.get('answer', '')])[:200]}\n" for h in self.history[-3:])
        room = int((min(self.llm.context_tokens, 40_000) - 900 - 300 * len(look_at)) * 2.7) - len(system) - len(request) - len(said) - 600
        here = f"{opened}" + (f", {PARTS[part].lower()} selected" if part in PARTS else "") if opened else "none"
        for _ in range(4):
            prompt = REQUEST.format(state=self.state(opened, request, max(room, 1500)), before=f"EARLIER REQUESTS\n{said}\n" if said else "", open=here, request=request)
            size, limit = self.llm.count_tokens(system + prompt), self.llm.context_tokens - 1000 - 300 * len(look_at)
            if size is None or size <= limit:
                break
            room = int(room * 0.95 * limit / size)          # Latvian or Russian needs far more tokens than English
        self.progress("Looking at the picture" if look_at else "Reading your request")
        schema = actions_schema(len(self.at), list(self.visuals()), self.looks, tuple(self.files), tuple(k for k, f in self.files.items() if f.is_style),
                                tuple(k for k, f in self.files.items() if f.kind == "image"), bool(self.v.plan.logo))
        return self.llm.complete_json(system, prompt, 900, schema, **({"images": [f.picture(1024)[0] for f in look_at]} if look_at else {}))

    def done(self, text: str, *sections):
        if text not in self.out.done:
            self.out.done.append(text)
        self.out.touched += [s for s in sections if not any(s is t for t in self.out.touched)]
        self.changed = True

    def failed(self, text: str):
        if text not in self.out.failed:
            self.out.failed.append(text)

    def moved_formats(self) -> dict:
        """Formats belong to places in the plan. When slides move, they go along."""
        new = {k: v for k, v in self.v.formats.items() if not k.isdigit()}
        for i, sec in enumerate(self.v.plan.sections):
            old = next((k for k, s in enumerate(self.before) if s is sec), None)
            if old is not None and str(old) in self.v.formats:
                new[str(i)] = self.v.formats[str(old)]
        return new

    # ── finding slides ───────────────────────────────────────────────────────────────────────────
    def slide(self, value) -> int:
        try:
            n = int(value)
        except (TypeError, ValueError):
            n = 0
        if not 1 <= n <= len(self.at):
            raise Refused(f"There is no slide {value}.")
        return n

    def section(self, value) -> Section:
        n = self.slide(value)
        sec = self.at[n - 1]
        if sec is None:
            raise Refused("That does not work on the cover.")
        if not any(sec is s for s in self.v.plan.sections):
            raise Refused(f"Slide {n} is gone already.")
        return sec

    def chosen(self, values) -> list:
        """Slide numbers of an action, 'all' meaning every one."""
        values = [str(v) for v in (values if isinstance(values, list) else [values])]
        return list(range(1, len(self.at) + 1)) if "all" in values else sorted({self.slide(v) for v in values})

    def place(self, sec) -> int:
        return next(i for i, s in enumerate(self.v.plan.sections) if s is sec)

    # ── looks ────────────────────────────────────────────────────────────────────────────────────
    def do_format(self, a):
        everywhere = "all" in [str(v) for v in a.get("slides") or []]
        numbers = self.chosen(a.get("slides"))
        what, value = str(a.get("set")), str(a.get("value", "")).strip()
        if what == "font" and (both := _font_size(value))[1]:
            self.do_format({**a, "value": both[0]})
            return self.do_format({**a, "set": "size", "value": f"{both[1]:g}"})
        wanted = list(PARTS) if a.get("part") == "all" else [str(a.get("part"))]
        if what == "size" and a.get("part") == "all":
            wanted = ["title", "text"]
        if what in ("bar color", "header color"):
            wanted = ["chart" if what == "bar color" else "table"]
        there = {p["part"] for n in numbers for p in self.layout[n - 1]["parts"]}
        parts = [p for p in wanted if p in there]
        where = "on all slides" if everywhere else "on " + _numbers(numbers)
        if not parts:
            raise Refused(f"There is no {PARTS[wanted[0]].lower()} {where}.")
        clear = value.lower() in ("default", "reset", "auto", "automatic", "original")
        key = {"bar color": "fill", "header color": "fill"}.get(what, what)
        for part in parts:
            change = {key: Format().model_dump()[key]} if clear else {key: self.value(what, value, part, numbers)}
            keys = ["all"] if everywhere else list(dict.fromkeys(self.layout[n - 1]["key"] for n in numbers))
            for k in keys:
                own = self.v.formats.setdefault(k, {})
                own[part] = own.get(part, Format()).model_copy(update=change)
            if everywhere:                                # a change for all slides replaces what single slides had
                for k, own in self.v.formats.items():
                    if k != "all" and part in own:
                        own[part] = own[part].model_copy(update={key: Format().model_dump()[key]})
            shown = {"color": f"#{change[key]}", "fill": f"#{change[key]}", "size": f"{change[key]:g} pt" if isinstance(change[key], (int, float)) else ""}.get(key) or \
                {"l": "left", "ctr": "centered", "r": "right", True: "on", False: "off"}.get(change[key], str(change[key]))
            name = {"bar color": "Bars", "header color": "Header"}.get(what, PARTS[part])
            self.done(f"{name} {where}: {'as in the design' if clear else what.split()[-1] + ' ' + shown if key in ('color', 'fill', 'size', 'font') else what + ' ' + shown}",
                      *([] if everywhere else [self.at[n - 1] for n in numbers if self.at[n - 1] is not None]))

    def value(self, what, value, part, numbers):
        if "color" in what:
            return _color(value)
        if what == "font":
            return _font(value)
        if what == "align":
            found = next((k for k, names in (("l", ("left", "l")), ("ctr", ("center", "centre", "centered", "middle", "ctr")), ("r", ("right", "r"))) if value.lower() in names), None)
            if found is None:
                raise Refused(f"Text can stand left, center or right, not \"{value[:20]}\".")
            return found
        if what in ("bold", "italic", "underline"):
            return value.lower() not in ("no", "off", "false", "not", "none", "normal", "0")
        now = sorted(p["size"] for n in numbers for p in self.layout[n - 1]["parts"] if p["part"] == part)
        now, step = now[len(now) // 2], re.fullmatch(r"([+-])\s*(\d+(?:\.\d+)?)\s*(%?).*", value)
        number = re.search(r"\d+(?:[.,]\d+)?", value)
        if step:
            size = now * (1 + int(step[1] + "1") * float(step[2]) / 100) if step[3] else now + int(step[1] + "1") * float(step[2])
        elif number:
            size = float(number[0].replace(",", "."))
        elif re.search(r"big|larg|grow|more|up", value, re.I):
            size = max(now + 2, round(now * (1.5 if re.search("much|lot|very", value, re.I) else 1.2)))
        elif re.search(r"small|less|tiny|down|short", value, re.I):
            size = min(now - 2, round(now * (0.65 if re.search("much|lot|very", value, re.I) else 0.82)))
        else:
            raise Refused(f"I cannot read the size \"{value[:20]}\".")
        return float(min(80 if part == "title" else 96 if part == "number" else 44, max(8, round(size * 2) / 2)))

    def do_design(self, a):
        if self.fixed:
            raise Refused("These slides keep the look of your style document. Built-in designs work under \"Summarize a report\".")
        color = designs.split(self.v.design)[1]                # an own main color goes along
        self.v.design, self.v.follow, self.v.style, self.v.style_key = f"{a['name']}#{color}" if color else a["name"], "", None, ""
        self.done(f"Design {str(a['name']).title()}")

    def do_color(self, a):
        if self.v.style is not None:
            raise Refused("The colors come from your example deck. A main color of your own works with the built-in designs. To color only the titles, say \"make all titles blue\".")
        value, name = str(a.get("value", "")).strip(), designs.split(self.v.design)[0]
        color = "" if value.lower() in ("default", "original", "reset", "auto", "automatic") else _color(value)
        self.v.design = f"{name}#{color}" if color else name
        self.done(f"Main color #{color}" if color else "Main color as in the design")

    def do_follow(self, a):
        self.v.follow = str(a["slide"])
        self.done("Example slides take turns" if self.v.follow == "mix" else f"Look of example slide {self.v.follow}")

    def do_undo(self, a):
        self.out.undo = True

    def do_cannot(self, a):
        self.failed(" ".join(str(a.get("why", "")).split())[:240] or "I cannot do that.")

    # ── order of slides ──────────────────────────────────────────────────────────────────────────
    def do_delete(self, a):
        gone = []
        for value in a.get("slides") or []:
            n = self.slide(value)
            if self.at[n - 1] is None:
                self.failed("The cover stays.")
            else:
                gone.append(self.section(n))
        if gone and len(gone) >= len(self.v.plan.sections):
            raise Refused("That would delete every slide.")
        numbers = sorted({n for s in gone for n in self.numbers_of(s)})
        self.v.plan.sections = [s for s in self.v.plan.sections if not any(s is g for g in gone)]
        if gone:
            self.done(f"Deleted {_numbers(numbers)}")

    def do_move(self, a):
        sec, after = self.section(a.get("slide")), self.slide(a.get("after"))
        was = self.place(sec)
        self.v.plan.sections = [s for s in self.v.plan.sections if s is not sec]
        self.insert(sec, after)
        if self.at[after - 1] is sec or self.place(sec) == was:
            self.v.plan.sections = [s for s in self.v.plan.sections if s is not sec]
            self.v.plan.sections.insert(was, sec)
            raise Refused(f"Slide {a.get('slide')} is there already.")
        self.done(f"Slide {self.numbers_of(sec)[0]} moved {'to the beginning' if after == 1 else f'behind slide {after}'}", sec)

    def do_merge(self, a):
        secs = []
        for value in a.get("slides") or []:
            sec = self.section(value)
            if not any(sec is s for s in secs):
                secs.append(sec)
        if len(secs) < 2:
            raise Refused("It takes two different slides to merge them.")
        secs.sort(key=self.place)
        first, numbers, rest = secs[0], [n for s in secs for n in self.numbers_of(s)], secs[1:]
        for s in rest:
            if self.visual(first) is None or s.picture is None:
                first.items += [i for i in s.items if i.kind in ("bullet", "para") or self.visual(first) is None]
                first.picture = first.picture or s.picture
            else:
                first.items += self.lines(s)
                self.failed(f"One picture or chart fits beside the text. The one of {_numbers(self.numbers_of(s))} is left out.")
            first.sources += s.sources
        self.v.plan.sections = [s for s in self.v.plan.sections if not any(s is r for r in rest)]
        self.done(f"Merged {_numbers(numbers)}", first)

    # ── words ────────────────────────────────────────────────────────────────────────────────────
    def evidence(self, sec: Optional[Section], text: str = "") -> list:
        quotes = [x["quote"] for x in sec.sources] + [x["text"] for x in sec.sources] if sec is not None else [self.v.plan.title, self.v.plan.subtitle]
        return [text, self.request, *quotes, *([i.text for i in self.lines(sec)] + [sec.title] if sec is not None else [])]

    def allowed(self, new: str, sec, old: str = "") -> bool:
        """The user may write anything. What the model writes needs numbers that were there before."""
        if self.by_hand:
            return True
        said = {t[:5] for t in tokens(self.request)}
        words = [t[:5] for t in tokens(new)]
        return sum(w in said for w in words) >= 0.7 * len(words) or numbers_in(new, self.evidence(sec, old))

    def do_text(self, a):
        n, text = self.slide(a.get("slide")), " ".join(str(a.get("text", "")).split())[:400]
        sec, line = self.at[n - 1], str(a.get("line"))
        if not text:
            raise Refused("The new text is empty. To take a line away, say \"remove line 2\".")
        if not self.allowed(text, sec):
            if not self.seen:
                raise Refused(f"The new text for slide {n} has a number that is not in the report: \"{text[:90]}\". Write the text in quotation marks if you want it anyway.")
            self.check_picture()
        if sec is None:
            if line == "title":
                self.v.plan.title = text
            elif self.by_hand:
                old = [t for t in self.v.plan.subtitle.split("\n") if t]
                self.v.plan.subtitle = "\n".join([*old[:int(line) - 1], text, *old[int(line):]])
            else:
                self.v.plan.subtitle = text
            return self.done(f"{'Title' if line == 'title' else 'Subtitle'} of the cover changed")
        sec = self.section(n)
        if line == "title":
            sec.title = text
            return self.done(f"Title of slide {n}: {text}", sec)
        lines, k = self.lines(sec), int(line)
        if k > len(lines):
            at = max((i for i, x in enumerate(sec.items) if any(x is y for y in lines)), default=-1) + 1
            sec.items.insert(at, Item("bullet", text))
            return self.done(f"New line on slide {n}: {text}", sec)
        self.reword(sec, lines[k - 1], text)
        return self.done(f"Line {k} on slide {n}: {text}", sec)

    @staticmethod
    def reword(sec, item, text):
        for x in sec.sources:                             # the quote stays with its statement
            if _no_dot(x["text"]) == item.text:
                x["text"] = text
        item.text = text

    def do_remove(self, a):
        sec = self.section(a.get("slide"))
        lines, wanted = self.lines(sec), sorted({int(v) for v in a.get("lines") or [] if str(v).isdigit()})
        gone = [lines[k - 1] for k in wanted if k <= len(lines)]
        if not gone:
            raise Refused(f"Slide {a.get('slide')} has only {len(lines)} lines.")
        if len(gone) == len(lines) and self.visual(sec) is None:
            raise Refused(f"Slide {a.get('slide')} would be empty. Say \"delete slide {a.get('slide')}\" instead.")
        sec.items = [i for i in sec.items if not any(i is g for g in gone)]
        sec.sources = [x for x in sec.sources if not any(_no_dot(x["text"]) == g.text for g in gone)]
        self.done(f"Removed line{'s' if len(gone) > 1 else ''} {', '.join(str(k) for k in wanted if k <= len(lines))} from slide {a.get('slide')}", sec)

    def do_rework(self, a):
        what, how = a.get("what"), " ".join(str(a.get("how", "")).split())[:300]
        numbers, kept, secs = self.chosen(a.get("slides")), 0, []
        for n in numbers:
            sec = self.at[n - 1]
            if not any(sec is s for s in secs):
                secs.append(sec)
        worked = []
        for i, sec in enumerate(secs, 1):
            lines = self.lines(sec) if sec is not None else []
            title = sec.title if sec is not None else self.v.plan.title
            old = ([x.text for x in lines] if sec is not None else [t for t in self.v.plan.subtitle.split("\n") if t]) if what != "title" else []
            if what == "lines" and not old:
                continue
            self.progress(f"Rewriting {i} of {len(secs)}" if len(secs) > 1 else "Rewriting")
            fields = {**({"title": {"type": "string"}} if what != "lines" else {}), **({"lines": _list({"type": "string"}, len(old), len(old))} if old else {})}
            shape = ", ".join(['"title":"..."'] * ("title" in fields) + [f'"lines":[{len(old)} strings]'] * ("lines" in fields))
            text = f"INSTRUCTION: {how}\nThe user said: {self.request[:300]}\n\nTITLE: {title}\n" + "".join(f"{k}. {t}\n" for k, t in enumerate(old, 1)) \
                + f"\nJSON shape: {{{shape}}}"
            data = self.llm.complete_json(REWORK_SYSTEM, text, 1500, _object(**fields))
            new, changed = [" ".join(str(t).split()) for t in data.get("lines") or []], False
            for k, t in enumerate(new[:len(old)]):
                t = _no_dot(re.sub(r"^(?:\d{1,2}\.\s+|[•*-]\s+)", "", t))
                if not t or t == old[k]:
                    continue
                if not self.same_numbers(old[k], t, sec):
                    kept += 1
                    continue
                if sec is not None:
                    self.reword(sec, lines[k], t)
                else:
                    old[k] = t
                    self.v.plan.subtitle = "\n".join(old)
                changed = True
            t = _title(data.get("title")) if what != "lines" else ""
            if t and t != title:
                if numbers_in(t, [title, *self.evidence(sec)]):
                    if sec is not None:
                        sec.title = t
                    else:
                        self.v.plan.title = t
                    changed = True
                else:
                    kept += 1
            if changed:
                worked.append(sec)
        if worked:
            self.done(f"Rewrote {_numbers([n for n in numbers if any(self.at[n - 1] is s for s in worked)])}", *[s for s in worked if s is not None])
        if kept:
            self.failed(f"{'One line keeps its' if kept == 1 else f'{kept} lines keep their'} old text, because the new one changed a number.")
        if not worked and not kept:
            raise Refused("There was nothing to rewrite.")

    def same_numbers(self, old: str, new: str, sec) -> bool:
        """No number may appear that the fact does not have. One that gets lost is fine: shorter lines leave things out."""
        quote = next((x["quote"] for x in sec.sources if _no_dot(x["text"]) == old), "") if sec is not None else ""
        return numbers_in(new, [old, quote]) and (not number_variants(old) or bool(number_variants(new)) or len(new) < 0.6 * len(old))

    def do_new(self, a):
        title, lines = _title(a.get("title")), [" ".join(str(t).split())[:400] for t in a.get("lines") or [] if str(t).strip()]
        picture, shown = self.visual_of(a["show"]) if a.get("show") not in (None, "", "none") else (None, None)
        for t in [title, *lines]:
            if not self.allowed(t, None):
                if not self.seen:
                    raise Refused(f"\"{t[:80]}\" has a number that you did not give me. To take facts from the report, say \"add a slide about ...\".")
                self.check_picture()
        if not title:
            raise Refused("A new slide needs a title.")
        sec = Section(title, 1, [Item("bullet", t) for t in lines], picture=picture, sources=[shown] if shown else [])
        self.insert(sec, a.get("after"))
        self.done(f"New slide: {title}", sec)

    def check_picture(self):
        """Statements from a picture cannot be compared with a text."""
        self.failed("Numbers and words come from the picture, read by the AI. Compare them with it.")

    def insert(self, sec, after):
        """Behind a slide, at its place in the plan as it is now."""
        target = self.at[self.slide(after) - 1]
        spot = 0 if target is None else next((i + 1 for i, s in enumerate(self.v.plan.sections) if s is target), len(self.v.plan.sections))
        self.v.plan.sections.insert(spot, sec)

    # ── facts from the report ────────────────────────────────────────────────────────────────────
    def look_up(self, query: str, file=None) -> str:
        room = max(1500, int((min(self.llm.context_tokens, 20_000) - 2600) * 2.4))
        material = file.material if file is not None else self.m
        if file is not None:
            whole = material.doc.plain_text()
            if len(whole) <= room:
                return whole
        found = passages(material, query, room)
        if not found and file is not None:
            return whole[:room]                          # "the main points of this file" matches no word of it
        if not found:
            raise Refused(f"The report says nothing about \"{query[:60]}\".")
        return found

    def source(self, a):
        """The attached file an action takes its facts from, None = the report."""
        name = str(a.get("from") or "report")
        if name != "report" and name not in self.files:
            raise Refused("This file is not attached any more.")
        return self.files.get(name)

    def see(self, file, task: str, schema: dict, size: int) -> dict:
        """Asks the model about a picture."""
        if self.llm.blind:
            raise Refused(self.llm.blind)
        self.progress(f"Looking at {file.name[:40]}")
        return self.llm.complete_json(SEE_SYSTEM, task, size, schema, images=[file.picture(1536)[0]])

    def do_add(self, a):
        about, k, file = " ".join(str(a.get("about", "")).split())[:120], int(a.get("lines") or 4), self.source(a)
        if file is not None and file.kind == "image":
            return self.add_seen(a, about, k, file)
        index, origin = (file.material.index, file.name[:60]) if file is not None else (self.m.index, "the report")
        text = self.look_up(about, file)
        self.progress(f"Reading {origin} about {about[:40]}")
        schema = _object(points=_list(_object(text={"type": "string"}, quote={"type": "string"}), 1, k + 2), title={"type": "string"})
        data = self.llm.complete_json(ADD_SYSTEM, f"Write up to {k} points about: {about}\nThe user said: {self.request[:300]}\nWrite in the language of the passages.\n"
                                      f"JSON shape: {{\"points\":[{{\"text\":\"...\",\"quote\":\"...\"}}],\"title\":\"...\"}}\n\nPASSAGES:\n{text}", 1500, schema)
        target = None if str(a.get("slide")) == "new" else self.section(a.get("slide"))
        there = [(i.text, s) for s in self.v.plan.sections for i in self.lines(s)]
        good, wrong, known = [], 0, []
        for raw in data.get("points") or []:
            statement, quote = (" ".join(str(raw.get(f, "")).split()) for f in ("text", "quote"))
            if not check_point(index, statement, quote, self.strict):
                quote = index.support(statement)
            if not statement or not quote:
                wrong += 1
                continue
            old = next((s for t, s in there if _same_fact(statement, t)), None)
            if old is not None and target is not None or any(_same_fact(statement, g[0]) for g in good):
                known += [old] if old is not None else []
                continue
            good.append((statement, quote))
        if not good:
            if known:
                raise Refused(f"These facts are on {_numbers(n for s in known for n in self.numbers_of(s)) if any(self.numbers_of(s) for s in known) else 'the slides'} already.")
            raise Refused(f"Nothing about \"{about[:60]}\" could be matched to a sentence of {origin}.")
        good = good[:k]
        sources = [{"text": t, "quote": q[:400], **({"page": index.locate_page(q), "file": origin} if file is not None else self.m.doc.place(index.locate_page(q)))} for t, q in good]
        items = [Item("bullet", _no_dot(t)) for t, _ in good]
        if target is None:
            title = _title(data.get("title"))
            if not title or not numbers_in(title, [x for g in good for x in g]):
                title = _upper(about)
            sec = Section(title, 1, items, sources=sources)
            self.insert(sec, a.get("after"))
            self.done(f"New slide from {origin}: {title}", sec)
        else:
            target.items += items
            target.sources += sources
            self.done(f"{len(items)} {'fact' if len(items) == 1 else 'facts'} added to {_numbers(self.numbers_of(target))}", target)
        if wrong:
            self.failed(f"{wrong} {'statement was' if wrong == 1 else 'statements were'} left out, because {origin} did not support {'it' if wrong == 1 else 'them'}.")

    def add_seen(self, a, about: str, k: int, file):
        target = None if str(a.get("slide")) == "new" else self.section(a.get("slide"))
        data = self.see(file, f"Write up to {k} statements about: {about}\nThe user said: {self.request[:300]}\n\"title\" says the main message in at most 8 words.\n"
                              "JSON shape: {\"found\":\"yes\",\"points\":[\"...\"],\"title\":\"...\"}",
                        _object(found={"enum": ["yes", "no"]}, points=_list({"type": "string"}, 1, k + 1), title={"type": "string"}), 900)
        points = [_no_dot(" ".join(str(t).split()))[:300] for t in data.get("points") or []]
        points = [t for i, t in enumerate(points) if t and t not in points[:i]][:k]
        if data.get("found") != "yes" or not points:
            raise Refused(f"I cannot read anything about \"{about[:60]}\" in {file.name[:60]}.")
        items = [Item("bullet", t) for t in points]
        if target is None:
            sec = Section(_title(data.get("title")) or _upper(about), 1, items)
            self.insert(sec, a.get("after"))
            self.done(f"New slide from {file.name[:60]}: {sec.title}", sec)
        else:
            target.items += items
            self.done(f"{len(items)} {'line' if len(items) == 1 else 'lines'} added to {_numbers(self.numbers_of(target))}", target)
        self.check_picture()

    def do_answer(self, a):
        question, file = " ".join(str(a.get("question", "")).split())[:300] or self.request, self.source(a)
        if file is not None and file.kind == "image":
            data = self.see(file, f"QUESTION: {self.request[:400]}\nAnswer in one to four short sentences.\nJSON shape: {{\"found\":\"yes\",\"answer\":\"...\"}}",
                            _object(found={"enum": ["yes", "no"]}, answer={"type": "string"}), 700)
            answer = " ".join(str(data.get("answer", "")).split())
            if not answer or data.get("found") != "yes":
                raise Refused(f"I cannot see that in {file.name[:60]}.")
            self.out.answer = answer[:1000]
            return
        index, origin = (file.material.index, file.name[:60]) if file is not None else (self.m.index, "the report")
        text = self.look_up(f"{question} {self.request}", file)
        self.progress(f"Looking it up in {origin}")
        schema = _object(found={"enum": ["yes", "no"]}, quote={"type": "string"}, answer={"type": "string"})
        data = self.llm.complete_json(ANSWER_SYSTEM, f"QUESTION: {self.request[:400]}\nJSON shape: {{\"found\":\"yes\",\"quote\":\"...\",\"answer\":\"...\"}}\n\nPASSAGES:\n{text}", 600, schema)
        answer, quote = (" ".join(str(data.get(f, "")).split()) for f in ("answer", "quote"))
        if data.get("found") == "yes" and answer and not (index.quote_found(quote) and numbers_in(answer, [quote, question])):
            quote = index.support(answer)
        if data.get("found") != "yes" or not answer or not quote:
            raise Refused(f"I found no sure answer to that in {origin}.")
        self.out.answer, self.out.quote, self.out.page, self.out.file = answer[:600], quote[:400], index.locate_page(quote), origin if file is not None else ""
        if file is None:
            self.out.page, self.out.file = (self.m.doc.place(self.out.page).get(k) or v for k, v in (("page", None), ("file", "")))

    # ── pictures, charts, tables ─────────────────────────────────────────────────────────────────
    def do_show(self, a):
        sec, what, n = self.section(a.get("slide")), str(a.get("what")), a.get("slide")
        there = [v for v in [sec.picture, *(i for i in sec.items if i.kind in ("chart", "table", "image"))] if v is not None]
        at = int(a.get("at") or 0) if len(there) > 1 else 0          # a restyled document can have several in one section
        now = there[at] if at < len(there) else None

        def put(item):
            """Beside the text, where the old one was."""
            if len(there) > 1:
                if now is sec.picture:
                    sec.picture = item
                else:
                    k = next(i for i, x in enumerate(sec.items) if x is now)
                    sec.items[k:k + 1] = [item] if item is not None else []
                return
            sec.items = [i for i in sec.items if i.kind in ("bullet", "para")]
            sec.picture = item
            if (item is None) != (now is None):
                sec.form = ""                             # cards and rows are for text alone, left and right for a picture
        if what == "none":
            if now is None:
                raise Refused(f"Slide {n} has no picture, chart or table.")
            if not self.lines(sec):
                raise Refused(f"Slide {n} would be empty. Say \"delete slide {n}\" instead.")
            put(None)
            return self.done(f"{'Picture' if now.kind == 'image' else now.kind.title()} on slide {n} removed", sec)
        if what in ("bar", "line", "pie", "table"):
            if now is None or now.kind == "image":
                raise Refused(f"Slide {n} has no chart or table that could become a {what}{'' if what == 'table' else ' chart'}.")
            new = copy.deepcopy(now)
            if what == "table":
                if now.kind == "table":
                    raise Refused(f"Slide {n} shows a table already.")
                c = now.chart
                rows = [[c.get("unit") or "", *[s["name"] for s in c["series"]]]] + [[str(cat), *["" if s["values"][i] is None else f"{s['values'][i]:,g}" for s in c["series"]]] for i, cat in enumerate(c["categories"])]
                new = Item("table", c.get("label", ""), rows=rows)
            else:
                if now.kind == "table":
                    c = tables.as_chart(now.rows, parse_number)
                    if c is None:
                        raise Refused(f"The table on slide {n} compares different things, so a chart would mislead.")
                    new = Item("chart", chart={**c, "label": now.text})
                values = [v for s in new.chart["series"] for v in s["values"]]
                if what == "pie" and (len(new.chart["series"]) != 1 or any(v is None or v <= 0 for v in values)):
                    raise Refused("A pie chart needs one series of positive values.")
                new.chart["type"] = what
            put(new)
            return self.done(f"Slide {n} shows a {what}{'' if what == 'table' else ' chart'}", sec)
        item, shown = self.visual_of(what)
        put(item)
        sec.sources = [shown] + sec.sources
        return self.done(f"Slide {n} shows \"{shown['text']}\"", sec)

    def do_arrange(self, a):
        """How the lines stand, or on which side the picture is."""
        sec, form, n = self.section(a.get("slide")), str(a.get("as")), a.get("slide")
        if form not in FORMS:
            raise Refused("I do not know this arrangement.")
        beside = form in ("right", "left", "big", "below")
        if beside and (self.visual(sec) is None or not self.lines(sec)):
            raise Refused(f"Slide {n} has no text beside a picture, chart or table.")
        if not beside and self.visual(sec) is not None:
            raise Refused(f"Slide {n} shows a picture, chart or table. Its text can stand left, right or below.")
        sec.form = form
        self.done(f"Slide {n}: {FORMS[form].lower()}", sec)

    def visual_of(self, what: str) -> tuple:
        """(what stands on the slide, where it comes from)"""
        found = self.visuals().get(str(what))
        if found is None:
            raise Refused("There is no such picture or table.")
        file = self.files.get(str(what).split(".")[0])
        origin = {"file": file.name[:60]} if file is not None else {}
        if found is file:
            data, ext = file.picture()
            return Item("image", image=data, image_ext=ext), {"text": file.name[:60], "quote": "", "page": None, **origin}
        name = found.name if isinstance(found, tables.ReportTable) else _title_of(found.caption) if found.caption else ""
        name = name or found.context[:60]
        return Item("image", found.caption, image=found.data, image_ext=found.ext) if isinstance(found, pics.Picture) else tables.item(found, parse_number), \
            {"text": name, "quote": found.caption or found.context, **(self.m.doc.place(found.page) if file is None else {"page": found.page}), **origin}

    # ── files as a look ──────────────────────────────────────────────────────────────────────────
    def do_style(self, a):
        file = self.files.get(str(a.get("file")))
        if file is None or not file.is_style:
            raise Refused("Only a presentation can be used as an example.")
        if self.fixed:
            raise Refused("These slides keep the look of your style document. Another one can be chosen above.")
        self.v.style, self.v.style_key, self.v.follow = file.path, file.key, ""
        self.done(f"Look of {file.name[:60]}")

    def do_logo(self, a):
        name = str(a.get("file"))
        if name == "none":
            if not self.v.plan.logo:
                raise Refused("There is no logo on the slides.")
            self.v.plan.logo = None
            return self.done("Logo removed")
        file = self.files.get(name)
        if file is None or file.kind != "image":
            raise Refused("Attach the logo as a picture first.")
        self.v.plan.logo = file.picture(600, flat=False)[0]
        self.done("Logo on every slide")


def quoted(plan: Plan) -> tuple:
    """(lines with a sentence of the report behind them, lines without one)"""
    tied = own = 0
    for s in plan.sections:
        known = {_no_dot(x["text"]) for x in s.sources}
        for i in s.items:
            if i.kind in ("bullet", "para") and i.text.strip():
                tied, own = (tied + 1, own) if _no_dot(i.text) in known else (tied, own + 1)
    return tied, own


_GENERAL = re.compile(r"summary|introduction|overview|abstract|foreword|conclusion|contents|about this|kopsavilkum|ievads|nobeigum|secinājum|введение|резюме|итоги|заключение|зміст|вступ|zusammenfassung|einleitung|fazit", re.I)


def ideas(doc: Document, plan: Plan, most: int = 3) -> list:
    """Sections of the report that no slide speaks about, the longest first."""
    seen = " ".join(" ".join(tokens(x["quote"])) for s in plan.sections for x in s.sources)
    shown = {" ".join(tokens(s.title)) for s in plan.sections}
    parts, heading, appendix = [], None, False
    for b in doc.blocks:
        if b.kind == "heading":
            appendix = bool(APPENDIX_RE.match(b.text)) or appendix and b.level > 1
            name = re.sub(r"^\s*(?:\d+(?:\.\d+)*\.?|[IVX]+\.)\s+", "", b.text).strip()
            heading = [name, []] if not appendix and 3 <= len(name) <= 60 and not _GENERAL.search(name) else None
            parts += [heading] if heading else []
        elif heading is not None and b.kind in ("paragraph", "bullet"):
            heading[1] += re.split(r"(?<=[.!?])\s+", b.text)
    out = []
    for name, sentences in parts:
        texts = [" ".join(tokens(t)) for t in sentences if len(tokens(t)) >= 6]
        if len(texts) >= 2 and " ".join(tokens(name)) not in shown and not any(t in seen for t in texts):
            out.append((sum(map(len, texts)), name))
    return [name for _, name in sorted(out, reverse=True)[:most]]


def unreadable(version: Version, layout: list, before: dict) -> list:
    """Slides that kept their own color, because a new one for all slides could not be read there."""
    out = []
    for part, f in version.formats.get("all", {}).items():
        if f.color == before.get("all", {}).get(part, Format()).color:
            continue
        kept = [n for n, s in enumerate(layout, 1) for p in s["parts"] if p["part"] == part and f.color and p["color"] != f"#{f.color}"
                and not version.formats.get(s["key"], {}).get(part, Format()).color and C.contrast(f.color, p["paper"][1:]) < 2.5]
        if kept and len(kept) == sum(any(p["part"] == part for p in s["parts"]) for s in layout):
            out.append(f"{PARTS[part]} color stays everywhere, because #{f.color} could not be read on these backgrounds. Name the slides to use it anyway.")
        elif kept:
            out.append(f"{PARTS[part]} color stays on {_numbers(kept)}, because #{f.color} could not be read there.")
    return out


def log_line(path: Path, request: str, replies: list, out: Optional[Outcome], error: str = "") -> None:
    """What was asked and what the model answered, to find out later why something went wrong. Stays on this computer."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.stat().st_size > 2_000_000:
        path.unlink()
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"\n=== {request}\n")
        for reply in replies:
            f.write(f"--- model\n{reply}\n")
        f.write("--- result\n" + (error or json.dumps({"done": out.done, "failed": out.failed, "answer": out.answer}, ensure_ascii=False)) + "\n")
