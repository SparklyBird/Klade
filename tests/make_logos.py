"""Draws the logo of the small loading window in every size it is needed in: python tests/make_logos.py. The window itself can only show
pictures as they are, so there is one for each scaling of Windows."""
import base64
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from walk import browser  # noqa: E402

SIZES = (100, 125, 150, 175, 200, 250, 300)
# the same as "Mark" in frontend/src/Icons.jsx
MARK = """<svg width="38" height="38" viewBox="0 0 32 32"><rect x="7" y="3" width="21" height="26" rx="3" fill="var(--paper)" stroke="var(--ink)" stroke-width="2"/>
<path d="M4 8.5h6M4 13.5h6M4 18.5h6M4 23.5h6" stroke="var(--ink)" stroke-width="2" stroke-linecap="round"/><path d="M15 9.5h8M15 14h8" stroke="var(--source)" stroke-width="2" stroke-linecap="round"/>
<path d="m15 21.5 2.8 2.8 5.2-5.4" fill="none" stroke="var(--result)" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>"""


def main():
    css = next((ROOT / "app/static/assets").glob("index-*.css"))
    text = re.sub(r"url\((?:/assets/|\./)?([\w.-]+\.woff2)\)", lambda m: f"url(data:font/woff2;base64,{base64.b64encode((css.parent / m[1]).read_bytes()).decode()})", css.read_text("utf-8"))
    with sync_playwright() as play:
        chrome = browser(play)
        for name, theme in (("light", "bright"), ("dark", "dark")):
            for size in SIZES:
                page = chrome.new_page(viewport={"width": 300, "height": 100}, device_scale_factor=size / 100)
                page.set_content(f'<html data-theme="{theme}"><style>{text}\nhtml,body{{background:none!important}}</style><body style="margin:0"><div id="logo" class="brand" style="display:inline-flex;gap:13px;font-size:36px;line-height:44px;height:44px;color:var(--ink)">{MARK}<span>Klade</span></div></body></html>')
                page.evaluate("document.fonts.ready")
                page.wait_for_timeout(200)
                page.locator("#logo").screenshot(path=str(ROOT / "app" / "loading" / f"{name}-{size}.png"), omit_background=True)
                page.close()


if __name__ == "__main__":
    main()
