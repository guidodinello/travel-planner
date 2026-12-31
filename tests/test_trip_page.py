"""Tests for the trip page: what a reader sees, what is left out, and where it is written.

Every trip here is invented. Nothing reads a real trip file, the clock or the network.
"""

import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest
from trip_page import (
    SECTIONS,
    TEMPLATE_QUESTION,
    Unreadable,
    build,
    main,
    output_refusal,
    text_reason,
)

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "tests" / "fixtures" / "trip-page" / "2027-03-lisboa.md"


def trip(items: str = "", *, travellers: str = "2 adultos; Ana y Luis", total: str = "2400 USD"):
    """A small trip file: one day holding `items`. Line 9 is the first item line."""
    return (
        "# Madrid, marzo 2027\n"
        "\n"
        "## Basics\n"
        "\n"
        "- **Dates:** 2027-03-12 to 2027-03-20 (fixed)\n"
        f"- **Travellers:** {travellers}\n"
        "\n"
        "## Day by day\n"
        f"### Day 1, 2027-03-12\n{items}\n"
        "## Budget\n"
        "\n"
        "| Item | Estimate | Actual | Notes |\n"
        "|---|---|---|---|\n"
        f"| **Total** | {total} | | |\n"
    )


@pytest.fixture(scope="module")
def lisboa() -> tuple[str, str]:
    page, report = build(FIXTURE.read_text(encoding="utf-8"))
    return page, report.text()


# ---------------------------------------------------------------------------------------
# What the reader sees
# ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "label"),
    [
        ("flight", "Vuelo"),
        ("lodging", "Alojamiento"),
        ("car", "Auto"),
        ("train", "Tren"),
        ("bus", "Ómnibus"),
        ("ferry", "Barco"),
        ("activity", "Actividad"),
    ],
)
def test_an_item_shows_the_spanish_name_of_its_kind_and_its_time(kind, label):
    page, _ = build(trip(f"- 10:00 [{kind}] Algo para hacer\n"))

    assert f'<p class="meta">{label} · 10:00</p>' in page


def test_a_time_range_reads_from_start_to_end():
    page, _ = build(trip("- 08:40-13:05 [flight] Montevideo a Madrid\n"))

    assert "Vuelo · 08:40 a 13:05" in page


def test_a_price_line_shows_the_amount_then_its_source_and_search_date_in_spanish():
    page, _ = build(
        trip(
            "- [flight] Montevideo a Madrid\n  - price: 664 USD (Skiplagged, searched 2026-12-09)\n"
        )
    )

    assert (
        '<p class="price">664 USD<span class="source">Skiplagged · buscado el 9 dic 2026</span></p>'
        in page
    )


def test_a_price_that_is_not_a_price_line_is_shown_as_written():
    page, _ = build(trip("- [ferry] Cruce\n  - price: 59, moneda no indicada por la fuente\n"))

    assert '<p class="price">59, moneda no indicada por la fuente</p>' in page


def test_an_item_link_is_an_anchor_named_after_the_site():
    page, _ = build(
        trip("- [activity] Museo del Prado\n  - link: https://www.museodelprado.es/entradas\n")
    )

    assert (
        '<a class="link" href="https://www.museodelprado.es/entradas" rel="noopener noreferrer">'
        "Ver en museodelprado.es</a>" in page
    )


def test_an_item_without_a_kind_still_shows_and_the_report_says_so():
    page, report = build(trip("- 13:30 Almuerzo en el mercado\n"))

    assert '<p class="title">Almuerzo en el mercado</p>' in page
    assert "line 10: no [kind] on this item, shown with the neutral icon" in report.text()


def test_an_unknown_kind_still_shows_and_the_report_names_it():
    page, report = build(trip("- 21:00 [taxi] Taxi al hotel\n"))

    assert '<p class="title">Taxi al hotel</p>' in page
    assert "line 10: unknown kind [taxi], shown with the neutral icon" in report.text()


def test_the_words_around_a_link_in_a_note_are_shown():
    page, _ = build(
        trip("- Museo\n  - note: cerrado los lunes, ver https://example.org/horarios antes de ir\n")
    )

    assert (
        '<p class="note">cerrado los lunes, ver '
        '<a href="https://example.org/horarios" rel="noopener noreferrer">example.org</a>'
        " antes de ir</p>"
    ) in page


def test_a_sub_line_without_a_key_is_shown_as_a_note():
    page, _ = build(trip("- Museo\n  - llevar abrigo para la azotea\n"))

    assert '<p class="note">llevar abrigo para la azotea</p>' in page


def test_a_day_heading_without_a_date_shows_its_words():
    page, _ = build(trip("- Paseo\n").replace("### Day 1, 2027-03-12", "### Day 1, llegada"))

    assert '<h3><span class="daynum">Día 1</span>llegada</h3>' in page


def test_a_second_heading_does_not_replace_the_trips_title():
    page, _ = build(trip("- Paseo\n").replace("## Basics", "# Borrador viejo\n\n## Basics"))

    assert "<title>Madrid</title>" in page
    assert "<h1>Madrid</h1>" in page
    assert "Borrador" not in page


def test_free_text_is_escaped():
    page, _ = build(trip('- [activity] Cena en "Tom & Jerry", 5 < 7\n'))

    assert "Cena en &quot;Tom &amp; Jerry&quot;, 5 &lt; 7" in page


def test_the_header_shows_destination_dates_travellers_and_the_total_per_person(lisboa):
    page, _ = lisboa

    assert "<h1>Lisboa</h1>" in page
    assert '<p class="when">12 al 20 de marzo de 2027</p>' in page
    assert "<dt>Viajan</dt><dd>2 adultos, 1 niña; Marta, Julián y Emilia</dd>" in page
    assert "<dt>Estimado por persona</dt><dd>1.200 USD</dd>" in page


@pytest.mark.parametrize(
    ("travellers", "total"),
    [
        ("2 adultos; Ana y Luis", ""),
        ("2 adultos; Ana y Luis", "unos 2400 USD"),
        ("2 adultos; Ana y Luis", "2400"),
        ("", "2400 USD"),
    ],
)
def test_the_total_per_person_is_to_be_defined_when_it_cannot_be_computed(travellers, total):
    page, report = build(trip(travellers=travellers, total=total))

    assert "<dt>Estimado por persona</dt><dd>A definir</dd>" in page
    assert "estimated total per person shown as 'a definir'" in report.text()


def test_the_total_per_person_counts_names_when_no_number_is_written():
    page, _ = build(trip(travellers="Ana, Luis y Sofi", total="3.000 EUR"))

    assert "<dt>Estimado por persona</dt><dd>1.000 EUR</dd>" in page


@pytest.mark.parametrize(
    ("travellers", "each"),
    [
        ("2 adultos y 1 niña de 8 años", "800 USD"),
        ("3", "800 USD"),
        ("3 personas", "800 USD"),
        ("2 adultos, y 1 niña.", "800 USD"),
        ("2 adults, 1 child, and 1 baby", "600 USD"),
        ("4 personas (2 adultos)", "600 USD"),
        ("2 adultos y una niña", "800 USD"),
        ("Dos adultos", "1.200 USD"),
        ("un adulto y una niña de ocho años", "1.200 USD"),
        ("diez personas", "240 USD"),
        ("cuatro", "600 USD"),
        ("cuatro; Ana, Luis, Sofi y Tom", "600 USD"),
        ("Ana e Inés", "1.200 USD"),
        ("Ana E. y Luis", "1.200 USD"),
    ],
)
def test_only_the_numbers_that_count_people_divide_the_total(travellers, each):
    page, _ = build(trip(travellers=travellers))

    assert f"<dt>Estimado por persona</dt><dd>{each}</dd>" in page


@pytest.mark.parametrize(
    "travellers",
    [
        "2 adultos, hotel 3 estrellas",
        "4 personas, 2 adultos y 2 niños",
        "una pareja",
        "una familia de 4",
        "Ana, Luis (8 y 10 años)",
        "Ana y Luis (adultos)",
        "somos tres",
        "cuatro amigos",
        "dos amigos",
        "Ana, Luis y dos amigos",
        "Ana y Luis (dos semanas)",
    ],
)
def test_a_party_that_is_not_clearly_counted_leaves_the_total_per_person_to_be_defined(
    travellers,
):
    page, report = build(trip(travellers=travellers))

    assert "<dt>Estimado por persona</dt><dd>A definir</dd>" in page
    assert "estimated total per person shown as 'a definir'" in report.text()


@pytest.mark.parametrize("travellers", ["una pareja", "somos tres", "<how many adults>", ""])
def test_the_report_points_at_travellers_when_only_the_party_is_unclear(travellers):
    _, report = build(trip(travellers=travellers))

    assert (
        "line 6: estimated total per person shown as 'a definir': it needs a number of "
        "travellers in Travellers, like '2 adultos, 1 niña'"
    ) in report.text()
    assert "Budget" not in report.text()


def test_the_report_names_travellers_when_the_file_has_no_such_line():
    text = trip().replace("- **Travellers:** 2 adultos; Ana y Luis\n", "")

    _, report = build(text)

    assert "  estimated total per person shown as 'a definir': it needs a number of " in (
        report.text()
    )


@pytest.mark.parametrize("travellers", ["2 adultos", "una pareja"])
def test_the_report_points_at_the_budget_when_the_total_is_unclear(travellers):
    _, report = build(trip(travellers=travellers, total="unos 2400 USD"))

    assert (
        "line 15: estimated total per person shown as 'a definir': it needs a Budget **Total** "
        "estimate like '2400 USD' and a number of travellers"
    ) in report.text()


def test_a_price_line_with_a_date_that_does_not_exist_is_shown_as_written_and_reported():
    page, report = build(
        trip("- [flight] Montevideo a Madrid\n  - price: 664 USD (Kiwi, searched 2026-02-30)\n")
    )

    assert '<p class="price">664 USD (Kiwi, searched 2026-02-30)</p>' in page
    assert "line 11: the price line's date does not exist, shown as written" in report.text()


def test_an_open_decision_lists_its_options_under_still_to_decide(lisboa):
    page, _ = lisboa
    todo = page.split('<section class="todo">')[1]

    assert "<h3>Alojamiento: falta elegir</h3>" in todo
    assert "Hotel Miradouro" in todo
    assert "96 USD por noche, impuestos no indicados" in todo
    assert "Skiplagged · buscado el 9 dic 2026" in todo


def test_each_table_in_a_compared_section_is_read_with_its_own_header():
    flights = (
        "## Flights\n"
        "\n"
        "### Long haul\n"
        "\n"
        "| Route | Price | Source |\n"
        "|---|---|---|\n"
        "| Montevideo a Lisboa | 900 USD | Kiwi |\n"
        "\n"
        "### Inside Portugal\n"
        "\n"
        "| Leg | Source | Price |\n"
        "|---|---|---|\n"
        "| Lisboa a Oporto | Kiwi | 40 EUR |\n"
        "\n"
        "**Decision:** open\n"
        "\n"
    )
    page, _ = build(trip().replace("## Budget", flights + "## Budget"))
    todo = page.split('<section class="todo">')[1]

    assert todo.count('class="option"') == 2
    assert "Montevideo a Lisboa" in todo
    assert '<p class="title">Lisboa a Oporto</p>' in todo
    assert '<p class="price">40 EUR' in todo
    assert "Leg" not in todo
    assert "---" not in todo


def test_a_made_decision_does_not_list_its_options(lisboa):
    page, _ = lisboa

    assert "Hotel Miradouro" in page  # the open comparison is there
    assert "Vuelos: falta elegir" not in page
    assert "escala de 7 horas" not in page


def test_only_unchecked_open_questions_are_listed(lisboa):
    page, _ = lisboa

    assert "<li>¿Llevamos el cochecito de Emilia?</li>" in page
    assert "visa" not in page


def test_the_day_plan_comes_before_the_still_to_decide_block(lisboa):
    page, _ = lisboa

    assert page.index("Día por día") < page.index("Tranvía 28") < page.index("Falta decidir")
    assert '<h3><span class="daynum">Día 2</span>Sábado 13 de marzo</h3>' in page


def test_the_template_renders_with_nothing_but_to_be_defined():
    page, _ = build((REPO / "trips" / "_template.md").read_text(encoding="utf-8"))

    assert "Fechas a definir" in page
    assert "Todavía no armamos el plan día por día." in page
    assert "&lt;" not in page


def test_the_same_trip_file_gives_the_same_bytes():
    text = FIXTURE.read_text(encoding="utf-8")

    assert build(text)[0] == build(text)[0]


# ---------------------------------------------------------------------------------------
# What is left out
# ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("Pasaporte de Marta: X1234567", "looks like a document or ID number"),
        ("DNI 30123 456", "looks like a document or ID number"),
        ("Fecha de nacimiento 3/4/1961", "looks like a date of birth"),
        (
            "Se pagó con la tarjeta 4111 1111 1111 1111",
            "has a long number (document, card or phone)",
        ),
        ("Tarjeta terminada en 41111", "looks like payment details"),
        ("Transferir a UY12 3456 7890 1234 5678 9012", "looks like payment details"),
        ("Llamar al 099 123 456", "has a long number (document, card or phone)"),
        ("Cédula 1.234.567-8", "has a long number (document, card or phone)"),
        ("Check-in con el localizador", "mentions a booking reference"),
        ("Código de reserva en el mail", "mentions a booking reference"),
        ("Vuelo confirmado, ZX81QP", "has a code shaped like a booking reference"),
        ("Vuelo confirmado, QWKRTP", "has a code shaped like a booking reference"),
        ("PRUEBA KXPLMB - Norte de Portugal", "has a code shaped like a booking reference"),
        ("Reserva PRUEBA1", "has a code shaped like a booking reference"),
        ("Hotel en NAPOLI", "has a code shaped like a booking reference"),
        ("Remise desde Calle Falsa 1234", "looks like a street address"),
        ("Nos juntamos en Av. Italia 2020", "looks like a street address"),
        ("Pickup at 12 Baker Street", "looks like a street address"),
        ("Dirección: la de siempre", "looks like a street address"),
        ("Gestionar en https://example.com/m?pnr=1", "booking or personal parameter"),
        ("[acá](https://example.com/m?lastName=x)", "booking or personal parameter"),
    ],
)
def test_text_that_looks_sensitive_is_refused_with_its_reason(text, reason):
    found = text_reason(text)

    assert found is not None and reason in found


@pytest.mark.parametrize(
    "text",
    [
        "Montevideo (MVD) a Lisboa (LIS), TAP TP1024, una escala",
        "812 USD (Skiplagged, searched 2026-12-09)",
        "1.250.000 COP por las 8 noches",
        "2027-03-12 to 2027-03-20 (fixed)",
        "08:40-23:55 llegada a la Terminal 1",
        "Llevar el pasaporte y el cochecito",
        "Se puede pagar con tarjeta en la entrada",
        "Paseo por la Rambla, 2 horas",
        "Apartamento en https://www.airbnb.com/rooms/1234567890123",
        "Vuelo IB6012 y después el U21234",
        "PRUEBA - Norte de Portugal",
        "PRUEBA BORRAR - Lisboa inventada",
    ],
)
def test_ordinary_trip_text_is_kept(text):
    assert text_reason(text) is None


def test_a_title_starting_with_a_word_in_capitals_that_is_not_a_code_is_shown():
    text = trip("- 10:00 [activity] Paseo\n").replace(
        "# Madrid, marzo 2027", "# PRUEBA - Norte de Portugal, marzo 2027"
    )
    page, report = build(text)

    assert "PRUEBA - Norte de Portugal" in page
    assert "header field 'title' dropped" not in report.text()


def test_a_title_with_an_all_letter_code_is_still_dropped():
    text = trip("- 10:00 [activity] Paseo\n").replace(
        "# Madrid, marzo 2027", "# Oporto KXPLMB, marzo 2027"
    )
    page, report = build(text)

    assert "KXPLMB" not in page
    assert "header field 'title' dropped" in report.text()


def test_a_checkout_line_is_not_shown_as_a_note():
    page, report = build(trip("- [lodging] Hotel\n  - checkout: 2027-03-14\n"))

    assert "2027-03-14" not in page
    assert "checkout" not in page
    assert "unknown sub-line" not in report.text()


def test_a_hit_in_the_item_line_drops_the_whole_item_and_the_report_says_so():
    page, report = build(
        trip(
            "- 06:30 [car] Remise desde Calle Falsa 1234\n"
            "  - note: Sale puntual.\n"
            "- 10:00 [activity] Museo del Prado\n"
        )
    )

    assert "Museo del Prado" in page
    assert "Remise" not in page
    assert "Sale puntual" not in page
    assert (
        "line 10: whole item dropped (the hit is in the item line): looks like a street address"
        in report.text()
    )


def test_a_hit_in_a_sub_line_drops_that_sub_line_only_and_the_report_says_so():
    page, report = build(
        trip(
            "- 08:40 [flight] Montevideo a Madrid\n"
            "  - price: 664 USD (Skiplagged, searched 2026-12-09)\n"
            "  - note: Pasaporte de Ana: X1234567\n"
            "  - note: Incluye una valija.\n"
        )
    )

    assert "Montevideo a Madrid" in page
    assert "664 USD" in page
    assert "Incluye una valija." in page
    assert "Pasaporte" not in page
    assert (
        "line 12: 'note' sub-line dropped, its item stays: looks like a document or ID number"
        in report.text()
    )


def test_a_link_with_a_long_numeric_id_in_its_path_survives():
    page, report = build(
        trip(
            "- [lodging] Apartamento con balcón\n"
            "  - link: https://www.airbnb.com/rooms/1234567890123?adults=2&check_in=2027-03-12\n"
            "- [bus] Madrid a Toledo\n"
            "  - link: https://bus.example.com/deeplink/ZX81QP99/987654321\n"
        )
    )

    assert 'href="https://www.airbnb.com/rooms/1234567890123?adults=2&amp;check_in=2027-03-12"' in (
        page
    )
    assert 'href="https://bus.example.com/deeplink/ZX81QP99/987654321"' in page
    assert "Left out for privacy: nothing." in report.text()


@pytest.mark.parametrize(
    ("link", "reason"),
    [
        (
            "https://example.com/manage?pnr=ZX81QP",
            "the link carries a booking or personal parameter",
        ),
        (
            "https://example.com/x?a=1&booking_token=abc",
            "the link carries a booking or personal parameter",
        ),
        ("javascript:alert(1)", "the link is not a plain http(s) address"),
        ("file:///etc/passwd", "the link is not a plain http(s) address"),
        ("mirar en la web", "the link is not a plain http(s) address"),
    ],
)
def test_a_link_that_is_not_a_plain_search_link_is_dropped_and_its_item_stays(link, reason):
    page, report = build(trip(f"- [activity] Museo del Prado\n  - link: {link}\n"))

    assert "Museo del Prado" in page
    assert "<a " not in page
    assert f"line 11: 'link' sub-line dropped, its item stays: {reason}" in report.text()


def test_planted_sensitive_values_are_absent_from_the_page_and_listed_in_the_report(lisboa):
    page, report = lisboa

    assert "Palacio da Pena" in page  # the items around the planted values did render
    for planted in ("X1234567", "ZX81QP", "4111", "Calle Falsa", "Rua Inventada", "0012345678"):
        assert planted not in page
        assert planted not in report
    assert "Left out for privacy (7):" in report


def test_sections_outside_the_allowlist_never_reach_the_page(lisboa):
    page, _ = lisboa

    assert "Lisboa Rossio a Sintra" in page  # the allowed sections did render
    for private in ("QWE789", "a nombre de", "gluten", "wanderlog", "abre de 9 a 18", "4000"):
        assert private not in page


# ---------------------------------------------------------------------------------------
# The page loads nothing when it opens
# ---------------------------------------------------------------------------------------

LOADING_TAGS = {
    "script", "img", "link", "iframe", "object", "embed", "video", "audio", "source", "picture",
    "form", "input", "base", "frame", "image", "use", "foreignobject", "track",
}  # fmt: skip


class Inventory(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: set[str] = set()
        self.url_holders: set[tuple[str, str]] = set()
        self.metas: dict[str, str] = {}
        self.inline_styles = 0
        self.css = ""
        self._in_style = False

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        self._in_style = tag == "style"
        values = dict(attrs)
        if tag == "meta":
            self.metas[values.get("http-equiv") or values.get("name") or ""] = values.get(
                "content", ""
            )
            return
        for name, value in attrs:
            if name == "style":
                self.inline_styles += 1
            if value and ("//" in value or ":" in value):
                self.url_holders.add((tag, name))

    def handle_endtag(self, tag):
        self._in_style = False

    def handle_data(self, data):
        if self._in_style:
            self.css += data


def test_the_page_has_nothing_a_browser_would_fetch_on_open(lisboa):
    page, _ = lisboa
    inventory = Inventory()
    inventory.feed(page)

    assert "a" in inventory.tags and "svg" in inventory.tags  # the page does have links and icons
    assert inventory.tags & LOADING_TAGS == set()
    assert inventory.url_holders == {("a", "href")}
    assert inventory.inline_styles == 0
    assert "url(" not in inventory.css
    assert "@import" not in inventory.css
    assert "@font-face" not in inventory.css
    assert "http" not in inventory.css


def test_the_page_tells_the_browser_to_load_nothing(lisboa):
    page, _ = lisboa
    inventory = Inventory()
    inventory.feed(page)

    assert inventory.metas["Content-Security-Policy"] == (
        "default-src 'none'; style-src 'unsafe-inline'"
    )
    assert inventory.metas["referrer"] == "no-referrer"


# ---------------------------------------------------------------------------------------
# Where the page is written
# ---------------------------------------------------------------------------------------


def test_git_ignores_a_page_written_next_to_a_trip_file():
    ignored = subprocess.run(
        ["git", "check-ignore", "trips/2027-03-anything.html"],
        cwd=REPO,
        capture_output=True,
        check=False,
    )

    assert ignored.returncode == 0


def test_git_tracks_nothing_under_trips_but_the_template():
    tracked = subprocess.run(
        ["git", "ls-files", "trips"], cwd=REPO, capture_output=True, text=True, check=True
    )

    assert tracked.stdout.split() == ["trips/_template.md"]


def test_writing_inside_the_repo_where_git_does_not_ignore_is_refused():
    refusal = output_refusal(FIXTURE.with_suffix(".html"))

    assert refusal is not None and "is not ignored" in refusal


def test_writing_under_trips_is_allowed():
    assert output_refusal(REPO / "trips" / "2027-03-anything.html") is None


def test_writing_outside_any_repo_is_allowed(tmp_path):
    assert output_refusal(tmp_path / "page.html") is None


def test_the_command_refuses_to_put_the_page_next_to_a_tracked_fixture(capsys):
    status = main([str(FIXTURE)])

    assert status == 2
    assert "refusing to write" in capsys.readouterr().err
    assert not FIXTURE.with_suffix(".html").exists()


def test_the_command_writes_the_page_and_prints_the_report(tmp_path, capsys):
    out = tmp_path / "lisboa.html"

    status = main([str(FIXTURE), "--out", str(out)])

    printed = capsys.readouterr().out
    assert status == 0
    assert out.read_text(encoding="utf-8").startswith("<!doctype html>")
    assert f"trip-page: wrote {out}" in printed
    assert "Left out for privacy (7):" in printed


def test_a_place_sub_line_is_read_and_not_shown(lisboa):
    page, report = lisboa
    assert "Castelo de São Jorge" not in page
    assert "Palácio Nacional da Pena" not in page
    assert "unknown sub-line 'place:'" not in report


# ---------------------------------------------------------------------------------------
# The plan-trip skill's sections
# ---------------------------------------------------------------------------------------

PLAN_SECTIONS = REPO / "tests" / "fixtures" / "trip-page" / "plan-trip-sections.md"


def with_plan_sections(text: str) -> str:
    """The trip file with Preferences, Route and Transport inserted before Flights."""
    return text.replace("## Flights", PLAN_SECTIONS.read_text(encoding="utf-8") + "## Flights", 1)


def test_the_plan_trip_sections_never_reach_the_page():
    text = FIXTURE.read_text(encoding="utf-8")
    page, _ = build(with_plan_sections(text))

    assert "CANARIO" not in page
    assert "example.com" not in page
    assert page == build(text)[0]


# ---------------------------------------------------------------------------------------
# What the trip file says and the script cannot read
# ---------------------------------------------------------------------------------------


def lines_about(report, number: int) -> list[str]:
    """The report's lines about one line of the trip file, of any kind."""
    entries = [*report.omitted, *report.notes, *report.warnings]
    return [entry for entry in entries if entry.startswith(f"line {number}:")]


@pytest.mark.parametrize("field", ["Dates", "Travellers"])
@pytest.mark.parametrize(
    "written",
    [
        "- **{field}**: {value}",
        "* **{field}:** {value}",
        "- {field}: {value}",
        "-**{field}:** {value}",
    ],
)
def test_a_basics_field_that_is_almost_right_is_reported_and_not_read(field, written):
    good = trip()
    line = next(line for line in good.splitlines() if line.startswith(f"- **{field}:**"))
    value = line.split(":** ")[1]
    text = good.replace(line, written.format(field=field, value=value))

    page, report = build(text)

    [entry] = lines_about(report, good.splitlines().index(line) + 1)
    assert f"looks like the '{field}' field" in entry
    assert value not in entry
    assert ("Fechas a definir" if field == "Dates" else "<dd>A definir</dd>") in page


@pytest.mark.parametrize("name", ["travellers", "Travelers", "Traveller", "Travellers "])
def test_a_basics_field_with_a_misspelt_name_is_reported(name):
    _, report = build(trip().replace("**Travellers:**", f"**{name}:**"))

    [entry] = lines_about(report, 6)
    assert "looks like the 'Travellers' field" in entry


def test_a_basics_field_written_twice_is_reported_once_and_the_last_one_is_shown():
    text = trip().replace("- **Travellers:**", "- **Travellers:** 5 adultos\n- **Travellers:**")

    page, report = build(text)

    assert "2 adultos; Ana y Luis" in page
    assert [note for note in report.notes if "Travellers" in note] == [
        (
            "line 7: 'Travellers' is under '## Basics' more than once (also on line 6): "
            "the last one is used"
        )
    ]


def test_a_missing_dates_line_is_reported_and_a_placeholder_is_not():
    missing = build(trip().replace("- **Dates:** 2027-03-12 to 2027-03-20 (fixed)\n", ""))[1]
    placeholder = build(trip().replace("2027-03-12 to 2027-03-20 (fixed)", "<from> to <to>"))[1]

    assert [n for n in missing.notes if "Dates" in n] == [
        "no '- **Dates:** ...' line under '## Basics'"
    ]
    assert not [n for n in placeholder.notes if "Dates" in n]


def test_dates_with_only_the_remark_left_unfilled_are_read_and_the_remark_is_said():
    written = "2027-03-12 to 2027-03-20 (<fixed | flexible by N days>)"
    text = trip("- Paseo\n").replace("2027-03-12 to 2027-03-20 (fixed)", written)

    page, report = build(text)

    assert '<p class="when">12 al 20 de marzo de 2027</p>' in page
    [entry] = lines_about(report, 5)
    assert entry == (
        "line 5: the remark after the dates is still a '<...>': fill it in or take it out"
    )


@pytest.mark.parametrize(
    "written",
    [
        "2027-03-12 to <to>",
        "<from> to 2027-03-20",
        "2027-03-12 to <to> (fixed)",
        "2027-03-12 <confirmar>",
        "2027-02-30 (<fixed>)",
        "2027-03-20 to 2027-03-12 (<fixed>)",
    ],
)
def test_a_date_next_to_a_placeholder_shows_no_dates_and_is_said_once(written):
    text = trip("- Paseo\n").replace("2027-03-12 to 2027-03-20 (fixed)", written)

    page, report = build(text)

    assert '<p class="when">Fechas a definir</p>' in page
    [entry] = lines_about(report, 5)
    assert entry == (
        "line 5: Dates has a date and a '<...>', so no date is read from it: fill it in or "
        "take it out"
    )


# What each output does with a `Dates` line: the page's header, or None for "as written".
UNREAD_DATES = [
    "2027-03-12 or 2027-03-13 to 2027-03-20",
    "2027-03-20 to 2027-03-12",
    "2027-03-12 to 2027-02-30",
    "2027-02-30",
    "en marzo",
    "2027-03-12 to 2027-03-20 (fixed",
    "2027-03-12 to 2027-03-20 (or 2027-03-21",
    "2027-03-12 (viernes to 20 de marzo",
    "2027-03-12 to 2027-03-200",
    "12027-03-12 to 2027-03-20",
    "2027-03-12 to 20/03/2027",
    "2027-03-12 al 20 de marzo",
    "2027-03-12 al domingo",
    "2027-03-12 to next Friday",
    "2027-03-12 / una semana",
    "2027-03-12, o en Abril",
    "2027-03-12 al 2027-03-20, fijas",
    "2027-03-12 - 2027-03-20",
    "del 2027-03-12 al 2027-03-20",
]


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        ("2027-03-12 to 2027-03-20 (fixed on 2026-12-01)", "12 al 20 de marzo de 2027"),
        ("2027-03-12 (viernes) to 2027-03-20 (sábado)", "12 al 20 de marzo de 2027"),
        ("2027-03-12 to 2027-03-20 (fixed (since 2026-12-01))", "12 al 20 de marzo de 2027"),
        ("2027-03-12 al 2027-03-20 (fijas)", "12 al 20 de marzo de 2027"),
        ("2027-03-12 to 2027-04-02", "12 de marzo al 2 de abril de 2027"),
        ("2027-03-12", "12 de marzo de 2027"),
    ],
)
def test_a_remark_in_brackets_after_the_dates_can_hold_a_date(written, shown):
    page, report = build(trip().replace("2027-03-12 to 2027-03-20 (fixed)", written))

    assert f'<p class="when">{shown}</p>' in page
    assert "Dates" not in report.text()


@pytest.mark.parametrize("written", UNREAD_DATES)
def test_dates_that_are_not_understood_are_shown_as_written_and_reported_once(written):
    page, report = build(
        trip("- [flight] Vuelo\n").replace("2027-03-12 to 2027-03-20 (fixed)", written)
    )

    assert f'<p class="when">{written}</p>' in page
    [entry] = lines_about(report, 5)
    assert "Dates is not understood" in entry
    assert not [note for note in report.notes if "outside the trip" in note]


def test_a_day_outside_the_trip_is_reported_once():
    text = trip("- [flight] Vuelo\n").replace("### Day 1, 2027-03-12", "### Day 1, 2028-03-12")

    page, report = build(text)

    assert "Vuelo" in page
    [entry] = lines_about(report, 9)
    assert "this day is outside the trip's dates" in entry


def test_a_day_with_a_date_that_does_not_exist_stops_the_run():
    text = trip("- [flight] Vuelo\n").replace("### Day 1, 2027-03-12", "### Day 1, 2027-02-30")

    with pytest.raises(Unreadable, match=r"line 9: .* with a date that exists"):
        build(text)


def test_a_day_is_not_compared_with_a_trip_of_one_date():
    text = trip("- [flight] Vuelo\n").replace("2027-03-12 to 2027-03-20 (fixed)", "2027-03-01")

    assert not lines_about(build(text)[1], 9)


BOOKING_PRICE = "180 EUR por 3 días (Booking.com, read by the owner, 2026-12-16)"
FUEL_PRICE = (
    "1.879 EUR per litre, petrol self-service, typical in Siena "
    "(MIMIT open data, prices of 2026-12-15 at 08:00, read 2026-12-16)"
)


@pytest.mark.parametrize("price", ["12 EUR en la puerta", "51 EUR (Kiwi)", "51 EUR (2026-12-16)"])
def test_a_price_with_no_source_or_date_is_shown_as_written_and_reported_once(price):
    page, report = build(trip(f"- [activity] Museo\n  - price: {price}\n"))

    assert f'<p class="price">{price}</p>' in page
    [entry] = lines_about(report, 11)
    assert "no source and search date can be read" in entry
    assert price not in entry


@pytest.mark.parametrize("price", [BOOKING_PRICE, FUEL_PRICE])
def test_the_two_other_price_lines_are_shown_as_written_with_nothing_to_report(price):
    page, report = build(trip(f"- [car] Auto\n  - price: {price}\n"))

    assert f'<p class="price">{price}</p>' in page
    assert not lines_about(report, 11)


@pytest.mark.parametrize(
    ("source", "searched", "reported"),
    [("Kiwi", "2026-12-16", 0), ("", "2026-12-16", 1), ("Kiwi", "", 1), ("Kiwi", "ayer", 1)],
)
def test_an_option_with_a_price_and_no_source_or_date_is_reported(source, searched, reported):
    flights = (
        "## Flights\n\n| Route | Price | Source | Searched |\n|---|---|---|---|\n"
        f"| MVD a MAD | 900 USD | {source} | {searched} |\n\n**Decision:** open\n\n"
    )
    page, report = build(trip().replace("## Budget", flights + "## Budget"))

    assert "900 USD" in page
    entries = lines_about(report, 15)
    assert len(entries) == reported
    assert all("no source and search date can be read" in entry for entry in entries)


def unread(report) -> list[str]:
    """The notes, without those about the sections and items the small trip of these tests lacks."""
    lacks = ("the file has no '## ", "line 9: a day with no item")
    return [note for note in report.notes if not note.startswith(lacks)]


def test_a_day_with_a_line_that_is_not_read_stops_the_run():
    days = (
        "- 09:00 [activity] Paseo\n* 10:00 [ferry] Cruce\n- [bus] Traslado\n"
        "### Day 3, 2027-03-14\n- [car] Auto\n"
    )

    with pytest.raises(Unreadable, match="line 11: not read as a day") as error:
        build(trip(days))
    assert [number for number, _ in error.value.problems] == [11]


def test_a_section_with_a_mistyped_heading_is_named_and_left_out():
    text = trip("- [bus] Traslado\n").replace("## Basics\n", " ## Basics\n")
    _, report = build(text)

    [entry] = lines_about(report, text.splitlines().index(" ## Basics") + 1)
    assert "it looks like '## Basics'" in entry
    assert len(unread(report)) - len([n for n in unread(report) if "per person" in n]) == 1
    [missing] = [note for note in report.notes if note.startswith("the file has no '## ")]
    assert "Basics" not in missing


@pytest.mark.parametrize("written", ["## Day by Day", "##Day by day", "# Day by day"])
def test_a_mistyped_heading_of_the_day_plan_stops_the_run(written):
    text = trip("- [bus] Traslado\n").replace("## Day by day\n", f"{written}\n")

    number = text.splitlines().index(written) + 1
    with pytest.raises(Unreadable, match=rf"line {number}: write it '## Day by day'"):
        build(text)


OPTIONS = (
    "## Flights\n\n| Route | Price | Source | Searched |\n|---|---|---|---|\n"
    "| MVD a MAD | 900 USD | Kiwi | 2026-12-16 |\n\n**Decision:** open\n\n"
    "{lodging}\n\n| Place | Price | Source | Searched |\n|---|---|---|---|\n"
    "| Hotel Sol | 80 USD | Kiwi | 2026-12-16 |\n\n**Decision:** Hotel Sol.\n\n"
)


@pytest.mark.parametrize(
    "lodging",
    [
        "##Lodging",
        "# Lodging",
        "## Lodgings",
        "### Lodging",
        "#### Lodging",
        "> ## Lodging",
        "    ## Lodging",
        "**Lodging**",
        "**Lodging:**",
        "## **Lodging**",
    ],
)
def test_a_mistyped_section_does_not_spill_into_the_one_above(lodging):
    text = trip().replace("## Budget", OPTIONS.format(lodging=lodging) + "## Budget")
    page, report = build(text)

    assert "Vuelos: falta elegir" in page and "900 USD" in page
    assert "Hotel Sol" not in page
    [entry] = lines_about(report, text.splitlines().index(lodging) + 1)
    assert "it looks like '## Lodging'" in entry


def test_missing_sections_are_reported_in_one_line_and_an_added_one_is_not():
    _, report = build(trip() + "\n## Seguro\n\n- Póliza anual\n")

    missing = [note for note in report.notes if "no '## " in note]
    assert missing == ["the file has no '## Flights', '## Lodging', '## Open questions' section"]
    assert "Seguro" not in report.text()


def with_flights(table: str, decision: str = "open") -> str:
    """`trip()` with a Flights section. Its table's first line is line 13."""
    return trip().replace(
        "## Budget", f"## Flights\n\n{table}\n**Decision:** {decision}\n\n## Budget"
    )


HEADER = "| Route | Price | Source | Searched | Verdict |\n"
RULE = "|---|---|---|---|---|\n"
GOOD_ROW = "| MVD a MAD | 900 USD | Kiwi | 2026-12-16 | Elegido |\n"


@pytest.mark.parametrize(
    "row",
    [
        "| Con escala | Madrid | 700 USD | Kiwi | 2026-12-16 | No le gusta a Ana |\n",
        "| Con escala | 700 USD | Kiwi |\n",
    ],
)
def test_a_row_with_the_wrong_number_of_cells_is_left_out_and_named(row):
    page, report = build(with_flights(HEADER + RULE + row + GOOD_ROW))

    assert "900 USD" in page
    assert "Con escala" not in page and "700 USD" not in page
    [entry] = lines_about(report, 15)
    assert "'Con escala'" in entry and "left out" in entry
    assert "Ana" not in entry and "700" not in entry


@pytest.mark.parametrize(
    "first", ["4111 1111 1111 1111", "4111**1111**11111111", "[x](https://x.com/?pnr=1)"]
)
def test_the_name_of_a_row_left_out_is_not_quoted_if_it_looks_private(first):
    _, report = build(with_flights(HEADER + RULE + f"| {first} | 700 USD |\n" + GOOD_ROW))

    [entry] = lines_about(report, 15)
    assert "left out" in entry and first not in entry and "111" not in entry


def test_a_row_that_ends_in_an_empty_cell_written_with_no_space_is_read():
    row = "| MVD a MAD | 900 USD | Kiwi | 2026-12-16 ||\n"
    page, report = build(with_flights(HEADER + RULE + row + "|||||\n"))

    assert "900 USD" in page
    assert not lines_about(report, 15) and not lines_about(report, 16)


@pytest.mark.parametrize(
    "question", ["¿Vamos? Ver <https://example.com/x>", "¿Cuánto sale? <a confirmar>"]
)
def test_an_open_question_with_a_placeholder_is_left_out_and_said(question):
    text = trip() + f"\n## Open questions\n\n- [ ] {question}\n"

    page, report = build(text)

    assert question.split("?")[0] not in page
    [entry] = lines_about(report, text.splitlines().index(f"- [ ] {question}") + 1)
    assert "an open question with a '<...>' in it: left out" in entry
    assert "example.com" not in entry and "Cuánto" not in entry


def test_the_templates_question_is_left_out_unsaid_and_is_the_one_the_reader_knows():
    template = (REPO / "trips" / "_template.md").read_text(encoding="utf-8")

    _, report = build(template)

    assert TEMPLATE_QUESTION in template.splitlines()
    assert not [note for note in report.notes if "open question" in note]


EMPTY_ROW = "| | | | | |\n"


def test_a_row_under_a_blank_line_and_an_empty_row_is_not_lost_unsaid():
    lost = GOOD_ROW.replace("900", "950")
    page, report = build(with_flights(HEADER + RULE + GOOD_ROW + "\n" + EMPTY_ROW + lost))

    assert "900 USD" in page and "950 USD" not in page
    [entry] = lines_about(report, 17)
    assert "no '|---|' line under its header" in entry


def test_empty_rows_under_a_blank_line_are_not_reported():
    _, report = build(with_flights(HEADER + RULE + GOOD_ROW + "\n" + EMPTY_ROW + EMPTY_ROW))

    assert not lines_about(report, 17) and not lines_about(report, 18)


def test_a_table_without_its_separator_line_is_reported_once():
    page, report = build(with_flights(HEADER + GOOD_ROW + GOOD_ROW.replace("900", "950")))

    assert "900 USD" not in page and "950 USD" in page
    [entry] = lines_about(report, 13)
    assert "its first row is not read" in entry


@pytest.mark.parametrize(
    "decision", ["abierta, falta confirmar equipaje", "open (ver precios)", "Open - falta"]
)
def test_an_open_decision_with_more_text_is_read_as_decided_and_reported(decision):
    page, report = build(with_flights(HEADER + RULE + GOOD_ROW, decision))

    assert "Vuelos: falta elegir" not in page
    [entry] = lines_about(report, 17)
    assert "read as decided" in entry and "falta" not in entry


@pytest.mark.parametrize(
    "decision", ["open", "Abierta.", "Open jaw por Madrid", "open-jaw por Madrid", "TAP, abierta"]
)
def test_a_decision_that_is_open_or_made_is_not_reported(decision):
    assert not lines_about(build(with_flights(HEADER + RULE + GOOD_ROW, decision))[1], 17)


@pytest.mark.parametrize(
    ("time", "why"),
    [
        ("25:70", "does not exist"),
        ("10:00-24:30", "does not exist"),
        ("18:00-09:00", "ends before it starts"),
    ],
)
def test_an_impossible_time_is_shown_as_written_and_reported_once(time, why):
    page, report = build(trip(f"- {time} [bus] Traslado\n"))

    assert time.replace("-", " a ") in page
    [entry] = lines_about(report, 10)
    assert why in entry


@pytest.mark.parametrize("key", ["price", "link", "place", "checkout"])
def test_a_second_line_with_the_same_name_under_an_item_stops_the_run(key):
    text = trip(f"- [bus] Traslado\n  - {key}: 5 EUR\n  - {key}: 6 EUR\n")

    with pytest.raises(Unreadable, match=f"line 12: this item's '{key}:' is also on line 11"):
        build(text)


@pytest.mark.parametrize(
    "written",
    [
        "### Pasaporte X1234567",
        "**Day 2, tarjeta 4111 1111 1111 1111**",
        "* Pasaporte X1234567",
        "  * note: Pasaporte X1234567",
        "Pasaporte X1234567, tarjeta 4111 1111 1111 1111",
    ],
)
def test_a_line_that_cannot_be_read_is_never_quoted(written):
    with pytest.raises(Unreadable, match="line 11: ") as error:
        build(trip(f"- [bus] Traslado\n{written}\n"))

    assert "X1234567" not in str(error.value) and "4111" not in str(error.value)


def filled_template() -> str:
    """The template with every placeholder and empty table row filled in with invented data."""
    text = (REPO / "trips" / "_template.md").read_text(encoding="utf-8")
    offer = "Kiwi | 2026-12-16 | https://example.com/x | Elegido"
    chosen = "\n**Decision:** <chosen"
    blank = "| " * 11 + "|\n"  # a row of eleven cells
    for old, new in (
        ("# <Destination>, <month year>", "# Lisboa, marzo 2027"),
        ("Status: idea | planning | decided | booked by owner | done", "Status: decided"),
        (
            "<from> to <to> (<fixed | flexible by N days>)",
            "2027-03-12 to 2027-03-20 (fixed on 2026-12-01)",
        ),
        ("<how many adults, children; first names only>", "2 adultos; Ana y Luis"),
        ("<one city in English, country; only for the wanderlog-sync skill>", "Lisbon, Portugal"),
        (
            f"{blank}{chosen} option",
            (
                f"| Hotel Sol | Centro | 12 al 20 | 80 USD | {offer} | Hotel | | sol |\n"
                f"{chosen} option"
            ),
        ),
        (blank, f"| bus | Rede | 2 h | 9 EUR | {offer} | Bus | | bus |\n"),
        (blank[2:], f"| MVD a LIS | TAP | 800 USD | {offer} | Ida | | ida |\n"),
        ('<chosen option and why, or "open">', "open"),
        ("### Day 1, <yyyy-mm-dd>", "### Day 1, 2027-03-12"),
        ("<HH:MM or HH:MM-HH:MM> [<kind>] <what and where>", "10:00-11:00 [lodging] Hotel Sol"),
        (
            "<price line: amount, currency (source, searched yyyy-mm-dd)>",
            "80 USD (Kiwi, searched 2026-12-16)",
        ),
        ("<source link>", "https://example.com/x"),
        ("<name of the place on the map, only if it is one>", "Hotel Sol"),
        ("<yyyy-mm-dd, on a lodging item: the day you leave>", "2027-03-20"),
        ("<anything a reader should know>", "Desayuno incluido."),
        ("| **Total** | | | |", "| **Total** | 2400 USD | | |"),
        ("<question, and who answers it>", "¿Llevamos paraguas?"),
        ("<names or words, comma-separated>", "Ana, Luis"),
        ("| | | | | | |\n", "| Lisboa | 2027-03-12 | 8 | flight | 38.71, -9.14 | |\n"),
    ):
        assert old in text, old
        text = text.replace(old, new, 1)
    return text


def test_the_template_filled_in_gives_no_line_but_those_it_gave_before():
    page, report = build(filled_template())

    assert "Hotel Sol" in page and "¿Llevamos paraguas?" in page
    assert report.text() == "Left out for privacy: nothing."


def test_the_known_sections_are_the_templates():
    template = (REPO / "trips" / "_template.md").read_text(encoding="utf-8")

    assert list(SECTIONS) == [
        line.removeprefix("## ") for line in template.splitlines() if line.startswith("## ")
    ]


@pytest.mark.parametrize(
    ("written", "column"),
    [
        ("price", "Price"),
        ("Prices", "Price"),
        ("Sourse", "Source"),
        ("Search", "Searched"),
        ("Links", "Link"),
        ("veredict", "Verdict"),
        ("Pagenote", "Page note"),
    ],
)
def test_a_column_almost_written_as_a_known_one_is_named_once(written, column):
    header = "| Route | Price | Source | Searched | Link | Verdict | Page note |\n"
    row = "| MVD a MAD | 900 USD | Kiwi | 2026-12-16 | | Elegido | |\n"
    table = header.replace(f"| {column} |", f"| {written} |") + "|---" * 7 + "|\n" + row
    _, report = build(with_flights(table))

    [entry] = lines_about(report, 13)
    assert f"'{column}'" in entry
    assert "no 'Price'" not in entry
    assert len([note for note in report.notes if note.startswith("line 13")]) == 1


def test_a_table_without_its_columns_is_reported_in_one_line_and_its_own_columns_are_not():
    table = "| Ruta | Precio | Equipaje |\n|---|---|---|\n| MVD a MAD | 900 USD | 23 kg |\n"
    page, report = build(with_flights(table))

    assert "23 kg" in page
    [entry] = lines_about(report, 13)
    assert "no 'Price', 'Source', 'Searched' columns" in entry
    assert "Precio" not in entry and "Equipaje" not in entry


def test_a_mistyped_column_of_the_lodging_table_is_named():
    table = (
        "| Place | Price | Sources | Searched |\n|---|---|---|---|\n"
        "| Hotel Sol | 80 USD | Kiwi | 2026-12-16 |\n"
    )
    text = trip().replace("## Budget", f"## Lodging\n\n{table}\n## Budget")

    _, report = build(text)

    [entry] = lines_about(
        report, text.splitlines().index("| Place | Price | Sources | Searched |") + 1
    )
    assert "a name almost like 'Source' column, not read as such" in entry


def test_the_budget_table_has_columns_of_its_own():
    text = trip().replace("| Item | Estimate |", "| Item | Estimated |")
    assert text != trip()
    _, report = build(text)

    assert report.text().count("'Estimate'") == 1


def test_an_empty_table_with_no_known_column_is_not_reported():
    _, report = build(with_flights("| Ruta | Precio |\n|---|---|\n| | |\n"))

    assert not lines_about(report, 13)


def test_the_name_of_a_column_is_never_quoted():
    table = "| Sources X1234567 | Price 4111 1111 1111 1111 |\n|---|---|\n| a | b |\n"
    _, report = build(with_flights(table))

    assert lines_about(report, 13)
    assert "X1234567" not in report.text() and "4111" not in report.text()


def test_a_section_name_that_cuts_a_section_the_page_reads_is_always_reported():
    text = trip().replace(
        "## Budget", "## Open questions\n\n- [ ] Una\n\n# Route\n\n- [ ] Dos\n\n## Budget"
    )
    page, report = build(text)

    assert "Una" in page and "Dos" not in page
    assert "'## Route'" in lines_about(report, text.splitlines().index("# Route") + 1)[0]


def test_a_row_left_out_of_a_table_with_no_separator_is_reported_too():
    page, report = build(with_flights(HEADER + GOOD_ROW + GOOD_ROW + "| Con escala | 700 USD |\n"))

    assert "Con escala" not in page
    assert len(lines_about(report, 13)) == 1 and len(lines_about(report, 16)) == 1


def test_another_heading_inside_flights_stays_as_it_was():
    text = with_flights(f"### Ida\n\n{HEADER}{RULE}{GOOD_ROW}\n**Vuelta**\n")
    page, report = build(text)

    assert "900 USD" in page and not [n for n in unread(report) if "heading" in n]


@pytest.mark.parametrize("last", [False, True])
def test_a_row_with_no_pipe_at_its_start_is_named_and_its_table_left_out_whole(last):
    bad = "Con escala | 700 USD | Kiwi | 2026-12-16 | No |\n"
    rows = GOOD_ROW + bad if last else bad + GOOD_ROW
    page, report = build(with_flights(HEADER + RULE + rows))

    assert not [price for price in ("900 USD", "700 USD") if price in page]
    [entry] = unread(report)
    assert entry in lines_about(report, 16 if last else 15) and "left out whole" in entry


@pytest.mark.parametrize("rows", [GOOD_ROW, GOOD_ROW + GOOD_ROW.replace("900", "950")])
def test_a_table_whose_header_has_no_pipe_at_its_start_is_left_out_whole(rows):
    page, report = build(with_flights(HEADER.removeprefix("|") + RULE + rows))

    assert "900 USD" not in page and "950 USD" not in page
    [entry] = unread(report)
    assert entry in lines_about(report, 13) and "left out whole" in entry


def test_a_table_with_no_pipe_at_the_start_of_any_line_has_each_line_named():
    table = (
        "Route | Price | Source | Searched\n---|---|---|---\nIda | 100 EUR | Kiwi | 2026-12-09\n"
    )
    page, report = build(with_flights(table))

    assert "100 EUR" not in page
    assert [note.split(":")[0] for note in unread(report)] == ["line 13", "line 14", "line 15"]


def test_a_line_with_a_pipe_between_two_tables_never_joins_them():
    rule = "|---|---|---|---|\n"
    first = f"| Route | Price | Source | Searched |\n{rule}| IDA | 100 EUR | Kiwi | 2026-12-09 |\n"
    second = (
        f"| Route | Source | Price | Searched |\n{rule}"
        "| Regreso | Skiplagged | 200 EUR | 2026-12-09 |\n"
    )
    heading = "### Vuelta (directo | con escala)\n"
    page, report = build(with_flights(first + heading + second))
    apart, _ = build(with_flights(f"{first}\n{heading}\n{second}"))

    assert "IDA" not in page and "Regreso" not in page
    [entry] = unread(report)
    assert entry in lines_about(report, 16)
    assert "IDA" in apart and "200 EUR" in apart


def test_a_row_of_only_an_address_between_angle_brackets_is_named():
    _, report = build(with_flights(HEADER + RULE + GOOD_ROW + "| <https://example.com> |\n"))

    [entry] = unread(report)
    assert entry in lines_about(report, 16) and "example" not in entry


@pytest.mark.parametrize(
    "written",
    [
        "* [ ] ¿Auto?",
        "- [] ¿Auto?",
        "  - [ ] ¿Auto?",
        "-[ ] ¿Auto?",
        "1. [ ] ¿Auto?",
        "1. [ ] Reservar el ferry",
    ],
)
def test_an_open_question_that_is_not_read_is_reported(written):
    text = trip() + f"\n## Open questions\n\n- [x] Hecho\n{written}\n"
    page, report = build(text)

    assert "¿Auto?" not in page and "Reservar el ferry" not in page
    assert lines_about(report, text.splitlines().index(written) + 1)
