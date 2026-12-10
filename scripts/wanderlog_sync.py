#!/usr/bin/env python3
"""Create a confirmed trip plan in the owner's Wanderlog account, without doing it twice.

    scripts/wanderlog_sync.py trips/2027-03-lisboa.md            # preview, sends nothing
    ./run scripts/wanderlog_sync.py trips/2027-03-lisboa.md --apply

The trip file is the source of truth and Wanderlog is a view of it. This script reads the
trip file the way the trip page does (the same parser and the same privacy rules), turns
"Day by day" into a fixed list of calls to the `wanderlog` MCP server, and makes them itself.
No model sits between the trip file and the server, so the server's own advice to the
assistant (add more places, checklists, expenses) is never read.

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
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any

from mcpclient import MCP_CONFIG, McpFailure, call_tool, handshake, open_session
from trip_page import (
    ISO_DATE,
    KINDS,
    URL,
    Day,
    Item,
    Kind,
    Report,
    clean,
    output_refusal,
    parse,
    screen,
    sections,
    text_reason,
)

SERVER = "wanderlog"
SECTION_WANDERLOG = "Wanderlog"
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


class Sent(StrEnum):
    """What the state file knows about one call."""

    DONE = "sent"
    # The call was started and no answer was recorded: it may or may not have been applied.
    UNCERTAIN = "uncertain"


class SyncRefused(Exception):
    """The sync must not run, or must not go on. The message says why."""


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
    """Check-out date of each stay, by the line of its item.

    A stay runs until the next `lodging` item that names a place, or until the last day.
    """
    stays = [
        (item.line, day.when)
        for day in days
        for item in day.items
        if item.kind is Kind.LODGING and item.place and day.when
    ]
    following = [*(when for _, when in stays[1:]), last_day]
    return {line: end for (line, _), end in zip(stays, following, strict=False)}


def build_plan(text: str, report: Report, title: str = "", destination: str = "") -> Plan:
    """The calls a trip file turns into. Raises SyncRefused if it must not be synced.

    `title` names the trip in Wanderlog, and `destination` is the name Wanderlog looks the
    place up by, when the owner wants something else than the file's heading. They are what
    the owner typed, so the privacy rules do not judge them.
    """
    status = STATUS.search(text)
    status_text = status.group(1).lower() if status else ""
    if status_text not in CONFIRMED_STATUSES:
        raise SyncRefused(
            f"the plan is not confirmed: Status is '{status_text or 'missing'}'. "
            f"Only a trip that is {', '.join(CONFIRMED_STATUSES[:-1])} or "
            f"{CONFIRMED_STATUSES[-1]} is created in Wanderlog"
        )

    trip = screen(parse(text, report), report).trip
    destination = destination or trip.title.text
    if not destination:
        raise SyncRefused("the trip file has no usable title (`# <Destination>, <month year>`)")
    if not title:
        heading = HEADING1.search(text)
        title = clean(heading.group(1)) if heading else destination
        if text_reason(title):
            title = destination

    dates = ISO_DATE.findall(trip.dates.text)
    if len(dates) < 2:
        raise SyncRefused("`Dates` under Basics needs two dates written as yyyy-mm-dd")
    first, last = date.fromisoformat(dates[0]), date.fromisoformat(dates[1])
    if last < first:
        raise SyncRefused(f"`Dates` ends ({last}) before it starts ({first})")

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
            elif stay_ends[item.line] > day.when:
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


@dataclass(slots=True)
class State:
    trip_key: str = ""
    create_fingerprint: str = ""
    create_status: str = ""
    # fingerprint -> {"status", "tool", "line", "answer"}
    calls: dict[str, dict[str, Any]] = field(default_factory=dict)

    def status_of(self, call: Call) -> str:
        return self.calls.get(call.fingerprint, {}).get("status", "")


def load_state(path: Path) -> State | None:
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw["version"] != STATE_VERSION:
            raise SyncRefused(f"{path} is of a version this script does not read")
        return State(
            raw["trip_key"], raw["create_fingerprint"], raw["create_status"], dict(raw["calls"])
        )
    except (ValueError, KeyError, TypeError) as error:
        raise SyncRefused(f"{path} cannot be read ({error}); it is not replaced blindly") from error


def save_state(path: Path, state: State) -> None:
    document = {
        "version": STATE_VERSION,
        "trip_key": state.trip_key,
        "create_fingerprint": state.create_fingerprint,
        "create_status": state.create_status,
        "calls": state.calls,
    }
    scratch = path.with_name(path.name + ".tmp")
    scratch.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    scratch.replace(path)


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
        if fingerprint not in current:
            out.append(
                f"sent before from line {entry.get('line')} ({entry.get('tool')}) and no longer "
                "in the trip file as it was: left as it is in Wanderlog"
            )
    return out


# --------------------------------------------------------------------------------------
# Preview
# --------------------------------------------------------------------------------------


def _status_label(status: str) -> str:
    labels: dict[str, str] = {Sent.DONE: "already sent", Sent.UNCERTAIN: "UNCERTAIN"}
    return labels.get(status, "new")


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
    new = sum(1 for call in plan.calls if not state.status_of(call)) + (not state.trip_key)
    uncertain = sum(1 for call in plan.calls if state.status_of(call) == Sent.UNCERTAIN)
    out.append(f"To send: {new} of {len(plan.calls) + 1} calls.")
    if uncertain:
        out.append(f"Uncertain, sent only with --resend-uncertain: {uncertain}.")
    if not state.trip_key:
        out.append(
            "The first --apply only creates the trip and stops, so that you can check where "
            "Wanderlog placed it. A second --apply adds the items."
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
            "is the right one, run --apply again to add the items. If it is not, delete the "
            "trip in Wanderlog (no tool can), delete the state file, and run again with "
            "--destination and a more exact name, such as the city in English with its country."
        )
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
        entry = {"status": Sent.UNCERTAIN, "tool": item.tool, "line": item.line, "answer": ""}
        state.calls[item.fingerprint] = entry
        save(state)
        answer = call(item.tool, {"trip_key": state.trip_key, **item.arguments})
        writes += 1
        entry.update(status=Sent.DONE, answer=_kept(answer))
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


def main(argv: list[str] | None = None) -> int:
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
        help="look the place up in Wanderlog by this name instead of the heading's first part",
    )
    args = parser.parse_args(argv)

    if not args.trip.is_file():
        print(f"wanderlog-sync: no such trip file: {args.trip}", file=sys.stderr)
        return 2
    state_path = args.trip.with_suffix(".wanderlog.json")
    text = args.trip.read_text(encoding="utf-8")
    report = Report()
    try:
        refusal = output_refusal(state_path)
        if refusal:
            raise SyncRefused(refusal.replace("the page holds", "the state file holds"))
        plan = build_plan(text, report, args.title, args.destination)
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
    except SyncRefused as refused:
        print(f"wanderlog-sync: refused: {refused}", file=sys.stderr)
        return 2

    print(preview(plan, state, report))
    if not args.apply:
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
                resend_uncertain=args.resend_uncertain,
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
