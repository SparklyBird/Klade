"""Does this word exist? The dictionaries are the ones of LibreOffice, for Latvian, English and Russian. With them typing mistakes are
found without AI, and words that a small model made up are noticed."""
import itertools
import logging
import re
import threading
import unicodedata
from functools import lru_cache
from pathlib import Path

from .llm.base import LLMError

log = logging.getLogger("klade.spelling")
FOLDER = Path(__file__).resolve().parent / "dictionaries"
FILES = {"lv": ("lv",), "en": ("en", "en-gb"), "ru": ("ru",)}
NAMES = {"latvian": "lv", "english": "en", "russian": "ru"}
_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")
_LETTERS = dict(zip("acegiklnsuz", "āčēģīķļņšūž")) | dict(zip("āčēģīķļņšūž", "acegiklnsuz"))
_COMMON = {"lv": set("un ir ar par no uz kas tiek gada gadā līdz pie vai bet kā arī nav ko tas to šis ļoti pēc".split()),
           "en": set("the and of to in is for with that was are on by from it this be as at not has have".split()),
           "ru": set("и в на не по с для от что как это из за о к или при до".split())}
_MORE = {"lv": {"neto", "bruto", "euro", "radušies", "radušās"}, "en": {"payables"}, "ru": set()}
_PARTS = {"lv": ("pār", "starp", "pret", "līdz", "mikro", "makro", "auto", "elektro", "foto", "video"), "en": (), "ru": ()}
_LOCK = threading.Lock()


@lru_cache(maxsize=None)
def _books(lang: str) -> tuple:
    """The dictionaries of a language. Nothing when the package is missing, then all of this is left out."""
    try:
        from spylls.hunspell import Dictionary
        return tuple(Dictionary.from_zip(str(FOLDER / f"{f}.zip")) for f in FILES[lang])
    except Exception as e:                                      # noqa: BLE001 - spelling is a help, never a reason to stop
        log.warning("no dictionary for %s: %r", lang, e)
        return ()


def books(lang: str) -> tuple:
    with _LOCK:                                                 # reading one takes half a second, two at once are of no use
        return _books(lang) if lang in FILES else ()


def language(text: str) -> str:
    """lv, en or ru, or nothing when it is another language or too little to tell."""
    words = [w.lower() for w in _WORD.findall(text)]
    if not words:
        return ""
    if sum("а" <= w[0] <= "я" or w[0] == "ё" for w in words) > len(words) / 2:
        return "" if re.search(r"[іїєґўјљњћџ]", text.lower()) else "ru"
    share = {k: sum(w in v for w in words) for k, v in _COMMON.items() if k != "ru"}
    share["lv"] += 2 * len(set(re.findall(r"[āčēģīķļņšūž]", text.lower()))) if not re.search(r"[õäöüßąęėįųłżźćńôêèéçñ]", text.lower()) else -99
    best = max(share, key=share.get)
    if share[best] <= 0:                                        # headings only, or without its accents: whose words are they?
        some = list(dict.fromkeys(w for w in words if len(w) > 3))[:40]
        hits = {k: sum(known(w, k) or k == "lv" and bool(accents(w)) for w in some) for k in ("lv", "en")} if some else {"lv": 0}
        best = max(hits, key=hits.get)
        return best if some and hits[best] > len(some) / 2 else ""
    return best


@lru_cache(maxsize=60_000)
def known(word: str, lang: str) -> bool:
    """True also for what no dictionary can judge."""
    own = books(lang)
    if not own or len(word) < 3 or not word.isalpha() and "'" not in word:
        return True
    low = word.lower()
    if bool(re.search(r"[а-яё]", low)) != (lang == "ru") or low in _MORE[lang]:
        return True                                             # other letters: a foreign word
    if any(b.lookup(w) for b in own for w in dict.fromkeys((word, low, word.capitalize(), low.replace("ё", "е")))):
        return True
    return any(low.startswith(p) and len(low) - len(p) > 6 and any(b.lookup(low[len(p):]) for b in own) for p in _PARTS[lang])


def strange(word: str, lang: str) -> bool:
    """Not in the dictionary, and no word of another language either: "software" may stand in a Latvian text."""
    if known(word, lang):
        return False
    other = {"lv": "en", "en": "lv"}.get(lang)
    return not (other and len(word) > 3 and books(other) and known(word, other) and not (lang == "lv" and accents(word)))


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


@lru_cache(maxsize=20_000)
def accents(word: str) -> tuple:
    """The Latvian words that are the same letters with other marks: "parskatu" is "pārskatu". The fewest changes win."""
    usual = _usual().get(_plain(word.lower()))                  # "pelna" could be ash, in a report it is profit
    if usual and usual != word.lower():
        return (usual,)
    low, spots = word.lower(), [i for i, c in enumerate(word.lower()) if c in _LETTERS]
    for n in range(1, min(len(spots), 4 if len(spots) < 12 else 3) + 1):
        found = []
        for some in itertools.combinations(spots, n):
            new = "".join(_LETTERS[c] if i in some else c for i, c in enumerate(low))
            if known(new, "lv"):
                found.append(new)
        if found:
            return tuple(found)
    return ()


def like(word: str, new: str) -> str:
    """With the capital letters of the old one."""
    return new.upper() if word.isupper() and len(word) > 1 else new[:1].upper() + new[1:] if word[:1].isupper() else new


def _swapped(a: str, b: str) -> bool:
    """One letter too many, too few or wrong, or two that changed places."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    i = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return a[i + 1:] == b[i:] or a[i:] == b[i + 1:] or a[i + 1:] == b[i + 1:] or a[i + 2:] == b[i + 2:] and a[i:i + 2] == b[i:i + 2][::-1]


@lru_cache(maxsize=4_000)
def near(word: str, lang: str) -> tuple:
    """Words that are one slip of the finger away, the likeliest first."""
    low = word.lower()
    out = [s for i in range(len(low) - 1) if (s := low[:i] + low[i + 1] + low[i] + low[i + 2:]) != low and known(s, lang)] if len(low) > 2 and books(lang) else []
    for b in books(lang):
        try:
            out += [s for s in itertools.islice(b.suggest(word), 6) if s.isalpha() and _swapped(word.lower(), s.lower())]
        except Exception as e:                                  # noqa: BLE001
            log.info("no idea for %r: %r", word, e)
    return tuple(sorted(dict.fromkeys(out), key=lambda s: _slip(word.lower(), s.lower())))


def _slip(word: str, meant: str) -> int:
    """How unlikely it is: two letters that changed places, one that is missing, one too many, a wrong one. The first letter is seldom wrong."""
    kind = 0 if sorted(word) == sorted(meant) else 1 if len(meant) > len(word) else 2 if len(meant) < len(word) else 3
    return kind + 4 * (word[0] != meant[0]) + 8 * (len(meant) < 3)


def likeliest(ideas, said) -> str:
    """The first one, or a word that the file itself uses often. said: how often a word stands in the file"""
    return next((x for x in ideas if said[x.lower()] > 2 and not said[ideas[0].lower()]), ideas[0])


def words(text: str) -> list:
    """[(start, end, word)] of the words that can be judged. Names, short forms and codes are left out: a capital letter inside of a
    sentence, all capitals, digits next to it."""
    out = []
    for m in _WORD.finditer(text):
        w, before = m[0], text[max(text.rfind("\n", 0, m.start()) + 1, m.start() - 40):m.start()]        # every line begins anew
        if len(w) < 5 and text[m.end():m.end() + 1] == ".":     # reģ. nr.
            continue
        if len(w) < 3 or w.isupper() or not w[1:].islower() and "'" not in w and "’" not in w or re.search(r"[\w@./\\-]$", before) or re.match(r"[\d@_/\\-]|\.\w", text[m.end():m.end() + 2]):
            continue
        if w[0].isupper() and re.search(r"[^.!?:•\s\"“„«(]\s*[\"“„«(]?$", before.rstrip(" ") or "."):
            continue
        out.append((m.start(), m.end(), w))
    return out


def unknown(text: str, lang: str, besides=()) -> list:
    """The words that no dictionary has, each once. besides: words that are right here, like those of the original."""
    skip = {w.lower() for w in besides}
    return list(dict.fromkeys(w for _, _, w in words(text) if w.lower() not in skip and strange(w, lang)))


def foreign(text: str, lang: str) -> bool:
    """A line in another language than the rest of the file"""
    some = [w for _, _, w in words(text)]
    return len(some) > 2 and sum(not known(w, lang) and not (lang == "lv" and accents(w)) for w in some) > len(some) / 2


def mended(text: str, lang: str, names=()) -> str:
    """Words typed without their marks, when there is only one answer. names: words that stand in the file with a capital letter in the middle of a sentence."""
    out, last = [], 0
    if lang != "lv" or foreign(text, lang):
        return text
    for a, b, w in words(text):
        if len(w) < 5 or w.lower() in names or known(w, lang):
            continue
        found = accents(w)
        if len(found) != 1 or any(x != y and x in "āčēģīķļņšūž" for x, y in zip(w.lower(), found[0])):
            continue                                            # "partām" may be anything
        out += [text[last:a], like(w, found[0])]
        last = b
    return "".join([*out, text[last:]])


def names_in(text: str) -> set:
    """Words with a capital letter in the middle of a sentence."""
    judged = {a for a, _, _ in words(text)}
    return {m[0].lower() for m in _WORD.finditer(text) if m[0][0].isupper() and not m[0].isupper() and m.start() not in judged}


def _figures(text: str) -> list:
    return sorted(re.findall(r"\d+", text))


REWORD = """Some words in these {language} texts do not exist. They are named behind each text. Write the texts again with common {language} words.
Rules: same meaning, about the same length. Every number, unit and name stays. Texts without such words are not in the list. Reply with ONE JSON object only."""


def reworded(texts, language: str, llm, besides=(), most: int = 36) -> dict:
    """{text: the same without words that a small model made up}, only for those that got better. language: "Latvian" """
    lang, out = NAMES.get(language.lower(), ""), {}
    if not lang or not books(lang):
        return out
    some = [(t, odd) for t in dict.fromkeys(texts) if (odd := unknown(t, lang, besides))][:most]
    for at in range(0, len(some), 12):
        part = some[at:at + 12]
        asked = "\n".join(f"{i}. {t}   (do not exist: {', '.join(odd)})" for i, (t, odd) in enumerate(part, 1))
        shape = {"type": "object", "properties": {"items": {"type": "array", "maxItems": len(part), "items": {"type": "object", "required": ["n", "text"], "properties": {"n": {"type": "integer"}, "text": {"type": "string"}}}}}, "required": ["items"]}
        try:
            data = llm.complete_json(REWORD.format(language=language), f"TEXTS\n{asked}\n\nJSON shape: {{\"items\":[{{\"n\":1,\"text\":\"...\"}}]}}", 200 + sum(len(t) for t, _ in part), shape)
        except LLMError as e:
            log.info("not worded again: %s", e)
            return out
        for x in data.get("items") or [] if isinstance(data, dict) else []:
            if not isinstance(x, dict) or not isinstance(x.get("n"), int) or not 1 <= x["n"] <= len(part) or not isinstance(x.get("text"), str):
                continue
            (old, odd), new = part[x["n"] - 1], re.sub(r"\s*\((?:do not exist|neeksistē)\b[^)]*\)\s*$", "", " ".join(x["text"].split()))
            if new and _figures(old) == _figures(new) and 0.4 < (len(new) + 9) / (len(old) + 9) < 2 and len(unknown(new, lang, besides)) < len(odd):
                out[old] = new
    return out


# ── the usual words of reports ───────────────────────────────────────────────────────────────────
@lru_cache(maxsize=1)
def _terms() -> list:
    """[{"en": ..., "lv": ..., "ru": ...}], the longest first"""
    rows = [r.split(";") for r in (FOLDER / "terms.csv").read_text("utf-8").splitlines() if r.count(";") == 2]
    return sorted((dict(zip(("en", "lv", "ru"), map(str.strip, r))) for r in rows[1:]), key=lambda r: -len(r["en"]))


@lru_cache(maxsize=1)
def _usual() -> dict:
    """The words of the Latvian terms without their marks: {"pelna": "peļņa"}"""
    return {_plain(w): w for r in _terms() for w in r["lv"].split() if len(w) > 4}


def _finder(term: str, lang: str):
    """Finds a term in other endings too: "pamatlīdzekļu" for "pamatlīdzekļi"."""
    cut = {"en": 0, "lv": 2, "ru": 2}[lang]
    parts = [re.escape(w[:max(3, len(w) - cut)]) + (r"\w{0,4}" if cut else r"(?:s|es)?") for w in term.lower().split()]
    return re.compile(r"(?<!\w)" + r"\s+".join(parts) + r"(?!\w)")


@lru_cache(maxsize=9)
def _finders(lang: str) -> list:
    return [(_finder(r[lang], lang), r) for r in sorted(_terms(), key=lambda r: -len(r[lang]))]


def terms(text: str, source: str, target: str, most: int = 24) -> list:
    """[(term, how it is called in the other language)] for what stands in the text"""
    if source == target or source not in FILES or target not in FILES:
        return []
    out, low = [], text.lower()
    for find, r in _finders(source):
        if find.search(low):
            out.append((r[source], r[target]))
            low = find.sub(" ", low)                            # "net profit" is not "profit" once more
    return out[:most]
