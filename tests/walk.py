"""Goes through the whole window like a very patient user and looks at every page with look.js: in three languages, in every theme and in
windows from 1280 x 720 to 2560 x 1390. Then it presses the buttons and looks whether they do what they say (hands.py). It also reports errors of the page, failed requests and words without a translation.

    python tests/walk.py                        all of it, with the played model (about 10 minutes)
    python tests/walk.py lv check,bill          one language and some places
    python tests/walk.py en hands               only the buttons
    python tests/walk.py en --monkey 400        and then 400 blind clicks
    python tests/walk.py en --remember          after a wanted change: writes down what every place has now, in places.json. The walk
                                                says so when something of that is gone, like a chat that is no longer beside the slides

It needs: pip install playwright, and either Edge, Chrome or  playwright install chromium
"""
import atexit
import json
import os
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
from hands import Hands  # noqa: E402

SIZES = [(1280, 720), (1366, 768), (1600, 900), (1920, 1080), (2560, 1390)]
THEMES = re.findall(r"\{ id: '(\w+)'", (HERE.parent / "frontend/src/themes.js").read_text("utf-8")) if (HERE.parent / "frontend").is_dir() else []
# names, units and samples that are the same in every language
SAME = re.compile(r"^(?:[\d\s.,:;%+\-–−/|x×()€$§°\"'“”…·•=]*|.*\.(?:docx|xlsx|pptx|pdf|csv|xml|txt|md|gguf|png|jpg|html|j2)(?: \(\+\d+\))?|\d+(?:[.,]\d+)? [KMG]?B|(?:PDF|Excel|Word|PowerPoint|XML|BIC|Klade|CSV|Auto|OK|RGB|#[0-9A-F]{6}|PowerPoint \(\.pptx\)|Word \(\.docx\)|(?:PowerPoint|Word|Excel|PDF), \d+ KB|EUR|IBAN|EN|LV|RU|Latviešu|Русский|English|Ctrl K|gemma.*|played-model.*|https?:.*|C:\\.*|A:\\.*)|(?:Claude \(Anthropic\)|OpenAI|Google Gemini|OpenRouter|xAI Grok|Groq|Arial|Calibri|Cambria|Times New Roman|Georgia|Verdana|Tahoma|Segoe UI|Consolas|Nodokļa apgrieztā maksāšana|Tide|Blocks|Ledger|Signal|Meadow|Ember|Slate|Forest|Ocean|Amber|Grid)(?: .*)?)$", re.S)


KEPT = HERE / "places.json"
THINGS = """() => [...new Set([...document.querySelectorAll('button, summary, select, textarea, input:not([type=hidden]):not([type=file]), h1, h2, h3, .chat, .strip, .book, .check-page, iframe')]
  .filter((e) => e.checkVisibility() && !e.closest('.vh, .recent, .jobs [aria-hidden]')).map((e) => {
    const own = e.getAttribute('aria-label') || (e.matches('select, textarea, input') ? (e.labels && e.labels[0] ? e.labels[0].innerText : '') || e.placeholder : e.matches('div, section, aside, article, iframe') ? '' : e.innerText) || ''
    return `${e.matches('button, summary, h1, h2, h3, select, textarea, input') ? e.tagName.toLowerCase() : '.' + String(e.className).split(' ')[0]} ${own.replace(/\\s+/g, ' ').replace(/\\d[\\d.,: ]*/g, '#').trim().slice(0, 40)}`.trim()
  }))].sort()"""


def talk(text: str):
    """How far it is, for somebody who waits."""
    if os.getenv("WALK_TALK"):
        print(f"... {text}", flush=True)


class Walk(Hands):
    def __init__(self, page, base: str, files: dict, lang: str, sizes=None, themes=None, shots: Path = None, slow=""):
        self.page, self.base, self.files, self.lang, self.shots = page, base, files, lang, shots
        self.sizes, self.themes = sizes or SIZES, THEMES if themes is None else themes
        self.wrong, self.untold, self.visited, self.place = {}, {}, [], ""
        self.slow, self.job_id = slow, ""                       # the address of a Klade whose model takes its time
        page.on("response", self.job_of)
        self.kept, self.found = json.loads(KEPT.read_text("utf-8")) if KEPT.is_file() else {}, {}
        self.look = (HERE / "look.js").read_text("utf-8")
        page.on("pageerror", lambda e: self.note(f"error of the page | {str(e)[:300]}"))
        page.on("console", lambda m: self.note(f"console | {m.text[:300]}") if m.type == "error" and "Failed to load resource" not in m.text else None)
        page.on("response", lambda r: self.note(f"request {r.status} | {r.request.method} {re.sub(r'[0-9a-f]{32}', 'ID', r.url.split('/', 3)[-1])[:120]}") if r.status == 500 or r.status == 404 and not re.search("/jobs/[0-9a-f]{32}$", r.url) and not (r.request.method == "POST" and "/jobs/" in r.url) else None)      # the answer when a job was closed a moment ago
        page.add_init_script(f"window.untranslated = new Set(); if (!sessionStorage.walked) {{ sessionStorage.walked = 1; localStorage.setItem('klade.lang', '{lang}'); localStorage.setItem('klade.theme', 'dark') }}")
        page.add_init_script("document.addEventListener('DOMContentLoaded', () => { const s = document.createElement('style'); s.textContent = '*,*::before,*::after{transition:none!important;animation:none!important}'; document.head.append(s) })")
        page.set_default_timeout(40_000)

    def note(self, what: str):
        self.wrong.setdefault(what, []).append(self.place)

    # ── small steps ──────────────────────────────────────────────────────────────────────────────
    def rest(self, ms=250):
        self.page.wait_for_timeout(ms)

    def home(self):
        self.page.goto(self.base)
        self.page.wait_for_selector(".jobs")
        self.rest(300)

    def drop(self, *names):
        self.page.locator('.start .drop input[type=file], .convert-page .drop input[type=file], .board input[type=file]').first.set_input_files([str(self.files[n]) for n in names])
        self.rest(700)

    def job(self, art: str):
        """A door of the first page, by the place it has there."""
        jobs = re.findall(r"^\s+\{ id: '(\w+)', name:", (HERE.parent / "frontend/src/Start.jsx").read_text("utf-8"), re.M)
        self.page.locator(".jobs button").nth(jobs.index(art)).click()
        self.rest()

    def go(self, art: str, *names):
        self.home()
        if names:
            self.drop(*names)
        self.job(art)

    def done(self, what=".check-top", ms=500):
        self.page.wait_for_selector(what, timeout=90_000)
        for _ in range(60):
            if not self.page.locator(".run-msg, .strip [data-waiting], .slides-wait").count():
                break
            self.rest(200)
        self.rest(ms)

    def click(self, where, n=0, ms=350):
        self.page.locator(where).nth(n).click()
        self.rest(ms)

    # ── looking ──────────────────────────────────────────────────────────────────────────────────
    def see(self, name: str, scroll=True):
        """The place in every size, then in every theme."""
        self.visited.append(name)
        for w, h in self.sizes:
            self.place = f"{name} {self.lang} {w}x{h}"
            self.page.set_viewport_size({"width": w, "height": h})
            self.rest(120)
            if self.lang == "en" and w == 2560:
                self.found[name] = [x for x in self.page.evaluate(THINGS) if x not in ("button Whole page", "button Larger")]      # one button, it remembers the last choice
                for gone in set(self.kept.get(name, [])) - set(self.found[name]):
                    self.note(f"gone since the last time | {gone}")
            for y in ([0, 1] if scroll else [0]):
                if y:
                    if self.page.evaluate("document.documentElement.scrollHeight <= innerHeight + 40"):
                        break
                    self.page.evaluate("scrollTo(0, document.documentElement.scrollHeight)")
                self.report(self.page.evaluate(self.look, {"quick": False}))
            self.page.evaluate("scrollTo(0, 0)")
            if self.shots:
                self.page.screenshot(path=self.shots / f"{len(self.visited):03d} {name} {self.lang} {w}.png")
        was = self.page.evaluate("document.documentElement.dataset.theme || ''")
        for theme in self.themes:
            if theme == "auto":
                continue
            self.place = f"{name} {self.lang} theme {theme}"
            self.page.evaluate("(t) => { document.documentElement.dataset.theme = t }", theme)
            self.report(x for x in self.page.evaluate(self.look, {"quick": True}) if x.startswith("hard to read"))
        self.page.evaluate("(t) => { document.documentElement.dataset.theme = t }", was)
        if self.lang != "en" and not self.page.locator(".chat article").count():            # the answers of the chat stay English, the README says so
            for t in self.page.evaluate("[...window.untranslated]"):
                if not SAME.match(t.strip()):
                    self.untold.setdefault(t.strip(), name)

    def report(self, found):
        for x in found:
            self.note(x)

    # ── the places ───────────────────────────────────────────────────────────────────────────────
    def places(self) -> dict:
        return {k[3:]: getattr(self, k) for k in dir(self) if k.startswith("at_")}

    told = staticmethod(talk)

    def walk(self, only=()):
        some = {k: v for k, v in self.places().items() if not only or k in only}
        for i, (name, place) in enumerate(some.items(), 1):
            talk(f"{self.lang}: page {i} of {len(some)}, {name}")
            try:
                place()
            except Exception as e:                              # noqa: BLE001 - the others are still worth a look
                self.note(f"could not go on | {type(e).__name__}: {str(e).splitlines()[0][:200]}")
                if self.shots:
                    self.page.screenshot(path=self.shots / f"stuck {name} {self.lang}.png")
        return self

    def at_home(self):
        self.home()
        self.see("home")
        self.drop("Report.docx")
        self.see("home with a file")
        self.home()
        self.drop("Report.docx", "Contract.docx", "Ledger.xlsx")
        self.see("home with files")
        self.home()
        self.drop("Photo.png", "Photo.jpg")
        self.see("home with pictures")
        self.home()
        self.click(".start-link")
        self.page.locator(".start-paste textarea").fill("Some words. " * 40)
        self.see("home with text")

    def at_menus(self):
        self.home()
        for name in (".more-button", ".theme-button", ".pop > .engine:not(.theme-button)"):
            self.click(name)
            self.see(f"menu {name}", scroll=False)
            self.page.keyboard.press("Escape")
        self.page.keyboard.press("Control+k")
        self.rest(500)
        self.see("search", scroll=False)
        self.page.keyboard.type("xyzzy")
        self.see("search without a hit", scroll=False)
        self.page.keyboard.press("Escape")
        self.click(".engine[data-ready], .engine:has(.engine-name)")
        self.see("settings", scroll=False)
        self.click("dialog[open] fieldset:not([disabled]) summary")
        self.see("settings, all open", scroll=False)
        self.click("dialog[open] .seg label", 0)
        self.see("settings, cloud", scroll=False)

    def at_slides(self):
        self.go("summarize")
        self.see("slides, empty")
        if self.page.locator(".chat-toggle").is_visible():
            self.click(".chat-toggle")
        self.see("slides, empty, other chat")
        self.go("summarize", "Report.docx")
        self.click(".board .main-color, .board summary, .board .with-name")
        self.see("slides, color menu", scroll=False)
        self.page.keyboard.press("Escape")
        for n in range(self.page.locator(".board summary").count()):
            self.click(".board summary", n)
        self.see("slides, options")
        self.click(".board .btn.primary")
        self.done(".slim, .strip", 1500)
        self.page.wait_for_selector(".strip img", timeout=90_000)
        self.rest(800)
        self.see("slides, done")
        self.click(".slim-more")
        self.see("slides, all settings")
        for _ in range(self.page.locator("details:not([open]) > summary:visible").count()):
            self.click("details:not([open]) > summary:visible", ms=150)
        self.see("slides, everything open")
        self.home()
        self.click(".recent-open")
        self.page.wait_for_selector(".strip img", timeout=60_000)
        self.click(".strip img", 1, 800)
        self.see("one slide")
        for said in ("make all titles red", "?", "something else"):
            if not self.page.locator(".chat textarea").is_visible():
                self.page.set_viewport_size({"width": 2560, "height": 1390})
                self.rest()
            self.page.locator(".chat textarea").fill(said)
            self.page.keyboard.press("Enter")
            self.page.wait_for_function("!document.querySelector('.reply.working') && document.querySelectorAll('.chat article').length > 0", timeout=60_000)
            self.rest(500)
        self.see("slides after the chat")

    def at_convert(self):
        self.go("excel")
        self.see("excel, empty")
        self.click(".convert-bar label", 1)
        self.see("pdf, empty")
        self.click(".convert-bar .seg >> nth=1 >> label >> nth=1")
        self.see("pdf in a look, empty")
        self.go("excel", "Gada pārskats 2025.docx")
        self.done(".book", 800)
        self.see("excel, done")
        self.click(".slim-more")
        self.see("excel, all settings")
        self.click(".look-open .main-color")
        self.see("excel, color menu", scroll=False)
        self.page.keyboard.press("Escape")
        self.click(".look-open button:has(svg):not(.main-color)")
        self.see("excel, own styles", scroll=False)
        self.go("pdf", "Report.docx")
        self.done(".slim", 2500)
        self.see("pdf, done")
        self.go("pdf", "Ledger.xlsx")
        self.done(".slim", 2500)
        self.see("pdf from excel")
        self.go("excel", "Report.docx", "Contract.docx")
        self.page.wait_for_selector(".batch .slim-result .btn.primary", timeout=180_000)
        self.rest(900)
        self.see("excel, several files")

    def at_check(self):
        self.go("check")
        self.see("check, empty")
        self.page.set_input_files(".slot .drop input >> nth=1", str(self.files["Report.docx"]))
        self.page.set_input_files(".slot .drop input >> nth=0", str(self.files["Gada pārskats 2025.docx"]))
        for n, words in enumerate(("Zilais Vilnis, Jūras iela 5", "40009999982")):
            self.page.locator(".own-words input").nth(n).fill(words)
            self.page.keyboard.press("Enter")
        self.rest(900)
        self.see("check, chosen")
        self.click(".start-go .btn.primary")
        self.done(".check-list", 2500)
        self.click(".other-look summary")
        self.see("check, look for something else")
        self.go("check", "Gada pārskats 2025.docx")
        self.done(".check-list", 2500)
        self.see("check, done")
        self.click(".check-list li button", 1)
        self.see("check, second mistake")
        self.click(".check-page .link, .check-foot .link")
        self.see("check, larger")
        if self.page.locator(".check-okay").count():
            self.click(".check-okay", 0)
            self.until(lambda s: s["audit"] and s["audit"]["okay"], "left out as right")
            self.see("check, one left out")
        self.go("check", "Contract.docx")
        self.done(".check-top, .check", 2000)
        self.see("check, nothing found")

    def at_compare(self):
        self.go("compare")
        self.see("compare, empty")
        self.page.set_input_files(".slot .drop input >> nth=1", str(self.files["Report.docx"]))
        self.rest(700)
        self.see("compare, one file")
        self.go("compare", "Report.docx", "Report draft.docx")
        self.done(".check-top", 1200)
        self.see("compare, done")
        self.click(".other-look summary")
        self.see("compare, something else")

    def at_restyle(self):
        self.go("restyle")
        self.see("another look, empty")
        self.go("restyle", "Deck.pptx")
        self.page.locator(".board input[type=file]").last.set_input_files(str(self.files["Report.docx"]))
        self.rest(900)
        self.click(".board .btn.primary")
        self.page.wait_for_selector(".strip img, .done, .slim", timeout=60_000)
        self.rest(4000)
        self.see("another look, done")
        self.go("restyle", "Report.docx")
        self.page.locator(".board input[type=file]").last.set_input_files(str(self.files["Deck.pptx"]))
        self.rest(900)
        self.click(".board .btn.primary")
        self.page.wait_for_selector(".strip img", timeout=90_000)
        self.rest(900)
        self.see("another look, slides")

    def helper(self, art: str, *files, setup=True, start=True, tabs=0):
        if setup:
            self.go(art)
            self.see(f"{art}, empty")
        if files:
            self.go(art, *files)
        if start and self.page.locator(".helper-setup .btn.primary").count():
            if art == "write":
                self.page.locator(".helper-wish").fill("How to make an apple pie")
            self.click(".helper-setup .btn.primary")
        self.done(ms=1500)
        self.see(f"{art}, done")
        for n in range(1, tabs + 1):
            self.click(".helper-tabs label", n, 600)
            self.see(f"{art}, tab {n}")

    def at_ask(self):
        self.helper("ask", "Contract.docx")
        for q in ("What is the fee?", "Who is the president?"):
            self.page.locator(".talk-form textarea").fill(q)
            self.page.keyboard.press("Enter")
            self.rest(1500)
        self.see("ask, answered")

    def at_proof(self):
        self.helper("proof", "Mistakes.docx")
        for n in range(self.page.locator(".helper-left summary").count()):
            self.click(".helper-left summary", n)
        self.click(".helper-changes li .link", 1)
        self.see("proof, own words")
        self.page.locator(".helper-changes form .btn.ghost").first.click()
        self.click(".helper-changes li:nth-child(2) .link", 2, 1200)
        self.go("proof")
        self.see("proof, words that stay")
        self.click(".helper-left summary")
        while self.page.locator(".never .link").count():        # the next language needs these corrections again
            self.click(".never .link")

    def at_translate(self):
        self.go("proof", "Mistakes.docx")
        self.click(".helper-form .seg label", 1)
        self.see("translate, empty")
        self.page.locator(".helper-form select").select_option("Latvian")
        self.click(".helper-setup .btn.primary")
        self.done(ms=1500)
        self.see("translate, done")
        self.click(".helper-all .link", 2)
        self.see("translate, unknown words")

    def at_invoices(self):
        self.helper("invoices", "Invoice 1.docx", "Invoice 2.docx", "Invoice.xml", tabs=1)

    def at_bank(self):
        self.helper("bank", "Statement.csv", tabs=1)

    def at_paid(self):
        self.helper("paid", "Ledger.xlsx", "Statement.csv", tabs=1)

    def at_letters(self):
        self.helper("letters", "Letter.docx", "Customers.csv")

    def at_match(self):
        self.helper("match", "Ledger.xlsx", "Supplier.csv", tabs=4)

    def at_calc(self):
        self.helper("calc", "Salaries 2027-01.xlsx")
        self.click(".calc-more summary")
        self.click(".calc .book button", 1)
        self.see("calc, all fields and the rates")
        for calc in ("vat", "late", "currency", "own"):
            self.page.locator(".calc-which").select_option(calc)
            self.rest(1200)
            self.see(f"calc, {calc}")
        self.go("calc", "Sales.csv")
        self.done(ms=1000)
        self.see("calc, nothing fits")

    def at_pay(self):
        self.helper("pay", "Payments.xlsx")
        self.page.locator(".calc-side input").nth(0).fill("Harbour Ltd")
        self.page.locator(".calc-side input").nth(1).fill("LV44HABA0551000000001")
        self.key("Enter")
        self.rest(1200)
        self.see("pay, the file is ready")
        self.click(".calc-result .seg label", 1)
        self.see("pay, not in the file")
        self.go("pay", "Sales.csv")
        self.done(ms=1000)
        self.see("pay, nothing fits")

    def at_slips(self):
        self.helper("slips", "Salaries 2027-01.xlsx")
        self.click(".calc-more summary")
        self.see("slips, all fields")
        self.go("slips", "Sales.csv")
        self.done(ms=1000)
        self.see("slips, nothing fits")

    def at_balance(self):
        self.helper("balance", "Account card.xlsx")
        self.go("balance", "Ledger.xlsx", "Statement.csv")
        self.done(ms=1500)
        self.page.locator(".ledger-loose summary").click()
        self.see("balance, payments of nobody")

    def at_partners(self):
        self.helper("partners", "Partners.xlsx")
        self.click(".ledger-partners .btn.primary")
        self.page.wait_for_selector(".run-msg", state="detached", timeout=20_000)
        self.rest(900)
        self.see("partners, checked")
        self.click(".ledger-partners > .seg label", 1)
        self.see("partners, one kind")

    def at_next(self):
        self.helper("next", "Gada pārskats 2025.docx")

    def at_hide(self):
        self.helper("hide", "Contract.docx")
        self.click(".hide-row button, .helper-form button", 0, 800)
        self.see("hide, one kept")

    def at_back(self):
        self.go("hide", "Contract.docx")
        self.done(ms=1000)
        self.go("back")
        self.see("back, empty")
        self.click(".start-link")
        self.page.locator(".start-paste textarea").fill("[Person 1] signs. [Company 1] pays. [Person 9] is new.")
        self.click(".helper-setup .btn.primary")
        self.done(ms=800)
        self.see("back, done")
        self.go("back")
        self.click(".start-link")
        self.page.locator(".start-paste textarea").fill("Nothing here.")
        self.click(".helper-setup .btn.primary")
        self.page.wait_for_selector(".check-run .notice")
        self.see("a job that failed")

    def at_dates(self):
        self.helper("dates", "Contract.docx")

    def at_pages(self):
        self.helper("pages", "Report.pdf", "Contract.pdf")

    def at_receipts(self):
        self.helper("receipts", "Receipts.pdf", "Receipt.pdf", tabs=1)

    def at_accounts(self):
        self.helper("accounts", "Statement.csv", "Invoice 1.docx", "Invoice.xml", tabs=1)
        self.click(".helper-tabs label", 0, 500)
        self.click(".office-fixed summary")
        self.see("accounts, the other side")
        self.go("accounts", "Statement.csv", "Accounts.csv")
        self.done(ms=900)
        self.see("accounts, own list")

    def at_explain(self):
        self.helper("explain", "Gada pārskats 2025.docx")
        self.click(".office-part .link", 0)
        self.see("explain, own words")
        self.go("explain", "Sales.csv")
        self.done(ms=900)
        self.see("explain, any table")

    def at_contract(self):
        self.helper("contract", "Rent contract.docx")
        self.click(".helper-tabs label", 1)
        self.see("contract, everything")

    def at_form(self):
        self.helper("form", "Form.docx", "About us.docx")
        self.click(".helper-tabs label", 1)
        self.see("form, what is empty")

    def at_names(self):
        self.helper("names", "Invoice 1.docx", "Receipt.pdf", "Contract.docx", "Mail.eml")
        self.click(".office-names .seg label", 1, 900)
        self.see("names, folders")

    def at_mail(self):
        self.helper("mail", "Mail.eml")

    def at_word(self):
        self.helper("word", "Report.pdf")
        self.go("word", "Report.pdf", "Contract.pdf")
        self.done(ms=1500)
        self.see("word, two files")

    def at_digest(self):
        self.helper("digest", "Report.pdf")
        self.click(".helper-tabs label", 1)
        self.see("digest, everything found")
        self.go("digest", "Report.docx", "Contract.docx")
        self.done(ms=1500)
        self.see("digest, two files")

    def at_minutes(self):
        self.helper("minutes", "Meeting.txt")
        self.click(".paper-minutes .helper-left summary")
        self.see("minutes, the notes")

    def at_swap(self):
        self.go("swap", "Address 2025.docx", "Address.xlsx")
        self.done(ms=900)
        self.see("swap, nothing yet")
        self.page.locator(".paper-pair input").nth(0).fill("Jūras iela 1")
        self.page.locator(".paper-pair input").nth(1).fill("Brīvības iela 25")
        self.key("Tab")
        self.rest(900)
        self.click(".paper-swap .calc-box > .btn.ghost", 0, 900)
        self.page.locator(".paper-pair input").nth(2).fill("2025")
        self.page.locator(".paper-pair input").nth(3).fill("2026")
        self.key("Tab")
        self.rest(1200)
        self.see("swap, done")
        self.go("swap", "Report.docx")
        self.done(ms=900)
        self.page.locator(".paper-pair input").nth(0).fill("submarine")
        self.key("Tab")
        self.rest(900)
        self.see("swap, not found")

    def at_hours(self):
        self.go("hours")
        self.done(".hours", ms=600)
        self.see("hours, nobody yet")
        self.page.locator(".hours textarea").last.fill("Anna Miller\nPeter Smith\nAleksandrs Krastiņš-Vītoliņš")
        self.click(".hours .btn.ghost", -1, 900)
        for _ in range(60):                                     # always the same month, and one with public holidays
            if (now := self.state()["helper"]["month"]) == "2026-12":
                break
            self.click(".hours-month .icon-btn", int(now < "2026-12"), 500)
        self.page.locator(".hours-more textarea").first.fill("Anna on vacation 7.-11.12.\nPeter worked 10 hours on 15.12.\nSomething else")
        self.click(".hours-more .calc-box .btn", 1, 1200)
        self.see("hours, a month")
        self.go("hours", "Salaries 2027-01.xlsx")
        self.done(".hours", ms=900)
        self.see("hours, from a list")

    def at_join(self):
        self.go("join")
        self.see("join, to begin with")
        self.go("join", "Ledger.xlsx", "Supplier.csv")
        self.done(ms=900)
        self.see("join, done")
        self.click(".join-columns .icon-btn", 1)
        self.page.locator(".calc-side select").first.select_option(index=1)
        self.rest(1200)
        self.see("join, where a column comes from")

    def at_stamp(self):
        self.go("stamp", "Report.pdf")
        self.done(".stamp .check-page img", ms=900)
        self.see("stamp, a true copy")
        import samples
        (ink := next(iter(self.files.values())).parent / "signature.jpg").write_bytes(samples.signature())
        self.page.set_input_files(".stamp input[type=file]", str(ink))
        self.page.wait_for_selector(".stamp-ink")
        self.click(".stamp-head input", 2, 900)
        self.click(".stamp-head input", 3, 1200)
        self.see("stamp, everything at once")
        self.page.locator(".calc-which").select_option("own")
        self.rest(1200)
        self.see("stamp, own words")

    def at_find(self):
        self.go("find")
        self.see("find, to begin with")
        folder = next(iter(self.files.values())).parent
        (folder / "Old letter.doc").write_bytes(b"from another time")
        self.page.locator(".find-folder input").fill(str(folder))
        self.page.locator(".find-form > .field input").nth(1).fill("Harbour")
        self.page.locator(".find-form .ledger-tick input").uncheck()
        self.click(".helper-setup .btn.primary")
        self.done(".find", ms=900)
        self.click(".find-left summary")
        self.see("find, some files")
        self.page.locator(".find-bar input").fill("submarine")
        self.key("Enter")
        self.rest(900)
        self.see("find, nothing")

    def at_say(self):
        self.home()
        self.drop("Contract.docx")
        self.page.locator(".say input").first.fill("translate it")
        self.page.keyboard.press("Enter")
        self.page.wait_for_selector(".say .notice")
        self.see("say, not understood")
        self.page.locator(".say input").first.fill("hide the names, but leave the companies, then translate it into Latvian")
        self.page.keyboard.press("Enter")
        self.page.wait_for_selector(".say-plan li")
        self.see("say, the steps")
        self.click(".say-plan .btn.primary")
        self.page.wait_for_selector(".steps li:last-child[data-state=done]", timeout=90_000)
        self.done(ms=900)
        self.see("say, done")
        self.click(".steps li button", 0, 900)
        self.see("say, the first step again")

    def at_chat(self):
        """The chat beside a job that is no presentation"""
        self.go("bank", "Statement.csv")
        self.done(ms=900)
        if not self.page.locator(".chat textarea").is_visible():
            self.click(".chat-toggle")
        self.see("chat beside a statement")
        self.page.locator(".chat textarea").fill("How much was spent?")
        self.page.keyboard.press("Enter")
        self.page.wait_for_selector(".chat article .reply:not(.working)", timeout=60_000)
        self.see("chat, answered")

    def at_write(self):
        self.helper("write")
        self.click(".part .link", 1)
        self.see("write, own words")

    def at_bill(self):
        self.go("bill")
        self.done(".bill-grid", 900)
        self.see("bill, empty")
        fields = self.page.locator(".bill input:not([type=radio]):not([type=date])")
        words = {"IBAN": "LV80BANK0000435195001", "BIC": "BANKLV22"}
        for n in range(fields.count()):
            f = fields.nth(n)
            label = f.evaluate("(e) => (e.labels[0] || {}).innerText || e.getAttribute('aria-label') || ''")
            if not f.input_value():
                f.fill(next((v for k, v in words.items() if k in label), "12" if f.get_attribute("inputmode") else "40000000000" if n % 3 == 1 else "Some words"))
                self.page.keyboard.press("Tab")
                self.rest(150)
        self.rest(1500)
        self.see("bill, filled in")
        self.page.locator(".bill-rows select").last.select_option("0")
        self.rest(1200)
        self.see("bill, without VAT")

    def at_recent(self):
        self.home()
        self.see("home with last files")

    # ── blind clicks ─────────────────────────────────────────────────────────────────────────────
    def monkey(self, steps: int, seed: int = 1):
        """Clicks and types anywhere. Nothing may ever break the page, whatever the order."""
        r, start = random.Random(seed), [("excel", "Report.docx"), ("check", "Gada pārskats 2025.docx"), ("bill",), ("match", "Ledger.xlsx", "Supplier.csv"), ("hide", "Contract.docx"), ("dates", "Contract.docx"), ("pages", "Report.pdf", "Contract.pdf"),
                                         ("invoices", "Invoice 1.docx", "Invoice 2.docx"), ("bank", "Statement.csv"), ("paid", "Ledger.xlsx", "Statement.csv"), ("letters", "Letter.docx", "Customers.csv"), ("summarize", "Report.docx"), ("next", "Gada pārskats 2025.docx")]
        done = 0
        while done < steps:
            first = r.choice(start)
            self.home()                                         # out of a presentation, that one fills the whole screen
            self.page.set_viewport_size(dict(zip(("width", "height"), r.choice(self.sizes))))
            trail = [first[0]]
            talk(f"{self.lang}: {done} of {steps} blind clicks, {first[0]}")
            self.place = f"monkey {seed}: {first[0]}"
            try:
                self.go(*first)
                self.rest(2500)
            except Exception as e:                              # noqa: BLE001
                self.note(f"could not start | {str(e).splitlines()[0][:150]}")
                done += 20
                continue
            for _ in range(min(40, steps - done)):
                done += 1
                things = self.page.locator("button:visible:not([disabled]), summary:visible, select:visible:not([disabled]), input:visible:not([disabled]):not([type=file]), textarea:visible:not([disabled]), .strip img:visible")
                n = things.count()
                if not n:
                    self.note("nothing left to click")
                    break
                t = things.nth(r.randrange(n))
                try:
                    kind, text = t.evaluate("(e) => [e.tagName + (e.type ? ':' + e.type : ''), (e.innerText || e.getAttribute('aria-label') || e.placeholder || '').slice(0, 40)]")
                    if re.search(r"Klade|Choose file|Izvēlēties|Выбрать файл|Download|Lejupielādēt|Скачать", text):
                        continue                                # these leave the page
                    trail.append(f"{kind} {text}".strip())
                    self.place = f"monkey {seed}: " + " > ".join(trail[-6:])
                    if kind.startswith("SELECT"):
                        t.select_option(index=r.randrange(max(1, t.evaluate("(e) => e.options.length"))), timeout=1500)
                    elif re.search(r"TEXTAREA|:(text|search|url|number|date|password)", kind):
                        t.fill(r.choice(["2027-01-31"] if "date" in kind else ["7", "-3"] if "number" in kind else ["", "0", "12,5", "Pīrāgs & <b>co</b>", "x" * 300, "[Person 1]", "№ 7/2025"]), timeout=1500)
                        self.page.keyboard.press(r.choice(["Tab", "Enter", "Escape"]))
                    else:
                        t.click(timeout=1500, no_wait_after=True)
                    self.rest(r.choice([30, 120, 400]))
                    if r.random() < 0.1:
                        self.page.keyboard.press(r.choice(["Escape", "Control+z", "Control+y", "Control+k", "Tab", "ArrowDown"]))
                except Exception as e:                          # noqa: BLE001 - gone or covered in the meantime, another one then
                    if "Target crashed" in str(e) or "closed" in str(e):
                        raise
                if self.page.locator("#root > *").count() == 0:
                    self.note("the window went blank")
                    break
        return self


def free(port: int) -> int:
    """A port where nobody answers. A test that was stopped can leave its server behind, and that one knows things from before."""
    for p in range(port, port + 900, 9):
        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", p)):
                return p
    raise SystemExit("No free port for the test server.")


def server(port: int, mood="good", pause="0", home=None) -> subprocess.Popen:
    place = tempfile.mkdtemp(prefix="klade_walk_")
    atexit.register(shutil.rmtree, place, ignore_errors=True)
    env = {**os.environ, "KLADE_HOME": home or place, "TMP": place, "TEMP": place, "TMPDIR": place}
    p = subprocess.Popen([sys.executable, str(HERE / "stage.py"), str(port), mood, str(pause)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(150):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/settings", timeout=1)
            return p
        except OSError:
            time.sleep(0.2)
    p.kill()
    raise SystemExit("The test server did not start.")


def browser(play):
    for more in ({}, {"channel": "msedge"}, {"channel": "chrome"}):
        try:
            return play.chromium.launch(**more)
        except Exception:                                       # noqa: BLE001 - not installed, the next one
            continue
    raise SystemExit("No browser for the test. Run: python -m playwright install chromium")


def main(args: list):
    from playwright.sync_api import sync_playwright

    import samples
    monkey = int(args.pop(args.index("--monkey") + 1)) if "--monkey" in args else 0
    shots = Path(args.pop(args.index("--shots") + 1)) if "--shots" in args else None
    remember = "--remember" in args
    args = [a for a in args if not a.startswith("--")]
    langs, only = (args[0].split(",") if args else ["en", "lv", "ru"]), set(args[1].split(",")) if len(args) > 1 else set()
    folder = Path(tempfile.mkdtemp(prefix="klade_files_"))
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    files = samples.make(folder)
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))      # the servers go too
    port, bad = free(int(os.getenv("WALK_PORT", "8211"))), {}
    p, late = server(port), free(port + 1000)
    slow = server(late, pause="25")
    try:
        with sync_playwright() as play:
            b = browser(play)
            for lang in langs:
                page = b.new_page()
                w = Walk(page, f"http://127.0.0.1:{port}/", files, lang, shots=shots, slow=f"http://127.0.0.1:{late}/")
                w.kept = {} if remember else w.kept
                if only != {"none"} and only != {"hands"}:
                    w.walk(only)
                if only != {"none"}:
                    w.use(only - {"hands"})
                if monkey:
                    w.monkey(monkey, seed=len(lang) + ord(lang[0]) + int(os.getenv("SEED", "0")))
                print(f"\n=== {lang}: {len(w.visited)} places")
                for what, where in sorted(w.wrong.items(), key=lambda x: -len(x[1])):
                    print(f"{len(where):4} {what}\n       {where[0]}" + (f" ... {where[-1]}" if len(where) > 1 else ""))
                for t, where in w.untold.items():
                    print(f"   - not translated: {t[:150]!r}  ({where})")
                if remember and lang == "en":
                    kept = {**(json.loads(KEPT.read_text("utf-8")) if KEPT.is_file() and only else {}), **w.found}
                    KEPT.write_text("{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in sorted(kept.items())) + "\n}\n", "utf-8")
                bad.update(w.wrong)
                bad.update(w.untold)
                page.close()
            b.close()
    finally:
        p.kill()
        slow.kill()
    return bad


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1:]) else 0)
