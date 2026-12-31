"""The trip site's page in a real browser: headless Firefox through geckodriver.

Skipped when Firefox or geckodriver is not installed, except in CI, where that fails. Every
trip is invented and drawn on the small invented world of tests/atlas.py, so no npm package is
needed. The pages are served on 127.0.0.1 at a port the OS picks. Each test page is a copy of
the generated page with two changes made here, never in the template: the Google Fonts link is
taken out, so nothing waits on the network, and a stand-in for the artifact host's
`window.claude` is put before the page's script. Its mode comes from the address (`?mode=...`);
without one there is no `window.claude`. A third change controls the page's storage from the
address: it is emptied before each load unless `?store=keep`, and `?store=throw` makes reading
`localStorage` throw, as it can inside the artifact's frame.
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

MISSING = webdriver.skip_reason()
pytestmark = pytest.mark.skipif(MISSING is not None, reason=str(MISSING))

FONTS = re.compile(r'<link rel="stylesheet" href="https://fonts\.googleapis\.com/[^"]*">\n')

# The host's API as the page uses it: use('db'), use('user'), doc().get/set,
# collection().onSnapshot, user.id/can/profiles. One note by someone else is there already.
STAND_IN = (
    "<script>"
    + (Path(__file__).parent / "claude_stand_in.js").read_text(encoding="utf-8")
    + "</script>\n"
)
STORAGE = (
    "<script>{const s=new URLSearchParams(location.search).get('store');"
    "if(s==='throw')Object.defineProperty(window,'localStorage',"
    "{get(){throw new DOMException('denied','SecurityError')}});"
    "else if(s!=='keep')localStorage.clear()}</script>\n"
)
# The rates copy as scripts/fx_rates.py writes it: two currencies, each with its own date.
RATES = json.dumps(
    {
        "source": "Frankfurter",
        "base": "USD",
        "rates": {
            "EUR": {"rate": 0.92987, "date": "2026-12-16"},
            "UYU": {"rate": 41.6, "date": "2026-12-15"},
        },
    }
)
# Frankfurter's real rates of 2026-12-16 against EUR, as `fx_rates.py --base EUR` writes them.
EUR_RATES = json.dumps(
    {
        "source": "Frankfurter",
        "base": "EUR",
        "rates": {
            "USD": {"rate": 1.0746, "date": "2026-12-16"},
            "UYU": {"rate": 44.74, "date": "2026-12-16"},
        },
    }
)
COSTA = (FIXTURES / "2027-05-costa-site.md").read_text(encoding="utf-8")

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


# The votes copy: one vote saved on the page and two sent by WhatsApp, one with a comment.
VOTES_COPY = json.dumps(
    {
        "as_of": "2027-01-05",
        "votes": [
            {"decision": "alojamiento-lisboa", "choice": "graca", "src": "db"},
            {"decision": "alojamiento-lisboa", "choice": "graca", "src": "wa"},
            {
                "decision": "alojamiento-lisboa",
                "choice": "ninguna",
                "comment": "Muy caro <b>todo</b>",
                "src": "wa",
            },
        ],
    }
)


# Two open votes, and a copy holding a comment saved on the page and one sent by WhatsApp.
DOS_VOTOS = (
    (FIXTURES / "2027-03-lisboa-site.md")
    .read_text(encoding="utf-8")
    .replace("- Status: decided", "- Status: open")
    .replace("- Chosen: tren-sintra\n", "")
)
DOS_VOTOS_COPY = json.dumps(
    {
        "as_of": "2027-01-05",
        "votes": [
            {
                "decision": "alojamiento-lisboa",
                "choice": "ninguna",
                "comment": f"Comentario {source}",
                "src": source,
            }
            for source in ("db", "wa")
        ],
    }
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


# Two stops, a travel day before the first, a place visited from a stop, and flights whose
# airports Madrid and Roma lie close together on the globe.
VECINOS = (
    "# Vecinos inventados, mayo 2027\n\n## Basics\n\n"
    "- **Dates:** 2027-04-30 to 2027-05-06\n- **Travellers:** 2 adultos\n\n"
    "## Day by day\n\n### Day 1, 2027-04-30\n\n- [flight] Montevideo a Madrid\n\n"
    "### Day 2, 2027-05-01\n\n- [activity] Paseo\n- [activity] Museo\n\n"
    "## Page\n\nPrivate words: Nadie\n\n### Stops\n\n"
    "| Stop | Arrive | Nights | By | Coordinates | Label |\n|---|---|---|---|---|---|\n"
    "| Pueblo A | 2027-05-01 | 3 | flight | 40.00, 2.00 | |\n"
    "| Pueblo B | 2027-05-04 | 2 | train | 41.00, 6.00 | |\n\n"
    "### Waypoints\n\n| Place | Coordinates | Kind | Between |\n|---|---|---|---|\n"
    "| Montevideo | -34.84, -56.03 | airport | ida |\n| Madrid | 40.47, -3.56 | airport | ida |\n"
    "| Roma | 41.80, 12.25 | airport | vuelta |\n"
    "| Montevideo | -34.84, -56.03 | airport | vuelta |\n"
    "| Castillo | 40.60, 3.50 | visit | |\n"
)

# A public transport timetable written down with its source and date and no price.
TIMETABLE_ROW = (
    "## Transport\n\n### Leg 1, Pueblo A a Pueblo B\n\n"
    "| Mode | Price | Source | Searched | Page |\n|---|---|---|---|---|\n"
    "| bus | | Transitous | 2026-12-16 | Bus de las 9 |\n\n"
)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """The test pages, served on 127.0.0.1 at a port the OS picks."""
    root = tmp_path_factory.mktemp("site")
    atlas = write_atlas(tmp_path_factory.mktemp("atlas"))
    trips = {
        "lisboa": (
            (FIXTURES / "2027-03-lisboa-site.md").read_text(encoding="utf-8"),
            NOTES,
            VOTES_COPY,
        ),
        # The widest header: seven tabs (tips and votes too) and the currency switch.
        "lisboa-usd": (
            (FIXTURES / "2027-03-lisboa-site.md").read_text(encoding="utf-8"),
            NOTES,
            VOTES_COPY,
            RATES,
        ),
        "dosvotos": (DOS_VOTOS, NOTES, DOS_VOTOS_COPY),
        "pacifico": ((FIXTURES / "2027-07-pacifico-site.md").read_text(encoding="utf-8"),),
        "costa": (COSTA, None, None, RATES),
        # The same invented trip, priced for a family that pays in euros.
        "costa-eur": (
            COSTA.replace("\nTotal:", "\nCurrency: EUR\nTotal:", 1),
            None,
            None,
            EUR_RATES,
        ),
        "dos": (generated_trip(2),),
        "doce": (generated_trip(12),),
        "junto": (generated_trip(8, radius=0.12),),
        "vecinos": (VECINOS,),
        "horario": (generated_trip(2).replace("## Page", TIMETABLE_ROW + "## Page", 1),),
    }
    for name, (text, *copies) in trips.items():
        page = render(build(text, atlas, *copies)[0])
        page = FONTS.sub("", page, count=1).replace(
            '<meta charset="utf-8">', '<meta charset="utf-8">' + STORAGE + STAND_IN, 1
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
    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture(scope="module")
def browser(tmp_path_factory):
    firefox = webdriver.Firefox(tmp_path_factory.mktemp("gecko") / "geckodriver.log")
    firefox.size(1280, 900)
    yield firefox
    firefox.close()


def test_firefox_takes_the_proxy_so_a_page_elsewhere_does_not_load(tmp_path):
    firefox = webdriver.Firefox(tmp_path / "geckodriver.log")  # its own: it ends on an error page
    try:
        with pytest.raises(webdriver.WebDriverError, match="proxyConnectFailure"):
            firefox.open("http://elsewhere.invalid/")
    finally:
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


def go(
    b: webdriver.Firefox, server: str, page: str, mode: str = "", hash_: str = "", store: str = ""
) -> None:
    # A new query every time, so the page loads afresh even when only the hash differs.
    loads = next(LOADS)
    query = (
        f"?load={loads}" + (f"&mode={mode}" if mode else "") + (f"&store={store}" if store else "")
    )
    url = f"{server}/{page}.html{query}#{hash_}"
    if getattr(b, "phone", False):
        b.open(f"{server}/phone.html?u={urllib.parse.quote(url, safe='')}")
        # The frame starts on about:blank, whose readyState is already "complete": wait for
        # the page itself, known by its query.
        b.until(
            lambda: b.js(
                "const w=document.getElementById('f').contentWindow;"
                "return w.location.search===arguments[0]&&w.document.readyState==='complete'",
                query,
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


def test_open_returns_only_once_the_new_page_is_there(browser, server):
    # The same fragment on both addresses is where geckodriver's own wait gives up
    # (tests/webdriver.py, `open`); every answer must come from the page just opened.
    for load in range(8):
        browser.open(f"{server}/dos.html?again={load}#mapa")
        assert browser.js("return location.search") == f"?again={load}"


def test_each_tab_shows_its_view_and_hides_the_others(browser, server):
    go(browser, server, "lisboa")
    assert tabs(browser) == ["mapa", "dias", "precios", "pendientes", "votar", "tips", "notas"]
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


def test_names_of_airports_close_together_on_the_globe_do_not_cover_each_other(browser, server):
    go(browser, server, "vecinos")
    browser.click("#b-glo")

    boxes = browser.js(
        "return [...document.querySelectorAll('#globe text')].map(t=>{const r=t.getBBox();"
        "return [t.textContent,r.x,r.y,r.x+r.width,r.y+r.height]})"
    )
    assert sorted(b[0] for b in boxes) == ["Madrid", "Montevideo", "Roma"]
    for (n, *a), (m, *b) in itertools.combinations(boxes, 2):
        apart = a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
        assert apart, (n, m)


def test_a_visited_place_is_a_named_dot_on_the_map(browser, server):
    go(browser, server, "vecinos")

    assert "Castillo" in browser.js(
        "return [...document.querySelectorAll('#dots .wp')].map(t=>t.textContent)"
    )
    assert browser.js("return document.querySelectorAll('#legs path').length") == 1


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


@pytest.mark.parametrize("page", ["lisboa", "lisboa-usd", "pacifico", "doce", "costa"])
def test_at_360_px_nothing_scrolls_sideways_and_every_tab_is_in_view(phone, server, page):
    for name in (
        "mapa",
        "dias",
        "precios",
        "pendientes",
        "votar",
        "votar-alojamiento-lisboa",
        "tips",
        "notas",
    ):
        go(phone, server, page, hash_=name)
        assert phone.js("return document.documentElement.scrollWidth <= innerWidth"), name
        out = phone.js(
            "const n=document.querySelector('nav').getBoundingClientRect();"
            "return [...document.querySelectorAll('nav a')]"
            ".filter(a=>{const r=a.getBoundingClientRect();"
            "return r.left<n.left-1||r.right>n.right+1||r.height<44}).map(a=>a.textContent)"
        )
        assert out == [], name
        switch = phone.js(
            "return [...document.querySelectorAll('#money:not([hidden]) button')]"
            ".map(b=>{const r=b.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth"
            "&&r.height>=44})"
        )
        assert switch == ([True, True] if page in ("costa", "lisboa-usd") else []), name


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


def test_an_empty_answer_from_the_cache_never_empties_the_notes(browser, server):
    go(browser, server, "lisboa", mode="cachedempty", hash_="notas")
    browser.until(lambda: "tardan en cargar" in text_of(browser, "n-msg"))

    assert "Copia guardada en la página" in browser.js(NOTE_TEXTS)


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


# ---------------------------------------------------------------------------------------
# Votar
# ---------------------------------------------------------------------------------------

CARDS = (
    "return [...document.querySelectorAll('.vcard')]"
    ".map(a=>a.innerText.split('\\n').filter(Boolean))"
)
RESULTS = (
    "return [...document.querySelectorAll('#vres>div>p')]"
    ".map(p=>[...p.children].map(c=>c.textContent).join(': '))"
)
SUBPAGE_VOTE = "alojamiento-lisboa"
SUBPAGE = f"votar-{SUBPAGE_VOTE}"


def text_of(b: webdriver.Firefox, element_id: str) -> str:
    return b.js(f"return document.getElementById('{element_id}').textContent")


def test_the_index_lists_open_votes_first_and_a_card_opens_its_subpage_and_back(browser, server):
    go(browser, server, "lisboa", hash_="votar")

    cards = browser.js(CARDS)
    assert [card[0] for card in cards] == ["¿Dónde dormimos en Lisboa?", "¿Cómo vamos a Sintra?"]
    assert cards[0][1:] == ["2 opciones · 3 votos", "Va ganando: Departamento con cocina"]
    assert cards[1][1:] == ["2 opciones · 0 votos", "Decidido: Tren a Sintra"]
    browser.click(".vcard")
    browser.until(lambda: visible(browser, "#vote-page"))
    assert browser.js("return location.hash") == f"#{SUBPAGE}"
    assert not visible(browser, "#vote-index")
    assert browser.js("return document.activeElement.id") == "vq"
    assert text_of(browser, "vq") == "¿Dónde dormimos en Lisboa?"
    assert text_of(browser, "vd") == "12 al 20 de marzo, para los tres"
    assert browser.js("return document.querySelectorAll('#vopts .opt').length") == 2
    assert browser.js("return document.querySelector('nav [aria-current]').hash") == "#votar"
    browser.click(".back")
    browser.until(lambda: visible(browser, "#vote-index"))
    assert browser.js("return document.activeElement.id") == "vi"


def test_signed_out_the_copy_shows_counts_without_names_and_whatsapp_carries_the_vote(
    browser, server
):
    go(browser, server, "lisboa", hash_=SUBPAGE)

    assert not visible(browser, "#vsave")
    assert browser.js(RESULTS) == [
        "Hotel chico en Alfama: 0 votos",
        "Departamento con cocina: 2 votos",
        "Ninguna me convence: 1 voto",
    ]
    assert "5 de enero de 2027" in text_of(browser, "vsrc")
    assert browser.js("return document.querySelectorAll('#vres small').length") == 0
    assert browser.js(
        "return [...document.querySelectorAll('#vcom .note p')].map(p=>p.textContent)"
    ) == ["Muy caro <b>todo</b>"]
    assert browser.js("return document.querySelectorAll('#vcom b').length") == 0
    browser.click("#vwa")  # nothing chosen: it asks first
    assert text_of(browser, "vmsg") == "Elegí una opción primero."
    browser.click('#vchoices input[value="graca"]')
    href = browser.js("return document.getElementById('vwa').href")
    text = urllib.parse.unquote(href.removeprefix("https://wa.me/?text="))
    assert text == (
        "🗳️ ¿Dónde dormimos en Lisboa? → Departamento con cocina\n"
        "https://claude.ai/public/artifacts/inventado-lisboa#votar-alojamiento-lisboa"
    )


@pytest.mark.parametrize("mode", ["write", "cannull"])
def test_voting_changing_and_withdrawing_a_vote(browser, server, mode):
    go(browser, server, "lisboa", mode=mode, hash_=SUBPAGE)
    browser.until(lambda: visible(browser, "#vsave"))
    # live votes replace the copy's db vote; the WhatsApp votes stay
    browser.until(lambda: "Hotel chico en Alfama: 1 voto" in browser.js(RESULTS))
    assert browser.js(RESULTS)[1:] == [
        "Departamento con cocina: 1 voto",
        "Ninguna me convence: 1 voto",
    ]
    assert "Otra persona" in browser.js("return document.getElementById('vres').textContent")
    assert not visible(browser, "#vdel")

    browser.click('#vchoices input[value="graca"]')
    browser.click("#vsave")
    browser.until(lambda: browser.js("return window.__store['votes/yo']") is not None)
    assert browser.js("return window.__store['votes/yo'].items") == {
        "alojamiento-lisboa": {"choice": "graca", "comment": ""}
    }
    browser.until(lambda: "Departamento con cocina: 2 votos" in browser.js(RESULTS))
    assert text_of(browser, "vmsg").startswith("Voto guardado: Departamento con cocina.")
    assert visible(browser, "#vdel")

    browser.click('#vchoices input[value="ninguna"]')
    browser.type("#vc", "Prefiero Belém")
    browser.click("#vsave")
    browser.until(
        lambda: (
            browser.js("return window.__store['votes/yo'].items['alojamiento-lisboa'].choice")
            == "ninguna"
        )
    )
    assert browser.js("return window.__store['votes/yo'].items['alojamiento-lisboa'].comment") == (
        "Prefiero Belém"
    )
    browser.until(lambda: "Prefiero Belém" in text_of(browser, "vcom"))

    browser.click("#vdel")
    browser.until(
        lambda: browser.js("return window.__store['votes/yo'].items") == {SUBPAGE_VOTE: None}
    )
    assert text_of(browser, "vmsg") == "Voto retirado."
    assert browser.js("return !!document.querySelector('#vchoices input:checked')") is False
    browser.click(".back")
    browser.until(lambda: visible(browser, "#vote-index"))
    assert "Todavía no votaste" in browser.js(CARDS)[0]


CHECKED = "return document.querySelector('#vchoices input:checked')?.value ?? null"


def test_a_returning_voter_sees_the_stored_vote_when_it_arrives_after_the_subpage(browser, server):
    go(browser, server, "lisboa", mode="voted", hash_=SUBPAGE)
    assert browser.js(CHECKED) is None  # the snapshot is not there yet

    browser.until(lambda: browser.js(CHECKED) == "graca", timeout=5)
    assert text_of(browser, "vmsg").startswith("Votaste por Departamento con cocina.")
    assert visible(browser, "#vdel")
    assert "%E2%86%92%20Departamento%20con%20cocina" in browser.js(
        "return document.getElementById('vwa').href"
    )
    assert browser.js("return document.activeElement.id") == "vq"


def test_a_late_snapshot_never_overwrites_a_choice_the_reader_made(browser, server):
    go(browser, server, "lisboa", mode="voted", hash_=SUBPAGE)
    browser.click('#vchoices input[value="miradouro"]')

    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"), timeout=5)
    browser.until(lambda: visible(browser, "#vdel"))
    assert browser.js(CHECKED) == "miradouro"
    assert "Hotel%20chico%20en%20Alfama" in browser.js("return document.getElementById('vwa').href")


def test_a_vote_changed_on_another_device_fills_an_untouched_form(browser, server):
    go(browser, server, "lisboa", mode="write", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    assert browser.js(CHECKED) is None

    browser.js(
        "window.__store['votes/yo']={items:{'alojamiento-lisboa':"
        "{choice:'ninguna',comment:'Muy lejos'}}};window.__emit()"
    )
    browser.until(lambda: browser.js(CHECKED) == "ninguna")
    assert browser.js("return document.getElementById('vc').value") == "Muy lejos"
    assert not browser.js("return document.getElementById('vc').disabled")


def test_a_save_that_ends_on_another_subpage_says_nothing_there(browser, server):
    go(browser, server, "lisboa", mode="slow", hash_=SUBPAGE)
    browser.until(lambda: visible(browser, "#vsave"))

    browser.click('#vchoices input[value="graca"]')
    browser.click("#vsave")
    browser.js("location.hash='#votar-ir-a-sintra'")
    browser.until(lambda: browser.js("return window.__store['votes/yo']") is not None)
    browser.until(lambda: not browser.js("return document.getElementById('vsave').disabled"))
    assert "Voto guardado" not in text_of(browser, "vmsg")
    assert text_of(browser, "vq") == "¿Cómo vamos a Sintra?"
    browser.click(".back")
    browser.until(lambda: visible(browser, "#vote-index"))
    assert "Todavía no votaste" not in browser.js(CARDS)[0]


def test_a_refused_vote_keeps_the_choice_and_says_why(browser, server):
    go(browser, server, "lisboa", mode="refused", hash_=SUBPAGE)
    browser.until(lambda: visible(browser, "#vsave"))

    browser.click('#vchoices input[value="miradouro"]')
    browser.click("#vsave")
    browser.until(lambda: "invitación" in text_of(browser, "vmsg"))
    assert (
        browser.js("return document.querySelector('#vchoices input:checked').value") == "miradouro"
    )
    assert browser.js("return window.__writes") == 0
    assert not browser.js("return document.getElementById('vsave').disabled")


def test_a_decided_vote_shows_its_choice_and_no_vote_control(browser, server):
    go(browser, server, "lisboa", mode="write", hash_="votar-ir-a-sintra")

    assert visible(browser, "#vdone")
    assert text_of(browser, "vdone").startswith("Decidido: Tren a Sintra.")
    assert not visible(browser, "#vf")
    assert browser.js(
        "return [...document.querySelectorAll('.opt.win h3')].map(h=>h.textContent)"
    ) == ["Tren a Sintra"]


def test_a_stored_vote_for_an_option_not_on_the_page_is_not_counted(browser, server):
    go(browser, server, "lisboa", mode="write", hash_="votar-ir-a-sintra")
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))

    assert browser.js(RESULTS) == [
        "Tren a Sintra: 0 votos",
        "Auto por un día: 0 votos",
        "Ninguna me convence: 0 votos",
    ]
    browser.click(".back")
    browser.until(lambda: visible(browser, "#vote-index"))
    assert browser.js(CARDS)[1][1] == "2 opciones · 0 votos"


# --- a write in flight, a write that fails, and other people's or devices' writes meanwhile

OTHER = "votar-ir-a-sintra"  # an open vote on the "dosvotos" page
MINE = "return window.__store['votes/yo']?.items ?? null"
LOCKED = (
    "return ['#vc','#vsave','#vdel','#vchoices input'].map(q=>document.querySelector(q).disabled)"
)


def pick(b: webdriver.Firefox, option: str) -> None:
    b.click(f'#vchoices input[value="{option}"]')


def store_mine(b: webdriver.Firefox, votes: dict) -> None:
    """Votes this reader saved before, on another device."""
    b.js(
        "window.__store['votes/yo']={items:Object.fromEntries(Object.entries(arguments[0])"
        ".map(([k,c])=>[k,{choice:c,comment:''}]))};window.__emit()",
        votes,
    )


def leave(b: webdriver.Firefox, hash_: str, shown: str) -> None:
    b.js("location.hash=arguments[0]", hash_)
    b.until(lambda: visible(b, shown))


def test_saving_and_withdrawing_one_vote_leaves_the_readers_other_votes_as_they_were(
    browser, server
):
    go(browser, server, "dosvotos", mode="write", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    store_mine(browser, {"ir-a-sintra": "auto-dia"})
    other = {"choice": "auto-dia", "comment": ""}

    pick(browser, "graca")
    browser.click("#vsave")
    browser.until(lambda: text_of(browser, "vmsg").startswith("Voto guardado"))
    assert browser.js(MINE) == {
        "ir-a-sintra": other,
        SUBPAGE_VOTE: {"choice": "graca", "comment": ""},
    }
    browser.click("#vdel")
    browser.until(lambda: text_of(browser, "vmsg") == "Voto retirado.")
    assert browser.js(MINE) == {"ir-a-sintra": other, SUBPAGE_VOTE: None}


def test_a_vote_saved_on_another_device_during_a_save_is_not_lost(browser, server):
    go(browser, server, "dosvotos", mode="slow", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    store_mine(browser, {SUBPAGE_VOTE: "miradouro"})
    browser.until(lambda: browser.js(CHECKED) == "miradouro")

    pick(browser, "graca")
    browser.click("#vsave")
    browser.js("window.__store['votes/yo'].items['ir-a-sintra']={choice:'auto-dia',comment:''}")
    browser.until(lambda: text_of(browser, "vmsg").startswith("Voto guardado"))
    assert {k: v["choice"] for k, v in browser.js(MINE).items()} == {
        SUBPAGE_VOTE: "graca",
        "ir-a-sintra": "auto-dia",
    }


def test_a_withdrawn_vote_reads_as_no_vote_after_a_reload_of_the_votes(browser, server):
    go(browser, server, "dosvotos", mode="write", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    browser.js("window.__store['votes/yo']={items:{'alojamiento-lisboa':null}};window.__emit()")

    leave(browser, "votar", "#vote-index")
    leave(browser, SUBPAGE, "#vote-page")
    assert text_of(browser, "vmsg").startswith("Elegí una opción y guardala")


def test_a_vote_reopened_during_its_save_shows_the_choice_being_saved(browser, server):
    go(browser, server, "dosvotos", mode="slow", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    store_mine(browser, {SUBPAGE_VOTE: "miradouro"})
    browser.until(lambda: browser.js(CHECKED) == "miradouro")

    pick(browser, "graca")
    browser.click("#vsave")
    leave(browser, "votar", "#vote-index")
    leave(browser, SUBPAGE, "#vote-page")
    assert browser.js(CHECKED) == "graca"
    assert text_of(browser, "vmsg") == "Guardando…"
    assert browser.js(LOCKED) == [True] * 4
    browser.until(lambda: text_of(browser, "vmsg").startswith("Voto guardado: Departamento"))
    assert browser.js(CHECKED) == "graca"
    assert "Departamento%20con%20cocina" in browser.js("return document.getElementById('vwa').href")
    assert browser.js(LOCKED) == [True, False, False, False]  # the comment goes with "ninguna"


@pytest.mark.parametrize("button", ["#vsave", "#vdel"])
def test_the_form_is_locked_while_its_vote_is_written_and_then_shows_what_is_stored(
    browser, server, button
):
    go(browser, server, "dosvotos", mode="slow", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    store_mine(browser, {SUBPAGE_VOTE: "ninguna"})
    browser.until(lambda: browser.js(CHECKED) == "ninguna")

    browser.click(button)
    assert browser.js(LOCKED) == [True] * 4
    browser.js("document.querySelector('#vchoices input[value=graca]').click()")  # does nothing
    browser.until(lambda: not browser.js("return document.getElementById('vsave').disabled"))
    stored = "ninguna" if button == "#vsave" else None
    assert browser.js(CHECKED) == stored
    assert browser.js(LOCKED) == [stored is None, False, False, False]


def test_another_votes_choices_stay_free_during_a_save_but_not_its_buttons(browser, server):
    go(browser, server, "dosvotos", mode="slow", hash_=SUBPAGE)
    browser.until(lambda: visible(browser, "#vsave"))

    pick(browser, "graca")
    browser.click("#vsave")
    leave(browser, OTHER, "#vote-page")
    browser.until(lambda: text_of(browser, "vq") == "¿Cómo vamos a Sintra?")
    assert browser.js(LOCKED) == [True, True, True, False]
    pick(browser, "auto-dia")
    browser.until(lambda: not browser.js("return document.getElementById('vsave').disabled"))
    assert browser.js(CHECKED) == "auto-dia"
    assert not visible(browser, "#vfail")


@pytest.mark.parametrize(("hash_", "shown"), [("votar", "#vote-index"), ("mapa", "#v-mapa")])
def test_a_save_that_fails_after_leaving_is_said_on_any_tab_and_keeps_the_choice(
    browser, server, hash_, shown
):
    go(browser, server, "dosvotos", mode="slowrefused", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))

    pick(browser, "graca")
    browser.click("#vsave")
    leave(browser, hash_, shown)
    browser.until(lambda: visible(browser, "#vfail"))
    assert "No se guardó tu voto en «¿Dónde dormimos en Lisboa?»" in text_of(browser, "vfail")
    browser.click("#vfail a")
    browser.until(lambda: visible(browser, "#vote-page"))
    assert browser.js(CHECKED) == "graca"
    assert "invitación" in text_of(browser, "vmsg")
    assert not visible(browser, "#vfail")
    assert browser.js(MINE) is None


def test_a_withdrawal_that_fails_after_leaving_is_said_and_the_stored_vote_stays(browser, server):
    go(browser, server, "dosvotos", mode="slowrefused", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    store_mine(browser, {SUBPAGE_VOTE: "graca"})
    browser.until(lambda: visible(browser, "#vdel"))

    browser.click("#vdel")
    leave(browser, "votar", "#vote-index")
    browser.until(lambda: visible(browser, "#vfail"))
    assert "No se retiró tu voto" in text_of(browser, "vfail")
    browser.click("#vfail a")
    browser.until(lambda: visible(browser, "#vote-page"))
    assert browser.js(CHECKED) == "graca"
    assert text_of(browser, "vmsg").startswith("No se pudo retirar el voto.")


@pytest.mark.parametrize(
    ("button", "checked", "said"),
    [
        ("#vsave", "miradouro", "No se pudo guardar el voto."),
        ("#vdel", "graca", "No se pudo retirar el voto."),
    ],
)
def test_a_write_shown_at_once_and_then_refused_ends_on_the_stored_vote_and_says_so(
    browser, server, button, checked, said
):
    go(browser, server, "dosvotos", mode="optrefused", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    store_mine(browser, {SUBPAGE_VOTE: "graca"})
    browser.until(lambda: browser.js(CHECKED) == "graca")

    pick(browser, "miradouro")
    browser.click(button)
    browser.until(lambda: text_of(browser, "vmsg").startswith(said))
    browser.js("window.__emit()")  # the host's own correction
    assert text_of(browser, "vmsg").startswith(said)
    assert browser.js(CHECKED) == checked
    assert browser.js(MINE)[SUBPAGE_VOTE]["choice"] == "graca"
    assert "Departamento con cocina: 1 voto" in browser.js(RESULTS)


def test_a_snapshot_during_a_withdrawal_does_not_change_the_form_or_its_message(browser, server):
    go(browser, server, "dosvotos", mode="optrefused", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    store_mine(browser, {SUBPAGE_VOTE: "graca"})
    browser.until(lambda: browser.js(CHECKED) == "graca")

    # Read in the same script as the withdrawal, before it is refused.
    said, checked = browser.js(
        "document.getElementById('vdel').click();window.__store['votes/yo'].items={};"
        "window.__emit();return [document.getElementById('vmsg').textContent,"
        "document.querySelector('#vchoices input:checked')?.value ?? null]"
    )
    assert (said, checked) == ("Retirando…", "graca")


def test_a_first_save_waits_for_another_devices_and_both_votes_stay(browser, server):
    go(browser, server, "dosvotos", mode="write", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    # The other device is this same reader ("yo"), half way through its own first save, which
    # replaces the document whole.
    browser.js("window.__leases['votes/yo']={holder:'yo',until:Date.now()+60000}")

    pick(browser, "graca")
    browser.click("#vsave")
    browser.js(
        "setTimeout(()=>{window.__store['votes/yo']="
        "{items:{'ir-a-sintra':{choice:'auto-dia',comment:''}}};window.__emit()},300)"
    )
    browser.until(lambda: text_of(browser, "vmsg").startswith("Voto guardado"))
    assert browser.js(MINE) == {
        SUBPAGE_VOTE: {"choice": "graca", "comment": ""},
        "ir-a-sintra": {"choice": "auto-dia", "comment": ""},
    }


@pytest.mark.parametrize(
    "setup",
    [
        "",
        "window.__nolease=true",
        "window.__leasemakes=true",
        # Left behind by a device that never finished: it ends in half a second.
        "window.__leases['votes/yo']={holder:'otro',until:Date.now()+500}",
    ],
)
def test_a_first_save_works_with_a_lease_without_one_and_after_an_abandoned_one(
    browser, server, setup
):
    go(browser, server, "dosvotos", mode="write", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    browser.js(setup)

    pick(browser, "graca")
    browser.click("#vsave")
    browser.until(lambda: text_of(browser, "vmsg").startswith("Voto guardado"))
    assert browser.js(MINE) == {SUBPAGE_VOTE: {"choice": "graca", "comment": ""}}
    if "nolease" not in setup:
        lease = browser.js("return window.__leases['votes/yo']")
        assert lease["holder"] not in ("yo", "otro")  # this page load, not the reader


def test_a_vote_is_saved_when_its_document_is_deleted_during_the_write(browser, server):
    go(browser, server, "dosvotos", mode="slow", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    store_mine(browser, {"ir-a-sintra": "auto-dia"})

    pick(browser, "graca")
    browser.click("#vsave")
    browser.js("setTimeout(()=>{delete window.__store['votes/yo']},200)")
    browser.until(lambda: text_of(browser, "vmsg").startswith("Voto guardado"))
    assert browser.js(MINE) == {SUBPAGE_VOTE: {"choice": "graca", "comment": ""}}


def test_a_save_that_never_started_does_not_take_back_a_vote_that_arrived_meanwhile(
    browser, server
):
    go(browser, server, "dosvotos", mode="write", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    # While the document is read, the votes of another device arrive; then the read fails.
    browser.js(
        "window.__onget=async()=>{window.__store['votes/yo']="
        "{items:{'alojamiento-lisboa':{choice:'graca',comment:''}}};window.__emit();"
        "throw Object.assign(new Error('x'),{code:'unavailable'})}"
    )

    pick(browser, "miradouro")
    browser.click("#vsave")
    browser.until(lambda: text_of(browser, "vmsg").startswith("No se pudo guardar el voto."))
    assert visible(browser, "#vdel")
    leave(browser, "votar", "#vote-index")
    assert "Todavía no votaste" not in browser.js(CARDS)[0]


def test_a_failed_vote_opened_again_can_be_edited_and_a_later_snapshot_does_not_wipe_it(
    browser, server
):
    go(browser, server, "dosvotos", mode="slowrefused", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))

    pick(browser, "ninguna")
    browser.type("#vc", "Muy caro")
    browser.click("#vsave")
    leave(browser, "votar", "#vote-index")
    browser.until(lambda: visible(browser, "#vfail"))
    browser.click("#vfail a")
    browser.until(lambda: visible(browser, "#vote-page"))
    assert browser.js(LOCKED) == [False, False, False, False]
    store_mine(browser, {SUBPAGE_VOTE: "graca"})
    assert browser.js(CHECKED) == "ninguna"
    assert browser.js("return document.getElementById('vc').value") == "Muy caro"


def test_a_save_before_the_first_snapshot_shows_the_readers_other_stored_vote(browser, server):
    go(browser, server, "dosvotos", mode="votedheld", hash_=OTHER)
    browser.until(lambda: visible(browser, "#vsave"))

    pick(browser, "auto-dia")
    browser.click("#vsave")
    browser.until(lambda: text_of(browser, "vmsg").startswith("Voto guardado"))
    leave(browser, SUBPAGE, "#vote-page")
    browser.until(lambda: text_of(browser, "vq") == "¿Dónde dormimos en Lisboa?")
    assert "en vivo" not in text_of(browser, "vsrc")
    assert browser.js(CHECKED) == "graca"


def test_a_save_that_fails_once_votes_cannot_be_written_only_offers_whatsapp(browser, server):
    go(browser, server, "dosvotos", mode="optrefused", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))

    pick(browser, "graca")
    browser.click("#vsave")
    browser.js("window.__fail('votes')")
    browser.until(lambda: text_of(browser, "vmsg").startswith("No se pudo guardar el voto."))
    assert "Votá por WhatsApp" in text_of(browser, "vmsg")
    assert "Probá de nuevo" not in text_of(browser, "vmsg")


# --- votes the database has not confirmed, or stops sending


@pytest.mark.parametrize("mode", ["cached", "cachedempty"])
def test_votes_not_confirmed_by_the_database_never_replace_the_copy(browser, server, mode):
    go(browser, server, "dosvotos", mode=mode, hash_=SUBPAGE)
    browser.until(lambda: "tardan en cargar" in text_of(browser, "vsrc"))

    assert "Votos copiados en la página el 5 de enero de 2027" in text_of(browser, "vsrc")
    assert browser.js(RESULTS)[2] == "Ninguna me convence: 2 votos"
    leave(browser, "votar", "#vote-index")
    assert "Todavía no votaste" not in browser.js(CARDS)[0]  # not known yet
    browser.js("window.__cached=false;window.__emit()")
    browser.until(lambda: "en vivo" in text_of(browser, "vasof"))
    assert "Todavía no votaste" in browser.js(CARDS)[0]
    assert "tardan" not in text_of(browser, "vasof")


def test_a_cached_snapshot_after_a_live_one_is_not_called_live(browser, server):
    go(browser, server, "dosvotos", mode="write", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    before = browser.js(RESULTS)

    browser.js("window.__cached=true;delete window.__store['votes/otra'];window.__emit()")
    assert "en vivo" not in text_of(browser, "vsrc")
    assert "puede faltar algún voto" in text_of(browser, "vsrc")
    assert browser.js(RESULTS) == before


def test_nothing_is_written_over_a_document_the_database_has_not_confirmed(browser, server):
    go(browser, server, "dosvotos", mode="cached", hash_=SUBPAGE)
    browser.until(lambda: visible(browser, "#vsave"))

    pick(browser, "graca")
    browser.click("#vsave")
    browser.until(lambda: text_of(browser, "vmsg").startswith("No se pudo guardar el voto."))
    leave(browser, "notas", "#v-notas")
    browser.type("#n-text", "Una nota")
    browser.click("#save")
    browser.until(lambda: text_of(browser, "n-msg").startswith("No se pudo guardar."))
    assert browser.js("return window.__writes") == 0


def test_when_the_live_votes_end_the_copy_comes_back_and_voting_is_by_whatsapp(browser, server):
    go(browser, server, "dosvotos", mode="write", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    store_mine(browser, {SUBPAGE_VOTE: "graca"})
    browser.until(lambda: visible(browser, "#vdel"))

    browser.js("window.__fail('votes')")
    assert text_of(browser, "vmsg").startswith("No se pudieron cargar los votos.")
    assert "Votos copiados en la página" in text_of(browser, "vsrc")
    assert browser.js(RESULTS)[2] == "Ninguna me convence: 2 votos"
    assert not visible(browser, "#vsave") and not visible(browser, "#vdel")
    leave(browser, "votar", "#vote-index")
    leave(browser, SUBPAGE, "#vote-page")
    assert text_of(browser, "vmsg") == (
        "Votaste por Departamento con cocina. Desde acá no se puede cambiar: avisá por WhatsApp."
    )


def test_a_voter_with_no_write_access_is_not_offered_to_change_the_vote(browser, server):
    go(browser, server, "dosvotos", mode="nowrite", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    store_mine(browser, {SUBPAGE_VOTE: "graca"})

    browser.until(lambda: text_of(browser, "vmsg").startswith("Votaste por"))
    assert "Podés cambiarlo" not in text_of(browser, "vmsg")
    assert not visible(browser, "#vsave") and not visible(browser, "#vdel")


LOCKED_OUT = "Ya voté en la página y no puedo cambiarlo ahí."
SENT = "return decodeURIComponent(document.getElementById('vwa').href)"


def test_the_whatsapp_text_says_when_a_stored_vote_cannot_be_changed_on_the_page(browser, server):
    go(browser, server, "dosvotos", mode="nowrite", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    assert LOCKED_OUT not in browser.js(SENT)  # nothing stored
    store_mine(browser, {SUBPAGE_VOTE: "graca"})
    assert LOCKED_OUT in browser.js(SENT)

    go(browser, server, "dosvotos", mode="write", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    store_mine(browser, {SUBPAGE_VOTE: "graca"})
    assert LOCKED_OUT not in browser.js(SENT)
    browser.js("window.__fail('votes')")  # it can no longer be written
    assert LOCKED_OUT in browser.js(SENT)


def test_a_voter_with_no_write_access_whose_option_is_gone_votes_again_by_whatsapp(browser, server):
    go(browser, server, "dosvotos", mode="nowrite", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    store_mine(browser, {SUBPAGE_VOTE: "no-existe"})

    assert text_of(browser, "vmsg").endswith("Votá de nuevo por WhatsApp.")
    assert LOCKED_OUT not in browser.js(SENT)  # that stored vote is not counted


COMMENTS = "return [...document.querySelectorAll('#vcom .note p')].map(p=>p.textContent)"


def test_live_votes_replace_the_copied_comments_saved_on_the_page(browser, server):
    go(browser, server, "dosvotos", hash_=SUBPAGE)
    assert browser.js(COMMENTS) == ["Comentario db", "Comentario wa"]

    go(browser, server, "dosvotos", mode="write", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))
    assert browser.js(COMMENTS) == ["Comentario wa"]


@pytest.mark.parametrize("comment", [{"a": 1}, ["x"], 7, "x" * 201])
def test_a_stored_comment_that_is_not_short_text_is_not_shown_and_the_vote_counts(
    browser, server, comment
):
    go(browser, server, "dosvotos", mode="write", hash_=SUBPAGE)
    browser.until(lambda: "en vivo" in text_of(browser, "vsrc"))

    browser.js(
        "window.__store['votes/otra'].items['alojamiento-lisboa']="
        "{choice:'ninguna',comment:arguments[0]};window.__emit()",
        comment,
    )
    assert browser.js(RESULTS)[2] == "Ninguna me convence: 2 votos"
    assert browser.js(COMMENTS) == ["Comentario wa"]


def test_the_vote_form_says_who_sees_the_vote(browser, server):
    go(browser, server, "dosvotos", hash_=SUBPAGE)

    assert visible(browser, "#vwho")
    saved, copied, _ = text_of(browser, "vwho").split(".")
    assert saved.startswith("Si guardás acá") and "tu nombre, tu voto y tu comentario" in saved
    assert "sin nombre" in copied and "cualquiera con el enlace" in copied


def test_a_trip_with_no_vote_has_no_votar_tab(browser, server):
    go(browser, server, "pacifico")
    assert "votar" not in tabs(browser)

    go(browser, server, "pacifico", hash_="votar-algo")
    assert visible(browser, "#v-mapa")
    assert not visible(browser, "#v-votar")


def test_falta_decidir_links_to_the_open_votes(browser, server):
    go(browser, server, "lisboa", hash_="pendientes")

    assert text_of(browser, "vote-hint") == "Hay 1 votación abierta: votá acá."
    browser.click("#vote-hint a")
    browser.until(lambda: visible(browser, "#v-votar"))


# ---------------------------------------------------------------------------------------
# Día por día and Precios
# ---------------------------------------------------------------------------------------


def test_the_day_by_day_shows_each_stays_dates_and_one_line_day_labels(browser, server):
    go(browser, server, "vecinos", hash_="dias")

    sides = browser.js(
        "return [...document.querySelectorAll('.stop>div:first-child')].map(d=>d.innerText)"
    )
    assert sides[0] == "El viaje de ida"
    assert [line for line in sides[1].split("\n") if line][:4] == [
        "1",
        "Pueblo A",
        "1 al 4 de mayo",
        "3 noches",
    ]
    # Each label's text as line boxes: one box is one line.
    labels = browser.js(
        "return [...document.querySelectorAll('.day>b')].map(b=>{const r=document.createRange();"
        "r.selectNodeContents(b);return [b.textContent,r.getClientRects().length]})"
    )
    assert labels == [["vie 30 abr", 1], ["sáb 1", 1]]
    gap = browser.js(
        "const [a,b]=document.querySelectorAll('.stop .day>div>div');"
        "return b.getBoundingClientRect().top-a.getBoundingClientRect().bottom"
    )
    assert gap >= 10


def test_the_stop_name_sits_close_under_its_number(browser, server):
    go(browser, server, "vecinos", hash_="dias")

    gap = browser.js(
        "const s=document.querySelectorAll('.stop')[1];"
        "return s.querySelector('h3').getBoundingClientRect().top"
        "-s.querySelector('.num').getBoundingClientRect().bottom"
    )
    assert gap < 12


PRICE_ROW = (
    "const r=[...document.querySelectorAll('#prices .row')]"
    ".find(r=>r.querySelector('.pr').textContent.startsWith('96 USD'));"
    "const top=c=>r.querySelector(c).getBoundingClientRect().top;"
)


def test_only_the_amount_of_a_price_is_big(browser, server):
    go(browser, server, "lisboa", hash_="precios")

    big, small = browser.js(
        PRICE_ROW + "return [r.querySelector('.pr b').textContent,"
        "r.querySelector('.pr small').textContent]"
    )
    assert (big, small) == ("96 USD", "por noche, impuestos no indicados")


def test_a_row_with_no_price_still_shows_its_source_and_search_date(browser, server):
    go(browser, server, "horario", hash_="precios")

    shown = browser.js("return document.querySelector('#prices .row').textContent")
    assert "Transitous, buscado el" in shown
    assert "sin precio" in shown


def test_on_a_phone_the_price_comes_right_under_the_title(phone, server):
    go(phone, server, "lisboa", hash_="precios")

    assert phone.js(PRICE_ROW + "return top('.t')<top('.pr')&&top('.pr')<top('.d')")


@pytest.mark.parametrize("page", ["vecinos", "lisboa"])
def test_on_a_phone_every_day_label_is_one_line(phone, server, page):
    go(phone, server, page, hash_="dias")

    lines = phone.js(
        "return [...document.querySelectorAll('.day>b')].map(b=>{const r=document.createRange();"
        "r.selectNodeContents(b);return r.getClientRects().length})"
    )
    assert lines and set(lines) == {1}


# ---------------------------------------------------------------------------------------
# Prices in USD or as written
# ---------------------------------------------------------------------------------------

# The text of every element in a box that is on the screen, in order.
SHOWN = (
    "return [...document.querySelectorAll(arguments[0])].filter(e=>e.checkVisibility())"
    ".map(e=>e.textContent)"
)
POSADA = "#prices .row:nth-of-type(4) .pr *"  # Alojamiento: its first row


def money(b: webdriver.Firefox) -> list[str]:
    return b.js(
        "return [document.documentElement.dataset.money,"
        "...[...document.querySelectorAll('#money button')].map(b=>b.getAttribute('aria-pressed'))]"
    )


def test_prices_start_in_usd_with_the_whole_original_line_below(browser, server):
    go(browser, server, "costa", hash_="precios")

    assert money(browser) == ["conv", "true", "false"]
    assert browser.js(SHOWN, ".total *") == ["≈ 1250 USD", "52.000 UYU para los dos, sin vuelos"]
    rows = browser.js(
        "return [...document.querySelectorAll('#prices .row')].map(r=>"
        "[r.querySelector('.t').textContent,"
        "[...r.querySelectorAll('.pr *')].filter(e=>e.checkVisibility()).map(e=>e.textContent)])"
    )
    assert rows == [
        ["Vuelo a Puerto Viejo", ["1.250 USD"]],  # already in USD: as it is, no "≈"
        ["Posada del Faro", ["≈ 354 USD", "14.714 UYU por dos noches (7.357 cada una)"]],
        ["Hostel del Muelle", ["59.63 EUR", "por noche"]],  # not clearly written: as written
        ["Ómnibus a Cabo Norte", ["≈ 2,58 USD", "2,40 EUR"]],
        ["Remise a Cabo Norte", ["3.500 ARS"]],  # no rate: as written
    ]
    assert browser.js(SHOWN, "footer #fxsrc") == [
        (
            "Conversión aproximada a dólares: Frankfurter, cambio del 16 de diciembre de 2026"
            " (1 USD = 0,92987 EUR) y del 15 de diciembre de 2026 (1 USD = 41,6 UYU). Es un cambio"
            " de"
            " referencia, no el que cobra un banco o una tarjeta."
        )
    ]


KIWI = "1.250 USD · Kiwi, buscado el 15 de diciembre de 2026"
AIRBNB = "14.714 UYU por dos noches · Airbnb, buscado el 15 de diciembre de 2026"


def test_original_shows_every_tab_as_written_and_usd_comes_back(browser, server):
    tabs_ = {
        "precios": (
            ".total *, #prices .pr *",
            ["≈ 1250 USD", "52.000 UYU para los dos, sin vuelos", "1.250 USD", "≈ 354 USD"],
            ["52.000 UYU", "para los dos, sin vuelos", "1.250 USD", "14.714 UYU"],
        ),
        "dias": (
            "#days small",
            [KIWI, "≈ 354 USD", AIRBNB],  # the conversion, then the whole price line
            [KIWI, AIRBNB],
        ),
        "votar-donde-dormir": (
            "#vopts .opt :is(b,small)",
            ["≈ 354 USD", "14.714 UYU por dos noches (7.357 cada una)"],
            ["14.714 UYU", "por dos noches (7.357 cada una)"],
        ),
    }
    for hash_, (css, usd, original) in tabs_.items():
        go(browser, server, "costa", hash_=hash_)
        assert browser.js(SHOWN, css)[: len(usd)] == usd, hash_
        browser.click('#money [data-money="orig"]')
        assert money(browser) == ["orig", "false", "true"]
        assert browser.js(SHOWN, css)[: len(original)] == original, hash_
        assert browser.js(SHOWN, "#fxsrc") == []
        browser.click('#money [data-money="conv"]')
        assert browser.js(SHOWN, css)[: len(usd)] == usd, hash_


def test_the_choice_is_kept_after_a_reload(browser, server):
    go(browser, server, "costa", hash_="precios")
    browser.click('#money [data-money="orig"]')

    go(browser, server, "costa", hash_="precios", store="keep")
    assert money(browser) == ["orig", "false", "true"]
    go(browser, server, "costa", hash_="precios")  # storage emptied: USD again
    assert money(browser) == ["conv", "true", "false"]


def test_storage_that_throws_keeps_the_choice_for_the_visit(browser, server):
    go(browser, server, "costa", hash_="precios", store="throw")

    assert browser.js("try{localStorage;return false}catch{return true}")
    assert money(browser) == ["conv", "true", "false"]
    browser.click('#money [data-money="orig"]')
    assert money(browser) == ["orig", "false", "true"]
    assert browser.js(SHOWN, ".total b") == ["52.000 UYU"]


def prices(b: webdriver.Firefox) -> list[list]:
    """Each row of the prices tab: its title and the price texts on the screen."""
    return b.js(
        "return [...document.querySelectorAll('#prices .row')].map(r=>"
        "[r.querySelector('.t').textContent,"
        "[...r.querySelectorAll('.pr *')].filter(e=>e.checkVisibility()).map(e=>e.textContent)])"
    )


def test_a_eur_trip_opens_in_euros_and_switches_both_ways(browser, server):
    go(browser, server, "costa-eur", hash_="precios")

    assert money(browser) == ["conv", "true", "false"]
    assert browser.js(SHOWN, "#money button") == ["EUR", "Original"]
    assert "euros" in browser.js("return document.getElementById('money').ariaLabel")
    # By hand at 1.0746 USD and 44.74 UYU to the euro: 52000/44.74, 1250/1.0746, 14714/44.74.
    assert browser.js(SHOWN, ".total *") == ["≈ 1162 EUR", "52.000 UYU para los dos, sin vuelos"]
    euros = [
        ["Vuelo a Puerto Viejo", ["≈ 1163 EUR", "1.250 USD"]],
        ["Posada del Faro", ["≈ 329 EUR", "14.714 UYU por dos noches (7.357 cada una)"]],
        ["Hostel del Muelle", ["59.63 EUR", "por noche"]],  # in euros already: as written
        ["Ómnibus a Cabo Norte", ["2,40 EUR"]],
        ["Remise a Cabo Norte", ["3.500 ARS"]],  # no rate: as written
    ]
    assert prices(browser) == euros
    assert browser.js(SHOWN, "footer #fxsrc") == [
        (
            "Conversión aproximada a euros: Frankfurter, cambio del 16 de diciembre de 2026"
            " (1 EUR = 1,0746 USD; 1 EUR = 44,74 UYU). Es un cambio de"
            " referencia, no el que cobra un banco o una tarjeta."
        )
    ]

    browser.click('#money [data-money="orig"]')
    assert money(browser) == ["orig", "false", "true"]
    assert browser.js(SHOWN, ".total *") == ["52.000 UYU", "para los dos, sin vuelos"]
    assert prices(browser)[:2] == [
        ["Vuelo a Puerto Viejo", ["1.250 USD"]],
        ["Posada del Faro", ["14.714 UYU", "por dos noches (7.357 cada una)"]],
    ]
    browser.click('#money [data-money="conv"]')
    assert money(browser) == ["conv", "true", "false"]
    assert prices(browser) == euros


@pytest.mark.parametrize(("stored", "lands_on"), [("usd", "conv"), ("orig", "orig")])
def test_a_choice_stored_by_the_usd_page_lands_on_the_trips_currency(
    browser, server, stored, lands_on
):
    go(browser, server, "costa-eur", hash_="precios")
    browser.js(f"localStorage.setItem('viaje-moneda','{stored}')")

    go(browser, server, "costa-eur", hash_="precios", store="keep")

    assert money(browser)[0] == lands_on
    total = "≈ 1162 EUR" if lands_on == "conv" else "52.000 UYU"
    assert browser.js(SHOWN, ".total b") == [total]


def test_switching_keeps_an_unsaved_vote_choice_the_subpage_and_the_scroll(browser, server):
    browser.size(1280, 500)
    try:
        go(browser, server, "costa", mode="write", hash_="votar-donde-dormir")
        browser.until(lambda: visible(browser, "#vsave"))
        browser.click('#vchoices input[value="hostel"]')
        browser.js("scrollTo(0,300)")
        at = browser.js("return scrollY")

        browser.js("document.querySelector('#money [data-money=\"orig\"]').click()")

        assert at > 0 and browser.js("return scrollY") == at
        assert (
            browser.js("return document.querySelector('#vchoices input:checked').value") == "hostel"
        )
        assert (
            visible(browser, "#vote-page")
            and browser.js("return location.hash") == "#votar-donde-dormir"
        )
        assert browser.js("return window.__writes") == 0
    finally:
        browser.size(1280, 900)


def test_a_trip_with_no_rates_has_no_switch_and_shows_prices_as_written(browser, server):
    go(browser, server, "lisboa", hash_="precios")

    assert not visible(browser, "#money") and not visible(browser, "#fxsrc")
    assert browser.js("return document.documentElement.dataset.money") is None
    assert browser.js("return document.querySelectorAll('main :is(.fxc,.fxo)').length") == 0


# ---------------------------------------------------------------------------------------
# Tips
# ---------------------------------------------------------------------------------------


def test_tips_are_grouped_by_stop_in_the_routes_order_with_its_numbers(browser, server):
    go(browser, server, "lisboa", hash_="tips")

    groups = browser.js(
        "return [...document.querySelectorAll('#tiplist>.stop>div:first-child')]"
        ".map(d=>[d.querySelector('.num')?.textContent??null,d.querySelector('h3').textContent])"
    )
    # Lisboa is stops 1 and 3; the heading that names no stop comes last, with no number.
    assert groups == [["1·3", "Lisboa"], ["2", "Sintra"], ["4", "Tróia"], [None, "Oporto"]]
    assert browser.js("return scrollY") == 0


def test_each_tip_says_in_words_whether_its_source_is_official_and_links_it(browser, server):
    go(browser, server, "lisboa", hash_="tips")

    sources = browser.js(
        "return [...document.querySelectorAll('#tiplist .src')].map(p=>"
        "[p.querySelector('span').textContent,[...p.querySelectorAll('a')].map(a=>a.textContent)])"
    )
    assert sources[:2] == [
        ["Fuente oficial:", ["tarifas"]],
        ["De viajeros, sin verificar (marzo de 2025):", ["foro"]],
    ]
    assert ["Fuente oficial (2026-12-16):", ["horarios", "reglas"]] in sources
    assert ["De viajeros, sin verificar (sin fecha a la vista):", ["foro"]] in sources
    assert ["De una guía, sin verificar (junio de 2025):", ["guía"]] in sources
    assert ["De una guía, sin verificar:", ["blog"]] in sources
    links = browser.js(
        "return [...document.querySelectorAll('#v-tips a[href^=http]')]"
        ".map(a=>[a.protocol,a.rel,a.target,a.getBoundingClientRect().height])"
    )
    assert links and all(link[:3] == ["https:", "noopener", "_blank"] for link in links)
    # A source link is a target a finger can hit; a link in the text stays in its sentence.
    pills = browser.js(
        "return [...document.querySelectorAll('#tiplist .src a')]"
        ".map(a=>a.getBoundingClientRect().height)"
    )
    assert pills and min(pills) >= 44
    inline = browser.js(
        "return [...document.querySelectorAll('#tiplist .tip>p:first-child a')]"
        ".map(a=>[a.textContent,a.href])"
    )
    assert inline == [["mapa de paradas", "https://example.org/sintra/paradas"]]


def test_a_tip_with_no_https_source_or_a_held_back_line_is_not_on_the_page(browser, server):
    go(browser, server, "lisboa", hash_="tips")

    text = browser.js("return document.getElementById('v-tips').textContent")
    for gone in (
        "calzado cómodo",
        "enlace sin cifrar",
        "QWKRTP",
        "Sin negrita",
        "línea suelta",
        "fuente que no se lee",
    ):
        assert gone not in text


def test_the_tips_tab_links_to_notas(browser, server):
    go(browser, server, "lisboa", hash_="tips")

    browser.click('#v-tips a[href="#notas"]')
    assert browser.until(lambda: visible(browser, "#v-notas"))


def test_a_trip_with_no_tips_has_no_tips_tab(browser, server):
    go(browser, server, "pacifico")

    assert "tips" not in tabs(browser)
    browser.open(f"{server}/pacifico.html#tips")
    assert browser.until(lambda: visible(browser, "#v-mapa"))
