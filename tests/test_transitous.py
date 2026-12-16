"""What the Transitous reader sends and makes of the answers. No test reaches a network.

The fixtures are invented: stop names, ids and lines do not come from Transitous.
"""

import json
import urllib.parse

import pytest
from transitous import NO_JOURNEY, Reply, SourceError, find_places, plan, query_time

CONTACT = "https://example.org/project"
TZ = "Europe/Rome"


class Recorded:
    """The network, answering one scripted reply and keeping what was asked."""

    def __init__(self, status: int, body: object) -> None:
        self.status = status
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.asked: list[tuple[str, str]] = []

    def __call__(self, url: str, agent: str) -> Reply:
        self.asked.append((url, agent))
        return Reply(self.status, self.body)

    def params(self) -> dict[str, str]:
        query = urllib.parse.urlparse(self.asked[0][0]).query
        return dict(urllib.parse.parse_qsl(query))


def place(name: str, **more: object) -> dict[str, object]:
    return {"name": name, "lat": 40.85, "lon": 14.27, "tz": TZ, **more}


def transit_leg(**more: object) -> dict[str, object]:
    return {
        "mode": "SUBWAY",
        "from": place("Piazza Uno", departure="2027-03-10T08:02:00Z", track="2"),
        "to": place("Piazza Due", arrival="2027-03-10T08:12:00Z"),
        "duration": 600,
        "startTime": "2027-03-10T08:02:00Z",
        "endTime": "2027-03-10T08:12:00Z",
        "displayName": "L9",
        "headsign": "Capolinea",
        "agencyName": "Azienda Esempio",
        "intermediateStops": [place("Via Tre")],
        "realTime": False,
        "source": "feed.gtfs.zip/stop_times.txt:12:14",
        **more,
    }


def plan_answer(itineraries: list[dict[str, object]], **more: object) -> dict[str, object]:
    return {
        "from": place("Piazza Uno", stopId="it-esempio_1"),
        "to": place("END"),
        "direct": [],
        "itineraries": itineraries,
        **more,
    }


def itinerary(*legs: dict[str, object]) -> dict[str, object]:
    return {
        "startTime": "2027-03-10T08:02:00Z",
        "endTime": "2027-03-10T08:12:00Z",
        "duration": 600,
        "transfers": 0,
        "legs": list(legs),
    }


def run_plan(fetch: Recorded, timezone: str = TZ, arrive_by: bool = False) -> dict:
    return plan(
        "it-esempio_1", "40.85,14.25", "2027-03-10", "09:00", timezone, arrive_by, fetch, CONTACT
    )


def test_every_request_names_the_app_its_version_and_the_configured_contact_only():
    fetch = Recorded(200, plan_answer([]))
    run_plan(fetch)
    _, agent = fetch.asked[0]
    assert agent.startswith("travel-planner-transit/")
    assert agent.endswith(f"(+{CONTACT})")


@pytest.mark.parametrize("contact", [None, "", "   "])
def test_without_a_contact_nothing_is_sent(contact):
    fetch = Recorded(200, [])
    with pytest.raises(SourceError, match="TRANSITOUS_CONTACT"):
        find_places("Roma", None, None, 5, fetch, contact)
    assert fetch.asked == []


def test_a_plan_is_one_request_with_the_places_as_given_and_no_geocode():
    fetch = Recorded(200, plan_answer([]))
    run_plan(fetch)
    assert len(fetch.asked) == 1
    assert "/v6/plan?" in fetch.asked[0][0]
    params = fetch.params()
    assert params["fromPlace"] == "it-esempio_1"
    assert params["toPlace"] == "40.85,14.25"
    assert params["arriveBy"] == "false"


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        ("2027-03-27", "2027-03-27T09:00:00+01:00"),
        ("2027-03-28", "2027-03-28T09:00:00+02:00"),
    ],
)
def test_the_local_time_is_sent_with_the_places_own_offset_across_the_clock_change(day, expected):
    assert query_time(day, "09:00", TZ) == expected


def test_times_come_back_in_the_places_local_time_without_the_utc_mark():
    fetch = Recorded(200, plan_answer([itinerary(transit_leg())]))
    found = run_plan(fetch)
    journey = found["journeys"][0]
    assert journey["departs"] == "2027-03-10 09:02"
    shown = journey["legs"][0]
    assert shown["from"] == {"name": "Piazza Uno", "time": "2027-03-10 09:02", "platform": "2"}
    assert shown["to"]["time"] == "2027-03-10 09:12"


def test_a_leg_names_line_operator_and_direction_and_drops_internal_fields():
    found = run_plan(Recorded(200, plan_answer([itinerary(transit_leg())])))
    shown = found["journeys"][0]["legs"][0]
    assert shown["line"] == "L9"
    assert shown["operator"] == "Azienda Esempio"
    assert shown["towards"] == "Capolinea"
    assert shown["stops_between"] == 1
    assert "source" not in shown
    assert found["operators_seen"] == ["Azienda Esempio"]


def test_a_timetable_repeated_past_its_end_is_flagged_on_the_leg():
    looped = transit_leg(loopedCalendarSince="2027-01-31T23:00:00Z")
    shown = run_plan(Recorded(200, plan_answer([itinerary(looped)])))["journeys"][0]["legs"][0]
    assert shown["timetable_repeated_since"] == "2027-02-01 00:00"
    assert "repeated" in shown["timetable_note"]


def test_no_journey_says_the_operator_may_be_missing_never_no_service():
    found = run_plan(Recorded(200, plan_answer([])))
    assert found["count"] == 0
    assert found["note"] == NO_JOURNEY
    assert "does not mean there is no service" in found["note"]


def test_every_plan_carries_coverage_no_prices_and_attribution():
    found = run_plan(Recorded(200, plan_answer([itinerary(transit_leg())])))
    assert "kombo" in found["prices"]
    assert "transitous.org/sources" in found["attribution"]["timetables"]
    assert "OpenStreetMap" in found["attribution"]["map"]
    assert "does not mean it does not run" in found["coverage"]


def test_a_walk_only_answer_is_kept_apart_from_public_transport():
    walk = itinerary({"mode": "WALK", "from": place("A"), "to": place("B"), "duration": 900})
    found = run_plan(Recorded(200, plan_answer([], direct=[walk])))
    assert found["count"] == 0
    assert found["walk_or_ride_only"][0]["legs"][0]["mode"] == "WALK"


def test_a_date_outside_the_loaded_timetables_is_an_error_quoting_the_window():
    said = (
        "query time 2028-06-10 07:00 is outside of loaded timetable window "
        "[2026-11-15 00:00, 2027-12-16 00:00["
    )
    with pytest.raises(SourceError, match="from 2026-11-15 00:00 to 2027-12-16 00:00"):
        run_plan(Recorded(400, {"error": said}))


def test_an_unknown_place_id_is_an_error_that_says_how_to_pass_a_place():
    with pytest.raises(SourceError, match="find_place"):
        run_plan(Recorded(404, {"error": 'unknown feed id "nope"'}))


def test_a_time_read_in_the_wrong_zone_is_an_error_not_wrong_times():
    with pytest.raises(SourceError, match="Europe/Rome"):
        run_plan(Recorded(200, plan_answer([])), timezone="Europe/Lisbon")


@pytest.mark.parametrize(
    ("status", "body"),
    [(200, {"itineraries": "x"}), (200, b"<html>"), (502, b"")],
)
def test_an_answer_of_the_wrong_shape_is_an_error_not_an_empty_list(status, body):
    with pytest.raises(SourceError):
        run_plan(Recorded(status, body))


@pytest.mark.parametrize(
    ("day", "clock", "timezone"),
    [("10/03/2027", "09:00", TZ), ("2027-03-10", "9am", TZ), ("2027-03-10", "09:00", "Rome")],
)
def test_bad_input_is_refused_before_any_request(day, clock, timezone):
    fetch = Recorded(200, plan_answer([]))
    with pytest.raises(SourceError):
        plan("a", "b", day, clock, timezone, False, fetch, CONTACT)
    assert fetch.asked == []


def test_a_place_match_shows_its_country_and_region_and_what_to_pass_on():
    answer = [
        {
            "type": "STOP",
            "name": "Stazione Esempio",
            "id": "it-esempio_9:station",
            "lat": 41.9,
            "lon": 12.5,
            "country": "IT",
            "tz": TZ,
            "areas": [{"name": "Italia"}, {"name": "Lazio"}, {"name": "Roma"}],
        },
        {
            "type": "PLACE",
            "name": "Stazione Esempio",
            "id": "node/1",
            "lat": 59.3,
            "lon": 18.07,
            "country": "SE",
            "tz": "Europe/Stockholm",
            "areas": [{"name": "Sverige"}],
        },
    ]
    fetch = Recorded(200, answer)
    found = find_places("Stazione Esempio", None, None, 5, fetch, CONTACT)
    stop, elsewhere = found["places"]
    assert stop["place"] == "it-esempio_9:station"
    assert stop["areas"] == ["Italia", "Lazio", "Roma"]
    assert elsewhere["place"] == "59.3,18.07"
    assert elsewhere["country"] == "SE"
    assert fetch.params()["numResults"] == "5"


def coordinate_end(name: str, **more: object) -> dict[str, object]:
    """A start or end given as coordinates: Transitous gives it no time zone."""
    return {"name": name, "lat": 40.85, "lon": 14.25, "vertexType": "NORMAL", **more}


def test_a_walk_from_or_to_coordinates_is_in_local_time_not_utc():
    walk_in = {
        "mode": "WALK",
        "from": coordinate_end("START", departure="2027-03-10T07:58:00Z"),
        "to": place("Piazza Uno", arrival="2027-03-10T08:02:00Z"),
        "duration": 240,
        "distance": 300.0,
    }
    walk_out = {
        "mode": "WALK",
        "from": place("Piazza Due", departure="2027-03-10T08:12:00Z"),
        "to": coordinate_end("END", arrival="2027-03-10T08:20:00Z"),
        "duration": 480,
    }
    answer = plan_answer([itinerary(walk_in, transit_leg(), walk_out)], to=coordinate_end("END"))
    legs = run_plan(Recorded(200, answer))["journeys"][0]["legs"]
    assert legs[0]["from"]["time"] == "2027-03-10 08:58"
    assert legs[2]["to"]["time"] == "2027-03-10 09:20"


def test_from_coordinates_the_wrong_zone_is_still_caught_through_the_first_stop():
    walk_in = {
        "mode": "WALK",
        "from": coordinate_end("START", departure="2027-03-10T07:58:00Z"),
        "to": place("Piazza Uno", arrival="2027-03-10T08:02:00Z"),
        "duration": 240,
    }
    answer = plan_answer([itinerary(walk_in, transit_leg())], **{"from": coordinate_end("START")})
    with pytest.raises(SourceError, match="Europe/Rome"):
        run_plan(Recorded(200, answer), timezone="Europe/Lisbon")
