#!/usr/bin/env -S uv run --frozen python
"""A thin MCP server in front of Kombo's own one, so its offers reach the assistant.

Kombo's server (https://mcp.kombo.co/mcp) answers a search with a one-line summary and puts
the list of trips in the `_meta` part of the answer, which is meant for its own widget and
which an MCP client does not hand to the model. This server makes the same search and returns
the trips as JSON text. It adds nothing and keeps nothing: one read-only call per search, to
Kombo only, with the places, the date, the kind of transport and the time window.

    uv run --frozen python scripts/kombo_trains.py      started by .mcp.json as `kombo`
"""

from typing import Any, Literal

from fastmcp import FastMCP
from mcpclient import McpFailure, call_tool_result, handshake, open_session, result_text

KOMBO = {"type": "http", "url": "https://mcp.kombo.co/mcp"}
KOMBO_TOOL = "search-trips"
PAYLOAD = "kombo/payload"
# Kombo returns at most this many trips for one search and does not say when it cut the list.
RESULT_CAP = 25
# Kombo writes the station's local time and marks it as UTC. The mark is dropped, not converted.
FALSE_UTC_MARKS = (".000Z", "Z")
# More than this share of the offers unreadable: the format, not the offers, is wrong.
MOST = 0.5
NO_PRICE = "Kombo gave no price for this trip"

Kind = Literal["train", "bus", "flight"]


def local_time(stamp: Any) -> Any:
    """`2027-01-09T05:31:00.000Z` as Kombo writes it, without the wrong UTC mark."""
    if not isinstance(stamp, str):
        return stamp
    for mark in FALSE_UTC_MARKS:
        if stamp.endswith(mark):
            return stamp.removesuffix(mark)
    return stamp


def readable(offer: Any) -> bool:
    """Whether an offer has what a trip cannot be shown without. The currency is needed only
    with a price: a train Kombo does not price may come without one."""
    if not isinstance(offer, dict):
        return False
    needed = ["departureTime", "arrivalTime"]
    if offer.get("priceAmount") is not None:
        needed.append("currency")
    return all(offer.get(key) for key in needed)


def trip(offer: dict[str, Any]) -> dict[str, Any]:
    found = {
        "price": offer.get("priceAmount"),
        "currency": offer.get("currency"),
        "departs": local_time(offer.get("departureTime")),
        "arrives": local_time(offer.get("arrivalTime")),
        "duration_min": offer.get("durationMinutes"),
        "changes": offer.get("changes"),
        "carriers": offer.get("companies"),
        "kind": offer.get("transportType"),
        "from_station": offer.get("departureStation"),
        "to_station": offer.get("arrivalStation"),
        "book_url": offer.get("bookUrl"),
    }
    if found["price"] is None:
        found["price_note"] = NO_PRICE
    return found


def trips_of(result: dict[str, Any]) -> dict[str, Any]:
    """The trips of one Kombo answer, earliest departure first.

    An answer without the trip list is an error, never an empty list: "no list" must not read
    as "no trains". When Kombo said why (a place it could not find), the error quotes it; an
    answer with no words, or one that announces trips it does not carry, is a format change.
    So is one where no offer has a price field, or most lack a main field; fewer of those are
    left out and counted.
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
    usable = [offer for offer in offers if readable(offer)]
    left_out = len(offers) - len(usable)
    if left_out > MOST * len(offers):
        raise McpFailure(
            f"{left_out} of Kombo's {len(offers)} offers have no departure, arrival or "
            "currency; its format may have changed"
        )
    trips = sorted((trip(offer) for offer in usable), key=lambda found: str(found["departs"]))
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
            f"{left_out} of {len(offers)} trips left out: no departure, arrival or currency "
            "could be read"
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
    `left_out` counts trips that could not be read; `price_note` marks a train with no price.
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
