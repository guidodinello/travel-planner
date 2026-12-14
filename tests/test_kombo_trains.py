"""What the Kombo wrapper makes of Kombo's answer. No test calls Kombo."""

import pytest
from kombo_trains import kombo_arguments, local_time, trips_of
from mcpclient import McpFailure


def offer(departs: str, price: float, **more: object) -> dict[str, object]:
    return {
        "priceAmount": price,
        "currency": "EUR",
        "departureTime": departs,
        "arrivalTime": "2027-01-09T09:18:00.000Z",
        "durationMinutes": 73,
        "changes": 0,
        "companies": ["Frecciarossa"],
        "transportType": "train",
        "departureStation": "Roma Termini",
        "arrivalStation": "Napoli Centrale",
        "bookUrl": "https://kombo.co/book/1?partner=3174",
        "logos": [{"svg": "<svg/>"}],
        **more,
    }


def answer(offers: list[dict[str, object]]) -> dict[str, object]:
    return {
        "content": [{"type": "text", "text": "Found trips. Do not repeat them as a list."}],
        "structuredContent": {"count": len(offers)},
        "_meta": {
            "kombo/payload": {
                "departure": "Rome",
                "arrival": "Naples",
                "date": "2027-01-09",
                "resultsUrl": "https://kombo.co/results",
                "logoSvgs": {"frecciarossa": "<svg/>"},
                "offers": offers,
            }
        },
    }


def test_the_trips_hidden_in_the_answer_are_returned_with_their_prices() -> None:
    found = trips_of(answer([offer("2027-01-09T08:05:00.000Z", 19.9)]))

    assert found["count"] == 1
    assert found["trips"][0] == {
        "price": 19.9,
        "currency": "EUR",
        "departs": "2027-01-09T08:05:00",
        "arrives": "2027-01-09T09:18:00",
        "duration_min": 73,
        "changes": 0,
        "carriers": ["Frecciarossa"],
        "kind": "train",
        "from_station": "Roma Termini",
        "to_station": "Napoli Centrale",
        "book_url": "https://kombo.co/book/1?partner=3174",
    }


def test_trips_come_earliest_departure_first() -> None:
    found = trips_of(
        answer([offer("2027-01-09T18:00:00.000Z", 15.0), offer("2027-01-09T06:30:00.000Z", 30.0)])
    )

    assert [trip["price"] for trip in found["trips"]] == [30.0, 15.0]


def test_the_widget_s_pictures_and_summary_are_left_out() -> None:
    found = trips_of(answer([offer("2027-01-09T08:05:00.000Z", 19.9)]))

    assert "svg" not in str(found)
    assert "Do not repeat" not in str(found)


def test_a_full_page_is_marked_as_cut_short() -> None:
    page = [offer(f"2027-01-09T{hour:02d}:00:00.000Z", 20.0) for hour in range(25)]
    full = trips_of(answer(page))
    partial = trips_of(answer([offer("2027-01-09T08:05:00.000Z", 19.9)]))

    assert (full["capped"], partial["capped"]) == (True, False)


def test_no_trips_is_an_empty_list_and_not_an_error() -> None:
    assert trips_of(answer([]))["trips"] == []


@pytest.mark.parametrize(
    "result",
    [
        {"content": [], "structuredContent": {"count": 3}},
        {"_meta": {"kombo/payload": {"departure": "Rome"}}},
        {"_meta": {"kombo/payload": {"offers": "none"}}},
    ],
)
def test_an_answer_that_does_not_parse_is_an_error_not_no_trains(
    result: dict[str, object],
) -> None:
    with pytest.raises(McpFailure, match="no trip list; its format may have changed"):
        trips_of(result)


def test_trips_announced_but_not_in_the_answer_are_a_format_change() -> None:
    reply = {
        "content": [
            {"type": "text", "text": "Found 25 trip(s) Rome → Naples. Do not repeat them."}
        ],
        "structuredContent": {"count": 25},
    }

    with pytest.raises(McpFailure, match="its format may have changed"):
        trips_of(reply)


def test_a_place_kombo_does_not_know_is_an_error_that_quotes_kombo() -> None:
    reply = {
        "content": [{"type": "text", "text": 'Could not find a city matching "Stellenbosch".'}]
    }

    with pytest.raises(McpFailure) as failure:
        trips_of(reply)

    assert 'Could not find a city matching "Stellenbosch".' in str(failure.value)
    assert "format may have changed" not in str(failure.value)


def test_no_trips_shows_the_places_kombo_read_and_what_it_said() -> None:
    said = (
        "No matching trips for Johannesbourg → Dubaï on 2027-02-15. See Kombo: https://kombo.co/r"
    )
    reply = answer([])
    reply["content"] = [{"type": "text", "text": said}]
    reply["_meta"]["kombo/payload"].update(departure="Johannesbourg", arrival="Dubaï")  # type: ignore[index]

    found = trips_of(reply)

    assert (found["origin"], found["destination"]) == ("Johannesbourg", "Dubaï")
    assert found["kombo_said"] == said


def test_kombo_s_words_are_left_out_when_there_are_trips() -> None:
    found = trips_of(answer([offer("2027-01-09T08:05:00.000Z", 19.9)]))

    assert "kombo_said" not in found


def test_local_times_lose_the_wrong_utc_mark_and_are_not_shifted() -> None:
    assert local_time("2027-01-09T08:05:00.000Z") == "2027-01-09T08:05:00"
    assert local_time("2027-01-09T08:05:00+01:00") == "2027-01-09T08:05:00+01:00"
    assert local_time(None) is None


def test_only_the_search_itself_is_sent_to_kombo() -> None:
    assert kombo_arguments("Rome", "Naples", "2027-01-09", "train", "08:00", None) == {
        "origin": "Rome",
        "destination": "Naples",
        "date": "2027-01-09",
        "transportType": "train",
        "departAfter": "08:00",
    }
