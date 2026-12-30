"""The same change in many files: a new address, another name, the next year. The words are found also when they are broken up by formats, and
every place can be left out. Words with another ending, like "Jūras ielā" for "Jūras iela", are only shown, because the new words need an
ending too. The same goes for a cell with the number 2024: it can be the year, and it can be an amount."""
import re
import zipfile
from pathlib import Path

from ..convert import workbook
from ..util import UserError, file_name
from .base import WORD, Col, Desk, Made, line, table_sheet
from .open_files import File
from .talk import Do, Talk, named, rows_of
from .words import SWAP

MOST, SHOWN, AROUND = 20, 600, 46                   # pairs, places in the window, letters around one
_ARROW = re.compile(r"\s*(?:->|=>|→|⇒)\s*")
_QUOTED = r"[\"“”„«»'‘’]([^\"“”„«»'‘’]{1,300})[\"“”„«»'‘’]"
_ADDRESS = re.compile(r"@|\w\.\w{2,}")
_VERB = re.compile(r"^(?:(?:please|lūdzu|пожалуйста),? )?(?:change|replace|nomaini(?:et)?|samaini(?:et)?|aizstāj(?:iet)?|aizvieto(?:jiet)?|замени(?:те)?|поменяй(?:те)?|измени(?:те)?)\s+(?=\S)", re.I)
_SAID = re.compile(rf"{_QUOTED}[^\"“”„«»'‘’]{{1,40}}{_QUOTED}")


def pairs_in(text: str) -> list:
    """The changes in what somebody wrote: Old street 1 -> New street 5, or change "A" to "B\""""
    out = []
    for part in re.split(r"[\n;]", text or ""):
        halves = _ARROW.split(_VERB.sub("", part.strip()))
        if len(halves) == 2 and all(halves):
            out.append([line(x.strip(" \"“”„«»"), 300) for x in halves])
        else:
            out += [[line(a, 300), line(b, 300)] for a, b in _SAID.findall(part)]
    return [{"old": a, "new": b} for a, b in out if a and a != b][:MOST]


# ── finding ──────────────────────────────────────────────────────────────────────────────────────
def _exact(old: str, whole: bool, case: bool) -> re.Pattern:
    inner = r"\s+".join(map(re.escape, old.split()))
    if whole:
        inner = (r"(?<!\w)" if re.match(r"\w", old) else "") + inner + (r"(?!\w)" if re.search(r"\w$", old) else "")
    return re.compile(inner, 0 if case else re.I)


def _akin(old: str) -> re.Pattern | None:
    """The same words with other endings: "Jūras ielā", "Zilajam Vilnim". Only for words long enough to be sure."""
    words, loose = old.split(), False
    out = []
    for w in words:
        if re.fullmatch(r"[^\W\d_]{4,}", w):
            stem = w[:-2] if len(w) > 5 else w[:-1]
            out.append(re.escape(stem) + r"[^\W\d_]{0,4}")
            loose |= len(stem) > 3
        else:
            out.append(re.escape(w))
    return re.compile(r"(?<!\w)" + r"\s+".join(out) + r"(?!\w)", re.I) if loose else None


def _like(found: str, old: str, new: str) -> str:
    """In capital letters where the old words were"""
    if found.isupper() and not old.isupper() and len(found) > 1:
        return new.upper()
    if found[:1].isupper() and old[:1].islower() and new[:1].islower():
        return new[:1].upper() + new[1:]
    return new


def _finders(state: dict) -> list:
    """[(what to look for, which pair, whether only the endings differ)]. The exact words go first, and longer ones before shorter ones."""
    pairs = sorted((x for x in enumerate(state["pairs"]) if x[1]["old"]), key=lambda x: -len(x[1]["old"]))
    return [(_exact(p["old"], state["whole"], state["case"]), k, False) for k, p in pairs] + [(find, k, True) for k, p in pairs if (find := _akin(p["old"]))]


def _spots(text: str, finders: list) -> list:
    """[(from, to, which pair, whether only the endings differ)] of one text, none over another."""
    out = []
    for find, k, akin in finders:
        for m in find.finditer(text):
            if m.end() > m.start() and not any(m.start() < b and a < m.end() for a, b, _, _ in out):
                out.append((m.start(), m.end(), k, akin))
    return sorted(out)


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def _open(desk: Desk) -> list:
    """[(name, ending, its texts, why it cannot be opened)]. Files are opened again for every result, because they are changed."""
    if "texts" not in desk.cache:
        out = []
        for i, (path, ext, name) in enumerate(desk.files):
            desk.say(i / len(desk.files), f"Reading {name}")
            try:
                f = File(path, ext, _folder(desk, i))
                out.append((name, ext, [(u.text, u.kind, u.at, u.more, u.quiet) for u in f.units], ""))
            except UserError as e:
                out.append((name, ext, [], str(e)))
        desk.cache["texts"] = out
    return desk.cache["texts"]


def _folder(desk: Desk, i: int) -> Path:
    (folder := desk.folder / f"open{i}").mkdir(exist_ok=True)
    return folder


def read(desk: Desk) -> dict:
    files = _open(desk)
    if all(why for *_, why in files):
        raise UserError(files[0][3])
    return {"pairs": pairs_in(desk.options.request) or [{"old": "", "new": ""}], "whole": True, "case": False, "off": [], "take": {}, "names": True}


def _hits(desk: Desk, state: dict) -> list:
    """All places: [{key, file, unit, a, b, pair, akin, off, text, new, kind, at, more}]"""
    out, off, finders = [], set(state["off"]), _finders(state)
    for f, (name, _, units, _) in enumerate(_open(desk)):
        texts = [(-1, Path(name).stem, "name", "", 0, False)] if state["names"] else []
        for u, text, kind, at, more, quiet in [*texts, *((i, *x) for i, x in enumerate(units))]:
            for a, b, k, akin in _spots(text, finders) if text.strip() else ():
                if kind == "number" and (akin or b - a < len(text) or not state["pairs"][k]["new"].isdigit()):
                    continue
                if kind == "link" and (akin or not _ADDRESS.search(state["pairs"][k]["old"])):
                    continue                                    # 2025 in a link belongs to somebody else's page
                akin = akin or kind == "number"                 # 2024 in a cell is a year or an amount, only the user knows
                key, p = f"{f}.{u}.{a}.{b}", state["pairs"][k]
                out.append({"key": key, "file": f, "unit": u, "a": a, "b": b, "pair": k, "akin": akin, "off": key in off if not akin else key not in state["take"], "text": text, "kind": kind, "at": at, "more": more, "quiet": quiet,
                            "new": state["take"].get(key) or _like(text[a:b], p["old"], p["new"])})
    return out


def _file_name(name: str, hits: list) -> str:
    stem, ending = Path(name).stem, Path(name).suffix
    for h in sorted((h for h in hits if h["unit"] == -1), key=lambda h: -h["a"]):
        stem = stem[:h["a"]] + h["new"] + stem[h["b"]:]
    return file_name(stem, "file") + ending


def build(desk: Desk, state: dict) -> Made:
    say, n, files = SWAP[desk.lang], desk.cache.get("n", 0), _open(desk)
    hits, made, failed, counts = _hits(desk, state), [], [], []
    ready = [p for p in state["pairs"] if p["old"]]
    for f, (name, ext, _, why) in enumerate(files):
        own = [h for h in hits if h["file"] == f and not h["off"]]
        counts.append({"name": name, "count": sum(1 + h["more"] for h in own if not h["quiet"]), "why": why, "akin": sum(h["file"] == f and h["akin"] and h["off"] and not h["quiet"] for h in hits)})
        if not own:
            continue
        opened, out, spots = File(desk.files[f][0], ext, _folder(desk, f)), desk.folder / f"changed{n}-{f}{ext}", {}
        for h in own:
            if h["unit"] >= 0:
                spots.setdefault(h["unit"], []).append((h["a"], h["b"], h["new"]))
        for u, some in spots.items():
            try:
                opened.change(u, some)
            except UserError as e:
                failed.append([name, f"{line(opened.units[u].text, 60)}: {e}"])
        opened.save(out)
        made.append((out, _file_name(name, own)))
    path, title, kind, extra = None, "", "", {}
    if len(made) == 1:
        path, title = made[0]
        kind = Path(title).suffix[1:]
    elif made:
        path, title, kind, taken = desk.folder / f"changed{n}.zip", f"{say['files']}.zip", "zip", set()
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for p, own in made:
                k, base = 1, Path(own)
                while own.lower() in taken:
                    k += 1
                    own = f"{base.stem} ({k}){base.suffix}"
                taken.add(own.lower())
                z.write(p, own)
    loud = [h for h in hits if not h["quiet"]]
    where = lambda h: line(f"{say['where'].get(h['kind'], '')} {h['at']}".strip(), 80)
    if used := [h for h in loud if not h["off"]]:
        rows = [[files[h["file"]][0], where(h), h["text"][h["a"]:h["b"]], h["new"], line(h["text"], 300)] for h in used]
        workbook.write([table_sheet(say["sheet"], [Col(say["file"], wide=34), Col(say["place"], wide=26), Col(say["old"], wide=34), Col(say["fresh"], wide=34), Col(say["text"], wide=70)], rows)], book := desk.folder / f"changes{n}.xlsx", say["sheet"])
        extra["xlsx"] = book, f"{say['sheet']}.xlsx"
    shown = [{"key": h["key"], "file": h["file"], "where": where(h), "more": h["more"], "akin": h["akin"], "number": h["kind"] == "number", "off": h["off"], "before": ("…" if h["a"] > AROUND else "") + h["text"][max(0, h["a"] - AROUND):h["a"]].lstrip(), "old": h["text"][h["a"]:h["b"]], "new": h["new"],
              "after": h["text"][h["b"]:h["b"] + AROUND] + ("…" if len(h["text"]) > h["b"] + AROUND else "")} for h in sorted(loud, key=lambda h: h["akin"])[:SHOWN]]
    return Made({"pairs": state["pairs"], "whole": state["whole"], "case": state["case"], "names": state["names"], "files": counts, "rows": [{**r, "n": i} for i, r in enumerate(shown)], "all": len(loud), "count": sum(1 + h["more"] for h in used) if used else 0, "akin": sum(h["akin"] and h["off"] for h in loud),
                 "changed": len(made), "ready": bool(ready), "failed": failed}, path, title, kind, extra=extra)


def act(desk: Desk, state: dict, a: dict) -> dict:
    pairs, n, do = [dict(p) for p in state["pairs"]], a.get("n"), a["do"]
    if do in ("old", "new") and isinstance(n, int) and 0 <= n < len(pairs):
        pairs[n][do] = " ".join(str(a.get("text") or "").split())[:300] if do == "old" else str(a.get("text") or "")[:300]
        return {**state, "pairs": pairs, **({"off": [], "take": {}} if do == "old" else {})}
    if do == "add" and len(pairs) < MOST:
        return {**state, "pairs": [*pairs, {"old": line(a.get("field"), 300), "new": line(a.get("text"), 300)}]}
    if do == "drop" and isinstance(n, int) and 0 <= n < len(pairs):
        return {**state, "pairs": pairs[:n] + pairs[n + 1:] or [{"old": "", "new": ""}], "off": [], "take": {}}
    if do in ("whole", "case", "names"):
        return {**state, do: not state[do], "off": [], "take": {}}
    if do in ("off", "text"):
        h = next((h for h in _hits(desk, state) if h["key"] == a.get("key")), None)
        if h is None:
            raise UserError("This is not possible here.")
        if h["akin"]:
            take = {k: v for k, v in state["take"].items() if k != h["key"]}
            if do == "text" and line(a.get("text")):
                take[h["key"]] = line(a["text"], 300)
            elif do == "off" and h["off"]:
                take[h["key"]] = h["new"]
            return {**state, "take": take}
        if do == "text":                                        # a word of its own for one place
            return {**state, "take": {**state["take"], h["key"]: line(a.get("text"), 300) or h["new"]}, "off": [k for k in state["off"] if k != h["key"]]}
        return {**state, "off": [k for k in state["off"] if k != h["key"]] if h["off"] else [*state["off"], h["key"]]}
    if do == "akin":                                            # all similar places, each with the new words as they are
        rest = [h for h in _hits(desk, state) if h["akin"] and (h["kind"] == "number") == (a.get("kind") == "number")]
        return {**state, "take": {**state["take"], **{h["key"]: h["new"] for h in rest}}} if any(h["off"] for h in rest) else {**state, "take": {k: v for k, v in state["take"].items() if k not in {h["key"] for h in rest}}}
    raise UserError("This is not possible here.")


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    hits = [h for h in _hits(desk, state) if not h["quiet"]][:150]
    names = [name for name, *_ in _open(desk)]

    def pair(state, a):
        old, new = line(a.get("old"), 300), line(a.get("new"), 300)
        if not old or old == new:
            raise UserError("Say which words become which.")
        kept = [p for p in state["pairs"] if p["old"] and p["old"] != old]
        return {**state, "pairs": [*kept, {"old": old, "new": new}][-MOST:], "off": [], "take": {}}, f"{old} → {new}"

    def forget(state, a):
        old = line(a.get("old"), 300)
        kept = [p for p in state["pairs"] if p["old"].lower() != old.lower()]
        if len(kept) == len(state["pairs"]):
            raise UserError(f"Nothing in the list fits “{line(old, 60)}”.")
        return {**state, "pairs": kept or [{"old": "", "new": ""}], "off": [], "take": {}}, f"Not changed any more: {old}"

    def switch(off):
        def run(state, a):
            some = rows_of(told, a)
            for i in some:
                if hits[i]["off"] != off:
                    state = act(desk, state, {"do": "off", "key": hits[i]["key"]})
            return state, f"{'Left out' if off else 'Changed'}: {named(told, some)}"
        return run
    told = Talk("The same change in several files: words that become other words, and the places where they stand.\nCHANGES: " + "; ".join(f"{p['old']} -> {p['new']}" for p in state["pairs"] if p["old"]),
                [f"{names[h['file']]} | {line(h['text'][max(0, h['a'] - 30):h['b'] + 30], 90)}{' | OTHER ENDING' if h['akin'] else ''}{' | LEFT OUT' if h['off'] else ''}" for h in hits],
                [Do("pair", "changes words into other words, in all files", {"old": WORD, "new": WORD}, pair, '"old":"Old street 1","new":"New street 5"'), Do("forget", "takes a change back", {"old": WORD}, forget, '"old":"Old street 1"'),
                 Do("off", "leaves places as they are", {"rows": WORD}, switch(True), '"rows":"2"'), Do("on", "changes these places too", {"rows": WORD}, switch(False), '"rows":"2"')], file=False)
    return told
