"""The evaluation's own logic: building arguments, reading answers, and the ranking rule.

No test calls a server. The comparison itself runs on the owner's machine only
(`./run scripts/evaluate.py <category>`)."""

from datetime import date

import pytest
from evaluate import Cell, Measurement, cheapest_shares, combine, extract, fill, standings
from mcpclient import McpFailure, result_document, retry_after_seconds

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
