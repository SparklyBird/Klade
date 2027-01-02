"""The way back from hide.py: "[Person 1]" or a black bar becomes the name again, after somebody else, or an AI in the cloud, worked on
the file. The names never left this computer. They are in the list of last files, with the file they were hidden in, and go when that goes.
A bar does not say whose name it covers. So the words around it and its length are compared with the file it was made from. For labels the
same is done, because a name can stand there in several forms: Jānis, Jānim, SIA “Morning” or just Morning."""
import re
from collections import Counter
from pathlib import Path

from .. import recent
from ..check.edit import _pieces
from ..kinds import BAR, LABEL
from ..util import UserError, file_name
from .base import Desk, Made
from .hide import LABELS, _Cover, _cover_paragraph
from .language import Doc

_TOKEN = re.compile(r"\u2588+|\w+")
_LABELED = re.compile(rf"{LABEL.pattern}|\w+")
_NEAR = (4, 2, 1)                               # what the first, second and third word beside a bar are worth
_MOST = 1500                                    # bars that are compared


class _Names:
    """Puts names in the place of their labels and bars. Both are counted, so the paragraphs have to come in their order."""

    def __init__(self, names: dict, bars: dict, forms: dict = None):
        self.names, self.bars, self.forms, self.n, self.m = names, bars, forms or {}, 0, 0

    def spots(self, text: str) -> list:
        out = []
        for m in LABEL.finditer(text):
            if (name := self.names.get(" ".join(m[0][1:-1].split()))) is not None:
                out.append((m.start(), m.end(), self.forms.get(str(self.m), name)))
            self.m += 1
        for m in BAR.finditer(text):
            if (name := self.bars.get(str(self.n))) is not None:
                out.append((m.start(), m.end(), name))
            self.n += 1
        return sorted(out, reverse=True)

    def text(self, text: str) -> str:
        for a, b, name in self.spots(text):
            text = text[:a] + name + text[b:]
        return text


def _source(desk: Desk) -> tuple:
    if desk.text is not None:
        return None, "txt", "Text"
    path, ext, name = desk.files[0]
    return path, "docx" if ext == ".docx" else "txt", Path(name).stem


def _lines(path: Path, folder: Path) -> list:
    return ["".join(t for _, t in _pieces(p)) for p in Doc(path, folder).lines]


def _text(desk: Desk) -> str:
    if "text" not in desk.cache:
        path, kind, _ = _source(desk)
        desk.cache["text"] = desk.text if path is None else path.read_text("utf-8", "replace") if kind == "txt" else "\n".join(_lines(path, desk.folder))
    return desk.cache["text"]


# ── which name is under which bar ────────────────────────────────────────────────────────────────
def _places(text: str) -> list:
    """[(length, the words before, the words after)] of every bar"""
    tokens = [(m[0], m.start()) for m in _TOKEN.finditer(text)]
    plain = ["\u2588" if t[0] == "\u2588" else t.lower() for t, _ in tokens]
    return [(len(t), plain[max(0, i - 3):i][::-1], plain[i + 1:i + 4]) for i, (t, _) in enumerate(tokens) if t[0] == "\u2588" and len(t) >= 4][:_MOST]


def _labeled(text: str) -> list:
    """[(label, the words before, the words after)] of every label"""
    plain = [" ".join(m[0][1:-1].split()) if m[0][0] == "[" else m[0].lower() for m in _LABELED.finditer(text)]
    marks = [m[0][0] == "[" for m in _LABELED.finditer(text)]
    return [(t, plain[max(0, i - 3):i][::-1], plain[i + 1:i + 4]) for i, t in enumerate(plain) if marks[i]][:_MOST]


def _alike(a: tuple, b: tuple) -> int:
    if a[0] != b[0]:
        return 0
    return sum(worth for x, y in ((a[1], b[1]), (a[2], b[2])) for worth, v, w in zip(_NEAR, x, y) if v == w) + (not a[1] and not b[1]) + (not a[2] and not b[2])


def _pairs(bars: list, truth: list) -> dict:
    """{number of the bar: number of the name}. Both stand in the order of the text."""
    out, a, b = {}, 0, 0
    while a < min(len(bars), len(truth)) and bars[a] == truth[a]:
        out[a], a = a, a + 1
    while b < min(len(bars), len(truth)) - a and bars[-1 - b] == truth[-1 - b]:
        out[len(bars) - 1 - b], b = len(truth) - 1 - b, b + 1
    rows, cols = range(a, len(bars) - b), range(a, len(truth) - b)
    best = [[0] * (len(cols) + 1) for _ in range(len(rows) + 1)]
    for i in reversed(range(len(rows))):
        for j in reversed(range(len(cols))):
            s = _alike(bars[rows[i]], truth[cols[j]])
            best[i][j] = max(best[i + 1][j], best[i][j + 1], best[i + 1][j + 1] + s if s >= 4 else 0)
    i = j = 0
    while i < len(rows) and j < len(cols):
        s = _alike(bars[rows[i]], truth[cols[j]])
        if s >= 4 and best[i][j] == best[i + 1][j + 1] + s:
            out[rows[i]], i, j = cols[j], i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            i += 1
        else:
            j += 1
    done = sorted(out.items())                                  # between two sure ones, when nothing was added or taken away there
    for (i, j), (k, m) in zip([(-1, -1), *done], [*done, (len(bars), len(truth))]):
        if k - i == m - j and all(bars[i + n][0] == truth[j + n][0] for n in range(1, k - i)):
            out.update({i + n: j + n for n in range(1, k - i)})
    used = set(out.values())                                    # a paragraph that was moved
    for i in (i for i in range(len(bars)) if i not in out):
        ranked = sorted(((_alike(bars[i], truth[j]), j) for j in range(len(truth)) if j not in used), reverse=True)[:2]
        if ranked and ranked[0][0] >= 7 and (len(ranked) < 2 or ranked[1][0] < ranked[0][0]):
            out[i] = ranked[0][1]
            used.add(ranked[0][1])
    return out


def _covered(d: dict, desk: Desk, style: str, lang: str) -> tuple:
    """(what was hidden in the file of an earlier job, in the order of the text, and that text as it was then)"""
    if d["source"] is None and not d["text"]:
        return [], ""
    try:
        word = d["source"] is not None and d["source"].suffix == ".docx"
        parts = _lines(d["source"], desk.folder) if word else [d["text"] or d["source"].read_text("utf-8", "replace")]
    except Exception:                                           # noqa: BLE001 - a file that cannot be read any more knows no names
        return [], ""
    cover, names, hidden = _Cover(d["state"]["items"], style, lang), [], []
    for part in parts:
        at, new = 0, ""
        for a, b, said in reversed(cover.spots(part)):
            names.append(part[a:b])
            new, at = new + part[at:a] + said, b
        hidden.append(new + part[at:])
    return names, "\n".join(hidden)


def _under(d: dict, desk: Desk, bars: list) -> dict:
    """{number of the bar: words} from the file of an earlier job"""
    names, text = _covered(d, desk, "bars", "en")
    truth = _places(text)
    return {str(i): names[j] for i, j in _pairs(bars, truth).items() if j < len(names)} if len(truth) == min(len(names), _MOST) else {}


def _with_forms(desk: Desk, state: dict) -> dict:
    """The chosen file with {number of the label: the words that stood there}, where they are not the ones of the list"""
    one = next(k for k in state["known"] if k["id"] == state["key"])
    here = _labeled(_text(desk))
    if "forms" in one or not here:
        return state
    forms, d = {}, next((d for d in recent.states("hide") if d["id"] == one["id"]), None)
    if d is not None:
        lang = next((k for k, words in LABELS.items() if any(x.rsplit(" ", 1)[0] in words for x in one["names"] if x in {h[0] for h in here})), "en")
        names, text = _covered(d, desk, "labels", lang)
        truth = _labeled(text)
        if len(truth) == min(len(names), _MOST):
            forms = {str(i): said for i, j in _pairs(here, truth).items() if (said := names[j]) != one["names"].get(here[i][0]) and "\n" not in said}
    return {**state, "known": [{**k, "forms": forms} if k is one else k for k in state["known"]]}


def _known(found: Counter, bars: list, desk: Desk) -> list:
    """[{"id", "title", "names", "bars"}] of the files whose names were hidden, the best fit first"""
    lang = next((k for k, words in LABELS.items() if any(x.rsplit(" ", 1)[0] in words for x in found)), "en")
    out = []
    for i, d in enumerate(recent.states("hide")):
        names = _Cover(d["state"]["items"], "labels", lang).labels
        under = _under(d, desk, bars) if bars else {}
        hits = sum(x in names for x in found) + len(under)
        if hits:
            out.append((hits, -i, {"id": d["id"], "title": d["title"], "names": names, "bars": under}))
    return [x for *_, x in sorted(out, key=lambda x: x[:2], reverse=True)][:12]


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def read(desk: Desk) -> dict:
    text = _text(desk)
    found, bars = Counter(" ".join(x[1:-1].split()) for x in LABEL.findall(text)), _places(text)
    if not found and not bars:
        raise UserError("Nothing is hidden in this file. Klade looked for places like [Person 1] and for black bars.")
    desk.say(0.3, "Looking for the names in your last files")
    known = _known(found, bars, desk)
    if not known:
        raise UserError("Klade does not know the names for this file. They are kept with the hidden file in the list of last files, until it is removed there.")
    around = [" ".join(text[max(0, m.start() - 40):m.end() + 20].split()) for m in list(BAR.finditer(text))[:len(bars)]]
    return _with_forms(desk, {"found": found.most_common(), "around": around, "known": known, "key": known[0]["id"]})


def build(desk: Desk, state: dict) -> Made:
    path, kind, stem = _source(desk)
    one, n = next(k for k in state["known"] if k["id"] == state["key"]), desk.cache.get("n", 0)
    names, bars = one["names"], one.get("bars", {})
    put, out, pdf, text = _Names(names, bars, one.get("forms")), desk.folder / f"back{n}.{kind}", None, ""
    if kind == "docx":
        doc = Doc(path, desk.folder)
        for p in doc.lines:
            _cover_paragraph(p, put)
        doc.save(out)
        pdf = desk.printed(out, ".docx") if desk.printed else None
    else:
        text = put.text(_text(desk))
        out.write_text(text, "utf-8")
    rows = [{"label": x, "name": names.get(x, ""), "count": count} for x, count in state["found"]]
    lost = [r["label"] for r in rows if not r["name"]]
    warnings = [f"No name is known for: {', '.join(lost[:8])}"] if lost else []
    under, open_ = Counter(bars.values()), [a for i, a in enumerate(state.get("around", [])) if str(i) not in bars]
    rows += [{"label": "", "name": x, "count": count} for x, count in under.items()]
    if len(open_) == 1:
        warnings.append("One black bar was not matched, because the words around it are new. It is still in the file.")
    elif open_:
        warnings.append(f"{len(open_)} black bars were not matched, because the words around them are new. They are still in the file.")
    stem = re.sub(r"\s*-\s*hidden$", "", stem)
    return Made({"rows": rows, "open": open_[:40], "choices": [[k["id"], k["title"]] for k in state["known"]], "key": state["key"], "text": text[:20_000], "used": sum(bool(r["name"]) for r in rows)}, out,
                f"{file_name(_Names(names, {}).text(stem), 'file')} - with names.{kind}", kind, pdf=pdf, warnings=warnings)


def act(desk: Desk, state: dict, a: dict) -> dict:
    if a["do"] == "key" and any(k["id"] == a.get("key") for k in state["known"]):
        return _with_forms(desk, {**state, "key": a["key"]})
    raise UserError("This is not possible here.")
