"""Words in all files of a folder. The files are read by finder.py and stay where they are. With a model Klade also looks for other words that
mean the same, in Latvian, English and Russian."""
import datetime
import os
import re
from pathlib import Path

from .. import finder
from ..convert import workbook
from ..util import UserError, file_name
from .base import WORD, Col, Desk, Made, line, many, obj, preview, table_sheet
from .words import FIND

SHOWN, BOOKED = 200, 2000
WIDER = """You help somebody to find files of an office. For each WORD give other words that would stand in such a file and mean the same.
Rules:
- At most 6 for each word: the same in Latvian, English and Russian, usual short forms, and words of the same meaning. One or two words each.
- Leave out names, numbers and dates, they have no other words.
- Only words that really mean the same. "rent" is also "noma", "īre", "аренда", but not "house".
- Reply with ONE JSON object only."""


def folder_of(text: str) -> Path:
    """What somebody wrote or chose, as a folder that exists"""
    raw = (text or "").strip().strip("\"“”'").strip()
    if not raw:
        raise UserError("Choose a folder first.")
    path = Path(os.path.expandvars(raw)).expanduser()
    try:
        if not path.is_absolute() or not path.is_dir():
            raise UserError(f"This folder does not exist: {line(raw, 200)}")
        return path.resolve()
    except (OSError, ValueError):
        raise UserError(f"This folder does not exist: {line(raw, 200)}") from None


def _gather(desk: Desk, folder: Path, scans: bool) -> dict:
    desk.cache.pop("files", None)
    return finder.gather(folder, scans, desk.say, desk.stopped)


def read(desk: Desk) -> dict:
    folder, scans = folder_of(desk.options.folder), desk.options.scans
    report = _gather(desk, folder, scans)
    if not report["files"] and not desk.stopped():
        raise UserError("There are no files in this folder that Klade can read.")
    return {"folder": str(folder), "scans": scans, "query": line(desk.options.request, 300), "also": {}, "report": report}


def _files(desk: Desk, state: dict) -> list:
    if "files" not in desk.cache:
        desk.cache["files"] = finder.words_of(Path(state["folder"]))
    return desk.cache["files"]


def hits(desk: Desk, state: dict) -> list:
    return finder.search(_files(desk, state), state["query"], state["also"], state["folder"])


def _place(at: str, kind: str, w: dict) -> str:
    if not at:
        return ""
    if kind == "excel" and "\t" in at:
        sheet, row = at.split("\t")
        return w["row"].format(s=sheet, n=row)
    return (w["slide"] if kind == "slides" else w["line"] if kind == "excel" else w["page"]).format(n=at)


def build(desk: Desk, state: dict) -> Made:
    w, n, root = FIND[desk.lang], desk.cache.get("n", 0), state["folder"]
    got = hits(desk, state) if state["query"] else []
    out, rows = [], []
    for i, f in enumerate(got):
        path = Path(f["path"])
        kind, below = finder.kind_of(path.suffix.lower()), str(path.parent)[len(root):].strip("\\/")
        day = datetime.date.fromtimestamp(f["changed"])
        if i < SHOWN:
            out.append({"path": f["path"], "name": path.name, "folder": below, "kind": kind, "day": day.isoformat(), "count": f["count"], "named": f["name"], "places": [{"at": _place(at, kind, w), "text": text, "marks": marks} for at, text, marks in f["places"]]})
        rows += [[path.name, below, day, _place(at, kind, w), text] for at, text, _ in f["places"]] or [[path.name, below, day, "", ""]]
    view = {"folder": root, "query": state["query"], "scans": state["scans"], "report": state["report"], "also": sorted({x for some in state["also"].values() for x in some}), "hits": out, "count": len(got), "words": [t for t, _ in finder.terms(state["query"])]}
    if not rows:
        return Made(view)
    cols = [Col(w["file"], wide=44), Col(w["folder"], wide=36), Col(w["day"], "date"), Col(w["place"], wide=24), Col(w["text"], wide=90)]
    made = [table_sheet(w["sheet"], cols, rows[:BOOKED])]
    title = file_name(f"{w['title']} - {state['query'][:50]}", "found")
    workbook.write(made, book := desk.folder / f"find{n}.xlsx", title)
    return Made(view, book, f"{title}.xlsx", "xlsx", sheets=preview(made))


def _wider(desk: Desk, words: list) -> dict:
    """Other words that mean the same, from the model"""
    words = [x for x in words if re.fullmatch(r"[^\W\d_]{3,}(?:[ -][^\W\d_]+)*", x)]
    if not words:
        raise UserError("There are no other words for names, numbers and dates.")
    llm = desk.need_model()
    desk.say(0.3, "Looking for other words")
    told = llm.complete_json(WIDER, f"WORDS: {'; '.join(words)}\n\nJSON shape: {{\"words\":[{{\"word\":\"{words[0]}\",\"also\":[\"...\"]}}]}}", 700, obj(words=many(obj(word={"enum": words}, also=many(WORD, 6)), len(words))))
    out = {}
    for x in told.get("words") or [] if isinstance(told, dict) else []:
        if isinstance(x, dict) and x.get("word") in words and isinstance(x.get("also"), list):
            own = [line(a, 40) for a in x["also"] if isinstance(a, str) and re.fullmatch(r"[^\W\d_]{2,}(?:[ .-]+[^\W\d_]+){0,2}\.?", a.strip())]
            out[x["word"]] = [a for a in dict.fromkeys(own) if finder.bare(a) != finder.bare(x["word"])][:6]
    if not any(out.values()):
        raise UserError("The AI knows no other words for this.")
    return out


def act(desk: Desk, state: dict, a: dict) -> dict:
    do, text = a["do"], line(a.get("text"), 300)
    if do == "find":
        return {**state, "query": text, "also": {}}
    if do == "wider":
        return {**state, "also": _wider(desk, [t for t, _ in finder.terms(state["query"])])}
    if do == "exact":
        return {**state, "also": {}}
    if do in ("again", "scans"):                                # scans: read them too
        scans = state["scans"] or do == "scans"
        return {**state, "scans": scans, "report": _gather(desk, folder_of(state["folder"]), scans)}
    raise UserError("This is not possible here.")
