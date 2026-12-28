"""Tests for scripts/fx_rates.py: Frankfurter's answer is stubbed, so nothing goes on the network.

Every path written is in pytest's temporary folder, outside the repo.
"""

import http.client
import json
import urllib.error
from pathlib import Path

import pytest
from fx_rates import main, url

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "trip-page" / "2027-05-costa-site.md"
GOOD = json.dumps(
    [
        {"date": "2026-12-16", "base": "USD", "quote": "EUR", "rate": 0.92987},
        {"date": "2026-12-15", "base": "USD", "quote": "UYU", "rate": 41.6},
    ]
).encode()
OLD = '{"source": "Frankfurter", "base": "USD", "rates": {}}\n'


def trip_in(folder: Path) -> str:
    """A trip file there: the script asks that it exists and does not read it."""
    trip = folder / "x.md"
    trip.touch()
    return str(trip)


def answering(body: bytes, asked: list[str] | None = None):
    """A stand-in for the request: records the address and returns `body`."""

    def get(address: str) -> bytes:
        if asked is not None:
            asked.append(address)
        return body

    return get


def test_a_good_answer_is_written_with_each_currencys_own_date(tmp_path, capsys):
    out, asked = tmp_path / "x.rates.json", []

    status = main([trip_in(tmp_path), "uyu", "EUR"], answering(GOOD, asked))

    assert status == 0
    assert asked == ["https://api.frankfurter.dev/v2/rates?base=USD&quotes=EUR,UYU"]
    assert json.loads(out.read_text(encoding="utf-8")) == {
        "source": "Frankfurter",
        "base": "USD",
        "rates": {
            "EUR": {"rate": 0.92987, "date": "2026-12-16"},
            "UYU": {"rate": 41.6, "date": "2026-12-15"},
        },
    }
    assert f"wrote 2 rates against USD to {out}" in capsys.readouterr().out
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "x.md",
        "x.rates.json",
    ]  # no temporary file left


def test_the_request_carries_the_currency_codes_and_nothing_else():
    assert url(["EUR", "UYU"]) == "https://api.frankfurter.dev/v2/rates?base=USD&quotes=EUR,UYU"


def test_the_answers_own_usd_line_is_not_kept(tmp_path):
    body = json.dumps(
        json.loads(GOOD) + [{"date": "2026-12-16", "base": "USD", "quote": "USD", "rate": 1.0}]
    ).encode()

    assert main([trip_in(tmp_path), "EUR", "--out", str(tmp_path / "r.json")], answering(body)) == 0
    assert list(json.loads((tmp_path / "r.json").read_text())["rates"]) == ["EUR"]


def record(**changes: object) -> dict:
    return {"date": "2026-12-16", "base": "USD", "quote": "EUR", "rate": 0.92987} | changes


@pytest.mark.parametrize(
    ("body", "said"),
    [
        (b"<html>busy</html>", "the answer is not JSON"),
        (b"[]", "not a list of rates"),
        (b'{"rates": {}}', "not a list of rates"),
        (json.dumps([record(), "EUR"]).encode(), "record 2 is not an object"),
        (json.dumps([record(base="EUR")]).encode(), "its base is not USD"),
        (json.dumps([record(quote="euro")]).encode(), "its quote is not a currency code"),
        (json.dumps([record(rate="0.93")]).encode(), "its rate is not a number"),
        (json.dumps([record(rate=True)]).encode(), "its rate is not a number"),
        (json.dumps([record(rate=0)]).encode(), "its rate is not a positive number"),
        (json.dumps([record(rate=-1.5)]).encode(), "its rate is not a positive number"),
        (b'[{"date": "2026-12-16", "base": "USD", "quote": "EUR", "rate": NaN}]', "positive"),
        (json.dumps([record(date="16/12/2026")]).encode(), "its date is not yyyy-mm-dd"),
        (json.dumps([record(date="2026-02-30")]).encode(), "its date is not yyyy-mm-dd"),
        (json.dumps([record(), record()]).encode(), "EUR is in the answer twice"),
        (json.dumps([record()]).encode(), "no rate for UYU"),
    ],
)
def test_an_odd_answer_exits_1_and_leaves_the_file_untouched(tmp_path, capsys, body, said):
    out = tmp_path / "x.rates.json"
    out.write_text(OLD, encoding="utf-8")

    status = main([trip_in(tmp_path), "EUR", "UYU"], answering(body))

    assert status == 1
    assert said in capsys.readouterr().err
    assert out.read_text(encoding="utf-8") == OLD
    assert sorted(p.name for p in tmp_path.iterdir()) == ["x.md", "x.rates.json"]


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.URLError("HTTP 422: invalid currency: XYZ"),
        TimeoutError("timed out"),
        ConnectionResetError("reset"),
        http.client.IncompleteRead(b"[{"),
        http.client.BadStatusLine("garbled"),
    ],
)
def test_a_failed_request_exits_1_and_leaves_the_file_untouched(tmp_path, capsys, error):
    out = tmp_path / "x.rates.json"
    out.write_text(OLD, encoding="utf-8")

    def failing(address: str) -> bytes:
        raise error

    assert main([trip_in(tmp_path), "EUR"], failing) == 1
    assert "Frankfurter could not be read" in capsys.readouterr().err
    assert out.read_text(encoding="utf-8") == OLD


@pytest.mark.parametrize("code", ["USD", "EURO", "€"])
def test_a_code_that_is_not_another_currency_is_refused_before_asking(tmp_path, capsys, code):
    asked: list[str] = []

    assert main([trip_in(tmp_path), "EUR", code], answering(GOOD, asked)) == 2
    assert asked == []
    assert "not a currency code other than USD" in capsys.readouterr().err


def test_a_path_git_does_not_ignore_is_refused_before_asking(capsys):
    asked: list[str] = []

    status = main([str(FIXTURE), "EUR"], answering(GOOD, asked))

    assert status == 2
    assert asked == []
    assert "refusing to write" in capsys.readouterr().err
    assert not FIXTURE.with_name("2027-05-costa-site.rates.json").exists()


# The trip's currency as the base: Frankfurter's real answer of 2026-12-16 for base=EUR.
EUR_BASED = json.dumps(
    [
        {"date": "2026-12-16", "base": "EUR", "quote": "USD", "rate": 1.0746},
        {"date": "2026-12-16", "base": "EUR", "quote": "UYU", "rate": 44.74},
    ]
).encode()


def test_rates_against_the_trips_currency_are_asked_for_and_written(tmp_path, capsys):
    out, asked = tmp_path / "x.rates.json", []

    status = main([trip_in(tmp_path), "--base", "eur", "USD", "UYU"], answering(EUR_BASED, asked))

    assert status == 0
    assert asked == ["https://api.frankfurter.dev/v2/rates?base=EUR&quotes=USD,UYU"]
    assert json.loads(out.read_text(encoding="utf-8")) == {
        "source": "Frankfurter",
        "base": "EUR",
        "rates": {
            "USD": {"rate": 1.0746, "date": "2026-12-16"},
            "UYU": {"rate": 44.74, "date": "2026-12-16"},
        },
    }
    assert f"wrote 2 rates against EUR to {out}" in capsys.readouterr().out


def test_an_answer_against_another_base_than_asked_is_odd(tmp_path, capsys):
    out = tmp_path / "x.rates.json"
    out.write_text(OLD, encoding="utf-8")

    assert main([trip_in(tmp_path), "--base", "EUR", "UYU"], answering(GOOD)) == 1
    assert "its base is not EUR" in capsys.readouterr().err
    assert out.read_text(encoding="utf-8") == OLD


@pytest.mark.parametrize(
    ("argv", "said"),
    [
        (["--base", "EUR", "EUR", "UYU"], "not a currency code other than EUR: EUR"),
        (["--base", "EURO", "UYU"], "the base is not a currency code: EURO"),
    ],
)
def test_a_bad_base_or_the_base_as_a_quote_is_refused_before_asking(tmp_path, capsys, argv, said):
    asked: list[str] = []

    assert main([trip_in(tmp_path), *argv], answering(EUR_BASED, asked)) == 2
    assert asked == []
    assert said in capsys.readouterr().err


def test_a_mistyped_trip_path_is_refused_before_asking(tmp_path, capsys):
    asked: list[str] = []

    assert main([str(tmp_path / "typo.md"), "EUR"], answering(GOOD, asked)) == 2
    assert asked == []
    assert "no such trip file" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []
