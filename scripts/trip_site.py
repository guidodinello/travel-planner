#!/usr/bin/env -S uv run --frozen python
"""Trip site: turn one trip file into the public page with a map, and the JSON it is drawn from.

    scripts/trip_site.py trips/2027-03-lisboa.md     writes trips/2027-03-lisboa.site.json
                                                     and trips/2027-03-lisboa.site.html
    scripts/trip_site.py <trip.md> --json             writes the JSON only
    scripts/trip_site.py <trip.md> --out x.json --html-out x.html   writes there instead
    scripts/trip_site.py <trip.md> --check            writes nothing; exits 1 unless the files
                                                     there are what a run would write now
    scripts/trip_site.py <trip.md> --notes <file>     the notes copy, instead of
                                                     trips/<trip>.notes.json (read if it exists)
    scripts/trip_site.py <trip.md> --votes <file>     the votes copy, instead of
                                                     trips/<trip>.votes.json (read if it exists)
    scripts/trip_site.py <trip.md> --rates <file>     the exchange rates, instead of
                                                     trips/<trip>.rates.json (read if it exists)
    scripts/trip_site.py <trip.md> --atlas <dir>      reads the map data from <dir>

The site is published where anyone with the link can open it, so the JSON and the page are
public. They are made from the trip file, the notes copy, the votes copy and the rates copy and
nothing else, the same bytes every time: no clock, no network. Standard library only.

The page is scripts/trip_site.html with the JSON put into its inert data slot, `<`, `>`, `&`
and the line separators written as JSON escapes. The page draws every value with textContent
or an attribute setter. It is never edited by hand.

Steps:

1. parse   with scripts/trip_page.py's parser, plus the trip file's `## Page` section (its
           `### Vote <id>` subsections too), the `Page`, `Page note` and `Page id` columns of
           "Flights", "Lodging" and each "Transport" leg, and the `## Tips` section. The day plan
           and the "Stops" table are read whole, or the run ends with every line to fix.
2. screen  every string with trip_page.py's privacy rules (`text_reason`, `link_reason`). A hit
           is left out and listed in the run report: the control fails closed. Coordinates are
           parsed strictly and rounded to 2 decimals; only projected positions are written.
           Text holding a traveller's name or a private word is kept and flagged in the report.
           Every note and vote comment that is kept is quoted in the report too: it is someone
           else's text, and the owner approves each one before it goes public.
           A price is written only when SOURCES lists its source as public. A source that is
           not public or not listed, or one that cannot be read, takes its price and link out,
           and the item or option stays. So does a price that names a source that is not
           public, or that has a bracket followed by what could be a date: it could name a
           second source. A link to viator, mozio or kombo is left out wherever it is in a
           link field; links to Google Maps pass, but a `Google Maps` row keeps only a
           directions link, and only with no price. The two other price lines CLAUDE.md
           prescribes are read and judged by the same table: the fuel line, "(MIMIT open data,
           prices of <date> at 08:00, read <date>)", is shown with the date it was read, and
           "(Booking.com, read by the owner, <date>)" is left out, since Booking.com is not
           in the table. Free text is not read for sources.
3. draw    the regional map and, when the trip has flights, the globe, from Natural Earth's
           data in the npm package world-atlas (countries-10m.json, land-110m.json).
4. write   the JSON and the page, only where git ignores them (trips/) or outside the repo.
           Both are made before either is written, and each replaces its old file whole.
           `--check`, run right before publishing, fails when a source changed after them: a
           note taken out of its copy is on the old page until the next run.

Only `Safe` text, enum values, dates, numbers and `Geo` paths can be written: `encode`
refuses a plain string, so a field added as a plain string fails loudly. `encode` checks the
type, not where the text came from: `Safe` is made by `Screener`, or here from text that went
through it (a slug of a screened name, a part of a screened price line) or from a constant.
The tests re-check every string of the output against the rules.

The JSON document (`version` 7). Dates are `yyyy-mm-dd`; x and y are in the view's own units
(map: 0..width by 0..height; globe: 0..size); paths are SVG path data. Fields that may be
absent are null.

    {
      "version": 7,
      "attribution": str,               # the map data's credit, the same for every trip
      "title": str,                     # the trip file's "# " heading, before the comma
      "updated": date,                  # "Last updated:"
      "dates": {"start": date, "end": date},   # the dates of Basics "Dates", nothing else
                                               # of that line: it can hold private remarks
      "total": str,                     # Page "Total:", written by hand
      "total_converted": str,           # its leading amount in the trip's currency, "≈ 1250
                                        # USD"; see below
      "stops": [{
        "id": str,      # CONTRACT: readers' stored notes refer to it. A slug of the name
                        # (accents folded, lowercase, [a-z0-9-]), never the same twice. An id is
                        # stable while its stop's name is unique: adding, dropping or reordering
                        # other stops does not change it. A repeated name (or slug) gets -2, -3
                        # by table order, so reordering the repeats swaps their ids.
        "name": str, "arrive": date, "nights": int, "by": "flight|train|bus|car|ferry",
        "x": float, "y": float,
        "label": "right|left|top|bottom"   # the side of the pin the name goes on
      }],
      "days": [{
        "number": int, "date": date, "label": str,   # label: the heading text if no date
        "stop": str,                                  # a stop id, by date; null before the first
        "items": [{
          "start": "HH:MM", "end": "HH:MM",
          "kind": "flight|lodging|car|train|bus|ferry|activity|other",
          "title": str,
          "price": {"amount": str, "source": str, "searched": date, "converted": str}
                   | {"text": str, "converted": str},   # text: the line's date does not exist
          "link": str, "link_label": str,   # link_label: the text of a markdown link; a
                                            # refused price takes its item's link with it
          "notes": [str]
        }]
      }],
      "decided": [card],                # Page "### Decided" bullets
      "questions": [card],              # Page "### To decide" bullets
      "options": [{                     # rows with a `Page` cell, in file order
        "id": str,                      # CONTRACT: the `Page id` cell, which votes point at;
                                        # null without one. Unique in the file, never "ninguna"
        "section": "flights|lodging|transport",
        "group": str,                   # the row's ### heading (a Transport leg)
        "title": str,                   # the `Page` cell
        "note": str,                    # the `Page note` cell
        "price": str, "source": str, "searched": date,   # all three, source and searched
                                        # alone (a timetable with no price), or none; a
                                        # refused source takes the link too, save a Google
                                        # Maps row's directions link when it has no price
        "converted": str,               # the price's leading amount in the trip's currency
        "link": str, "link_label": str
      }],
      "map": {
        "width": 1000, "height": float,
        "land_stops": [path],           # countries holding a stop, fill-rule evenodd
        "land_other": [path],           # all other land in view, fill-rule evenodd
        "legs": [{"from": stop id, "to": stop id, "by": str, "path": path}],
        "waypoints": [{"name": str, "kind": "airport|via|visit", "x": float, "y": float}],
        "label_metrics": {"char_width", "height", "pin_radius", "gap"}
      },
      "globe": null | {
        "size": 600, "radius": 255,     # centre at (size/2, size/2)
        "land": [path], "graticule": path,
        "flights": [{"name": str, "path": path}],
        "airports": [{"name": str, "x": float, "y": float, "visible": bool}]
      },
      "notes": [{                       # the notes copy, for readers with no account
        "id": str,                      # "copia-<n>": its place in the notes file
        "stop": str,                    # a stop id, or "viaje" for the whole trip
        "kind": "Quiero ver|Propuesta|Nota",
        "text": str,
        "src": "db|wa"                  # db: saved on the page, replaced by the live notes;
      }],                               # wa: sent by WhatsApp, always shown
      "votes": [{                       # Page "### Vote <id>", open and decided, in file order
        "id": str,                      # CONTRACT: readers' stored votes refer to it. The
                                        # heading's <id>, written by hand: [a-z0-9-], at most 40
        "question": str, "detail": str,
        "status": "open|decided",
        "chosen": str,                  # an option id when decided, else null
        "options": [{"id": str, "pros": [str], "cons": [str]}],   # ids of `options` above
        "copy": {                       # the votes copy, as counts: no voter in it
          "counts": [{"option": str, "db": int, "wa": int}],  # each option id, then "ninguna"
          "comments": [{"text": str, "src": "db|wa"}]   # the comments of "ninguna" votes
        }
      }],
      "votes_as_of": date,              # the date the votes copy was made
      "site_link": str,                 # `## Trip site` Link, a https://claude.ai/ address, for
                                        # the votes' WhatsApp text; read only when there is a vote
      "rates": null | {                 # the rates copy, when a price was converted with it
        "source": str,                  # "Frankfurter"
        "to": {"code": str, "name": str},   # the trip's currency: "EUR", "euros"
        "currencies": [{"code": str, "date": date, "rate": str}]   # the ones used, each with its
                                        # rate and that rate's date: "0,92987" is how many units
                                        # of it one unit of the trip's currency bought
      },
      "tips": [{                        # `## Tips`, one group per `###`: the route's stops in
                                        # order, then the headings that name no stop, in file order
        "stop": str,                    # the stop id the heading names (the first stop of that
                                        # name); null when it names none
        "name": str,                    # the heading
        "tips": [{
          "lead": str,                  # the bullet's bold part
          "text": [{"text": str, "link": str}],   # the rest, in pieces; link: an https address
                                                  # written inside it, else null
          "sources": [{                 # at least one, each with at least one https link
            "kind": "official|travellers|guide",
            "when": str,                # the page's date as written ("mayo de 2024"), or null
            "links": [{"link": str, "link_label": str}]
          }]
        }]
      }]
    }

The trip's currency is `Currency:` in `## Page`, one of PAGE_CURRENCIES' codes; with no such
line, or the template's placeholder, it is USD. Any other value stops the run, and so do the
line written another way (`- Currency: EUR`, `currency: EUR`, `Currency EUR`) and two lines that
differ: a typo never becomes USD unnoticed. One below a `###` heading is read, and reported. Any
other line that starts with the word and has no `:` ("Currency GBP") is reported.

A `converted` value is a price converted to the trip's currency at the rates copy's rate, as the
page shows it: "≈ 354 USD", whole units, or two decimals below 10 ("≈ 2,58 USD"); a point between
thousands from 10.000 on ("≈ 29.677 USD"). It is null when the price is already in the trip's
currency, and when it cannot be converted
with certainty: no three-letter currency right after the leading amount, no rate for that
currency, or a number not clearly written the trip file's way (`.` for thousands, `,` for at
most two decimals: "14.714" is fourteen thousand, "59.63", "0.750", ".750" and "1,500" are not
clear). Nor is a price per litre, kg or km converted, when that unit comes right after the currency
or opens a clause after it, or a number with a `.` near a measure or priced per a unit not known
here: "1.879 EUR per litre" is one euro and a bit. Each of those is listed in the run report. A
capitalised name after "por" is read as who sells it ("por Iberia"), not as a unit. Only the leading
amount is converted; a second amount in the line ("(7.357 cada una)") stays as written.

A card is {"title": str | null, "text": str}: a bullet's leading bold part (`**Auto:** ...`)
is its title. Free text carries no inline markdown: emphasis and code marks are taken out.

The notes file (`trips/<trip>.notes.json`) is other people's text going public. It is a list
of {"stop", "kind", "text", "src"}; any other key (an author, a user id, a time) is never
read, and each text goes through the same screen as the trip file's. A text that is kept is
quoted under "Check before sharing"; one that is dropped is named by its place in the file only.

The votes file (`trips/<trip>.votes.json`) is {"as_of": date, "votes": [{"decision", "choice",
"comment", "src"}]}: a vote on the page (`db`) or by WhatsApp (`wa`), with no voter. Any other
key is never read; a vote for a decision or an option not on the page is left out and reported;
a comment goes with a "ninguna" vote only, goes through the same screen as a note and is quoted
in the report like one. Without a readable `as_of` none of its votes is counted.

A vote of the trip file whose field is written twice with different values is held back, and so
is one whose heading is mistyped (`### vote x`, `###Vote x`): both are reported. "Open
questions" is never read: it is the owner's notes, and the family's questions are "To decide".

The rates file (`trips/<trip>.rates.json`, written by scripts/fx_rates.py) is {"source": str,
"base": str, "rates": {<code>: {"rate": number, "date": date}}}: how many units of each
currency one unit of the base bought, and the date of that rate, which can differ between
currencies. A base other than the trip's currency stops the run, since every conversion would be
wrong. A currency with a bad entry is left out and reported. With no rates file, no usable rate,
or no price to convert, `rates` is null, every `converted` is null and the page has no currency
switch. The page shows each rate next to its source and date.

A tip is one bullet, `- **Lead.** Text. (Oficial: [label](https://...), [label](https://...))`:
a bold lead, optional text, then one or more sources at the end of the line, each in brackets,
`(Oficial: ...)`, `(Viajeros, <date or "sin fecha a la vista">: ...)` or `(Guía: ...)` (a guide, a
blog or a company's page; a date is optional), each with markdown links. Any other label is left
out and reported. Sources follow each other, with a space, a comma or "y" between them. The whole
tip goes through the screen as the page shows it, its links replaced by their labels, so a value
split by a link is caught; then each piece does; then the text and the sources' labels and dates
read together, with a space and with nothing between them. There a source's
date ("mayo de 2024", "16 dic 2026", "16/12/26"; a real one, not "2019/45") counts only as a date of
birth, never as a house number or part of an id, a code or a long number. One written "16-12-2026"
is shown as "16/12/2026". A year in a label ("casa 1950") that could be a house number is flagged
for the owner; with a month ("casa 1950/12") it drops the tip. A tip with no
source that has an https link is left out and reported with the reason: no link, no tip (the
owner's rule). A tip that still holds a template placeholder is left out and reported, unless
nothing in it was filled in. A heading that names no stop is reported; the lines under a mistyped
one (`###Sintra`, `#### Sintra`) are left out and reported, never read as the stop's above.

Names to flag are `Private words:` and the names after the `;` of Basics "Travellers". While a
`Private words:` line is missing, empty or holds a `<...>`, every capitalised word of
"Travellers" (after the `;`, if there is one) is one too.

Land paths are clipped to the map's box, so their edges along the box are not coastline: fill
them, do not stroke them. A label's box is estimated as len(name) x char_width by height, next
to a pin of pin_radius plus gap: draw the label at that size for the sides to hold.
"""

import argparse
import json
import math
import re
import sys
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, DecimalException
from enum import StrEnum
from pathlib import Path
from urllib.parse import parse_qsl, unquote_plus, urlsplit

from trip_page import (
    COL_LINK,
    COL_PAGE,
    COL_PAGE_ID,
    COL_PAGE_NOTE,
    COL_PRICE,
    COL_SEARCHED,
    COL_SOURCE,
    CURRENCIES,
    EXPECTED_SECTIONS,
    FIELD_TRAVELLERS,
    HEADING3,
    LINK_PARAMETER_WORDS,
    LINK_TARGET,
    MD_LINK,
    PLACEHOLDER,
    SECTION_QUESTIONS,
    SECTIONS,
    TEXT_RULES,
    URL,
    Columns,
    FieldFault,
    Kind,
    Line,
    Option,
    Problem,
    Report,
    Rule,
    Unreadable,
    check_sections,
    check_tables,
    clean,
    closest,
    first_url,
    fold,
    is_row,
    is_rule,
    link_label,
    match_price,
    output_refusal,
    parse,
    parse_subsections,
    parse_table,
    placeholder_left_out,
    read_basics,
    read_plan,
    read_tables,
    row_cells,
    screen,
    screen_link,
    screen_text,
    sections,
    text_reason,
    warn_old,
)

REPO = Path(__file__).resolve().parent.parent
TEMPLATE = Path(__file__).resolve().parent / "trip_site.html"
SLOT = "__TRIP__"
VERSION = 7
SITE_SUFFIX, DATA_SUFFIX, NOTES_SUFFIX = ".site.html", ".site.json", ".notes.json"
VOTES_SUFFIX, RATES_SUFFIX = ".votes.json", ".rates.json"
ATLAS = REPO / "node_modules" / "world-atlas"
COUNTRIES_FILE = "countries-10m.json"
LAND_FILE = "land-110m.json"
INSTALL = "npm ci --ignore-scripts"
# Natural Earth is in the public domain and asks for no credit; world-atlas (ISC) asks for its
# copyright notice in copies. A fixed text, written here, so it holds nothing from a trip file.
ATTRIBUTION = (
    "Mapas hechos con Natural Earth (naturalearthdata.com), "
    "vía world-atlas, © Michael Bostock, licencia ISC."
)

SECTION_PAGE = "Page"
SUB_STOPS, SUB_WAYPOINTS, SUB_DECIDED, SUB_TO_DECIDE = "Stops", "Waypoints", "Decided", "To decide"
# The columns of the two tables of "Page".
PAGE_TABLES = {
    SUB_STOPS: Columns(("Stop", "Arrive", "Coordinates"), ("Nights", "By", "Label")),
    SUB_WAYPOINTS: Columns(("Place", "Coordinates", "Kind"), ("Between",)),
}
SUB_VOTE = re.compile(r"^Vote\b\s*(.*)$")
SECTION_TRIP_SITE = "Trip site"
SECTION_TIPS = "Tips"

# The template's own lines of "Page": they are nothing the owner wrote. A test compares them
# with trips/_template.md.
TEMPLATE_BULLETS = {
    SUB_DECIDED: "- <decision already made, in Spanish>",
    SUB_TO_DECIDE: "- <question for the family, in Spanish>",
}
TEMPLATE_PRIVATE_WORDS = "<names or words, comma-separated>"
TEMPLATE_TOTAL = "<one line, e.g. unos 3600 USD para los tres>"
# The subsections of "Page" that can be written twice with nothing else saying it: what is
# done with them. A second "Stops" stops the run and a repeated vote id is reported.
REPEATED_HEADINGS = {
    SUB_WAYPOINTS: "only the last one is read",
    SUB_DECIDED: "both are read",
    SUB_TO_DECIDE: "both are read",
}
ONLY_PLACEHOLDERS = "the only names checked for come from a '<...>' or follow a '<'"
NOBODY_NAMED = ", and Private words names none: no traveller's name is checked for"
# What is between `<` and `>`, or after a `<` left open: a template's hint, or what the owner left.
ANGLED = re.compile(r"<([^<>]*)(?:>|$)")
TOTAL = re.compile(r"^Total:\s*(.*)$")
PRIVATE_WORDS = re.compile(r"^Private words:\s*(.*)$")
CURRENCY_LINE = re.compile(r"^Currency:\s*(.*)$")
BULLET = re.compile(r"^- (.*)$")
# A task box at the start of a bullet, ticked or not. `[x](url)` is a link, not a box.
CHECKBOX = re.compile(r"^\[\s*([xX])?\s*\](?:\s+|$)")
COORDINATES = re.compile(r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$")
BETWEEN = re.compile(r"^(.+?)\s*>\s*(.+)$")
FULL_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NIGHTS = re.compile(r"^\d{1,3}$")
ID = re.compile(r"^[a-z0-9-]{1,40}$")
ID_CODE = re.compile(r"^(?=.*[a-z])(?=.*\d)[a-z0-9]{5,}$")
# Line breaks that json.dumps leaves raw with ensure_ascii off.
LINE_BREAKS = re.compile("[\x85\u2028\u2029]")
# JSON can carry half of a surrogate pair ("\ud83d"), which no UTF-8 file can hold.
LONE_SURROGATE = re.compile(r"[\ud800-\udfff]")
COORDINATE_DECIMALS = 2  # about 1 km: never more precise than a neighbourhood

TRANSPORT = (Kind.FLIGHT, Kind.TRAIN, Kind.BUS, Kind.CAR, Kind.FERRY)


class Side(StrEnum):
    RIGHT = "right"
    LEFT = "left"
    TOP = "top"
    BOTTOM = "bottom"


class Section(StrEnum):
    FLIGHTS = "flights"
    LODGING = "lodging"
    TRANSPORT = "transport"


OPTION_SECTIONS = {
    "Flights": Section.FLIGHTS,
    "Lodging": Section.LODGING,
    "Transport": Section.TRANSPORT,
}


# The sections of the trip file the site is made from: what cannot be read of these is reported.
SITE_SECTIONS = frozenset(
    {*EXPECTED_SECTIONS, *OPTION_SECTIONS, SECTION_PAGE, SECTION_TIPS, SECTION_TRIP_SITE}
) - {SECTION_QUESTIONS}  # the owner's notes: the site never reads them


class WaypointKind(StrEnum):
    AIRPORT = "airport"
    VIA = "via"
    VISIT = "visit"  # a place visited from a stop: a dot and a name, on no leg


class NoteKind(StrEnum):
    WANT = "Quiero ver"
    PROPOSAL = "Propuesta"
    NOTE = "Nota"


class NoteSource(StrEnum):
    DB = "db"  # saved on the page by a reader signed in; live notes replace these copies
    WA = "wa"  # sent by WhatsApp and added by the owner; always shown


class SourceKind(StrEnum):
    OFFICIAL = "official"  # the official site of the place, the operator or the authority
    TRAVELLERS = "travellers"  # a travellers' forum: unverified, with the post's date
    GUIDE = "guide"  # a guide, a blog or a company's page: unverified, a date if it shows one


class ChoiceStatus(StrEnum):
    OPEN = "open"
    DECIDED = "decided"
    DRAFT = "draft"  # held back: never on the page


class PageMissing(Exception):
    """The trip file has no `## Page` section, or no stop in it."""


def stopped(message: str, report: Report) -> PageMissing:
    """The error for a run that stops here: no report is printed after it, so it carries the
    report's lines, where the cause is."""
    said = report.omitted or report.notes or report.warnings
    return PageMissing(f"{message}\n{report.text()}" if said else message)


class AtlasMissing(Exception):
    """The map data is not installed."""


class NotesUnreadable(Exception):
    """The notes file is not a JSON list."""


class VotesUnreadable(Exception):
    """The votes file is not a JSON object with a list of votes."""


class RatesUnreadable(Exception):
    """The rates file is not a JSON object of rates against the trip's currency."""


class CurrencyUnknown(Exception):
    """The trip file's `Currency:` is not one the page knows."""


# --------------------------------------------------------------------------------------
# What may be written
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Safe:
    """Text that passed the privacy rules.

    Made by `Screener`, or in this module from text that went through it, or from a constant.
    Nothing enforces that: build one from anything else and `encode` writes it all the same.
    """

    text: str


@dataclass(frozen=True, slots=True)
class Geo:
    """SVG path data computed from the map data and the rounded coordinates."""

    path: str


def encode(value: object) -> object:
    """The value as JSON data. A plain string is refused: it did not go through the screen."""
    if value is None or isinstance(value, bool | int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("a number in the trip site is not finite")
        return round(value, 1)
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, Safe):
        return value.text
    if isinstance(value, Geo):
        return value.path
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: encode(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [encode(item) for item in value]
    raise TypeError(f"trip_site: {type(value).__name__} cannot be written; screen it first")


def without_addresses(text: str) -> str:
    """Free text without web addresses: a markdown link keeps its text, a bare one goes."""
    text = MD_LINK.sub(lambda match: match.group(1), text)
    return re.sub(r"\s{2,}", " ", URL.sub("", text)).strip()


INLINE_MARKS = (
    re.compile(r"\*\*(.+?)\*\*"),
    re.compile(r"__(.+?)__"),
    re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])"),
    re.compile(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])"),
    re.compile(r"`+([^`]*)`+"),
)


def plain(text: str) -> str:
    """Free text without inline markdown: emphasis and code marks go, their words stay."""
    for mark in INLINE_MARKS:
        text = mark.sub(lambda match: match.group(1), text)
    return re.sub(r"\s{2,}", " ", text.replace("**", "").replace("`", "")).strip()


def public_link_reason(url: str) -> str | None:
    """Why a link that the offline page keeps must not go to the public site, or None.

    Long ids in the path stay: an offer link needs them.
    """
    try:
        parts = urlsplit(url)
        has_userinfo = parts.username is not None or parts.password is not None
    except ValueError:
        return "the link could not be read"
    if has_userinfo:
        return "the link carries a user name or password"
    names = [name.lower() for name, _ in parse_qsl(parts.fragment, keep_blank_values=True)]
    if any(word in name for name in names for word in LINK_PARAMETER_WORDS):
        return "the link's fragment carries a booking or personal parameter"
    return None


# --------------------------------------------------------------------------------------
# Which sources may be on the public site
# --------------------------------------------------------------------------------------


class Publication(StrEnum):
    PUBLIC = "public"
    NOT_PUBLIC = "not public"


@dataclass(frozen=True, slots=True)
class Source:
    name: str  # as a price line or a Source cell writes it: matched whole, in any case
    publication: Publication
    reason: str = ""  # why it is not public, for the report
    # Not public: a link with one of these among the parts of its host name is left out.
    hosts: tuple[str, ...] = ()
    # Not public: the one link a row with this Source and no price keeps.
    own_link: Callable[[str], bool] | None = None
    # Not public: a pattern that names the source inside a price and nowhere else.
    in_price: str = ""


DIRECTIONS_KEYS = frozenset({"api", "origin", "destination", "travelmode"})


def is_directions_link(url: str) -> bool:
    """Whether this is the Google Maps link a trip file may keep: directions written from the
    owner's own words (CLAUDE.md, "Google Maps"), with nothing of an answer in it."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    address = (parts.scheme, parts.netloc, parts.path)
    return (
        address == ("https", "www.google.com", "/maps/dir/")
        and query.get("api") == "1"
        and set(query) <= DIRECTIONS_KEYS
        and not parts.fragment
    )


# A source that is not here is not published: a new one is added with the tool that reads it.
FUEL_SOURCE = "MIMIT open data"
SOURCES = (
    Source("Skiplagged", Publication.PUBLIC),
    Source("Kiwi", Publication.PUBLIC),
    Source("fli", Publication.PUBLIC),
    Source("Google Flights", Publication.PUBLIC),
    Source("Airbnb", Publication.PUBLIC),
    Source("Blue Pillow", Publication.PUBLIC),
    Source("Virail", Publication.PUBLIC),
    Source("Ferryhopper", Publication.PUBLIC),
    Source("CheapCarRent", Publication.PUBLIC),
    Source("OctoTrip", Publication.PUBLIC),
    Source("Transitous", Publication.PUBLIC),
    Source("Apify Actor polyglot-data", Publication.PUBLIC),
    Source("Apify Actor phantom-x64", Publication.PUBLIC),
    # Open data: "Licenza: IODL 2.0", on the ministry's page of the dataset (read 2026-12-30),
    # https://www.mimit.gov.it/it/open-data/elenco-dataset/carburanti-prezzi-praticati-e-anagrafica-degli-impianti
    # It may be published naming the source, which the site shows next to every price.
    Source(FUEL_SOURCE, Publication.PUBLIC),
    Source("Viator", Publication.NOT_PUBLIC, "its terms have not been read", ("viator",)),
    Source(
        "Mozio",
        Publication.NOT_PUBLIC,
        "section 10 of its terms is to be read again before a page anyone can open shows it",
        ("mozio",),
    ),
    Source(
        "Google Maps",
        Publication.NOT_PUBLIC,
        "Google's terms forbid storing what it answers",
        own_link=is_directions_link,
        # No `hosts`: its links pass elsewhere. In a price, its address names it.
        in_price=r"maps\.app\.goo\.gl|goo\.gl/maps|maps\.google\.|google(?:\.[a-z]{2,3}){1,2}/maps",
    ),
    Source(
        "Kombo",
        Publication.NOT_PUBLIC,
        "its legal notice allows personal and private use, and the owner has not decided",
        ("kombo",),
    ),
)


def source_key(name: str) -> str:
    return " ".join(fold(name).split())


SOURCES_BY_KEY = {source_key(source.name): source for source in SOURCES}


def source_refusal(name: str | None) -> str | None:
    """Why a price from this source must not be on the public site, or None. `name` is screened
    text, since the report quotes it, and None when no source could be read."""
    if name is None:
        return "no source can be read"
    source = SOURCES_BY_KEY.get(source_key(name))
    if source is None:
        return (
            f"source '{name}' is not in the table of sources (an official site is not in it either)"
        )
    if source.publication is Publication.NOT_PUBLIC:
        return f"source '{name}' is not public: {source.reason}"
    return None


def could_be_a_date(text: str) -> bool:
    """On folded text, and loose on purpose: a year, "16/12", "16-12-26", "16.12.26", a day next
    to a month's name, or a month's name in full. A wrong yes only leaves a price out."""
    return bool(
        re.search(
            rf"(?<!\d)(?:19|20)\d\d(?!\d)"
            rf"|\d\s?/\s?\d"
            rf"|\d([-.–])\d{{1,2}}\1\d\d"
            rf"|(?<!\d){_DAY}(?:o|a|st|nd|rd|th)?\s*(?:de\s+|[-.]\s*)?{_MONTH}\b"
            rf"|\b{_MONTH}\.?\s*{_DAY}(?!\d)"
            rf"|\b{_FULL_MONTH}\b",
            text,
        )
    )


def amount_refusal(written: str, amount: str) -> str | None:
    """Why this price must not be on the public site, or None. `written` is the whole price line
    or Price cell as the trip file has it, addresses and all; `amount` is the part that should
    hold one price: the cell, or the line before its source's bracket. A source that is not
    public, named or by its address, refuses it, and so does any bracket followed by what could
    be a date, even when that is no second price. A second source that is not in the table,
    with no dated bracket, is not caught. The reason quotes nothing of the text, which may not
    have been screened."""
    # As written and as the page would show it: a link can hide a name, or split one.
    forms = [source_key(plain(form)) for form in (written, without_addresses(written))]
    for source in SOURCES:
        if source.publication is not Publication.NOT_PUBLIC:
            continue
        words = "|".join(re.escape(source_key(word)) for word in (source.name, *source.hosts))
        named = rf"(?<!\w)(?:{words})(?!\w)"
        if source.in_price:
            named += f"|{source.in_price}"
        if any(re.search(named, form) for form in forms):
            return f"the price names {source.name}, which is not public: {source.reason}"
    after_bracket = re.split(r"[(\[]", source_key(plain(amount)), maxsplit=1)[1:]
    if after_bracket and could_be_a_date(after_bracket[0]):
        return (
            "the price has a bracket followed by what could be a date, so it could name another "
            "source: write one price and one source"
        )
    return None


def refused_host(url: str) -> Source | None:
    """The source whose site this link goes to, when that source is not public."""
    parts = fold(urlsplit(url).hostname or "").split(".")
    return next(
        (
            source
            for source in SOURCES
            if source.publication is Publication.NOT_PUBLIC
            and any(host in parts for host in source.hosts)
        ),
        None,
    )


@dataclass(slots=True)
class Screener:
    """The privacy rules for the site: trip_page's screen, plus the names to flag."""

    report: Report
    flagged: tuple[str, ...] = ()
    _patterns: list[tuple[str, re.Pattern[str]]] = field(default_factory=list)

    def __post_init__(self) -> None:
        for word in self.flagged:
            key = fold(word.strip())
            if key:
                # The words of "Villa Rosa" also match joined another way, as an id or an
                # address joins them: villa-rosa, villa_rosa, villarosa.
                words = [re.escape(part) for part in re.split(r"[\s-]+", key) if part]
                joined = r"[\W_]*".join(words) or re.escape(key)
                self._patterns.append((word.strip(), re.compile(rf"(?<!\w){joined}(?!\w)")))

    def names_in(self, text: str) -> list[str]:
        folded = fold(text)
        return [word for word, pattern in self._patterns if pattern.search(folded)]

    def _check_names(self, text: str, line: int, what: str) -> None:
        for word in self.names_in(text):
            self.report.warn(line, f"{what} holds '{word}' (a traveller's name or private word)")

    def report_private(self, value: Line, dropped: str) -> None:
        """For a cell or sub-line that is not published: reports only what is private in it, so
        the owner still learns it is in the trip file. Nothing of it is shown, so it asks for no
        approval."""
        if not value.text.strip():
            return
        reason = text_reason(value.text) or text_reason(plain(without_addresses(value.text)))
        links = map(public_link_reason, URL.findall(value.text))
        if reason := reason or next(filter(None, links), None):
            self.report.omit(value.number, dropped, reason)

    def text(self, value: Line, what: str, dropped: str) -> Safe | None:
        """The text if it passes; `dropped` says in the report what was left out if not."""
        if not value.text.strip():
            return None
        if LONE_SURROGATE.search(value.text):
            self.report.note(
                value.number, f"{dropped}: it holds a broken character (half an emoji)"
            )
            return None
        kept = screen_text(value, dropped, self.report)
        if kept is None:
            return None
        text = without_addresses(kept.text)
        if text != kept.text:
            self.report.omit(
                kept.number,
                f"address removed from {what}, the rest stays",
                "links belong in a link field (Link column or link: sub-line)",
            )
        text = plain(text)
        if not text:
            return None
        # Marks taken out can join what they split (`4111**1111**...`): screen what is shown.
        if reason := text_reason(text):
            self.report.omit(kept.number, dropped, reason)
            return None
        self._check_names(text, kept.number, what)
        return Safe(text)

    def ident(self, value: Line, what: str, dropped: str) -> Safe | None:
        """An id written by hand (a vote's, a row's `Page id`): [a-z0-9-], at most 40, and
        screened like text, since unlike a stop's id it is not made from screened text."""
        text = value.text.strip()
        if not ID.match(text):
            self.report.note(value.number, f"{dropped}: an id is a-z, 0-9 and '-', at most 40")
            return None
        # The booking-code rule looks for capitals, which an id never has: a part mixing letters
        # and digits (zx81qp) is read as a code.
        if any(ID_CODE.match(part) for part in text.split("-")):
            self.report.omit(
                value.number, dropped, "a part mixes letters and digits, like a booking reference"
            )
            return None
        safe = self.text(Line(text, value.number), what, dropped)
        return safe if safe is not None and safe.text == text else None

    def link(self, value: Line, dropped: str) -> tuple[Safe | None, Safe | None]:
        """The address and the markdown label of a link field, each screened."""
        if not value.text.strip():
            return None, None
        url = screen_link(value, dropped, self.report)
        if url is None:
            return None, None
        reason = public_link_reason(url.text)
        if reason:
            self.report.omit(value.number, dropped, reason)
            return None, None
        # A note, not an omission for privacy: the link is the source's, not personal data.
        if source := refused_host(url.text):
            self.report.note(
                value.number,
                f"{dropped}: a link to {source.name} is not published: {source.reason}",
            )
            self.report_private(value, dropped)  # its label
            return None, None
        if urlsplit(url.text).scheme.lower() == "http":
            self.report.warn(
                value.number, "link not shown on the site: it is plain http, change it to https"
            )
        self._check_names(unquote_plus(url.text), value.number, "a link's address")
        label = link_label(value.text)
        safe_label = None
        if label:
            safe_label = self.text(
                Line(label, value.number), "a link's label", "link label dropped, the link stays"
            )
        return Safe(url.text), safe_label


# --------------------------------------------------------------------------------------
# The Page section
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Stop:
    id: str  # a slug of the screened name, so it holds nothing the name does not
    name: Safe
    folded: str
    arrive: date
    nights: int | None
    by: Kind | None
    lat: float
    lon: float
    label: Side | None
    line: int


@dataclass(frozen=True, slots=True)
class Waypoint:
    name: Safe
    kind: WaypointKind
    lat: float
    lon: float
    flight: Safe | None  # an airport: the flight it belongs to
    leg: tuple[str, str] | None  # a via: the ids of the stops it lies between; a visit: none


def parse_coordinates(text: str) -> tuple[float, float] | None:
    match = COORDINATES.match(text)
    if not match:
        return None
    lat, lon = float(match.group(1)), float(match.group(2))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return round(lat, COORDINATE_DECIMALS), round(lon, COORDINATE_DECIMALS)


def parse_iso(text: str) -> date | None:
    if not FULL_DATE.match(text.strip()):
        return None
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        return None


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", fold(name)).strip("-") or "stop"


def stop_ids(names: list[str]) -> list[str]:
    """One id per name, never the same twice: its slug, or for a slug already taken the slug
    with the lowest free suffix from -2 up, in table order."""
    taken: set[str] = set()
    ids = []
    for name in names:
        base = candidate = slug(name)
        suffix = 1
        while candidate in taken:
            suffix += 1
            candidate = f"{base}-{suffix}"
        taken.add(candidate)
        ids.append(candidate)
    return ids


def parse_stops(rows: list[Option], screener: Screener) -> tuple[list[Stop], list[Problem]]:
    """The stops, and what is wrong with each row that is not one: with any, no site is built."""
    report = screener.report
    stops: list[Stop] = []
    problems: list[Problem] = []
    names = [
        screener.text(Line(row.cells.get("Stop", ""), row.line), "a stop's name", "not used")
        for row in rows
    ]
    ids = stop_ids([name.text if name else "" for name in names])
    for stop_id, row, name in zip(ids, rows, names, strict=True):
        cells = row.cells
        arrive = parse_iso(cells.get("Arrive", ""))
        point = parse_coordinates(cells.get("Coordinates", ""))
        by = cells.get("By", "").strip().lower()
        nights_text = cells.get("Nights", "").strip()
        nights = int(nights_text) if NIGHTS.match(nights_text) else None
        if nights_text and nights is None:
            report.note(row.line, "Nights is not a whole number, left out")
        label_text = cells.get("Label", "").strip().lower()
        label = Side(label_text) if label_text in list(Side) else None
        if label_text and not label:
            report.note(row.line, f"unknown Label '{label_text}', the side is chosen for it")
        wrong = [
            why
            for ok, why in (
                (name, "Stop is empty or refused by the privacy rules: write another name"),
                (arrive, "Arrive is not a yyyy-mm-dd date"),
                (not by or by in list(TRANSPORT), f"By is not one of {', '.join(TRANSPORT)}"),
                (point, "Coordinates is not 'lat, lon' in degrees"),
            )
            if not ok
        ]
        if name and arrive and point and not wrong:
            way = Kind(by) if by else None
            stop = (stop_id, name, fold(name.text), arrive, nights, way, *point, label, row.line)
            stops.append(Stop(*stop))
        problems += [(row.line, f"a row of '### {SUB_STOPS}': {why}") for why in wrong]
    return stops, problems


def find_leg(stops: list[Stop], first: str, second: str) -> tuple[str, str] | None:
    """The ids of two consecutive stops with these names."""
    for before, after in zip(stops, stops[1:], strict=False):
        if before.folded == fold(first.strip()) and after.folded == fold(second.strip()):
            return before.id, after.id
    return None


def parse_waypoints(rows: list[Option], stops: list[Stop], screener: Screener) -> list[Waypoint]:
    report = screener.report
    waypoints = []
    for row in rows:
        cells = row.cells
        name = screener.text(
            Line(cells.get("Place", ""), row.line), "a waypoint", "waypoint dropped (its place)"
        )
        if name is None:
            continue
        point = parse_coordinates(cells.get("Coordinates", ""))
        if point is None:
            report.note(row.line, "waypoint dropped: Coordinates is not 'lat, lon' in degrees")
            continue
        kind_text = cells.get("Kind", "").strip().lower()
        if kind_text not in {kind.value for kind in WaypointKind}:
            report.note(row.line, f"waypoint dropped: unknown Kind '{kind_text}'")
            continue
        kind = WaypointKind(kind_text)
        between = cells.get("Between", "")
        flight = leg = None
        if kind is WaypointKind.AIRPORT:
            flight = screener.text(
                Line(between, row.line), "a flight's name", "waypoint dropped (its flight name)"
            )
            if flight is None:
                report.note(row.line, "waypoint dropped: an airport needs a flight name")
                continue
        elif kind is WaypointKind.VISIT:
            if clean(between):
                report.note(row.line, "a visit is on no leg: its Between is not read")
        else:
            match = BETWEEN.match(between)
            leg = find_leg(stops, *match.groups()) if match else None
            if leg is None:
                report.note(
                    row.line, "waypoint dropped: Between does not name two consecutive stops"
                )
                continue
        waypoints.append(Waypoint(name, kind, point[0], point[1], flight, leg))
    return waypoints


@dataclass(frozen=True, slots=True)
class Page:
    total: Line
    private_words: tuple[str, ...]
    private_hints: tuple[str, ...]  # from inside a `<...>`: checked, and no name by itself
    private_filled: bool  # every `Private words:` line, and at least one, is filled in
    currency: str  # a key of PAGE_CURRENCIES: what the page converts prices to
    stops: list[Option]
    problems: list[Problem]  # of "Stops"
    waypoints: list[Option]
    decided: list[Line]
    to_decide: list[Line]
    votes: list[tuple[Line, list[Line]]]  # each `### Vote <id>`: its id and the lines under it
    # The first wrong `Currency:` line, raised once the rows of "Stops" are checked too.
    wrong_currency: CurrencyUnknown | None


def page_list(
    name: str, subsections: list[tuple[Line, list[Line]]], what: str, report: Report
) -> list[Line]:
    """The bullets of every `### <name>` of "Page". A line that was written and can't be shown
    is reported."""
    shown: list[Line] = []
    for heading, lines in subsections:
        if heading.text != name:
            continue
        for line in lines:
            if line.text.strip() == TEMPLATE_BULLETS[name]:
                continue
            bullet = BULLET.match(line.text)
            text = bullet.group(1).strip() if bullet else ""
            # "**Open questions**" alone: what follows is that section's, not the family's.
            label = "" if bullet else line.text.strip(" *_`:")
            if name == SUB_TO_DECIDE and closest(label, SECTIONS):
                report.note(
                    line.number,
                    f"a line under '### {name}' that reads like a section's name: it and what is "
                    "below it are left out",
                )
                break
            if name == SUB_TO_DECIDE and (box := CHECKBOX.match(text)):
                if box.group(1):
                    report.note(line.number, f"a question under '### {name}' marked done: left out")
                    continue
                text = text[box.end() :]
            if clean(text):
                shown.append(Line(text, line.number))
            elif not any(character.isalnum() for character in line.text):
                continue  # blank, a lone "-", a rule
            elif bullet:
                report.note(line.number, placeholder_left_out(what))
            else:
                report.note(
                    line.number,
                    f"a line under '### {name}' that is not read: write it as a bullet, '- ...'",
                )
    return shown


def listed_words(text: str) -> tuple[str, ...]:
    return tuple(word.strip() for word in re.split(r"[,<>]", text) if word.strip())


def around_placeholders(text: str) -> tuple[str, str]:
    """`text` without its `<...>`, and what was inside them."""
    return ANGLED.sub(" , ", text), " , ".join(ANGLED.findall(text))


# However far it is indented, and quoted (`> ### Sintra`) too.
ANY_HEADING = re.compile(r"^[\s>]*#+\s*(.*?)\s*$")
PAGE_HEADINGS = frozenset({SUB_STOPS, SUB_WAYPOINTS, SUB_DECIDED, SUB_TO_DECIDE})


def mark_headings(body: list[Line]) -> tuple[list[Line], set[int]]:
    """The body with every mistyped heading (`###Sintra`, `#### Sintra`) written as a `###`, so
    that it ends the subsection above it, and the lines those headings are on."""
    mistyped = {
        line.number
        for line in body
        if ANY_HEADING.match(line.text) and not HEADING3.match(line.text)
    }
    marked = [
        Line(f"### {line.text.strip()}", line.number) if line.number in mistyped else line
        for line in body
    ]
    return marked, mistyped


def page_subsections(body: list[Line], report: Report) -> list[tuple[Line, list[Line]]]:
    """The `###` subsections of `## Page` that are read. Every other heading (`### vote x`,
    `###Vote x`, `#### Vote x`) is reported and the lines under it are left out, never counted
    as lines of the subsection above."""
    marked, _ = mark_headings(body)
    found = []
    for heading, lines in parse_subsections(marked):
        vote = SUB_VOTE.match(heading.text)
        if heading.text in PAGE_HEADINGS or (vote and clean(vote.group(1))):
            found.append((heading, lines))
        elif not (vote and vote.group(1)):  # `### Vote <id>`, the template's placeholder
            report.note(
                heading.number,
                "a heading of '## Page' that is not read, the lines under it are left out: "
                "a vote's is '### Vote <id>'",
            )
    return found


# `Currency:` as someone could write it by mistake: a bullet, a number, a quote, bold, code marks,
# lowercase, indented.
CURRENCY_LOOSE = re.compile(
    r"^\s*(?:(?:[->*+]|\d+[.)])\s*)*[*_`]*\s*currency\s*[*_`]*\s*[:=]\s*[*_`]*\s*(.*)$",
    re.IGNORECASE,
)
# The same line with no `:`, as "Currency EUR" or "Currency - EUR".
CURRENCY_NO_COLON = re.compile(
    r"^\s*(?:(?:[->*+]|\d+[.)])\s*)*[*_`]*\s*currency(?![^\W_])(?!\s*[*_`]*\s*[:=])[\W_]*(.*)$",
    re.IGNORECASE,
)
# The template's own explanation of the line, the one such line that is skipped. A test compares it
# with trips/_template.md.
CURRENCY_EXPLAINED = (
    "- `Currency:` optional, the currency the site converts prices to and opens in: `USD`, `EUR` or"
)


def read_currency(line: Line) -> str | None:
    """The code on a `Currency:` line, or None if it is another line, or one left empty or as
    the template's placeholder. Any other value stops the run: a typo never falls back to USD
    unnoticed. With no `:`, only one of the page's codes does ("Currency EUR"): the caller reports
    any other such line."""
    if line.text.strip() == CURRENCY_EXPLAINED:
        return None
    match = CURRENCY_LOOSE.match(line.text)
    value = match.group(1).strip() if match else ""
    if bare := CURRENCY_NO_COLON.match(line.text):
        word = re.match(r"[^\W_]*", bare.group(1))
        assert word is not None  # `*` matches nothing too
        code = word.group()
        value = code if code.upper() in PAGE_CURRENCIES else ""
    # Only a `<...>` that lists currencies to pick from is the template's: `<EUR>` is a choice.
    choices = sum(code in value for code in PAGE_CURRENCIES)
    if not value or (re.fullmatch(r"<[^<>]*>", value) and choices > 1):
        return None
    if not CURRENCY_LINE.match(line.text):
        raise CurrencyUnknown(
            f"line {line.number}: this currency line is not written as it is read. Write "
            f"'Currency: <code>' at the start of the line, with no bullet, mark or space before "
            f"it, and one of {', '.join(PAGE_CURRENCIES)}"
        )
    if value not in PAGE_CURRENCIES:
        raise CurrencyUnknown(
            f"line {line.number}: Currency: '{value[:20]}' is not a currency the "
            f"page knows. Write one of {', '.join(PAGE_CURRENCIES)}, or leave the "
            f"line out for {DEFAULT_CURRENCY}"
        )
    return value


def after_stops(lines: list[str], start: int) -> list[Problem]:
    """Every heading inside "Stops", which starts at `start`: those above the next `|` lines, when
    these have no `|---|` line under their first one. Such rows are of the table above, and would
    be lost, with their days shown under the stop before. Below a second heading they can be
    another section's bad table: there, only a row as wide as the stops' counts."""
    body = [Line(raw, number) for number, raw in enumerate(lines[start:], start=start + 1)]
    first = next((at for at, line in enumerate(body) if ANY_HEADING.match(line.text)), len(body))
    row = next((at for at in range(first, len(body)) if is_row(body[at].text)), len(body))
    under = body[row + 1 : row + 2]
    if row == len(body) or any(is_row(line.text) and is_rule(line) for line in under):
        return []
    headings = [line for line in body[first:row] if ANY_HEADING.match(line.text)]
    widths = {len(row_cells(line)) for line in body[:first] if is_row(line.text)}
    if len(headings) > 1 and len(row_cells(body[row])) not in widths:
        return []
    why = f"a heading inside '### {SUB_STOPS}': move it below the table, under another one"
    return [(line.number, why) for line in headings]


def read_page(lines: list[str], parts: dict[str, list[Line]], report: Report) -> Page:
    body = parts.get(SECTION_PAGE)
    if body is None:
        raise stopped(
            "the trip file has no '## Page' section. Add one, with a '### Stops' table "
            "(| Stop | Arrive | Nights | By | Coordinates | Label |), as trips/_template.md shows",
            report,
        )
    total = Line("", 0)
    private: tuple[str, ...] = ()
    hints: tuple[str, ...] = ()
    filled: list[bool] = []  # for each `Private words:` line
    currency: str | None = None
    wrong: CurrencyUnknown | None = None
    # The fields at the top end at the first `###`. A lesser heading among them (`# nota`) does
    # not end them: a private word or a wrong currency below it would go unnoticed.
    top = next((i for i, line in enumerate(body) if line.text.startswith("###")), len(body))
    for number, line in enumerate(body):
        try:
            value = read_currency(line)
        except CurrencyUnknown as error:
            value, wrong = None, wrong or error
        if CURRENCY_NO_COLON.match(line.text):
            report.note(
                line.number,
                "a line that starts with 'Currency' and is not read as the trip's currency: "
                "that is written 'Currency: <code>'",
            )
        if value:
            if currency not in (None, value):
                wrong = wrong or CurrencyUnknown(
                    f"line {line.number}: a second Currency: line says {value}, the first says "
                    f"{currency}. Leave only one"
                )
                continue
            if currency == value:
                report.note(line.number, "Currency: is written twice, with the same value")
            if number >= top:
                report.note(
                    line.number,
                    f"Currency: {value} is read, but its place is above the first '###' heading",
                )
            currency = value
    for line in body[:top]:
        if ANY_HEADING.match(line.text):
            report.note(
                line.number,
                "a heading of '## Page' that is not read: under it only Total:, Currency: and "
                "Private words: are",
            )
        elif match := TOTAL.match(line.text):
            total = Line(clean(match.group(1)), line.number)
            if not total.text and match.group(1).strip() not in ("", TEMPLATE_TOTAL):
                report.note(line.number, placeholder_left_out("'Total:'"))
        elif match := PRIVATE_WORDS.match(line.text):
            words = match.group(1).strip()
            filled.append("<" not in words and bool(listed_words(words)))
            if words != TEMPLATE_PRIVATE_WORDS:
                # A `<...>` never empties the list: what is in it is checked for too.
                outside, inside = around_placeholders(words)
                private += listed_words(outside)
                hints += listed_words(inside)
    subsections = page_subsections(body[top:], report)
    subs = {heading.text: lines for heading, lines in subsections}
    seen: dict[str, int] = {}
    for heading, _ in subsections:
        first = seen.setdefault(heading.text, heading.number)
        if first != heading.number and (done := REPEATED_HEADINGS.get(heading.text)):
            report.note(heading.number, f"'### {heading.text}' is also on line {first}: {done}")
    problems: list[Problem] = []
    tables = [heading.number for heading, _ in subsections if heading.text == SUB_STOPS]
    for number in tables:
        problems += after_stops(lines, number)
    for number in tables[1:]:
        problems.append((number, f"'### {SUB_STOPS}' is also on line {tables[0]}: leave one"))
    for name, columns in PAGE_TABLES.items():
        lost = check_tables(subs.get(name, []), columns, report, quote=name != SUB_STOPS)
        if name == SUB_STOPS:
            problems += lost
        else:
            for problem in lost:
                report.note(*problem)
    stops = parse_table(subs.get(SUB_STOPS, []))
    for table in read_tables(subs.get(SUB_STOPS, []))[0]:
        absent = [name for name in PAGE_TABLES[SUB_STOPS].required if name not in table.header]
        if absent:  # no row of it can be used: only its header is said
            why = f"the table of '### {SUB_STOPS}' has no column named {', '.join(absent)}"
            problems.append((table.line, why))
            stops = []
    if not stops and not problems:
        raise wrong or stopped(
            "the '## Page' section has no stop. Fill its '### Stops' table "
            "(| Stop | Arrive | Nights | By | Coordinates | Label |), one row per stop",
            report,
        )
    decided = page_list(SUB_DECIDED, subsections, "a decision", report)
    to_decide = page_list(SUB_TO_DECIDE, subsections, "an open question", report)
    votes = [
        (Line(clean(match.group(1)), heading.number), lines)
        for heading, lines in subsections
        if (match := SUB_VOTE.match(heading.text))
    ]
    return Page(
        total,
        private,
        hints,
        bool(filled) and all(filled),
        currency or DEFAULT_CURRENCY,
        stops,
        problems,
        parse_table(subs.get(SUB_WAYPOINTS, [])),
        decided,
        to_decide,
        votes,
        wrong,
    )


# Words in Travellers that are not names: counts, and the particles of a full name.
NOT_NAMES = frozenset(
    {
        "adulto", "adultos", "adulta", "adultas", "nino", "ninos", "nina", "ninas", "bebe",
        "bebes", "persona", "personas", "adult", "adults", "child", "children", "kid", "kids",
        "baby", "babies", "and", "del", "las", "los", "das", "dos", "van", "von", "der",
    }
)  # fmt: skip
WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")


def traveller_names(travellers: str) -> tuple[str, ...]:
    """Every capitalised word of the names in Basics' Travellers (after the ';' if there is
    one), so a first name alone is matched too. Ages, counts, short particles and words in
    lowercase are not names. Used when the line has the ';' form or `Private words:` is
    not filled in."""
    names = travellers.split(";", 1)[1] if ";" in travellers else travellers
    words = (word for word in WORD.findall(names) if len(word) > 2 and word[0].isupper())
    return tuple(dict.fromkeys(w for w in words if fold(w) not in NOT_NAMES))


# --------------------------------------------------------------------------------------
# Prices in the trip's currency: converted here, at the rates copy's rates, so the page only
# shows them
# --------------------------------------------------------------------------------------

# The currencies a page can convert to, with the name its Spanish text gives them. A trip
# picks one with `Currency:`; adding one is a line here and nothing on the page.
PAGE_CURRENCIES = {"USD": "dólares", "EUR": "euros", "UYU": "pesos uruguayos"}
DEFAULT_CURRENCY = "USD"
CURRENCY = re.compile(r"^[A-Z]{3}$")
# A price's leading amount, as the page reads it: at most 12 other characters before the number
# ("unos 5200 USD"), then the currency's three-letter code, if there is one.
LEADING_AMOUNT = re.compile(
    r"^\D{0,12}?(?P<number>\d[\d.,]*)\s*(?P<currency>[A-Z]{3})?(?![A-Za-z])"
)
# The trip file's way, and nothing else: `.` between thousands, `,` before one or two decimals.
# No thousands start with 0: "0.750" is a decimal.
CLEAR_NUMBER = re.compile(r"^(?:[1-9]\d{0,2}(?:\.\d{3})+|\d+)(?:,\d{1,2})?$")
# A price per litre, kg or km ("1.879 EUR per litre", the fuel prices' form) is not converted.
# "metro" is not here: on a trip it is the underground.
_MEASURE = (
    r"(?:litros?|litres?|liters?|lts?|l|kilos?|kilogramos?|kg|gramos?|g|km|kil[oó]metros?"
    r"|kilomet(?:er|re)s?|millas?|miles?|m[23²³]|kwh|gal[oó]n(?:es)?|gallons?)\b"
)
# Other things sold one by one or by time, whose price can have decimals.
_UNIT = (
    r"(?:unidad(?:es)?|botellas?|latas?|cajas?|piezas?|porci[oó]n(?:es)?|bolsas?|vasos?|copas?"
    r"|tazas?|docenas?|frascos?|pintas?|onzas?|libras?|horas?|minutos?|units?|bottles?|cans?"
    r"|boxes|box|pieces?|slices?|cups?|glass(?:es)?|dozens?|bags?|jars?|pints?|ounces?|oz|lbs?"
    r"|pounds?|hours?|minutes?)\b"
)
# "por", "each": what comes next is a unit. An article is one only right after the price.
_EACH = r"(?:/|\b(?:por|per|cada|each|every|for(?=\s+(?:one|an?|each|every)\b))\b)"
_ARTICLE = r"\b(?:el|la|al|the|una?|one)\b"
_COUNTED = r"(?:(?:cada|each|every|una?|el|la|one|an?)\s+|\d+\s*)?"
_START = r"^\s*\(?\s*"
_CLAUSE = r"[(,;]\s*"
# The unit right after the price ("/l", "por litro", "un litro", "(por litro)"), or opening a
# clause after it ("(nafta, por litro)"). "por km extra" is what a car hire adds, not its unit.
PRICED_PER_MEASURE = re.compile(
    rf"{_START}(?:(?:{_EACH}|{_ARTICLE})\s*{_COUNTED}|\b[ax]\s+){_MEASURE}"
    rf"|{_CLAUSE}{_EACH}\s*{_COUNTED}{_MEASURE}(?!\s+(?:extra|adicional|additional))",
    re.IGNORECASE,
)
# With a `.` in the number, a measure said anywhere near it is enough to doubt it. Without one
# the amount is clear, and "450 EUR, km ilimitados" is a price like any other.
MEASURE_NEAR = re.compile(
    rf"^\W*{_MEASURE}|{_START}\d+\s*{_MEASURE}"
    rf"|(?:(?:{_EACH}|\b(?:el|al|the)\b)\s*{_COUNTED}|\b[ax]\s+){_MEASURE}",
    re.IGNORECASE,
)
MEASURE_BEFORE = re.compile(rf"\b{_MEASURE}", re.IGNORECASE)
PRICED_PER_UNIT = re.compile(
    rf"(?:{_START}|{_CLAUSE}){_ARTICLE}\s*{_COUNTED}{_UNIT}|{_EACH}\s*{_COUNTED}{_UNIT}",
    re.IGNORECASE,
)
# Where a unit of any other name can be: `opens` when it is right after the price or opens a
# clause. Elsewhere only "por" and "per" say one, and a `/` never does ("ida/vuelta").
PER_ANYTHING = re.compile(
    rf"(?P<opens>{_START}|{_CLAUSE})?(?P<how>/|\b(?:por|per|cada|each)\b)\s*", re.IGNORECASE
)
_COUNT = (
    r"(?:\d+|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|two|three|four|five|six|seven"
    r"|eight|nine|ten)"
)
# What a price can be per with a `.` that is still between thousands: nights, people, the trip.
KNOWN_UNIT = re.compile(
    rf"^(?:(?:la|las|el|los|una?|cada|tod[oa]s?|the|one|all|{_COUNT})\s+)*"
    rf"(?:noches?|nights?|d[ií]as?|days?|semanas?|weeks?|mes(?:es)?|months?|personas?|persons?"
    rf"|people|parejas?|adult[oa]s?|adults?|niñ[oa]s?|child|children|pasajer[oa]s?|passengers?"
    rf"|cabeza|viajes?|trips?|tramos?|trayectos?|habitaci[oó]n(?:es)?|rooms?|autos?|coches?|cars?"
    rf"|ida|vuelta|way|round|vuelos?|flights?|pasajes?|billetes?|tickets?"
    rf"|(?:tod[oa]s?|un[oa]|one|{_COUNT})(?!\s+(?!de\b|of\b)\w))\b",
    re.IGNORECASE,
)
# A rate outside this is a broken copy, not a currency.
RATE_RANGE = (Decimal("1e-9"), Decimal("1e9"))
CENTS_BELOW = Decimal(10)  # below 10 units, two decimals; from 10, whole units
GROUPED_FROM = 10_000  # "14.714", but "2436": four digits take no thousands point


@dataclass(frozen=True, slots=True)
class Rate:
    per_unit: Decimal  # how many units of the currency one unit of the trip's currency bought
    day: date  # the date of that rate


def spanish(value: Decimal) -> str:
    """A rounded amount the trip file's way: "14.714", "2436", "2,58"."""
    whole, _, cents = f"{value:f}".partition(".")
    if int(whole) >= GROUPED_FROM:
        whole = f"{int(whole):,}".replace(",", ".")
    return f"{whole},{cents}" if cents else whole


def unknown_unit(after: str) -> bool:
    """Whether the words after a price say it is per something KNOWN_UNIT does not name."""
    for match in PER_ANYTHING.finditer(after):
        how, unit = match.group("how"), after[match.end() :]
        in_brackets = after.count("(", 0, match.start()) > after.count(")", 0, match.start())
        if match.group("opens") is None and (how.lower() not in ("por", "per") or in_brackets):
            continue
        if how == "/" and match.start() > 0:
            continue
        # "1.250 EUR each" names no unit; "por Iberia" names who sells it.
        if not re.match(r"\w", unit) or (how.islower() and unit[0].isupper()):
            continue
        if not KNOWN_UNIT.match(unit):
            return True
    return False


def unit_doubt(number: str, before: str, after: str) -> str | None:
    """Why the words round an amount leave it uncertain, or None: `before` and `after` are the
    text on each side of the number and its currency."""
    measured = "a price per litre, kg, km or the like"
    if PRICED_PER_MEASURE.search(after):
        return measured
    if "." in number:
        if MEASURE_BEFORE.search(before) or MEASURE_NEAR.search(after):
            return measured
        if PRICED_PER_UNIT.search(after) or unknown_unit(after):
            return f"'{number}' is per a unit not known, its '.' could be a decimal"
    return None


@dataclass(slots=True)
class Converter:
    """A price's leading amount in the trip's currency (`base`), or None and a report line
    saying why not."""

    source: Safe
    base: str  # a key of PAGE_CURRENCIES
    rates: dict[str, Rate]
    report: Report
    used: set[str] = field(default_factory=set)
    refused: bool = False  # a price in another currency was left as written

    def convert(self, text: str, line: int, source: str = "") -> Safe | None:
        match = LEADING_AMOUNT.match(text)
        currency = match.group("currency") if match else None
        if currency == self.base:
            return None
        if match is None or currency is None:
            reason = "no currency right after its amount" if match else "it starts with no amount"
            # "EUR 45" and "45 €" are prices all the same; "sin precio" is none.
            self.refused |= bool(re.search(r"\d", text.partition("(")[0]))
            self.report.note(
                line, f"price not converted to {self.base} ({reason}), shown as written"
            )
            return None
        number = match.group("number")
        # ".750": the point is part of the number, and no thousands start with it.
        if match.start("number") and (point := text[match.start("number") - 1]) in ".,":
            number = point + number
        if currency not in self.rates:
            reason = f"the rates copy has no rate for {currency}"
        elif not CLEAR_NUMBER.match(number):
            reason = f"'{number}' is not clearly written as 1.234,56"
        elif doubt := unit_doubt(number, text[: match.start("number")], text[match.end() :]):
            reason = doubt
        elif source_key(source) == source_key(FUEL_SOURCE):
            reason = "a fuel price that does not say 'per litre' or 'per kg'"
        else:
            try:
                amount = Decimal(number.replace(".", "").replace(",", "."))
                value = amount / self.rates[currency].per_unit
                step = Decimal("0.01") if value < CENTS_BELOW else Decimal(1)
                rounded = value.quantize(step, ROUND_HALF_UP)
                if rounded >= CENTS_BELOW:
                    rounded = value.quantize(Decimal(1), ROUND_HALF_UP)
            except DecimalException:
                reason = "its amount is too long to be a price"
            else:
                self.used.add(currency)
                return Safe(f"≈ {spanish(rounded)} {self.base}")
        self.refused = True
        self.report.note(line, f"price not converted to {self.base} ({reason}), shown as written")
        return None

    def json(self) -> dict | None:
        """The page's `rates`: the source and the currencies used, or None if none was."""
        if not self.used:
            return None
        return {
            "source": self.source,
            "to": {"code": Safe(self.base), "name": Safe(PAGE_CURRENCIES[self.base])},
            "currencies": [
                {
                    "code": Safe(code),
                    "date": self.rates[code].day,
                    "rate": Safe(spanish(self.rates[code].per_unit)),
                }
                for code in sorted(self.used)
            ],
        }


def read_rates(text: str, screener: Screener, base: str) -> Converter | None:
    """The rates file's usable rates against `base`, the trip's currency, or None when it has
    none. A bad currency is reported and left out; a file that is not {"source", "base",
    "rates": {...}} is unreadable, and so is one against another currency than `base`: its
    conversions would be wrong."""
    try:
        document = json.loads(text, parse_float=Decimal)
    except json.JSONDecodeError as error:
        raise RatesUnreadable(
            f"the rates file is not JSON ({error.msg}, line {error.lineno})"
        ) from None
    if (
        not isinstance(document, dict)
        or not isinstance(document.get("base"), str)
        or not CURRENCY.match(document["base"])
        or not isinstance(document.get("source"), str)
        or not isinstance(document.get("rates"), dict)
    ):
        raise RatesUnreadable(
            'the rates file is not {"source": ..., "base": <currency code>, "rates": {...}}'
        )
    if document["base"] != base:
        raise RatesUnreadable(
            f"the rates copy is against {document['base']}, the trip's currency is {base}: "
            f"write it again with scripts/fx_rates.py <trip.md> --base {base} <codes>, or move "
            f"it aside to render without the currency switch"
        )
    report = screener.report
    source = screen_copied(
        document["source"], "rates file", "the rates' source", "rates not used", screener
    )
    if source is None:
        return None
    rates = {}
    for code, entry in document["rates"].items():
        rate = entry.get("rate") if isinstance(entry, dict) else None
        day = entry.get("date") if isinstance(entry, dict) else None
        day = parse_iso(day) if isinstance(day, str) else None
        if not CURRENCY.match(code) or code == base:
            report.notes.append(
                f"rates file: '{code[:12]}' left out: not a currency code to convert"
            )
        # JSON's NaN and Infinity are read as floats, never as Decimal: refused here too.
        elif isinstance(rate, bool) or not isinstance(rate, Decimal | int) or not rate > 0:
            report.notes.append(f"rates file, {code}: left out: its rate is not a positive number")
        elif not RATE_RANGE[0] <= rate <= RATE_RANGE[1]:
            report.notes.append(f"rates file, {code}: left out: no currency has such a rate")
        elif day is None:
            report.notes.append(f"rates file, {code}: left out: its date is not yyyy-mm-dd")
        else:
            rates[code] = Rate(Decimal(rate), day)
    if not rates:
        report.notes.append("rates file: no usable rate, the page has no currency switch")
        return None
    return Converter(source, base, rates, report)


# --------------------------------------------------------------------------------------
# Options, days and the rest of the text
# --------------------------------------------------------------------------------------


SOURCE_LEFT_OUT = "source left out, the option stays"


def option_json(
    row: Option,
    section: Section,
    group: Safe | None,
    screener: Screener,
    fx: Converter | None = None,
) -> dict | None:
    cells = row.cells
    if not cells.get(COL_PAGE, "").strip():
        return None
    title = screener.text(
        Line(cells[COL_PAGE], row.line), "an option's title", "option dropped (its 'Page' cell)"
    )
    if title is None:
        return None
    note = screener.text(
        Line(cells.get(COL_PAGE_NOTE, ""), row.line),
        "an option's note",
        "'Page note' dropped, the option stays",
    )
    price = source = searched = None
    refused = None  # why the row's price or source is not published
    priced = bool(cells.get(COL_PRICE, "").strip())
    price_line = Line(cells.get(COL_PRICE, ""), row.line)
    written = cells.get(COL_SOURCE, "")
    link_line = Line(cells.get(COL_LINK, ""), row.line)
    kept_link = False  # the source is refused and its own link stays
    if priced or written.strip():
        searched = parse_iso(cells.get(COL_SEARCHED, ""))
        dated = priced and searched is not None
        source = screener.text(
            Line(written, row.line),
            "a source",
            "option dropped (its source)" if dated else SOURCE_LEFT_OUT,
        )
        # A private value in the source of a dated price drops the whole option. A cell of marks
        # or of an address alone is no source, and drops nothing.
        if source is None and dated and (text_reason(written) or plain(without_addresses(written))):
            return None
        refused = source_refusal(source.text if source else None)
        if priced and not refused:
            refused = amount_refusal(price_line.text, price_line.text)
        if priced and (refused or not dated):
            screener.report_private(price_line, "price left out, the option stays")
        elif priced:
            price = screener.text(price_line, "a price", "option dropped (its price)")
            if price is None:
                return None
        if refused:
            entry = SOURCES_BY_KEY.get(source_key(source.text)) if source else None
            kept_link = bool(
                not priced
                and entry
                and entry.own_link
                and entry.own_link(first_url(link_line.text))
            )
            what = ("price" if priced else "source") + ("" if kept_link else " and link")
            screener.report.note(row.line, f"{what} left out, the option stays: {refused}")
            price = source = searched = None
        elif searched is None:
            screener.report.note(
                row.line,
                "price left out: it needs a Source and a yyyy-mm-dd Searched date"
                if priced
                else "source left out: it needs a yyyy-mm-dd Searched date",
            )
            source = None
    link = label = None
    dropped = "link of this option dropped, the option stays"
    if refused and not kept_link:
        screener.report_private(link_line, dropped)
    else:
        link, label = screener.link(link_line, dropped)
        if kept_link:
            label = None  # free text: it can hold what Maps answered
    option_id = None
    if cells.get(COL_PAGE_ID, "").strip():
        option_id = screener.ident(
            Line(cells[COL_PAGE_ID], row.line),
            "a 'Page id'",
            "'Page id' dropped, no vote can point at this option",
        )
        if option_id is not None and option_id.text == NONE_OF_THEM:
            screener.report.note(
                row.line, f"'Page id' dropped: '{NONE_OF_THEM}' is the vote's own choice"
            )
            option_id = None
    return {
        "id": option_id,
        "section": section,
        "group": group,
        "title": title,
        "note": note,
        "price": price,
        "source": source,
        "searched": searched,
        "converted": fx.convert(price.text, row.line, source.text if source else "")
        if fx and price
        else None,
        "link": link,
        "link_label": label,
    }


LEG_PREFIX = re.compile(r"^Leg\s+\d+\s*,\s*", re.IGNORECASE)


def options_json(
    parts: dict[str, list[Line]], screener: Screener, fx: Converter | None = None
) -> list[dict]:
    found = []
    for name, section in OPTION_SECTIONS.items():
        body = parts.get(name, [])
        first_heading = next(
            (i for i, line in enumerate(body) if line.text.startswith("###")), None
        )
        groups: list[tuple[Safe | None, list[Line]]] = [(None, body[:first_heading])]
        for heading, lines in parse_subsections(body):
            # A Transport leg's heading is `Leg 1, Lisboa a Sintra`: the page shows the places.
            text = (
                LEG_PREFIX.sub("", clean(heading.text))
                if section is Section.TRANSPORT
                else clean(heading.text)
            )
            group = screener.text(
                Line(text, heading.number),
                "a heading",
                "heading dropped, its rows stay",
            )
            groups.append((group, lines))
        for group, lines in groups:
            for row in parse_table(lines):
                option = option_json(row, section, group, screener, fx)
                if option:
                    found.append((row.line, option))
    # A `Page id` on two rows could send a vote to either: no vote may point at it.
    lines_of: dict[str, list[int]] = {}
    for line, option in found:
        if option["id"] is not None:
            lines_of.setdefault(option["id"].text, []).append(line)
    for repeated, lines in lines_of.items():
        if len(lines) > 1:
            screener.report.note(
                lines[0],
                f"'Page id' {repeated} is on {len(lines)} rows (lines "
                f"{', '.join(map(str, lines))}): dropped from all, no vote can point at it",
            )
            for _, option in found:
                if option["id"] is not None and option["id"].text == repeated:
                    option["id"] = None
    return [option for _, option in found]


LEAD_BOLD = re.compile(r"^\*\*(?P<title>[^*]+?)\*\*\s*:?\s*(?P<text>.*)$")


def titled(line: Line, screener: Screener, what: str, dropped: str) -> dict | None:
    """A decision or a question as a card: a leading bold part (`**Auto:** ...`) is the title,
    the rest the text. The line is screened whole, then each part as it will be shown."""
    whole = screener.text(line, what, dropped)
    if whole is None:
        return None
    match = LEAD_BOLD.match(line.text.strip())
    if match:
        title = plain(without_addresses(match.group("title"))).rstrip(" :")
        text = plain(without_addresses(match.group("text")))
        if title and text:
            if reason := text_reason(title) or text_reason(text):
                screener.report.omit(line.number, dropped, reason)
                return None
            # The text starts the card's sentence once its title is split off.
            return {"title": Safe(title), "text": Safe(text[:1].upper() + text[1:])}
    return {"title": None, "text": whole}


def price_json(value: Line, screener: Screener, fx: Converter | None = None) -> dict | None:
    """A 'price' sub-line as the site shows it, or None: the screen refused it, or its source is
    not public or cannot be read."""
    safe = screener.text(value, "a price", "'price' sub-line dropped, its item stays")
    if safe is None:
        return None
    match = match_price(safe.text)
    refused = source_refusal(match.group("source").strip() if match else None)
    if match and not refused:
        # As written, addresses and all: the source's own bracket is the line's last.
        refused = amount_refusal(value.text, value.text.rpartition("(")[0])
    if refused:
        screener.report.note(value.number, f"'price' sub-line left out, its item stays: {refused}")
        return None
    assert match is not None  # with no match no source can be read, which is refused above
    converted = fx.convert(safe.text, value.number, match.group("source")) if fx else None
    searched = parse_iso(match.group("date"))
    if searched is None:
        screener.report.note(value.number, "the price line's date does not exist, shown as written")
        screener.report.warn(
            value.number, "a price line with a search date that does not exist is shown as written"
        )
        return {"text": safe, "converted": converted}
    return {
        "amount": Safe(match.group("amount").strip()),
        "source": Safe(match.group("source").strip()),
        "searched": searched,
        "converted": converted,
    }


def stop_for(day: date | None, stops: list[Stop]) -> Safe | None:
    """The stop a day belongs to: the last one that arrived on or before it (of two arriving
    the same day, the later in the table)."""
    if day is None:
        return None
    arrived = [
        (stop.arrive, index, stop.id) for index, stop in enumerate(stops) if stop.arrive <= day
    ]
    return Safe(max(arrived)[2]) if arrived else None


def days_json(
    text: str, stops: list[Stop], screener: Screener, fx: Converter | None = None
) -> tuple[list[dict], dict]:
    """The screened days, and the trip's screened header fields."""
    report = screener.report
    parsed = parse(text, report, SITE_SECTIONS)
    # The comparisons are the offline page's; the site reads its options with `options_json`.
    trip = screen(replace(parsed, comparisons=(), questions=()), report).trip
    raw_items = {item.line: item for day in parsed.days for item in day.items}

    def again(value: Line, what: str) -> Safe | None:
        return screener.text(value, what, f"{what} dropped")

    days = []
    for day in trip.days:
        items = []
        for item in day.items:
            title = again(Line(item.title, item.line), "a day item")
            if title is None:
                continue
            price = price_json(item.price, screener, fx) if item.price else None
            link = label = None
            raw = raw_items[item.line]
            # A link goes with its price, whoever refused the price: the screen or the sources.
            lost = raw.price is not None and price is None
            if lost and raw.link:
                report.note(
                    raw.link.number, "'link' sub-line left out with its price, its item stays"
                )
            # With no `item.link`, the first screen dropped the link and has reported it.
            if item.link and raw.link:
                dropped = "'link' sub-line dropped, its item stays"
                if lost:
                    screener.report_private(raw.link, dropped)
                else:
                    link, label = screener.link(raw.link, dropped)
            items.append(
                {
                    "start": again(Line(item.start, item.line), "a time"),
                    "end": again(Line(item.end, item.line), "a time"),
                    "kind": item.kind,
                    "title": title,
                    "price": price,
                    "link": link,
                    "link_label": label,
                    "notes": [n for n in (again(note, "a note") for note in item.notes) if n],
                }
            )
        if items:
            days.append(
                {
                    "number": int(day.number),
                    "date": day.when,
                    "label": again(Line(day.label, day.line), "a day heading"),
                    "stop": stop_for(day.when, stops),
                    "items": items,
                }
            )
    if parsed.dates.number and not parsed.dates.text:
        report.note(parsed.dates.number, "Dates holds no yyyy-mm-dd date, the site shows none")
    header = {
        "title": again(trip.title, "the title"),
        "updated": parse_iso(trip.updated.text),
        # Only the dates themselves go out: the rest of the line can hold private remarks.
        "dates": {
            "start": trip.when.start if trip.when else None,
            "end": trip.when.end if trip.when else None,
        },
        "has_open_questions": bool(parsed.questions),  # the owner's notes, never shown
    }
    return days, header


# --------------------------------------------------------------------------------------
# The notes copy: other people's text, going public
# --------------------------------------------------------------------------------------

WHOLE_TRIP = "viaje"
NOTE_TEXT_MAX = 500


def screen_copied(raw: str, where: str, what: str, dropped: str, screener: Screener) -> Safe | None:
    """Other people's text from a copy file, screened on a report of its own, so its report
    lines say which item (`where`) and not "line 0". Text that is kept is quoted in the report,
    for the owner to approve: the rules cannot tell everything a person would keep private."""
    # Line breaks JSON does not escape: raw, they would split the report line that quotes them.
    raw = LINE_BREAKS.sub(" ", raw)
    own = Report()
    safe = Screener(own, screener.flagged).text(Line(raw, 0), what, dropped)
    report = screener.report
    for found, entries in (
        (own.omitted, report.omitted),
        (own.notes, report.notes),
        (own.warnings, report.warnings),
    ):
        entries += [
            entry.replace("line 0", where, 1) if entry.startswith("line 0") else f"{where}: {entry}"
            for entry in found
        ]
    if safe is not None:
        # Quoted as JSON, so a line break in the text cannot pass for a report line.
        quoted = json.dumps(safe.text, ensure_ascii=False)
        report.warnings.append(f"{where}: {what} goes on the public page: {quoted}")
    return safe


def notes_json(text: str, stop_ids: set[str], screener: Screener) -> list[dict]:
    """The notes file's notes, each screened like the trip file's text.

    Only `stop`, `kind`, `text` and `src` are read. The note's own id is replaced by its place
    in the file, and every other key (an author, a user id, a time) is never read. A report
    line names a note by its place in the file, and quotes its text only when it is kept.
    """
    try:
        items = json.loads(text)
    except json.JSONDecodeError as error:
        raise NotesUnreadable(
            f"the notes file is not JSON ({error.msg}, line {error.lineno})"
        ) from None
    if not isinstance(items, list):
        raise NotesUnreadable("the notes file is not a list of notes")
    report = screener.report
    notes = []
    for number, item in enumerate(items, start=1):
        where = f"notes file, item {number}"
        if not isinstance(item, dict):
            report.notes.append(f"{where}: note dropped: it is not an object")
            continue
        source = item.get("src")
        if not isinstance(source, str) or source not in {s.value for s in NoteSource}:
            report.notes.append(f"{where}: note dropped: src is not 'db' or 'wa'")
            continue
        raw = item.get("text")
        if not isinstance(raw, str) or not raw.strip():
            report.notes.append(f"{where}: note dropped: it has no text")
            continue
        if len(raw) > NOTE_TEXT_MAX:
            report.notes.append(f"{where}: note dropped: longer than {NOTE_TEXT_MAX} characters")
            continue
        safe = screen_copied(raw, where, "a note's text", "note dropped", screener)
        if safe is None:
            continue
        stop = item.get("stop")
        if not isinstance(stop, str) or (stop != WHOLE_TRIP and stop not in stop_ids):
            report.notes.append(f"{where}: its stop is not on the trip, shown under the whole trip")
            stop = WHOLE_TRIP
        kind = item.get("kind")
        if not isinstance(kind, str) or kind not in {k.value for k in NoteKind}:
            report.notes.append(f"{where}: unknown kind, shown as '{NoteKind.NOTE.value}'")
            kind = NoteKind.NOTE
        notes.append(
            {
                "id": Safe(f"copia-{number}"),
                "stop": Safe(stop),
                "kind": NoteKind(kind),
                "text": safe,
                "src": NoteSource(source),
            }
        )
    return notes


# --------------------------------------------------------------------------------------
# Votes: decisions declared in the trip file, and the copy of the family's votes
# --------------------------------------------------------------------------------------

NONE_OF_THEM = "ninguna"  # the choice "Ninguna me convence", in every vote
VOTE_COMMENT_MAX = 200
VOTE_FIELD = re.compile(r"^- (Question|Detail|Status|Chosen)\s*:\s*(.*)$", re.IGNORECASE)
VOTE_OPTION = re.compile(r"^- Option\b\s*(.*)$")
VOTE_POINT = re.compile(r"^\s{2,}- (pro|con):\s*(.*)$")


@dataclass(slots=True)
class VoteDraft:
    """A `### Vote <id>` as written: its fields, and its options with their pros and cons."""

    id: Line
    fields: dict[str, Line] = field(default_factory=dict)
    options: list[tuple[Line, list[tuple[str, Line]]]] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)  # fields written twice, not the same


def read_vote(heading: Line, lines: list[Line], report: Report) -> VoteDraft:
    vote = VoteDraft(heading)
    for line in lines:
        if not line.text.strip():
            continue
        if match := VOTE_FIELD.match(line.text):
            name, value = match.group(1).capitalize(), clean(match.group(2))
            if name in vote.fields:
                report.note(line.number, f"'{name}' of a vote is written twice")
                if value != vote.fields[name].text:
                    vote.conflicts.append(name)
            vote.fields[name] = Line(value, line.number)
        elif match := VOTE_OPTION.match(line.text):
            vote.options.append((Line(clean(match.group(1)), line.number), []))
        elif (match := VOTE_POINT.match(line.text)) and vote.options:
            vote.options[-1][1].append((match.group(1), Line(clean(match.group(2)), line.number)))
        else:
            report.note(line.number, "a line of a vote that is not read: see trips/_template.md")
    return vote


def votes_json(
    page_votes: list[tuple[Line, list[Line]]], option_ids: set[str], screener: Screener
) -> list[dict]:
    """The open and decided votes, screened. What cannot be read is left out and reported."""
    report = screener.report
    found: list[dict] = []
    seen: set[str] = set()
    for heading, lines in page_votes:
        draft = read_vote(heading, lines, report)
        where = heading.number
        vote_id = screener.ident(draft.id, "a vote's id", "vote dropped (its id)")
        if vote_id is None:
            continue
        if vote_id.text in seen:
            report.note(where, f"vote dropped: the id {vote_id.text} is used twice")
            continue
        seen.add(vote_id.text)
        if draft.conflicts:
            report.note(
                where,
                f"vote {vote_id.text} held back: {', '.join(dict.fromkeys(draft.conflicts))} "
                "written twice with different values",
            )
            continue
        status_text = draft.fields.get("Status", Line("", where)).text.lower()
        if status_text not in {status.value for status in ChoiceStatus}:
            report.note(where, f"vote {vote_id.text} dropped: Status is not open, decided or draft")
            continue
        status = ChoiceStatus(status_text)
        if status is ChoiceStatus.DRAFT:
            report.note(where, f"vote {vote_id.text} is a draft: not on the page")
            continue
        question = draft.fields.get("Question", Line("", where))
        safe_question = screener.text(question, "a vote's question", "vote dropped (its question)")
        if safe_question is None:
            if not question.text:
                report.note(where, f"vote {vote_id.text} dropped: it has no Question")
            continue
        detail = screener.text(
            draft.fields.get("Detail", Line("", where)),
            "a vote's detail",
            "'Detail' dropped, the vote stays",
        )
        options: list[dict] = []
        for option_line, points in draft.options:
            option_id = screener.ident(option_line, "a vote's option", "option of a vote dropped")
            if option_id is None:
                continue
            if option_id.text not in option_ids:
                report.note(
                    option_line.number,
                    f"option {option_id.text} dropped: no row on the page has that 'Page id'",
                )
                continue
            if any(option["id"].text == option_id.text for option in options):
                report.note(option_line.number, f"option {option_id.text} is listed twice")
                continue
            kept: dict[str, list[Safe]] = {"pro": [], "con": []}
            for kind, point in points:
                safe = screener.text(point, f"a vote's {kind}", f"'{kind}' dropped")
                if safe is not None:
                    kept[kind].append(safe)
            options.append({"id": option_id, "pros": kept["pro"], "cons": kept["con"]})
        if len(options) < 2:
            report.note(where, f"vote {vote_id.text} dropped: it has fewer than 2 options")
            continue
        chosen = None
        if status is ChoiceStatus.DECIDED:
            chosen_text = draft.fields.get("Chosen", Line("", where)).text
            chosen = next((o["id"] for o in options if o["id"].text == chosen_text), None)
            if chosen is None:
                report.warn(
                    where,
                    f"vote {vote_id.text} is decided but Chosen is none of its options: "
                    "shown as open",
                )
                status = ChoiceStatus.OPEN
        found.append(
            {
                "id": vote_id,
                "question": safe_question,
                "detail": detail,
                "status": status,
                "chosen": chosen,
                "options": options,
            }
        )
    return found


def votes_copy_json(text: str, votes: list[dict], screener: Screener) -> date | None:
    """Count the votes file's votes into each vote's `copy`, and return its date.

    Only `decision`, `choice`, `comment` and `src` are read. A report line names a vote by its
    place in the file, and quotes its comment only when it is kept. With no readable `as_of`
    nothing is counted: the page could not say how old the counts are.
    """
    try:
        document = json.loads(text)
    except json.JSONDecodeError as error:
        raise VotesUnreadable(
            f"the votes file is not JSON ({error.msg}, line {error.lineno})"
        ) from None
    if not isinstance(document, dict) or not isinstance(document.get("votes"), list):
        raise VotesUnreadable('the votes file is not {"as_of": ..., "votes": [...]}')
    report = screener.report
    as_of_text = document.get("as_of")
    as_of = parse_iso(as_of_text) if isinstance(as_of_text, str) else None
    if as_of is None:
        report.warnings.append(
            "votes file: as_of is not a yyyy-mm-dd date: none of its votes is on the page"
        )
        return None
    by_id = {vote["id"].text: vote for vote in votes}
    for number, item in enumerate(document["votes"], start=1):
        where = f"votes file, item {number}"
        if not isinstance(item, dict):
            report.notes.append(f"{where}: vote dropped: it is not an object")
            continue
        source = item.get("src")
        if not isinstance(source, str) or source not in {s.value for s in NoteSource}:
            report.notes.append(f"{where}: vote dropped: src is not 'db' or 'wa'")
            continue
        vote = by_id.get(item.get("decision")) if isinstance(item.get("decision"), str) else None
        if vote is None:
            report.notes.append(f"{where}: vote dropped: its decision is not on the page")
            continue
        choice = item.get("choice")
        counts = {count["option"].text: count for count in vote["copy"]["counts"]}
        if not isinstance(choice, str) or choice not in counts:
            report.notes.append(f"{where}: vote dropped: its choice is not an option of the vote")
            continue
        counts[choice][source] += 1
        comment = item.get("comment")
        if comment is None or (isinstance(comment, str) and not comment.strip()):
            continue
        if choice != NONE_OF_THEM:
            report.notes.append(f"{where}: comment not shown: only a '{NONE_OF_THEM}' vote has one")
        elif not isinstance(comment, str) or len(comment) > VOTE_COMMENT_MAX:
            report.notes.append(
                f"{where}: comment dropped, the vote stays: not text of at most "
                f"{VOTE_COMMENT_MAX} characters"
            )
        elif safe := screen_copied(
            comment, where, "a vote's comment", "comment dropped, the vote stays", screener
        ):
            vote["copy"]["comments"].append({"text": safe, "src": NoteSource(source)})
    return as_of


# --------------------------------------------------------------------------------------
# Tips: short advice per stop, each with the page it came from
# --------------------------------------------------------------------------------------

TIP = re.compile(r"^\*\*(?P<lead>[^*]+?)\*\*\s*(?P<rest>.*)$")
_LINK = rf"\[[^\]]*\]\({LINK_TARGET}\)"
# One source at the end of a tip: `(Oficial: [a](...), [b](...))` or
# `(Viajeros, mayo de 2024: [c](...))`.
_SOURCE = (
    rf"\((?P<kind>[^(),:\[\]]+?)\s*(?:,\s*(?P<when>[^():\[\]]+?))?\s*:\s*"
    rf"(?P<links>{_LINK}(?:\s*,\s*{_LINK})*)\s*\)"
)
TIP_SOURCE = re.compile(rf"{_SOURCE}\s*$")
SOURCE_ANYWHERE = re.compile(_SOURCE)
# What may be written between one source and the next, besides a space.
BETWEEN_SOURCES = re.compile(r"(?:\s*[,;])?(?:\s+[ye])?\s*$")
# The labels a trip file writes, folded: "Guía" is read as "guia".
SOURCE_KINDS = {
    "oficial": SourceKind.OFFICIAL,
    "viajeros": SourceKind.TRAVELLERS,
    "guia": SourceKind.GUIDE,
}
KIND_LABELS = "'Oficial', 'Viajeros' or 'Guía'"
NO_LABEL = "enlace"
LABEL_WORDS = re.compile(r"\b(?:oficial|viajeros|gu[ií]a)\b", re.IGNORECASE)
# Stands for a link while the words round it are read. A private-use character: it is no letter,
# space or mark, and one written in the trip file is taken out first.
LINK_MARK = "\ue000"


def unfilled(text: str) -> bool:
    """A bullet still as the template has it: placeholders and a source's label, no word more."""
    rest, placeholders = PLACEHOLDER.subn(" ", text)
    if not text.strip():
        return True
    return placeholders > 0 and not re.search(r"\w", LABEL_WORDS.sub(" ", rest))


def https_link(text: str, line: int, dropped: str, screener: Screener) -> dict | None:
    """A markdown link as {"link", "link_label"}, if it passes the screen and is https: the page
    shows no other link."""
    url, label = screener.link(Line(text, line), dropped)
    if url is None or urlsplit(url.text).scheme.lower() != "https":
        return None
    return {"link": url, "link_label": label}


def tip_text(text: str, line: int, screener: Screener) -> list[dict]:
    """The text after a tip's lead, in pieces: plain text, and the links written inside it."""
    pieces: list[dict] = []
    text = text.replace(LINK_MARK, "")
    links = [*MD_LINK.finditer(text), None]
    # The marks go before the split: `**[mapa](...)** antes` has its space after the `**`.
    segments = plain(MD_LINK.sub(LINK_MARK, text)).split(LINK_MARK)
    for words, match in zip(segments, links, strict=True):
        safe = screener.text(
            Line(words.strip(), line), "a tip's text", "tip's text dropped, the tip stays"
        )
        if words.isspace() and pieces and match:
            pieces.append({"text": Safe(" "), "link": None})
        elif safe is not None:
            # Each piece is trimmed by the screen: the spaces between pieces are put back.
            before = " " if words[:1].isspace() and pieces else ""
            after = " " if words[-1:].isspace() and match else ""
            pieces.append({"text": Safe(before + safe.text + after), "link": None})
        if match is None:
            break
        found = https_link(match.group(0), line, "link in a tip's text dropped", screener)
        if found:
            pieces.append({"text": found["link_label"] or Safe(NO_LABEL), "link": found["link"]})
        # Without its link, the label stays as words, screened like the rest of the text.
        elif label := screener.text(
            Line(match.group(1).strip(), line), "a tip's text", "a link's words in a tip dropped"
        ):
            pieces.append({"text": label, "link": None})
    return pieces


def joins(parts: list[str]) -> Iterable[str]:
    """The parts read one after another: with a space between them, and with each run of
    neighbours joined with nothing, since a value can be split between any of them ("QWK" and
    "RTP" after "horarios"). The rules look for whole words, so one join of all is not enough."""
    yield " ".join(parts)
    for start in range(len(parts)):
        for end in range(start + 2, len(parts) + 1):
            yield " ".join([*parts[:start], "".join(parts[start:end]), *parts[end:]])


# Dates, in a source ("16 dic 2026", "16/12/26") or in a label ("horarios 2026").
_FULL_MONTH = (
    r"(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|sep?tiembre|octubre|noviembre|diciembre"
    r"|january|february|march|april|may|june|july|august|september|october|november|december)"
)
_MONTH = rf"(?:{_FULL_MONTH}|ene|feb|mar|abr|may|jun|jul|ago|sept?|set|oct|nov|dic|jan|apr|aug|dec)"
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
_NTH = r"(?:[ºª°]|(?:er|st|nd|rd|th)\b)?"
_DAYS = rf"{_DAY}{_NTH}(?:\s*(?:[-–]|\b(?:al?|y|and|to)\b)\s*{_DAY}{_NTH})?"
_GAP = r"(?:\s+(?:del?\s+)?|[/-])"
_YEAR = r"(?:19|20)\d{2}"
# After a month ("Dec 16", "dic 26"), and the short year of "16/12/26". A higher one ("mar 45") is
# no date a source has: it can be a piece of a longer number.
_SHORT = r"(?:[0-2]\d|3[01])"
# Never a part of a longer number: its other digits would be left out of what is looked for.
_ALONE = r"(?<!\w)(?<!\d[/.\-\s])"
_ENDS = r"(?!\w|[/.\-\s]\d)"
_NUMBERS = rf"{_ALONE}\d{{1,4}}(?:[/.–-]\d{{1,4}})*{_ENDS}"
SOURCE_DATE = re.compile(
    rf"{_ALONE}(?:{_DAYS}{_GAP})?{_MONTH}\b\.?(?:{_GAP}(?:{_YEAR}|{_SHORT}|{_DAY}{_NTH}))?{_ENDS}|{_NUMBERS}",
    re.IGNORECASE,
)
# Short names only with a year: "12 mar" in a label can be a house number and the sea.
LABEL_DATE = re.compile(
    rf"{_ALONE}(?:{_DAYS}{_GAP})?(?:{_FULL_MONTH}\b|{_MONTH}\b\.?(?={_GAP}{_YEAR}{_ENDS}))"
    rf"(?:{_GAP}{_YEAR})?{_ENDS}|{_NUMBERS}",
    re.IGNORECASE,
)


def is_season(parts: list[str]) -> bool:
    """Whether these are a year and a later one: "2024/25", "2024/2026"."""
    if len(parts) != 2 or not re.fullmatch(_YEAR, parts[0]):
        return False
    if len(parts[1]) == 2:
        return int(parts[1]) == (int(parts[0]) + 1) % 100
    return bool(re.fullmatch(_YEAR, parts[1])) and parts[0] < parts[1]


def is_day(text: str) -> bool:
    """Whether this is a day of the calendar: "16/12/26", "2026-12-16", "12/16/2026"."""
    marks, parts = set(re.findall(r"\D", text)), re.split(r"\D", text)
    if len(parts) != 3 or len(marks) != 1:
        return False
    year, month, day = parts if len(parts[0]) == 4 else reversed(parts)
    if not re.fullmatch(rf"{_YEAR}|{_SHORT}", year):
        return False
    # In English the month can come first.
    orders = [(month, day), (day, month)] if marks == {"/"} else [(month, day)]
    for first, second in orders:
        with suppress(ValueError):
            date(int(year) if len(year) == 4 else 2000 + int(year), int(first), int(second))
            return True
    return False


def is_date(text: str) -> bool:
    """Whether a match of SOURCE_DATE is a date: its shape alone lets "2019/45" by."""
    if re.search(r"[^\W\d_]", text):
        return True  # it names a month
    if is_day(text) or re.fullmatch(_YEAR, text):
        return True
    marks, parts = set(re.findall(r"\D", text)), re.split(r"\D", text)
    if "/" in marks and len(marks) == 2:
        # "16-18/12/2026", "16/12/2026-18/12/2026"
        ends = re.split(r"[–-]", text)
        return (
            len(ends) == 2
            and is_day(ends[1])
            and (is_day(ends[0]) or bool(re.fullmatch(_DAY, ends[0])))
        )
    if len(parts) != 2:
        return False
    if is_season(parts):
        return True
    months = [part for part in parts if not re.fullmatch(_YEAR, part)]
    if len(months) == 1:
        return 1 <= int(months[0]) <= 12
    # "16/12"; with a `.` or a `-` it is any other number.
    return marks == {"/"} and is_day(f"{text}/2000")


def is_label_date(text: str) -> bool:
    """The same for a label, where a year and a month ("1950/12") or a short year can be a house
    number: only a bare year, a whole date or a season."""
    if re.search(r"[^\W\d_]", text) or re.fullmatch(_YEAR, text):
        return True
    parts = re.split(r"[/.-]", text)
    whole = is_day(text) and any(re.fullmatch(_YEAR, part) for part in parts)
    return is_date(text) and (whole or is_season(parts))


def without_dates(when: str, instead: str) -> str:
    """A source's date field with `instead` for each date in it. Any other digits stay."""
    return SOURCE_DATE.sub(lambda m: instead if is_date(m.group()) else m.group(), when)


def with_slashes(source: re.Match[str]) -> str:
    """A source with "16-12-2026" as "16/12/2026" in its date field: with a `-` or a `.` between
    them, its eight digits read as a long number."""
    when = source.group("when")
    if not when or fold(source.group("kind").strip()) not in SOURCE_KINDS:
        return source.group()

    def slashed(match: re.Match[str]) -> str:
        parts = re.split(r"[/.-]", match.group())
        whole = is_day(match.group()) and len(parts[2]) == 4
        return "/".join(parts) if whole else match.group()

    start, end = (at - source.start() for at in source.span("when"))
    text = source.group()
    return text[:start] + SOURCE_DATE.sub(slashed, when) + text[end:]


# The rules for a value on its own. The others pair a word with a number near it ("tarjeta",
# "avenida"), so a date in a source would drop any tip with such a word.
# Looked up by name, so that a rule renamed in trip_page.py stops the script here, never the check.
_RULES = {rule.name: rule for rule in TEXT_RULES}
VALUE_RULES = (_RULES["long-number"], _RULES["booking-code"])


BIRTH_RULE = _RULES["birth"]
# Stands for a source's date where codes and long numbers are looked for: whatever is next to it is
# never read as one value with it.
BARRIER = " | "
# A price that ends a text: its "EUR" and the label after it ("EAV") are not one code.
PRICE_AT_END = re.compile(rf"(?<![\w.,])\d[\d.,]*\s*(?:{'|'.join(CURRENCIES)})$")


def undated(label: str) -> str:
    """A label without its dates, unless it is digits only and no whole date: those can be a
    house number or a piece of an id."""
    rest = LABEL_DATE.sub(lambda m: " " if is_label_date(m.group()) else m.group(), label)
    return rest if re.search(r"[^\W\d_]|\d[-/.]\d", label) else label


def joined_reason(parts: list[str]) -> str | None:
    """Why these must be left out when they are read together, or None."""
    return next(filter(None, map(text_reason, joins(parts))), None)


def rule_reason(parts: list[str], rules: tuple[Rule, ...]) -> str | None:
    """The same by these rules alone."""
    return next((r.reason for text in joins(parts) for r in rules if r.hit(text)), None)


def tip_json(line: Line, screener: Screener) -> dict | None:
    """One tip, or None and a report line saying why it is left out."""
    report = screener.report
    line = Line(SOURCE_ANYWHERE.sub(with_slashes, line.text), line.number)
    if reason := text_reason(line.text):
        report.omit(line.number, "tip dropped", reason)
        return None
    match = TIP.match(line.text)
    if not match:
        report.note(line.number, "tip left out: it does not start with a **bold** lead")
        return None
    rest = match.group("rest").strip()
    found = []
    while source := TIP_SOURCE.search(rest):
        found.insert(0, source)
        rest = rest[: source.start()].rstrip()
        # "(Oficial: ...), (Viajeros: ...)": the comma goes only when a source comes before it.
        before = BETWEEN_SOURCES.sub("", rest)
        if TIP_SOURCE.search(before):
            rest = before
    # As the page shows it, each link as its label: a value split by links is whole here.
    shown = plain(without_addresses(line.text[: match.start("rest")] + rest))
    if reason := text_reason(shown):
        report.omit(line.number, "tip dropped", reason)
        return None
    lead = screener.text(Line(match.group("lead"), line.number), "a tip's lead", "tip dropped")
    if lead is None:
        return None
    sources = []
    unread: list[str] = []  # why each source written at the end of the line was not kept
    for source in found:
        kind = SOURCE_KINDS.get(fold(source.group("kind").strip()))
        if kind is None:
            report.note(line.number, f"a tip's source left out: it is not {KIND_LABELS}")
            unread.append(f"a label that is not {KIND_LABELS}")
            continue
        when = None
        if source.group("when"):
            when = screener.text(
                Line(source.group("when"), line.number),
                "a source's date",
                "source's date dropped",
            )
        elif kind is SourceKind.TRAVELLERS:
            report.note(line.number, "a travellers' source without the post's date")
        links = [
            link
            for written in MD_LINK.finditer(source.group("links"))
            if (link := https_link(written.group(0), line.number, "a tip's link", screener))
        ]
        if links:
            sources.append({"kind": kind, "when": when, "links": links})
        else:
            unread.append("no https link that passed the checks")
    if not sources:
        why = (
            "it has no source at the end of the line, as (Oficial: [label](https://...))"
            if not unread
            else "no source it can show: " + "; ".join(dict.fromkeys(unread))
        )
        report.note(line.number, f"tip left out: {why} (no link, no tip)")
        return None
    if any(fold(s.group("kind").strip()) in SOURCE_KINDS for s in SOURCE_ANYWHERE.finditer(rest)):
        report.note(
            line.number, "a source before the end of the tip's line is shown as text, not a source"
        )
    pieces = tip_text(rest, line.number, screener)
    # Once more on what is written: a piece left out can join the ones on each side of it.
    # Stripped: with no text, the lead is what the first source's label can go on from.
    written = f"{lead.text} {''.join(piece['text'].text for piece in pieces)}".strip()
    if reason := text_reason(written):
        report.omit(line.number, "tip dropped", reason)
        return None
    # The sources come after the text: a value can be split between it and them, or among them.
    # Their labels are read alone and with each source's date before them.
    labels = [[x["link_label"].text for x in s["links"] if x["link_label"]] for s in sources]
    dates = [[s["when"].text] if s["when"] else [] for s in sources]
    shown_after = [
        [text for group in labels for text in group],
        [t for day, group in zip(dates, labels, strict=True) for t in day + group],
    ]
    labels_undated = [undated(text) for text in shown_after[0]]
    dates_undated = [without_dates(text, " ") for day in dates for text in day]
    # A date is no piece of a value, but any other digits before the labels can be.
    dates_apart = [
        text
        for day, group in zip(dates, labels, strict=True)
        for text in [*(without_dates(d, BARRIER) for d in day), *group]
    ]
    own_text = written + BARRIER if PRICE_AT_END.search(written) else written
    all_labels, in_order = shown_after
    if reason := (
        rule_reason([own_text, *all_labels], VALUE_RULES)
        or rule_reason([own_text, *dates_apart], VALUE_RULES)
        # With the dates in their place, and last: one can sit between the halves of "nació".
        or rule_reason([own_text, *in_order], (BIRTH_RULE,))
        or rule_reason([own_text, *all_labels, *(d for day in dates for d in day)], (BIRTH_RULE,))
        or joined_reason([own_text, *labels_undated])
        or joined_reason([own_text, *dates_undated, *labels_undated])
    ):
        report.omit(line.number, "tip dropped (its text and its sources, read together)", reason)
        return None
    # A label's year ("horarios 2026") drops no tip, but it can be a house number: the owner says.
    if reason := joined_reason([own_text, *all_labels]):
        report.warn(line.number, f"a tip, read with its sources' labels: {reason}")
    across = [shown, *(text for after in shown_after for text in joins([written, *after]))]
    alone = [lead.text, *(p["text"].text for p in pieces)]
    alone += [text for group in labels + dates for text in group]
    flagged = {word for text in alone for word in screener.names_in(text)}
    found_across = [word for text in across for word in screener.names_in(text)]
    for word in dict.fromkeys(found_across):
        if word not in flagged:
            report.warn(
                line.number,
                f"a tip, read across its links, holds '{word}' (a traveller's name or private "
                "word)",
            )
    return {"lead": lead, "text": pieces, "sources": sources}


def tips_json(parts: dict[str, list[Line]], stops: list[Stop], screener: Screener) -> list[dict]:
    """The `## Tips` groups: the route's stops in order, then the headings that name no stop."""
    report = screener.report
    groups: dict[str, dict] = {}
    body, mistyped = mark_headings(parts.get(SECTION_TIPS, []))
    for heading, lines in parse_subsections(body):
        if heading.number in mistyped:
            report.note(
                heading.number,
                "a heading of '## Tips' that is not read, the tips under it are left out: a "
                "stop's is '### <stop>'",
            )
            continue
        written = clean(heading.text)
        if not written:  # the template's placeholder, or nothing
            if any(not unfilled(line.text.strip("-*+ \t")) for line in lines):
                report.note(
                    heading.number,
                    "tips left out: the heading above them names no stop, it is empty or still "
                    "the template's placeholder",
                )
            continue
        name = screener.text(
            Line(written, heading.number), "a tips heading", "tips under this heading dropped"
        )
        if name is None:
            continue
        tips = []
        for line in lines:
            if not line.text.strip():
                continue
            bullet = BULLET.match(line.text)
            if not bullet:
                report.note(line.number, "a line under a tips heading that is not read")
            elif unfilled(bullet.group(1)):
                continue
            elif not clean(bullet.group(1)):
                report.note(
                    line.number,
                    "tip left out: it still holds a placeholder, text between < and > (a web "
                    "address is written [label](https://...))",
                )
            elif tip := tip_json(Line(bullet.group(1), line.number), screener):
                tips.append(tip)
        if not tips:
            continue
        index = next((i for i, stop in enumerate(stops) if stop.folded == fold(written)), None)
        if index is None:
            report.note(
                heading.number,
                f"tips under '{name.text}' name no stop: shown last, under their own name",
            )
        key = f"stop:{index}" if index is not None else f"name:{fold(name.text)}"
        group = groups.setdefault(
            key,
            {
                "order": (0, index) if index is not None else (1, len(groups)),
                "stop": Safe(stops[index].id) if index is not None else None,
                "name": name,
                "tips": [],
            },
        )
        group["tips"] += tips
    ordered = sorted(groups.values(), key=lambda group: group["order"])
    return [{key: value for key, value in g.items() if key != "order"} for g in ordered]


SITE_LINK = re.compile(r"^- Link:\s*(.*)$")
SITE_HOST = "claude.ai"


def site_link(parts: dict[str, list[Line]], screener: Screener) -> Safe | None:
    """`## Trip site` Link, for the votes' WhatsApp text: a https://claude.ai/ address only,
    checked on the address that is published (a markdown link's target, not the line as
    written). Nothing else of that section is read."""
    for line in parts.get(SECTION_TRIP_SITE, []):
        match = SITE_LINK.match(line.text)
        if not match or not clean(match.group(1)):
            continue
        safe, _ = screener.link(
            Line(clean(match.group(1)), line.number), "Trip site Link left out of the votes"
        )
        if safe is None:
            return None
        parts_of_url = urlsplit(safe.text)
        if (parts_of_url.scheme, parts_of_url.netloc) != ("https", SITE_HOST):
            screener.report.note(
                line.number,
                f"Trip site Link is not a https://{SITE_HOST}/ address: not in the votes",
            )
            return None
        screener.report.warn(
            line.number,
            "the votes' WhatsApp text carries Trip site Link: check it is this trip's page",
        )
        return safe
    return None


# --------------------------------------------------------------------------------------
# Map data
# --------------------------------------------------------------------------------------

Point = tuple[float, float]  # (lon, lat)
Ring = list[Point]


@dataclass(frozen=True, slots=True)
class Shape:
    """One polygon of the map data: its outer ring first, then its holes."""

    key: str
    rings: tuple[Ring, ...]
    box: tuple[float, float, float, float]  # lon min, lat min, lon max, lat max


def continuous(ring: Ring) -> Ring:
    """The ring without jumps across the 180 degree meridian.

    A ring that crosses it in the data steps from +180 to -180 between two points; each such
    step is undone by moving the rest of the ring a whole turn, so the ring stays in one piece.
    A ring that goes round a pole (Antarctica) then ends a turn away from where it started: it
    is closed along that pole.
    """
    if not ring:
        return ring
    out: Ring = [ring[0]]
    shift = 0.0
    for (lon0, _), (lon1, lat1) in zip(ring, ring[1:], strict=False):
        step = lon1 - lon0
        if step > 180:
            shift -= 360.0
        elif step < -180:
            shift += 360.0
        out.append((lon1 + shift, lat1))
    turned = out[-1][0] - out[0][0]
    if abs(turned) > 180:
        pole = math.copysign(90.0, sum(lat for _, lat in out))
        out += [(out[-1][0], pole), (out[0][0], pole)]
    return out


def load_shapes(path: Path, collection: str) -> list[Shape]:
    """The polygons of one TopoJSON geometry collection, with their holes."""
    topology = json.loads(path.read_text(encoding="utf-8"))
    (sx, sy), (tx, ty) = topology["transform"]["scale"], topology["transform"]["translate"]
    arcs = []
    for arc in topology["arcs"]:
        x = y = 0
        points = []
        for dx, dy in arc:
            x += dx
            y += dy
            points.append((x * sx + tx, y * sy + ty))
        arcs.append(points)

    def ring(indexes: list[int]) -> Ring:
        out: Ring = []
        for index in indexes:
            arc = arcs[index] if index >= 0 else arcs[~index][::-1]
            out += arc if not out else arc[1:]
        return continuous(out)

    shapes = []
    for number, geometry in enumerate(topology["objects"][collection]["geometries"]):
        key = str(geometry.get("id") or geometry.get("properties", {}).get("name") or number)
        if geometry["type"] == "Polygon":
            polygons = [geometry["arcs"]]
        elif geometry["type"] == "MultiPolygon":
            polygons = geometry["arcs"]
        else:
            continue
        for polygon in polygons:
            rings = tuple(ring(r) for r in polygon)
            xs = [p[0] for r in rings for p in r]
            ys = [p[1] for r in rings for p in r]
            shapes.append(Shape(key, rings, (min(xs), min(ys), max(xs), max(ys))))
    return shapes


def atlas_files(atlas: Path) -> tuple[Path, Path]:
    countries, land = atlas / COUNTRIES_FILE, atlas / LAND_FILE
    if not countries.is_file() or not land.is_file():
        raise AtlasMissing(
            f"the map data is not installed ({countries} or {land} is missing). Run: {INSTALL}"
        )
    return countries, land


# --------------------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------------------

W = 1000.0
PAD = 0.15
MIN_SPAN = 1.0  # degrees: one stop, or stops very close together, still get an area
MIN_K = 0.2
ASPECT = (0.5, 1.6)  # height / width
NEARBY_COUNTRY = 0.5  # degrees: a stop at sea takes the nearest country this close
LABEL_CHAR_W, LABEL_H, PIN_R, LABEL_GAP = 9.0, 18.0, 7.0, 4.0
SIDES = (Side.RIGHT, Side.LEFT, Side.TOP, Side.BOTTOM)
GLOBE, GLOBE_R = 600.0, 255.0


def wrap(lon: float, centre: float) -> float:
    """The longitude moved by whole turns to within 180 degrees of `centre`."""
    return centre + ((lon - centre + 180.0) % 360.0 - 180.0)


def central_longitude(lons: list[float]) -> float:
    """The middle of the arc the points cover: opposite the largest gap between them."""
    ordered = sorted(lon % 360.0 for lon in lons)
    gaps = [
        ((ordered[(i + 1) % len(ordered)] - ordered[i]) % 360.0 or 360.0, i)
        for i in range(len(ordered))
    ]
    _, widest = max(gaps, key=lambda gap: (gap[0], -gap[1]))
    start = ordered[(widest + 1) % len(ordered)]
    extent = (ordered[widest] - start) % 360.0
    return ((start + extent / 2 + 180.0) % 360.0) - 180.0


def in_ring(point: Point, ring: Ring) -> bool:
    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def in_shape(point: Point, shape: Shape) -> bool:
    """Even-odd over every ring, so a point in a hole is outside."""
    x0, y0, x1, y1 = shape.box
    for offset in (-360.0, 0.0, 360.0):
        moved = (point[0] + offset, point[1])
        in_box = x0 <= moved[0] <= x1 and y0 <= moved[1] <= y1
        if in_box and sum(in_ring(moved, ring) for ring in shape.rings) % 2 == 1:
            return True
    return False


def country_of(point: Point, shapes: list[Shape]) -> tuple[str | None, bool]:
    """The key of the country holding the point, and whether it was found by distance."""
    for shape in sorted(shapes, key=lambda s: s.key):
        if in_shape(point, shape):
            return shape.key, False
    best: tuple[float, str] | None = None
    for shape in shapes:
        _, y0, _, y1 = shape.box
        if point[1] < y0 - NEARBY_COUNTRY or point[1] > y1 + NEARBY_COUNTRY:
            continue
        for ring in shape.rings:
            for lon, lat in ring:
                distance = math.hypot(wrap(lon, point[0]) - point[0], lat - point[1])
                if distance <= NEARBY_COUNTRY and (best is None or (distance, shape.key) < best):
                    best = (distance, shape.key)
    return (best[1], True) if best else (None, False)


def clip(ring: Ring, box: tuple[float, float, float, float]) -> Ring:
    """Sutherland-Hodgman: the ring cut to the box."""
    points = ring
    for axis, value, sign in ((0, box[0], 1), (0, box[2], -1), (1, box[1], 1), (1, box[3], -1)):
        out: Ring = []
        for i in range(len(points)):
            a, c = points[i - 1], points[i]
            a_in, c_in = (a[axis] - value) * sign >= 0, (c[axis] - value) * sign >= 0
            if a_in != c_in:
                t = (value - a[axis]) / (c[axis] - a[axis])
                out.append((a[0] + t * (c[0] - a[0]), a[1] + t * (c[1] - a[1])))
            if c_in:
                out.append(c)
        points = out
        if not points:
            break
    return points


def thin(points: list[Point], distance: float) -> list[Point]:
    out = [points[0]]
    for point in points[1:]:
        if math.dist(point, out[-1]) >= distance:
            out.append(point)
    return out


def path(rings: Iterable[list[Point]], decimals: int = 1, close: bool = True) -> str:
    parts = []
    for ring in rings:
        body = "L".join(f"{x:.{decimals}f} {y:.{decimals}f}" for x, y in ring)
        parts.append(f"M{body}{'Z' if close else ''}")
    return "".join(parts)


@dataclass(frozen=True, slots=True)
class View:
    """The regional map: an equirectangular projection scaled by the middle latitude."""

    centre: float
    box: tuple[float, float, float, float]  # unwrapped lon min, lat min, lon max, lat max
    k: float
    scale: float
    height: float

    def project(self, lon: float, lat: float) -> Point:
        x = (wrap(lon, self.centre) - self.box[0]) * self.k * self.scale
        return (x, (self.box[3] - lat) * self.scale)


def fit(stops: list[Point], extra: list[Point]) -> View:
    """The view that holds the stops and `extra`, padded, with a sane shape."""
    centre = central_longitude([p[0] for p in stops + extra])
    points = [(wrap(lon, centre), lat) for lon, lat in stops + extra]
    lon0, lon1 = min(p[0] for p in points), max(p[0] for p in points)
    lat0, lat1 = min(p[1] for p in points), max(p[1] for p in points)

    def widen(low: float, high: float, span: float) -> tuple[float, float]:
        middle, half = (low + high) / 2, max(high - low, span) / 2
        return middle - half, middle + half

    lon0, lon1 = widen(lon0, lon1, MIN_SPAN)
    lat0, lat1 = widen(lat0, lat1, MIN_SPAN)
    lon0, lon1 = widen(lon0, lon1, (lon1 - lon0) * (1 + 2 * PAD))
    lat0, lat1 = widen(lat0, lat1, (lat1 - lat0) * (1 + 2 * PAD))
    k = max(math.cos(math.radians((lat0 + lat1) / 2)), MIN_K)
    ratio = (lat1 - lat0) / ((lon1 - lon0) * k)
    if ratio > ASPECT[1]:
        lon0, lon1 = widen(lon0, lon1, (lat1 - lat0) / (ASPECT[1] * k))
    elif ratio < ASPECT[0]:
        lat0, lat1 = widen(lat0, lat1, ASPECT[0] * (lon1 - lon0) * k)
    lat0, lat1 = max(lat0, -89.0), min(lat1, 89.0)
    scale = W / ((lon1 - lon0) * k)
    return View(centre, (lon0, lat0, lon1, lat1), k, scale, (lat1 - lat0) * scale)


def nearby(point: Point, stops: list[Point], centre: float) -> bool:
    """Whether a waypoint lies within one span of the stops' box (at least 1 degree)."""
    lons = [wrap(p[0], centre) for p in stops]
    lats = [p[1] for p in stops]
    span = max(max(lons) - min(lons), max(lats) - min(lats), MIN_SPAN)
    lon = wrap(point[0], centre)
    return (
        min(lons) - span <= lon <= max(lons) + span
        and min(lats) - span <= point[1] <= max(lats) + span
    )


def land_paths(view: View, shapes: list[Shape], keep: set[str]) -> tuple[list[Geo], list[Geo]]:
    """The land in view as paths: the countries in `keep`, and the rest."""
    lon0, lat0, lon1, lat1 = view.box
    margin = 0.02 * max(lon1 - lon0, lat1 - lat0)
    box = (lon0 - margin, lat0 - margin, lon1 + margin, lat1 + margin)
    held: list[tuple[str, int, str]] = []
    other: list[tuple[str, int, str]] = []
    for number, shape in enumerate(shapes):
        is_kept = shape.key in keep
        rings = []
        for offset in (-360.0, 0.0, 360.0):
            sx0, sy0, sx1, sy1 = shape.box
            if sx1 + offset < box[0] or sx0 + offset > box[2] or sy1 < box[1] or sy0 > box[3]:
                continue
            for ring in shape.rings:
                cut = clip([(x + offset, y) for x, y in ring], box)
                if len(cut) < 3:
                    continue
                projected = [
                    ((x - lon0) * view.k * view.scale, (lat1 - y) * view.scale) for x, y in cut
                ]
                thinned = thin(projected, 1.6)
                if len(thinned) > 5:
                    rings.append(thinned)
                elif is_kept:  # a small island holding a stop is never dropped
                    rings.append(projected)
        if rings:
            (held if is_kept else other).append((shape.key, number, path(rings)))
    return (
        [Geo(p) for _, _, p in sorted(held)],
        [Geo(p) for _, _, p in sorted(other)],
    )


def leg_path(points: list[Point], by: Kind | None) -> str:
    if by is Kind.FLIGHT and len(points) == 2:
        (x0, y0), (x1, y1) = points
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        cx, cy = mx - (y1 - y0) * 0.15, my + (x1 - x0) * 0.15
        return f"M{x0:.1f} {y0:.1f}Q{cx:.1f} {cy:.1f} {x1:.1f} {y1:.1f}"
    return path([points], close=False)


Box = tuple[float, float, float, float]


def label_box(x: float, y: float, name: str, side: Side) -> Box:
    width, reach = len(name) * LABEL_CHAR_W, PIN_R + LABEL_GAP
    if side is Side.RIGHT:
        return (x + reach, y - LABEL_H / 2, x + reach + width, y + LABEL_H / 2)
    if side is Side.LEFT:
        return (x - reach - width, y - LABEL_H / 2, x - reach, y + LABEL_H / 2)
    if side is Side.TOP:
        return (x - width / 2, y - reach - LABEL_H, x + width / 2, y - reach)
    return (x - width / 2, y + reach, x + width / 2, y + reach + LABEL_H)


def overlap(a: Box, b: Box) -> float:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    return width * height if width > 0 and height > 0 else 0.0


def label_sides(
    pins: list[tuple[float, float, str, Side | None]],
    obstacles: list[Point],
    size: tuple[float, float],
) -> list[Side]:
    """A side for each pin's name, avoiding the other pins, the placed names and the edge."""
    frame = (0.0, 0.0, size[0], size[1])
    dots = [(x - PIN_R, y - PIN_R, x + PIN_R, y + PIN_R) for x, y, *_ in pins] + [
        (x - PIN_R, y - PIN_R, x + PIN_R, y + PIN_R) for x, y in obstacles
    ]
    placed: dict[int, Box] = {}
    chosen: dict[int, Side] = {}
    for index, (x, y, name, fixed) in enumerate(pins):
        if fixed:
            chosen[index] = fixed
            placed[index] = label_box(x, y, name, fixed)

    def crowding(index: int) -> float:
        x, y = pins[index][:2]
        return sum(1 / (1 + math.hypot(x - ox, y - oy)) for ox, oy, *_ in pins)

    for index in sorted(
        (i for i in range(len(pins)) if i not in chosen), key=lambda i: (-crowding(i), i)
    ):
        x, y, name, _ = pins[index]

        def cost(side: Side, x: float = x, y: float = y, name: str = name) -> float:
            box = label_box(x, y, name, side)
            area = (box[2] - box[0]) * (box[3] - box[1])
            outside = area - overlap(box, frame)
            return (
                sum(overlap(box, dot) for dot in dots)
                + 2 * sum(overlap(box, other) for other in placed.values())
                + 3 * outside
            )

        side = min(SIDES, key=lambda s: (cost(s), SIDES.index(s)))
        chosen[index] = side
        placed[index] = label_box(x, y, name, side)
    return [chosen[i] for i in range(len(pins))]


# ----- the globe ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Globe:
    lat0: float
    lon0: float

    def project(self, lon: float, lat: float, lift: float = 1.0) -> tuple[float, float, float]:
        """x, y and the cosine of the angle from the centre; behind (<= 0) is put on the rim."""
        lo, la = math.radians(lon), math.radians(lat)
        c = math.sin(self.lat0) * math.sin(la) + math.cos(self.lat0) * math.cos(la) * math.cos(
            lo - self.lon0
        )
        x = math.cos(la) * math.sin(lo - self.lon0)
        y = math.cos(self.lat0) * math.sin(la) - math.sin(self.lat0) * math.cos(la) * math.cos(
            lo - self.lon0
        )
        if c < 0:
            norm = math.hypot(x, y) or 1.0
            x, y = x / norm, y / norm
        half = GLOBE / 2
        return (half + GLOBE_R * lift * x, half - GLOBE_R * lift * y, c)


def unit(lon: float, lat: float) -> tuple[float, float, float]:
    lo, la = math.radians(lon), math.radians(lat)
    return (math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la))


def globe_centre(points: list[Point]) -> Globe:
    vectors = [unit(*p) for p in points]
    x, y, z = (sum(v[i] for v in vectors) for i in range(3))
    norm = math.sqrt(x * x + y * y + z * z)
    if norm < 1e-9:
        x, y, z = vectors[0]
        norm = 1.0
    return Globe(math.asin(z / norm), math.atan2(y, x))


def globe_land(globe: Globe, shapes: list[Shape]) -> list[Geo]:
    found = []
    for shape in shapes:
        rings = []
        for ring in shape.rings:
            dense: list[Point] = []
            for a, b in zip(ring, ring[1:], strict=False):
                steps = 1 if abs(a[0] - b[0]) > 180 else max(1, int(math.dist(a, b) / 4))
                dense += [
                    (a[0] + (b[0] - a[0]) * t / steps, a[1] + (b[1] - a[1]) * t / steps)
                    for t in range(steps)
                ]
            if not dense:
                continue
            projected = [globe.project(*p) for p in dense]
            if max(p[2] for p in projected) <= 0:
                continue
            thinned = thin([p[:2] for p in projected], 1.2)
            if len(thinned) > 3:
                rings.append(thinned)
        if rings:
            found.append(Geo(path(rings)))
    return found


def graticule(globe: Globe) -> Geo:
    lines = [[(lon, lat) for lon in range(-180, 181, 4)] for lat in range(-60, 61, 30)]
    lines += [[(lon, lat) for lat in range(-88, 89, 4)] for lon in range(-180, 180, 30)]
    out = []
    for line in lines:
        drawing = False
        for lon, lat in line:
            x, y, c = globe.project(lon, lat)
            if c <= 0:
                drawing = False
                continue
            out.append(f"{'L' if drawing else 'M'}{x:.0f} {y:.0f}")
            drawing = True
    return Geo("".join(out))


def great_circle(globe: Globe, a: Point, b: Point) -> list[Point] | None:
    """The arc from a to b, lifted off the globe in the middle. None for one point or antipodes."""
    p, q = unit(*a), unit(*b)
    w = math.acos(max(-1.0, min(1.0, sum(i * j for i, j in zip(p, q, strict=True)))))
    if w < 1e-6 or math.pi - w < 1e-6:
        return None
    out = []
    for i in range(41):
        t = i / 40
        f, g = math.sin((1 - t) * w) / math.sin(w), math.sin(t * w) / math.sin(w)
        x, y, z = (f * m + g * n for m, n in zip(p, q, strict=True))
        lon, lat = math.degrees(math.atan2(y, x)), math.degrees(math.asin(max(-1, min(1, z))))
        out.append(globe.project(lon, lat, 1 + 0.16 * math.sin(math.pi * t) * min(1, w))[:2])
    return out


def globe_json(airports: list[Waypoint], land: list[Shape], report: Report) -> dict | None:
    flights: dict[str, list[Waypoint]] = {}
    for airport in airports:
        if airport.flight is not None:
            flights.setdefault(airport.flight.text, []).append(airport)
    flights = {name: stops for name, stops in flights.items() if len(stops) >= 2}
    if not flights:
        return None
    used = [a for stops in flights.values() for a in stops]
    globe = globe_centre([(a.lon, a.lat) for a in used])
    arcs = []
    for stops in flights.values():
        pieces = []
        for a, b in zip(stops, stops[1:], strict=False):
            arc = great_circle(globe, (a.lon, a.lat), (b.lon, b.lat))
            if arc is None:
                report.note(
                    0, f"no arc from {a.name.text} to {b.name.text}: same or opposite point"
                )
                continue
            pieces.append(arc)
        if pieces:
            arcs.append({"name": stops[0].flight, "path": Geo(path(pieces, close=False))})
    seen: dict[str, dict] = {}
    for airport in used:
        x, y, c = globe.project(airport.lon, airport.lat)
        seen.setdefault(
            airport.name.text,
            {"name": airport.name, "x": x, "y": y, "visible": c > 0},
        )
    return {
        "size": GLOBE,
        "radius": GLOBE_R,
        "land": globe_land(globe, land),
        "graticule": graticule(globe),
        "flights": arcs,
        "airports": list(seen.values()),
    }


def map_json(
    stops: list[Stop], waypoints: list[Waypoint], countries: list[Shape], report: Report
) -> tuple[dict, list[Side], dict[str, Point]]:
    """The regional map, the label side of each stop and each stop's position."""
    points = [(s.lon, s.lat) for s in stops]
    centre = central_longitude([p[0] for p in points])
    shown = [
        w
        for w in waypoints
        if w.kind is not WaypointKind.AIRPORT or nearby((w.lon, w.lat), points, centre)
    ]
    view = fit(points, [(w.lon, w.lat) for w in shown])

    keep = set()
    for stop in stops:
        key, by_distance = country_of((stop.lon, stop.lat), countries)
        if key is None:
            report.note(stop.line, "no country found for this stop: check its coordinates")
        else:
            keep.add(key)
            if by_distance:
                report.note(stop.line, "the stop is not inside any country: the nearest is used")
    land_stops, land_other = land_paths(view, countries, keep)

    positions = {stop.id: view.project(stop.lon, stop.lat) for stop in stops}
    legs = []
    for before, after in zip(stops, stops[1:], strict=False):
        via = [view.project(w.lon, w.lat) for w in waypoints if w.leg == (before.id, after.id)]
        line = [positions[before.id], *via, positions[after.id]]
        legs.append(
            {
                "from": Safe(before.id),
                "to": Safe(after.id),
                "by": after.by,
                "path": Geo(leg_path(line, after.by)),
            }
        )
    dots = [view.project(w.lon, w.lat) for w in shown]
    sides = label_sides(
        [(*positions[s.id], s.name.text, s.label) for s in stops], dots, (W, view.height)
    )
    return (
        {
            "width": W,
            "height": view.height,
            "land_stops": land_stops,
            "land_other": land_other,
            "legs": legs,
            "waypoints": [
                {"name": w.name, "kind": w.kind, "x": x, "y": y}
                for w, (x, y) in zip(shown, dots, strict=True)
            ],
            "label_metrics": {
                "char_width": LABEL_CHAR_W,
                "height": LABEL_H,
                "pin_radius": PIN_R,
                "gap": LABEL_GAP,
            },
        },
        sides,
        positions,
    )


# --------------------------------------------------------------------------------------
# The document
# --------------------------------------------------------------------------------------


def build(
    text: str,
    atlas: Path = ATLAS,
    notes: str | None = None,
    votes: str | None = None,
    rates: str | None = None,
) -> tuple[str, Report]:
    """The JSON for a trip file's text (and its notes, votes and rates files' text, if any),
    and the report."""
    countries_file, land_file = atlas_files(atlas)
    report = Report()
    lines = text.splitlines()
    parts = sections(lines)
    if SECTION_PAGE not in parts:  # `read_page` stops the run, and says what these say
        check_sections(lines, SITE_SECTIONS, report)
    _, problems = read_plan(lines, Report())  # `days_json` reads it again, with the report
    try:
        page = read_page(lines, parts, report)
    except (PageMissing, CurrencyUnknown) as error:
        if problems:  # everything to fix is said in one run
            raise Unreadable([*problems, (0, str(error))]) from error
        raise
    basics = read_basics(parts)
    travellers = basics.fields[FIELD_TRAVELLERS]
    # `Private words:` is the reliable list. Travellers in its "count; names" form is read too;
    # written as a sentence it gives words that are not names, so then only without that list.
    # Each line is read on its own, as written: a `;` in one says nothing of the other, and
    # `read_basics` empties a value with a `<...>`, whose names would go with it.
    listed: list[str] = []
    hinted: list[str] = []  # from inside a `<...>`
    for line in travellers:
        value = lines[line.number - 1].partition(":**")[2]
        if ";" in value or not page.private_filled:
            outside, inside = around_placeholders(value)
            listed += traveller_names(outside)
            # The value as written too: a `;` inside a `<...>` moves where the names start.
            hinted += traveller_names(inside.replace(";", " ")) + traveller_names(value)
    names = tuple(dict.fromkeys((*page.private_words, *listed)))
    checked = tuple(dict.fromkeys((*names, *page.private_hints, *hinted)))
    if checked:
        report.notes.append(f"names checked for: {', '.join(checked)}")
    # A `Travellers` that is not read is approved by the owner, never passed over in silence:
    # the check for names is weaker than it looks.
    if problem := basics.problem(FIELD_TRAVELLERS):
        said = f"{problem}: "
        if problem.fault is FieldFault.REPEATED:
            said += "the names of all are checked for" if checked else "no name was found in them"
        else:
            said += "no name is read from it"
        if not names:
            said += f", and {ONLY_PLACEHOLDERS}" if checked else NOBODY_NAMED
        report.warnings.append(f"line {problem.line}: {said}" if problem.line else said)
    elif not names:
        report.warn(
            travellers[0].number,
            ONLY_PLACEHOLDERS
            if checked
            else "no traveller's name found in Travellers and none in Private words, "
            "so no text is checked for one",
        )
    screener = Screener(report, checked)

    stops, wrong_stops = parse_stops(page.stops, screener)
    problems = [*problems, *page.problems, *wrong_stops]
    if error := page.wrong_currency:
        if problems:
            raise Unreadable([*problems, (0, str(error))]) from error
        raise error
    if problems:
        raise Unreadable(problems)
    waypoints = parse_waypoints(page.waypoints, stops, screener)
    fx = read_rates(rates, screener, page.currency) if rates is not None else None
    days, header = days_json(text, stops, screener, fx)
    decided = [
        card
        for line in page.decided
        if (card := titled(line, screener, "a decision", "decision dropped"))
    ]
    questions = [
        card
        for line in page.to_decide
        if (card := titled(line, screener, "an open question", "open question dropped"))
    ]
    if not questions:
        said = "the site shows no question for the family: " + (
            "every one under '### To decide' is left out"
            if page.to_decide
            else "write them under '### To decide'"
        )
        if header["has_open_questions"]:
            said += ". 'Open questions' are your notes and stay out of it"
        report.note(0, said)
    note_copies = notes_json(notes, {s.id for s in stops}, screener) if notes else []
    total = screener.text(page.total, "the total", "'Total' dropped")
    total_converted = fx.convert(total.text, page.total.number) if fx and total else None
    options = options_json(parts, screener, fx)
    decisions = votes_json(
        page.votes, {o["id"].text for o in options if o["id"] is not None}, screener
    )
    for vote in decisions:
        choices = [o["id"] for o in vote["options"]] + [Safe(NONE_OF_THEM)]
        vote["copy"] = {
            "counts": [{"option": choice, "db": 0, "wa": 0} for choice in choices],
            "comments": [],
        }
    votes_as_of = None
    if votes is not None:
        if decisions:
            votes_as_of = votes_copy_json(votes, decisions, screener)
        else:
            report.notes.append("votes file not read: the trip file has no vote on the page")
    link = site_link(parts, screener) if decisions else None
    tips = tips_json(parts, stops, screener)
    rates_json = fx.json() if fx else None
    if rates_json:
        used = ", ".join(f"{c['code'].text} of {c['date']}" for c in rates_json["currencies"])
        report.notes.append(
            f"prices in {page.currency} at {rates_json['source'].text} rates: {used}"
        )
    elif fx and fx.refused:
        report.notes.append(
            "rates file read, but no price could be converted with it (each is reported): the "
            "page has no currency switch"
        )
    elif fx:
        report.notes.append(
            "rates file read, but no price needed it: the page has no currency switch"
        )

    countries = load_shapes(countries_file, "countries")
    regional, sides, positions = map_json(stops, waypoints, countries, report)
    airports = [w for w in waypoints if w.kind is WaypointKind.AIRPORT]
    globe = globe_json(airports, load_shapes(land_file, "land"), report) if airports else None
    stop_json = []
    for stop, side in zip(stops, sides, strict=True):
        x, y = positions[stop.id]
        stop_json.append(
            {
                "id": Safe(stop.id),
                "name": stop.name,
                "arrive": stop.arrive,
                "nights": stop.nights,
                "by": stop.by,
                "x": x,
                "y": y,
                "label": side,
            }
        )
    document = {
        "version": VERSION,
        "attribution": Safe(ATTRIBUTION),
        "title": header["title"],
        "updated": header["updated"],
        "dates": header["dates"],
        "total": total,
        "total_converted": total_converted,
        "stops": stop_json,
        "days": days,
        "decided": decided,
        "questions": questions,
        "options": options,
        "map": regional,
        "globe": globe,
        "notes": note_copies,
        "votes": decisions,
        "votes_as_of": votes_as_of,
        "site_link": link,
        "rates": rates_json,
        "tips": tips,
    }
    data = encode(document)
    return json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1) + "\n", report


# Inside the inert script element, `<` could close it and `&` or a line separator could be
# misread; each is written as its JSON escape, which JSON.parse reads back unchanged.
SCRIPT_ESCAPES = {
    "<": "\\u003c",
    ">": "\\u003e",
    "&": "\\u0026",
    "\u2028": "\\u2028",
    "\u2029": "\\u2029",
}


def render(document: str, template: Path = TEMPLATE) -> str:
    """The page: the template with the JSON in its data slot. Nothing else goes into markup."""
    page = template.read_text(encoding="utf-8")
    if page.count(SLOT) != 1:
        raise ValueError(f"the page template must hold {SLOT} exactly once")
    data = json.dumps(
        json.loads(document), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    for char, escape in SCRIPT_ESCAPES.items():
        data = data.replace(char, escape)
    return page.replace(SLOT, data)


def default_paths(trip: Path) -> tuple[Path, Path, Path, Path, Path]:
    """The page, the JSON, the notes file, the votes file and the rates file next to a trip
    file."""
    stem = trip.with_suffix("")
    return (
        stem.with_name(stem.name + SITE_SUFFIX),
        stem.with_name(stem.name + DATA_SUFFIX),
        stem.with_name(stem.name + NOTES_SUFFIX),
        stem.with_name(stem.name + VOTES_SUFFIX),
        stem.with_name(stem.name + RATES_SUFFIX),
    )


def replace_file(path: Path, data: bytes) -> None:
    """Write the file whole or not at all: a run that fails leaves the old one as it was."""
    path = path.resolve()
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        temporary.write_bytes(data)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


@dataclass(frozen=True, slots=True, kw_only=True)
class InputCopy:
    """One of the copies a run reads next to the trip file."""

    path: Path
    named: bool  # on the command line: then it must be there


@dataclass(frozen=True, slots=True, kw_only=True)
class RunOptions:
    """What the command line asks of a run, with the paths it leaves to their place."""

    trip: Path
    data: Path  # the JSON
    page: Path | None  # None: `--json`, no page is written
    notes: InputCopy
    votes: InputCopy
    rates: InputCopy
    atlas: Path
    check: bool
    earlier: tuple[Path, ...]  # what an earlier run may have left: said when this one is refused


def options_of(argv: list[str] | None) -> RunOptions:
    """The command line, read."""
    parser = argparse.ArgumentParser(
        description="Write a trip file's trip site: the page and its JSON."
    )
    parser.add_argument("trip", type=Path, help="the trip file, trips/<yyyy-mm>-<destination>.md")
    parser.add_argument("--out", type=Path, help="write the JSON here instead of <trip>.site.json")
    parser.add_argument(
        "--html-out", type=Path, help="write the page here instead of <trip>.site.html"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="write nothing: exit 1 unless the files already there are what a run would write now",
    )
    parser.add_argument("--json", action="store_true", help="write the JSON only, not the page")
    parser.add_argument("--notes", type=Path, help="the notes copy, instead of <trip>.notes.json")
    parser.add_argument("--votes", type=Path, help="the votes copy, instead of <trip>.votes.json")
    parser.add_argument(
        "--rates", type=Path, help="the exchange rates, instead of <trip>.rates.json"
    )
    parser.add_argument("--atlas", type=Path, default=ATLAS, help="the world-atlas folder")
    args = parser.parse_args(argv)
    # "", "." and "/" have no name to build on. `main` refuses them, as it does any folder.
    named = args.trip if args.trip.name else args.trip / "_"
    page, data, notes, votes, rates = default_paths(named)
    data = args.out or data
    page = args.html_out or page

    def copy_at(given: Path | None, default: Path) -> InputCopy:
        return InputCopy(path=given or default, named=given is not None)

    return RunOptions(
        trip=args.trip,
        data=data,
        page=None if args.json else page,
        notes=copy_at(args.notes, notes),
        votes=copy_at(args.votes, votes),
        rates=copy_at(args.rates, rates),
        atlas=args.atlas,
        check=args.check,
        earlier=(data, page),
    )


def main(argv: list[str] | None = None) -> int:
    options = options_of(argv)
    if not options.trip.is_file():
        print(f"trip-site: no such trip file: {options.trip}", file=sys.stderr)
        return 2
    data_path, page_path = options.data, options.page
    for out in (data_path, page_path):
        refusal = out and output_refusal(out)
        if refusal:
            print(f"trip-site: refusing to write: {refusal}", file=sys.stderr)
            return 2
    copies: dict[str, str | None] = {}
    for what, copy in (
        ("notes", options.notes),
        ("votes", options.votes),
        ("rates", options.rates),
    ):
        path = copy.path
        try:
            copies[what] = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            if copy.named:
                print(f"trip-site: no such {what} file: {path}", file=sys.stderr)
                warn_old(options.earlier, "trip-site")
                return 2
            copies[what] = None
        except UnicodeDecodeError:
            print(f"trip-site: the {what} file is not UTF-8 text: {path}", file=sys.stderr)
            warn_old(options.earlier, "trip-site")
            return 2
        except OSError as error:
            print(
                f"trip-site: the {what} file cannot be read ({error.strerror}): {path}",
                file=sys.stderr,
            )
            warn_old(options.earlier, "trip-site")
            return 2
    notes, votes, rates = copies["notes"], copies["votes"], copies["rates"]
    try:
        document, report = build(
            options.trip.read_text(encoding="utf-8"), options.atlas, notes, votes, rates
        )
    except (
        PageMissing,
        AtlasMissing,
        NotesUnreadable,
        VotesUnreadable,
        RatesUnreadable,
        CurrencyUnknown,
        Unreadable,
    ) as error:
        print(f"trip-site: nothing written: {error}", file=sys.stderr)
        warn_old(options.earlier, "trip-site")
        return 2
    try:
        outputs = [(data_path, document.encode("utf-8"))]
        if page_path:
            outputs.append((page_path, render(document).encode("utf-8")))
    except UnicodeEncodeError as error:
        print(
            f"trip-site: nothing written: the page holds a character UTF-8 cannot ({error.reason})",
            file=sys.stderr,
        )
        return 2
    stale = []
    for out, data in outputs:
        if not options.check:
            replace_file(out, data)
            print(f"trip-site: wrote {out}")
        elif not out.is_file() or out.read_bytes() != data:
            stale.append(out)
            print(f"trip-site: OUT OF DATE, do not publish: {out}", file=sys.stderr)
        else:
            print(f"trip-site: up to date: {out}")
    if notes is not None:
        print(f"trip-site: read the notes copy {options.notes.path}")
    if votes is not None:
        print(f"trip-site: read the votes copy {options.votes.path}")
    if rates is not None:
        print(f"trip-site: read the rates copy {options.rates.path}")
    print(report.text())
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
