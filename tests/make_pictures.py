"""Takes the pictures of the README from the real window, with the files of the examples folder and a model that is played by a script:

    python tests/make_pictures.py            all
    python tests/make_pictures.py check      one

The scan needs the language files of the text recognition, KLADE_TESSDATA is their folder.
"""
import datetime
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import walk  # noqa: E402

from app.calc import rates  # noqa: E402

FOLDER, FILES = HERE.parent / "docs", HERE.parent / "examples"
WIDE, HIGH = 1500, 940


def main(only: set):
    from playwright.sync_api import sync_playwright
    os.environ["STAGE_MODEL"] = "C:/models/gemma-4-12B.gguf"
    FOLDER.mkdir(exist_ok=True)
    port = walk.free(8311)
    home = Path(tempfile.mkdtemp(prefix="klade_pictures_"))
    today = datetime.date.today().isoformat()                   # as if the official sources had answered this morning
    (home / "rates.json").write_text(json.dumps({"at": today, "failed": [], "found": {n: {"at": today, "rates": {k: rates.built_in()["rates"][k]["values"] for k in keys}} for n, (_, keys) in rates.SOURCES.items()}}))
    if os.getenv("KLADE_TESSDATA"):                             # to read the scan
        shutil.copytree(os.environ["KLADE_TESSDATA"], home / "tessdata")
    p = walk.server(port, home=str(home))
    try:
        with sync_playwright() as play:
            page = walk.browser(play).new_page(viewport={"width": WIDE, "height": HIGH}, color_scheme="dark")
            w = walk.Walk(page, f"http://127.0.0.1:{port}/", {f.name: f for f in FILES.iterdir()}, "en", sizes=[(WIDE, HIGH)], themes=[])

            def shot(name, high=HIGH):
                page.mouse.move(5, 500)
                page.wait_for_timeout(700)
                im = Image.open(io.BytesIO(page.screenshot())).convert("RGB").crop((0, 0, page.viewport_size["width"], high))
                im.quantize(200, dither=Image.Dither.NONE).save(FOLDER / f"{name}.png", optimize=True)
                print(name, (FOLDER / f"{name}.png").stat().st_size // 1024, "KB")

            def big():
                page.set_viewport_size({"width": WIDE, "height": HIGH})
            for name, doing in {k[3:]: v for k, v in globals().items() if k.startswith("of_")}.items():
                if not only or name in only:
                    big()
                    shot(name, doing(w, page) or HIGH)
    finally:
        p.kill()


def of_start(w, page):
    w.home()
    return 926


def of_slides(w, page):
    w.go("summarize", "Annual report 2025.docx")
    if page.locator(".board .btn.primary").count():
        page.locator(".board .btn.primary").first.click()
    page.wait_for_selector(".strip img", timeout=90_000)
    page.wait_for_function("!document.querySelector('.slides-wait, .strip [data-waiting]')", timeout=90_000)
    page.wait_for_timeout(2500)
    return 640


def of_check_start(w, page):
    w.home()
    page.locator("input[name=mode][value=check]").evaluate("x => x.click()")
    page.wait_for_timeout(500)
    page.set_input_files(".slot .drop input >> nth=0", str(w.files["Annual report 2025.docx"]))
    for n, words in enumerate(("Anna Miller", "40009999982")):
        page.locator(".own-words input").nth(n).fill(words)
        page.keyboard.press("Enter")
    page.locator(".ready h1").click()
    page.wait_for_timeout(900)
    return 745


def of_check(w, page):
    w.go("check", "Annual report 2025.docx")
    w.done(".check-list", 3000)


def of_contradictions(w, page):
    of_check(w, page)
    page.locator(".closer button").click()
    page.wait_for_selector(".clash", timeout=90_000)
    page.wait_for_timeout(2500)                                 # the pages are drawn again
    page.locator(".clash button").nth(1).click()
    page.wait_for_timeout(1200)
    page.locator(".check-maybe").evaluate("x => x.scrollIntoView({block: 'start'})")
    page.wait_for_timeout(500)


def of_excel(w, page):
    w.go("excel", "Annual report 2025.docx")
    w.done(".book", 1500)


def of_pins(w, page):
    page.set_viewport_size({"width": 1920, "height": HIGH})     # wide enough for the chat beside the workbook
    w.go("excel", "Door sensor.pdf")
    page.wait_for_selector(".book", timeout=90_000)
    page.get_by_role("tab", name="IC pins").click()
    page.get_by_text("BUS_RX", exact=True).first.wait_for(timeout=30_000)
    w.done(".book", 1500)
    return 760


def of_proofread(w, page):
    w.helper("proof", "Letter with typing mistakes.docx")
    page.wait_for_timeout(1500)
    return 620


def of_bank(w, page):
    w.helper("bank", "Bank statement.csv")
    page.wait_for_timeout(1000)
    return 760


def of_calculate(w, page):
    w.helper("calc", "Salaries January 2027.xlsx")
    page.wait_for_timeout(1000)
    return 870


def of_payments(w, page):
    w.helper("pay", "Payments January 2027.xlsx")
    page.locator(".calc-side input").nth(0).fill("Blue Harbour Ltd")
    page.locator(".calc-side input").nth(1).fill("LV44HABA0551000000001")
    page.keyboard.press("Enter")
    page.wait_for_selector(".slim-result", timeout=30_000)
    page.wait_for_timeout(1200)
    return 700


def of_statements(w, page):
    w.helper("balance", "Account card.xlsx")
    page.locator(".calc-side input").first.fill("Blue Harbour Ltd")
    page.keyboard.press("Enter")
    page.wait_for_timeout(3000)
    return 870


def of_receipts(w, page):
    w.helper("receipts", "Receipts.pdf")
    page.wait_for_timeout(1000)
    return 620


def of_explain(w, page):
    w.helper("explain", "Annual report 2025.docx")
    page.wait_for_timeout(1000)
    return 860


def of_word(w, page):
    w.go("word", "Price list - scan.pdf")
    w.done(ms=2500)
    return 700


def of_minutes(w, page):
    w.helper("minutes", "Notes of a meeting.txt")
    page.wait_for_timeout(1500)


def of_timesheet(w, page):
    w.go("hours")
    page.locator(".hours-first textarea").fill("Anna Miller\nPeter Smith\nLaura Brown\nTom Green")
    page.locator(".hours-first .btn").click()
    page.wait_for_selector(".hours-grid")
    late = datetime.date.today() > datetime.date(2027, 3, 31)
    for _ in range(60):
        if page.locator(".hours-month b").inner_text() == "March 2027":
            break
        page.locator(".hours-month .icon-btn").nth(int(not late)).click()
        page.wait_for_timeout(700)
    page.locator(".hours-more textarea").first.fill("Anna on vacation 8.-12.03.\nPeter worked 10 hours on 17.03.\nPeter worked 5 hours on 20.03.\nLaura was sick 3.-5.03.\nTom on a business trip 23.-24.03.")
    page.locator(".hours-more .calc-box .btn").nth(1).click()
    page.locator(".hours-firm input").first.fill("Blue Harbour Ltd")
    page.keyboard.press("Enter")
    page.wait_for_timeout(2500)
    return 740


def of_stamp(w, page):
    w.helper("stamp", "Price list - scan.pdf")
    for name, text in (("firm", "Blue Harbour Ltd"), ("name", "Anna Miller"), ("job", "Director"), ("city", "Northport")):
        page.locator(f".stamp [id$='-{name}']").fill(text)
        page.keyboard.press("Tab")
        page.wait_for_timeout(500)
    page.set_input_files(".stamp input[type=file]", {"name": "signature.png", "mimeType": "image/png", "buffer": signed()})
    page.wait_for_selector(".stamp-ink")
    page.wait_for_timeout(3000)
    return 876


def signed() -> bytes:
    """A signature nobody has"""
    im = Image.new("RGB", (1100, 420), "white")
    d, spots = ImageDraw.Draw(im), []
    for i in range(700):
        t = i / 700
        spots.append((90 + 900 * t + 55 * math.sin(t * 34), 215 - (150 * (1 - t) ** 2 + 26) * math.sin(t * 47 + 0.6) * (0.55 + 0.45 * math.cos(t * 9))))
    d.line(spots, fill=(28, 44, 120), width=8, joint="curve")
    d.line([(120, 330), (640, 300), (1010, 262)], fill=(28, 44, 120), width=6)
    im.save(out := io.BytesIO(), "PNG")
    return out.getvalue()


def of_say(w, page):
    w.home()
    w.drop("Rental agreement.docx")
    page.locator(".say input").first.fill("hide the names, then translate it into Latvian")
    page.keyboard.press("Enter")
    page.wait_for_selector(".say-plan li")
    return 520


def of_compare(w, page):
    w.go("compare", "Annual report 2025 - draft.docx", "Annual report 2025.docx")
    page.wait_for_timeout(5000)
    return 620


if __name__ == "__main__":
    main(set(sys.argv[1:]))
