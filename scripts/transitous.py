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

import json
import math
import os
import re
import urllib.parse
from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, time
from datetime import date as Date
from email.utils import parsedate_to_datetime
from enum import Enum
from functools import partial
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from fastmcp import FastMCP
from http_source import Reply, SourceError, fetch

API = "https://api.transitous.org/api"
APP = "travel-planner-transit"
VERSION = "0.1.0"
CONTACT_VARIABLE = "TRANSITOUS_CONTACT"
REQUEST_TIMEOUT_S = 30.0
MAX_PLACES = 10
# More than this share of a list unreadable: the format, not the items, is wrong.
MOST = 0.5
# How much of a value an error repeats.
MAX_SHOWN = 40
# Legs with no line: on foot or by the traveller's own wheels.
STREET = ("WALK", "BIKE", "CAR")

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


def http_fetch(url: str, agent: str) -> Reply:
    headers = {"User-Agent": agent, "Accept": "application/json"}
    return fetch(url, who="Transitous", headers=headers, timeout=REQUEST_TIMEOUT_S)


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


# --- reading an answer --------------------------------------------------------------------
# Each item is read once into a typed value. What cannot be read is unknown (None), or leaves
# its item out and counted: never zero, false, or a place to plan from.


class Unreadable(Exception):
    """One item of a list cannot be read. Not a SourceError, which fails the whole answer."""


def echo(value: Any) -> str:
    """A value of the answer as an error repeats it, cut: it is the source's text."""
    shown = repr(value)
    return shown if len(shown) <= MAX_SHOWN else shown[:MAX_SHOWN] + "..."


def text_of(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def amount(value: Any) -> float | None:
    """A finite number, 0 or more."""
    return value if type(value) in (int, float) and 0 <= value < math.inf else None


def degrees(value: Any, most: float) -> float | None:
    return value if type(value) in (int, float) and -most <= value <= most else None


def read_all[Item](
    items: list[Any], read: Callable[[Any], Item], what: str
) -> tuple[list[Item], str | None]:
    """The items that can be read, and a sentence counting the others, if any. When most
    cannot be read it is an error: a blank must not read as an answer."""
    kept: list[Item] = []
    reasons: list[str] = []
    for item in items:
        try:
            kept.append(read(item))
        except Unreadable as reason:
            reasons.append(str(reason))
    if not reasons:
        return kept, None
    lost = f"{len(reasons)} of {len(items)} {what}"
    if len(reasons) > MOST * len(items):
        raise SourceError(
            f"{lost} from Transitous cannot be read; its format may have changed. The first: "
            f"{reasons[0]}"
        )
    return kept, f"{lost} left out. The first: {reasons[0]}"


# --- time zones ---------------------------------------------------------------------------


def known_zone(name: str) -> ZoneInfo | None:
    """The zone of that name, or None for a name that is not one."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        if not available_timezones():
            raise SourceError(
                "this machine has no time-zone database: install the system's tzdata, or the "
                "Python package tzdata"
            ) from error
        return None


def zone(name: str) -> ZoneInfo:
    found = known_zone(name)
    if found is None:
        raise SourceError(f"unknown time zone {name!r}; pass `timezone` from `find_place`")
    return found


def zone_name(value: Any) -> str | None:
    """A time zone named in an answer, or None when there is none that can be used."""
    return value if isinstance(value, str) and value and known_zone(value) else None


def own_zone(place: dict[str, Any]) -> str | None:
    """The zone of a leg's end. None when it has none; one that cannot be read is not guessed."""
    value = place.get("tz")
    if value is None or value == "":
        return None
    name = zone_name(value)
    if name is None:
        raise Unreadable(f"Transitous gave a place the time zone {echo(value)}, not a known one")
    return name


def moment(stamp: Any) -> datetime | None:
    """A time of the answer. None when there is none; one that cannot be read, or says no
    zone, is never UTC passed off as local time."""
    if stamp is None or stamp == "":
        return None
    try:
        found = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as error:
        raise Unreadable(f"Transitous gave a time that cannot be read ({echo(stamp)})") from error
    if found.tzinfo is None:
        raise Unreadable(f"Transitous gave a time with no zone or offset ({echo(stamp)})")
    return found


def clock(stamp: Any, timezone: str, asked: str) -> str | None:
    """`2027-03-10T08:05:00Z` as the place's own clock reads it, without the offset. A time
    in another zone than the one asked names its zone. No time stays None."""
    at = moment(stamp)
    if at is None:
        return None
    try:
        shown = at.astimezone(zone(timezone)).strftime("%Y-%m-%d %H:%M")
    except OverflowError as error:
        raise Unreadable(f"Transitous gave a time out of range ({echo(stamp)})") from error
    return shown if timezone == asked else f"{shown} {timezone}"


def query_time(day: str, at: str, timezone: str) -> str:
    """A local date and time as the offset timestamp MOTIS wants, in that place's own zone.

    A time the clock change skips (02:30 on the spring night) or reads twice (02:30 on the
    autumn night) is refused: either reading of it would be a guess.
    """
    try:
        when_day = Date.fromisoformat(day)
    except ValueError as error:
        raise SourceError("date must be YYYY-MM-DD") from error
    if not CLOCK.fullmatch(at):
        raise SourceError("time must be HH:MM, 24-hour, local to the place")
    place_zone = zone(timezone)
    wall = datetime.combine(when_day, time.fromisoformat(at))
    first = wall.replace(tzinfo=place_zone, fold=0)
    if first.utcoffset() != wall.replace(tzinfo=place_zone, fold=1).utcoffset():
        if first.astimezone(UTC).astimezone(place_zone).replace(tzinfo=None) != wall:
            raise SourceError(
                f"{day} {at} does not exist in {timezone}: the clocks skip it that night. "
                "Ask for a time an hour later or earlier"
            )
        raise SourceError(
            f"{day} {at} happens twice in {timezone}: the clocks go back that night. "
            "Ask for a time an hour later or earlier"
        )
    return first.isoformat()


# --- find_place ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Match:
    """One geocode match, with where it is spelled out: the same name can be in two countries."""

    name: str | None
    kind: str | None
    place: str  # what `plan_journey` takes: a stop's id, else its coordinates
    country: str | None
    areas: list[str] | None
    timezone: str | None
    modes: list[str] | None
    lat: float | None
    lon: float | None

    def as_answer(self) -> dict[str, Any]:
        shown = asdict(self)
        if self.areas is None:
            del shown["areas"]
        return shown


def area_names(value: Any) -> list[str] | None:
    """The areas a match is in, or None when none can be read: [] would read as "in none"."""
    if not isinstance(value, list):
        return None
    names = [
        name for area in value if isinstance(area, dict) and (name := text_of(area.get("name")))
    ]
    return names if names or not value else None


def read_match(found: Any) -> Match:
    """A stop is planned from by its id, anything else by its coordinates (0 is one)."""
    if not isinstance(found, dict):
        raise Unreadable("Transitous gave a match that is not a place")
    kind = text_of(found.get("type"))
    lat, lon = degrees(found.get("lat"), 90), degrees(found.get("lon"), 180)
    if kind == "STOP":
        place = text_of(found.get("id"))
        if place is None:
            raise Unreadable("Transitous gave a stop with no id")
    elif lat is None or lon is None:
        raise Unreadable("Transitous gave a place with no usable coordinates")
    else:
        place = f"{lat},{lon}"
    modes = found.get("modes")
    return Match(
        name=text_of(found.get("name")),
        kind=kind,
        place=place,
        country=text_of(found.get("country")),
        areas=area_names(found.get("areas")),
        timezone=text_of(found.get("tz")),
        modes=modes if isinstance(modes, list) and all(map(text_of, modes)) else None,
        lat=lat,
        lon=lon,
    )


def places_of(answer: Any) -> tuple[list[dict[str, Any]], str | None]:
    if not isinstance(answer, list):
        raise SourceError(
            "Transitous' geocode answer is not a list of places; its format may have changed"
        )
    matches, left_out = read_all(answer, read_match, "places")
    return [found.as_answer() for found in matches], left_out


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


class Cancelled(Enum):
    """What the answer says of a leg or a stop, as `cancelled` shows it."""

    NOT_SAID = False  # nothing is shown
    YES = True
    UNKNOWN = None  # something was there that cannot be read


def cancelled(value: Any) -> Cancelled:
    if value is None or value is False:
        return Cancelled.NOT_SAID
    return Cancelled.YES if value is True else Cancelled.UNKNOWN


@dataclass(frozen=True, slots=True)
class End:
    """Where a leg starts or ends."""

    name: str | None
    zone: str | None  # its own; None for a coordinate
    time: str | None  # at the clock `read_leg` chose for this end
    platform: str | None
    cancelled: Cancelled

    def as_answer(self) -> dict[str, Any]:
        shown: dict[str, Any] = {"name": self.name, "time": self.time}
        if self.platform:
            shown["platform"] = self.platform
        if self.cancelled is not Cancelled.NOT_SAID:
            shown["cancelled"] = self.cancelled.value
        return shown


def read_end(place: dict[str, Any], key: str, tz: str, asked: str) -> End:
    return End(
        name=text_of(place.get("name")),
        zone=own_zone(place),
        time=clock(place.get(key), tz, asked),
        platform=text_of(place.get("track")) or text_of(place.get("scheduledTrack")),
        cancelled=cancelled(place.get("cancelled")),
    )


@dataclass(frozen=True, slots=True)
class Leg:
    mode: str | None
    start: End
    end: End
    clocks: tuple[str, str]  # the zone each end's time is shown in
    minutes: int
    metres: int | None
    line: str | None
    line_name: str | None
    towards: str | None
    operator: str | None
    operator_url: str | None
    stops_between: int | None
    realtime: bool | None
    cancelled: Cancelled
    looped: bool
    looped_since: str | None

    def as_answer(self) -> dict[str, Any]:
        shown: dict[str, Any] = {
            "mode": self.mode,
            "from": self.start.as_answer(),
            "to": self.end.as_answer(),
            "minutes": self.minutes,
        }
        if self.mode in STREET:
            if self.metres is not None:
                shown["metres"] = self.metres
            return shown
        named = {
            "line": self.line,
            "line_name": self.line_name,
            "towards": self.towards,
            "operator": self.operator,
            "operator_url": self.operator_url,
        }
        shown |= {key: value for key, value in named.items() if value is not None}
        shown["stops_between"] = self.stops_between
        shown["realtime"] = self.realtime
        if self.cancelled is not Cancelled.NOT_SAID:
            shown["cancelled"] = self.cancelled.value
        if self.looped:
            shown["timetable_repeated_since"] = self.looped_since
            shown["timetable_note"] = LOOPED
        return shown


def whole_minutes(found: dict[str, Any], what: str) -> int:
    seconds = amount(found.get("duration"))
    if seconds is None:
        raise Unreadable(f"Transitous gave {what} with no readable duration")
    return round(seconds / 60)


def read_leg(found: Any, asked: str) -> Leg:
    """A coordinate end has no zone of its own: it takes the other end's, as a walk or a ride
    to or from a stop stays in that stop's zone; with neither, the one asked."""
    start, end = (found.get("from"), found.get("to")) if isinstance(found, dict) else (None, None)
    if not isinstance(start, dict) or not isinstance(end, dict):
        raise Unreadable("Transitous gave a leg whose start or end is not a place")
    start_zone = own_zone(start) or own_zone(end) or asked
    end_zone = own_zone(end) or start_zone
    looped = found.get("loopedCalendarSince")
    looped_since = None
    # A date that cannot be read still says the timetable was repeated.
    with suppress(Unreadable):
        looped_since = clock(looped, start_zone, asked)
    distance = amount(found.get("distance"))
    stops = found.get("intermediateStops")
    realtime = found.get("realTime")
    return Leg(
        mode=text_of(found.get("mode")),
        start=read_end(start, "departure", start_zone, asked),
        end=read_end(end, "arrival", end_zone, asked),
        clocks=(start_zone, end_zone),
        minutes=whole_minutes(found, "a leg"),
        metres=None if distance is None else round(distance),
        line=text_of(found.get("displayName")) or text_of(found.get("routeShortName")),
        line_name=text_of(found.get("routeLongName")),
        towards=text_of(found.get("headsign")),
        operator=text_of(found.get("agencyName")),
        operator_url=text_of(found.get("agencyUrl")),
        stops_between=len(stops)
        if isinstance(stops, list) and all(isinstance(stop, dict) for stop in stops)
        else None,
        realtime=realtime if isinstance(realtime, bool) else None,
        cancelled=cancelled(found.get("cancelled")),
        looped=looped is not None and looped != "",
        looped_since=looped_since,
    )


@dataclass(frozen=True, slots=True)
class Journey:
    departs: str
    arrives: str
    minutes: int
    changes: int | None
    legs: tuple[Leg, ...]

    def as_answer(self) -> dict[str, Any]:
        return {
            "departs": self.departs,
            "arrives": self.arrives,
            "minutes": self.minutes,
            "changes": self.changes,
            "legs": [leg.as_answer() for leg in self.legs],
        }


def read_journey(found: Any, asked: str) -> Journey:
    """Departure at the first place's clock, arrival at the last one's: each names its zone
    when it is not the one asked."""
    if not isinstance(found, dict):
        raise Unreadable("Transitous gave a journey that is not an object")
    parts = found.get("legs")
    if not isinstance(parts, list) or not parts:
        raise Unreadable("Transitous gave a journey with no legs")
    legs = tuple(read_leg(part, asked) for part in parts)
    departs = clock(found.get("startTime"), legs[0].clocks[0], asked)
    arrives = clock(found.get("endTime"), legs[-1].clocks[1], asked)
    if departs is None or arrives is None:
        raise Unreadable("Transitous gave a journey with no departure or arrival time")
    changes = found.get("transfers")
    return Journey(
        departs=departs,
        arrives=arrives,
        minutes=whole_minutes(found, "a journey"),
        changes=changes if type(changes) is int and changes >= 0 else None,
        legs=legs,
    )


def read_as(place: Any) -> dict[str, Any] | None:
    """The place Transitous read an end of the question as."""
    if not isinstance(place, dict):
        return None
    shown = {
        "name": text_of(place.get("name")),
        "lat": degrees(place.get("lat"), 90),
        "lon": degrees(place.get("lon"), 180),
    }
    if stop_id := text_of(place.get("stopId")):
        shown["stop_id"] = stop_id
    if timezone := zone_name(place.get("tz")):
        shown["timezone"] = timezone
    return shown


def anchor_zone(
    asked_end: dict[str, Any] | None, journeys: list[Journey], arrive_by: bool
) -> str | None:
    """The zone of the place the time was given for. A coordinate has none: then the zone of
    the first stop reached from it (or the last one before it, when arriving by), in a public
    transport journey or else in a walk or ride. None when none of those has one. The other
    end of the whole journey is never the anchor: it can be in another zone."""
    if asked_end and "timezone" in asked_end:
        return asked_end["timezone"]
    for found in journeys:
        for leg in reversed(found.legs) if arrive_by else found.legs:
            near, far = (leg.end, leg.start) if arrive_by else (leg.start, leg.end)
            if name := near.zone or far.zone:
                return name
    return None


def journeys_of(answer: Any, timezone: str, arrive_by: bool) -> dict[str, Any]:
    if not isinstance(answer, dict) or not isinstance(answer.get("itineraries"), list):
        raise SourceError(
            "Transitous' plan answer has no journey list; its format may have changed"
        )
    direct = answer.get("direct")
    if direct is None:
        direct = []
    if not isinstance(direct, list):
        raise SourceError("Transitous' walks or rides are not a list; its format may have changed")
    read = partial(read_journey, asked=timezone)
    journeys, lost_journeys = read_all(answer["itineraries"], read, "journeys")
    walks, lost_walks = read_all(direct, read, "walks or rides")
    start, end = read_as(answer.get("from")), read_as(answer.get("to"))
    near, far = (end, start) if arrive_by else (start, end)
    found_zone = anchor_zone(near, [*journeys, *walks], arrive_by)
    if found_zone and found_zone != timezone:
        raise SourceError(
            f"the time was read in {timezone}, but the place is in {found_zone}: "
            f"ask again with timezone {found_zone!r}"
        )
    operators = sorted(
        {
            leg.operator
            for found in journeys
            for leg in found.legs
            if leg.operator and leg.mode not in STREET
        }
    )
    planned: dict[str, Any] = {
        "from": start,
        "to": end,
        "times": f"local time, {timezone}; a time in another zone names its zone",
        "count": len(journeys),
        "shown": FEW,
        "journeys": [found.as_answer() for found in journeys],
        "operators_seen": operators,
        "coverage": COVERAGE,
        "prices": NO_PRICES,
        "attribution": ATTRIBUTION,
    }
    if walks:
        planned["walk_or_ride_only"] = [found.as_answer() for found in walks]
    left_out = "; ".join(said for said in (lost_journeys, lost_walks) if said)
    if left_out:
        planned["left_out"] = left_out
    if found_zone is None:
        other = far.get("timezone") if far else None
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
    check them before planning. `left_out` counts matches that could not be read. A `null`
    means Transitous gave none, or nothing that could be read.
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
    date. `left_out` counts journeys that could not be read. A `null` means unknown: never
    read a `null` `stops_between`, `realtime` or `changes` as zero or "no", and
    `cancelled: null` means Transitous said something about it that could not be read.
    """
    try:
        return plan(from_place, to_place, date, time, timezone, arrive_by, http_fetch, contact())
    except SourceError as failure:
        raise RuntimeError(f"Transitous: {failure}") from failure


if __name__ == "__main__":
    server.run()
