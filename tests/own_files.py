"""Every job of Klade with your own files, pressed in the real window like by hand. Nobody has to sit here.

    test-my-files.bat                         the files that lie beside the folder of Klade, for example in A:\\
    test-my-files.bat "D:\\Papers"            the files of a folder, or some files. They can also be dropped onto test-my-files.bat
    test-my-files.bat --jobs digest,translate only some jobs
    test-my-files.bat --no-model              without the AI, that is quick

Each job gets every file it takes, one by one, and then all of them together. What it makes is opened, counted and compared with the file it
came from. Your files are only read, and nothing is sent anywhere. The report is my-files-report.zip: it holds texts and pictures of your files."""
import argparse
import hashlib
import logging
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import traceback
import zipfile
from pathlib import Path

import everything
from everything import REAL_HOME, ROOT, Report, open_in_office, real_model

HERE, OUT = Path(__file__).resolve().parent, ROOT / "my-files-report"
MOST = 12                                                      # files
KINDS = {".docx": "Word", ".pdf": "PDF", ".pptx": "PowerPoint", ".xlsx": "Excel", ".jpg": "picture", ".png": "picture"}
AI = {"summarize", "digest", "write", "mail", "minutes", "contract", "form"}        # where a number could be invented. Elsewhere Klade calculates
BROKEN = re.compile(r"\bNone\b|\bnan\b|\bNaN\b|undefined|\[object|#REF!|#NAME\?|#VALUE!|#DIV/0!|#N/A|Traceback|\{\{|\ufffd")
LONG = 60 * 60                                                 # seconds for one job


def text_of(file: Path) -> str:
    """All words of a file, read without Klade, so that a mistake of Klade cannot hide."""
    end = file.suffix.lower()
    if end == ".docx":
        import docx
        from docx.oxml.ns import qn
        d = docx.Document(file)
        parts = [d.element.body, *(p._element for s in d.sections for p in (s.header, s.footer))]
        return "\n".join("".join(t.text or "" if t.tag == qn("w:t") else " " for t in p.iter(qn("w:t"), qn("w:tab"), qn("w:br"))) for x in parts for p in x.iter(qn("w:p")))
    if end in (".xlsx", ".xlsm"):
        import openpyxl
        book = openpyxl.load_workbook(file, data_only=True)
        return "\n".join("\t".join(str(c) for c in row if c is not None) for sheet in book for row in sheet.iter_rows(values_only=True) if any(c is not None for c in row))
    if end == ".pptx":
        from pptx import Presentation

        def of(shapes):
            for s in shapes:
                if s.shape_type == 6:
                    yield from of(s.shapes)
                elif s.has_text_frame:
                    yield s.text_frame.text
                elif getattr(s, "has_table", False) and s.has_table:
                    yield from ("\t".join(c.text for c in r.cells) for r in s.table.rows)
        return "\n".join(t for slide in Presentation(file).slides for t in of(slide.shapes))
    if end == ".pdf":
        import pypdfium2
        pdf = pypdfium2.PdfDocument(file)
        try:
            return "\n".join(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))
        finally:
            pdf.close()
    if end == ".zip":
        with zipfile.ZipFile(file) as z:
            out = []
            for n in z.namelist():
                (one := Path(tempfile.mkdtemp()) / Path(n).name).write_bytes(z.read(n))
                out.append(text_of(one))
        return "\n".join(out)
    return file.read_bytes().decode("utf-8", "replace") if end in (".csv", ".txt", ".md", ".xml", ".ics", ".html", ".eml") else ""


def pages_of(file: Path) -> int:
    import pypdfium2
    pdf = pypdfium2.PdfDocument(file)
    try:
        return len(pdf)
    finally:
        pdf.close()


def amounts(text: str) -> set:
    """The numbers of a text as values: 1 234,50 and 1,234.50 are the same. Small ones, years and dates say nothing."""
    out = set()
    text = re.sub(r"\b\d{1,4}[./-]\d{1,2}[./-]\d{1,4}\b", " ", text)
    for m in re.finditer(r"(?<![\w.,])\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?(?![\w])|(?<![\w])\d[\d.,]*\d|\d", text):
        t = re.sub(r"[ \u00a0\u202f]", "", m[0])
        if (k := re.fullmatch(r"([\d.,]*?)[.,](\d{1,2})", t)):
            t = re.sub(r"[.,]", "", k[1]) + "." + k[2]
        else:
            t = re.sub(r"[.,]", "", t)
        try:
            out.add(round(float(t), 2))
        except ValueError:
            continue
    return out


def plain(n: float) -> str:
    return f"{n:.2f}".removesuffix(".00")


def invented(made: str, *sources: str) -> list:
    """Numbers of a text that stand in no source, not even rounded or in thousands."""
    known = set().union(*(amounts(s) for s in sources))
    digits = re.sub(r"\D", "", " ".join(sources))
    near = {round(k / d, p) for k in known for d in (1, 1000, 1_000_000) for p in (0, 1, 2)}
    made = re.sub(r"[\d.,]+\s?%", " ", made)                     # shares and growth are calculated by Klade
    return sorted(n for n in amounts(made) if n >= 100 and n not in near and not 1990 <= n <= 2040 and re.sub(r"\D", "", plain(n)) not in digits)[:12]


def chosen(given: list) -> list:
    """The files to test: what was given, or what lies beside the folder of Klade."""
    from app import config
    from app.server import CONVERT_EXTS
    good = set(config.SOURCE_EXTS) | set(CONVERT_EXTS) | set(config.PICTURES) | {".xml", ".eml", ".msg"}
    out = []
    for place in [Path(g) for g in given] or [ROOT.parent]:
        some = sorted(place.iterdir()) if place.is_dir() else [place]
        out += [f for f in some if f.is_file() and f.suffix.lower() in good and not f.name.startswith(("~$", "."))]
    return out[:MOST]


class Own:
    """One file after the other through every job."""

    def __init__(self, r: Report, walk, files: dict, examples: Path, ai: bool, office: bool, limit=LONG):
        self.limit = limit
        self.r, self.w, self.files, self.examples, self.ai, self.office = r, walk, files, examples, ai, office
        self.untold = set()
        self.page, self.texts, self.opened = walk.page, {n: text_of(f) for n, f in files.items()}, set()
        self.said = open(OUT / "results.txt", "w", encoding="utf-8")
        self.saved = Path(tempfile.mkdtemp(prefix="klade_own_"))
        self.n = 0

    # ── small steps ──────────────────────────────────────────────────────────────────────────────
    def extra(self, name: str, source: Path):
        """A file that only the test needs, beside the own ones."""
        self.files[name], self.texts[name] = source, text_of(source)
        self.w.files[name] = source
        return name

    def wait(self, title: str, since: float, right=None) -> dict:
        shown = 0
        limit = self.limit
        while time.time() - since < limit:
            s = self.w.state() if self.w.job_id else {}
            busy = any(((s.get(k) or {}).get("helping") or {}).get("status") == "working" for k in ("helper", "audit"))
            if s.get("status") in ("done", "error", "cancelled") and not s.get("chatting") and not busy and s.get("preview") != "working" and (right is None or right(s)):
                if sys.stdout.isatty():
                    print("\r" + " " * 110 + "\r", end="", flush=True)
                return s
            if not self.w.job_id and time.time() - since > 40:
                raise RuntimeError("nothing was started. " + " ".join(self.page.locator("[data-tone=error], .reason").all_inner_texts())[:200])
            if sys.stdout.isatty() and time.time() - shown > 2:
                print("\r  " + f"{time.strftime('%H:%M')} {self.n}: {title}, {s.get('message') or 'working'} {round((s.get('progress') or 0) * 100)}%"[:106].ljust(108), end="", flush=True)
                shown = time.time()
            self.page.wait_for_timeout(300)
        raise TimeoutError(f"not finished after {limit // 60} minutes")

    def save(self, kind="", s=None) -> Path:
        s = s or self.w.state()
        name = s["result"]["filename"] if not kind else s["helper"]["extra"][kind]
        (folder := self.saved / f"{self.n:03d}{kind}").mkdir(exist_ok=True)
        got = self.page.request.get(f"{self.w.base}api/jobs/{s['id']}/download", params={"format": kind} if kind else {}, headers={"X-Klade": "1"}, timeout=180_000)
        if got.status != 200:
            raise RuntimeError(f"the download {kind or 'of the result'} answers {got.status}: {got.text()[:200]}")
        (out := folder / name).write_bytes(got.body())
        return out

    # ── one job ──────────────────────────────────────────────────────────────────────────────────
    def run(self, art: str, *names, title="", setup=None, check=None, start=None, free=False, after=None, also=()) -> dict:
        """Chooses the files, opens the job, presses its button, waits, looks at the page, opens the results, asks the chat."""
        self.n += 1
        title = title or f"{art}: {f'all {len(names)} files' if len(names) > 2 else ', '.join(n if len(n) < 40 else n[:36] + '…' for n in names) or 'no file'}"
        since, w, wrong, s, self.also = time.time(), self.w, [], {"status": ""}, also
        w.wrong, w.place, w.job_id = {}, title, ""
        try:
            (start or (lambda: w.go(art, *names)))()
            if self.page.locator(".helper-setup, .start-go").count():
                if setup:
                    setup()
                button = self.page.locator(".helper-setup .btn.primary, .start-go .btn.primary").last
                if button.is_disabled():
                    why = self.page.locator(".reason").first.inner_text() if self.page.locator(".reason").count() else "its button is gray"
                    self.r.add("ok" if free else "LOOK", title, f"Klade wants something else: {why}")
                    return s
                button.click()
                w.rest(600)
            elif self.page.locator(".board .btn.primary").count() and not w.job_id:
                if setup:
                    setup()
                if (button := self.page.locator(".board .btn.primary").first).is_disabled():
                    self.r.add("ok" if free else "LOOK", title, "Klade wants something else: " + " ".join(self.page.locator(".board .reason, .board .notice").all_inner_texts())[:200])
                    return s
                button.click()
                w.rest(600)
            s = self.wait(title, since)
            took = time.time() - since
            self.said.write(f"\n{'=' * 100}\n{self.n}. {title}, {took:.0f} s, {s['status']}\n")
            if s["status"] == "error":
                self.said.write(s["error"] + "\n")
                bad = re.search(r"unexpected|internal|traceback|Error\b", s["error"], re.I)
                self.look(title, "no")
                self.r.add("FAIL" if bad or self.w.wrong else "ok", title, f"Klade says: {s['error']}" + self.of_page(), since)
                return s
            w.rest(1200)
            self.look(title, "result")
            wrong += self.results(s, names, art, check)
            if after:
                wrong += after(s) or []
            self.tabs(title)
            page = self.of_page()
            self.r.add("FAIL" if page or any(x.startswith("!") for x in wrong) else "LOOK" if wrong else "ok", title, "; ".join(x.lstrip("!") for x in wrong)[:1100] + page, since)
        except Exception as e:                                  # noqa: BLE001 - the others are still worth a try
            try:
                self.page.screenshot(path=OUT / "pictures" / f"{self.n:03d} stuck.png")
            except Exception:                                   # noqa: BLE001
                pass
            self.said.write(f"\n{self.n}. {title} stopped\n{traceback.format_exc()[-1500:]}\n")
            self.r.add("FAIL", title, f"{type(e).__name__}: {str(e).splitlines()[0][:300]}" + self.of_page(), since)
        finally:
            self.said.flush()
        return s

    def of_page(self) -> str:
        """What the window itself complained about: errors, things that do not fit."""
        found = [f"{k} ({v[0]})" for k, v in self.w.wrong.items()]
        return ("\n          in the window: " + "\n                         ".join(found[:6])) if found else ""

    def look(self, title: str, what: str):
        for size in ((1920, 1080), (1472, 790)):
            self.page.set_viewport_size({"width": size[0], "height": size[1]})
            self.w.rest(200)
            self.w.place = f"{title}, {size[0]}x{size[1]}"
            self.w.report(self.page.evaluate(self.w.look, {"quick": False}))
        if self.w.lang != "en" and what != "chat":
            from walk import SAME
            for x in self.page.evaluate("[...window.untranslated]"):
                if not SAME.match(x.strip()) and x not in self.untold:
                    self.untold.add(x)
                    self.w.note(f"not translated: {x.strip()[:160]!r}")
        self.page.screenshot(path=OUT / "pictures" / f"{self.n:03d} {re.sub(r'[^A-Za-z0-9-]+', ' ', title)[:50].strip()} {what}.jpg", type="jpeg", quality=60)

    def tabs(self, title: str):
        """Every tab of the page, and everything that can be opened."""
        for n in range(1, 6):                                   # behind one tab there can be fewer of them
            if n >= self.page.locator(".helper-tabs label").count():
                break
            self.page.locator(".helper-tabs label").nth(n).click()
            self.w.rest(700)
            self.w.place = f"{title}, tab {n + 1}"
            self.w.report(self.page.evaluate(self.w.look, {"quick": False}))
        for _ in range(min(6, self.page.locator("main details:not([open]) > summary:visible").count())):
            self.page.locator("main details:not([open]) > summary:visible").first.click()
            self.w.rest(200)
        self.w.place = f"{title}, all open"
        self.w.report(self.page.evaluate(self.w.look, {"quick": False}))

    def results(self, s: dict, names: tuple, art: str, check) -> list:
        """Opens everything that can be saved."""
        wrong, source = [], "\n".join(self.texts[n] for n in names)
        for w in s["warnings"]:
            self.said.write(f"(Klade remarks: {w})\n")
        kinds = ([""] if s.get("result") else []) + list(((s.get("helper") or {}).get("extra") or {}))
        made = {}
        for kind in kinds:
            file = self.save(kind, s)
            made[kind] = file
            text = text_of(file)
            self.said.write(f"--- {file.name} ({file.stat().st_size // 1024 + 1} KB)\n{text[:5000] if not kind else text[:300]}\n")
            if not file.stat().st_size:
                wrong.append(f"!{file.name} is empty")
            if (m := BROKEN.search(text)) and m[0] not in source:
                wrong.append(f"!{file.name} contains {m[0]!r}: …{text[max(0, m.start() - 40):m.end() + 40]!r}")
            if file.suffix == ".pdf" and not pages_of(file):
                wrong.append(f"!{file.name} has no page")
            if self.office and file.suffix in (".docx", ".xlsx", ".pptx") and (art, file.suffix) not in self.opened:       # once for every kind of result
                self.opened.add((art, file.suffix))
                try:
                    open_in_office(file, self.saved / f"{self.n:03d}{kind}.pdf")
                except Exception as e:                          # noqa: BLE001
                    wrong.append(f"!Office does not open {file.name}: {str(e)[:200]}")
        if (view := s.get("helper")) and not made:
            self.said.write(f"{str({k: v for k, v in view.items() if k not in ('options', 'extra')})[:3000]}\n")
        if art in AI and made and (odd := invented("\n".join(text_of(f) for f in made.values() if f.suffix in (".docx", ".pptx", ".xlsx")), source, *self.also)):
            wrong.append(f"numbers that stand in none of the files: {', '.join(plain(n) for n in odd)}")
        return wrong + (check(s, made, source) or [] if check else [])

    def chat(self, question: str, title: str):
        """A question in the chat beside the last job, and back again."""
        if not self.ai:
            return
        self.n += 1
        since, w = time.time(), self.w
        w.wrong = {}
        try:
            self.page.set_viewport_size({"width": 1920, "height": 1080})
            w.rest(300)
            if not self.page.locator(".chat textarea").is_visible():
                if not self.page.locator(".chat-toggle").is_visible():
                    return
                w.click(".chat-toggle")
            before = len(w.state()["chat"])
            self.page.locator(".chat textarea").fill(question)
            self.page.keyboard.press("Enter")
            s = self.wait(title, since, lambda x: len(x["chat"]) > before)
            e = s["chat"][-1]
            words = " ".join(str(x) for x in [e.get("answer") or "", *(e.get("done") or []), *(e.get("failed") or []), e.get("error") or ""]).strip()
            self.said.write(f"\n{self.n}. CHAT {title}\n  > {question}\n  {words}\n")
            w.rest(700)
            self.look(title, "chat")
            self.r.add("FAIL" if e["status"] == "error" or self.of_page() else "ok" if words else "LOOK", title, ("" if words else "no answer") + (e.get("error") or "") + self.of_page(), since)
        except Exception as e:                                  # noqa: BLE001
            self.r.add("FAIL", title, f"{type(e).__name__}: {str(e).splitlines()[0][:300]}", since)


# ── answers that are known, made from the own files ──────────────────────────────────────────────
NUMBER = re.compile(r"-?\d{1,3}(?:[ \u00a0]\d{3})+(?:,\d\d)?|-?\d{3,}(?:,\d\d)?")


def value(text: str):
    t = re.sub(r"[ \u00a0]", "", text.strip()).replace(",", ".")
    return float(t) if re.fullmatch(r"-?\d+(\.\d+)?", t) else None


def another(text: str) -> str:
    """The same number with another first digit"""
    return re.sub(r"[1-9]", lambda m: str(int(m[0]) % 9 + 1), text, count=1)


def write(cell, text: str):
    runs = [r for p in cell.paragraphs for r in p.runs]
    runs[0].text = text
    for r in runs[1:]:
        r.text = ""


def altered(file: Path, out: Path) -> tuple:
    """A copy of a Word file with one wrong total: (the file, the total before, the total now), or None when no column adds up."""
    import docx
    d = docx.Document(file)
    for table in d.tables:
        rows = [r.cells for r in table.rows]
        for c in range(1, min((len(r) for r in rows), default=0)):
            nums = [value(r[c].text) for r in rows]
            for i in range(3, len(rows)):
                for k in range(2, 6):
                    part = nums[i - k:i]
                    if nums[i] and len(part) == k and all(x is not None for x in part) and len({x for x in part if x}) > 1 and abs(sum(part) - nums[i]) < 0.005 and rows[i][c].paragraphs[0].runs:
                        before, now = rows[i][c].text.strip(), another(rows[i][c].text.strip())
                        write(rows[i][c], now)
                        d.save(out)
                        return out, before, now
    return None


def common(text: str) -> str:
    """A longer word that stands in the file more than once"""
    words = re.findall(r"(?<![\w-])[^\W\d_]{6,}(?![\w-])", text)
    return max({w for w in words if words.count(w) > 1} or set(words) or {""}, key=lambda w: (words.count(w) if words.count(w) < 30 else 0, len(w), w))


def count(word: str, text: str) -> int:
    return len(re.findall(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.I))


def words(text: str) -> set:
    return {w.lower() for w in re.findall(r"[^\W\d_]{4,}", text)}


def jobs_of(o: Own, only: set):
    """Everything that is done with the files, from the quick things to the long ones."""
    w, page, names = o.w, o.page, [n for n in o.files]
    from hands import re as _  # noqa: F401 - the window tools are there
    doors = re.findall(r"^\s+\{ id: '(\w+)', name:", (ROOT / "frontend/src/Start.jsx").read_text("utf-8"), re.M)
    want = lambda art: not only or art in only                  # noqa: E731
    by = lambda *ends: [n for n in names if Path(n).suffix.lower() in ends]       # noqa: E731
    first = lambda *ends: next(iter(by(*ends)), None)           # noqa: E731

    def taken(*some) -> set:
        """The jobs that are open for these files"""
        w.home()
        w.drop(*some)
        shut = page.evaluate("[...document.querySelectorAll('.jobs button')].map((b) => b.disabled)")
        return {d for d, no in zip(doors, shut) if not no}

    # what has to be right for a job ---------------------------------------------------------------
    def same_amounts(s, made, source):
        text = text_of(made[""])
        digits = re.sub(r"\D", "", text)                        # "7 7 215" in a PDF is 7 and 7 215, and only the eye sees that
        gone = [n for n in amounts(source) - amounts(text) if n >= 100 and re.sub(r"\D", "", plain(n)) not in digits]
        return [f"!numbers of the file that are not in Excel: {', '.join(plain(n) for n in sorted(gone)[:10])}"] if len(gone) > 0.02 * max(1, len(amounts(source))) else []

    def same_words(s, made, source):
        if any(x.startswith("Drawings stay pictures") for x in s["warnings"]):
            return []
        gone = words(source) - words(text_of(made[""]))
        return [f"{len(gone)} of {len(words(source))} words are missing: {', '.join(sorted(gone)[:10])}"] if len(gone) > 0.03 * len(words(source)) else []

    def as_many_pages(s, made, source):
        pdf = next((f for f in made.values() if f.suffix == ".pdf"), None)
        return ["!no PDF was made"] if pdf is None else []

    hidden = {}

    def nothing_left(s, made, source):
        text, left = text_of(made[""]), []
        for g in s["helper"].get("items") or s["helper"].get("rows") or []:
            t = g.get("text") or ""
            if t and g.get("on", True) and count(t, text):
                left.append(t)
        hidden[s["source"]] = made[""]
        return [f"!still readable: {len(left)} of the hidden things"] if left else []

    def as_before(name):
        def check(s, made, source):
            a, b = (re.sub(r"\s+", " ", t) for t in (o.texts[name], text_of(made[""])))
            at = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
            return [] if a == b else [f"!the text is not the same as before it was hidden: …{a[max(0, at - 30):at + 40]!r} became …{b[max(0, at - 30):at + 40]!r}"]
        return check

    def translate():
        page.locator(".helper-form .seg label").nth(1).click()
        page.locator(".helper-form select").select_option("English")

    def idea():
        page.locator(".helper-ideas button").first.click()

    def ask(s):
        out = []
        for q in ("Par ko ir šis dokuments?", "What is the largest amount, and what is it for?", "Who won the football match?"):
            n = len(o.w.state()["helper"]["talk"]) if "talk" in (o.w.state()["helper"] or {}) else None
            page.locator(".talk-form textarea").fill(q)
            page.keyboard.press("Enter")
            w.rest(900)
            s = o.wait("a question", time.time())
            o.said.write(f"  > {q}\n  {page.locator('.talk article, .talk li').last.inner_text()[:900] if page.locator('.talk article, .talk li').count() else n}\n")
        return out

    def swap(s):
        src = s["source"]
        word = common(o.texts[src])
        if not word:
            return []
        page.locator(".paper-pair input").nth(0).fill(word)
        page.locator(".paper-pair input").nth(1).fill("Zaļumballe")
        page.keyboard.press("Tab")
        w.rest(900)
        s = o.wait("a change", time.time(), lambda x: x["helper"]["count"])
        text = text_of(o.save("", s))
        o.said.write(f"  {word} -> Zaļumballe: {count(word, o.texts[src])} in the file, {count('Zaļumballe', text)} changed, {count(word, text)} left\n")
        return [] if count("Zaļumballe", text) == count(word, o.texts[src]) and not count(word, text) else [f"!{word}: {count(word, o.texts[src])} times in the file, {count('Zaļumballe', text)} changed, {count(word, text)} left"]

    def closer(s):
        """The AI reads all sentences, once for a Word file and once for a drawing"""
        button = page.locator(".closer .btn.primary")
        if not o.ai or not button.count() or Path(s["source"]).suffix in read_by_ai:
            return []
        read_by_ai.add(Path(s["source"]).suffix)
        button.first.click()
        w.rest(900)
        s = o.wait("reading all sentences", time.time())
        o.said.write("  the sentences: " + (s["audit"]["helping"]["error"] or "\n  ".join(f"{x['title']} {x['detail']} | {x['quote']}"[:500] for x in s["audit"]["findings"] if x["level"] == "maybe")) + "\n")
        return []

    read_by_ai = set()
    SETUP = {"write": idea}
    CHECK = {"excel": same_amounts, "word": same_words, "hide": nothing_left, "pdf": as_many_pages, "stamp": as_many_pages}
    AFTER = {"ask": ask, "swap": swap, "check": closer}
    SLOW = ["proof", "check", "contract", "explain", "minutes", "digest", "summarize", "write", "ask"]           # the AI reads all of it
    OWN = {"compare", "restyle", "letters", "find", "bill", "hours", "back", "mail", "form"}        # they need more than a file, see below
    ALONE = {"excel", "pdf", "check", "compare", "restyle", "swap", "ask"}
    talked = set()

    def one(art, *some):
        s = o.run(art, *some, setup=SETUP.get(art), check=CHECK.get(art), after=AFTER.get(art), free=True)
        if s.get("status") == "done" and art not in talked and art not in ("ask", "write", "back", "find"):
            talked.add(art)
            o.chat("What is the most important thing here?", f"{art}, a question in the chat")

    def several(art, some):
        """Many files at once: a list, and each of them on its own"""
        o.n += 1
        since, title, w.wrong, w.job_id = time.time(), f"{art}: {len(some)} files at once", {}, ""
        try:
            w.go(art, *some)
            button = page.locator(".helper-setup .btn.primary, .start-go .btn.primary")
            if art == "word":                                   # it makes one zip of them
                if button.count():
                    button.last.click()
                s = o.wait(title, since)
                return o.r.expect(s["status"] == "done", title, (s["error"] or "") + o.of_page(), since)
            page.wait_for_selector(".batch .slim-result .btn.primary:not([disabled])", timeout=o.limit * 1000)
            w.rest(900)
            o.look(title, "result")
            states = page.locator(".batch-list li").all_inner_texts()
            o.said.write(f"\n{o.n}. {title}\n" + "\n".join("  " + " | ".join(x.split("\n")) for x in states) + "\n")
            return o.r.expect(len(states) == len(some) and not w.wrong, title, f"{len(states)} of {len(some)}" + o.of_page(), since)
        except Exception as e:                                  # noqa: BLE001
            return o.r.add("FAIL", title, f"{type(e).__name__}: {str(e).splitlines()[0][:300]}" + o.of_page(), since)

    o.r.say("\nEvery file through every job that takes it")
    order = [d for d in doors if d not in SLOW] + SLOW
    open_for = {n: taken(n) for n in names}
    for art in order:
        if art in OWN or not want(art):
            continue
        for n in names:
            if art in open_for[n]:
                one(art, n)
    if len(names) > 1:
        o.r.say("\nAll files together")
        together = taken(*names)
        for art in order:
            if want(art) and art in together and art not in OWN | ALONE:
                one(art, *names)
        for art in ("excel", "pdf", "word", "check"):
            if want(art) and sum(art in open_for[n] for n in names) > 1:
                several(art, [n for n in names if art in open_for[n]])

    o.r.say("\nTwo files, and answers that are known")
    word, deck, pdf = first(".docx"), first(".pptx"), first(".pdf")
    if want("translate") and word and o.ai:
        o.run("proof", word, title=f"translate into English: {word}", setup=translate)
    if want("back"):
        for n, file in list(hidden.items()):
            if file.suffix in (".docx", ".txt"):
                o.run("back", o.extra(f"hidden {n}", file), title=f"names back: {n}", check=as_before(n))
    if word and (got := altered(o.files[word], o.saved / f"with a mistake - {word}")):
        file, before, now = got
        name = o.extra(file.name, file)
        o.said.write(f"\nA total of {word} was changed from {before} to {now}\n")
        if want("check"):
            o.run("check", name, title="check finds a wrong total", check=lambda s, made, source: [] if value(now) in amounts(str(s["audit"])) else [f"!the wrong total {now} (it was {before}) was not found"])
        if want("compare"):
            o.run("compare", word, name, title="compare finds one changed number", check=lambda s, made, source: [] if {value(now), value(before)} <= amounts(text_of(made[""]) + str(s["audit"])) else [f"!the change from {before} to {now} was not found"])
    if want("compare") and len(names) > 1:
        o.run("compare", names[0], names[1], free=True)
    if want("restyle") and word and deck:
        for a, b in ((word, deck), (deck, word)):
            def style(a=a, b=b):
                w.go("restyle", a)
                page.locator(".board input[type=file]").last.set_input_files(str(o.files[b]))
                w.rest(900)
            o.run("restyle", a, title=f"the look of {b} for {a}", start=style)
    customers = o.examples / "Customers.csv"
    if want("letters") and word:
        o.run("letters", word, o.extra("Customers.csv", customers), free=True)
    if want("form") and word and (pdf or deck):
        o.run("form", word, pdf or deck, free=True)
    if want("find"):
        place = Path(tempfile.mkdtemp(prefix="klade_own_folder_"))
        for n in names:
            shutil.copy(o.files[n], place / n)
        some = common(o.texts[word or names[0]]) or "2025"

        def folder():
            page.locator(".find-folder input").fill(str(place))
            page.locator(".find-form > .field input").nth(1).fill(some)
        o.run("find", title=f"find {some} in a folder", start=lambda: w.go("find"), setup=folder, check=lambda s, made, source: [] if (word or names[0]) in str(s["helper"]) else [f"!{some} was not found in {word or names[0]}"])


def examples_of(o: Own, only: set):
    """Every job with the example that Klade brings along: they show whether a job does what it is for."""
    from app.examples import FOR
    o.r.say("\nEvery job with its own example")
    w, page = o.w, o.page
    doors = re.findall(r"^\s+\{ id: '(\w+)', name:", (ROOT / "frontend/src/Start.jsx").read_text("utf-8"), re.M)
    EXAMPLE = ".job-facts .btn, .ready-side .btn"
    GIVEN = {"summarize": ["Annual report 2025.docx"], "excel": ["Annual report 2025.docx"], "pdf": ["Salaries January 2027.xlsx"], "match": ["Payments January 2027.xlsx", "Salaries January 2027.xlsx"], "partners": ["Customers.csv"]}        # their pages have no button for an example
    for f in {f for some in GIVEN.values() for f in some}:
        w.files[f] = o.examples / f
    for art in doors:
        if only and art not in only or art == "restyle":        # that one needs two files, it comes with the own ones
            continue

        def start(art=art):
            if art in GIVEN:
                w.go(art, *GIVEN[art])
                return
            w.go(art)
            if page.locator(EXAMPLE).count():
                page.locator(EXAMPLE).first.click()
                w.rest(1200)

        def setup(art=art):
            if art == "write" and not page.locator(".helper-wish").input_value():
                page.locator(".helper-ideas button").first.click()
        o.run(art, title=f"example for {art}", start=start, setup=setup, free=art in ("bill", "hours", "back"), also=[text_of(o.examples / n) for n in GIVEN.get(art) or FOR.get(art, ())])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--jobs", default="", help="only some jobs, for example: digest,translate")
    ap.add_argument("--no-model", action="store_true", help="without the AI")
    ap.add_argument("--played", action="store_true", help="with the played model, for work on this test")
    ap.add_argument("--no-examples", action="store_true")
    ap.add_argument("--no-office", action="store_true")
    ap.add_argument("--lang", default="en", help="the language of the window: en, lv, ru")
    a = ap.parse_args()
    sys.stdout.reconfigure(errors="replace")                    # names of files can have letters that an old console does not know
    for name in ("httpx", "httpx2", "klade", "pypdf"):
        logging.getLogger(name).setLevel(logging.CRITICAL)
    if sys.platform == "win32":                                 # the computer does not go to sleep in the middle of it
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    everything.OUT = OUT
    r = Report()
    from playwright.sync_api import sync_playwright

    import stage
    import walk
    from actor import Actor

    from app import jobs, ocr, server
    from app.llm import build_llm, gguf
    from app.models import ProviderConfig
    r.say(f"Klade, test with own files of {time.strftime('%d.%m.%Y %H:%M')}")
    files = {}
    for f in chosen(a.files):
        files[f.name if f.name not in files else f"{len(files)} {f.name}"] = f
    if not files:
        r.say("No file was found that Klade can read. Drop some files onto test-my-files.bat.")
        return 1
    prints = {n: hashlib.sha256(f.read_bytes()).hexdigest() for n, f in files.items()}
    originals = dict(files)
    for n, f in files.items():
        r.say(f"  {KINDS.get(f.suffix.lower(), f.suffix)}: {f} ({f.stat().st_size // 1024 + 1} KB)")
    if gpu := gguf.detect_gpu():
        r.say(f"{gpu['name']}, {gpu['freeMiB'] / 1024:.1f} of {gpu['totalMiB'] / 1024:.1f} GB free")
    fetch = ocr.download
    stage.alone()                                               # nothing is opened, sent or saved elsewhere
    given = Path(os.getenv("KLADE_TESSDATA") or REAL_HOME / "tessdata")
    if given.is_dir():
        shutil.copytree(given, ocr.folder(), dirs_exist_ok=True)
    if not ocr.ready():
        try:
            fetch()                                             # like the button "Download" in the window
        except Exception as e:                                  # noqa: BLE001
            r.add("LOOK", "No text recognition, so photos and scans are not read", e)
    cfg, kept = (None, {}) if a.no_model or a.played else real_model()
    if a.played:
        jobs.build_llm, cfg, kept = lambda c: Actor(), ProviderConfig(mode="local", model_path="played.gguf"), {"mode": "local", "modelPath": "C:/models/played-model.gguf"}
    elif cfg:
        log = open(OUT / "model.txt", "w", encoding="utf-8")

        def loaded(c):
            llm = build_llm(c)

            def heard(request, reply):
                log.write(f"=== ASKED, {time.strftime('%H:%M:%S')} ===\n{request[-4000:]}\n=== SAID ===\n{reply}\n\n")
                log.flush()
            llm.on_reply = heard
            return llm
        jobs.build_llm = loaded
    r.say(f"AI: {'played' if a.played else Path(cfg.model_path).name if cfg else 'none'}")
    server._provider = lambda: cfg or ProviderConfig()
    server._load = lambda: kept
    import uvicorn
    port = walk.free(8291)
    threading.Thread(target=lambda: uvicorn.run(server.app, host="127.0.0.1", port=port, log_level="critical"), daemon=True).start()
    time.sleep(2)
    only = {x.strip() for x in a.jobs.split(",") if x.strip()}
    try:
        with sync_playwright() as play:
            browser = walk.browser(play)
            page = browser.new_page(viewport={"width": 1472, "height": 790})
            w = walk.Walk(page, f"http://127.0.0.1:{port}/", dict(files), a.lang, sizes=[(1472, 790)], themes=[])
            w.kept = {}
            o = Own(r, w, files, ROOT / "examples", bool(cfg), sys.platform == "win32" and not a.no_office, LONG if cfg and not a.played else 90)
            o.files = dict(files)
            if not a.no_examples:
                examples_of(o, only)
            jobs_of(o, only)
            browser.close()
    except KeyboardInterrupt:
        r.say("Stopped.")
    except Exception:                                           # noqa: BLE001
        r.add("FAIL", "The test stopped", traceback.format_exc()[-1500:])
    changed = [n for n, f in originals.items() if hashlib.sha256(f.read_bytes()).hexdigest() != prints[n]]
    r.expect(not changed, "Your files are as they were", ", ".join(changed))
    r.say(f"\nReady after {(time.time() - r.start) / 60:.0f} minutes.")
    with zipfile.ZipFile(ROOT / "my-files-report.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(OUT.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(OUT))
    shutil.rmtree(everything.TEMP, ignore_errors=True)
    print(f"\nThe report is {ROOT / 'my-files-report.zip'}. It holds texts and pictures of your files, so give it only to somebody who may see them.")
    return 0


if __name__ == "__main__":
    os._exit(main())
