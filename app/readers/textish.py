"""Plain text / Markdown / HTML / Jinja2 readers."""
import json
import re
from html.parser import HTMLParser
from pathlib import Path

from charset_normalizer import from_bytes
from jinja2 import TemplateSyntaxError, Undefined
from jinja2.sandbox import SandboxedEnvironment

from ..content import Block, Document
from ..util import UserError, clean_text


def decode_bytes(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        best = from_bytes(raw).best()
        if best is None:
            raise UserError("Cannot detect text encoding.")
        return str(best)


def parse_text(text: str, title_hint: str = "document") -> Document:
    blocks, para, rows = [], [], []

    def flush_para():
        if para:
            blocks.append(Block("paragraph", clean_text(" ".join(para))))
            para.clear()

    def flush_rows():
        if rows:
            blocks.append(Block("table", rows=[r for r in rows]))
            rows.clear()

    for raw in text.splitlines():
        line = raw.rstrip()
        s = line.strip()
        if not s:
            flush_para(); flush_rows()
            continue
        if s.startswith("|") and s.endswith("|") and s.count("|") >= 3:
            flush_para()
            if re.fullmatch(r"[|\s:\-]+", s):
                continue
            rows.append([clean_text(c) for c in s.strip("|").split("|")])
            continue
        flush_rows()
        m = re.match(r"^(#{1,6})\s+(.*)$", s)
        b = re.match(r"^(\s*)([-*\u2022])\s+(.*)$", line)
        if m:
            flush_para(); blocks.append(Block("heading", clean_text(m.group(2)), min(len(m.group(1)), 3)))
        elif b:
            flush_para(); blocks.append(Block("bullet", clean_text(b.group(3)), min(len(b.group(1)) // 2, 3)))
        else:
            para.append(s)
    flush_para(); flush_rows()
    title = next((b.text for b in blocks if b.kind == "heading" and b.level == 1), "") or title_hint
    return Document(title=title, blocks=blocks, kind="text")


class _H(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.buf, self.tag = [], [], None
        self.skip, self.depth, self.row, self.cell, self.rows, self.in_cell = 0, 0, [], [], [], False

    def _emit(self, kind, level=1):
        t = clean_text(" ".join(self.buf)); self.buf = []
        if t:
            self.blocks.append(Block(kind, t, level))

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.skip += 1
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "div"):
            self._emit("paragraph"); self.tag = tag
            if tag == "li":
                self.depth = max(self.depth, 0)
        elif tag in ("ul", "ol"):
            self.depth += 1
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell, self.in_cell = [], True
        elif tag == "br":
            self.buf.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self.skip = max(0, self.skip - 1)
        elif tag in ("td", "th"):
            self.row.append(clean_text(" ".join(self.cell))); self.in_cell = False
        elif tag == "tr":
            if any(self.row):
                self.rows.append(self.row)
        elif tag == "table":
            if self.rows:
                self.blocks.append(Block("table", rows=self.rows))
            self.rows = []
        elif tag in ("ul", "ol"):
            self.depth = max(0, self.depth - 1)
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._emit("heading", min(int(tag[1]), 3)); self.tag = None
        elif tag == "li":
            self._emit("bullet", min(max(self.depth - 1, 0), 3)); self.tag = None
        elif tag in ("p", "div"):
            self._emit("paragraph"); self.tag = None

    def handle_data(self, data):
        if self.skip:
            return
        (self.cell if self.in_cell else self.buf).append(data)


def parse_html(html: str, title_hint: str = "document") -> Document:
    p = _H(); p.feed(html); p._emit("paragraph")
    title = next((b.text for b in p.blocks if b.kind == "heading" and b.level == 1), "") or title_hint
    return Document(title=title, blocks=p.blocks, kind="html")


class _Quiet(Undefined):
    """Unknown variables render as empty text instead of failing."""
    def __str__(self): return ""
    def __iter__(self): return iter(())
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self
    def __call__(self, *a, **k): return self
    def __bool__(self): return False


def render_jinja(source: str, context: dict) -> str:
    env = SandboxedEnvironment(autoescape=False, undefined=_Quiet)
    try:
        return env.from_string(source).render(**context)
    except TemplateSyntaxError as e:
        raise UserError(f"The Jinja2 template has a mistake in line {e.lineno}. Python says: {str(e.message).rstrip('.')}.") from e
    except Exception as e:  # noqa: BLE001 - whatever the template does with its data
        raise UserError(f"The Jinja2 template does not work with this data. Python says: {str(e).rstrip('.')[:300]}.") from e


def read_textual(path: Path, ext: str, data_json: bytes | None) -> Document:
    text = decode_bytes(Path(path).read_bytes())
    hint = Path(path).stem
    warnings = []
    if ext in (".j2", ".jinja", ".jinja2"):
        ctx = {}
        if data_json:
            try:
                ctx = json.loads(decode_bytes(data_json))
                if not isinstance(ctx, dict):
                    raise ValueError
            except ValueError:
                raise UserError("Jinja2 data file must be a JSON object.")
        else:
            warnings.append("No JSON data supplied: template variables were rendered empty.")
        text = render_jinja(text, ctx)
        ext = ".html" if re.search(r"<\s*(html|body|h1|p|ul|table|div)\b", text, re.I) else ".md"
    doc = parse_html(text, hint) if ext in (".html", ".htm") else parse_text(text, hint)
    doc.warnings.extend(warnings)
    return doc
