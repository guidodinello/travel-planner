#!/usr/bin/env -S uv run --frozen python
"""A thin MCP server in front of Kombo's own one, so its offers reach the assistant.

Kombo's server (https://mcp.kombo.co/mcp) answers a search with a one-line summary and puts
the list of trips in the `_meta` part of the answer, which is meant for its own widget and
which an MCP client does not hand to the model. This server makes the same search and returns
the trips as JSON text. It adds nothing and keeps nothing: one read-only call per search, to
Kombo only, with the places, the date, the kind of transport and the time window.

    uv run --frozen python scripts/kombo_trains.py      started by .mcp.json as `kombo`
"""

import math
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Literal

from fastmcp import FastMCP
from mcpclient import McpFailure, call_tool_result, handshake, open_session, result_text

KOMBO = {"type": "http", "url": "https://mcp.kombo.co/mcp"}
KOMBO_TOOL = "search-trips"
PAYLOAD = "kombo/payload"
# Kombo returns at most this many trips for one search and does not say when it cut the list.
RESULT_CAP = 25
# Kombo writes the station's local time and marks it as UTC. The mark is dropped, not converted.
# A time with an offset is not read: whose clock it follows would be a guess.
LOCAL_TIME = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?)Z?", re.ASCII)
# More than this share of the offers unreadable: the format, not the offers, is wrong.
MOST = 0.5
NO_PRICE = "Kombo gave no price for this trip"
PRICE_FIELD_MISSING = "the price field was missing from Kombo's answer; its format may have changed"
UNREADABLE = "departure, arrival, price or currency"

Kind = Literal["train", "bus", "flight"]


def local_time(stamp: Any) -> str | None:
    """`2027-01-09T05:31:00.000Z` as Kombo writes it, without the wrong UTC mark. None for
    anything that is not a date and time of the station's clock."""
    match = LOCAL_TIME.fullmatch(stamp) if isinstance(stamp, str) else None
    if match is None:
        return None
    try:
        datetime.fromisoformat(match[1])
    except ValueError:
        return None
    return match[1].removesuffix(".000")


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _whole(value: Any, least: int) -> int | None:
    return value if type(value) is int and value >= least else None


def _names(value: Any) -> list[str] | None:
    """The operators, or None when any of them is not a name: half a list would mislead."""
    if isinstance(value, list) and value and all(_text(name) for name in value):
        return value
    return None


def _is_price(value: Any) -> bool:
    return type(value) in (int, float) and 0 < value < math.inf


@dataclass(frozen=True, slots=True)
class Trip:
    """One offer as the assistant is told it. None in a field means Kombo gave none, or
    nothing that could be read."""

    price: float | None
    currency: str | None
    departs: str
    arrives: str
    duration_min: int | None
    changes: int | None
    carriers: list[str] | None
    kind: str | None
    from_station: str | None
    to_station: str | None
    book_url: str | None
    # Only for a trip with no price: whether Kombo gave none or the field was not there.
    price_note: str | None

    def as_answer(self) -> dict[str, Any]:
        found = asdict(self)
        if self.price_note is None:
            del found["price_note"]
        return found


def read_trip(offer: Any) -> Trip | None:
    """One offer of Kombo's, or None when it must be left out: no departure or arrival, or a
    price that is not an amount in a currency. The currency is needed only with a price: a
    train Kombo does not price may come without one."""
    if not isinstance(offer, dict):
        return None
    departs = local_time(offer.get("departureTime"))
    arrives = local_time(offer.get("arrivalTime"))
    if departs is None or arrives is None:
        return None
    price = offer.get("priceAmount")
    currency = _text(offer.get("currency"))
    note = None
    if "priceAmount" not in offer:
        note = PRICE_FIELD_MISSING
    elif price is None:
        note = NO_PRICE
    elif not _is_price(price) or currency is None:
        return None
    return Trip(
        price=price,
        currency=currency,
        departs=departs,
        arrives=arrives,
        duration_min=_whole(offer.get("durationMinutes"), least=1),
        changes=_whole(offer.get("changes"), least=0),
        carriers=_names(offer.get("companies")),
        kind=_text(offer.get("transportType")),
        from_station=_text(offer.get("departureStation")),
        to_station=_text(offer.get("arrivalStation")),
        book_url=_text(offer.get("bookUrl")),
        price_note=note,
    )


def trips_of(result: dict[str, Any]) -> dict[str, Any]:
    """The trips of one Kombo answer, earliest departure first.

    An answer without the trip list is an error, never an empty list: "no list" must not read
    as "no trains". When Kombo said why (a place it could not find), the error quotes it; an
    answer with no words, or one that announces trips it does not carry, is a format change.
    So is one where no offer has a price field, or most cannot be read (`read_trip`); fewer of
    those are left out and counted.
    With no trips, Kombo's words are kept: they name the places it read the city names as.
    """
    said = " ".join(result_text(result).split())
    payload = (result.get("_meta") or {}).get(PAYLOAD)
    announced = (result.get("structuredContent") or {}).get("count")
    if payload is None and said and not (isinstance(announced, int) and announced > 0):
        raise McpFailure(f'Kombo gave no trip list and said: "{said}"')
    if not isinstance(payload, dict) or not isinstance(payload.get("offers"), list):
        raise McpFailure("Kombo's answer has no trip list; its format may have changed")
    offers = payload["offers"]
    if not offers and isinstance(announced, int) and announced > 0:
        raise McpFailure(
            f"Kombo announced {announced} trips and sent an empty list; its format may have changed"
        )
    if offers and not any(isinstance(offer, dict) and "priceAmount" in offer for offer in offers):
        raise McpFailure("None of Kombo's offers has a price field; its format may have changed")
    read = [trip for offer in offers if (trip := read_trip(offer))]
    left_out = len(offers) - len(read)
    if left_out > MOST * len(offers):
        raise McpFailure(
            f"{left_out} of Kombo's {len(offers)} offers have no {UNREADABLE} that can be "
            "read; its format may have changed"
        )
    trips = [trip.as_answer() for trip in sorted(read, key=lambda trip: trip.departs)]
    found = {
        "origin": payload.get("departure"),
        "destination": payload.get("arrival"),
        "date": payload.get("date"),
        "count": len(trips),
        "capped": len(offers) >= RESULT_CAP,
        "times": "local time at the station",
        "passengers": "one adult, one way",
        "results_url": payload.get("resultsUrl"),
        "trips": trips,
    }
    if left_out:
        found["left_out"] = (
            f"{left_out} of {len(offers)} trips left out: no {UNREADABLE} could be read"
        )
    if not trips and said:
        found["kombo_said"] = said
    return found


def kombo_arguments(
    origin: str,
    destination: str,
    date: str,
    kind: Kind,
    depart_after: str | None,
    depart_before: str | None,
) -> dict[str, str]:
    arguments = {
        "origin": origin,
        "destination": destination,
        "date": date,
        "transportType": kind,
        "departAfter": depart_after,
        "departBefore": depart_before,
    }
    return {name: value for name, value in arguments.items() if value is not None}


server = FastMCP("kombo")


@server.tool(annotations={"readOnlyHint": True})
def search_trips(
    origin: str,
    destination: str,
    date: str,
    kind: Kind = "train",
    depart_after: str | None = None,
    depart_before: str | None = None,
) -> dict[str, Any]:
    """Trains (or buses, or flights) between two cities on a date, with times and prices.

    Kombo's inventory: one adult, one way, prices in EUR. `origin` and `destination` are city
    names ("Rome"), `date` is YYYY-MM-DD, `depart_after` and `depart_before` are local times
    as HH:MM. At most 25 trips come back; when `capped` is true there are more, and a narrower
    time window shows them. Times are local to the station. `origin` and `destination` in the
    answer are the places Kombo read the names as: check they are the ones asked.
    `left_out` counts trips dropped because their departure, arrival, price or currency could
    not be read, a time with a UTC offset included. `price_note` marks a train with no price
    and says whether Kombo gave none or the price field was missing from its answer. A `null`
    anywhere else means Kombo gave none, or nothing that could be read.
    """
    session = open_session(KOMBO)
    try:
        handshake(session)
        result = call_tool_result(
            session,
            KOMBO_TOOL,
            kombo_arguments(origin, destination, date, kind, depart_after, depart_before),
        )
        return trips_of(result)
    except McpFailure as failure:
        raise RuntimeError(f"Kombo: {failure}") from failure
    finally:
        session.close()


if __name__ == "__main__":
    server.run()
