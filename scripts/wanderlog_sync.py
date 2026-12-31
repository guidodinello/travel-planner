#!/usr/bin/env -S uv run --frozen python
"""Create a confirmed trip plan in the owner's Wanderlog account, without doing it twice.

    scripts/wanderlog_sync.py trips/2027-03-lisboa.md            # preview, sends nothing
    ./run scripts/wanderlog_sync.py trips/2027-03-lisboa.md --apply

The trip file is the source of truth and Wanderlog is a view of it. This script reads the
trip file the way the trip page does (the same parser and the same privacy rules), turns
"Day by day" into a fixed list of calls to the `wanderlog` MCP server, and makes them itself.
No model sits between the trip file and the server, so the server's own advice to the
assistant (add more places, checklists, expenses) is never read. A day plan with a line that is
not read sends nothing: the run ends with every line to fix.

What it sends: the title, the destination, the dates and the day items. A day item with a
`place:` sub-line becomes a place (a hotel, for a `lodging` item); every other item becomes a
note on its day, because the server has no tool that creates a flight, a train or a transfer.
What it never sends is listed in the skill, `.claude/skills/wanderlog-sync/SKILL.md`.

Running it twice does not duplicate anything: next to the trip file it keeps
`<trip>.wanderlog.json` with the trip's key and one entry per call already made. It only
adds. An item changed or removed after a sync is reported and left alone in Wanderlog.
"""

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any

from mcpclient import MCP_CONFIG, McpFailure, ToolError, call_tool, handshake, open_session
from trip_page import (
    FIELD_DESTINATION,
    KINDS,
    PLACEHOLDER,
    SECTION_BASICS,
    SECTION_DAYS,
    URL,
    Day,
    Item,
    Kind,
    Report,
    Unreadable,
    clean,
    output_refusal,
    parse,
    parse_date,
    read_basics,
    screen,
    sections,
    text_reason,
)

SERVER = "wanderlog"
SECTION_WANDERLOG = "Wanderlog"
# The sections of the trip file read here: what cannot be read of these is reported.
SYNC_SECTIONS = frozenset({SECTION_BASICS, SECTION_DAYS, SECTION_WANDERLOG})
NO_DESTINATION = (
    f"no destination for Wanderlog. Add `- **{FIELD_DESTINATION}:** <city in English>, "
    "<country>` under Basics (or pass --destination). It is never taken from the heading: "
    "Wanderlog takes the first place that matches the name, and no tool deletes a trip"
)
# A plan is confirmed once the owner has decided it. Anything else is still moving.
CONFIRMED_STATUSES = ("decided", "booked by owner", "done")
STATUS = re.compile(r"^Status:\s*(.*?)\s*$", re.MULTILINE)
HEADING1 = re.compile(r"^# (.*)$", re.MULTILINE)
CREATED_KEY = re.compile(r"\bKey:\s*(\S+)")
STATE_VERSION = 1
ANSWER_KEPT_CHARS = 160

Caller = Callable[[str, dict[str, Any]], str]


class Tool(StrEnum):
    """The server's tools this script calls. Nothing else of the server is used."""

    LIST_TRIPS = "wanderlog_list_trips"
    GET_TRIP_URL = "wanderlog_get_trip_url"
    CREATE_TRIP = "wanderlog_create_trip"
    ADD_PLACE = "wanderlog_add_place"
    ADD_NOTE = "wanderlog_add_note"
    ADD_HOTEL = "wanderlog_add_hotel"
    # Read only: checks every place name before the first item is written.
    SEARCH_PLACES = "wanderlog_search_places"


class Sent(StrEnum):
    """What the state file knows about one call."""

    DONE = "sent"
    # The call was started and no answer was recorded: it may or may not have been applied.
    UNCERTAIN = "uncertain"
    # The server answered that it could not find the place: nothing was added. Sent again
    # like a new call while it is in the trip file, and never reported as a change.
    REFUSED = "refused"


class SyncRefused(Exception):
    """The sync must not run, or must not go on. The message says why."""


class Damaged(Exception):
    """A state file that says something this script never writes. The message says what."""


# The argument that names the place, for each tool that looks one up.
PLACE_ARGUMENT = {Tool.ADD_PLACE: "place", Tool.ADD_HOTEL: "hotel"}

# The error answers that mean the server added nothing, by tool: the first line of the answer.
# The server gives no error code in its answer (its `toUserMessage` drops it), so the text is
# all there is; `isError` alone is not enough, because `wanderlog_add_place` also answers with
# it when a follow-up op fails after the place went in. Each text below is thrown before the
# tool writes anything, in `wanderlog-mcp` 0.3.1:
#   `Place not found`             transport/rest.js getPlaceDetails, empty place_id (both tools)
#   `No place found matching "`   tools/add-place.js, no autocomplete result
#   `No hotel found matching "`   tools/add-hotel.js, no autocomplete result
# Re-read those lines when the server is upgraded. Any other error stays uncertain.
REFUSALS = {
    Tool.ADD_PLACE: re.compile(r'^(?:Place not found$|No place found matching ")'),
    Tool.ADD_HOTEL: re.compile(r'^(?:Place not found$|No hotel found matching ")'),
}
# The first result of `wanderlog_search_places` with `response_format: "detailed"`.
FIRST_RESULT = re.compile(r"\A1\. (?P<name>[^\n]+)\n[ \t]+place_id: (?P<place_id>\S+)")
# How the server prints a missing place id (a JavaScript template of undefined or null).
NO_PLACE_ID = frozenset({"undefined", "null"})


def refused(tool: Tool, answer: str) -> bool:
    """Whether an error answer of `tool` says for certain that nothing was added."""
    pattern = REFUSALS.get(tool)
    first = answer.strip().splitlines()[0] if answer.strip() else ""
    return bool(pattern and pattern.match(first))


# --------------------------------------------------------------------------------------
# The plan: what the trip file turns into
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Call:
    """One call to the server, without the trip key (unknown until the trip exists)."""

    tool: Tool
    arguments: dict[str, str]
    line: int

    @property
    def fingerprint(self) -> str:
        """The same for the same call, whatever the run: how a repeat is recognised."""
        payload = json.dumps([self.tool, self.arguments], sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class Plan:
    create: Call
    calls: tuple[Call, ...]


def _hhmm(text: str) -> str:
    hours, minutes = text.split(":")
    return f"{int(hours):02d}:{minutes}"


def describe(item: Item, with_time: bool) -> str:
    """The text of a day item as the reader will see it in Wanderlog."""
    label = KINDS[item.kind][0]
    when = f"{item.start}-{item.end}" if item.end else item.start
    head = [when] if with_time and when else []
    head += [f"{label}:"] if label else []
    lines = [" ".join([*head, item.title])]
    if item.price:
        lines.append(f"Precio: {item.price.text}")
    lines += [note.text for note in item.notes]
    if item.link:
        lines.append(item.link.text)
    return "\n".join(lines)


def _place_call(item: Item, day: str) -> Call:
    assert item.place is not None
    arguments = {"place": item.place.text, "day": day, "note": describe(item, with_time=False)}
    if item.start:
        arguments["start_time"] = _hhmm(item.start)
        if item.end:
            arguments["end_time"] = _hhmm(item.end)
    return Call(Tool.ADD_PLACE, arguments, item.line)


def _note_call(item: Item, day: str) -> Call:
    return Call(Tool.ADD_NOTE, {"text": describe(item, with_time=True), "day": day}, item.line)


def _stay_ends(days: tuple[Day, ...], last_day: date) -> dict[int, date]:
    """Check-out date of each stay that has a night, by the line of its item.

    A stay ends at its `checkout:` sub-line, or else on the day of the next `lodging` item
    that names a place. The last stay has no next one: it needs a `checkout:`, because the
    trip's end date may be the day the flight home lands, a night after the hotel. A stay
    that starts on the last day has no night and is left out. Raises SyncRefused.
    """
    stays = [
        (item, day.when)
        for day in days
        for item in day.items
        if item.kind is Kind.LODGING and item.place and day.when
    ]
    ends: dict[int, date] = {}
    for index, (item, check_in) in enumerate(stays):
        assert check_in is not None
        following = stays[index + 1][1] if index + 1 < len(stays) else None
        if item.checkout is None:
            if following is not None:
                ends[item.line] = following
            elif check_in < last_day:
                raise SyncRefused(
                    f"line {item.line}: the last stay needs a `checkout: yyyy-mm-dd` sub-line, "
                    "the day you leave it. It is not taken from the trip's end date, which may "
                    "be the day the flight home lands"
                )
            continue
        checkout = parse_date(item.checkout.text)
        if checkout is None:
            raise SyncRefused(f"line {item.checkout.number}: `checkout:` needs a yyyy-mm-dd date")
        if checkout <= check_in:
            raise SyncRefused(
                f"line {item.checkout.number}: checkout {checkout} is not after check-in {check_in}"
            )
        if checkout > last_day:
            raise SyncRefused(
                f"line {item.checkout.number}: checkout {checkout} is after the trip's dates"
            )
        if following is not None and checkout > following:
            raise SyncRefused(
                f"line {item.checkout.number}: checkout {checkout} is after the next stay "
                f"starts ({following})"
            )
        ends[item.line] = checkout
    return ends


def destination_field(text: str, report: Report) -> str:
    """The `Wanderlog destination` field under Basics, or "". Its first line counts."""
    basics = read_basics(sections(text.splitlines()))
    basics.note(FIELD_DESTINATION, "first", report)
    lines = basics.fields[FIELD_DESTINATION]
    return lines[0].text if lines else ""


def build_plan(text: str, report: Report, title: str = "", destination: str = "") -> Plan:
    """The calls a trip file turns into. Raises SyncRefused if it must not be synced.

    `title` names the trip in Wanderlog instead of the file's heading. `destination` is the
    name Wanderlog looks the place up by; without it, the `Wanderlog destination` field. Both
    are what the owner typed, so the privacy rules do not judge them. The destination is never
    taken from the heading, and it may be empty here: `require_destination` refuses that
    before the trip is created, while a trip already created can still get its items.
    """
    status = STATUS.search(text)
    status_text = status.group(1).lower() if status else ""
    if status_text not in CONFIRMED_STATUSES:
        raise SyncRefused(
            f"the plan is not confirmed: Status is '{status_text or 'missing'}'. "
            f"Only a trip that is {', '.join(CONFIRMED_STATUSES[:-1])} or "
            f"{CONFIRMED_STATUSES[-1]} is created in Wanderlog"
        )

    trip = screen(parse(text, report, SYNC_SECTIONS), report).trip
    plan = sections(text.splitlines()).get(SECTION_DAYS)
    if plan is None:
        raise SyncRefused(f"the file has no '## {SECTION_DAYS}' section")
    if not trip.days and any(PLACEHOLDER.search(line.text) for line in plan):
        raise SyncRefused(f"'## {SECTION_DAYS}' is still the template's")
    destination = destination or destination_field(text, report)
    if not title:
        heading = HEADING1.search(text)
        title = clean(heading.group(1)) if heading else ""
        reason = text_reason(title) if title else "the file has no heading"
        if reason:
            title = destination or trip.title.text
            report.note(
                trip.title.number,
                f"the heading is not used as the trip's name in Wanderlog ({reason}): named "
                f"'{title}' instead. Pass --title to choose the name",
            )

    if trip.when is None or trip.when.end is None:
        raise SyncRefused(
            "`Dates` under Basics needs two dates written as yyyy-mm-dd, in order, with any "
            "remark in brackets"
        )
    first, last = trip.when.start, trip.when.end

    for day in trip.days:
        if day.when is None:
            raise SyncRefused(f"line {day.line}: this day has no date (`### Day N, yyyy-mm-dd`)")
        if not first <= day.when <= last:
            raise SyncRefused(f"line {day.line}: {day.when} is outside the trip's dates")

    stay_ends = _stay_ends(trip.days, last)
    calls: list[Call] = []
    for day in trip.days:
        assert day.when is not None
        iso = day.when.isoformat()
        for item in day.items:
            if item.place is None:
                calls.append(_note_call(item, iso))
            elif item.kind is not Kind.LODGING:
                calls.append(_place_call(item, iso))
            elif item.line in stay_ends:
                hotel = {
                    "hotel": item.place.text,
                    "check_in": iso,
                    "check_out": stay_ends[item.line].isoformat(),
                }
                # A hotel block takes no text: the item's price and notes go in a note.
                calls += [Call(Tool.ADD_HOTEL, hotel, item.line), _note_call(item, iso)]
            else:
                report.note(item.line, "lodging on the last day has no night: sent as a note")
                calls.append(_note_call(item, iso))

    create = Call(
        Tool.CREATE_TRIP,
        {
            "destination": destination,
            "start_date": first.isoformat(),
            "end_date": last.isoformat(),
            "title": title,
            "privacy": "private",
        },
        trip.title.number,
    )
    return Plan(create, tuple(calls))


def linked_already(text: str) -> str:
    """The address under "## Wanderlog" in the trip file, or ""."""
    for line in sections(text.splitlines()).get(SECTION_WANDERLOG, []):
        found = URL.search(line.text)
        if found:
            return found.group(0)
    return ""


# --------------------------------------------------------------------------------------
# The state: what was already sent
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SentCall:
    """What the state holds about one call already started."""

    status: Sent
    tool: Tool
    line: int
    answer: str = ""


@dataclass(slots=True)
class State:
    trip_key: str = ""
    create_fingerprint: str = ""
    # None: the trip's creation was never started.
    create_status: Sent | None = None
    # fingerprint -> what was done with that call
    calls: dict[str, SentCall] = field(default_factory=dict)
    # place or hotel name -> the first result shown to the owner for it. A name not here has
    # not been shown, so a run stops to show it before anything is written.
    checked: dict[str, str] = field(default_factory=dict)

    def status_of(self, call: Call) -> Sent | None:
        entry = self.calls.get(call.fingerprint)
        return entry.status if entry else None

    def to_send(self, call: Call, resend_uncertain: bool = False) -> bool:
        """Whether a run makes this call: new, refused before, or uncertain when asked."""
        status = self.status_of(call)
        return status in (None, Sent.REFUSED) or (status == Sent.UNCERTAIN and resend_uncertain)


# (there is a trip_key, create_status) as this script writes them: not started, started with
# no key recorded, created.
CREATE_STATES = {(False, None), (False, Sent.UNCERTAIN), (True, Sent.DONE)}


def _sent(value: object, where: str) -> Sent:
    if value in tuple(Sent):
        return Sent(value)
    raise Damaged(f"{where} {json.dumps(value)}, which is not sent, uncertain or refused")


def _sent_call(fingerprint: str, entry: object) -> SentCall:
    if not isinstance(entry, dict):
        raise Damaged(f"the call {fingerprint} is not an object")
    line, tool, answer = entry.get("line"), entry.get("tool"), entry.get("answer")
    if type(line) is not int:
        raise Damaged(f"the call {fingerprint} has line {json.dumps(line)}, which is not a number")
    where = f"the call from line {line} has"
    status = _sent(entry.get("status"), f"{where} status")
    if tool not in tuple(Tool):
        raise Damaged(f"{where} tool {json.dumps(tool)}, which this script does not call")
    if not isinstance(answer, str):
        raise Damaged(f"{where} answer {json.dumps(answer)}, which is not text")
    return SentCall(status, Tool(tool), line, answer)


def _state_of(raw: dict[str, Any]) -> State:
    """The state a file holds. Anything the script never writes raises Damaged: a value read
    wrongly here sends an item again or creates a second trip, which no tool can delete."""
    # `checked` came later and may be absent; these four are in every file the script wrote.
    for name in ("trip_key", "create_fingerprint", "create_status", "calls"):
        if name not in raw:
            raise Damaged(f"{name} is missing")
    for name in ("trip_key", "create_fingerprint"):
        if not isinstance(raw[name], str):
            raise Damaged(f"{name} is {json.dumps(raw[name])}, which is not text")
    status = raw["create_status"]
    created = None if status == "" else _sent(status, "create_status is")
    if (bool(raw["trip_key"]), created) not in CREATE_STATES:
        raise Damaged(
            f"create_status is {json.dumps(status)} and trip_key is "
            f"{'set' if raw['trip_key'] else 'empty'}, which never go together"
        )
    if not isinstance(raw["calls"], dict):
        raise Damaged("calls is not an object")
    # A file from before this field showed no match: every name is shown again.
    checked = raw.get("checked", {})
    if not isinstance(checked, dict) or not all(isinstance(v, str) for v in checked.values()):
        raise Damaged("checked is not an object of names and their matches")
    if not raw["trip_key"] and (raw["calls"] or checked):
        raise Damaged("it holds calls or checked names and no trip_key")
    calls = {
        fingerprint: _sent_call(fingerprint, entry) for fingerprint, entry in raw["calls"].items()
    }
    return State(raw["trip_key"], raw["create_fingerprint"], created, calls, checked)


def load_state(path: Path) -> State | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw["version"] != STATE_VERSION:
            raise SyncRefused(f"{path} is of a version this script does not read")
        return _state_of(raw)
    except FileNotFoundError:
        return None  # never synced; a file that cannot be read is refused below
    except Damaged as damage:
        raise SyncRefused(
            f"{path} is damaged: {damage}. Nothing was sent. Compare it with Wanderlog and "
            "correct the file; deleting it can create the trip twice"
        ) from damage
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SyncRefused(f"{path} cannot be read ({error}); it is not replaced blindly") from error


def save_state(path: Path, state: State) -> None:
    document = {
        "version": STATE_VERSION,
        "trip_key": state.trip_key,
        "create_fingerprint": state.create_fingerprint,
        "create_status": state.create_status or "",
        "calls": {fingerprint: asdict(call) for fingerprint, call in state.calls.items()},
        "checked": state.checked,
    }
    scratch = path.with_name(path.name + ".tmp")
    scratch.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    scratch.replace(path)


def require_destination(plan: Plan, state: State) -> None:
    """Refuse to go on if the trip is still to be created and has no destination."""
    if not state.trip_key and not plan.create.arguments["destination"]:
        raise SyncRefused(NO_DESTINATION)


def stale(plan: Plan, state: State) -> list[str]:
    """What the state holds that the trip file no longer says."""
    out = []
    if state.trip_key and state.create_fingerprint != plan.create.fingerprint:
        out.append(
            "the title, destination or dates changed since the trip was created: "
            "not updated in Wanderlog"
        )
    current = {call.fingerprint for call in plan.calls}
    for fingerprint, entry in state.calls.items():
        if fingerprint in current or entry.status == Sent.REFUSED:
            continue
        where = f"from line {entry.line} ({entry.tool})"
        if entry.status == Sent.UNCERTAIN:
            out.append(
                f"started before {where}, its answer was never recorded, and it is no longer in "
                "the trip file as it was: it may not have been added. Look in Wanderlog"
            )
        else:
            out.append(
                f"sent before {where} and no longer in the trip file as it was: left as it is "
                "in Wanderlog"
            )
    return out


# --------------------------------------------------------------------------------------
# Preview
# --------------------------------------------------------------------------------------


def _status_label(status: Sent | None) -> str:
    labels = {
        Sent.DONE: "already sent",
        Sent.UNCERTAIN: "UNCERTAIN",
        Sent.REFUSED: "refused before, sends again",
    }
    return labels[status] if status else "new"


def _call_text(number: int, label: str, call: Call) -> list[str]:
    out = [f"{number:>3}. [{label}] {call.tool} (trip file line {call.line})"]
    for name, value in call.arguments.items():
        first, *rest = value.splitlines() or [""]
        out.append(f"       {name}: {first}")
        out += [f"       {' ' * len(name)}  {line}" for line in rest]
    return out


def preview(plan: Plan, state: State, report: Report) -> str:
    """Every call, in order, with whether it is still to be made."""
    create_label = "already sent" if state.trip_key else _status_label(state.create_status)
    out = _call_text(1, create_label, plan.create)
    for number, call in enumerate(plan.calls, start=2):
        out += _call_text(number, _status_label(state.status_of(call)), call)
    new = sum(1 for call in plan.calls if state.to_send(call)) + (not state.trip_key)
    uncertain = sum(1 for call in plan.calls if state.status_of(call) == Sent.UNCERTAIN)
    out.append(f"To send: {new} of {len(plan.calls) + 1} calls.")
    if uncertain:
        out.append(f"Uncertain, sent only with --resend-uncertain: {uncertain}.")
    if not state.trip_key:
        out.append(
            "The first --apply only creates the trip and stops, so that you can check where "
            "Wanderlog placed it. A second --apply shows the place each name matched and stops; "
            "a third adds the items."
        )
    out += [f"Changed since the last sync: {entry}" for entry in stale(plan, state)]
    out.append(report.text())
    return "\n".join(out)


# --------------------------------------------------------------------------------------
# Apply
# --------------------------------------------------------------------------------------


def _kept(answer: str) -> str:
    """The first line of a server answer. The rest is advice to an assistant: not kept."""
    first = answer.strip().splitlines()[0] if answer.strip() else ""
    return first[:ANSWER_KEPT_CHARS]


def check_places(
    plan: Plan,
    state: State,
    call: Caller,
    save: Callable[[State], None],
    log: Callable[[str], None],
    resend_uncertain: bool = False,
) -> bool:
    """Search every place and hotel name still to be sent and not yet shown to the owner.

    Returns True when the run must stop: it logs the first result for each such name and
    records it as shown, so the owner reads every match before it is written. The search
    always answers something, near or not (on 2026-12-14 a made-up name for a trip in Naples
    matched a place in Mexico), so only the owner can tell a wrong match. The next run writes
    without searching again. Raises
    SyncRefused listing every name with no result, or whose first result has no place id:
    `wanderlog_add_place` and `wanderlog_add_hotel` take the same first result and fail on
    both. The search is the one those tools make; but the trip's centre, which biases it,
    moves once a place is in, so this predicts what they will find and does not guarantee it.
    """
    names: dict[str, int] = {}
    for item in plan.calls:
        if item.tool in PLACE_ARGUMENT and state.to_send(item, resend_uncertain):
            name = item.arguments[PLACE_ARGUMENT[item.tool]]
            if name not in state.checked:
                names.setdefault(name, item.line)
    if not names:
        return False
    missing = []
    matches: dict[str, str] = {}
    for name, line in names.items():
        answer = call(
            Tool.SEARCH_PLACES,
            {"trip_key": state.trip_key, "query": name, "response_format": "detailed"},
        )
        first = FIRST_RESULT.match(answer.strip())
        if first is None:
            missing.append(f"line {line}: '{name}': no result ({_kept(answer)})")
        elif first.group("place_id") in NO_PLACE_ID:
            missing.append(
                f"line {line}: '{name}': its first result, '{first.group('name')}', is not a "
                "place Wanderlog can add"
            )
        else:
            matches[name] = first.group("name")
            log(f"checked: '{name}' (line {line}), likely match: {first.group('name')}")
    if missing:
        raise SyncRefused(
            "nothing was written, because Wanderlog cannot find these names:\n  "
            + "\n  ".join(missing)
            + "\nWrite the name as a map knows it (`place:` in the trip file) and run again"
        )
    state.checked.update(matches)
    save(state)
    log(
        "STOPPED before writing any item. Read every likely match above: the search always "
        "finds something, even far from the trip. If they are all right, run --apply again to "
        "add the items. If one is wrong, write a more exact `place:` for it in the trip file "
        "and run again: the new name is checked and shown the same way."
    )
    return True


def apply(
    plan: Plan,
    state: State,
    call: Caller,
    save: Callable[[State], None],
    log: Callable[[str], None],
    resend_uncertain: bool = False,
) -> int:
    """Make the calls the state does not hold yet. Returns how many writes were made.

    The run that creates the trip stops there. Wanderlog picks the place from the
    destination's name and takes its first match, which no tool can preview or change
    afterwards, and a trip in the wrong place makes the place search fail: the owner reads
    where it landed before anything is added.

    Before each write the state records it as uncertain, and as sent once the server has
    answered, so a run that dies in the middle never repeats a call that may have gone through.
    An answer that says for certain the place was not found is recorded as refused, and the
    run stops there: Wanderlog appends to the end of the day, so going on would put the item,
    once fixed, out of order. Every place name is checked before the first write, to make
    that rare, and the run stops to show the owner each match the first time a name is seen.
    """
    # A read first: it proves the session works before anything is written.
    listing = call(Tool.LIST_TRIPS, {})
    writes = 0

    if state.trip_key:
        if f"[key: {state.trip_key}]" not in listing:
            raise SyncRefused(
                "the trip this file was synced to is no longer in the Wanderlog account. "
                "If it was deleted on purpose, delete the state file to create it again"
            )
    else:
        require_destination(plan, state)
        if state.create_status == Sent.UNCERTAIN and not resend_uncertain:
            raise SyncRefused(
                "an earlier run started creating the trip and did not record the answer. Look "
                "in Wanderlog: if the trip is there, delete it; then run again with "
                "--resend-uncertain"
            )
        state.create_fingerprint = plan.create.fingerprint
        state.create_status = Sent.UNCERTAIN
        save(state)
        answer = call(plan.create.tool, dict(plan.create.arguments))
        writes += 1
        key = CREATED_KEY.search(answer)
        if not key:
            raise SyncRefused(f"the server did not give the new trip's key: {_kept(answer)}")
        state.trip_key = key.group(1)
        state.create_status = Sent.DONE
        save(state)
        log(f"sent: {plan.create.tool}: {_kept(answer)}")
        log(
            "STOPPED after creating the trip. Read the place named in the line above. If it "
            "is the right one, run --apply again to check the place names. If it is not, "
            "delete the trip in Wanderlog (no tool can), delete the state file, and run again with "
            "--destination and a more exact name, such as the city in English with its country."
        )
        return writes

    # A refused call no longer in the trip file was never added: nothing to remember.
    current = {item.fingerprint for item in plan.calls}
    kept = {
        fingerprint: entry
        for fingerprint, entry in state.calls.items()
        if fingerprint in current or entry.status != Sent.REFUSED
    }
    if kept != state.calls:
        state.calls = kept
        save(state)

    if check_places(plan, state, call, save, log, resend_uncertain):
        return writes

    for item in plan.calls:
        status = state.status_of(item)
        if status == Sent.DONE:
            continue
        if status == Sent.UNCERTAIN and not resend_uncertain:
            log(
                f"skipped, UNCERTAIN: {item.tool} from line {item.line}. An earlier run did not "
                "record its answer. Look in Wanderlog; if it is missing, run again with "
                "--resend-uncertain"
            )
            continue
        entry = SentCall(Sent.UNCERTAIN, item.tool, item.line)
        state.calls[item.fingerprint] = entry
        save(state)
        try:
            answer = call(item.tool, {"trip_key": state.trip_key, **item.arguments})
        except ToolError as error:
            if not refused(item.tool, error.text):
                raise
            state.calls[item.fingerprint] = replace(
                entry, status=Sent.REFUSED, answer=_kept(error.text)
            )
            save(state)
            raise SyncRefused(
                f"Wanderlog did not add '{item.arguments[PLACE_ARGUMENT[item.tool]]}' from line "
                f"{item.line}: {_kept(error.text)}. Nothing was added for it. Fix the name in "
                "the trip file and run again; the run stops here to keep the day in order"
            ) from error
        writes += 1
        state.calls[item.fingerprint] = replace(entry, status=Sent.DONE, answer=_kept(answer))
        save(state)
        log(f"sent: {item.tool} from line {item.line}: {_kept(answer)}")

    link = URL.search(call(Tool.GET_TRIP_URL, {"trip_key": state.trip_key, "mode": "edit"}))
    if link:
        log(f"Wanderlog link (put it under '## {SECTION_WANDERLOG}'): {link.group(0)}")
    return writes


@contextmanager
def live_caller() -> Generator[Caller]:
    """The `wanderlog` server as `.mcp.json` configures it, as a function to call tools."""
    config = json.loads(MCP_CONFIG.read_text(encoding="utf-8"))["mcpServers"][SERVER]
    session = open_session(config)
    try:
        missing = {str(tool) for tool in Tool} - set(handshake(session))
        if missing:
            raise McpFailure(f"the server no longer offers: {', '.join(sorted(missing))}")
        yield lambda tool, arguments: call_tool(session, tool, arguments)
    finally:
        session.close()


# --------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, kw_only=True)
class RunOptions:
    """What the command line asks of a run."""

    trip: Path
    state: Path  # what was already sent, next to the trip file
    apply: bool
    resend_uncertain: bool
    title: str
    destination: str


def options_of(argv: list[str] | None) -> RunOptions:
    """The command line, read. One that cannot be followed exits before any file is read."""
    parser = argparse.ArgumentParser(
        description="Create a confirmed trip plan in Wanderlog. Without --apply: a preview."
    )
    parser.add_argument("trip", type=Path, help="the trip file, trips/<yyyy-mm>-<destination>.md")
    parser.add_argument("--apply", action="store_true", help="make the calls shown by the preview")
    parser.add_argument(
        "--resend-uncertain",
        action="store_true",
        help="with --apply: send again the calls whose answer an earlier run did not record",
    )
    parser.add_argument(
        "--title",
        default="",
        help="name the trip this way in Wanderlog instead of the trip file's heading",
    )
    parser.add_argument(
        "--destination",
        default="",
        help=f"look the place up in Wanderlog by this name instead of the '{FIELD_DESTINATION}' "
        "field under Basics",
    )
    args = parser.parse_args(argv)
    if args.resend_uncertain and not args.apply:
        parser.error("--resend-uncertain only works with --apply")
    # "", "." and "/" have no name to build on. `main` refuses them, as it does any folder.
    named = args.trip if args.trip.name else args.trip / "_"
    return RunOptions(
        trip=args.trip,
        state=named.with_suffix(".wanderlog.json"),
        apply=args.apply,
        resend_uncertain=args.resend_uncertain,
        title=args.title,
        destination=args.destination,
    )


def main(argv: list[str] | None = None) -> int:
    options = options_of(argv)
    if not options.trip.is_file():
        print(f"wanderlog-sync: no such trip file: {options.trip}", file=sys.stderr)
        return 2
    state_path = options.state
    text = options.trip.read_text(encoding="utf-8")
    report = Report()
    try:
        refusal = output_refusal(state_path)
        if refusal:
            raise SyncRefused(refusal.replace("the page holds", "the state file holds"))
        plan = build_plan(text, report, options.title, options.destination)
        state = load_state(state_path)
        if state is None:
            link = linked_already(text)
            if link:
                raise SyncRefused(
                    f"the trip file already has a Wanderlog link ({link}) and there is no "
                    f"{state_path.name} next to it. Creating it again would duplicate the trip: "
                    "remove the link if that trip is gone"
                )
            state = State()
        require_destination(plan, state)
    except (SyncRefused, Unreadable) as refused:
        print(f"wanderlog-sync: refused, nothing sent: {refused}", file=sys.stderr)
        # The cause can be a line that was not read, and no preview is printed to say it.
        if report.omitted or report.notes:
            print(report.text(), file=sys.stderr)
        return 2

    print(preview(plan, state, report))
    if not options.apply:
        print("wanderlog-sync: preview only, nothing was sent. Run with --apply to send.")
        return 0

    try:
        with live_caller() as call:
            writes = apply(
                plan,
                state,
                call,
                lambda current: save_state(state_path, current),
                print,
                resend_uncertain=options.resend_uncertain,
            )
    except SyncRefused as refused:
        print(f"wanderlog-sync: stopped: {refused}", file=sys.stderr)
        return 2
    except McpFailure as failure:
        print(
            f"wanderlog-sync: stopped, the `{SERVER}` server failed: {failure}. What was sent "
            f"is recorded in {state_path.name}; run again to go on from there.",
            file=sys.stderr,
        )
        return 1
    print(f"wanderlog-sync: {writes} calls sent. Nothing is booked: this is a view.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
