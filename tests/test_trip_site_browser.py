"""The trip site's page in a real browser: headless Firefox through geckodriver.

Skipped when Firefox or geckodriver is not installed. Every trip is invented and drawn on the
small invented world of tests/atlas.py, so no npm package is needed. The pages are served on
127.0.0.1 at a port the OS picks. Each test page is a copy of the generated page with two
changes made here, never in the template: the Google Fonts link is taken out, so nothing waits
on the network, and a stand-in for the artifact host's `window.claude` is put before the page's
script. Its mode comes from the address (`?mode=...`); without one there is no `window.claude`.
"""

import functools
import http.server
import itertools
import json
import math
import re
import threading
import urllib.parse
from pathlib import Path

import pytest
import webdriver
from atlas import write_atlas
from trip_site import build, render

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "tests" / "fixtures" / "trip-page"

pytestmark = pytest.mark.skipif(
    webdriver.available() is not None, reason=str(webdriver.available())
)

FONTS = re.compile(r'<link rel="stylesheet" href="https://fonts\.googleapis\.com/[^"]*">\n')

# The host's API as the page uses it: use('db'), use('user'), doc().get/set,
# collection().onSnapshot, user.id/can/profiles. One note by someone else is there already.
STAND_IN = (
    "<script>"
    + (Path(__file__).parent / "claude_stand_in.js").read_text(encoding="utf-8")
    + "</script>\n"
)

NOTES = json.dumps(
    [
        {
            "stop": "lisboa",
            "kind": "Quiero ver",
            "text": "Copia guardada en la página",
            "src": "db",
        },
        {
            "stop": "viaje",
            "kind": "Nota",
            "text": 'Por WhatsApp <img src=x onerror="window.pwned=1"></script>',
            "src": "wa",
        },
    ]
)


def generated_trip(count: int, radius: float = 7.0) -> str:
    """An invented trip of `count` stops round a ring, in the invented world's big country."""
    rows = "".join(
        f"| Pueblo {chr(65 + i)} | 2027-05-{i + 1:02d} | 1 | {'train' if i else 'flight'} "
        f"| {40 + radius * 0.8 * math.sin(2 * math.pi * i / count):.2f}, "
        f"{radius * math.cos(2 * math.pi * i / count):.2f} | |\n"
        for i in range(count)
    )
    return (
        "# Recorrida inventada, mayo 2027\n\n## Basics\n\n"
        "- **Dates:** 2027-05-01 to 2027-05-20\n- **Travellers:** 2 adultos\n\n"
        "## Day by day\n\n### Day 1, 2027-05-01\n\n- [activity] Paseo\n"
        "  - link: http://example.com/plano\n- [activity] Museo\n"
        "  - link: https://example.com/museo\n\n"
        "## Page\n\nPrivate words: Nadie\n\n### Stops\n\n"
        "| Stop | Arrive | Nights | By | Coordinates | Label |\n|---|---|---|---|---|---|\n"
        f"{rows}\n"
    )


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """The test pages, served on 127.0.0.1 at a port the OS picks."""
    root = tmp_path_factory.mktemp("site")
    atlas = write_atlas(tmp_path_factory.mktemp("atlas"))
    trips = {
        "lisboa": ((FIXTURES / "2027-03-lisboa-site.md").read_text(encoding="utf-8"), NOTES),
        "pacifico": ((FIXTURES / "2027-07-pacifico-site.md").read_text(encoding="utf-8"), None),
        "dos": (generated_trip(2), None),
        "doce": (generated_trip(12), None),
        "junto": (generated_trip(8, radius=0.12), None),
    }
    for name, (text, notes) in trips.items():
        page = render(build(text, atlas, notes)[0])
        page = FONTS.sub("", page, count=1).replace(
            '<meta charset="utf-8">', '<meta charset="utf-8">' + STAND_IN, 1
        )
        (root / f"{name}.html").write_text(page, encoding="utf-8")
    (root / "phone.html").write_text(PHONE_FRAME, encoding="utf-8")
    handler = functools.partial(QuietHandler, directory=str(root))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


@pytest.fixture(scope="module")
def browser(tmp_path_factory):
    firefox = webdriver.Firefox(tmp_path_factory.mktemp("gecko") / "geckodriver.log")
    firefox.size(1280, 900)
    yield firefox
    firefox.close()


# Headless Firefox keeps its window at least 500 px wide, so a phone is a 360 px iframe: inside
# it the media queries and innerWidth see a 360 px viewport.
PHONE = 360
PHONE_FRAME = (
    '<!DOCTYPE html><body style="margin:0"><iframe id="f" title="teléfono" '
    f'style="width:{PHONE}px;height:900px;border:0"></iframe>'
    "<script>f.src=new URLSearchParams(location.search).get('u')</script>"
)


@pytest.fixture
def phone(browser, server):
    """`browser`, with `go` opening pages inside a 360 px iframe."""
    browser.phone = True
    yield browser
    browser.phone = False


def visible(b: webdriver.Firefox, css: str) -> bool:
    return bool(
        b.js("const e=document.querySelector(arguments[0]);return !!e&&!e.closest('[hidden]')", css)
    )


def tabs(b: webdriver.Firefox) -> list[str]:
    return b.js("return [...document.querySelectorAll('nav a')].map(a=>a.hash.slice(1))")


LOADS = itertools.count()


def go(b: webdriver.Firefox, server: str, page: str, mode: str = "", hash_: str = "") -> None:
    # A new query every time, so the page loads afresh even when only the hash differs.
    loads = next(LOADS)
    query = f"?load={loads}" + (f"&mode={mode}" if mode else "")
    url = f"{server}/{page}.html{query}#{hash_}"
    if getattr(b, "phone", False):
        b.open(f"{server}/phone.html?u={urllib.parse.quote(url, safe='')}")
        b.until(
            lambda: b.js(
                "return document.getElementById('f').contentDocument?.readyState==='complete'"
            )
        )
        b.enter_frame("#f")
        assert b.js("return innerWidth") == PHONE
    else:
        b.open(url)
    b.until(lambda: b.js("return !!document.querySelector('#info h2')"))


# ---------------------------------------------------------------------------------------
# Tabs, map, globe
# ---------------------------------------------------------------------------------------


def test_each_tab_shows_its_view_and_hides_the_others(browser, server):
    go(browser, server, "lisboa")
    assert tabs(browser) == ["mapa", "dias", "precios", "pendientes", "notas"]
    for name in tabs(browser):
        browser.click(f'nav a[href="#{name}"]')
        browser.until(lambda name=name: visible(browser, f"#v-{name}"))
        shown = browser.js(
            "return [...document.querySelectorAll('main>section')]"
            ".filter(s=>!s.hidden).map(s=>s.id)"
        )
        assert shown == [f"v-{name}"]
        assert browser.js("return document.querySelector('nav [aria-current]').hash") == f"#{name}"


def test_tabs_with_no_data_are_left_out(browser, server):
    go(browser, server, "dos")

    assert tabs(browser) == ["mapa", "dias", "notas"]
    browser.open(f"{server}/dos.html#precios")
    assert browser.until(lambda: visible(browser, "#v-mapa"))


def test_pins_and_next_and_previous_move_the_card(browser, server):
    go(browser, server, "lisboa")
    name = "return document.querySelector('#info h2').textContent"
    pressed = "return [...document.querySelectorAll('.pin')].map(p=>p.getAttribute('aria-pressed'))"

    assert browser.js(name) == "1. Lisboa"
    browser.click('.pin[data-g="1"]')
    assert browser.js(name) == "2. Sintra"
    assert browser.js(pressed) == ["false", "true", "false"]
    browser.click('#info [data-s="1"]')
    assert browser.js(name) == "3. Lisboa"
    browser.click('#info [data-s="-1"]')
    browser.click('#info [data-s="-1"]')
    browser.click('#info [data-s="-1"]')
    assert browser.js(name) == "4. Tróia"  # previous from the first wraps to the last
    assert browser.js("return document.activeElement.dataset.s") == "-1"


def test_stops_at_the_same_place_share_one_pin_that_steps_through_them(browser, server):
    go(browser, server, "lisboa")
    name = "return document.querySelector('#info h2').textContent"
    shared = '.pin[data-g="0"]'

    assert browser.js(f"return document.querySelector('{shared}').textContent") == "1·3Lisboa"
    assert (
        browser.js(f"return document.querySelector('{shared}').ariaLabel") == "1. Lisboa, 3. Lisboa"
    )
    browser.click(shared)
    assert browser.js(name) == "3. Lisboa"
    browser.click(shared)
    assert browser.js(name) == "1. Lisboa"


def test_the_globe_shows_the_flights_and_goes_back_to_the_route(browser, server):
    go(browser, server, "pacifico")
    browser.click("#b-glo")

    assert visible(browser, "#glo") and not visible(browser, "#ita")
    assert browser.js("return document.querySelector('#info h2').textContent") == "Los vuelos"
    assert browser.js("return document.querySelectorAll('#globe .leg').length") == 2
    browser.click("#b-ita")
    assert visible(browser, "#ita") and not visible(browser, "#glo")


def test_there_is_no_globe_button_without_flights(browser, server):
    go(browser, server, "doce")

    assert browser.js("return document.getElementById('b-glo')") is None
    assert browser.js("return document.querySelectorAll('.pin').length") == 12


SHOWN_NAMES = (
    "return [...document.querySelectorAll('.pin span')]"
    ".filter(s=>getComputedStyle(s).display!=='none').map(s=>s.textContent)"
)


def test_a_crowded_map_on_a_phone_shows_only_the_selected_name(phone, server):
    go(phone, server, "junto")

    assert phone.until(
        lambda: phone.js("return document.getElementById('pins').classList.contains('crowded')")
    )
    assert phone.js(SHOWN_NAMES) == ["Pueblo A"]


def test_a_map_of_two_stops_shows_both_names_on_a_phone(phone, server):
    go(phone, server, "dos")

    assert phone.js(SHOWN_NAMES) == ["Pueblo A", "Pueblo B"]


@pytest.mark.parametrize("page", ["lisboa", "pacifico", "doce"])
def test_at_360_px_nothing_scrolls_sideways_and_every_tab_is_in_view(phone, server, page):
    for name in ("mapa", "dias", "precios", "pendientes", "notas"):
        go(phone, server, page, hash_=name)
        assert phone.js("return document.documentElement.scrollWidth <= innerWidth"), name
        out = phone.js(
            "const n=document.querySelector('nav').getBoundingClientRect();"
            "return [...document.querySelectorAll('nav a')]"
            ".filter(a=>{const r=a.getBoundingClientRect();"
            "return r.left<n.left-1||r.right>n.right+1||r.height<44}).map(a=>a.textContent)"
        )
        assert out == [], name


def test_planted_markup_stays_text(browser, server):
    go(browser, server, "lisboa", hash_="notas")

    assert browser.js("return document.querySelectorAll('img').length") == 0
    assert browser.js("return window.pwned") is None
    texts = browser.js("return [...document.querySelectorAll('.note p')].map(p=>p.textContent)")
    assert 'Por WhatsApp <img src=x onerror="window.pwned=1"></script>' in texts


def test_every_link_opens_https_in_a_new_tab(browser, server):
    go(browser, server, "lisboa")

    links = browser.js(
        "return [...document.querySelectorAll('main a[href^=http]')]"
        ".map(a=>[a.protocol,a.rel,a.target])"
    )
    assert links and all(link == ["https:", "noopener", "_blank"] for link in links)


def test_a_plain_http_link_is_not_shown(browser, server):
    go(browser, server, "dos", hash_="dias")

    hrefs = browser.js("return [...document.querySelectorAll('#days a')].map(a=>a.href)")
    assert hrefs == ["https://example.com/museo"]


# ---------------------------------------------------------------------------------------
# Notes
# ---------------------------------------------------------------------------------------

NOTE_TEXTS = "return [...document.querySelectorAll('.note p')].map(p=>p.textContent)"


def test_without_window_claude_the_page_shows_the_copy_and_whatsapp(browser, server):
    go(browser, server, "lisboa", hash_="notas")

    assert browser.js("return typeof window.claude") == "undefined"
    assert not visible(browser, "#save")
    assert set(browser.js(NOTE_TEXTS)) == {
        "Copia guardada en la página",
        'Por WhatsApp <img src=x onerror="window.pwned=1"></script>',
    }
    browser.type("#n-text", "Ver el río")
    href = browser.js("return document.getElementById('wa').href")
    assert href.startswith("https://wa.me/?text=") and "Ver%20el%20r%C3%ADo" in href


@pytest.mark.parametrize("mode", ["nulluse", "signedout"])
def test_with_no_database_or_signed_out_there_is_no_save_button(browser, server, mode):
    go(browser, server, "lisboa", mode=mode, hash_="notas")

    if mode == "signedout":  # the database still answers: live notes replace the db copies
        browser.until(lambda: "Nota guardada por otra persona" in browser.js(NOTE_TEXTS))
        assert "Copia guardada en la página" not in browser.js(NOTE_TEXTS)
    else:
        assert "Copia guardada en la página" in browser.js(NOTE_TEXTS)
    assert not visible(browser, "#save")
    assert visible(browser, "#wa")


@pytest.mark.parametrize("mode", ["write", "cannull"])
def test_saving_and_deleting_a_note(browser, server, mode):
    go(browser, server, "lisboa", mode=mode, hash_="notas")
    browser.until(lambda: visible(browser, "#save"))
    browser.until(lambda: "Nota guardada por otra persona" in browser.js(NOTE_TEXTS))

    browser.js("document.getElementById('n-stop').value='sintra'")
    browser.type("#n-text", "Quiero ver el palacio")
    browser.click("#save")
    browser.until(lambda: "Quiero ver el palacio" in browser.js(NOTE_TEXTS))
    assert browser.js("return window.__lastPath") == "notes/yo"
    assert browser.js("return document.getElementById('n-text').value") == ""
    assert browser.js("return document.getElementById('n-msg').textContent") == "Nota guardada."
    # live notes replace the db copy, the WhatsApp copy stays
    assert "Copia guardada en la página" not in browser.js(NOTE_TEXTS)
    assert any(t.startswith("Por WhatsApp") for t in browser.js(NOTE_TEXTS))
    # only your own note has a delete button
    assert browser.js("return document.querySelectorAll('.note button').length") == 1
    browser.click(".note button")
    browser.until(lambda: "Quiero ver el palacio" not in browser.js(NOTE_TEXTS))
    assert browser.js("return window.__store['notes/yo'].items") == []
    assert browser.js("return window.__store['notes/otra'].items.length") == 1


def test_a_refused_write_keeps_the_text_and_says_why(browser, server):
    go(browser, server, "lisboa", mode="refused", hash_="notas")
    browser.until(lambda: visible(browser, "#save"))

    browser.type("#n-text", "No se va a guardar")
    browser.click("#save")
    browser.until(
        lambda: "invitación" in browser.js("return document.getElementById('n-msg').textContent")
    )
    assert browser.js("return document.getElementById('n-text').value") == "No se va a guardar"
    assert browser.js("return window.__writes") == 0
    assert not browser.js("return document.getElementById('save').disabled")
