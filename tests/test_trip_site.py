"""Tests for the trip site's data: what reaches the public JSON, what is left out, and the map.

Every trip here is invented. The map tests run on a small invented world (tests/atlas.py); one
test runs both fixtures on the real map data when it is installed, and is skipped otherwise.
Nothing reads a real trip file, the clock or the network.
"""

import json
import math
from pathlib import Path

import pytest
import trip_site
from atlas import write_atlas
from trip_page import build as build_page
from trip_page import link_reason, text_reason
from trip_site import (
    ATLAS,
    Safe,
    Side,
    build,
    country_of,
    encode,
    label_box,
    load_shapes,
    main,
    overlap,
    stop_ids,
    traveller_names,
)

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "tests" / "fixtures" / "trip-page"
LISBOA = FIXTURES / "2027-03-lisboa.md"
LISBOA_SITE = FIXTURES / "2027-03-lisboa-site.md"
PACIFICO_SITE = FIXTURES / "2027-07-pacifico-site.md"


@pytest.fixture(scope="module")
def atlas(tmp_path_factory) -> Path:
    return write_atlas(tmp_path_factory.mktemp("atlas"))


def run(text: str, atlas: Path) -> tuple[dict, str]:
    document, report = build(text, atlas)
    return json.loads(document), report.text()


def trip(stops: str, waypoints: str = "", more: str = "", days: str = "") -> str:
    """A small trip file with a Page section. `stops` and `waypoints` are table rows."""
    return (
        "# Prueba, marzo 2027\n\n"
        "## Basics\n\n"
        "- **Dates:** 2027-03-12 to 2027-03-20 (fixed)\n"
        "- **Travellers:** 2 adultos; Ana y Luis\n\n"
        f"## Day by day\n\n{days}\n"
        "## Page\n\n"
        f"{more}\n"
        "### Stops\n\n"
        "| Stop | Arrive | Nights | By | Coordinates | Label |\n"
        "|---|---|---|---|---|---|\n"
        f"{stops}\n"
        "### Waypoints\n\n"
        "| Place | Coordinates | Kind | Between |\n"
        "|---|---|---|---|\n"
        f"{waypoints}\n"
    )


def strings(value: object, key: str = "") -> list[tuple[str, str]]:
    """Every string in the JSON with the key it sits under."""
    if isinstance(value, str):
        return [(key, value)]
    if isinstance(value, dict):
        return [found for k, v in value.items() for found in strings(v, k)]
    if isinstance(value, list):
        return [found for v in value for found in strings(v, key)]
    return []


# The keys whose strings are SVG paths: numbers, not text.
PATH_KEYS = {"path", "land_stops", "land_other", "land", "graticule"}


# ---------------------------------------------------------------------------------------
# The offline page does not change
# ---------------------------------------------------------------------------------------


def test_the_site_fixture_gives_the_offline_page_of_the_fixture_without_the_site_parts():
    site = build_page(LISBOA_SITE.read_text(encoding="utf-8"))
    plain = build_page(LISBOA.read_text(encoding="utf-8"))

    assert site[0] == plain[0]
    assert "Check before sharing" not in site[1].text()


def test_the_offline_page_shows_no_page_or_page_note_cell():
    page, _ = build_page(LISBOA_SITE.read_text(encoding="utf-8"))

    for site_only in ("Hotel chico", "Departamento con cocina", "depósito de 200", "QWKRTP"):
        assert site_only not in page


# ---------------------------------------------------------------------------------------
# What is left out
# ---------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def lisboa(atlas) -> tuple[str, dict, str]:
    document, report = build(LISBOA_SITE.read_text(encoding="utf-8"), atlas)
    return document, json.loads(document), report.text()


@pytest.mark.parametrize(
    ("planted", "reported"),
    [
        ("Calle Falsa", "line 150: stop dropped (its name): looks like a street address"),
        ("ZX81QP", "line 163: waypoint dropped (its place): has a code shaped like a booking"),
        ("4111", "line 172: decision dropped: has a long number"),
        ("30123", "line 140: 'Total' dropped: looks like a document or ID number"),
        ("0991234567", "line 46: option dropped (its 'Page' cell): has a long number"),
        ("UY12", "line 54: 'Page note' dropped, the option stays: looks like payment details"),
        ("QWKRTP", "line 55: link label dropped, the link stays: has a code shaped like"),
        ("localizador", "line 33: heading dropped, its rows stay: mentions a booking reference"),
        ("pnr=", "line 31: link of this option dropped, the option stays: the link carries"),
        ("KXPLMB", "line 166: waypoint dropped (its flight name): has a code shaped like"),
        ("0012345678", "line 126: open question dropped: looks like payment details"),
        ("X1234567", "line 68: 'note' sub-line dropped, its item stays"),
    ],
)
def test_a_planted_value_in_each_field_never_reaches_the_json_and_is_reported(
    lisboa, planted, reported
):
    document, _, report = lisboa

    assert planted not in document
    assert reported in report
    assert planted not in report


@pytest.mark.parametrize(
    ("dropped", "reported"),
    [
        ("Cascais", "line 152: stop dropped: unknown By 'tuktuk'"),
        ("Évora", "line 153: stop dropped: Coordinates is not 'lat, lon' in degrees"),
        ("Faro", "line 164: waypoint dropped: unknown Kind 'lighthouse'"),
        ("Belém", "line 165: waypoint dropped: Between does not name two consecutive stops"),
    ],
)
def test_a_row_with_a_value_it_cannot_read_is_left_out_and_reported(lisboa, dropped, reported):
    document, _, report = lisboa

    assert dropped not in document
    assert reported in report


def test_the_travellers_and_the_private_words_never_reach_the_json(lisboa):
    document, data, _ = lisboa

    assert "Tiburón" not in document  # only in the Private words line
    assert "2 adultos, 1 niña" not in document
    assert "Private words" not in document
    assert "travellers" not in data


def test_every_string_in_the_json_passes_the_privacy_rules(lisboa):
    _, data, _ = lisboa
    checked = 0

    for key, value in strings(data):
        if key in PATH_KEYS:
            continue
        reason = link_reason(value) if key == "link" else text_reason(value)
        assert reason is None, f"{key}: {value!r}: {reason}"
        checked += 1
    assert checked > 50


def test_a_plain_string_cannot_be_written():
    with pytest.raises(TypeError, match="screen it first"):
        encode({"title": "sin pasar por el filtro"})

    assert encode({"title": Safe("filtrado")}) == {"title": "filtrado"}


def test_no_coordinate_reaches_the_json(lisboa):
    document, _, _ = lisboa

    for written in ("38.71", "-9.14", "-34.84", "-56.03"):
        assert written not in document


# ---------------------------------------------------------------------------------------
# Names
# ---------------------------------------------------------------------------------------


def test_kept_text_with_a_travellers_name_or_a_private_word_is_flagged_with_its_line(lisboa):
    _, data, report = lisboa

    assert "Julián elige los paseos del día 3." in data["decided"]  # warned, not dropped
    assert "line 173: a decision holds 'Julián'" in report
    assert "line 174: a decision holds 'Benfica'" in report
    assert "line 123: an open question holds 'Marta'" in report


def test_names_match_whole_words_without_accents(atlas):
    stops = "| Lisboa | 2027-03-12 | 2 | flight | 38.71, -9.14 | |\n"
    more = "Private words: Julian\n\n### Decided\n\n- Vamos a Santana.\n- Julián decide.\n"
    _, report = run(trip(stops, more=more), atlas)

    assert "holds 'Julian'" in report
    assert "'Ana'" not in report  # Ana is a traveller; Santana is not her


# ---------------------------------------------------------------------------------------
# Options, link labels and questions
# ---------------------------------------------------------------------------------------


def test_an_option_shows_its_page_title_note_price_source_date_and_link(lisboa):
    _, data, _ = lisboa
    train = next(o for o in data["options"] if o["title"] == "Tren a Sintra")

    assert train == {
        "section": "transport",
        "group": "Leg 1, Lisboa a Sintra",
        "title": "Tren a Sintra",
        "note": "Un adulto, la clase no está indicada.",
        "price": "2.40 EUR",
        "source": "Kombo",
        "searched": "2026-12-14",
        "link": "https://example.com/tren-sintra",
        "link_label": "enlace de afiliado",
    }


def test_a_row_without_a_page_cell_is_not_an_option(lisboa):
    _, data, _ = lisboa

    titles = [o["title"] for o in data["options"]]
    assert titles == [
        "Ida con TAP",
        "Hotel chico en Alfama",
        "Departamento con cocina",
        "Tren a Sintra",
        "Auto por un día",
        "Ferry a Tróia",
    ]
    assert "Casa de un conocido" not in json.dumps(data)


def test_a_price_without_its_source_or_date_is_left_out_and_reported(lisboa):
    _, data, report = lisboa
    car = next(o for o in data["options"] if o["title"] == "Auto por un día")

    assert car["price"] is car["source"] is car["searched"] is None
    assert "line 31: price left out: it needs a Source and a yyyy-mm-dd Searched date" in report


def test_a_bare_link_has_no_label_and_a_markdown_link_keeps_its_screened_label(lisboa):
    _, data, _ = lisboa
    options = {o["title"]: o for o in data["options"]}
    castle = data["days"][1]["items"][0]

    assert options["Ida con TAP"]["link_label"] == "página de búsqueda"
    assert options["Hotel chico en Alfama"]["link_label"] is None
    assert (
        options["Departamento con cocina"]["link"] == "https://www.airbnb.com/rooms/1234567890123"
    )
    assert options["Departamento con cocina"]["link_label"] is None  # its label held a code
    assert castle["link"] == "https://castelodesaojorge.pt/es/"
    assert castle["link_label"] == "página del castillo"


def test_only_unchecked_open_questions_are_written(lisboa):
    _, data, _ = lisboa

    assert data["questions"] == [
        "¿Hotel en Alfama o apartamento en Graça? Decide Marta.",
        "¿Llevamos el cochecito de Emilia?",
    ]


def test_a_price_line_is_split_into_amount_source_and_search_date(lisboa):
    _, data, _ = lisboa

    assert data["days"][0]["items"][0]["price"] == {
        "amount": "812 USD",
        "source": "Skiplagged",
        "searched": "2026-12-09",
    }


# ---------------------------------------------------------------------------------------
# Stops, their ids and their days
# ---------------------------------------------------------------------------------------


def test_stop_ids_are_slugs_of_the_name_with_a_suffix_for_a_repeated_name():
    assert stop_ids(["Lisboa", "São Paulo", "Lisboa", "Tróia"]) == [
        "lisboa",
        "sao-paulo",
        "lisboa-2",
        "troia",
    ]


def test_adding_or_reordering_stops_keeps_the_other_ids(atlas):
    rows = {
        "a": "| Lisboa | 2027-03-12 | 2 | flight | 38.71, -9.14 | |\n",
        "b": "| Sintra | 2027-03-14 | 1 | train | 38.80, -9.38 | |\n",
        "c": "| Évora | 2027-03-15 | 1 | bus | 38.57, -7.91 | |\n",
        "new": "| Oporto | 2027-03-11 | 1 | flight | 41.15, -8.61 | |\n",
    }

    def ids(order: str) -> dict[str, str]:
        data, _ = run(trip("".join(rows[k] for k in order.split())), atlas)
        return {s["name"]: s["id"] for s in data["stops"]}

    before = ids("a b c")
    assert ids("new a b c") == {**before, "Oporto": "oporto"}
    assert ids("c b a") == before


def test_each_day_goes_to_the_last_stop_that_arrived_on_or_before_it(atlas):
    stops = (
        "| Lisboa | 2027-03-12 | 2 | flight | 38.71, -9.14 | |\n"
        "| Sintra | 2027-03-14 | 1 | train | 38.80, -9.38 | |\n"
    )
    days = (
        "### Day 1, 2027-03-11\n\n- [flight] Salida\n\n"
        "### Day 2, 2027-03-13\n\n- [activity] Paseo\n\n"
        "### Day 3, 2027-03-14\n\n- [train] A Sintra\n\n"
    )
    data, _ = run(trip(stops, days=days), atlas)

    assert [d["stop"] for d in data["days"]] == [None, "lisboa", "sintra"]


def test_two_stops_arriving_the_same_day_give_that_day_to_the_later_one(atlas):
    stops = (
        "| Lisboa | 2027-03-12 | 0 | flight | 38.71, -9.14 | |\n"
        "| Sintra | 2027-03-12 | 1 | train | 38.80, -9.38 | |\n"
    )
    data, _ = run(trip(stops, days="### Day 1, 2027-03-12\n\n- [train] A Sintra\n\n"), atlas)

    assert data["days"][0]["stop"] == "sintra"


def test_an_unknown_label_side_falls_back_to_the_automatic_one(lisboa):
    _, data, report = lisboa

    assert "line 148: unknown Label 'sideways', the side is chosen for it" in report
    assert data["stops"][1]["label"] in {"right", "left", "top", "bottom"}


def test_the_map_data_is_credited(lisboa):
    _, data, _ = lisboa

    assert "Natural Earth" in data["attribution"] and "Michael Bostock" in data["attribution"]


def test_the_lisboa_fixture_assigns_its_days_and_legs_to_stop_ids(lisboa):
    _, data, _ = lisboa

    assert [s["id"] for s in data["stops"]] == ["lisboa", "sintra", "lisboa-2", "troia"]
    assert [d["stop"] for d in data["days"]] == ["lisboa", "lisboa", "sintra", "troia"]
    assert [(leg["from"], leg["to"], leg["by"]) for leg in data["map"]["legs"]] == [
        ("lisboa", "sintra", "train"),
        ("sintra", "lisboa-2", "train"),
        ("lisboa-2", "troia", "ferry"),
    ]
    assert data["stops"][3]["label"] == "top"  # written in the table


# ---------------------------------------------------------------------------------------
# The map on the invented world
# ---------------------------------------------------------------------------------------


def stops_at(*points: tuple[str, float, float]) -> str:
    return "".join(
        f"| {name} | 2027-03-{12 + i} | 1 | car | {lat}, {lon} | |\n"
        for i, (name, lat, lon) in enumerate(points)
    )


def test_one_stop_gets_a_map_of_its_own(atlas):
    data, _ = run(trip(stops_at(("Centro", 40.0, 0.0))), atlas)
    stop, regional = data["stops"][0], data["map"]

    assert regional["width"] == 1000 and 0 < regional["height"] < 2000
    assert 0 < stop["x"] < regional["width"] and 0 < stop["y"] < regional["height"]
    assert regional["legs"] == []
    assert data["globe"] is None


def test_two_stops_very_close_together_get_names_that_do_not_overlap(atlas):
    data, _ = run(trip(stops_at(("Norte", 45.0, 5.0), ("Sur", 44.99, 5.0))), atlas)
    a, b = data["stops"]
    box_a = label_box(a["x"], a["y"], a["name"], Side(a["label"]))
    box_b = label_box(b["x"], b["y"], b["name"], Side(b["label"]))

    assert a["label"] != b["label"]
    assert overlap(box_a, box_b) == 0


def test_a_small_island_holding_a_stop_is_drawn(atlas):
    data, report = run(trip(stops_at(("Isla", 35.01, 20.01))), atlas)

    assert len(data["map"]["land_stops"]) == 1
    assert "not inside any country" not in report


def test_a_stop_just_off_a_small_island_takes_the_island_and_the_report_says_so(atlas):
    data, report = run(trip(stops_at(("Isla", 35.05, 20.05))), atlas)

    assert len(data["map"]["land_stops"]) == 1
    assert "the stop is not inside any country: the nearest is used" in report


def test_a_stop_in_a_hole_belongs_to_the_country_inside_the_hole(atlas):
    shapes = load_shapes(atlas / "countries-10m.json", "countries")

    assert country_of((0.0, 40.0), shapes) == ("901", False)
    assert country_of((5.0, 45.0), shapes) == ("900", False)


def test_a_trip_across_180_degrees_is_drawn_in_one_piece(atlas):
    data, _ = run(trip(stops_at(("Oeste", -17.5, 179.0), ("Este", -17.5, -179.0))), atlas)
    west, east = data["stops"]
    regional = data["map"]

    assert 0 < west["x"] < east["x"] < regional["width"]
    # Fitted round the 180 degree meridian, not across the whole world: the two stops sit
    # either side of the middle.
    assert abs((west["x"] + east["x"]) / 2 - regional["width"] / 2) < 1
    for land in regional["land_stops"] + regional["land_other"]:
        xs = [
            float(n)
            for n in land.replace("M", " ").replace("L", " ").replace("Z", " ").split()[::2]
        ]
        assert max(xs) - min(xs) < regional["width"] * 1.2  # no stripe across the map


def test_a_ring_that_crosses_180_degrees_holds_a_stop_on_either_side(atlas):
    shapes = load_shapes(atlas / "countries-10m.json", "countries")

    assert country_of((179.5, -29.0), shapes)[0] == "904"
    assert country_of((-179.5, -29.0), shapes)[0] == "904"


def test_in_the_south_a_stop_further_south_is_lower(atlas):
    data, _ = run(trip(stops_at(("Norte", -32.0, 150.0), ("Sur", -42.0, 150.0))), atlas)
    north, south = data["stops"]

    assert south["y"] > north["y"]


def test_land_round_the_pole_is_closed_and_stays_inside_the_map(atlas):
    data, _ = run(trip(stops_at(("Base", -71.0, 10.0))), atlas)
    regional = data["map"]

    assert regional["land_stops"]
    for land in regional["land_stops"]:
        numbers = [
            float(n) for n in land.replace("M", " ").replace("L", " ").replace("Z", " ").split()
        ]
        margin = regional["height"] * 0.05
        assert all(-margin < n < regional["height"] + margin for n in numbers[1::2])


# ---------------------------------------------------------------------------------------
# The globe
# ---------------------------------------------------------------------------------------


def flights(*airports: tuple[str, float, float, str]) -> str:
    return "".join(f"| {n} | {lat}, {lon} | airport | {f} |\n" for n, lat, lon, f in airports)


def test_there_is_no_globe_without_a_flight_of_two_airports(atlas):
    stops = stops_at(("Centro", 40.0, 0.0))
    data, _ = run(trip(stops, flights(("MAD", 40.47, -3.56, "ida"))), atlas)

    assert data["globe"] is None


def test_the_globe_draws_each_flight_inside_the_lifted_rim(atlas):
    stops = stops_at(("Este", -17.5, -179.0))
    airports = flights(
        ("SCL", -33.39, -70.79, "ida"),
        ("AKL", -37.01, 174.79, "ida"),
        ("NAN", -17.76, 177.44, "ida"),
    )
    data, _ = run(trip(stops, airports), atlas)
    globe = data["globe"]
    centre, limit = globe["size"] / 2, globe["radius"] * 1.16 + 0.5

    assert [f["name"] for f in globe["flights"]] == ["ida"]
    numbers = [
        float(n) for n in globe["flights"][0]["path"].replace("M", " ").replace("L", " ").split()
    ]
    for x, y in zip(numbers[::2], numbers[1::2], strict=True):
        assert math.isfinite(x) and math.isfinite(y)
        assert math.hypot(x - centre, y - centre) <= limit
    assert all(a["visible"] for a in globe["airports"])
    assert globe["land"] and globe["graticule"]


def test_two_airports_at_the_same_place_get_no_arc_and_a_note(atlas):
    stops = stops_at(("Centro", 40.0, 0.0))
    airports = flights(("MAD", 40.47, -3.56, "ida"), ("MAD2", 40.47, -3.56, "ida"))
    data, report = run(trip(stops, airports), atlas)

    assert data["globe"]["flights"] == []
    assert "no arc from MAD to MAD2" in report


# ---------------------------------------------------------------------------------------
# The command
# ---------------------------------------------------------------------------------------


def test_a_missing_page_section_exits_2_naming_it(atlas, tmp_path, capsys):
    status = main([str(LISBOA), "--atlas", str(atlas), "--out", str(tmp_path / "x.json")])

    err = capsys.readouterr().err
    assert status == 2
    assert "no '## Page' section" in err and "### Stops" in err
    assert not (tmp_path / "x.json").exists()


def test_missing_map_data_exits_2_with_the_install_command(tmp_path, capsys):
    status = main([str(LISBOA_SITE), "--atlas", str(tmp_path), "--out", str(tmp_path / "x.json")])

    assert status == 2
    assert "npm ci --ignore-scripts" in capsys.readouterr().err


def test_an_output_path_git_does_not_ignore_is_refused(atlas, capsys):
    out = LISBOA_SITE.with_suffix(".json")

    status = main([str(LISBOA_SITE), "--atlas", str(atlas), "--out", str(out)])

    assert status == 2
    assert "refusing to write" in capsys.readouterr().err
    assert not out.exists()


def test_the_command_writes_the_json_and_prints_the_report(atlas, tmp_path, capsys):
    out = tmp_path / "lisboa.json"

    status = main([str(LISBOA_SITE), "--atlas", str(atlas), "--out", str(out)])

    printed = capsys.readouterr().out
    assert status == 0
    assert json.loads(out.read_text(encoding="utf-8"))["version"] == 1
    assert f"trip-site: wrote {out}" in printed
    assert "Left out for privacy (" in printed
    assert "Check before sharing (" in printed


def test_the_same_trip_file_gives_the_same_bytes(atlas):
    text = LISBOA_SITE.read_text(encoding="utf-8")

    assert build(text, atlas)[0] == build(text, atlas)[0]


# ---------------------------------------------------------------------------------------
# The real map data, when installed (CI does not install it)
# ---------------------------------------------------------------------------------------


@pytest.mark.skipif(
    not (ATLAS / "countries-10m.json").is_file(), reason="world-atlas not installed (npm ci)"
)
@pytest.mark.parametrize("fixture", [LISBOA_SITE, PACIFICO_SITE], ids=["lisboa", "pacifico"])
def test_both_fixtures_draw_on_the_real_map_data(fixture):
    data = json.loads(build(fixture.read_text(encoding="utf-8"), trip_site.ATLAS)[0])

    assert data["map"]["land_stops"]
    assert data["globe"] and data["globe"]["flights"]
    for stop in data["stops"]:
        assert 0 < stop["x"] < data["map"]["width"] and 0 < stop["y"] < data["map"]["height"]


# ---------------------------------------------------------------------------------------
# Review of PR 34: names, links, addresses in text, ids, dates, headings
# ---------------------------------------------------------------------------------------

LISBOA_STOP = "| Lisboa | 2027-03-12 | 2 | flight | 38.71, -9.14 | |\n"


@pytest.mark.parametrize(
    ("travellers", "names"),
    [
        ("2 adultos; Marta (38), Julián (40)", ("Marta", "Julián")),
        ("Marta, Julián e Emilia", ("Marta", "Julián", "Emilia")),
        ("2 adultos; Rocío Gómez y Tomás", ("Rocío", "Gómez", "Tomás")),
        ("Ana de la Torre and Luis", ("Ana", "Torre", "Luis")),
        ("2 adultos, 1 niña", ()),
    ],
)
def test_traveller_names_are_read_word_by_word(travellers, names):
    assert traveller_names(travellers) == names


def test_a_first_name_alone_is_flagged_when_travellers_gives_a_full_name_and_an_age(atlas):
    text = trip(LISBOA_STOP, more="### Decided\n\n- Marta no quiere conducir.\n").replace(
        "2 adultos; Ana y Luis", "2 adultos; Marta Gómez (38), Julián (40)"
    )
    _, report = run(text, atlas)

    assert "a decision holds 'Marta'" in report


def test_travellers_that_names_no_one_is_warned_about(atlas):
    text = trip(LISBOA_STOP).replace("2 adultos; Ana y Luis", "2 adultos")
    _, report = run(text, atlas)

    assert "line 6: no traveller's name found in Travellers" in report


def test_a_name_in_a_link_address_is_flagged_and_the_link_kept(atlas):
    days = "### Day 1, 2027-03-12\n\n- [activity] Paseo\n  - link: https://x.com/?pax=Ana+Gomez\n"
    data, report = run(trip(LISBOA_STOP, days=days), atlas)

    assert data["days"][0]["items"][0]["link"] == "https://x.com/?pax=Ana+Gomez"
    assert "a link's address holds 'Ana'" in report


@pytest.mark.parametrize(
    ("link", "reason"),
    [
        ("https://marta:pw@x.com/", "the link carries a user name or password"),
        (
            "https://x.com/#pnr=ZX81QP",
            "the link's fragment carries a booking or personal parameter",
        ),
    ],
)
def test_a_link_with_userinfo_or_a_personal_fragment_is_dropped_for_the_site(atlas, link, reason):
    days = f"### Day 1, 2027-03-12\n\n- [activity] Paseo\n  - link: {link}\n"
    document, report = build(trip(LISBOA_STOP, days=days), atlas)

    assert link not in document
    assert f"'link' sub-line dropped, its item stays: {reason}" in report.text()


def test_a_long_id_in_a_link_path_is_kept(atlas):
    days = "### Day 1, 2027-03-12\n\n- [activity] Paseo\n  - link: https://x.com/book/ZX81QP99/987654321\n"
    data, _ = run(trip(LISBOA_STOP, days=days), atlas)

    assert data["days"][0]["items"][0]["link"] == "https://x.com/book/ZX81QP99/987654321"


def test_an_address_in_free_text_is_removed_and_reported_and_a_link_keeps_its_text(atlas):
    decided = (
        "### Decided\n\n"
        "- Check-in en https://x.com/manage/ZX81QP antes de salir.\n"
        "- Ver [la web del museo](https://x.com/museo) antes.\n"
    )
    document, report = build(trip(LISBOA_STOP, more=decided), atlas)
    data = json.loads(document)

    assert data["decided"] == ["Check-in en antes de salir.", "Ver la web del museo antes."]
    assert "x.com" not in document and "ZX81QP" not in document
    assert "address removed from a decision, the rest stays" in report.text()


def test_the_offline_page_keeps_an_address_in_free_text():
    page, _ = build_page(
        "# Prueba, marzo 2027\n\n## Day by day\n\n### Day 1, 2027-03-12\n\n"
        "- [activity] Ver https://example.com/museo\n"
    )

    assert 'href="https://example.com/museo"' in page


def test_stop_ids_are_never_the_same_twice():
    assert stop_ids(["Lisboa", "Lisboa 2", "Lisboa"]) == ["lisboa", "lisboa-2", "lisboa-3"]
    assert stop_ids(["Lisboa", "Lisboa", "Lisboa 2"]) == ["lisboa", "lisboa-2", "lisboa-2-2"]


def test_a_dropped_stop_does_not_move_the_ids_after_it(atlas):
    rows = (
        LISBOA_STOP
        + "| Lisboa | 2027-03-13 | 1 | train | cerca | |\n"
        + "| Lisboa | 2027-03-14 | 1 | train | 38.71, -9.14 | |\n"
    )
    data, _ = run(trip(rows), atlas)

    assert [s["id"] for s in data["stops"]] == ["lisboa", "lisboa-3"]


def test_impossible_dates_are_reported_not_a_traceback(atlas):
    days = (
        "### Day 1, 2027-03-12\n\n- [flight] Vuelo\n"
        "  - price: 600 USD (Kiwi, searched 2026-02-30)\n"
    )
    text = trip(LISBOA_STOP, days=days).replace("2027-03-20 (fixed)", "2027-13-20 (fixed)")
    data, report = run(text, atlas)

    assert data["dates"]["start"] is None and data["dates"]["end"] is None
    assert data["days"][0]["items"][0]["price"] == {"text": "600 USD (Kiwi, searched 2026-02-30)"}
    assert "line 5: Dates holds a date that does not exist" in report
    assert "the price line's date does not exist, shown as written" in report


def test_a_heading_still_holding_the_template_placeholder_is_not_written(atlas):
    transport = (
        "## Transport\n\n### Leg 1, <desde> a <hasta>\n\n"
        "| Mode | Price | Source | Searched | Page |\n|---|---|---|---|---|\n"
        "| train | 9 EUR | Kombo | 2026-12-14 | Tren |\n\n"
    )
    text = trip(LISBOA_STOP).replace("## Page", transport + "## Page")
    data, _ = run(text, atlas)

    assert data["options"][0]["title"] == "Tren"
    assert data["options"][0]["group"] is None
