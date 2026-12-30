#!/usr/bin/env -S uv run --frozen python
"""Public transport journeys (metro, buses, trams, regional trains) from Transitous.

Transitous (https://transitous.org) is a community-run MOTIS 2 server over public GTFS
timetables. Its usage policy (https://transitous.org/api/) allows open-source, non-commercial,
low-volume use and asks every request for a User-Agent naming the app, its version and a
contact; the contact is read from TRANSITOUS_CONTACT and no request is sent without it.

One host and no other: https://api.transitous.org, and a redirect is refused, not followed.
Two read-only tools, no retries, no paging:
`find_place` (one geocode request) and `plan_journey` (one plan request). No prices: Transitous
has none. A timetable covers only what each operator published, and operators publish for
different stretches of time: an answer with no journey, or without an operator, never means
there is no service.

    uv run --frozen python scripts/transitous.py      started by .mcp.json as `transitous`
"""

import http.client
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, time
from datetime import date as Date
from email.utils import parsedate_to_datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from fastmcp import FastMCP

API = "https://api.transitous.org/api"
APP = "travel-planner-transit"
VERSION = "0.1.0"
CONTACT_VARIABLE = "TRANSITOUS_CONTACT"
REQUEST_TIMEOUT_S = 30.0
MAX_PLACES = 10
# More than this share of a list unreadable: the format, not the items, is wrong.
MOST = 0.5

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
FEW = (
    "Only the few journeys Transitous returns around the time asked, not the whole day. For "
    "a first or last service, ask again with a time close to it."
)
LOOPED = (
    "This line's published timetable ended before this date; Transitous repeated its "
    "weekdays to fill it in. Check the operator's timetable."
)
WINDOW = re.compile(r"outside of loaded timetable window \[(?P<start>[^,\]]+), (?P<end>[^\[\]]+)\[")
COORDINATES = re.compile(r"-?\d{1,2}(?:\.\d+)?,-?\d{1,3}(?:\.\d+)?")
SECONDS = re.compile(r"\d{1,9}")
CLOCK = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
LOCATION_TYPES = ("STOP", "PLACE", "ADDRESS")


class SourceError(Exception):
    """Transitous failed or could not be asked: never to be read as "no journey"."""


@dataclass(frozen=True, slots=True)
class Reply:
    status: int
    body: bytes
    retry_after: str | None = None


def user_agent(contact: str | None) -> str:
    """The policy's User-Agent: app, version, contact. No contact means no request (fail closed)."""
    contact = (contact or "").strip()
    if not contact:
        raise SourceError(
            f"{CONTACT_VARIABLE} is not set: Transitous' usage policy requires a contact in "
            "the User-Agent, so no request was sent"
        )
    if not contact.isprintable():
        raise SourceError(
            f"{CONTACT_VARIABLE} holds a character that is not printable (a line break, a "
            "control character, an unusual space), so no request was sent"
        )
    return f"{APP}/{VERSION} (+{contact})"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect comes back as the 3xx it is: no request ever goes to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(_NoRedirect())


MAX_ECHO = 200
TIMED_OUT = f"Transitous did not answer within {REQUEST_TIMEOUT_S:.0f} s"


def http_fetch(url: str, agent: str) -> Reply:
    request = urllib.request.Request(
        url, headers={"User-Agent": agent, "Accept": "application/json"}
    )
    try:
        with OPENER.open(request, timeout=REQUEST_TIMEOUT_S) as response:
            return Reply(response.status, response.read())
    except urllib.error.HTTPError as error:
        if 300 <= error.code < 400:
            location = repr(error.headers.get("Location"))
            if len(location) > MAX_ECHO:
                location = location[:MAX_ECHO] + "..."
            raise SourceError(
                f"Transitous answered HTTP {error.code}, a redirect to {location}; redirects "
                "are not followed"
            ) from error
        try:
            body = error.read() or b""
        except (OSError, http.client.HTTPException) as broken:
            raise SourceError(
                f"Transitous answered HTTP {error.code}, and its answer broke off or stalled "
                f"while it was read: {broken!r}"
            ) from broken
        return Reply(error.code, body, error.headers.get("Retry-After"))
    except TimeoutError as error:
        raise SourceError(TIMED_OUT) from error
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise SourceError(TIMED_OUT) from error
        raise SourceError(f"Transitous could not be reached: {error.reason}") from error
    except (OSError, http.client.HTTPException) as error:
        raise SourceError(f"Transitous' answer broke off: {error!r}") from error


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
        raise SourceError(explain(reply.status, said, reply.retry_after))
    if parsed is None:
        raise SourceError("Transitous answered with something that is not JSON")
    return parsed


def wait(retry_after: str | None) -> str:
    """Retry-After as seconds or an HTTP date; anything else is not repeated."""
    value = (retry_after or "").strip()
    if not value:
        return "it gave no time to wait"
    if SECONDS.fullmatch(value):
        return f"it asks to wait {int(value)} s (Retry-After) before asking again"
    try:
        when = parsedate_to_datetime(value)
    except TypeError, ValueError:
        when = None
    if when is None or when.tzinfo is None:
        return "it gave no usable time to wait"
    return f"it asks to wait until {when.astimezone(UTC):%Y-%m-%d %H:%M:%S} UTC (Retry-After)"


def explain(status: int, said: Any, retry_after: str | None = None) -> str:
    if status == 429:
        return (
            f"Transitous is limiting requests (HTTP 429): {wait(retry_after)}. Nothing was retried."
        )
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


# --- what a result cannot do without ------------------------------------------------------


def complete(
    items: list[dict[str, Any]],
    has_fields: Callable[[dict[str, Any]], bool],
    what: str,
    fields: str,
) -> tuple[list[dict[str, Any]], str | None]:
    """The items that have their main fields, and a sentence counting the others, if any.
    When most lack them it is an error: a blank must not read as an answer."""
    kept = [item for item in items if has_fields(item)]
    lost = len(items) - len(kept)
    if lost > MOST * len(items):
        raise SourceError(
            f"{lost} of {len(items)} {what} from Transitous have no {fields}; its format may "
            "have changed"
        )
    return kept, f"{lost} of {len(items)} {what} left out: no {fields}" if lost else None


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


def locatable(found: dict[str, Any]) -> bool:
    """A stop is planned from by its id, anything else by its coordinates (0 is one)."""
    if found.get("type") == "STOP":
        return bool(found.get("id"))
    return found.get("lat") is not None and found.get("lon") is not None


def places_of(answer: Any) -> tuple[list[dict[str, Any]], str | None]:
    if not isinstance(answer, list) or not all(isinstance(found, dict) for found in answer):
        raise SourceError(
            "Transitous' geocode answer is not a list of places; its format may have changed"
        )
    kept, left_out = complete(answer, locatable, "places", "stop id or coordinates")
    return [match(found) for found in kept], left_out


def find_places(
    text: str,
    kind: str | None,
    near: str | None,
    limit: int,
    fetch: Fetch,
    contact: str | None,
) -> dict[str, Any]:
    wanted = max(1, min(limit, MAX_PLACES))
    params = {"text": text, "numResults": str(wanted)}
    if kind:
        if kind not in LOCATION_TYPES:
            raise SourceError(f"kind must be one of {', '.join(LOCATION_TYPES)}")
        params["type"] = kind
    if near:
        if not COORDINATES.fullmatch(near):
            raise SourceError("near must be latitude,longitude in degrees")
        params["place"] = near
    answer = ask("v1/geocode", params, fetch, contact)
    places, left_out = places_of(answer)
    found: dict[str, Any] = {
        "asked": text,
        "count": len(places),
        "capped": len(answer) >= wanted,
        "places": places,
        "check": "Read `country` and `areas`: a name can match a place in another region or "
        "country. Pass the right match's `place` and `timezone` to `plan_journey`.",
        "attribution": ATTRIBUTION,
    }
    if left_out:
        found["left_out"] = left_out
    if not places:
        found["note"] = "Transitous found no place by that name; try another spelling."
    elif found["capped"]:
        found["note"] = (
            f"These are the first {wanted} matches; there may be more. Narrow with `kind` or "
            "`near` rather than asking for more."
        )
    return found


# --- plan_journey -------------------------------------------------------------------------


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        if not available_timezones():
            raise SourceError(
                "this machine has no time-zone database: install the system's tzdata, or the "
                "Python package tzdata"
            ) from error
        raise SourceError(
            f"unknown time zone {name!r}; pass `timezone` from `find_place`"
        ) from error


def query_time(day: str, clock: str, timezone: str) -> str:
    """A local date and time as the offset timestamp MOTIS wants, in that place's own zone.

    A time the clock change skips (02:30 on the spring night) or reads twice (02:30 on the
    autumn night) is refused: either reading of it would be a guess.
    """
    try:
        when_day = Date.fromisoformat(day)
    except ValueError as error:
        raise SourceError("date must be YYYY-MM-DD") from error
    if not CLOCK.fullmatch(clock):
        raise SourceError("time must be HH:MM, 24-hour, local to the place")
    place_zone = zone(timezone)
    wall = datetime.combine(when_day, time.fromisoformat(clock))
    first = wall.replace(tzinfo=place_zone, fold=0)
    if first.utcoffset() != wall.replace(tzinfo=place_zone, fold=1).utcoffset():
        if first.astimezone(UTC).astimezone(place_zone).replace(tzinfo=None) != wall:
            raise SourceError(
                f"{day} {clock} does not exist in {timezone}: the clocks skip it that night. "
                "Ask for a time an hour later or earlier"
            )
        raise SourceError(
            f"{day} {clock} happens twice in {timezone}: the clocks go back that night. "
            "Ask for a time an hour later or earlier"
        )
    return first.isoformat()


def local(stamp: Any, timezone: str, asked: str) -> str | None:
    """`2027-03-10T08:05:00Z` as the place's own clock reads it, without the offset. A time
    in another zone than the one asked names its zone. No time stays None; a time that cannot
    be read is an error, never UTC passed off as local time."""
    if stamp is None:
        return None
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as error:
        raise SourceError(
            f"Transitous gave a time that cannot be read ({stamp!r}); its format may have changed"
        ) from error
    if moment.tzinfo is None:
        raise SourceError(f"Transitous gave a time with no zone or offset ({stamp!r})")
    try:
        shown = moment.astimezone(zone(timezone)).strftime("%Y-%m-%d %H:%M")
    except SourceError as error:
        raise SourceError(f"Transitous gave a place the time zone {timezone!r}: {error}") from error
    return shown if timezone == asked else f"{shown} {timezone}"


def minutes(found: dict[str, Any], what: str) -> int:
    seconds = found.get("duration")
    if not isinstance(seconds, int | float) or isinstance(seconds, bool):
        raise SourceError(f"Transitous gave {what} with no duration; its format may have changed")
    return round(seconds / 60)


def objects(items: Any, what: str) -> list[dict[str, Any]]:
    if items is None:
        return []
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise SourceError(
            f"Transitous' {what} are not a list of objects; its format may have changed"
        )
    return items


def stop(place: dict[str, Any], key: str, tz: str, asked: str) -> dict[str, Any]:
    """A place on a leg, at its own clock (`tz`, chosen by `leg`)."""
    shown = {"name": place.get("name"), "time": local(place.get(key), tz, asked)}
    track = place.get("track") or place.get("scheduledTrack")
    if track:
        shown["platform"] = track
    if place.get("cancelled"):
        shown["cancelled"] = True
    return shown


def ends(found: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    start, end = found.get("from"), found.get("to")
    if not isinstance(start, dict) or not isinstance(end, dict):
        raise SourceError(
            "Transitous gave a leg whose start or end is not a place; its format may have changed"
        )
    return start, end


def leg_zones(found: dict[str, Any], timezone: str) -> tuple[str, str]:
    """Each end's zone. A coordinate end has none of its own: it takes the other end's, as a
    walk or a ride to or from a stop stays in that stop's zone; with neither, the one asked."""
    start, end = ends(found)
    start_zone = start.get("tz") or end.get("tz") or timezone
    return start_zone, end.get("tz") or start_zone


def leg(found: dict[str, Any], timezone: str) -> dict[str, Any]:
    start, end = ends(found)
    start_zone, end_zone = leg_zones(found, timezone)
    shown: dict[str, Any] = {
        "mode": found.get("mode"),
        "from": stop(start, "departure", start_zone, timezone),
        "to": stop(end, "arrival", end_zone, timezone),
        "minutes": minutes(found, "a leg"),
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
            found["loopedCalendarSince"], start_zone, timezone
        )
        shown["timetable_note"] = LOOPED
    return {key: value for key, value in shown.items() if value is not None}


def whole(found: dict[str, Any]) -> bool:
    """Whether a journey says when it leaves, when it arrives and how."""
    return all(found.get(key) for key in ("startTime", "endTime", "legs"))


def journey(found: dict[str, Any], timezone: str) -> dict[str, Any]:
    """Departure at the first place's clock, arrival at the last one's: each names its zone
    when it is not the one asked."""
    parts = objects(found.get("legs"), "legs of a journey")
    first = leg_zones(parts[0], timezone)[0] if parts else timezone
    last = leg_zones(parts[-1], timezone)[1] if parts else timezone
    return {
        "departs": local(found.get("startTime"), first, timezone),
        "arrives": local(found.get("endTime"), last, timezone),
        "minutes": minutes(found, "a journey"),
        "changes": found.get("transfers"),
        "legs": [leg(part, timezone) for part in parts],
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
    the first stop reached from it (or the last one before it, when arriving by), in a public
    transport journey or else in a walk or ride. None when none of those has one. The other
    end of the whole journey is never the anchor: it can be in another zone."""
    side = "to" if arrive_by else "from"
    if (answer.get(side) or {}).get("tz"):
        return answer[side]["tz"]
    for found in [*answer["itineraries"], *objects(answer.get("direct"), "walks or rides")]:
        legs = objects(found.get("legs"), "legs of a journey")
        for part in reversed(legs) if arrive_by else legs:
            start, end = ends(part)
            near, far = (end, start) if arrive_by else (start, end)
            zone_name = near.get("tz") or far.get("tz")
            if zone_name:
                return zone_name
    return None


def journeys_of(answer: Any, timezone: str, arrive_by: bool) -> dict[str, Any]:
    if not isinstance(answer, dict) or not isinstance(answer.get("itineraries"), list):
        raise SourceError(
            "Transitous' plan answer has no journey list; its format may have changed"
        )
    fields = "departure, arrival or legs"
    itineraries, lost_journeys = complete(
        objects(answer["itineraries"], "journeys"), whole, "journeys", fields
    )
    direct, lost_walks = complete(
        objects(answer.get("direct"), "walks or rides"), whole, "walks or rides", fields
    )
    found_zone = anchor_zone({**answer, "itineraries": itineraries, "direct": direct}, arrive_by)
    if found_zone and found_zone != timezone:
        raise SourceError(
            f"the time was read in {timezone}, but the place is in {found_zone}: "
            f"ask again with timezone {found_zone!r}"
        )
    journeys = [journey(found, timezone) for found in itineraries]
    walks = [journey(found, timezone) for found in direct]
    operators = sorted(
        {part["operator"] for found in journeys for part in found["legs"] if part.get("operator")}
    )
    planned: dict[str, Any] = {
        "from": read_as(answer.get("from")),
        "to": read_as(answer.get("to")),
        "times": f"local time, {timezone}; a time in another zone names its zone",
        "count": len(journeys),
        "shown": FEW,
        "journeys": journeys,
        "operators_seen": operators,
        "coverage": COVERAGE,
        "prices": NO_PRICES,
        "attribution": ATTRIBUTION,
    }
    if walks:
        planned["walk_or_ride_only"] = walks
    left_out = "; ".join(said for said in (lost_journeys, lost_walks) if said)
    if left_out:
        planned["left_out"] = left_out
    if found_zone is None:
        other = (answer.get("from" if arrive_by else "to") or {}).get("tz")
        elsewhere = (
            f" The other end is in {other}, but it can be in another zone, so it was not used."
            if other
            else ""
        )
        planned["zone_check"] = (
            "Neither the place the time was given for nor a stop next to it carried a time "
            f"zone in Transitous' answer, so whether {timezone} is that place's zone could not "
            f"be checked: the times are right only if it is.{elsewhere} Pass the `timezone` "
            "that `find_place` gave for the place."
        )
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
    check them before planning. `left_out` counts matches that could not be read.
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
    date. `left_out` counts journeys that could not be read.
    """
    try:
        return plan(from_place, to_place, date, time, timezone, arrive_by, http_fetch, contact())
    except SourceError as failure:
        raise RuntimeError(f"Transitous: {failure}") from failure


if __name__ == "__main__":
    server.run()
