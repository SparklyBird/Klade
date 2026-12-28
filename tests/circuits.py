"""Draws circuit diagrams as PDF the way programs for electronics do, for the tests and the examples. All of it is invented."""
from reportlab.pdfgen.canvas import Canvas

RED, GREEN, BLUE, INK = (0.63, 0, 0), (0, 0.53, 0), (0, 0, 0.6), (0, 0, 0)


class Board:
    """y goes down, like in the drawings. words_first: whether names are written before their symbol is drawn. ports: supply as flags"""

    def __init__(self, path, size=(840, 594), words_first=False, one_color=False, rounded=False):
        self.c, self.high = Canvas(str(path), pagesize=size), size[1]
        self.size, self.first, self.rounded, self.wires, self.parts = size, words_first, rounded, GREEN if not one_color else RED, RED
        self.c.setTitle("")
        self.sheet()

    def sheet(self):
        self.c.setLineWidth(0.72)
        for d in (4, 12):
            self.box(d, d, self.size[0] - 2 * d, self.size[1] - 2 * d)

    def page(self):
        self.c.showPage()
        self.sheet()

    def save(self):
        self.c.save()

    # ── lines ────────────────────────────────────────────────────────────────────────────────────
    def line(self, *spots, color=None):
        self.c.setStrokeColorRGB(*(color or self.parts))
        for (x0, y0), (x1, y1) in zip(spots, spots[1:]):
            self.c.line(x0, self.high - y0, x1, self.high - y1)

    def wire(self, *spots):
        self.line(*spots, color=self.wires)

    def box(self, x, y, w, h):
        self.c.setStrokeColorRGB(*self.parts)
        (self.c.roundRect if self.__dict__.get("rounded") and w < 300 else lambda *a, **k: self.c.rect(*a[:4], **k))(x, self.high - y - h, w, h, 2, stroke=1, fill=0)

    def shape(self, *spots):
        self.c.setStrokeColorRGB(*self.parts)
        p = self.c.beginPath()
        p.moveTo(spots[0][0], self.high - spots[0][1])
        for x, y in spots[1:]:
            p.lineTo(x, self.high - y)
        p.close()
        self.c.drawPath(p, stroke=1, fill=0)

    def dot(self, x, y):
        self.c.setFillColorRGB(0.8, 0, 0)
        self.c.circle(x, self.high - y, 1.8, stroke=0, fill=1)

    def cross(self, x, y):
        self.line((x - 3, y - 3), (x + 3, y + 3), color=(0.2, 0.8, 0.2))
        self.line((x - 3, y + 3), (x + 3, y - 3), color=(0.2, 0.8, 0.2))

    def text(self, x, y, text, color=INK, size=7, side="l", up=False):
        """y is the line the letters stand on"""
        self.c.setFillColorRGB(*color)
        self.c.setFont("Helvetica", size)
        self.c.saveState()
        self.c.translate(x, self.high - y)
        if up:
            self.c.rotate(90)
        {"l": self.c.drawString, "r": self.c.drawRightString, "c": self.c.drawCentredString}[side](0, 0, text)
        self.c.restoreState()

    def _both(self, words, symbol):
        for f in (words, symbol) if self.first else (symbol, words):
            f()

    # ── symbols ──────────────────────────────────────────────────────────────────────────────────
    def chip(self, ref, kind, x, y, w, left=(), right=(), bottom=(), step=10):
        """left, right: [(number, name)] from the top, None for a gap. Pins end 10 points outside."""
        high = step * max(len(left), len(right)) + 6
        where = {}

        def symbol():
            self.box(x, y, w, high)
            for some, edge, way in ((left, x, -1), (right, x + w, 1)):
                for i, pin in enumerate(some):
                    if pin is None:
                        continue
                    at = y + 8 + step * i
                    self.line((edge + 10 * way, at), (edge, at))
                    self.text(edge + 3 * way, at - 1, pin[0], side="r" if way < 0 else "l", size=6)
                    self.text(edge - 3 * way, at + 2.2, pin[1], side="l" if way < 0 else "r")
                    where[pin[0]] = edge + 10 * way, at
            for i, pin in enumerate(bottom):
                at = x + 14 + 14 * i
                self.line((at, y + high + 10), (at, y + high))
                self.text(at - 1, y + high + 8, pin[0], up=True, size=6)
                self.text(at + 2.2, y + high - 3, pin[1], up=True)
                where[pin[0]] = at, y + high + 10

        def words():
            self.text(x, y - 11, ref, BLUE)
            self.text(x, y - 3, kind, BLUE)
        self._both(words, symbol)
        return where

    def resistor(self, ref, value, x, y, upright=False):
        """From (x, y) 30 points to the right, or down"""
        def symbol():
            if upright:
                self.box(x - 3, y + 8, 6, 14)
                self.line((x, y), (x, y + 8))
                self.line((x, y + 22), (x, y + 30))
            else:
                self.box(x + 8, y - 3, 14, 6)
                self.line((x, y), (x + 8, y))
                self.line((x + 22, y), (x + 30, y))

        def words():
            self.text(*((x + 5, y + 14) if upright else (x + 8, y - 12)), ref, BLUE)
            self.text(*((x + 5, y + 22) if upright else (x + 8, y - 5)), value, BLUE)
        self._both(words, symbol)

    def capacitor(self, ref, value, x, y):
        """From (x, y) 24 points down"""
        def symbol():
            self.line((x, y), (x, y + 10))
            self.line((x - 6, y + 10), (x + 6, y + 10))
            self.line((x - 6, y + 13), (x + 6, y + 13))
            self.line((x, y + 13), (x, y + 24))

        def words():
            self.text(x + 8, y + 9, ref, BLUE)
            self.text(x + 8, y + 17, value, BLUE)
        self._both(words, symbol)

    def switch(self, ref, value, x, y):
        """From (x, y) 60 points to the right. Two halves that hardly touch"""
        def symbol():
            self.line((x, y), (x + 20, y))
            self.line((x + 40, y), (x + 60, y))
            self.line((x + 21, y - 6), (x + 38, y - 1))
            self.c.setStrokeColorRGB(*self.parts)
            for at in (x + 22, x + 38):
                self.c.circle(at, self.high - y, 2, stroke=1, fill=0)

        def words():
            self.text(x + 20, y - 20, ref, BLUE)
            self.text(x + 20, y - 12, value, BLUE)
        self._both(words, symbol)

    def light(self, name, kind, x, y):
        """From (x, y) 30 points down"""
        def symbol():
            self.line((x, y), (x, y + 10))
            self.shape((x - 5, y + 10), (x + 5, y + 10), (x, y + 19))
            self.line((x - 5, y + 19), (x + 5, y + 19))
            self.line((x, y + 19), (x, y + 30))

        def words():
            self.text(x + 9, y + 12, name, BLUE)
            self.text(x + 9, y + 20, kind, BLUE)
        self._both(words, symbol)

    def corner(self, title, **facts):
        """The letters and numbers around the drawing, and the table with its title"""
        wide, high = self.size
        for i, x in enumerate("ABCD"):
            for at in (6, wide - 10):
                self.text(at, high / 8 * (2 * i + 1), x)
        for i in range(1, 6):
            for at in (10.5, high - 5.5):
                self.text(wide / 10 * (2 * i - 1), at, str(i))
        self.c.setLineWidth(0.72)
        self.box(wide - 330, high - 72, 318, 60)
        self.line((wide - 330, high - 42), (wide - 12, high - 42), color=INK)
        self.text(wide - 326, high - 62, "TITLE:", size=8)
        self.text(wide - 316, high - 49, title, size=10)
        for i, (name, value) in enumerate(facts.items()):
            x, y = wide - 326 + 105 * (i % 3), high - 32 + 14 * (i // 3)
            self.text(x, y, name.replace("_", " ") + ":", size=8)
            self.text(x + 48, y, value, size=8)

    def ground(self, x, y, name="GND"):
        def symbol():
            self.line((x, y), (x, y + 8))
            for i, half in enumerate((8, 5.5, 3, 0.8)):
                self.line((x - half, y + 8 + 2 * i), (x + half, y + 8 + 2 * i))
        self._both(lambda: name and self.text(x, y + 23, name, BLUE, side="c"), symbol)

    def supply(self, x, y, name):
        def symbol():
            self.line((x, y), (x, y - 8))
            self.line((x - 5, y - 8), (x + 5, y - 8))
        self._both(lambda: self.text(x, y - 10, name, BLUE, side="c"), symbol)

    def port(self, x, y, name, way=1):
        """A flag at the end of a wire. way: 1 to the right, -1 to the left"""
        def symbol():
            self.shape((x, y), (x + 4 * way, y - 3.5), (x + 18 * way, y - 3.5), (x + 18 * way, y + 3.5), (x + 4 * way, y + 3.5))
        self._both(lambda: self.text(x + 20 * way, y + 2.4, name, BLUE, side="l" if way > 0 else "r"), symbol)

    def label(self, x, y, name, side="l"):
        """A name that stands on a wire"""
        self.text(x, y - 1.5, name, (0, 0, 1), side=side)


def door_sensor(path, ports=False, **style):
    """A small controller that watches a door and reports over a bus: two pages"""
    b = Board(path, **style)

    def net(x, y, name, way):
        if ports:
            b.wire((x, y), (x + 8 * way, y))
            b.port(x + 8 * way, y, name, way)
        else:
            b.wire((x, y), (x + 34 * way, y))
            b.label(x + (6 if way > 0 else -30), y, name)
    b.corner("Door sensor | controller", Rev="1.2", Date="2025-03-14", Sheet="1/2", Drawn_By="A. Miller")
    b.text(60, 60, "Door and controller", size=20)
    b.text(60, 470, "The switch at J1 closes when the door is shut. R1 keeps the input high.", size=9)
    b.text(60, 482, "SW1 does the same by hand,", size=9)
    b.text(60, 494, "for testing without a door.", size=9)
    b.line((560, 40), (560, 500), color=INK)                    # between two fields of the drawing
    b.text(600, 60, "Power", size=20)
    b.text(590, 330, "The light is on as long as there is power.", size=9)
    b.supply(640, 150, "+3V3")
    b.resistor("R4", "1k", 640, 150, upright=True)
    b.light("PWR", "TL-1206G", 640, 180)
    b.wire((640, 210), (640, 230))
    b.ground(640, 230)
    u1 = b.chip("U1", "MC808-QN", 240, 180, 110, [("1", "VCC"), ("2", "IN/PA0"), ("3", "LED"), ("4", "GND")], [("8", "TXD"), ("7", "RXD"), ("6", "DIR"), ("5", "NC")], [("9", "PAD")], step=14)
    j1 = b.chip("J1", "Door-2P", 60, 188, 40, right=[("1", "1"), ("2", "2")], step=14)
    x, y = u1["1"]
    b.wire((x, y), (200, y), (200, 140))
    b.supply(200, 140, "+3V3")
    b.wire((200, 150), (150, 150))
    b.dot(200, 150)
    b.resistor("R1", "10k", 150, 150, upright=True)             # from the supply to the input
    x, y = u1["2"]
    b.wire((x, y), (150, y), (150, 180))
    b.wire((150, y), j1["1"][:1] + (y,), j1["1"])
    b.dot(150, y)
    b.wire((150, y), (150, 360))
    b.switch("SW1", "TS-1101", 150, 360)
    b.wire((210, 360), (210, 380))
    b.ground(210, 380)
    x, y = j1["2"]
    b.wire((x, y), (x, y + 20))
    b.ground(x, y + 20)
    x, y = u1["3"]
    b.wire((x, y), (180, y), (180, 262))                        # crosses nothing, goes down to the light
    b.resistor("R2", "330R", 180, 262, upright=True)
    b.ground(180, 292)                                          # right at the resistor, without a wire
    x, y = u1["4"]
    b.wire((x, y), (x, 270))
    b.ground(x, 270)
    b.ground(*u1["9"])
    b.capacitor("C1", "100nF", 420, 130)
    b.supply(420, 130, "+3V3")
    b.ground(420, 154)
    for n, name in (("8", "BUS_TX"), ("7", "BUS_RX"), ("6", "DE_RE")):
        net(*u1[n], name, 1)
    b.cross(*u1["5"])
    b.page()
    b.corner("Door sensor | bus", Rev="1.2", Date="2025-03-14", Sheet="2/2", Drawn_By="A. Miller")
    b.text(60, 60, "Bus", size=20)
    b.text(60, 470, "R3 is only needed on the last sensor of the line.", size=9)
    u2 = b.chip("U2", "TR485E", 240, 180, 90, [("1", "RO"), ("2", "RE#"), ("3", "DE"), ("4", "DI")], [("8", "VCC"), ("7", "B"), ("6", "A"), ("5", "GND")], step=14)
    j2 = b.chip("J2", "Screw-2P", 470, 194, 40, [("1", "1"), ("2", "2")], step=14)
    net(*u2["1"], "BUS_RX", -1)
    net(*u2["4"], "BUS_TX", -1)
    (x, a), (_, c) = u2["2"], u2["3"]
    b.wire((x, a), (x - 6, a), (x - 6, c), (x, c))
    b.dot(x - 6, c)
    net(x - 6, c, "DE_RE", -1)
    x, y = u2["8"]
    b.wire((x, y), (x, 160))
    b.supply(x, 160, "+3V3")
    b.wire(u2["7"], j2["1"])
    b.wire(u2["6"], j2["2"])
    b.resistor("R3", "120R", 400, u2["7"][1] + 40, upright=True)          # between both lines of the bus. One wire crosses the other
    b.wire((400, u2["7"][1]), (400, u2["7"][1] + 40))
    b.dot(400, u2["7"][1])
    b.wire((400, u2["7"][1] + 70), (430, u2["7"][1] + 70), (430, u2["6"][1]))
    b.dot(430, u2["6"][1])
    x, y = u2["5"]
    b.wire((x, y), (x, 260))
    b.ground(x, 260)
    b.save()
    return path


WRONG_NOTES = ("R3 sets the input current limit and R4 the charge current.", "SW1 is the reset button of the controller.", "Pins IO1, IO2, IO4 and IO5 are free for anything you like.", "R9 is only needed for long cables.", "R1 is 22k in the small version.", "J1 is made for a display.")
RIGHT_NOTES = ("R1 sets the input current limit and R2 the charge current.", "SW2 is the reset button of the controller.", "Pins IO1, IO2 and IO5 are free for anything you like.", "R3 is only needed for long cables.", "R1 is 10k in the small version.", "J1 is made for a buzzer.")


def remote(path, notes=WRONG_NOTES, **style):
    """A charger, a controller and what is written about them"""
    b = Board(path, **style)
    b.corner("Lamp | charger and controller", Rev="1.0", Date="2025-05-02", Sheet="1/1", Drawn_By="A. Miller")

    def net(at, name, way):
        b.wire(at, (at[0] + 34 * way, at[1]))
        b.label(at[0] + (6 if way > 0 else -30), at[1], name)

    def hang(at, x, ref, value):
        """A resistor from a pin to the ground"""
        b.wire(at, (x, at[1]), (x, 240))
        b.resistor(ref, value, x, 240, upright=True)
        b.ground(x, 270)
    b.text(60, 60, "Charger", size=20)
    u1 = b.chip("U1", "CH250-QN", 130, 160, 90, [("1", "VBUS"), ("2", "GND"), ("3", "STAT")], [("8", "SYS"), ("7", "ILIM"), ("6", "ICHG"), ("5", "NC")], step=14)
    b.wire(u1["1"], (100, u1["1"][1]), (100, 130))
    b.supply(100, 130, "VBUS")
    b.wire(u1["2"], (100, u1["2"][1]), (100, 250))
    b.ground(100, 250)
    net(u1["3"], "CHARGING", -1)
    b.wire(u1["8"], (250, u1["8"][1]), (250, 130))
    b.supply(250, 130, "+3V3")
    hang(u1["7"], 330, "R1", "10k")
    hang(u1["6"], 270, "R2", "1k5")
    b.cross(*u1["5"])
    b.line((400, 40), (400, 330), color=INK)
    b.text(430, 60, "Controller", size=20)
    u2 = b.chip("U2", "MC32-S3", 540, 160, 90, [("1", "3V3"), ("2", "GND"), ("3", "RST"), ("4", "IO1"), ("5", "IO2")], [("12", "IO3"), ("11", "IO4"), ("10", "IO5"), ("9", "IO6"), ("8", "IO0")], step=16)
    b.wire(u2["1"], (510, u2["1"][1]), (510, 130))
    b.supply(510, 130, "+3V3")
    b.wire(u2["2"], (520, u2["2"][1]), (520, 150))
    b.wire((520, 150), (520, 260))
    b.ground(520, 260)
    net(u2["3"], "RESET", -1)
    net(u2["4"], "IO1", -1)
    net(u2["5"], "IO2", -1)
    net(u2["12"], "IO3", 1)
    net(u2["11"], "BUZZ", 1)
    net(u2["10"], "IO5", 1)
    net(u2["9"], "SDA", 1)
    net(u2["8"], "BOOT", 1)
    b.supply(440, 300, "+3V3")
    b.resistor("R3", "4k7", 440, 300, upright=True)
    b.wire((440, 330), (440, 350), (474, 350))
    b.label(446, 350, "SDA")
    b.supply(560, 300, "+3V3")
    b.resistor("R4", "10k", 560, 300, upright=True)
    b.wire((560, 330), (560, 350), (620, 350))
    b.dot(560, 350)
    b.label(570, 350, "RESET")
    b.switch("SW2", "TS-1101", 620, 350)
    b.wire((680, 350), (680, 370))
    b.ground(680, 370)
    b.wire((586, 410), (620, 410))
    b.label(592, 410, "BOOT")
    b.switch("SW1", "TS-1101", 620, 410)
    b.wire((680, 410), (680, 430))
    b.ground(680, 430)
    j1 = b.chip("J1", "Out-2P", 730, 176, 30, left=[("1", "1"), ("2", "2")], step=14)
    b.wire(j1["1"], (690, j1["1"][1]))
    b.label(692, j1["1"][1], "BUZZ")
    b.wire(j1["2"], (712, j1["2"][1]), (712, 230))
    b.ground(712, 230)
    for i, x in enumerate(notes):
        b.text(60, 330 + 28 * i, x, size=9)
    b.save()
    return path


# part and pin -> (names of its line, what else is on it)
DOOR_SENSOR = {
    ("U1", "1"): (["+3V3"], []), ("U1", "2"): ([], ["J1 1", "R1", "SW1"]), ("U1", "3"): ([], ["R2"]), ("U1", "4"): (["GND"], []), ("U1", "9"): (["GND"], []),
    ("U1", "8"): (["BUS_TX"], ["U2 4 (DI)"]), ("U1", "7"): (["BUS_RX"], ["U2 1 (RO)"]), ("U1", "6"): (["DE_RE"], ["U2 2 (RE#)", "U2 3 (DE)"]), ("U1", "5"): ([], []),
    ("U2", "1"): (["BUS_RX"], ["U1 7 (RXD)"]), ("U2", "2"): (["DE_RE"], ["U1 6 (DIR)", "U2 3 (DE)"]), ("U2", "3"): (["DE_RE"], ["U1 6 (DIR)", "U2 2 (RE#)"]), ("U2", "4"): (["BUS_TX"], ["U1 8 (TXD)"]),
    ("U2", "8"): (["+3V3"], []), ("U2", "7"): ([], ["J2 1", "R3"]), ("U2", "6"): ([], ["J2 2", "R3"]), ("U2", "5"): (["GND"], []),
    ("J1", "1"): ([], ["R1", "SW1", "U1 2 (IN/PA0)"]), ("J1", "2"): (["GND"], []), ("J2", "1"): ([], ["R3", "U2 7 (B)"]), ("J2", "2"): ([], ["R3", "U2 6 (A)"])}
