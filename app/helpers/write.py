"""A new file from a wish: "how to make an apple pie with cinnamon" as Word, PDF, Excel or slides. This is the one place in Klade where the
model writes from what it knows, so nothing can be looked up. The window says so. With a file beside the wish the facts come from there,
and a number that does not stand in it is marked."""
import json
import re
from pathlib import Path

from docx import Document as Docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from .. import spelling
from ..chat import passages
from ..content import Block, Document
from ..convert import pieces
from ..convert.suit import Read, Suit, make
from ..render import blocks_to_plan, build_pptx
from ..render.preview import save_pdf
from ..summarize import finance
from ..summarize.verify import _years, held, pool_of
from ..util import UserError, file_name
from .ask import _files, _start
from .base import WORD, Desk, Made, line, many, obj
from .sober import Truth, sentences

KINDS, MOST_BLOCKS, MOST_ROWS = ("heading", "text", "list", "steps", "table"), 160, 80
_AMOUNT = re.compile(r"[-+\u2212–~≈]?\s?\d[\d\s\u00a0.,/–-]*\s?(?:%|€|EUR|USD|\$)?")
INK, SOFT, ACCENT = RGBColor(0x1F, 0x29, 0x37), RGBColor(0x5B, 0x65, 0x73), RGBColor(0x24, 0x5B, 0x7A)

SYSTEM = """You write a file for the user from a wish.
Blocks of the file:
- heading: a short title of a part, in "text".
- text: one paragraph, in "text".
- list: points without an order, in "items".
- steps: things to do one after the other, in "items". No numbers in front, they are added.
- table: "rows", each a list of cells as strings. The first row names the columns, all rows have the same length. Good for ingredients, prices, plans and comparisons.
Rules:
- Write in the language of the wish, unless it names another one.
- Do what was asked, completely and ready to use. No introduction about yourself, no closing remarks, no placeholders unless personal details are missing: those go in brackets like [name].
- Plain text only, no markdown. Charts and drawings are not possible, give the same facts as a table.
- Be careful with facts. What you do not know for sure, leave out. Never invent sources, laws, prices or people.
- Reply with ONE JSON object only."""

FROM_FILE = """
- You also get a SOURCE. Every fact, name, date and number comes from it, copied exactly. What is not in it, leave out. Do not calculate.
- Do what the WISH says. A question gets an answer with its reasons from the SOURCE, no summary of all that stands there. The SOURCE may be in another language than the wish."""

FORMS = {"docx": "a text document", "pdf": "a text document", "xlsx": "an Excel workbook: put everything that fits into tables, amounts and units in columns of their own, little text",
         "pptx": "slides: every heading is one slide with 3 to 6 short points below it, or one table. No long paragraphs"}
LENGTHS = {"short": "Short: only what matters, at most one page.", "normal": "", "long": "Detailed."}

OUTLINE = """You plan a longer file for the user from a wish.
Rules:
- "title" and 3 to 8 parts in a good order. For each one a short heading and in one sentence what stands in it. Nothing twice.
- Every part serves the wish. When the wish is a question, the first part answers it and the others give the reasons, one each. No summary of the source.
- Write in the language of the wish, unless it names another one.
- Reply with ONE JSON object only."""

CHANGE = """

You already wrote the file. The user now wants a change. Do exactly that and copy everything else word for word. When amounts depend on each other, change all of them."""


def _blocks_schema(most: int, headings=True) -> dict:
    cells = many(WORD, 12, 1)
    kinds = [*([obj(kind={"const": "heading"}, text=WORD)] if headings else []), obj(kind={"const": "text"}, text=WORD), obj(kind={"const": "list"}, items=many(WORD, 40, 1)), obj(kind={"const": "steps"}, items=many(WORD, 40, 1)), obj(kind={"const": "table"}, rows=many(cells, MOST_ROWS, 2))]
    return many({"oneOf": kinds}, most, 1)


_SHAPE = "JSON shape: {\"title\":\"...\",\"subtitle\":\"\",\"blocks\":[{\"kind\":\"heading\",\"text\":\"...\"},{\"kind\":\"text\",\"text\":\"...\"},{\"kind\":\"list\",\"items\":[\"...\"]},{\"kind\":\"steps\",\"items\":[\"...\"]},{\"kind\":\"table\",\"rows\":[[\"...\",\"...\"],[\"...\",\"...\"]]}]}"

_PART = _SHAPE.replace('"title":"...","subtitle":"",', "").replace('{"kind":"heading","text":"..."},', "")
_IN = re.compile(r"\b(?:in|into)\s+(latvian|english|russian)\b|\b(latviski|latviešu valod|angliski|angļu valod|krieviski|krievu valod)|(?:по-|на )(латышск|английск|русск)", re.I)


def _tongue(wish: str) -> str:
    """The language of the new file: the one the wish names, or the one it is written in"""
    if m := _IN.search(wish):
        said = next(g for g in m.groups() if g).lower()
        return "Latvian" if said.startswith(("latv", "латыш")) else "English" if said.startswith(("engl", "angl", "англ")) else "Russian"
    lang = spelling.language(wish) if len(wish.split()) > 1 else ""
    return next((k.capitalize() for k, v in spelling.NAMES.items() if v == lang), "")


def _once(blocks: list) -> list:
    """Every part one time. A small model that writes part after part likes to begin with the whole file again."""
    plain = lambda b: " ".join(re.findall(r"\w+", " ".join(_texts(b)).lower()))
    out, said = [], []
    for b in blocks:
        text = plain(b)
        if b["kind"] != "heading" and len(text) > 40:
            words = text.split()
            pairs = set(zip(words, words[1:]))
            if any(len(pairs & old) > 0.8 * min(len(pairs), len(old)) and 0.6 < len(old) / max(1, len(pairs)) < 1.7 for old in said):
                continue
            said.append(pairs)
        out.append(b)
    heads, kept = set(), []
    for i, b in enumerate(out):
        if b["kind"] == "heading":
            if i + 1 == len(out) or out[i + 1]["kind"] == "heading" or plain(b) in heads:       # nothing is left below it, or its text goes on under the first one
                continue
            heads.add(plain(b))
        kept.append(b)
    return kept


def _plain(text, limit: int = 4000) -> str:
    """Without the signs of markdown, that small models write anyway."""
    text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m[1] or m[2], str(text or ""))
    return line(re.sub(r"^\s*(?:#{1,6}|[-*•])\s+", "", re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)), limit)


def tidy(blocks) -> list:
    """What came from the model or the user, as blocks that can be written."""
    out = []
    for b in blocks if isinstance(blocks, list) else []:
        kind = b.get("kind") if isinstance(b, dict) else None
        if kind in ("heading", "text") and (text := _plain(b.get("text"), 200 if kind == "heading" else 6000)):
            out.append({"kind": kind, "text": text.rstrip(":") if kind == "heading" else text})
        elif kind in ("list", "steps") and isinstance(b.get("items"), list):
            items = [_plain(i, 1500) for i in b["items"]]
            items = [re.sub(r"^\(?\d{1,2}[.)]\s+", "", i) if kind == "steps" else i for i in items if i]
            items = [t for i, t in enumerate(items) if not i or items[i - 1] != t]
            if items:
                out.append({"kind": kind, "items": items[:60]})
        elif kind == "table" and isinstance(b.get("rows"), list):
            rows = [[_plain(c, 600) for c in r][:12] for r in b["rows"] if isinstance(r, list) and any(_plain(c) for c in r)]
            rows = [r for i, r in enumerate(rows) if rows[max(0, i - 2):i] != [r, r]][:MOST_ROWS]    # a model that goes in circles
            if rows:
                wide = max(map(len, rows))
                out.append({"kind": kind, "rows": [r + [""] * (wide - len(r)) for r in rows]})
        if len(out) >= MOST_BLOCKS:
            break
    return out


def _room(llm, asked: int) -> int:
    """How many tokens the answer may take."""
    return max(700, min(llm.max_output_tokens, llm.context_tokens - 900 - int(asked / 2.4)))


def _facts(desk: Desk, llm, wish: str) -> str:
    """What the model gets from the file: all of it, or the key numbers and the parts that speak about the wish."""
    if not desk.files:
        return ""
    f, room = _files(desk), max(1500, int((min(llm.context_tokens, 40_000) - 3900) * 2.2))
    whole = f.doc.plain_text()
    if len(whole) > room:
        lines = []
        for s in finance.of_all(f.doc) if f.doc.kind != "sheet" else ():
            lines += [f"## {s.title}", *(i.text for i in s.items if i.kind == "bullet"), *(" | ".join(r) for i in s.items for r in i.rows or [])]
        key = "\n".join(lines)[:room // 2]
        whole = f"{key}\n\n{passages(f.material, wish, room - len(key)) or _start(f.doc, room - len(key))}"
    return f"SOURCE\n{whole}\n\n"


_PERCENT = re.compile(r"%|procent|percent|процент", re.I)
_NUMBER = r"\d+(?:[ \u00a0\u202f]\d{3}(?!\d))*(?:[.,]\d+)*"


def _value(text: str):
    """1 240,50 or 1,240.50 as a number"""
    text = re.sub(r"[ \u00a0\u202f]", "", text)
    text = re.sub(r"[.,](?=\d{3}(?:\D|$))", "", text) if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?", text) else text
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return None


def _percents(doc) -> tuple:
    """(numbers that are percents in the file, growth in percent that its tables give)"""
    said, grown = set(), set()
    for b in doc.blocks:
        rows = [" | ".join(c for c in r if c) for r in b.rows or []]
        head = any(_PERCENT.search(r) for r in rows[:2])
        for text in [*(b.text or "").split("\n"), *rows]:
            said |= {_value(m) for m in (re.findall(_NUMBER, text) if _PERCENT.search(text) or head and b.rows else [])}
        for r in b.rows or []:
            some = [v for c in r if (m := re.fullmatch(rf"[-+(−–\s]*({_NUMBER})[)\s]*(?:€|EUR)?", c or "")) and (v := _value(m[1]))]
            grown |= {round(abs(100 * (x / y - 1)), k) for x, y in zip(some, some[1:]) for k in (0, 1, 2)} | {round(abs(100 * (y / x - 1)), k) for x, y in zip(some, some[1:]) for k in (0, 1, 2)}
    return said, grown


def _strange(blocks: list, doc) -> list:
    """For every block the numbers that do not stand in the file. A percent has to be one there too, or what its tables give as growth."""
    whole = doc.plain_text()
    known, out, (said, grown) = pool_of(whole) | _years(whole), [], _percents(doc)
    for b in blocks:
        text, odd = " | ".join([b.get("text", ""), *b.get("items", []), *(c for r in b.get("rows", []) for c in r)]), []
        for m in re.finditer(rf"(?<![\w.,])({_NUMBER})(\s?%)?", text):
            number, percent = " ".join(m[1].split()).rstrip(".,"), bool(m[2])
            if percent and _value(number) in grown:
                continue
            if percent and _value(number) not in said and len(re.sub(r"\D", "", number)) > 1:
                odd.append(f"{number} %")
            elif len(re.sub(r"\D", "", number)) > 2 and not held(number, known):
                odd.append(number)
        out.append(list(dict.fromkeys(odd))[:8])
    return out


def _turned(desk: Desk, blocks: list) -> list:
    """For every block the sentences that say of an annual report that something fell that rose, or the other way round"""
    from . import explain                                       # it uses this file too
    if len(desk.files) != 1 or desk.files[0][1] in (".txt", ".md"):
        return []
    try:
        n, facts, bridge, _ = explain._read(desk)
    except UserError:
        return []
    if not n.year:
        return []
    truth = Truth(facts, bridge)
    return [[s for t in _texts(b) for s in sentences(t) if truth.check(s)[1]] for b in blocks]


def _draft(desk: Desk, llm, wish: str) -> dict:
    o, facts = desk.options, _facts(desk, llm, wish)
    language = o.language or _tongue(wish)
    system = SYSTEM.replace("- Be careful with facts. What you do not know for sure, leave out.", "- Be careful with facts.") + FROM_FILE if facts else SYSTEM
    more = "\n".join(x for x in (f"The file will be {FORMS[o.output]}.", LENGTHS.get(o.task, ""), f"Write everything in {language}." if language else "") if x)
    if o.task != "long":
        desk.say(0.1, "Writing")
        user = f"{facts}WISH: {wish}\n\n{more}\n\n{_SHAPE}"
        return llm.complete_json(system, user, min(5000, _room(llm, len(system) + len(user))), obj(title=WORD, subtitle=WORD, blocks=_blocks_schema(40)))
    desk.say(0.05, "Planning the parts")
    plan = llm.complete_json(OUTLINE, f"{facts}WISH: {wish}\n\n{more}\n\nJSON shape: {{\"title\":\"...\",\"subtitle\":\"\",\"parts\":[{{\"heading\":\"...\",\"about\":\"...\"}}]}}", 1200, obj(title=WORD, subtitle=WORD, parts=many(obj(heading=WORD, about=WORD), 9, 3)))
    parts = [(_plain(p.get("heading"), 160), _plain(p.get("about"), 400)) for p in plan.get("parts", []) if isinstance(p, dict) and _plain(p.get("heading"))][:9]
    listed, blocks = "\n".join(f"- {h}: {a}" for h, a in parts), []
    for i, (head, about) in enumerate(parts):
        if desk.stopped():
            break
        desk.say(0.1 + 0.85 * i / len(parts), f"Writing part {i + 1} of {len(parts)}")
        user = f"{_facts(desk, llm, f'{wish} {head} {about}')}WISH: {wish}\n\n{more}\n\nTHE WHOLE FILE\n{listed}\n\nWrite only this part now, without its heading: {head}. {about}\n\n{_PART}"
        got = tidy(llm.complete_json(system, user, min(3000, _room(llm, len(system) + len(user))), obj(blocks=_blocks_schema(12, headings=False))).get("blocks"))
        while got and got[0]["kind"] == "heading":
            got.pop(0)
        others = {h.lower() for h, _ in parts}                  # a model without a fixed form can still go on with the next part
        end = next((k for k, b in enumerate(got) if b["kind"] == "heading" and b["text"].lower() in others), len(got))
        got = got[:end]
        blocks += [{"kind": "heading", "text": head}, *got] if got else []
    return {"title": plan.get("title"), "subtitle": plan.get("subtitle"), "blocks": _once(blocks)}


def _state(data: dict, old: dict) -> dict:
    blocks = tidy(data.get("blocks"))
    title, subtitle = _plain(data.get("title"), 160), _plain(data.get("subtitle"), 240)
    if blocks and blocks[0]["kind"] == "heading" and blocks[0]["text"].lower() == title.lower():
        blocks.pop(0)
    if not blocks:
        raise UserError("The model wrote nothing useful. Say it in other words, or in more detail.")
    return {**old, "title": title or old.get("title") or blocks[0].get("text", "")[:80] or "Text", "subtitle": subtitle, "blocks": blocks}


def _texts(b: dict) -> list:
    return [b["text"]] if "text" in b else b.get("items") or [c for r in b.get("rows", []) for c in r]


def _own(state: dict) -> tuple:
    """(language, words that are right in it although no dictionary has them: those of the wish and of the file)"""
    whole = "\n".join([state["title"], *(t for b in state["blocks"] for t in _texts(b))])
    return spelling.language(whole), spelling.names_in(whole) | {w.lower() for w in re.findall(r"[^\W\d_]+", " ".join([state["wish"], *state["wishes"]]))}


def _sober(desk: Desk, llm, state: dict) -> dict:
    """Small models make words up in languages they saw little of. They are asked once more for those."""
    lang, right = _own(state)
    language = next((k.capitalize() for k, v in spelling.NAMES.items() if v == lang), "")
    if desk.files:
        right |= {w.lower() for w in re.findall(r"[^\W\d_]+", _files(desk).doc.plain_text())}
    texts = [state["title"], *(t for b in state["blocks"] for t in _texts(b))]
    if not language or desk.stopped() or not any(spelling.unknown(t, lang, right) for t in texts):
        return state
    desk.say(0.95, "Looking the words up")
    llm = desk.model(lang) or llm                               # with a source the other one wrote, it is better with facts
    new = spelling.reworded(texts, language, llm, right)
    swap = {"heading": 200, "text": 6000}

    def again(b: dict) -> dict:
        if "text" in b:
            return {**b, "text": _plain(new.get(b["text"], b["text"]), swap[b["kind"]])}
        if "items" in b:
            return {**b, "items": [new.get(i, i) for i in b["items"]]}
        return {**b, "rows": [[new.get(c, c) for c in r] for r in b["rows"]]}
    return {**state, "title": _plain(new.get(state["title"], state["title"]), 160), "blocks": [again(b) for b in state["blocks"]]}


def _change(desk: Desk, llm, state: dict, wish: str) -> dict:
    whole = json.dumps({k: state[k] for k in ("title", "subtitle", "blocks")}, ensure_ascii=False)
    room = _room(llm, len(SYSTEM) + len(CHANGE) + len(whole) + len(wish))
    if len(whole) / 2.2 < room and len(whole) < 9000:
        desk.say(0.1, "Changing the text")
        cuts = llm.cut_replies
        data = llm.complete_json(SYSTEM + CHANGE, f"THE FILE\n{whole}\n\nCHANGE: {wish}\n\nAnswer with the whole file. {_SHAPE}", min(room, int(len(whole) / 1.7) + 1500), obj(title=WORD, subtitle=WORD, blocks=_blocks_schema(MOST_BLOCKS)))
        if llm.cut_replies == cuts:                             # otherwise the end of the file would be lost
            return _state(data, state)
    groups = [[]]                                               # too long for one go: part after part
    for b in state["blocks"]:
        if b["kind"] == "heading" and groups[-1]:
            groups.append([])
        groups[-1].append(b)
    out, names = [], [g[0].get("text", "") for g in groups]
    for i, g in enumerate(groups):
        if desk.stopped():
            break
        desk.say(0.05 + 0.9 * i / len(groups), f"Changing part {i + 1} of {len(groups)}")
        own, cuts = json.dumps({"blocks": g}, ensure_ascii=False), llm.cut_replies
        data = llm.complete_json(SYSTEM + CHANGE, f"PARTS OF THE FILE: {'; '.join(names)[:900]}\n\nTHIS PART\n{own}\n\nCHANGE: {wish}\n\nAnswer with this part. When the change is about another part, copy this one. When this part has to go, answer with an empty list.\nJSON shape: {{\"blocks\":[...]}}",
                                 min(_room(llm, len(SYSTEM) + len(own) + 1500), int(len(own) / 1.7) + 900), obj(blocks={**_blocks_schema(40), "minItems": 0}))
        got = data.get("blocks") if isinstance(data, dict) else None
        out += tidy(got) if isinstance(got, list) and llm.cut_replies == cuts else g
    return _state({"title": state["title"], "subtitle": state["subtitle"], "blocks": out}, state)


# ── the files ────────────────────────────────────────────────────────────────────────────────────
def _numbering(doc, abstract: str) -> str:
    """A numbered list of its own that begins with 1."""
    root = doc.part.numbering_part.element
    num = OxmlElement("w:num")
    own = str(max([int(n.get(qn("w:numId"))) for n in root.findall(qn("w:num"))] + [0]) + 1)
    num.set(qn("w:numId"), own)
    e = OxmlElement("w:abstractNumId")
    e.set(qn("w:val"), abstract)
    num.append(e)
    over, start = OxmlElement("w:lvlOverride"), OxmlElement("w:startOverride")
    over.set(qn("w:ilvl"), "0")
    start.set(qn("w:val"), "1")
    over.append(start)
    num.append(over)
    root.append(num)
    return own


def _shade(cell, color: str):
    shd = OxmlElement("w:shd")
    for k, v in (("val", "clear"), ("color", "auto"), ("fill", color)):
        shd.set(qn(f"w:{k}"), v)
    cell._tc.get_or_add_tcPr().append(shd)


def _word(state: dict, out: Path):
    doc = Docx()
    s = doc.sections[0]
    s.page_width, s.page_height = Pt(595.3), Pt(841.9)
    s.left_margin = s.right_margin = Pt(64)
    s.top_margin = s.bottom_margin = Pt(60)
    for name, size, color, before, after in (("Normal", 11, INK, 0, 7), ("Title", 25, ACCENT, 0, 4), ("Subtitle", 13, SOFT, 0, 14), ("Heading 1", 15, ACCENT, 16, 5), ("List Bullet", 11, INK, 0, 3), ("List Number", 11, INK, 0, 5)):
        st = doc.styles[name]
        st.font.name, st.font.size, st.font.color.rgb, st.font.italic = "Calibri", Pt(size), color, False
        if (fonts := st.element.get_or_add_rPr().find(qn("w:rFonts"))) is not None:
            for k in list(fonts.attrib):
                if "Theme" in k:
                    del fonts.attrib[k]
            for k in ("ascii", "hAnsi", "cs", "eastAsia"):
                fonts.set(qn(f"w:{k}"), "Calibri")
        st.paragraph_format.space_before, st.paragraph_format.space_after, st.paragraph_format.line_spacing = Pt(before), Pt(after), 1.1
        if name == "Title" and (line_ := st.element.pPr.find(qn("w:pBdr"))) is not None:
            st.element.pPr.remove(line_)
    link = doc.styles["List Number"].element.pPr.numPr.numId.val
    abstract = next(n.find(qn("w:abstractNumId")).get(qn("w:val")) for n in doc.part.numbering_part.element.findall(qn("w:num")) if n.get(qn("w:numId")) == str(link))
    doc.core_properties.title, doc.core_properties.author = state["title"], ""
    doc.add_paragraph(state["title"], style="Title")
    if state["subtitle"]:
        doc.add_paragraph(state["subtitle"], style="Subtitle")
    for b in state["blocks"]:
        if b["kind"] == "heading":
            doc.add_paragraph(b["text"], style="Heading 1")
        elif b["kind"] == "text":
            doc.add_paragraph(b["text"])
        elif b["kind"] == "table":
            _table(doc, b["rows"])
        else:
            number = _numbering(doc, abstract) if b["kind"] == "steps" else ""
            for i in b["items"]:
                p = doc.add_paragraph(i, style="List Number" if number else "List Bullet")
                if number:
                    pr = p._p.get_or_add_pPr().get_or_add_numPr()
                    pr.get_or_add_ilvl().val, pr.get_or_add_numId().val = 0, int(number)
    doc.save(str(out))


def _table(doc, rows: list):
    t = doc.add_table(len(rows), len(rows[0]))
    t.style, t.alignment, t.autofit = "Table Grid", WD_TABLE_ALIGNMENT.LEFT, True
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        for k, v in (("val", "single" if edge in ("top", "bottom", "insideH") else "nil"), ("sz", "4"), ("space", "0"), ("color", "C9D3DC")):
            e.set(qn(f"w:{k}"), v)
        borders.append(e)
    t._tbl.tblPr.append(borders)
    amounts = [any(r[c] for r in rows[1:]) and all(_AMOUNT.fullmatch(r[c]) for r in rows[1:] if r[c]) for c in range(len(rows[0]))]
    wide = [min(38, max(5, max(len(r[c]) for r in rows))) for c in range(len(rows[0]))]
    full = doc.sections[0].page_width - doc.sections[0].left_margin - doc.sections[0].right_margin
    share = min(1, max(0.45, sum(wide) / 78))
    for i, r in enumerate(rows):
        for c, text in enumerate(r):
            cell = t.cell(i, c)
            cell.width = int(full * share * wide[c] / sum(wide))
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(3)
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if amounts[c] else WD_ALIGN_PARAGRAPH.LEFT
            run = p.add_run(text)
            if i == 0:
                run.bold, run.font.color.rgb = True, ACCENT
                _shade(cell, "EAF1F5")
    head = t.rows[0]._tr.get_or_add_trPr()
    head.append(OxmlElement("w:tblHeader"))
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def _document(state: dict) -> Document:
    """For slides."""
    out = [Block("heading", state["title"], 1)]
    if state["subtitle"]:
        out.append(Block("paragraph", state["subtitle"]))
    first = state["blocks"][0]
    if first["kind"] != "heading":
        out.append(Block("heading", state["title"], 1))
    for b in state["blocks"]:
        if b["kind"] == "heading":
            out.append(Block("heading", b["text"], 1))
        elif b["kind"] == "text":
            out.append(Block("paragraph", b["text"]))
        elif b["kind"] == "table":
            out.append(Block("table", rows=[list(r) for r in b["rows"]]))
        else:
            out += [Block("bullet", f"{i}. {t}" if b["kind"] == "steps" else t, 0) for i, t in enumerate(b["items"], 1)]
    return Document(state["title"], out)


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def read(desk: Desk) -> dict:
    wish = " ".join(desk.options.request.split())[:3000]
    if not wish:
        raise UserError("Say what the file should be about.")
    latvian = desk.options.language == "Latvian" or not desk.options.language and spelling.language(wish) == "lv"
    llm = desk.need_model("lv" if latvian and not desk.files else "")
    state = _state(_draft(desk, llm, wish), {"wish": wish, "output": desk.options.output, "wishes": []})
    cut = llm.cut_replies > 0
    return {**_sober(desk, llm, state), "cut": cut}


def build(desk: Desk, state: dict) -> Made:
    n, kind, name = desk.cache.get("n", 0), state["output"], file_name(state["title"], "Text")
    out, warnings, sheets_, pdf = desk.folder / f"written{n}.{kind}", [], [], None
    if state.get("cut"):
        warnings.append("The model stopped at its limit, so the end may be missing. With \"Detailed\" Klade writes one part after the other.")
    word = out if kind == "docx" else desk.folder / f"written{n}.docx"
    if kind != "pptx":
        _word(state, word)
        (folder := desk.folder / "written").mkdir(exist_ok=True)
        got = Read.of(pieces.read(word, ".docx", folder))
        wrong = sum(len(t.notes) for t in got.tables)
        if wrong:
            warnings.append("A total in a table does not add up. The AI calculated it, so check the numbers.")
        got.content.title = state["title"]
    if kind == "docx":
        pdf = desk.printed(word, ".docx") if desk.printed else None
    elif kind == "xlsx":
        sheets_ = make(got, Suit("xlsx", look="word"), None, out)["sheets"]
    elif kind == "pdf":
        try:
            save_pdf(word, out)
        except UserError:                                       # no Office here
            make(got, Suit("pdf", "own", look="slate"), None, out)
        pdf = out
    else:
        plan = blocks_to_plan(_document(state))
        for sec in plan.sections:                               # "2. Chill for 30 minutes" is a step and no big 30
            texts = [i.text for i in sec.items if i.kind == "bullet"]
            if any(re.match(r"\d+\. ", t) for t in texts):
                sec.form = "rows" if len(texts) == len(sec.items) <= 6 else "list"
        warnings += build_pptx(plan, None, out).get("warnings", [])
        try:
            save_pdf(out, pdf := desk.folder / f"written{n}-slides.pdf")
        except UserError:
            pdf = None
    view = {**{k: state[k] for k in ("title", "subtitle", "blocks", "output", "wish", "wishes")}, "source": desk.files[0][2] if desk.files else ""}
    lang, right = _own(state)
    if desk.files:
        doc = _files(desk).doc
        whole = doc.plain_text()
        view["strange"], view["turned"], right = _strange(state["blocks"], doc), _turned(desk, state["blocks"]), right | {w.lower() for w in re.findall(r"[^\W\d_]+", whole)}
    view["odd"] = [list(dict.fromkeys(w for t in _texts(b) for w in spelling.unknown(t, lang, right)))[:12] if lang else [] for b in state["blocks"]]
    if sum(map(len, view["odd"])) > 2:
        warnings.append("Some words are not in the dictionary. Small models make words up in languages they know little. They are named beside the text.")
    return Made(view, out, f"{name}.{kind}", kind, sheets_, pdf, warnings=warnings)


def _typed(old: dict, text: str) -> dict:
    """A block from what the user typed: one line for each point, | between the cells of a table."""
    rows = [x.strip() for x in text.replace("\r", "").split("\n") if x.strip()]
    if old["kind"] in ("heading", "text"):
        return {"kind": old["kind"], "text": " ".join(rows)}
    if old["kind"] == "table":
        return {"kind": "table", "rows": [[c.strip() for c in r.strip("|").split("|")] for r in rows]}
    return {"kind": old["kind"], "items": rows}


def act(desk: Desk, state: dict, a: dict) -> dict:
    blocks, n = list(state["blocks"]), a.get("n")
    if a["do"] == "change" and (wish := " ".join(str(a.get("text", "")).split())[:2000]):
        latvian = not desk.files and (_own(state)[0] == "lv" or re.search(r"latvie|latvian|латыш", wish, re.I))
        llm = desk.need_model("lv" if latvian else "")
        new = {**_change(desk, llm, state, wish), "wishes": [*state["wishes"], wish][-20:]}
        return {**_sober(desk, llm, new), "cut": False}
    if a["do"] == "output" and a.get("kind") in FORMS:
        return {**state, "output": a["kind"]}
    if a["do"] == "title" and _plain(a.get("text")):
        return {**state, "title": _plain(a["text"], 160)}
    if isinstance(n, int) and 0 <= n < len(blocks) and a["do"] in ("text", "drop"):
        new = tidy([_typed(blocks[n], str(a.get("text", ""))[:20000])]) if a["do"] == "text" else []
        if len(blocks) == 1 and not new:
            raise UserError("Leave at least one part in.")
        return {**state, "blocks": [*blocks[:n], *new, *blocks[n + 1:]]}
    raise UserError("This is not possible here.")
