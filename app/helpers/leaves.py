"""The pages of all files one after the other, for a preview beside a table: which page belongs to which file, and where a value stands."""
import re
from pathlib import Path
from typing import Optional

from .. import pdf
from ..check.notes import Pages
from ..util import UserError
from .base import Desk, money


class Leaves:
    def __init__(self, desk: Desk, office: bool = False):
        """office: Word files are printed for it too. That needs Word or LibreOffice."""
        self.first, whole, own, self.pdf = {}, pdf.Pdf(), [], None       # number of the file -> pages before it
        for i, (path, ext, _) in enumerate(desk.files):
            one = path if ext == ".pdf" else desk.printed(path, ext) if office and ext == ".docx" and desk.printed else None
            if one is None:
                continue
            try:
                with pdf.open(one) as doc:
                    self.first[i] = len(whole)
                    whole.add(doc)
                own.append(one)
            except UserError:
                self.first.pop(i, None)
        if own:
            self.pdf = own[0]
            if len(own) > 1:
                self.pdf = desk.folder / "all-files.pdf"
                whole.save(self.pdf)
        whole.close()
        self.pages: Optional[Pages] = Pages(self.pdf) if self.pdf is not None else None

    def leaf(self, file: int, page: int = 1) -> Optional[int]:
        return self.first[file] + (page or 1) if file in self.first else None

    def box(self, leaf: Optional[int], *patterns) -> Optional[list]:
        """Where the first of these stands on a page"""
        if leaf is None or self.pages is None:
            return None
        for p in patterns:
            hit = next((box for page, box in self.pages.search(p, 400) if page == leaf), None) if p else None
            if hit:
                return hit
        return None


def leaves(desk: Desk, office: bool = False) -> Leaves:
    if "leaves" not in desk.cache:
        desk.cache["leaves"] = Leaves(desk, office)
    return desk.cache["leaves"]


def amount_pattern(value: Optional[float]) -> str:
    """How an amount can be written on a page: 1 234,50 or 1,234.50"""
    if value is None:
        return ""
    whole, cents = money(abs(value)).replace("\u00a0", " ").rsplit(",", 1)
    return rf"(?<![\d.,]){whole.replace(' ', r'[ .,]?')}[.,]{cents}(?!\d)"


def words_pattern(text: str) -> str:
    return r"\W+".join(map(re.escape, re.findall(r"\w+", (text or "").lower())))


def stem_of(desk: Desk, fallback: str) -> str:
    return Path(desk.files[0][2]).stem if len(desk.files) == 1 else fallback
