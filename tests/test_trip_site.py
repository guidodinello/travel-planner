"""Tests for the trip site's data: what reaches the public JSON, what is left out, and the map.

Every trip here is invented. The map tests run on a small invented world (tests/atlas.py); one
test runs both fixtures on the real map data when it is installed, and is skipped otherwise.
Nothing reads a real trip file, the clock or the network.
"""

import json
import math
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
import trip_site
from atlas import write_atlas
from test_trip_page import filled_template
from trip_page import Line, Report, Unreadable, link_reason, text_reason
from trip_page import build as build_page
from trip_site import (
    ATLAS,
    TEMPLATE,
    Converter,
    CurrencyUnknown,
    Rate,
    Safe,
    Side,
    build,
    country_of,
    default_paths,
    encode,
    label_box,
    load_shapes,
    main,
    overlap,
    render,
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
SLOT = re.compile(r'<script type="application/json" id="trip">(.*?)</script>', re.DOTALL)


def slot(page: str) -> dict:
    """The JSON the page carries in its data slot."""
    found = SLOT.findall(page)
    assert len(found) == 1
    return json.loads(found[0])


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
        ("ZX81QP", "line 160: waypoint dropped (its place): has a code shaped like a booking"),
        ("4111", "line 169: decision dropped: has a long number"),
        ("30123", "line 140: 'Total' dropped: looks like a document or ID number"),
        ("0991234567", "line 46: option dropped (its 'Page' cell): has a long number"),
        ("UY12", "line 54: 'Page note' dropped, the option stays: looks like payment details"),
        ("QWKRTP", "line 55: link label dropped, the link stays: has a code shaped like"),
        ("localizador", "line 33: heading dropped, its rows stay: mentions a booking reference"),
        ("pnr=", "line 31: link of this option dropped, the option stays: the link carries"),
        ("KXPLMB", "line 163: waypoint dropped (its flight name): has a code shaped like"),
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
        ("Faro", "line 161: waypoint dropped: unknown Kind 'lighthouse'"),
        ("Belém", "line 162: waypoint dropped: Between does not name two consecutive stops"),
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

    decided = [card["text"] for card in data["decided"]]
    assert "Julián elige los paseos del día 3." in decided  # warned, not dropped
    assert "line 170: a decision holds 'Julián'" in report
    assert "line 171: a decision holds 'Benfica'" in report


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
        "id": "tren-sintra",
        "section": "transport",
        "group": "Lisboa a Sintra",
        "title": "Tren a Sintra",
        "note": "Un adulto, la clase no está indicada.",
        "price": "2.40 EUR",
        "source": "Virail",
        "searched": "2026-12-14",
        "converted": None,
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
    # The castle's own site is not in the table of sources: its link goes with its price.
    assert castle["price"] is castle["link"] is castle["link_label"] is None


def test_a_day_items_markdown_link_keeps_its_label(atlas):
    items = museum("5 EUR (Virail, searched 2026-12-09)", f"[el museo]({OFFER})")
    data, _ = run(offers(items=items), atlas)

    assert (first_item(data)["link"], first_item(data)["link_label"]) == (OFFER, "el museo")


def test_a_trip_with_no_to_decide_shows_no_question(lisboa):
    _, data, report = lisboa

    assert data["questions"] == []
    assert SHOWS_NO_QUESTION in report


def test_a_price_line_is_split_into_amount_source_and_search_date(lisboa):
    _, data, _ = lisboa

    assert data["days"][0]["items"][0]["price"] == {
        "amount": "812 USD",
        "source": "Skiplagged",
        "searched": "2026-12-09",
        "converted": None,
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
    status = main([str(LISBOA), "--atlas", str(atlas), "--json", "--out", str(tmp_path / "x.json")])

    err = capsys.readouterr().err
    assert status == 2
    assert "no '## Page' section" in err and "### Stops" in err
    assert not (tmp_path / "x.json").exists()


def test_missing_map_data_exits_2_with_the_install_command(tmp_path, capsys):
    status = main(
        [str(LISBOA_SITE), "--atlas", str(tmp_path), "--json", "--out", str(tmp_path / "x.json")]
    )

    assert status == 2
    assert "npm ci --ignore-scripts" in capsys.readouterr().err


def test_an_output_path_git_does_not_ignore_is_refused(atlas, capsys):
    out = LISBOA_SITE.with_suffix(".json")

    status = main([str(LISBOA_SITE), "--atlas", str(atlas), "--out", str(out)])

    assert status == 2
    assert "refusing to write" in capsys.readouterr().err
    assert not out.exists()


def test_the_command_writes_the_json_and_the_page_and_prints_the_report(atlas, tmp_path, capsys):
    out, page = tmp_path / "lisboa.json", tmp_path / "lisboa.html"

    status = main(
        [str(LISBOA_SITE), "--atlas", str(atlas), "--out", str(out), "--html-out", str(page)]
    )

    printed = capsys.readouterr().out
    assert status == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["version"] == 7
    assert slot(page.read_text(encoding="utf-8")) == data
    assert f"trip-site: wrote {out}" in printed
    assert f"trip-site: wrote {page}" in printed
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


ZOE = trip(
    "| Lisboa | 2027-03-12 | 8 | flight | 38.71, -9.14 | |\n",
    more="Private words: Benfica\n",
    days="### Day 1, 2027-03-12\n\n- [activity] Cena con Zoe\n",
).replace("2 adultos; Ana y Luis", "2 adultos; Zoe y Luis")


def approvals(report: str) -> str:
    """What the report asks the owner to approve before publishing."""
    return report.split("Check before sharing")[1]


def test_a_traveller_named_in_a_day_item_is_flagged(atlas):
    assert "a day item holds 'Zoe'" in approvals(run(ZOE, atlas)[1])


def test_a_travellers_line_that_cannot_be_read_is_a_warning_even_with_private_words(atlas):
    _, report = run(ZOE.replace("**Travellers:**", "**Travellers**:"), atlas)

    assert re.search(
        r"line 6: .*looks like the 'Travellers' field.*no name is read from it",
        approvals(report),
    )
    assert "Zoe" not in report
    assert report.count("Travellers") == 2  # the field's name, twice in that one line


def test_a_missing_travellers_line_is_a_warning_even_with_private_words(atlas):
    text = ZOE.replace("- **Travellers:** 2 adultos; Zoe y Luis\n", "")
    _, report = run(text, atlas)

    assert "no '- **Travellers:** ...' line under '## Basics'" in approvals(report)


@pytest.mark.parametrize("zoe_first", [True, False])
def test_with_two_travellers_lines_the_names_of_both_are_checked(atlas, zoe_first):
    zoe, other = "- **Travellers:** 2 adultos; Zoe y Luis\n", "- **Travellers:** 1 niña\n"
    text = ZOE.replace(zoe, zoe + other if zoe_first else other + zoe)
    _, report = run(text, atlas)

    assert "a day item holds 'Zoe'" in approvals(report)
    assert "line 7: 'Travellers' is under '## Basics' more than once" in approvals(report)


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

    assert [card["text"] for card in data["decided"]] == [
        "Check-in en antes de salir.",
        "Ver la web del museo antes.",
    ]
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


def test_impossible_dates_are_reported_not_a_traceback(atlas):
    days = (
        "### Day 1, 2027-03-12\n\n- [flight] Vuelo\n"
        "  - price: 600 USD (Kiwi, searched 2026-02-30)\n"
    )
    text = trip(LISBOA_STOP, days=days).replace("2027-03-20 (fixed)", "2027-13-20 (fixed)")
    data, report = run(text, atlas)

    assert data["dates"]["start"] is None and data["dates"]["end"] is None
    assert data["days"][0]["items"][0]["price"] == {
        "text": "600 USD (Kiwi, searched 2026-02-30)",
        "converted": None,
    }
    assert "line 5: Dates is not understood" in report
    assert "the price line's date does not exist, shown as written" in report
    # The owner approves it before it goes public.
    approve = report.split("Check before sharing")[1]
    assert "a price line with a search date that does not exist is shown as written" in approve


@pytest.mark.parametrize(
    ("written", "reported"),
    [
        ("Horario del operador, ref 40123456789", "source left out, the option stays"),
        ("https://example.com/horario", "the option stays: no source can be read"),
        ("**", "the option stays: no source can be read"),
    ],
)
def test_on_a_row_with_no_price_a_refused_source_goes_with_its_link_and_the_option_stays(
    atlas, written, reported
):
    transport = (
        "## Transport\n\n### Leg 1, Centro a Puerto\n\n"
        "| Mode | Price | Source | Searched | Link | Page |\n|---|---|---|---|---|---|\n"
        f"| bus | | {written} | 2026-12-16 | https://example.com/bus | Bus 1 |\n\n"
    )
    text = trip(LISBOA_STOP).replace("## Page", transport + "## Page")
    data, report = run(text, atlas)
    [option] = data["options"]

    assert option["title"] == "Bus 1"
    assert option["source"] is option["searched"] is option["link"] is None
    assert reported in report
    assert "40123456789" not in json.dumps(data) and "horario" not in json.dumps(data)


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


def test_a_timetable_row_with_no_price_keeps_its_source_and_search_date(atlas):
    transport = (
        "## Transport\n\n### Leg 1, Centro a Puerto\n\n"
        "| Mode | Price | Source | Searched | Link | Page |\n|---|---|---|---|---|---|\n"
        "| bus | | Transitous | 2026-12-16 | https://transitous.org/sources/ | Bus 1 |\n"
        "| bus | | Transitous | ayer | | Bus 2 |\n\n"
    )
    text = trip(LISBOA_STOP).replace("## Page", transport + "## Page")
    data, report = run(text, atlas)
    timetable, undated = data["options"]

    assert (timetable["price"], timetable["source"], timetable["searched"]) == (
        None,
        "Transitous",
        "2026-12-16",
    )
    assert timetable["link"] == "https://transitous.org/sources/"
    assert undated["source"] is undated["searched"] is None
    assert "source left out: it needs a yyyy-mm-dd Searched date" in report


# ---------------------------------------------------------------------------------------
# PR 2: the page, the notes copy, names, dates, questions and cards
# ---------------------------------------------------------------------------------------


def notes_file(*notes: dict) -> str:
    return json.dumps(list(notes), ensure_ascii=False)


def site(text: str, atlas: Path, notes: str | None = None) -> tuple[str, dict, str]:
    """The page, the JSON in its slot and the report."""
    document, report = build(text, atlas, notes)
    page = render(document)
    return page, slot(page), report.text()


PLANTED_NOTES = notes_file(
    {"id": "a1", "stop": "lisboa", "kind": "Propuesta", "text": "Pasaporte X1234567", "src": "db"},
    {
        "id": "a2",
        "stop": "lisboa",
        "kind": "Nota",
        "text": "Tarjeta 4111 1111 1111 1111",
        "src": "wa",
    },
    {
        "id": "a3",
        "stop": "viaje",
        "kind": "Nota",
        "text": "Fecha de nacimiento 1990-04-12",
        "src": "db",
    },
    {"id": "a4", "stop": "viaje", "kind": "Nota", "text": "Reserva ZX81QP", "src": "db"},
    {
        "id": "8f14e45f-ceea-467a-9575-0a1f2b3c4d5e",
        "stop": "sintra",
        "kind": "Quiero ver",
        "text": "Marta quiere ver el palacio.",
        "src": "db",
        "author": "Marta Inventada",
        "by": "user-77aa",
        "uid": "user-77aa",
        "at": "2027-01-02T10:00:00Z",
    },
)


@pytest.fixture(scope="module")
def lisboa_site(atlas) -> tuple[str, dict, str]:
    return site(LISBOA_SITE.read_text(encoding="utf-8"), atlas, PLANTED_NOTES)


@pytest.mark.parametrize(
    "planted",
    [
        # from the trip file, as in the JSON tests above
        "Calle Falsa", "ZX81QP", "4111", "30123", "0991234567", "UY12", "QWKRTP", "localizador",
        "pnr=", "KXPLMB", "0012345678", "X1234567", "Tiburón", "QWE789",
        # from the notes file
        "1990-04-12", "Marta Inventada", "user-77aa", "2027-01-02T10", "8f14e45f",
    ],
)  # fmt: skip
def test_a_planted_value_never_reaches_the_page(lisboa_site, planted):
    page, _, report = lisboa_site
    # The one line that names the private words, for the owner to see an omission.
    checked = [line for line in report.splitlines() if "names checked for:" in line]
    rest = "\n".join(line for line in report.splitlines() if line not in checked)

    assert planted not in page
    assert planted not in rest


def test_each_dropped_note_is_reported_by_its_place_in_the_file(lisboa_site):
    _, _, report = lisboa_site

    assert "notes file, item 1: note dropped: looks like a document or ID number" in report
    assert "notes file, item 2: note dropped" in report
    assert "notes file, item 3: note dropped" in report
    assert "notes file, item 4: note dropped" in report


def test_a_name_in_a_note_is_flagged_and_the_note_kept_without_its_author_or_ids(lisboa_site):
    _, data, report = lisboa_site

    assert data["notes"] == [
        {
            "id": "copia-5",
            "stop": "sintra",
            "kind": "Quiero ver",
            "text": "Marta quiere ver el palacio.",
            "src": "db",
        }
    ]
    assert "notes file, item 5: a note's text holds 'Marta'" in report


def test_every_string_the_page_carries_passes_the_privacy_rules(lisboa_site):
    _, data, _ = lisboa_site
    checked = 0

    for key, value in strings(data):
        if key in PATH_KEYS:
            continue
        reason = link_reason(value) if key == "link" else text_reason(value)
        assert reason is None, f"{key}: {value!r}: {reason}"
        checked += 1
    assert checked > 50


def test_markup_in_a_title_and_in_a_note_stays_text(atlas):
    title = "Viaje </script> raro & </Script > más"
    note = 'Hola </script><script>window.pwned=1</script><img src=x onerror="pwned=1">'
    text = trip(LISBOA_STOP).replace("# Prueba, marzo 2027", f"# {title}, marzo 2027")
    page, data, _ = site(
        text, atlas, notes_file({"stop": "viaje", "kind": "Nota", "text": note, "src": "wa"})
    )

    template = TEMPLATE.read_text(encoding="utf-8")
    assert page.lower().count("</script") == template.lower().count("</script")
    assert page.count("<img") == template.count("<img")
    assert data["title"] == title
    assert data["notes"][0]["text"] == note


def test_the_search_description_is_the_same_for_every_trip_and_follows_the_title(atlas):
    """The artifact host reads it, so it is fixed text: nothing of the trip can reach it."""
    meta = re.compile(
        r'<title>Viaje</title>\s*(?:<!--.*?-->\s*)?<meta name="claude:search" content="([^"]+)">',
        re.DOTALL,
    )
    lisboa, pacifico = (
        meta.findall(site(trip_file.read_text(encoding="utf-8"), atlas)[0])
        for trip_file in (LISBOA_SITE, PACIFICO_SITE)
    )

    assert len(lisboa) == 1
    assert lisboa == pacifico
    assert len(lisboa[0]) < 600
    # Only the map and the notes are on every page: the rest depends on the trip.
    promised, _, depends = lisboa[0].partition("Según el viaje")
    assert "mapa" in promised and "notas" in promised
    for tab in ("día por día", "precios", "decidido", "votaciones", "consejos"):
        assert tab not in promised and tab in depends


def test_a_title_holding_a_tag_is_read_as_a_template_placeholder_and_not_written(atlas):
    title = 'Viaje <img src=x onerror="window.pwned=1"> raro'
    text = trip(LISBOA_STOP).replace("# Prueba, marzo 2027", f"# {title}, marzo 2027")
    page, data, _ = site(text, atlas)

    assert data["title"] is None
    assert "onerror" not in page


def test_the_same_files_give_the_same_page(atlas):
    text = LISBOA_SITE.read_text(encoding="utf-8")

    assert site(text, atlas, PLANTED_NOTES)[0] == site(text, atlas, PLANTED_NOTES)[0]


def test_a_page_path_git_does_not_ignore_is_refused_and_nothing_is_written(atlas, tmp_path, capsys):
    out, page = tmp_path / "x.json", LISBOA_SITE.with_suffix(".site.html")

    status = main(
        [str(LISBOA_SITE), "--atlas", str(atlas), "--out", str(out), "--html-out", str(page)]
    )

    assert status == 2
    assert "refusing to write" in capsys.readouterr().err
    assert not out.exists() and not page.exists()


def test_json_alone_writes_no_page(atlas, tmp_path):
    out = tmp_path / "x.json"

    assert main([str(LISBOA_SITE), "--atlas", str(atlas), "--json", "--out", str(out)]) == 0
    assert out.exists() and list(tmp_path.iterdir()) == [out]


@pytest.mark.parametrize(
    ("content", "said"),
    [
        (b"{not json", "the notes file is not JSON"),
        (b'{"a": 1}', "not a list of notes"),
        (b'[{"text": "caf\xe9"}]', "not UTF-8 text"),
    ],
)
def test_a_notes_file_it_cannot_read_exits_2(atlas, tmp_path, capsys, content, said):
    notes = tmp_path / "x.notes.json"
    notes.write_bytes(content)
    out = tmp_path / "x.json"

    status = main(
        [
            str(LISBOA_SITE),
            "--atlas",
            str(atlas),
            "--json",
            "--out",
            str(out),
            "--notes",
            str(notes),
        ]
    )

    assert status == 2
    assert said in capsys.readouterr().err
    assert not out.exists()


def unopenable(path: Path) -> Path:
    """A link to itself: it is there, and opening it fails."""
    path.symlink_to(path)
    return path


@pytest.mark.parametrize("check", [False, True], ids=["write", "check"])
@pytest.mark.parametrize("what", ["notes", "votes", "rates"])
def test_a_copy_that_is_there_and_cannot_be_read_stops_the_run(
    atlas, tmp_path, capsys, what, check
):
    trip = tmp_path / LISBOA_SITE.name
    trip.write_bytes(LISBOA_SITE.read_bytes())
    page, data, notes, votes, rates = default_paths(trip)
    command = [str(trip), "--atlas", str(atlas)]
    if check:
        # An earlier run without the copy: left out again, `--check` would call it up to date.
        assert main(command) == 0
        command.append("--check")
    before = [out.read_bytes() for out in (data, page) if out.exists()]
    path = unopenable({"notes": notes, "votes": votes, "rates": rates}[what])
    capsys.readouterr()

    assert main(command) == 2
    said = capsys.readouterr()
    assert f"the {what} file cannot be read" in said.err and str(path) in said.err
    assert "up to date" not in said.out
    assert [out.read_bytes() for out in (data, page) if out.exists()] == before


def test_a_named_copy_that_cannot_be_read_is_not_called_missing(atlas, tmp_path, capsys):
    notes = unopenable(tmp_path / "x.notes.json")
    out = tmp_path / "x.json"

    status = main(
        [
            str(LISBOA_SITE),
            "--atlas",
            str(atlas),
            "--json",
            "--out",
            str(out),
            "--notes",
            str(notes),
        ]
    )

    assert status == 2
    said = capsys.readouterr().err
    assert "the notes file cannot be read" in said and "no such" not in said
    assert not out.exists()


def missing(path: Path) -> None:
    """Nothing is put there."""


def not_utf8(path: Path) -> None:
    path.write_bytes(b"caf\xe9")


@pytest.mark.parametrize("spoil", [missing, not_utf8, unopenable])
def test_a_refused_copy_says_an_earlier_page_is_not_to_be_shared(atlas, tmp_path, capsys, spoil):
    trip = tmp_path / LISBOA_SITE.name
    trip.write_bytes(LISBOA_SITE.read_bytes())
    page, data, *_ = default_paths(trip)
    command = [str(trip), "--atlas", str(atlas)]
    assert main(command) == 0
    notes = tmp_path / "x.notes.json"
    spoil(notes)
    capsys.readouterr()

    assert main([*command, "--notes", str(notes)]) == 2
    said = capsys.readouterr().err
    for out in (data, page):
        assert f"{out} is from an earlier run: do not share it" in said


def test_a_note_on_a_stop_that_is_gone_or_of_an_unknown_kind_is_kept_and_reported(atlas):
    notes = notes_file(
        {"stop": "oporto", "kind": "Queja", "text": "Algo lindo", "src": "db"},
        {"stop": "lisboa", "kind": "Nota", "text": "Sin fuente", "src": "mail"},
    )
    _, data, report = site(trip(LISBOA_STOP), atlas, notes)

    assert data["notes"] == [
        {"id": "copia-1", "stop": "viaje", "kind": "Nota", "text": "Algo lindo", "src": "db"}
    ]
    assert "notes file, item 1: its stop is not on the trip" in report
    assert "notes file, item 1: unknown kind" in report
    assert "notes file, item 2: note dropped: src is not 'db' or 'wa'" in report


def test_the_site_never_overwrites_the_offline_page_or_the_wanderlog_state():
    trip_file = Path("trips/2027-03-x.md")
    page, data, notes, votes, rates = default_paths(trip_file)
    offline = trip_file.with_suffix(".html")  # scripts/trip_page.py's default
    wanderlog = trip_file.with_suffix(".wanderlog.json")  # scripts/wanderlog_sync.py's state

    assert len({page, data, notes, votes, rates, offline, wanderlog, trip_file}) == 8
    assert (page.name, data.name, notes.name, votes.name, rates.name) == (
        "2027-03-x.site.html",
        "2027-03-x.site.json",
        "2027-03-x.notes.json",
        "2027-03-x.votes.json",
        "2027-03-x.rates.json",
    )


def test_the_trip_site_section_never_reaches_the_page(atlas):
    text = (
        trip(LISBOA_STOP) + "\n## Trip site\n\n- Link: https://claude.ai/x/ZZTOPSITE\n- Id: 1f2e\n"
    )
    page, _, _ = site(text, atlas)
    offline, _ = build_page(text)

    assert "ZZTOPSITE" not in page and "1f2e" not in page
    assert "ZZTOPSITE" not in offline and "1f2e" not in offline


def test_with_private_words_filled_only_they_are_flagged(atlas):
    more = "Private words: Rocío\n\n### Decided\n\n- Vamos con Italia desde Roma con Rocío.\n"
    text = trip(LISBOA_STOP, more=more).replace(
        "2 adultos; Ana y Luis", "Vamos desde Montevideo con Rocío, con Italia en mente"
    )
    _, report = run(text, atlas)

    assert "holds 'Rocío'" in report
    for not_flagged in ("'Italia'", "'desde'", "'con'", "'Montevideo'"):
        assert not_flagged not in report


def test_without_private_words_only_capitalised_traveller_words_are_flagged(atlas):
    more = "### Decided\n\n- Ana va desde casa con Luis.\n"
    text = trip(LISBOA_STOP, more=more).replace(
        "2 adultos; Ana y Luis", "2 adultos; Ana y Luis, desde casa"
    )
    _, report = run(text, atlas)

    assert "holds 'Ana'" in report and "holds 'Luis'" in report
    assert "'desde'" not in report and "'casa'" not in report


def test_the_dates_line_reaches_the_page_only_as_its_dates(atlas):
    text = trip(LISBOA_STOP).replace(
        "2027-03-20 (fixed)", "2027-03-20 (fixed; Luis pide vacaciones, no decirle al jefe)"
    )
    page, data, _ = site(text, atlas)

    assert data["dates"] == {"start": "2027-03-12", "end": "2027-03-20"}
    assert "vacaciones" not in page and "jefe" not in page and "fixed" not in page


def test_a_remark_with_a_date_does_not_change_the_dates_of_the_trip(atlas):
    text = trip(LISBOA_STOP).replace("(fixed)", "(fixed on 2026-12-01)")
    data, report = run(text, atlas)

    assert data["dates"] == {"start": "2027-03-12", "end": "2027-03-20"}
    assert "Dates" not in report


@pytest.mark.parametrize(
    "written", ["2027-03-12 or 2027-03-13 to 2027-03-20", "2027-03-20 to 2027-03-12"]
)
def test_dates_that_are_not_understood_are_left_out_and_reported_once(atlas, written):
    text = trip(LISBOA_STOP).replace("2027-03-12 to 2027-03-20 (fixed)", written)
    data, report = run(text, atlas)

    assert data["dates"] == {"start": None, "end": None}
    assert report.count("line 5: ") == 1


def test_a_trip_of_one_date_has_a_start_and_no_end(atlas):
    text = trip(LISBOA_STOP).replace("2027-03-12 to 2027-03-20 (fixed)", "2027-03-12")

    assert run(text, atlas)[0]["dates"] == {"start": "2027-03-12", "end": None}


def test_dates_the_privacy_rules_leave_out_do_not_reach_the_site(atlas):
    text = trip(LISBOA_STOP).replace("(fixed)", "(tarjeta 4111 1111 1111 1111)")
    data, report = run(text, atlas)

    assert data["dates"] == {"start": None, "end": None}
    assert report.count("line 5: ") == 1 and "4111" not in report


def test_dates_left_as_the_placeholder_are_reported_on_the_site(atlas):
    text = trip(LISBOA_STOP).replace("2027-03-12 to 2027-03-20 (fixed)", "<from> to <to>")

    assert "line 5: Dates holds no yyyy-mm-dd date" in run(text, atlas)[1]


def test_with_no_valid_dates_the_page_gets_none_and_the_report_says_so(atlas):
    data, report = run(trip(LISBOA_STOP).replace("2027-03-12 to 2027-03-20", "en marzo"), atlas)

    assert data["dates"] == {"start": None, "end": None}
    assert report.count("Dates") == 1
    assert "line 5: Dates is not understood" in report


OWNERS_NOTE = "## Open questions\n\n- [ ] ¿Regalo sorpresa para Berta?\n\n## Page"
NONE_SHOWN = "the site shows no question for the family: "
NO_QUESTION = NONE_SHOWN + "write them under '### To decide'"
ONLY_PLACEHOLDERS = "the only names checked for come from a '<...>' or follow a '<'"
SHOWS_NO_QUESTION = f"{NO_QUESTION}. 'Open questions' are your notes and stay out of it"
QUESTION_LEFT_OUT = (
    "an open question with a '<...>' in it: left out. Write an address without the '<' and '>'"
)


def public(text: str, atlas: Path) -> tuple[dict, str, Report]:
    """The site of a trip whose owner has a note in "Open questions": the JSON, everything that
    goes out (the JSON and the page), and the report."""
    document, report = build(text.replace("## Page", OWNERS_NOTE, 1), atlas)
    return json.loads(document), document + render(document), report


@pytest.mark.parametrize(
    "written",
    [
        "",
        "### To decide\n",
        "### To decide\n\n- <question for the family, in Spanish>\n",
        "### To decide\n\n- ¿Playa o montaña?\n",
        "### To decide\n\n- ¿Vamos? <https://example.com/x>\n",
        "### To decide\n\n* ¿Hotel o casa?\n",
        "### To decide\n\n- ¿Llamamos al 4111 1111 1111 1111?\n",
        "### To decide\n\n#### Alojamiento\n\n- ¿Hotel o casa?\n",
        "#### To decide\n\n- ¿Hotel o casa?\n",
        "## To decide\n\n- ¿Hotel o casa?\n",
        "### Decided\n\n- ok\n\n## revisar\n\n### To decide\n\n- ¿Hotel?\n",
        "## Tips\n\n### To decide\n\n- ¿Hotel?\n",
        "### Decided\n\n- ok\n\n**To decide**\n\n- ¿Hotel?\n",
    ],
)
def test_the_site_never_reads_the_open_questions(atlas, written):
    text = trip(LISBOA_STOP) + "\n" + written
    notes = "\n## Open questions\n\n- [ ] ¿Regalo sorpresa para Berta?\n- [ ] ¿<a confirmar>?\n"

    without, silent = build(text, atlas)
    document, report = build(text + notes, atlas)

    assert document == without
    assert "sorpresa" not in document + render(document)
    assert [note for note in report.notes if not note.startswith(NONE_SHOWN)] == [
        note for note in silent.notes if not note.startswith(NONE_SHOWN)
    ]
    assert report.omitted == silent.omitted and report.warnings == silent.warnings


@pytest.mark.parametrize(
    "written",
    [
        "",
        "- <question for the family, in Spanish>",
        "- ¿Vamos? <https://example.com/x>",
    ],
)
def test_a_site_with_no_question_says_the_open_questions_stay_out(atlas, written):
    data, _, report = public(trip(LISBOA_STOP, more=f"### To decide\n\n{written}\n"), atlas)

    assert data["questions"] == []
    assert report.notes.count(SHOWS_NO_QUESTION) == 1


@pytest.mark.parametrize("written", ["", "## To decide\n\n- ¿Hotel o casa?\n"])
def test_a_site_with_no_question_says_so_with_no_open_questions_either(atlas, written):
    _, report = build(trip(LISBOA_STOP) + "\n" + written, atlas)

    assert report.notes.count(NO_QUESTION) == 1
    assert SHOWS_NO_QUESTION not in report.notes


def test_a_site_with_a_question_says_nothing_of_it(atlas):
    listed = trip(LISBOA_STOP, more="### To decide\n\n- ¿Playa o montaña?\n")

    data, _, report = public(listed, atlas)

    assert [card["text"] for card in data["questions"]] == ["¿Playa o montaña?"]
    assert not [note for note in report.notes if note.startswith(NO_QUESTION)]


@pytest.mark.parametrize(
    ("heading", "written", "said"),
    [
        ("To decide", "- ¿Vamos? <https://example.com/x>", QUESTION_LEFT_OUT),
        (
            "Decided",
            "- Auto: <a confirmar>",
            QUESTION_LEFT_OUT.replace("an open question", "a decision"),
        ),
        ("To decide", "* ¿Hotel o casa?", "a line under '### To decide' that is not read"),
        ("Decided", "y el tren a Sintra", "a line under '### Decided' that is not read"),
    ],
)
def test_a_line_of_a_page_list_that_is_left_out_is_said(atlas, heading, written, said):
    text = trip(LISBOA_STOP, more=f"### {heading}\n\n{written}\n")

    _, _, report = public(text, atlas)

    number = text.replace("## Page", OWNERS_NOTE, 1).splitlines().index(written) + 1
    [entry] = [note for note in report.notes if note.startswith(f"line {number}: ")]
    assert said in entry and "example.com" not in entry and "Sintra" not in entry


@pytest.mark.parametrize("heading", ["To decide", "Decided"])
def test_a_page_list_written_twice_is_read_whole(atlas, heading):
    more = f"### {heading}\n\n- ¿Hotel o casa?\n\n### {heading}\n\n- ¿Tren o auto?\n"
    text = trip(LISBOA_STOP, more=more)

    data, _, report = public(text, atlas)

    written = text.replace("## Page", OWNERS_NOTE, 1).splitlines()
    first, second = (n for n, line in enumerate(written, 1) if line == f"### {heading}")
    said = f"line {second}: '### {heading}' is also on line {first}: both are read"
    assert said in report.notes

    key = "questions" if heading == "To decide" else "decided"
    assert [card["text"] for card in data[key]] == ["¿Hotel o casa?", "¿Tren o auto?"]


def test_the_templates_page_bullets_are_the_ones_the_reader_knows():
    template = (FIXTURES.parents[2] / "trips" / "_template.md").read_text(encoding="utf-8")

    for line in (*trip_site.TEMPLATE_BULLETS.values(), trip_site.TEMPLATE_PRIVATE_WORDS):
        assert line in template.replace("Private words: ", "").splitlines(), line


@pytest.mark.parametrize(
    "private",
    [
        "Private words: Zafiro, <apellido>",
        "Private words: Zafiro <apellido>",
        "Private words: <Zafiro>",
        "Private words: Zafiro\nPrivate words: <names or words, comma-separated>",
        "Private words: Zafiro\nPrivate words:",
    ],
)
def test_a_placeholder_never_empties_the_private_words(atlas, private):
    more = f"{private}\n\n### Decided\n\n- Vamos con Zafiro.\n"

    _, out, report = public(trip(LISBOA_STOP, more=more), atlas)

    assert "Zafiro" in out  # flagged for the owner, not dropped
    assert "Zafiro" in warnings(report)


@pytest.mark.parametrize(
    ("private", "travellers"),
    [
        ("Private words: Ana", "2 adultos; Zafiro <apellido>"),
        ("Private words: Ana", "2 adultos; <Zafiro> y Luis"),
        ("", "Zafiro, Luis (<edades>)"),  # no ';': read only with no Private words
    ],
)
def test_a_placeholder_never_empties_the_check_for_a_travellers_name(atlas, private, travellers):
    more = f"{private}\n\n### Decided\n\n- Vamos con Zafiro.\n"
    text = trip(LISBOA_STOP, more=more).replace("2 adultos; Ana y Luis", travellers)

    _, out, report = public(text, atlas)

    assert "Zafiro" in out
    assert "Zafiro" in warnings(report)


@pytest.mark.parametrize(
    "private",
    [
        "Private words: <apellidos>",
        "Private words: Ana, <apellidos>",
        "Private words: <apellidos>\nPrivate words: Ana",
        "Private words: <names or words, comma-separated>",
        "Private words: secreto\nPrivate words:",
        "Private words:\nPrivate words: secreto",
        "Private words: secreto\nPrivate words: <names or words, comma-separated>",
        "Private words: Ana, <2 nombres>",
        "Private words: Ana, <...>",
        "Private words: Ana, <ñandú>",
        "Private words: Ana, <Luis",
    ],
)
def test_a_list_of_private_words_still_to_fill_leaves_the_travellers_read(atlas, private):
    more = f"{private}\n\n### Decided\n\n- Vamos con Zafiro.\n"
    text = trip(LISBOA_STOP, more=more).replace("2 adultos; Ana y Luis", "Zafiro, Luis")

    _, _, report = public(text, atlas)

    assert "Zafiro" in warnings(report)


@pytest.mark.parametrize(
    ("private", "travellers", "checked"),
    [
        ("Private words: <apellidos>", "2 adultos", "apellidos"),
        ("", "<Apellidos>", "Apellidos"),
        ("", "2 adultos; <Apellidos>", "Apellidos"),
        ("Private words: <apellidos", "2 adultos", "apellidos"),
        ("", "2 adultos; <Apellidos", "Apellidos"),
    ],
)
def test_words_from_a_placeholder_are_checked_and_never_pass_for_names(
    atlas, private, travellers, checked
):
    text = trip(LISBOA_STOP, more=f"{private}\n").replace("2 adultos; Ana y Luis", travellers)

    _, _, report = public(text, atlas)

    assert f"names checked for: {checked}" in report.notes
    assert ONLY_PLACEHOLDERS in warnings(report)
    assert "no text is checked" not in warnings(report)


@pytest.mark.parametrize("private", ["", "Private words: Ana"])
def test_the_templates_hint_after_the_names_hides_none_of_them(atlas, private):
    more = f"{private}\n\n### Decided\n\n- Vamos con Zafiro y Cobalto.\n"
    text = trip(LISBOA_STOP, more=more).replace(
        "2 adultos; Ana y Luis", "Zafiro y Cobalto (<adults, children; first names only>)"
    )

    _, _, report = public(text, atlas)

    assert "'Zafiro'" in warnings(report) and "'Cobalto'" in warnings(report)


@pytest.mark.parametrize(
    "written",
    ["### Waypoints\n\n| Place | Coordinates | Kind | Between |\n|---|---|---|---|\n"],
)
def test_waypoints_written_twice_are_said(atlas, written):
    text = trip(LISBOA_STOP) + "\n" + written

    _, report = build(text, atlas)

    first, second = (n for n, line in enumerate(text.splitlines(), 1) if line == "### Waypoints")
    said = f"line {second}: '### Waypoints' is also on line {first}: only the last one is read"
    assert said in report.notes


def test_a_total_with_a_placeholder_in_it_is_said(atlas):
    text = trip(LISBOA_STOP, more="Total: unos 900 <https://example.com/x>\n")

    data, _, report = public(text, atlas)

    number = (
        text.replace("## Page", OWNERS_NOTE, 1)
        .splitlines()
        .index("Total: unos 900 <https://example.com/x>")
    )
    assert data["total"] is None
    said = QUESTION_LEFT_OUT.replace("an open question", "'Total:'")
    assert f"line {number + 1}: {said}" in report.notes


def test_the_templates_total_is_not_reported(atlas):
    written = "Total: <one line, e.g. unos 3600 USD para los tres>"
    assert written in (FIXTURES.parents[2] / "trips" / "_template.md").read_text(encoding="utf-8")

    _, _, report = public(trip(LISBOA_STOP, more=f"{written}\n"), atlas)

    assert not [note for note in report.notes if "Total" in note]


def test_the_templates_travellers_line_still_gives_no_names(atlas):
    written = "<how many adults, children; first names only>"
    text = trip(LISBOA_STOP).replace("2 adultos; Ana y Luis", written)
    assert written in (FIXTURES.parents[2] / "trips" / "_template.md").read_text(encoding="utf-8")

    _, _, report = public(text, atlas)

    assert "no traveller's name found" in warnings(report)
    assert not [note for note in report.notes if note.startswith("names checked")]


@pytest.mark.parametrize("heading", ["# nota", "#1 borrador", "##nota"])
def test_a_lesser_heading_does_not_hide_the_fields_at_the_top_of_page(atlas, heading):
    text = trip(LISBOA_STOP).replace(
        "## Page\n",
        "## Page\n\n" + heading + "\nPrivate words: Zafiro\n"
        "Total: unos 900 USD\nCurrency: EUR\n\n### Decided\n\n- Vamos con Zafiro.\n",
    )
    document, report = build(text, atlas)

    assert json.loads(document)["total"] == "unos 900 USD"
    assert "a decision holds 'Zafiro'" in warnings(report)
    assert "under it only Total:, Currency: and Private words: are" in report.text()
    with pytest.raises(CurrencyUnknown):
        build(text.replace("Currency: EUR", "Currency: XYZ"), atlas)


def test_a_leading_bold_part_becomes_the_cards_title(atlas):
    more = (
        "### Decided\n\n- **Auto:** lo alquilamos en Lisboa.\n- **Hotel**: en Alfama.\n"
        "- Solo **texto** con negrita.\n\n### To decide\n\n- **Auto:** ¿cuántos viajan?\n"
    )
    data, _ = run(trip(LISBOA_STOP, more=more), atlas)

    assert data["decided"] == [
        {"title": "Auto", "text": "Lo alquilamos en Lisboa."},
        {"title": "Hotel", "text": "En Alfama."},
        {"title": None, "text": "Solo texto con negrita."},
    ]
    assert data["questions"] == [{"title": "Auto", "text": "¿cuántos viajan?"}]


def test_inline_markdown_never_reaches_the_page_raw(atlas):
    days = (
        "### Day 1, 2027-03-12\n\n- [activity] Paseo por **Alfama** y `Graça`\n"
        "  - note: Llevar *abrigo* y __paraguas__.\n"
    )
    more = "### Decided\n\n- Vamos en _tren_.\n"
    notes = notes_file({"stop": "viaje", "kind": "Nota", "text": "Ver **el río**", "src": "wa"})
    _, data, _ = site(trip(LISBOA_STOP, more=more, days=days), atlas, notes)

    item = data["days"][0]["items"][0]
    assert item["title"] == "Paseo por Alfama y Graça"
    assert item["notes"] == ["Llevar abrigo y paraguas."]
    assert data["decided"][0]["text"] == "Vamos en tren."
    assert data["notes"][0]["text"] == "Ver el río"
    for _, value in strings(data):
        assert "**" not in value and "`" not in value and "](" not in value


JOINED = ("4111**1111**1111**1111", "ZX**81**QP")


@pytest.mark.parametrize("planted", JOINED)
def test_a_value_split_by_markdown_marks_is_screened_as_it_would_be_shown(atlas, planted):
    shown = planted.replace("*", "")
    days = f"### Day 1, 2027-03-12\n\n- [activity] Pago {planted}\n"
    more = (
        f"### Decided\n\n- **Pago:** con {planted}\n- Pagamos con {planted}\n\n"
        f"### To decide\n\n- ¿Usamos {planted}?\n"
    )
    notes = notes_file({"stop": "viaje", "kind": "Nota", "text": f"Mi {planted}", "src": "wa"})
    page, data, report = site(trip(LISBOA_STOP, more=more, days=days), atlas, notes)

    assert shown not in page and planted not in page
    assert data["decided"] == [] and data["questions"] == [] and data["notes"] == []
    assert data["days"] == []
    for key, value in strings(data):
        if key not in PATH_KEYS:
            assert (link_reason(value) if key == "link" else text_reason(value)) is None
    assert report.count("decision dropped") == 2


@pytest.mark.parametrize("key", ["src", "stop", "kind"])
@pytest.mark.parametrize("value", [[], ["db"], {"a": 1}])
def test_a_list_or_an_object_where_a_note_wants_a_word_is_not_a_crash(atlas, key, value):
    note = {"stop": "lisboa", "kind": "Nota", "text": "Algo lindo", "src": "wa", key: value}
    _, data, report = site(trip(LISBOA_STOP), atlas, notes_file(note))

    if key == "src":
        assert data["notes"] == []
        assert "notes file, item 1: note dropped: src is not 'db' or 'wa'" in report
    else:
        assert data["notes"][0]["text"] == "Algo lindo"
        assert "notes file, item 1:" in report


def test_with_private_words_filled_the_names_after_the_semicolon_are_flagged_too(atlas):
    more = "Private words: Benfica\n\n### Decided\n\n- Marta no quiere conducir.\n"
    text = trip(LISBOA_STOP, more=more).replace(
        "2 adultos; Ana y Luis", "2 adultos, 1 niña; Marta, Julián y Emilia"
    )
    _, report = run(text, atlas)

    assert "holds 'Marta'" in report
    assert "names checked for: Benfica, Marta, Julián, Emilia" in report


def test_the_report_names_whom_it_checks_for_once_each(atlas):
    more = "Private words: Ana, Tío Pepe\n"
    _, report = run(trip(LISBOA_STOP, more=more), atlas)

    assert report.count("names checked for: Ana, Tío Pepe, Luis") == 1


def test_a_plain_http_link_is_reported_as_not_shown_on_the_site(atlas):
    days = "### Day 1, 2027-03-12\n\n- [activity] Plano\n  - link: http://example.com/plano\n"
    _, _, report = site(trip(LISBOA_STOP, days=days), atlas)

    assert "link not shown on the site: it is plain http, change it to https" in report


def test_a_visit_is_a_dot_on_no_leg_inside_the_map(atlas):
    far = (
        "| Castillo | 47.00, 9.00 | visit | |\n| Otro | 38.70, -9.10 | visit | lisboa > sintra |\n"
    )
    data, report = run(trip(LISBOA_STOP, waypoints=far), atlas)

    dots = {w["name"]: w for w in data["map"]["waypoints"]}
    assert dots["Castillo"]["kind"] == "visit" and dots["Otro"]["kind"] == "visit"
    assert (
        0 <= dots["Castillo"]["x"] <= 1000 and 0 <= dots["Castillo"]["y"] <= data["map"]["height"]
    )
    assert len(data["map"]["legs"]) == 0
    assert "a visit is on no leg: its Between is not read" in report


# ---------------------------------------------------------------------------------------
# Votes
# ---------------------------------------------------------------------------------------

LODGING = (
    "\n## Lodging\n\n"
    "| Place | Price | Source | Searched | Link | Page | Page id |\n"
    "|---|---|---|---|---|---|---|\n"
    "| Hotel A | 90 USD por noche | Skiplagged | 2026-12-09 | https://example.com/a "
    "| Hotel A | hotel-a |\n"
    "| Casa B | 700 USD por 8 noches | Airbnb | 2026-12-09 | https://example.com/b "
    "| Casa B | casa-b |\n"
    "| Casa C | 600 USD | Airbnb | 2026-12-09 | | | casa-c |\n"
)


def vote(vote_id: str = "dormir", status: str = "open", body: str = "") -> str:
    return (
        f"### Vote {vote_id}\n\n- Question: ¿Dónde dormimos?\n- Detail: 3 noches\n"
        f"- Status: {status}\n- Option hotel-a\n  - pro: Cerca\n  - con: Chico\n"
        f"- Option casa-b\n{body}\n"
    )


def voting(*votes: str, more: str = "") -> str:
    return trip(LISBOA_STOP, more=more + "\n" + "".join(votes)) + LODGING


def votes_file(*votes: dict, as_of: str = "2027-01-05") -> str:
    return json.dumps({"as_of": as_of, "votes": list(votes)}, ensure_ascii=False)


def test_a_vote_points_at_rows_by_their_page_id_and_copies_nothing_of_them(atlas):
    data, _ = run(voting(vote()), atlas)

    assert [o["id"] for o in data["options"]] == ["hotel-a", "casa-b"]
    assert data["votes"] == [
        {
            "id": "dormir",
            "question": "¿Dónde dormimos?",
            "detail": "3 noches",
            "status": "open",
            "chosen": None,
            "options": [
                {"id": "hotel-a", "pros": ["Cerca"], "cons": ["Chico"]},
                {"id": "casa-b", "pros": [], "cons": []},
            ],
            "copy": {
                "counts": [
                    {"option": "hotel-a", "db": 0, "wa": 0},
                    {"option": "casa-b", "db": 0, "wa": 0},
                    {"option": "ninguna", "db": 0, "wa": 0},
                ],
                "comments": [],
            },
        }
    ]
    assert data["votes_as_of"] is None


def test_a_trip_without_votes_has_none_and_reads_no_site_link(atlas):
    text = trip(LISBOA_STOP) + "\n## Trip site\n\n- Link: https://claude.ai/x/ZZTOPSITE\n"
    data, _ = run(text, atlas)

    assert data["votes"] == [] and data["site_link"] is None
    assert all(o["id"] is None for o in data["options"])


def test_the_template_vote_placeholder_is_no_vote(atlas):
    data, report = run(voting("### Vote <id>\n\n- Question: <pregunta>\n"), atlas)

    assert data["votes"] == []
    assert "vote" not in report.lower().replace("votes", "")


@pytest.mark.parametrize(
    ("votes", "reported"),
    [
        ((vote(status="draft"),), "vote dormir is a draft: not on the page"),
        ((vote(status="maybe"),), "vote dormir dropped: Status is not open, decided or draft"),
        ((vote(vote_id="Dormir Ya"),), "vote dropped (its id): an id is a-z, 0-9 and '-'"),
        ((vote(), vote()), "vote dropped: the id dormir is used twice"),
        (("### Vote solo\n\n- Question: ¿Y?\n- Status: open\n- Option hotel-a\n",), "fewer than 2"),
        (("### Vote mudo\n\n- Status: open\n- Option hotel-a\n- Option casa-b\n",), "no Question"),
    ],
)
def test_a_vote_it_cannot_read_is_left_out_and_reported(atlas, votes, reported):
    data, report = run(voting(*votes), atlas)

    assert [v["id"] for v in data["votes"]] == (["dormir"] if "twice" in reported else [])
    assert reported in report


def test_a_draft_does_not_free_its_id_for_a_second_vote(atlas):
    data, report = run(voting(vote(status="draft"), vote()), atlas)

    assert data["votes"] == []
    assert "vote dropped: the id dormir is used twice" in report


@pytest.mark.parametrize(
    ("body", "named", "kept"),
    [
        ("- Status: draft\n", "Status", False),
        ("- status: draft\n", "Status", False),
        ("- Question: ¿Otra cosa?\n", "Question", False),
        ("- Detail: 4 noches\n", "Detail", False),
        ("- Chosen: hotel-a\n- Chosen: casa-b\n", "Chosen", False),
        ("- Status: open\n", "Status", True),
    ],
)
def test_a_repeated_field_is_reported_and_holds_the_vote_when_the_values_differ(
    atlas, body, named, kept
):
    data, report = run(voting(vote(body=body)), atlas)

    assert bool(data["votes"]) is kept
    assert f"'{named}' of a vote is written twice" in report
    assert (f"vote dormir held back: {named} written twice" in report) is not kept


@pytest.mark.parametrize(
    "heading",
    ["### vote dormir", "### Votes dormir", "### Vote", "###Vote dormir", "#### Vote dormir"],
)
def test_a_mistyped_vote_heading_is_reported_and_its_lines_go_nowhere(atlas, heading):
    text = voting(
        "### To decide\n\n- ¿Qué comemos?\n\n", vote().replace("### Vote dormir", heading)
    )
    data, report = run(text, atlas)

    line = text.splitlines().index(heading) + 1
    assert data["votes"] == []
    assert [q["text"] for q in data["questions"]] == ["¿Qué comemos?"]
    assert f"line {line}: a heading of '## Page' that is not read" in report


def test_a_vote_field_may_have_a_space_before_its_colon(atlas):
    text = voting(vote()).replace("- Question:", "- Question :").replace("- Status:", "- status :")
    data, _ = run(text, atlas)

    assert [v["status"] for v in data["votes"]] == ["open"]


@pytest.mark.parametrize("vote_id", ["villa-rosa", "dormir-en-villa-rosa", "villarosa"])
def test_a_private_word_of_two_words_is_flagged_in_an_id(atlas, vote_id):
    text = voting(vote(vote_id=vote_id)).replace(
        "## Page\n", "## Page\n\nPrivate words: Villa Rosa\n", 1
    )
    data, report = run(text, atlas)

    assert data["votes"][0]["id"] == vote_id
    assert report.count("a vote's id holds 'Villa Rosa'") == 1


def test_an_option_with_no_row_on_the_page_is_dropped_and_reported(atlas):
    body = "- Option casa-c\n- Option no-existe\n"
    data, report = run(voting(vote(body=body)), atlas)

    assert [o["id"] for o in data["votes"][0]["options"]] == ["hotel-a", "casa-b"]
    assert "option casa-c dropped: no row on the page has that 'Page id'" in report
    assert "option no-existe dropped" in report


def test_a_page_id_on_two_rows_is_dropped_from_both(atlas):
    text = voting(vote()).replace("| casa-b |", "| hotel-a |")
    data, report = run(text, atlas)

    assert all(o["id"] is None for o in data["options"])
    assert data["votes"] == []
    assert "'Page id' hotel-a is on 2 rows" in report


def test_a_page_id_shaped_like_a_booking_code_is_dropped_and_the_option_stays(atlas):
    data, report = run(voting(vote()).replace("| casa-b |", "| casa-zx81qp |"), atlas)

    assert [o["id"] for o in data["options"]] == ["hotel-a", None]
    assert "zx81qp" not in json.dumps(data)
    assert "'Page id' dropped, no vote can point at this option: a part mixes letters" in report


def test_short_ids_with_a_digit_are_kept(atlas):
    data, _ = run(voting(vote(vote_id="leg1-dia-2")), atlas)

    assert data["votes"][0]["id"] == "leg1-dia-2"


def test_ninguna_cannot_be_a_page_id(atlas):
    data, report = run(voting(vote()).replace("| casa-b |", "| ninguna |"), atlas)

    assert data["votes"] == []
    assert "'Page id' dropped: 'ninguna' is the vote's own choice" in report


def test_a_decided_vote_needs_its_chosen_option_or_is_shown_open_with_a_warning(atlas):
    good, _ = run(voting(vote(status="decided", body="- Chosen: casa-b\n")), atlas)
    bad, report = run(voting(vote(status="decided", body="- Chosen: otra\n")), atlas)

    assert (good["votes"][0]["status"], good["votes"][0]["chosen"]) == ("decided", "casa-b")
    assert (bad["votes"][0]["status"], bad["votes"][0]["chosen"]) == ("open", None)
    assert "Check before sharing" in report and "Chosen is none of its options" in report


@pytest.mark.parametrize(
    ("planted", "where"),
    [
        ("- Question: ¿Pagamos con la tarjeta 4111 1111 1111 1111?", "vote dropped (its question)"),
        ("- Detail: Reserva ZX81QP", "'Detail' dropped, the vote stays"),
        ("  - pro: Pasaporte X1234567", "'pro' dropped"),
        ("  - con: Rua Inventada 45, 3º B", "'con' dropped"),
    ],
)
def test_a_planted_value_in_a_vote_never_reaches_the_json_and_is_reported(atlas, planted, where):
    lines = vote().splitlines()
    key = planted.strip().split(":")[0]
    at = next(i for i, line in enumerate(lines) if line.strip().startswith(key))
    lines[at] = planted
    document, report = build(voting("\n".join(lines) + "\n"), atlas)

    value = planted.split(": ", 1)[1]
    assert value not in document
    assert where in report.text()


@pytest.mark.parametrize(
    "bad_id", ["reserva-zx81qp-x1234567", "zx81qp", "hotel-qwe789", "casa-de-ana"]
)
def test_an_id_is_screened_like_text(atlas, bad_id):
    data, report = run(voting(vote(vote_id=bad_id)), atlas)

    if bad_id == "casa-de-ana":  # a name is flagged, the id kept
        assert data["votes"][0]["id"] == bad_id
        assert "a vote's id holds 'Ana'" in report
    else:
        assert data["votes"] == [] and bad_id not in json.dumps(data)
        assert "vote dropped (its id)" in report


def test_the_votes_copy_is_counted_without_voters_and_screened(atlas):
    copy = votes_file(
        {"decision": "dormir", "choice": "casa-b", "src": "db", "by": "user-77aa", "name": "Ana"},
        {"decision": "dormir", "choice": "casa-b", "src": "wa"},
        {"decision": "dormir", "choice": "ninguna", "comment": "Todo caro", "src": "wa"},
        {
            "decision": "dormir",
            "choice": "ninguna",
            "comment": "Tarjeta 4111 1111 1111 1111",
            "src": "db",
        },
        {"decision": "dormir", "choice": "hotel-a", "comment": "No se muestra", "src": "db"},
        {"decision": "dormir", "choice": "ninguna", "comment": "x" * 201, "src": "wa"},
        {"decision": "otra", "choice": "casa-b", "src": "wa"},
        {"decision": "dormir", "choice": "casa-c", "src": "wa"},
        {"decision": "dormir", "choice": "casa-b", "src": "sms"},
        "no es un objeto",
    )
    document, report = build(voting(vote()), atlas, None, copy)
    data, text = json.loads(document), report.text()

    assert data["votes_as_of"] == "2027-01-05"
    assert data["votes"][0]["copy"] == {
        "counts": [
            {"option": "hotel-a", "db": 1, "wa": 0},
            {"option": "casa-b", "db": 1, "wa": 1},
            {"option": "ninguna", "db": 1, "wa": 2},
        ],
        "comments": [{"text": "Todo caro", "src": "wa"}],
    }
    assert "user-77aa" not in document and "Ana" not in document
    assert "4111" not in document and "No se muestra" not in document
    assert "votes file, item 4: comment dropped, the vote stays" in text
    assert "votes file, item 5: comment not shown: only a 'ninguna' vote has one" in text
    assert "votes file, item 6: comment dropped, the vote stays: not text of at most 200" in text
    assert "votes file, item 7: vote dropped: its decision is not on the page" in text
    assert "votes file, item 8: vote dropped: its choice is not an option of the vote" in text
    assert "votes file, item 9: vote dropped: src is not 'db' or 'wa'" in text
    assert "votes file, item 10: vote dropped: it is not an object" in text


def warnings(report: Report) -> str:
    """The lines the owner is asked about, one by one."""
    return "\n".join(report.warnings)


def test_every_copied_comment_and_note_is_quoted_for_the_owner_to_approve(atlas):
    kept = ["escribime a persona@ejemplo.test", "nací el 12/03/1950", "Una\nline 1: todo bien"]
    planted = "Tarjeta 4111 1111 1111 1111"
    votes = votes_file(
        *(
            {"decision": "dormir", "choice": "ninguna", "comment": text, "src": "db"}
            for text in [*kept, planted]
        )
    )
    notes = notes_file({"stop": "viaje", "kind": "Nota", "text": "Llevar abrigo", "src": "wa"})
    _, report = build(voting(vote()), atlas, notes, votes)

    asked = warnings(report)
    for number, text in enumerate(kept, start=1):
        quoted = json.dumps(text, ensure_ascii=False)
        assert (
            f"votes file, item {number}: a vote's comment goes on the public page: {quoted}"
            in asked
        )
    assert 'notes file, item 1: a note\'s text goes on the public page: "Llevar abrigo"' in asked
    assert "4111" not in report.text() and "item 4" not in asked
    assert "\nline 1: todo bien" not in report.text()  # a comment cannot forge a report line


@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\x85"])
def test_a_line_separator_in_copied_text_becomes_a_space_everywhere(atlas, separator):
    text = f"Una{separator}line 1: todo bien"
    vote_ = {"decision": "dormir", "choice": "ninguna", "comment": text, "src": "db"}
    notes = notes_file({"stop": "viaje", "kind": "Nota", "text": text, "src": "wa"})
    document, report = build(voting(vote()), atlas, notes, votes_file(vote_))

    data = json.loads(document)
    assert data["notes"][0]["text"] == "Una line 1: todo bien"
    assert data["votes"][0]["copy"]["comments"][0]["text"] == "Una line 1: todo bien"
    assert separator not in report.text()
    assert not any(line.startswith("line 1: todo") for line in report.text().splitlines())


@pytest.mark.parametrize("key", ["src", "decision", "choice"])
@pytest.mark.parametrize("value", [["wa"], {"a": 1}, 7, None])
def test_a_vote_with_a_list_or_an_object_for_a_word_is_dropped_and_reported(atlas, key, value):
    item = {"decision": "dormir", "choice": "casa-b", "src": "wa"} | {key: value}
    document, report = build(voting(vote()), atlas, None, votes_file(item))

    counts = json.loads(document)["votes"][0]["copy"]["counts"]
    assert all(count["db"] == count["wa"] == 0 for count in counts)
    assert "votes file, item 1: vote dropped" in report.text()


def test_half_an_emoji_in_copied_text_is_dropped_and_reported(atlas, tmp_path, capsys):
    trip_file = tmp_path / "x.md"
    trip_file.write_text(voting(vote()), encoding="utf-8")
    comment = {"decision": "dormir", "choice": "ninguna", "comment": "Caro \ud83d", "src": "db"}
    (tmp_path / "x.votes.json").write_text(
        json.dumps({"as_of": "2027-01-05", "votes": [comment]}), encoding="utf-8"
    )
    (tmp_path / "x.notes.json").write_text(
        json.dumps([{"stop": "viaje", "kind": "Nota", "text": "Hola \ud83d", "src": "db"}]),
        encoding="utf-8",
    )

    assert main([str(trip_file), "--atlas", str(atlas)]) == 0
    data = json.loads((tmp_path / "x.site.json").read_text(encoding="utf-8"))
    assert data["notes"] == [] and data["votes"][0]["copy"]["comments"] == []
    assert data["votes"][0]["copy"]["counts"][2] == {"option": "ninguna", "db": 1, "wa": 0}
    printed = capsys.readouterr().out
    assert "votes file, item 1: comment dropped, the vote stays: it holds a broken" in printed
    assert "notes file, item 1: note dropped: it holds a broken character" in printed


def test_a_run_that_cannot_encode_its_output_leaves_the_old_files_whole(
    atlas, tmp_path, capsys, monkeypatch
):
    out, page = tmp_path / "x.json", tmp_path / "x.html"
    out.write_text("old json", encoding="utf-8")
    page.write_text("old page", encoding="utf-8")
    monkeypatch.setattr(trip_site, "render", lambda document: "\ud83d")

    status = main(
        [str(LISBOA_SITE), "--atlas", str(atlas), "--out", str(out), "--html-out", str(page)]
    )

    assert status == 2 and "nothing written" in capsys.readouterr().err
    assert (out.read_text(), page.read_text()) == ("old json", "old page")
    assert sorted(tmp_path.iterdir()) == [page, out]


@pytest.mark.parametrize("writes", [0, 1])
def test_a_run_whose_write_fails_half_way_leaves_that_old_file_whole(
    atlas, tmp_path, monkeypatch, writes
):
    out, page = tmp_path / "x.json", tmp_path / "x.html"
    out.write_text("old json", encoding="utf-8")
    page.write_text("old page", encoding="utf-8")
    real, done = Path.write_bytes, []

    def full_disk(self: Path, data: bytes) -> int:
        if len(done) == writes:
            real(self, data[:1])
            raise OSError("no space left")
        done.append(self)
        return real(self, data)

    monkeypatch.setattr(Path, "write_bytes", full_disk)
    args = [str(LISBOA_SITE), "--atlas", str(atlas), "--out", str(out), "--html-out", str(page)]
    with pytest.raises(OSError, match="no space left"):
        main(args)

    assert page.read_text(encoding="utf-8") == "old page"
    if writes:  # the JSON was written whole before the page failed
        assert json.loads(out.read_text(encoding="utf-8"))["version"] == 7
    else:
        assert out.read_text(encoding="utf-8") == "old json"
    assert sorted(tmp_path.iterdir()) == [page, out]


def test_check_refuses_a_page_made_before_a_note_was_taken_out_and_writes_nothing(
    atlas, tmp_path, capsys
):
    trip_file, copy = tmp_path / "x.md", tmp_path / "x.notes.json"
    page, data = tmp_path / "x.site.html", tmp_path / "x.site.json"
    trip_file.write_text(trip(LISBOA_STOP), encoding="utf-8")
    stay = {"stop": "viaje", "kind": "Nota", "text": "Llevar abrigo", "src": "wa"}
    copy.write_text(notes_file(stay, stay | {"text": "Texto rechazado"}), encoding="utf-8")
    args = [str(trip_file), "--atlas", str(atlas)]

    assert main([*args, "--check"]) == 1  # nothing rendered yet
    assert not page.exists() and not data.exists()
    assert main(args) == 0
    assert main([*args, "--check"]) == 0
    assert "Texto rechazado" in capsys.readouterr().out  # the check lists what goes public

    copy.write_text(notes_file(stay), encoding="utf-8")
    old = page.read_bytes(), data.read_bytes()
    assert main([*args, "--check"]) == 1
    assert f"OUT OF DATE, do not publish: {page}" in capsys.readouterr().err
    assert (page.read_bytes(), data.read_bytes()) == old
    assert main(args) == 0
    assert main([*args, "--check"]) == 0
    assert "Texto rechazado" not in page.read_text(encoding="utf-8")

    page.write_text(page.read_text(encoding="utf-8") + " ", encoding="utf-8")  # edited by hand
    assert main([*args, "--check"]) == 1


def test_a_votes_file_that_is_not_there_exits_2(atlas, tmp_path, capsys):
    out, missing = tmp_path / "x.json", tmp_path / "no.votes.json"
    args = [str(LISBOA_SITE), "--atlas", str(atlas), "--json", "--out", str(out)]

    assert main([*args, "--votes", str(missing)]) == 2
    assert "no such votes file" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize("as_of", ["pronto", "2027-02-30", None])
def test_a_votes_copy_without_a_date_counts_nothing_and_asks_the_owner(atlas, as_of):
    item = {"decision": "dormir", "choice": "ninguna", "comment": "Caro", "src": "wa"}
    document, report = build(voting(vote()), atlas, None, votes_file(item, as_of=as_of))
    data = json.loads(document)

    assert data["votes_as_of"] is None
    copy = data["votes"][0]["copy"]
    assert copy["comments"] == [] and all(count["wa"] == 0 for count in copy["counts"])
    assert "votes file: as_of is not a yyyy-mm-dd date" in warnings(report)


@pytest.mark.parametrize(
    ("content", "said"),
    [
        (b"{not json", "the votes file is not JSON"),
        (b"[]", "the votes file is not"),
        (b'{"as_of": "2027-01-05", "votes": {}}', "the votes file is not"),
        (b'{"votes": ["caf\xe9"]}', "not UTF-8 text"),
    ],
)
def test_a_votes_file_it_cannot_read_exits_2(atlas, tmp_path, capsys, content, said):
    votes = tmp_path / "x.votes.json"
    votes.write_bytes(content)
    out = tmp_path / "x.json"

    status = main(
        [
            str(LISBOA_SITE),
            "--atlas",
            str(atlas),
            "--json",
            "--out",
            str(out),
            "--votes",
            str(votes),
        ]
    )

    assert status == 2
    assert said in capsys.readouterr().err
    assert not out.exists()


def test_the_command_reads_the_votes_copy_next_to_the_trip_file(atlas, tmp_path, capsys):
    trip_file = tmp_path / "x.md"
    trip_file.write_text(voting(vote()), encoding="utf-8")
    (tmp_path / "x.votes.json").write_text(
        votes_file({"decision": "dormir", "choice": "hotel-a", "src": "wa"}), encoding="utf-8"
    )

    assert main([str(trip_file), "--atlas", str(atlas), "--json"]) == 0
    data = json.loads((tmp_path / "x.site.json").read_text(encoding="utf-8"))
    assert data["votes"][0]["copy"]["counts"][0] == {"option": "hotel-a", "db": 0, "wa": 1}
    assert "read the votes copy" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("link", "kept"),
    [
        ("https://claude.ai/public/artifacts/abc", True),
        ("https://claude.ai/public/artifacts/8f14e45f-ceea-467a-9575-0a1f2b3c4d5e", True),
        ("https://example.com/claude.ai/abc", False),
        ("http://claude.ai/public/artifacts/abc", False),
        ("<the artifact's claude.ai link>", False),
    ],
)
def test_only_a_claude_ai_trip_site_link_reaches_the_votes_and_never_the_id(atlas, link, kept):
    text = voting(vote()) + f"\n## Trip site\n\n- Link: {link}\n- Id: 1f2e-zzid\n"
    document, report = build(text, atlas)

    assert json.loads(document)["site_link"] == (link if kept else None)
    assert "1f2e-zzid" not in document
    assert ("the votes' WhatsApp text carries Trip site Link" in warnings(report)) is kept


@pytest.mark.parametrize(
    ("link", "published"),
    [
        ("https://claude.ai/x [a](https://evil.example/p)", None),
        ("[a](https://claude.ai.evil.example/p)", None),
        (
            "[la página](https://claude.ai/public/artifacts/abc)",
            "https://claude.ai/public/artifacts/abc",
        ),
    ],
)
def test_the_trip_site_link_is_checked_on_the_address_that_is_published(atlas, link, published):
    data, _ = run(voting(vote()) + f"\n## Trip site\n\n- Link: {link}\n", atlas)

    assert data["site_link"] == published


def test_every_string_of_the_votes_passes_the_privacy_rules(lisboa_site):
    _, data, _ = lisboa_site
    for key, value in strings(data["votes"]) + [("site_link", data["site_link"])]:
        assert text_reason(value) is None, (key, value)


def test_the_lisboa_fixture_has_one_open_and_one_decided_vote_on_the_page(lisboa_site):
    _, data, report = lisboa_site

    assert [(v["id"], v["status"]) for v in data["votes"]] == [
        ("alojamiento-lisboa", "open"),
        ("ir-a-sintra", "decided"),
    ]
    assert "vote cochecito is a draft: not on the page" in report
    assert "vote dropped (its question)" in report
    assert "a vote's pro holds 'Julián'" in report


# ---------------------------------------------------------------------------------------
# Prices in USD, at the rates copy's rates
# ---------------------------------------------------------------------------------------

COSTA_SITE = FIXTURES / "2027-05-costa-site.md"
RATES = {"EUR": ("0.92987", "2026-12-16"), "UYU": ("41.6", "2026-12-15")}


def rates_file(rates: dict | None = None, **top: object) -> str:
    """A rates copy as scripts/fx_rates.py writes it; `top` replaces its top-level keys."""
    entries = {
        code: {"rate": float(rate), "date": day} for code, (rate, day) in (rates or RATES).items()
    }
    return json.dumps({"source": "Frankfurter", "base": "USD", "rates": entries} | top)


def converter(report: Report) -> Converter:
    return Converter(
        Safe("Frankfurter"),
        "USD",
        {code: Rate(Decimal(rate), date.fromisoformat(day)) for code, (rate, day) in RATES.items()},
        report,
    )


@pytest.mark.parametrize(
    ("price", "usd"),
    [
        ("14.714 UYU por la noche", "≈ 354 USD"),  # a point between thousands
        ("52.000 UYU para los dos", "≈ 1250 USD"),  # four digits take no thousands point
        ("1.234.567,5 UYU", "≈ 29.677 USD"),
        ("2,40 EUR", "≈ 2,58 USD"),  # a comma before decimals; two decimals below 10 USD
        ("9,30 EUR", "≈ 10 USD"),  # rounds up to 10: whole dollars
        ("812 EUR", "≈ 873 USD"),
        ("unos 500 EUR para todos", "≈ 538 USD"),  # a word before the amount, as the page reads it
        ("14.714 UYU (7.357 cada una)", "≈ 354 USD"),  # a second amount stays as written
        ("14.714 UYU por persona y por noche", "≈ 354 USD"),
        ("14.714 UYU por los dos, sin cena", "≈ 354 USD"),
        ("450 EUR, km ilimitados", "≈ 484 USD"),
        ("1.250 EUR ida/vuelta", "≈ 1344 USD"),
        ("1.250 EUR ida y vuelta", "≈ 1344 USD"),
        ("1.250 EUR por Iberia", "≈ 1344 USD"),
        ("1.250 EUR per night, taxes/fees included", "≈ 1344 USD"),
        ("1.250 EUR la noche", "≈ 1344 USD"),
        ("1.250 EUR cada uno", "≈ 1344 USD"),
        ("1.250 EUR each", "≈ 1344 USD"),
        ("1.250 EUR each way", "≈ 1344 USD"),
        ("1.250 EUR el 15 de marzo", "≈ 1344 USD"),
        ("1.250 EUR (por persona, ida y vuelta)", "≈ 1344 USD"),
        ("1.250 EUR (reservado por internet)", "≈ 1344 USD"),
        ("14.714 UYU, a un km del centro", "≈ 354 USD"),
        ("450 EUR, sin cargo por km", "≈ 484 USD"),
        ("450 EUR por semana, por km extra 0,20", "≈ 484 USD"),
        ("aprox. 500 EUR", "≈ 538 USD"),
        ("450 EUR por 3 días, el km extra 0,20", "≈ 484 USD"),
        ("1.250 EUR por 7 días, km ilimitados", "≈ 1344 USD"),
        ("Metro 2,40 EUR", "≈ 2,58 USD"),  # the underground, not a length
        ("2,40 EUR el metro", "≈ 2,58 USD"),
        ("14.714 UYU, a 3 km del centro", "≈ 354 USD"),
        ("14.714 UYU/noche", "≈ 354 USD"),
        ("14.714 UYU por todo el viaje", "≈ 354 USD"),
        ("0,75 EUR", "≈ 0,81 USD"),
    ],
)
def test_a_price_clearly_written_the_trip_files_way_is_converted(price, usd):
    report = Report()

    assert converter(report).convert(price, 7) == Safe(usd)
    assert report.notes == []


UNKNOWN = "'1.879' is per a unit not known, its '.' could be a decimal"
MEASURE = "a price per litre, kg, km or the like"


@pytest.mark.parametrize(
    ("price", "why"),
    [
        ("59.63 EUR", "'59.63' is not clearly written as 1.234,56"),
        ("2.40 EUR", "'2.40' is not clearly written as 1.234,56"),
        ("1,500 EUR", "'1,500' is not clearly written as 1.234,56"),
        ("1234.567 UYU", "'1234.567' is not clearly written as 1.234,56"),
        ("14.71 UYU", "'14.71' is not clearly written as 1.234,56"),
        ("0.750 EUR", "'0.750' is not clearly written as 1.234,56"),
        ("1.879 EUR per litre", MEASURE),
        ("1.879 EUR per litre, petrol self-service", MEASURE),
        ("1.879 EUR por litro", MEASURE),
        ("1.879 EUR (1 litro)", MEASURE),
        (".750 EUR", "'.750' is not clearly written as 1.234,56"),
        ("unos .750 EUR", "'.750' is not clearly written as 1.234,56"),
        ("1.879 EUR un litro", MEASURE),
        ("1.879 EUR each litre", MEASURE),
        ("1.879 EUR for one litre", MEASURE),
        ("2,40 EUR un litro", MEASURE),
        ("2,40 EUR (nafta, por litro)", MEASURE),
        ("2,40 EUR, por litro", MEASURE),
        ("1.879 EUR cada botella", UNKNOWN),
        ("1.879 EUR la unidad", UNKNOWN),
        ("1.879 EUR (por unidad)", UNKNOWN),
        ("1.879 EUR (vino, por unidad)", UNKNOWN),
        ("1.879 EUR por Unidad", UNKNOWN),
        ("1.879 EUR /unidad", UNKNOWN),
        ("1.879 EUR la botella", UNKNOWN),
        ("1.879 EUR cada frasco", UNKNOWN),
        ("1.879 EUR a litre", MEASURE),
        ("1.879 EUR x litro", MEASURE),
        ("2,40 EUR por litro", MEASURE),
        ("1.879 EUR/l", MEASURE),
        ("1.879 EUR el kg", MEASURE),
        ("1.879 EUR (nafta, por litro)", MEASURE),
        ("Litro a 1.879 EUR", MEASURE),
        ("1.879 EUR por 2 unidades", "'1.879' is per a unit not known, its '.' could be a decimal"),
        ("1.879 EUR por unidad", "'1.879' is per a unit not known, its '.' could be a decimal"),
        ("9" * 40 + " EUR", "its amount is too long to be a price"),
        ("59, moneda no indicada por la fuente", "no currency right after its amount"),
        ("40 EURO", "no currency right after its amount"),
        ("US$ 40", "no currency right after its amount"),
        ("3.500 ARS", "the rates copy has no rate for ARS"),
        ("sin precio todavía", "it starts with no amount"),
    ],
)
def test_a_price_not_certain_to_convert_is_left_as_written_and_reported(price, why):
    report = Report()

    assert converter(report).convert(price, 7) is None
    assert report.notes == [f"line 7: price not converted to USD ({why}), shown as written"]


@pytest.mark.parametrize("price", ["1.250 USD", "unos 5200 USD para los dos", "59.63 USD"])
def test_a_price_already_in_usd_is_left_as_it_is_and_not_reported(price):
    report = Report()

    assert converter(report).convert(price, 7) is None
    assert report.notes == []


def test_the_costa_fixture_in_usd_everywhere_a_price_line_is_drawn(atlas):
    data, report = run_with_rates(COSTA_SITE.read_text(encoding="utf-8"), atlas, rates_file())

    assert data["total"] == "52.000 UYU para los dos, sin vuelos"
    assert data["total_converted"] == "≈ 1250 USD"
    assert {o["id"]: (o["price"], o["converted"]) for o in data["options"]} == {
        None: ("1.250 USD", None),
        "posada": ("14.714 UYU por dos noches (7.357 cada una)", "≈ 354 USD"),
        "hostel": ("59.63 EUR por noche", None),
        "omnibus": ("2,40 EUR", "≈ 2,58 USD"),
        "remise": ("3.500 ARS", None),
    }
    assert [item["price"]["converted"] for day in data["days"] for item in day["items"]] == [
        None,
        "≈ 354 USD",
        "≈ 2,58 USD",
        None,
    ]
    assert data["rates"] == {
        "source": "Frankfurter",
        "to": {"code": "USD", "name": "dólares"},
        "currencies": [
            {"code": "EUR", "date": "2026-12-16", "rate": "0,92987"},
            {"code": "UYU", "date": "2026-12-15", "rate": "41,6"},
        ],
    }
    assert "prices in USD at Frankfurter rates: EUR of 2026-12-16, UYU of 2026-12-15" in report
    for line, why in (
        (43, "'59.63' is not clearly written as 1.234,56"),
        (26, "the rates copy has no rate for ARS"),
        (61, "no currency right after its amount"),
    ):
        assert f"line {line}: price not converted to USD ({why}), shown as written" in report


def run_with_rates(text: str, atlas: Path, rates: str) -> tuple[dict, str]:
    document, report = build(text, atlas, rates=rates)
    return json.loads(document), report.text()


def test_without_a_rates_file_no_price_is_converted_and_the_page_has_no_switch(atlas):
    data, report = run(COSTA_SITE.read_text(encoding="utf-8"), atlas)

    assert data["rates"] is None and data["total_converted"] is None
    assert all(option["converted"] is None for option in data["options"])
    assert all(item["price"]["converted"] is None for day in data["days"] for item in day["items"])
    assert "USD" not in report.replace("1.250 USD", "")


def test_a_currency_missing_from_the_rates_file_is_not_converted(atlas):
    rates = rates_file({"EUR": RATES["EUR"]})
    data, report = run_with_rates(COSTA_SITE.read_text(encoding="utf-8"), atlas, rates)

    assert data["total_converted"] is None
    assert data["rates"]["currencies"] == [{"code": "EUR", "date": "2026-12-16", "rate": "0,92987"}]
    assert "price not converted to USD (the rates copy has no rate for UYU)" in report


def test_a_bad_currency_entry_is_left_out_and_reported(atlas):
    rates = json.dumps(
        {
            "source": "Frankfurter",
            "base": "USD",
            "rates": {
                "EUR": {"rate": 0.92987, "date": "2026-12-16"},
                "UYU": {"rate": -41.6, "date": "2026-12-15"},
                "ARS": {"rate": True, "date": "2026-12-15"},
                "CLP": {"rate": 950, "date": "15/12/2026"},
                "eu": {"rate": 1, "date": "2026-12-15"},
                "USD": {"rate": 1, "date": "2026-12-15"},
            },
        }
    )
    data, report = run_with_rates(COSTA_SITE.read_text(encoding="utf-8"), atlas, rates)

    assert data["rates"]["currencies"] == [{"code": "EUR", "date": "2026-12-16", "rate": "0,92987"}]
    assert "rates file, UYU: left out: its rate is not a positive number" in report
    assert "rates file, ARS: left out: its rate is not a positive number" in report
    assert "rates file, CLP: left out: its date is not yyyy-mm-dd" in report
    assert "rates file: 'eu' left out: not a currency code to convert" in report
    assert "rates file: 'USD' left out: not a currency code to convert" in report


def test_with_no_usable_rate_the_page_has_no_switch(atlas):
    rates = rates_file({"UYU": ("41.6", "ayer")})
    data, report = run_with_rates(COSTA_SITE.read_text(encoding="utf-8"), atlas, rates)

    assert data["rates"] is None and data["total_converted"] is None
    assert "rates file: no usable rate, the page has no currency switch" in report


def test_a_trip_priced_in_usd_only_has_no_switch_even_with_rates(atlas):
    data, report = run_with_rates(PACIFICO_SITE.read_text(encoding="utf-8"), atlas, rates_file())

    assert data["rates"] is None
    assert "rates file read, but no price needed it: the page has no currency switch" in report


def test_when_no_price_could_be_converted_the_report_does_not_say_none_needed_it(atlas):
    rates = rates_file({"GBP": ("0.79", "2026-12-16")})
    data, report = run_with_rates(COSTA_SITE.read_text(encoding="utf-8"), atlas, rates)

    assert data["rates"] is None
    assert "the rates copy has no rate for UYU" in report
    assert "no price needed it" not in report
    assert "no price could be converted with it" in report


@pytest.mark.parametrize("price", ["45 €", "EUR 45", "US$ 40"])
def test_a_price_with_no_readable_currency_is_not_said_to_need_no_rate(atlas, price):
    text = trip(TWO_STOPS, more=f"Total: {price}")
    _, report = run_with_rates(text, atlas, rates_file())

    assert "price not converted" in report
    assert "no price needed it" not in report
    assert "no price could be converted with it" in report


@pytest.mark.parametrize("rate", ["1e-30", "1e30"])
def test_a_rate_no_currency_has_is_left_out_and_reported(atlas, rate):
    rates = rates_file({"EUR": (rate, "2026-12-16"), "UYU": RATES["UYU"]})
    data, report = run_with_rates(COSTA_SITE.read_text(encoding="utf-8"), atlas, rates)

    assert [c["code"] for c in data["rates"]["currencies"]] == ["UYU"]
    assert "rates file, EUR: left out: no currency has such a rate" in report


def test_the_rates_source_is_screened_like_other_copied_text(atlas):
    rates = rates_file(source="Llamar a Inés al 099 123 456")
    data, report = run_with_rates(COSTA_SITE.read_text(encoding="utf-8"), atlas, rates)

    assert data["rates"] is None and data["total_converted"] is None
    assert "rates file: rates not used" in report


@pytest.mark.parametrize(
    ("content", "said"),
    [
        (b"{not json", "the rates file is not JSON"),
        (b"[]", "the rates file is not"),
        (rates_file(base="EUR").encode(), "the rates copy is against EUR"),
        (b'{"source": "Frankfurter", "base": "USD", "rates": []}', "the rates file is not"),
        (b'{"source": "caf\xe9"}', "not UTF-8 text"),
    ],
)
def test_a_rates_file_it_cannot_read_exits_2(atlas, tmp_path, capsys, content, said):
    rates = tmp_path / "x.rates.json"
    rates.write_bytes(content)
    out = tmp_path / "x.json"

    status = main(
        [str(COSTA_SITE), "--atlas", str(atlas), "--json", "--out", str(out), "--rates", str(rates)]
    )

    assert status == 2
    assert said in capsys.readouterr().err
    assert not out.exists()


def test_the_command_reads_the_rates_copy_next_to_the_trip_file(atlas, tmp_path, capsys):
    trip_file = tmp_path / "x.md"
    trip_file.write_text(COSTA_SITE.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "x.rates.json").write_text(rates_file(), encoding="utf-8")

    assert main([str(trip_file), "--atlas", str(atlas)]) == 0
    data = json.loads((tmp_path / "x.site.json").read_text(encoding="utf-8"))
    assert data["total_converted"] == "≈ 1250 USD"
    assert slot((tmp_path / "x.site.html").read_text(encoding="utf-8"))["rates"] == data["rates"]
    assert "read the rates copy" in capsys.readouterr().out


def test_the_same_trip_and_rates_give_the_same_bytes(atlas):
    text = COSTA_SITE.read_text(encoding="utf-8")

    assert build(text, atlas, rates=rates_file())[0] == build(text, atlas, rates=rates_file())[0]


# ---------------------------------------------------------------------------------------
# Tips
# ---------------------------------------------------------------------------------------

TWO_STOPS = (
    "| Lisboa | 2027-03-12 | 2 | flight | 38.71, -9.14 | |\n"
    "| Sintra | 2027-03-14 | 1 | train | 38.80, -9.38 | |\n"
)
OFFICIAL = "(Oficial: [horarios](https://example.org/horarios))"


def with_tips(body: str, stops: str = TWO_STOPS) -> str:
    """A small trip with a `## Tips` section of `body`."""
    return trip(stops) + f"\n## Tips\n\nPara el dueño: no se lee.\n\n{body}\n"


def tips_of(body: str, atlas: Path, stops: str = TWO_STOPS) -> tuple[list[dict], str]:
    data, report = run(with_tips(body, stops), atlas)
    return data["tips"], report


def test_tips_go_by_the_route_and_a_heading_that_names_no_stop_comes_last(lisboa):
    _, data, report = lisboa

    assert [(g["stop"], g["name"]) for g in data["tips"]] == [
        ("lisboa", "Lisboa"),
        ("sintra", "Sintra"),
        ("troia", "Tróia"),
        (None, "Oporto"),
    ]
    assert "line 227: tips under 'Oporto' name no stop: shown last, under their own name" in report


def test_a_trip_without_tips_or_with_the_templates_placeholder_has_none(atlas):
    placeholder = "### <Parada>\n\n- **<Consejo>** <texto> (Oficial: [<etiqueta>](<enlace>))\n"

    assert run(trip(TWO_STOPS), atlas)[0]["tips"] == []
    tips, report = tips_of(placeholder, atlas)
    assert tips == []
    assert "tip" not in report


def test_a_tip_has_its_lead_its_text_and_its_source_as_kind_date_and_links(atlas):
    tips, _ = tips_of(
        "### Sintra\n\n- **Sacar antes la entrada.** Se agota. "
        "(Viajeros, mayo de 2024: [foro](https://example.org/foro))\n",
        atlas,
    )

    assert tips == [
        {
            "stop": "sintra",
            "name": "Sintra",
            "tips": [
                {
                    "lead": "Sacar antes la entrada.",
                    "text": [{"text": "Se agota.", "link": None}],
                    "sources": [
                        {
                            "kind": "travellers",
                            "when": "mayo de 2024",
                            "links": [{"link": "https://example.org/foro", "link_label": "foro"}],
                        }
                    ],
                }
            ],
        }
    ]


def test_a_tip_keeps_several_sources_and_several_links_in_order(atlas):
    tips, _ = tips_of(
        "### Lisboa\n\n- **Tranvía.** "
        "(Oficial: [tarifas](https://example.org/t), [reglas](https://example.org/r)) "
        "(Viajeros, sin fecha a la vista: [foro](https://example.org/f))\n",
        atlas,
    )

    sources = tips[0]["tips"][0]["sources"]
    assert [(s["kind"], s["when"]) for s in sources] == [
        ("official", None),
        ("travellers", "sin fecha a la vista"),
    ]
    assert [link["link_label"] for s in sources for link in s["links"]] == [
        "tarifas",
        "reglas",
        "foro",
    ]
    assert tips[0]["tips"][0]["text"] == []


def test_a_tip_with_no_source_is_left_out_and_reported(atlas):
    tips, report = tips_of(
        f"### Lisboa\n\n- **Llevar calzado cómodo.** Hay cuestas.\n- **Con fuente.** {OFFICIAL}\n",
        atlas,
    )

    assert [t["lead"] for t in tips[0]["tips"]] == ["Con fuente."]
    assert re.search(r"line \d+: tip left out: it has no source at the end of the line", report)


def test_a_link_inside_the_text_stays_a_link_between_its_words(atlas):
    tips, report = tips_of(
        f"### Lisboa\n\n- **Bus.** Mirá el [mapa](https://example.org/mapa) antes. {OFFICIAL}\n",
        atlas,
    )

    assert tips[0]["tips"][0]["text"] == [
        {"text": "Mirá el ", "link": None},
        {"text": "mapa", "link": "https://example.org/mapa"},
        {"text": " antes.", "link": None},
    ]
    assert "address removed" not in report


def test_a_plain_http_link_inside_the_text_keeps_only_its_words(atlas):
    tips, _ = tips_of(
        f"### Lisboa\n\n- **Bus.** Ver el [mapa](http://example.org/mapa). {OFFICIAL}\n", atlas
    )

    assert {"text": "mapa", "link": None} in tips[0]["tips"][0]["text"]


def test_a_malformed_tip_and_a_loose_line_are_left_out_and_reported(atlas):
    tips, report = tips_of(
        f"### Lisboa\n\n- Sin negrita al principio. {OFFICIAL}\nUna línea suelta. {OFFICIAL}\n",
        atlas,
    )

    assert tips == []
    assert "tip left out: it does not start with a **bold** lead" in report
    assert "a line under a tips heading that is not read" in report


def test_a_source_that_is_not_oficial_or_viajeros_is_left_out(atlas):
    tips, report = tips_of(
        f"### Lisboa\n\n- **Tranvía.** (Blog: [b](https://example.org/b)) {OFFICIAL}\n", atlas
    )

    assert [s["kind"] for s in tips[0]["tips"][0]["sources"]] == ["official"]
    assert "a tip's source left out: it is not 'Oficial', 'Viajeros' or 'Guía'" in report


def test_a_tip_whose_only_source_has_an_unknown_label_says_so(atlas):
    tips, report = tips_of(
        "### Lisboa\n\n- **Tranvía.** (Blog: [b](https://example.org/b))\n", atlas
    )

    assert tips == []
    assert (
        "tip left out: no source it can show: a label that is not 'Oficial', 'Viajeros' or "
        "'Guía' (no link, no tip)"
    ) in report
    assert "https link" not in report


@pytest.mark.parametrize(
    ("written", "when"),
    [("Guía, junio de 2025", "junio de 2025"), ("Guía", None), ("guia", None)],
)
def test_a_guide_is_a_source_of_its_own_with_an_optional_date(atlas, written, when):
    tips, report = tips_of(
        f"### Lisboa\n\n- **Ferry.** ({written}: [guía](https://example.org/g))\n", atlas
    )

    assert tips[0]["tips"][0]["sources"] == [
        {
            "kind": "guide",
            "when": when,
            "links": [{"link": "https://example.org/g", "link_label": "guía"}],
        }
    ]
    assert "without the post's date" not in report


@pytest.mark.parametrize(
    ("link", "reported"),
    [
        ("http://example.org/viejo", "no source it can show: no https link that passed"),
        ("https://example.org/r?booking=1", "tip dropped: the link carries a booking"),
        ("ftp://example.org/r", "tip dropped: the link is not a plain http(s) address"),
        ("https://ana@example.org/r", "a tip's link: the link carries a user name or password"),
    ],
)
def test_a_tip_whose_only_link_is_bad_is_left_out_and_reported(atlas, link, reported):
    tips, report = tips_of(f"### Lisboa\n\n- **Tranvía.** (Oficial: [x]({link}))\n", atlas)

    assert tips == []
    assert reported in report
    assert link not in json.dumps(tips)


def test_a_bad_link_next_to_a_good_one_drops_only_itself(atlas):
    tips, _ = tips_of(
        "### Lisboa\n\n- **Tranvía.** "
        "(Oficial: [viejo](http://example.org/v), [nuevo](https://example.org/n))\n",
        atlas,
    )

    links = tips[0]["tips"][0]["sources"][0]["links"]
    assert links == [{"link": "https://example.org/n", "link_label": "nuevo"}]


def test_a_held_back_line_never_reaches_the_json_and_is_reported_with_its_line(lisboa):
    document, data, report = lisboa

    assert "QWKRTP" not in document
    assert "line 234: tip dropped: has a code shaped like a booking reference" in report
    assert "line 236: a tip's lead holds 'Marta'" in report
    assert "Pedir la mesa al lado de Marta." in [
        tip["lead"] for group in data["tips"] for tip in group["tips"]
    ]


def test_a_held_back_heading_drops_its_tips(atlas):
    tips, report = tips_of(f"### Casa en Calle Falsa 1234\n\n- **Tranvía.** {OFFICIAL}\n", atlas)

    assert tips == []
    assert "tips under this heading dropped: looks like a street address" in report


def test_a_heading_with_a_repeated_stop_name_takes_the_first_stop(atlas):
    stops = TWO_STOPS + "| Lisboa | 2027-03-15 | 1 | train | 38.71, -9.14 | |\n"
    tips, _ = tips_of(f"### lisboa\n\n- **Tranvía.** {OFFICIAL}\n", atlas, stops)

    assert [g["stop"] for g in tips] == ["lisboa"]


def test_two_headings_for_the_same_stop_make_one_group(atlas):
    tips, _ = tips_of(
        f"### Sintra\n\n- **Uno.** {OFFICIAL}\n\n### Lisboa\n\n- **Dos.** {OFFICIAL}\n\n"
        f"### Sintra\n\n- **Tres.** {OFFICIAL}\n",
        atlas,
    )

    assert [(g["stop"], [t["lead"] for t in g["tips"]]) for g in tips] == [
        ("lisboa", ["Dos."]),
        ("sintra", ["Uno.", "Tres."]),
    ]


def test_a_travellers_source_without_a_date_is_kept_and_reported(atlas):
    tips, report = tips_of(
        "### Lisboa\n\n- **Tranvía.** (Viajeros: [foro](https://example.org/f))\n", atlas
    )

    assert tips[0]["tips"][0]["sources"][0]["when"] is None
    assert "a travellers' source without the post's date" in report


@pytest.mark.parametrize("link", ["https://example.org/x", "http://example.org/x"])
@pytest.mark.parametrize("planted", JOINED)
def test_a_link_label_inside_a_tip_is_screened_as_it_would_be_shown(atlas, planted, link):
    tips, report = tips_of(
        f"### Lisboa\n\n- **Pago.** Con [{planted}]({link}). {OFFICIAL}\n", atlas
    )

    shown = json.dumps(tips)
    assert planted.replace("*", "") not in shown
    assert planted not in shown
    assert "dropped" in report


def test_the_label_of_a_dropped_link_inside_a_tip_is_flagged_like_text(atlas):
    tips, report = tips_of(
        f"### Lisboa\n\n- **Mesa.** Ver [la de Ana](https://ana@example.org/m). {OFFICIAL}\n",
        atlas,
    )

    assert {"text": "la de Ana", "link": None} in tips[0]["tips"][0]["text"]
    assert "a tip's text holds 'Ana'" in report
    assert "ana@" not in json.dumps(tips)


@pytest.mark.parametrize(
    "text",
    [
        "Con 4111 [1111](https://example.org/1) 1111 [1111](https://example.org/2) fin.",
        "Código QWK[RTP](https://example.org/1) fin.",
        "Código [QWK](https://example.org/1)[RTP](https://example.org/2) fin.",
        "Código QWK**[RTP](https://example.org/1)** fin.",
        # The link left out joins the numbers on each side of it, or its label does.
        "Con 4111 1 [1](https://ana@example.org/1) 11 fin.",
        "Con 4111 [](https://ana@example.org/1) 1111 fin.",
    ],
)
def test_a_value_split_by_links_drops_the_tip_as_it_would_unsplit(atlas, text):
    tips, report = tips_of(f"### Lisboa\n\n- **Pago.** {text} {OFFICIAL}\n", atlas)

    assert tips == []
    assert re.search(r"line \d+: tip dropped: has a (long number|code shaped)", report)


def test_a_value_split_between_the_lead_and_the_text_or_the_labels_drops_the_tip(atlas):
    for tip in (
        f"- **Con 4111 1111** 1111 1111. {OFFICIAL}",
        f"- **QWK**[RTP](https://example.org/1) {OFFICIAL}",
        "- **Pago.** (Oficial: [4111 11](https://example.org/1), [11 1111](https://example.org/2))",
    ):
        tips, report = tips_of(f"### Lisboa\n\n{tip}\n", atlas)
        assert tips == [], tip
        assert "tip dropped" in report


@pytest.mark.parametrize(
    "tip",
    [
        "(Oficial: [QWK](https://example.org/1), [RTP](https://example.org/2))",
        (
            "(Oficial: [horarios](https://example.org/0), [QWK](https://example.org/1), "
            "[RTP](https://example.org/2), [mapa](https://example.org/3))"
        ),
        "(Oficial: [QWK](https://example.org/1)) (Guía: [RTP](https://example.org/2))",
        "Hoy 4111 11 (Oficial: [11 1111](https://example.org/1))",
        "Código QWK (Oficial: [RTP](https://example.org/1))",
        "(Oficial: [4111 11](https://example.org/1)) (Guía: [11 1111](https://example.org/2))",
        "(Guía, 4111 11: [11 1111](https://example.org/1))",
        "Es en calle Falsa (Oficial: [1234](https://example.org/1))",
        "Es en calle Falsa (Oficial: [2024](https://example.org/1))",
        "Mi pasaporte es (Oficial: [AB1](https://example.org/1), [2345](https://example.org/2))",
    ],
)
def test_a_value_split_among_the_text_and_the_sources_drops_the_tip(atlas, tip):
    tips, report = tips_of(f"### Lisboa\n\n- **Pago.** {tip}\n", atlas)

    assert tips == []
    assert "tip dropped (its text and its sources, read together): " in report


@pytest.mark.parametrize(
    "tip",
    [
        (
            "La tarjeta recargable sale menos. (Oficial: [tarifas](https://example.org/1)) "
            "(Viajeros, marzo de 2025: [foro](https://example.org/2))"
        ),
        (
            "Llevar el pasaporte. (Oficial, 2026-12-16: [requisitos 2026](https://example.org/1), "
            "[web](https://example.org/2))"
        ),
        "Comer lejos de la avenida. (Viajeros, 12 de mayo de 2024: [foro](https://example.org/1))",
        "Vale 1,50 EUR. (Oficial, 2026-12-16: [ATAC](https://example.org/1))",
        "Vale 1,50 EUR (Oficial, 2026-12-16: [EAV](https://example.org/1))",
        "Vale 1,50 EUR (Oficial: [ANM](https://example.org/1))",
        "El museo abre desde 1998. (Guía, 2025: [blog](https://example.org/1))",
        "El museo abre desde 1998 (Guía, 2025: [blog](https://example.org/1))",
        "Abre desde 1998. (Guía, 12/03/2025: [blog](https://example.org/1))",
        "Vale poco. (Oficial, 2024/25: [ATAC](https://example.org/1))",
        "Vale poco. (Oficial, 16 dic 2026: [ATAC](https://example.org/1))",
        "Vale poco. (Oficial: [ATAC](https://example.org/1)) (Guía, 2025: [EAV](https://example.org/2))",
        "Paseo por la rambla. (Guía, 2025: [blog](https://example.org/1))",
        "La tarjeta sale menos. (Guía, 2025: [blog](https://example.org/1))",
        "Paseo por la rambla. (Guía, 12/2025: [horarios 2026](https://example.org/1))",
    ],
)
def test_the_date_of_a_source_does_not_drop_a_tip_that_is_fine(atlas, tip):
    tips, report = tips_of(f"### Lisboa\n\n- **Dato.** {tip}\n", atlas)

    assert len(tips[0]["tips"]) == 1
    assert "tip dropped" not in report


@pytest.mark.parametrize(
    "tip",
    [
        "(Oficial: [Villa](https://example.org/a), [Rosa](https://example.org/b))",
        "(Oficial: [Villa](https://example.org/a)) (Guía: [Rosa](https://example.org/b))",
        "En Villa (Oficial: [Rosa](https://example.org/b))",
        (
            "(Oficial: [ver](https://example.org/a), [Villa Ro](https://example.org/b), "
            "[sa](https://example.org/c))"
        ),
    ],
)
def test_a_private_word_split_among_the_text_and_the_sources_is_flagged_once(atlas, tip):
    text = with_tips(f"### Lisboa\n\n- **Cena.** {tip}\n").replace(
        "## Page\n", "## Page\n\nPrivate words: Villa Rosa\n", 1
    )
    data, report = run(text, atlas)

    assert data["tips"]
    assert report.count("holds 'Villa Rosa'") == 1


def test_a_value_split_between_the_lead_and_a_source_is_caught(atlas):
    tips, report = tips_of(
        "### Lisboa\n\n- **Código QWK** (Oficial: [RTP](https://example.org/1))\n", atlas
    )
    assert tips == []
    assert "tip dropped" in report

    text = with_tips("### Lisboa\n\n- **Villa Ro** (Oficial: [sa](https://example.org/1))\n")
    text = text.replace("## Page\n", "## Page\n\nPrivate words: Villa Rosa\n", 1)
    data, report = run(text, atlas)
    assert data["tips"]
    assert report.count("holds 'Villa Rosa'") == 1


def test_a_year_in_a_label_that_could_be_part_of_an_address_is_for_the_owner_to_approve(atlas):
    tips, report = tips_of(
        "### Lisboa\n\n- **Dato.** Es en calle Falsa (Oficial: [casa 1950](https://example.org/1))\n",
        atlas,
    )

    assert tips
    warned = report.partition("Check before sharing")[2]
    assert "read with its sources' labels" in warned and "street address" in warned


@pytest.mark.parametrize("when", ["12/03/1950", "1950", "12 de marzo de 1950"])
def test_a_birth_date_split_between_the_text_and_a_source_date_drops_the_tip(atlas, when):
    tip = f"**Gaudí** Na[ció](https://example.org/a) (Guía, {when}: [blog](https://example.org/b))"
    tips, report = tips_of(f"### Lisboa\n\n- {tip}\n", atlas)

    assert tips == []
    assert "looks like a date of birth" in report


@pytest.mark.parametrize(
    "text", ["Paseo por la rambla.", "Entran 15.000", "Billetes en RENFE", "La tarjeta sale menos."]
)
@pytest.mark.parametrize(
    "when",
    [
        "16 dic 2026", "16 dic. 2026", "16 de dic. de 2026", "dic 2026", "16-dic-26",
        "Dec 16, 2026",
        "16-18 dic 2026", "16 al 18 de mayo de 2026", "mayo-junio de 2026", "16/12/26", "16.12.26",
        "16.12.2026", "16-12-2026", "3-12-2026", "16/12", "12/2026", "2026-12", "leído 16/12/26",
        "2024/2026", "1º de mayo de 2026", "1° de mayo", "May 5th, 2026", "12/16/2026",
        "16-18/12/2026", "16–18/12/2026", "16/12/2026-18/12/2026",
    ],
)  # fmt: skip
def test_no_way_of_writing_a_source_date_drops_a_tip_that_is_fine(atlas, text, when):
    tips, report = tips_of(
        f"### Lisboa\n\n- **Dato.** {text} (Guía, {when}: [web](https://example.org/1))\n", atlas
    )

    assert len(tips) == 1, report
    assert tips[0]["tips"][0]["sources"][0]["when"]


@pytest.mark.parametrize(
    "tip",
    [
        "Llamar al 099 123 (Oficial, 2019/45: [blog](https://example.org/b))",
        "Llamar 099 12 (Guía, 2034-56: [blog](https://example.org/a))",
        "Llamar 099 12 (Guía, 45/13/26: [blog](https://example.org/a))",
        "Llamar 099 12 (Guía, 31.02.26: [blog](https://example.org/a))",
        "Pago (Guía, mar 45: [11 1111](https://example.org/a))",
        "Pago (Guía, 1/2/45: [11 1111](https://example.org/a))",
        "Llamar 099 12 (Guía, 45-18/12/2026: [blog](https://example.org/a))",
        "Llamar 099 (Guía, 123 2026: [blog](https://example.org/a))",
        "Clave K7EUR (Guía: [9X](https://example.org/a))",
        "Clave K12EUR (Guía: [9X](https://example.org/a))",
        "Es en calle Falsa (Guía: [casa 1950/12](https://example.org/1))",
        "Es en calle Falsa (Guía: [casa 1950-3](https://example.org/1))",
        "Es en calle Falsa (Guía: [casa 12-2015](https://example.org/1))",
        "Es en calle Falsa (Guía: [casa 12 mar](https://example.org/1))",
        "Es en calle Falsa (Guía: [casa 16/12/26](https://example.org/1))",
    ],
)
def test_digits_that_are_no_date_or_price_still_drop_the_tip(atlas, tip):
    tips, report = tips_of(f"### Lisboa\n\n- **Dato.** {tip}\n", atlas)

    assert tips == []
    assert "tip dropped" in report


@pytest.mark.parametrize("when", ["16-12-2026", "16.12.2026", "16/12/2026"])
def test_a_source_date_with_dashes_or_dots_is_shown_with_slashes(atlas, when):
    tips, _ = tips_of(
        f"### Lisboa\n\n- **Dato.** Abre. (Guía, {when}: [web](https://example.org/1))\n", atlas
    )

    assert tips[0]["tips"][0]["sources"][0]["when"] == "16/12/2026"


def test_the_season_in_a_label_drops_no_tip(atlas):
    tips, _ = tips_of(
        "### Lisboa\n\n- **Dato.** Paseo por la rambla. "
        "(Oficial: [horarios 2026/27](https://example.org/1))\n",
        atlas,
    )

    assert len(tips) == 1


def test_a_birth_word_split_round_a_source_date_drops_the_tip(atlas):
    tip = "**Gaudí** Na (Guía, 12/03/1950: [ció](https://example.org/a))"
    tips, report = tips_of(f"### Lisboa\n\n- {tip}\n", atlas)

    assert tips == []
    assert "looks like a date of birth" in report


def test_a_private_word_split_by_a_link_is_flagged_once(atlas):
    text = with_tips(
        f"### Lisboa\n\n- **Cena.** En Villa [Rosa](https://example.org/r) hoy. {OFFICIAL}\n"
    ).replace("## Page\n", "## Page\n\nPrivate words: Villa Rosa\n", 1)
    data, report = run(text, atlas)

    assert data["tips"]
    assert report.count("holds 'Villa Rosa'") == 1


@pytest.mark.parametrize("between", [" ", ", ", " y ", "; ", ", y "])
def test_what_is_written_between_two_sources_loses_neither(atlas, between):
    tips, report = tips_of(
        "### Lisboa\n\n- **Tranvía.** Va lleno. (Oficial: [a](https://example.org/a))"
        f"{between}(Viajeros, mayo de 2024: [f](https://example.org/f))\n",
        atlas,
    )

    tip = tips[0]["tips"][0]
    assert [s["kind"] for s in tip["sources"]] == ["official", "travellers"]
    assert tip["text"] == [{"text": "Va lleno.", "link": None}]
    assert "shown as text" not in report


def test_a_source_in_the_middle_of_a_tip_is_reported(atlas):
    tips, report = tips_of(
        "### Lisboa\n\n- **Tranvía.** (Oficial: [a](https://example.org/a)) pero ojo, "
        "(Viajeros, mayo de 2024: [f](https://example.org/f))\n",
        atlas,
    )

    assert [s["kind"] for s in tips[0]["tips"][0]["sources"]] == ["travellers"]
    assert "a source before the end of the tip's line is shown as text" in report


def test_an_address_with_parentheses_is_whole_in_the_text_and_in_a_source(atlas):
    url = "https://example.org/wiki/Sintra_(Portugal)"
    tips, _ = tips_of(f"### Lisboa\n\n- **Ir.** Ver [wiki]({url}). (Guía: [w]({url}))\n", atlas)

    tip = tips[0]["tips"][0]
    assert tip["text"] == [
        {"text": "Ver ", "link": None},
        {"text": "wiki", "link": url},
        {"text": ".", "link": None},
    ]
    assert tip["sources"][0]["links"] == [{"link": url, "link_label": "w"}]


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        (
            "Ver [mapa](https://example.org/m) [horarios](https://example.org/h) antes.",
            "Ver mapa horarios antes.",
        ),
        ("Ver **[mapa](https://example.org/m)** antes.", "Ver mapa antes."),
        ("Ver *el [mapa](https://example.org/a_b_c)* antes.", "Ver el mapa antes."),
    ],
)
def test_the_spaces_next_to_a_link_are_kept(atlas, text, shown):
    tips, _ = tips_of(f"### Lisboa\n\n- **Bus.** {text} {OFFICIAL}\n", atlas)

    assert "".join(piece["text"] for piece in tips[0]["tips"][0]["text"]) == shown


@pytest.mark.parametrize("left", ["<texto>", "Ver <https://example.org/x>."])
def test_a_tip_with_a_leftover_placeholder_is_left_out_and_reported(atlas, left):
    tips, report = tips_of(f"### Lisboa\n\n- **Real.** {left} {OFFICIAL}\n", atlas)

    assert tips == []
    assert "tip left out: it still holds a placeholder" in report


@pytest.mark.parametrize(
    "heading",
    ["###Sintra", "#### Sintra", "# Sintra", "    ### Sintra", "\t### Sintra", "> ### Sintra"],
)
def test_tips_under_a_mistyped_heading_never_go_to_the_stop_above(atlas, heading):
    tips, report = tips_of(
        f"### Lisboa\n\n- **Uno.** {OFFICIAL}\n\n{heading}\n\n- **Dos.** {OFFICIAL}\n", atlas
    )

    assert [(g["stop"], [t["lead"] for t in g["tips"]]) for g in tips] == [("lisboa", ["Uno."])]
    assert "a heading of '## Tips' that is not read" in report


def test_tips_under_a_mistyped_first_heading_or_the_placeholder_are_reported(atlas):
    tips, report = tips_of(f"###Lisboa\n\n- **Uno.** {OFFICIAL}\n", atlas)
    assert tips == []
    assert "a heading of '## Tips' that is not read" in report

    for bullet in ("-", "*", "+"):
        for heading in ("### <Parada>", "### "):
            tips, report = tips_of(f"{heading}\n\n{bullet} **Uno.** {OFFICIAL}\n", atlas)
            assert tips == []
            assert "tips left out: the heading above them names no stop" in report


# ---------------------------------------------------------------------------------------
# The trip's currency: `Currency:` in `## Page`, USD when there is none
# ---------------------------------------------------------------------------------------

# Frankfurter's real rates of 2026-12-16 against EUR, as `fx_rates.py --base EUR` writes them.
EUR_RATES = {"USD": ("1.0746", "2026-12-16"), "UYU": ("44.74", "2026-12-16")}


def in_currency(text: str, line: str) -> str:
    """The trip file with `line` put in `## Page`, right before its `Total:`."""
    return text.replace("\nTotal:", f"\n{line}\nTotal:", 1)


def test_a_eur_trip_converts_to_eur_and_leaves_its_euro_prices_as_written(atlas):
    text = in_currency(COSTA_SITE.read_text(encoding="utf-8"), "Currency: EUR")

    data, report = run_with_rates(text, atlas, rates_file(EUR_RATES, base="EUR"))

    assert data["total_converted"] == "≈ 1162 EUR"  # 52.000 UYU / 44.74
    assert {o["id"]: (o["price"], o["converted"]) for o in data["options"]} == {
        None: ("1.250 USD", "≈ 1163 EUR"),  # 1.250 USD / 1.0746
        "posada": ("14.714 UYU por dos noches (7.357 cada una)", "≈ 329 EUR"),  # / 44.74
        "hostel": ("59.63 EUR por noche", None),  # already in euros: not converted, not reported
        "omnibus": ("2,40 EUR", None),
        "remise": ("3.500 ARS", None),
    }
    assert data["rates"] == {
        "source": "Frankfurter",
        "to": {"code": "EUR", "name": "euros"},
        "currencies": [
            {"code": "USD", "date": "2026-12-16", "rate": "1,0746"},
            {"code": "UYU", "date": "2026-12-16", "rate": "44,74"},
        ],
    }
    assert "prices in EUR at Frankfurter rates: USD of 2026-12-16, UYU of 2026-12-16" in report
    assert "price not converted to EUR (the rates copy has no rate for ARS)" in report
    assert "59.63" not in report


def test_a_trip_with_no_currency_line_converts_to_usd_as_before(atlas):
    data, _ = run_with_rates(COSTA_SITE.read_text(encoding="utf-8"), atlas, rates_file())

    assert data["version"] == 7
    assert data["total_converted"] == "≈ 1250 USD"
    assert data["rates"]["to"] == {"code": "USD", "name": "dólares"}


def test_the_templates_placeholder_currency_means_usd(atlas):
    text = in_currency(COSTA_SITE.read_text(encoding="utf-8"), "Currency: <EUR, or USD>")

    data, _ = run_with_rates(text, atlas, rates_file())

    assert data["rates"]["to"]["code"] == "USD"


@pytest.mark.parametrize(
    ("trip_line", "rates", "said"),
    [
        (
            "Currency: EUR",
            rates_file(),
            "the rates copy is against USD, the trip's currency is EUR",
        ),
        ("", rates_file(EUR_RATES, base="EUR"), "against EUR, the trip's currency is USD"),
    ],
)
def test_a_rates_copy_against_another_currency_is_refused(
    atlas, tmp_path, capsys, trip_line, rates, said
):
    trip = tmp_path / "x.md"
    trip.write_text(
        in_currency(COSTA_SITE.read_text(encoding="utf-8"), trip_line), encoding="utf-8"
    )
    (tmp_path / "x.rates.json").write_text(rates, encoding="utf-8")

    assert main([str(trip), "--atlas", str(atlas)]) == 2
    err = capsys.readouterr().err
    assert said in err and "fx_rates.py" in err
    assert "move it aside to render without the currency switch" in err
    assert not (tmp_path / "x.site.json").exists() and not (tmp_path / "x.site.html").exists()


@pytest.mark.parametrize(
    ("value", "said"),
    [
        ("XYZ", "'XYZ' is not a currency the page knows"),
        ("eur", "'eur' is not a currency the page knows"),
        ("euros", "'euros' is not a currency the page knows"),
        ("EUR, USD", "'EUR, USD' is not a currency the page knows"),
    ],
)
def test_a_currency_line_it_does_not_know_stops_the_render(atlas, tmp_path, capsys, value, said):
    trip = tmp_path / "x.md"
    text = in_currency(COSTA_SITE.read_text(encoding="utf-8"), f"Currency: {value}")
    trip.write_text(text, encoding="utf-8")

    assert main([str(trip), "--atlas", str(atlas)]) == 2
    err = capsys.readouterr().err
    assert said in err and "USD, EUR, UYU" in err
    assert not (tmp_path / "x.site.json").exists()


@pytest.mark.parametrize(
    "line",
    [
        "Currency: <EUR>",
        "Currency: EUR <nota>",
        "- Currency: EUR",
        "**Currency:** EUR",
        "- **Currency**: EUR",
        "currency: EUR",
        "  Currency: EUR",
        "> Currency: EUR",
        "1. Currency: EUR",
        "`Currency:` EUR",
        "- `Currency:` EUR",
        "`Currency:` EUR, la moneda en la que gastamos",
        "Currency: GBP (see `notes` in the file)",
        "Currency: `euros` for the whole trip please",
        "- `Currency:` optional, but we spend in euros",
        "Currency EUR",
        "Currency - EUR",
        "- **Currency** EUR",
        "_Currency_ EUR",
        "Currency _EUR_",
        "_Currency EUR_",
        "Currency __EUR__",
        "__Currency__ EUR",
        "currency (eur)",
        "Currency: EUR\nCurrency: USD",
    ],
)
def test_a_currency_line_that_would_be_ignored_stops_the_render(atlas, line):
    text = in_currency(COSTA_SITE.read_text(encoding="utf-8"), line)

    with pytest.raises(CurrencyUnknown, match=r"line \d+: .*[Cc]urrency"):
        build(text, atlas, rates=rates_file())


@pytest.mark.parametrize("line", ["Currency GBP", "Currency is EUR", "- Currency - euros"])
def test_a_line_that_starts_as_a_currency_line_and_is_not_one_is_reported(atlas, line):
    data, report = run(in_currency(COSTA_SITE.read_text(encoding="utf-8"), line), atlas)

    assert data
    assert "starts with 'Currency' and is not read as the trip's currency" in report


def below_stops(line: str) -> str:
    """The Costa trip with `line` below its `### Stops` heading."""
    text = COSTA_SITE.read_text(encoding="utf-8")
    assert text.count("### Waypoints\n") == 1
    return text.replace("### Waypoints\n", f"{line}\n\n### Waypoints\n")


def test_a_currency_line_below_a_heading_is_read_and_reported(atlas):
    data, report = run_with_rates(
        below_stops("Currency: EUR"), atlas, rates_file(EUR_RATES, base="EUR")
    )

    assert data["rates"]["to"]["code"] == "EUR"
    assert "Currency: EUR is read, but its place is above the first '###' heading" in report
    with pytest.raises(CurrencyUnknown):
        build(below_stops("- Currency: EUR"), atlas)


def test_the_same_currency_written_twice_is_used_and_reported(atlas):
    text = in_currency(COSTA_SITE.read_text(encoding="utf-8"), "Currency: EUR\nCurrency: EUR")
    data, report = run_with_rates(text, atlas, rates_file(EUR_RATES, base="EUR"))

    assert data["rates"]["to"]["code"] == "EUR"
    assert "Currency: is written twice, with the same value" in report


def test_the_trip_template_itself_has_no_currency_line_that_stops_the_run():
    template = (FIXTURES.parents[2] / "trips" / "_template.md").read_text(encoding="utf-8")

    assert trip_site.CURRENCY_EXPLAINED in template.splitlines()
    # What it says of a line with no `:` is what test_a_line_that_starts_as_a_currency_line... pins.
    assert "`Currency GBP`, is only reported" in " ".join(template.split())
    assert not any(trip_site.read_currency(Line(text, 1)) for text in template.splitlines())


# ---------------------------------------------------------------------------------------
# Which sources may be on the public site
# ---------------------------------------------------------------------------------------

OFFER = "https://example.com/oferta"
NOT_LISTED = "is not in the table of sources (an official site is not in it either)"
DATED_AMOUNT = "the price has a bracket followed by what could be a date"


def offers(rows: str = "", items: str = "", more: str = "") -> str:
    """A small trip with `rows` in a Transport leg and `items` on its one day."""
    days = f"### Day 1, 2027-03-12\n\n{items}" if items else ""
    transport = (
        "## Transport\n\n### Leg 1, Centro a Puerto\n\n"
        "| Mode | Price | Source | Searched | Link | Page | Page id |\n"
        "|---|---|---|---|---|---|---|\n"
        f"{rows}\n"
    )
    text = trip(LISBOA_STOP, days=days, more=more)
    return text.replace("## Page", transport + "## Page")


def row(source: str, price: str = "51 EUR", searched: str = "2026-12-16", link: str = OFFER) -> str:
    return f"| bus | {price} | {source} | {searched} | {link} | Bus 1 | bus-1 |\n"


def museum(price: str = "", link: str = OFFER) -> str:
    lines = "- [activity] Museo\n"
    if price:
        lines += f"  - price: {price}\n"
    return lines + (f"  - link: {link}\n" if link else "")


def first_item(data: dict) -> dict:
    return data["days"][0]["items"][0]


@pytest.mark.parametrize(
    ("source", "reported"),
    [
        ("Viator", "source 'Viator' is not public"),
        ("Mozio", "source 'Mozio' is not public"),
        ("Google Maps", "source 'Google Maps' is not public"),
        ("Kombo", "source 'Kombo' is not public"),
        ("Viator.com", f"source 'Viator.com' {NOT_LISTED}"),
        ("Un sitio nuevo", f"source 'Un sitio nuevo' {NOT_LISTED}"),
        ("castelodesaojorge.pt", f"source 'castelodesaojorge.pt' {NOT_LISTED}"),
    ],
)
def test_a_price_whose_source_is_not_public_is_left_out_with_its_link(atlas, source, reported):
    text = offers(row(source), museum(f"51 EUR ({source}, searched 2026-12-16)"))
    data, report = run(text, atlas)
    [option] = data["options"]
    item = first_item(data)

    assert (option["title"], option["id"], item["title"]) == ("Bus 1", "bus-1", "Museo")
    assert option["price"] is option["source"] is option["searched"] is option["link"] is None
    assert item["price"] is item["link"] is None
    written = json.dumps(data)
    assert "51 EUR" not in written and OFFER not in written and source not in written
    assert report.count(reported) == 2
    assert "Left out for privacy: nothing." in report


@pytest.mark.parametrize(
    "source",
    [
        "Skiplagged",
        "  skiplagged ",
        "Kiwi",
        "fli",
        "Google Flights",
        "Airbnb",
        "Blue  Pillow",
        "Virail",
        "Ferryhopper",
        "CheapCarRent",
        "OctoTrip",
        "Transitous",
        "Apify Actor polyglot-data",
        "Apify Actor phantom-x64",
        "MIMIT open data",
    ],
)
def test_a_price_from_a_public_source_is_shown_with_its_link(atlas, source):
    text = offers(row(source), museum(f"51 EUR ({source}, searched 2026-12-16)"))
    data, report = run(text, atlas)
    [option] = data["options"]
    item = first_item(data)

    assert (option["price"], option["link"]) == ("51 EUR", OFFER)
    assert (item["price"]["amount"], item["link"]) == ("51 EUR", OFFER)
    assert "is not public" not in report and NOT_LISTED not in report


@pytest.mark.parametrize(
    "price",
    [
        "51 EUR (Viator)",
        "12 EUR en la puerta",
        # Close to the two other forms, and neither.
        "51 EUR (Kiwi, read by the owner, 2026-12-16)",
        "51 EUR (Booking.com, read by Ana, 2026-12-16)",
        "1.879 EUR per litre (MIMIT open data, prices of 2026-12-15, read 2026-12-16)",
        "51 EUR ref 40123456789 (Kiwi, searched 2026-12-16)",  # the privacy screen drops it
    ],
)
def test_a_price_line_whose_source_cannot_be_read_is_left_out_with_its_link(atlas, price):
    data, report = run(offers(items=museum(price)), atlas)
    item = first_item(data)

    assert item["title"] == "Museo"
    assert item["price"] is item["link"] is None
    written = json.dumps(data)
    assert "EUR" not in written and OFFER not in written
    assert re.search(r"line \d+: 'link' sub-line left out with its price, its item stays", report)


def test_the_fuel_price_line_is_shown_with_its_source_and_the_date_it_was_read(atlas):
    price = (
        "1.879 EUR per litre, petrol self-service, typical in Siena "
        "(MIMIT open data, prices of 2026-12-15 at 08:00, read 2026-12-16)"
    )
    data, report = run(offers(items=museum(price)), atlas)

    assert first_item(data)["price"] == {
        "amount": "1.879 EUR per litre, petrol self-service, typical in Siena",
        "source": "MIMIT open data",
        "searched": "2026-12-16",
        "converted": None,
    }
    assert first_item(data)["link"] == OFFER
    assert "price" not in report


@pytest.mark.parametrize("unit", [" per litre", ""])
def test_a_fuel_price_is_never_converted_with_its_unit_or_without(atlas, unit):
    price = (
        f"1.879 EUR{unit}, petrol (MIMIT open data, prices of 2026-12-15 at 08:00, read 2026-12-16)"
    )
    text = offers(row("MIMIT open data", price=f"1.879 EUR{unit}"), items=museum(price))
    document, report = build(text, atlas, rates=rates_file())
    data = json.loads(document)

    assert first_item(data)["price"]["converted"] is data["options"][0]["converted"] is None
    assert report.text().count("price not converted to USD") == 2


@pytest.mark.parametrize("key", ["PRICE:", "Price:"])
def test_a_price_in_capitals_never_skips_the_rule_of_its_source(atlas, key):
    item = f"- 10:00 [activity] Museo\n  - {key} 51 EUR (Viator, searched 2026-12-16)\n"
    data, _ = run(offers(items=item), atlas)

    assert "51 EUR" not in json.dumps(data)


@pytest.mark.parametrize("key", ["**Price:**", "Price :", "*price*:", "- Price"])
def test_a_price_written_another_way_stops_the_page(atlas, key):
    item = f"- 10:00 [activity] Museo\n  - {key} 51 EUR (Viator, searched 2026-12-16)\n"

    with pytest.raises(Unreadable, match="not read as a line of an item"):
        build(offers(items=item), atlas)


def test_a_fuel_price_in_a_table_is_shown_with_its_source(atlas):
    [option] = run(offers(row("MIMIT open data")), atlas)[0]["options"]

    assert (option["price"], option["source"]) == ("51 EUR", "MIMIT open data")


def test_the_booking_price_line_is_read_and_left_out_because_its_source_is_not_public(atlas):
    price = "51 EUR (Booking.com, read by the owner, 2026-12-16)"
    data, report = run(offers(items=museum(price)), atlas)

    assert first_item(data)["price"] is first_item(data)["link"] is None
    assert f"source 'Booking.com' {NOT_LISTED}" in report
    assert "51 EUR" not in json.dumps(data)


def test_a_booking_price_through_blue_pillow_is_still_public(atlas):
    price = (
        "163 USD for 3 nights, Booking.com through Blue Pillow (Blue Pillow, searched 2026-12-16)"
    )
    data, _ = run(offers(items=museum(price)), atlas)

    assert first_item(data)["price"]["source"] == "Blue Pillow"


@pytest.mark.parametrize("source", ["", "**", "https://example.com/horario"])
def test_a_priced_row_whose_source_cannot_be_read_loses_price_and_link(atlas, source):
    data, report = run(offers(row(source)), atlas)
    [option] = data["options"]

    assert option["title"] == "Bus 1"
    assert option["price"] is option["source"] is option["searched"] is option["link"] is None
    assert "price and link left out, the option stays: no source can be read" in report


def test_a_private_value_in_the_source_of_a_priced_row_still_drops_the_option(atlas):
    data, report = run(offers(row("Kiwi ref 40123456789")), atlas)

    assert data["options"] == []
    assert "option dropped (its source): has a long number" in report


@pytest.mark.parametrize("searched", ["", "ayer", "2026-02-30"])
def test_a_refused_source_loses_its_link_without_a_date_too(atlas, searched):
    text = offers(row("Viator", searched=searched), museum("51 EUR (Viator, searched 2026-02-30)"))
    data, _ = run(text, atlas)

    assert data["options"][0]["link"] is None
    assert first_item(data)["price"] is first_item(data)["link"] is None


@pytest.mark.parametrize("searched", ["2026-12-16", "ayer"])
def test_a_timetable_row_from_a_refused_source_loses_source_and_link(atlas, searched):
    data, report = run(offers(row("Viator", price="", searched=searched)), atlas)
    [option] = data["options"]

    assert option["title"] == "Bus 1"
    assert option["source"] is option["searched"] is option["link"] is None
    assert "source and link left out, the option stays: source 'Viator' is not public" in report


def test_a_row_and_an_item_with_neither_price_nor_source_keep_their_link(atlas):
    data, _ = run(offers(row("", price="", searched=""), museum()), atlas)

    assert data["options"][0]["link"] == OFFER
    assert first_item(data)["link"] == OFFER


@pytest.mark.parametrize(
    ("link", "name"),
    [
        ("https://www.viator.com/tours/Lisboa?pid=P00280233", "Viator"),
        ("https://WWW.VIATOR.COM./tours", "Viator"),
        ("https://www.mozio.com/v2/en-us/book?trip_id=1", "Mozio"),
        ("https://kombo.co/en/recap?partner=3174", "Kombo"),
    ],
)
def test_a_link_to_a_source_that_is_not_public_is_left_out_next_to_any_price(atlas, link, name):
    text = offers(row("Kiwi", link=link), museum("51 EUR (Kiwi, searched 2026-12-16)", link))
    data, report = run(text, atlas)
    [option] = data["options"]
    item = first_item(data)

    assert (option["price"], item["price"]["amount"]) == ("51 EUR", "51 EUR")
    assert option["link"] is item["link"] is None
    assert report.count(f"a link to {name} is not published") == 2
    assert "Left out for privacy: nothing." in report


@pytest.mark.parametrize("link", ["https://notviator.com/a", "https://example.com/viator"])
def test_a_link_that_only_looks_like_a_refused_one_stays(atlas, link):
    data, _ = run(offers(items=museum(link=link)), atlas)

    assert first_item(data)["link"] == link


def test_a_google_maps_directions_link_with_no_price_stays(atlas):
    link = "https://www.google.com/maps/dir/?api=1&origin=Lisboa&destination=Sintra"
    data, _ = run(offers(items=museum(link=link)), atlas)

    assert first_item(data)["link"] == link


def test_a_tip_loses_a_viator_link_and_goes_with_it_when_it_was_the_only_source(atlas):
    viator = "https://www.viator.com/tours/Lisboa"
    body = (
        f"### Lisboa\n\n- **Uno.** Texto. (Guía: [lista]({viator}))\n"
        f"- **Dos.** Ver la [lista]({viator}) antes. {OFFICIAL}\n"
    )
    data, report = run(with_tips(body), atlas)
    [tip] = data["tips"][0]["tips"]

    assert tip["lead"] == "Dos."
    assert "".join(piece["text"] for piece in tip["text"]) == "Ver la lista antes."
    assert viator not in json.dumps(data)
    assert "a link to Viator is not published" in report
    assert "(no link, no tip)" in report


def test_a_refused_price_brings_no_currency_into_the_rates(atlas):
    items = museum("51 EUR (Viator, searched 2026-12-16)") + museum(
        "520 UYU (Virail, searched 2026-12-16)"
    )
    data, _ = run_with_rates(offers(items=items), atlas, rates_file())

    assert [c["code"] for c in data["rates"]["currencies"]] == ["UYU"]


def test_a_vote_still_points_at_an_option_whose_price_was_refused(atlas):
    text = voting(vote()).replace("| Airbnb |", "| Viator |")
    data, _ = run(text, atlas)

    assert [o["id"] for o in data["options"]] == ["hotel-a", "casa-b"]
    assert [o["id"] for o in data["votes"][0]["options"]] == ["hotel-a", "casa-b"]
    assert {o["id"]: o["price"] for o in data["options"]} == {
        "hotel-a": "90 USD por noche",
        "casa-b": None,
    }


@pytest.mark.parametrize(
    ("price", "reported"),
    [
        (
            "19 EUR (Kombo, searched 2026-12-16), 21 EUR (Virail, searched 2026-12-16)",
            "the price names Kombo, which is not public",
        ),
        (
            "19 EUR (Viator) o 21 EUR (Kiwi, searched 2026-12-16)",
            "the price names Viator, which is not public",
        ),
        (
            "19 EUR en Viator.com, 21 EUR (Kiwi, searched 2026-02-30)",
            "the price names Viator, which is not public",
        ),
        (
            "19 EUR (Un sitio, read 2026-12-16), 21 EUR (Virail, searched 2026-12-16)",
            DATED_AMOUNT,
        ),
    ],
)
def test_a_second_price_in_a_line_is_checked_for_its_source_too(atlas, price, reported):
    data, report = run(offers(items=museum(price)), atlas)
    item = first_item(data)

    assert item["price"] is item["link"] is None
    assert "19 EUR" not in json.dumps(data)
    assert reported in report


def test_a_price_cell_naming_a_source_that_is_not_public_is_left_out(atlas):
    data, report = run(offers(row("Virail", price="19 EUR (Kombo)")), atlas)
    [option] = data["options"]

    assert option["title"] == "Bus 1"
    assert option["price"] is option["source"] is option["searched"] is option["link"] is None
    assert "price and link left out, the option stays: the price names Kombo" in report


@pytest.mark.parametrize(
    "amount",
    [
        "90 EUR (2 noches, del 2027-03-12 al 2027-03-14)",
        "15 EUR (castelodesaojorge.pt read 2026-12-16), 21 EUR",
        "15 EUR (castelodesaojorge.pt, read 16/12/2026), 21 EUR",
        "15 EUR (un sitio, 16.12.26), 21 EUR",
        "15 EUR (un sitio, 16-12-26), 21 EUR",
        "15 EUR (un sitio, visto 16/12), 21 EUR",
        "15 EUR (un sitio, 16 de dic), 21 EUR",
        "15 EUR (un sitio, Dec 16), 21 EUR",
        "15 EUR (un sitio, diciembre), 21 EUR",
        "15 EUR (un sitio 2026), 21 EUR",
        "15 EUR (un sitio, read 2026-02-30 10:00), 21 EUR",
        "15 EUR (Un sitio, read 2026-12-16, [oferta](https://example.com/a)), 21 EUR",
        "15 EUR [un sitio, read 2026-12-16], 21 EUR",
        "15 EUR (Kiwi, searched 2026-12-16), 21 EUR",  # one line, one price and one source
    ],
)
def test_a_bracket_followed_by_what_could_be_a_date_refuses_the_price(atlas, amount):
    line = f"{amount} (Virail, searched 2026-12-16)"
    data, report = run(offers(row("Virail", price=amount), museum(line)), atlas)
    [option] = data["options"]
    item = first_item(data)

    assert option["price"] is option["link"] is item["price"] is item["link"] is None
    assert report.count(DATED_AMOUNT) == 2


@pytest.mark.parametrize(
    "amount",
    [
        "90 EUR (3 noches)",
        "14.714 UYU por dos noches (7.357 cada una)",
        "90 EUR (vista al mar, 2 a 4 personas)",
        "90 EUR, del 2027-03-12 al 2027-03-14",  # no bracket
    ],
)
def test_a_bracket_with_no_date_in_it_is_shown(atlas, amount):
    line = f"{amount} (Virail, searched 2026-12-16)"
    data, _ = run(offers(row("Virail", price=amount), museum(line)), atlas)

    assert data["options"][0]["price"] == amount
    assert first_item(data)["price"]["amount"] == amount


@pytest.mark.parametrize(
    "amount",
    [
        "19 EUR [oferta](https://www.viator.com/x), 21 EUR",
        "19 EUR https://kombo.co/en/recap, 21 EUR",
        "19 EUR en _Mozio_, 21 EUR",
    ],
)
def test_a_refused_source_named_by_a_link_or_between_marks_refuses_the_price(atlas, amount):
    line = f"{amount} (Kiwi, searched 2026-12-16)"
    data, report = run(offers(row("Kiwi", price=amount), museum(line)), atlas)

    assert data["options"][0]["price"] is data["options"][0]["link"] is None
    assert first_item(data)["price"] is first_item(data)["link"] is None
    assert report.count("which is not public") == 2
    assert "19 EUR" not in json.dumps(data)


def test_a_refused_source_in_an_address_after_the_line_refuses_the_price(atlas):
    line = "19 EUR (Kiwi, searched 2026-12-16) https://www.viator.com/x"
    data, report = run(offers(items=museum(line)), atlas)

    assert first_item(data)["price"] is first_item(data)["link"] is None
    assert "the price names Viator" in report


def test_the_amount_of_a_row_with_no_date_is_checked_too(atlas):
    data, report = run(offers(row("Virail", price="19 EUR (Kombo)", searched="")), atlas)

    assert data["options"][0]["link"] is None
    assert "the price names Kombo" in report


PNR = "https://example.com/r?pnr=ZX81QP"


@pytest.mark.parametrize(
    ("written", "reported"),
    [
        (
            row("Viator", link=PNR),
            "link of this option dropped, the option stays: the link carries a booking",
        ),
        (
            row("Viator", price="19 EUR ref 40123456789"),
            "price left out, the option stays: has a long number",
        ),
        (
            row("Virail", price="19 EUR ref 40123456789", searched=""),
            "price left out, the option stays: has a long number",
        ),
        (
            row("Viator", link="[reserva QWKRTP](https://example.com/a)"),
            "link of this option dropped, the option stays: has a code shaped like",
        ),
        (
            row("Viator", link="https://ana@example.com/a"),
            "link of this option dropped, the option stays: the link carries a user name",
        ),
    ],
)
def test_a_private_value_on_a_refused_row_is_still_reported(atlas, written, reported):
    data, report = run(offers(written), atlas)
    [option] = data["options"]

    # A public source's row with no date loses its price alone.
    assert option["title"] == "Bus 1" and option["price"] is None
    assert option["link"] == (OFFER if "| Virail |" in written else None)
    assert reported in report.split("Notes (")[0]
    for planted in ("ZX81QP", "40123456789", "QWKRTP"):
        assert planted not in json.dumps(data) and planted not in report


@pytest.mark.parametrize(
    ("link", "reported"),
    [
        ("[reserva QWKRTP](https://example.com/a)", "has a code shaped like"),
        ("https://ana@example.com/a", "the link carries a user name"),
        ("https://example.com/a#pnr=ZX81QP", "the link's fragment carries"),
    ],
)
def test_a_private_value_in_a_link_that_goes_with_its_price_is_reported(atlas, link, reported):
    items = museum("51 EUR (Viator, searched 2026-12-16)", link)
    _, report = run(offers(items=items), atlas)

    assert f"'link' sub-line dropped, its item stays: {reported}" in report
    assert "QWKRTP" not in report and "ZX81QP" not in report


def test_a_private_value_in_the_label_of_a_refused_link_is_reported(atlas):
    link = "[reserva QWKRTP](https://www.viator.com/a)"
    data, report = run(offers(items=museum(link=link)), atlas)

    assert first_item(data)["link"] is None
    assert "has a code shaped like" in report and "QWKRTP" not in report


def test_a_link_that_is_not_published_asks_the_owner_to_approve_nothing(atlas):
    link = "[para Ana](http://example.com/a)"
    items = museum("51 EUR (Viator, searched 2026-12-16)", link)
    _, report = run(offers(row("Viator", link=link), items), atlas)

    assert "Check before sharing" not in report


def test_a_private_address_as_the_source_of_a_dated_price_drops_the_option(atlas):
    data, report = run(offers(row(PNR, price="19 EUR")), atlas)

    assert data["options"] == []
    assert "option dropped (its source): the link carries a booking" in report
    assert "ZX81QP" not in report


DIRECTIONS = (
    "https://www.google.com/maps/dir/?api=1&origin=Lisboa&destination=Sintra&travelmode=transit"
)


def test_a_google_maps_row_with_no_price_keeps_a_directions_link(atlas):
    data, report = run(offers(row("Google Maps", price="", link=DIRECTIONS)), atlas)
    [option] = data["options"]

    assert option["link"] == DIRECTIONS
    assert option["source"] is option["searched"] is None
    assert "source left out, the option stays: source 'Google Maps' is not public" in report


@pytest.mark.parametrize(
    "link",
    [
        "https://maps.app.goo.gl/abc",
        "https://www.google.com/maps/place/Sintra",
        "https://www.google.com/maps/dir/?api=1&origin=Lisboa&destination_place_id=x",
        "https://www.google.com/maps/dir/?origin=Lisboa&destination=Sintra",
        "http://www.google.com/maps/dir/?api=1&origin=Lisboa&destination=Sintra",
        "https://www.google.com/maps/dir/?api=1&origin=Lisboa&destination=Sintra#25+min",
    ],
)
def test_a_google_maps_row_with_another_link_loses_it(atlas, link):
    data, report = run(offers(row("Google Maps", price="", link=link)), atlas)

    assert data["options"][0]["link"] is None
    assert "source and link left out" in report


@pytest.mark.parametrize(("source", "price"), [("Google Maps", "5 EUR"), ("Viator", "")])
def test_a_directions_link_stays_only_on_a_google_maps_row_with_no_price(atlas, source, price):
    data, _ = run(offers(row(source, price=price, link=DIRECTIONS)), atlas)

    assert data["options"][0]["link"] is None


def test_a_kept_directions_link_has_no_label(atlas):
    written = row("Google Maps", price="", link=f"[25 min, 12 km]({DIRECTIONS})")
    data, _ = run(offers(written), atlas)
    [option] = data["options"]

    assert option["link"] == DIRECTIONS and option["link_label"] is None
    assert "25 min" not in json.dumps(data)


def test_a_private_label_on_a_kept_directions_link_is_reported(atlas):
    written = row("Google Maps", price="", link=f"[reserva QWKRTP]({DIRECTIONS})")
    data, report = run(offers(written), atlas)

    assert data["options"][0]["link"] == DIRECTIONS
    assert "link label dropped, the link stays: has a code shaped like" in report
    assert "QWKRTP" not in report


@pytest.mark.parametrize(
    "amount",
    [
        "12 EUR [Kom](https://example.com)bo, 21 EUR",
        "12 EUR Google [Maps](https://example.com), 21 EUR",
        "15 EUR https://maps.app.goo.gl/abc, 21 EUR",
        "15 EUR maps.app.goo.gl/abc, 21 EUR",
        "15 EUR [ver](https://maps.google.es/x), 21 EUR",
        "15 EUR https://www.google.com.uy/maps/place/x, 21 EUR",
        "15 EUR https://goo.gl/maps/abc, 21 EUR",
    ],
)
def test_a_refused_source_split_by_a_link_or_named_by_a_maps_address(atlas, amount):
    line = f"{amount} (Virail, searched 2026-12-16)"
    data, report = run(offers(row("Virail", price=amount), museum(line)), atlas)
    [option] = data["options"]
    item = first_item(data)

    assert option["price"] is option["link"] is item["price"] is item["link"] is None
    assert report.count("which is not public") == 2


def test_a_maps_link_in_the_link_field_of_a_public_row_still_passes(atlas):
    link = "https://maps.app.goo.gl/abc"
    data, _ = run(offers(row("Virail", link=link), museum(link=link)), atlas)

    assert data["options"][0]["link"] == first_item(data)["link"] == link


# ---------------------------------------------------------------------------------------
# What the trip file says and the script cannot read
# ---------------------------------------------------------------------------------------


def test_the_filled_template_gives_the_site_no_line_about_what_cannot_be_read(atlas):
    _, report = run(filled_template(), atlas)

    assert report.splitlines() == [
        "Left out for privacy: nothing.",
        "Notes (2):",
        "  names checked for: Ana, Luis",
        f"  {SHOWS_NO_QUESTION}",
    ]


@pytest.mark.parametrize(
    "line", ["### Day 2: 2027-03-13", "Day 2, 2027-03-13", "* [ferry] Cruce", "  - hotel: Casa B"]
)
def test_a_day_with_a_line_that_is_not_read_stops_the_site(atlas, line):
    price = "  - price: 59 EUR (Ferryhopper, searched 2026-12-16)"
    days = (
        f"### Day 1, 2027-03-12\n\n- [bus] Uno\n{line}\n{price}\n\n"
        "### Day 3, 2027-03-14\n\n- [bus] Tres\n"
    )
    text = trip(LISBOA_STOP, days=days)

    with pytest.raises(Unreadable, match=f"line {text.splitlines().index(line) + 1}: "):
        build(text, atlas)


def test_an_extra_cell_never_shows_the_private_verdict_as_a_title(atlas):
    rows = "| bus | extra | 51 EUR | Kiwi | 2026-12-16 | x | caro, no le digas a nadie | Bus 1 |\n"
    data, report = run(offers(rows + row("Kiwi")), atlas)

    assert [option["title"] for option in data["options"]] == ["Bus 1"]
    assert "nadie" not in json.dumps(data) and "nadie" not in report
    assert report.count("a row with 8 cells") == 1


def test_a_mistyped_lodging_heading_does_not_put_its_rows_under_flights(atlas):
    table = (
        "| Place | Price | Source | Searched | Page |\n|---|---|---|---|---|\n"
        "| x | 51 EUR | Kiwi | 2026-12-16 | {} |\n\n"
    )
    text = trip(LISBOA_STOP).replace(
        "## Page",
        f"## Flights\n\n{table.format('Vuelo')}##Lodging\n\n{table.format('Hotel')}## Page",
    )
    data, report = run(text, atlas)

    assert [option["title"] for option in data["options"]] == ["Vuelo"]
    assert report.count("it looks like '## Lodging'") == 1


SIX_STOPS = (
    LISBOA_STOP + "| Sintra | 2027-03-14 | 1 | train | 38.80, -9.38 | |\n"
    "| Porto | 2027-03-15 | 2 | train | 41.15, -8.61 | |\n"
)
IN_PORTO = "### Day 5, 2027-03-16\n\n- [bus] Traslado\n"
PORTO = "| Porto | 2027-03-15 | 2 | train | 41.15, -8.61 | |"
UNUSABLE_STOPS = [
    ("| Porto | 2027-03-15 | 2 | train | 41.15, -8.61 |", "a row with 5 cells"),
    ("Porto | 2027-03-15 | 2 | train | 41.15, -8.61 | |", "does not start with one"),
    ("| Porto | 15/3 | 2 | train | 41.15, -8.61 | |", "Arrive is not a yyyy-mm-dd date"),
    ("| Porto | **2027-03-15** | 2 | train | 41.15, -8.61 | |", "Arrive is not a yyyy-mm-dd date"),
    ("| Porto | 2027-03-15 | 2 | train | cerca de Lisboa | |", "Coordinates is not 'lat, lon'"),
    ("| Porto | 2027-03-15 | 2 | tuktuk | 41.15, -8.61 | |", "By is not one of flight, train, bus"),
    ("| | 2027-03-15 | 2 | train | 41.15, -8.61 | |", "Stop is empty or refused"),
    ("| Casa en Calle Falsa 1234 | 2027-03-15 | 2 | car | 41.15, -8.61 | |", "refused by the priv"),
]


@pytest.mark.parametrize("days", [IN_PORTO, ""])
@pytest.mark.parametrize(("porto", "cause"), UNUSABLE_STOPS)
def test_a_row_of_the_stops_that_cannot_be_used_stops_the_site(atlas, porto, cause, days):
    text = trip(SIX_STOPS, days=days)
    data, _ = run(text, atlas)
    assert [stop["id"] for stop in data["stops"]] == ["lisboa", "sintra", "porto"]
    assert [day["stop"] for day in data["days"]] == ["porto"] * bool(days)

    text = text.replace(PORTO, porto)
    number = text.splitlines().index(porto) + 1
    with pytest.raises(Unreadable, match=rf"line {number}: .*{cause}") as error:
        build(text, atlas)
    said = str(error.value)
    assert not [name for name in ("Porto", "Falsa", "tuktuk", "cerca") if name in said]


WRONG_CURRENCIES = [
    ("Currency: XYZ", "'XYZ' is not a currency the page knows"),
    ("- Currency: EUR", "this currency line is not written as it is read"),
    ("Currency: EUR\nCurrency: USD", "a second Currency: line says USD"),
]


@pytest.mark.parametrize(("currency", "said"), WRONG_CURRENCIES)
@pytest.mark.parametrize(("porto", "cause"), UNUSABLE_STOPS[:3])
def test_one_run_lists_a_wrong_currency_and_the_bad_rows_of_the_stops(
    atlas, currency, said, porto, cause
):
    text = trip(SIX_STOPS, more=f"{currency}\n").replace(PORTO, porto)
    number = text.splitlines().index(porto) + 1

    with pytest.raises(Unreadable, match=rf"line {number}: .*{cause}") as error:
        build(text, atlas)

    assert said in str(error.value)


@pytest.mark.parametrize(("currency", "said"), WRONG_CURRENCIES)
@pytest.mark.parametrize("stops", [SIX_STOPS, ""], ids=["stops", "no stop"])
def test_a_wrong_currency_with_nothing_else_wrong_is_the_error_it_was(atlas, currency, said, stops):
    with pytest.raises(CurrencyUnknown) as error:
        build(trip(stops, more=f"{currency}\n"), atlas)

    assert said in str(error.value) and str(error.value).startswith("line ")


def test_a_row_of_the_stops_under_a_blank_line_and_an_empty_row_stops_the_site(atlas):
    text = trip(SIX_STOPS.replace(PORTO, f"\n| | | | | | |\n{PORTO}"))
    number = text.splitlines().index("| | | | | | |") + 1

    with pytest.raises(Unreadable, match=rf"line {number}: a table with no '\|---\|' line"):
        build(text, atlas)


@pytest.mark.parametrize(
    ("written", "dates", "said"),
    [
        (
            "2027-03-12 to 2027-03-20 (<fixed | flexible by N days>)",
            {"start": "2027-03-12", "end": "2027-03-20"},
            "the remark after the dates is still a '<...>': fill it in or take it out",
        ),
        (
            "2027-03-12 to <to>",
            {"start": None, "end": None},
            "Dates has a date and a '<...>', so no date is read from it: fill it in or take it out",
        ),
    ],
)
def test_dates_with_a_placeholder_give_the_site_one_line(atlas, written, dates, said):
    text = trip(LISBOA_STOP).replace("2027-03-12 to 2027-03-20 (fixed)", written)

    data, report = run(text, atlas)

    assert data["dates"] == dates
    number = text.splitlines().index(f"- **Dates:** {written}") + 1
    lines = [line.strip() for line in report.splitlines() if f"line {number}:" in line]
    assert lines == [f"line {number}: {said}"]


def test_one_run_lists_the_problems_of_the_stops_and_of_the_plan(atlas, tmp_path, capsys):
    text = trip(SIX_STOPS, days=f"{IN_PORTO}* [bus] Otro\n")
    text = text.replace("38.80, -9.38", "cerca").replace("| 2027-03-15 |", "| 15/3 |")
    lines = text.splitlines()
    sintra = next(n for n, line in enumerate(lines, 1) if "Sintra" in line)
    file, out, page = tmp_path / "x.md", tmp_path / "x.json", tmp_path / "x.html"
    file.write_text(text, encoding="utf-8")
    page.write_text("old page", encoding="utf-8")

    status = main([str(file), "--atlas", str(atlas), "--out", str(out), "--html-out", str(page)])

    err = capsys.readouterr().err
    assert status == 2 and not out.exists() and page.read_text(encoding="utf-8") == "old page"
    assert f"{page} is from an earlier run" in err and f"{out} is from" not in err
    for number in (lines.index("* [bus] Otro") + 1, sintra, sintra + 1):
        assert f"  line {number}: " in err


def test_a_file_with_no_page_section_says_what_is_wrong_with_its_plan_too(atlas):
    text = trip(LISBOA_STOP, days="* [bus] Otro\n").replace("## Page", "## Otra")

    with pytest.raises(Unreadable, match="(?s)has no '## Page' section.*above the first day"):
        build(text, atlas)


WAYPOINT_TABLE = """| Place | Coordinates | Kind | Between |
|---|---|---|---|
| Belém | 38.69, -9.21 | visit | |
"""


@pytest.mark.parametrize(
    "below",
    [
        "",
        f"### Waypoints\n\nAeropuertos y visitas.\n\n{WAYPOINT_TABLE}",
        f"### Waypoints\n\nUna línea.\nOtra: ida | vuelta\n\nY otra.\n\n{WAYPOINT_TABLE}",
        "## Plan B (descartado)\n\nEl segundo día, el ferry de las diez.\n",
        f"## Plan B (descartado)\n\nOtros lugares.\n\n{WAYPOINT_TABLE}",
        "### Decided\n\n- auto\n- tren\n",
        "## Lodging\n\nHotel.\n\n## Research notes\n\n| a | b | c |\n| 1 | 2 | 3 |\n",
        "### Norte\n\nTexto.\n",
    ],
)
def test_a_heading_below_the_whole_stops_table_never_stops_the_site(atlas, below):
    text = trip(SIX_STOPS, days=IN_PORTO).partition("\n### Waypoints")[0]
    data, _ = run(f"{text}\n{below}", atlas)

    assert [stop["id"] for stop in data["stops"]] == ["lisboa", "sintra", "porto"]
    assert data["days"][0]["stop"] == "porto"


@pytest.mark.parametrize(
    "heading", ["### Decided", "### Waypoints", "## Lodging", "## Plan B", "# X"]
)
@pytest.mark.parametrize(
    "between", ["", "\n", "\n- auto\n- tren\n\n", "\nUna.\n\nDos.\n\nTres.\n\n"]
)
def test_a_heading_with_a_row_of_the_stops_below_it_stops_the_site(atlas, heading, between):
    text = trip(SIX_STOPS, days=IN_PORTO).replace(PORTO, f"{heading}\n{between}{PORTO}")

    number = text.splitlines().index(heading) + 1
    with pytest.raises(Unreadable, match=f"line {number}: a heading inside '### Stops'"):
        build(text, atlas)


@pytest.mark.parametrize("text", ["", "Una línea.\n\n"])
@pytest.mark.parametrize(
    "headings", [("### Norte", "### Sur"), ("### Decided", "### Waypoints"), ("# X", "## Lodging")]
)
def test_every_heading_above_a_row_of_the_stops_is_named_in_one_run(atlas, headings, text):
    between = "".join(f"{heading}\n\n{text}" for heading in headings)
    text = trip(SIX_STOPS, days=IN_PORTO).replace(PORTO, f"{between}{PORTO}")

    with pytest.raises(Unreadable) as error:
        build(text, atlas)
    lines = text.splitlines()
    assert [number for number, _ in error.value.problems] == [lines.index(h) + 1 for h in headings]


@pytest.mark.parametrize("given", ["", ".", "/"])
def test_a_folder_given_as_the_trip_is_no_such_trip_file(given, capsys):
    assert main([given]) == 2

    assert "no such trip file" in capsys.readouterr().err


@pytest.mark.parametrize("options", [[], ["--json"], ["--check"], ["--check", "--json"]])
def test_a_refused_run_names_every_file_of_an_earlier_one(atlas, tmp_path, capsys, options):
    file = tmp_path / "x.md"
    file.write_text(trip(LISBOA_STOP, days="* [bus] Otro\n"), encoding="utf-8")
    page, data, *_ = default_paths(file)
    for old in (page, data):
        old.write_text("old", encoding="utf-8")

    assert main([str(file), "--atlas", str(atlas), *options]) == 2

    err = capsys.readouterr().err
    for old in (page, data):
        assert f"{old} is from an earlier run" in err and old.read_text(encoding="utf-8") == "old"


@pytest.mark.parametrize("hashes", ["#", "##", "###", "####"])
@pytest.mark.parametrize(
    "name", ["Norte", "Decided", "Waypoints", "Stops", "Vote norte", "Lodging", "Tips", "Page"]
)
def test_after_a_heading_at_any_row_the_stops_are_whole_or_the_site_stops(atlas, hashes, name):
    lines = trip(SIX_STOPS, days=IN_PORTO).splitlines()
    whole, _ = run("\n".join(lines), atlas)
    start = lines.index("### Stops")
    for at in range(start + 1, lines.index("### Waypoints") + 1):
        for gap in ([], [""]):
            text = "\n".join([*lines[:at], *gap, f"{hashes} {name}", *gap, *lines[at:]]) + "\n"
            where = f"{hashes} {name} at line {at + 1}"
            try:
                data, _ = run(text, atlas)
            except Unreadable as error:
                assert all(number for number, _ in error.problems), where
            except trip_site.PageMissing as error:
                assert "has no stop" in str(error), where  # it is above the whole table
            else:
                same = [data[key] == whole[key] for key in ("stops", "days", "map")]
                assert all(same), where


def test_a_text_with_a_pipe_under_the_stops_that_touches_no_table_is_only_reported(atlas):
    text = trip(f"{SIX_STOPS}\nHorarios: ida | vuelta\n", days=IN_PORTO)
    data, report = run(text, atlas)

    assert len(data["stops"]) == 3
    assert f"line {text.splitlines().index('Horarios: ida | vuelta') + 1}: " in report


@pytest.mark.parametrize(
    ("old", "new", "cause"),
    [
        ("## Page", "## Pages", "it looks like '## Page'"),
        ("## Page", "##Page", "it looks like '## Page'"),
    ],
)
def test_a_run_that_stops_for_the_page_section_says_the_cause(atlas, old, new, cause):
    text = trip("| Lisboa | 2027-03-12 | 2 | flight | 38.71, -9.14 | |\n").replace(old, new)

    with pytest.raises(trip_site.PageMissing, match=cause):
        build(text, atlas)


def test_a_mistyped_page_column_is_the_reason_an_option_is_not_on_the_site(atlas):
    text = offers(row("Kiwi")).replace("| Page |", "| Pages |")
    assert text != offers(row("Kiwi"))
    data, report = run(text, atlas)

    assert data["options"] == []
    assert report.count("almost like 'Page'") == 1


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ("| Coordinates |", "| Coordinate |", "no column named Coordinates"),
        ("| Stop | Arrive |", "| Donde | Llegada |", "no column named Stop, Arrive"),
    ],
)
def test_a_run_that_stops_for_the_stops_columns_says_which(atlas, old, new, said):
    text = trip(LISBOA_STOP).replace(old, new, 1)

    with pytest.raises(Unreadable, match=said):
        build(text, atlas)


def test_the_columns_of_the_waypoints_are_checked(atlas):
    text = trip(LISBOA_STOP) + (
        "\n### Waypoints\n\n| Place | Coordinates | Tipo | Between |\n|---|---|---|---|\n"
        "| Sintra | 38.80, -9.38 | sight | |\n"
    )
    _, report = run(text, atlas)

    assert report.count("no 'Kind' column") == 1


LESSER_HEADINGS = ["# Route", "# Tips", "##Open questions", "##Lodging", "  ## Budget", "# Pages"]


@pytest.mark.parametrize("heading", LESSER_HEADINGS)
def test_a_section_name_inside_page_never_puts_the_open_questions_on_the_site(atlas, heading):
    text = trip(LISBOA_STOP).replace(
        "## Page", "## Open questions\n\n- [ ] Algo entre nosotros\n\n## Page"
    )
    data, _ = run(f"{text}\n{heading}\n\n### To decide\n\n#### Nota\n", atlas)

    assert "entre nosotros" not in json.dumps(data, ensure_ascii=False)


@pytest.mark.parametrize("heading", LESSER_HEADINGS)
def test_a_section_name_inside_page_does_not_hide_the_private_words(atlas, heading):
    more = f"{heading}\n\nPrivate words: Zutano\n"
    items = "- [bus] Traslado\n  - note: Pasa a buscarnos Zutano.\n"
    _, report = run(offers(items=items, more=more), atlas)

    assert "names checked for: Zutano, Ana, Luis" in report
    assert "a note holds 'Zutano'" in report


@pytest.mark.parametrize("heading", ["# Route", "##Preferences"])
def test_a_section_name_inside_basics_does_not_hide_the_travellers(atlas, heading):
    text = trip(LISBOA_STOP).replace("- **Travellers:**", f"{heading}\n\n- **Travellers:**")

    assert "names checked for: Ana, Luis" in run(text, atlas)[1]


def test_a_section_name_inside_tips_is_reported_once(atlas):
    text = trip(LISBOA_STOP).replace(
        "## Page", "## Tips\n\n### Plata\n\n- Uno\n\n##Budget\n\n- Dos\n\n## Page"
    )
    _, report = run(text, atlas)

    number = text.splitlines().index("##Budget") + 1
    assert report.count(f"line {number}: ") == 1


@pytest.mark.parametrize("heading", ["##Page", "# Page", " ## Page"])
def test_a_mistyped_page_heading_below_the_tips_is_named(atlas, heading):
    text = trip(LISBOA_STOP).replace("## Page", f"## Tips\n\n### Plata\n\n- Uno\n\n{heading}")

    with pytest.raises(trip_site.PageMissing, match="it looks like '## Page'"):
        build(text, atlas)


def test_a_stops_table_with_no_separator_stops_the_page(atlas):
    text = trip(LISBOA_STOP * 2).replace("|---|---|---|---|---|---|\n", "", 1)

    with pytest.raises(Unreadable, match=r"a table with no '\|---\|' line"):
        build(text, atlas)


@pytest.mark.parametrize(
    "tail",
    [
        "## Open Questions\n\n- [ ] nota\n",
        "## Flights\n\n## Open question\n\n- [ ] nota\n",
        "## Tips\n\n## Open Questions\n\n- [ ] nota\n",
    ],
)
def test_a_mistyped_open_questions_heading_that_cuts_a_section_is_reported(atlas, tail):
    _, report = build(trip(LISBOA_STOP) + "\n" + tail, atlas)

    assert [note for note in report.notes if "it looks like '## Open questions'" in note]


def test_a_name_behind_a_semicolon_inside_a_placeholder_is_still_checked(atlas):
    more = "Private words: <names or words, comma-separated>\n\n### Decided\n\n- Vamos con Ana.\n"
    text = trip(LISBOA_STOP, more=more).replace("2 adultos; Ana y Luis", "<2 adultos; 40> Ana; Bea")

    _, _, report = public(text, atlas)

    assert "names checked for: Bea, Ana" in report.notes
    assert "traveller's name" in warnings(report)


@pytest.mark.parametrize(
    "travellers", ["<Ana>", "2 adultos\n- **Travellers:** <Ana>"], ids=["once", "twice"]
)
def test_a_travellers_warning_never_says_nothing_is_checked_beside_a_checked_name(
    atlas, travellers
):
    text = trip(LISBOA_STOP).replace("2 adultos; Ana y Luis", travellers)

    _, _, report = public(text, atlas)

    said = warnings(report)
    assert ONLY_PLACEHOLDERS in said
    assert "is checked for" not in said.replace(ONLY_PLACEHOLDERS, "")
    assert "no name was found" not in said


def test_a_checkbox_under_to_decide_is_a_question_without_its_box(atlas):
    more = (
        "### To decide\n\n- [ ] ¿Playa o monte?\n- [] ¿Tren o bus?\n"
        "- [ ] **Auto:** ¿hace falta?\n- [ ]\n"
    )

    data, _, _ = public(trip(LISBOA_STOP, more=more), atlas)

    assert data["questions"] == [
        {"title": None, "text": "¿Playa o monte?"},
        {"title": None, "text": "¿Tren o bus?"},
        {"title": "Auto", "text": "¿hace falta?"},
    ]


@pytest.mark.parametrize("done", ["[x] ¿Ya resuelto?", "[X] ¿Ya resuelto?", "[x]"])
def test_a_question_marked_done_is_left_out_and_said(atlas, done):
    data, out, report = public(trip(LISBOA_STOP, more=f"### To decide\n\n- {done}\n"), atlas)

    assert data["questions"] == []
    assert "resuelto" not in out
    assert [note for note in report.notes if "marked done" in note]
    assert not [note for note in report.notes if "resuelto" in note]


def test_a_link_at_the_start_of_a_question_is_not_a_box(atlas):
    more = "### To decide\n\n- [x](https://ejemplo.test/) ¿o la otra?\n"

    data, _, report = public(trip(LISBOA_STOP, more=more), atlas)

    assert [card["text"] for card in data["questions"]] == ["x ¿o la otra?"]
    assert not [note for note in report.notes if "marked done" in note]


def test_questions_all_left_out_for_privacy_are_not_asked_to_be_written(atlas):
    more = "### To decide\n\n- ¿Pagamos con 4111 1111 1111 1111?\n"

    _, report = build(trip(LISBOA_STOP, more=more), atlas)

    notes = "\n".join(report.notes)
    assert "every one under '### To decide' is left out" in notes
    assert "write them under" not in notes


@pytest.mark.parametrize(
    "label",
    ["**Open questions**", "Open questions:", "__Open question__", "**Research notes:**"],
)
def test_a_label_named_as_a_section_ends_the_questions_shown(atlas, label):
    more = (
        f"### To decide\n\n- ¿Playa o monte?\n\n{label}\n\n- preguntar a la tía\n\n"
        "### To decide\n\n- ¿Tren o bus?\n"
    )

    data, out, report = public(trip(LISBOA_STOP, more=more), atlas)

    assert [card["text"] for card in data["questions"]] == ["¿Playa o monte?", "¿Tren o bus?"]
    assert "preguntar" not in out
    assert len([note for note in report.notes if "a section's name" in note]) == 1


def test_a_label_of_the_owners_own_keeps_the_questions_under_it(atlas):
    more = "### To decide\n\nPara los chicos:\n\n- ¿Playa o monte?\n"

    data, _, _ = public(trip(LISBOA_STOP, more=more), atlas)

    assert [card["text"] for card in data["questions"]] == ["¿Playa o monte?"]
