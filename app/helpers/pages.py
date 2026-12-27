"""Pages of PDFs and pictures, put together in any order: join, split, turn, leave out, number. Nothing on a page is changed."""
import zipfile
from pathlib import Path

from PIL import Image, ImageOps

from .. import pdf
from ..ocr import PICTURES
from ..util import UserError, file_name
from .base import Desk, Made

MOST = 2000


def _paper(path: Path) -> list:
    """A photo becomes a sheet of paper, standing or lying like the photo. A TIFF can hold several."""
    out = []
    with Image.open(path) as file:
        for i in range(getattr(file, "n_frames", 1)):
            file.seek(i)
            im = ImageOps.exif_transpose(file)
            own = path.read_bytes() if file.format == "JPEG" and file.mode in ("L", "RGB") and file.getexif().get(0x0112, 1) == 1 else None          # as it is, nothing gets lost
            if im.mode in ("RGBA", "LA", "P", "PA"):            # what one can see through is white on paper
                im = im.convert("RGBA")
                im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB")
            size = pdf.A4 if im.height >= im.width else pdf.A4[::-1]
            k = min((size[0] - 48) / im.width, (size[1] - 48) / im.height)
            x, y = (size[0] - k * im.width) / 2, (size[1] - k * im.height) / 2
            out.append(pdf.sheet(im, size, (x, y, x + k * im.width, y + k * im.height), quality=92, jpeg=own))
    return out


def _source(desk: Desk) -> Path:
    """All pages of all files one after the other, as they came. The preview shows these, the result picks from them."""
    out = desk.folder / "all-pages.pdf"
    if out.is_file():
        return out
    whole, names = pdf.Pdf(), []
    for i, (path, ext, name) in enumerate(desk.files):
        desk.say(i / len(desk.files), f"Reading {name}")
        try:
            if ext in PICTURES:
                for data in _paper(path):
                    with pdf.open(data) as one:
                        whole.add(one)
                    names.append(i)
                continue
            with pdf.open(path) as doc:
                whole.add(doc)
                names += [i] * len(doc)
        except pdf.Locked:
            raise UserError(f"{name} is locked with a password. Open it, save a copy without one, and use that.") from None
        except Exception as e:  # noqa: BLE001 - damaged files raise many different things
            raise UserError(f"{name} cannot be opened as a PDF.") from e
    if len(whole) > MOST:
        raise UserError(f"These files have more than {MOST} pages together.")
    whole.save(out)
    whole.close()
    desk.cache["owners"] = names
    return out


def read(desk: Desk) -> dict:
    source = _source(desk)
    with pdf.open(source) as doc:
        owners = desk.cache.get("owners") or [0] * len(doc)
        return {"pages": [{"p": n + 1, "file": owners[n], "turn": 0} for n in range(len(doc))], "cuts": [], "numbers": False}


def _write(source, pages: list, out: Path, numbers: bool, first: int = 1):
    with pdf.Pdf() as new:
        new.add(source, [x["p"] - 1 for x in pages])
        for n, x in enumerate(pages):
            page = new[n]
            if x["turn"]:
                page.turn_by(x["turn"])
            if numbers:
                text = str(first + n)
                page.write(page.rect.width / 2 - 3 * len(text), page.rect.height - 22, text, 10)
        new.save(out)


def build(desk: Desk, state: dict) -> Made:
    source, n = _source(desk), desk.cache.get("n", 0)
    pages = state["pages"]
    if not pages:
        raise UserError("Leave at least one page in.")
    stem = file_name(Path(desk.files[0][2]).stem, "pages")
    extra, parts = {}, []
    with pdf.open(source) as doc:
        _write(doc, pages, out := desk.folder / f"pages{n}.pdf", state["numbers"])
        cuts = [c for c in sorted(set(state["cuts"])) if 0 < c < len(pages)]
        if cuts:
            parts = [pages[a:b] for a, b in zip([0, *cuts], [*cuts, len(pages)])]
            with zipfile.ZipFile(box := desk.folder / f"parts{n}.zip", "w", zipfile.ZIP_DEFLATED) as z:
                at = 1
                for i, own in enumerate(parts, 1):
                    _write(doc, own, one := desk.folder / "part.pdf", state["numbers"], at)
                    z.write(one, f"{stem} - {i}.pdf")
                    at += len(own)
            extra["zip"] = box, f"{stem}.zip"
    name = f"{stem} - {'together' if len(desk.files) > 1 else 'pages'}.pdf"
    return Made({"pages": pages, "cuts": cuts, "numbers": state["numbers"], "names": [f[2] for f in desk.files], "parts": len(parts), "leaves": max(x["p"] for x in pages)}, out, name, "pdf", pdf=source, extra=extra)


def act(desk: Desk, state: dict, a: dict) -> dict:
    pages, n, to = [dict(x) for x in state["pages"]], a.get("n"), a.get("row")
    some = sorted({i for i in (a.get("some") or ([n] if n is not None else [])) if isinstance(i, int) and 0 <= i < len(pages)})
    if a["do"] == "numbers":
        return {**state, "numbers": not state["numbers"]}
    if a["do"] == "each":
        size = a.get("column") or 1
        return {**state, "cuts": list(range(size, len(pages), size)) if size > 0 else []}
    if a["do"] == "whole":
        return {**state, "cuts": []}
    if a["do"] == "cut" and isinstance(n, int) and 0 < n < len(pages):
        return {**state, "cuts": sorted(set(state["cuts"]) ^ {n})}
    if not some:
        raise UserError("This is not possible here.")
    if a["do"] == "turn":
        for i in some:
            pages[i]["turn"] = (pages[i]["turn"] + 90) % 360
        return {**state, "pages": pages}
    if a["do"] == "drop":
        if len(some) == len(pages):
            raise UserError("Leave at least one page in.")
        return {**state, "pages": [x for i, x in enumerate(pages) if i not in some], "cuts": sorted({c - sum(i < c for i in some) for c in state["cuts"]} - {0})}
    if a["do"] == "copy":
        return {**state, "pages": [y for i, x in enumerate(pages) for y in ([x, dict(x)] if i in some else [x])], "cuts": []}
    if a["do"] == "move" and isinstance(to, int) and 0 <= to <= len(pages):
        moved, rest = [pages[i] for i in some], [x for i, x in enumerate(pages) if i not in some]
        at = to - sum(i < to for i in some)
        return {**state, "pages": [*rest[:at], *moved, *rest[at:]]}
    raise UserError("This is not possible here.")
