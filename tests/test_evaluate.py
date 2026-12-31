"""The evaluation's own logic: building arguments, reading answers, and the ranking rule.

No test calls a server. The comparison itself runs on the owner's machine only
(`./run scripts/evaluate.py <category>`)."""

import json
import sys
from datetime import date
from pathlib import Path

import evaluate
import pytest
from evaluate import (
    DOCS_DIR,
    PRIVATE_INSIDE,
    PRIVATE_MISSING,
    PRIVATE_OUTSIDE,
    RESULTS_DIR,
    Cell,
    Measurement,
    answer_document,
    cheapest_shares,
    combine,
    extract,
    fill,
    for_question,
    in_source_words,
    load,
    money,
    read_values,
    render,
    standings,
    stay_nights,
    tabulate,
)
from mcpclient import McpFailure, follow, from_answer, result_document, retry_after_seconds

TODAY = date(2027, 1, 10)
TEMPLATE = {
    "from": "{origin}",
    "to": "{destination}",
    "out": "{depart_in_days|%d/%m/%Y}",
    "back": "{return_in_days|%d/%m/%Y}",
    "adults": 1,
    "nights": "{nights}",
}
ONE_WAY = {"origin": "LIS", "destination": "MAD", "depart_in_days": 30}


def cell(lowest=None, currency="USD", failures=(), runs=3, count=None, seconds=1.0):
    count = (0 if lowest is None else 10) if count is None else count
    return Cell(runs, tuple(failures), count, lowest, currency if lowest else None, None, seconds)


def test_fill_substitutes_fields_and_dates_relative_to_today():
    filled = fill(TEMPLATE, ONE_WAY, TODAY)
    assert filled == {"from": "LIS", "to": "MAD", "out": "09/02/2027", "adults": 1}


def test_fill_leaves_out_arguments_whose_field_the_question_lacks():
    assert "back" not in fill(TEMPLATE, ONE_WAY, TODAY)
    assert fill(TEMPLATE, {**ONE_WAY, "return_in_days": 37}, TODAY)["back"] == "16/02/2027"


def test_fill_keeps_the_type_of_a_whole_token_value():
    assert fill(TEMPLATE, {**ONE_WAY, "nights": 7}, TODAY)["nights"] == 7


def test_fill_handles_text_around_a_token_and_nested_arguments():
    template = {"query": "hotels in {city}", "filters": {"guests": "{guests}"}}
    assert fill(template, {"city": "Lisbon", "guests": 2}, TODAY) == {
        "query": "hotels in Lisbon",
        "filters": {"guests": 2},
    }


SPEC = {"results": "flights", "price": "price.amount", "item_currency": "price.currency"}


def test_extract_reports_count_lowest_median_and_currency():
    document = {
        "flights": [
            {"price": {"amount": 300, "currency": "USD"}, "layovers": 1},
            {"price": {"amount": 120, "currency": "USD"}, "layovers": 2},
            {"price": {"amount": 200, "currency": "USD"}, "layovers": 0},
        ]
    }
    values = extract({**SPEC, "stops": "layovers"}, document)
    assert values == {
        "count": 3,
        "lowest": 120.0,
        "median": 200.0,
        "currency": "USD",
        "lowest_stops": 2,
    }


def test_extract_ignores_results_without_a_positive_price():
    document = {"flights": [{"price": {"amount": 0}}, {"price": {}}, {"note": "sold out"}]}
    assert extract(SPEC, document)["count"] == 0


def test_extract_reads_currency_from_the_root_and_stops_from_the_legs():
    spec = {
        "results": "items",
        "price": "price",
        "root_currency": "currency",
        "stops_from_legs": "legs",
    }
    document = {"currency": "EUR", "items": [{"price": 80, "legs": [{}, {}, {}]}]}
    values = extract(spec, document)
    assert (values["currency"], values["lowest_stops"]) == ("EUR", 2)


def test_extract_fails_when_the_result_list_is_missing():
    with pytest.raises(McpFailure, match="no list at `flights`"):
        extract(SPEC, {"error": "rate limited"})


def measurement(run, lowest=None, failure=None, count=5, seconds=1.0):
    return Measurement(
        "s",
        "q",
        run,
        seconds,
        failure,
        0 if failure else count,
        lowest,
        lowest,
        "USD" if lowest else None,
        None,
    )


def test_combine_takes_the_median_over_runs_that_answered():
    combined = combine(
        [
            measurement(1, 100.0, seconds=1.0),
            measurement(2, 140.0, seconds=9.0),
            measurement(3, 120.0, seconds=2.0),
        ]
    )
    assert (combined.lowest, combined.seconds, combined.failures) == (120.0, 2.0, ())


def test_combine_keeps_failures_and_still_uses_the_runs_that_worked():
    combined = combine([measurement(1, failure="HTTP 500"), measurement(2, 90.0)])
    assert combined.failures == ("HTTP 500",)
    assert combined.lowest == 90.0
    assert combined.usable


def test_combine_of_only_failures_is_not_usable():
    combined = combine([measurement(1, failure="timeout"), measurement(2, failure="timeout")])
    assert not combined.usable
    assert combined.lowest is None


def test_cheapest_point_goes_to_the_lowest_price():
    assert cheapest_shares({"a": cell(100.0), "b": cell(130.0)}) == {"a": 1.0}


def test_prices_within_one_percent_share_the_point():
    assert cheapest_shares({"a": cell(100.0), "b": cell(100.9), "c": cell(102.0)}) == {
        "a": 0.5,
        "b": 0.5,
    }


def test_prices_in_different_currencies_are_not_compared():
    assert cheapest_shares({"a": cell(100.0, "USD"), "b": cell(90.0, "EUR")}) == {}


def test_a_source_without_a_price_cannot_take_the_point():
    assert cheapest_shares({"a": cell(None), "b": cell(500.0)}) == {"b": 1.0}


def table_of(**columns):
    questions = [f"q{index}" for index in range(5)]
    return {q: {name: cells[i] for name, cells in columns.items()} for i, q in enumerate(questions)}


def test_standings_put_coverage_before_price():
    table = table_of(
        cheap=[cell(10.0), cell(10.0), cell(10.0), cell(10.0), cell(None)],
        complete=[cell(20.0), cell(20.0), cell(20.0), cell(20.0), cell(20.0)],
    )
    ranking = standings(table, {})
    assert [s.source for s in ranking] == ["complete", "cheap"]
    assert (ranking[1].covered, ranking[1].cheapest) == (4, 4.0)


def test_standings_put_price_before_vendor_and_latency():
    table = table_of(
        cheaper=[cell(10.0, seconds=9.0)] * 5,
        official=[cell(20.0, seconds=1.0)] * 5,
    )
    ranking = standings(table, {"official": True})
    assert [s.source for s in ranking] == ["cheaper", "official"]


def test_standings_prefer_the_vendor_run_source_on_a_price_tie():
    table = table_of(
        unofficial=[cell(10.0, seconds=1.0)] * 5, official=[cell(10.0, seconds=5.0)] * 5
    )
    ranking = standings(table, {"official": True})
    assert [s.source for s in ranking] == ["official", "unofficial"]


def test_standings_use_latency_last():
    table = table_of(slow=[cell(10.0, seconds=5.0)] * 5, fast=[cell(10.0, seconds=1.0)] * 5)
    assert [s.source for s in standings(table, {})] == ["fast", "slow"]


def test_a_source_that_fails_two_of_five_questions_is_out_whatever_its_prices():
    failed = cell(None, failures=("HTTP 500",) * 3)
    table = table_of(
        flaky=[cell(1.0), cell(1.0), cell(1.0), failed, failed],
        steady=[cell(50.0)] * 5,
    )
    ranking = standings(table, {})
    assert [(s.source, s.qualifies) for s in ranking] == [("steady", True), ("flaky", False)]


def test_a_question_that_answered_in_one_run_of_three_counts_as_answered():
    partly = cell(30.0, failures=("HTTP 429", "HTTP 429"))
    table = table_of(source=[partly] * 5)
    assert standings(table, {})[0].answered == 5


@pytest.mark.parametrize(
    ("status", "header", "expected"),
    [
        (429, "16", 17.0),
        (429, "0", 1.0),
        (429, None, None),
        (429, "Wed, 21 Oct 2026 07:28:00 GMT", None),
        (429, "3600", None),
        (429, "-5", None),
        (503, "16", None),
        (401, "1", None),
    ],
)
def test_retry_only_when_told_to_wait_a_short_time(status, header, expected):
    assert retry_after_seconds(status, header) == expected


def test_result_document_prefers_structured_content():
    result = {"structuredContent": {"flights": []}, "content": [{"type": "text", "text": "hi"}]}
    assert result_document(result) == {"flights": []}


def test_result_document_falls_back_to_json_text():
    assert result_document({"content": [{"type": "text", "text": '{"ok": true}'}]}) == {"ok": True}


def test_result_document_rejects_plain_text():
    with pytest.raises(McpFailure, match="not JSON"):
        result_document({"content": [{"type": "text", "text": "Sorry, try later"}]})


HOTELS = {
    "results": "hotels",
    "offers": "deals",
    "price": "per_night",
    "price_is_text": True,
    "item_currency": "currency",
}


def test_extract_reads_a_result_at_its_cheapest_offer_and_takes_the_currency_from_it():
    document = {
        "hotels": [
            {"deals": [{"per_night": "$120", "currency": "USD"}, {"per_night": "$95"}]},
            {"deals": [{"per_night": "$1,240.50", "currency": "USD"}]},
            {"deals": []},
        ]
    }

    values = extract(HOTELS, document)

    assert (values["count"], values["lowest"], values["median"]) == (2, 95.0, 667.75)
    assert values["currency"] is None  # the cheapest offer names none, and nothing else does


def test_extract_reads_text_prices_only_for_a_source_that_declares_them():
    document = {"hotels": [{"price": "$80"}]}

    assert extract({"results": "hotels", "price": "price"}, document)["count"] == 0
    declared = {"results": "hotels", "price": "price", "price_is_text": True}
    assert extract(declared, document)["lowest"] == 80.0


def test_extract_ignores_text_without_a_number():
    spec = {"results": "hotels", "price": "price", "price_is_text": True}

    assert extract(spec, {"hotels": [{"price": "sold out"}]})["count"] == 0


def test_a_price_for_the_whole_stay_is_compared_per_night():
    spec = {"results": "hotels", "price": "total", "price_covers": "stay"}

    assert extract(spec, {"hotels": [{"total": 300}]}, nights=3)["lowest"] == 100.0


def test_a_price_per_night_is_left_as_it_is():
    spec = {"results": "hotels", "price": "rate", "price_covers": "night"}

    assert extract(spec, {"hotels": [{"rate": 90}]}, nights=3)["lowest"] == 90.0


def test_a_whole_stay_price_without_nights_is_a_failure_not_a_guess():
    spec = {"results": "hotels", "price": "total", "price_covers": "stay"}

    with pytest.raises(McpFailure, match="no nights"):
        extract(spec, {"hotels": [{"total": 300}]})


def test_an_unknown_price_covers_value_is_rejected():
    spec = {"results": "hotels", "price": "total", "price_covers": "week"}

    with pytest.raises(ValueError, match="week"):
        extract(spec, {"hotels": [{"total": 300}]}, nights=3)


def test_stay_nights_is_the_gap_between_check_in_and_check_out():
    assert stay_nights({"checkin_in_days": 60, "checkout_in_days": 63}) == 3
    assert stay_nights(ONE_WAY) is None


def test_the_flights_report_still_renders_exactly_as_published():
    """The flight wording moved from the script to the questions file: same report."""
    questions, sources, notes, intro = load("flights")
    raw = json.loads((RESULTS_DIR / "flights-2026-12-09.json").read_text())
    measurements = [Measurement(**m) for m in raw["measurements"]]
    table = tabulate(measurements, questions, list(sources))
    vendor_hosted = {name: bool(spec.get("vendor_hosted")) for name, spec in sources.items()}

    report = render(
        "flights",
        questions,
        table,
        standings(table, vendor_hosted),
        raw["runs"],
        date.fromisoformat(raw["date"]),
        intro,
    )

    assert report + f"\n## Notes\n\n{notes}\n" == (DOCS_DIR / "flights.md").read_text()


def test_a_private_price_counts_the_priced_results_and_records_no_amount():
    spec = {"results": "homes", "price": "label", "price_is_text": True, "price_private": True}
    document = {"homes": [{"label": "21,833 for 5 nights"}, {"label": "no price"}, {"label": "9"}]}

    values = extract(spec, document)

    assert values["count"] == 2
    assert (values["lowest"], values["median"], values["currency"]) == (None, None, None)


def test_a_cell_with_results_and_no_recorded_price_says_so():
    assert money(cell(count=18), show_stops=False) == "price not recorded"
    assert money(cell(count=0), show_stops=False) == "no result"


def test_homes_asks_the_lodging_questions_with_its_own_sources_and_wording():
    lodging_questions, lodging_sources, _, lodging_intro = load("lodging")
    questions, sources, _, intro = load("homes")

    assert questions == lodging_questions
    assert set(sources).isdisjoint(lodging_sources)
    assert intro != lodging_intro


def test_every_lodging_question_is_a_stay_of_at_least_one_night():
    questions, _, _, _ = load("lodging")

    assert len(questions) == 5
    assert all((stay_nights(question) or 0) >= 1 for question in questions)


MINUTES = {"values": {"minutes": {"path": "duration_s", "scale": 1 / 60, "unit": " min"}}}


def test_a_reading_inside_its_range_is_a_usable_result():
    values = read_values(MINUTES, {"duration_s": 12412}, {"minutes": [160, 240]})

    assert (values["count"], values["reading"], values["lowest"]) == (1, "207 min", None)


def test_a_reading_outside_its_range_is_kept_as_text_and_is_not_usable():
    values = read_values(MINUTES, {"duration_s": 207}, {"minutes": [160, 240]})

    assert (values["count"], values["reading"]) == (0, "3 min")


def test_every_expected_value_must_be_inside_its_range():
    spec = {
        "values": {"lat": {"path": "0.lat", "digits": 2}, "lon": {"path": "0.lon", "digits": 2}}
    }
    expect = {"lat": [41.39, 41.42], "lon": [2.16, 2.19]}

    assert read_values(spec, [{"lat": 41.4, "lon": 2.17}], expect)["count"] == 1
    assert read_values(spec, [{"lat": 41.4, "lon": 9.0}], expect)["count"] == 0
    assert read_values(spec, [{"lat": 41.4, "lon": 9.0}], expect)["reading"] == "41.40, 9.00"


def test_a_missing_or_non_numeric_reading_is_not_usable():
    assert read_values(MINUTES, {}, {"minutes": [1, 2]})["count"] == 0
    assert read_values(MINUTES, {"duration_s": "3 h"}, {"minutes": [1, 2]})["reading"] is None
    assert read_values({"values": {}}, {"duration_s": 90}, {"minutes": [1, 2]})["count"] == 0


PRIVATE_MINUTES = {**MINUTES, "reading_private": True}


def test_a_private_reading_inside_its_range_counts_and_its_value_is_not_kept():
    values = read_values(PRIVATE_MINUTES, {"duration_s": 12412}, {"minutes": [160, 240]})

    assert (values["count"], values["reading"]) == (1, PRIVATE_INSIDE)


def test_a_private_reading_outside_its_range_does_not_count_and_its_value_is_not_kept():
    values = read_values(PRIVATE_MINUTES, {"duration_s": 207}, {"minutes": [160, 240]})

    assert (values["count"], values["reading"]) == (0, PRIVATE_OUTSIDE)


def test_a_private_source_that_gave_no_reading_says_so():
    values = read_values(PRIVATE_MINUTES, {}, {"minutes": [160, 240]})

    assert (values["count"], values["reading"]) == (0, PRIVATE_MISSING)


def test_no_private_marker_holds_a_number():
    assert not any(
        character.isdigit()
        for marker in (PRIVATE_INSIDE, PRIVATE_OUTSIDE, PRIVATE_MISSING)
        for character in marker
    )


def test_google_maps_is_compared_without_storing_what_it_answered():
    """Google's terms forbid storing Maps content: the spec must say so, and no committed
    result may hold a value from it."""
    _, sources, _, _ = load("maps")
    stored = [
        measurement["reading"]
        for results in RESULTS_DIR.glob("*.json")
        for measurement in json.loads(results.read_text())["measurements"]
        if measurement["source"] == "google-maps" and measurement.get("reading")
    ]

    assert sources["google-maps"]["reading_private"] is True
    assert set(stored) <= {PRIVATE_INSIDE, PRIVATE_OUTSIDE, PRIVATE_MISSING}
    assert all(
        measurement["lowest"] is None
        for results in RESULTS_DIR.glob("*.json")
        for measurement in json.loads(results.read_text())["measurements"]
        if measurement["source"] == "google-maps"
    )


def test_a_duration_written_as_seconds_in_text_is_read_as_minutes():
    _, sources, _, _ = load("maps")
    spec = for_question(sources["google-maps"], {"kind": "transit"})

    values = read_values(
        {**spec, "reading_private": False},
        {"routes": [{"duration": "600s"}]},
        {"minutes": [5, 30]},
    )

    assert (values["count"], values["reading"]) == (1, "10 min")


def test_a_departure_time_is_sent_only_for_a_question_that_sets_one():
    questions, sources, _, _ = load("maps")
    by_id = {question["id"]: question for question in questions}

    def arguments(question_id):
        question = by_id[question_id]
        spec = for_question(sources["google-maps"], question)
        return fill(spec["arguments"], in_source_words(question, spec), TODAY)

    transit = arguments("transit-inside-a-city")
    drive = arguments("drive-between-cities")

    assert transit["travelMode"] == "TRANSIT"
    assert transit["departureTime"] == "2027-01-15T10:00:00+01:00"
    assert drive["travelMode"] == "DRIVE"
    assert "departureTime" not in drive


def test_a_cell_shows_its_reading_and_marks_one_outside_the_range():
    inside = Cell(1, (), 1, None, None, None, 1.0, "207 min")
    outside = Cell(1, (), 0, None, None, None, 1.0, "3 min")

    assert money(inside, show_stops=False) == "207 min"
    assert money(outside, show_stops=False) == "3 min (not the expected answer)"


def test_combine_keeps_the_reading_of_a_run_that_answered():
    runs = [
        Measurement("osm", "q", 1, 1.0, "fetch failed", 0, None, None, None, None),
        Measurement("osm", "q", 2, 2.0, None, 1, None, None, None, None, "207 min"),
    ]

    combined = combine(runs)

    assert (combined.reading, combined.usable, combined.failures) == (
        "207 min",
        True,
        ("fetch failed",),
    )


BY_KIND = {
    "server": "osm",
    "by_kind": {"route": {"tool": "route"}, "place": {"tool": "geocode"}},
}


def test_a_source_uses_the_tool_for_the_kind_of_question():
    assert for_question(BY_KIND, {"kind": "place"})["tool"] == "geocode"
    assert for_question(BY_KIND, {"kind": "route"})["server"] == "osm"


def test_a_kind_the_source_has_no_tool_for_is_a_failure():
    with pytest.raises(McpFailure, match="no tool for a `transit` question"):
        for_question(BY_KIND, {"kind": "transit"})


def test_a_source_with_one_tool_is_used_as_it_is():
    spec = {"server": "kiwi", "tool": "search-flight"}

    assert for_question(spec, ONE_WAY) is spec


def test_a_question_is_put_in_the_words_of_the_source():
    spec = {"translate": {"mode": {"drive": "car"}}}

    assert in_source_words({"mode": "drive", "origin": "Lisbon"}, spec) == {
        "mode": "car",
        "origin": "Lisbon",
    }
    assert in_source_words({"mode": "walk", "expect": {"minutes": [1, 2]}}, spec) == {
        "mode": "walk",
        "expect": {"minutes": [1, 2]},
    }


def test_a_price_in_cents_is_scaled_and_read_through_a_nested_offer_list():
    spec = {
        "results": "legs.0.options",
        "offers": "segments.0.accommodations",
        "price": "expectedPrice.totalPriceInCents",
        "price_scale": 0.01,
    }
    seats = [
        {"expectedPrice": {"totalPriceInCents": 6400}},
        {"expectedPrice": {"totalPriceInCents": 5900}},
    ]
    document = {"legs": [{"options": [{"segments": [{"accommodations": seats}]}]}]}

    assert extract(spec, document)["lowest"] == 59.0


def test_the_answer_itself_can_be_the_list_of_results():
    spec = {"results": ".", "price": "price", "item_currency": "currency", "stops": "transfers"}

    values = extract(spec, [{"price": 25, "currency": "EUR", "transfers": 0}, {"price": 40}])

    assert (values["lowest"], values["currency"], values["lowest_stops"]) == (25.0, "EUR", 0)


def test_a_price_without_a_stated_currency_says_so():
    assert money(Cell(3, (), 4, 59.0, None, None, 1.0), show_stops=False) == (
        "59 (currency not stated)"
    )


def test_result_document_reads_json_that_follows_a_sentence():
    result = {"content": [{"type": "text", "text": 'Found 2 option(s) [here]:\n\n[{"price": 25}]'}]}

    assert result_document(result) == [{"price": 25}]


@pytest.mark.parametrize(("category", "asked"), [("maps", 6), ("ferries", 5), ("rail-bus", 5)])
def test_every_ground_category_has_its_questions_and_a_source(category, asked):
    questions, sources, _, intro = load(category)

    assert len(questions) == asked
    assert sources
    assert intro


def test_every_maps_question_fixes_the_range_of_a_right_answer():
    questions, _, _, _ = load("maps")

    assert all(low < high for q in questions for low, high in q["expect"].values())


RATE_IN_TEXT = {"values": {"rate": {"pattern": r"rate ([\d.]+)", "digits": 4}}}


def test_a_reading_is_found_in_a_sentence_when_the_source_gives_no_data() -> None:
    values = read_values(
        RATE_IN_TEXT, None, {"rate": [0.5, 1.5]}, "100 USD = 91.91 EUR (rate 0.91912)"
    )

    assert (values["count"], values["reading"]) == (1, "0.9191")


def test_a_sentence_without_the_reading_is_not_a_result() -> None:
    assert read_values(RATE_IN_TEXT, None, {"rate": [0.5, 1.5]}, "no rate today")["count"] == 0


VISA = {
    "values": {
        "entry": {
            "path": "requirement",
            "answers": [[r"^\d+$", "visa_free"], ["visa required", "visa_required"]],
        }
    }
}


def test_a_source_s_wording_is_put_in_the_comparison_s_words() -> None:
    expect = {"entry": {"one_of": ["visa_free"]}}

    values = read_values(VISA, {"requirement": "90"}, expect)

    assert (values["count"], values["reading"]) == (1, "visa free")


def test_an_answer_other_than_the_expected_one_is_shown_and_does_not_count() -> None:
    expect = {"entry": {"one_of": ["visa_free"]}}

    values = read_values(VISA, {"requirement": "visa required"}, expect)

    assert (values["count"], values["reading"]) == (0, "visa required")


def test_wording_the_source_spec_does_not_list_is_not_an_answer() -> None:
    expect = {"entry": {"one_of": ["visa_free"]}}

    assert read_values(VISA, {"requirement": "ask the embassy"}, expect)["count"] == 0
    assert read_values(VISA, {}, expect)["reading"] is None


def test_an_answer_is_read_from_the_whole_text_when_the_spec_names_no_path() -> None:
    spec = {"values": {"entry": {"answers": [["is straightforward", "visa_free"]]}}}
    expect = {"entry": {"one_of": ["visa_free"]}}

    assert read_values(spec, {"ok": True}, expect, "Travel is straightforward.")["count"] == 1


MIXED = {
    "trips": [
        {"transport": ["bus"], "price": 5, "currency": "EUR"},
        {"transport": ["train"], "price": 19, "currency": "EUR"},
        {"transport": ["train", "bus"], "price": 12, "currency": "EUR"},
        {"transport": ["train"], "price": 24, "currency": "EUR"},
    ]
}
MIXED_SPEC = {"results": "trips", "price": "price", "item_currency": "currency"}
TRAINS_ONLY = {"path": "transport", "matches": "^train$"}


def test_a_source_asked_for_one_kind_is_read_at_that_kind_only() -> None:
    values = extract({**MIXED_SPEC, "only": TRAINS_ONLY}, MIXED)

    assert (values["count"], values["lowest"]) == (2, 19.0)


def test_a_result_made_of_several_parts_is_kept_only_when_every_part_matches() -> None:
    document = {"trips": [{"transport": ["train", "bus"], "price": 12}]}

    assert extract({**MIXED_SPEC, "only": TRAINS_ONLY}, document)["count"] == 0


def test_a_result_without_the_field_is_not_of_the_kind() -> None:
    document = {"trips": [{"price": 12}, {"transport": [], "price": 9}]}

    assert extract({**MIXED_SPEC, "only": TRAINS_ONLY}, document)["count"] == 0


def test_the_kind_can_be_a_single_value() -> None:
    document = {"offers": [{"kind": "train", "price": 30}, {"kind": "flight", "price": 20}]}
    spec = {"results": "offers", "price": "price", "only": {"path": "kind", "matches": "^train$"}}

    assert extract(spec, document)["lowest"] == 30.0


def test_a_source_without_a_kind_filter_keeps_every_result() -> None:
    assert extract(MIXED_SPEC, MIXED)["count"] == 4


def test_an_answer_is_read_from_its_text_when_the_source_says_the_data_is_there() -> None:
    result = {
        "structuredContent": {"result": '{"results": [{"price": 28.45}]}'},
        "content": [{"type": "text", "text": '{"results": [{"price": 28.45}]}'}],
    }

    assert answer_document({"answer_in": "text"}, result) == {"results": [{"price": 28.45}]}
    assert answer_document({}, result) == result["structuredContent"]


def test_an_unknown_place_for_the_answer_is_rejected() -> None:
    with pytest.raises(ValueError):
        answer_document({"answer_in": "somewhere"}, {"content": []})


@pytest.mark.parametrize("category", ["cars", "trains"])
def test_the_car_and_train_categories_have_five_questions_and_sources(category: str) -> None:
    questions, sources, _, intro = load(category)

    assert len(questions) == 5
    assert sources
    assert intro


def test_the_trains_questions_include_the_routes_where_a_bus_is_cheaper() -> None:
    questions, sources, _, _ = load("trains")

    routes = {(question["origin"], question["destination"]) for question in questions}
    assert {("Rome", "Naples"), ("Bologna", "Venice")} <= routes
    assert sources["virail"]["only"] == TRAINS_ONLY


def test_a_price_in_another_currency_than_most_sources_is_left_out_of_the_point() -> None:
    cells = {"a": cell(22.0, "USD"), "b": cell(17.0, "EUR"), "c": cell(28.0, "EUR")}

    assert cheapest_shares(cells) == {"b": 1.0}


def test_no_currency_in_the_majority_means_nobody_gets_the_point() -> None:
    cells = {
        "a": cell(22.0, "USD"),
        "b": cell(20.0, "USD"),
        "c": cell(17.0, "EUR"),
        "d": cell(28.0, "EUR"),
    }

    assert cheapest_shares(cells) == {}


RUN_SUMMARY = {
    "structuredContent": {
        "runId": "run-1",
        "status": "SUCCEEDED",
        "storages": {"datasets": {"default": {"id": "set-1", "itemCount": 2}}},
    }
}
READ_THE_DATASET = {
    "tool": "get-dataset-items",
    "arguments": {"datasetId": "{storages.datasets.default.id}", "limit": 1000},
    "require": {"status": "SUCCEEDED"},
}


def answering(*answers):
    """A stand-in for the server: records each call and gives the next prepared answer."""
    calls = []
    remaining = list(answers)

    def call(tool, arguments):
        calls.append((tool, arguments))
        return remaining.pop(0)

    return call, calls


def test_a_follow_up_call_is_built_from_the_answer_before_it() -> None:
    trains = {"structuredContent": {"items": [{"pricePerAdult": 12.9, "currency": "EUR"}]}}
    call, calls = answering(trains)

    last = follow([READ_THE_DATASET], RUN_SUMMARY, call)

    assert calls == [("get-dataset-items", {"datasetId": "set-1", "limit": 1000})]
    assert extract({"results": "items", "price": "pricePerAdult"}, result_document(last))[
        "lowest"
    ] == pytest.approx(12.9)


def test_each_follow_up_call_reads_the_answer_of_the_one_before() -> None:
    wait = {"tool": "get-actor-run", "arguments": {"runId": "{runId}", "waitSecs": 45}}
    still_running = {"structuredContent": {"runId": "run-1", "status": "RUNNING"}}
    call, calls = answering(RUN_SUMMARY, {"structuredContent": {"items": []}})

    follow([wait, READ_THE_DATASET], still_running, call)

    assert [tool for tool, _ in calls] == ["get-actor-run", "get-dataset-items"]
    assert calls[0][1] == {"runId": "run-1", "waitSecs": 45}


def test_a_job_that_has_not_finished_is_a_failure_not_a_part_of_its_results() -> None:
    running = {"structuredContent": {**RUN_SUMMARY["structuredContent"], "status": "RUNNING"}}
    call, calls = answering()

    with pytest.raises(McpFailure, match="`status` is 'RUNNING' before `get-dataset-items`"):
        follow([READ_THE_DATASET], running, call)
    assert calls == []


def test_an_answer_that_does_not_say_where_the_results_are_is_a_failure() -> None:
    with pytest.raises(McpFailure, match="storages.datasets.default.id"):
        from_answer(READ_THE_DATASET["arguments"], {"status": "SUCCEEDED"})


def test_a_source_without_follow_up_calls_is_read_at_its_first_answer() -> None:
    call, calls = answering()

    assert follow([], RUN_SUMMARY, call) is RUN_SUMMARY
    assert calls == []


def test_a_value_from_the_answer_keeps_its_type_or_is_put_inside_text() -> None:
    answer = {"count": 2, "run": {"id": "run-1"}}

    assert from_answer({"n": "{count}", "name": "run {run.id}", "fixed": 7}, answer) == {
        "n": 2,
        "name": "run run-1",
        "fixed": 7,
    }


def test_the_apify_source_waits_for_its_run_and_then_reads_the_whole_dataset() -> None:
    _, sources, _, _ = load("trains")
    for kind in sources["apify-trains"]["by_kind"]:
        steps = for_question(sources["apify-trains"], {"kind": kind})["then"]
        assert [step["tool"] for step in steps] == ["get-actor-run", "get-dataset-items"]
        assert steps[-1]["require"] == {"status": "SUCCEEDED"}
    assert sources["apify-trains"]["max_runs"] == 1


# --- A typo in a declaration stops the run before any call or write ---

ANSWER = {"structuredContent": {"flights": [{"price": 5}], "minutes": 4}}
PUBLISHED = "the published table\n"


class ToolServer:
    """Stands in for a started MCP server with one tool, `search`."""

    def call(self, message: dict, timeout_s: float) -> dict:
        results = {"tools/list": {"tools": [{"name": "search"}]}, "tools/call": ANSWER}
        return {"id": message["id"], "result": results.get(message["method"], {})}

    def send(self, message: dict) -> None:
        return None

    def close(self) -> None:
        return None


class Toy:
    """A made-up category, `toy`, with a source read by price and one read by value."""

    def __init__(self, root: Path) -> None:
        self.root = root
        common = {"server": "toy-server", "tool": "search", "arguments": {"from": "{origin}"}}
        self.sources = {
            "priced": {**common, "results": "flights", "price": "price"},
            "read": {**common, "values": {"minutes": {"path": "minutes"}}},
        }
        shared = {"label": "Q", "origin": "LIS", "expect": {"minutes": [1, 9]}}
        self.question = {"id": "q1", "kind": "a", **shared}
        self.questions = {
            "intro": [],
            "questions": [self.question, {"id": "q2", "kind": "b", **shared}],
        }
        self.opened: list[dict] = []

    @property
    def table(self) -> Path:
        return self.root / "docs" / "toy.md"

    def open_session(self, config: dict) -> ToolServer:
        self.opened.append(config)
        return ToolServer()

    def write(self) -> None:
        (self.root / "questions" / "toy.json").write_text(json.dumps(self.questions))
        (self.root / "sources" / "toy.json").write_text(json.dumps(self.sources))

    def run(self, *arguments: str) -> int:
        self.write()
        sys.argv = ["evaluate.py", "toy", "--runs", "1", *arguments]
        return evaluate.main()

    def assert_nothing_happened(self) -> None:
        assert self.opened == []
        assert self.table.read_text() == PUBLISHED
        assert not (self.root / "results").exists()


@pytest.fixture
def toy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Toy:
    made = Toy(tmp_path)
    for folder in ("questions", "sources", "docs"):
        (tmp_path / folder).mkdir()
    made.table.write_text(PUBLISHED)
    config = tmp_path / ".mcp.json"
    config.write_text(json.dumps({"mcpServers": {"toy-server": {"command": "never-run"}}}))
    for name, value in (
        ("ROOT", tmp_path),
        ("QUESTIONS_DIR", tmp_path / "questions"),
        ("SOURCES_DIR", tmp_path / "sources"),
        ("RESULTS_DIR", tmp_path / "results"),
        ("DOCS_DIR", tmp_path / "docs"),
        ("MCP_CONFIG", config),
        ("PAUSE_S", 0),
        ("open_session", made.open_session),
    ):
        monkeypatch.setattr(evaluate, name, value)
    monkeypatch.setattr(sys, "argv", ["evaluate.py"])
    return made


def test_a_declaration_without_a_typo_is_measured_and_written(toy: Toy) -> None:
    assert toy.run() == 0

    assert len(toy.opened) == 1
    assert "| `priced` |" in toy.table.read_text()
    assert list((toy.root / "results").iterdir())


@pytest.mark.parametrize(
    ("source", "edit", "said"),
    [
        ("priced", {"price_privat": True}, "unknown key 'price_privat'"),
        ("read", {"reading_privat": True}, "unknown key 'reading_privat'"),
        ("read", {"reading_private": None}, "`reading_private` must be true or false"),
        ("read", {"reading_private": 0}, "`reading_private` must be true or false"),
        ("priced", {"price_private": ""}, "`price_private` must be true or false"),
        ("priced", {"reading_private": True}, "set `price_private`"),
        ("read", {"price_private": True}, "set `reading_private`"),
        ("priced", {"by_kind": {"a": {"toool": "t"}}}, "by_kind a: unknown key 'toool'"),
        ("priced", {"by_kind": {"a": {"max_runs": 1}}}, "unknown key 'max_runs'"),
        ("priced", {"by_kind": {"a": {"vendor_hosted": True}}}, "unknown key 'vendor_hosted'"),
        ("priced", {"by_kind": {"a": {"by_kind": {}}}}, "unknown key 'by_kind'"),
        ("priced", {"by_kind": {"a": {"server": "nowhere"}}}, "not configured in .mcp.json"),
        ("read", {"values": {"minutes": {"paht": "minutes"}}}, "unknown key 'paht'"),
        ("priced", {"only": {"path": "x", "match": "y"}}, "unknown key 'match'"),
        ("priced", {"then": [{"tool": "t", "argumnets": {}}]}, "unknown key 'argumnets'"),
        ("priced", {"answer_in": "txt"}, "`answer_in`"),
        ("priced", {"price_covers": "week"}, "`price_covers`"),
        ("priced", {"max_runs": 0}, "`max_runs`"),
        ("read", {"arguments": {"reading_private": True}}, "`arguments`: a private flag"),
        (
            "read",
            {"translate": {"origin": {"reading_private": True}}},
            "`translate`: a private flag",
        ),
        ("read", {"values": {"minutes": {"reading_private": True}}}, "`values`: a private flag"),
        (
            "priced",
            {"then": [{"tool": "t", "arguments": {"all": [{"price_private": True}]}}]},
            "`then`: a private flag",
        ),
        (
            "priced",
            {"by_kind": {"a": {"arguments": {"price_private": True}}}},
            "by_kind a, `arguments`: a private flag",
        ),
        ("read", {"values": {"minuts": {"path": "minutes"}}}, "`values` has 'minuts'"),
        ("read", {"by_kind": {"rout": {}}}, "`by_kind` has 'rout'"),
        ("read", {"translate": {"orign": {"LIS": "x"}}}, "`translate` has 'orign'"),
        ("read", {"by_kind": {"a": {"translate": {"orign": {}}}}}, "`translate` has 'orign'"),
        ("read", {"results": "flights"}, "read by `values`, which ignores `results`"),
        ("read", {"price_scale": 0.01}, "read by `values`, which ignores `price_scale`"),
    ],
)
def test_a_typo_in_a_source_stops_the_run_before_any_call_or_write(
    toy: Toy, capsys: pytest.CaptureFixture[str], source: str, edit: dict, said: str
) -> None:
    toy.sources[source].update(edit)

    assert toy.run() == 2

    assert said in capsys.readouterr().err
    toy.assert_nothing_happened()


@pytest.mark.parametrize(
    ("place", "edit", "said"),
    [
        ("questions", {"note": "x"}, "unknown key 'note'"),
        ("question", {"return_in_day": 3}, "unknown key 'return_in_day'"),
        ("question", {"expect": {"minutes": {"one_off": ["a"]}}}, "unknown key 'one_off'"),
        ("question", {"expect": {"minuts": [1, 9]}}, "`expect` names 'minuts'"),
    ],
)
def test_a_typo_in_the_questions_stops_the_run_before_any_call_or_write(
    toy: Toy, capsys: pytest.CaptureFixture[str], place: str, edit: dict, said: str
) -> None:
    getattr(toy, place).update(edit)

    assert toy.run() == 2

    assert said in capsys.readouterr().err
    toy.assert_nothing_happened()


def test_a_kind_read_by_price_under_the_flag_for_readings_stops_the_run(
    toy: Toy, capsys: pytest.CaptureFixture[str]
) -> None:
    toy.sources["priced"] = {
        "server": "toy-server",
        "tool": "search",
        "arguments": {},
        "reading_private": True,
        "by_kind": {
            "a": {"values": {"minutes": {"path": "minutes"}}},
            "b": {"results": "flights", "price": "price"},
        },
    }

    assert toy.run() == 2

    assert "by_kind b: declared private" in capsys.readouterr().err
    toy.assert_nothing_happened()


def test_a_typo_in_a_source_left_out_by_only_still_stops_the_run(toy: Toy) -> None:
    toy.sources["read"]["reading_privat"] = True

    assert toy.run("--only", "priced") == 2

    toy.assert_nothing_happened()


def test_an_unknown_only_name_stops_the_run_and_lists_the_sources(
    toy: Toy, capsys: pytest.CaptureFixture[str]
) -> None:
    assert toy.run("--only", "priced", "no-such-source") == 2

    assert "no source `no-such-source` in toy; it has: priced, read" in capsys.readouterr().err
    toy.assert_nothing_happened()


@pytest.mark.parametrize(
    ("arguments", "said"),
    [
        (("--only",), "--only"),
        (("--runs", "0"), "--runs must be 1 or more"),
    ],
)
def test_arguments_that_would_measure_nothing_are_refused(
    toy: Toy, capsys: pytest.CaptureFixture[str], arguments: tuple[str, ...], said: str
) -> None:
    with pytest.raises(SystemExit) as stopped:
        toy.run(*arguments)

    assert stopped.value.code == 2
    assert said in capsys.readouterr().err
    toy.assert_nothing_happened()


def test_an_unknown_category_is_refused_and_the_known_ones_are_listed(
    toy: Toy, capsys: pytest.CaptureFixture[str]
) -> None:
    toy.write()
    sys.argv = ["evaluate.py", "toyz"]

    with pytest.raises(SystemExit) as stopped:
        evaluate.main()

    assert stopped.value.code == 2
    said = capsys.readouterr().err
    assert "invalid choice: 'toyz'" in said
    assert "choose from" in said and "toy" in said.split("choose from")[1]
    toy.assert_nothing_happened()


@pytest.mark.parametrize(
    "category", sorted(path.stem for path in evaluate.SOURCES_DIR.glob("*.json"))
)
def test_every_published_category_loads_without_a_complaint(category: str) -> None:
    questions, sources, _, _ = load(category)

    assert questions and sources
