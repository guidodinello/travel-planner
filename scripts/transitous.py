#!/usr/bin/env -S uv run --frozen python
"""Public transport journeys (metro, buses, trams, regional trains) from Transitous.

Transitous (https://transitous.org) is a community-run MOTIS 2 server over public GTFS
timetables. Its usage policy (https://transitous.org/api/) allows open-source, non-commercial,
low-volume use and asks every request for a User-Agent naming the app, its version and a
contact; the contact is read from TRANSITOUS_CONTACT and no request is sent without it.

One host and no other: https://api.transitous.org. Two read-only tools, no retries, no paging:
`find_place` (one geocode request) and `plan_journey` (one plan request). No prices: Transitous
has none. A timetable covers only what each operator published, and operators publish for
different stretches of time: an answer with no journey, or without an operator, never means
there is no service.

    uv run --frozen python scripts/transitous.py      started by .mcp.json as `transitous`
"""

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date as Date
from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastmcp import FastMCP

API = "https://api.transitous.org/api"
APP = "travel-planner-transit"
VERSION = "0.1.0"
CONTACT_VARIABLE = "TRANSITOUS_CONTACT"
REQUEST_TIMEOUT_S = 30.0
MAX_PLACES = 10

ATTRIBUTION = {
    "timetables": "Transitous, from public sources listed at https://transitous.org/sources/",
    "map": "© OpenStreetMap contributors, https://www.openstreetmap.org/copyright",
}
NO_PRICES = "Transitous has no prices. For train fares use `kombo`."
COVERAGE = (
    "Transitous has only the timetables operators publish as open data, and each one covers "
    "its own stretch of dates. Far ahead, some operators' timetables have ended and their "
    "lines drop out of the answer. A missing line or operator does not mean it does not run: "
    "check the operator's own site."
)
NO_JOURNEY = (
    "No public transport journey came back. The operator may not be in Transitous' data, or "
    "its timetable may not reach this date. This does not mean there is no service."
)
LOOPED = (
    "This line's published timetable ended before this date; Transitous repeated its "
    "weekdays to fill it in. Check the operator's timetable."
)
WINDOW = re.compile(r"outside of loaded timetable window \[(?P<start>[^,\]]+), (?P<end>[^\[\]]+)\[")
COORDINATES = re.compile(r"-?\d{1,2}(?:\.\d+)?,-?\d{1,3}(?:\.\d+)?")
CLOCK = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
LOCATION_TYPES = ("STOP", "PLACE", "ADDRESS")


class SourceError(Exception):
    """Transitous failed or could not be asked: never to be read as "no journey"."""


@dataclass(frozen=True, slots=True)
class Reply:
    status: int
    body: bytes


def user_agent(contact: str | None) -> str:
    """The policy's User-Agent: app, version, contact. No contact means no request (fail closed)."""
    contact = (contact or "").strip()
    if not contact:
        raise SourceError(
            f"{CONTACT_VARIABLE} is not set: Transitous' usage policy requires a contact in "
            "the User-Agent, so no request was sent"
        )
    return f"{APP}/{VERSION} (+{contact})"


def http_fetch(url: str, agent: str) -> Reply:
    request = urllib.request.Request(
        url, headers={"User-Agent": agent, "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_S) as response:
            return Reply(response.status, response.read())
    except urllib.error.HTTPError as error:
        return Reply(error.code, error.read() or b"")
    except TimeoutError as error:
        raise SourceError(f"Transitous did not answer within {REQUEST_TIMEOUT_S:.0f} s") from error
    except urllib.error.URLError as error:
        raise SourceError(f"Transitous could not be reached: {error.reason}") from error


Fetch = Callable[[str, str], Reply]


def ask(path: str, params: dict[str, str], fetch: Fetch, contact: str | None) -> Any:
    """One GET to Transitous. Returns the parsed JSON or raises SourceError quoting it."""
    agent = user_agent(contact)
    reply = fetch(f"{API}/{path}?{urllib.parse.urlencode(params)}", agent)
    try:
        parsed = json.loads(reply.body)
    except ValueError:
        parsed = None
    if reply.status != 200:
        said = parsed.get("error") if isinstance(parsed, dict) else None
        raise SourceError(explain(reply.status, said))
    if parsed is None:
        raise SourceError("Transitous answered with something that is not JSON")
    return parsed


def explain(status: int, said: Any) -> str:
    if not said:
        return f"Transitous answered HTTP {status} with no explanation"
    said = str(said)
    window = WINDOW.search(said)
    if window:
        return (
            f'Transitous said: "{said}". The date is outside the timetables it has loaded, '
            f"from {window['start']} to {window['end']} (UTC, end not included)."
        )
    if "unknown feed id" in said or "unknown stop" in said:
        return (
            f'Transitous said: "{said}". Pass a place exactly as `find_place` returned it: '
            "its `place` value, a stop id or latitude,longitude."
        )
    return f'Transitous answered HTTP {status} and said: "{said}"'


# --- find_place ---------------------------------------------------------------------------


def match(found: dict[str, Any]) -> dict[str, Any]:
    """One geocode match, with where it is spelled out: the same name can be in two countries."""
    areas = [area.get("name") for area in found.get("areas") or [] if area.get("name")]
    is_stop = found.get("type") == "STOP"
    return {
        "name": found.get("name"),
        "kind": found.get("type"),
        "place": found.get("id") if is_stop else f"{found.get('lat')},{found.get('lon')}",
        "country": found.get("country"),
        "areas": areas,
        "timezone": found.get("tz"),
        "modes": found.get("modes"),
        "lat": found.get("lat"),
        "lon": found.get("lon"),
    }


def places_of(answer: Any) -> list[dict[str, Any]]:
    if not isinstance(answer, list):
        raise SourceError("Transitous' geocode answer is not a list; its format may have changed")
    return [match(found) for found in answer if isinstance(found, dict)]


def find_places(
    text: str,
    kind: str | None,
    near: str | None,
    limit: int,
    fetch: Fetch,
    contact: str | None,
) -> dict[str, Any]:
    params = {"text": text, "numResults": str(max(1, min(limit, MAX_PLACES)))}
    if kind:
        if kind not in LOCATION_TYPES:
            raise SourceError(f"kind must be one of {', '.join(LOCATION_TYPES)}")
        params["type"] = kind
    if near:
        if not COORDINATES.fullmatch(near):
            raise SourceError("near must be latitude,longitude in degrees")
        params["place"] = near
    places = places_of(ask("v1/geocode", params, fetch, contact))
    found: dict[str, Any] = {
        "asked": text,
        "count": len(places),
        "places": places,
        "check": "Read `country` and `areas`: a name can match a place in another region or "
        "country. Pass the right match's `place` and `timezone` to `plan_journey`.",
        "attribution": ATTRIBUTION,
    }
    if not places:
        found["note"] = "Transitous found no place by that name; try another spelling."
    return found


# --- plan_journey -------------------------------------------------------------------------


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise SourceError(
            f"unknown time zone {name!r}; pass `timezone` from `find_place`"
        ) from error


def query_time(day: str, clock: str, timezone: str) -> str:
    """A local date and time as the offset timestamp MOTIS wants, in that place's own zone."""
    try:
        when_day = Date.fromisoformat(day)
    except ValueError as error:
        raise SourceError("date must be YYYY-MM-DD") from error
    if not CLOCK.fullmatch(clock):
        raise SourceError("time must be HH:MM, 24-hour, local to the place")
    local = datetime.combine(when_day, time.fromisoformat(clock), tzinfo=zone(timezone))
    return local.isoformat()


def local(stamp: Any, timezone: str | None) -> Any:
    """`2027-03-10T08:05:00Z` as the place's own clock reads it, without the offset."""
    if not isinstance(stamp, str) or not timezone:
        return stamp
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        return moment.astimezone(zone(timezone)).strftime("%Y-%m-%d %H:%M")
    except (ValueError, SourceError):
        return stamp


def stop(place: dict[str, Any], key: str, timezone: str) -> dict[str, Any]:
    """A place on a leg, at its own clock; a coordinate start or end has no zone of its own."""
    tz = place.get("tz") or timezone
    shown = {"name": place.get("name"), "time": local(place.get(key), tz)}
    track = place.get("track") or place.get("scheduledTrack")
    if track:
        shown["platform"] = track
    if place.get("cancelled"):
        shown["cancelled"] = True
    return shown


def leg(found: dict[str, Any], timezone: str) -> dict[str, Any]:
    start, end = found.get("from") or {}, found.get("to") or {}
    shown: dict[str, Any] = {
        "mode": found.get("mode"),
        "from": stop(start, "departure", timezone),
        "to": stop(end, "arrival", timezone),
        "minutes": round((found.get("duration") or 0) / 60),
    }
    if found.get("mode") in ("WALK", "BIKE", "CAR"):
        if found.get("distance") is not None:
            shown["metres"] = round(found["distance"])
        return shown
    shown.update(
        {
            "line": found.get("displayName") or found.get("routeShortName"),
            "line_name": found.get("routeLongName"),
            "towards": found.get("headsign"),
            "operator": found.get("agencyName"),
            "operator_url": found.get("agencyUrl"),
            "stops_between": len(found.get("intermediateStops") or []),
            "realtime": bool(found.get("realTime")),
        }
    )
    if found.get("cancelled"):
        shown["cancelled"] = True
    if found.get("loopedCalendarSince"):
        shown["timetable_repeated_since"] = local(
            found["loopedCalendarSince"], start.get("tz") or timezone
        )
        shown["timetable_note"] = LOOPED
    return {key: value for key, value in shown.items() if value is not None}


def journey(found: dict[str, Any], timezone: str) -> dict[str, Any]:
    legs = [leg(part, timezone) for part in found.get("legs") or [] if isinstance(part, dict)]
    return {
        "departs": local(found.get("startTime"), timezone),
        "arrives": local(found.get("endTime"), timezone),
        "minutes": round((found.get("duration") or 0) / 60),
        "changes": found.get("transfers"),
        "legs": legs,
    }


def read_as(place: Any) -> dict[str, Any] | None:
    if not isinstance(place, dict):
        return None
    shown = {"name": place.get("name"), "lat": place.get("lat"), "lon": place.get("lon")}
    if place.get("stopId"):
        shown["stop_id"] = place["stopId"]
    if place.get("tz"):
        shown["timezone"] = place["tz"]
    return shown


def anchor_zone(answer: dict[str, Any], arrive_by: bool) -> str | None:
    """The zone of the place the time was given for. A coordinate has none: then the zone of
    the first stop reached from it (or the last one before it, when arriving by)."""
    side = "to" if arrive_by else "from"
    if (answer.get(side) or {}).get("tz"):
        return answer[side]["tz"]
    for found in answer.get("itineraries") or []:
        legs = [part for part in (found or {}).get("legs") or [] if isinstance(part, dict)]
        for part in reversed(legs) if arrive_by else legs:
            zone_name = (part.get(side) or {}).get("tz") or (
                part.get("to" if side == "from" else "from") or {}
            ).get("tz")
            if zone_name:
                return zone_name
    return None


def journeys_of(answer: Any, timezone: str, arrive_by: bool) -> dict[str, Any]:
    if not isinstance(answer, dict) or not isinstance(answer.get("itineraries"), list):
        raise SourceError(
            "Transitous' plan answer has no journey list; its format may have changed"
        )
    found_zone = anchor_zone(answer, arrive_by)
    if found_zone and found_zone != timezone:
        raise SourceError(
            f"the time was read in {timezone}, but the place is in {found_zone}: "
            f"ask again with timezone {found_zone!r}"
        )
    journeys = [
        journey(found, timezone) for found in answer["itineraries"] if isinstance(found, dict)
    ]
    walks = [
        journey(found, timezone) for found in answer.get("direct") or [] if isinstance(found, dict)
    ]
    operators = sorted(
        {part["operator"] for found in journeys for part in found["legs"] if part.get("operator")}
    )
    planned: dict[str, Any] = {
        "from": read_as(answer.get("from")),
        "to": read_as(answer.get("to")),
        "times": f"local time, {timezone}",
        "count": len(journeys),
        "journeys": journeys,
        "operators_seen": operators,
        "coverage": COVERAGE,
        "prices": NO_PRICES,
        "attribution": ATTRIBUTION,
    }
    if walks:
        planned["walk_or_ride_only"] = walks
    if not journeys:
        planned["note"] = NO_JOURNEY
    return planned


def plan(
    from_place: str,
    to_place: str,
    day: str,
    clock: str,
    timezone: str,
    arrive_by: bool,
    fetch: Fetch,
    contact: str | None,
) -> dict[str, Any]:
    for place in (from_place, to_place):
        if not place.strip():
            raise SourceError("pass both places, as `find_place` returned them")
    params = {
        "fromPlace": from_place.strip(),
        "toPlace": to_place.strip(),
        "time": query_time(day, clock, timezone),
        "arriveBy": "true" if arrive_by else "false",
        "detailedLegs": "false",
        "detailedTransfers": "false",
    }
    return journeys_of(ask("v6/plan", params, fetch, contact), timezone, arrive_by)


# --- the server ---------------------------------------------------------------------------

server = FastMCP("transitous")


def contact() -> str | None:
    return os.environ.get(CONTACT_VARIABLE)


@server.tool(annotations={"readOnlyHint": True})
def find_place(
    text: str, kind: str | None = None, near: str | None = None, limit: int = 5
) -> dict[str, Any]:
    """Find a stop, a place or an address by name, for `plan_journey`.

    `kind` narrows to STOP, PLACE or ADDRESS. `near` is "latitude,longitude" to favour matches
    around it. Each match gives `place` (what `plan_journey` takes), `timezone`, `country` and
    `areas` (region, province, town): the same name can match a place in another country, so
    check them before planning.
    """
    try:
        return find_places(text, kind, near, limit, http_fetch, contact())
    except SourceError as failure:
        raise RuntimeError(f"Transitous: {failure}") from failure


@server.tool(annotations={"readOnlyHint": True})
def plan_journey(
    from_place: str,
    to_place: str,
    date: str,
    time: str,
    timezone: str,
    arrive_by: bool = False,
) -> dict[str, Any]:
    """Public transport journeys between two places: lines, stops, changes and times. No prices.

    `from_place` and `to_place` are `place` values from `find_place` (a stop id, or
    "latitude,longitude"). `date` is YYYY-MM-DD and `time` HH:MM, local to the place, whose
    IANA `timezone` (`Europe/Rome`) comes from `find_place`. `arrive_by` true means arrive by
    that time; otherwise leave from it. A few journeys around that time come back, with every
    leg's line, operator, stops and local times. No journey, or a missing operator, does not
    mean no service: the operator may not be in the data or its timetable may not reach that
    date.
    """
    try:
        return plan(from_place, to_place, date, time, timezone, arrive_by, http_fetch, contact())
    except SourceError as failure:
        raise RuntimeError(f"Transitous: {failure}") from failure


if __name__ == "__main__":
    server.run()
