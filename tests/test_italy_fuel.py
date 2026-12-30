"""What the fuel price reader returns. Every file is stubbed: no test reaches a network.

The stations and prices are invented.
"""

import http.server
import threading
from datetime import date
from pathlib import Path

import italy_fuel
import pytest
from italy_fuel import (
    BASE,
    PRICE_COLUMNS,
    PRICES_FILE,
    STATION_COLUMNS,
    STATIONS_FILE,
    DayCache,
    SourceError,
    fuel_report,
)

EXTRACTED = "2027-03-09"
FRESH = "09/03/2027 07:00:00"


def station(ident: str, town: str = "SIENA", province: str = "SI", kind: str = "Stradale") -> str:
    return f"{ident}|Operator {ident}|Brand {ident}|{kind}|Name {ident}|Via Finta {ident}|{town}|{province}|43.3|11.3"  # noqa: E501


def price(ident: str, value: float, fuel: str = "Benzina", is_self: str = "1", when: str = FRESH):
    return f"{ident}|{fuel}|{value}|{is_self}|{when}"


def file(columns: tuple[str, ...], lines: list[str], extracted: str = EXTRACTED) -> bytes:
    return "\n".join([f"Estrazione del {extracted}", "|".join(columns), *lines]).encode()


# Enough stations around the country that the national median is about 1.90.
ELSEWHERE = [station(f"9{n}", town="ROMA", province="RM") for n in range(9)]
ELSEWHERE_PRICES = [price(f"9{n}", 1.90) for n in range(9)]


class Files:
    def __init__(self, stations: list[str], prices: list[str], extracted: str = EXTRACTED) -> None:
        self.answers = {
            f"{BASE}/{STATIONS_FILE}": file(STATION_COLUMNS, ELSEWHERE + stations, extracted),
            f"{BASE}/{PRICES_FILE}": file(PRICE_COLUMNS, ELSEWHERE_PRICES + prices, extracted),
        }
        self.asked: list[str] = []

    def get(self, url: str, timeout: float) -> bytes:
        self.asked.append(url)
        answer = self.answers[url]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def cache(self, root: Path, today: date = date(2027, 3, 10)) -> DayCache:
        return DayCache(get=self.get, today=lambda: today, root=root)


def report(tmp_path: Path, stations: list[str], prices: list[str], **area: str) -> dict:
    return fuel_report(Files(stations, prices).cache(tmp_path), area.get("municipality"),
                       area.get("province"))  # fmt: skip


def test_typical_is_the_median_and_cheapest_names_brand_and_address(tmp_path: Path) -> None:
    stations = [station("1"), station("2"), station("3")]
    prices = [price("1", 1.80), price("2", 1.85), price("3", 1.95)]
    answer = report(tmp_path, stations, prices, municipality="Siena")
    road = answer["fuels"]["Benzina"]["self_service"]["road"]
    assert road["stations"] == 3
    assert road["typical"] == 1.85
    assert road["cheapest"]["price"] == 1.80
    assert road["cheapest"]["brand"] == "Brand 1"
    assert road["cheapest"]["address"] == "Via Finta 1"
    assert answer["extracted"] == EXTRACTED
    assert "IODL 2.0" in answer["attribution"]


def test_no_answer_names_the_operator(tmp_path: Path) -> None:
    answer = report(tmp_path, [station("1")], [price("1", 1.80)], municipality="Siena")
    assert "Operator 1" not in str(answer)


def test_self_service_served_and_motorway_are_apart(tmp_path: Path) -> None:
    stations = [station("1"), station("2", kind="Autostradale")]
    prices = [price("1", 1.80), price("1", 2.00, is_self="0"), price("2", 2.05)]
    fuel = report(tmp_path, stations, prices, municipality="Siena")["fuels"]["Benzina"]
    assert fuel["self_service"]["road"]["typical"] == 1.80
    assert fuel["served"]["road"]["typical"] == 2.00
    assert fuel["self_service"]["motorway"]["typical"] == 2.05
    assert fuel["served"]["motorway"] is None


def test_stale_and_absurd_prices_are_left_out_and_counted(tmp_path: Path) -> None:
    stations = [station("1"), station("2"), station("3")]
    prices = [
        price("1", 1.80),
        price("2", 1.70, when="01/01/2027 07:00:00"),
        price("3", 0.10),
    ]
    answer = report(tmp_path, stations, prices, municipality="Siena")
    assert answer["fuels"]["Benzina"]["self_service"]["road"]["stations"] == 1
    assert answer["dropped"] == {
        "stale": 1,
        "absurd": 1,
        "price_unreadable": 0,
        "station_row_unreadable": 0,
    }


def test_branded_products_are_counted_apart(tmp_path: Path) -> None:
    prices = [price("1", 1.80), price("1", 2.20, fuel="Blue Diesel")]
    answer = report(tmp_path, [station("1")], prices, municipality="Siena")
    assert answer["other_products"] == 1
    assert "Blue Diesel" not in answer["fuels"]


def test_a_province_by_name_or_code(tmp_path: Path) -> None:
    stations = [station("1"), station("2", town="POGGIBONSI")]
    prices = [price("1", 1.80), price("2", 1.84)]
    by_name = report(tmp_path, stations, prices, province="Siena")
    by_code = report(tmp_path, stations, prices, province="si")
    assert by_name["stations"] == by_code["stations"] == 2


def test_a_station_row_that_cannot_be_placed_is_said_in_coverage(tmp_path: Path) -> None:
    # A separator inside the coordinates: the field third from the end is no province code.
    unplaceable = station("2").replace("|43.3|", "|43|3|")
    answer = report(tmp_path, [station("1"), unplaceable], [price("1", 1.8), price("2", 1.7)],
                    municipality="Siena")  # fmt: skip
    assert answer["file_problems"]["station_rows_unreadable"] == 1
    assert answer["file_problems"]["station_rows_placed_anyway"] == 0
    assert answer["file_problems"]["prices_in_no_area"] == 1
    assert any("one of them may be in this one" in note for note in answer["coverage"])


def test_a_broken_station_row_is_still_placed_and_its_prices_said(tmp_path: Path) -> None:
    ragged = station("2").replace("Via Finta 2", "Via | Finta")
    answer = report(tmp_path, [station("1"), ragged], [price("1", 1.8), price("2", 1.7)],
                    municipality="Siena")  # fmt: skip
    assert answer["dropped"]["station_row_unreadable"] == 1
    assert answer["file_problems"]["station_rows_placed_anyway"] == 1
    assert any("a cheaper station may be missing" in note for note in answer["coverage"])
    elsewhere = report(tmp_path, [station("1"), ragged], [price("1", 1.8), price("2", 1.7)],
                       municipality="Roma")  # fmt: skip
    assert elsewhere["dropped"]["station_row_unreadable"] == 0


def test_an_unreadable_price_row_is_counted_in_its_area_not_read_as_served(
    tmp_path: Path,
) -> None:
    prices = [price("1", 1.80), price("1", 1.99, is_self="2"), price("1", 1.85, fuel="Gasolio",
              when="not a date")]  # fmt: skip
    answer = report(tmp_path, [station("1")], prices, municipality="Siena")
    assert answer["dropped"]["price_unreadable"] == 2
    assert answer["fuels"]["Benzina"]["served"]["road"] is None
    assert any("2 price rows of stations" in note for note in answer["coverage"])


def test_most_prices_unreadable_is_an_error(tmp_path: Path) -> None:
    files = Files([station("1")], [])
    files.answers[f"{BASE}/{PRICES_FILE}"] = file(
        PRICE_COLUMNS, [price("1", 1.8, is_self="x")] * 3 + [price("1", 1.8)]
    )
    with pytest.raises(SourceError, match="3 of 4 prices are unreadable"):
        fuel_report(files.cache(tmp_path), "Siena", None)


def test_most_station_rows_broken_is_an_error(tmp_path: Path) -> None:
    files = Files([], [])
    broken = [station(str(n)).replace("Via Finta", "Via | Finta") for n in range(30)]
    files.answers[f"{BASE}/{STATIONS_FILE}"] = file(STATION_COLUMNS, ELSEWHERE + broken)
    with pytest.raises(SourceError, match="30 of 39 rows cannot be split"):
        fuel_report(files.cache(tmp_path), "Siena", None)


def test_an_old_extraction_is_said(tmp_path: Path) -> None:
    files = Files([station("1")], [price("1", 1.8)])
    answer = fuel_report(files.cache(tmp_path, date(2027, 3, 20)), "Siena", None)
    assert any("may have stopped updating" in note for note in answer["coverage"])
    fresh = fuel_report(files.cache(tmp_path / "b", date(2027, 3, 10)), "Siena", None)
    assert not any("may have stopped updating" in note for note in fresh["coverage"])


def test_a_file_older_than_the_day_can_have_is_said_and_not_kept(tmp_path: Path) -> None:
    files = Files([station("1")], [price("1", 1.8)], extracted="2027-03-08")
    answer = fuel_report(files.cache(tmp_path, date(2027, 3, 10)), "Siena", None)
    assert any("not yet of 2027-03-09" in note for note in answer["coverage"])
    fuel_report(files.cache(tmp_path, date(2027, 3, 10)), "Siena", None)
    assert len(files.asked) == 4
    assert list(tmp_path.iterdir()) == []


def test_an_area_whose_only_prices_are_unreadable_does_not_read_as_no_station(
    tmp_path: Path,
) -> None:
    answer = report(tmp_path, [station("1")], [price("1", 1.8, is_self="2")],
                    municipality="Siena")  # fmt: skip
    assert answer["stations"] == 0
    assert "has stations whose prices could not be read" in answer["coverage"][0]
    assert not any("No station with prices" in note for note in answer["coverage"])
    broken = station("1").replace("Via Finta 1", "Via | Finta")
    only_broken = report(tmp_path, [broken], [price("1", 1.8)], municipality="Siena")
    assert "has stations whose prices could not be read" in only_broken["coverage"][0]


def test_a_price_row_with_a_separator_inside_is_counted_in_its_area(tmp_path: Path) -> None:
    stations = [station("1"), station("2")]
    prices = [price("1", 1.90), price("2", 1.70) + "|extra"]
    answer = report(tmp_path, stations, prices, municipality="Siena")
    assert answer["fuels"]["Benzina"]["self_service"]["road"]["cheapest"]["price"] == 1.90
    assert answer["dropped"]["price_unreadable"] == 1
    assert answer["file_problems"]["price_rows_unreadable"] == 1
    assert any("a cheaper station may be missing" in note for note in answer["coverage"])


def test_a_price_14_days_old_is_kept_and_15_days_old_is_dropped(tmp_path: Path) -> None:
    # The extraction is of 2027-03-09.
    prices = [price("1", 1.80, when="23/02/2027 07:00:00"), price("2", 1.70,
              when="22/02/2027 23:00:00")]  # fmt: skip
    answer = report(tmp_path, [station("1"), station("2")], prices, municipality="Siena")
    road = answer["fuels"]["Benzina"]["self_service"]["road"]
    assert road["stations"] == 1
    assert road["cheapest"]["price"] == 1.80
    assert answer["dropped"]["stale"] == 1


@pytest.mark.parametrize(
    ("value", "kept"),
    [(0.96, True), (0.94, False), (3.79, True), (3.81, False)],
)
def test_the_absurd_bounds_are_half_and_twice_the_national_median(
    tmp_path: Path, value: float, kept: bool
) -> None:
    # The national median of self-service petrol is 1.90: bounds 0.95 and 3.80.
    answer = report(tmp_path, [station("1")], [price("1", value)], municipality="Siena")
    assert (answer["fuels"]["Benzina"]["self_service"]["road"] is not None) is kept
    assert answer["dropped"]["absurd"] == (0 if kept else 1)


def test_stale_prices_do_not_move_the_national_median(tmp_path: Path) -> None:
    # Twenty stale prices at 0.80 would pull the median to 0.80, and 1.70 would then be above
    # twice it; read without them, the median stays 1.90.
    elsewhere = [station(f"8{n:02d}", town="ROMA", province="RM") for n in range(20)]
    stale = [price(f"8{n:02d}", 0.80, when="01/01/2026 07:00:00") for n in range(20)]
    answer = report(tmp_path, [station("1"), *elsewhere], [price("1", 1.70), *stale],
                    municipality="Siena")  # fmt: skip
    assert answer["fuels"]["Benzina"]["self_service"]["road"]["typical"] == 1.70
    assert answer["dropped"]["absurd"] == 0


def test_a_page_that_is_not_the_file_is_an_error_and_not_kept(tmp_path: Path) -> None:
    files = Files([station("1")], [price("1", 1.8)])
    files.answers[f"{BASE}/{PRICES_FILE}"] = b"<html>Manutenzione</html>"
    with pytest.raises(SourceError, match="no 'Estrazione del' line"):
        fuel_report(files.cache(tmp_path), "Siena", None)
    assert not any(tmp_path.rglob(PRICES_FILE))
    files.answers[f"{BASE}/{PRICES_FILE}"] = file(PRICE_COLUMNS, ELSEWHERE_PRICES)
    fuel_report(files.cache(tmp_path), "Siena", None)
    assert files.asked.count(f"{BASE}/{PRICES_FILE}") == 2


def test_a_file_with_no_rows_is_an_error(tmp_path: Path) -> None:
    files = Files([station("1")], [price("1", 1.8)])
    files.answers[f"{BASE}/{PRICES_FILE}"] = file(PRICE_COLUMNS, [])
    with pytest.raises(SourceError, match="no rows"):
        fuel_report(files.cache(tmp_path), "Siena", None)


def test_a_redirect_is_refused_not_followed() -> None:
    elsewhere_hit: list[str] = []

    class Elsewhere(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            elsewhere_hit.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    target = http.server.HTTPServer(("127.0.0.1", 0), Elsewhere)

    class Redirecting(Elsewhere):
        def do_GET(self) -> None:  # noqa: N802
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target.server_port}/x")
            self.end_headers()

    origin = http.server.HTTPServer(("127.0.0.1", 0), Redirecting)
    for server in (target, origin):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(SourceError, match="redirects are not followed"):
            italy_fuel.http_get(f"http://127.0.0.1:{origin.server_port}/", 5.0)
    finally:
        for server in (target, origin):
            server.shutdown()
    assert elsewhere_hit == []


def test_a_known_municipality_with_no_station_says_so(tmp_path: Path) -> None:
    answer = report(tmp_path, [station("1")], [price("1", 1.8)], municipality="Radda in Chianti")
    assert answer["stations"] == 0
    assert "No station with prices" in answer["coverage"][0]


@pytest.mark.parametrize(
    ("area", "message"),
    [
        ({}, "a municipality, a province, or both"),
        ({"province": "Atlantis"}, "unknown province"),
        ({"municipality": "Atlantis"}, "no municipality"),
    ],
)
def test_bad_questions_are_refused(tmp_path: Path, area: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        report(tmp_path, [station("1")], [price("1", 1.8)], **area)


def test_a_name_in_two_provinces_needs_the_province(tmp_path: Path) -> None:
    stations = [
        station("1", town="CASTRO", province="LE"),
        station("2", town="CASTRO", province="BG"),
    ]
    prices = [price("1", 1.80), price("2", 1.90)]
    with pytest.raises(ValueError, match="provinces BG, LE: give the province too"):
        report(tmp_path, stations, prices, municipality="Castro")
    answer = report(tmp_path, stations, prices, municipality="Castro", province="LE")
    assert answer["stations"] == 1
    assert answer["fuels"]["Benzina"]["self_service"]["road"]["typical"] == 1.80


def test_a_province_missing_from_the_station_list_is_an_error_not_no_stations(
    tmp_path: Path,
) -> None:
    with pytest.raises(SourceError, match="no province SI"):
        report(tmp_path, [], [], province="Siena")


def test_attribution_links_the_licence(tmp_path: Path) -> None:
    answer = report(tmp_path, [station("1")], [price("1", 1.8)], municipality="Siena")
    assert "http://www.dati.gov.it/iodl/2.0/" in answer["attribution"]


def test_a_failed_download_is_an_error(tmp_path: Path) -> None:
    files = Files([], [])
    files.answers[f"{BASE}/{PRICES_FILE}"] = SourceError("HTTP 503")
    with pytest.raises(SourceError, match="503"):
        fuel_report(files.cache(tmp_path), "Siena", None)


def test_a_changed_format_is_an_error(tmp_path: Path) -> None:
    files = Files([], [])
    files.answers[f"{BASE}/{PRICES_FILE}"] = b"Estrazione del 2027-03-09\nid;fuel;price\n"
    with pytest.raises(SourceError, match="format may have changed"):
        fuel_report(files.cache(tmp_path), "Siena", None)


def test_the_files_are_downloaded_once_a_day_and_old_days_deleted(tmp_path: Path) -> None:
    files = Files([station("1")], [price("1", 1.8)])
    fuel_report(files.cache(tmp_path, date(2027, 3, 10)), "Siena", None)
    fuel_report(files.cache(tmp_path, date(2027, 3, 10)), "Siena", None)
    assert len(files.asked) == 2
    files.answers = Files([station("1")], [price("1", 1.8)], extracted="2027-03-10").answers
    fuel_report(files.cache(tmp_path, date(2027, 3, 11)), "Siena", None)
    assert len(files.asked) == 4
    assert [p.name for p in tmp_path.iterdir()] == ["2027-03-11"]


def test_the_tool_names_the_fuel_prices_when_a_source_fails(tmp_path: Path, monkeypatch) -> None:
    files = Files([], [])
    files.answers[f"{BASE}/{PRICES_FILE}"] = SourceError("HTTP 503 from the file")
    monkeypatch.setattr(italy_fuel, "CACHE", files.cache(tmp_path))
    with pytest.raises(RuntimeError, match=r"^Fuel prices: HTTP 503 from the file$"):
        italy_fuel.fuel_prices("Siena")


def test_the_tool_prices_the_town_and_province_asked(tmp_path: Path, monkeypatch) -> None:
    # The town is not named like its province, and another province has a town of that name.
    stations = [
        station("1", town="POGGIBONSI", province="SI"),
        station("2", town="SIENA", province="SI"),
        station("3", town="POGGIBONSI", province="FI"),
    ]
    prices = [price("1", 1.81), price("2", 1.75), price("3", 1.78)]
    monkeypatch.setattr(italy_fuel, "CACHE", Files(stations, prices).cache(tmp_path))

    answer = italy_fuel.fuel_prices("Poggibonsi", "SI")

    road = answer["fuels"]["Benzina"]["self_service"]["road"]
    assert (road["stations"], road["cheapest"]["price"]) == (1, 1.81)
