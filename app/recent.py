"""The last results, so they can be changed further after Klade was closed. They stay on this computer, in the folder
.klade/recent of the user. Of a presentation the slides and the report are kept. Of workbooks, PDFs, checks and comparisons
the files that went in are kept, and the result is made again from them: that takes a moment and no model. Plain JSON plus the files it points to: a newer Klade reads what it still knows."""
import dataclasses
import hashlib
import json
import logging
import re
import shutil
import time
from pathlib import Path
from typing import Optional

from PIL import Image

from . import config
from .content import Block, Document
from .render import Item, Plan, Section
from .util import swap

log = logging.getLogger("klade.recent")
MOST = 12                       # presentations
MOST_FILES = 30                 # everything else
LARGEST = 60 * 1024 * 1024      # what is bigger is not copied
_KNOWN = {c.__name__: c for c in (Block, Document, Item, Plan, Section)}


def folder() -> Path:
    return config.HOME / "recent"


def _place(job_id: str) -> Optional[Path]:
    return folder() / job_id if re.fullmatch(r"[0-9a-f]{32}", job_id) else None


def _pack(value, files: Path):
    if isinstance(value, bytes):
        name = hashlib.sha1(value).hexdigest()
        if not (files / name).is_file():
            (files / name).write_bytes(value)
        return {"_file": name}
    if dataclasses.is_dataclass(value):
        return {"_is": type(value).__name__, **{f.name: _pack(getattr(value, f.name), files) for f in dataclasses.fields(value)}}
    if isinstance(value, dict):
        return {k: _pack(v, files) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_pack(v, files) for v in value]
    return value


def _unpack(value, files: Path):
    if isinstance(value, list):
        return [_unpack(v, files) for v in value]
    if not isinstance(value, dict):
        return value
    if "_file" in value:
        return (files / Path(value["_file"]).name).read_bytes()
    kind = _KNOWN.get(value.get("_is"))
    inner = {k: _unpack(v, files) for k, v in value.items() if k != "_is"}
    if kind is None:
        return inner
    return kind(**{f.name: inner[f.name] for f in dataclasses.fields(kind) if f.name in inner})


def keep(job_id: str, plan, doc, facts: dict, cover: Optional[Path], style: Optional[Path]):
    """Writes the present state. facts: everything else that is needed, as plain values."""
    place = _place(job_id)
    if place is None:
        return
    files = place / "files"
    files.mkdir(parents=True, exist_ok=True)
    if cover is not None and cover.is_file():
        shutil.copyfile(cover, place / "cover.png")
    if style is not None:
        name = "style" + style.suffix.lower()
        target = place / name
        if not target.is_file() or target.stat().st_size != style.stat().st_size or target.read_bytes() != style.read_bytes():
            shutil.copyfile(style, target)
        facts = {**facts, "style": name}
    text = json.dumps({**facts, "title": plan.title, "time": time.time(), "plan": _pack(plan, files), "doc": _pack(doc, files)}, ensure_ascii=False)
    new = place / "state.new"
    new.write_text(text, "utf-8")
    swap(new, place / "state.json")
    used = set(re.findall(r'"_file": "([0-9a-f]{40})"', text))
    for f in files.iterdir():
        if f.name not in used:
            _gone(f)
    for old in [d for d in listed() if d["mode"] == "slides"][MOST:]:
        forget(old["id"])


def _gone(f: Path):
    """A file that is not needed any more. When a program still holds it, the next time takes it away."""
    try:
        f.unlink(missing_ok=True)
    except PermissionError:
        pass


def keep_files(job_id: str, title: str, mode: str, facts: dict, files: dict, cover: Optional[Path]):
    """mode: xlsx, pdf, check or compare. files: {name in the folder: file}. A name that is not needed any more is removed."""
    place = _place(job_id)
    if place is None or sum(f.stat().st_size for f in files.values()) > LARGEST:
        return
    place.mkdir(parents=True, exist_ok=True)
    for name, file in files.items():
        target = place / name
        if not target.is_file() or target.stat().st_size != file.stat().st_size or target.read_bytes() != file.read_bytes():
            shutil.copyfile(file, target)
    if cover is not None and cover.is_file():
        with Image.open(cover) as im:
            im.thumbnail((480, 680))
            im.convert("RGB").save(place / "cover.png")
    new = place / "state.new"
    new.write_text(json.dumps({**facts, "title": title, "mode": mode, "time": time.time(), "files": list(files)}, ensure_ascii=False), "utf-8")
    swap(new, place / "state.json")
    for f in place.iterdir():
        if f.is_file() and f.name not in files and f.name not in ("state.json", "cover.png"):
            _gone(f)
    for old in [d for d in listed() if d["mode"] != "slides"][MOST_FILES:]:
        forget(old["id"])


def load_files(job_id: str) -> Optional[dict]:
    """What keep_files() was given, with the files as paths. None for a presentation, or when something is gone."""
    place = _place(job_id)
    try:
        d = json.loads((place / "state.json").read_text("utf-8"))
        if d.get("mode", "slides") == "slides":
            return None
        d["files"] = {name: place / Path(name).name for name in d["files"]}
        return d if all(f.is_file() for f in d["files"].values()) else None
    except Exception as e:  # noqa: BLE001
        log.info("recent file %s: %s", job_id, e)
        return None


def listed() -> list:
    """Newest first: id, title, time, what it is, number of slides, and how a check ended."""
    out = []
    for file in folder().glob("*/state.json"):
        try:
            with open(file, encoding="utf-8") as f:
                d = json.load(f)
            out.append({"id": file.parent.name, "title": str(d["title"]), "time": float(d["time"]), "mode": str(d.get("mode") or "slides"), "slides": int(d.get("slides") or 0), "found": d.get("found"), "cover": (file.parent / "cover.png").is_file()})
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.info("%s: %s", file, e)
    return sorted(out, key=lambda d: -d["time"])


def load(job_id: str) -> Optional[dict]:
    """What keep() was given, or None when it is gone or cannot be read any more."""
    place = _place(job_id)
    try:
        d = json.loads((place / "state.json").read_text("utf-8"))
        d["plan"], d["doc"] = _unpack(d["plan"], place / "files"), _unpack(d["doc"], place / "files")
        d["style"] = place / Path(d["style"]).name if d.get("style") else None
        return d if isinstance(d["plan"], Plan) else None
    except Exception as e:  # noqa: BLE001 - an old or damaged entry must not stop anything
        log.info("recent presentation %s: %s", job_id, e)
        return None


def states(mode: str) -> list:
    """[{"id", "title", "state", "source": the file that went in, "text": or the pasted words}] of one of the helpers, newest first"""
    out = []
    for d in listed():
        if d["mode"] == mode:
            try:
                kept = json.loads((_place(d["id"]) / "state.json").read_text("utf-8"))
            except (OSError, ValueError, TypeError):
                continue
            if isinstance(state := kept.get("state"), dict):
                source = next((f for f in _place(d["id"]).glob("source.*") if f.suffix != ".json"), None)
                out.append({"id": d["id"], "title": d["title"], "state": state, "source": source, "text": kept.get("text") or ""})
    return out


def cover(job_id: str) -> Optional[Path]:
    place = _place(job_id)
    return place / "cover.png" if place is not None and (place / "cover.png").is_file() else None


def forget(job_id: str) -> bool:
    place = _place(job_id)
    if place is None or not place.is_dir():
        return False
    shutil.rmtree(place, ignore_errors=True)
    return True
