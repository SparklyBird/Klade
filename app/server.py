"""Klade's local web server: the UI, settings and jobs. Started by app.desktop (own window) or directly:

    python -m app.server            # http://127.0.0.1:8137
"""
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Optional, Union
from urllib.parse import urlparse

import uvicorn
from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from . import __version__, attach, config, examples, finder, helpers, jobs, kinds, loading, ocr, recent, styles
from . import plan as plans
from .convert import looks as sheet_looks
from .convert.suit import EXTS as CONVERT_EXTS
from .helpers import bank, find, kept, open_files, stamp
from .jobs import Job, manager, new_job_id
from .llm import LLMError, PROVIDER_LABELS, detect_provider, gguf, list_models, pick_default_model, runtime
from .llm.local import find_projector, held_here, resolve_model_path
from .models import DESIGN, CheckOptions, CompareOptions, Formats, JobOptions, ProviderConfig, SheetOptions
from .render import designs, measure
from .render.pptx_builder import read_kinds
from .util import UserError, normalize_ooxml, redact, safe_zip_check, swap

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
HOME = config.HOME
SETTINGS_FILE = HOME / "settings.json"
EXAMPLE_EXTS = {".xlsx", ".xlsm"}
STATIC = Path(__file__).resolve().parent / "static"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}


@asynccontextmanager
async def lifespan(_):
    threading.Thread(target=manager.leftovers, daemon=True).start()
    yield
    manager.shutdown()


app = FastAPI(title="Klade", version=__version__, lifespan=lifespan)


# ---- only this computer may talk to the server -----------------------------------------------------
@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.url.path.startswith("/api"):
        host_hdr = request.headers.get("host", "")
        host = host_hdr.split("]")[0] + "]" if host_hdr.startswith("[") else host_hdr.split(":")[0]
        if host not in LOCAL_HOSTS:
            return JSONResponse({"detail": "Local access only"}, 403)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if request.headers.get("x-klade") != "1" or (origin and urlparse(origin).netloc != host_hdr):
                return JSONResponse({"detail": "Cross-site request blocked"}, 403)
    return await call_next(request)


# ---- uploads and model check ----------------------------------------------------------------------
_MAGIC = {".pdf": b"%PDF", ".pptx": b"PK\x03\x04", ".docx": b"PK\x03\x04", ".potx": b"PK\x03\x04",
          ".dotx": b"PK\x03\x04", ".xlsx": b"PK\x03\x04", ".xlsm": b"PK\x03\x04", ".msg": b"\xd0\xcf\x11\xe0"}


async def save_upload(up: UploadFile, dest_base: Path, allowed: set) -> Path:
    ext = Path(up.filename or "").suffix.lower()
    if ext not in allowed:
        raise HTTPException(415, f"Unsupported file type '{ext or 'none'}'. Allowed: {', '.join(sorted(allowed))}")
    dest = dest_base.with_suffix(ext)
    limit, size = config.MAX_UPLOAD_MB * 1024 * 1024, 0
    with open(dest, "wb") as f:
        while chunk := await up.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                raise HTTPException(413, f"File is larger than {config.MAX_UPLOAD_MB} MB")
            f.write(chunk)
    magic = _MAGIC.get(ext)
    if magic and dest.read_bytes()[:4] not in (magic, b"\xd0\xcf\x11\xe0" if magic != b"%PDF" else magic):      # a locked Office file gets its own message later
        raise HTTPException(415, f"File content does not look like a {ext} file")
    return dest


MOST_FILES = 30
TABLES = {".xlsx", ".xlsm", ".csv"}
HELPER_EXTS = {"letters": {".docx"} | TABLES, "next": {".docx"} | TABLES, "proof": {".docx"}, "bank": CONVERT_EXTS | bank.EXTS, "invoices": CONVERT_EXTS | bank.EXTS, "paid": CONVERT_EXTS | bank.EXTS,
               "hide": {".docx", ".pdf", ".txt", ".md"}, "back": {".docx", ".txt", ".md"}, "pages": {".pdf"}, "dates": CONVERT_EXTS, "match": CONVERT_EXTS, "calc": CONVERT_EXTS, "pay": CONVERT_EXTS, "slips": CONVERT_EXTS, "balance": CONVERT_EXTS | bank.EXTS, "partners": CONVERT_EXTS, "receipts": CONVERT_EXTS, "accounts": CONVERT_EXTS | bank.EXTS, "explain": CONVERT_EXTS, "contract": CONVERT_EXTS, "form": config.SOURCE_EXTS, "names": config.SOURCE_EXTS | CONVERT_EXTS | bank.EXTS | {".eml", ".msg"}, "mail": {".eml", ".msg"}, "word": {".pdf"}, "swap": open_files.EXTS, "hours": CONVERT_EXTS | {".txt", ".md"}, "join": CONVERT_EXTS, "stamp": stamp.EXTS}


def _name_of(up: UploadFile) -> str:
    return Path((up.filename or "").replace("\\", "/")).name[:200]


def _options(text: str) -> dict:
    try:
        d = json.loads(text or "{}")
    except ValueError:
        d = None
    if not isinstance(d, dict):
        raise HTTPException(422, "Invalid options.")
    return d


def has_model(cfg: ProviderConfig) -> bool:
    return bool(cfg.model_path.strip() if cfg.mode == "local" else cfg.api_key or cfg.base_url)


async def create_job(source: Optional[UploadFile], text: Optional[str], style: Optional[UploadFile],
                     data: Optional[UploadFile], options: str, cfg: ProviderConfig, style_key: str = "", others: tuple = (), before: Optional[Job] = None) -> dict:
    try:
        opts = JobOptions(**_options(options))
    except (ValueError, ValidationError, TypeError) as e:
        raise HTTPException(422, f"Invalid options: {str(e)[:200]}")
    has_source = source is not None and bool(source.filename) or before is not None
    if opts.mode == "write" and not opts.helper.request.strip():
        raise HTTPException(422, "Say what the file should be about.")
    if opts.mode == "find":
        try:
            find.folder_of(opts.helper.folder)
        except UserError as e:
            raise HTTPException(422, str(e))
    if helpers.needs_model(opts.mode, opts.helper) and not has_model(cfg):
        raise HTTPException(400, "This needs the AI. Open Settings and choose a model or enter an API key.")
    if not has_source and not (text and text.strip()) and opts.mode not in ("write", "bill", "hours", "find"):
        raise HTTPException(422, "Provide a document or paste text.")
    if opts.mode == "restyle" and not (style is not None and style.filename):
        raise HTTPException(422, "Upload a document to use as style.")
    others = [o for o in others if o.filename]
    if opts.mode == "compare" and (not has_source or len(others) != 1):
        raise HTTPException(422, "Two files are needed to compare them.")
    if opts.mode == "check" and len(others) > 1 and not opts.joined:
        raise HTTPException(422, "Only one report of last year can be added.")
    if not (opts.compare.numbers or opts.compare.texts):
        raise HTTPException(422, "Choose what to compare.")
    if len(others) >= MOST_FILES:
        raise HTTPException(422, f"At most {MOST_FILES} files at once.")
    if others and not (opts.joined or opts.mode in ("check", "compare", "summarize", "ask", "invoices", "bank", "letters", "paid", "next", "pages", "dates", "match", "receipts", "accounts", "explain", "contract", "form", "names", "balance", "partners", "word", "swap", "digest", "minutes", "join", "stamp")):
        raise HTTPException(422, "Send one file after the other.")
    allowed = CONVERT_EXTS if opts.mode in ("convert", "check", "compare") else HELPER_EXTS.get(opts.mode, config.SOURCE_EXTS)
    allowed = allowed | (config.PICTURES if opts.mode not in ("letters", "proof", "next", "back", "match", "mail", "swap") else set())
    job = Job(id=new_job_id(), workdir=manager.new_workdir(), opts=opts, cfg=cfg, style_key=style_key, closer=opts.mode == "check" and opts.check.closer and has_model(cfg))
    try:
        if before is not None:
            made = before.result
            job.source_ext, job.source_name = made["path"].suffix.lower(), made["filename"]
            if job.source_ext not in allowed:
                raise HTTPException(415, f"Unsupported file type '{job.source_ext}'. Allowed: {', '.join(sorted(allowed))}")
            job.source_path = Path(shutil.copyfile(made["path"], job.workdir / f"source{job.source_ext}"))
        elif has_source:
            job.source_path = await save_upload(source, job.workdir / "source", allowed)
            job.source_ext, job.source_name = job.source_path.suffix.lower(), _name_of(source)
            for i, o in enumerate(others, 2):
                path = await save_upload(o, job.workdir / f"source{i}", allowed)
                job.others.append((path, path.suffix.lower(), _name_of(o)))
        elif opts.mode in ("write", "bill", "hours", "find"):
            job.source_name = ""
        else:
            job.pasted_text, job.source_name = text, "Pasted text"
        if style is not None and style.filename:
            job.style_path = await save_upload(style, job.workdir / "style", EXAMPLE_EXTS if opts.mode == "convert" else config.STYLE_EXTS)
        if data is not None and data.filename:
            job.data_json = (await data.read(2_000_000))
    except HTTPException:
        shutil.rmtree(job.workdir, ignore_errors=True)   # not submitted yet, so not in the manager
        raise
    manager.submit(job)
    return {"id": job.id}


def _model_note(d: dict, n_ctx: int, gpu: Optional[dict]) -> str:
    """One plain sentence about where the model will run."""
    if gpu is None:
        return "No NVIDIA GPU was found, so it runs on the CPU and is slow."
    if not d["layers"]:
        return ""
    own = held_here()                                     # the model of this program is no reason to call it slow
    if says := gguf.crowded(d, n_ctx, gpu, own):
        return says
    n = gguf.suggest_gpu_layers(d, n_ctx, gpu["freeMiB"] + own)
    free = f"{(gpu['freeMiB'] + own) / 1024:.1f} GB of graphics memory is free"
    if n < 0:
        return f"It fits on the GPU ({free})."
    if n >= 0.85 * d["layers"]:
        return f"Nearly all of it runs on the GPU: about {n} of {d['layers']} layers ({free})."
    return (f"It is bigger than your graphics memory ({free}). About {n} of {d['layers']} layers run on the GPU, "
            "the rest on the CPU, so it is slower.")


def check_model(model_path: str, n_ctx: int = 8192) -> dict:
    rt = runtime.info()
    base = {"runtime": rt["version"], "ready": False}
    try:
        p = resolve_model_path(model_path)
    except LLMError as e:
        return {**base, "exists": False, "message": str(e)}
    out = {**base, "exists": True, "gguf": True, "sizeBytes": p.stat().st_size}
    try:
        d = gguf.describe_model(p)
    except (gguf.GGUFError, OSError) as e:
        return {**out, "gguf": False, "message": f"File found, but it is not a usable GGUF model. {e}"}
    out.update(name=str(d["name"])[:120], arch=d["arch"], layers=d["layers"])
    if not rt["installed"]:
        return {**out, "message": f"Model found: {out['name']}. The runtime is missing. {runtime.INSTALL_HINT}."}
    if runtime.arch_supported(d["arch"]) is False:
        return {**out, "message": f"Model found: {out['name']}. The installed llama-cpp-python {rt['version'] or ''} "
                                  f"is too old for it. {runtime.INSTALL_HINT} to update."}
    gpu = gguf.detect_gpu()
    if gpu and not runtime.gpu_build():
        return {**out, "message": f"Model found: {out['name']}. It works, but only on the CPU, which is slow. "
                                  f"{runtime.INSTALL_HINT} to use your {gpu['name']}."}
    note = f"{_model_note(d, n_ctx, gpu)} {'It can see pictures in the chat.' if find_projector(p) else ''}".strip()
    return {**out, "ready": True, "message": f"Model found: {out['name']}. {note}".strip()}


# ---- settings ------------------------------------------------------------------------------------
class SettingsIn(BaseModel):
    mode: Literal["api", "local"] = "api"
    apiKey: Optional[str] = None
    clearKey: bool = False
    provider: Optional[str] = None
    model: Optional[str] = None
    modelPath: str = ""
    writerPath: Optional[str] = None                            # None: stays as it is
    baseUrl: Optional[str] = None
    nCtx: int = Field(8192, ge=2048, le=262144)
    nGpuLayers: int = Field(-1, ge=-1, le=1000)


def _load() -> dict:
    try:
        d = json.loads(SETTINGS_FILE.read_text("utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2)
    swap(tmp, SETTINGS_FILE)


def _mask(key: str) -> str:
    return "" if not key else (key[:6] + "••••" + key[-4:] if len(key) > 14 else "••••")


def _view(d: dict) -> dict:
    key = d.get("apiKey", "")
    det = detect_provider(key) if key else None
    prov = d.get("provider") or ("custom" if d.get("baseUrl") else det)
    return {"mode": d.get("mode", "api"), "hasKey": bool(key), "apiKeyMasked": _mask(key),
            "detectedProvider": det, "provider": d.get("provider"),
            "providerLabel": PROVIDER_LABELS.get(prov) if prov else None, "model": d.get("model"),
            "modelPath": d.get("modelPath", ""), "writerPath": d.get("writerPath", ""), "baseUrl": d.get("baseUrl"),
            "nCtx": d.get("nCtx", 8192), "nGpuLayers": d.get("nGpuLayers", -1)}


@app.get("/api/health")
def health():
    return {"app": "Klade", "ok": True, "version": __version__}


Hex = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


class LookBody(BaseModel):
    back: Hex
    ink: Hex
    soft: Hex
    line: Hex
    bar: Hex
    lang: Literal["en", "lv", "ru"] = "en"


@app.post("/api/look")
def keep_look(body: LookBody):
    """The small window that comes before this one has the same colors and speaks the same language."""
    loading.look(body.model_dump())
    return {"ok": True}


@app.get("/api/settings")
def get_settings():
    return _view(_load())


@app.put("/api/settings")
def put_settings(body: SettingsIn):
    d = _load()
    if body.clearKey:
        d.pop("apiKey", None)
    elif body.apiKey and body.apiKey.strip():
        d["apiKey"] = body.apiKey.strip()
    d.update(mode=body.mode, provider=body.provider or None, model=(body.model or "").strip() or None,
             modelPath=body.modelPath.strip().strip('"'), baseUrl=(body.baseUrl or "").strip() or None,
             nCtx=body.nCtx, nGpuLayers=body.nGpuLayers)
    if body.writerPath is not None:
        d["writerPath"] = body.writerPath.strip().strip('"')
    _save(d)
    return _view(d)


class KeyBody(BaseModel):
    apiKey: str = ""


class ModelsBody(BaseModel):
    apiKey: str = ""
    provider: Optional[str] = None
    baseUrl: Optional[str] = None


class PathBody(BaseModel):
    modelPath: str = ""
    nCtx: int = Field(8192, ge=2048, le=262144)


@app.post("/api/settings/detect-key")
def detect(body: KeyBody):
    p = detect_provider(body.apiKey)
    return {"provider": p, "label": PROVIDER_LABELS.get(p) if p else None}


@app.post("/api/settings/models")
def models(body: ModelsBody):
    key = body.apiKey.strip() or _load().get("apiKey", "")
    provider = body.provider or ("custom" if body.baseUrl else detect_provider(key))
    if not provider:
        raise HTTPException(400, "Could not recognise this API key. Choose the provider manually.")
    try:
        ids = list_models(provider, key, body.baseUrl)
    except LLMError as e:
        raise HTTPException(400, str(e))
    return {"provider": provider, "label": PROVIDER_LABELS.get(provider), "models": sorted(ids),
            "defaultModel": pick_default_model(provider, ids)}


@app.post("/api/settings/check-model")
def check(body: PathBody):
    return check_model(body.modelPath, body.nCtx)


def _provider() -> ProviderConfig:
    s = _load()
    return ProviderConfig(mode=s.get("mode", "api"), api_key=s.get("apiKey", ""), provider=s.get("provider"),
                          model=s.get("model"), base_url=s.get("baseUrl"), model_path=s.get("modelPath", ""), writer_path=s.get("writerPath") or "",
                          n_ctx=s.get("nCtx", 8192), n_gpu_layers=s.get("nGpuLayers", -1))


# ---- jobs ----------------------------------------------------------------------------------------
@app.post("/api/jobs")
async def post_job(source: Optional[UploadFile] = File(None), text: Optional[str] = Form(None),
                   style: Optional[UploadFile] = File(None), data: Optional[UploadFile] = File(None),
                   options: str = Form("{}"), style_key: str = Form("", max_length=300), others: list[UploadFile] = File([]), follow: str = Form("", max_length=64)):
    """follow: a finished job whose result is the source of this one"""
    cfg = _provider()
    mode = _options(options).get("mode", "summarize")
    if mode == "summarize" and cfg.mode == "api" and not cfg.api_key and not cfg.base_url:
        raise HTTPException(400, "Open Settings and enter an API key (or switch to a local model).")
    before = None
    if follow:
        before = manager.get(follow)
        if not before or before.status != "done" or not before.result:
            raise HTTPException(404, "Result not ready")
    return await create_job(source, text, style, data, options, cfg, style_key, tuple(others), before)


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    job = manager.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    return manager.public(job)


@app.get("/api/jobs/{job_id}/style")
def job_style(job_id: str):
    """The example deck of these slides, for the window when it does not have it: attached in the chat, or from last time."""
    job = manager.get(job_id)
    if not job or job.style_path is None:
        raise HTTPException(404, "No example deck")
    return FileResponse(job.style_path, filename=(job.style_key.split("|")[0] or job.style_path.name))


@app.get("/api/jobs/{job_id}/download")
def job_download(job_id: str, format: Literal["", "pdf", "comments", "clean", "zip", "xlsx", "text", "word", "xml", "csv", "eml", "ics"] = ""):
    job = manager.get(job_id)
    if not job or job.status != "done" or not job.result or format == "comments" and job.marked is None:
        raise HTTPException(404, "Result not ready")
    if format in ("clean", "zip", "xlsx", "text", "word", "xml", "csv", "eml", "ics") or format == "pdf" and format in job.extra:
        if format not in job.extra:
            raise HTTPException(404, "Result not ready")
        path, name = job.extra[format]
        return FileResponse(path, filename=name)
    if format == "comments":
        return FileResponse(job.marked, filename=Path(job.result["filename"]).stem + " - comments.docx")
    if format == "pdf":
        try:
            return FileResponse(manager.pdf(job), filename=Path(job.result["filename"]).stem + ".pdf")
        except UserError as e:
            raise HTTPException(400, str(e))
    return FileResponse(job.result["path"], filename=job.result["filename"])


@app.get("/api/jobs/{job_id}/slides/{number}")
def job_slide(job_id: str, number: int, full: bool = False):
    job = manager.get(job_id)
    if full and job and job.big.get("version") == job.version and 1 <= number <= len(job.big["pictures"]):
        return FileResponse(job.big["pictures"][number - 1], media_type="image/png")
    if job and number > len(job.slides) > 0 and (path := manager.page(job, number)) is not None:
        return FileResponse(path, media_type="image/png")
    if not job or not 1 <= number <= len(job.slides):
        raise HTTPException(404, "No such slide")
    return FileResponse(job.slides[number - 1], media_type="image/png")


@app.post("/api/jobs/{job_id}/look")
async def job_look(job_id: str, design: str = Form("", pattern=DESIGN), follow: str = Form("", pattern=r"^(|mix|\d{1,4})$"),
                   formats: str = Form("{}", max_length=200_000), style_key: str = Form("", max_length=300), style: Optional[UploadFile] = File(None)):
    """Another design, example deck or other formats for slides that are already made."""
    job = _finished(job_id)
    try:
        wanted = TypeAdapter(Formats).validate_json(formats)
    except ValidationError as e:
        raise HTTPException(422, "Sizes go from 6 to 96 points." if "size" in str(e) else "This format is not possible.")
    path = job.styles.get(style_key) if style_key else None
    if style is not None and style.filename:
        path = await save_upload(style, job.workdir / f"style{job.version + 1}", config.STYLE_EXTS)
    elif style_key and path is None:
        raise HTTPException(409, "Send the example deck again.")
    try:
        await run_in_threadpool(manager.change_look, job, path, design, follow, wanted, style_key)
    except UserError as e:
        raise HTTPException(400, str(e))
    return manager.public(job)


# ---- a document as Excel workbook or PDF ----------------------------------------------------------
@app.get("/api/sheet-looks")
def list_sheet_looks(color: str = Query("", pattern=r"^(|[0-9A-Fa-f]{6})$")):
    """The ready looks for workbooks. color: the main color the user picked."""
    return [{"id": k, "name": name, **sheet_looks.built_in(f"{k}#{color}" if color else k).facts()} for k, (name, _) in sheet_looks.LOOKS.items()]


@app.post("/api/sheet-look")
async def read_sheet_look(style: UploadFile = File(...)):
    """The look of an example workbook."""
    folder = Path(tempfile.mkdtemp(prefix="klade_style_"))
    try:
        path = await save_upload(style, folder / "style", EXAMPLE_EXTS)
        return (await run_in_threadpool(sheet_looks.from_example, path)).facts()
    except UserError as e:
        raise HTTPException(400, str(e))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


@app.post("/api/jobs/{job_id}/suit")
async def job_suit(job_id: str, options: str = Form("{}", max_length=2000), kind: Literal["xlsx", "pdf"] = Form("xlsx"), style_key: str = Form("", max_length=300), style: Optional[UploadFile] = File(None)):
    """Another look for the workbook or PDF, or the other one of the two."""
    job = _finished(job_id)
    if job.suit is None:
        raise HTTPException(400, "This works with converted documents only.")
    try:
        wanted = SheetOptions.model_validate_json(options)
    except ValidationError:
        raise HTTPException(422, "These settings are not possible.")
    path = job.styles.get(style_key) or (job.suit.example if style_key and job.suit.example_key == style_key else None)
    if style is not None and style.filename:
        path = await save_upload(style, job.workdir / f"style{job.version + 1}", EXAMPLE_EXTS)
    elif style_key and path is None:
        raise HTTPException(409, "Send the example again.")
    return await _changed(manager.change_suit, job_id, wanted, kind, path if style_key else None, style_key)


@app.get("/api/jobs/{job_id}/sheets")
def job_sheets(job_id: str):
    """The first rows of every sheet, for the preview."""
    job = manager.get(job_id)
    if not job or job.suit is None and job.state is None:
        raise HTTPException(404, "Result not ready")
    return job.sheets


def _finished(job_id: str, slides=False) -> Job:
    """A job whose slides, workbook or PDF can be changed now. slides: only a presentation."""
    job = manager.get(job_id)
    if not job or job.status != "done" or job.plan is None and (slides or job.suit is None):
        raise HTTPException(404, "Result not ready")
    if job.chatting:
        raise HTTPException(409, "Klade is still working on your last request.")
    return job


@app.post("/api/jobs/{job_id}/undo")
async def job_undo(job_id: str):
    if (job := manager.get(job_id)) is not None and job.state is not None:
        return await _helped(manager.unact, job)
    return await _changed(manager.undo, job_id)


@app.post("/api/jobs/{job_id}/redo")
async def job_redo(job_id: str):
    return await _changed(manager.redo, job_id)


class TextEdit(BaseModel):
    do: Literal["text"]
    slide: int = Field(ge=1, le=999)
    line: str = Field(pattern=r"^(title|\d{1,2})$")
    text: str = Field(min_length=1, max_length=400)


class RemoveEdit(BaseModel):
    do: Literal["remove"]
    slide: int = Field(ge=1, le=999)
    lines: list[int] = Field(min_length=1, max_length=20)


class MoveEdit(BaseModel):
    do: Literal["move"]
    slide: int = Field(ge=1, le=999)
    after: int = Field(ge=1, le=999)


class DeleteEdit(BaseModel):
    do: Literal["delete"]
    slides: list[int] = Field(min_length=1, max_length=60)


class ShowEdit(BaseModel):
    do: Literal["show"]
    slide: int = Field(ge=1, le=999)
    what: str = Field("none", max_length=20)                # a picture or table of the report, a form like "pie", or "none"
    file: str = Field("", max_length=40)                    # or an attached picture
    at: int = Field(0, ge=0, le=99)                         # which one, when the slide's section has several


class ArrangeEdit(BaseModel):
    do: Literal["arrange"]
    slide: int = Field(ge=1, le=999)
    as_: str = Field(alias="as", max_length=20)


@app.post("/api/jobs/{job_id}/edit")
async def job_edit(job_id: str, body: Annotated[Union[TextEdit, RemoveEdit, MoveEdit, DeleteEdit, ShowEdit, ArrangeEdit], Body(discriminator="do")]):
    """A text or the order of slides, changed by hand."""
    return await _changed(manager.by_hand, job_id, body.model_dump(by_alias=True))


@app.get("/api/jobs/{job_id}/visuals")
def job_visuals(job_id: str):
    """Everything that can stand beside the text: from the report and from attached files."""
    return manager.visuals(_finished(job_id, slides=True))


@app.get("/api/jobs/{job_id}/visuals/{name}/picture")
def job_visual_picture(job_id: str, name: str):
    job = manager.get(job_id)
    data = manager.visual_picture(job, name) if job and job.doc is not None else None
    if not data:
        raise HTTPException(404, "No such picture")
    return Response(data, media_type="image/png", headers={"Cache-Control": "private, max-age=600"})


@app.post("/api/jobs/{job_id}/present")
def job_present(job_id: str):
    """Asks for sharp pictures of all slides. Call again until they are ready."""
    return {"ready": manager.enlarge(_finished(job_id, slides=True))}


class OfferBody(BaseModel):
    slide: int = Field(ge=1, le=999)
    kind: Literal["layout", "words"] = "layout"


@app.post("/api/jobs/{job_id}/versions")
def job_offer(job_id: str, body: OfferBody):
    """Asks for other versions of one slide. They are drawn one after the other."""
    job = _finished(job_id, slides=True)
    if body.slide > len(job.layout):
        raise HTTPException(404, "No such slide")
    try:
        manager.offer(job, body.slide, body.kind, _provider() if body.kind == "words" else None)
    except UserError as e:
        raise HTTPException(400, str(e))
    return manager.offered(job)


@app.get("/api/jobs/{job_id}/versions")
def job_offered(job_id: str):
    job = manager.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    return manager.offered(job)


@app.get("/api/jobs/{job_id}/versions/{number}/picture")
def job_offer_picture(job_id: str, number: int):
    job = manager.get(job_id)
    if not job or not job.offers or not 0 <= number < len(job.offers["items"]):
        raise HTTPException(404, "No such version")
    return FileResponse(job.offers["items"][number]["picture"], media_type="image/png")


@app.post("/api/jobs/{job_id}/versions/{number}")
async def job_take(job_id: str, number: int):
    return await _changed(manager.take, job_id, number)


class Fix(BaseModel):
    src: int = Field(ge=0, le=1_000_000)
    text: str = Field(max_length=20_000)


class FixBody(BaseModel):
    changes: list[Fix] = Field(min_length=1, max_length=40)


@app.post("/api/jobs/{job_id}/fix")
async def job_fix(job_id: str, body: FixBody):
    """Corrects numbers or words in a copy of the checked Word file. The file is checked again."""
    return await _corrected(job_id, manager.fix, [(c.src, c.text) for c in body.changes])


@app.post("/api/jobs/{job_id}/unfix")
async def job_unfix(job_id: str):
    return await _corrected(job_id, manager.unfix)


class OkayBody(BaseModel):
    key: str = Field(pattern=r"^[0-9a-f]{16}$")
    off: bool = False


@app.post("/api/jobs/{job_id}/okay")
async def job_okay(job_id: str, body: OkayBody):
    return await _corrected(job_id, manager.okay, body.key, body.off)


class AgainBody(BaseModel):
    check: Optional[CheckOptions] = None
    compare: Optional[CompareOptions] = None
    swap: bool = False                                      # the other one is the older file


@app.post("/api/jobs/{job_id}/again")
async def job_again(job_id: str, body: AgainBody):
    """Looks for something else in the same files."""
    if body.compare is not None and not (body.compare.numbers or body.compare.texts):
        raise HTTPException(422, "Choose what to compare.")
    if body.check is not None:
        return await _corrected(job_id, manager.again, body.check)
    job = manager.get(job_id)
    if not job or job.status != "done" or job.audit is None or job.opts.mode != "compare":
        raise HTTPException(404, "Result not ready")
    await _worked(job, manager.again, None, body.compare, body.swap)
    return manager.public(job)


class CloserBody(BaseModel):
    window: Literal["en", "lv", "ru"] = "en"                # the reasons are written in it


@app.post("/api/jobs/{job_id}/closer")
def job_closer(job_id: str, body: CloserBody = CloserBody()):
    """The model reads the text of a checked file and looks for sentences that contradict each other. The answer comes with the job's status."""
    job = manager.get(job_id)
    if not job or job.status != "done" or job.audit is None or job.opts.mode != "check":
        raise HTTPException(404, "Result not ready")
    if job.chatting or job.helping and job.helping["status"] == "working":
        raise HTTPException(409, "Klade is still working on your last request.")
    job.opts.helper = job.opts.helper.model_copy(update={"window": body.window})
    manager.look_closer(job, _provider())
    return manager.public(job)


async def _corrected(job_id: str, work, *args):
    job = manager.get(job_id)
    if not job or job.status != "done" or job.audit is None or job.opts.mode != "check":
        raise HTTPException(404, "Result not ready")
    if job.chatting or job.helping and job.helping["status"] == "working":
        raise HTTPException(409, "Klade is still working on your last request.")
    await _worked(job, work, *args)
    return manager.public(job)


@app.post("/api/recognise")
async def recognise(file: UploadFile = File(...)):
    """What was dropped on the first page: {"kind", "year"}. Nothing of it is kept."""
    folder = Path(tempfile.mkdtemp(prefix="klade_"))
    try:
        path = await save_upload(file, folder / "file", CONVERT_EXTS | config.SOURCE_EXTS | config.PICTURES | bank.EXTS | TABLES | HELPER_EXTS["mail"])
        return await run_in_threadpool(kinds.recognise, path, path.suffix.lower())
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# ---- one sentence becomes jobs --------------------------------------------------------------------
class PlanFile(BaseModel):
    name: str = Field("", max_length=300)
    kind: str = Field("", max_length=20)


class PlanBody(BaseModel):
    text: str = Field(max_length=4000)
    files: list[PlanFile] = Field([], max_length=MOST_FILES)


_planning = threading.Event()                                   # set = stop thinking


@app.post("/api/plan")
def make_plan(body: PlanBody):
    """What Klade would do, step by step. Nothing is started here."""
    if not body.text.strip():
        raise HTTPException(422, "Write what you want to do.")
    cfg = _provider()
    _planning.clear()

    def model():
        if not (cfg.model_path.strip() if cfg.mode == "local" else cfg.api_key or cfg.base_url):
            return None
        llm = jobs.build_llm(cfg)
        llm.should_stop = _planning.is_set
        return llm
    try:                                                        # in line with the other jobs, two models would not fit
        return manager.pool.submit(plans.plan, body.text, [f.model_dump() for f in body.files], model).result()
    except (UserError, LLMError) as e:
        raise HTTPException(400, "Stopped" if _planning.is_set() else redact(str(e), [cfg.api_key]))


@app.delete("/api/plan")
def stop_plan():
    _planning.set()
    return {"stopped": True}


# ---- helpers: questions, invoices, statements, letters, languages, new files ------------------------
class HelperBody(BaseModel):
    do: str = Field(pattern=r"^[a-z]{1,12}$")
    text: str = Field("", max_length=20_000)
    n: Optional[int] = Field(None, ge=0, le=100_000)
    row: Optional[int] = Field(None, ge=0, le=100_000)
    column: Optional[int] = Field(None, ge=-1, le=1000)
    off: Optional[bool] = None
    field: str = Field("", max_length=200)
    key: str = Field("", max_length=300)
    category: str = Field("", max_length=20)
    kind: str = Field("", max_length=10)
    some: Optional[Annotated[list[int], Field(max_length=2000)]] = None


@app.post("/api/jobs/{job_id}/helper")
async def job_helper(job_id: str, body: HelperBody):
    """One click or wish in a helper. When the model is needed, the answer comes with the job's status."""
    job = manager.get(job_id)
    if not job or job.status != "done" or job.state is None:
        raise HTTPException(404, "Result not ready")
    if job.chatting or job.helping and job.helping["status"] == "working":
        raise HTTPException(409, "Klade is still working on your last request.")
    action = body.model_dump(exclude_none=True)
    if (job.opts.mode, body.do) not in helpers.SLOW:
        return await _helped(manager.act, job, action)
    if not body.text.strip() and job.opts.mode in ("ask", "write"):
        raise HTTPException(422, "Write what to change." if job.opts.mode == "write" else "Write a question.")
    await run_in_threadpool(manager.wish, job, action, _provider())
    return manager.public(job)


async def _worked(job: Job, work, *args):
    """A change to a result. "Start over" may close it in the middle of that, then its files are gone and nobody waits for the answer."""
    try:
        await run_in_threadpool(work, job, *args)
    except UserError as e:
        raise HTTPException(400, str(e))
    except Exception:
        if manager.get(job.id) is None:
            raise HTTPException(404, "Result not ready") from None
        raise


async def _helped(work, job: Job, *args):
    await _worked(job, work, *args)
    return manager.public(job)


async def _changed(work, job_id: str, *args):
    job = _finished(job_id)
    if not job.layout and not (job.suit is not None and work in (manager.undo, manager.redo, manager.change_suit)):
        raise HTTPException(400, "This works with presentations only.")
    await _worked(job, work, *args)
    return manager.public(job)


# ---- text recognition ----------------------------------------------------------------------------
_fetching = {"working": False, "share": 0.0, "error": ""}


@app.get("/api/ocr")
def ocr_state():
    """Can scans be read? And how far is the download of the language files?"""
    return {"ready": ocr.ready(), "megabytes": ocr.MEGABYTES, **_fetching}


@app.post("/api/ocr")
def ocr_get():
    """Downloads the language files once. They come from the Tesseract project, nothing is sent there."""
    if not _fetching["working"] and not ocr.ready():
        _fetching.update(working=True, share=0.0, error="")

        def work():
            try:
                ocr.download(lambda share: _fetching.update(share=round(share, 3)))
            except UserError as e:
                _fetching["error"] = str(e)
            finally:
                _fetching["working"] = False
        threading.Thread(target=work, daemon=True).start()
    return ocr_state()


# ---- corrections that are never suggested again --------------------------------------------------
class WordsBody(BaseModel):
    before: str = Field(max_length=2000)
    after: str = Field("", max_length=2000)


@app.get("/api/words")
def words_list():
    return kept.listed()


@app.post("/api/words/forget")
def words_forget(body: WordsBody):
    return kept.forget(body.before, body.after)


# ---- the user's own styles -----------------------------------------------------------------------
class SlideStyle(BaseModel):
    design: str = Field("", pattern=DESIGN)
    follow: str = Field("", pattern=r"^(|mix|\d{1,4})$")
    formats: Formats = {}


@app.get("/api/styles")
def style_list():
    return styles.listed()


@app.post("/api/styles")
async def style_keep(name: str = Form(max_length=100), kind: Literal["slides", "sheets"] = Form(), options: str = Form("{}", max_length=200_000), job_id: str = Form("", max_length=40),
                     style: Optional[UploadFile] = File(None)):
    """Keeps a look under a name. job_id: the open result, for its example file and what the chat changed."""
    try:
        wanted = (SlideStyle if kind == "slides" else SheetOptions).model_validate_json(options)
    except ValidationError:
        raise HTTPException(422, "This style is not possible.")
    job, folder = manager.get(job_id) if job_id else None, Path(tempfile.mkdtemp(prefix="klade_style_"))
    try:
        path, named, more = None, "", {}
        if style is not None and style.filename:
            path, named = await save_upload(style, folder / "style", config.STYLE_EXTS if kind == "slides" else EXAMPLE_EXTS), _name_of(style)
        elif job and kind == "slides" and job.style_path:
            path, named = job.style_path, job.style_key.split("|")[0]
        elif job and kind == "sheets" and job.suit is not None and job.suit.example:
            path, named = job.suit.example, job.suit.example_name
        if job and kind == "sheets" and job.suit is not None:
            more = job.suit.changes
        kept = wanted.model_dump(exclude={"saved", "paper", "formats"})
        if kind == "slides":
            kept["formats"] = {k: {p: f.model_dump(exclude_defaults=True) for p, f in v.items()} for k, v in wanted.formats.items()}
        return await run_in_threadpool(styles.keep, name, kind, kept, path, named, more)
    except UserError as e:
        raise HTTPException(400, str(e))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


@app.get("/api/styles/{style_id}/example")
def style_example(style_id: str):
    path = styles.example(style_id)
    if path is None:
        raise HTTPException(404, "This style has no example file")
    return FileResponse(path)


@app.delete("/api/styles/{style_id}")
def style_forget(style_id: str):
    return {"deleted": styles.forget(style_id)}


# ---- several results at once ---------------------------------------------------------------------
class SaveAllBody(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=MOST_FILES)


@app.post("/api/save-all")
def save_all(body: SaveAllBody):
    """All results into one new folder in Documents/Klade, which is opened."""
    done = [j for j in map(manager.get, body.ids) if j and j.status == "done" and j.result]
    if not done:
        raise HTTPException(404, "Result not ready")
    try:
        folder = manager.save_all(done)
        show(folder, False)
    except OSError as e:
        raise HTTPException(500, f"Could not save the files: {e.strerror or e}")
    return {"path": str(folder), "files": len(done)}


# ---- files to try -----------------------------------------------------------------------------------
@app.get("/api/examples")
def example_list():
    return examples.there()


@app.get("/api/examples/{name}")
def example_file(name: str):
    if not any(name in names for job, names in examples.there().items() if job != "find"):
        raise HTTPException(404, "Not found")
    return FileResponse(examples.FOLDER / name, filename=name)


# ---- last files -------------------------------------------------------------------------------------
@app.get("/api/recent")
def recent_list():
    return recent.listed()


@app.get("/api/recent/{job_id}/cover")
def recent_cover(job_id: str):
    path = recent.cover(job_id)
    if path is None:
        raise HTTPException(404, "No picture")
    return FileResponse(path, media_type="image/png")


@app.post("/api/recent/{job_id}")
def recent_open(job_id: str):
    try:
        job = manager.reopen(job_id, _provider())
    except UserError as e:
        raise HTTPException(400, str(e))
    if job is None:
        raise HTTPException(404, "This file cannot be opened any more.")
    return manager.public(job)


@app.delete("/api/recent")
def recent_clear():
    """Forgets everything in the list, with the copies Klade kept for it."""
    return {"deleted": sum(recent.forget(d["id"]) for d in recent.listed())}


@app.delete("/api/recent/{job_id}")
def recent_forget(job_id: str):
    return {"deleted": recent.forget(job_id)}


class ChatBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    slide: Optional[int] = Field(None, ge=1, le=999)        # the one that is open in the window
    part: str = Field("", max_length=20)
    files: list[str] = Field([], max_length=attach.MOST)    # ids of attached files


@app.post("/api/jobs/{job_id}/chat")
def job_chat(job_id: str, body: ChatBody):
    """A change in plain words. The answer comes with the job's status."""
    job = manager.get(job_id)
    if job and job.status == "done" and (job.state is not None or job.audit is not None):
        return _talked(job, body.text.strip())
    job = _finished(job_id)
    if not body.text.strip():
        raise HTTPException(422, "Write what to change.")
    if not job.layout and job.suit is None:
        raise HTTPException(400, "The chat does not work with Word documents.")
    slide = body.slide if body.slide and body.slide <= len(job.layout) else None
    files = [attach.shelf.get(i) for i in dict.fromkeys(body.files)]
    if None in files:
        raise HTTPException(409, "Klade was restarted. Attach the file again.")
    try:
        text, named = attach.named_in(body.text.strip())
    except UserError as e:
        raise HTTPException(400, str(e))
    manager.ask(job, text, slide, body.part, _provider(), _unique([*files, *named]))
    return manager.public(job)


def _talked(job: Job, text: str) -> dict:
    """The chat beside a helper, a check or a comparison."""
    if not helpers.talks(job.opts.mode):
        raise HTTPException(400, "There is no chat for this job.")
    if job.chatting or job.helping and job.helping["status"] == "working":
        raise HTTPException(409, "Klade is still working on your last request.")
    if not text:
        raise HTTPException(422, "Write what to change.")
    manager.talk(job, text, _provider())
    return manager.public(job)


def _unique(files: list) -> tuple:
    return tuple({f.id: f for f in files}.values())


# ---- files for the chat --------------------------------------------------------------------------
def _attached(paths: list) -> dict:
    files, errors = [], []
    for p in paths[:attach.MOST]:
        try:
            files.append(attach.shelf.add(p))
        except UserError as e:
            errors.append(str(e))
    if len(paths) > attach.MOST:
        errors.append(f"Only the first {attach.MOST} files were taken.")
    return {"files": [f.public() for f in _unique(files)], "errors": errors}


@app.post("/api/files/clipboard")
def files_from_clipboard():
    """Files that were copied in Explorer. The page asks for them after Ctrl + V, it cannot see their paths itself."""
    return _attached(attach.clipboard_paths())


@app.post("/api/files/pick")
def files_from_window():
    """Opens the file window of the system."""
    paths = attach.pick()
    if paths is None:
        raise HTTPException(501, "No file window could be opened here.")
    return _attached(paths)


class TextBody(BaseModel):
    text: str = Field(max_length=20_000)


@app.post("/api/files/paths")
def files_from_text(body: TextBody):
    """Pasted text that is nothing but paths, as "Copy as path" in Explorer gives it."""
    return _attached(attach.paths_in(body.text))


@app.post("/api/files")
async def file_without_path(file: UploadFile = File(...)):
    """A screenshot, or a file that was dropped onto the window. It has no path, so it gets a temporary copy."""
    data = await file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    try:
        return {"files": [(await run_in_threadpool(attach.shelf.keep, file.filename or "", data)).public()], "errors": []}
    except UserError as e:
        raise HTTPException(400, str(e))


@app.get("/api/files/{file_id}/picture")
def file_picture(file_id: str):
    file = attach.shelf.get(file_id)
    if file is None or file.kind != "image":
        raise HTTPException(404, "No such picture")
    try:
        return Response(file.picture(320, flat=False)[0], media_type="image/png")
    except UserError as e:
        raise HTTPException(404, str(e))


# ---- files that "Find in files" found ---------------------------------------------------------------
class FoundBody(BaseModel):
    n: int = Field(ge=0, le=100_000)
    folder: bool = False


@app.post("/api/jobs/{job_id}/found")
def found_open(job_id: str, body: FoundBody):
    """Opens a file from the list, or the folder it lies in. Only what Klade found can be opened, never any other path."""
    job = manager.get(job_id)
    hits = job.view["hits"] if job and job.opts.mode == "find" and job.status == "done" else []
    if body.n >= len(hits):
        raise HTTPException(404, "Result not ready")
    path = Path(hits[body.n]["path"])
    if not path.is_file():
        raise HTTPException(404, "This file is not there any more. Press “Read the folder again”.")
    try:
        show(path, body.folder)
    except OSError as e:
        raise HTTPException(500, f"Could not open the file: {e.strerror or e}")
    return {"path": str(path)}


@app.delete("/api/found")
def found_forget():
    """Everything Klade has read in folders is deleted from this computer. The files themselves stay."""
    finder.forget()
    return {"gone": True}


@app.post("/api/folder/pick")
def folder_from_window():
    """Opens the window of the system to choose a folder."""
    path = attach.pick_folder()
    if path is None:
        raise HTTPException(501, "No folder window could be opened here. Type or paste its path.")
    return {"path": path}


# ---- the signature for "Stamp and sign" ------------------------------------------------------------
@app.get("/api/signature")
def signature_picture():
    if not stamp.signature().is_file():
        raise HTTPException(404, "No such picture")
    return FileResponse(stamp.signature(), media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/signature")
async def signature_new(file: UploadFile = File(...)):
    """The ink alone is kept, on this computer only."""
    data = await file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    try:
        wide, high = await run_in_threadpool(stamp.keep_signature, data)
    except UserError as e:
        raise HTTPException(400, str(e))
    return {"wide": wide, "high": high}


@app.delete("/api/signature")
def signature_gone():
    stamp.signature().unlink(missing_ok=True)
    return {"gone": True}


@app.delete("/api/jobs/{job_id}/chat")
def job_chat_stop(job_id: str):
    job = manager.get(job_id)
    if job:
        job.stop.set()
    return {"stopped": bool(job)}


class OpenBody(BaseModel):
    folder: bool = False


@app.post("/api/jobs/{job_id}/open")
def job_open(job_id: str, body: OpenBody):
    """Saves the result into Documents/Klade and opens it there, so changes made in PowerPoint are not lost."""
    job = manager.get(job_id)
    if not job or job.status != "done" or not job.result:
        raise HTTPException(404, "Result not ready")
    try:
        path = manager.save(job)
        show(path, body.folder)
    except OSError as e:
        raise HTTPException(500, f"Could not open the file: {e.strerror or e}")
    return {"path": str(path)}


def show(path: Path, folder: bool):
    if sys.platform == "win32":
        if folder:
            subprocess.Popen(f'explorer.exe /select,"{path}"')      # Explorer reads its command line by its own rules
        else:
            os.startfile(str(path))
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path.parent if folder else path)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@app.post("/api/style")
async def read_style(style: UploadFile = File(...)):
    """What Klade will take from an example deck: the colors it really uses, not only those of its theme."""
    folder = Path(tempfile.mkdtemp(prefix="klade_style_"))
    try:
        path = await save_upload(style, folder / "style", {".pptx", ".potx"})
        return await run_in_threadpool(style_facts, path, folder)
    except UserError as e:
        raise HTTPException(400, str(e))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def style_facts(path: Path, folder: Path) -> dict:
    safe_zip_check(path)
    look, follows, kinds = read_kinds(normalize_ooxml(path, folder))        # kinds: when its slides do not look alike
    return {**look.facts(), "follows": follows, "looks": kinds}


@app.get("/api/designs")
def list_designs(color: str = Query("", pattern=r"^(|[0-9A-Fa-f]{6})$")):
    """The built-in designs with their colors and fonts, for the choice in the window. color: the main color the user picked."""
    return _designs(color.upper())


@lru_cache(64)
def _designs(color: str) -> list:
    return [{"id": name, "colors": [f"#{c}" for c in designs.palette(name, 0, color)], **designs.make_design(name, 0, color)[1].facts(), "bodySize": None}      # it depends on the slide
            for name in designs.DESIGNS]


@app.get("/api/fonts")
def list_fonts():
    """The fonts of this computer."""
    return measure.families()


@app.delete("/api/jobs/{job_id}")
def job_delete(job_id: str):
    job = manager.get(job_id)
    if job and job.status == "running":
        manager.cancel(job_id)
        return {"cancelled": True}
    return {"deleted": manager.delete(job_id)}


class Page(StaticFiles):
    """The window. Without a word about it the browser keeps the page for hours and shows the old Klade after an update, or nothing at all."""

    async def get_response(self, path: str, scope):
        r = await super().get_response(path, scope)
        r.headers["Cache-Control"] = "public, max-age=31536000, immutable" if Path(path).parent.name == "assets" and r.status_code in (200, 304) else "no-cache"         # files there have a new name after every change
        return r


if STATIC.is_dir():
    app.mount("/", Page(directory=STATIC, html=True), name="ui")


def main():
    print(f"Klade runs at http://127.0.0.1:{config.PORT}")
    uvicorn.run(app, host="127.0.0.1", port=config.PORT, log_level="warning")


if __name__ == "__main__":
    main()
