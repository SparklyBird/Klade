"""Uses the window like a person: makes something, changes it, takes it back, and looks each time whether Klade really did it. walk.py
looks at every page, this one presses the buttons. It runs with walk.py, or alone:  python tests/walk.py en hands"""
import re
import time


class Hands:
    """For Walk. Every do_... is one story. What went wrong is noted like everything else."""

    def must(self, right, what: str):
        if not right:
            self.note(f"did not work | {what}")
        return right

    def state(self) -> dict:
        r = self.page.request.get(f"{self.base}api/jobs/{self.job_id}", headers={"X-Klade": "1"})
        return r.json()

    def until(self, right, what: str, seconds=120):
        """The job as soon as it is so, and nothing is drawn or written any more."""
        end, s = time.time() + seconds, {}
        while time.time() < end:
            s = self.state()
            busy = ((s.get("helper") or {}).get("helping") or {}).get("status") == "working"
            if s.get("status") in ("done", "error", "cancelled") and not s.get("chatting") and not busy and s.get("preview") != "working" and right(s):
                self.rest(900)                                  # the window asks every 0.7 seconds
                return s
            self.rest(150)
        self.note(f"did not work | {what}")
        return s

    def job_of(self, r):
        """The job in view, from what the window asks for."""
        if m := re.search(r"/api/jobs/([0-9a-f]{32})(?:$|[/?])", r.url):
            self.job_id = m.group(1)
        elif r.url.endswith("/api/jobs") and r.request.method == "POST" and r.status == 200:
            self.job_id = r.json()["id"]

    def big(self):
        self.page.set_viewport_size({"width": 2560, "height": 1390})
        self.place = self.story

    def key(self, *keys, ms=250):
        for k in keys:
            self.page.keyboard.press(k)
            self.rest(ms)

    def write(self, where, text, n=0, end="Enter", ms=300):
        f = self.page.locator(where).nth(n)
        f.fill(text)
        if end:
            f.press(end)
        self.rest(ms)

    def names(self) -> dict:
        return {k[3:]: getattr(self, k) for k in dir(self) if k.startswith("do_")}

    def use(self, only=()):
        some = {k: v for k, v in self.names().items() if not only or k in only}
        for i, (name, story) in enumerate(some.items(), 1):
            self.told(f"{self.lang}: by hand {i} of {len(some)}, {name}")
            self.story = f"{name}, by hand, {self.lang}"
            self.big()
            try:
                story()
            except Exception as e:                              # noqa: BLE001 - the others are still worth a try
                self.note(f"could not go on | {type(e).__name__}: {str(e).splitlines()[0][:200]}")
                if self.shots:
                    self.page.screenshot(path=self.shots / f"stuck {name} {self.lang}.png")
            self.report(self.page.evaluate(self.look, {"quick": False}))
        return self

    # ── slides ───────────────────────────────────────────────────────────────────────────────────
    def deck(self):
        self.go("summarize", "Report.docx")
        self.click(".board .btn.primary")
        self.page.wait_for_selector(".strip img", timeout=90_000)
        if not self.page.locator(".slim").count():              # Klade remembers the view from the last time
            self.click(".strip-tools .btn.ghost", 0)
        return self.until(lambda s: s["slides"], "slides are made", 90)

    def do_slides_look(self):
        s = self.deck()
        first = s["drawn"]
        s = self.click(".slim-looks label", 2) or self.until(lambda s: s["drawn"] != first and s["look"]["design"], "another design after the slides are made")
        design = s["look"]["design"]
        self.click(".slim .main-color")
        self.click(".main-colors .color", 5)
        s = self.until(lambda s: "#" in s["look"]["design"], "an own main color")
        self.key("Control+z")
        self.until(lambda s: s["look"]["design"] == design, "undo takes the color back")
        self.key("Control+y")
        self.until(lambda s: "#" in s["look"]["design"], "redo brings it again")
        self.click(".slim-style .styles-open, .slim .styles-open")
        self.write(".styles input", "My look")
        self.must(self.page.locator(".styles-use").count() == 1, "a look is saved")
        self.key("Escape")
        self.click(".slim-looks label", 1)
        self.until(lambda s: "#" not in s["look"]["design"] or s["look"]["design"].split("#")[0] != design, "back to another design")
        self.click(".slim-style .styles-open, .slim .styles-open")
        self.click(".styles-use")
        self.until(lambda s: s["look"]["design"].startswith(design), "the saved look is used")
        self.click(".slim-style .styles-open, .slim .styles-open")
        self.click(".styles .icon-btn")
        self.must(self.page.locator(".styles-use").count() == 0, "a saved look is removed")
        self.key("Escape")
        self.click(".slim-more")
        self.click(".board .text-row .font-now", 0)
        self.page.locator(".font-pop input").fill("a")
        self.key("ArrowDown", "ArrowDown", "Enter")
        self.until(lambda s: (s["look"]["formats"].get("all") or {}).get("title", {}).get("font"), "another font for all headings")
        self.click(".board .text-row .size button", 1)
        self.until(lambda s: (s["look"]["formats"].get("all") or {}).get("title", {}).get("size"), "a bigger heading")
        self.click(".board .text-pick > .link")
        self.until(lambda s: not s["look"]["formats"].get("all"), "all of it undone")

    def do_slides_edit(self):
        s = self.deck()
        n = s["slides"]
        self.click(".strip-open", 1, 700)
        key = s["parts"][1]["key"]
        own = lambda s: (s["look"]["formats"].get(key) or {})   # noqa: E731
        self.click(".stage .mark.bold")
        self.until(lambda s: "bold" in own(s).get("title", {}) or "bold" in own(s).get("text", {}), "bold on one slide")
        self.click(".stage .marks >> nth=1 >> button >> nth=1")
        self.until(lambda s: "ctr" in str(own(s)), "text in the middle")
        self.click(".stage .colors .color", 2)
        self.until(lambda s: "color" in str(own(s)), "a color")
        self.click(".stage .size button", 1)
        self.until(lambda s: "size" in str(own(s)), "a size")
        self.see("one slide, changed")
        self.big()
        self.click(".edit-look > .link")
        self.until(lambda s: not own(s), "changes to this slide undone")
        self.click(".edit-look .seg >> nth=0 >> label >> nth=1")
        self.click(".stage .mark.italic")
        self.until(lambda s: s["look"]["formats"].get("all"), "italic on all slides")
        # words
        self.click(".edit > .seg label", 1)
        self.see("one slide, words")
        self.big()
        self.write(".words .line", "A title of my own")
        self.until(lambda s: s["words"][1]["title"] == "A title of my own", "a title by hand")
        self.page.locator(".words .line").first.fill("never")
        self.key("Escape")
        self.must(self.page.locator(".words .line").first.input_value() == "A title of my own", "Escape brings the old words back")
        self.must(self.page.locator(".stage").is_visible(), "Escape in a field does not close the slide")
        lines = len(self.state()["words"][1]["lines"])
        self.click(".words > .link")
        self.page.keyboard.type("One more line with 12 boats")
        self.key("Enter")
        self.until(lambda s: len(s["words"][1]["lines"]) == lines + 1, "a new line")
        self.click(".words .icon-btn", 0)
        self.until(lambda s: len(s["words"][1]["lines"]) == lines, "a line removed")
        # versions
        if self.page.locator(".edit > .seg label").count() > 2:
            self.click(".edit > .seg label", 3)
            self.page.wait_for_function("!document.querySelector('.versions [role=status]')", timeout=60_000)
            self.see("one slide, versions")
            self.big()
            self.click(".versions > .btn")
            self.page.wait_for_function("!document.querySelector('.versions [role=status]')", timeout=60_000)
            v = self.state()["version"]
            if self.page.locator(".versions li button").count():
                self.click(".versions li button", 0, 900)
                self.until(lambda s: s["version"] > v, "a version is taken")
            self.click(".edit > .seg label", 2)
            self.rest(900)
            self.see("one slide, picture")
            self.big()
            if self.page.locator(".visuals li button[aria-pressed=false]").count():
                before = str(self.state()["parts"][1].get("visual"))
                self.click(".visuals li button[aria-pressed=false]", 0, 900)
                self.until(lambda s: str(s["parts"][1].get("visual")) != before, "another picture or chart")
                for k in range(self.page.locator(".visuals > .seg label").count()):
                    self.click(".visuals > .seg label", k, 900)
                    self.until(lambda s: True, "another kind of chart")
                self.see("one slide, chart")
                self.big()
        # next, delete, back
        self.click(".stage-bar .btn", 1)
        self.page.locator(".stage").focus()
        self.key("ArrowLeft", "ArrowRight")
        self.click(".stage-bin")
        self.until(lambda s: s["slides"] <= n - 1 or len(s["words"]) < n, "a slide is deleted")
        self.key("Escape")
        self.must(not self.page.locator(".stage").is_visible(), "Escape closes the slide")
        left = self.state()["slides"]
        self.key("Control+z")
        self.until(lambda s: s["slides"] > left, "undo brings the slide back")
        order = [w["title"] for w in self.state()["words"]]
        if len(order) > 3:
            to = self.page.locator(".strip li").nth(2)
            self.page.locator(".strip li").nth(1).drag_to(to, target_position={"x": to.bounding_box()["width"] - 12, "y": 40})
            self.until(lambda s: [w["title"] for w in s["words"]] != order, "a slide is dragged to another place")
        wide = self.page.locator(".strip img").first.bounding_box()["width"]
        self.click(".strip-size button", 0)
        self.must(self.page.locator(".strip img").first.bounding_box()["width"] < wide, "smaller slides")

    def do_present(self):
        s = self.deck()
        self.key("F5", ms=900)
        now = lambda: int(re.search(r"\d+", self.page.locator(".present img[data-now]").get_attribute("alt"))[0])      # noqa: E731
        self.must(self.page.locator(".present").is_visible(), "F5 presents")
        self.report(self.page.evaluate(self.look, {"quick": False}))    # on the whole screen the size cannot be changed
        self.key("ArrowRight", " ")
        self.must(now() == 3, f"space and arrow go on, now {now()}")
        self.key("2", "Enter")
        self.must(now() == 2, f"2 and Enter, now {now()}")
        self.key("b")
        self.must(self.page.locator(".present-cover").is_visible(), "B makes it black")
        self.key("b", "l", "g", ms=400)
        self.must(self.page.locator(".present-grid").is_visible(), "G shows all slides")
        self.report(self.page.evaluate(self.look, {"quick": False}))
        self.key("Escape", "End")
        self.must(now() == s['slides'], "End goes to the last slide")
        self.key("ArrowRight", ms=500)
        self.must(self.page.locator(".present-end").is_visible(), "the end after the last slide")
        self.key("Escape", ms=500)
        self.must(not self.page.locator(".present").is_visible(), "Escape ends the presentation")

    def do_chat(self):
        s = self.deck()
        self.click(".chat-hide")
        self.must(not self.page.locator(".chat").is_visible(), "the chat is hidden")
        self.page.reload()
        self.rest(1200)
        self.must(self.page.locator(".chat-toggle").is_visible() or self.page.locator(".jobs").is_visible(), "a door back to the chat")
        self.home()
        self.click(".recent-open", 0, 900)
        self.click(".chat-toggle")
        self.must(self.page.locator(".chat").is_visible(), "the chat is back")
        box = self.page.locator(".chat-grip").bounding_box()
        width = self.page.locator(".chat").bounding_box()["width"]
        self.page.mouse.move(box["x"] + 2, box["y"] + 300)
        self.page.mouse.down()
        self.page.mouse.move(box["x"] - 200, box["y"] + 300, steps=4)
        self.page.mouse.up()
        self.rest()
        self.must(self.page.locator(".chat").bounding_box()["width"] > width + 100, "the chat gets wider")
        self.until(lambda s: s["slides"], "the last file is open again")
        for said, right in (("Make all titles dark red", lambda s: s["chat"] and s["look"]["formats"]), ("Delete slide 3", lambda s: len(s["chat"]) == 2)):
            self.write(".chat textarea", said)
            self.until(right, f"chat: {said}")
        self.must(len(self.state()["words"]) < len(s["words"]), "the chat deleted a slide")
        self.click(".chat-head .btn")
        self.until(lambda x: len(x["words"]) == len(s["words"]), "undo in the chat")
        self.page.locator(".chat textarea").focus()
        self.key("ArrowUp")
        self.must(self.page.locator(".chat textarea").input_value() == "Delete slide 3", "arrow up brings the last request back")

    # ── workbook ─────────────────────────────────────────────────────────────────────────────────
    def do_workbook(self):
        self.go("excel", "Gada pārskats 2025.docx")
        self.page.wait_for_selector(".book", timeout=90_000)
        s = self.until(lambda s: s["status"] == "done", "a workbook")
        self.click(".slim-looks label", 2)
        s = self.until(lambda x: x["suit"] != s["suit"], "another look")
        self.click(".slim .main-color")
        self.click(".main-colors .color", 2)
        s2 = self.until(lambda x: x["suit"] != s["suit"], "another color")
        self.key("Control+z")
        self.until(lambda x: x["suit"]["look"] == s["suit"]["look"], "undo in a workbook")
        self.key("Control+y")
        self.until(lambda x: x["suit"]["look"] == s2["suit"]["look"], "redo in a workbook")
        self.click(".slim-suit .seg >> nth=1 >> label >> nth=1")
        self.until(lambda x: x["suit"]["layout"] != s2["suit"]["layout"], "a sheet for each table")
        for n in range(min(4, self.page.locator(".book-tabs button").count())):
            self.click(".book-tabs button", n)
        self.write(".chat textarea", "Make the headings green")
        self.until(lambda x: len(x["chat"]) == 1, "chat about a workbook")
        self.click(".slim-more")
        self.see("excel, changed, all settings")
        self.big()
        for n in range(self.page.locator(".look-panel .seg label:not(:has(input:checked))").count()):
            v = self.state()["version"]
            self.page.locator(".look-panel .seg label:not(:has(input:checked))").nth(0).click()
            self.until(lambda x: x["version"] > v, f"setting {n + 1} of the workbook", 15)
        self.click(".slim-suit .seg >> nth=0 >> label >> nth=1")
        self.until(lambda x: x["suit"]["kind"] == "pdf", "the workbook becomes a PDF")
        if self.page.locator(".pages li button").count():
            self.click(".pages li button", 0, 700)
            self.see("a page large", scroll=False)
            self.big()
            self.key("Escape")

    def do_open(self):
        """Open saves into Documents first. Here that is a folder of the test, and nothing is really opened."""
        for art, name in (("pdf", "Report.docx"), ("check", "Report.docx"), ("dates", "Contract.docx")):
            self.go(art, name)
            if self.page.locator(".helper-setup .btn.primary").count():
                self.click(".helper-setup .btn.primary")
            self.page.wait_for_selector(".slim-result .btn.primary", timeout=90_000)
            self.click(".slim-result .btn.primary", 0, 900)
            self.must(self.page.locator(".slim-result .saved, .check-file .saved, .saved").count(), f"Open says where the file is: {art}")
            self.see(f"{art}, opened")
            self.big()

    def do_attach(self):
        """A picture for the chat and for a slide."""
        self.deck()
        self.click(".clip", 0, 900)
        self.must(self.page.locator(".composer .files li").count() == 1, "a file is attached")
        self.see("chat with a file")
        self.big()
        self.write(".chat textarea", "What is on it?")
        self.until(lambda s: len(s["chat"]) == 1, "chat with a picture")
        self.click(".strip-open", 1, 700)
        self.click(".edit > .seg label", 2, 700)
        self.click(".visual-actions .btn", 0, 1200)
        self.until(lambda s: (s["parts"][1].get("visual") or {}).get("kind") == "image", "a picture from this PC on the slide")
        self.see("one slide, own picture")
        self.big()

    def do_scan(self):
        """A photo, and the language files cannot be fetched."""
        self.go("check", "Photo.png")
        self.page.wait_for_selector(".ocr", timeout=30_000)
        self.see("a scan")
        self.big()
        self.click(".ocr .btn.primary", 0, 1500)
        self.must(self.page.locator(".ocr [role=alert]").count(), "says why the download did not work")
        self.see("a scan, no connection")
        self.big()
        self.click(".ocr .btn.ghost")
        self.must(not self.page.locator(".ocr").count(), "take another file")

    def do_many_files(self):
        self.go("excel", "Report.docx", "Contract.docx", "Mixed.docx")
        self.page.wait_for_selector(".batch-list", timeout=30_000)
        self.page.wait_for_function("document.querySelectorAll('.batch-list .btn:not([disabled])').length >= 3", timeout=90_000)
        self.rest(900)
        self.click(".batch .slim-looks label", 3)
        self.rest(4000)
        self.see("several files, done")
        self.big()
        self.click(".batch-list .btn", 1, 900)
        self.page.wait_for_selector(".book", timeout=60_000)
        self.see("one of several files")
        self.big()
        self.click(".batch-back, .back-all")
        self.must(self.page.locator(".batch-list li").count() == 3, "back to all files")
        self.click(".batch .slim-result .btn.primary", 0, 1500)
        self.must(self.page.locator(".batch .saved").count(), "all files into one folder")
        self.go("check", "Report.docx", "Gada pārskats 2025.docx")
        self.page.wait_for_selector(".batch-list", timeout=30_000)
        self.page.wait_for_selector(".batch .slim-result .btn.primary", timeout=180_000)
        self.rest(900)
        self.see("several files, checked")

    def do_check(self):
        self.go("check", "Gada pārskats 2025.docx")
        self.page.wait_for_selector(".check-list", timeout=90_000)
        s = self.until(lambda s: s["audit"], "a check")
        n = len(s["audit"]["findings"])
        self.click(".check-list > ul li button, .check-list li button", 0, 700)
        if self.page.locator(".fix button[type=submit]").count():
            self.click(".fix-idea") if self.page.locator(".fix-idea").count() else None
            if self.page.locator(".fix button[type=submit]").first.is_enabled():
                self.click(".fix button[type=submit]", 0, 700)
                self.until(lambda s: s["audit"].get("fixes"), "a number is corrected")
                self.see("check, corrected")
                self.big()
                self.click(".fixes .btn")
                self.until(lambda s: not s["audit"].get("fixes"), "the correction is taken back")
        if self.page.locator(".check-okay").count():
            self.click(".check-okay", 0, 700)
            self.until(lambda s: len(s["audit"]["findings"]) < n, "This is right")
            self.click(".check-fine summary")
            self.click(".check-fine .link")
            self.until(lambda s: len(s["audit"]["findings"]) == n, "and back")
        for n in (1, 0):
            if self.page.locator(".check-page .page-bar .icon-btn").nth(n).is_enabled():
                self.click(".check-page .page-bar .icon-btn", n)

    def do_compare(self):
        self.go("compare", "Report draft.docx", "Report.docx")
        self.page.wait_for_selector(".compare-tabs", timeout=90_000)
        first = self.page.locator(".compare-two").inner_text()
        for n in range(self.page.locator(".compare-tabs .seg label").count()):
            self.click(".compare-tabs .seg label", n)
            self.see(f"compare, tab {n + 1}")
            self.big()
            if self.page.locator(".compare-order select").count():
                self.page.locator(".compare-order select").select_option(index=1)
        self.click(".compare-names .icon-btn")
        self.page.wait_for_selector(".compare-tabs", timeout=90_000)
        self.rest(900)
        self.must(self.page.locator(".compare-two").inner_text() != first, "the files are swapped")

    # ── office jobs ──────────────────────────────────────────────────────────────────────────────
    def office(self, art, *files):
        self.go(art, *files)
        if self.page.locator(".helper-setup .btn.primary").count():
            self.click(".helper-setup .btn.primary")
        self.page.wait_for_selector(".check-top", timeout=90_000)
        return self.until(lambda s: s["status"] == "done", art)

    def back(self, s, what):
        """Undo brings the state from before."""
        self.click(".helper-undo")
        self.until(lambda x: x["helper"] == s["helper"] or str(x["helper"].get("rows")) == str(s["helper"].get("rows")), f"undo of: {what}")

    def do_invoices(self):
        s = self.office("invoices", "Invoice 1.docx", "Invoice 2.docx", "Invoice.xml")
        self.click(".helper-table td button", 0)
        self.page.keyboard.type("Other Tools Ltd")
        self.key("Enter")
        self.until(lambda s: "Other Tools Ltd" in str(s["helper"]["rows"]), "another supplier")
        self.back(s, "supplier")
        self.click(".helper-table .icon-btn", 0)
        self.until(lambda s: len(s["helper"]["rows"]) == 2, "a row removed")

    def do_bank(self):
        s = self.office("bank", "Statement.csv")
        pick = self.page.locator(".helper-table select").first
        pick.select_option(index=1 if pick.evaluate("e => e.selectedIndex") == 3 else 3)          # learned from the run before
        self.until(lambda x: str(x["helper"]) != str(s["helper"]), "another category")

    def do_paid(self):
        s = self.office("paid", "Ledger.xlsx", "Statement.csv")
        if self.page.locator(".helper-table .icon-btn").count():
            self.click(".helper-table .icon-btn", 0)
            self.until(lambda x: str(x["helper"]["rows"]) != str(s["helper"]["rows"]), "not this payment")
            self.back(s, "payment")
        if self.page.locator(".helper-table select").count():
            self.page.locator(".helper-table select").first.select_option(index=1)
            self.until(lambda x: str(x["helper"]["rows"]) != str(s["helper"]["rows"]), "a payment by hand")

    def do_letters(self):
        self.office("letters", "Letter.docx", "Customers.csv")
        self.click(".helper-rows label, .helper-rows input", 0)
        self.until(lambda s: s["helper"].get("skip"), "one letter less")
        self.page.locator(".helper-use select").first.select_option(index=0)
        self.until(lambda s: True, "another column")

    def do_proof(self):
        s = self.office("proof", "Mistakes.docx")
        n = sum(not x["off"] for x in s["helper"]["items"])
        self.click(".helper-changes .helper-tick", 0)
        self.until(lambda s: sum(not x["off"] for x in s["helper"]["items"]) != n, "one change off")
        self.click(".helper-all .link", 0)
        self.until(lambda s: not any(c["off"] and not c["why"] for x in s["helper"]["items"] for c in x["changes"]), "all changes but the doubtful ones")
        self.click(".helper-all .link", 1)
        self.until(lambda s: all(x["off"] for x in s["helper"]["items"]), "no change")
        self.click(".helper-changes li .row .link", 1)
        self.page.locator(".helper-changes textarea").fill("Words of my own.")
        self.click(".helper-changes form .btn.primary")
        self.until(lambda s: "Words of my own." in str(s["helper"]["items"]), "own words")

    def do_hide(self):
        s = self.office("hide", "Contract.docx")
        self.write(".talk-form input", "not there at all")
        self.must(self.page.locator("[role=alert]").count(), "a sentence when the words are not in the file")
        self.write(".talk-form input", "Service contract")
        self.until(lambda x: "Service contract" in str(x["helper"]["items"]), "something else is hidden")
        self.click(".hide-row label, .hide-row input", 0)
        self.until(lambda x: any(o["off"] for o in x["helper"]["items"]), "one stays")
        self.click(".check .field .seg label", 1)
        self.until(lambda x: x["helper"]["style"] == "bars", "black bars")
        self.see("hide, black bars")
        self.big()
        self.must(s["helper"]["items"], "private data")

    def do_next(self):
        s = self.office("next", "Gada pārskats 2025.docx")
        self.click(".helper-changes .helper-tick", 0)
        self.until(lambda x: str(x["helper"]) != str(s["helper"]), "a year stays")
        self.page.locator(".next-year select").select_option(index=0)
        self.until(lambda x: True, "another year")

    def do_dates(self):
        s = self.office("dates", "Contract.docx")
        self.click(".line-text", 0)
        self.page.keyboard.type("Pay the rent")
        self.key("Enter")
        self.until(lambda x: "Pay the rent" in str(x["helper"]["rows"]), "another name for a date")
        self.click(".date-list .helper-tick", 0)
        self.until(lambda x: [r["off"] for r in x["helper"]["rows"]] != [r["off"] for r in s["helper"]["rows"]], "a date is left out")
        self.click(".field .seg label:not(:has(input:checked))", 0)
        self.until(lambda x: x["helper"]["before"] != s["helper"]["before"], "another reminder")

    def do_pages(self):
        s = self.office("pages", "Report.pdf", "Contract.pdf")
        n = len(s["helper"]["pages"])
        self.click(".page-pick", 0)
        self.click(".page-tools .btn", 1)
        self.until(lambda x: x["helper"]["pages"][0]["turn"], "a page is turned")
        self.click(".page-tools .btn", 2)
        self.until(lambda x: len(x["helper"]["pages"]) == n + 1, "a page twice")
        self.click(".page-card .icon-btn[title]", 1)
        self.until(lambda x: len(x["helper"]["pages"]) == n, "a page removed")
        self.click(".page-cut", 0)
        self.until(lambda x: x["helper"]["cuts"], "a cut")
        self.click(".page-check")
        self.until(lambda x: True, "numbers on the pages")
        self.see("pages, changed")
        self.big()

    def do_write(self):
        self.go("write")
        self.click(".helper-ideas .btn", 0)
        self.must(self.page.locator(".helper-wish").input_value(), "an idea becomes the request")
        self.click(".helper-setup .btn.primary")
        self.page.wait_for_selector(".parts", timeout=90_000)
        s = self.until(lambda s: s["status"] == "done", "a new file")
        self.click(".part .link", 1)
        self.page.locator(".part-form textarea").fill("Words of my own")
        self.click(".part-form .btn.primary")
        self.until(lambda x: "Words of my own" in str(x["helper"]["blocks"]), "own words in a new file")
        self.write(".talk-form textarea", "For 12 people")
        self.until(lambda x: x["version"] > s["version"] + 1, "changed by the AI")
        self.click(".helper-write .field .seg label:not(:has(input:checked))", 0)
        self.until(lambda x: x["helper"]["output"] != s["helper"]["output"], "another kind of file")

    def do_ask(self):
        self.office("ask", "Contract.docx")
        self.click(".helper-ideas .btn", 0)
        self.until(lambda s: len(s["helper"]["talk"]) == 1, "a ready question")
        if self.page.locator(".talk-place").count() > 1:
            self.click(".talk-place", 1)
        self.click(".talk-one .icon-btn", 0)
        self.until(lambda s: not s["helper"]["talk"], "a question removed")

    # ── the rest ─────────────────────────────────────────────────────────────────────────────────
    def do_last_files(self):
        self.home()
        if self.page.locator(".recent .btn.ghost").count():
            self.click(".recent .btn.ghost")
        n = self.page.locator(".recent-open").count()
        if not n:                                               # when this story is played alone
            self.deck()
            self.home()
            n = 1
        self.see("last files, all")
        self.big()
        for k in range(self.page.locator(".recent-head .seg label").count()):
            self.click(".recent-head .seg label", k)
        self.click(".recent-head .seg label", 0) if self.page.locator(".recent-head .seg label").count() else None
        for k in range(min(n, 6)):
            self.home()
            title = self.page.locator(".recent-title").nth(k).inner_text()
            self.click(".recent-open", k, 1200)
            self.must(not self.page.locator(".recent").is_visible() and not self.page.locator("[data-tone=error]").count(), f"open again: {title}")
        self.home()
        self.click(".recent-row .icon-btn, .recent li .icon-btn", 0, 600)
        self.home()
        self.must(self.page.locator(".recent-open").count() <= n, "one file less")

    def do_search(self):
        self.home()
        self.key("Control+k", ms=500)
        self.page.keyboard.type("bank")
        self.rest(500)
        self.key("ArrowDown", "ArrowUp", "Enter", ms=600)
        self.must(self.page.locator(".helper-setup").is_visible(), "Enter opens what was found")

    def do_stop(self):
        """A model that needs time, and somebody who does not want to wait."""
        if not self.slow:
            return
        base, self.base = self.base, self.slow
        try:
            self.go("summarize", "Report.docx")
            self.click(".board .btn.primary", 0, 1200)
            self.see("slides, working")
            self.big()
            self.click(".sheet .btn.ghost", self.page.locator(".sheet .btn.ghost").count() - 1, 500)     # Cancel is the last one
            self.until(lambda s: s["status"] == "cancelled", "Cancel stops the slides", 40)
            self.see("slides, stopped")
            self.big()
            self.go("proof", "Mistakes.docx")
            self.click(".helper-setup .btn.primary", 0, 900)
            self.see("proof, working")
            self.big()
            self.click(".check-run .btn", 0, 500)
            self.rest(1500)
            self.must(self.page.locator(".helper-setup, .jobs, .check-run").count() > 0, "Cancel stops the corrections")
            self.go("excel", "Report.docx")
            self.page.wait_for_selector(".book", timeout=90_000)
            self.write(".chat textarea", "Make it green", ms=700)
            self.click(".composer .btn.ghost", 0, 400)
            self.until(lambda s: s["chat"] and s["chat"][-1]["status"] == "cancelled", "Stop in the chat", 40)
            self.see("chat, stopped")
            self.big()
        finally:
            self.base = base

    def do_old_name(self):
        """What the window kept when the app was still called TLDeck."""
        self.home()
        was = self.page.evaluate("document.documentElement.dataset.theme || ''")
        self.page.evaluate("() => { localStorage.removeItem('klade.theme'); localStorage.setItem('tldeck.theme', 'black') }")
        self.home()
        self.must(self.page.evaluate("document.documentElement.dataset.theme + localStorage.getItem('tldeck.theme') + localStorage.getItem('klade.theme')") == "blacknullblack", "the old theme moves along")
        self.page.evaluate("(t) => localStorage.setItem('klade.theme', t)", was)
        self.home()

    def do_settings(self):
        self.home()
        self.click(".engine[data-ready], .engine:has(.engine-name)")
        self.click("dialog[open] .seg label", 0)
        self.page.locator("dialog[open] input[type=password]").first.fill("sk-" + "a" * 30)
        self.rest(900)
        self.see("settings, a key", scroll=False)
        self.big()
        self.click("dialog[open] .seg label", 1)
        self.key("Escape", ms=500)
        self.must(not self.page.locator("dialog[open]").count(), "Escape closes the settings")
