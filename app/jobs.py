import logging
import re
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Optional

from . import config, ocr, recent, styles
from .attach import shelf, smaller
from .check import clash
from .check import compare as comparing
from .check import edit, own
from .check import words as wording_of
from .check.notes import Pages, commented, listing, locate
from .check.notes import contents as find_contents
from .check.rules import Check, check
from .chat import Editor, Material, Outcome, Refused, Version, ideas, log_line, quoted, unreadable
from .convert import pieces
from .content import Document
from .helpers import KINDS as HELPERS
from .helpers import needs_model
from .helpers import talk as talking
from .helpers.base import Desk
from .convert import book, extra
from .convert.suit import SAME, Read, Suit, draw_page, draw_pages, make, problems
from .convert.wishes import Tailor
from .llm import LLMError, build_llm
from .models import Formats, JobOptions, ProviderConfig, SheetOptions
from .readers import parse_text, read_document
from .readers.pdf import notes_of
from .render import blocks_to_plan, build_docx, build_pptx, small
from .render.plan import FORMS
from .render.pptx_builder import read_kinds
from .render.preview import FULL, draw_each, draw_slides, save_pdf
from .summarize import Cancelled, summarize
from .util import UserError, check_file, file_name, normalize_ooxml, redact, safe_zip_check, slugify

log = logging.getLogger("klade.jobs")

UNDO = ("undo", "undo that", "undo it", "отмени", "отменить", "atcelt", "atcel")


@dataclass
class Job:
    id: str
    workdir: Path
    opts: JobOptions
    cfg: ProviderConfig
    source_path: Optional[Path] = None
    source_ext: str = ""
    source_name: str = ""
    others: list = field(default_factory=list)    # [(path, extension, name)]: more reports for one deck, or the second file to compare
    scan: bool = False              # the source was read from pictures
    scan_note: str = ""             # and what the user should know about that
    bare: bool = False              # a picture without any text, which becomes a PDF as it is
    need: str = ""                  # what is missing: "ocr" = the language files of the text recognition
    style_path: Optional[Path] = None
    pasted_text: Optional[str] = None
    data_json: Optional[bytes] = None
    status: str = "queued"          # queued | running | done | error | cancelled
    stage: str = "queued"
    progress: float = 0.0
    message: str = ""
    warnings: list = field(default_factory=list)
    look_warnings: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    sources: list = field(default_factory=list)   # where every statement comes from
    removed: list = field(default_factory=list)   # statements that failed the check
    result: Optional[dict] = None
    error: Optional[str] = None
    created: float = field(default_factory=time.time)
    slides: list = field(default_factory=list)    # preview pictures
    parts: list = field(default_factory=list)     # what stands where on them, for the window
    drawn: int = 0                  # the version the pictures show
    pictures: dict = field(default_factory=dict)  # fingerprint of a slide -> its picture
    preview: str = "none"           # none | working | ready
    saved: Optional[Path] = None    # where "Open" put the file
    ideas: list = field(default_factory=list)     # sections of the report without a slide, for the chat
    plan: object = None             # what is on the slides, kept so the look can change without the model
    layout: list = field(default_factory=list)    # like parts, but always of the newest version
    prints: list = field(default_factory=list)    # and the fingerprints of its slides
    doc: object = None              # the report, for the chat
    material: Optional[Material] = None
    style_key: str = ""             # the window's name for the example deck
    styles: dict = field(default_factory=dict)    # that name -> file, so it is sent only once
    files: list = field(default_factory=list)     # attached in the chat. The model calls them f1, f2 and so on
    history: list = field(default_factory=list)   # earlier versions, for "Undo"
    future: list = field(default_factory=list)    # versions taken back, for "Redo"
    first: Optional[tuple] = None   # the plan as it was generated, and its statistics
    chat: list = field(default_factory=list)
    stop: threading.Event = field(default_factory=threading.Event)       # cancels what the chat is doing
    offers: Optional[dict] = None   # versions of one slide to choose from
    saved_style: str = ""           # which of the user's own styles it has
    suit: Optional[Suit] = None     # a document that becomes a workbook or a PDF: everything about its look
    read: Optional[Read] = None     # and what stands in it
    sheets: list = field(default_factory=list)    # for the preview
    audit: Optional[dict] = None    # what a check found
    fixes: list = field(default_factory=list)     # corrections in the Word file: {"src", "label", "before", "after", "step"}
    drafts: list = field(default_factory=list)    # the Word files before each of them, for "Undo"
    okay: list = field(default_factory=list)      # findings that are right as they are, by their keys
    doubts: Optional[list] = None   # pairs of places the model says contradict each other, None as long as it has not read the text
    older: Optional[Read] = None    # last year's report, when it came with the one to check
    closer: bool = False            # the model reads the text as soon as the check is done
    marked: Optional[Path] = None   # the corrected file with comments
    state: Optional[dict] = None    # of a helper: everything it found and the user changed, as plain values
    states: list = field(default_factory=list)    # before each click, for "Undo"
    view: Optional[dict] = None     # and what the window shows of it
    helping: Optional[dict] = None  # a wish the model works on: {"text", "message", "error", "status"}
    desk: Optional[Desk] = None
    paper: Optional[Path] = None    # the pages behind the preview
    extra: dict = field(default_factory=dict)     # other files to download: {"clean": (path, name)}
    big: dict = field(default_factory=dict)       # {"version", "pictures"}: sharp pictures for the whole screen
    version: int = 0
    due: bool = False               # there is something new that is not in the list of last files yet
    cancel: threading.Event = field(default_factory=threading.Event)
    dressing: threading.Lock = field(default_factory=threading.Lock)     # one change of look at a time

    @property
    def chatting(self) -> bool:
        return bool(self.chat) and self.chat[-1]["status"] == "working"


class JobManager:
    def __init__(self):
        self.jobs: dict = {}
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=config.MAX_PARALLEL_JOBS)
        self.painter = ThreadPoolExecutor(max_workers=1)
        self.keeping = threading.RLock()                        # a job is not cleared away while it is copied for the last files

    def new_workdir(self) -> Path:
        return Path(tempfile.mkdtemp(prefix="klade_"))

    def submit(self, job: Job) -> Job:
        self.sweep()
        with self.lock:
            self.jobs[job.id] = job
        self.pool.submit(self._run, job)
        return job

    def get(self, job_id: str) -> Optional[Job]:
        return self.jobs.get(job_id)

    def cancel(self, job_id: str) -> bool:
        job = self.jobs.get(job_id)
        if not job:
            return False
        job.cancel.set()
        if job.status == "queued":
            job.status = "cancelled"
        return True

    def delete(self, job_id: str) -> bool:
        with self.keeping:
            job = self.jobs.get(job_id)
            if job and job.due:                                 # closed a moment after the last change
                try:
                    self.keep(job)
                except Exception:  # noqa: BLE001 - it is closed all the same
                    log.exception("job %s could not be kept", job.id)
            with self.lock:
                job = self.jobs.pop(job_id, None)
            if not job:
                return False
            job.cancel.set()
            job.stop.set()
            shutil.rmtree(job.workdir, ignore_errors=True)
        return True

    def sweep(self):
        now = time.time()
        for jid in [j.id for j in list(self.jobs.values())
                    if now - j.created > config.JOB_TTL_SECONDS and j.status not in ("running", "queued")]:
            self.delete(jid)

    @staticmethod
    def leftovers(days=2.0) -> int:
        """When the PowerShell window is closed or the PC is switched off, nobody clears the temporary files, and they are copies of the
        user's documents. The next start does it. A job lives an hour, so what is days old belongs to nobody any more."""
        gone, limit = 0, time.time() - days * 86400
        temp = Path(tempfile.gettempdir())
        for folder in (*temp.glob("klade_*"), *temp.glob("tldeck_*")):      # the second is its name of before
            try:
                if folder.is_dir() and not folder.is_symlink() and max(f.stat().st_mtime for f in (folder, *folder.iterdir())) < limit:
                    shutil.rmtree(folder, ignore_errors=True)
                    gone += 1
            except OSError:                                     # somebody else's, or in use
                continue
        return gone

    def shutdown(self):
        for jid in list(self.jobs):
            self.delete(jid)
        shelf.close()

    @staticmethod
    def public(job: Job) -> dict:
        # first, and as copies: when these say that something is finished, everything read after them is the new state. The other way round
        # the window could see "done" beside the old result, and it would not ask again
        status, chat, helping = job.status, [dict(e) for e in job.chat], dict(job.helping) if job.helping else None
        res = None
        if job.result:
            res = {k: job.result[k] for k in ("filename", "size", "kind")}
        return {"id": job.id, "status": status, "stage": job.stage, "progress": round(job.progress, 3),
                "message": job.message, "warnings": job.warnings, "stats": job.stats,
                "sources": job.sources if status == "done" else [],
                "removed": job.removed if status == "done" else [],
                "result": res, "error": job.error, "preview": job.preview, "slides": len(job.slides), "parts": job.parts if job.slides else [], "drawn": job.drawn, "version": job.version,
                "paper": job.paper.stem if job.paper is not None else "",
                "look": {"design": job.opts.design, "follow": job.opts.follow, "styleKey": job.style_key if job.style_path else "",
                         "formats": {k: {p: f.model_dump(exclude_defaults=True) for p, f in v.items()} for k, v in job.opts.formats.items()}},
                "helper": {**job.view, "extra": {k: name for k, (_, name) in job.extra.items()}, "helping": helping, "options": job.opts.helper.model_dump()} if job.view is not None and status == "done" else None,
                "suit": JobManager.suit_view(job), "undo": len(job.states) if job.state is not None else len(job.history), "redo": len(job.future), "chat": chat, "chatting": bool(chat) and chat[-1]["status"] == "working", "words": JobManager.words(job),
                "audit": {**job.audit, "helping": helping} if job.audit is not None and status == "done" else None, "mode": job.opts.mode, "source": job.source_name, "others": [n for _, _, n in job.others], "need": job.need, "scan": job.scan, "ideas": job.ideas}

    @staticmethod
    def suit_view(job: Job) -> Optional[dict]:
        """How the workbook or PDF is set, for the window."""
        s = job.suit
        if s is None or job.status != "done":
            return None
        found = job.read.tables
        return {"kind": s.kind, "paper": s.paper, "look": s.look, "example": s.example_key, "exampleName": s.example_name, "layout": s.layout, "live": s.live, "text": s.text, "changed": bool(s.changes or s.marks or s.columns or s.names),
                "same": job.source_ext in SAME or job.scan, "tables": len(found), "rows": sum(len(t.body) for t in found), "sums": sum(len({r for r, _ in t.sums}) for t in found), "check": sum(len(t.notes) for t in found), "problems": problems(job.read), "book": job.source_ext in book.EXTS,
                "sheets": len(job.sheets), "plan": bool(job.read.content.plan and job.read.content.plan.leaves)}

    @staticmethod
    def words(job: Job) -> list:
        """The texts of every slide, to be changed by hand."""
        if job.plan is None or not job.layout or job.status != "done":
            return []
        out = []
        plan = job.plan                                         # while the slides are built again the window may ask, and a slide may be gone already
        for s in job.layout:
            if s["key"].isdigit() and int(s["key"]) >= len(plan.sections):
                continue
            sec = plan.sections[int(s["key"])] if s["key"].isdigit() else None
            out.append({"key": s["key"], "title": sec.title if sec else plan.title, "lines": [i.text for i in Editor.lines(sec)] if sec else [t for t in plan.subtitle.split("\n") if t],
                        "visual": bool(sec and Editor.visual(sec))})
        return out

    def _draw(self, job: Job, version: int, path: Path, parts: list, prints: list):
        """Draws the slides that changed. Pictures of the others are there already."""
        if version != job.version:
            return                                    # the look has changed again since
        slides, known = [], job.pictures
        new = [i for i, p in enumerate(prints, 1) if p not in known]
        try:
            if 0 < len(new) < len(prints):
                some = draw_slides(path, job.workdir / f"slides{version}new", new)
                if len(some) == len(new):
                    known.update(zip((prints[i - 1] for i in new), some))
            if all(p in known for p in prints):
                slides = [known[p] for p in prints]
            else:
                slides = draw_slides(path, job.workdir / f"slides{version}")
                if len(slides) == len(prints):
                    known.update(zip(prints, slides))
        except Exception:  # noqa: BLE001 - the presentation itself is fine
            if job.id in self.jobs:                             # otherwise it was closed meanwhile, and its folder is gone
                log.exception("preview of job %s failed", job.id)
        if version == job.version:
            job.slides, job.parts, job.drawn, job.preview = slides, parts, version, "ready" if slides else "none"
            self.keep(job)

    def _later(self, job: Job):
        """Keeps it after everything that is still to be drawn."""
        job.due = True
        self.painter.submit(self.keep, job)

    def keep(self, job: Job):
        """For the list of last files."""
        with self.keeping:
            job.due = False
            (self._keep_files if job.opts.mode in ("convert", "check", "compare", *HELPERS) else self._keep_slides)(job)

    def _keep_slides(self, job: Job):
        if job.doc is None or job.status != "done" or self.jobs.get(job.id) is not job:
            return
        o = job.opts
        facts = {"options": o.model_dump(mode="json"), "design": o.design, "slides": len(job.layout), "stats": {k: v for k, v in job.stats.items() if isinstance(v, (int, float, str, bool))},
                 "removed": job.removed, "style_key": job.style_key, "source_name": job.source_name, "warnings": [w for w in job.warnings if w not in job.look_warnings],
                 "chat": [{**e, "files": [{**f, "id": ""} for f in e.get("files", [])]} for e in job.chat if e["status"] != "working"]}
        try:
            recent.keep(job.id, job.plan, job.doc, facts, job.slides[0] if job.slides else None, job.style_path)
        except (OSError, TypeError, ValueError):
            if job.id in self.jobs:                             # otherwise it was closed in the meantime
                log.exception("job %s could not be kept", job.id)

    def _keep_files(self, job: Job):
        """The files that went in, and everything that was chosen since."""
        if job.status != "done" or self.jobs.get(job.id) is not job or job.opts.mode != "check" and job.suit is None and job.audit is None and job.state is None or job.view is not None and job.view.get("blank"):
            return
        files, others, s = {}, [], job.suit
        if job.source_path is not None:
            first = job.drafts[0] if job.drafts else job.source_path
            for name, path in [("source", job.source_path), *([("before", first)] if job.drafts else []), *((f"other{i}", p) for i, (p, _, _) in enumerate(job.others))]:
                files[name + path.suffix] = path
                if notes_of(path).is_file():
                    files[f"{name}.notes.json"] = notes_of(path)
            others = [[f"other{i}{p.suffix}", ext, name] for i, (p, ext, name) in enumerate(job.others)]
        if s is not None and s.example:
            files["example" + s.example.suffix] = s.example
        facts = {"options": job.opts.model_dump(mode="json"), "source_name": job.source_name, "text": job.pasted_text, "ext": job.source_ext, "others": others, "scan_note": job.scan_note, "scan": job.scan, "bare": job.bare, "saved_style": job.saved_style,
                 "fixes": job.fixes, "okay": job.okay, "doubts": job.doubts, "suit": s and {**{k: getattr(s, k) for k in ("kind", "paper", "look", "example_key", "example_name", "changes", "layout", "live", "text", "names")}, "marks": list(s.marks), "extras": list(s.extras), "columns": [[t, c, v] for (t, c), v in s.columns.items()]},
                 "chat": [{**e, "files": [{**f, "id": ""} for f in e.get("files", [])]} for e in job.chat if e["status"] != "working"]}
        if job.state is not None:
            facts["state"] = job.state
        if job.audit is not None:
            facts["found"] = [sum(f["level"] == level for f in job.audit["findings"]) for level in ("wrong", "look")] if job.opts.mode == "check" or job.audit["years"] else [0, sum(job.audit["all"])]
        cover = job.slides[0] if job.slides else None
        if cover is None and job.sheets:
            try:
                cover = small.sheet(job.sheets[0], job.workdir / "cover.png")
            except (OSError, ValueError, KeyError):
                log.exception("no small picture of job %s", job.id)
        title = " - ".join(job.audit["names"]) if job.opts.mode == "compare" else self._title(job) if job.state is not None else job.source_name if job.source_path else job.read.content.title
        try:
            recent.keep_files(job.id, title, s.kind if s is not None else job.opts.mode, facts, files, cover)
        except (OSError, TypeError, ValueError):
            if job.id in self.jobs:                             # otherwise it was closed in the meantime
                log.exception("job %s could not be kept", job.id)

    @staticmethod
    def _title(job: Job) -> str:
        """Of a helper, for the list of last files."""
        if job.opts.mode == "write":
            return job.state["title"]
        if job.opts.mode == "find":
            return Path(job.state["folder"]).name + (f": {job.state['query']}" if job.state["query"] else "")
        if job.opts.mode == "hours":
            return f"{job.state['month'][5:]}.{job.state['month'][:4]}"
        if job.opts.mode == "bill":
            return job.view["title"] + (f", {job.state['buyer']['name']}" if job.state["buyer"]["name"] else "")
        return (job.source_name or "Text") + (f" (+{len(job.others)})" if job.others else "")

    def _reopen_files(self, job_id: str, cfg: Optional[ProviderConfig] = None) -> Optional[Job]:
        d = recent.load_files(job_id)
        if d is None:
            return None
        workdir = self.new_workdir()
        here = {name: Path(shutil.copyfile(path, workdir / name)) for name, path in d["files"].items()}

        def find(name):
            return next((p for n, p in here.items() if n.rsplit(".", 1)[0] == name), None)
        opts = JobOptions(**{k: v for k, v in d["options"].items() if k in JobOptions.model_fields})
        job = Job(job_id, workdir, opts, ProviderConfig(), source_path=find("source"), source_ext=d["ext"], source_name=d["source_name"], pasted_text=d["text"], scan=d["scan"], scan_note=d["scan_note"], bare=d.get("bare", False),
                  others=[(here[name], ext, shown) for name, ext, shown in d["others"]], chat=d["chat"], saved_style=d["saved_style"], okay=d.get("okay") or [], doubts=d.get("doubts"))
        if d.get("state") is not None:
            job.state, job.cfg = d["state"], cfg or ProviderConfig()
        if d["fixes"] and find("before"):
            job.fixes, job.drafts = [{**f, "step": 1} for f in d["fixes"]], [find("before")]
        if d["suit"]:
            s, example = d["suit"], find("example")
            job.suit = Suit(**{**s, "marks": tuple(s["marks"]), "extras": tuple(s.get("extras", ())), "columns": {(t, c): v for t, c, v in s["columns"]}}, example=example)
            if example is not None:
                job.styles[s["example_key"]] = example
        return self.submit(job)

    def reopen(self, job_id: str, cfg: Optional[ProviderConfig] = None) -> Optional[Job]:
        """One of the last files, as it was."""
        if job_id in self.jobs:
            return self.jobs[job_id]
        if (job := self._reopen_files(job_id, cfg)) is not None:
            return job
        d = recent.load(job_id)
        if d is None:
            return None
        workdir = self.new_workdir()
        opts = JobOptions(**{k: v for k, v in d["options"].items() if k in JobOptions.model_fields})
        job = Job(job_id, workdir, opts, ProviderConfig(), status="done", stage="done", progress=1.0, message="Done", stats=d["stats"], removed=d["removed"],
                  warnings=d["warnings"], plan=d["plan"], doc=d["doc"], chat=d["chat"], style_key=d["style_key"], source_name=d.get("source_name", ""))
        if d["style"] is not None and d["style"].is_file():
            job.style_path = job.styles[job.style_key] = Path(shutil.copyfile(d["style"], workdir / d["style"].name))
        job.sources = [{"title": s.title, "items": s.sources} for s in job.plan.sections if s.sources]
        self._build(job, job.style_path, self._target(job))
        with self.lock:
            self.jobs[job.id] = job
        return job

    def pdf(self, job: Job) -> Path:
        """The newest version as a PDF file."""
        deck = Path(job.result["path"])
        out = deck.with_suffix(".pdf")
        if not out.is_file():
            try:
                self.painter.submit(save_pdf, deck, out, True).result()     # not while PowerPoint draws the preview
            except UserError:
                if deck.suffix.lower() != ".docx":
                    raise
                read = Read.of(pieces.read(deck, ".docx", job.workdir, None))       # no Office here: Klade sets the pages itself
                make(read, Suit("pdf", "own", look="word"), None, out)
        return out

    @staticmethod
    def save_all(jobs: list) -> Path:
        """The results of several files, in a folder of their own."""
        base = config.OUTPUT / time.strftime("%Y-%m-%d %H.%M")
        folder, n = base, 1
        while folder.exists():
            n += 1
            folder = base.with_name(f"{base.name} ({n})")
        folder.mkdir(parents=True)
        for job in jobs:
            name = Path(job.result["filename"])
            target, n = folder / name, 1
            while target.exists():                          # "report.docx" and "report.pdf" both become "report.xlsx"
                n += 1
                target = folder / f"{name.stem}-{n}{name.suffix}"
            shutil.copyfile(job.result["path"], target)
        return folder

    def save(self, job: Job) -> Path:
        """Puts the result into Documents/Klade, next to earlier ones. Called again it returns the same file."""
        if job.saved is None or not job.saved.exists():
            config.OUTPUT.mkdir(parents=True, exist_ok=True)
            name = Path(job.result["filename"])
            if job.opts.mode == "names":                        # a folder is what the user wants, not something to unpack
                target, n = config.OUTPUT / name.stem, 1
                while target.exists():
                    n += 1
                    target = config.OUTPUT / f"{name.stem} ({n})"
                with zipfile.ZipFile(job.result["path"]) as z:
                    z.extractall(target)
                job.saved = target
                return target
            target, n = config.OUTPUT / name, 1
            while target.exists():
                n += 1
                target = config.OUTPUT / f"{name.stem}-{n}{name.suffix}"
            shutil.copyfile(job.result["path"], target)
            job.saved = target
        return job.saved

    # ---------------------------------------------------------------------------------------
    def _progress(self, job: Job, stage: str, frac: float, msg: str):
        job.stage, job.progress, job.message = stage, max(job.progress, min(frac, 0.99)), msg

    # ── mistakes in a report ─────────────────────────────────────────────────────────────────────
    def _check(self, job: Job):
        """No model is needed. Everything is calculated from what the report says itself."""
        job.read, asked = self._content(job), job.opts.check
        checked, say = check(job.read, tuple(asked.rules), asked.rounding), wording_of.of(job.read.words)
        self._progress(job, "rendering", 0.4, "Looking for the pages")
        pdf = self._pages_of(job, job.source_path, job.source_ext)
        pages = None
        if pdf is not None:
            pages = Pages(pdf)
            if job.source_ext == ".pdf" and not pages.words:
                pages = None
            elif "small" in asked.rules:
                more, checked.counts["contents"] = find_contents(job.read, pages, say)
                checked.findings += more
        checked.findings += own.findings(Check(job.read), asked.gone, asked.there, job.source_path, job.source_ext, job.workdir, pages)
        if job.others:
            checked.findings += self._last_year(job, checked)
        checked.findings.sort(key=lambda f: f.level != "wrong")
        checked.findings += clash.findings(Check(job.read), job.doubts or [])
        if pages is not None:
            locate(checked.findings, pages)
        fine, checked.findings = [f for f in checked.findings if f.key in job.okay], [f for f in checked.findings if f.key not in job.okay]
        name = Path(job.source_name).stem if job.source_path else job.read.content.title
        out = job.workdir / f"checked{len(job.drafts)}.docx"
        self._progress(job, "rendering", 0.8, "Writing the comments")
        if job.source_ext == ".docx":
            edit.fill(checked.findings, edit.Paper(job.source_path, job.workdir))
        if job.source_ext == ".docx" and (checked.findings or job.fixes):
            commented(job.source_path, job.workdir, checked.findings, say, out, job.fixes)
        else:
            listing(name, checked, say, out)
        job.audit = {"findings": [f.view() for f in checked.findings], "counts": {k: v for k, v in checked.counts.items() if v}, "comments": job.source_ext == ".docx" and bool(checked.findings), "pages": pdf is not None, "fixes": job.fixes, "okay": [f.view() for f in fine], "read": job.doubts is not None, "plan": bool(job.read.content.plan), "sentences": any(p.kind in ("text", "bullet") and p.text for p in job.read.content.pieces),
                     "asked": asked.model_dump(), "last": job.others[0][2] if job.others else ""}
        job.version, job.stats = job.version + 1, {"ai_used": job.doubts is not None}
        job.result = {"filename": f"{file_name(name, 'result')} - checked.docx", "size": out.stat().st_size, "kind": "docx", "path": out}
        job.saved, job.marked = None, None
        if job.fixes:                                           # the clean file is what goes on, the comments are for whoever looks through it
            job.marked = out
            job.result = {"filename": f"{file_name(name, 'result')} - corrected.docx", "size": job.source_path.stat().st_size, "kind": "docx", "path": job.source_path}
        if pdf is not None:
            job.preview = "working"
            self.painter.submit(self._leaf, job, job.version, pdf)

    def _last_year(self, job: Job, checked) -> list:
        """What last year's own report says about last year"""
        name = job.others[0][2]
        self._progress(job, "rendering", 0.5, f"Reading {name}")
        if job.older is None:                                   # a correction does not change it
            job.older = self._content(job, job.others[0])
        made = comparing.compare(job.older, job.read, slack=job.opts.check.rounding)
        if not made.years or made.years[0] > made.years[1]:
            job.warnings.append(f"{name} is not about an earlier year, so last year\u2019s amounts were not compared.")
            return []
        checked.counts["last"], checked.counts["rounded"] = made.counts.get("numbers", 0), checked.counts.get("rounded", 0) + made.counts.get("slight", 0)
        return made.findings

    def again(self, job: Job, asked=None, how=None, swap: bool = False):
        """The same files, but something else is looked for. asked: of a check, how: of two files, swap: the other one is the older"""
        with job.dressing:
            if job.audit is None or job.opts.mode != ("check" if asked is not None else "compare"):
                raise UserError("This is not possible here.")
            was = job.opts
            job.opts = was.model_copy(update={"check": asked} if asked is not None else {"compare": how or was.compare, "swap": was.swap != swap})
            try:
                self.pool.submit(self._again, job).result()
            except Exception:
                job.opts = was
                raise

    def fix(self, job: Job, changes: list):
        """Corrects places in a copy of the Word file and checks it again. changes: [(paragraph, new text)]"""
        with job.dressing:
            if job.audit is None or job.source_ext != ".docx":
                raise UserError("Only Word files can be corrected here.")
            known = {p["src"]: p for f in job.audit["findings"] for p in f.get("spots", [])}
            paper, made = edit.Paper(job.source_path, job.workdir), []
            for src, text in changes:
                if src not in known:
                    raise UserError("This place is not in the document any more.")
                new = edit.tidy_number(paper.text(src), text, job.read.marks)
                old = paper.change(src, new)
                if old != new:
                    made.append({"src": src, "label": known[src]["label"], "before": " ".join(old.split())[:300], "after": " ".join(new.split())[:300], "step": len(job.drafts) + 1})
            if not made:
                raise UserError("Nothing changed.")
            out = job.workdir / f"corrected{len(job.drafts) + 1}.docx"
            paper.save(out)
            job.drafts, job.fixes, job.source_path = [*job.drafts, job.source_path], [*job.fixes, *made], out
            self.pool.submit(self._again, job).result()

    def okay(self, job: Job, key: str, off: bool):
        """The user says that a finding is right as it is, or takes that back. It gets no comment in the file."""
        with job.dressing:
            if job.audit is None or key not in {f["key"] for f in [*job.audit["findings"], *job.audit["okay"]]}:
                raise UserError("This place is not in the document any more.")
            job.okay = [k for k in job.okay if k != key] + ([] if off else [key])
            self.pool.submit(self._again, job).result()

    def look_closer(self, job: Job, cfg: ProviderConfig):
        """The model reads the text of a checked file and looks for sentences that contradict each other. Corrections go on meanwhile."""
        entry = {"text": "", "status": "working", "message": "Waiting for the model", "error": "", "share": 0}

        def work():
            error = ""
            try:
                desk = self._desk(job)
                job.doubts = self._doubts(job, desk)
                with job.dressing:
                    self._again(job)
                entry["status"] = "done"
            except Cancelled:
                entry["status"] = "cancelled"
            except (UserError, LLMError) as e:
                error = redact(str(e), [cfg.api_key])
                entry.update(status="cancelled" if job.stop.is_set() else "error", error="" if job.stop.is_set() else error)
            except Exception as e:  # noqa: BLE001 - last resort, never leak internals to the UI
                log.exception("reading of job %s failed", job.id)
                entry.update(status="error", error=f"Unexpected error ({type(e).__name__}). The file is unchanged.")
            finally:
                self._let_go(job)
        with job.dressing:
            job.cfg, job.stop, job.desk = cfg, threading.Event(), None                 # a corrected file is another one
            job.helping = entry
            self.pool.submit(work)

    @staticmethod
    def _doubts(job: Job, desk: Desk) -> list:
        known = tuple(f["quote"] for f in job.audit["findings"] if f["kind"] in ("year", "typo", "rose", "fell"))
        found = clash.find(Check(job.read), desk.need_model(), {"lv": "Latvian", "ru": "Russian"}.get(desk.lang, "English"), desk.say, desk.stopped, known)
        if desk.stopped():
            raise Cancelled()
        return found

    def unfix(self, job: Job):
        """Takes the last correction back."""
        with job.dressing:
            if not job.drafts:
                raise UserError("There is nothing to undo.")
            step = len(job.drafts)
            job.source_path, job.drafts, job.fixes = job.drafts[-1], job.drafts[:-1], [f for f in job.fixes if f["step"] != step]
            self.pool.submit(self._again, job).result()

    def _again(self, job: Job):
        job.warnings = [job.scan_note] if job.scan_note else []
        (self._check if job.opts.mode == "check" else self._compare)(job)
        self._later(job)

    def _pages_of(self, job: Job, path: Optional[Path], ext: str) -> Optional[Path]:
        """The report as it is printed, when something on this computer can do that."""
        if ext == ".pdf":
            return path
        if ext != ".docx":
            return None
        try:
            save_pdf(path, out := job.workdir / f"{path.stem}-pages.pdf")
            return out
        except UserError:
            job.warnings.append("The pages are not shown, and the page numbers of the contents were not checked. That needs Word or LibreOffice." if job.opts.mode == "check" else "The pages are not shown. That needs Word or LibreOffice.")
            return None

    def _content(self, job: Job, other: Optional[tuple] = None) -> Read:
        path, ext, name = other or (job.source_path, job.source_ext, job.source_name)
        if other is None and job.pasted_text is not None:
            content = pieces.of(parse_text(job.pasted_text, "Pasted text"))
        else:
            folder = job.workdir / path.stem                # two files must not share their temporary ones
            folder.mkdir(exist_ok=True)
            content = pieces.read(path, ext, folder, job.data_json if other is None else None)
        if not content.pieces and not (job.bare and other is None):
            raise UserError(f"{f'{name} has' if other else 'The document has'} no readable content.")
        read_ = [re.sub(r'(is very large\.) The PDF shows its first (\d+) rows and .*', r'\1 Only its first \2 rows were read.', w) for w in content.warnings] if job.opts.mode in HELPERS else content.warnings       # a helper makes no PDF of it
        job.warnings.extend(w for w in read_ if w not in job.warnings and not job.bare)
        if not content.title or path is not None and content.title == path.stem:
            content.title = Path(name).stem
        return Read.of(content)

    @staticmethod
    def _proper(job: Job):
        """Damaged and locked files. One of several is left out, where the others make sense without it."""
        if job.source_path is None:
            return
        files, good, wrong = [(job.source_path, job.source_ext, job.source_name), *job.others], [], []
        for f in files:
            try:
                check_file(*f)
                good.append(f)
            except UserError as e:
                wrong.append(str(e))
        first = job.opts.mode == "check" and not job.opts.joined and good and good[0] is not files[0]      # last year's report alone is no use
        if wrong and (not good or first or job.opts.mode in ("compare", "letters", "next", "match", "pages")):
            raise UserError(wrong[0])
        if wrong:
            (job.source_path, job.source_ext, job.source_name), job.others = good[0], good[1:]
            job.warnings += [f"Left out: {w}" for w in wrong]
        if job.style_path is not None:
            check_file(job.style_path, job.style_path.suffix.lower(), job.style_key.split("|")[0] or job.style_path.name)

    def _recognise(self, job: Job):
        """Scans and photos become PDFs with text first. The rest of Klade does not notice the difference."""
        if job.source_path is None or job.opts.mode in ("pages", "stamp"):          # pages are only moved, nobody has to read them
            return
        if job.scan_note:                                       # it was read before
            job.warnings.append(job.scan_note)
            return
        files = [(job.source_path, job.source_ext, job.source_name), *job.others]
        if job.opts.joined and len(files) > 1 and all(ext in ocr.PICTURES for _, ext, _ in files):
            files, pages = [([p for p, _, _ in files], ".jpg", job.source_name)], True
        else:
            pages = False
        scans = [i for i, (path, ext, _) in enumerate(files) if pages or ocr.is_scan(path, ext)]
        read, blank = 0, []
        for n, i in enumerate(scans):
            path, ext, name = files[i]
            out = job.workdir / f"read{i}.pdf"

            def progress(share, text, n=n):
                self._progress(job, "reading", 0.02 + 0.5 * (n + share) / len(scans), text)
            looked, found = ocr.recognise(path, ext, out, progress, job.cancel.is_set)
            if job.cancel.is_set():
                raise Cancelled()
            files[i] = (out, ".pdf", name)
            read += found
            blank += [] if found else [i]
        job.bare = bool(blank) and len(files) == 1 and job.opts.mode == "convert" and job.opts.output == "pdf"
        if blank and not job.bare and job.opts.mode not in ("names", "word"):        # they have something to do with a picture, too
            if len(files) == 1 or len(blank) == len(files):
                raise UserError("Klade found no text in this picture.")
            if job.opts.mode in ("compare", "letters", "next", "match"):
                raise UserError(f"{files[blank[0]][2]}: Klade found no text in this picture.")
            job.warnings += [f"Left out: {files[i][2]}: Klade found no text in this picture." for i in blank]
            files, scans = [f for i, f in enumerate(files) if i not in blank], [i - sum(b < i for b in blank) for i in scans if i not in blank]
        if scans:
            (job.source_path, job.source_ext, job.source_name), job.others, job.scan = files[0], files[1:], 0 in scans
        elif blank:
            (job.source_path, job.source_ext, job.source_name), job.others = files[0], files[1:]
        if read:
            job.scan_note = f"The text was read from {'a picture' if read == 1 else f'{read} pictures'}. Some letters and numbers can be wrong, so compare the numbers with the original."
            job.warnings.append(job.scan_note)

    # ── helpers: questions, invoices, statements, letters, languages, new files ───────────────────
    def _help(self, job: Job):
        """One of the small jobs in app/helpers. Its state is kept, so opened again later it needs no model."""
        if job.state is None:
            try:
                state = HELPERS[job.opts.mode].read(self._desk(job))
            finally:
                self._let_go(job)
            if job.cancel.is_set():
                raise Cancelled()
        else:
            state = job.state
        self._progress(job, "rendering", 0.92, "Building the file")
        self._put(job, state)

    def _desk(self, job: Job) -> Desk:
        if job.desk is None:
            files = [(job.source_path, job.source_ext, job.source_name), *job.others] if job.source_path is not None else []

            def model(lang=""):
                c, cache = job.cfg, job.desk.cache
                writer = c.writer_path.strip() if lang == "lv" and c.mode == "local" and c.writer_path.strip() != c.model_path.strip() else ""
                if writer and cache.get("no writer") != writer and ("llm" not in cache or cache.get("llm of") != writer):
                    self._helping(job, 0.02, "Loading the model for Latvian texts")
                    try:
                        cache["llm"], cache["llm of"] = build_llm(c.model_copy(update={"model_path": writer})), writer
                    except (UserError, LLMError) as e:
                        cache["no writer"] = writer
                        job.warnings.append(f"The model for Latvian texts did not load, so the other one wrote them: {e}")
                if cache.get("no writer") == writer:
                    writer = ""
                if "llm" not in cache or cache.get("llm of", "") != writer:
                    ready = c.model_path.strip() if c.mode == "local" else c.api_key.strip() or c.base_url
                    if not ready:
                        return None
                    self._helping(job, 0.02, "Loading the model")
                    try:
                        cache["llm"], cache["llm of"] = build_llm(c), ""
                    except (UserError, LLMError) as e:
                        if needs_model(job.opts.mode, job.opts.helper):
                            raise
                        job.warnings.append(f"The AI did not take part: {redact(str(e), [c.api_key])}")
                        return None
                llm = job.desk.cache["llm"]
                llm.should_stop = lambda: job.cancel.is_set() or job.stop.is_set()
                return llm

            def content(path, ext, name):
                return self._content(job, (path, ext, name)).content

            def printed(path, ext):
                out = job.workdir / f"{path.stem}-pages.pdf"
                if not out.is_file():
                    try:
                        save_pdf(path, out)
                    except UserError:
                        note = "The pages are not shown. That needs Word or LibreOffice."
                        job.warnings += [] if note in job.warnings else [note]
                        return None
                return out
            job.desk = Desk(job.workdir, files, job.opts.helper, job.pasted_text, model, lambda share, text: self._helping(job, share, text), lambda: job.cancel.is_set() or job.stop.is_set(), content, printed)
        return job.desk

    @staticmethod
    def _let_go(job: Job):
        """The model is not kept, otherwise another one would find no room on the graphics card."""
        if job.desk is not None and job.desk.cache.pop("llm", None) is not None:
            job.stats = {"ai_used": True}

    def _helping(self, job: Job, share: float, text: str):
        if job.chatting:
            job.chat[-1]["message"] = text
        elif job.helping and job.helping["status"] == "working":
            job.helping.update(message=text, share=round(share, 3))
        else:
            self._progress(job, "reading", 0.05 + 0.85 * share, text)

    def _put(self, job: Job, state: dict):
        """Writes the files of a state and shows it. Nothing changes when that fails."""
        desk = self._desk(job)
        desk.cache["n"] = version = job.version + 1
        made = HELPERS[job.opts.mode].build(desk, state)
        desk.cache["view"] = made.view
        job.warnings = [w for w in job.warnings if w not in job.look_warnings] + made.warnings
        job.look_warnings, job.version, job.state, job.view, job.sheets, job.extra, job.saved = made.warnings, version, state, made.view, made.sheets, made.extra, None
        job.result = {"filename": made.filename, "size": made.path.stat().st_size, "kind": made.kind, "path": made.path} if made.path is not None else None
        job.stats = {"ai_used": job.stats.get("ai_used", False)}
        if made.pdf is None:
            job.paper, job.slides, job.preview = None, [], "ready" if made.sheets else "none"
        elif made.pdf != job.paper or not job.slides:
            job.paper, job.preview = made.pdf, "working"
            self.painter.submit(self._leaf, job, version, made.pdf)
        self.keep(job)                                          # at once: Klade may be closed before the pages are drawn

    def act(self, job: Job, action: dict):
        """A click in a helper. What the user changed is written at once."""
        with job.dressing:
            if job.chatting or job.helping and job.helping["status"] == "working":
                raise UserError("Klade is still working on your last request.")
            old = job.state
            new = HELPERS[job.opts.mode].act(self._desk(job), old, action)
            if new != old:
                self.pool.submit(self._put, job, new).result()
                job.states = [*job.states[-39:], old]

    def wish(self, job: Job, action: dict, cfg: ProviderConfig):
        """The same with the model. That takes a while, so the window looks in from time to time."""

        def work():
            entry = job.helping
            try:
                with job.dressing:
                    old = job.state
                    new = HELPERS[job.opts.mode].act(self._desk(job), old, action)
                    if job.stop.is_set():
                        raise Cancelled()
                    self._put(job, new)
                    job.states = [*job.states[-39:], old]
                entry["status"] = "done"
            except Cancelled:
                entry["status"] = "cancelled"
            except (UserError, LLMError) as e:
                entry.update(status="cancelled" if job.stop.is_set() else "error", error="" if job.stop.is_set() else redact(str(e), [cfg.api_key]))
            except Exception as e:  # noqa: BLE001 - last resort, never leak internals to the UI
                log.exception("helper of job %s failed", job.id)
                entry.update(status="error", error=f"Unexpected error ({type(e).__name__}). The file is unchanged.")
            finally:
                self._let_go(job)
        with job.dressing:                                      # a click that is being carried out comes first
            job.cfg, job.stop = cfg, threading.Event()
            job.helping = {"text": str(action.get("text", ""))[:1000], "status": "working", "message": "Asking the registers" if job.opts.mode == "partners" else "Looking through the folder" if job.opts.mode == "find" and action.get("do") != "wider" else "Waiting for the model", "error": ""}
            self.pool.submit(work)

    def talk(self, job: Job, text: str, cfg: ProviderConfig):
        """A wish in the chat beside a helper, a check or a comparison. The model picks what to do, and Klade does it like a click."""
        entry = {"id": len(job.chat) + 1, "text": text, "status": "working", "message": "Waiting for the model", "done": [], "failed": [], "answer": "", "quote": "", "page": None, "file": "", "slides": [], "version": 0, "files": []}

        def work():
            replies, out, error = [], None, ""
            try:
                with job.dressing:
                    if text.strip(" .!").lower() in UNDO and (job.states or job.state is None and job.okay):
                        if job.state is not None:
                            self._put(job, job.states[-1])
                            job.states = job.states[:-1]
                        else:
                            job.okay = job.okay[:-1]
                            self._again(job)
                        out = {"done": ["Last change undone"]}
                    else:
                        if job.audit is not None:
                            job.desk = None                     # a corrected file is another one
                        desk, old = self._desk(job), job.state if job.state is not None else {"okay": list(job.okay), "doubts": job.doubts}
                        desk.need_model().on_reply = lambda asked, raw: replies.append(raw)
                        talk_of = talking.of_audit(job.audit, None if job.opts.mode != "check" else lambda: self._doubts(job, desk)) if job.audit is not None else lambda state: HELPERS[job.opts.mode].talk(desk, state)
                        new, out = talking.run(desk, talk_of, old, text, job.chat[:-1])
                        if job.stop.is_set():
                            raise Cancelled()
                        if new != old and job.state is not None:
                            entry["message"] = "Building the file"
                            self._put(job, new)
                            job.states = [*job.states[-39:], old]
                        elif new != old:
                            job.okay, job.doubts = new["okay"], new["doubts"]
                            self._again(job)
                    entry.update(**out, status="done", version=job.version)
            except Cancelled:
                entry["status"], error = "cancelled", "cancelled"
            except (UserError, LLMError) as e:
                error = redact(str(e), [cfg.api_key])
                entry.update(status="cancelled" if job.stop.is_set() else "error", failed=[] if job.stop.is_set() else [error])
            except Exception as e:  # noqa: BLE001 - last resort, never leak internals to the UI
                log.exception("chat of job %s failed", job.id)
                error = f"{type(e).__name__}: {e}"
                entry.update(status="error", failed=[f"Unexpected error ({type(e).__name__}). The file is unchanged."])
            finally:
                self._let_go(job)
                self._later(job)
                try:
                    log_line(config.HOME / "chat-log.txt", text, replies, None, error or "; ".join([*(out or {}).get("done", []), *(out or {}).get("failed", [])]))
                except OSError as e:
                    log.info("chat log: %s", e)
        with job.dressing:                                      # a click that is being carried out comes first
            job.cfg, job.stop = cfg, threading.Event()
            job.chat.append(entry)
            self.pool.submit(work)

    def unact(self, job: Job):
        with job.dressing:
            if not job.states or job.chatting or job.helping and job.helping["status"] == "working":
                raise UserError("There is nothing to undo.")
            self.pool.submit(self._put, job, job.states[-1]).result()
            job.states = job.states[:-1]

    def page(self, job: Job, number: int) -> Optional[Path]:
        """A page behind the last one of the preview, drawn when somebody wants to see it."""
        if job.paper is None or number < 1:
            return None
        out = job.workdir / f"page-{job.paper.stem}-{number}.png"
        if not out.is_file() and not self.painter.submit(draw_page, job.paper, number, out).result():
            return None
        return out

    # ── two files side by side ───────────────────────────────────────────────────────────────────
    def _compare(self, job: Job):
        """No model is needed here either."""
        o = job.opts.compare
        names, second = [job.source_name, job.others[0][2]], job.others[0]
        self._progress(job, "reading", 0.5, f"Reading {names[0]}")
        reads = [self._content(job), None]
        self._progress(job, "reading", 0.65, f"Reading {names[1]}")
        reads[1] = self._content(job, job.others[0])
        self._progress(job, "rendering", 0.8, "Comparing")
        years = [comparing.year_of(r) for r in reads] if o.how != "versions" else [None, None]
        apart = None not in years and years[0] != years[1]
        if o.how == "years" and not apart:
            job.warnings.append("Klade does not see two different years in these files, so they were compared as two versions of one file.")
        if years[0] > years[1] if apart else job.opts.swap:
            names, reads, second = names[::-1], reads[::-1], (job.source_path, job.source_ext, job.source_name)
        made, say = comparing.compare(*reads, o), wording_of.of(reads[1].words)
        pdf = self._pages_of(job, *second[:2]) if made.findings else None
        if pdf is not None:
            locate(made.findings, Pages(pdf))
        out = job.workdir / "compared.xlsx"
        comparing.workbook(tuple(names), made, say, out, o)
        job.audit = {**made.view(), "names": names, "asked": o.model_dump()}
        job.version, job.stats = job.version + 1, {"ai_used": False}
        job.result = {"filename": f"{file_name(f'{Path(names[0]).stem[:50]} - {Path(names[1]).stem[:50]}', 'result')} - compared.xlsx", "size": out.stat().st_size, "kind": "xlsx", "path": out}
        if pdf is not None:
            job.preview = "working"
            self.painter.submit(self._leaf, job, job.version, pdf)

    # ── a document as workbook or PDF ────────────────────────────────────────────────────────────
    def _convert(self, job: Job):
        """No model is needed. Everything is copied from the document."""
        is_book = job.source_ext in book.EXTS
        job.read, o = self._content(job), job.opts.sheet
        if job.read.content.plan and job.read.content.plan.leaves:
            job.warnings.append("This is a circuit diagram. Klade follows its lines and lists parts, pins and notes, other words stay in the drawing. Compare what matters with it.")
            if loose := job.read.content.plan.loose:
                job.warnings.append(f"Only one end of these parts could be followed, so they may be missing beside a pin: {', '.join(loose[:12])}{' …' if len(loose) > 12 else ''}")
            (seen := Check(job.read)).drawing()
            if n := len({f.quote for f in seen.out}):
                job.warnings.append("1 note does not seem to fit the drawing. “Check for mistakes” shows it." if n == 1 else f"{n} notes do not seem to fit the drawing. “Check for mistakes” shows them.")
        elif job.source_ext == ".pdf" and job.read.tables and not job.scan:
            job.warnings.append("A PDF holds no real tables, only lines and text in places. Compare the result with it. The Word file, if you have it, gives a better one.")
        kind = "pdf" if job.opts.output == "pdf" or is_book else "xlsx"
        self._progress(job, "rendering", 0.6, "Building the file")
        if job.suit is not None:                                # opened again from the list of last files
            self._sew(job, job.suit)
            job.stats = {"ai_used": False}
            return
        if job.style_path:
            job.styles[job.style_key] = job.style_path
        suit = Suit(kind, "same" if job.bare else o.paper if job.source_ext in SAME or job.scan else "own", o.look or "word", job.style_path, job.style_key if job.style_path else "", job.style_key.split("|")[0] if job.style_path else "", layout=o.layout, live=o.live, text=o.text, changes=styles.changes(o.saved),
                    extras=extra.at_once(job.read.content.plan))
        job.saved_style = o.saved
        try:
            self._sew(job, suit)
        except UserError:
            if suit.own:
                raise
            self._sew(job, replace(suit, paper="own"))          # no Office here, but a PDF is better than none
            job.warnings.append(f"\"Same as the original\" needs {'Excel' if is_book else 'Word'} or LibreOffice, and that did not work here. The PDF has the Klade style instead.")
        job.stats = {"ai_used": False}

    def _sew(self, job: Job, suit: Suit):
        """Makes the file. Nothing changes when that fails."""
        version = job.version + 1
        out = job.workdir / f"result{version}.{suit.kind}"
        made = make(job.read, suit, job.source_path, out)
        notes = list(made.get("remarks", []))
        if suit.kind == "xlsx" and not job.read.tables and not job.read.content.plan:
            notes.append("The document has no tables, so its text stands on one sheet.")
        job.warnings = [w for w in job.warnings if w not in job.look_warnings] + notes
        job.version, job.suit, job.sheets, job.look_warnings, job.saved = version, suit, made["sheets"], notes, None
        job.result = {"filename": f"{file_name(Path(job.source_name).stem if job.source_path else job.read.content.title, 'result')}.{suit.kind}", "size": out.stat().st_size, "kind": suit.kind, "path": out}
        job.preview = "working" if suit.kind == "pdf" else "ready"
        if suit.kind == "pdf":
            job.due = True
            self.painter.submit(self._leaf, job, version, out)
        else:
            job.slides = []
            self._later(job)

    def _leaf(self, job: Job, version: int, pdf: Path):
        if version != job.version:
            return
        try:
            pages = draw_pages(pdf, job.workdir / f"pages{version}")
        except Exception:  # noqa: BLE001 - the file itself is fine
            if job.id in self.jobs:
                log.exception("pages of job %s", job.id)
            pages = []
        if version == job.version:
            job.slides, job.drawn, job.preview = pages, version, "ready" if pages else "none"
            self.keep(job)

    def change_suit(self, job: Job, o: SheetOptions, kind: str, example: Optional[Path], example_key: str):
        """Another look, or the other kind of file. The document is not read again."""
        with job.dressing:
            if example is not None:
                job.styles[example_key] = example
            new = replace(job.suit, kind=kind, paper=o.paper, look=o.look or "word", example=example, example_key=example_key if example else "",
                          example_name=(job.suit.example_name if example_key == job.suit.example_key else example_key.split("|")[0]) if example else "", layout=o.layout, live=o.live, text=o.text)
            if (new.look, new.example_key) != (job.suit.look, job.suit.example_key):
                same = new.example_key == job.suit.example_key and new.look.split("#")[0] == job.suit.look.split("#")[0]
                new = replace(new, changes={k: v for k, v in new.changes.items() if same and k in ("font", "size", "lines", "filter", "freeze", "title", "negative", "heading_align")})      # a new look starts without old wishes
            if o.saved and o.saved != job.saved_style:
                new = replace(new, changes=styles.changes(o.saved))
            job.saved_style = o.saved
            if new != job.suit:
                self._change(job, new)

    @staticmethod
    def _target(job: Job) -> str:
        if job.style_path is not None:
            kind = "pptx" if job.style_path.suffix.lower() in (".pptx", ".potx") else "docx"
            if job.opts.output not in ("auto", kind):
                job.warnings.append(f"Output follows the style file type (.{kind}), not '{job.opts.output}'.")
            return kind
        if job.opts.mode == "restyle":
            raise UserError("Upload a document to use as style.")
        return job.opts.output if job.opts.output in ("pptx", "docx") else "pptx"

    def _build(self, job: Job, style: Optional[Path], target: str):
        job.version += 1
        out = job.workdir / f"result{job.version}.{target}"
        info = build_pptx(job.plan, style, out, job.opts.design, job.opts.follow, job.opts.formats) if target == "pptx" else build_docx(job.plan, style, out)
        job.warnings = [w for w in job.warnings if w not in job.look_warnings] + info.get("warnings", [])
        job.look_warnings = info.get("warnings", [])
        job.layout, job.prints = info.get("parts", []), info.get("prints", [])
        if "slides" in info:
            job.stats["slides"] = info["slides"]
        job.result = {"filename": f"{slugify(job.plan.title, 'result')}.{target}", "size": out.stat().st_size, "kind": target, "path": out}
        job.ideas = ideas(job.doc, job.plan) if target == "pptx" and job.doc is not None and job.opts.mode == "summarize" else []
        job.saved, job.preview = None, "working" if target == "pptx" else "none"      # the old pictures stay until the new ones are drawn
        if target == "pptx":
            job.due = True                                      # it is kept when the slides are drawn
            self.painter.submit(self._draw, job, job.version, out, info["parts"], info["prints"])
        else:
            job.slides = []

    # ── changes to finished slides ───────────────────────────────────────────────────────────────
    @staticmethod
    def _now(job: Job):
        if job.suit is not None:
            return job.suit
        return Version(job.plan, job.opts.design, job.opts.follow, job.opts.formats, job.style_path, job.style_key)

    def _switch(self, job: Job, new: Version):
        """Builds another version of the slides. When that fails, the old one stays."""
        old = self._now(job)
        if job.suit is not None:
            self._sew(job, new)
            return old

        def put(v):
            job.plan, job.opts.design, job.opts.follow, job.opts.formats, job.style_path, job.style_key = v.plan, v.design, v.follow, v.formats, v.style, v.style_key
        put(new)
        try:
            self._build(job, new.style, self._target(job))
        except Exception:
            put(old)
            raise
        job.sources = [{"title": s.title, "items": s.sources} for s in job.plan.sections if s.sources]
        job.first = job.first or (old.plan, dict(job.stats))
        if job.stats.get("ai_used"):
            tied, own = quoted(job.plan)
            first, stats = job.first
            again = {k: stats[k] for k in ("statements_kept", "pictures", "tables") if k in stats}
            job.stats.update(again if job.plan is first else {"statements_kept": tied, "statements_own": own})
            if job.plan is first:
                job.stats.pop("statements_own", None)
        return old

    def _change(self, job: Job, new: Version):
        job.history = [*job.history[-39:], self._switch(job, new)]
        job.future = []

    def change_look(self, job: Job, style: Optional[Path], design: str, follow: str = "", formats: Optional[Formats] = None, style_key: str = ""):
        """The same slides in another look. The model is not needed for that, so it takes a second."""
        if job.plan is None:
            raise UserError("This works with presentations only.")
        with job.dressing:
            if style is not None:
                safe_zip_check(style)
                style = normalize_ooxml(style, job.workdir)
                job.styles[style_key] = style
            new = Version(job.plan, design, follow, formats or {}, style, style_key)
            if new != self._now(job):
                self._change(job, new)

    def undo(self, job: Job) -> bool:
        with job.dressing:
            if not job.history:
                return False
            job.future = [*job.future, self._switch(job, job.history[-1])]
            job.history = job.history[:-1]
            return True

    def redo(self, job: Job) -> bool:
        with job.dressing:
            if not job.future:
                return False
            job.history = [*job.history, self._switch(job, job.future[-1])]
            job.future = job.future[:-1]
            return True

    def by_hand(self, job: Job, action: dict):
        """A change made in the window: a text, or the order of the slides. No model is needed."""
        with job.dressing:
            files = {}
            if action["do"] == "show":
                job.material = job.material or Material.of(job.doc)
                if action.get("file"):                      # attached just now
                    file = shelf.get(action["file"])
                    if file is None:
                        raise UserError("Choose the file again.")
                    if not any(f is file for f in job.files):
                        job.files.append(file)
                    action = {**action, "what": next(k for k, f in self._files(job).items() if f is file)}
                    if file.kind != "image":
                        raise UserError("Only a picture can go straight onto a slide. For a table or facts from a document, attach it in the chat.")
                files = self._files(job)
            editor = Editor(job.material, self._now(job), job.layout, None, files=files, by_hand=True)
            if files:
                editor.open_files()
            try:
                out = editor.carry_out([action])
            except Refused as e:
                raise UserError(str(e)) from None
            if out.version is None:
                raise UserError(" ".join(out.failed) or "Nothing changed.")
            self._change(job, out.version)

    def enlarge(self, job: Job) -> bool:
        """Sharp pictures for showing the slides on the whole screen. True when they are there. Until then the usual ones do."""
        if job.big.get("version") == job.version:
            return bool(job.big["pictures"])
        big = job.big = {"version": job.version, "pictures": []}

        def draw():
            if job.big is big and big["version"] == job.version:
                drawn = draw_slides(Path(job.result["path"]), job.workdir / f"full{big['version']}", wide=FULL)
                big["pictures"] = drawn if len(drawn) == len(job.layout) else []
        self.painter.submit(draw)
        return False

    # ── versions of one slide ────────────────────────────────────────────────────────────────────
    WORDINGS = (("Shorter", "Shorter: at most 7 words per line. Keep the most important number of each line"),
                ("Simpler words", "Simple everyday words that somebody without any knowledge of the topic understands. About as long as before"),
                ("More formal", "Formal business language in full statements. About as long as before"))

    def offer(self, job: Job, slide: int, kind: str, cfg: Optional[ProviderConfig] = None):
        """Prepares other versions of a slide: arranged differently (layout), or with other words (words, needs the model)."""
        key = job.layout[slide - 1]["key"]
        if not key.isdigit():
            raise UserError("The cover has only one version.")
        old = job.offers
        if old and (old["base"], old["key"]) == (job.version, key) and (kind in old["kinds"] or old["status"] == "working"):
            return
        if old:
            old["stop"].set()
        new = {"base": job.version, "key": key, "slide": slide, "kinds": [kind], "status": "working", "message": "", "error": "", "items": [], "stop": threading.Event()}
        if old and (old["base"], old["key"]) == (job.version, key):
            new["items"], new["kinds"] = list(old["items"]), [*old["kinds"], kind]
        job.offers = new
        if kind == "words":
            self.pool.submit(self._reword, job, new, cfg)
        else:
            self.painter.submit(self._rearrange, job, new)

    def _rearrange(self, job: Job, offers: dict):
        try:
            now, plan = self._now(job), job.plan
            sec = plan.sections[int(offers["key"])]
            beside = Editor.visual(sec) is not None
            if beside and not Editor.lines(sec) or beside and len([i for i in [sec.picture, *sec.items] if i is not None and i.kind in ("chart", "table", "image")]) > 1:
                return
            built = []
            for form in ("", "right", "left", "big", "below") if beside else ("", "keys", "cards", "rows", "columns", "figures", "lines", "list"):
                if form != sec.form:
                    version = now.copy()
                    version.plan.sections[int(offers["key"])].form = form
                    built.append(self._variant(job, offers, version, FORMS.get(form, "Automatic"), [b for b in built if b]))
                    if self._late(job, offers):
                        return
            built = [b for b in built if b]
            for b, picture in zip(built, draw_each([(b["deck"], b["number"]) for b in built if b["print"] not in job.pictures], job.workdir / f"offer{uuid.uuid4().hex[:8]}")):
                job.pictures[b["print"]] = picture
            for b in built:
                if not self._show(job, offers, b):
                    return
        except Exception:  # noqa: BLE001 - the slides themselves are fine
            log.exception("versions for job %s failed", job.id)
            offers["error"] = "Klade could not draw other versions."
        finally:
            offers["status"] = "ready"

    def _reword(self, job: Job, offers: dict, cfg: ProviderConfig):
        try:
            offers["message"] = "Loading the model"
            llm = build_llm(cfg)
            llm.should_stop = offers["stop"].is_set
            job.material = job.material or Material.of(job.doc)
            for i, (label, how) in enumerate(self.WORDINGS, 1):
                offers["message"] = f"Writing version {i} of {len(self.WORDINGS)}"
                editor = Editor(job.material, self._now(job), job.layout, llm, strict=job.opts.strict_numbers)
                try:
                    out = editor.carry_out([{"do": "rework", "slides": [str(offers["slide"])], "what": "both", "how": how}])
                except Refused:
                    continue
                if out.version is not None and not self.painter.submit(lambda v, text: self._show(job, offers, self._variant(job, offers, v, text)), out.version, label).result():
                    return
            if not any(i["kind"] == "words" for i in offers["items"]):
                offers["error"] = "The model found no other words that keep all numbers."
        except LLMError as e:
            offers["error"] = "" if offers["stop"].is_set() else str(e)
        except Exception:  # noqa: BLE001 - the slides themselves are fine
            log.exception("versions for job %s failed", job.id)
            offers["error"] = "Something went wrong. Try again."
        finally:
            offers["status"] = "ready"

    @staticmethod
    def _late(job: Job, offers: dict) -> bool:
        """Nobody waits for these versions any more."""
        return offers["stop"].is_set() or job.version != offers["base"]

    @staticmethod
    def _variant(job: Job, offers: dict, version: Version, label: str, others: list = ()) -> Optional[dict]:
        """One version of the slide, or None when it looks like one that is there."""
        deck = job.workdir / f"offer{uuid.uuid4().hex[:8]}.pptx"
        info = build_pptx(version.plan, version.style, deck, version.design, version.follow, version.formats)
        keys = [p["key"] for p in info["parts"]]
        n = keys.index(offers["key"]) + 1
        mark = info["prints"][n - 1]
        seen = {i["print"] for i in [*offers["items"], *others]} | {job.prints[k] for k, p in enumerate(job.layout) if p["key"] == offers["key"]}
        if mark in seen or keys.count(offers["key"]) > sum(p["key"] == offers["key"] for p in job.layout):
            return None                                   # the same again, or it needs one more slide
        return {"label": label, "kind": "words" if label in dict(JobManager.WORDINGS) else "layout", "print": mark, "version": version, "deck": deck, "number": n}

    def _show(self, job: Job, offers: dict, item: Optional[dict]) -> bool:
        """Draws one version and adds it to the offers. False when it is no use to go on."""
        if self._late(job, offers):
            return False
        if item is None:
            return True
        if item["print"] not in job.pictures:
            drawn = draw_slides(item["deck"], job.workdir / item["deck"].stem, [item["number"]])
            if not drawn:
                offers["error"] = "Pictures of the versions need PowerPoint or LibreOffice on this PC."
                return False
            job.pictures[item["print"]] = drawn[0]
        offers["items"].append({**item, "picture": job.pictures[item["print"]]})
        return True

    def take(self, job: Job, number: int):
        """The user chose one of the versions."""
        with job.dressing:
            offers = job.offers
            if not offers or offers["base"] != job.version or not 0 <= number < len(offers["items"]):
                raise UserError("The slides have changed since. Look at the versions again.")
            offers["stop"].set()
            self._change(job, offers["items"][number]["version"])

    @staticmethod
    def offered(job: Job) -> dict:
        o = job.offers
        if not o or o["base"] != job.version:
            return {"slide": 0, "status": "none", "items": [], "message": "", "error": "", "kinds": []}
        return {**{k: o[k] for k in ("slide", "status", "message", "error", "kinds")}, "id": f"{o['base']}-{o['key']}", "items": [{"label": i["label"], "kind": i["kind"], "print": i["print"][:12]} for i in list(o["items"])]}

    # ── pictures, charts and tables to choose from ───────────────────────────────────────────────
    def visuals(self, job: Job) -> list:
        job.material = job.material or Material.of(job.doc)
        editor = Editor(job.material, self._now(job), job.layout, None, files=self._files(job))
        editor.open_files()

        def used(item):
            on = [i for i, s in enumerate(job.plan.sections) for v in [s.picture, *s.items] if v is not None and same(v, item)]
            return [n for n, p in enumerate(job.layout, 1) if p["key"].isdigit() and int(p["key"]) in on]

        def same(a, b):
            if a.kind == "image" or b.kind == "image":
                return a.kind == b.kind and a.image == b.image
            x, y = ((v.chart["categories"], [s["values"] for s in v.chart["series"]]) if v.kind == "chart" else v.rows for v in (a, b))
            return a.kind == b.kind and x == y
        out = []
        for name in editor.visuals():
            try:
                item, shown = editor.visual_of(name)
            except (UserError, Refused):
                continue
            entry = {"id": name, "kind": item.kind, "name": shown["text"], "page": shown["page"], "file": shown.get("file", ""), "on": used(item)}
            if item.kind == "chart":
                entry["chart"] = {"type": item.chart["type"], "series": [[v or 0 for v in s["values"][:14]] for s in item.chart["series"][:4]]}
            elif item.kind == "table":
                entry["rows"] = [[c[:18] for c in r[:4]] for r in item.rows[:5]]
            out.append(entry)
        return out

    def visual_picture(self, job: Job, name: str) -> Optional[bytes]:
        """A small picture for the choice."""
        editor = Editor(job.material or Material.of(job.doc), self._now(job), job.layout, None, files=self._files(job))
        found = next((p for p in editor.m.pictures if p.id == name), None)
        if found is None and name in editor.files and editor.files[name].kind == "image":
            return editor.files[name].picture(320, flat=False)[0]
        if found is None and "." in name:
            file, _, inner = name.partition(".")
            found = next((p for p in editor.files[file].read().pictures if p.id == inner), None) if file in editor.files and editor.files[file].kind == "document" else None
        return smaller(found.data) if found is not None else None

    @staticmethod
    def _files(job: Job) -> dict:
        return {f"f{i}": f for i, f in enumerate(job.files, 1)}

    def ask(self, job: Job, text: str, slide: Optional[int], part: str, cfg: ProviderConfig, files: tuple = ()):
        """A command from the chat. The model needs a few seconds, so the window looks in from time to time."""
        entry = {"id": len(job.chat) + 1, "text": text, "status": "working", "message": "Loading the model", "done": [], "failed": [], "answer": "", "quote": "", "page": None, "file": "",
                 "slides": [], "version": 0, "files": [f.public() for f in files]}
        new = []
        for f in files:                                    # each file keeps its name for the whole chat
            if not any(f is x for x in job.files):
                job.files.append(f)
            new.append(f"f{next(i for i, x in enumerate(job.files, 1) if x is f)}")
        job.stop = threading.Event()
        job.chat.append(entry)
        self.pool.submit(self._talk, job, entry, slide, part, cfg, tuple(new))

    def _talk(self, job: Job, entry: dict, slide, part, cfg, new=()):
        replies, out, error = [], None, ""
        try:
            if entry["text"].strip(" .!").lower() in UNDO and not new:
                out = Outcome(undo=True)
            else:
                llm = build_llm(cfg)
                llm.should_stop = job.stop.is_set
                llm.on_reply = lambda asked, raw: replies.append(raw)

                def progress(message):
                    entry["message"] = message
                    llm.on_tokens = lambda n, rate: entry.update(message=f"{message} ({n} tokens, {rate:.0f} per second)")
                if job.suit is not None:
                    out = Tailor(job.read, job.suit, llm, self._files(job), progress, job.workdir, job.source_path).run(entry["text"])
                else:
                    job.material = job.material or Material.of(job.doc)
                looks = [str(k["slide"]) for k in read_kinds(job.style_path)[2]] if job.style_path and job.suit is None else []
                out = out or Editor(job.material, self._now(job), job.layout, llm, looks, job.chat[:-1], progress, job.opts.strict_numbers,
                             job.opts.mode == "restyle", self._files(job), new).run(entry["text"], slide, part)
            if job.stop.is_set():
                raise Cancelled()
            entry["message"] = "Building the slides" if job.suit is None else "Building the file"
            if out.undo:
                if self.undo(job):
                    out.done.append("Last change undone")
                else:
                    out.failed.append("There is nothing to undo.")
            elif out.version is not None and job.suit is not None:
                with job.dressing:
                    self._change(job, out.version)
                entry["version"] = job.version
            elif out.version is not None:
                before = job.opts.formats
                self._own_style(job, out.version)
                with job.dressing:
                    self._change(job, out.version)
                for note in unreadable(out.version, job.layout, before):
                    out.failed.append(note)
                    if "stays everywhere" in note:
                        out.done = [d for d in out.done if not d.startswith(f"{note.split(' color')[0]} on all slides: color")]
                places = {str(i) for i, s in enumerate(job.plan.sections) if any(s is t for t in out.touched)}
                entry["slides"], entry["version"] = [n for n, s in enumerate(job.layout, 1) if s["key"] in places], job.version       # the numbers are true for this version only
            entry.update(done=[d for d in out.done if d], failed=out.failed, answer=out.answer, quote=out.quote, page=out.page, file=out.file, elsewhere=out.elsewhere, status="done")
            if out.version is None and not out.undo:
                self._later(job)                                # otherwise it is kept when the new slides are drawn
        except Cancelled:
            entry["status"], error = "cancelled", "cancelled"
        except (UserError, LLMError) as e:
            stopped = job.stop.is_set()
            error = redact(str(e), [cfg.api_key])
            entry.update(status="cancelled" if stopped else "error", failed=[] if stopped else [error])
        except Exception as e:  # noqa: BLE001 - last resort, never leak internals to the UI
            log.exception("chat of job %s failed", job.id)
            error = f"{type(e).__name__}: {e}"
            entry.update(status="error", failed=[f"Unexpected error ({type(e).__name__}). {'The slides are' if job.suit is None else 'The file is'} unchanged."])
        finally:
            try:
                log_line(config.HOME / "chat-log.txt", entry["text"], replies, out, error)
            except OSError as e:
                log.info("chat log: %s", e)

    @staticmethod
    def _own_style(job: Job, new: Version):
        """An attached presentation becomes the example. The slides are built from it again and again, so it gets a copy."""
        if new.style is None or new.style == job.style_path:
            return
        if new.style_key not in job.styles:
            safe_zip_check(new.style)
            copy = job.workdir / f"style{job.version + 1}{new.style.suffix.lower()}"
            shutil.copyfile(new.style, copy)
            job.styles[new.style_key] = normalize_ooxml(copy, job.workdir)
        new.style = job.styles[new.style_key]

    def _run(self, job: Job):
        if job.status == "cancelled":
            return
        job.status = "running"
        try:
            self._progress(job, "reading", 0.02, "Reading document")
            self._proper(job)
            self._recognise(job)
            if job.opts.mode in ("convert", "check", "compare", *HELPERS):
                {"convert": self._convert, "check": self._check, "compare": self._compare}.get(job.opts.mode, self._help)(job)
                if job.closer and job.audit["sentences"]:
                    self.look_closer(job, job.cfg)
                job.status, job.stage, job.progress, job.message = "done", "done", 1.0, "Done"
                self._later(job)
                return
            if job.pasted_text is not None:
                doc = parse_text(job.pasted_text, "Pasted text")
            else:
                doc = read_document(job.source_path, job.source_ext, job.workdir, job.data_json, plans=job.opts.mode == "summarize")
                if doc.title == job.source_path.stem:
                    doc.title = Path(job.source_name).stem
            if job.others:
                parts = [(job.source_name, doc)]
                for path, ext, name in job.others:
                    self._progress(job, "reading", 0.03, f"Reading {name}")
                    (folder := job.workdir / f"{path.stem}files").mkdir(exist_ok=True)
                    one = read_document(path, ext, folder, plans=job.opts.mode == "summarize")
                    if one.title == path.stem:
                        one.title = Path(name).stem
                    if one.blocks:
                        parts.append((name, one))
                    else:
                        job.warnings.append(f"{name} has no readable content and was left out.")
                doc = Document.together(parts) if len(parts) > 1 else doc
            job.doc = doc
            job.warnings.extend(doc.warnings)
            if not doc.blocks:
                raise UserError("The document has no readable content.")
            style = None
            if job.style_path is not None:
                safe_zip_check(job.style_path)
                style = job.style_path = job.styles[job.style_key] = normalize_ooxml(job.style_path, job.workdir)
            target = self._target(job)

            if job.opts.mode == "restyle":
                plan = blocks_to_plan(doc)
                job.stats = {"sections": len(plan.sections), "ai_used": False}
            else:
                llm = build_llm(job.cfg)
                plan, stats, warns = summarize(doc, llm, job.opts, lambda s, f, m: self._progress(job, s, f, m),
                                               job.cancel.is_set)
                job.removed = stats.pop("removed", [])
                job.stats = {**stats, "ai_used": True}
                job.sources = [{"title": s.title, "items": s.sources} for s in plan.sections if s.sources]
                job.warnings.extend(warns)
            if job.cancel.is_set():
                raise Cancelled()

            self._progress(job, "rendering", 0.92, "Building the file")
            job.plan = plan
            self._build(job, style, target)
            job.status, job.stage, job.progress, job.message = "done", "done", 1.0, "Done"
            self._later(job)
        except Cancelled:
            job.status, job.message = "cancelled", "Cancelled"
        except (UserError, LLMError) as e:
            job.status, job.stage = "error", "error"
            job.error, job.need = redact(str(e), [job.cfg.api_key]), "ocr" if isinstance(e, ocr.Missing) else ""
        except Exception as e:  # noqa: BLE001 - last resort, never leak internals to the UI
            log.exception("job %s failed", job.id)
            job.status, job.stage = "error", "error"
            job.error = f"Unexpected error ({type(e).__name__}). See the service log."


manager = JobManager()


def new_job_id() -> str:
    return uuid.uuid4().hex
