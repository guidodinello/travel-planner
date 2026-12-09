"""Unit tests for the smoke check's own logic.

Nothing here starts a server or opens a connection: the live check calls third-party
services and runs on the owner's machine only (`./run scripts/smoke.py`).
"""

import json
from datetime import date

import pytest
from mcpclient import expand_env, lookup

from smoke import SmokeFailure, check_rule, expand_dates, summarise

FLIGHTS = json.dumps({"success": True, "flights": [{"price": 664.0, "currency": "USD"}]})


def test_expand_env_replaces_a_set_variable_inside_nested_config():
    config = {"args": ["${ROOT}/server.js"], "env": {"KEY": "${TOKEN}"}}
    missing: set[str] = set()

    expanded = expand_env(config, {"ROOT": "/srv", "TOKEN": "abc"}, missing)

    assert expanded == {"args": ["/srv/server.js"], "env": {"KEY": "abc"}}
    assert missing == set()


def test_expand_env_uses_the_default_when_the_variable_is_unset():
    missing: set[str] = set()

    assert expand_env("${ROOT:-.}/server.js", {}, missing) == "./server.js"
    assert missing == set()


def test_expand_env_prefers_the_variable_over_its_default():
    assert expand_env("${ROOT:-.}", {"ROOT": "/srv"}, set()) == "/srv"


def test_expand_env_reports_an_unset_variable_without_default_and_leaves_the_text():
    missing: set[str] = set()

    expanded = expand_env({"env": {"KEY": "${TOKEN}"}}, {}, missing)

    assert expanded == {"env": {"KEY": "${TOKEN}"}}
    assert missing == {"TOKEN"}


def test_expand_dates_formats_a_date_n_days_ahead_in_the_requested_format():
    arguments = {"departureDate": "{today+90|%d/%m/%Y}", "departure_date": "{today+1|%Y-%m-%d}"}

    expanded = expand_dates(arguments, date(2026, 12, 9))

    assert expanded == {"departureDate": "09/03/2027", "departure_date": "2026-12-10"}


def test_expand_dates_leaves_other_values_untouched():
    arguments = {"adults": 1, "flyFrom": "Montevideo", "tags": ["{not a token}"]}

    assert expand_dates(arguments, date(2026, 12, 9)) == arguments


def test_lookup_follows_keys_and_list_indexes():
    assert lookup(json.loads(FLIGHTS), "flights.0.price") == 664.0


@pytest.mark.parametrize(
    "path", ["flights.3.price", "flights.0.fare", "success.value", "flights.first"]
)
def test_lookup_fails_with_the_path_when_a_step_is_missing(path):
    with pytest.raises(SmokeFailure, match=f"`{path}` is missing"):
        lookup(json.loads(FLIGHTS), path)


@pytest.mark.parametrize(
    "rule",
    [
        {"path": "success", "equals": True},
        {"path": "flights.0.price", "greater_than": 0},
        {"path": "flights", "min_length": 1},
        {"text_matches": r'"currency": "USD"'},
    ],
)
def test_check_rule_accepts_output_that_satisfies_the_rule(rule):
    check_rule(rule, FLIGHTS)


@pytest.mark.parametrize(
    ("rule", "reason"),
    [
        ({"path": "success", "equals": False}, "`success` is True, expected False"),
        ({"path": "flights.0.price", "greater_than": 664.0}, "expected more than 664.0"),
        ({"path": "flights.0.currency", "greater_than": 0}, "expected more than 0"),
        ({"path": "flights", "min_length": 2}, "fewer than 2 items"),
        ({"path": "flights.0.price", "min_length": 1}, "fewer than 1 items"),
        ({"text_matches": "URL: https?://"}, "does not match"),
    ],
)
def test_check_rule_rejects_output_that_breaks_the_rule(rule, reason):
    with pytest.raises(SmokeFailure, match=reason):
        check_rule(rule, FLIGHTS)


def test_check_rule_rejects_text_output_when_the_rule_needs_a_json_field():
    with pytest.raises(SmokeFailure, match="output is not JSON"):
        check_rule({"path": "success", "equals": True}, "Detailed Results: ...")


def test_summarise_shows_the_fields_the_case_asks_for():
    case = {"show": ["flights.0.price", "flights.0.currency"]}

    assert summarise(case, FLIGHTS) == "flights.0.price=664.0, flights.0.currency=USD"


def test_summarise_falls_back_to_the_output_size_when_nothing_can_be_shown():
    assert summarise({"show": ["missing.field"]}, FLIGHTS) == f"{len(FLIGHTS)} characters returned"
    assert summarise({}, "plain text") == "10 characters returned"
