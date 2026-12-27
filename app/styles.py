"""Looks the user gave a name, to use them again: for slides, and for workbooks and PDFs. They stay on this computer, in the
folder .klade/styles of the user."""
import json
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Optional

from . import config
from .convert import looks as sheet_looks
from .render import designs
from .render.pptx_builder import read_kinds
from .util import UserError, normalize_ooxml, safe_zip_check

MOST = 60


def folder() -> Path:
    return config.HOME / "styles"


def _place(style_id: str) -> Optional[Path]:
    return folder() / style_id if re.fullmatch(r"[0-9a-f]{12}", style_id) else None


def _read(place: Path) -> Optional[dict]:
    try:
        d = json.loads((place / "style.json").read_text("utf-8"))
        return d if isinstance(d, dict) and d.get("name") and d.get("kind") in ("slides", "sheets") else None
    except (OSError, ValueError):
        return None


def listed() -> list:
    """Newest first."""
    out = [{"id": p.parent.name, **d} for p in folder().glob("*/style.json") if (d := _read(p.parent))]
    return sorted(out, key=lambda d: -d.get("time", 0))


def example(style_id: str) -> Optional[Path]:
    """The example file of a style, if it has one."""
    place = _place(style_id)
    return next((p for p in place.glob("example.*")), None) if place else None


def changes(style_id: str) -> dict:
    """What was asked for in the chat on top of the look of a workbook."""
    place = _place(style_id)
    d = _read(place) if place else None
    return dict(d.get("changes") or {}) if d else {}


def keep(name: str, kind: str, options: dict, source: Optional[Path], source_name: str, more: dict) -> dict:
    """options: what the window needs to choose this look again. A style with the same name is replaced."""
    name = " ".join(name.split())[:60]
    if not name:
        raise UserError("Give the style a name.")
    known = listed()
    if len(known) >= MOST:
        raise UserError(f"There are {MOST} styles already. Remove one first.")
    colors = _colors(kind, options, source, more)
    place = folder() / uuid.uuid4().hex[:12]
    place.mkdir(parents=True)
    if source is not None:
        shutil.copyfile(source, place / f"example{source.suffix.lower()}")
    facts = {"name": name, "kind": kind, "options": options, "changes": more, "colors": colors, "example": source_name if source is not None else "", "time": time.time()}
    (place / "style.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1), "utf-8")
    for old in known:
        if (old["name"].lower(), old["kind"]) == (name.lower(), kind):
            forget(old["id"])
    return {"id": place.name, **facts}


def _colors(kind: str, options: dict, source: Optional[Path], more: dict) -> list:
    """Four colors that show at a glance which one it is."""
    if kind == "sheets":
        look = sheet_looks.from_example(source) if source else sheet_looks.built_in(options.get("look") or "word")
        look = sheet_looks.tinted(look, more["main"]) if more.get("main") else look
        found = [look.header_fill or look.header_line, look.band or look.paper or "FFFFFF", look.total_fill or look.line_color, look.ink]
    elif source is not None and source.suffix.lower() in (".pptx", ".potx"):
        safe_zip_check(source)
        temporary = folder() / f"new-{uuid.uuid4().hex[:6]}"
        temporary.mkdir(parents=True)
        try:
            facts = read_kinds(normalize_ooxml(source, temporary))[0].facts()
            found = [c.lstrip("#") for c in [*facts["accents"][:3], facts["paper"]]]
        finally:
            shutil.rmtree(temporary, ignore_errors=True)
    else:
        name, _, color = (options.get("design") or "").partition("#")
        found = designs.palette(name, 0, color)[:4] if name in designs.DESIGNS else [color] if color else []
    return [f"#{c}" for c in found if re.fullmatch(r"[0-9A-Fa-f]{6}", c or "")]


def forget(style_id: str) -> bool:
    place = _place(style_id)
    if place is None or not place.is_dir():
        return False
    shutil.rmtree(place, ignore_errors=True)
    return True
