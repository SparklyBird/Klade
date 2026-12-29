"""Corrections the user never wants to see again. They are kept in one file on this computer and left out of every later proofreading."""
import json
import re
from pathlib import Path

from .. import config
from ..util import swap

MOST = 2000


def _file() -> Path:
    return config.HOME / "words.json"


def listed() -> list:
    """[[as it stood, what the AI made of it or "" for anything]], newest first"""
    try:
        return [[str(a), str(b)] for a, b in json.loads(_file().read_text("utf-8"))]
    except (OSError, ValueError, TypeError):
        return []


def _write(pairs: list):
    config.HOME.mkdir(parents=True, exist_ok=True)
    (new := _file().with_suffix(".new")).write_text(json.dumps(pairs[:MOST], ensure_ascii=False, indent=0), "utf-8")
    swap(new, _file())


def around(old: str, change: dict) -> tuple:
    """The whole words that change, before and after."""
    a, b = change["a"], change["b"]
    while a and old[a - 1:a].isalnum():
        a -= 1
    while old[b:b + 1].isalnum():
        b += 1
    return " ".join(old[a:b].split()), " ".join((old[a:change["a"]] + change["to"] + old[change["b"]:b]).split())


def _always(word: str) -> bool:
    """A name or a term is right whatever the AI makes of it. A usual word can be wrong in another place."""
    return bool(re.fullmatch(r"\S+", word)) and (word != word.lower() or bool(re.search(r"\d", word)))


def add(old: str, change: dict) -> bool:
    before, after = around(old, change)
    if not re.search(r"\w", old[change["a"]:change["b"]] + change["to"]) or not re.search(r"\w", before):
        return False                                            # a comma or a space belongs to one sentence only
    pair = [before, "" if _always(before) else after]
    _write([pair, *(p for p in listed() if p != pair)])
    return True


def forget(before: str, after: str) -> list:
    _write([p for p in listed() if p != [before, after]])
    return listed()


def without(items: list) -> list:
    """The corrections of language.py without those."""
    known = {tuple(p) for p in listed()}
    if not known:
        return items
    out = []
    for x in items:
        changes = [c for c in x["changes"] if x.get("hand") or not {(w := around(x["old"], c)), (w[0], "")} & known]
        if changes:
            out.append(x if len(changes) == len(x["changes"]) else {**x, "changes": changes})
    return out
