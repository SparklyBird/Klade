"""Writes small sample files for trying the app by hand:  python tests/make_samples.py ./samples"""
import re
import sys
import zipfile
from pathlib import Path

from docx import Document as Docx
from docx.shared import Pt, RGBColor
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from prints import Print  # noqa: E402

FACTS = [
    "Revenue grew 12.4% to 48.2 million euros in 2025, driven by strong demand in the Baltic region.",
    "Customer satisfaction reached 91% in the annual survey.",
    "Operating costs increased by 5.1% because of higher logistics prices.",
    "The board expects revenue growth of 8% to 10% in 2026.",
]
TABLE = [["Quarter", "Revenue (EUR m)"], ["Q1", "10.1"], ["Q2", "11.5"], ["Q3", "12.9"], ["Q4", "13.7"]]
PALETTE = {"accent1": "0B6E4F", "accent2": "F2A541", "accent3": "3A506B", "accent4": "C8553D",
           "accent5": "6B9AC4", "accent6": "8D6B94", "dk2": "10332B"}


def recolor(src: Path, dst: Path) -> None:
    """Copy an OOXML file with a custom theme palette, so style extraction is visible in the UI."""
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if re.match(r"(ppt|word)/theme/theme\d+\.xml", item.filename):
                xml = data.decode("utf8")
                for tag, hexv in PALETTE.items():
                    xml = re.sub(rf"(<a:{tag}>\s*<a:srgbClr val=\")[0-9A-Fa-f]{{6}}", rf"\g<1>{hexv}", xml)
                data = xml.encode("utf8")
            zout.writestr(item, data)


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)

    d = Docx()
    d.add_paragraph("Annual Report 2025", style="Title")
    d.add_heading("Executive Summary", 1)
    d.add_paragraph(FACTS[0])
    d.add_paragraph(FACTS[1], style="List Bullet")
    d.add_heading("Financial Results", 1)
    t = d.add_table(rows=len(TABLE), cols=2)
    for r, row in enumerate(TABLE):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    d.add_paragraph(FACTS[2])
    d.add_heading("Outlook", 1)
    d.add_paragraph(FACTS[3])
    d.save(out / "report.docx")

    pdf = Print()
    pg = pdf.page()
    pg.flow((72, 80, 523, 170), "Annual Report 2025", size=24, font="Helvetica-Bold")
    pg.flow((72, 130, 523, 200), "Executive Summary", size=16, font="Helvetica-Bold")
    pg.flow((72, 170, 523, 260), FACTS[0], size=11)
    pg.flow((72, 230, 523, 320), "- " + FACTS[1], size=11)
    pg2 = pdf.page()
    pg2.flow((72, 80, 523, 120), "Outlook", size=16, font="Helvetica-Bold")
    pg2.flow((72, 120, 523, 210), FACTS[2] + " " + FACTS[3], size=11)
    pdf.save(out / "report.pdf")

    prs = Presentation()
    prs.slide_layouts[1].name = "Corporate Content"
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "TEMPLATE SLIDE (dropped)"
    prs.save(out / "_tpl.pptx")
    recolor(out / "_tpl.pptx", out / "brand-template.pptx")
    (out / "_tpl.pptx").unlink()

    tpl = Docx()
    tpl.styles["Heading 1"].font.name = "Georgia"
    tpl.styles["Heading 1"].font.color.rgb = RGBColor(0x0B, 0x6E, 0x4F)
    tpl.styles["Normal"].font.size = Pt(10.5)
    tpl.sections[0].header.paragraphs[0].text = "ACME Confidential"
    tpl.add_paragraph("TEMPLATE BODY TEXT (dropped)")
    tpl.save(out / "_tpl.docx")
    recolor(out / "_tpl.docx", out / "brand-template.docx")
    (out / "_tpl.docx").unlink()

    (out / "notes.md").write_text("# Notes\n\n" + "\n\n".join(FACTS) + "\n", encoding="utf8")
    print("Wrote", ", ".join(sorted(p.name for p in out.iterdir())), "to", out)


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "samples"))
