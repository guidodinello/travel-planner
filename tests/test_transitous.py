"""What the Transitous reader sends and makes of the answers. No test reaches a network.

The fixtures are invented: stop names, ids and lines do not come from Transitous.
"""

import http.server
import json
import threading
import time
import urllib.error
import urllib.parse
from collections.abc import Iterator
from typing import Self

import http_source
import pytest
import transitous
from transitous import (
    FEW,
    NO_JOURNEY,
    REQUEST_TIMEOUT_S,
    VERSION,
    Reply,
    SourceError,
    explain,
    find_places,
    http_fetch,
    plan,
    query_time,
    zone,
)

CONTACT = "https://example.org/project"
TZ = "Europe/Rome"


class Recorded:
    """The network, answering one scripted reply and keeping what was asked."""

    def __init__(self, status: int, body: object, retry_after: str | None = None) -> None:
        self.status = status
        self.retry_after = retry_after
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.asked: list[tuple[str, str]] = []

    def __call__(self, url: str, agent: str) -> Reply:
        self.asked.append((url, agent))
        return Reply(self.status, self.body, self.retry_after)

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
    assert agent == f"travel-planner-transit/{VERSION} (+{CONTACT})"


@pytest.mark.parametrize(
    "contact", [CONTACT + "\nX-Extra: 1", CONTACT + "\rX", "https://example.org/my\u00a0project"]
)
def test_a_contact_with_a_line_break_is_refused_and_nothing_is_sent(contact):
    fetch = Recorded(200, [])
    with pytest.raises(
        SourceError, match="not printable \\(a line break, a control character, an unusual space\\)"
    ):
        find_places("Roma", None, None, 5, fetch, contact)
    assert fetch.asked == []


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


def legs_of(*legs: dict[str, object]) -> list[dict]:
    return run_plan(Recorded(200, plan_answer([itinerary(*legs)])))["journeys"][0]["legs"]


def test_a_cancelled_leg_and_a_cancelled_stop_say_so_and_a_normal_one_does_not():
    gone = transit_leg(cancelled=True)
    skipped = transit_leg(
        **{
            "from": place("Piazza Uno", departure="2027-03-10T08:02:00Z", cancelled=True),
            "to": place("Piazza Due", arrival="2027-03-10T08:12:00Z", cancelled=True),
        }
    )
    cancelled, stops_cancelled, normal = legs_of(gone, skipped, transit_leg())

    assert cancelled["cancelled"] is True
    assert (stops_cancelled["from"]["cancelled"], stops_cancelled["to"]["cancelled"]) == (
        True,
        True,
    )
    assert "cancelled" not in stops_cancelled
    assert "cancelled" not in normal | normal["from"] | normal["to"]


def test_a_leg_says_whether_its_times_are_live():
    live, timetabled = legs_of(transit_leg(realTime=True), transit_leg(realTime=False))

    assert (live["realtime"], timetabled["realtime"]) == (True, False)


def test_a_line_with_no_display_name_is_named_by_its_short_name():
    [shown] = legs_of(transit_leg(displayName=None, routeShortName="R2"))

    assert shown["line"] == "R2"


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


# --- time zones: arrive_by, summer time, a journey over a zone line ----------------------

LISBON, MADRID = "Europe/Lisbon", "Europe/Madrid"


def zoned(name: str, tz: str, **more: object) -> dict[str, object]:
    return {"name": name, "lat": 40.0, "lon": -5.0, "tz": tz, **more}


def over_the_line(start: dict[str, object] | None = None) -> dict[str, object]:
    """Lisbon to an address in Madrid given as coordinates: a train in Lisbon, one over the
    zone line (Lisbon is an hour behind Madrid), then a walk from the Madrid stop."""
    local_train = transit_leg(
        **{
            "from": zoned("Lisboa A", LISBON, departure="2027-03-10T08:00:00Z"),
            "to": zoned("Lisboa B", LISBON, arrival="2027-03-10T08:30:00Z"),
        }
    )
    long_train = transit_leg(
        **{
            "from": zoned("Lisboa B", LISBON, departure="2027-03-10T09:00:00Z"),
            "to": zoned("Madrid C", MADRID, arrival="2027-03-10T13:00:00Z"),
        }
    )
    walk = {
        "mode": "WALK",
        "from": zoned("Madrid C", MADRID, departure="2027-03-10T13:05:00Z"),
        "to": coordinate_end("END", arrival="2027-03-10T13:15:00Z"),
        "duration": 600,
    }
    trip = {
        "startTime": "2027-03-10T08:00:00Z",
        "endTime": "2027-03-10T13:15:00Z",
        "duration": 18900,
        "transfers": 1,
        "legs": [local_train, long_train, walk],
    }
    return {
        "from": start or coordinate_end("START"),
        "to": coordinate_end("END"),
        "direct": [],
        "itineraries": [trip],
    }


def test_arrive_by_is_sent_and_the_zone_is_checked_at_the_arrival_end():
    lisbon_stop = zoned("Lisboa A", LISBON)  # the departure end has a zone: not the one to check
    fetch = Recorded(200, over_the_line(lisbon_stop))
    found = run_plan(fetch, timezone=MADRID, arrive_by=True)
    assert fetch.params()["arriveBy"] == "true"
    assert found["count"] == 1
    with pytest.raises(SourceError, match="the place is in Europe/Madrid"):
        run_plan(Recorded(200, over_the_line(lisbon_stop)), timezone=LISBON, arrive_by=True)


def test_leaving_from_coordinates_the_zone_is_checked_at_the_departure_end():
    run_plan(Recorded(200, over_the_line()), timezone=LISBON)
    with pytest.raises(SourceError, match="the place is in Europe/Lisbon"):
        run_plan(Recorded(200, over_the_line()), timezone=MADRID)


def test_a_journey_over_a_zone_line_names_the_zone_of_every_time_not_asked_in():
    journey = run_plan(Recorded(200, over_the_line()), timezone=LISBON)["journeys"][0]
    assert journey["departs"] == "2027-03-10 08:00"
    assert journey["arrives"] == "2027-03-10 14:15 Europe/Madrid"
    long_train, walk = journey["legs"][1], journey["legs"][2]
    assert long_train["from"]["time"] == "2027-03-10 09:00"
    assert long_train["to"]["time"] == "2027-03-10 14:00 Europe/Madrid"
    assert walk["to"]["time"] == "2027-03-10 14:15 Europe/Madrid"  # the address's own clock


def test_in_summer_times_come_back_two_hours_ahead_of_utc_in_rome():
    summer = transit_leg(
        **{
            "from": place("Piazza Uno", departure="2027-07-10T08:02:00Z"),
            "to": place("Piazza Due", arrival="2027-07-10T08:12:00Z"),
        }
    )
    trip = dict(itinerary(summer), startTime="2027-07-10T08:02:00Z", endTime="2027-07-10T08:12:00Z")
    journey = run_plan(Recorded(200, plan_answer([trip])))["journeys"][0]
    assert journey["departs"] == "2027-07-10 10:02"
    assert journey["legs"][0]["to"]["time"] == "2027-07-10 10:12"


@pytest.mark.parametrize(
    ("day", "said"),
    [("2027-03-28", "does not exist"), ("2027-10-31", "happens twice")],
)
def test_a_local_time_the_clock_change_skips_or_repeats_is_refused(day, said):
    with pytest.raises(SourceError, match=said):
        query_time(day, "02:30", TZ)


def test_with_no_zone_anywhere_in_the_answer_it_says_the_zone_was_not_checked():
    answer = plan_answer([], **{"from": coordinate_end("START"), "to": coordinate_end("END")})
    found = run_plan(Recorded(200, answer), timezone="Europe/Lisbon")
    assert "could not be checked" in found["zone_check"]
    assert "zone_check" not in run_plan(Recorded(200, plan_answer([])))


def test_the_other_end_of_the_journey_is_never_the_anchor_and_the_answer_says_so():
    answer = plan_answer([], **{"from": coordinate_end("START")})  # `to` is a stop in Rome
    found = run_plan(Recorded(200, answer), timezone="Asia/Tokyo")
    assert "The other end is in Europe/Rome" in found["zone_check"]
    assert "No place" not in found["zone_check"]


@pytest.mark.parametrize("end", ["from", "to"])
@pytest.mark.parametrize("broken", [None, "Piazza Uno", 5])
def test_a_leg_whose_start_or_end_is_not_a_place_is_an_error(end, broken):
    bad = transit_leg(**{end: broken})
    with pytest.raises(SourceError, match="start or end is not a place"):
        run_plan(Recorded(200, plan_answer([itinerary(bad)])))


def test_a_walk_only_answer_is_checked_for_the_wrong_zone_too():
    walk = itinerary({"mode": "WALK", "from": place("A"), "to": place("B"), "duration": 900})
    answer = plan_answer([], direct=[walk], **{"from": coordinate_end("START")})
    with pytest.raises(SourceError, match="the place is in Europe/Rome"):
        run_plan(Recorded(200, answer), timezone="Asia/Tokyo")


# --- what cannot be read is an error, never UTC, a dropped item or 0 minutes -------------


@pytest.mark.parametrize(
    "broken",
    [
        {"tz": "Not/AZone"},
        {"departure": "half past eight"},
        {"departure": "2027-03-10T08:02:00"},  # no offset: not knowably UTC
    ],
)
def test_a_time_that_cannot_be_converted_is_an_error_not_utc(broken):
    bad = transit_leg(
        **{"from": place("Piazza Uno", **{"departure": "2027-03-10T08:02:00Z", **broken})}
    )
    with pytest.raises(SourceError, match="Transitous gave"):
        run_plan(Recorded(200, plan_answer([itinerary(bad)])))


@pytest.mark.parametrize(
    "itineraries",
    [
        [5, 6],
        [dict(itinerary(transit_leg()), legs=[transit_leg(), "x"])],
        [itinerary(transit_leg(duration=None))],
        [{k: v for k, v in itinerary(transit_leg()).items() if k != "duration"}],
    ],
)
def test_a_journey_or_leg_of_the_wrong_shape_is_an_error_not_dropped_or_zero(itineraries):
    with pytest.raises(SourceError):
        run_plan(Recorded(200, plan_answer(itineraries)))


def test_a_geocode_item_that_is_not_a_place_is_an_error_not_dropped():
    with pytest.raises(SourceError):
        find_places("Roma", None, None, 5, Recorded(200, [{"name": "x"}, "y"]), CONTACT)


# --- the answer says it is partial ------------------------------------------------------


def test_every_plan_says_it_holds_only_the_journeys_near_the_time_asked():
    assert run_plan(Recorded(200, plan_answer([itinerary(transit_leg())])))["shown"] == FEW


@pytest.mark.parametrize(("returned", "capped"), [(3, True), (2, False)])
def test_find_place_says_when_it_returned_as_many_as_it_asked_for(returned, capped):
    answer = [{"type": "PLACE", "name": f"P{i}", "lat": 1, "lon": 2} for i in range(returned)]
    found = find_places("Roma", None, None, 3, Recorded(200, answer), CONTACT)
    assert found["capped"] is capped
    assert ("there may be more" in found.get("note", "")) is capped


# --- HTTP: rate limit, redirects, timeouts, the real request ----------------------------


def test_a_429_passes_on_how_long_to_wait():
    with pytest.raises(SourceError, match="wait 120 s \\(Retry-After\\)"):
        run_plan(Recorded(429, b"", retry_after="120"))
    assert "no time to wait" in explain(429, None, None)
    dated = explain(429, None, "Wed, 10 Feb 2027 09:00:00 GMT")
    assert "wait until 2027-02-10 09:00:00 UTC (Retry-After)" in dated


@pytest.mark.parametrize("junk", ["soon", "\x1b[31m" + "9" * 5000, "-5", "Wed, 10 Feb 2027"])
def test_a_retry_after_that_is_not_seconds_or_a_date_is_not_repeated(junk):
    message = explain(429, None, junk)
    assert "no usable time to wait" in message
    assert junk not in message and "\x1b" not in message


class Response:
    status = 200

    def __init__(self, body: bytes) -> None:
        self.body = body

    def read(self) -> bytes:
        return self.body

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        return None


class Opener:
    """Stands in for the no-redirect opener, keeping each request and its timeout."""

    def __init__(self, outcome: object) -> None:
        self.outcome = outcome
        self.opened: list[tuple[object, float]] = []

    def open(self, request: object, timeout: float) -> Response:
        self.opened.append((request, timeout))
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return Response(json.dumps(self.outcome).encode())


def test_the_tool_sends_the_contact_from_the_environment_with_a_timeout(monkeypatch):
    opener = Opener([])
    monkeypatch.setattr(http_source, "OPENER", opener)
    monkeypatch.setenv("TRANSITOUS_CONTACT", CONTACT)
    transitous.find_place("Roma")
    [(request, timeout)] = opener.opened
    assert request.get_header("User-agent") == f"travel-planner-transit/{VERSION} (+{CONTACT})"
    assert set(request.headers) == {"User-agent", "Accept"}
    assert request.full_url.startswith("https://api.transitous.org/api/v1/geocode?")
    assert timeout == REQUEST_TIMEOUT_S


def test_the_tool_without_the_environment_contact_sends_nothing(monkeypatch):
    opener = Opener([])
    monkeypatch.setattr(http_source, "OPENER", opener)
    monkeypatch.delenv("TRANSITOUS_CONTACT", raising=False)
    with pytest.raises(RuntimeError, match="TRANSITOUS_CONTACT is not set"):
        transitous.find_place("Roma")
    assert opener.opened == []


@pytest.mark.parametrize(
    ("failure", "said"),
    [
        (TimeoutError("read"), "did not answer within 30 s"),
        (urllib.error.URLError(TimeoutError("connect")), "did not answer within 30 s"),
        (urllib.error.URLError("Name or service not known"), "could not be reached"),
        (ConnectionResetError("reset"), "broke off"),
    ],
)
def test_a_network_failure_is_a_source_error(monkeypatch, failure, said):
    monkeypatch.setattr(http_source, "OPENER", Opener(failure))
    with pytest.raises(SourceError, match=said):
        http_fetch("https://api.transitous.org/api/v1/geocode?text=x", "agent")


@pytest.fixture
def loopback() -> Iterator[tuple[str, str, list[str]]]:
    """Two servers on this machine: the first redirects to the second, which counts visits."""
    visits: list[str] = []

    class Elsewhere(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            visits.append(self.headers.get("User-Agent", ""))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"[]")

        def log_message(self, *_: object) -> None:
            return None

    other = http.server.HTTPServer(("127.0.0.1", 0), Elsewhere)
    target = f"http://127.0.0.1:{other.server_port}/elsewhere"

    class Redirecting(Elsewhere):
        def do_GET(self) -> None:
            if self.path.startswith(("/cut", "/stall")):
                self.send_response(500)
                self.send_header("Content-Length", "1000")
                self.end_headers()
                self.wfile.write(b'{"error": "')
                self.wfile.flush()
                if self.path.startswith("/stall"):
                    time.sleep(1.5)
                return
            if self.path.startswith("/far"):
                self.send_response(302)
                self.send_header("Location", target + "/" + "x" * 5000)
                self.end_headers()
                return
            if self.path.startswith("/limited"):
                self.send_response(429)
                self.send_header("Retry-After", "90")
                self.end_headers()
                return
            self.send_response(302)
            self.send_header("Location", target)
            self.end_headers()

    first = http.server.HTTPServer(("127.0.0.1", 0), Redirecting)
    for server in (first, other):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{first.server_port}", target, visits
    finally:
        for server in (first, other):
            server.shutdown()
            server.server_close()


def test_a_redirect_is_an_error_and_no_request_reaches_the_other_host(loopback):
    first, _, visits = loopback
    with pytest.raises(SourceError, match="redirects are not followed"):
        http_fetch(f"{first}/api/v1/geocode?text=x", f"travel-planner-transit/{VERSION} (+x)")
    assert visits == []


def test_a_long_redirect_target_is_cut_in_the_error(loopback):
    first, target, visits = loopback
    with pytest.raises(SourceError) as failure:
        http_fetch(f"{first}/far", "agent")
    assert len(str(failure.value)) < 400
    assert target in str(failure.value) and "..." in str(failure.value)
    assert visits == []


@pytest.mark.parametrize("path", ["/cut", "/stall"])
def test_an_error_answer_that_breaks_off_or_stalls_is_a_source_error_with_its_status(
    loopback, monkeypatch, path
):
    first, _, _ = loopback
    monkeypatch.setattr(transitous, "REQUEST_TIMEOUT_S", 0.5)
    with pytest.raises(SourceError, match="HTTP 500, and its answer broke off or stalled"):
        http_fetch(f"{first}{path}", "agent")


def test_a_real_429_keeps_its_retry_after(loopback):
    first, _, _ = loopback
    reply = http_fetch(f"{first}/limited", "agent")
    assert (reply.status, reply.retry_after) == (429, "90")


def test_a_machine_without_a_time_zone_database_is_told_so(monkeypatch):
    monkeypatch.setattr(transitous, "available_timezones", set)
    with pytest.raises(SourceError, match="no time-zone database"):
        zone("Nowhere/Atall")
    monkeypatch.undo()
    with pytest.raises(SourceError, match="unknown time zone"):
        zone("Nowhere/Atall")


# --- main fields: an error when most lack them, else left out and counted -----------------


def without(found: dict[str, object], *keys: str) -> dict[str, object]:
    return {key: value for key, value in found.items() if key not in keys}


def renamed(found: dict[str, object], key: str) -> dict[str, object]:
    return {**without(found, key), f"{key}New": found[key]}


@pytest.mark.parametrize("key", ["startTime", "endTime", "legs"])
@pytest.mark.parametrize("listed", ["itineraries", "direct"])
def test_a_main_field_renamed_on_every_journey_or_walk_is_an_error_not_a_blank(listed, key):
    broken = [renamed(itinerary(transit_leg()), key)] * 2
    answer = {**plan_answer([]), listed: broken}
    with pytest.raises(SourceError, match="its format may have changed"):
        run_plan(Recorded(200, answer))


def test_good_walks_do_not_hide_a_journey_list_that_cannot_be_read():
    broken = [renamed(itinerary(transit_leg()), "startTime")]
    answer = plan_answer(broken, direct=[itinerary(transit_leg())] * 3)
    with pytest.raises(SourceError, match="journeys.*its format may have changed"):
        run_plan(Recorded(200, answer))


@pytest.mark.parametrize(
    "broken",
    [
        renamed(itinerary(transit_leg()), "startTime"),
        renamed(itinerary(transit_leg()), "endTime"),
        itinerary(),
    ],
    ids=["no departure", "no arrival", "no legs"],
)
def test_an_unreadable_journey_among_good_ones_is_left_out_and_counted(broken):
    good = itinerary(transit_leg())
    found = run_plan(Recorded(200, plan_answer([good, broken, good])))
    assert found["count"] == 2
    assert found["left_out"].startswith("1 of 3 journeys left out")


def test_an_unreadable_walk_is_counted_apart_from_the_journeys():
    walk = itinerary({"mode": "WALK", "from": place("A"), "to": place("B"), "duration": 900})
    answer = plan_answer([], direct=[walk, renamed(walk, "startTime")])
    found = run_plan(Recorded(200, answer))
    assert len(found["walk_or_ride_only"]) == 1
    assert found["left_out"].startswith("1 of 2 walks or rides left out")


def test_nothing_is_said_to_be_left_out_of_a_plan_read_in_full():
    assert "left_out" not in run_plan(Recorded(200, plan_answer([itinerary(transit_leg())])))


def test_a_journey_left_out_does_not_set_the_time_zone():
    elsewhere = transit_leg(**{"from": place("X", tz="Asia/Tokyo", departure=None)})
    broken = renamed(itinerary(elsewhere), "startTime")
    good = itinerary(transit_leg())
    answer = plan_answer([broken, good, good], **{"from": coordinate_end("START")})
    assert run_plan(Recorded(200, answer))["count"] == 2


STOP = {"type": "STOP", "name": "Esempio", "id": "it-esempio_9", "lat": 41.9, "lon": 12.5}
ADDRESS = {"type": "ADDRESS", "name": "Via Esempio 1", "id": "node/2", "lat": 41.9, "lon": 12.5}


def find(answer: list[dict[str, object]], limit: int = 5) -> dict:
    return find_places("Esempio", None, None, limit, Recorded(200, answer), CONTACT)


@pytest.mark.parametrize(("match", "key"), [(STOP, "id"), (ADDRESS, "lat"), (ADDRESS, "lon")])
def test_a_place_field_renamed_on_every_match_is_an_error_not_a_place_to_plan_from(match, key):
    with pytest.raises(SourceError, match="its format may have changed"):
        find([renamed(match, key)] * 2)


@pytest.mark.parametrize(
    "broken",
    [{**STOP, "id": ""}, without(ADDRESS, "lat"), {**ADDRESS, "lon": None}],
    ids=["stop with an empty id", "no latitude", "null longitude"],
)
def test_an_unreadable_place_among_good_ones_is_left_out_and_counted(broken):
    found = find([STOP, broken, ADDRESS])
    assert [shown["place"] for shown in found["places"]] == ["it-esempio_9", "41.9,12.5"]
    assert found["count"] == 2
    assert found["left_out"].startswith("1 of 3 places left out")


def test_zero_is_a_coordinate_like_any_other():
    found = find([{**ADDRESS, "lat": 0, "lon": 0.0}])
    assert found["places"][0]["place"] == "0,0.0"
    assert "left_out" not in found


def test_find_place_still_says_it_was_capped_when_a_place_was_left_out():
    found = find([STOP, ADDRESS, without(ADDRESS, "lat")], limit=3)
    assert (found["count"], found["capped"]) == (2, True)


@pytest.mark.parametrize(
    "call",
    [
        lambda: transitous.find_place("Roma"),
        lambda: transitous.plan_journey("a", "b", "2027-03-10", "09:00", TZ),
    ],
    ids=["find_place", "plan_journey"],
)
def test_both_tools_name_transitous_when_it_fails(monkeypatch, call):
    monkeypatch.setattr(http_source, "OPENER", Opener(urllib.error.URLError("no route")))
    monkeypatch.setenv("TRANSITOUS_CONTACT", CONTACT)
    with pytest.raises(RuntimeError, match=r"^Transitous: Transitous could not be reached"):
        call()


# --- each field is read once: what cannot be read is never zero, false or a place (#93) ----

NOT_A_NUMBER, FOREVER = float("nan"), float("inf")


def test_missing_stops_and_real_time_are_unknown_never_zero_stops_or_not_live():
    [shown] = legs_of(without(transit_leg(), "intermediateStops", "realTime"))
    assert shown["stops_between"] is None
    assert shown["realtime"] is None


def test_neighbouring_stops_are_zero_stops_between():
    [shown] = legs_of(transit_leg(intermediateStops=[]))
    assert shown["stops_between"] == 0


@pytest.mark.parametrize("broken", [None, 5, "x", [5]])
def test_intermediate_stops_that_cannot_be_read_are_unknown(broken):
    [shown] = legs_of(transit_leg(intermediateStops=broken))
    assert shown["stops_between"] is None


@pytest.mark.parametrize("broken", ["false", "true", 0, None])
def test_a_real_time_mark_that_is_not_true_or_false_is_unknown(broken):
    [shown] = legs_of(transit_leg(realTime=broken))
    assert shown["realtime"] is None


@pytest.mark.parametrize("broken", ["false", "true", 0, 1])
def test_a_cancellation_that_cannot_be_read_is_unknown_never_cancelled(broken):
    ends = {
        "from": place("Piazza Uno", departure="2027-03-10T08:02:00Z", cancelled=broken),
        "to": place("Piazza Due", arrival="2027-03-10T08:12:00Z", cancelled=broken),
    }
    [shown] = legs_of(transit_leg(cancelled=broken, **ends))
    assert shown["cancelled"] is None
    assert shown["from"]["cancelled"] is None
    assert shown["to"]["cancelled"] is None


@pytest.mark.parametrize("said", [None, False])
def test_no_cancellation_said_or_a_false_one_says_nothing(said):
    [shown] = legs_of(transit_leg(cancelled=said))
    assert "cancelled" not in shown


@pytest.mark.parametrize("broken", [None, 5, ""])
def test_a_mode_that_cannot_be_read_is_unknown(broken):
    [shown] = legs_of(transit_leg(mode=broken))
    assert shown["mode"] is None


def test_a_new_mode_is_passed_on_as_written_and_an_extra_field_changes_nothing():
    [shown] = legs_of(transit_leg(mode="HOVERCRAFT"))
    assert shown["mode"] == "HOVERCRAFT"
    assert legs_of(transit_leg(carbonNeutral={"since": 1})) == legs_of(transit_leg())


@pytest.mark.parametrize("broken", [None, "1", -1, True, 1.5])
def test_changes_that_cannot_be_read_are_unknown(broken):
    trip = dict(itinerary(transit_leg()), transfers=broken)
    [journey] = run_plan(Recorded(200, plan_answer([trip])))["journeys"]
    assert journey["changes"] is None


@pytest.mark.parametrize("broken", [5, "", None])
def test_line_and_operator_that_cannot_be_read_are_left_out(broken):
    fields = ("displayName", "routeShortName", "routeLongName", "headsign", "agencyName")
    found = run_plan(
        Recorded(200, plan_answer([itinerary(transit_leg(**dict.fromkeys(fields, broken)))]))
    )
    shown = found["journeys"][0]["legs"][0]
    assert not {"line", "line_name", "towards", "operator"} & shown.keys()
    assert found["operators_seen"] == []


@pytest.mark.parametrize("broken", ["far", -5, NOT_A_NUMBER, True])
def test_a_walking_distance_that_cannot_be_read_is_left_out(broken):
    walk = {
        "mode": "WALK",
        "from": place("A"),
        "to": place("B"),
        "duration": 900,
        "distance": broken,
    }
    found = run_plan(Recorded(200, plan_answer([], direct=[itinerary(walk)])))
    [shown] = found["walk_or_ride_only"][0]["legs"]
    assert "metres" not in shown


def test_a_walk_says_nothing_about_stops_real_time_or_cancellation():
    walk = {"mode": "WALK", "from": place("A"), "to": place("B"), "duration": 900}
    found = run_plan(Recorded(200, plan_answer([], direct=[itinerary(walk)])))
    [shown] = found["walk_or_ride_only"][0]["legs"]
    assert set(shown) == {"mode", "from", "to", "minutes"}


def bad_end(**broken: object) -> dict[str, object]:
    return place("Piazza Uno", **{"departure": "2027-03-10T08:02:00Z", **broken})


@pytest.mark.parametrize(
    "broken",
    [
        itinerary(transit_leg(duration=-60)),
        itinerary(transit_leg(duration=NOT_A_NUMBER)),
        itinerary(transit_leg(duration=FOREVER)),
        itinerary(transit_leg(duration="600")),
        dict(itinerary(transit_leg()), duration=-60),
        dict(itinerary(transit_leg()), legs=5),
        dict(itinerary(transit_leg()), startTime="soon"),
        itinerary(transit_leg(**{"from": "Piazza Uno"})),
        itinerary(transit_leg(**{"from": bad_end(departure="half past eight")})),
        itinerary(transit_leg(**{"from": bad_end(departure="2027-03-10T08:02:00")})),
        itinerary(transit_leg(**{"from": bad_end(departure=800)})),
        itinerary(transit_leg(**{"from": bad_end(tz="Not/AZone")})),
        itinerary(transit_leg(**{"from": bad_end(tz=5)})),
        "x",
    ],
    ids=[
        "negative leg duration",
        "leg duration not a number",
        "endless leg duration",
        "leg duration as text",
        "negative journey duration",
        "legs not a list",
        "journey start unreadable",
        "leg start not a place",
        "time unreadable",
        "time with no offset",
        "time not text",
        "unknown zone",
        "zone not text",
        "journey not an object",
    ],
)
def test_a_journey_that_cannot_be_read_is_left_out_and_counted(broken):
    good = itinerary(transit_leg())
    found = run_plan(Recorded(200, plan_answer([good, broken, good])))
    assert found["count"] == 2
    assert found["left_out"].startswith("1 of 3 journeys left out. The first: ")


def test_one_bad_journey_of_two_is_left_out_and_half_is_not_an_error():
    found = run_plan(Recorded(200, plan_answer([itinerary(transit_leg()), "x"])))
    assert found["count"] == 1
    assert found["left_out"].startswith("1 of 2 journeys left out")


def test_more_than_half_unreadable_is_an_error_that_quotes_the_first_reason():
    bad = itinerary(transit_leg(duration=-60))
    worse = itinerary(transit_leg(duration=None))
    with pytest.raises(SourceError, match="2 of 3 journeys.*The first: .*duration"):
        run_plan(Recorded(200, plan_answer([bad, itinerary(transit_leg()), worse])))


@pytest.mark.parametrize("listed", ["itineraries", "direct"])
def test_a_list_that_is_not_a_list_is_an_error(listed):
    with pytest.raises(SourceError, match="its format may have changed"):
        run_plan(Recorded(200, {**plan_answer([]), listed: {"0": "x"}}))


def test_a_leg_end_with_no_time_at_all_shows_no_time():
    [shown] = legs_of(transit_leg(**{"from": place("Piazza Uno")}))
    assert shown["from"]["time"] is None


@pytest.mark.parametrize("broken", ["soon", 5, "2027-01-31T23:00:00"])
def test_an_unreadable_repeated_since_date_keeps_the_warning_without_a_date(broken):
    [shown] = legs_of(transit_leg(loopedCalendarSince=broken))
    assert shown["timetable_repeated_since"] is None
    assert "repeated" in shown["timetable_note"]


@pytest.mark.parametrize("broken", [None, "Piazza Uno", 5])
def test_an_answers_own_end_that_is_not_a_place_is_null(broken):
    found = run_plan(Recorded(200, plan_answer([itinerary(transit_leg())], to=broken)))
    assert found["to"] is None
    assert found["count"] == 1


def test_an_answers_own_end_shows_nothing_it_cannot_read():
    end = {"name": 5, "lat": "n/a", "lon": 999, "tz": "Not/AZone", "stopId": 5}
    found = run_plan(Recorded(200, plan_answer([], **{"from": end})))
    assert found["from"] == {"name": None, "lat": None, "lon": None}


@pytest.mark.parametrize("broken", ["Not/AZone", 5])
def test_an_unreadable_zone_of_the_place_asked_is_never_suggested(broken):
    answer = plan_answer([itinerary(transit_leg())], **{"from": place("Piazza Uno", tz=broken)})
    assert run_plan(Recorded(200, answer))["count"] == 1
    with pytest.raises(SourceError, match="ask again with timezone 'Europe/Rome'"):
        run_plan(Recorded(200, answer), timezone="Europe/Lisbon")
    alone = plan_answer([], **{"from": place("A", tz=broken), "to": coordinate_end("END")})
    assert "could not be checked" in run_plan(Recorded(200, alone))["zone_check"]


def test_a_machine_without_a_time_zone_database_never_counts_a_journey_as_unreadable(
    monkeypatch,
):
    monkeypatch.setattr(transitous, "available_timezones", set)
    bad = itinerary(transit_leg(**{"from": bad_end(tz="Nowhere/Atall")}))
    good = itinerary(transit_leg())
    with pytest.raises(SourceError, match="no time-zone database"):
        run_plan(Recorded(200, plan_answer([good, bad, good])))


@pytest.mark.parametrize(
    "broken",
    [
        {"lat": "n/a"},
        {"lat": True},
        {"lat": 999},
        {"lat": NOT_A_NUMBER},
        {"lon": -181},
        {"lon": FOREVER},
    ],
)
def test_an_address_without_usable_coordinates_is_left_out(broken):
    found = find([STOP, {**ADDRESS, **broken}, ADDRESS])
    assert [shown["place"] for shown in found["places"]] == ["it-esempio_9", "41.9,12.5"]
    assert found["left_out"].startswith("1 of 3 places left out")


@pytest.mark.parametrize("broken", [{**STOP, "id": 5}, {**STOP, "id": "  "}, "y"])
def test_a_stop_without_a_text_id_or_a_match_that_is_not_one_is_left_out(broken):
    found = find([STOP, broken, ADDRESS])
    assert found["count"] == 2
    assert found["left_out"].startswith("1 of 3 places left out")


def test_a_stop_keeps_its_place_when_its_coordinates_cannot_be_read():
    [shown] = find([{**STOP, "lat": "n/a", "lon": 999}])["places"]
    assert shown["place"] == "it-esempio_9"
    assert (shown["lat"], shown["lon"]) == (None, None)


def test_a_match_shows_nothing_it_cannot_read():
    [shown] = find([{**STOP, "name": 5, "country": 5, "tz": 5, "modes": 5, "areas": 5}])["places"]
    assert (shown["name"], shown["country"], shown["timezone"], shown["modes"]) == (None,) * 4
    assert "areas" not in shown


def test_an_area_with_no_readable_name_does_not_read_as_no_areas():
    [shown] = find([{**STOP, "areas": [{"name": 5}]}])["places"]
    assert "areas" not in shown
