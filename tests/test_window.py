"""The texts of the window in Latvian and Russian: every one is complete, and the messages of the server are among them."""
import ast
import itertools
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXTS = json.loads((ROOT / "frontend" / "src" / "texts.json").read_text("utf-8"))
NAME = re.compile(r"\{(\w+)\}")
KEYS = [key for keys in TEXTS for key in keys.split("|")]


def pattern(key: str):
    """The same rules as in frontend/src/i18n.js."""
    parts = re.split(r"(\{\w+\})", key)
    return re.compile("".join((r"(-?\d[\d.,\u00a0]*(?: \d{3})*)" if p[1] == "n" else "(.+?)") if NAME.fullmatch(p) else re.escape(p) for p in parts), re.S)


PATTERNS = [pattern(k) for k in KEYS]


def known(text: str) -> bool:
    if any(p.fullmatch(text) for p in PATTERNS):
        return True
    parts = re.split(r'(?<=[.!?]) (?=[A-Z"\d])', text)
    return len(parts) > 1 and all(map(known, parts))


def test_texts_are_complete():
    assert len(TEXTS) > 700 and len(KEYS) == len(set(KEYS))
    for keys, words in TEXTS.items():
        assert len(words) == 2, keys
        for own, forms in zip(words, (2, 3)):
            given = own if isinstance(own, list) else [own]
            assert len(given) in (1, forms) and all(x.strip() for x in given), keys
            for key in keys.split("|"):
                names = set(NAME.findall(key))
                assert len(given) == 1 or "n" in names, f"{key}: the form depends on {{n}}"
                assert all(set(NAME.findall(x)) <= names for x in given), f"{key}: a name that the English text does not have"
                assert len(given) > 1 or names <= set(NAME.findall(given[0])), f"{key}: something is left out"


def said(node) -> list:
    if isinstance(node, ast.IfExp):
        return said(node.body) + said(node.orelse)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.FormattedValue) and "INSTALL_HINT" in (getattr(node.value, "id", ""), getattr(node.value, "attr", "")):
        return ["Run 3 in the Klade folder"]
    if isinstance(node, ast.FormattedValue):
        return said(node.value) if isinstance(node.value, (ast.IfExp, ast.JoinedStr)) else ["3"]
    if isinstance(node, ast.JoinedStr):
        return ["".join(parts) for parts in itertools.product(*(said(v) or ["3"] for v in node.values))]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return [a + b for a in said(node.left) for b in said(node.right)]
    return []


def test_messages_of_the_server_are_known():
    missing = []
    for file in sorted((ROOT / "app").rglob("*.py")):
        for node in ast.walk(ast.parse(file.read_text("utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "UserError" and node.args:
                missing += [f"{file.name}: {t}" for t in said(node.args[0]) if not known(t.strip())]
            if file.parent.name == "helpers" and isinstance(node, ast.Call):                 # what is shown while they work, and what to look at afterwards
                name = getattr(node.func, "attr", getattr(node.func, "id", ""))
                text = node.args[1] if name == "say" and len(node.args) > 1 else node.args[0] if name == "append" and getattr(node.func.value, "id", "") == "warnings" else None
                missing += [f"{file.name}: {t}" for t in said(text) if not known(t.strip())] if text is not None else []
            if file.parent.name == "helpers" and isinstance(node, (ast.Assign, ast.AugAssign)) and "warnings" in [getattr(t, "id", "") for t in getattr(node, "targets", None) or [node.target]]:
                texts = [x for part in ast.walk(node.value) if isinstance(part, ast.List) for x in part.elts]
                missing += [f"{file.name}: {t}" for x in texts for t in said(x) if not known(t.strip())]
    assert not missing, "not in frontend/src/texts.json:\n" + "\n".join(missing)


def test_what_a_model_says_when_it_does_not_work_is_known():
    """These messages were English in every language."""
    missing = []
    raw = lambda t: re.sub(r"(?<=\.) ?3\.?(?= |$)", "", t).strip()       # noqa: E731 - what a library says stays as it is
    for file in [*(ROOT / "app" / "llm").glob("*.py"), ROOT / "app" / "server.py"]:
        for node in ast.walk(ast.parse(file.read_text("utf-8"))):
            texts = []
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("LLMError", "GGUFError") and node.args:
                texts = said(node.args[0])
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "attr", "") == "blind":
                texts = said(node.value)
            if isinstance(node, ast.FunctionDef) and node.name in ("_model_note", "crowded", "check_model", "_too_old_for_pictures"):
                texts = [t for x in ast.walk(node) for t in (said(x.value) if isinstance(x, ast.Return) and x.value is not None else
                         [t for k, v in zip(x.keys, x.values) if getattr(k, "value", "") == "message" for t in said(v)] if isinstance(x, ast.Dict) else [])]
            missing += [f"{file.name}: {t}" for t in texts if t.strip() and not (known(t.strip()) or known(raw(t)))]
    assert not missing, "not in frontend/src/texts.json:\n" + "\n".join(missing)


def test_what_the_chat_of_a_workbook_answers_is_known():
    from app.convert.looks import LOOKS
    from app.convert.wishes import COLORS, NAMES, SIZES, SWITCHES
    lines = [*(f"{NAMES[k]} #3" for k in COLORS.values()), *(f"{NAMES[k]} 3" for k in SIZES.values()), *(f"{k[:1].upper()}{k[1:]}: {x}" for k in SWITCHES for x in ("on", "off")), *(v[0] for v in LOOKS.values()),
             *(f"{NAMES[k]}: none" if k in ("header_fill", "band", "paper", "total_fill") else f"{NAMES[k]} needs a color." for k in COLORS.values()), *(f"{x}{y}" for x in ("negative numbers", "empty cells", "above 3", "below 3", 'with "3"') for y in ("", " in 3"))]
    missing = [t for t in lines if not known(t)]
    for file in ("wishes.py", "gather.py"):
        for node in ast.walk(ast.parse((ROOT / "app" / "convert" / file).read_text("utf-8"))):
            texts = []
            if isinstance(node, ast.Call) and node.args and getattr(node.func, "attr", getattr(node.func, "id", "")) in ("Refused", "progress"):
                texts = said(node.args[0])
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "append" and getattr(node.func.value, "attr", "") in ("failed", "done"):
                texts = said(node.args[0])
            if isinstance(node, ast.FunctionDef) and (node.name.startswith("do_") or node.name == "_pins_from_words"):
                texts = [t for r in ast.walk(node) if isinstance(r, ast.Return) and r.value is not None and not isinstance(r.value, ast.Call) for t in said(r.value)]
            missing += [f"{file}: {t}" for t in texts if not known(t.strip()) and not re.match(r"3(?::? #?3$|: o|: none|: unit| needs)", t)]           # a name first: those are in the list above
    assert not missing, "not in frontend/src/texts.json:\n" + "\n".join(missing)


def test_other_texts_for_the_window_are_known():
    from app import kinds
    from app.helpers import language
    texts = [*kinds.WRONG.values(), language.OTHER, language.LABEL, language.CAPITALS, language.OFTEN.format(n=3), language.UNSURE]
    assert not [t for t in texts if not known(t)]


def test_every_job_says_what_it_does():
    """The card beside a job of the first page, see frontend/src/JobCard.jsx"""
    source = lambda name: (ROOT / "frontend" / "src" / name).read_text("utf-8")
    cards, jobs = re.findall(r"^  (\w+): \[", source("JobCard.jsx"), re.M), re.findall(r"\{ id: '(\w+)'", source("Start.jsx"))
    assert sorted(cards) == sorted(jobs) and len(jobs) == 40
    assert f"**{len(jobs)} jobs in one window.**" in (ROOT / "README.md").read_text("utf-8")
