"""A copy of a file without names, codes, accounts and addresses, before it is shared. Codes and accounts are found by their form,
names by the words around them and by the model. Every find can be kept, and more can be added. What was hidden is searched once more
in the finished file, in every part of it, so nothing stays behind in a header or in the properties."""
import re
import zipfile
from collections import Counter, OrderedDict
from pathlib import Path

from docx.oxml.ns import qn
from lxml import etree
from PIL import ImageDraw

from .. import pdf as pdfs
from ..check.edit import _SPACE, _pieces
from ..check.notes import Pages
from ..convert.words import LATVIAN, RUSSIAN, of
from ..llm.base import LLMError
from ..util import UserError, file_name
from .base import WORD, Desk, Made, line, many, obj
from .talk import Do, Talk, named, rows_of
from .language import Doc

FINE = 220                                          # dots per inch of a page that becomes a picture
KINDS = ("person", "company", "code", "account", "contact", "address", "own")
LABELS = {"en": ("Person", "Company", "Number", "Account", "Contact", "Address", "Hidden"), "lv": ("Persona", "Uzņēmums", "Numurs", "Konts", "Kontakts", "Adrese", "Slēpts"), "ru": ("Лицо", "Компания", "Номер", "Счёт", "Контакт", "Адрес", "Скрыто")}
_C = "A-ZĀČĒĢĪĶĻŅŠŪŽА-ЯЁ"
_NAME = rf"[{_C}][^\W\d_]+(?:-[{_C}][^\W\d_]+)?"
_FORM = r"(?:SIA|AS|A/S|IK|ZS|UAB|AB|OÜ|ООО|ОАО|АО|ЗАО|ИП|Ltd\.?|LLC|GmbH|Inc\.?|Plc|PLC|Oyj?)"
_RULES = [
    ("contact", re.compile(r"(?<![\w.])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("account", re.compile(r"(?<!\w)[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?(?!\w)")),
    ("account", re.compile(r"(?<!\d)(?:\d{4}[ -]){3}\d{4}(?!\d)")),
    ("code", re.compile(r"(?<!\d)\d{6}-\d{5}(?!\d)")),                                     # personal code
    ("code", re.compile(r"(?<!\w)(?:LV[ -]?)?(?:4|5|9)0\d{9}(?!\d)")),                     # registration and VAT numbers
    ("code", re.compile(r"(?i:akta|sertifikāt\w*|licenc\w*|polis\w*|apliecīb\w*|pas\w{1,3}|certificate|licen[cs]e|policy|passport|deed|лиценз\w*|сертификат\w*|паспорт\w*|полис\w*)\s+(?P<number>(?:Nr|No|№|Number|numurs)\.?\s*(?=[\w/-]*\d)[\w/-]{2,25})")),
    ("contact", re.compile(r"(?<![\w+])(?:\+|00)\d{1,3}[ -]?(?:\(?\d{1,4}\)?[ -]?){2,4}\d{2,4}(?!\d)")),
    ("contact", re.compile(r"(?<=[:. ])(?:2|6)\d{7}(?!\d)|(?<=[:. ])(?:2|6)\d{3} \d{4}(?!\d)")),
    ("address", re.compile(rf"(?:{_NAME} ){{1,3}}(?:iela|ielā|bulvāris|prospekts|gatve|laukums|ceļš|šoseja|(?i:street|road|avenue|lane|square)|улица)\s?\d+(?:\s?[a-zA-Z](?![^\W_]))?(?:\s?[-/]\s?\d+)?(?:\s?k-\d+)?(?:,\s?(?:dz\. ?)?\d+)?(?:\s?,\s?{_NAME}(?: {_NAME})?)?(?:\s?,\s?LV-?\s?\d{{4}})?")),
    ("address", re.compile(rf"(?:ул\.|улица|пр\.|проспект)\s{_NAME},?\s(?:д\.\s?)?\d+(?:,\s?кв\.\s?\d+)?")),
    ("address", re.compile(r"(?<!\w)LV-\s?\d{4}(?!\d)")),
    ("company", re.compile(rf"(?<!\w){_FORM}[ \u00a0]*[\"“”„«'][ \u00a0]*[^\"“”„»'\n]{{2,60}}[\"”“»']")),
    ("company", re.compile(rf"(?<!\w)(?:SIA|UAB|OÜ|ООО|ОАО|ЗАО)[ \u00a0]+{_NAME}(?:[ \u00a0]{_NAME}){{0,3}}")),
    ("company", re.compile(rf"(?:{_NAME}[ \u00a0]){{1,3}}(?:SIA|UAB|OÜ|Ltd\.?|LLC|GmbH|Inc\.?)(?!\w)")),
]
_ROLE = r"(?:valdes loceklis|valdes locekle|valdes priekšsēdētāj\w*|direktor\w*|vadītāj\w*|grāmatved\w*|revident\w*|dalībniek\w*|pārstāv\w*|kontaktperson\w*|director|manager|accountant|auditor|signed by|директор\w*|бухгалтер\w*|аудитор\w*|представител\w*)"
_PEOPLE = [re.compile(rf"(?i:{_ROLE})\s*[:,–-]?\s*({_NAME}\s{_NAME})(?!\w)"), re.compile(rf"(?<!\w)({_NAME}\s{_NAME})\s*[,–\n(-]\s*(?i:{_ROLE})"),
           re.compile(rf"(?<!\w)(?i:(?:drawn|designed|checked|approved|prepared|created|written|reviewed|issued) by|author|contact|(?:zīmēja|rasēja|izstrādāja|sagatavoja|pārbaudīja|apstiprināja|sastādīja|projektēja|autor[se]|izpildītāj[sa])|(?:начертил|разработал|проверил|утвердил|составил|подготовил)а?|автор|исполнитель)[ \t]*:\s*((?:{_NAME}|[{_C}]\.)[ \u00a0]{_NAME})(?!\w)")]       # the corner of a drawing
_FIRM = re.compile(rf"(?<!\w)(?i:company|client|customer|firma|uzņēmums|klients|pasūtītājs|компания|фирма|клиент|заказчик)[ \t]*:\s{{0,3}}([{_C}][^\s,;|:]+(?:[ \u00a0][^\s,;|:]+){{0,3}})[ \t]*(?=\n|$|[;|]|,[ ][^,:\n]{{1,20}}:)")
_NOT_NAMES = re.compile(r"(?i)\b(?:latvija\w*|republika\w*|gada|pārskat\w*|finanšu|sabiedrīb\w*|eiropas|ministru|kabineta|bank\w*|report|annual|board|company|limited|zvērināt\w*|peļņas|naudas|neto|uzņēmumu|sertifikāt\w*|licen\w*|nr|vienot\w*|apliecīb\w*|līgum\w*|rēķin\w*|līzing\w*)\b")
_SOFT = {"n": "nņ", "l": "lļ", "k": "kķ", "g": "gģ", "d": "dž", "t": "tš", "s": "sš", "z": "zž", "c": "cč", "ņ": "nņ", "ļ": "lļ", "š": "sšt", "ž": "zžd", "č": "cč"}

_PUBLIC = re.compile(r"(?i)eiropas centrāl\w+ bank\w*|latvijas bank\w*|european central bank|bank of \w+|европейск\w+ центральн\w+ банк\w*|valsts ieņēmumu dienest\w*|uzņēmumu reģistr\w*|ministru kabinet\w*|\w+ ministrij\w*|ministry of \w+|state revenue service|"
                     r"министерств\w+ .*|налогов\w+ (?:служб|инспекц)\w*|eiropas savienīb\w*|european (?:union|commission)|latvijas republik\w*|republic of \w+|VID|EU|ES")          # everybody deals with them

SYSTEM = """You find private data in a text, so it can be hidden.
Rules:
- people: every full name or surname of a person, exactly as written in the text, in every form it has there.
- companies: names of firms and organisations that show whom the text is about. Not banks, public offices, laws, products or countries in general sentences.
- places: street addresses. Not cities or countries alone.
- Copy exactly from the text. Nothing found: empty lists.
- Reply with ONE JSON object only."""


def _bare(company: str) -> str:
    """SIA “Riverside” -> Riverside"""
    return " ".join(re.sub(r"[\"“”„«»']", " ", re.sub(rf"(?<!\w){_FORM}(?!\w)", " ", company)).split()).strip(" ,.")


def _core(company: str) -> str:
    """SIA “Riverside” -> riverside. Empty when the rest is so short that it could be any word."""
    text = _bare(company).lower()
    return text if len(text) > 4 else ""


# ── finding ──────────────────────────────────────────────────────────────────────────────────────
def _loose(text: str, kind: str) -> str:
    """A pattern for a find: with other spaces, and names of people also with other endings (Bērziņš, Bērziņa, Bērziņam)."""
    words = text.split()
    if kind == "company" and (core := _core(text)):              # with or without its legal form, in any quotes and letters
        name = r"[\s\u00a0]+".join(re.escape(w) for w in core.split())
        return rf"(?i:(?<!\w)(?:{_FORM}[\s\u00a0]*)?[\"“”„«']?[\s\u00a0]?{name}(?!\w)[\"”“»']?(?:,?[\s\u00a0]*{_FORM}(?!\w))?)"
    if kind != "person":
        exact = r"(?<!\w)" + r"[\s\u00a0]*".join(re.escape(w) for w in words) + r"(?!\w)"
        if kind == "company" and len(short := _bare(text)) > 2 and short != text:                 # SIA “Owl” is Owl too, but an owl is none
            return rf"(?:{exact}|(?<!\w)[\"“„«]?(?:{'|'.join(re.escape(x) for x in dict.fromkeys((short, short.title(), short.upper())))})(?!\w)[\"”“»]?)"
        return exact
    out = []
    for w in words:
        stem = w[:max(3, len(w) - 2)] if len(w) > 3 else w
        last = stem[-1].lower()
        out.append(re.escape(stem[:-1]) + (f"[{_SOFT[last]}]" if last in _SOFT and len(w) > 3 else re.escape(stem[-1])) + (r"\w{0,4}" if len(w) > 3 else r"\w{0,2}"))
    return r"(?<!\w)" + r"[\s\u00a0]+".join(out) + r"(?!\w)"


def _surname(word: str) -> str:
    """The pattern for a surname alone. A short one gets few endings: Egle, Egles and Eglei, but not Eglīte"""
    if len(word) > 4:
        return _loose(word, "person")
    return rf"(?<!\w)(?:{re.escape(word[:-1])}\w{{1,2}}|{re.escape(word)}s?)(?!\w)" if word[-1].lower() in "aeiouāēīūаеиоуыэюя" else rf"(?<!\w){re.escape(word)}\w{{0,2}}(?!\w)"


def find(text: str) -> "OrderedDict[str, str]":
    """{what stands there: kind}, by rules alone"""
    out = OrderedDict()
    for kind, pattern in _RULES:
        for m in pattern.finditer(text):
            words = " ".join((m["number"] if "number" in pattern.groupindex else m[0]).split()).strip(" ,.;")
            if len(re.findall(r"\d", words)) > 5 and "number" in pattern.groupindex:                 # long enough to be found alone
                words = re.search(r"\S*$", re.sub(r"^\D+", "", words))[0]
            if len(words) > 3 and (kind == "address" or not any(words in x for x in out)) and not (kind == "company" and _core(words) and _core(words) in {_core(x) for x, k in out.items() if k == kind}):
                out[words] = kind
    for pattern in _PEOPLE:
        for m in pattern.finditer(text):
            name = " ".join(m[1].split())
            if not _NOT_NAMES.search(name) and not re.search(rf"(?i){_ROLE}", name):
                out.setdefault(name, "person")
    for m in _FIRM.finditer(text):
        name = " ".join(m[1].split()).strip(".")
        if len(name) > 2 and not any(name in x or x in name for x in out):
            out[name] = "company"
    return out


def _asked(llm, text: str, say, stopped) -> tuple:
    """The names, and in how many parts of the text the model gave no answer."""
    out, missed, room = OrderedDict(), 0, max(2500, min(9000, int((llm.context_tokens - 2200) * 2.2)))
    parts = [""]
    for x in text.split("\n"):
        if parts[-1] and len(parts[-1]) + len(x) > room:
            parts.append("")
        parts[-1] += x + "\n"
    for i, part in enumerate(parts):
        if stopped():
            break
        say(0.15 + 0.7 * i / len(parts), f"Looking for names ({i + 1} of {len(parts)})")
        try:
            data = llm.complete_json(SYSTEM, f"TEXT\n{part}\n\nJSON shape: {{\"people\":[\"...\"],\"companies\":[\"...\"],\"places\":[\"...\"]}}", 1200, obj(people=many(WORD, 40), companies=many(WORD, 30), places=many(WORD, 20)))
        except LLMError:
            if stopped():
                break
            missed += 1
            continue
        plain = " ".join(part.split())
        for key, kind in (("people", "person"), ("companies", "company"), ("places", "address")):
            for x in data.get(key, []) if isinstance(data, dict) else []:
                x = " ".join(str(x).split()).strip(" ,.;:")
                if 3 <= len(x) <= 120 and x in plain and re.search(rf"[{_C}]", x) and (kind != "person" or not _NOT_NAMES.search(x) and not re.search(r"\d", x)):
                    out.setdefault(x, kind)
    return out, missed


def _grouped(found: dict, text: str) -> list:
    """[{"text", "kind", "count"}]: a name inside a longer one, and other endings of the same name, are one find."""
    out = []
    for words, kind in sorted(found.items(), key=lambda x: -len(x[0])):
        if kind == "company" and _PUBLIC.fullmatch(words):
            continue
        pattern = re.compile(_loose(words, kind))
        if any(re.fullmatch(_loose(o["text"], o["kind"]), words) for o in out if o["kind"] == kind):
            continue
        n = len(pattern.findall(text))
        longer = next((o for o in out if o["kind"] == kind == "address" and pattern.search(o["text"])), None)
        if longer is not None:                                  # the street without the town is the same address
            extra = n - longer["count"]
            if extra > 0:
                longer.update(count=n, also=[*longer.get("also", []), words])
        elif n:
            out.append({"text": words, "kind": kind, "count": n, "off": False, "at": pattern.search(text).start()})
    out, seen = sorted(out, key=lambda o: (KINDS.index(o["kind"]), o["at"])), Counter()
    for o in out:                                               # the first one in the file is number 1, and it stays that when others are kept
        del o["at"]
        seen[o["kind"]] += 1
        o["no"] = seen[o["kind"]]
    return out


# ── the files ────────────────────────────────────────────────────────────────────────────────────
class _Cover:
    """What is written in the place of every find. The same person is the same number everywhere."""

    def __init__(self, items: list, style: str, lang: str):
        names, seen, self.rules, self.labels = dict(zip(KINDS, LABELS[lang])), Counter(), [], {}
        for o in (o for o in items if not o["off"]):
            seen[o["kind"]] += 1
            label = f"{names[o['kind']]} {o.get('no') or seen[o['kind']]}"
            self.labels[label] = o["text"]
            for words in (o["text"], *o.get("also", [])):
                self.rules.append((re.compile(_loose(words, o["kind"])), label, o))
            if o["kind"] == "person" and len(o["text"].split()) > 1:                      # and the surname alone
                last = o["text"].split()[-1]
                if len(last) > 2:
                    self.rules.append((re.compile(_surname(last)), label, o))
        self.rules.sort(key=lambda r: -len(r[2]["text"]))
        self.style = style

    def spots(self, text: str) -> list:
        """[(from, to, what stands there instead)], from the end to the beginning"""
        out = []
        for pattern, label, o in self.rules:
            for m in pattern.finditer(text):
                if not any(a < m.end() and m.start() < b for a, b, _ in out):
                    out.append((m.start(), m.end(), "\u2588" * max(4, min(20, len(m[0]))) if self.style == "bars" else f"[{label}]"))
        return sorted(out, reverse=True)

    def text(self, text: str) -> str:
        for a, b, new in self.spots(text):
            text = text[:a] + new + text[b:]
        return text


def _cover_paragraph(p, cover: _Cover):
    parts = _pieces(p)
    text = "".join(t for _, t in parts)
    for a, b, new in cover.spots(text):
        at, put = 0, False
        for e, _ in _pieces(p):
            t = (e.text or "") if e is not None else _
            x, y = at, at + len(t)
            at = y
            if e is None or not max(a, x) < min(b, y):
                continue
            e.text = t[:max(0, a - x)] + ("" if put else new) + t[min(len(t), b - x):]
            e.set(_SPACE, "preserve")
            put = True


def _word(source: Path, folder: Path, cover: _Cover, out: Path):
    doc = Doc(source, folder)
    seen = set()
    for part in doc.doc.part.package.iter_parts():
        root = getattr(part, "_element", None)
        blob = root is None and str(part.partname).endswith(".xml") and "wordprocessingml" in str(part.content_type)
        if blob:
            root = etree.fromstring(part.blob)
        if root is None or id(root) in seen:
            continue
        seen.add(id(root))
        for e in list(root.iter(qn("w:del"), qn("w:moveFrom"))):                    # deleted words are still in the file
            if e.getparent() is not None and e.getparent().tag != qn("w:rPr"):
                e.getparent().remove(e)
        for e in list(root.iter(qn("w:p"))):
            _cover_paragraph(e, cover)
        for e in root.iter():
            if isinstance(e.tag, str):
                for key, value in list(e.attrib.items()):
                    if key.endswith(("}author", "}initials", "descr", "title", "}alias")) and value:
                        e.set(key, "" if key.endswith(("author", "initials")) else cover.text(value))
        if blob:
            part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        for rel in part.rels.values():
            if rel.is_external and (cover.spots(rel.target_ref.replace("%20", " ")) or rel.target_ref.startswith("mailto:")):
                rel._target = "about:blank"
    c = doc.doc.core_properties
    c.author = c.last_modified_by = c.comments = c.keywords = c.category = c.subject = ""
    c.title = cover.text(c.title or "")
    doc.save(plain := out.with_name("plain.docx"))
    with zipfile.ZipFile(plain) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new:       # company, manager and own properties
        for item in z.infolist():
            data = z.read(item.filename)
            if item.filename == "docProps/app.xml":
                data = re.sub(rb"<(Company|Manager)>.*?</\1>", rb"", data, flags=re.S)
            elif item.filename == "docProps/custom.xml":
                data = re.sub(rb"(<vt:(?:lpwstr|lpstr|bstr)>).*?(</vt:)", rb"\1\2", data, flags=re.S)
            new.writestr(item, data)


def _pdf(source: Path, cover: _Cover, out: Path) -> tuple:
    """A page with something to hide becomes a picture with bars. The other words stand behind it, so they can still be searched
    and copied, and under the bars there is nothing. Only pages are taken over, no properties, notes or attached files.
    ({find: [(page, box in percent)]}, how many pictures the file had)"""
    places, pictures, plain = {}, 0, []
    with pdfs.open(source) as doc, pdfs.Pdf() as made:
        for page in doc:
            pictures += len(page.pictures())
            extras = page.extras()
            if any(address is None for _, address, _ in extras):
                page.flatten()
                extras = []
            words, bars, rest = page.words(), [], []
            text, at = "", []
            for w in words:                                     # the words of the page as one text, and which letters belong to which
                text += ("" if not text else "\n" if at[-1][2][5:7] != w[5:7] else " ")
                at.append((len(text), len(text) + len(w[4]), w))
                text += w[4]
            for a, b, _ in cover.spots(text):
                hit = [(x, y, w) for x, y, w in at if x < b and a < y]
                whose = next(o["text"] for pattern, _, o in cover.rules if any(m.start() == a and m.end() == b for m in pattern.finditer(text)))
                for n, line_ in enumerate(sorted({w[5:7] for _, _, w in hit})):
                    own = [(x, y, w) for x, y, w in hit if w[5:7] == line_]
                    x0 = min(w[0] + (w[2] - w[0]) * max(0, a - x) / max(1, y - x) for x, y, w in own)
                    x1 = max(w[2] - (w[2] - w[0]) * max(0, y - b) / max(1, y - x) for x, y, w in own)
                    y0, y1 = min(w[1] for *_, w in own), max(w[3] for *_, w in own)
                    bars.append((x0, y0 + 0.1 * (y1 - y0), x1, y1 - 0.05 * (y1 - y0)))
                    if len(places.setdefault(whose, [])) < 40 and not n:
                        w, h = page.rect.width, page.rect.height
                        places[whose].append((page.number + 1, [round(100 * v, 2) for v in ((x0 - 3) / w, (y0 - 1) / h, (x1 - x0 + 6) / w, (y1 - y0 + 2) / h)]))
            if not bars:
                page.remove_extras([i for i, address, said in extras if address.startswith("mailto:") or cover.spots(address) or cover.spots(said)])
                plain.append(page.number)
                continue
            made.add(doc, plain)
            plain = []
            hidden = [(a, b) for a, b, _ in cover.spots(text)]
            for x, y, w in at:                                  # what is left of the words
                left = "".join(" " if any(a <= i < b for a, b in hidden) else text[i] for i in range(x, y))
                for m in re.finditer(r"\S+", left):
                    k = (w[2] - w[0]) / (y - x)
                    rest.append((w[0] + k * m.start(), w[1], w[0] + k * m.end(), w[3], m[0]))
            picture = page.draw(dpi=FINE)
            pen, k = ImageDraw.Draw(picture), FINE / 72
            for x0, y0, x1, y1 in bars:
                pen.rectangle((k * x0 - 1, k * y0, k * x1 + 1, k * y1), fill="black")
            with pdfs.open(pdfs.sheet(picture, (page.rect.width, page.rect.height), words=rest, quality=85, sharp=True)) as one:
                made.add(one)
        made.add(doc, plain)
        made.save(out)
    return places, pictures


def _left(out: Path, kind: str, cover: _Cover) -> list:
    """What can still be found in the finished file."""
    if kind == "docx":
        with zipfile.ZipFile(out) as z:
            texts = []
            for name in z.namelist():
                if name.endswith((".xml", ".rels")):
                    raw = z.read(name).decode("utf-8", "ignore")
                    paragraphs = re.split(r"</w:p>", raw)
                    texts += [re.sub(r"<[^>]+>", "", re.sub(r"<w:(?:tab|br)\b[^>]*>", " ", p)) for p in paragraphs]
    elif kind == "pdf":
        with pdfs.open(out) as doc:
            texts = [p.text() for p in doc] + [doc.said("Title"), doc.said("Author"), doc.said("Subject"), doc.said("Keywords")]
    else:
        texts = [out.read_text("utf-8")]
    return list(dict.fromkeys(o["text"] for pattern, _, o in cover.rules for t in texts if pattern.search(" ".join(t.split()))))


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def _source(desk: Desk) -> tuple:
    """(file, kind, name)"""
    if desk.text is not None:
        return None, "txt", "Text"
    path, ext, name = desk.files[0]
    return path, {".docx": "docx", ".pdf": "pdf"}.get(ext, "txt"), Path(name).stem


def _whole(desk: Desk) -> str:
    """All words of the file, one paragraph in each line."""
    if "text" not in desk.cache:
        path, kind, _ = _source(desk)
        if kind == "txt":
            text = desk.text if path is None else path.read_text("utf-8", "replace")
        elif kind == "pdf":
            with pdfs.open(path) as doc:
                text = "\n".join(p.lined_up() for p in doc)
        else:
            text = "\n".join("".join(t for _, t in _pieces(p)) for p in Doc(path, desk.folder).lines)
        desk.cache["text"] = text
    return desk.cache["text"]


def read(desk: Desk) -> dict:
    text = _whole(desk)
    if not text.strip():
        raise UserError("The document has no readable content.")
    desk.say(0.1, "Looking for codes and accounts")
    found, llm, missed = find(text), desk.model(), 0
    if desk.files and desk.files[0][1] == ".pdf":
        with pdfs.open(desk.files[0][0]) as doc:
            few = len(doc) <= 6
        if few and (read_ := desk.content(*desk.files[0])).plan:         # a drawing: in its corner the name stands below "Company:", and only its reader sees that
            plain = " ".join(text.split())
            for words, kind in find("\n".join(p.text for p in read_.pieces if p.text)).items():
                if words in plain:
                    found.setdefault(words, kind)
    if llm is not None:
        named, missed = _asked(llm, text, desk.say, desk.stopped)
        for words, kind in named.items():
            found.setdefault(words, kind)
    return {"items": _grouped(found, " ".join(text.split())), "style": "labels", "ai": llm is not None, "missed": missed}


def build(desk: Desk, state: dict) -> Made:
    path, kind, stem = _source(desk)
    own = {id(LATVIAN): "lv", id(RUSSIAN): "ru"}.get(id(of(_whole(desk))), "en")          # the labels speak the language of the file
    cover, n = _Cover(state["items"], state["style"], own), desk.cache.get("n", 0)
    out, places, pictures = desk.folder / f"hidden{n}.{kind}", {}, 0
    pdf = None
    if kind == "docx":
        _word(path, desk.folder, cover, out)
        pdf = desk.printed(out, ".docx") if desk.printed else None
    elif kind == "pdf":
        places, pictures = _pdf(path, cover, out)
        pdf = out
    else:
        out.write_text(cover.text(_whole(desk)), "utf-8")
    left = _left(out, kind, cover)
    plain = " ".join(_whole(desk).split())
    items, pages, names = [], Pages(pdf) if pdf is not None else None, {text: label for label, text in cover.labels.items()}
    for i, o in enumerate(state["items"]):
        m = re.search(_loose(o["text"], o["kind"]), plain)
        if o["off"] and pages is not None:
            places[o["text"]] = pages.search(re.compile(_loose(o["text"], o["kind"]), re.I))
        elif kind == "docx" and pages is not None:
            before = r"\s".join(re.escape(w) for w in plain[max(0, m.start() - 60):m.start()].lower().split()[-3:]) if m else ""
            places[o["text"]] = pages.search(re.compile(re.escape(f"[{names[o['text']]}]").replace(r"\ ", r"\s"), re.I)) if state["style"] == "labels" else pages.search(before + r"\W{0,3}\u2588+") if before else []
        items.append({**o, "n": i, "around": plain[max(0, m.start() - 40):m.end() + 40] if m else "", "label": "" if o["off"] else names[o["text"]], "places": places.get(o["text"], [])})
    if kind == "docx":
        with zipfile.ZipFile(out) as z:
            pictures = sum(x.startswith("word/media/") for x in z.namelist())
    warnings = ["The file has pictures. Names inside of pictures are not found, so look at them yourself."] if pictures else []
    warnings += ["The AI gave no answer for a part of the file. Look for names there yourself."] if state.get("missed") else []
    warnings += [f"These words are still somewhere in the file, look at them: {', '.join(left[:6])}"] if left else []
    extra = {}
    if state["style"] == "labels" and kind != "pdf":            # to paste into a chat
        (copy := desk.folder / f"hidden{n}-copy.txt").write_text(cover.text(_whole(desk)), "utf-8")
        extra["text"] = copy, "hidden.txt"
    return Made({"items": items, "style": state["style"], "ai": state["ai"], "used": sum(not o["off"] for o in state["items"]), "kind": kind, "text": out.read_text("utf-8")[:6000] if kind == "txt" else "", "left": left},
                out, f"{file_name(cover.text(stem).replace('[', '').replace(']', ''), 'file')} - hidden.{kind}", kind, pdf=pdf, warnings=warnings, extra=extra)


def act(desk: Desk, state: dict, a: dict) -> dict:
    items, n = [dict(o) for o in state["items"]], a.get("n")
    if a["do"] == "style" and a.get("kind") in ("labels", "bars"):
        return {**state, "style": a["kind"]}
    if a["do"] == "add" and (words := line(a.get("text"), 120)):
        count = len(re.findall(_loose(words, "own"), " ".join(_whole(desk).split())))
        if not count:
            raise UserError("These words are not in the file.")
        if any(o["text"] == words for o in items):
            raise UserError("These words are in the list already.")
        number = max([o.get("no") or i for i, o in enumerate((o for o in items if o["kind"] == "own"), 1)], default=0) + 1
        return {**state, "items": [{"text": words, "kind": "own", "count": count, "off": False, "no": number}, *items]}
    if a["do"] == "group" and a.get("kind") in KINDS:
        same = [o for o in items if o["kind"] == a["kind"]]
        off = not all(o["off"] for o in same)
        return {**state, "items": [{**o, "off": off} if o["kind"] == a["kind"] else o for o in items]}
    if a["do"] == "off" and isinstance(n, int) and 0 <= n < len(items):
        items[n]["off"] = not items[n]["off"]
        return {**state, "items": items}
    raise UserError("This is not possible here.")

# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
NAMES = {"people": "person", "companies": "company", "numbers": "code", "accounts": "account", "contacts": "contact", "addresses": "address"}


def talk(desk: Desk, state: dict) -> Talk:
    def hide_words(state, a):
        done = []
        for words in [w for w in re.split(r"\s*;\s*", str(a.get("words", ""))) if w.strip()][:20]:
            known = next((i for i, o in enumerate(state["items"]) if o["text"].lower() == words.strip().lower()), None)
            if known is not None:
                state = {**state, "items": [{**o, "off": False} if i == known else o for i, o in enumerate(state["items"])]}
            else:
                state = act(desk, state, {"do": "add", "text": words})
            done.append(line(words, 40))
        if not done:
            raise UserError("These words are not in the file.")
        return state, f"Hidden: {', '.join(done)}"

    def switch(off):
        def run(state, a):
            hits = [i for i, o in enumerate(state["items"]) if o["kind"] == NAMES.get(a.get("kind"))] if a.get("kind") in NAMES else rows_of(told, a)
            if not hits:
                raise UserError("Nothing in the list fits that question.")
            return {**state, "items": [{**o, "off": off} if i in hits else o for i, o in enumerate(state["items"])]}, f"{'Stays visible' if off else 'Hidden'}: {named(told, hits)}"
        return run

    def style(state, a):
        return act(desk, state, {"do": "style", "kind": a.get("as", "")}), "Black bars instead of labels" if a.get("as") == "bars" else "Labels like [Person 1] instead of black bars"
    kinds = {"enum": ["", *NAMES]}
    back = {v: k for k, v in NAMES.items()}
    told = Talk("Private data found in a file. It is hidden in a copy.", [f"{o['text']} | {back.get(o['kind'], 'own words')} | {'VISIBLE' if o['off'] else 'hidden'}" for o in state["items"]],
                [Do("hide", 'hides words that are not in the list yet, separated with ";"', {"words": WORD}, hide_words, '"words":"..."'), Do("show", 'leaves rows of the list visible, or a whole "kind" of them', {"rows": WORD, "kind": kinds}, switch(True), '"rows":"Anna Miller","kind":""'),
                 Do("cover", "hides rows of the list again", {"rows": WORD, "kind": kinds}, switch(False), '"rows":"2","kind":""'), Do("style", "writes labels like [Person 1] or black bars", {"as": {"enum": ["labels", "bars"]}}, style, '"as":"bars"')])
    return told
