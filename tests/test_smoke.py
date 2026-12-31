"""Unit tests for the smoke check's own logic.

Nothing here starts a server or opens a connection: the live check calls third-party
services and runs on the owner's machine only (`./run scripts/smoke.py`).
"""

import http.client
import json
import sys
from datetime import date
from pathlib import Path

import pytest
from mcpclient import MissingSecret, SignInRequired, expand_env, lookup, read_body

import smoke
from smoke import (
    CASES_FILE,
    Outcome,
    SmokeFailure,
    Status,
    check_case,
    check_rule,
    expand_dates,
    judge,
    summarise,
    summary,
)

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


def test_expand_dates_also_goes_back_n_days():
    assert expand_dates("{today-60|%Y-%m-%d}", date(2026, 12, 9)) == "2026-10-10"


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


def raising(failure: Exception):
    def run() -> str:
        raise failure

    return run


def test_a_case_that_runs_clean_passes_with_its_detail():
    assert judge({"tool": "search"}, lambda: "resultsCount=3") == (Status.PASS, "resultsCount=3")


def test_a_missing_secret_is_a_skip_that_names_the_variable():
    status, detail = judge({"tool": "search"}, raising(MissingSecret("not set: TAVILY_API_KEY")))

    assert status is Status.SKIP
    assert "TAVILY_API_KEY" in detail


def test_a_401_is_a_skip_only_for_a_case_that_declares_the_sign_in():
    wanted = SignInRequired("HTTP 401 from https://example.test/mcp")

    assert judge({"sign_in": "oauth"}, raising(wanted))[0] is Status.SKIP
    assert judge({"tool": "search"}, raising(wanted))[0] is Status.FAIL


def test_a_declared_sign_in_that_is_no_longer_asked_for_fails():
    status, detail = judge({"sign_in": "oauth"}, lambda: "answered")

    assert status is Status.FAIL
    assert "without one" in detail


def test_a_declared_sign_in_does_not_excuse_another_failure():
    status, _ = judge({"sign_in": "oauth"}, raising(SmokeFailure("HTTP 500 from the server")))

    assert status is Status.FAIL


def test_an_unknown_sign_in_kind_is_rejected():
    with pytest.raises(ValueError, match="password"):
        judge({"sign_in": "password"}, lambda: "answered")


def test_the_summary_counts_skips_apart_and_names_the_failures():
    outcomes = [
        Outcome("kiwi", Status.PASS, "", 1.0),
        Outcome("tavily", Status.SKIP, "", 0.0),
        Outcome("fli", Status.FAIL, "", 2.0),
    ]

    assert summary(outcomes) == "1 passed, 1 skipped, 1 failed: fli"
    assert summary(outcomes[:2]) == "1 passed, 1 skipped, 0 failed"


class CutShort:
    """A response whose chunked body ends without its closing chunk."""

    def __init__(self, partial: bytes) -> None:
        self._partial = partial

    def read(self) -> bytes:
        raise http.client.IncompleteRead(self._partial)


def test_a_body_the_server_cut_short_is_read_as_far_as_it_came():
    assert read_body(CutShort(b"")) == ""
    assert read_body(CutShort(b'data: {"id": 1}')) == 'data: {"id": 1}'


class FakeSession:
    """A stand-in for an MCP server: offers `tools`, answers each call by tool name and
    records every tool call."""

    def __init__(self, tools: list[str], answers: dict[str, object]) -> None:
        self.tools = tools
        self.answers = answers
        self.calls: list[tuple[str, dict]] = []

    def send(self, message: dict) -> None:
        pass

    def call(self, message: dict, timeout_s: float) -> dict:
        if message["method"] == "initialize":
            return {"result": {}}
        if message["method"] == "tools/list":
            return {"result": {"tools": [{"name": name} for name in self.tools]}}
        name, arguments = message["params"]["name"], message["params"]["arguments"]
        self.calls.append((name, arguments))
        return {"result": self.answers[name]}

    def close(self) -> None:
        pass


ACTOR = "someone--train-prices"
APIFY_TOOLS = [ACTOR, "get-actor-run", "get-dataset-items"]
WAIT_THEN_READ = [
    {"tool": "get-actor-run", "arguments": {"runId": "{runId}", "waitSecs": 45}},
    {
        "tool": "get-dataset-items",
        "arguments": {"datasetId": "{storages.datasets.default.id}", "limit": 1},
        "require": {"status": "SUCCEEDED"},
    },
]
ACTOR_CASE = {
    "tool": ACTOR,
    "arguments": {"routes": [{"from": "Città A", "to": "Città B"}]},
    "then": WAIT_THEN_READ,
    "expect": [{"path": "items", "min_length": 1}],
}


def run_summary(status: str) -> dict:
    return {
        "structuredContent": {
            "runId": "run-1",
            "status": status,
            "storages": {"datasets": {"default": {"id": "set-1"}}},
        }
    }


TRAINS = {"structuredContent": {"items": [{"price": 9.9, "currency": "EUR"}]}}


def test_a_run_still_going_after_the_tool_returns_is_waited_for_and_then_read():
    session = FakeSession(
        APIFY_TOOLS,
        {
            ACTOR: run_summary("RUNNING"),
            "get-actor-run": run_summary("SUCCEEDED"),
            "get-dataset-items": TRAINS,
        },
    )

    check_case(session, ACTOR_CASE)

    assert session.calls[1:] == [
        ("get-actor-run", {"runId": "run-1", "waitSecs": 45}),
        ("get-dataset-items", {"datasetId": "set-1", "limit": 1}),
    ]


def test_a_run_that_has_not_finished_after_the_wait_fails_without_reading_its_dataset():
    session = FakeSession(
        APIFY_TOOLS,
        {ACTOR: run_summary("RUNNING"), "get-actor-run": run_summary("RUNNING")},
    )

    with pytest.raises(SmokeFailure, match="`status` is 'RUNNING' before `get-dataset-items`"):
        check_case(session, ACTOR_CASE)
    assert [tool for tool, _ in session.calls] == [ACTOR, "get-actor-run"]


def test_a_run_that_saved_nothing_fails():
    session = FakeSession(
        APIFY_TOOLS,
        {
            ACTOR: run_summary("SUCCEEDED"),
            "get-actor-run": run_summary("SUCCEEDED"),
            "get-dataset-items": {"structuredContent": {"items": []}},
        },
    )

    with pytest.raises(SmokeFailure, match="`items` has fewer than 1 items"):
        check_case(session, ACTOR_CASE)


def test_a_case_without_follow_up_calls_makes_one_call():
    case = {"tool": "search", "expect": [{"path": "flights", "min_length": 1}]}
    session = FakeSession(["search"], {"search": {"content": [{"text": FLIGHTS}]}})

    check_case(session, case)

    assert [tool for tool, _ in session.calls] == ["search"]


def test_a_follow_up_tool_the_server_does_not_offer_fails_before_any_call():
    session = FakeSession([ACTOR, "get-actor-run"], {})

    with pytest.raises(SmokeFailure, match="tool `get-dataset-items` not offered"):
        check_case(session, ACTOR_CASE)
    assert session.calls == []


def test_a_json_rule_reads_data_that_follows_a_sentence():
    case = {"tool": "search", "expect": [{"path": "flights.0.price", "equals": 664.0}]}
    answer = {"content": [{"text": f"Found 1 flight:\n\n{FLIGHTS}"}]}
    session = FakeSession(["search"], {"search": answer})

    check_case(session, case)


def test_the_apify_trains_case_waits_for_its_run_before_reading_the_trains():
    case = json.loads(CASES_FILE.read_text())["apify-trains"]

    assert [step["tool"] for step in case["then"]] == ["get-actor-run", "get-dataset-items"]
    assert case["then"][0]["arguments"]["runId"] == "{runId}"
    assert case["then"][-1]["require"] == {"status": "SUCCEEDED"}


KOMBO_TRIPS = {"trips": [{"price": 19.9, "currency": "EUR", "departs": "2027-01-09T08:05:00"}]}
TRANSIT_PLAN = {"journeys": [{"departs": "2027-01-09 09:02"}], "operators_seen": ["Azienda"]}


def check_real_case(server: str, document: dict) -> None:
    for rule in json.loads(CASES_FILE.read_text())[server]["expect"]:
        check_rule(rule, json.dumps(document))


def test_the_kombo_and_transitous_cases_accept_an_answer_with_their_main_fields():
    check_real_case("kombo", KOMBO_TRIPS)
    check_real_case("transitous", TRANSIT_PLAN)


@pytest.mark.parametrize(
    ("server", "good", "listed", "field"),
    [
        ("kombo", KOMBO_TRIPS, "trips", "currency"),
        ("kombo", KOMBO_TRIPS, "trips", "departs"),
        ("transitous", TRANSIT_PLAN, "journeys", "departs"),
    ],
)
def test_the_kombo_and_transitous_cases_reject_a_blank_main_field(server, good, listed, field):
    blank = {**good, listed: [{**good[listed][0], field: None}]}

    with pytest.raises(SmokeFailure, match=f"`{listed}.0.{field}`"):
        check_real_case(server, blank)


GOOD_CASE = {"tool": "search", "expect": [{"path": "flights", "min_length": 1}]}


def run_smoke(
    case: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, session: FakeSession
) -> tuple[int, list[dict]]:
    """smoke.main() over one made-up server. Returns its status and the servers it started."""
    config = tmp_path / ".mcp.json"
    config.write_text(json.dumps({"mcpServers": {"toy": {"command": "never-run"}}}))
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps({"toy": case}))
    opened: list[dict] = []
    monkeypatch.setattr(smoke, "MCP_CONFIG", config)
    monkeypatch.setattr(smoke, "CASES_FILE", cases)
    monkeypatch.setattr(smoke, "open_session", lambda server: opened.append(server) or session)
    monkeypatch.setattr(sys, "argv", ["smoke.py"])
    return smoke.main(), opened


@pytest.mark.parametrize(
    "case",
    [GOOD_CASE, {"tool": "search", "expect": [{"path": "flights"}]}],
    ids=["a rule with a comparison", "a rule that only asks for the field"],
)
def test_a_case_without_a_typo_is_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: dict
) -> None:
    session = FakeSession(["search"], {"search": {"structuredContent": json.loads(FLIGHTS)}})

    status, opened = run_smoke(case, tmp_path, monkeypatch, session)

    assert status == 0
    assert len(opened) == 1


@pytest.mark.parametrize(
    ("edit", "said"),
    [
        ({"expect": [{"path": "success", "equal": True}]}, "unknown key 'equal'"),
        ({"expect": [{"text_matches": "x", "equals": 1}]}, "unknown key 'equals'"),
        ({"expect": [{"equals": 1}]}, "needs `path` or `text_matches`"),
        ({"expects": []}, "unknown key 'expects'"),
        ({"then": [{"tool": "t", "requires": {}}]}, "unknown key 'requires'"),
        ({"sign_in": "oaut"}, "`sign_in`"),
    ],
)
def test_a_typo_in_a_smoke_case_stops_the_run_before_any_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    edit: dict,
    said: str,
) -> None:
    status, opened = run_smoke({**GOOD_CASE, **edit}, tmp_path, monkeypatch, FakeSession([], {}))

    assert status == 2
    assert opened == []
    assert said in capsys.readouterr().err


def test_every_published_smoke_case_loads_without_a_complaint() -> None:
    assert smoke.load_cases()
