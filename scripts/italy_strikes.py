#!/usr/bin/env -S uv run --frozen python
"""Transport strikes in Italy between two dates, from Italy's two official strike calendars.

onData (https://github.com/ondata/liberiamoli-tutti/tree/main/scioperi) copies both calendars
every night into CSV files, under CC-BY-4.0: the Ministry of Infrastructure and Transport's
(MIT, transport only) and the Strike Guarantee Commission's (CGSSE, every sector). The
official sites did not answer from the owner's machine, so this server reads onData's copy.
Read-only, no key, nothing written: the files are kept in memory for an hour. Two hosts and
no other: raw.githubusercontent.com for the files and api.github.com for when onData last
copied each calendar. A redirect is refused, not followed.

    uv run --frozen python scripts/italy_strikes.py      started by .mcp.json as `italy-strikes`
"""

import csv
import io
import json
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any

from fastmcp import FastMCP
from italy_places import places

REPO = "ondata/liberiamoli-tutti"
RAW = f"https://raw.githubusercontent.com/{REPO}/main/scioperi/data"
RUNS = f"https://api.github.com/repos/{REPO}/actions/workflows"
# Generic and honest: names neither this project nor its owner.
USER_AGENT = "strike-calendar-reader/1.0"
REQUEST_TIMEOUT_S = 30.0
# A file read in this process is used again for this long, so a few questions in a row cost
# one download.
CACHE_S = 3600.0
RUNS_LOOKED_AT = 20
# onData copies each calendar every night. Older than this, its copy may be broken.
STALE_AFTER = timedelta(days=2)
MIT_SEARCH_PAGE = "https://scioperi.mit.gov.it/mit2/public/scioperi/ricerca"

CC_BY = "https://creativecommons.org/licenses/by/4.0/"
ATTRIBUTION = (
    "Strike data: onData, liberiamoli-tutti/scioperi, "
    "https://github.com/ondata/liberiamoli-tutti/tree/main/scioperi, licensed CC-BY-4.0 "
    f"({CC_BY}), copied from the Ministero delle Infrastrutture e dei Trasporti "
    "(https://scioperi.mit.gov.it) and the Commissione di Garanzia Scioperi "
    "(https://www.cgsse.it/calendario-scioperi). Filtered here by date, region and sector."
)


class Sector(StrEnum):
    RAIL = "rail"
    LOCAL_TRANSPORT = "local_transport"
    AIR = "air"
    FERRIES = "ferries"


@dataclass(frozen=True, slots=True)
class Calendar:
    name: str
    path: str
    workflow: str
    columns: frozenset[str]
    sectors: dict[Sector, frozenset[str]]  # each calendar's own sector names
    general_prefixes: tuple[str, ...]  # a general strike touches every sector
    horizon: str  # how far ahead onData's copy reaches, said in the answer


MIT = Calendar(
    name="MIT",
    path="mit/mit_data.csv",
    workflow="mit_scioperi.yml",
    columns=frozenset(
        {
            "stato",
            "inizio_iso",
            "fine_iso",
            "sindacati",
            "settore",
            "categoria",
            "modalita",
            "rilevanza",
            "note",
            "regione",
            "provincia",
        }
    ),
    sectors={
        Sector.RAIL: frozenset({"ferroviario", "appalti ferroviari"}),
        Sector.LOCAL_TRANSPORT: frozenset({"trasporto pubblico locale"}),
        Sector.AIR: frozenset({"aereo"}),
        Sector.FERRIES: frozenset({"marittimo"}),
    },
    general_prefixes=("generale", "plurisettoriale"),
    horizon="the end of the year of its last copy: onData searches the current and the "
    "previous year only",
)
CGSSE = Calendar(
    name="CGSSE",
    path="cgsse/cgsse_data.csv",
    workflow="cgsse.yml",
    columns=frozenset(
        {
            "settore",
            "azienda",
            "sindacato",
            "ambito_geografico",
            "modalita",
            "dettagli_link",
            "revocato",
            "data_iso",
            "data_dal_iso",
            "data_al_iso",
        }
    ),
    sectors={
        Sector.RAIL: frozenset({"trasporto ferroviario", "appalti ferroviari"}),
        Sector.LOCAL_TRANSPORT: frozenset({"trasporto pubblico locale"}),
        Sector.AIR: frozenset({"trasporto aereo"}),
        Sector.FERRIES: frozenset({"trasporto marittimo"}),
    },
    general_prefixes=("generale", "plurisettoriale"),
    horizon="30 days after its last copy: onData searches from 1 January to 30 days ahead",
)
CALENDARS = (MIT, CGSSE)
CGSSE_HORIZON = timedelta(days=30)
NATIONAL_MIT = "italia"
NATIONAL_CGSSE = "NAZIONALE"
MIT_REVOKED = "revocato"
MIT_NATIONAL_SCOPE = "nazionale"
# More than this share of a calendar's rows unreadable: the file, not the rows, is wrong.
MOST = 0.5
OUTSIDE_NAMES_SHOWN = 8


class SourceError(Exception):
    """A source failed: never to be read as "no strikes"."""


# --- the network -------------------------------------------------------------------------------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect comes back as the 3xx it is: no request ever goes to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(_NoRedirect())


def http_get(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with OPENER.open(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        if 300 <= error.code < 400:
            raise SourceError(
                f"HTTP {error.code} from {url}, a redirect to "
                f"{error.headers.get('Location')!r}; redirects are not followed"
            ) from error
        raise SourceError(f"HTTP {error.code} from {url}") from error
    except (urllib.error.URLError, TimeoutError) as error:
        reason = getattr(error, "reason", error)
        raise SourceError(f"no answer from {url} ({reason})") from error


@dataclass(slots=True)
class Reader:
    """Reads and keeps the files for CACHE_S. The network and the clock are injected."""

    get: Callable[[str, float], bytes] = http_get
    clock: Callable[[], float] = time.monotonic
    kept: dict[str, tuple[float, bytes]] = field(default_factory=dict)

    def read(self, url: str) -> bytes:
        held = self.kept.get(url)
        if held and self.clock() - held[0] < CACHE_S:
            return held[1]
        body = self.get(url, REQUEST_TIMEOUT_S)
        self.kept[url] = (self.clock(), body)
        return body


# --- reading the calendars ---------------------------------------------------------------------


def rows_of(calendar: Calendar, body: bytes) -> list[dict[str, str]]:
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as error:
        raise SourceError(
            f"{calendar.name}: the file is not UTF-8; its format may have changed"
        ) from error
    reader = csv.DictReader(io.StringIO(text))
    missing = calendar.columns - set(reader.fieldnames or ())
    if missing:
        raise SourceError(
            f"{calendar.name}: the file lacks columns {sorted(missing)}; "
            "its format may have changed"
        )
    return list(reader)


def copied_at(calendar: Calendar, body: bytes) -> dict[str, Any]:
    """When onData last copied the calendar, from its workflow's runs, and whether the latest
    run failed."""
    try:
        runs = json.loads(body).get("workflow_runs")
    except (ValueError, AttributeError) as error:
        raise SourceError(f"{calendar.name}: GitHub's run list is not JSON") from error
    if not isinstance(runs, list) or not runs:
        raise SourceError(f"{calendar.name}: GitHub listed no runs of onData's copy")
    done = [run for run in runs if isinstance(run, dict) and run.get("status") == "completed"]
    success = next((run for run in done if run.get("conclusion") == "success"), None)
    return {
        "copied_at": success.get("updated_at") if success else None,
        "latest_copy_failed": bool(done) and done[0].get("conclusion") != "success",
    }


def iso_day(text: str | None) -> date | None:
    try:
        return date.fromisoformat((text or "").strip())
    except ValueError:
        return None


def parse_stamp(calendar: Calendar, stamp: Any) -> datetime:
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except (ValueError, AttributeError) as error:
        raise SourceError(f"{calendar.name}: GitHub's run time {stamp!r} is unreadable") from error


def sectors_hit(
    calendar: Calendar, settore: str, wanted: frozenset[Sector]
) -> tuple[list[str], bool, bool]:
    """The asked sectors a row's `settore` names, whether it is a general strike, and whether
    it names any of the four sectors at all."""
    names = [part.strip().lower() for part in settore.split(",") if part.strip()]
    general = any(name.startswith(calendar.general_prefixes) for name in names)
    named = {sector for sector in Sector if any(name in calendar.sectors[sector] for name in names)}
    hit = [sector.value for sector in Sector if sector in named and sector in wanted]
    return hit, general, bool(named)


@dataclass(frozen=True, slots=True)
class Ask:
    start: date
    end: date
    region: str | None  # a region key from italy_places
    sectors: frozenset[Sector]


@dataclass(frozen=True, slots=True)
class OutsideSectors:
    """A strike on the asked dates in none of the four sectors and not a general strike."""

    settore: str


@dataclass(frozen=True, slots=True)
class Span:
    first: date
    last: date | None  # None: the calendar's end date could not be read
    flags: tuple[str, ...]


def span_of(start: str, end: str) -> Span:
    """A strike's dates. No readable start: the row cannot be placed, a ValueError. A blank end
    is a one-day strike; an unreadable end, or one before the start, is kept and flagged."""
    first = iso_day(start)
    if first is None:
        raise ValueError("no readable start date")
    if not end.strip():
        return Span(first, first, ())
    last = iso_day(end)
    if last is None:
        return Span(first, None, (f"end date unreadable ({end!r}): it may last longer",))
    if last < first:
        return Span(
            last, first, (f"the calendar gives an end ({last}) before the start ({first})",)
        )
    return Span(first, last, ())


def overlaps(ask: Ask, span: Span) -> bool:
    return span.first <= ask.end and (span.last is None or span.last >= ask.start)


def in_sectors(
    calendar: Calendar, row: dict[str, str], ask: Ask
) -> list[str] | OutsideSectors | None:
    """The sector labels of a strike that passes the sector filter, OutsideSectors for one in
    none of the four sectors, None for one in another of the four than those asked."""
    hit, general, any_of_four = sectors_hit(calendar, row["settore"], ask.sectors)
    if general:
        return hit or ["general strike"]
    if not any_of_four:
        return OutsideSectors(row["settore"].strip() or "(no sector given)")
    return hit or None


def mit_dates(row: dict[str, str]) -> tuple[str, str]:
    return row["inizio_iso"], row["fine_iso"]


def cgsse_dates(row: dict[str, str]) -> tuple[str, str]:
    start = row["data_dal_iso"] if row["data_dal_iso"].strip() else row["data_iso"]
    return start, row["data_al_iso"]


def mit_strike(row: dict[str, str], ask: Ask) -> dict[str, Any] | OutsideSectors | None:
    span = span_of(*mit_dates(row))
    if not overlaps(ask, span):
        return None
    sectors = in_sectors(MIT, row, ask)
    if not isinstance(sectors, list):
        return sectors
    flags = list(span.flags)
    national = row["regione"].strip().lower() == NATIONAL_MIT
    marked_national = row["rilevanza"].strip().lower() == MIT_NATIONAL_SCOPE
    if marked_national and not national:
        # The calendar disagrees with itself: kept with any region, flagged.
        flags.append(f"marked national ({row['rilevanza']}) but its region is {row['regione']!r}")
    place_matched = True
    if ask.region and not national and not marked_national:
        region = places().region_key(row["regione"])
        if region is None:
            # A region the table does not know is kept, flagged: dropping it could hide a strike.
            place_matched = False
            flags.append(f"region {row['regione']!r} not in the place table")
        elif region != ask.region:
            return None
    return {
        "calendar": "MIT",
        "start": span.first.isoformat(),
        "end": span.last.isoformat() if span.last else None,
        "sectors": sectors,
        "sector_as_written": row["settore"],
        "national": national,
        "scope": row["rilevanza"],
        "region": row["regione"],
        "province": row["provincia"],
        "place_matched": place_matched,
        "flags": flags,
        "who": row["categoria"],
        "unions": row["sindacati"],
        "hours": row["modalita"],
        "note": None if row["note"] in ("", "null") else row["note"],
        "status": row["stato"],
        "revoked": row["stato"].strip().lower().startswith(MIT_REVOKED),
        "link": MIT_SEARCH_PAGE,
        "link_is": "the calendar's search page, not this strike",
    }


def cgsse_strike(row: dict[str, str], ask: Ask) -> dict[str, Any] | OutsideSectors | None:
    span = span_of(*cgsse_dates(row))
    if not overlaps(ask, span):
        return None
    sectors = in_sectors(CGSSE, row, ask)
    if not isinstance(sectors, list):
        return sectors
    flags = list(span.flags)
    named = [part.strip() for part in row["ambito_geografico"].split(",") if part.strip()]
    national = NATIONAL_CGSSE in (name.upper() for name in named)
    place_matched = True
    if ask.region and not national:
        located = [places().regions_of(name) for name in named]
        if any(ask.region in regions for regions in located):
            pass
        elif named and all(located):
            return None
        else:
            # A place the table does not know, or none at all, is kept, flagged: dropping it
            # could hide a strike.
            place_matched = False
            flags.append(
                f"place {row['ambito_geografico']!r} not in the place table"
                if named
                else "the calendar gives no place"
            )
    said = row["revocato"].strip().lower()
    revoked = {"true": True, "false": False}.get(said)
    if revoked is None:
        flags.append(f"revoked or not is unreadable ({row['revocato']!r})")
    return {
        "calendar": "CGSSE",
        "start": span.first.isoformat(),
        "end": span.last.isoformat() if span.last else None,
        "sectors": sectors,
        "sector_as_written": row["settore"],
        "national": national,
        "place": row["ambito_geografico"],
        "place_matched": place_matched,
        "flags": flags,
        "who": row["azienda"],
        "unions": row["sindacato"],
        "hours": row["modalita"],
        "revoked": revoked,
        "link": row["dettagli_link"] or None,
        "link_is": "the commission's page for this strike",
    }


READERS = {"MIT": mit_strike, "CGSSE": cgsse_strike}
DATES = {"MIT": mit_dates, "CGSSE": cgsse_dates}


def horizon_of(calendar: Calendar, copied: str | None) -> date | None:
    if copied is None:
        return None
    day = parse_stamp(calendar, copied).date()
    if calendar is MIT:
        return date(day.year, 12, 31)
    return day + CGSSE_HORIZON


def freshness(calendar: Calendar, run: dict[str, Any], now: datetime) -> dict[str, Any]:
    copied = run["copied_at"]
    stale = copied is None or now - parse_stamp(calendar, copied) > STALE_AFTER
    covers = horizon_of(calendar, copied)
    return {
        "copied_at": copied,
        "latest_copy_failed": run["latest_copy_failed"],
        "possibly_stale": stale,
        "covers_until": covers.isoformat() if covers else None,
        "reach": calendar.horizon,
    }


def coverage_notes(ask: Ask, calendars: dict[str, dict[str, Any]]) -> list[str]:
    notes = [
        "Strikes are announced weeks ahead, not months: none listed for a date means none "
        "announced yet, not that none will happen.",
        "The two calendars overlap: one strike can appear in both.",
    ]
    for name, facts in calendars.items():
        covers = facts["covers_until"]
        if covers is None:
            notes.append(
                f"{name}: no successful copy found in onData's recent runs; its data may be old."
            )
        elif ask.end.isoformat() > covers:
            notes.append(
                f"{name}: onData's copy reaches {covers} only; after that this "
                "calendar is not read at all, so none listed there means not covered."
            )
        first = facts["covers_from"]
        if first and ask.start.isoformat() < first:
            notes.append(
                f"{name}: onData's copy starts at {first}; before that this calendar is not "
                "read, so none listed there means not covered."
            )
        if facts["latest_copy_failed"]:
            notes.append(
                f"{name}: onData's latest copy failed; the data is from its copy of "
                f"{facts['copied_at']}."
            )
        elif facts["possibly_stale"]:
            notes.append(
                f"{name}: onData's last successful copy is older than "
                f"{STALE_AFTER.days} days; its copy may be broken."
            )
        if facts["rows_unreadable"]:
            notes.append(
                f"{name}: {facts['rows_unreadable']} of {facts['rows_read']} rows have no "
                "readable start date and could not be checked: a strike may be missing."
            )
        outside = facts["outside_sectors"]
        if outside["count"]:
            named = ", ".join(outside["names"])
            notes.append(
                f"{name}: {outside['count']} strike{'s' if outside['count'] != 1 else ''} on "
                "these dates, anywhere in Italy, in "
                "none of the four sectors (rail, local transport, air, ferries), not listed: "
                f"{named}."
            )
    notes.append(
        "National strikes come with any region; general strikes come with any sector, but a "
        "regional general strike still needs its region."
    )
    if ask.region:
        notes.append(
            "A strike whose region (MIT) or place (CGSSE) the place table does not know, or "
            "that has none, is included with place_matched false and a flag."
        )
    notes.append(
        "A strike with `flags` has something the calendar wrote that could not be "
        "read cleanly: say what the flag says."
    )
    return notes


def find_strikes(reader: Reader, ask: Ask, now: datetime) -> dict[str, Any]:
    strikes: list[dict[str, Any]] = []
    calendars: dict[str, dict[str, Any]] = {}
    for calendar in CALENDARS:
        rows = rows_of(calendar, reader.read(f"{RAW}/{calendar.path}"))
        run = copied_at(
            calendar,
            reader.read(f"{RUNS}/{calendar.workflow}/runs?per_page={RUNS_LOOKED_AT}"),
        )
        unreadable = 0
        outside: Counter[str] = Counter()
        starts: list[date] = []
        for row in rows:
            try:
                found = READERS[calendar.name](row, ask)
                starts.append(span_of(*DATES[calendar.name](row)).first)
            except (ValueError, KeyError, AttributeError):
                unreadable += 1
                continue
            if isinstance(found, OutsideSectors):
                outside[found.settore] += 1
            elif found:
                strikes.append(found)
        if rows and unreadable > len(rows) * MOST:
            raise SourceError(
                f"{calendar.name}: {unreadable} of {len(rows)} rows have no readable start "
                "date; the file's format may have changed"
            )
        calendars[calendar.name] = freshness(calendar, run, now) | {
            "covers_from": min(starts).isoformat() if starts else None,
            "rows_read": len(rows),
            "rows_unreadable": unreadable,
            "outside_sectors": {
                "count": sum(outside.values()),
                "names": [name for name, _ in outside.most_common(OUTSIDE_NAMES_SHOWN)],
            },
        }
    strikes.sort(key=lambda strike: (strike["start"], strike["calendar"]))
    return {
        "from": ask.start.isoformat(),
        "to": ask.end.isoformat(),
        "region": places().regions[ask.region] if ask.region else "all of Italy",
        "sectors": sorted(sector.value for sector in ask.sectors),
        "count": len(strikes),
        "revoked": sum(strike["revoked"] is True for strike in strikes),
        "strikes": strikes,
        "calendars": calendars,
        "coverage": coverage_notes(ask, calendars),
        "attribution": ATTRIBUTION,
    }


def ask_of(start: str, end: str, region: str | None, sectors: list[str] | None) -> Ask:
    first, last = iso_day(start), iso_day(end)
    if first is None or last is None:
        raise ValueError("start and end are dates as YYYY-MM-DD")
    if last < first:
        raise ValueError("end is before start")
    region_key = None
    if region:
        region_key = places().region_key(region)
        if region_key is None:
            known = ", ".join(sorted(places().regions.values()))
            raise ValueError(f"unknown region {region!r}; one of: {known}")
    try:
        wanted = frozenset(Sector(name) for name in (sectors or list(Sector)))
    except ValueError as error:
        raise ValueError(f"sectors are among {[sector.value for sector in Sector]}") from error
    return Ask(first, last, region_key, wanted)


server = FastMCP("italy-strikes")
READER = Reader()


@server.tool(annotations={"readOnlyHint": True})
def strikes(
    start: str,
    end: str,
    region: str | None = None,
    sectors: list[str] | None = None,
) -> dict[str, Any]:
    """Transport strikes in Italy between two dates, from the official MIT and CGSSE calendars.

    `start` and `end` are YYYY-MM-DD, both included. `region` is an Italian region's Italian
    name ("Toscana", "Emilia-Romagna"); national strikes are always included. `sectors` are
    among "rail", "local_transport", "air", "ferries" (default all); general strikes are always
    included (a regional one still needs its region). Revoked strikes are listed with `revoked:
    true`; `flags` says what in a strike could not be read cleanly. `calendars` says when
    onData last copied each calendar and how far ahead the copy reaches; `coverage` says what
    the answer cannot show. Strikes are announced only weeks ahead. Give `attribution` with
    the answer.
    """
    ask = ask_of(start, end, region, sectors)
    try:
        return find_strikes(READER, ask, datetime.now(UTC))
    except SourceError as failure:
        raise RuntimeError(f"Strike calendars: {failure}") from failure


if __name__ == "__main__":
    server.run()
