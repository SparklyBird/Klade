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
            busy = any(((s.get(k) or {}).get("helping") or {}).get("status") == "working" for k in ("helper", "audit"))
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
        sheets = self.page.locator(".book-tabs button").count()
        self.write(".chat textarea", "make a chart for each table")
        self.until(lambda x: len(x["chat"]) == 2 and x["chat"][1]["done"], "a chart from the chat of a workbook")
        self.page.locator(".sheet-chart").first.wait_for(timeout=15_000)
        self.must(self.page.locator(".book-tabs button").count() == sheets + 1, "the chart has a sheet of its own")
        self.see("excel, a new chart")
        self.big()
        self.write(".chat textarea", "a table of all people")
        self.until(lambda x: len(x["chat"]) == 3, "a table from the chat of a workbook")
        self.see("excel, a new table")
        self.big()
        self.write(".chat textarea", "write a summary of the report")
        self.until(lambda x: len(x["chat"]) == 4, "a wish the chat of a workbook cannot do")
        self.click(".chat .reply-slides .btn", 0, 700)
        self.must(self.page.locator(".helper-wish").input_value() == "write a summary of the report", "the wish goes along to a new file")
        self.must(self.page.locator(".helper-setup input[type=radio]:checked").count() and "Gada" in self.page.locator("main").inner_text(), "and the document too")
        self.see("write, from the chat of a workbook")
        self.big()
        self.click(".helper-setup .btn.primary")
        self.page.wait_for_selector(".parts", timeout=90_000)
        self.until(lambda s: s["status"] == "done" and s["helper"]["output"] == "xlsx", "a new workbook from the wish")

        self.go("excel", "Door sensor.pdf")
        self.page.wait_for_selector(".book", timeout=90_000)
        self.until(lambda s: s["status"] == "done", "a workbook from a circuit diagram")
        self.must(self.page.locator(".book-tabs button").first.inner_text().strip() == "Notes", "the first sheet of a circuit diagram is called Notes")
        self.must(not any("1000" in x for x in self.page.locator(".chat button").all_inner_texts()), "no amounts in the wishes for a circuit diagram")
        self.see("excel, notes of a circuit diagram")
        self.big()
        self.write(".chat textarea", "make a chart for each ic with its pin connections")
        self.until(lambda x: len(x["chat"]) == 1 and x["chat"][0]["done"], "the pins are there already")
        self.page.get_by_text("BUS_RX", exact=True).first.wait_for(timeout=15_000)
        self.write(".chat textarea", "the pins of the connectors too")
        self.until(lambda x: len(x["chat"]) == 2 and x["chat"][1]["done"], "the pins of the connectors")
        self.page.get_by_text("BUS_RX", exact=True).first.wait_for(timeout=15_000)
        self.see("excel, pins of a circuit diagram")
        self.big()

        self.go("excel", "Gada pārskats 2025.docx")
        self.page.wait_for_selector(".book", timeout=90_000)
        self.until(lambda s: s["status"] == "done", "a workbook")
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

    def do_choices(self):
        """What a check looks for, on its page and on the result"""
        self.home()
        self.page.locator("input[name=mode][value=check]").evaluate("x => x.click()")
        self.page.wait_for_selector(".picks")
        self.click(".ready-side .btn", 0, 900)
        s = self.until(lambda s: s["audit"], "the example is checked")
        self.must(len(s["audit"]["findings"]) == 6, "six mistakes in the example")
        self.home()
        self.page.locator("input[name=mode][value=check]").evaluate("x => x.click()")
        self.page.wait_for_selector(".picks")
        self.must(self.page.locator(".recent li").count() >= 1, "the last checks stand below")
        for n in range(4):
            self.click(".pick", n, 60)
        self.must(self.page.locator(".pick[data-on]").count() == 1, "one tick is left")
        self.page.set_input_files(".slot .drop input >> nth=0", str(self.files["Report.docx"]))
        field = self.page.locator(".own-words input")
        field.nth(0).fill("Nobody at all; the")
        self.key("Enter")
        self.must(self.page.locator(".word").count() == 2, "two words at once")
        self.click(".word button", 0)
        field.nth(1).fill("not in this report")
        self.click(".start-go .btn.primary", 0, 900)
        s = self.until(lambda s: s["audit"], "a check with own words")
        kinds = {f["title"] for f in s["audit"]["findings"]}
        self.must(s["audit"]["asked"]["rules"] == ["typing"] and {"This should not be in it", "This is missing"} <= kinds, "only what was chosen is looked for")
        self.click(".other-look summary")
        self.must(not self.page.locator(".other-look .btn.primary").is_enabled(), "nothing new to look for")
        self.click(".other-look .pick", 0)
        self.click(".word button", 0)
        self.click(".other-look .btn.primary", 0, 900)
        self.until(lambda s: s["audit"]["asked"]["rules"] == ["sums", "typing"] and not s["audit"]["asked"]["gone"], "checked again")
        self.click(".check-top .link")
        self.page.locator("input[name=mode][value=check]").evaluate("x => x.click()")
        self.page.wait_for_selector(".picks")
        self.must(self.page.locator(".pick[data-on]").count() == 1, "the ticks are remembered")
        for n in range(4):
            self.click(".pick", n, 60)
        self.page.locator("input[name=mode][value=compare]").evaluate("x => x.click()")
        self.page.wait_for_selector(".slots-swap")
        self.must(self.page.locator(".slot .start-name").count() == 1, "the file is still there")
        self.click(".slot .start-file .icon-btn")
        self.page.set_input_files(".slot .drop input >> nth=1", str(self.files["Report.docx"]))
        self.rest(400)
        self.must(self.page.locator(".slot").nth(1).locator(".start-name").count() == 1, "the newer file stays on the right")
        self.click(".slots-swap")
        self.must(self.page.locator(".slot").nth(0).locator(".start-name").count() == 1, "and changes the side")
        self.click(".ready h1")
        self.page.set_input_files(".slot .drop input >> nth=0", str(self.files["Report draft.docx"]))
        self.click(".pick", 1, 200)
        self.click(".start-go .btn.primary", 0, 900)
        s = self.until(lambda s: s["audit"], "a comparison of amounts")
        self.must(s["audit"]["names"] == ["Report.docx", "Report draft.docx"] and self.page.locator(".compare-tabs .seg label").count() == 1, "only amounts, in this order")
        self.click(".other-look summary")
        self.click(".other-look .pick", 1, 200)
        self.click(".other-look .btn.primary", 0, 900)
        self.until(lambda s: s["audit"]["asked"]["texts"], "and the sentences too")
        self.go("bank")
        self.click(".job-facts .btn", 0, 900)
        self.must(self.page.locator(".start-file, .start-files li").count() == 1, "an example file for a bank statement")

    def do_contradictions(self):
        self.go("check", "Contradictions.docx")
        self.page.wait_for_selector(".check-list", timeout=90_000)
        self.must(not self.page.locator(".clash").count(), "nobody reads the text without being asked")
        self.click(".closer .btn", 0, 700)
        s = self.until(lambda s: s["audit"] and s["audit"]["read"], "the AI reads the text")
        hints = [f for f in s["audit"]["findings"] if f["level"] == "maybe"]
        self.must(len(hints) >= 3 and self.page.locator(".clash").count() == len(hints), "places that contradict each other")
        for n in (0, 1):                                        # both places of a pair can be looked up
            self.click(".clash button", n, 900)
            self.must(self.page.locator(".clash button").nth(n).get_attribute("aria-pressed") == "true" and self.page.locator(".check-mark[data-on]").count() == 1, f"place {n + 1} of a pair is marked")
        self.see("check, contradictions")
        self.big()
        self.click(".check-okay", 0, 700)
        self.until(lambda s: len([f for f in s["audit"]["findings"] if f["level"] == "maybe"]) == len(hints) - 1, "a hint is left out")
        self.click(".clash button", 0, 500)
        field = self.page.locator(".fix textarea").first
        self.must("no loans" in field.input_value(), "the sentence can be corrected")
        field.fill("The company has one loan.")
        self.click(".fix button[type=submit]", 0, 700)
        s = self.until(lambda s: s["audit"].get("fixes"), "a sentence is corrected")
        self.must(not any(f["level"] == "maybe" for f in s["audit"]["findings"]), "and disagrees no more")
        self.go("check", "Lamp.pdf")
        self.page.wait_for_selector(".clash", timeout=90_000)
        self.click(".clash button", 1, 900)
        self.must(self.page.locator(".check-mark[data-on]").count() == 1, "the part is marked in the drawing")
        self.click(".closer .btn", 0, 700)
        self.until(lambda s: s["audit"] and any(f["level"] == "maybe" for f in s["audit"]["findings"]), "the AI reads the other notes")
        self.see("check, a circuit diagram")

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

    def do_receipts(self):
        s = self.office("receipts", "Receipts.pdf", "Receipt.pdf")
        n = len(s["helper"]["rows"])
        self.click(".helper-table td button", 1)
        self.page.keyboard.type("Corner Shop")
        self.key("Enter")
        self.until(lambda x: "Corner Shop" in str(x["helper"]["rows"]), "another shop")
        self.back(s, "shop")
        pick = self.page.locator(".helper-table select").first
        pick.select_option(index=1 if pick.evaluate("e => e.selectedIndex") == 3 else 3)
        self.until(lambda x: x["helper"]["rows"][0]["category"] != s["helper"]["rows"][0]["category"], "another category for a receipt")
        self.click(".helper-table .icon-btn", 0)
        self.until(lambda x: len(x["helper"]["rows"]) == n - 1, "a receipt removed")

    def do_accounts(self):
        s = self.office("accounts", "Statement.csv", "Invoice 1.docx")
        rows = lambda x: x["helper"]["rows"]                    # noqa: E731
        first = self.page.locator(".office-account select").first
        first.focus()
        self.rest(300)
        values = first.evaluate("e => [...e.options].map((o) => o.value)")
        self.must(len(values) > 9, f"all accounts can be chosen, {values[:5]}")
        first.select_option(value=next(v for v in values if v and v != rows(s)[0]["account"]))
        self.until(lambda x: rows(x)[0]["account"] != rows(s)[0]["account"] and rows(x)[0]["ok"], "another account")
        if self.page.locator(".office-top .btn.primary").is_enabled():      # Klade remembers what was confirmed in the language before
            self.click(".office-top .btn.primary")
        self.until(lambda x: all(r["ok"] for r in rows(x) if r["account"]), "all accounts confirmed")
        self.click(".office-side", 0)
        self.until(lambda x: [r["side"] for r in rows(x)] != [r["side"] for r in rows(s)], "bought becomes sold")
        self.click(".office-fixed summary")
        bank = self.page.locator(".office-fixed select").first
        bank.focus()
        self.rest(300)
        bank.select_option(index=2 if bank.evaluate("e => e.selectedIndex") != 2 else 3)
        self.until(lambda x: x["helper"]["fixed"]["bank"] != s["helper"]["fixed"]["bank"], "another bank account")

    def do_calc(self):
        s = self.office("calc", "Salaries 2027-01.xlsx")
        h = lambda x: x["helper"]                               # noqa: E731
        self.must(h(s)["calc"] == "salary" and h(s)["day"] == "2027-01-01" and h(s)["count"] == 5, "a list of salaries is calculated at once, for its month")
        self.write(".calc input[type=month]", "2026-12", end="Enter")
        self.until(lambda x: h(x)["day"] == "2026-12-01" and h(x)["sums"] != h(s)["sums"], "another month has other rates")
        self.back(s, "month")
        pick = self.page.locator(".calc-part select", has=self.page.locator("option[value=value]"))
        pick.nth(1).select_option("value")
        self.rest(200)
        self.page.keyboard.type("1")
        self.key("Enter")
        self.until(lambda x: next(f for f in h(x)["fields"] if f["id"] == "children")["value"] == "1", "one dependant for all rows")
        self.write(".calc-rates input", "11", end="Enter")
        self.until(lambda x: any(r["how"] == "own" and r["value"] == 11 for r in h(x)["rates"]), "an own rate")
        self.click(".calc-rates button.link", 0)
        self.until(lambda x: not any(r["how"] == "own" for r in h(x)["rates"]), "back to the official rate")
        self.page.locator(".calc-new input").first.fill("With 5% more")
        self.page.locator(".calc-new input").nth(1).click()
        self.click(".calc-names button", 2)
        self.page.keyboard.type(" * 1.05")
        self.key("Enter")
        self.until(lambda x: h(x)["own"] == [{"name": "With 5% more", "formula": "[Gross salary] * 1.05", "kind": "money"}], "an own column, the name put in with a click")
        self.page.locator(".calc-side select").last.select_option("1")
        self.until(lambda x: h(x)["by"] == 1, "totals by department")
        self.page.locator(".calc-new input").nth(1).fill("[Nothing] * 2")
        self.key("Enter")
        self.page.wait_for_selector(".notice[data-tone=error]", timeout=8000)
        self.click(".calc-own .icon-btn", 0)
        self.until(lambda x: h(x)["own"] == [], "the own column is gone")
        self.page.locator(".calc-which").select_option("vat")
        x = self.until(lambda x: h(x)["calc"] == "vat", "another calculation")
        self.must(h(x)["missing"] == ["amount"] and self.page.locator(".calc-part[data-missing]").count() == 1, "the missing column is marked")
        self.page.locator(".calc-part[data-missing] select").select_option("c2")
        self.until(lambda x: h(x)["sums"] and h(x)["sums"][0]["value"] == 1276.91, "VAT of the chosen column")
        self.go("calc", "Sales.csv")
        self.page.wait_for_selector(".calc-list button", timeout=30_000)
        self.click(".calc-list button", 11)
        self.until(lambda x: h(x)["calc"] == "compare", "a calculation chosen from the list")

    def do_pay(self):
        s = self.office("pay", "Payments.xlsx")
        h = lambda x: x["helper"]                               # noqa: E731
        side = self.page.locator(".calc-side input")
        for n in (0, 1):                                        # another part of the walk may have filled it in already
            side.nth(n).fill("")
            self.key("Enter")
        s = self.until(lambda x: h(x)["wrong"] == ["name", "iban"], "who pays is asked for")
        self.must(h(s)["kind"] == "salary" and s["result"] is None and self.page.locator(".calc-side [data-missing]").count() == 2, "both fields are marked")
        side.nth(0).fill("Harbour Ltd")
        side.nth(1).fill("LV44 HABA 0551 0000 0000 1")
        self.key("Enter")
        s = self.until(lambda x: x["result"] and h(x)["payer"]["bic"] == "HABALV22", "the file is there, and the bank is known")
        self.must(h(s)["count"] == 3 and h(s)["stopped"] == 1 and h(s)["total"] == 2865.69, "the payment with a typing mistake is not in the file")
        wrong = self.page.locator("td[data-why] input")
        wrong.first.fill("LV73HABA0551000000077")
        self.key("Enter")
        self.rest(700)
        self.must(self.state()["helper"]["stopped"] == 1, "a wrong account stays out")
        wrong.first.fill("LV17HABA0551000000099")
        self.key("Enter")
        self.until(lambda x: h(x)["count"] == 4 and h(x)["total"] == 3665.82, "the repaired account is in the file")
        self.click(".ledger-pay input[type=checkbox]", 0)
        self.until(lambda x: h(x)["count"] == 3, "a payment left out")
        self.click(".helper-undo")
        self.until(lambda x: h(x)["count"] == 4, "and in again")
        self.click(".calc-side .seg label", 1)
        self.until(lambda x: h(x)["kind"] == "bills" and not h(x)["one"], "bills instead of salaries")
        self.click(".ledger-tick input", 1)
        self.until(lambda x: h(x)["old"], "the older format")
        self.page.locator(".calc-side select").nth(2).select_option("-1")
        self.until(lambda x: h(x)["lacking"] == ["amount"] and x["result"] is None, "without the amount there is no file")

    def do_slips(self):
        s = self.office("slips", "Salaries 2027-01.xlsx")
        h = lambda x: x["helper"]                               # noqa: E731
        self.must(h(s)["count"] == 5 and h(s)["calc"]["day"] == "2027-01-01" and s["result"]["filename"].endswith(" 2027-01.pdf"), "a payslip for everybody at once")
        self.page.locator(".calc-side input").first.fill("Harbour Ltd")
        self.key("Enter")
        self.until(lambda x: h(x)["firm"]["name"] == "Harbour Ltd", "the name of the company")
        self.click(".ledger-slips input[type=checkbox]", 1)
        self.until(lambda x: h(x)["count"] == 4, "one person gets none")
        self.click(".calc-side .seg label", 2)
        self.until(lambda x: h(x)["lang"] == "ru", "payslips in Russian")
        self.write(".calc input[type=month]", "2026-12", end="Enter")
        self.until(lambda x: h(x)["calc"]["day"] == "2026-12-01", "another month")
        self.page.locator(".calc-which").select_option("hours")
        self.until(lambda x: h(x)["calc"]["calc"] == "hours" and h(x)["calc"]["missing"], "pay by hours, and what is missing")

    def do_balance(self):
        s = self.office("balance", "Account card.xlsx")
        h = lambda x: x["helper"]                               # noqa: E731
        self.must([p["after"] for p in h(s)["partners"]] == [121, -39.5, 0] and h(s)["count"] == 3, "the balance of every partner")
        self.page.locator("td .ledger-sum").nth(1).fill("50")
        self.key("Enter")
        self.until(lambda x: h(x)["partners"][1]["after"] == 10.5, "an amount from before")
        self.back(s, "amount")
        self.click(".helper-table td .link", 0)
        self.until(lambda x: h(x)["count"] == 1, "a statement for one")
        self.click(".calc-result > .note .link", 0)
        self.until(lambda x: h(x)["count"] == 3, "and for all of them")
        self.click(".calc-side .seg label", 1)
        self.until(lambda x: not h(x)["sells"], "suppliers instead of customers")
        self.click(".ledger-tick input", 0)
        self.until(lambda x: h(x)["theirs"], "columns for the partner")
        s = self.office("balance", "Ledger.xlsx", "Statement.csv")
        n = len(h(s)["loose"])
        self.page.locator(".ledger-loose summary").click()
        self.page.locator(".ledger-loose select").first.select_option("1")
        self.until(lambda x: len(h(x)["loose"]) == n - 1, "a payment gets its partner")

    def do_partners(self):
        s = self.office("partners", "Partners.xlsx")
        h = lambda x: x["helper"]                               # noqa: E731
        self.must([r["how"] for r in h(s)["rows"]] == ["open", "open", "open", "bad"] and not h(s)["day"], "typing mistakes are seen, nobody was asked")
        self.click(".ledger-partners .btn.primary")
        s = self.until(lambda x: h(x)["day"], "the registers were asked")
        self.must([r["how"] for r in h(s)["rows"]] == ["good", "look", "good", "bad"], "what they say")
        self.page.locator(".ledger-iban").nth(3).fill("40003999003")
        self.key("Enter")
        self.until(lambda x: h(x)["rows"][3]["how"] == "open", "a repaired number is asked again")
        self.click(".helper-table .icon-btn", 1)
        self.until(lambda x: len(h(x)["rows"]) == 3, "a partner removed")

    def do_explain(self):
        s = self.office("explain", "Gada pārskats 2025.docx")
        parts = lambda x: x["helper"]["parts"]                  # noqa: E731
        self.click(".office-bridge button", 0)
        self.must(self.page.locator(".office-bridge [aria-pressed=true]").count() == 1, "a line of the result is marked")
        self.click(".office-part .link", 0)
        self.page.locator(".office-part textarea").fill("We rent boats.")
        self.click(".office-part .btn.primary")
        self.until(lambda x: "We rent boats." in str(parts(x)), "own words in the management report")
        self.click(".office-part .link:last-child", 1)
        self.until(lambda x: parts(x)[1]["off"] != parts(s)[1]["off"], "a part is left out")
        self.click(".helper-undo")
        self.until(lambda x: parts(x)[1]["off"] == parts(s)[1]["off"], "the part is back")

    def do_contract(self):
        s = self.office("contract", "Rent contract.docx")
        whys = sum(bool(r["whys"]) for r in s["helper"]["rows"])
        self.must(whys, "something in the contract is worth a look")
        self.click(".office-clause .link", 0)
        self.until(lambda x: sum(bool(r["whys"]) for r in x["helper"]["rows"]) == whys - 1, "this is fine")
        self.click(".office-clause .helper-tick, .office-clause [role=checkbox], .office-clause input[type=checkbox]", 0)
        self.until(lambda x: any(r["off"] for r in x["helper"]["rows"]), "a clause is left out")
        self.click(".helper-tabs label", 1)
        self.click(".office-clause .talk-place", 0)
        self.must(self.page.locator(".office-clause .talk-place[aria-pressed=true]").count() == 1, "the sentence is shown on the page")

    def do_word(self):
        s = self.office("word", "Report.pdf")
        self.must(s["result"]["kind"] == "docx" and s["helper"]["beside"], "a PDF as a Word file, both side by side")
        self.click(".paper-bar .seg label", 1)
        self.until(lambda x: x["helper"]["simple"] and x["version"] > s["version"], "a plain Word file")
        self.back(s, "a plain Word file")

    def do_digest(self):
        s = self.office("digest", "Report.docx", "Contract.docx")
        used = s["helper"]["used"]
        self.click(".paper-bar .seg label", 0)
        self.until(lambda x: x["helper"]["used"] == 5 < used, "a shorter summary")
        self.click(".office-clause input[type=checkbox]", 0)
        self.until(lambda x: x["helper"]["used"] != 5 or not x["helper"]["rows"][0]["on"], "a point is left out")
        self.must(self.page.locator(".office-clause[data-off]").count() == 1, "the point stays where it was, so it can come back")
        self.click(".office-clause:not([data-off]) .line-text", 0)
        self.key("Control+a")
        self.page.keyboard.type("Words of my own here")
        self.key("Enter")
        self.until(lambda x: any(r["text"] == "Words of my own here" and r["on"] for r in x["helper"]["rows"]), "own words in a summary")
        self.page.locator(".paper-area").first.fill("All in one sentence.")
        self.key("Tab")
        self.until(lambda x: x["helper"]["short"] == "All in one sentence.", "own words at the top")
        self.page.locator(".paper-tongue select").select_option("Latvian")
        self.until(lambda x: x["helper"]["language"] == "Latvian", "another language")

    def do_minutes(self):
        s = self.office("minutes", "Meeting.txt")
        self.must(len(s["helper"]["tasks"]) == 3 and "ics" in s["helper"]["extra"], "tasks and their dates")
        self.must("Invented" not in s["helper"]["people"], "a name that is not in the notes")
        self.write(".paper-about [data-missing] input", "Peter Smith", end="Tab")
        x = self.until(lambda x: x["helper"]["secretary"] == "Peter Smith", "the gap is filled")
        self.must(x["helper"]["gaps"] == s["helper"]["gaps"] - 1, "one gap less")
        self.click(".calc-box > .btn.ghost", 2)
        self.until(lambda x: len(x["helper"]["tasks"]) == 4, "one more task")
        self.page.locator(".paper-item textarea").last.fill("Paint the office")
        self.key("Tab")
        self.write(".paper-who input", "Laura", n=6, end="Tab")
        self.write(".paper-who input", "15.02.2026", n=7, end="Tab")
        self.until(lambda x: [x["helper"]["tasks"][3][k] for k in ("what", "who", "day")] == ["Paint the office", "Laura", "2026-02-15"], "what, who and until when")
        self.click(".paper-item > input[type=checkbox]", 0)
        self.until(lambda x: x["helper"]["topics"][0]["off"], "a topic is left out")

    def do_swap(self):
        self.office("swap", "Address 2025.docx", "Address.xlsx")
        self.write(".paper-pair input", "Jūras iela 1", end="Tab")
        self.write(".paper-pair input", "Brīvības iela 25", n=1, end="Tab")
        s = self.until(lambda x: x["helper"]["count"] == 6, "the new address in both files")
        self.must(s["result"]["kind"] == "zip" and "xlsx" in s["helper"]["extra"], "both files and a list of the changes")
        self.click(".paper-swap .helper-changes .helper-tick", 0)
        self.until(lambda x: x["helper"]["count"] == 5, "one place stays as it was")
        self.write(".paper-own input", "Brīvības ielā 25", end="Tab")
        self.until(lambda x: any(r["akin"] and not r["off"] and r["new"] == "Brīvības ielā 25" for r in x["helper"]["rows"]), "another ending with words of its own")
        self.click(".calc-box > .btn.ghost", 0)
        self.write(".paper-pair input", "2025", n=2, end="Tab")
        self.write(".paper-pair input", "2026", n=3, end="Tab")
        x = self.until(lambda x: any(r["number"] for r in x["helper"]["rows"]), "a year in a cell")
        self.must(all(r["off"] for r in x["helper"]["rows"] if r["number"]), "a number in a cell waits for a tick")
        self.click(".paper-pair .icon-btn", 1)
        self.until(lambda x: len(x["helper"]["pairs"]) == 1, "a change is taken back")
        self.click(".calc-box > .helper-tick", 0)
        self.until(lambda x: not x["helper"]["whole"] and "Jūras iela 11" in str([r["old"] + r["after"] for r in x["helper"]["rows"]]), "parts of words too")

    def do_hours(self):
        self.go("hours")
        self.page.wait_for_selector(".hours")
        s = self.until(lambda x: x["mode"] == "hours", "a timesheet without a file")
        if not s["helper"]["people"]:
            self.write(".hours-first textarea", "Anna Miller\nPeter Smith", end="")
            self.click(".hours-first .btn", 0)
        self.until(lambda x: x["helper"]["people"] and x["result"], "the people, and a file at once")
        before = self.page.locator(".hours-month b").inner_text()
        self.click(".hours-month .icon-btn", 1, 700)
        self.must(self.page.locator(".hours-month b").inner_text() != before, "the next month")
        s = self.state()
        day = next(d["d"] for d in s["helper"]["days"] if d["kind"] == "work" and s["helper"]["days"][d["d"]]["kind"] == "work")
        self.click(f".hours-grid tbody tr:first-child td:nth-child({day + 2}) button")
        self.page.keyboard.type("10")
        self.key("Tab")
        self.page.keyboard.type("6")
        self.key("Enter")
        x = self.until(lambda x: x["helper"]["people"][0]["cells"][day - 1]["v"] == "10" and x["helper"]["people"][0]["cells"][day]["v"] == "6", "hours typed one after the other")
        self.must(x["helper"]["people"][0]["overtime"] == 2 and x["helper"]["people"][0]["hours"] == s["helper"]["people"][0]["hours"], "two hours more, two hours less")
        self.key("Escape")
        month = x["helper"]["month"]
        self.page.locator(".hours-two select").first.select_option("1")
        self.page.locator(".hours-two select").nth(1).select_option("sick")
        self.page.locator(".hours-two input").first.fill(f"{month}-05")
        self.page.locator(".hours-two input").nth(1).fill(f"{month}-08")
        self.click(".hours-more form .btn")
        self.until(lambda x: x["helper"]["people"][1]["sick"][1] >= 3, "somebody was ill")
        self.click(".hours-tools .icon-btn", 0)
        self.until(lambda x: not any(c["own"] for c in x["helper"]["people"][0]["cells"]), "everything as planned again")
        self.click(f".hours-grid thead th:nth-child({day + 2}) button")
        x = self.until(lambda x: x["helper"]["days"][day - 1]["moved"], "a day that is free")
        self.must(x["helper"]["workdays"] == s["helper"]["workdays"] - 1, "one working day less")
        self.write(".hours-night input", "12", end="Tab")
        self.until(lambda x: x["helper"]["people"][0]["night"] == 12, "night hours")
        self.must({"pdf"} <= set(self.state()["helper"]["extra"]), "a PDF to sign")

    def do_join(self):
        s = self.office("join", "Ledger.xlsx", "Supplier.csv")
        self.must(s["helper"]["count"] == sum(t["rows"] for t in s["helper"]["tables"] if not t["off"]), "every row of both files")
        self.click(".join-files input", 1)
        x = self.until(lambda x: x["helper"]["tables"][1]["off"], "one file is left out")
        self.back(s, "both files again")
        self.click(".join-columns .line-text", 0)
        self.page.locator(".line-field").fill("Day")
        self.key("Enter")
        self.until(lambda x: x["helper"]["columns"][0]["name"] == "Day", "another name for a column")
        self.page.locator(".calc-side select").first.select_option(index=1)
        x = self.until(lambda x: x["helper"]["by"] is not None and len(x["helper"]["sums"]) == 2, "sums by a column")
        self.page.locator(".calc-side select").nth(1).select_option(index=1)
        self.until(lambda x: x["helper"]["order"] is not None, "sorted")
        n = len(x["helper"]["columns"])
        self.click(".join-columns input[type=checkbox]", n - 1)
        self.until(lambda x: x["helper"]["columns"][n - 1]["off"], "a column is left out")

    def do_stamp(self):
        s = self.office("stamp", "Report.pdf")
        self.must([bool(p) for p in s["helper"]["places"]] == [False] * (len(s["helper"]["places"]) - 1) + [True], "the stamp is on the last page")
        self.page.wait_for_selector(".stamp-handle")
        self.rest(900)
        box = self.page.locator(".stamp-handle").first.bounding_box()
        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + 6)
        self.page.mouse.down()
        self.page.mouse.move(box["x"] - 90, box["y"] - 120, steps=5)
        self.page.mouse.up()
        x = self.until(lambda x: x["helper"]["stamp"]["at"], "pulled to another place")
        self.must(x["helper"]["places"][-1][0][1] < s["helper"]["places"][-1][0][1] and x["helper"]["places"][-1][0][2] < s["helper"]["places"][-1][0][2], "to the left and up")
        self.page.locator(".calc-which").select_option("paid")
        self.until(lambda x: x["helper"]["stamp"]["kind"] == "paid", "another stamp")
        self.click(".stamp-colors button", 1)
        self.until(lambda x: x["helper"]["stamp"]["color"] == "red", "in red")
        self.write("[id$='-text']", "PAID\nTHANK YOU", end="")
        self.page.locator("[id$='-text']").blur()
        self.until(lambda x: x["helper"]["text"] == "PAID\nTHANK YOU", "own words")
        self.page.locator(".stamp-pages select").first.select_option("all")
        self.until(lambda x: x["helper"]["count"] == len(x["helper"]["places"]), "on every page")
        self.click(".stamp-head input", -1)
        self.until(lambda x: x["helper"]["water"]["on"] and all(p[0][0] == "water" for p in x["helper"]["places"]), "a watermark below the stamp")

    def do_find(self):
        folder = next(iter(self.files.values())).parent
        self.go("find")
        self.write(".find-folder input", str(folder), end="")
        self.write(".find-form > .field input", "HT-77", n=1, end="")
        self.page.locator(".find-form .ledger-tick input").uncheck()
        self.key("Enter") if self.page.locator(".helper-setup .btn.primary").is_disabled() else self.click(".helper-setup .btn.primary")
        s = self.until(lambda x: x["mode"] == "find" and x["helper"], "a folder is read")
        self.must({"Ledger.xlsx", "Invoice 1.docx"} <= {h["name"] for h in s["helper"]["hits"]}, "the invoice and the list")
        self.write(".find-bar input", "1500,00")
        self.until(lambda x: x["helper"]["query"] == "1500,00" and "Statement.csv" in [h["name"] for h in x["helper"]["hits"]] and "Report.docx" not in str(x["helper"]["hits"]), "an amount")
        self.write(".find-bar input", "no such word anywhere")
        self.until(lambda x: x["helper"]["count"] == 0 and x["result"] is None, "nothing is found")
        self.must(self.page.locator(".find-none").count() == 1, "the window says so")

    def do_form(self):
        s = self.office("form", "Form.docx", "About us.docx")
        self.write(".office-form input:not([type=checkbox])", "Words of my own", end="Enter")
        x = self.until(lambda x: "Words of my own" in str(x["helper"]["fields"]), "own words in a form")
        self.must(x["helper"]["filled"] >= s["helper"]["filled"], "the count of filled places")
        if self.page.locator(".office-form .helper-tick").count():
            self.click(".office-form .helper-tick", 0)
            self.until(lambda y: [f["value"] for f in y["helper"]["fields"] if f["kind"] == "tick"] != [f["value"] for f in s["helper"]["fields"] if f["kind"] == "tick"], "a tick in a form")

    def do_names(self):
        s = self.office("names", "Invoice 1.docx", "Receipt.pdf", "Contract.docx")
        self.click(".helper-table td button", 0)
        self.key("Control+a")
        self.page.keyboard.type("My own name")
        self.key("Enter")
        self.until(lambda x: x["helper"]["rows"][0]["name"].startswith("My own name."), "a name by hand, with its ending")
        self.click(".office-names .seg label", 2)
        self.until(lambda x: x["helper"]["folder"] == "month" and x["helper"]["folders"], "folders by month")
        self.click(".office-chips label", 0)
        self.until(lambda x: x["helper"]["parts"] != s["helper"]["parts"], "names without the date")
        self.click(".helper-table tbody tr:last-child td:last-child label, .helper-table tbody tr:last-child td:last-child input", 0)
        self.until(lambda x: any(r["off"] for r in x["helper"]["rows"]), "one file keeps its name")

    def do_mail(self):
        s = self.office("mail", "Mail.eml")
        self.page.locator(".office-draft").fill("Dear Anna,\n\nyes, we agree.\n\nPeter")
        self.page.locator(".office-draft").blur()
        self.until(lambda x: "yes, we agree" in x["helper"]["text"], "own words in an answer")
        self.click(".office-mail .row .seg label", 1)
        self.until(lambda x: x["helper"]["tone"] == "short" and x["version"] > s["version"] + 1, "a shorter answer")
        self.write(".office-mail .talk-form textarea", "Only after Wednesday")
        self.until(lambda x: x["version"] > s["version"] + 2, "written again with a wish")

    def do_just_say_it(self):
        self.home()
        self.drop("Contract.docx")
        self.write(".say input", "hide the names, then translate it into Latvian", ms=800)
        self.page.wait_for_selector(".say-plan li")
        self.must(self.page.locator(".say-plan li").count() == 2, "two steps")
        self.click(".say-plan .btn.primary")
        self.page.wait_for_selector(".steps li:last-child[data-state=done]", timeout=90_000)
        self.page.wait_for_selector(".check-top", timeout=90_000)
        s = self.until(lambda s: s["status"] == "done", "both steps are done")
        self.must(s["mode"] == "proof" and "Anna Miller" not in str(s["helper"]["items"]), "the second step works with the file of the first")
        self.click(".steps li button", 0, 900)
        self.must(self.page.locator(".hide-row").count(), "the first step opens again")

    def do_chat_in_jobs(self):
        """The same chat beside the office jobs: it changes something, it takes it back, it counts."""
        s = self.office("invoices", "Invoice 2.docx", "Invoice 1.docx", "Invoice.xml")
        if not self.page.locator(".chat textarea").is_visible():
            self.click(".chat-toggle")
        for k, (text, right) in enumerate((("Sort them by total", lambda x: x["chat"][-1]["done"] and str(x["helper"]["rows"]) != str(s["helper"]["rows"])), ("undo", lambda x: str(x["helper"]["rows"]) == str(s["helper"]["rows"])),
                                           ("How much is it together?", lambda x: re.search(r"\d", str(x["chat"][-1]["done"]) + str(x["chat"][-1].get("answer")))), ("Take out the second one", lambda x: len(x["helper"]["rows"]) == 2)), 1):
            self.write(".chat textarea", text)
            self.until(lambda x: len(x["chat"]) >= k and right(x), f"chat beside a job: {text}", 40)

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

    def do_what_jobs_do(self):
        """The card beside every job of the first page, in a wide and in a narrow window"""
        for size in ((2560, 1390), (1280, 720)):
            self.home()
            self.page.set_viewport_size({"width": size[0], "height": size[1]})
            doors = self.page.locator(".jobs li")
            self.must(self.page.evaluate("document.querySelector('.jobs').getBoundingClientRect().bottom <= innerHeight"), f"all jobs fit into a window of {size[0]} x {size[1]} without scrolling")
            for k in range(doors.count()):
                self.page.mouse.move(5, 5)
                doors.nth(k).scroll_into_view_if_needed()
                self.rest(150)                                  # scrolling closes the card
                doors.nth(k).hover()
                name = doors.nth(k).locator("b").inner_text().split("\n")[0]
                try:
                    self.page.wait_for_function("(n) => { const c = document.querySelector('.job-card'); return c && c.style.visibility !== 'hidden' && c.querySelector('b').textContent === n }", arg=name, timeout=4000)
                except Exception:                               # noqa: BLE001
                    self.note(f"did not work | the card of {name}")
                    continue
                b, d = (self.page.locator(x).nth(n).bounding_box() for x, n in ((".job-card", 0), (".jobs li", k)))
                self.must(b["x"] >= 0 and b["y"] >= 0 and b["x"] + b["width"] <= size[0] and b["y"] + b["height"] <= size[1], f"the card of {name} fits into the window")
                self.must(b["x"] >= d["x"] + d["width"] or b["x"] + b["width"] <= d["x"], f"the card of {name} leaves its job free")
                if self.shots and k in (0, 12, 27):
                    self.page.screenshot(path=self.shots / f"card {k} {self.lang} {size[0]}.png")
            self.report(self.page.evaluate(self.look, {"quick": False}))
            self.key("Escape")
            self.must(not self.page.locator(".job-card").count(), "Esc closes the card")
        self.home()
        self.drop("Statement.csv")
        self.page.locator(".jobs li", has=self.page.locator("button:disabled")).first.hover()
        self.page.wait_for_selector(".job-card-warn", timeout=4000)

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
        self.page.locator("dialog[open] input[type=password]").first.fill("")
        if not self.page.locator("dialog[open] .adv[open]").count():
            self.click("dialog[open] .adv summary")
        self.page.locator("dialog[open] .adv select").select_option("custom")
        self.page.locator("dialog[open] .adv input").nth(1).fill("127.0.0.1:8000")
        self.click("dialog[open] fieldset .btn.ghost", 0, 900)
        self.must("played-model:Q4_K_M" in self.page.locator("dialog[open] .notice[data-tone=ok]").first.inner_text(), "the check says which model the own server runs")
        self.must(not self.page.locator("dialog[open] .adv input").nth(0).input_value(), "the model stays open, so another one can run there tomorrow")
        self.see("settings, own server", scroll=False)
        self.big()
        self.click("dialog[open] .seg label", 1)
        self.key("Escape", ms=500)
        self.must(not self.page.locator("dialog[open]").count(), "Escape closes the settings")
