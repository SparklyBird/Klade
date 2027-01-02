"""Questions about one or more files. An answer always comes with the sentence it is taken from, and that sentence is looked up in the
file before anybody sees it. When the file does not say it, there is no answer."""
import re
from pathlib import Path

from docx import Document as Docx
from docx.shared import Pt, RGBColor

from .. import pdf as pdfs
from ..chat import Material, passages
from ..check.notes import Pages
from ..content import STEP, Document
from ..readers import parse_text, read_document
from ..summarize.verify import SourceIndex, tokens
from ..util import UserError, file_name
from .base import WORD, Desk, Made, line, many, obj

MOST = 60                                           # questions about the same files
SAVED = {"en": ("Questions and answers", "Source", "page", "The files do not say this."), "lv": ("Jautājumi un atbildes", "Avots", "lpp.", "Failos par to nekas nav teikts."),
         "ru": ("Вопросы и ответы", "Источник", "стр.", "В файлах об этом не сказано.")}

SYSTEM = """You answer questions about documents from passages of them.
Rules:
- Use ONLY the passages. Never add outside knowledge. If they do not hold the answer, "found" is "no".
- "quotes": one to three sentences or table rows of the passages that hold the answer, each copied EXACTLY, character for character.
- "answer": as short as the question allows, in the language of the question. When several things are asked for, one line for each.
- Copy numbers exactly as they stand in the passages. Do not calculate.
- Reply with ONE JSON object only."""

WORDS = """A document has to be searched for an answer. You get the beginning of the document and a question.
Write up to 8 single words that probably stand in the passage with the answer, in the language of the document, in different forms.
Reply with ONE JSON object only."""


class Files:
    """What was read, kept while the window is open."""

    def __init__(self, desk: Desk):
        parts, self.first = [], {}                              # name -> its first page in the preview
        whole, own = pdfs.Pdf(), []
        files = [(None, "", "Text")] if desk.text is not None else desk.files
        for i, (path, ext, name) in enumerate(files):
            desk.say(0.6 * i / len(files), f"Reading {name}")
            if path is None:
                doc = parse_text(desk.text, "Text")
            else:
                (folder := desk.folder / f"{path.stem}read").mkdir(exist_ok=True)
                doc = read_document(path, ext, folder, plans=True)
                doc.title = Path(name).stem if doc.title == path.stem else doc.title
            if not doc.blocks:
                raise UserError(f"{name} has no readable content.")
            parts.append((name, doc))
            pdf = path if ext == ".pdf" else desk.printed(path, ext) if ext == ".docx" and desk.printed else None
            if pdf is not None:
                with pdfs.open(pdf) as one:
                    self.first[name] = len(whole)
                    whole.add(one)
                own.append(pdf)
        self.doc = Document.together(parts) if len(parts) > 1 else parts[0][1]
        self.names = [n for n, _ in parts]
        self.material = Material(self.doc, SourceIndex(self.doc), [], [])
        self.pdf = None
        if own:
            self.pdf = own[0]
            if len(own) > 1:
                self.pdf = desk.folder / "all-pages.pdf"
                whole.save(self.pdf)
        whole.close()
        self.pages = Pages(self.pdf) if self.pdf is not None else None

    def place(self, quote: str) -> dict:
        """Where a quote stands: file, page there, page in the preview and the part of it, the heading above it."""
        index, doc, quote = self.material.index, self.doc, re.sub(r"^#+ ", "", quote)            # the mark of a heading, for the model
        i, page = index.locate_block(quote), index.locate_page(quote)
        out = {"quote": quote, "file": self.names[0], "page": None, "leaf": None, "box": None, "heading": ""}
        block = doc.blocks[i] if i is not None else None
        if len(self.names) > 1:
            n = (page or (block.page if block else None) or 0) // STEP
            out["file"] = self.names[n - 1] if 1 <= n <= len(self.names) else ""
            page = (page or 0) % STEP or None
        if i is not None:
            out["heading"] = line(next((b.text for b in reversed(doc.blocks[:i + 1]) if b.kind == "heading"), ""), 120)
        out["page"] = page
        if self.pages is not None and out["file"] in self.first:
            first = self.first[out["file"]]
            after = [f for f in self.first.values() if f > first]
            last = min(after) if after else len(self.pages.sizes)
            for text in (quote, " ".join(quote.split("|")), re.split(r"\s\|\s", quote)[0]):
                at, n = self.pages.find(text, 0, 60)
                while at >= 0 and not (first < self.pages.words[at][1] <= last and (page is None or text is not quote and self.pages.words[at][1] >= first + page or text is quote)):
                    at, n = self.pages.find(text, at + 1, 60)
                if at >= 0:
                    leaf, out["box"] = self.pages.box(at, n)
                    out["leaf"], out["page"] = leaf, leaf - first
                    break
            else:
                out["leaf"] = first + page if page and first + page <= last else None
        return out


def _files(desk: Desk) -> Files:
    if "files" not in desk.cache:
        desk.cache["files"] = Files(desk)
    return desk.cache["files"]


def _start(doc: Document, room: int) -> str:
    """For "What is this about?": the headings and the first words below each of them."""
    out, size, fresh = [], 0, False
    for b in doc.blocks:
        text = f"## {b.text}" if b.kind == "heading" else b.text[:500] if fresh and b.text else ""
        fresh = b.kind == "heading"
        if text and size + len(text) < room:
            out.append(text)
            size += len(text) + 1
    return "\n".join(out) if len(out) > 5 else doc.plain_text()[:room]


def _look_up(f: Files, llm, question: str, before: str) -> str:
    room, whole = max(1500, int((min(llm.context_tokens, 40_000) - 2400) * 2.3)), f.doc.plain_text()
    if len(whole) <= room:
        return whole
    more = llm.complete_json(WORDS, f"DOCUMENT\n{whole[:700]}\n\nQUESTION: {question}\n\nJSON shape: {{\"words\":[\"...\"]}}", 160, obj(words=many(WORD, 8)))
    more = " ".join(w for w in more.get("words", []) if isinstance(w, str))[:300] if isinstance(more, dict) else ""
    return passages(f.material, f"{question} {more}", room) or passages(f.material, before, room) or _start(f.doc, room)


def answer(f: Files, llm, question: str, talk: list) -> dict:
    index = f.material.index
    earlier = [t for t in talk if t["answer"]][-3:]
    text = _look_up(f, llm, question, " ".join(t["q"] for t in earlier))
    before = "".join(f"EARLIER QUESTION: {t['q']}\nANSWER: {t['answer'][:300]}\n" for t in earlier)
    data = llm.complete_json(SYSTEM, f"PASSAGES\n{text}\n\n{before}QUESTION: {question}\n\nJSON shape: {{\"found\":\"yes\",\"quotes\":[\"...\"],\"answer\":\"...\"}}", 900,
                             obj(found={"enum": ["yes", "no"]}, quotes=many(WORD, 3), answer=WORD))
    said = "\n".join(line(x) for x in str(data.get("answer", "")).split("\n") if x.strip())[:2500]
    quotes = [line(q, 600) for q in data.get("quotes", []) if isinstance(q, str)]
    good = [q for q in quotes if index.quote_found(q) or len(tokens(q)) < 3 and tokens(q) and f" {' '.join(tokens(q))} " in index.joined]
    if data.get("found") == "yes" and said and not good:
        good = [s for part in said.split("\n") if (s := index.support(part))][:3]
    if data.get("found") != "yes" or not said or not good:
        return {"q": question, "answer": "", "note": "none", "places": []}
    note = ""
    if not index.numbers_known(said):                           # calculated, or made up. The sentence itself is still worth showing
        said, note = "", "number"
    return {"q": question, "answer": said, "note": note, "places": [f.place(q) for q in dict.fromkeys(good)]}


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def read(desk: Desk) -> dict:
    f = _files(desk)
    heads = [line(b.text, 90) for b in f.doc.blocks if b.kind == "heading" and b.text.strip() != f.doc.title.strip() and 6 < len(b.text) < 70]
    state = {"talk": [], "heads": [re.sub(r"^[\dIVX]+(?:\.\d+)*[.)]?\s+", "", h) for h in heads[:40:max(1, min(40, len(heads)) // 4)]][:4], "names": f.names}
    first = line(desk.options.request, 1000)
    return act(desk, state, {"do": "ask", "text": first}) if first else state


def act(desk: Desk, state: dict, a: dict) -> dict:
    if a["do"] == "ask" and (question := line(a.get("text"), 1000)):
        if len(state["talk"]) >= MOST:
            raise UserError("These are many questions already. Start again with the same file.")
        llm, f = desk.need_model(), _files(desk)
        desk.say(0.7, "Looking for the answer")
        return {**state, "talk": [*state["talk"], answer(f, llm, question, state["talk"])]}
    if a["do"] == "drop" and isinstance(a.get("n"), int) and 0 <= a["n"] < len(state["talk"]):
        return {**state, "talk": [t for i, t in enumerate(state["talk"]) if i != a["n"]]}
    raise UserError("This is not possible here.")


def build(desk: Desk, state: dict) -> Made:
    f, out, name = _files(desk), None, ""
    if state["talk"]:
        title, source, page, none = SAVED[desk.lang]
        doc = Docx()
        doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = "Calibri", Pt(11)
        doc.add_heading(title, 1)
        for t in state["talk"]:
            doc.add_heading(t["q"], 2)
            if t["answer"]:
                for part in t["answer"].split("\n"):
                    doc.add_paragraph(part)
            elif not t["places"]:
                doc.add_paragraph(none)
            for x in t["places"]:
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Pt(14)
                r = p.add_run(f"\u201c{x['quote']}\u201d")
                r.italic, r.font.color.rgb = True, RGBColor(0x55, 0x5B, 0x66)
                where = ", ".join(w for w in (x["file"], f"{x['page']}. {page}" if x["page"] and desk.lang == "lv" else f"{page} {x['page']}" if x["page"] else x["heading"]) if w)
                p.add_run(f"\n{source}: {where}").font.size = Pt(9)
        out = desk.folder / f"answers{desk.cache.get('n', 0)}.docx"
        doc.save(str(out))
        name = f"{file_name(Path(f.names[0]).stem, 'answers')} - {title.lower()}.docx"
    return Made({"talk": state["talk"], "heads": state["heads"], "names": f.names, "pages": f.pdf is not None, "leaves": len(f.pages.sizes) if f.pages else 0}, out, name, "docx" if out else "", pdf=f.pdf)
