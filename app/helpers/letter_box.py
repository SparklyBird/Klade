"""Reads one e-mail: .eml as most programs save it, and .msg from Outlook. Nothing in it is opened or fetched, pictures from the internet stay out."""
import datetime
import email
import re
from email import policy
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path

from lxml import html as markup

from ..util import UserError

_OLDER = re.compile(r"^\s*(?:-{2,}\s*(?:original message|sākotnējā ziņa|pārsūtīt\w* ziņojum\w*|forwarded message|исходное сообщение|пересылаемое сообщение)\s*-{2,}|_{20,}|on .{6,120} wrote:|.{0,90}\b(?:rakstīja|написал\w*|писал\w*)\b.{0,60}:|(?:from|no|от|von):\s.{3,120})\s*$", re.I | re.M)


def plain_html(text: str) -> str:
    """The words of a mail that is written like a web page"""
    try:
        root = markup.fromstring(text)
    except (ValueError, markup.etree.ParserError):
        return ""
    for e in root.xpath("//script|//style|//head|//title"):
        e.drop_tree()
    for e in root.iter("br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "table", "blockquote"):
        e.tail = ("\n\n" if e.tag in ("p", "h1", "h2", "h3", "h4", "blockquote") else "\n") + (e.tail or "")
    for e in root.iter("td", "th"):
        e.tail = "  " + (e.tail or "")
    return re.sub(r"\n\s*\n\s*", "\n\n", re.sub(r"[ \t\u00a0]+", " ", root.text_content())).strip()


def _eml(data: bytes) -> dict:
    m = email.message_from_bytes(data, policy=policy.default)

    def head(name):
        try:
            return " ".join(str(m[name] or "").split())
        except (ValueError, TypeError, AttributeError, IndexError):          # broken headers are common
            return ""
    if not (head("from") or head("subject")) or not m.keys():
        raise UserError("This does not look like an e-mail.")

    def text(part):
        if part is None:
            return ""
        try:
            return part.get_content()
        except (LookupError, ValueError, AttributeError):       # a charset nobody knows
            return (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
    body = text(m.get_body(("plain",)))
    if not str(body).strip():
        body = plain_html(str(text(m.get_body(("html",)))))
    files = []
    for a in m.iter_attachments():
        try:
            name = a.get_filename() or ""
            if a.get_content_type() == "message/rfc822":
                files.append((name or "E-mail.eml", a.get_payload(0).as_bytes()))
            elif name:
                files.append((name, a.get_payload(decode=True) or b""))
        except (ValueError, TypeError, LookupError, IndexError):
            continue
    try:
        date = parsedate_to_datetime(head("date")).isoformat()
    except (ValueError, TypeError):
        date = ""
    who = next(iter(getaddresses([head("reply-to") or head("from")])), ("", ""))
    sender = next(iter(getaddresses([head("from")])), ("", ""))
    return {"from": sender[0] or sender[1], "address": who[1], "to": head("to"), "cc": head("cc"), "subject": head("subject"), "date": date, "id": head("message-id"), "refs": head("references"), "body": str(body), "files": files}


def _msg(path: Path) -> dict:
    import olefile
    try:
        ole = olefile.OleFileIO(str(path))
    except (OSError, ValueError) as e:
        raise UserError("This does not look like an e-mail.") from e
    with ole:
        def raw(name, folder=""):
            where = f"{folder}/{name}" if folder else name
            try:
                return ole.openstream(where).read() if ole.exists(where) else None
            except (OSError, ValueError):
                return None

        def text(tag, folder=""):
            if (data := raw(f"__substg1.0_{tag}001F", folder)) is not None:
                return data.decode("utf-16-le", "replace").rstrip("\0")
            data = raw(f"__substg1.0_{tag}001E", folder)
            return data.decode("cp1257", "replace").rstrip("\0") if data is not None else ""
        subject, body = text("0037"), text("1000")
        if not body.strip():
            data = raw("__substg1.0_10130102")
            body = plain_html(data.decode("utf-8", "replace")) if data else plain_html(text("1013"))
        heads = email.message_from_string(text("007D"), policy=policy.default) if text("007D") else {}
        if not subject and not body and not raw("__properties_version1.0"):
            raise UserError("This does not look like an e-mail.")
        address = text("5D01") or text("0C1F")
        if "@" not in address:                                  # inside of a company Outlook keeps its own way to write it
            address = next((a for _, a in getaddresses([str(heads["from"])]) if "@" in a), "") if heads and heads["from"] else ""
        date = ""
        props = raw("__properties_version1.0") or b""
        for at in range(32, len(props) - 15, 16):
            tag = int.from_bytes(props[at:at + 4], "little")
            if tag in (0x00390040, 0x0E060040):
                ticks = int.from_bytes(props[at + 8:at + 16], "little")
                if 0 < ticks < 3 * 10 ** 17:
                    date = (datetime.datetime(1601, 1, 1, tzinfo=datetime.timezone.utc) + datetime.timedelta(microseconds=ticks // 10)).isoformat()
                if tag == 0x00390040:
                    break
        files = []
        for folder in sorted({x[0] for x in ole.listdir() if x[0].startswith("__attach")}):
            name, data = text("3707", folder) or text("3704", folder), raw("__substg1.0_37010102", folder)
            if name and data is not None:
                files.append((name, data))
        return {"from": text("0C1A") or address, "address": address, "to": text("0E04"), "cc": text("0E03"), "subject": subject, "date": date, "id": text("1035"), "refs": text("1039"), "body": body, "files": files}


def opened(path: Path, ext: str) -> dict:
    """{"from", "address", "to", "cc", "subject", "date", "id", "refs", "body", "older", "files": [(name, bytes)]}"""
    m = _msg(path) if ext == ".msg" else _eml(path.read_bytes())
    return parted(m)


def pasted(text: str) -> dict:
    """A mail that was copied out of the browser. Its first lines may say who wrote it."""
    out = {"from": "", "address": "", "to": "", "cc": "", "subject": "", "date": "", "id": "", "refs": "", "files": []}
    lines = text.strip().split("\n")
    for x in lines[:8]:
        if m := re.match(r"\s*(from|no|от|von|subject|temats?|тема|betreff)\s*:\s*(.+)", x, re.I):
            out["from" if m[1].lower() in ("from", "no", "от", "von") else "subject"] = m[2].strip()
            lines.remove(x)
    if m := re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", out["from"]):
        out["address"], out["from"] = m[0], re.sub(r"\s*[<(\[]?" + re.escape(m[0]) + r"[>)\]]?\s*", "", out["from"]) or m[0]
    return parted({**out, "body": "\n".join(lines)})


def parted(m: dict) -> dict:
    """The new words of a mail, without the whole conversation below them"""
    text = m["body"].replace("\r\n", "\n").replace("\r", "\n").replace("\u200b", "").strip()
    cut = len(text)
    for hit in _OLDER.finditer(text):
        if len(text[:hit.start()].strip()) > 1:
            cut = hit.start()
            break
    lines = text[:cut].rstrip().split("\n")
    while lines and (lines[-1].startswith(">") or not lines[-1].strip()):
        cut = 0 if not lines else cut
        lines.pop()
    new = "\n".join(lines).strip() or text
    return {**m, "body": new[:60_000], "older": text[len(new):].strip()[:20_000]}
