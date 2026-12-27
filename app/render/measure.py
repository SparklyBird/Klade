"""How much room a text takes, measured with the real font when it is installed. PowerPoint does not shrink
text by itself when a file is opened, so everything has to fit before it is written."""
import os
import re
import struct
import sys
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

LINE = 1.2                     # PowerPoint's single line spacing, in font sizes
# Same widths as the Microsoft fonts, for computers without them.
_TWINS = {"calibri": "carlito", "cambria": "caladea", "arial": "liberation sans", "times new roman": "liberation serif",
          "georgia": "gelasio", "courier new": "liberation mono", "helvetica": "liberation sans", "arial narrow": "liberation sans narrow"}
_WIDE = {"verdana": 1.17, "trebuchet ms": 1.05, "segoe ui": 1.03, "tahoma": 1.02, "arial narrow": 0.82, "century gothic": 1.13, "bahnschrift": 1.0,
         "segoe ui semibold": 1.07, "arial black": 1.3, "georgia": 1.06, "montserrat": 1.2, "poppins": 1.2}


def _folders():
    if sys.platform == "win32":
        return [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
                Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"]
    if sys.platform == "darwin":
        return [Path("/System/Library/Fonts"), Path("/Library/Fonts"), Path.home() / "Library" / "Fonts"]
    return [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".fonts"]


def _faces(path: Path) -> list:
    """[(index in the file, family, face, holds letters)]. Family and face are the names PowerPoint uses."""
    with open(path, "rb") as f:
        def read(at, pattern):
            f.seek(at)
            return struct.unpack(">" + pattern, f.read(struct.calcsize(">" + pattern)))

        starts = read(12, f"{read(8, 'I')[0]}I") if f.read(4) == b"ttcf" else (0,)
        out = []
        for index, start in enumerate(starts):
            tables = {}
            for i in range(read(start + 4, "H")[0]):
                tag, _, at, _ = read(start + 12 + 16 * i, "4s3I")
                tables[tag] = at
            at = tables[b"name"]
            _, count, texts = read(at, "3H")
            names = {}
            for i in range(count):
                platform, _, language, number, length, offset = read(at + 6 + 12 * i, "6H")
                if number not in (1, 2) or platform not in (1, 3):
                    continue
                rank = (platform == 3) + 2 * (platform == 3 and language == 0x409)          # English names from Windows first
                if rank >= names.get(number, (-1,))[0]:
                    f.seek(at + texts + offset)
                    names[number] = rank, f.read(length).decode("utf-16-be" if platform == 3 else "latin-1", "replace").strip("\0 ")
            at = tables[b"cmap"]
            maps = [read(at + 4 + 8 * i, "2H") for i in range(read(at + 2, "H")[0])]
            symbols = {e for p, e in maps if p == 3} == {0}                                # Wingdings and its like
            if names.get(1, (0, ""))[1]:
                out.append((index, names[1][1], names.get(2, (0, ""))[1].lower(), not symbols))
        return out


def _has_letters(file, index) -> bool:
    """Icon fonts draw the same empty box for every letter."""
    font = ImageFont.truetype(str(file), 20, index=index)
    return len({bytes(font.getmask(c)) for c in "\uffffAgm"}) > 2


@lru_cache(maxsize=1)
def _scan() -> tuple:
    """({(family, bold): (file, index)}, [names of the families that hold letters])"""
    found, slanted, names = {}, {}, {}
    for folder in _folders():
        if not folder.is_dir():
            continue
        for f in sorted(folder.rglob("*")):
            if f.suffix.lower() not in (".ttf", ".otf", ".ttc"):
                continue
            try:
                for index, family, face, letters in _faces(f):
                    key = family.lower()
                    if letters and key not in names and family[0] not in ".@" and _has_letters(f, index):
                        names[key] = family
                    if "italic" in face or "oblique" in face:
                        slanted.setdefault((key, False), (str(f), index))
                    elif face in ("", "regular", "normal", "book", "roman", "bold"):
                        found[key, face == "bold"] = str(f), index
                    else:
                        found.setdefault((key, False), (str(f), index))
            except Exception:  # noqa: BLE001 - broken or unusual font files are skipped
                continue
    for key, place in slanted.items():      # script fonts often come as italics only
        if (key[0], False) not in found and (key[0], True) not in found:
            found[key] = place
    return found, sorted(names.values(), key=str.lower)


def _installed() -> dict:
    return _scan()[0]


def families() -> list:
    """The fonts of this computer that text can be set in."""
    return _scan()[1]


@lru_cache(maxsize=256)
def _font(family: str, bold: bool):
    """(font at 100 units, factor)"""
    fonts, name = _installed(), (family or "").lower()
    for candidate, factor in ((name, 1.0), (_TWINS.get(name), 1.0), ("arial", _WIDE.get(name, 1.06)),
                              ("liberation sans", _WIDE.get(name, 1.06))):
        for b in (bold, not bold):
            if candidate and (candidate, b) in fonts:
                return ImageFont.truetype(fonts[candidate, b][0], 100, index=fonts[candidate, b][1]), factor * (1.06 if bold and not b else 1.0)
    return None, _WIDE.get(name, 1.0)


@lru_cache(maxsize=20_000)
def width(text: str, family: str, size: float, bold: bool = False) -> float:
    """Width in points. Of the longest line, when there are several."""
    if "\n" in text:
        return max(width(line, family, size, bold) for line in text.split("\n"))
    font, factor = _font(family, bold)
    units = font.getlength(text) if font else 53 * len(text)
    return units * size / 100 * factor


def lines(text: str, family: str, size: float, room: float, bold: bool = False) -> int:
    """How many lines the text needs in a box that is `room` points wide."""
    n = 0
    for part in (text or "").split("\n"):
        used, n = 0.0, n + 1
        space = width(" ", family, size, bold)
        for word in part.split(" "):
            w = width(word, family, size, bold)
            if used and used + space + w > room:
                n, used = n + 1, w
            else:
                used += (space if used else 0) + w
            if w > room:                    # a word longer than the line is broken by PowerPoint
                n += int(w // room)
                used = w % room
    return n


def height(text, family, size, room, bold=False, spacing=1.0) -> float:
    return lines(text, family, size, room * 0.985, bold) * size * LINE * spacing


def fit(text, family, biggest, smallest, room_w, room_h, bold=False, spacing=1.0, max_lines=None) -> float:
    """The biggest font size at which the text fits. Never below `smallest`."""
    size = biggest
    while size > smallest:
        n = lines(text, family, size, room_w * 0.985, bold)
        widest_word = max((width(w, family, size, bold) for w in re.split(r"[ \n\t]+", text)), default=0)
        if n * size * LINE * spacing <= room_h and widest_word <= room_w * 0.95 and (max_lines is None or n <= max_lines):
            break
        size -= 1 if size > 20 else 0.5
    return max(size, smallest)
