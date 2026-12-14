"""Looks every page shares (design brief, sections 3 and 7): the one hover label, which no scrolling box may cut off,
and scrollbars with transparent tracks. APC's notes, 2026-12-14. No database."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_every_page_loads_the_shared_hover_label() -> None:
    page = client.get("/sign-in").text  # a page built on base.html that needs no database
    assert '<script src="/static/tips.js" defer></script>' in page
    script = client.get("/static/tips.js").text
    assert 'closest("[data-tip]")' in script
    assert 'el.closest("dialog[open]")' in script  # inside the peek pop-up, the label goes above the dialog too


def test_the_label_wraps_and_floats_above_every_box_and_scrollbars_have_no_track() -> None:
    css = client.get("/static/shared.css").text
    assert ".tips-on [data-tip]::after{display:none !important}" in css  # the CSS label is only the no-script one
    assert ".tip{position:fixed;z-index:1000;max-width:min(360px,calc(100vw - 16px))" in css
    assert "white-space:normal" in css.split(".tip{", 1)[1].split("}", 1)[0]
    assert "*{scrollbar-width:thin;scrollbar-color:#b0b0b0 transparent}" in css
