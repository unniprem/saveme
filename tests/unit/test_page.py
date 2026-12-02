"""Static checks on the page files (the HTTP-level checks live in tests/integration/test_api.py).

The CSP is `script-src 'self'; style-src 'self'`, so the page must not carry inline scripts,
inline styles, style attributes or inline event handlers.
"""
import json
import re
from html.parser import HTMLParser
from pathlib import Path

from tests.support import png

STATIC = Path(__file__).resolve().parents[2] / "static"
FOOTER = ("Only download media you have the right to save. "
          "Works with many sites, not all — compatibility depends on the source.")
LOST = "This download was lost (the server may have restarted). Please start again."
SAVED = "Saved — file removed from server."
NO_AUDIO = "This media has no audio track."


class _Collector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.script_bodies: list[str] = []
        self._in_script = False

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag == "script":
            self._in_script = True
            self.script_bodies.append("")

    handle_startendtag = handle_starttag

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_script = False

    def handle_data(self, data):
        if self._in_script:
            self.script_bodies[-1] += data


def _html() -> str:
    return (STATIC / "index.html").read_text(encoding="utf-8")


def _parsed() -> _Collector:
    c = _Collector()
    c.feed(_html())
    c.close()
    return c


def test_index_has_labelled_url_field_and_live_region():
    h = _html()
    assert '<label for="url"' in h
    assert 'id="url"' in h
    assert 'aria-live="polite"' in h
    inputs = [a for t, a in _parsed().tags if t == "input" and a.get("id") == "url"]
    assert len(inputs) == 1


def test_how_it_works_mentions_m4a():
    assert "MP3 or M4A audio" in _html()


def test_footer_copy_is_exact():
    assert FOOTER in _html()


SCRIPTS = ["common.js", "app.js"]  # deferred, so they run in this order


def test_references_built_css_and_deferred_scripts():
    tags = _parsed().tags
    assert any(t == "link" and a.get("rel") == "stylesheet" and a.get("href") == "/static/dist/styles.css"
               for t, a in tags)
    scripts = [a for t, a in tags if t == "script"]
    assert scripts == [{"src": f"/static/{name}", "defer": None} for name in SCRIPTS]
    for name in SCRIPTS:
        assert (STATIC / name).is_file(), name


def test_shared_helpers_come_from_common_js():
    common = (STATIC / "common.js").read_text(encoding="utf-8")
    assert "window.SaveMe = Object.freeze(" in common
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "window.SaveMe" in app
    for helper in ("async function api(", "class ApiError", "function fmtDuration("):
        assert helper in common and helper not in app, helper


def test_no_inline_script_style_or_handlers():
    c = _parsed()
    assert all(body.strip() == "" for body in c.script_bodies), "inline <script> content"
    assert not any(t == "style" for t, _ in c.tags), "<style> tag"
    for tag, attrs in c.tags:
        assert "style" not in attrs, f"style= attribute on <{tag}>"
        handlers = [k for k in attrs if k.startswith("on")]
        assert not handlers, f"inline handler {handlers} on <{tag}>"
        for k in ("href", "src", "action"):
            assert not (attrs.get(k) or "").strip().lower().startswith("javascript:")
    assert "style=\"" not in _html()


def test_page_uses_brand_icon_and_logo():
    tags = _parsed().tags
    icons = [a for t, a in tags if t == "link" and a.get("rel") == "icon"]
    assert icons == [{"rel": "icon", "href": "/static/brand/icon.svg", "type": "image/svg+xml"}]
    logos = [a for t, a in tags if t == "img" and a.get("alt") == "SaveMe"]
    assert [a.get("src") for a in logos] == ["/static/brand/lockup-white.svg"]
    for name in ("icon.svg", "lockup-white.svg"):
        assert (STATIC / "brand" / name).is_file(), name


def _manifest() -> dict:
    return json.loads((STATIC / "manifest.webmanifest").read_text(encoding="utf-8"))


def _static_file(url: str) -> Path:
    assert url.startswith("/static/"), url
    return STATIC / url.removeprefix("/static/")


def test_page_links_manifest_and_home_screen_icon():
    tags = _parsed().tags
    links = {a.get("rel"): a.get("href") for t, a in tags if t == "link"}
    assert links["manifest"] == "/static/manifest.webmanifest"
    assert links["apple-touch-icon"] == "/static/brand/apple-touch-icon.png"
    metas = {a.get("name"): a.get("content") for t, a in tags if t == "meta"}
    assert metas["apple-mobile-web-app-title"] == "SaveMe"


def test_manifest_opens_the_page_in_the_browser():
    # Not "standalone": an iPhone home-screen app has no download manager, so a saved file
    # lands on an "Open in…" screen with no way back. In the browser, downloads work.
    m = _manifest()
    assert m["name"] == m["short_name"] == "SaveMe"
    assert (m["id"], m["start_url"], m["scope"], m["display"]) == ("/", "/", "/", "browser")
    metas = {a.get("name"): a.get("content") for t, a in _parsed().tags if t == "meta"}
    assert m["theme_color"] == metas["theme-color"]


def test_iphone_home_screen_app_says_to_use_safari():
    # iOS 26 opens any site added to the Home Screen as a web app by default, whatever the
    # manifest says, so the page itself warns when it runs that way.
    notes = [a for t, a in _parsed().tags if a.get("id") == "home-screen-note"]
    assert len(notes) == 1 and "hidden" in notes[0]
    assert "Open as Web App" in _html()
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "show(el.homeScreenNote, navigator.standalone === true)" in js


def test_manifest_icons_are_pngs_of_their_declared_size():
    icons = _manifest()["icons"]
    assert {(i["sizes"], i["purpose"]) for i in icons} >= {
        ("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")}
    for icon in icons:
        assert icon["type"] == "image/png", icon["src"]
        w, h = map(int, icon["sizes"].split("x"))
        assert png.size(_static_file(icon["src"])) == (w, h), icon["src"]


def test_apple_touch_icon_is_180px():
    assert png.size(STATIC / "brand" / "apple-touch-icon.png") == (180, 180)


def test_full_bleed_icons_have_no_transparent_pixels():
    # iOS fills a home-screen icon's transparent pixels with black, and Android shows them
    # inside a maskable icon's mask, so these two are drawn edge to edge.
    maskable = [i["src"] for i in _manifest()["icons"] if i["purpose"] == "maskable"]
    assert maskable
    for url in [*maskable, "/static/brand/apple-touch-icon.png"]:
        assert min(png.alphas(_static_file(url))) == 255, url


def test_plain_icons_keep_the_rounded_corners():
    # The "any" icons are icon.svg as drawn, so the corner outside its rounded square is clear.
    for icon in _manifest()["icons"]:
        if icon["purpose"] == "any":
            assert png.alphas(_static_file(icon["src"]))[0] == 0, icon["src"]


def test_brand_svgs_are_plain_drawings():
    # Shown as <img> under the page CSP: no scripts, embedded styles, HTML or remote references.
    svgs = sorted((STATIC / "brand").glob("*.svg"))
    assert svgs
    for svg in svgs:
        text = svg.read_text(encoding="utf-8").lower()
        for bad in ("<script", "<style", "<foreignobject", "href=\"http", "url(http", " on"):
            assert bad not in text, (svg.name, bad)


def test_format_choice_is_one_radio_group_with_one_download_button():
    tags = _parsed().tags
    radios = [a for t, a in tags if t == "input" and a.get("type") == "radio"]
    assert radios and all(a.get("name") == "format" for a in radios)
    buttons = [a.get("id") for t, a in tags if t == "button"]
    assert "download" in buttons
    assert not {"dl-video", "dl-audio"} & set(buttons)
    assert any(t == "fieldset" for t, _ in tags)


def test_app_js_carries_pinned_copy():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    for text in (LOST, SAVED, NO_AUDIO):
        assert text in js
    assert "sessionStorage" in js
    assert "M4A audio (original)" in js


def test_static_js_never_injects_html():
    scripts = sorted(STATIC.glob("*.js"))
    assert [p.name for p in scripts] == sorted(SCRIPTS)
    for path in scripts:
        js = path.read_text(encoding="utf-8")
        for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(",
                    "new Function", "setAttribute(\"style\"", "setAttribute('style'", "cssText"):
            assert bad not in js, (path.name, bad)


def test_job_panel_has_cancel_and_resume_buttons():
    buttons = {a.get("id"): a for t, a in _parsed().tags if t == "button"}
    for name in ("cancel", "resume", "again"):
        assert name in buttons and buttons[name].get("type") == "button", name
        assert "hidden" in buttons[name], name  # app.js shows the ones that apply
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "/cancel`" in js and "/resume`" in js
    assert "resume_seconds" in js
    assert "The partial download was removed from the server." in js


def test_every_button_is_a_plain_button():
    for tag, attrs in _parsed().tags:
        if tag == "button":
            assert attrs.get("type") == "button" or attrs.get("id") == "inspect", attrs


def test_page_only_downloads():
    # Clip Studio, AI Highlights and Make shorts are gone: no markup, script or route of theirs.
    page = _html()
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    common = (STATIC / "common.js").read_text(encoding="utf-8")
    ids = {a["id"] for _t, a in _parsed().tags if a.get("id")}
    assert not {"clip", "upload-file", "upload-label", "studio"} & ids
    for text in ("Clip Studio", "SaveMeStudio", "/api/sources", "/api/ai", "/api/shorts", 'type="file"'):
        assert text not in page + app + common, text


def test_tailwind_scans_every_page_file():
    css = (STATIC / "src" / "input.css").read_text(encoding="utf-8")
    sources = set(re.findall(r'^@source "\.\./([^"]+)";$', css, re.M))
    assert sources == {"index.html", "app.js"}
