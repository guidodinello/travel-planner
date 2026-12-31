"""Tests for the Wanderlog sync: what is sent, what never is, and that nothing is sent twice.

Every trip here is invented. Nothing reaches the network: the server is a recorder.
"""

import json
import re
from contextlib import nullcontext, suppress
from pathlib import Path
from typing import Any

import pytest
from mcpclient import McpFailure, ToolError
from trip_page import Report
from wanderlog_sync import (
    Sent,
    SentCall,
    State,
    SyncRefused,
    Tool,
    apply,
    build_plan,
    linked_already,
    load_state,
    main,
    preview,
    refused,
    require_destination,
    save_state,
)

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "tests" / "fixtures" / "trip-page" / "2027-03-lisboa.md"
TRIP_KEY = "abcdefinvented"
WRITES = {Tool.CREATE_TRIP, Tool.ADD_PLACE, Tool.ADD_NOTE, Tool.ADD_HOTEL}

# The fake values the fixture carries to prove they go nowhere.
SENSITIVE = (
    "X1234567",
    "Calle Falsa",
    "ZX81QP",
    "4111",
    "0012345678",
    "QWE789",
    "Rua Inventada",
    "Marta",
    "Julián",
    "Emilia",
    "4000 USD",
    "sin gluten",
    "Iberia",
)


def confirmed(text: str) -> str:
    """The fixture as a trip the owner has decided and never synced."""
    text = text.replace("Status: planning", "Status: decided")
    return text.replace("https://wanderlog.com/view/inventado/lisboa", "")


@pytest.fixture
def lisboa() -> str:
    return confirmed(FIXTURE.read_text(encoding="utf-8"))


class Server:
    """Stands in for the `wanderlog` server: records every call, answers like the real one.

    `unknown` names have no search result and are refused by add_place; `not_places` have a
    first result without a place id (what made add_place answer "Place not found" for real).
    """

    def __init__(
        self,
        trips: tuple[str, ...] = (),
        fail_on: int | None = None,
        unknown: tuple[str, ...] = (),
        not_places: tuple[str, ...] = (),
    ) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.trips = list(trips)
        self.fail_on = fail_on
        self.unknown = set(unknown)
        self.not_places = set(not_places)
        self.missing_id = "undefined"

    @property
    def searches(self) -> list[str]:
        return [arguments["query"] for tool, arguments in self.calls if tool == Tool.SEARCH_PLACES]

    @property
    def writes(self) -> list[tuple[str, dict[str, Any]]]:
        return [call for call in self.calls if call[0] in WRITES]

    def __call__(self, tool: str, arguments: dict[str, Any]) -> str:
        if tool in WRITES and self.fail_on is not None and len(self.writes) == self.fail_on:
            self.calls.append((tool, arguments))
            raise McpFailure("no answer to tools/call within 150 s")
        self.calls.append((tool, arguments))
        if tool == Tool.LIST_TRIPS:
            return "\n".join(f"• Un viaje [key: {key}]" for key in self.trips) or "No trips."
        if tool == Tool.CREATE_TRIP:
            self.trips.append(TRIP_KEY)
            return f'Created "x" for Lisbon, Portugal. Key: {TRIP_KEY}\n\nNow build the itinerary.'
        if tool == Tool.GET_TRIP_URL:
            return f"https://wanderlog.com/plan/{arguments['trip_key']}"
        if tool == Tool.SEARCH_PLACES:
            # The real server's `detailed` format (tools/search-places.js, 0.3.1).
            query = arguments["query"]
            if query in self.unknown:
                return f'No results for "{query}" near x. Try broadening the query.'
            place_id = self.missing_id if query in self.not_places else "ChIJinvented"
            return (
                f"1. {query} — Lisboa, Portugal\n   place_id: {place_id}\n"
                f"2. Otra cosa — Lisboa, Portugal\n   place_id: ChIJother"
            )
        name = arguments.get("place") or arguments.get("hotel")
        if name in self.unknown:
            raise ToolError(f'No place found matching "{name}" near x\n\nTry a more specific name.')
        if name in self.not_places:
            raise ToolError("Place not found\n\nTry a more specific name or use search.")
        return f"Added something to day {arguments.get('day', '')}."


def run(text: str, server: Server, state: State | None = None, **options: Any) -> State:
    """Sync until nothing is left, as an owner who accepts every match would.

    The run that creates the trip stops, the next one stops to show the matches of names not
    shown yet, and the one after adds. A run with nothing to stop for adds at once; the
    extra run then sends nothing.
    """
    state = state or State()
    plan = build_plan(text, Report())
    runs = 3 if not state.trip_key else 2
    for _ in range(runs):
        apply(plan, state, server, lambda _: None, lambda _: None, **options)
    return state


# ---------------------------------------------------------------- what the plan holds


def test_the_trip_is_created_private_with_the_files_title_and_dates(lisboa):
    plan = build_plan(lisboa, Report())
    assert plan.create.tool == Tool.CREATE_TRIP
    assert plan.create.arguments == {
        "destination": "Lisbon, Portugal",
        "start_date": "2027-03-12",
        "end_date": "2027-03-20",
        "title": "Lisboa, marzo 2027",
        "privacy": "private",
    }


def test_the_owner_can_name_the_trip_differently_in_wanderlog(lisboa):
    plan = build_plan(lisboa, Report(), title="PRUEBA BORRAR - Lisboa inventada")
    assert plan.create.arguments["title"] == "PRUEBA BORRAR - Lisboa inventada"
    assert plan.create.arguments["destination"] == "Lisbon, Portugal"


def test_an_item_with_a_place_becomes_a_place_with_its_time_and_text(lisboa):
    plan = build_plan(lisboa, Report())
    places = [call.arguments for call in plan.calls if call.tool == Tool.ADD_PLACE]
    assert [place["place"] for place in places] == [
        "Castelo de São Jorge",
        "Time Out Market Lisboa",
        "Palácio Nacional da Pena",
    ]
    assert places[0] == {
        "place": "Castelo de São Jorge",
        "day": "2027-03-13",
        "start_time": "10:00",
        "note": "Actividad: Tranvía 28 y Castillo de San Jorge\n"
        "Precio: 15 EUR (castelodesaojorge.pt, read 2026-12-09)\n"
        "https://castelodesaojorge.pt/es/",
    }


def test_transport_and_items_without_a_place_become_notes_on_their_day(lisboa):
    plan = build_plan(lisboa, Report())
    notes = {
        call.arguments["text"].splitlines()[0]: call
        for call in plan.calls
        if call.tool == Tool.ADD_NOTE
    }
    flight = notes[
        "08:40-23:55 Vuelo: Montevideo (MVD) a Lisboa (LIS), TAP, una escala en San Pablo"
    ]
    assert flight.tool == Tool.ADD_NOTE
    assert flight.arguments["day"] == "2027-03-12"
    assert "Precio: 812 USD (Skiplagged, searched 2026-12-09)" in flight.arguments["text"]
    assert notes["09:10-09:50 Tren: Lisboa Rossio a Sintra"].arguments["day"] == "2027-03-14"
    assert notes["21:00 Taxi al hotel"].tool == Tool.ADD_NOTE


def test_only_the_four_write_tools_are_planned(lisboa):
    plan = build_plan(lisboa, Report())
    assert {call.tool for call in plan.calls} <= {Tool.ADD_PLACE, Tool.ADD_NOTE, Tool.ADD_HOTEL}


def test_lodging_with_a_place_becomes_a_hotel_until_the_next_stay_or_the_last_day():
    text = (
        "# Oporto, mayo 2027\n\nStatus: decided\n\n## Basics\n\n"
        "- **Dates:** 2027-05-01 to 2027-05-06 (fixed)\n\n## Day by day\n"
        "### Day 1, 2027-05-01\n- [lodging] Hotel del centro\n  - place: Hotel Inventado Uno\n"
        "  - price: 80 EUR por noche (Skiplagged, searched 2026-12-09)\n"
        "### Day 4, 2027-05-04\n- [lodging] Casa en el río\n  - place: Hotel Inventado Dos\n"
        "### Day 6, 2027-05-06\n- [lodging] Hotel del aeropuerto\n  - place: Hotel Tres\n"
    )
    report = Report()
    plan = build_plan(text, report)
    hotels = [call.arguments for call in plan.calls if call.tool == Tool.ADD_HOTEL]
    assert hotels == [
        {"hotel": "Hotel Inventado Uno", "check_in": "2027-05-01", "check_out": "2027-05-04"},
        {"hotel": "Hotel Inventado Dos", "check_in": "2027-05-04", "check_out": "2027-05-06"},
    ]
    notes = [call.arguments["text"] for call in plan.calls if call.tool == Tool.ADD_NOTE]
    assert notes[0].endswith("Precio: 80 EUR por noche (Skiplagged, searched 2026-12-09)")
    assert "Hotel del aeropuerto" in notes[-1]
    assert "no night" in report.text()


def oporto(days: str, heading: str = "Oporto, mayo 2027", basics: str = "") -> str:
    """An invented confirmed trip from 2027-05-01 to 2027-05-06 with the given days."""
    return (
        f"# {heading}\n\nStatus: decided\n\n## Basics\n\n"
        f"- **Dates:** 2027-05-01 to 2027-05-06 (fixed)\n{basics}\n## Day by day\n{days}"
    )


ONE_STAY = "### Day 1, 2027-05-01\n- [lodging] Hotel\n  - place: Hotel Inventado Uno\n"


def hotels(text: str) -> list[dict[str, str]]:
    return [c.arguments for c in build_plan(text, Report()).calls if c.tool == Tool.ADD_HOTEL]


def test_the_last_stay_ends_on_its_checkout_not_on_the_trips_end():
    # The trip ends the day the flight home lands; the hotel was left the day before.
    text = oporto(ONE_STAY + "  - checkout: 2027-05-05\n")
    assert hotels(text) == [
        {"hotel": "Hotel Inventado Uno", "check_in": "2027-05-01", "check_out": "2027-05-05"}
    ]


def test_a_last_stay_without_a_checkout_is_refused_rather_than_guessed():
    with pytest.raises(SyncRefused, match="line 11: the last stay needs a `checkout"):
        build_plan(oporto(ONE_STAY), Report())


def test_a_checkout_can_end_a_stay_before_the_next_one_starts():
    text = oporto(
        ONE_STAY + "  - checkout: 2027-05-02\n"
        "### Day 3, 2027-05-03\n- [lodging] Otro\n  - place: Hotel Inventado Dos\n"
        "  - checkout: 2027-05-05\n"
    )
    assert [(h["check_in"], h["check_out"]) for h in hotels(text)] == [
        ("2027-05-01", "2027-05-02"),
        ("2027-05-03", "2027-05-05"),
    ]


@pytest.mark.parametrize(
    ("checkout", "message"),
    [
        ("2027-05-01", "not after check-in"),
        ("2027-05-07", "after the trip's dates"),
        ("2027-05-04", "after the next stay starts"),
        ("pronto", "needs a yyyy-mm-dd date"),
    ],
)
def test_a_checkout_that_cannot_be_right_is_refused(checkout, message):
    text = oporto(
        ONE_STAY + f"  - checkout: {checkout}\n"
        "### Day 3, 2027-05-03\n- [lodging] Otro\n  - place: Hotel Inventado Dos\n"
        "  - checkout: 2027-05-05\n"
    )
    with pytest.raises(SyncRefused, match=message):
        build_plan(text, Report())


def test_the_checkout_line_is_not_sent_as_text():
    text = oporto(ONE_STAY + "  - checkout: 2027-05-05\n")
    sent = json.dumps([c.arguments for c in build_plan(text, Report()).calls])
    assert "checkout" not in sent


# ---------------------------------------------------------------- where the trip is created


MULTI_CITY = "PRUEBA - Norte de Portugal, marzo 2027"
DAY = "### Day 1, 2027-05-01\n- 10:00 [activity] Paseo\n"


def test_the_destination_is_never_taken_from_the_heading(lisboa):
    without = lisboa.replace("- **Wanderlog destination:** Lisbon, Portugal\n", "")
    plan = build_plan(without, Report())
    assert plan.create.arguments["destination"] == ""
    with pytest.raises(SyncRefused, match="no destination for Wanderlog"):
        require_destination(plan, State())


def test_a_multi_city_heading_with_the_destination_field_is_created_where_the_field_says():
    text = oporto(DAY, heading=MULTI_CITY, basics="- **Wanderlog destination:** Porto, Portugal\n")
    plan = build_plan(text, Report())
    assert plan.create.arguments["destination"] == "Porto, Portugal"
    assert plan.create.arguments["title"] == MULTI_CITY


def test_the_destination_flag_overrides_the_field():
    text = oporto(DAY, basics="- **Wanderlog destination:** Porto, Portugal\n")
    plan = build_plan(text, Report(), destination="Braga, Portugal")
    assert plan.create.arguments["destination"] == "Braga, Portugal"


def test_no_trip_is_created_without_a_destination():
    server = Server()
    plan = build_plan(oporto(DAY, heading=MULTI_CITY), Report())
    with pytest.raises(SyncRefused, match="no destination"):
        apply(plan, State(), server, lambda _: None, lambda _: None)
    assert server.writes == []


def test_a_trip_already_created_gets_its_items_without_a_destination():
    server = Server(trips=(TRIP_KEY,))
    state = State(trip_key=TRIP_KEY, create_status=Sent.DONE)
    plan = build_plan(oporto(DAY), Report())
    apply(plan, state, server, lambda _: None, lambda _: None)
    assert [tool for tool, _ in server.writes] == [Tool.ADD_NOTE]


def test_the_command_refuses_a_trip_with_no_destination(tmp_path, capsys):
    trip = tmp_path / "2027-05-oporto.md"
    trip.write_text(oporto(DAY, heading=MULTI_CITY), encoding="utf-8")
    assert main([str(trip)]) == 2
    assert "Wanderlog destination" in capsys.readouterr().err


def test_a_heading_left_out_for_privacy_names_the_trip_after_its_destination():
    text = oporto(
        DAY, heading="Oporto KXPLMB, mayo 2027", basics="- **Wanderlog destination:** Porto\n"
    )
    report = Report()
    plan = build_plan(text, report)
    assert plan.create.arguments["title"] == "Porto"
    assert "Pass --title" in report.text()


def test_a_title_given_is_used_whatever_the_heading():
    text = oporto(DAY, heading="Oporto KXPLMB", basics="- **Wanderlog destination:** Porto\n")
    plan = build_plan(text, Report(), title="Viaje de prueba")
    assert plan.create.arguments["title"] == "Viaje de prueba"


# ---------------------------------------------------------------- what is never sent


def test_nothing_sensitive_or_outside_the_itinerary_reaches_the_server(lisboa):
    server = Server()
    run(lisboa, server)
    sent = json.dumps(server.calls, ensure_ascii=False)
    for value in SENSITIVE:
        assert value not in sent, value


def test_what_was_left_out_for_privacy_is_reported(lisboa):
    report = Report()
    build_plan(lisboa, report)
    text = report.text()
    assert "Left out for privacy" in text
    assert "whole item dropped" in text


def test_a_place_line_that_looks_sensitive_is_dropped_and_the_item_becomes_a_note():
    text = (
        "# Oporto, mayo 2027\n\nStatus: decided\n\n## Basics\n\n"
        "- **Dates:** 2027-05-01 to 2027-05-02 (fixed)\n\n## Day by day\n"
        "### Day 1, 2027-05-01\n- 10:00 [activity] Visita\n  - place: Calle Falsa 1234\n"
    )
    report = Report()
    plan = build_plan(text, report)
    assert [call.tool for call in plan.calls] == [Tool.ADD_NOTE]
    assert "'place' sub-line dropped" in report.text()


# ---------------------------------------------------------------- when it refuses


@pytest.mark.parametrize("status", ["idea", "planning", ""])
def test_a_plan_that_is_not_confirmed_is_refused(status):
    text = confirmed(FIXTURE.read_text(encoding="utf-8")).replace(
        "Status: decided", f"Status: {status}"
    )
    with pytest.raises(SyncRefused, match="not confirmed"):
        build_plan(text, Report())


@pytest.mark.parametrize("status", ["decided", "booked by owner", "done"])
def test_a_confirmed_plan_is_accepted(lisboa, status):
    build_plan(lisboa.replace("Status: decided", f"Status: {status}"), Report())


def test_a_day_outside_the_trips_dates_is_refused(lisboa):
    with pytest.raises(SyncRefused, match="outside the trip's dates"):
        build_plan(lisboa.replace("### Day 5, 2027-03-16", "### Day 5, 2027-04-16"), Report())


def test_a_trip_without_two_dates_is_refused(lisboa):
    with pytest.raises(SyncRefused, match="two dates"):
        build_plan(lisboa.replace("2027-03-12 to 2027-03-20 (fixed)", "marzo"), Report())


def test_the_wanderlog_link_already_in_a_trip_file_is_found():
    assert linked_already(FIXTURE.read_text(encoding="utf-8")) == (
        "https://wanderlog.com/view/inventado/lisboa"
    )


# ---------------------------------------------------------------- sending, once


def test_apply_sends_exactly_the_previewed_calls_in_order(lisboa):
    server = Server()
    plan = build_plan(lisboa, Report())
    run(lisboa, server)
    assert server.calls[0] == (Tool.LIST_TRIPS, {})
    assert server.writes[0] == (Tool.CREATE_TRIP, plan.create.arguments)
    assert server.writes[1:] == [
        (call.tool, {"trip_key": TRIP_KEY, **call.arguments}) for call in plan.calls
    ]


def test_the_run_that_creates_the_trip_stops_for_the_owner_to_check_the_place(lisboa):
    server, state, log = Server(), State(), []
    writes = apply(build_plan(lisboa, Report()), state, server, lambda _: None, log.append)
    assert writes == 1
    assert [tool for tool, _ in server.writes] == [Tool.CREATE_TRIP]
    assert "Lisbon, Portugal" in log[0]
    assert log[1].startswith("STOPPED after creating the trip")
    assert state.trip_key == TRIP_KEY


def test_the_owner_can_say_how_wanderlog_should_look_the_place_up(lisboa):
    plan = build_plan(lisboa, Report(), destination="Lisbon, Lisbon District, Portugal")
    assert plan.create.arguments["destination"] == "Lisbon, Lisbon District, Portugal"
    assert plan.create.arguments["title"] == "Lisboa, marzo 2027"


def test_a_second_run_sends_nothing(lisboa):
    server = Server()
    state = run(lisboa, server)
    first = len(server.writes)
    run(lisboa, server, state)
    assert first == 11
    assert len(server.writes) == first


def test_a_new_item_is_the_only_thing_a_later_run_sends(lisboa):
    server = Server()
    state = run(lisboa, server)
    before = len(server.writes)
    later = lisboa.replace(
        "- 21:00 [taxi] Taxi al hotel", "- 21:00 [taxi] Taxi al hotel\n- 22:00 Cena"
    )
    run(later, server, state)
    assert server.writes[before:] == [
        (Tool.ADD_NOTE, {"trip_key": TRIP_KEY, "text": "22:00 Cena", "day": "2027-03-16"})
    ]


def test_a_changed_item_is_reported_and_the_trip_is_not_created_again(lisboa):
    server = Server()
    state = run(lisboa, server)
    changed = lisboa.replace("Lisboa Rossio a Sintra", "Lisboa Oriente a Sintra")
    shown = preview(build_plan(changed, Report()), state, Report())
    assert "Changed since the last sync: sent before from line" in shown
    run(changed, server, state)
    assert [tool for tool, _ in server.writes].count(Tool.CREATE_TRIP) == 1


def test_a_run_that_dies_midway_resumes_without_repeating_what_went_through(lisboa):
    server = Server(fail_on=4)
    state = State()
    with pytest.raises(McpFailure):
        run(lisboa, server, state)
    lost = server.writes[-1]
    server.fail_on = None
    run(lisboa, server, state)
    sent = [json.dumps(call, sort_keys=True) for call in server.writes]
    # The call that got no answer may have gone through: it is not sent again by itself.
    assert sent.count(json.dumps(lost, sort_keys=True)) == 1
    assert len(sent) == len(set(sent)) == 11
    assert Sent.UNCERTAIN in {entry.status for entry in state.calls.values()}

    run(lisboa, server, state, resend_uncertain=True)
    assert len(server.writes) == 12
    assert {entry.status for entry in state.calls.values()} == {Sent.DONE}


def test_a_create_that_got_no_answer_is_never_repeated_by_itself(lisboa):
    server = Server(fail_on=0)
    state = State()
    with pytest.raises(McpFailure):
        run(lisboa, server, state)
    server.fail_on = None
    with pytest.raises(SyncRefused, match="started creating the trip"):
        run(lisboa, server, state)
    assert [tool for tool, _ in server.writes] == [Tool.CREATE_TRIP]


def test_a_trip_deleted_in_wanderlog_stops_the_run_before_any_write(lisboa):
    server = Server()
    state = run(lisboa, server)
    gone = Server()
    with pytest.raises(SyncRefused, match="no longer in the Wanderlog account"):
        run(lisboa, gone, state)
    assert gone.writes == []


def test_the_state_survives_being_saved_and_read(tmp_path, lisboa):
    state = run(lisboa, Server())
    path = tmp_path / "trip.wanderlog.json"
    save_state(path, state)
    again = load_state(path)
    assert again is not None
    assert (again.trip_key, again.calls) == (TRIP_KEY, state.calls)
    assert load_state(tmp_path / "missing.json") is None


def test_a_state_file_that_cannot_be_read_is_not_replaced(tmp_path):
    path = tmp_path / "trip.wanderlog.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(SyncRefused, match="cannot be read"):
        load_state(path)


def test_a_folder_where_the_state_file_goes_is_not_a_trip_never_synced(tmp_path):
    path = tmp_path / "trip.wanderlog.json"
    path.mkdir()
    with pytest.raises(SyncRefused, match="cannot be read"):
        load_state(path)


# ---------------------------------------------------------------- the command


def test_the_preview_shows_every_call_and_sends_nothing(tmp_path, lisboa, capsys, monkeypatch):
    def no_server():
        raise AssertionError("a preview must not start the server")

    monkeypatch.setattr("wanderlog_sync.live_caller", no_server)
    trip = tmp_path / "2027-03-lisboa.md"
    trip.write_text(lisboa, encoding="utf-8")
    assert main([str(trip)]) == 0
    out = capsys.readouterr().out
    assert "To send: 11 of 11 calls." in out
    assert "[new] wanderlog_create_trip" in out
    assert "place: Castelo de São Jorge" in out
    assert "preview only, nothing was sent" in out
    assert not (tmp_path / "2027-03-lisboa.wanderlog.json").exists()
    for value in SENSITIVE:
        assert value not in out.split("Left out for privacy")[0], value


def test_the_command_refuses_a_file_that_already_links_a_trip(tmp_path, capsys):
    trip = tmp_path / "2027-03-lisboa.md"
    text = FIXTURE.read_text(encoding="utf-8").replace("Status: planning", "Status: decided")
    trip.write_text(text, encoding="utf-8")
    assert main([str(trip), "--apply"]) == 2
    assert "would duplicate the trip" in capsys.readouterr().err


def test_the_command_refuses_to_keep_its_state_in_a_tracked_folder(capsys):
    assert main([str(FIXTURE), "--apply"]) == 2
    assert "is not ignored" in capsys.readouterr().err


# ---------------------------------------------------------------- names checked first

UNKNOWN = "Time Out Market Lisboa"


def test_every_name_is_checked_before_the_first_item_is_written(lisboa):
    server, log = Server(), []
    state = run(lisboa, server)
    server.calls.clear()
    later = build_plan(lisboa.replace("Castelo de São Jorge", "Castelo de Sao Jorge"), Report())
    assert apply(later, state, server, lambda _: None, log.append) == 0
    # Only the name still to be sent is searched, and the run stops with nothing written.
    assert server.searches == ["Castelo de Sao Jorge"]
    assert server.writes == []
    assert "likely match: Castelo de Sao Jorge — Lisboa, Portugal" in "\n".join(log)
    assert log[-1].startswith("STOPPED before writing any item")


def test_the_run_after_the_owner_read_the_matches_writes_without_searching_again(lisboa):
    server, state = Server(), State()
    plan = build_plan(lisboa, Report())
    apply(plan, state, server, lambda _: None, lambda _: None)  # creates the trip, stops
    apply(plan, state, server, lambda _: None, lambda _: None)  # shows the matches, stops
    assert [tool for tool, _ in server.writes] == [Tool.CREATE_TRIP]
    searched = list(server.searches)
    assert searched
    assert set(state.checked) == set(searched)
    server.calls.clear()
    apply(plan, state, server, lambda _: None, lambda _: None)
    assert server.searches == []
    assert len(server.writes) == len(plan.calls)


def test_a_wrong_match_fixed_in_the_trip_file_is_shown_again_before_it_is_written(lisboa):
    server, state, log = Server(), State(), []
    plan = build_plan(lisboa, Report())
    apply(plan, state, server, lambda _: None, lambda _: None)
    apply(plan, state, server, lambda _: None, lambda _: None)
    server.calls.clear()
    fixed = build_plan(lisboa.replace(UNKNOWN, "Mercado da Ribeira"), Report())
    assert apply(fixed, state, server, lambda _: None, log.append) == 0
    assert server.searches == ["Mercado da Ribeira"]
    assert server.writes == []
    apply(fixed, state, server, lambda _: None, lambda _: None)
    places = [arguments["place"] for tool, arguments in server.writes if tool == Tool.ADD_PLACE]
    assert "Mercado da Ribeira" in places
    assert UNKNOWN not in places


def test_the_matches_shown_are_kept_in_the_state_file(tmp_path):
    path = tmp_path / "trip.wanderlog.json"
    matches = {"Sitio": "Sitio — Lisboa, Portugal"}
    save_state(path, State(trip_key=TRIP_KEY, create_status=Sent.DONE, checked=matches))
    assert load_state(path).checked == {"Sitio": "Sitio — Lisboa, Portugal"}


def test_a_state_file_from_before_the_matches_were_kept_shows_every_name_again(tmp_path):
    path = tmp_path / "trip.wanderlog.json"
    save_state(path, State(trip_key=TRIP_KEY, create_status=Sent.DONE))
    document = json.loads(path.read_text(encoding="utf-8"))
    del document["checked"]
    path.write_text(json.dumps(document), encoding="utf-8")
    assert load_state(path).checked == {}


def test_a_name_wanderlog_cannot_find_refuses_the_run_before_any_item_is_written(lisboa):
    server = Server(unknown=(UNKNOWN, "Palácio Nacional da Pena"))
    with pytest.raises(SyncRefused) as refusal:
        run(lisboa, server)
    assert [tool for tool, _ in server.writes] == [Tool.CREATE_TRIP]
    message = str(refusal.value)
    assert "nothing was written" in message
    assert f"'{UNKNOWN}': no result" in message
    assert "'Palácio Nacional da Pena': no result" in message
    assert "Castelo" not in message


@pytest.mark.parametrize("missing_id", ["undefined", "null"])
def test_a_first_result_that_is_not_a_place_refuses_the_run(lisboa, missing_id):
    server = Server(not_places=(UNKNOWN,))
    server.missing_id = missing_id
    with pytest.raises(SyncRefused, match="is not a place Wanderlog can add"):
        run(lisboa, server)
    assert [tool for tool, _ in server.writes] == [Tool.CREATE_TRIP]


def test_a_search_answer_that_cannot_be_read_counts_as_no_result(lisboa):
    state = run(lisboa, Server())
    later = lisboa.replace(UNKNOWN, "Mercado da Ribeira")

    def garbled(tool: str, arguments: dict[str, Any]) -> str:
        if tool == Tool.SEARCH_PLACES:
            return "Something new the script has never seen"
        return Server(trips=(TRIP_KEY,))(tool, arguments)

    with pytest.raises(SyncRefused, match="'Mercado da Ribeira': no result"):
        apply(build_plan(later, Report()), state, garbled, lambda _: None, lambda _: None)


# ---------------------------------------------------------------- refused, not uncertain


def test_a_place_the_server_cannot_find_is_recorded_as_refused_and_the_run_stops(
    lisboa, monkeypatch
):
    monkeypatch.setattr("wanderlog_sync.check_places", lambda *_args, **_kw: None)
    server, state = Server(unknown=(UNKNOWN,)), State()
    with pytest.raises(SyncRefused, match=f"Wanderlog did not add '{UNKNOWN}'"):
        run(lisboa, server, state)
    assert server.writes[-1][1]["place"] == UNKNOWN
    statuses = {entry.status for entry in state.calls.values()}
    assert Sent.REFUSED in statuses
    assert Sent.UNCERTAIN not in statuses


def test_a_refused_place_fixed_in_the_trip_file_is_not_reported_and_is_forgotten(
    lisboa, monkeypatch
):
    monkeypatch.setattr("wanderlog_sync.check_places", lambda *_args, **_kw: None)
    server, state = Server(unknown=(UNKNOWN,)), State()
    with pytest.raises(SyncRefused):
        run(lisboa, server, state)
    fixed = lisboa.replace(UNKNOWN, "Mercado da Ribeira")
    shown = preview(build_plan(fixed, Report()), state, Report())
    assert "Changed since the last sync" not in shown
    run(fixed, server, state)
    assert {entry.status for entry in state.calls.values()} == {Sent.DONE}
    assert "Changed since the last sync" not in preview(
        build_plan(fixed, Report()), state, Report()
    )


def test_a_refused_place_still_in_the_trip_file_is_sent_again(lisboa, monkeypatch):
    monkeypatch.setattr("wanderlog_sync.check_places", lambda *_args, **_kw: None)
    server, state = Server(unknown=(UNKNOWN,)), State()
    with pytest.raises(SyncRefused):
        run(lisboa, server, state)
    assert "[refused before, sends again] wanderlog_add_place" in preview(
        build_plan(lisboa, Report()), state, Report()
    )
    server.unknown.clear()
    run(lisboa, server, state)
    places = [arguments["place"] for tool, arguments in server.writes if tool == Tool.ADD_PLACE]
    assert places.count(UNKNOWN) == 2
    assert {entry.status for entry in state.calls.values()} == {Sent.DONE}


def test_an_uncertain_call_no_longer_in_the_trip_file_is_not_called_sent(lisboa):
    server = Server(fail_on=4)
    state = State()
    with pytest.raises(McpFailure):
        run(lisboa, server, state)
    lost_line = next(e.line for e in state.calls.values() if e.status == Sent.UNCERTAIN)
    text = lisboa.splitlines()
    text[lost_line - 1] += " (cambiado)"
    shown = preview(build_plan("\n".join(text), Report()), state, Report())
    assert f"started before from line {lost_line}" in shown
    assert "it may not have been added" in shown


@pytest.mark.parametrize(
    ("tool", "answer"),
    [
        (Tool.ADD_PLACE, "Place not found\n\nTry a more specific name or use search."),
        (Tool.ADD_PLACE, 'No place found matching "Sitio inventado" near Lisboa'),
        (Tool.ADD_HOTEL, "Place not found\n\nTry a more specific name or use search."),
        (Tool.ADD_HOTEL, 'No hotel found matching "Hotel inventado" near Lisboa'),
    ],
)
def test_the_answers_that_say_nothing_was_added_are_refusals(tool, answer):
    assert refused(tool, answer)


@pytest.mark.parametrize(
    ("tool", "answer"),
    [
        # Each tool's own "no match" text only.
        (Tool.ADD_PLACE, 'No hotel found matching "Hotel inventado" near Lisboa'),
        (Tool.ADD_HOTEL, 'No place found matching "Sitio inventado" near Lisboa'),
        (Tool.ADD_NOTE, "Place not found"),
        # The place went in and a follow-up op failed: it may be in Wanderlog.
        (Tool.ADD_PLACE, "Unexpected error: op rejected"),
        (Tool.ADD_PLACE, "Request to GET /api/x failed: fetch failed"),
        (Tool.ADD_PLACE, "Wanderlog session invalid or expired"),
        # Not a prefix match: the whole first line is "Place not found".
        (Tool.ADD_PLACE, "Place not found, but the block was inserted"),
        # Also thrown before any write by the 0.3.1 source, but never seen from the real
        # server: left uncertain on purpose, so an unknown text never reads as "not added".
        (Tool.ADD_PLACE, "Place 'ChIJinvented' not found"),
        (Tool.ADD_PLACE, ""),
    ],
)
def test_every_other_error_stays_uncertain(tool, answer):
    assert not refused(tool, answer)


def test_an_error_that_is_not_a_refusal_leaves_the_call_uncertain(lisboa):
    state = run(lisboa, Server())
    later = lisboa.replace(UNKNOWN, "Mercado da Ribeira")

    def failing(tool: str, arguments: dict[str, Any]) -> str:
        if tool == Tool.ADD_PLACE:
            raise ToolError("Unexpected error: op rejected")
        return Server(trips=(TRIP_KEY,))(tool, arguments)

    plan = build_plan(later, Report())
    apply(plan, state, failing, lambda _: None, lambda _: None)  # shows the new match, stops
    with pytest.raises(ToolError):
        apply(plan, state, failing, lambda _: None, lambda _: None)
    assert Sent.UNCERTAIN in {entry.status for entry in state.calls.values()}


# ---------------------------------------------------------------- the plan-trip sections


def test_the_plan_trip_sections_change_no_call(lisboa):
    sections = (FIXTURE.parent / "plan-trip-sections.md").read_text(encoding="utf-8")
    planned = build_plan(lisboa.replace("## Flights", sections + "## Flights", 1), Report())
    plain = build_plan(lisboa, Report())

    def fingerprints(plan):
        return [call.fingerprint for call in (plan.create, *plan.calls)]

    assert fingerprints(planned) == fingerprints(plain)
    assert "CANARIO" not in json.dumps([c.arguments for c in planned.calls], ensure_ascii=False)


# ---------------------------------------------------------------- the state file, on disk
#
# Every run here is the command itself, so it starts from what the last one left in the state
# file and nothing is remembered in memory. No tool deletes anything in Wanderlog, so a call
# the file forgets is a place, a note or a whole trip added twice.


@pytest.fixture
def synced_trip(tmp_path, lisboa) -> Path:
    trip = tmp_path / "2027-03-lisboa.md"
    trip.write_text(lisboa, encoding="utf-8")
    return trip


@pytest.fixture
def command(monkeypatch):
    """`wanderlog_sync.py <trip> --apply`, with the server replaced."""

    def command(trip: Path, server: Server, *options: str) -> int:
        monkeypatch.setattr("wanderlog_sync.live_caller", lambda: nullcontext(server))
        return main([str(trip), "--apply", *options])

    return command


def saved(trip: Path) -> dict[str, Any]:
    return json.loads(trip.with_suffix(".wanderlog.json").read_text(encoding="utf-8"))


def saved_statuses(trip: Path) -> list[str]:
    return [entry["status"] for entry in saved(trip)["calls"].values()]


def as_sent(server: Server) -> list[str]:
    return [json.dumps(write, sort_keys=True) for write in server.writes]


def test_a_run_that_dies_midway_is_resumed_from_the_file_and_nothing_is_sent_twice(
    synced_trip, command
):
    server = Server(fail_on=4)
    assert command(synced_trip, server) == 0  # creates the trip, stops
    assert command(synced_trip, server) == 0  # shows the matches, stops
    assert command(synced_trip, server) == 1  # adds three items, the fourth gets no answer
    lost = as_sent(server)[-1]
    assert saved_statuses(synced_trip).count("uncertain") == 1

    server.fail_on = None
    assert command(synced_trip, server) == 0
    assert command(synced_trip, server) == 0
    sent = as_sent(server)
    assert len(sent) == len(set(sent)) == 11
    assert saved_statuses(synced_trip).count("uncertain") == 1

    assert command(synced_trip, server, "--resend-uncertain") == 0
    assert as_sent(server)[11:] == [lost]
    assert set(saved_statuses(synced_trip)) == {"sent"}


def test_a_state_file_that_cannot_be_looked_at_sends_nothing(synced_trip, command, capsys):
    state = synced_trip.with_suffix(".wanderlog.json")
    state.symlink_to(state)  # a link to itself: there, and opening it fails
    server = Server()

    assert command(synced_trip, server) == 2
    said = capsys.readouterr().err
    assert "refused, nothing sent" in said and f"{state} cannot be read" in said
    assert server.calls == []
    assert state.is_symlink()


def test_resending_without_applying_is_refused_and_nothing_is_touched(
    synced_trip, command, capsys, monkeypatch
):
    assert command(synced_trip, Server()) == 0  # creates the trip
    state = synced_trip.with_suffix(".wanderlog.json")
    before = state.read_bytes()
    capsys.readouterr()

    def no_server():
        raise AssertionError("a refused command line must not start the server")

    monkeypatch.setattr("wanderlog_sync.live_caller", no_server)
    with pytest.raises(SystemExit) as error:
        main([str(synced_trip), "--resend-uncertain"])

    assert error.value.code == 2 and state.read_bytes() == before
    said = capsys.readouterr()
    assert "--resend-uncertain only works with --apply" in said.err and said.out == ""


def test_resending_without_applying_is_refused_before_any_file_is_read(tmp_path, capsys):
    with pytest.raises(SystemExit):
        main([str(tmp_path / "no-such-trip.md"), "--resend-uncertain"])

    err = capsys.readouterr().err
    assert "only works with --apply" in err and "no such trip file" not in err


@pytest.mark.parametrize("trip", ["", ".", "/"])
def test_a_folder_given_as_the_trip_is_no_such_trip_file(trip, capsys):
    assert main([trip]) == 2

    assert "no such trip file" in capsys.readouterr().err


def test_a_trip_creation_with_no_answer_is_not_sent_again_by_the_next_run(
    synced_trip, command, capsys
):
    server = Server(fail_on=0)
    assert command(synced_trip, server) == 1
    assert saved(synced_trip)["create_status"] == "uncertain"

    server.fail_on = None
    assert command(synced_trip, server) == 2
    assert "started creating the trip" in capsys.readouterr().err
    assert [tool for tool, _ in server.writes] == [Tool.CREATE_TRIP]


def test_after_a_full_sync_the_file_holds_every_call_as_sent_and_the_matches_shown(
    synced_trip, command
):
    server = Server()
    for _ in range(3):
        assert command(synced_trip, server) == 0

    state = saved(synced_trip)
    assert (state["trip_key"], state["create_status"]) == (TRIP_KEY, "sent")
    assert saved_statuses(synced_trip) == ["sent"] * 10
    assert set(state["checked"]) == set(server.searches)
    assert len(state["checked"]) == 3


def test_a_place_the_server_refused_is_read_back_as_refused_and_sent_again(
    synced_trip, command, capsys
):
    server = Server()
    assert command(synced_trip, server) == 0
    assert command(synced_trip, server) == 0
    server.unknown.add(UNKNOWN)  # the search found it, adding it does not
    assert command(synced_trip, server) == 2
    assert f"Wanderlog did not add '{UNKNOWN}'" in capsys.readouterr().err
    assert saved_statuses(synced_trip).count("refused") == 1
    assert "uncertain" not in saved_statuses(synced_trip)

    server.unknown.clear()
    assert command(synced_trip, server) == 0
    assert "[refused before, sends again] wanderlog_add_place" in capsys.readouterr().out
    places = [arguments.get("place") for _, arguments in server.writes]
    assert places.count(UNKNOWN) == 2
    assert set(saved_statuses(synced_trip)) == {"sent"}


SYNCED_DAY = (
    "### Day 1, 2027-05-01\n- [lodging] Casa inventada\n  - place: Hotel Inventado Uno\n"
    "  - checkout: 2027-05-03\n- 10:00 [activity] Paseo\n  - place: Mirador Inventado\n"
    "- 21:00 Cena en el puerto\n"
)
# A state file as an earlier version of the script wrote it for the trip above. Written out, not
# built: if the way a call is recognised changes, every item here reads as new and is sent again.
SYNCED_STATE = """{
  "version": 1,
  "trip_key": "abcdefinvented",
  "create_fingerprint": "b3d458c760844563",
  "create_status": "sent",
  "calls": {
    "c760443609b265f1": {"status": "sent", "tool": "wanderlog_add_hotel", "line": 12, "answer": ""},
    "9d4ad546a364131c": {"status": "sent", "tool": "wanderlog_add_note", "line": 12, "answer": ""},
    "2b9f7b5d14a9f197": {"status": "sent", "tool": "wanderlog_add_place", "line": 15, "answer": ""},
    "27a9809613ed4491": {"status": "sent", "tool": "wanderlog_add_note", "line": 17, "answer": ""}
  },
  "checked": {}
}"""


def test_a_trip_synced_before_sends_nothing_and_reports_no_change(tmp_path, command, capsys):
    trip = tmp_path / "2027-05-oporto.md"
    basics = "- **Wanderlog destination:** Porto, Portugal\n"
    trip.write_text(oporto(SYNCED_DAY, basics=basics), encoding="utf-8")
    trip.with_suffix(".wanderlog.json").write_text(SYNCED_STATE, encoding="utf-8")
    server = Server(trips=(TRIP_KEY,))

    assert command(trip, server) == 0

    assert server.writes == []
    assert server.searches == []
    out = capsys.readouterr().out
    assert "To send: 0 of 5 calls." in out
    assert "Changed since the last sync" not in out


# The calls of the Lisbon fixture as they are recognised today, the trip's creation first.
LISBOA_CALLS = [
    ("14fe07aec319ddd3", "wanderlog_create_trip"),
    ("e1063d5ed087523e", "wanderlog_add_note"),
    ("4696c0ca03320587", "wanderlog_add_note"),
    ("a466c2ec44d3c602", "wanderlog_add_place"),
    ("05950b8e530831d6", "wanderlog_add_place"),
    ("e8d8d3b7af9f0f32", "wanderlog_add_note"),
    ("a0934bb1db36c340", "wanderlog_add_place"),
    ("111a07352eabaa08", "wanderlog_add_note"),
    ("c4563369e35f0e59", "wanderlog_add_note"),
    ("1fa40ae01b5a4891", "wanderlog_add_note"),
    ("6f82655c7c661dab", "wanderlog_add_note"),
]


def test_the_lisbon_trips_calls_keep_the_fingerprints_a_synced_trip_holds(lisboa):
    plan = build_plan(lisboa, Report())
    assert [(call.fingerprint, call.tool) for call in (plan.create, *plan.calls)] == LISBOA_CALLS


# ---------------------------------------------------------------- a damaged state file


def sent_call(**changes: Any) -> dict[str, Any]:
    return {"status": "sent", "tool": "wanderlog_add_note", "line": 12, "answer": "ok", **changes}


def state_document(**changes: Any) -> dict[str, Any]:
    """A state file as the script writes it, for a trip already created."""
    document = {
        "version": 1,
        "trip_key": TRIP_KEY,
        "create_fingerprint": "0123456789abcdef",
        "create_status": "sent",
        "calls": {},
        "checked": {},
    }
    return {**document, **changes}


def one_call(**changes: Any) -> dict[str, Any]:
    return state_document(calls={"aaaa": sent_call(**changes)})


def not_created(create_status: str, **changes: Any) -> dict[str, Any]:
    return state_document(trip_key="", create_status=create_status, **changes)


def state_without(field: str) -> dict[str, Any]:
    return {key: value for key, value in state_document().items() if key != field}


NO_STATUS = {key: value for key, value in sent_call().items() if key != "status"}
A_CALL = {"aaaa": sent_call()}
A_MATCH = {"Sitio": "Sitio, Lisboa"}

DAMAGED = {
    # The issue's rows: each of these sends an item again or creates a second trip.
    "status in capitals": (one_call(status="Sent"), 'line 12 has status "Sent"'),
    "no status": (state_document(calls={"aaaa": NO_STATUS}), "line 12 has status null"),
    "unknown create_status": (not_created("done"), 'create_status is "done"'),
    "null trip_key": (state_document(trip_key=None), "trip_key is null"),
    "empty trip_key after a create": (not_created("sent"), "create_status is"),
    # Combinations the script never writes.
    "key, never created": (state_document(create_status=""), "create_status is"),
    "key, create uncertain": (state_document(create_status="uncertain"), "create_status is"),
    "key, create refused": (state_document(create_status="refused"), "create_status is"),
    "no key, create refused": (not_created("refused"), "create_status is"),
    "no key, calls sent": (not_created("", calls=A_CALL, checked={}), "no trip_key"),
    "no key, names checked": (not_created("", checked=A_MATCH), "no trip_key"),
    "create uncertain, calls": (not_created("uncertain", calls=A_CALL), "no trip_key"),
    "create uncertain, names": (not_created("uncertain", checked=A_MATCH), "no trip_key"),
    # A required field that is not there.
    "no trip_key": (state_without("trip_key"), "trip_key is missing"),
    "no create_fingerprint": (state_without("create_fingerprint"), "create_fingerprint is missing"),
    "no create_status": (state_without("create_status"), "create_status is missing"),
    "no calls": (state_without("calls"), "calls is missing"),
    # Wrong types.
    "trip_key a number": (state_document(trip_key=5), "trip_key is 5"),
    "null create_status": (state_document(create_status=None), "create_status is null"),
    "null create_fingerprint": (state_document(create_fingerprint=None), "create_fingerprint is"),
    "calls a list": (state_document(calls=[]), "calls is not an object"),
    "a call that is text": (state_document(calls={"aaaa": "sent"}), "call aaaa is not an object"),
    "unknown tool": (one_call(tool="wanderlog_add_flight"), "line 12 has tool"),
    "line as text": (one_call(line="12"), "call aaaa has line"),
    "line a boolean": (one_call(line=True), "call aaaa has line"),
    "null answer": (one_call(answer=None), "line 12 has answer null"),
    "checked a list": (state_document(checked=[]), "checked is not"),
    "checked match a number": (state_document(checked={"Sitio": 1}), "checked is not"),
}


def with_state_file(tmp_path: Path, text: str, document: dict[str, Any]) -> tuple[Path, Path]:
    trip = tmp_path / "2027-03-lisboa.md"
    trip.write_text(text, encoding="utf-8")
    state_path = tmp_path / "2027-03-lisboa.wanderlog.json"
    state_path.write_text(json.dumps(document), encoding="utf-8")
    return trip, state_path


def no_server() -> None:
    raise AssertionError("the server must not be started")


@pytest.mark.parametrize(("document", "said"), DAMAGED.values(), ids=DAMAGED.keys())
def test_a_damaged_state_file_refuses_before_any_call(
    tmp_path, lisboa, capsys, monkeypatch, document, said
):
    monkeypatch.setattr("wanderlog_sync.live_caller", no_server)
    trip, state_path = with_state_file(tmp_path, lisboa, document)
    before = state_path.read_text(encoding="utf-8")
    assert main([str(trip), "--apply"]) == 2
    error = capsys.readouterr().err
    assert "is damaged: " in error
    assert said in error
    assert "deleting it can create the trip twice" in error
    assert state_path.read_text(encoding="utf-8") == before


def test_a_preview_refuses_a_damaged_state_file_too(tmp_path, lisboa, capsys):
    trip, _ = with_state_file(tmp_path, lisboa, one_call(status="Sent"))
    assert main([str(trip)]) == 2
    captured = capsys.readouterr()
    assert "is damaged: " in captured.err
    assert captured.out == ""


# A valid file of each kind the script writes, or the skill says to edit, as literal JSON.
THREE_CALLS = {
    "aaaa": sent_call(),
    "bbbb": sent_call(status="uncertain", tool="wanderlog_add_place", line=13, answer=""),
    # Also how the skill says to correct an old refusal: the status set to "refused" by hand.
    "cccc": sent_call(status="refused", tool="wanderlog_add_hotel", line=14),
}
NOTHING_SENT = not_created("", create_fingerprint="")
LOADED = State(TRIP_KEY, "0123456789abcdef", Sent.DONE)


@pytest.mark.parametrize(
    ("document", "state"),
    [
        (
            state_document(calls=THREE_CALLS, checked=A_MATCH),
            State(
                TRIP_KEY,
                "0123456789abcdef",
                Sent.DONE,
                {
                    "aaaa": SentCall(Sent.DONE, Tool.ADD_NOTE, 12, "ok"),
                    "bbbb": SentCall(Sent.UNCERTAIN, Tool.ADD_PLACE, 13, ""),
                    "cccc": SentCall(Sent.REFUSED, Tool.ADD_HOTEL, 14, "ok"),
                },
                A_MATCH,
            ),
        ),
        (not_created("uncertain"), State("", "0123456789abcdef", Sent.UNCERTAIN)),
        (NOTHING_SENT, State()),
        ({k: v for k, v in state_document().items() if k != "checked"}, LOADED),
    ],
    ids=["all three call statuses", "uncertain create", "nothing sent", "no checked"],
)
def test_every_valid_state_file_still_loads(tmp_path, document, state):
    path = tmp_path / "trip.wanderlog.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    assert load_state(path) == state


def test_a_valid_state_file_reaches_the_server_and_its_calls_are_not_sent_again(
    tmp_path, lisboa, monkeypatch
):
    plan = build_plan(lisboa, Report())
    done = next(call for call in plan.calls if call.tool == Tool.ADD_PLACE)
    calls = {done.fingerprint: sent_call(tool=str(done.tool), line=done.line)}
    server = Server(trips=(TRIP_KEY,))
    monkeypatch.setattr("wanderlog_sync.live_caller", lambda: nullcontext(server))
    trip, _ = with_state_file(tmp_path, lisboa, state_document(calls=calls))
    assert main([str(trip), "--apply"]) == 0
    assert server.calls[0] == (Tool.LIST_TRIPS, {})
    assert Tool.CREATE_TRIP not in [tool for tool, _ in server.calls]
    assert done.arguments["place"] not in server.searches


def test_the_saved_file_keeps_the_shape_it_had(tmp_path):
    path = tmp_path / "trip.wanderlog.json"
    calls = {"aaaa": SentCall(Sent.UNCERTAIN, Tool.ADD_NOTE, 12)}
    save_state(path, State(TRIP_KEY, "f00d", Sent.DONE, calls, {"Sitio": "Sitio, Lisboa"}))
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "version": 1,
        "trip_key": TRIP_KEY,
        "create_fingerprint": "f00d",
        "create_status": "sent",
        "calls": {
            "aaaa": {"status": "uncertain", "tool": "wanderlog_add_note", "line": 12, "answer": ""}
        },
        "checked": {"Sitio": "Sitio, Lisboa"},
    }
    save_state(path, State())
    assert json.loads(path.read_text(encoding="utf-8"))["create_status"] == ""


@pytest.mark.parametrize(
    ("unknown", "result"),
    [((), Sent.DONE), ((UNKNOWN,), Sent.REFUSED)],
    ids=["added", "not found"],
)
def test_the_file_is_saved_as_uncertain_before_a_call_and_with_its_result_after(
    lisboa, monkeypatch, unknown, result
):
    monkeypatch.setattr("wanderlog_sync.check_places", lambda *_args, **_kw: None)
    server, state = Server(unknown=unknown), State()
    saved: list[list[Sent]] = []

    def save(current: State) -> None:
        saved.append([call.status for call in current.calls.values()])

    plan = build_plan(lisboa, Report())
    apply(plan, state, server, save, lambda _: None)  # creates the trip and stops
    with suppress(SyncRefused):
        apply(plan, state, server, save, lambda _: None)
    assert [statuses[-1] for statuses in saved[-2:]] == [Sent.UNCERTAIN, result]


# ---------------------------------------------------------------- what the trip file says and
# the script cannot read

ONE_DAY = "### Day 1, 2027-05-01\n- 10:00 [activity] Paseo\n"


def test_a_mistyped_destination_field_is_named_when_the_sync_is_refused(tmp_path, capsys):
    trip = tmp_path / "2027-05-oporto.md"
    basics = "- **Wanderlog destination**: Porto, Portugal\n"
    trip.write_text(oporto("", basics=basics), encoding="utf-8")

    assert main([str(trip)]) == 2

    err = capsys.readouterr().err
    assert "no destination for Wanderlog" in err
    assert "line 8: not read: it looks like the 'Wanderlog destination' field" in err


def test_a_destination_written_twice_is_reported_and_the_first_is_used():
    report = Report()
    basics = "- **Wanderlog destination:** Porto, Portugal\n- **Wanderlog destination:** Lisbon\n"

    plan = build_plan(oporto("", basics=basics), report)

    assert plan.create.arguments["destination"] == "Porto, Portugal"
    [note] = [n for n in report.notes if "Wanderlog destination" in n]
    assert note.startswith("line 9:") and note.endswith("the first one is used")


@pytest.mark.parametrize(
    "written",
    [
        "2027-05-01 or 2027-05-02 to 2027-05-06",
        "2027-05-06 to 2027-05-01",
        "2027-05-01 to 2027-05-32",
        "2027-05-01",
    ],
)
def test_dates_that_are_not_understood_are_refused(written):
    text = oporto(ONE_DAY).replace("2027-05-01 to 2027-05-06 (fixed)", written)

    with pytest.raises(SyncRefused, match="`Dates` under Basics needs two dates"):
        build_plan(text, Report())


def test_the_refusal_comes_with_the_line_that_says_what_is_wrong_with_the_dates(tmp_path, capsys):
    trip = tmp_path / "2027-05-oporto.md"
    basics = "- **Wanderlog destination:** Porto, Portugal\n"
    text = oporto(ONE_DAY, basics=basics).replace("2027-05-01 to", "2027-05-01 or 2027-05-02 to")
    trip.write_text(text, encoding="utf-8")

    assert main([str(trip)]) == 2

    assert "line 7: Dates is not understood" in capsys.readouterr().err


def test_a_date_in_a_remark_changes_nothing_that_is_sent():
    plain, remark = (
        build_plan(oporto(ONE_DAY).replace("(fixed)", note), Report())
        for note in ("(fixed)", "(fixed on 2026-12-01)")
    )

    assert plain == remark


def test_a_remark_left_unfilled_after_the_dates_syncs_and_is_said():
    report = Report()
    text = oporto(ONE_DAY).replace("(fixed)", "(<fixed | flexible by N days>)")

    plan = build_plan(text, report)

    assert plan.create.arguments["start_date"] == "2027-05-01"
    assert plan.create.arguments["end_date"] == "2027-05-06"
    assert [note for note in report.notes if "remark after the dates" in note]


def test_half_filled_dates_are_refused_with_the_line_that_says_why(tmp_path, capsys):
    trip = tmp_path / "2027-05-oporto.md"
    basics = "- **Wanderlog destination:** Porto, Portugal\n"
    text = oporto(ONE_DAY, basics=basics).replace("2027-05-06 (fixed)", "<to>")
    trip.write_text(text, encoding="utf-8")

    assert main([str(trip)]) == 2

    assert "line 7: Dates has a date and a '<...>'" in capsys.readouterr().err


PASEO = "- 10:00 [activity] Paseo"
UNREAD_DAY_PLANS = {
    "a mistyped day": (PASEO, f"#### Day 2, 2027-05-02\n{PASEO}"),
    "two hashes": (PASEO, f"## Day 2, 2027-05-02\n{PASEO}"),
    "another bullet": (PASEO, "* 10:00 [activity] Paseo"),
    "a mistyped sub-line": ("  - place: Mirador", "  * place: Mirador"),
    "a remark": (PASEO, f"Una idea suelta.\n{PASEO}"),
    "a placeholder": (PASEO, f"{PASEO} <a confirmar>"),
    "no first day": ("### Day 1, 2027-05-01\n", ""),
    "the section": ("## Day by day", "## Day by Day"),
    "no section": ("## Day by day", "## Otra cosa"),
}  # fmt: skip


@pytest.mark.parametrize("old, new", UNREAD_DAY_PLANS.values(), ids=UNREAD_DAY_PLANS)
def test_a_synced_trip_with_a_line_that_cannot_be_read_sends_nothing(
    tmp_path, monkeypatch, capsys, old, new
):
    trip = tmp_path / "2027-05-oporto.md"
    basics = "- **Wanderlog destination:** Porto, Portugal\n"
    text = oporto(SYNCED_DAY, basics=basics)
    assert old in text
    trip.write_text(text.replace(old, new, 1), encoding="utf-8")
    state = trip.with_suffix(".wanderlog.json")
    state.write_text(SYNCED_STATE, encoding="utf-8")

    def no_server():
        raise AssertionError("the server was started")

    monkeypatch.setattr("wanderlog_sync.live_caller", no_server)

    for options in ([], ["--apply"]):
        assert main([str(trip), *options]) == 2
        out, err = capsys.readouterr()
        assert "refused, nothing sent" in err and out == ""  # no list of what to delete by hand
        assert re.search(r"lines? \d+", err)
    assert state.read_text(encoding="utf-8") == SYNCED_STATE


def test_a_mistyped_day_is_what_is_said_and_not_the_checkout_it_hides(tmp_path, capsys):
    trip = tmp_path / "2027-05-oporto.md"
    other = "- [lodging] Otro\n  - place: Hotel Inventado Dos\n"
    days = f"{ONE_STAY}### Day 2, 2027-05-02\n- [bus] Uno\n### Day 3: 2027-05-03\n{other}"
    trip.write_text(oporto(days), encoding="utf-8")

    assert main([str(trip)]) == 2

    err = capsys.readouterr().err
    assert "line 15: not read as a day" in err and "the last stay needs" not in err


@pytest.mark.parametrize("synced", [False, True])
def test_a_plan_that_is_still_the_templates_is_refused(tmp_path, capsys, synced):
    template = (REPO / "trips" / "_template.md").read_text(encoding="utf-8")
    day = template[template.index("### Day 1, <") : template.index("## Research notes")]
    trip = tmp_path / "2027-05-oporto.md"
    basics = "- **Wanderlog destination:** Porto, Portugal\n"
    trip.write_text(oporto(day, basics=basics), encoding="utf-8")
    if synced:
        trip.with_suffix(".wanderlog.json").write_text(SYNCED_STATE, encoding="utf-8")

    assert main([str(trip)]) == 2

    out, err = capsys.readouterr()
    assert out == "" and "is still the template's" in err


def test_a_file_with_no_day_plan_is_refused():
    text = oporto(ONE_DAY)
    text = text[: text.index("## Day by day")] + "## Research notes\n"

    with pytest.raises(SyncRefused, match="the file has no '## Day by day' section"):
        build_plan(text, Report())


@pytest.mark.parametrize("heading", ["# Wanderlog", "##Tips"])
def test_a_section_name_above_the_wanderlog_link_does_not_hide_the_trip_already_made(heading):
    link = "- Link: https://wanderlog.com/view/inventado/oporto\n"
    text = oporto(ONE_DAY) + f"\n## Wanderlog\n\n{heading}\n\n{link}"

    assert linked_already(text) == "https://wanderlog.com/view/inventado/oporto"
