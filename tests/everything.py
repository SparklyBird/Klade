"""The big test on your own computer: with the real model from Settings, the real Word, Excel and PowerPoint, and Edge. It takes about an
hour and needs nobody. Only invented files are used, and your own files and settings are not touched. Nothing is sent anywhere, only the
official rates are downloaded.

    test-everything.bat                                   all of it
    test-everything.bat --only model,office               some parts: rules, window, office, model, rates
    test-everything.bat --only model --steps contradictions,contract      some steps of the model, a few minutes

The report is test-report.zip. In it: report.txt, what the model wrote, and pictures of some pages."""
import argparse
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT), str(HERE)]
REAL_HOME = Path(os.getenv("KLADE_HOME") or next((Path.home() / n for n in (".klade", ".tldeck") if (Path.home() / n).is_dir()), Path.home() / ".klade"))
TEMP = Path(os.getenv("KLADE_TEST_TEMP") or ROOT / "test-temp")                                                      # on the drive of Klade, drive C: may be full
shutil.rmtree(TEMP, ignore_errors=True)
TEMP.mkdir(exist_ok=True)
os.environ.update({k: str(TEMP) for k in ("TMP", "TEMP", "TMPDIR")})
tempfile.tempdir = str(TEMP)
os.environ["KLADE_HOME"] = tempfile.mkdtemp(prefix="klade_all_")             # last files, settings and words of the user stay out of this
OUT = ROOT / "test-report"
if (REAL_HOME / "tessdata").is_dir():
    os.environ.setdefault("KLADE_TESSDATA", str(REAL_HOME / "tessdata"))      # with the language files scans are tested too
TRUTH = {"fee": "1 450.00", "end": "07.03.2027"}


class Report:
    """Written after every line, so a test that is stopped leaves a report too."""

    def __init__(self):
        shutil.rmtree(OUT, ignore_errors=True)
        (OUT / "pictures").mkdir(parents=True, exist_ok=True)
        self.lines, self.count, self.start = [], {"ok": 0, "LOOK": 0, "FAIL": 0}, time.time()

    def say(self, text=""):
        print(text, flush=True)
        self.lines.append(text)
        (OUT / "report.txt").write_text("\n".join([f"{self.count['ok']} fine, {self.count['LOOK']} to look at, {self.count['FAIL']} failed", "", *self.lines]), "utf-8")

    def add(self, state: str, name: str, more="", since=None):
        self.count[state] += 1
        self.say(f"  {state:<5} {name}" + (f"  ({time.time() - since:.0f} s)" if since else "") + (f"\n          {str(more)[:1500]}" if more not in ("", None) else ""))

    def expect(self, right, name: str, more="", since=None, soft=False):
        self.add("ok" if right else "LOOK" if soft else "FAIL", name, more if soft or not right else "", since)
        return right

    def part(self, name: str, what):
        self.say(f"\n{name}")
        try:
            what()
        except Exception:                                       # noqa: BLE001 - the other parts still run
            self.add("FAIL", f"{name} stopped", traceback.format_exc()[-1200:])


def watched(args: list, env: dict, shown) -> tuple:
    """(exit code, what it said) of a long test. shown(line): the text that is worth a line on the screen, or nothing."""
    p, out, last = subprocess.Popen([sys.executable, "-u", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env={**env, "PYTHONIOENCODING": "utf-8"}, cwd=ROOT), [], 0
    for line in p.stdout:
        text = shown(line)
        if not text or not line.startswith("... "):
            out.append(line)
        if text and time.time() - last > 2:
            print("\r  " + f"{time.strftime('%H:%M')} {text}"[:100].ljust(102), end="", flush=True)
            last = time.time()
    print("\r" + " " * 104 + "\r", end="", flush=True)
    return p.wait(), "".join(out)


# ── the rules ────────────────────────────────────────────────────────────────────────────────────
def rules(r: Report):
    """All tests of the project, with new random files."""
    since = time.time()
    env = {**os.environ, "KLADE_FIRST": str(int(since) % 100_000), "KLADE_SEEDS": "25", "KLADE_OFFICE": "0"}         # Office has its own part
    code, said = watched(["-m", "pytest", "-q", "--maxfail=40", "--ignore", str(HERE / "test_walk.py"), str(HERE)], env, lambda line: (m := re.search(r"\[ *(\d+%)\]", line)) and f"all tests: {m[1]}")
    tail = said.strip().splitlines()
    (OUT / "pytest.txt").write_text(said[-400_000:], "utf-8")
    r.expect(code == 0, f"All tests: {tail[-1] if tail else 'no answer'}", "\n          ".join(x for x in tail if x.startswith("FAILED"))[:3000], since)


# ── the window ───────────────────────────────────────────────────────────────────────────────────
def window(r: Report):
    """Every page in three languages, all themes and five sizes, then blind clicks."""
    try:
        import playwright                                       # noqa: F401
    except ImportError:
        return r.add("LOOK", "The window was not tested", "pip install playwright did not work")
    now = {}

    def one(i, args):
        def shown(line):
            if line.startswith("... "):
                now[i] = line[4:].strip()[:32]
                return " | ".join(now.values())
            return ""
        since = time.time()
        code, said = watched([str(HERE / "walk.py"), *args], {**os.environ, "WALK_TALK": "1", "WALK_PORT": str(8211 + i)}, shown)
        now.pop(i, None)
        return code, said, since, time.time()
    todo = (("every page in English", ["en"]), ("every page in Latvian", ["lv"]), ("every page in Russian", ["ru"]), ("400 blind clicks", ["en", "none", "--monkey", "400"]), ("200 blind clicks in Latvian", ["lv", "none", "--monkey", "200"]))
    with ThreadPoolExecutor(max(1, min(3, (os.cpu_count() or 2) // 4))) as pool:                # side by side, that saves half an hour
        for (name, _), done in [(x, pool.submit(one, i, x[1])) for i, x in enumerate(todo)]:
            code, said, since, end = done.result()
            r.expect(code == 0, f"{name}, {round((end - since) / 60)} minutes", said.strip()[-4000:])


# ── through the door of the window, with any model ───────────────────────────────────────────────
class Desk:
    def __init__(self, files: dict):
        from fastapi.testclient import TestClient

        from app.server import app
        self.files = files
        self.client = TestClient(app, base_url="http://127.0.0.1", headers={"X-Klade": "1"})
        self.client.__enter__()

    def wait(self, job_id: str, limit=1800) -> dict:
        end = time.time() + limit
        while time.time() < end:
            s = self.client.get(f"/api/jobs/{job_id}").json()
            busy = any(((s.get(k) or {}).get("helping") or {}).get("status") == "working" for k in ("helper", "audit"))
            if s["status"] not in ("queued", "running") and not s.get("chatting") and not busy and s.get("preview") != "working":
                return s
            time.sleep(0.1)
        raise TimeoutError(f"not finished after {limit} seconds")

    def run(self, mode: str, *names, text=None, output="auto", sheet=None, **helper) -> dict:
        parts = [("source" if i == 0 else "others", (n, self.files[n].read_bytes())) for i, n in enumerate(names)]
        data = {"options": json.dumps({"mode": mode, "output": output, "sheet": sheet or {}, "helper": helper})}
        if text is not None:
            data["text"] = text
        r = self.client.post("/api/jobs", data=data, files=parts or None)
        if r.status_code != 200:
            raise RuntimeError(r.text[:400])
        s = self.wait(r.json()["id"])
        if s["status"] != "done":
            raise RuntimeError(s["error"])
        return s

    def act(self, s: dict, **body) -> dict:
        r = self.client.post(f"/api/jobs/{s['id']}/helper", json=body)
        if r.status_code != 200:
            raise RuntimeError(r.text[:400])
        return self.wait(s["id"])

    def closer(self, s: dict, window="en") -> dict:
        """The model reads the text of a checked file"""
        r = self.client.post(f"/api/jobs/{s['id']}/closer", json={"window": window})
        if r.status_code != 200:
            raise RuntimeError(r.text[:400])
        s = self.wait(s["id"])
        if s["audit"]["helping"]["status"] != "done":
            raise RuntimeError(s["audit"]["helping"]["error"])
        return s

    def chat(self, s: dict, text: str, slide=None) -> tuple:
        r = self.client.post(f"/api/jobs/{s['id']}/chat", json={"text": text, "slide": slide, "part": "", "files": []})
        if r.status_code != 200:
            raise RuntimeError(r.text[:400])
        s = self.wait(s["id"])
        return s, s["chat"][-1]

    def steps(self, text: str, *names) -> list:
        """The jobs of a wish: [(job, language)]"""
        r = self.client.post("/api/plan", json={"text": text, "files": [{"name": n, "kind": ""} for n in names]})
        if r.status_code != 200:
            raise RuntimeError(r.text[:400])
        return [(x["job"], x["language"]) for x in r.json()["steps"]]

    def save(self, s: dict, folder: Path, kind="") -> Path:
        name = s["result"]["filename"] if not kind else s["helper"]["extra"][kind]
        out = folder / f"{len(list(folder.iterdir())):02d} {name}"
        out.write_bytes(self.client.get(f"/api/jobs/{s['id']}/download", params={"format": kind}).content)
        return out


# ── Office ───────────────────────────────────────────────────────────────────────────────────────
WORD = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject Word.Application
try {
  $app.DisplayAlerts = 0
  $doc = $app.Documents.Open($env:T_FILE, $false, $true, $false, '', '', $false, '', '', 0, 65001, $false, $false)
  try { Write-Output ('pages ' + $doc.ComputeStatistics(2) + ', changes ' + $doc.Revisions.Count + ', comments ' + $doc.Comments.Count); $doc.SaveAs([ref]$env:T_OUT, [ref]17) }
  finally { $doc.Close($false) }
} finally { if ($app.Documents.Count -eq 0) { $app.Quit() } }
"""
EXCEL = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject Excel.Application
try {
  $app.DisplayAlerts = $false
  $app.AutomationSecurity = 3
  $book = $app.Workbooks.Open($env:T_FILE, 0, $true)
  try {
    $app.CalculateFullRebuild()
    foreach ($sheet in $book.Worksheets) {
      $cells = $null
      try { $cells = $sheet.UsedRange.SpecialCells(-4123) } catch { }
      if ($cells) { foreach ($c in $cells) { Write-Output ('cell' + "`t" + $sheet.Name + "`t" + $c.Address($false, $false) + "`t" + [string]::Format([Globalization.CultureInfo]::InvariantCulture, '{0}', $c.Value2)) } }
    }
    $book.ExportAsFixedFormat(0, $env:T_OUT)
  }
  finally { $book.Close($false) }
} finally { if ($app.Workbooks.Count -eq 0) { $app.Quit() } }
"""
POWERPOINT = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject PowerPoint.Application
try {
  $deck = $app.Presentations.Open($env:T_FILE, -1, 0, 0)
  try { Write-Output ('slides ' + $deck.Slides.Count); $deck.SaveAs($env:T_OUT, 32) }
  finally { $deck.Close() }
} finally { if ($app.Presentations.Count -eq 0) { $app.Quit() } }
"""


def open_in_office(file: Path, out: Path) -> str:
    """Opens a file in the program it is for, without a repair, and lets that print it. Raises when the program refuses."""
    script = {".docx": WORD, ".xlsx": EXCEL, ".pptx": POWERPOINT}[file.suffix]
    got = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script], capture_output=True, text=True, encoding="utf-8", errors="replace",
                         env={**os.environ, "T_FILE": str(file), "T_OUT": str(out)}, timeout=240, creationflags=0x08000000)
    if got.returncode or not out.is_file():
        raise RuntimeError((got.stderr or got.stdout or "no answer").strip()[:600])
    return got.stdout.strip()


def pictures(pdf: Path, name: str, most=3):
    """Small pictures of the first pages, to be looked at later."""
    from app import pdf as pdfs
    with pdfs.open(pdf) as doc:
        for i, page in enumerate(doc):
            if i >= most:
                break
            page.draw(dpi=64).save(OUT / "pictures" / f"{re.sub(r'[^A-Za-z0-9-]+', ' ', name).strip()} {i + 1}.jpg", quality=70)


def office(r: Report, desk: Desk, folder: Path):
    """What Klade makes, opened by the programs it is made for."""
    if sys.platform != "win32":
        return r.add("LOOK", "Office was not tested", "It is only on Windows")
    import openpyxl

    made = []
    S = "Gada pārskats 2025.docx"
    jobs_ = [("slides", lambda: desk.run("summarize", "Report.docx"), [""]), ("slides of the annual report", lambda: desk.run("summarize", S), [""]), ("Excel", lambda: desk.run("convert", S, output="xlsx", sheet={"look": "word"}), [""]),
             ("Excel, a sheet for each table", lambda: desk.run("convert", S, output="xlsx", sheet={"look": "ocean", "layout": "tables"}), [""]), ("mixed things as Excel", lambda: desk.run("convert", "Mixed.docx", output="xlsx", sheet={"look": "word"}), [""]),
             ("check with comments", lambda: desk.run("check", S), [""]), ("comparison", lambda: desk.run("compare", "Report draft.docx", "Report.docx"), [""]), ("corrections", lambda: desk.run("proof", "Mistakes.docx", task="proof"), ["", "clean"]),
             ("translation", lambda: desk.run("proof", "Report.docx", task="translate", language="Latvian"), [""]), ("hidden names", lambda: desk.run("hide", "Contract.docx"), [""]), ("next year", lambda: desk.run("next", S), [""]),
             ("letters", lambda: desk.run("letters", "Letter.docx", "Customers.csv"), [""]), ("invoice table", lambda: desk.run("invoices", "Invoice 1.docx", "Invoice 2.docx", "Invoice.xml"), [""]), ("bank", lambda: desk.run("bank", "Statement.csv"), [""]),
             ("paid", lambda: desk.run("paid", "Ledger.xlsx", "Statement.csv"), [""]), ("two lists", lambda: desk.run("match", "Ledger.xlsx", "Supplier.csv"), [""]), ("salaries", lambda: desk.run("calc", "Salaries 2027-01.xlsx"), [""]), ("payslips", lambda: desk.run("slips", "Salaries 2027-01.xlsx"), ["word", "xlsx"]), ("statements", lambda: desk.run("balance", "Account card.xlsx"), ["word", "xlsx"]), ("partners", lambda: desk.run("partners", "Partners.xlsx"), [""]), ("dates", lambda: desk.run("dates", "Contract.docx"), []),
             ("receipts", lambda: desk.run("receipts", "Receipts.pdf", "Receipt.pdf"), [""]), ("accounts", lambda: desk.run("accounts", "Statement.csv", "Invoice 1.docx"), [""]), ("explained numbers", lambda: desk.run("explain", S), ["", "xlsx"]),
             ("a contract in plain words", lambda: desk.run("contract", "Rent contract.docx"), [""]), ("a form", lambda: desk.run("form", "Form.docx", "About us.docx"), [""]), ("a new file", lambda: desk.run("write", request="Apple pie", output="docx"), [""]),
             ("a PDF as Word", lambda: desk.run("word", "Report.pdf"), [""]), *([("a scan as Word", lambda: desk.run("word", "Receipt.jpg"), [""])] if os.getenv("KLADE_TESSDATA") else []), ("a summary", lambda: desk.run("digest", "Report.docx"), [""]), ("minutes", lambda: desk.run("minutes", "Meeting.txt"), [""]),
             ("the same change in Word", lambda: desk.run("swap", "Address 2025.docx", request="Jūras iela 1 -> Brīvības iela 25; 2025 -> 2026"), [""]), ("the same change in Excel", lambda: desk.run("swap", "Address.xlsx", request="Jūras iela 1 -> Brīvības iela 25; Gads -> Year"), ["", "xlsx"]), ("the same change in slides", lambda: desk.run("swap", "Deck.pptx", request="Harbour -> Marina"), [""]),
             ("joined tables", lambda: desk.act(desk.run("join", "Ledger.xlsx", "Supplier.csv"), do="by", column=0), [""]), ("a timesheet", lambda: desk.run("hours", "Salaries 2027-01.xlsx", request="Anna on vacation 12.-16.01."), [""]), ("a stamped Word file", lambda: desk.run("stamp", "Contract.docx"), [""])]
    for name, make, kinds in jobs_:
        try:
            s = make()
            made += [(f"{name} {k}".strip(), desk.save(s, folder, k)) for k in kinds]
        except Exception as e:                                  # noqa: BLE001
            r.add("FAIL", f"{name} was not made", e)
    try:
        s = desk.run("bill")
        for who, party in (("seller", dict(name="SIA “Ziemeļu Krasts”", reg="40000000000", vat="LV40000000000", street="Jūras iela 1", iban="LV80BANK0000435195001")), ("buyer", dict(name="AS “Dienvidu Osta”", reg="50000000002", street="Ostas iela 15"))):
            for field, text in party.items():
                s = desk.act(s, do=who, field=field, text=text)
        for n, (item, price) in enumerate((("Laivu noma", "1234,56"), ("Remonts", "38"))):
            s = desk.act(s, do="add") if n else s
            s = desk.act(desk.act(s, do="row", n=n, field="name", text=item), do="row", n=n, field="price", text=price)
        made.append(("invoice", desk.save(s, folder, "word")))
        r.expect("xml" in s["helper"]["extra"], "invoice with XML")
    except Exception as e:                                      # noqa: BLE001
        r.add("FAIL", "invoice was not made", e)
    for name, file in made:
        since, pdf = time.time(), folder / f"{file.stem}-office.pdf"
        if file.suffix not in (".docx", ".xlsx", ".pptx"):
            continue
        try:
            said = open_in_office(file, pdf)
        except Exception as e:                                  # noqa: BLE001
            r.add("FAIL", f"{name}: Office does not open {file.name}", e)
            shutil.copy(file, OUT)
            continue
        pictures(pdf, name)
        if file.suffix == ".xlsx":
            kept, wrong, n = openpyxl.load_workbook(file, data_only=True), [], 0
            for row in said.splitlines():
                if row.startswith("cell\t"):
                    _, sheet, at, value = (row.split("\t") + [""] * 4)[:4]
                    n, own = n + 1, kept[sheet][at].value
                    if not isinstance(own, (int, float)) or not re.fullmatch(r"-?[\d.]+(E-?\d+)?", value) or abs(float(value) - own) > 0.006:
                        wrong.append(f"{sheet}!{at}: Klade {own}, Excel {value}")
            r.expect(not wrong, f"{name}: opens in Excel, {n} formulas give the same", "; ".join(wrong[:12]), since)
        else:
            r.add("ok", f"{name}: opens in {'Word' if file.suffix == '.docx' else 'PowerPoint'}, {said}", since=since)
    since = time.time()                                         # and the other way: Office prints the original
    for name in ("Report.docx", "Ledger.xlsx", "Deck.pptx"):
        s = desk.run("convert", name, output="pdf")
        r.expect(s["result"]["size"] > 3000 and not any("LibreOffice" in w for w in s["warnings"]), f"{name} as PDF, same as the original", s["warnings"], since)


# ── the model ────────────────────────────────────────────────────────────────────────────────────
def real_model() -> tuple:
    """(the local model of the user, all of the settings), or (None, {})"""
    from app.models import ProviderConfig
    try:
        kept = json.loads((REAL_HOME / "settings.json").read_text("utf-8"))
    except (OSError, ValueError):
        kept = {}
    if kept.get("mode") != "local" or not str(kept.get("modelPath", "")).strip():
        return None, {}
    return ProviderConfig(mode="local", model_path=kept["modelPath"], writer_path=kept.get("writerPath") or "", n_ctx=kept.get("nCtx") or 8192, n_gpu_layers=kept.get("nGpuLayers", -1)), kept


def model(r: Report, desk: Desk, folder: Path, steps: set = frozenset()):
    """What the real model makes of files whose right answers are known."""
    from app import jobs, server, spelling
    from app.llm import build_llm, local

    cfg, _ = real_model()
    if cfg is None:
        return r.add("LOOK", "The model was not tested", "Choose a local model in Settings first.")
    some = [(what, path, server.check_model(path, cfg.n_ctx)["message"]) for what, path in (("Model for Latvian texts", cfg.writer_path), ("Model", cfg.model_path)) if path]
    for what, path, note in some:                               # looked at before the memory is full
        since = time.time()
        build_llm(cfg.model_copy(update={"model_path": path}))
        r.say(f"  {what}: {Path(path).name}, loaded in {time.time() - since:.0f} s. {note}")
    said = open(OUT / "model.txt", "w", encoding="utf-8")

    clock = [time.time()]

    def loaded(c):                                              # a new one for each job like in the app, the file is loaded once
        llm = build_llm(c)

        def heard(request, reply):
            took, clock[0] = time.time() - clock[0], time.time()
            said.write(f"=== ASKED ===\n{request[-6000:]}\n=== SAID, {took:.0f} s after the one before ===\n{reply}\n\n")
            said.flush()
        llm.on_reply = heard
        return llm

    def fetched(path, *more):                                   # when two models take turns
        t = time.time()
        got = load(path, *more)
        said.write(f"=== LOADED {Path(path).name} in {time.time() - t:.0f} s ===\n\n")
        return got

    load, local._load = local._load, fetched

    jobs.build_llm = loaded
    server._provider = lambda: cfg

    def words_of(text):
        lang = spelling.language(text)
        return spelling.unknown(text, lang) if lang else []

    def step(name, do):
        said.write(f"\n########## {name} ##########\n")
        t = clock[0] = time.time()
        try:
            do(t)
        except Exception as e:                                  # noqa: BLE001
            r.add("FAIL", name, f"{type(e).__name__}: {e}", t)

    def slides(t):
        s = desk.run("summarize", "Report.docx")
        r.expect(s["slides"] >= 3 or s["stats"].get("slides", 0) >= 3, "slides from a short report", {"stats": s["stats"], "titles": [w["title"] for w in s["words"]], "warnings": s["warnings"]}, t, soft=True)
        n = len(s["words"])
        for text, right in (("Make all titles dark red", lambda a, b, e: bool(b["look"]["formats"])), ("Delete slide 3", lambda a, b, e: len(b["words"]) == len(a["words"]) - 1), ("Move slide 2 to the end", lambda a, b, e: b["words"][-1]["title"] == a["words"][1]["title"]),
                            ("Shorten the text on slide 2", lambda a, b, e: sum(map(len, b["words"][1]["lines"])) <= sum(map(len, a["words"][1]["lines"]))), ("Add a slide about the new pier", lambda a, b, e: len(b["words"]) == len(a["words"]) + 1), ("How many boats were there in 2025?", lambda a, b, e: "240" in e["answer"])):
            t, before = time.time(), s
            s, entry = desk.chat(s, text)
            r.expect(entry["status"] == "done" and right(before, s, entry), f"chat: {text}", {"done": entry["done"], "failed": entry["failed"], "answer": entry.get("answer"), "error": entry.get("error")}, t, soft=True)
        desk.save(s, folder)
        assert n

    def annual(t):
        s = desk.run("summarize", "Gada pārskats 2025.docx")
        titles = [w["title"] for w in s["words"]]
        r.expect(len(titles) > 4 and sum(any(c in "āčēģīķļņšūž" for c in x.lower()) for x in titles) >= 2, "slides from a Latvian annual report", {"titles": titles, "stats": s["stats"], "warnings": s["warnings"]}, t, soft=True)
        n, gone = s["stats"].get("statements_extracted", 0), s["stats"].get("statements_removed", 0)
        r.expect(gone * 3 <= n, "most of its statements stand in the report", {"extracted": n, "removed": gone, "which": s.get("removed")}, soft=True)
        r.expect(not (odd := words_of("\n".join(titles))), "titles with real words", odd, soft=True)

    def ask(t):
        s = desk.run("ask", "Contract.docx")
        for q, want in (("What is the monthly fee?", "450"), ("When does the contract end?", "2027"), ("Who signed it?", "Miller"), ("Kad beidzas līgums?", "2027"), ("What is the name of the dog?", "")):
            t = time.time()
            s = desk.act(s, do="ask", text=q)
            a = s["helper"]["talk"][-1]
            r.expect((want in a["answer"]) if want else not a["places"], f"question: {q}", {k: a.get(k) for k in ("answer", "found")} | {"places": len(a["places"])}, t, soft=True)

    def invoices_(t):
        rows = desk.run("invoices", "Invoice 1.docx", "Invoice 2.docx", "Invoice.xml")["helper"]["rows"]
        r.expect([x["total"] for x in rows] == [242.0, 121.0, 121.0] and [x["number"] for x in rows] == ["HT-77", "HT-78", "SAIL-7"], "invoices", rows, t, soft=True)

    def bank_(t):
        h = desk.run("bank", "Statement.csv")["helper"]
        r.expect(h["count"] == 3, "bank statement", {k: h[k] for k in ("count", "open") if k in h}, t, soft=True)

    def proof(t):
        s = desk.run("proof", "Mistakes.docx", task="proof")
        text = " ".join(x["new"] for x in s["helper"]["items"] if not x["off"])
        missed = [w for w in ("every", "year", "receive", "The pier") if w not in text]
        r.expect(not missed, "corrections in English", {"missed": missed, "items": [(x["old"][:120], x["new"][:120], [c["why"] for c in x["changes"]]) for x in s["helper"]["items"]]}, t, soft=True)
        t, right = time.time(), "Uzņēmums 2025. gadā turpināja iznomāt laivas. Ilgtermiņa ieguldījumi ir uzskaitīti iegādes vērtībā, atskaitot nolietojumu.\n\nPašu kapitāls gada beigās bija 75 960 eiro. Pārskatu paraksta valdes loceklis."
        s = desk.run("proof", text=right, task="proof")
        used = [(x["old"][:120], x["new"][:120]) for x in s["helper"]["items"] if not x["off"]]
        r.expect(not used, "a right Latvian text stays as it is", used, t, soft=True)
        t = time.time()
        s = desk.run("proof", text="Uznemums maksā nodokļus laikā un sagatavo parskatu.\n\nLaivas tiek iznomatas vasarā.", task="proof")
        new = " ".join(x["new"] for x in s["helper"]["items"])
        r.expect(all(w in new for w in ("Uzņēmums", "pārskatu", "iznomātas")), "corrections in Latvian", new, t, soft=True)

    def translate(t):
        s = desk.run("proof", "Report.docx", task="translate", language="Latvian")
        h = s["helper"]
        odd = [w for x in h["items"] for w in x["odd"]]
        r.expect(h["used"] >= 6 and len(h["left"]) <= 1 and len(odd) <= 1, "translation into Latvian", {"used": h["used"], "left": h["left"], "not in the dictionary": odd, "some": [x["new"][:160] for x in h["items"][:5]]}, t, soft=True)
        desk.save(s, folder)

    def write(t):
        for request, output, names in (("How to make an apple pie with cinnamon, for 8 people", "docx", []), ("Ābolkūka ar kanēli, recepte 8 cilvēkiem", "pdf", []), ("Letter to the tenant: how much and until when", "docx", ["Contract.docx"])):
            t = time.time()
            s = desk.run("write", *names, request=request, output=output)
            strange = [x for x in s["helper"].get("strange", []) if x]
            blocks, odd = s["helper"]["blocks"], [w for x in s["helper"]["odd"] for w in x]
            short = min(map(len, (b["rows"] for b in blocks if b["kind"] == "table")), default=2) < 2 or sum(len(b.get("items", [])) + len(b.get("rows", [])) for b in blocks) < 5 and not names
            wrong = request.startswith("Ā") and spelling.language(" ".join(re.findall(r"[^\W\d_]{3,}", json.dumps(blocks, ensure_ascii=False)))) != "lv"
            r.expect(len(blocks) >= 3 and not strange and len(odd) <= 1 and not short and not wrong, f"new file: {request}", {"blocks": len(blocks), "not in the file": strange, "not in the dictionary": odd, "start": str(blocks[:3])[:500]}, t, soft=True)
            desk.save(s, folder)

    def concerns(t):
        for request, tongue in (("What are the main concerns?", "en"), ("Kādi ir galvenie riski un kāpēc?", "lv")):
            t = time.time()
            s = desk.run("write", "Gada pārskats 2025.docx", request=request, output="docx", task="long")
            h = s["helper"]
            heads, whole = [b["text"] for b in h["blocks"] if b["kind"] == "heading"], " ".join(re.findall(r"[^\W\d_]{3,}", json.dumps(h["blocks"], ensure_ascii=False)))
            r.expect(len(heads) == len(set(heads)) >= 2 and spelling.language(whole) == tongue and not any(h["turned"] or []) and not any(h["strange"]), f"a detailed answer from a report: {request}", {"headings": heads, "not in the file": h["strange"], "turned around": h["turned"], "text": [b.get("text") or b.get("items") or b.get("rows") for b in h["blocks"]]}, t, soft=True)
            desk.save(s, folder)

    def hide_(t):
        s = desk.run("hide", "Contract.docx")
        found = [o["text"] for o in s["helper"]["items"]]
        r.expect(all(any(w in f for f in found) for w in ("Anna Miller", "Blue Boat", "40009999991", "anna@", "20000001")), "private data", found, t, soft=True)

    def dates_(t):
        h = desk.run("dates", "Contract.docx")["helper"]
        text = json.dumps(h, ensure_ascii=False)
        r.expect("2027-03-07" in text or "07.03.2027" in text, "dates of a contract", text[:700], t, soft=True)

    def looks(t):
        s = desk.run("convert", "Gada pārskats 2025.docx", output="xlsx", sheet={"look": "word"})
        for text in ("Make it dark green", "Mark amounts above 1000 in red", "Lines around every cell", "Font Arial 10"):
            t = time.time()
            s, entry = desk.chat(s, text)
            r.expect(entry["status"] == "done" and entry["done"], f"chat about a workbook: {text}", {"done": entry["done"], "failed": entry["failed"], "error": entry.get("error")}, t, soft=True)

    def adds(t):
        s = desk.run("convert", "Door sensor.pdf", output="xlsx", sheet={"look": "word"})
        names = lambda s: [x["name"] for x in desk.client.get(f"/api/jobs/{s['id']}/sheets").json()]
        r.expect(names(s)[-3:] == ["Parts", "IC pins", "Pin list"], "a circuit diagram as workbook", names(s), t)
        for text, right in (("make a chart for each ic with its pin connections", lambda s, e: "shows this already" in str(e["done"])), ("add the pins of the connectors J1 and J2", lambda s, e: "J1" in str(e["done"]))):
            t = time.time()
            s, e = desk.chat(s, text)
            r.expect(right(s, e), f"chat about a circuit diagram: {text}", {k: e.get(k) for k in ("done", "failed", "error")}, t, soft=True)
        desk.save(s, folder)
        s = desk.run("convert", "Gada pārskats 2025.docx", output="xlsx", sheet={"look": "word"})
        for text, more in (("make a chart of turnover and gross profit for both years", 1), ("uztaisi sektoru diagrammu ar apgrozījumu pa valstīm", 0), ("a table of all people and what they do", 1)):
            t, before = time.time(), names(s)
            s, e = desk.chat(s, text)
            r.expect(e["done"] and len(names(s)) == len(before) + more, f"chat about a workbook: {text}", {**{k: e.get(k) for k in ("done", "failed", "error")}, "sheets": names(s)[len(before):]}, t, soft=True)
        desk.save(s, folder)

    def clashes(t):
        import circuits
        import planted
        for lang, name in (("en", "Contradictions.docx"), ("lv", "Pretrunas.docx"), ("ru", "Противоречия.docx")):
            t = time.time()
            desk.files[name] = planted.write(TEMP / name, lang)
            s = desk.closer(desk.run("check", name), lang)
            hints = [f for f in s["audit"]["findings"] if f["level"] == "maybe"]
            found, other = planted.judged(lang, [(f["quote"], f["pair"]["quote"]) for f in hints])
            r.expect(len(found) >= 5 and len(other) <= 1, f"sentences that contradict each other ({lang}): {len(found)} of {len(planted.REPORTS[lang][4])}, and {len(other)} that do not", {"found": found, "missed": [p for p in planted.REPORTS[lang][4] if p not in found], "wrong": other, "why": [f["why"] for f in hints]}, t, soft=True)
        t = time.time()
        desk.files["Lamp.pdf"] = circuits.remote(TEMP / "Lamp.pdf")
        s = desk.closer(desk.run("check", "Lamp.pdf"))
        hints = [(f["quote"], f["pair"]["quote"], f["why"]) for f in s["audit"]["findings"] if f["level"] == "maybe"]
        r.expect(any("display" in a for a, *_ in hints) and len(hints) < 3, "notes of a circuit diagram that do not fit", hints, t, soft=True)
        t = time.time()
        desk.files["Lamp right.pdf"] = circuits.remote(TEMP / "Lamp right.pdf", circuits.RIGHT_NOTES)
        s = desk.closer(desk.run("check", "Lamp right.pdf"))
        hints = [(f["quote"], f["pair"]["quote"], f["why"]) for f in s["audit"]["findings"] if f["level"] == "maybe"]
        r.expect(not hints, "notes of a circuit diagram that do fit", hints, t, soft=True)

    def receipts_(t):
        h = desk.run("receipts", *(["Receipt.jpg"] if os.getenv("KLADE_TESSDATA") else []), "Receipts.pdf", "Receipt.pdf")["helper"]
        rows = [(x["date"], x["total"], x["category"]) for x in h["rows"]]
        want = [("2025-03-14", 15.02, "food"), ("2025-03-15", 66.72, "transport"), ("2025-03-17", 25.5, "eating")]
        r.expect([x[:2] for x in rows[-3:]] == [x[:2] for x in want] and rows[0][1] == 15.02, "receipts", rows, t, soft=True)
        r.expect(all(x[2] not in ("", "other") for x in rows), "categories of receipts", [(x["shop"], x["category"]) for x in h["rows"]], soft=True)

    def accounts_(t):
        h = desk.run("accounts", "Statement.csv", "Invoice 1.docx", "Invoice.xml")["helper"]
        r.expect(all(x["account"] for x in h["rows"]), "accounts for all rows", [(x["party"], x["what"][:60], x["account"], dict(map(tuple, h["accounts"])).get(x["account"])) for x in h["rows"]], t, soft=True)

    def explain_(t):
        s = desk.run("explain", "Gada pārskats 2025.docx")
        h = s["helper"]
        r.expect(len(h["parts"]) >= 5 and h["why"]["text"] and not s["warnings"], "why the numbers changed", {"why": h["why"]["text"], "warnings": s["warnings"], "parts": [(x["title"], x["by"], x["text"][:300]) for x in h["parts"]]}, t, soft=True)
        r.expect(not (odd := words_of(h["why"]["text"])), "reasons with real words", odd, soft=True)
        t, n = time.time(), next(x["n"] for x in h["parts"] if x["by"] not in ("gap",))
        s = desk.act(s, do="flow", n=n)
        part = next(x for x in s["helper"]["parts"] if x["n"] == n)
        r.expect(part["by"] == "ai", "a part of the management report in better words", part["text"][:600], t, soft=True)
        desk.save(s, folder)

    def contract_(t):
        h = desk.run("contract", "Rent contract.docx")["helper"]
        some = [(x["topic"], x["plain"], x["whys"]) for x in h["rows"]]
        r.expect(len(some) >= 4 and all(x[1] for x in some) and any(x[2] for x in some), "a contract in plain words", some, t, soft=True)

    def form_(t):
        s = desk.run("form", "Form.docx", "About us.docx", request="Amount we ask for: 5000 EUR")
        got = {x["label"]: x["value"] for x in s["helper"]["fields"]}
        r.expect(all(any(w in v for v in got.values()) for w in ("Blue Boat", "40009999991", "anna@blueboat.example", "Ostas iela 5", "20000001")), "a form filled in", got, t, soft=True)
        r.expect(not any("signature" in k.lower() and v for k, v in got.items()), "nobody is signed for", got)
        desk.save(s, folder)

    def names_(t):
        rows = desk.run("names", "Invoice 1.docx", "Receipt.pdf", "Contract.docx", "Mail.eml")["helper"]["rows"]
        got = [x["name"] for x in rows]
        r.expect(got[0].startswith("2025-10-01") and "Harbour Tools" in got[0] and "242" in got[0] and got[1].startswith("2025-03-17") and all(a != b for a, b in zip(got, [x["old"] for x in rows])), "names for files", got, t, soft=True)

    def mail_(t):
        s = desk.run("mail", "Mail.eml", request="yes, but only after Wednesday")
        h = s["helper"]
        r.expect(h["points"] and h["asks"] and "ednesday" in h["text"] and not h["strange"], "an e-mail and its answer", {k: h[k] for k in ("points", "asks", "text", "gaps", "strange")}, t, soft=True)
        t = time.time()
        s = desk.act(s, do="reply", text="say it in one sentence", kind="short")
        r.expect(len(s["helper"]["text"]) < len(h["text"]) + 40, "a shorter answer", s["helper"]["text"], t, soft=True)

    def summary_(t):
        for name, lang, want in (("Rent contract.docx", "", ("450", "31.12.2027")), ("Gada pārskats 2025.docx", "Latvian", ())):
            t = time.time()
            s = desk.run("digest", name, language=lang)
            h = s["helper"]
            text = " ".join([h["short"], *(x["text"] for x in h["rows"] if x["on"])])
            r.expect(h["used"] >= 4 and len(h["short"].split()) > 10 and all(w in text for w in want) and not h["other"] and not re.search(r"(?<![\d.])20\d\d\.$", h["short"]), f"a summary of {name}", {"short": h["short"], "points": [(x["rank"], x["text"]) for x in h["rows"]]}, t, soft=True)
            desk.save(s, folder)

    def minutes_(t):
        s = desk.run("minutes", "Meeting.txt")
        h = s["helper"]
        who = {x["who"].split()[0] if x["who"] else "" for x in h["tasks"]}
        r.expect((h["date"], h["chair"], h["absent"]) == ("2026-01-12", "Anna Miller", "Tom Green") and len(h["topics"]) == 2 and any("2,400" in x["text"] for x in h["decisions"]) and len(h["tasks"]) == 3 and who == {"Peter", "Laura", "Anna"} and {x["day"] for x in h["tasks"]} == {"2026-01-20", "2026-01-31", ""},
                 "the minutes of a meeting", {k: h[k] for k in ("title", "date", "time", "place", "chair", "secretary", "people", "absent", "topics", "decisions", "tasks", "next")}, t, soft=True)
        desk.save(s, folder)
        notes = "sapulce 14.01., klāt Anna un Pēteris, Ilze slima\njumts tek, meistars grib 850 EUR. nolēmām ka labojam\npēteris zvana meistaram līdz piektdienai\nanna sagatavo rēķinus biedriem - 31.01.\nvasaras svētki??? nākamreiz"
        t = time.time()
        s = desk.run("minutes", text=notes)
        h = s["helper"]
        r.expect(h["language"] == "Latvian" and len(h["tasks"]) == 2 and any("850" in x["text"] for x in h["decisions"] + h["topics"]) and "Ilze" in h["absent"], "minutes in Latvian from very short notes", {k: h[k] for k in ("title", "people", "absent", "topics", "decisions", "tasks", "next")}, t, soft=True)
        r.expect(not (odd := words_of(" ".join(x.get("text") or x.get("what") or "" for k in ("topics", "decisions", "tasks") for x in h[k]))), "minutes with real words", odd, soft=True)

    def plan_(t):
        for text, names, want in (("Hide the personal data and then give it to me in English", ["Contract.docx"], [("hide", ""), ("proof", "English")]), ("Izlabo kļūdas un uztaisi no tā PDF", ["Mistakes.docx"], [("proof", ""), ("pdf", "")]), ("посмотри, какие счета уже оплачены", ["Ledger.xlsx", "Statement.csv"], [("paid", "")]),
                                  ("I need to know what I sign here and when it ends, put the dates into my calendar", ["Rent contract.docx"], None), ("what a nice day", ["Report.docx"], [])):
            t = time.time()
            got = desk.steps(text, *names)
            same = [(("proof" if a == "translate" else a), b) for a, b in got]
            r.expect({"contract", "dates"} & {a for a, _ in got} if want is None else same == want, f"just say it: {text}", got, t, soft=True)

    def talks(t):
        s = desk.run("bank", "Statement.csv")
        rows = lambda x: x["helper"]["rows"]                    # noqa: E731
        for text, right in (("All Rimi payments are household goods", lambda a, b, e: a["helper"]["groups"] != b["helper"]["groups"]), ("Cik es iztērēju Rimi?", lambda a, b, e: "25,40" in str(e["done"]) + str(e.get("answer")) or "25.40" in str(e["done"]) + str(e.get("answer"))), ("undo", lambda a, b, e: True), ("Sort them by name", lambda a, b, e: [g["name"][:1] for g in b["helper"]["groups"]] == ["H", "R", "S"])):
            t, before = time.time(), s
            s, e = desk.chat(s, text)
            r.expect(e["status"] == "done" and (e["done"] or e.get("answer")) and right(before, s, e), f"chat about a statement: {text}", {k: e.get(k) for k in ("done", "failed", "answer", "error")}, t, soft=True)
        s = desk.run("hide", "Contract.docx")
        for text, right in (("Leave the company names visible", lambda h: any(o["off"] for o in h["items"])), ("Use black bars", lambda h: h["style"] == "bars")):
            t = time.time()
            s, e = desk.chat(s, text)
            r.expect(right(s["helper"]), f"chat about private data: {text}", {k: e.get(k) for k in ("done", "failed", "answer", "error")}, t, soft=True)
        s = desk.run("invoices", "Invoice 1.docx", "Invoice 2.docx", "Invoice.xml")
        for text, right in (("How much is it all together?", lambda s, e: "484" in str(e["done"]) + str(e.get("answer"))), ("Izņem rēķinu HT-78", lambda s, e: [x["number"] for x in rows(s)] == ["HT-77", "SAIL-7"])):
            t = time.time()
            s, e = desk.chat(s, text)
            r.expect(right(s, e), f"chat about invoices: {text}", {k: e.get(k) for k in ("done", "failed", "answer", "error")}, t, soft=True)

    def calculate(t):
        s = desk.run("calc", "Salaries 2027-01.xlsx")
        r.expect(s["helper"]["calc"] == "salary" and s["helper"]["count"] == 5, "a list of salaries is calculated without the AI", s["helper"]["sums"], t)
        own = lambda s: " ".join(o["formula"] for o in s["helper"]["own"])                # noqa: E731
        for text, right in (("Take the rates of December 2026", lambda s, e: s["helper"]["day"].startswith("2026-12")), ("Pievieno kolonnu ar neto algu par 5% vairāk", lambda s, e: "[Net]" in own(s) and any(x in own(s).replace(" ", "") for x in ("1.05", "5%", "0.05"))),
                            ("Totals by department", lambda s, e: s["helper"]["by"] == 1), ("Everybody has one dependant", lambda s, e: next(f for f in s["helper"]["fields"] if f["id"] == "children")["value"] == "1"),
                            ("How much is the gross salary of the office together?", lambda s, e: "2850" in re.sub(r"[\s,]", "", " ".join(e["done"]))), ("рассчитай НДС 21% от колонки Gross salary", lambda s, e: s["helper"]["calc"] == "vat" and s["helper"]["sums"] or re.search(r"\[Gross salary\]\*(?:0\.21|21(?:%|/100))", own(s).replace("Gross salary", "Gross_salary").replace(" ", "").replace("_", " ")))):
            t = time.time()
            s, e = desk.chat(s, text)
            r.expect(right(s, e), f"chat about a calculation: {text}", {k: e.get(k) for k in ("done", "failed", "answer", "error")}, t, soft=True)
        s = desk.run("convert", "Gada pārskats 2025.docx", output="xlsx", sheet={"look": "word"})
        for text in ("cik procentu lielāki ir 2025. gada ieņēmumi nekā 2024. gadā neto apgrozījuma tabulā", "add a column with the difference between 2025 and 2024 to the table of the net turnover"):
            t = time.time()
            s, e = desk.chat(s, text)
            r.expect("New column" in str(e["done"]), f"chat about a workbook: {text}", {k: e.get(k) for k in ("done", "failed", "error")}, t, soft=True)
        desk.save(s, folder)

    for name, do in (("slides", slides), ("annual report", annual), ("questions", ask), ("invoices", invoices_), ("bank", bank_), ("proofreading", proof), ("translation", translate), ("new files", write), ("a question to a report", concerns), ("private data", hide_), ("dates", dates_), ("workbook chat", looks), ("new sheets from the chat", adds), ("contradictions", clashes),
                     ("receipts", receipts_), ("accounts", accounts_), ("management report", explain_), ("contract", contract_), ("form", form_), ("file names", names_), ("e-mail", mail_), ("summary", summary_), ("minutes", minutes_), ("just say it", plan_), ("chat in jobs", talks), ("calculate", calculate)):
        if not steps or name in steps:
            step(name, do)
    said.close()
    from app import config
    if (log := config.HOME / "chat-log.txt").is_file():
        shutil.copy(log, OUT)


def official(r: Report):
    """The rates Klade calculates with, against what the official sources say today"""
    import contextlib
    import io

    from app.calc import rates
    from app.helpers import registers
    with contextlib.redirect_stdout(io.StringIO()) as said:
        bad = rates.look()
    r.expect(not bad, "the official sources say the same as Klade", said.getvalue(), soft=True)
    with contextlib.redirect_stdout(io.StringIO()) as said:
        bad = registers.look()
    r.expect(not bad, "VIES and the Latvian registers answer", said.getvalue(), soft=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default="rules,window,office,model,rates")
    ap.add_argument("--steps", default="", help="only some steps of the model, for example: contradictions,contract")
    args = ap.parse_args()
    only, steps = set(args.only.split(",")), {x.strip() for x in args.steps.split(",") if x.strip()}
    for name in ("httpx", "httpx2", "klade"):
        logging.getLogger(name).setLevel(logging.CRITICAL)
    if sys.platform == "win32":                                 # the computer does not go to sleep in the middle of it
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    r = Report()
    r.say(f"Klade, big test of {time.strftime('%d.%m.%Y %H:%M')}")
    r.say(f"{platform.system()} {platform.release()}, Python {platform.python_version()}")
    import samples
    from actor import Actor

    from app import jobs, server
    from app.llm import gguf
    from app.models import ProviderConfig
    if gpu := gguf.detect_gpu():
        r.say(f"{gpu['name']}, {gpu['freeMiB'] / 1024:.1f} of {gpu['totalMiB'] / 1024:.1f} GB free")
    folder = Path(tempfile.mkdtemp(prefix="klade_all_files_"))
    files = samples.make(folder / "samples")
    (results := folder / "results").mkdir()
    desk = Desk(files)
    jobs.build_llm = lambda c: Actor()                          # everything but the last part needs no real model
    server._provider = lambda: ProviderConfig(mode="local", model_path="played.gguf")
    if "model" in only:                                         # first, it says the most
        r.part("With the real model", lambda: model(r, desk, results, steps))
        jobs.build_llm = lambda c: Actor()
        server._provider = lambda: ProviderConfig(mode="local", model_path="played.gguf")
    if "rates" in only:
        r.part("Official rates", lambda: official(r))
    if "office" in only:
        r.part("In the real Office", lambda: office(r, desk, results))
    if "window" in only:
        r.part("The window", lambda: window(r))
    if "rules" in only:
        r.part("The rules", lambda: rules(r))
    r.say(f"\nReady after {(time.time() - r.start) / 60:.0f} minutes.")
    with zipfile.ZipFile(ROOT / "test-report.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(OUT.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(OUT))
    shutil.rmtree(TEMP, ignore_errors=True)
    print(f"\nThe report is {ROOT / 'test-report.zip'}")
    return 0


if __name__ == "__main__":
    os._exit(main())
