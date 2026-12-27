"""A walk through the window, see walk.py. Only where a browser for it is installed:  pip install playwright, playwright install chromium"""
import os
import sys

import pytest

import samples
import walk

from app.render.preview import find_libreoffice

playwright = pytest.importorskip("playwright.sync_api")
if sys.platform != "win32" and not find_libreoffice():
    pytest.skip("The pages are drawn by Office or LibreOffice", allow_module_level=True)


@pytest.fixture(scope="module")
def stage(tmp_path_factory):
    files = samples.make(tmp_path_factory.mktemp("walk"))
    server, slow = walk.server(8219), walk.server(8220, pause="25")
    with playwright.sync_playwright() as play:
        try:
            b = walk.browser(play)
        except SystemExit as e:
            server.kill()
            slow.kill()
            pytest.skip(str(e))
        yield b, files
        b.close()
    server.kill()
    slow.kill()


@pytest.mark.parametrize("lang", ["en", "lv", "ru"])
def test_every_page_looks_right(stage, lang):
    b, files = stage
    page = b.new_page()
    whole = bool(os.getenv("KLADE_ALL"))
    w = walk.Walk(page, "http://127.0.0.1:8219/", files, lang, sizes=None if whole else [(1280, 720), (2560, 1390)], themes=None if whole else ["white", "contrast"], slow="http://127.0.0.1:8220/").walk()
    page.close()
    assert not w.wrong, "\n".join(f"{what}  ({where[0]})" for what, where in w.wrong.items())
    assert not w.untold, w.untold
    assert len(w.visited) > 60


def test_the_buttons_do_what_they_say(stage):
    b, files = stage
    page = b.new_page()
    w = walk.Walk(page, "http://127.0.0.1:8219/", files, "en", sizes=[(1600, 900), (2560, 1390)], themes=["white"], slow="http://127.0.0.1:8220/").use()
    page.close()
    assert not w.wrong, "\n".join(f"{what}  ({where[0]})" for what, where in w.wrong.items())


def test_blind_clicks_break_nothing(stage):
    b, files = stage
    page = b.new_page()
    w = walk.Walk(page, "http://127.0.0.1:8219/", files, "en").monkey(400 if os.getenv("KLADE_ALL") else 60, seed=int(os.getenv("KLADE_FIRST", "0")))
    page.close()
    assert not w.wrong, "\n".join(f"{what}  ({where[0]})" for what, where in w.wrong.items())
