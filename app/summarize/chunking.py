import re
from dataclasses import dataclass, field

from .. import config
from ..content import Document


@dataclass
class Chunk:
    index: int
    text: str
    pages: set = field(default_factory=set)


def _split_long(line: str, max_chars: int):
    if len(line) <= max_chars:
        return [line]
    parts, cur = [], ""
    for sent in re.split(r"(?<=[.!?])\s+", line):
        while len(sent) > max_chars:
            parts.append((cur + " " + sent[:max_chars]).strip()); cur = ""
            sent = sent[max_chars:]
        if len(cur) + len(sent) + 1 > max_chars:
            parts.append(cur); cur = sent
        else:
            cur = (cur + " " + sent).strip()
    if cur:
        parts.append(cur)
    return parts


def build_chunks(doc: Document, max_tokens: int, chars_per_token: float = config.CHARS_PER_TOKEN) -> list:
    """Split the document into prompt-sized pieces, keeping [p.N] markers and heading lines."""
    max_chars = int(max_tokens * chars_per_token)
    chunks, lines, size, pages, last_page = [], [], 0, set(), None
    facts = 0                                          # of a spreadsheet: a reply holds about twenty of them

    def close():
        nonlocal lines, size, pages, last_page, facts
        facts = 0
        if lines:
            chunks.append(Chunk(len(chunks), "\n".join(lines), set(pages)))
        lines, size, pages, last_page = [], 0, set(), None

    for b in doc.blocks:
        if b.role == "rows":                                # a long list. Its sums are there as views
            continue
        if b.kind == "heading" and facts >= 14:
            close()
        facts += b.role == "calculated"
        if b.kind == "table":
            texts = [" | ".join(c for c in r if c) for r in b.rows]
        elif b.kind in ("heading", "paragraph", "bullet") and b.text:
            prefix = {"heading": "#" * min(b.level, 3) + " ", "bullet": "- "}.get(b.kind, "")
            texts = [prefix + b.text]
        else:
            continue
        for t in texts:
            for piece in _split_long(t, max_chars // 2):
                marker = f"[p.{b.page}]" if b.page and b.page != last_page else ""
                add = len(piece) + len(marker) + 2
                if size + add > max_chars or (b.kind == "heading" and size > 0.75 * max_chars):
                    close()
                    marker = f"[p.{b.page}]" if b.page else ""
                    add = len(piece) + len(marker) + 2
                if marker:
                    lines.append(marker); last_page = b.page
                lines.append(piece); size += add
                if b.page:
                    pages.add(b.page)
    close()
    return chunks
