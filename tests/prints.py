"""Draws the PDFs the tests need. Places are points from the top left corner, like in app/pdf.py."""
import ctypes
import io

import pypdfium2.raw as c
from PIL import Image
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas

from app import pdf


class Sheet:
    def __init__(self, width: float, height: float):
        self.width, self.height, self.things = width, height, []

    def write(self, at: tuple, text: str, size: float = 11, font: str = "Helvetica"):
        """at: where the first line stands"""
        for i, line in enumerate(text.split("\n")):
            self.things.append(lambda p, x=at[0], y=self.height - at[1] - 1.2 * size * i, line=line: (p.setFillGray(0), p.setFont(font, size), p.drawString(x, y, line)))

    def flow(self, box: tuple, text: str, size: float = 11, font: str = "Helvetica"):
        """Text that breaks into lines inside of a box"""
        self.write((box[0], box[1] + size), "\n".join(simpleSplit(text, font, size, box[2] - box[0])), size, font)

    def box(self, box: tuple, fill=None, line=0.0):
        x0, y0, x1, y1 = box
        self.things.append(lambda p: (p.setFillColorRGB(*(fill or (0, 0, 0))), p.setStrokeGray(0), p.setLineWidth(line or 1), p.rect(x0, self.height - y1, x1 - x0, y1 - y0, int(bool(line)), int(bool(fill)))))

    def line(self, a: tuple, b: tuple, gray: float = 0):
        self.things.append(lambda p: (p.setStrokeGray(gray), p.setLineWidth(1), p.line(a[0], self.height - a[1], b[0], self.height - b[1])))

    def picture(self, box: tuple, data: bytes):
        x0, y0, x1, y1 = box
        self.things.append(lambda p: p.drawImage(ImageReader(Image.open(io.BytesIO(data))), x0, self.height - y1, x1 - x0, y1 - y0))


class Print:
    def __init__(self):
        self.sheets, self.files = [], []

    def page(self, width: float = 595, height: float = 842) -> Sheet:
        self.sheets.append(Sheet(width, height))
        return self.sheets[-1]

    def data(self, password: str = "") -> bytes:
        out = io.BytesIO()
        p = canvas.Canvas(out, encrypt=StandardEncryption(password, password, strength=128) if password else None)
        for sheet in self.sheets:
            p.setPageSize((sheet.width, sheet.height))
            for draw in sheet.things:
                draw(p)
            p.showPage()
        p.save()
        if not self.files:
            return out.getvalue()
        with pdf.open(out.getvalue()) as doc:
            for name, data in self.files:
                wide = (name + "\0").encode("utf-16-le")
                file = c.FPDFDoc_AddAttachment(doc._doc, ctypes.cast(ctypes.create_string_buffer(wide, len(wide)), ctypes.POINTER(ctypes.c_ushort)))
                c.FPDFAttachment_SetFile(file, doc._doc, data, len(data))
            return doc.data()

    def save(self, path, password: str = ""):
        with open(path, "wb") as f:
            f.write(self.data(password))


def find(page: pdf.Page, text: str) -> pdf.Rect:
    """Where some words stand on a page"""
    words, want = page.words(), text.split()
    i = next(i for i in range(len(words)) if [w[4] for w in words[i:i + len(want)]] == want)
    some = words[i:i + len(want)]
    return pdf.Rect(some[0][0], min(w[1] for w in some), some[-1][2], max(w[3] for w in some))
