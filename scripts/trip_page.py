#!/usr/bin/env -S uv run --frozen python
"""Trip page: turn one trip file into one self-contained HTML page for family to read.

    scripts/trip_page.py trips/2027-03-lisboa.md          writes trips/2027-03-lisboa.html
    scripts/trip_page.py <trip.md> --out /some/dir/x.html  writes there instead

The trip file is the source of truth; the page is regenerated from it and never edited. The
same trip file always gives the same bytes: nothing here reads the clock or the network.

Three steps, in this order:

1. parse   the sections the page uses ("Basics", "Day by day", "Flights", "Lodging",
           "Budget", "Open questions"). Every other section is never read into the page.
2. screen  every text and link against the privacy rules. A hit is left out and listed in
           the run report: the control fails closed.
3. render  the screened trip, and nothing else, as HTML with inline CSS and inline SVG.

The page loads nothing when it opens: no script, image, font or stylesheet, and a
Content-Security-Policy that makes the browser refuse one. Links are plain anchors.

The output is written only where git ignores it (trips/), or outside the repo.
Standard library only.
"""

import argparse
import html
import re
import subprocess
import sys
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher
from enum import StrEnum
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

# --------------------------------------------------------------------------------------
# The trip file's structure (it is written in English; the free text in it is Spanish)
# --------------------------------------------------------------------------------------

SECTION_BASICS = "Basics"
SECTION_DAYS = "Day by day"
SECTION_BUDGET = "Budget"
SECTION_QUESTIONS = "Open questions"
COMPARED_SECTIONS = {"Flights": "Vuelos", "Lodging": "Alojamiento"}

# The fields of "Basics" that a script reads. The others are for the owner.
FIELD_DATES, FIELD_TRAVELLERS = "Dates", "Travellers"
FIELD_DESTINATION = "Wanderlog destination"  # read by scripts/wanderlog_sync.py
BASIC_FIELDS = (FIELD_DATES, FIELD_TRAVELLERS, FIELD_DESTINATION)

# A decision with one of these values is still open.
OPEN_DECISIONS = {"", "open", "abierta", "abierto", "a definir"}

# Columns of a comparison table that get their own place on an option card.
COL_PRICE, COL_SOURCE, COL_SEARCHED, COL_LINK, COL_VERDICT = (
    "Price",
    "Source",
    "Searched",
    "Link",
    "Verdict",
)
SPECIAL_COLUMNS = {COL_PRICE, COL_SOURCE, COL_SEARCHED, COL_LINK, COL_VERDICT}
# Columns read only by scripts/trip_site.py: the title and the conditions an option gets on the
# trip site, and the id a vote on the site points at. This page never reads them: `parse`
# removes them before anything else sees a row.
COL_PAGE, COL_PAGE_NOTE, COL_PAGE_ID = "Page", "Page note", "Page id"
SITE_COLUMNS = frozenset({COL_PAGE, COL_PAGE_NOTE, COL_PAGE_ID})


class Kind(StrEnum):
    FLIGHT = "flight"
    LODGING = "lodging"
    CAR = "car"
    TRAIN = "train"
    BUS = "bus"
    FERRY = "ferry"
    ACTIVITY = "activity"
    OTHER = "other"


class Sub(StrEnum):
    """The sub-lines a day item can carry."""

    PRICE = "price"
    LINK = "link"
    NOTE = "note"
    # The name of the place as a map knows it. Read by scripts/wanderlog_sync.py; the page
    # does not show it.
    PLACE = "place"
    # On a `lodging` item: the day the traveller leaves it, yyyy-mm-dd. Read by
    # scripts/wanderlog_sync.py; the page does not show it.
    CHECKOUT = "checkout"


# Spanish label and icon (the inside of a 24x24 stroked <svg>) for each kind.
KINDS: dict[Kind, tuple[str, str]] = {
    Kind.FLIGHT: (
        "Vuelo",
        '<path d="M12 2.5v19M12 9l-9 5v2l9-3M12 9l9 5v2l-9-3M12 18l-3 2v1.5l3-1 3 1V20z"/>',
    ),
    Kind.LODGING: (
        "Alojamiento",
        '<path d="M3 6v13M3 15h18v4M11 15v-5h7a3 3 0 0 1 3 3v2"/>'
        '<circle cx="7" cy="11.5" r="1.7"/>',
    ),
    Kind.CAR: (
        "Auto",
        '<path d="M4 16.5H3v-3.5l2-1 2-4h8.5l3 4 2.5 1v3.5h-1M8.5 16.5h7M6 12h12"/>'
        '<circle cx="6.5" cy="16.5" r="2"/><circle cx="17.5" cy="16.5" r="2"/>',
    ),
    Kind.TRAIN: (
        "Tren",
        '<rect x="6" y="3" width="12" height="14" rx="3"/>'
        '<path d="M6 10.5h12M9.5 17l-2 4M14.5 17l2 4"/>'
        '<circle cx="9.5" cy="13.7" r=".6"/><circle cx="14.5" cy="13.7" r=".6"/>',
    ),
    Kind.BUS: (
        "Ómnibus",
        '<rect x="3.5" y="5" width="17" height="12" rx="2"/><path d="M3.5 11h17M9 5v6M15 5v6"/>'
        '<circle cx="7.5" cy="18.5" r="1.5"/><circle cx="16.5" cy="18.5" r="1.5"/>',
    ),
    Kind.FERRY: (
        "Barco",
        '<path d="M3 13h18l-2.5 5h-13zM7 13V8.5h10V13M12 8.5V4.5M2.5 21.5c1.6-1 3.2-1 4.8 0s3.2 1 '
        '4.7 0 3.2-1 4.8 0 3.1 1 4.7 0"/>',
    ),
    Kind.ACTIVITY: (
        "Actividad",
        '<path d="M12 3l2.7 5.6 6.1.8-4.5 4.3 1.1 6.1-5.4-2.9-5.4 2.9 1.1-6.1L3.2 9.4l6.1-.8z"/>',
    ),
    Kind.OTHER: ("", '<circle cx="12" cy="12" r="4"/>'),
}

MONTHS = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)
WEEKDAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")

# Currency codes an amount may be written with. An amount next to one of these is a price,
# so its digits are not read as a document or card number.
CURRENCIES = [
    "USD",
    "EUR",
    "UYU",
    "ARS",
    "BRL",
    "CLP",
    "COP",
    "PEN",
    "MXN",
    "PYG",
    "BOB",
    "GBP",
    "CHF",
    "JPY",
    "CAD",
    "AUD",
    "NZD",
    "SEK",
    "NOK",
    "DKK",
    "PLN",
    "CZK",
    "HUF",
    "RON",
    "BGN",
    "ISK",
    "TRY",
    "ZAR",
    "CNY",
    "INR",
    "KRW",
    "THB",
    "ILS",
    "MAD",
    "HKD",
    "SGD",
    "IDR",
    "MYR",
    "PHP",
]

# --------------------------------------------------------------------------------------
# Parsed trip
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Line:
    """A piece of text from the trip file and the line it came from."""

    text: str
    number: int


# Keyword-only, and no field has a default: two values cannot change places, and a new field
# left out of a constructor (`screen`'s above all) is a type error.
@dataclass(frozen=True, slots=True, kw_only=True)
class Item:
    line: int
    start: str
    end: str
    kind: Kind
    title: str
    price: Line | None
    link: Line | None
    notes: tuple[Line, ...]
    place: Line | None
    checkout: Line | None


@dataclass(frozen=True, slots=True)
class Day:
    line: int
    number: str
    when: date | None
    label: str
    items: tuple[Item, ...]


@dataclass(frozen=True, slots=True)
class Option:
    line: int
    cells: dict[str, str]


@dataclass(frozen=True, slots=True)
class Comparison:
    label: str
    options: tuple[Option, ...]


@dataclass(frozen=True, slots=True)
class TripDates:
    """The trip's first and last day, or its only date."""

    start: date
    end: date | None


@dataclass(frozen=True, slots=True)
class Trip:
    title: Line
    updated: Line
    dates: Line  # as written
    when: TripDates | None  # what `dates` says, if it is understood
    travellers: Line
    total: Line
    days: tuple[Day, ...]
    comparisons: tuple[Comparison, ...]
    questions: tuple[Line, ...]


@dataclass(slots=True)
class Report:
    """What the run left out for privacy, and what else the owner should know."""

    omitted: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    # Kept text the owner should look at before sharing (a traveller's name). Only
    # scripts/trip_site.py writes here, so the page's report is unchanged.
    warnings: list[str] = field(default_factory=list)

    def omit(self, line: int, what: str, reason: str) -> None:
        self.omitted.append(f"line {line}: {what}: {reason}")

    def note(self, line: int, message: str) -> None:
        self.notes.append(f"line {line}: {message}" if line else message)

    def warn(self, line: int, message: str) -> None:
        self.warnings.append(f"line {line}: {message}")

    def text(self) -> str:
        out = []
        if self.omitted:
            out.append(f"Left out for privacy ({len(self.omitted)}):")
            out += [f"  {entry}" for entry in self.omitted]
        else:
            out.append("Left out for privacy: nothing.")
        if self.notes:
            out.append(f"Notes ({len(self.notes)}):")
            out += [f"  {entry}" for entry in self.notes]
        if self.warnings:
            out.append(f"Check before sharing ({len(self.warnings)}):")
            out += [f"  {entry}" for entry in self.warnings]
        return "\n".join(out)


# --------------------------------------------------------------------------------------
# Parse
# --------------------------------------------------------------------------------------

PLACEHOLDER = re.compile(r"<[A-Za-z][^<>]*>")
HEADING2 = re.compile(r"^##\s+(.*?)\s*$")
HEADING3 = re.compile(r"^###\s+(.*?)\s*$")
DAY_HEADING = re.compile(r"^###\s+(?:Day|Día|Dia)\s+(\d+)\s*(?:,\s*(.*?))?\s*$", re.IGNORECASE)
BASIC = re.compile(r"^- \*\*(.+?):\*\*\s*(.*)$")
# The start of a "Basics" field written another way: another bullet or none, the colon outside
# the bold, no bold.
BASIC_LOOSE = re.compile(
    r"^\s*(?:(?:[-+*>]|\d+[.)])\s*)*[*_`]*\s*(?P<name>[^\W\d_][^:=*_`]*?)\s*(?:[*_`]|[:=])"
)
ITEM = re.compile(r"^- (.*)$")
SUB_LINE = re.compile(r"^\s{2,}- (.*)$")
SUB_KEYED = re.compile(r"^([A-Za-z]+):\s*(.*)$")
ITEM_HEAD = re.compile(
    r"^(?:(\d{1,2}:\d{2})(?:\s*-\s*(\d{1,2}:\d{2}))?\s+)?(?:\[([^\]]*)\]\s*)?(.*)$"
)
DECISION = re.compile(r"^\*\*Decision:\*\*\s*(.*)$")
OPEN_QUESTION = re.compile(r"^- \[ \]\s+(.*)$")
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
URL = re.compile(r"https?://[^\s<>\"')\]]+")
# A markdown link's address may hold one level of parentheses: .../wiki/Sintra_(Portugal).
LINK_TARGET = r"(?:\([^()\s]*\)|[^)\s])+"
MD_LINK = re.compile(rf"\[([^\]]*)\]\(({LINK_TARGET})\)")


def clean(text: str) -> str:
    """The text, or nothing if it is still a placeholder from the template."""
    text = text.strip()
    return "" if PLACEHOLDER.search(text) else text


def fold(text: str) -> str:
    """Lowercase without accents, for matching names and making ids."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


# How alike two names must be for one to be a typo of the other: "Links" and "Link", "Travelers"
# and "Travellers", but not "Place" and "Page".
ALIKE = 0.8


def closest(written: str, names: Iterable[str]) -> str | None:
    """The one of `names` that `written` is, but for capitals, accents or a typo."""

    def likeness(name: str) -> float:
        return SequenceMatcher(None, fold(written.strip()), fold(name)).ratio()

    best = max(names, key=likeness, default=None)
    return best if best is not None and likeness(best) >= ALIKE else None


def sections(lines: list[str]) -> dict[str, list[Line]]:
    found: dict[str, list[Line]] = {}
    current: list[Line] | None = None
    for number, raw in enumerate(lines, start=1):
        heading = HEADING2.match(raw)
        if heading:
            current = found.setdefault(heading.group(1), [])
        elif current is not None:
            current.append(Line(raw.rstrip("\n"), number))
    return found


def parse_date(text: str) -> date | None:
    match = ISO_DATE.search(text)
    if not match:
        return None
    try:
        return date.fromisoformat(match.group())
    except ValueError:
        return None


BRACKETS = re.compile(r"\([^()]*\)")


def read_dates(written: Line, report: Report) -> TripDates | None:
    """The one reader of the `Dates` line: one date, or two in order. A remark in brackets is not
    read, so it can hold a date. Anything else is reported and gives nothing; a line that is
    empty or a placeholder gives nothing."""
    if not written.text:
        return None
    text, removed = written.text, 1
    while removed:
        text, removed = BRACKETS.subn(" ", text)
    text, _, unclosed = text.partition("(")
    found = ISO_DATE.findall(text)
    dates = [day for raw in found if (day := parse_date(raw))]
    if ISO_DATE.search(unclosed):
        wrong = "has a bracket that is not closed, with a date after it"
    elif not found:
        wrong = "holds no yyyy-mm-dd date"
    elif len(dates) < len(found):
        wrong = "holds a date that does not exist"
    elif len(dates) > 2:
        wrong = "holds more than two dates outside brackets"
    elif dates[-1] < dates[0]:
        wrong = "ends before it starts"
    else:
        return TripDates(dates[0], dates[1] if len(dates) == 2 else None)
    report.note(
        written.number,
        f"Dates {wrong}, so it is not understood: the offline page shows it as written, the "
        "trip site shows no dates and Wanderlog is not synced. Write '<from> to <to>', with any "
        "remark in brackets",
    )
    return None


def check_days(days: tuple[Day, ...], when: TripDates | None, report: Report) -> None:
    """Report each day outside the trip. With no range to compare with, there is none."""
    if when is None or when.end is None:
        return
    for day in days:
        if day.when and not when.start <= day.when <= when.end:
            report.note(day.line, "this day is outside the trip's dates: check both")


class FieldFault(StrEnum):
    MISSING = "missing"
    MISTYPED = "mistyped"
    REPEATED = "repeated"


@dataclass(frozen=True, slots=True)
class FieldProblem:
    """What is wrong with a field of "Basics". It holds no text of the file."""

    field: str
    fault: FieldFault
    line: int  # 0: the field is not in the file
    others: tuple[int, ...] = ()  # repeated: the other lines it is on

    def __str__(self) -> str:
        if self.fault is FieldFault.MISSING:
            return f"no '- **{self.field}:** ...' line under '## {SECTION_BASICS}'"
        if self.fault is FieldFault.MISTYPED:
            return (
                f"not read: it looks like the '{self.field}' field, which is written "
                f"'- **{self.field}:** ...'"
            )
        lines = "line" if len(self.others) == 1 else "lines"
        return (
            f"'{self.field}' is under '## {SECTION_BASICS}' more than once "
            f"(also on {lines} {', '.join(map(str, self.others))})"
        )


@dataclass(frozen=True, slots=True)
class Basics:
    """The fields of "Basics" a script reads: every readable line of each, in file order, and
    what is wrong with them. Which line counts, and where a problem is said, is the reader's."""

    fields: dict[str, tuple[Line, ...]]
    problems: tuple[FieldProblem, ...]

    def problem(self, name: str) -> FieldProblem | None:
        """The field's first problem, the one the owner fixes first."""
        return next((problem for problem in self.problems if problem.field == name), None)

    def last(self, name: str) -> Line:
        lines = self.fields[name]
        return lines[-1] if lines else Line("", 0)

    def note(self, name: str, used: str, report: Report) -> None:
        """The field's problem as a note; `used` says which line of a repeated one counts."""
        for problem in self.problems:
            if problem.field == name:
                repeated = problem.fault is FieldFault.REPEATED
                report.note(
                    problem.line, f"{problem}: the {used} one is used" if repeated else str(problem)
                )


def read_basics(parts: dict[str, list[Line]]) -> Basics:
    """The one reader of "Basics". A field still holding its `<placeholder>` is read as empty,
    not as missing. `Wanderlog destination` is optional, and read in any case."""
    found: dict[str, list[Line]] = {name: [] for name in BASIC_FIELDS}
    problems = []
    for line in parts.get(SECTION_BASICS, []):
        match = BASIC.match(line.text)
        name = match.group(1) if match else ""
        if name.strip().lower() == FIELD_DESTINATION.lower():
            name = FIELD_DESTINATION
        if match and name in found:
            found[name].append(Line(clean(match.group(2)), line.number))
        elif loose := BASIC_LOOSE.match(line.text):
            meant = closest(loose.group("name"), BASIC_FIELDS)
            if meant:
                problems.append(FieldProblem(meant, FieldFault.MISTYPED, line.number))
    mistyped = {problem.field for problem in problems}
    for name, lines in found.items():
        if len(lines) > 1:
            *others, last = (line.number for line in lines)
            problems.append(FieldProblem(name, FieldFault.REPEATED, last, tuple(others)))
        elif not lines and name not in mistyped and name != FIELD_DESTINATION:
            problems.append(FieldProblem(name, FieldFault.MISSING, 0))
    return Basics({name: tuple(lines) for name, lines in found.items()}, tuple(problems))


def parse_table(body: list[Line]) -> list[Option]:
    """The rows of every table in `body`, each read with its own header row."""
    tables: list[list[Line]] = [[]]
    for line in body:
        if line.text.lstrip().startswith("|"):
            tables[-1].append(line)
        elif tables[-1]:
            tables.append([])

    def cells(line: Line) -> list[str]:
        return [cell.strip() for cell in line.text.strip().strip("|").split("|")]

    options = []
    for rows in tables:
        if len(rows) < 3:
            continue
        header = cells(rows[0])
        for row in rows[2:]:
            values = dict(zip(header, (clean(cell) for cell in cells(row)), strict=False))
            if any(values.values()):
                options.append(Option(row.number, values))
    return options


def parse_subsections(body: list[Line]) -> list[tuple[Line, list[Line]]]:
    """The `###` subsections of a section's body: each heading (its text and line) and the
    lines under it. Lines before the first heading are not returned."""
    found: list[tuple[Line, list[Line]]] = []
    for line in body:
        heading = HEADING3.match(line.text)
        if heading:
            found.append((Line(heading.group(1), line.number), []))
        elif found:
            found[-1][1].append(line)
    return found


def without_site_columns(options: list[Option]) -> list[Option]:
    """The options with the trip site's columns removed, and the rows left empty dropped."""
    kept = []
    for option in options:
        cells = {name: value for name, value in option.cells.items() if name not in SITE_COLUMNS}
        if any(cells.values()):
            kept.append(Option(option.line, cells))
    return kept


def parse_item(line: Line, subs: list[Line], report: Report) -> Item | None:
    # Every part of ITEM_HEAD is optional, so it matches any line.
    start, end, kind_text, title = re.match(ITEM_HEAD, line.text).groups()  # type: ignore[union-attr]
    title = title.strip()
    if not title or PLACEHOLDER.search(line.text):
        return None
    kind = Kind.OTHER
    if kind_text is None:
        report.note(line.number, "no [kind] on this item, shown with the neutral icon")
    else:
        try:
            kind = Kind(kind_text.strip().lower())
        except ValueError:
            report.note(line.number, f"unknown kind [{kind_text}], shown with the neutral icon")
    price = link = place = checkout = None
    notes = []
    for sub in subs:
        keyed = SUB_KEYED.match(sub.text)
        if not keyed:
            notes.append(sub)
            continue
        value = Line(keyed.group(2).strip(), sub.number)
        try:
            key = Sub(keyed.group(1).lower())
        except ValueError:
            report.note(sub.number, f"unknown sub-line '{keyed.group(1)}:', not shown")
            continue
        if not clean(value.text):
            continue
        if key is Sub.PRICE:
            price = value
        elif key is Sub.LINK:
            link = value
        elif key is Sub.PLACE:
            place = value
        elif key is Sub.CHECKOUT:
            checkout = value
        else:
            notes.append(value)
    return Item(
        line=line.number,
        start=start or "",
        end=end or "",
        kind=kind,
        title=title,
        price=price,
        link=link,
        notes=tuple(notes),
        place=place,
        checkout=checkout,
    )


def parse_days(body: list[Line], report: Report) -> tuple[Day, ...]:
    days: list[Day] = []
    heading: tuple[int, str, str] | None = None
    items: list[Item] = []
    pending: tuple[Line, list[Line]] | None = None

    def close_item() -> None:
        nonlocal pending
        if pending:
            item = parse_item(pending[0], pending[1], report)
            if item:
                items.append(item)
        pending = None

    def close_day() -> None:
        nonlocal items
        close_item()
        if heading and items:
            number, day_number, label = heading
            when = parse_date(label)
            if when is None and ISO_DATE.search(label):
                report.note(number, "this day's date does not exist: the day is shown with no date")
            days.append(Day(number, day_number, when, "" if when else clean(label), tuple(items)))
        items = []

    for line in body:
        day = DAY_HEADING.match(line.text)
        if day:
            close_day()
            heading = (line.number, day.group(1), day.group(2) or "")
            continue
        if heading is None:
            continue
        sub = SUB_LINE.match(line.text)
        if sub and pending:
            pending[1].append(Line(sub.group(1).strip(), line.number))
            continue
        item = ITEM.match(line.text)
        if item:
            close_item()
            pending = (Line(item.group(1).strip(), line.number), [])
    close_day()
    return tuple(days)


def parse(text: str, report: Report) -> Trip:
    lines = text.splitlines()
    parts = sections(lines)

    title = updated = Line("", 0)
    for number, raw in enumerate(lines, start=1):
        if raw.startswith("## "):
            break
        if raw.startswith("# ") and not title.text:
            title = Line(clean(raw[2:].split(",")[0]), number)
        if raw.startswith("Last updated:"):
            updated = Line(clean(raw.split(":", 1)[1]), number)

    basics = read_basics(parts)
    basics.note(FIELD_DATES, "last", report)

    total = Line("", 0)
    for option in parse_table(parts.get(SECTION_BUDGET, [])):
        if option.cells.get("Item", "").strip("* ").lower() == "total":
            total = Line(option.cells.get("Estimate", "").strip("* "), option.line)

    comparisons = []
    for name, label in COMPARED_SECTIONS.items():
        body = parts.get(name, [])
        decision = ""
        for line in body:
            match = DECISION.match(line.text)
            if match:
                decision = clean(match.group(1))
        if name in parts and decision.strip(" .").lower() in OPEN_DECISIONS:
            comparisons.append(Comparison(label, tuple(without_site_columns(parse_table(body)))))

    questions = []
    for line in parts.get(SECTION_QUESTIONS, []):
        match = OPEN_QUESTION.match(line.text)
        if match and clean(match.group(1)):
            questions.append(Line(match.group(1).strip(), line.number))

    dates = basics.last(FIELD_DATES)
    when = read_dates(dates, report)
    days = parse_days(parts.get(SECTION_DAYS, []), report)
    check_days(days, when, report)

    return Trip(
        title=title,
        updated=updated,
        dates=dates,
        when=when,
        travellers=basics.last(FIELD_TRAVELLERS),
        total=total,
        days=days,
        comparisons=tuple(comparisons),
        questions=tuple(questions),
    )


# --------------------------------------------------------------------------------------
# Screen: the privacy rules. Each rule is a name, the reason the report gives, and a test.
# --------------------------------------------------------------------------------------

_CUR = "|".join(CURRENCIES)
MONEY = re.compile(rf"(?:\b\d[\d.,]*\s?(?:{_CUR})\b|\b(?:{_CUR})\s?\d[\d.,]*|[$€£]\s?\d[\d.,]*)")
DIGIT_RUN = re.compile(r"\d(?:[ .\-]?\d){6,}")
UPPER_TOKEN = re.compile(r"(?<![A-Za-z0-9])[A-Z0-9]{6,}(?![A-Za-z0-9])")
# Words in capitals that are not booking codes. No rule on the shape of a word can tell PRUEBA
# from an all-letter code such as KXPLMB, so each word is named here, whole, once it has been
# seen dropped. Any other 6-letter word in capitals (NAPOLI) is still dropped and reported.
NOT_CODES = frozenset({"PRUEBA", "BORRAR"})
FLIGHT_NUMBER = re.compile(r"(?=[A-Z0-9]{0,1}[A-Z])[A-Z0-9]{2}\d{1,4}[A-Z]?")
ID_TOKEN = re.compile(r"[A-Za-z0-9]{5,}")
IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")

DOCUMENT_WORDS = re.compile(
    r"\b(?:pasaportes?|passports?|dni|c[eé]dula|documento|document|licencia|carn[eé]t?)\b|\bID\b"
    r"|\bC\.I\.",
    re.IGNORECASE,
)
BIRTH_WORDS = re.compile(r"\b(?:nacimiento|naci[oó]|born|birth|dob)\b", re.IGNORECASE)
PAYMENT_WORDS = re.compile(r"\b(?:tarjeta|card|cvv|cvc|cbu|iban|cuenta)\b", re.IGNORECASE)
BOOKING_WORDS = re.compile(
    r"\b(?:pnr|localizador|record locator|e-?ticket|confirmation"
    r"|c[oó]digo de (?:reserva|confirmaci[oó]n)|n[uú]mero de (?:reserva|confirmaci[oó]n)"
    r"|reserva n[º°o.]|booking (?:ref|reference|code|number))",
    re.IGNORECASE,
)
ADDRESS_WORDS = re.compile(r"\b(?:domicilio|direcci[oó]n|address)\b", re.IGNORECASE)
STREET = re.compile(
    r"(?:\b(?:calle|av\.|avda\.?|avenida|bulevar|bvar\.?|rambla|pasaje|rua|travessa|praça"
    r"|street|road|avenue|boulevard|blvd\.?|rue|strasse|straße|piazza|viale)|\bc/)"
    r"\s*[^,;()\d]{1,40}?,?\s*(?:n[º°o]\.?\s*)?\d{1,5}\b"
    r"|\b\d{1,5}\s+(?:[A-Za-z]+\s){1,3}(?:street|st\.?|road|rd\.?|avenue|ave\.?|lane|drive)\b",
    re.IGNORECASE,
)

# A link whose query string names one of these carries a booking or a person, not a search.
LINK_PARAMETER_WORDS = (
    "pnr",
    "booking",
    "confirmation",
    "reserva",
    "locator",
    "lastname",
    "last_name",
    "surname",
    "apellido",
    "email",
    "token",
)


def _numbers_only(text: str) -> str:
    """The text without the numbers that are known to be harmless: dates and prices."""
    return MONEY.sub(" ", ISO_DATE.sub(" ", text))


def _has_id_token(text: str) -> bool:
    return any(
        sum(char.isdigit() for char in token) >= 4
        for token in ID_TOKEN.findall(_numbers_only(text))
    )


def _booking_shaped(text: str) -> bool:
    for token in UPPER_TOKEN.findall(text):
        if token.isdigit() or token in NOT_CODES or FLIGHT_NUMBER.fullmatch(token):
            continue
        if not token.isalpha() or len(token) == 6:
            return True
    return False


@dataclass(frozen=True, slots=True)
class Rule:
    name: str
    reason: str
    hit: Callable[[str], bool]


TEXT_RULES: tuple[Rule, ...] = (
    Rule(
        "document",
        "looks like a document or ID number",
        lambda t: bool(DOCUMENT_WORDS.search(t)) and _has_id_token(t),
    ),
    Rule(
        "birth",
        "looks like a date of birth",
        lambda t: bool(BIRTH_WORDS.search(t)) and any(char.isdigit() for char in t),
    ),
    Rule(
        "payment",
        "looks like payment details",
        lambda t: bool(IBAN.search(t)) or (bool(PAYMENT_WORDS.search(t)) and _has_id_token(t)),
    ),
    Rule(
        "long-number",
        "has a long number (document, card or phone)",
        lambda t: bool(DIGIT_RUN.search(_numbers_only(t))),
    ),
    Rule(
        "booking-word",
        "mentions a booking reference",
        lambda t: bool(BOOKING_WORDS.search(t)),
    ),
    Rule(
        "booking-code",
        "has a code shaped like a booking reference (a word in capitals also looks like one)",
        _booking_shaped,
    ),
    Rule(
        "address",
        "looks like a street address",
        lambda t: bool(ADDRESS_WORDS.search(t) or STREET.search(t)),
    ),
)


def _bad_scheme(url: str) -> bool:
    try:
        return urlsplit(url).scheme.lower() not in ("http", "https") or not urlsplit(url).netloc
    except ValueError:
        return True


def _personal_parameter(url: str) -> bool:
    names = [name.lower() for name, _ in parse_qsl(urlsplit(url).query, keep_blank_values=True)]
    return any(word in name for name in names for word in LINK_PARAMETER_WORDS)


# Links carry long ids in their path (a listing, a search), so the text rules do not apply.
LINK_RULES: tuple[Rule, ...] = (
    Rule("link-scheme", "the link is not a plain http(s) address", _bad_scheme),
    Rule(
        "link-parameter",
        "the link carries a booking or personal parameter",
        lambda url: not _bad_scheme(url) and _personal_parameter(url),
    ),
)


def link_reason(url: str) -> str | None:
    return next((rule.reason for rule in LINK_RULES if rule.hit(url)), None)


def text_reason(text: str) -> str | None:
    """Why this text must be left out, or None. Links inside it are judged as links."""
    urls = [match.group(2) for match in MD_LINK.finditer(text)]
    rest = MD_LINK.sub(lambda match: f" {match.group(1)} ", text)
    urls += URL.findall(rest)
    rest = URL.sub(" ", rest)
    for url in urls:
        reason = link_reason(url)
        if reason:
            return reason
    return next((rule.reason for rule in TEXT_RULES if rule.hit(rest)), None)


def link_label(text: str) -> str | None:
    """The text of a link field written as a markdown link, or None for a bare address."""
    markdown = MD_LINK.search(text)
    return markdown.group(1).strip() if markdown else None


def first_url(text: str) -> str:
    """The address in a link field: a bare URL or a markdown link. Else the text itself."""
    markdown = MD_LINK.search(text)
    if markdown:
        return markdown.group(2)
    bare = URL.search(text)
    return bare.group() if bare else text.strip()


@dataclass(frozen=True, slots=True)
class Screened:
    """A trip that went through the privacy rules. The only thing `render` accepts."""

    trip: Trip


def screen_text(value: Line, what: str, report: Report) -> Line | None:
    """The text if it passes the rules; else None, and the report says `what` was dropped."""
    reason = text_reason(value.text)
    if reason:
        report.omit(value.number, what, reason)
        return None
    return value


def screen_link(value: Line, what: str, report: Report) -> Line | None:
    """The address of a link field if it passes the link rules; else None, reported."""
    url = first_url(value.text)
    reason = link_reason(url)
    if reason:
        report.omit(value.number, what, reason)
        return None
    return Line(url, value.number)


def screen(trip: Trip, report: Report) -> Screened:
    def header(value: Line, name: str) -> Line:
        kept = screen_text(value, f"header field '{name}' dropped", report)
        return kept or Line("", value.number)

    def sub_text(value: Line | None, name: str) -> Line | None:
        if value is None:
            return None
        return screen_text(value, f"'{name}' sub-line dropped, its item stays", report)

    def sub_link(value: Line | None) -> Line | None:
        if value is None:
            return None
        return screen_link(value, "'link' sub-line dropped, its item stays", report)

    def item(original: Item) -> Item | None:
        reason = text_reason(original.title)
        if reason:
            report.omit(original.line, "whole item dropped (the hit is in the item line)", reason)
            return None
        notes = tuple(n for n in (sub_text(note, "note") for note in original.notes) if n)
        return Item(
            line=original.line,
            start=original.start,
            end=original.end,
            kind=original.kind,
            title=original.title,
            price=sub_text(original.price, "price"),
            link=sub_link(original.link),
            notes=notes,
            place=sub_text(original.place, "place"),
            checkout=sub_text(original.checkout, "checkout"),
        )

    def option(original: Option) -> Option | None:
        cells = dict(original.cells)
        link = cells.get(COL_LINK, "")
        if link:
            url = first_url(link)
            reason = link_reason(url)
            if reason:
                report.omit(original.line, "link of this option dropped, the option stays", reason)
                url = ""
            cells[COL_LINK] = url
        for name, value in cells.items():
            reason = None if name == COL_LINK else text_reason(value)
            if reason:
                report.omit(original.line, f"whole option dropped (the hit is in '{name}')", reason)
                return None
        return Option(original.line, cells)

    days = []
    for day in trip.days:
        label = day.label
        reason = text_reason(label)
        if reason:
            report.omit(day.line, "day heading text dropped, the day stays", reason)
            label = ""
        kept = tuple(i for i in (item(original) for original in day.items) if i)
        if kept:
            days.append(Day(day.line, day.number, day.when, label, kept))

    comparisons = tuple(
        Comparison(c.label, tuple(o for o in (option(original) for original in c.options) if o))
        for c in trip.comparisons
    )

    questions = [
        kept
        for question in trip.questions
        if (kept := screen_text(question, "open question dropped", report))
    ]

    dates = header(trip.dates, "Dates")
    return Screened(
        Trip(
            title=header(trip.title, "title"),
            updated=header(trip.updated, "Last updated"),
            dates=dates,
            # A line that is left out takes the dates read from it.
            when=trip.when if dates.text else None,
            travellers=header(trip.travellers, "Travellers"),
            total=header(trip.total, "Budget total"),
            days=tuple(days),
            comparisons=comparisons,
            questions=tuple(questions),
        )
    )


# --------------------------------------------------------------------------------------
# Words and numbers for the reader
# --------------------------------------------------------------------------------------

PRICE_LINE = re.compile(
    r"^(?P<amount>.+?)\s*\((?P<source>[^,()]+),\s*"
    r"(?:searched|read|buscado(?: el)?|le[ií]do(?: el)?)\s+(?P<date>\d{4}-\d{2}-\d{2})\)\s*$",
    re.IGNORECASE,
)
# The two other price lines CLAUDE.md prescribes, exactly as it writes them: a price the owner
# read on Booking.com, and a fuel price, whose search date is the day it was read. The offline
# page shows both as written.
OWNER_PRICE_LINE = re.compile(
    r"^(?P<amount>.+?)\s*\((?P<source>Booking\.com),\s*read by the owner,\s*"
    r"(?P<date>\d{4}-\d{2}-\d{2})\)\s*$",
    re.IGNORECASE,
)
FUEL_PRICE_LINE = re.compile(
    r"^(?P<amount>.+?)\s*\((?P<source>MIMIT open data),\s*"
    r"prices of\s+\d{4}-\d{2}-\d{2}\s+at\s+08:00,\s*read\s+(?P<date>\d{4}-\d{2}-\d{2})\)\s*$",
    re.IGNORECASE,
)
AMOUNT = re.compile(rf"^(?P<number>\d[\d.,]*)\s*(?P<currency>{_CUR})\b")
SEPARATORS = re.compile(r"[;:(]")
PARTY_SPLIT = re.compile(r",|\by\b|\be\b|\band\b")
# The numbers `Travellers` may spell out; a count or an age is one of these or digits.
NUMBER_WORDS = {
    "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
    "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
}  # fmt: skip
NUMBER = rf"(?:\d+|\b(?:{'|'.join(NUMBER_WORDS)})\b)"
ANY_NUMBER = re.compile(NUMBER, re.IGNORECASE)
# Words for people in `Travellers`. The first count one kind of traveller. The second count the
# whole party, so they may include the others. The third name a group of unstated size.
PERSON_WORDS = (
    r"adult[oa]s?|adults?|niñ[oa]s?|nen[ea]s?|chic[oa]s?|hij[oa]s?|menor(?:es)?|adolescentes?|"
    r"beb[eé]s?|infantes?|child(?:ren)?|kids?|bab(?:y|ies)|infants?|teen(?:ager)?s?"
)
PARTY_TOTAL_WORDS = r"personas?|viajer[oa]s?|pasajer[oa]s?|people|persons?|travell?ers?"
GROUP_WORDS = r"familias?|parejas?|family|families|couples?"
PEOPLE_WORD = re.compile(
    rf"\b(?:{PERSON_WORDS}|{PARTY_TOTAL_WORDS}|{GROUP_WORDS})\b", re.IGNORECASE
)
# One part of a counted party: '2 adultos', '1 niña de 8 años', '4 personas'.
COUNTED_PART = re.compile(
    rf"({NUMBER})\s+(?:{PERSON_WORDS}|(?P<total>{PARTY_TOTAL_WORDS}))"
    rf"(?:\s+de\s+{NUMBER}\s+años?)?",
    re.IGNORECASE,
)


def match_price(text: str) -> re.Match[str] | None:
    """A price line's `amount`, `source` and `date`, in any of the forms CLAUDE.md prescribes."""
    return PRICE_LINE.match(text) or OWNER_PRICE_LINE.match(text) or FUEL_PRICE_LINE.match(text)


def long_date(day: date, year: bool = True) -> str:
    text = f"{day.day} de {MONTHS[day.month - 1]}"
    return f"{text} de {day.year}" if year else text


def short_date(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1][:3]} {day.year}"


def date_range(when: TripDates) -> str:
    """The trip's dates as '12 al 20 de marzo de 2027'."""
    start, end = when.start, when.end
    if end is None:
        return long_date(start)
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day} al {long_date(end)}"
    return f"{long_date(start, year=start.year != end.year)} al {long_date(end)}"


def parse_number(text: str) -> float | None:
    """A written amount as a number: 2400, 2.400, 2,400 or 2400.50. Anything unclear: None."""
    if re.fullmatch(r"\d+", text):
        return float(text)
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", text):
        return float(re.sub(r"[.,]", "", text))
    if re.fullmatch(r"\d+[.,]\d{1,2}", text):
        return float(text.replace(",", "."))
    return None


def number_value(text: str) -> int:
    """Digits, or one of `NUMBER_WORDS`, as a number."""
    return NUMBER_WORDS.get(text.casefold()) or int(text)


def traveller_count(text: str) -> int:
    """How many people travel, or 0 when the text does not say it clearly.

    A number is digits or a word from `un` to `diez`. Read before the first `;`, `:` or `(`:
    a bare number, or parts such as `2 adultos` and `una niña de 8 años`. A count of the whole
    party (`4 personas`) stands only on its own. Names are counted when the text holds no such
    number and no word for people.
    """
    head = SEPARATORS.split(text, maxsplit=1)[0].strip(" .")
    if ANY_NUMBER.fullmatch(head):
        return number_value(head)
    if not ANY_NUMBER.search(head) and not PEOPLE_WORD.search(head):
        if ANY_NUMBER.search(text) or PEOPLE_WORD.search(text):
            return 0
        return len([name for name in PARTY_SPLIT.split(text) if name.strip()])
    parts = [part.strip(" .") for part in PARTY_SPLIT.split(head) if part.strip(" .")]
    counted = [match for part in parts if (match := COUNTED_PART.fullmatch(part))]
    if len(counted) != len(parts) or (len(parts) > 1 and any(m["total"] for m in counted)):
        return 0
    return sum(number_value(match[1]) for match in counted)


def read_total(total: str) -> tuple[float, str] | None:
    """The amount and currency of a budget total such as '2400 USD', or None if unclear."""
    match = AMOUNT.match(total.strip())
    if not match or match.end() != len(total.strip()):
        return None
    number = parse_number(match.group("number"))
    return None if number is None else (number, match.group("currency"))


def per_person(total: str, travellers: str) -> str:
    """'800 USD' from the budget total and the travellers, or nothing if either is unclear."""
    amount = read_total(total)
    count = traveller_count(travellers)
    if amount is None or count <= 0:
        return ""
    number, currency = amount
    each = f"{round(number / count):,}".replace(",", ".")
    return f"{each} {currency}"


# --------------------------------------------------------------------------------------
# Render
# --------------------------------------------------------------------------------------

CSS = """
:root{color-scheme:light dark;--bg:#f6f4ee;--card:#ffffff;--text:#1c1d1f;--muted:#51565c;
--accent:#0a5f63;--tint:#dcefee;--line:#cfd6d6;--todo-bg:#fff3d1;--todo-line:#9a5b00;
--todo-text:#3b2a00}
@media (prefers-color-scheme:dark){:root{--bg:#111315;--card:#1b1e21;--text:#f2f1ed;
--muted:#b7bcc2;--accent:#79d6d1;--tint:#1d3d3d;--line:#3a4044;--todo-bg:#30270f;
--todo-line:#f0b84a;--todo-text:#fbe9bf}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--text);font:18px/1.55 system-ui,-apple-system,
"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;overflow-wrap:anywhere}
main{max-width:44rem;margin:0 auto;padding:1.25rem 1rem 3rem}
h1{font-size:2.1rem;line-height:1.15;margin:0 0 .25rem}
h2{font-size:1.45rem;margin:2.25rem 0 1rem}
h3{font-size:1.15rem;margin:0 0 1rem}
p{margin:0}
.hero{background:var(--card);border-radius:1rem;padding:1.5rem 1.25rem;border:1px solid var(--line)}
.when{font-size:1.2rem;color:var(--muted)}
.facts{margin:1.25rem 0 0;display:grid;gap:1rem}
.facts dt{font-size:.9rem;color:var(--muted)}
.facts dd{margin:0;font-size:1.2rem;font-weight:600}
.day{background:var(--card);border-radius:1rem;padding:1.25rem 1rem .5rem;margin:0 0 1rem;
border:1px solid var(--line)}
.daynum{display:inline-block;background:var(--tint);color:var(--accent);border-radius:999px;
padding:.1rem .7rem;margin-right:.4rem;font-size:.95rem}
.items{list-style:none;margin:0;padding:0}
.item{position:relative;display:grid;grid-template-columns:2.75rem 1fr;gap:.85rem;
padding-bottom:1.35rem}
.item::before{content:"";position:absolute;left:1.32rem;top:2.9rem;bottom:.15rem;width:2px;
background:var(--line)}
.item:last-child::before{display:none}
.icon{width:2.75rem;height:2.75rem;border-radius:50%;background:var(--tint);color:var(--accent);
display:grid;place-items:center}
svg{width:1.75rem;height:1.75rem;fill:none;stroke:currentColor;stroke-width:1.8;
stroke-linecap:round;stroke-linejoin:round}
.meta{font-size:.95rem;color:var(--muted);font-weight:600}
.title{font-size:1.15rem;font-weight:650;line-height:1.35}
.price{margin-top:.35rem;font-weight:650}
.source{display:block;font-size:.9rem;font-weight:400;color:var(--muted)}
.note{margin-top:.35rem;color:var(--muted)}
a{color:var(--accent);text-underline-offset:.15em}
.link{display:inline-block;margin-top:.5rem;padding:.45rem .9rem;border:2px solid var(--accent);
border-radius:999px;font-weight:650;text-decoration:none}
.todo{background:var(--todo-bg);color:var(--todo-text);border:2px dashed var(--todo-line);
border-radius:1rem;padding:.25rem 1rem 1.25rem;margin-top:2.25rem}
.todo h2{margin-top:1rem}
.todo h3{margin:1.25rem 0 .6rem}
.todo .lead{margin-bottom:.5rem}
.todo ul{margin:0;padding-left:1.25rem}
.todo li{margin-bottom:.5rem}
.option{background:var(--card);color:var(--text);border:1px solid var(--line);border-radius:.8rem;
padding:.9rem 1rem;margin:0 0 .75rem}
.empty{color:var(--muted)}
footer{margin-top:2rem;font-size:.95rem;color:var(--muted)}
footer p{margin-bottom:.4rem}
@media (min-width:40rem){main{padding-top:2.5rem}.facts{grid-template-columns:1fr 1fr}
.hero{padding:2rem}.day{padding:1.5rem 1.5rem .75rem}.todo{padding:.25rem 1.5rem 1.5rem}}
@media print{:root{--bg:#fff;--card:#fff;--text:#000;--muted:#333;--accent:#0a4a4d;
--tint:#e6f0f0;--line:#999;--todo-bg:#fff;--todo-line:#000;--todo-text:#000}
body{font-size:12pt}main{max-width:none;padding:0}
.item,.option,.hero,h2,h3{break-inside:avoid}h2,h3{break-after:avoid}}
"""

CSP = "default-src 'none'; style-src 'unsafe-inline'"


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def anchor(url: str, label: str, css: str = "") -> str:
    cls = f' class="{css}"' if css else ""
    return f'<a{cls} href="{esc(url)}" rel="noopener noreferrer">{esc(label)}</a>'


def host(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def inline(text: str) -> str:
    """Free text as HTML: escaped, with its links as anchors and bold markers removed."""
    out = []
    position = 0
    pattern = re.compile(rf"{MD_LINK.pattern}|({URL.pattern})")
    for match in pattern.finditer(text):
        out.append(esc(text[position : match.start()].replace("**", "")))
        label, target, bare = match.groups()
        url = bare or target
        if link_reason(url):
            out.append(esc(label or ""))
        else:
            out.append(anchor(url, label or host(url)))
        position = match.end()
    out.append(esc(text[position:].replace("**", "")))
    return "".join(out)


NO_SOURCE = "no source and search date can be read from this price, shown as written"


def price_html(price: Line, report: Report) -> str:
    match = PRICE_LINE.match(price.text)
    searched = parse_date(match.group("date")) if match else None
    if not match_price(price.text):
        report.note(price.number, NO_SOURCE)
    if match and searched is None:
        report.note(price.number, "the price line's date does not exist, shown as written")
    if not match or searched is None:
        return f'<p class="price">{inline(price.text)}</p>'
    source = f"{match.group('source').strip()} · buscado el {short_date(searched)}"
    return (
        f'<p class="price">{inline(match.group("amount"))}'
        f'<span class="source">{esc(source)}</span></p>'
    )


def icon(kind: Kind) -> str:
    shape = KINDS[kind][1]
    return f'<span class="icon"><svg viewBox="0 0 24 24" aria-hidden="true">{shape}</svg></span>'


def item_html(item: Item, report: Report) -> str:
    when = f"{item.start} a {item.end}" if item.end else item.start
    meta = " · ".join(part for part in (KINDS[item.kind][0], when) if part)
    body = []
    if meta:
        body.append(f'<p class="meta">{esc(meta)}</p>')
    body.append(f'<p class="title">{inline(item.title)}</p>')
    if item.price:
        body.append(price_html(item.price, report))
    body += [f'<p class="note">{inline(note.text)}</p>' for note in item.notes]
    if item.link:
        body.append(anchor(item.link.text, f"Ver en {host(item.link.text)}", "link"))
    return f'<li class="item">{icon(item.kind)}<div>{"".join(body)}</div></li>'


def day_html(day: Day, report: Report) -> str:
    if day.when:
        label = f"{WEEKDAYS[day.when.weekday()].capitalize()} {long_date(day.when, year=False)}"
    else:
        label = day.label
    items = "".join(item_html(item, report) for item in day.items)
    return (
        f'<article class="day"><h3><span class="daynum">Día {esc(day.number)}</span>'
        f'{esc(label)}</h3><ol class="items">{items}</ol></article>'
    )


def option_html(option: Option, report: Report) -> str:
    cells = option.cells
    plain = [value for name, value in cells.items() if name not in SPECIAL_COLUMNS and value]
    body = []
    if plain:
        body.append(f'<p class="title">{inline(plain[0])}</p>')
    if plain[1:]:
        body.append(f'<p class="note">{inline(" · ".join(plain[1:]))}</p>')
    if cells.get(COL_PRICE):
        source = cells.get(COL_SOURCE, "")
        searched = parse_date(cells.get(COL_SEARCHED, ""))
        if not source or not searched:
            report.note(option.line, NO_SOURCE)
        detail = " · ".join(
            part
            for part in (source, f"buscado el {short_date(searched)}" if searched else "")
            if part
        )
        tail = f'<span class="source">{esc(detail)}</span>' if detail else ""
        body.append(f'<p class="price">{inline(cells[COL_PRICE])}{tail}</p>')
    if cells.get(COL_VERDICT):
        body.append(f'<p class="note">{inline(cells[COL_VERDICT])}</p>')
    if cells.get(COL_LINK):
        body.append(anchor(cells[COL_LINK], f"Ver en {host(cells[COL_LINK])}", "link"))
    return f'<div class="option">{"".join(body)}</div>'


def todo_html(trip: Trip, report: Report) -> str:
    parts = []
    for comparison in trip.comparisons:
        parts.append(f"<h3>{esc(comparison.label)}: falta elegir</h3>")
        if comparison.options:
            parts.append('<p class="lead">Estas son las opciones que estamos mirando:</p>')
            parts += [option_html(option, report) for option in comparison.options]
        else:
            parts.append("<p>Todavía no hay opciones anotadas.</p>")
    if trip.questions:
        parts.append("<h3>Preguntas abiertas</h3><ul>")
        parts += [f"<li>{inline(question.text)}</li>" for question in trip.questions]
        parts.append("</ul>")
    if not parts:
        parts.append("<p>Por ahora no queda nada por decidir.</p>")
    return f'<section class="todo"><h2>Falta decidir</h2>{"".join(parts)}</section>'


def render(screened: Screened, report: Report) -> str:
    trip = screened.trip
    title = trip.title.text or "Nuestro viaje"
    each = per_person(trip.total.text, trip.travellers.text)
    if not each:
        if read_total(trip.total.text):
            line = trip.travellers.number
            needs = "a number of travellers in Travellers, like '2 adultos, 1 niña'"
        else:
            line = trip.total.number
            needs = "a Budget **Total** estimate like '2400 USD' and a number of travellers"
        report.note(line, f"estimated total per person shown as 'a definir': it needs {needs}")
    facts = [
        ("Viajan", trip.travellers.text or "A definir"),
        ("Estimado por persona", each or "A definir"),
    ]
    facts_html = "".join(f"<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>" for k, v in facts)
    when = date_range(trip.when) if trip.when else trip.dates.text or "Fechas a definir"
    days = "".join(day_html(day, report) for day in trip.days) or (
        '<p class="empty">Todavía no armamos el plan día por día.</p>'
    )
    updated = parse_date(trip.updated.text)
    footer = [
        "Los precios son lo que mostró cada búsqueda ese día. No son reservas y pueden cambiar.",
    ]
    if updated:
        footer.insert(0, f"Actualizado el {long_date(updated)}.")
    footer_html = "".join(f"<p>{esc(line)}</p>" for line in footer)
    return (
        '<!doctype html>\n<html lang="es">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">\n'
        '<meta name="referrer" content="no-referrer">\n'
        '<meta name="color-scheme" content="light dark">\n'
        f"<title>{esc(title)}</title>\n<style>{CSS}</style>\n</head>\n<body>\n<main>\n"
        f'<header class="hero"><h1>{esc(title)}</h1><p class="when">{esc(when)}</p>'
        f'<dl class="facts">{facts_html}</dl></header>\n'
        f"<section><h2>Día por día</h2>{days}</section>\n"
        f"{todo_html(trip, report)}\n"
        f"<footer>{footer_html}</footer>\n</main>\n</body>\n</html>\n"
    )


def build(text: str) -> tuple[str, Report]:
    """The page for a trip file's text, and the run report."""
    report = Report()
    basics = read_basics(sections(text.splitlines()))
    # A missing `Travellers` is what the line about the total per person says.
    if (problem := basics.problem(FIELD_TRAVELLERS)) and problem.fault is not FieldFault.MISSING:
        basics.note(FIELD_TRAVELLERS, "last", report)
    screened = screen(parse(text, report), report)
    return render(screened, report), report


# --------------------------------------------------------------------------------------
# Writing the file
# --------------------------------------------------------------------------------------


def output_refusal(path: Path) -> str | None:
    """Why the page must not be written at this path, or None.

    A page holds personal data and this repo is public: inside a git repository the path
    must be ignored. If git cannot answer, the answer is no.
    """
    folder = path.resolve().parent
    if not folder.is_dir():
        return f"the folder {folder} does not exist"
    try:
        top = subprocess.run(
            ["git", "-C", str(folder), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=False,
        )
        if top.returncode != 0:
            if "not a git repository" in top.stderr:
                return None
            return f"git could not say whether {path} is inside a repository"
        ignored = subprocess.run(
            ["git", "-C", str(folder), "check-ignore", "-q", str(path.resolve())],
            capture_output=True,
            check=False,
        )
    except OSError as error:
        return f"git could not be run to check the output path ({error})"
    if ignored.returncode == 0:
        return None
    return (
        f"{path} is inside a git repository and is not ignored: the page holds personal "
        "data. Keep the trip file under trips/, or pass --out with a path outside the repo"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render a trip file as one offline HTML page.")
    parser.add_argument("trip", type=Path, help="the trip file, trips/<yyyy-mm>-<destination>.md")
    parser.add_argument("--out", type=Path, help="write here instead of next to the trip file")
    args = parser.parse_args(argv)

    if not args.trip.is_file():
        print(f"trip-page: no such trip file: {args.trip}", file=sys.stderr)
        return 2
    out = args.out or args.trip.with_suffix(".html")
    refusal = output_refusal(out)
    if refusal:
        print(f"trip-page: refusing to write: {refusal}", file=sys.stderr)
        return 2

    page, report = build(args.trip.read_text(encoding="utf-8"))
    out.write_text(page, encoding="utf-8")
    print(f"trip-page: wrote {out}")
    print(report.text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
