#!/usr/bin/env -S uv run --frozen python
"""Compare the sources of one category on the same fixed questions.

    ./run scripts/evaluate.py flights            three runs of every question on every source
    ./run scripts/evaluate.py flights --runs 1   a quick look

Reads eval/questions/<category>.json (the questions) and eval/sources/<category>.json (how
each source is asked and where the results sit in its answer). Every server is started as
.mcp.json configures it. Calls go out one at a time with a pause between them: this is a
handful of searches per site, never a crawl.

A key or a `--only` name this script does not know stops the run before any call.

Writes the raw measurements to eval/results/<category>-<date>.json and the table to
docs/eval/<category>.md. It calls real services, so it runs on the owner's machine only.

The ranking rule is fixed here, before any run:
  1. a source must answer at least MIN_ANSWERED of the questions, or it is out;
  2. more questions with at least one usable result is better;
  3. then more questions where it has the lowest price (ties shared);
  4. then a source run by the vendor of its data beats an unofficial one;
  5. then the lower median latency.

A lodging source's price is compared per night: one that prices the whole stay is divided
by the nights of the question. A source may be capped to fewer runs with `max_runs`.
A source declared `price_private` has its results counted but no price recorded.
A source that mixes kinds of result is read at one kind only when it declares `only`.
A source whose tool starts a job and answers with where the results will be declares `then`:
the calls that follow, each built from the answer before it. The last answer is the one read.

A category without prices (travel times, places) is answered with a reading: the source spec
names the values (`values`) and each question fixes the range a right answer falls in
(`expect`). A reading outside its range is not a usable result.
A source declared `reading_private` has its reading checked and never written down: only
whether it was inside the range is kept. Google's terms forbid storing its Maps content.
"""

import argparse
import json
import re
import statistics
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from enum import StrEnum
from functools import partial
from typing import Any

from mcpclient import (
    MCP_CONFIG,
    ROOT,
    BadDeclaration,
    McpFailure,
    call_tool_result,
    check_keys,
    check_steps,
    follow,
    handshake,
    lookup,
    open_session,
    result_document,
    result_text,
)

QUESTIONS_DIR = ROOT / "eval" / "questions"
SOURCES_DIR = ROOT / "eval" / "sources"
RESULTS_DIR = ROOT / "eval" / "results"
DOCS_DIR = ROOT / "docs" / "eval"

DEFAULT_RUNS = 3
PAUSE_S = 2.0
MIN_ANSWERED_SHARE = 0.8
# Two prices closer than this share of the lower one count as the same price.
PRICE_TIE = 0.01

# A price written as text, such as "$1,234" or "1,234.50 USD": the first number in it.
PRICE_IN_TEXT = re.compile(r"\d[\d,]*(?:\.\d+)?")

TOKEN = re.compile(r"\{([a-z_]+)(?:\|([^}]+))?\}")
OMIT = object()

# What is recorded for a source whose reading may not be stored (`reading_private`).
# `money` adds "(not the expected answer)" to the last two.
PRIVATE_INSIDE = "inside the expected range, value not stored"
PRIVATE_OUTSIDE = "value not stored"
PRIVATE_MISSING = "no reading"

# Every key a declaration file may hold. Any other stops the run: a typo in a key is
# otherwise ignored, and a mistyped private flag writes what must not be stored.
PRIVATE_FLAGS = ("price_private", "reading_private")
# The keys only `extract` looks at: a source read by `values` would ignore them.
PRICE_KEYS = frozenset(
    {"results", "offers", "price", "price_is_text", "price_scale", "price_covers", "only"}
    | {"answer_in", "item_currency", "root_currency", "stops", "stops_from_legs"}
)
# What `by_kind` may set for one kind of question; the top level also takes the last three.
KIND_KEYS = PRICE_KEYS | frozenset(
    {"server", "tool", "arguments", "translate", "then", "values", *PRIVATE_FLAGS}
)
SOURCE_KEYS = KIND_KEYS | {"by_kind", "max_runs", "vendor_hosted"}
VALUE_KEYS = frozenset({"path", "pattern", "answers", "scale", "digits", "unit"})
ONLY_KEYS = frozenset({"path", "matches"})
QUESTIONS_KEYS = frozenset({"_readme", "intro", "notes", "questions", "questions_from"})
ANSWER_KEYS = frozenset({"one_of"})
# A new field in a question goes here too.
QUESTION_FIELDS = frozenset(
    {"id", "label", "kind", "expect", "adults", "amount", "city", "location", "place", "mode"}
    | {"from", "to", "origin", "destination", "destination_three", "iata", "latitude"}
    | {"longitude", "origin_station_it", "destination_station_it", "passport", "passport_three"}
    | {"depart_in_days", "return_in_days", "checkin_in_days", "checkout_in_days"}
    | {"pickup_in_days", "dropoff_in_days", "history_days"}
)


class AnswerIn(StrEnum):
    """Where a source's data sits in its answer."""

    STRUCTURED = "structured"
    TEXT = "text"


class PriceCovers(StrEnum):
    """What a lodging source's price is for. Prices are compared per night."""

    NIGHT = "night"
    STAY = "stay"


@dataclass(frozen=True, slots=True)
class Measurement:
    """One call: one source, one question, one run."""

    source: str
    question: str
    run: int
    seconds: float
    failure: str | None
    count: int
    lowest: float | None
    median: float | None
    currency: str | None
    lowest_stops: int | None
    # For a question answered with a reading (minutes, coordinates) instead of a price.
    reading: str | None = None


@dataclass(frozen=True, slots=True)
class Cell:
    """One source on one question, across runs."""

    runs: int
    failures: tuple[str, ...]
    count: int
    lowest: float | None
    currency: str | None
    lowest_stops: int | None
    seconds: float
    reading: str | None = None

    @property
    def usable(self) -> bool:
        return self.count > 0


@dataclass(frozen=True, slots=True)
class Standing:
    """One source across all questions."""

    source: str
    vendor_hosted: bool
    answered: int
    covered: int
    cheapest: float
    seconds: float
    qualifies: bool


def fill(template: Any, question: dict[str, Any], today: date) -> Any:
    """Build tool arguments from a template and one question.

    `{field}` becomes the question's value for that field (keeping its type when the token
    is the whole string). `{field|%Y-%m-%d}` reads the field as a number of days from today
    and formats the date. An argument that names a field the question does not have is
    left out, so one template serves one-way and return questions.
    """
    if isinstance(template, dict):
        filled = {key: fill(value, question, today) for key, value in template.items()}
        return {key: value for key, value in filled.items() if value is not OMIT}
    if isinstance(template, list):
        return [*(fill(value, question, today) for value in template)]
    if not isinstance(template, str):
        return template
    whole = TOKEN.fullmatch(template)
    if whole and whole[2] is None:
        return question.get(whole[1], OMIT)
    missing = False

    def replace(match: re.Match[str]) -> str:
        nonlocal missing
        field, date_format = match[1], match[2]
        if field not in question:
            missing = True
            return ""
        if date_format is None:
            return str(question[field])
        return (today + timedelta(days=int(question[field]))).strftime(date_format)

    text = TOKEN.sub(replace, template)
    return OMIT if missing else text


ROOT_PATH = "."


def optional(document: Any, path: str | None) -> Any:
    if not path:
        return None
    if path == ROOT_PATH:
        return document
    try:
        return lookup(document, path)
    except McpFailure:
        return None


def stay_nights(question: dict[str, Any]) -> int | None:
    """The nights of a lodging question, or None for a question that is not a stay."""
    if "checkin_in_days" not in question or "checkout_in_days" not in question:
        return None
    return int(question["checkout_in_days"]) - int(question["checkin_in_days"])


def as_price(value: Any, spec: dict[str, Any]) -> float | None:
    """A positive price, or None. Text is read only for a source declared `price_is_text`.

    `price_scale` turns the source's unit into the currency's: 0.01 for a price in cents.
    """
    if isinstance(value, str) and spec.get("price_is_text"):
        found = PRICE_IN_TEXT.search(value)
        value = float(found[0].replace(",", "")) if found else None
    if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
        return float(value) * spec.get("price_scale", 1)
    return None


def in_source_words(question: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    """The question with the values a source names differently put in its words.

    `translate` in the source spec maps a field's neutral value to the source's own, e.g.
    {"mode": {"drive": "car"}}. A value with no translation is passed as it is.
    """
    words = spec.get("translate", {})
    return {
        field: words.get(field, {}).get(value, value) if isinstance(value, str) else value
        for field, value in question.items()
    }


def read_as(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Each way `measure` can read a source: as it is, or with one kind's keys over it."""
    if "by_kind" not in spec:
        return {"": spec}
    return {f", by_kind {kind}": {**spec, **over} for kind, over in spec["by_kind"].items()}


def for_question(spec: dict[str, Any], question: dict[str, Any]) -> dict[str, Any]:
    """The source spec that applies to one question.

    A source that answers different kinds of question with different tools lists them under
    `by_kind`. A kind it has no tool for is a question it cannot answer: a failure.
    """
    if "by_kind" not in spec:
        return spec
    kind = question["kind"]
    if kind not in spec["by_kind"]:
        raise McpFailure(f"the source has no tool for a `{kind}` question")
    return {**spec, **spec["by_kind"][kind]}


def raw_value(how: dict[str, Any], document: Any, text: str) -> Any:
    """Where one reading sits in an answer: at `path` in its data, else in its text.

    `pattern` picks the part of the text to read (its first group). A source that answers in
    a sentence has no path; its whole text is the value.
    """
    value = optional(document, how["path"]) if "path" in how else text
    if "pattern" in how and isinstance(value, str):
        found = re.search(how["pattern"], value)
        return found[1] if found else None
    return value


def as_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    try:
        return float(value) if isinstance(value, str) else None
    except ValueError:
        return None


def as_answer(value: Any, answers: list[list[str]]) -> str | None:
    """A source's wording put in the comparison's words: the first `[pattern, answer]` pair
    whose pattern is found in the value. None when the source said something not listed."""
    if value is None or isinstance(value, dict | list):
        return None
    return next((answer for pattern, answer in answers if re.search(pattern, str(value))), None)


def read_values(
    spec: dict[str, Any], document: Any, expect: dict[str, Any], text: str = ""
) -> dict[str, Any]:
    """A reading instead of a price: the values the source spec names, checked against what
    the question fixed for each before any run.

    A question expects either a range, `[low, high]`, or one of a few answers,
    `{"one_of": [...]}`. The result is usable (`count` 1) only when every expected value is
    there and right. The reading is kept as text either way, so a wrong answer shows in the
    report. For a source declared `reading_private` the value is checked and dropped: the
    reading says only whether it was inside the range.
    """
    shown = []
    right = True
    for name, expected in expect.items():
        how = spec["values"].get(name)
        raw = raw_value(how, document, text) if how else None
        if isinstance(expected, dict):
            answer = as_answer(raw, how.get("answers", [])) if how else None
            right = right and answer in expected["one_of"]
            if answer:
                shown.append(answer.replace("_", " "))
            continue
        number = as_number(raw)
        if number is None:
            right = False
            continue
        number *= how.get("scale", 1)
        low, high = expected
        right = right and low <= number <= high
        shown.append(f"{number:.{how.get('digits', 0)}f}{how.get('unit', '')}")
    usable = right and bool(shown)
    if spec.get("reading_private"):
        reading = PRIVATE_INSIDE if usable else PRIVATE_OUTSIDE if shown else PRIVATE_MISSING
    else:
        reading = ", ".join(shown) or None
    return {
        "count": 1 if usable else 0,
        "lowest": None,
        "median": None,
        "currency": None,
        "lowest_stops": None,
        "reading": reading,
    }


def of_the_kind(spec: dict[str, Any], item: Any) -> bool:
    """Whether a result is of the kind the comparison is about.

    A source that mixes kinds (trains with buses) names the field that says which (`only`:
    `path` and the pattern it `matches`). A result made of several parts counts only when
    every part matches; one without the field does not count.
    """
    if "only" not in spec:
        return True
    value = optional(item, spec["only"]["path"])
    parts = value if isinstance(value, list) else [value]
    return bool(parts) and all(
        isinstance(part, str) and re.search(spec["only"]["matches"], part) for part in parts
    )


def cheapest_offer(spec: dict[str, Any], item: Any) -> tuple[float, Any] | None:
    """The lowest price of one result and the object that holds it.

    A source that lists several offers per result (`offers`) is read at its cheapest offer.
    """
    holders = optional(item, spec["offers"]) if "offers" in spec else [item]
    if not isinstance(holders, list):
        return None
    priced = [
        (price, holder)
        for holder in holders
        if (price := as_price(optional(holder, spec["price"]), spec)) is not None
    ]
    return min(priced, key=lambda pair: pair[0]) if priced else None


def extract(spec: dict[str, Any], document: Any, nights: int | None = None) -> dict[str, Any]:
    """Result count, prices, currency and the stops of the cheapest result, per the source spec.

    A source whose price is for the whole stay (`price_covers`) is divided by `nights`.
    """
    items = optional(document, spec["results"])
    if not isinstance(items, list):
        raise McpFailure(f"no list at `{spec['results']}` in the answer")
    divisor = 1
    if "price_covers" in spec and PriceCovers(spec["price_covers"]) is PriceCovers.STAY:
        if not nights or nights < 1:
            raise McpFailure("the source prices a whole stay but the question has no nights")
        divisor = nights
    priced = []
    for item in items:
        offer = cheapest_offer(spec, item) if of_the_kind(spec, item) else None
        if offer is not None:
            priced.append((offer[0] / divisor, item, offer[1]))
    if not priced:
        return {"count": 0, "lowest": None, "median": None, "currency": None, "lowest_stops": None}
    if spec.get("price_private"):
        # The source prices in a currency it picks from where the connection comes from. That
        # is not comparable and says where the owner is, so only the count is kept.
        return {
            "count": len(priced),
            "lowest": None,
            "median": None,
            "currency": None,
            "lowest_stops": None,
        }
    lowest, cheapest_item, holder = min(priced, key=lambda entry: entry[0])
    currency = (
        optional(holder, spec.get("item_currency"))
        or optional(cheapest_item, spec.get("item_currency"))
        or optional(document, spec.get("root_currency"))
    )
    stops = optional(cheapest_item, spec.get("stops"))
    legs = optional(cheapest_item, spec.get("stops_from_legs"))
    if stops is None and isinstance(legs, list):
        stops = max(len(legs) - 1, 0)
    return {
        "count": len(priced),
        "lowest": lowest,
        "median": statistics.median(entry[0] for entry in priced),
        "currency": currency if isinstance(currency, str) else None,
        "lowest_stops": stops if isinstance(stops, int) else None,
    }


class Sessions:
    """One open session per source for the whole evaluation, as a chat session would keep."""

    def __init__(self, servers: dict[str, Any]) -> None:
        self._servers = servers
        self._open: dict[str, tuple[Any, list[str]]] = {}

    def get(self, server: str) -> tuple[Any, list[str]]:
        if server not in self._open:
            session = open_session(self._servers[server])
            try:
                self._open[server] = (session, handshake(session))
            except McpFailure:
                session.close()
                raise
        return self._open[server]

    def drop(self, server: str) -> None:
        """Forget a session after a failure, so the next call starts a fresh one."""
        if server in self._open:
            self._open.pop(server)[0].close()

    def close(self) -> None:
        for server in list(self._open):
            self.drop(server)


def answer_document(spec: dict[str, Any], result: dict[str, Any]) -> Any:
    """The data of an answer, from where the source spec says it is (`answer_in`).

    A source whose structured content is only a wrapper around its text is read at its text.
    """
    if AnswerIn(spec.get("answer_in", AnswerIn.STRUCTURED)) is AnswerIn.TEXT:
        return result_document({"content": result.get("content", [])})
    return result_document(result)


def data_of(result: dict[str, Any]) -> Any:
    """The data of an answer, or None for one that is only a sentence."""
    try:
        return result_document(result)
    except McpFailure:
        return None


def measure(
    source: str, spec: dict[str, Any], sessions: Sessions, question: dict[str, Any], run: int
) -> Measurement:
    """One real call. Failures are recorded, never raised: a failure is a measurement."""
    started = time.monotonic()
    try:
        spec = for_question(spec, question)
        arguments = fill(spec["arguments"], in_source_words(question, spec), date.today())
        session, tools = sessions.get(spec["server"])
        if spec["tool"] not in tools:
            raise McpFailure(f"tool `{spec['tool']}` not offered")
        started = time.monotonic()  # time the search, not the server start
        result = call_tool_result(session, spec["tool"], arguments)
        result = follow(spec.get("then", []), result, partial(call_tool_result, session))
        seconds = time.monotonic() - started
        if "values" in spec:
            values = read_values(spec, data_of(result), question["expect"], result_text(result))
        else:
            values = extract(spec, answer_document(spec, result), stay_nights(question))
        return Measurement(source, question["id"], run, seconds, None, **values)
    except McpFailure as failure:
        sessions.drop(spec["server"])
        return Measurement(
            source,
            question["id"],
            run,
            time.monotonic() - started,
            str(failure)[:200],
            0,
            None,
            None,
            None,
            None,
        )


def combine(measurements: list[Measurement]) -> Cell:
    """One source on one question: medians over the runs that answered."""
    good = [m for m in measurements if m.failure is None]
    priced = [m for m in good if m.lowest is not None]
    best = min(priced, key=lambda m: m.lowest or 0.0) if priced else None
    return Cell(
        runs=len(measurements),
        failures=tuple(m.failure for m in measurements if m.failure),
        count=round(statistics.median(m.count for m in good)) if good else 0,
        lowest=statistics.median(m.lowest for m in priced if m.lowest is not None)
        if priced
        else None,
        currency=best.currency if best else None,
        lowest_stops=best.lowest_stops if best else None,
        seconds=statistics.median(m.seconds for m in good) if good else 0.0,
        reading=next((m.reading for m in good if m.reading), None),
    )


def tabulate(
    measurements: list[Measurement], questions: list[dict[str, Any]], sources: list[str]
) -> dict[str, dict[str, Cell]]:
    """Question id -> source -> cell, from the single measurements."""
    return {
        question["id"]: {
            name: combine(
                [m for m in measurements if m.source == name and m.question == question["id"]]
            )
            for name in sources
        }
        for question in questions
    }


def cheapest_shares(cells: dict[str, Cell]) -> dict[str, float]:
    """For one question: which sources have the lowest price. Ties share the point.

    Prices in different currencies are not compared. The point is decided among the sources
    that price in the currency most of them use; a source in another currency cannot take
    it. With no such majority nobody gets the point.
    """
    priced = {name: cell for name, cell in cells.items() if cell.lowest is not None}
    by_currency = Counter(cell.currency for cell in priced.values()).most_common(2)
    if not by_currency or (len(by_currency) > 1 and by_currency[0][1] == by_currency[1][1]):
        return {}
    priced = {name: cell for name, cell in priced.items() if cell.currency == by_currency[0][0]}
    floor = min(cell.lowest for cell in priced.values() if cell.lowest is not None)
    winners = [
        name
        for name, cell in priced.items()
        if cell.lowest is not None and cell.lowest <= floor * (1 + PRICE_TIE)
    ]
    return {name: 1 / len(winners) for name in winners}


def standings(table: dict[str, dict[str, Cell]], vendor_hosted: dict[str, bool]) -> list[Standing]:
    """Rank the sources. `table` is question id -> source -> cell."""
    questions = list(table)
    sources = sorted({source for cells in table.values() for source in cells})
    needed = MIN_ANSWERED_SHARE * len(questions)
    result = []
    for source in sources:
        cells = [table[question][source] for question in questions if source in table[question]]
        answered = sum(1 for cell in cells if len(cell.failures) < cell.runs)
        timed = [cell.seconds for cell in cells if len(cell.failures) < cell.runs]
        result.append(
            Standing(
                source=source,
                vendor_hosted=vendor_hosted.get(source, False),
                answered=answered,
                covered=sum(1 for cell in cells if cell.usable),
                cheapest=sum(cheapest_shares(table[q]).get(source, 0.0) for q in questions),
                seconds=statistics.median(timed) if timed else 0.0,
                qualifies=answered >= needed,
            )
        )
    return sorted(
        result,
        key=lambda s: (not s.qualifies, -s.covered, -s.cheapest, not s.vendor_hosted, s.seconds),
    )


def money(cell: Cell, show_stops: bool) -> str:
    if cell.reading:
        return cell.reading + ("" if cell.usable else " (not the expected answer)")
    if cell.lowest is None and cell.usable:
        return "price not recorded"
    if cell.lowest is None:
        return "no result" if not cell.failures else "failed"
    stops = f", {cell.lowest_stops} stop(s)" if show_stops and cell.lowest_stops is not None else ""
    return f"{cell.lowest:,.0f} {cell.currency or '(currency not stated)'}{stops}"


def render(
    category: str,
    questions: list[dict[str, Any]],
    table: dict[str, dict[str, Cell]],
    ranking: list[Standing],
    runs: int,
    today: date,
    intro: list[str],
) -> str:
    sources = [standing.source for standing in ranking]
    lines = [
        f"# Evaluation: {category}",
        "",
        f"Measured {today.isoformat()} on the owner's machine by `scripts/evaluate.py {category}`,",
        f"{runs} run(s) per question. Do not edit by hand: rerun the script.",
        "",
        *intro,
        "",
        "## Ranking",
        "",
        "| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |",
        "|---|---|---|---|---|---|",
    ]
    total = len(questions)
    for rank, standing in enumerate(ranking, start=1):
        name = f"`{standing.source}`" + ("" if standing.qualifies else " (out: too many failures)")
        lines.append(
            f"| {rank} | {name} | {standing.answered} of {total} | {standing.covered} of {total} "
            f"| {standing.cheapest:g} | {standing.seconds:.1f} s |"
        )
    lines += [
        "",
        "Order: enough questions answered, then questions with results, then questions where it",
        "had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,",
        "then latency.",
        "",
        "## By question",
        "",
        "| Question | " + " | ".join(f"`{source}`" for source in sources) + " |",
        "|---|" + "---|" * len(sources),
    ]
    for question in questions:
        cells = table[question["id"]]
        lines.append(
            f"| {question['label']} | "
            + " | ".join(money(cells[s], "return_in_days" not in question) for s in sources)
            + " |"
        )
    lines += ["", "## Results returned and latency", ""]
    lines.append("| Question | " + " | ".join(f"`{source}`" for source in sources) + " |")
    lines.append("|---|" + "---|" * len(sources))
    for question in questions:
        cells = table[question["id"]]
        lines.append(
            f"| {question['label']} | "
            + " | ".join(f"{cells[s].count} results, {cells[s].seconds:.1f} s" for s in sources)
            + " |"
        )
    failures = [
        f"- `{source}`, {question['label']}: {failure}"
        for question in questions
        for source in sources
        for failure in sorted(set(table[question["id"]][source].failures))
    ]
    lines += ["", "## Failures", ""] + (failures or ["None."])
    return "\n".join(lines) + "\n"


def check_reading(where: str, spec: dict[str, Any]) -> None:
    """Check one of the ways a source is read (`read_as`)."""
    if "values" in spec and (ignored := sorted(PRICE_KEYS & set(spec))):
        names = ", ".join(f"`{key}`" for key in ignored)
        raise BadDeclaration(f"{where}: read by `values`, which ignores {names}")
    for name, how in spec.get("values", {}).items():
        check_keys(f"{where}, values.{name}", how, VALUE_KEYS)
    if "only" in spec:
        check_keys(f"{where}, only", spec["only"], ONLY_KEYS)
    check_steps(where, spec.get("then", []))
    for key, choices in (("answer_in", AnswerIn), ("price_covers", PriceCovers)):
        if key in spec and spec[key] not in choices:
            raise BadDeclaration(f"{where}: `{key}` is {spec[key]!r}, not one of {[*choices]}")
    for flag in PRIVATE_FLAGS:
        if not isinstance(spec.get(flag, False), bool):
            raise BadDeclaration(f"{where}: `{flag}` must be true or false")
    # `read_values` looks at one flag and `extract` at the other. A source declared private
    # under the one its reader ignores would have its value written.
    needed = "reading_private" if "values" in spec else "price_private"
    if any(spec.get(flag) for flag in PRIVATE_FLAGS) and not spec.get(needed):
        raise BadDeclaration(
            f"{where}: declared private, but read by the other way: set `{needed}`"
        )


def holds_private_flag(value: Any) -> bool:
    if isinstance(value, dict):
        return any(flag in value for flag in PRIVATE_FLAGS) or holds_private_flag([*value.values()])
    return isinstance(value, list) and any(map(holds_private_flag, value))


def check_source(where: str, spec: Any) -> None:
    check_keys(where, spec, SOURCE_KEYS)
    max_runs = spec.get("max_runs", DEFAULT_RUNS)
    if type(max_runs) is not int or max_runs < 1:
        raise BadDeclaration(f"{where}: `max_runs` must be a whole number, 1 or more")
    for kind, over in spec.get("by_kind", {}).items():
        check_keys(f"{where}, by_kind {kind}", over, KIND_KEYS)
    kinds = {f", by_kind {kind}": over for kind, over in spec.get("by_kind", {}).items()}
    for entry, keys in {"": spec, **kinds}.items():
        for key, value in keys.items():
            if key != "by_kind" and holds_private_flag(value):
                raise BadDeclaration(
                    f"{where}{entry}, `{key}`: a private flag is only read at the top of a "
                    "source or of a `by_kind` entry"
                )
    for kind, merged in read_as(spec).items():
        check_reading(where + kind, merged)


def check_names(category: str, questions: list[dict], sources: dict[str, Any]) -> None:
    """The names the sources and the questions share. One that matches nothing on the other
    side is ignored: the source shows no result, or is sent the untranslated word."""
    kinds = {question.get("kind") for question in questions}
    fields = {field for question in questions for field in question}
    expected = {name for question in questions for name in question.get("expect", {})}
    read: set[str] = set()
    for source, spec in sources.items():
        ways = read_as(spec).values()
        values = {name for way in ways for name in way.get("values", {})}
        translated = {field for way in ways for field in way.get("translate", {})}
        read |= values
        for key, names, known, missing in (
            ("by_kind", set(spec.get("by_kind", {})), kinds, "no question is of that kind"),
            ("translate", translated, fields, "no question has that field"),
            ("values", values, expected, "no question expects it"),
        ):
            for name in sorted(names - known):
                raise BadDeclaration(
                    f"eval/sources/{category}.json, {source}: `{key}` has {name!r}, but {missing}"
                )
    for name in sorted(expected - read):
        raise BadDeclaration(
            f"eval/questions, {category}: `expect` names {name!r}, which no source reads"
        )


def read_questions(category: str) -> dict[str, Any]:
    where = f"eval/questions/{category}.json"
    questions_file = json.loads((QUESTIONS_DIR / f"{category}.json").read_text())
    check_keys(where, questions_file, QUESTIONS_KEYS)
    for question in questions_file.get("questions", []):
        here = f"{where}, question {question.get('id')}"
        check_keys(here, question, QUESTION_FIELDS)
        for name, expected in question.get("expect", {}).items():
            if isinstance(expected, dict):
                check_keys(f"{here}, expect.{name}", expected, ANSWER_KEYS)
    return questions_file


def load(category: str) -> tuple[list[dict[str, Any]], dict[str, Any], str, list[str]]:
    """The questions, sources, notes and intro of a category, every key in them checked."""
    questions_file = read_questions(category)
    # A category may ask another category's questions (`questions_from`) with its own wording.
    asked = questions_file.get("questions_from", category)
    questions = read_questions(asked)["questions"]
    sources = {
        name: spec
        for name, spec in json.loads((SOURCES_DIR / f"{category}.json").read_text()).items()
        if not name.startswith("_")
    }
    for name, spec in sources.items():
        check_source(f"eval/sources/{category}.json, {name}", spec)
    check_names(category, questions, sources)
    return (
        questions,
        sources,
        questions_file.get("notes", ""),
        questions_file["intro"],
    )


@dataclass(frozen=True, slots=True)
class Options:
    category: str
    runs: int
    only: tuple[str, ...]


def options_of(argv: list[str]) -> Options:
    parser = argparse.ArgumentParser(description="Compare the sources of one category.")
    parser.add_argument(
        "category",
        choices=sorted(path.stem for path in QUESTIONS_DIR.glob("*.json")),
        metavar="category",
        help="a file name under eval/questions, without .json",
    )
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS, help="runs per question")
    parser.add_argument("--only", nargs="+", default=[], help="only these sources")
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be 1 or more")
    return Options(args.category, args.runs, tuple(args.only))


def main() -> int:
    options = options_of(sys.argv[1:])
    try:
        questions, sources, notes, intro = load(options.category)
    except BadDeclaration as problem:
        print(f"evaluate: {problem}", file=sys.stderr)
        return 2
    missing = ", ".join(f"`{name}`" for name in options.only if name not in sources)
    if missing:
        print(
            f"evaluate: no source {missing} in {options.category}; it has: {', '.join(sources)}",
            file=sys.stderr,
        )
        return 2
    if options.only:
        sources = {name: spec for name, spec in sources.items() if name in options.only}
    servers = json.loads(MCP_CONFIG.read_text())["mcpServers"]
    unknown = [
        name
        for name, spec in sources.items()
        if any(merged["server"] not in servers for merged in read_as(spec).values())
    ]
    if unknown:
        print(f"evaluate: not configured in .mcp.json: {', '.join(unknown)}", file=sys.stderr)
        return 2

    measurements: list[Measurement] = []
    sessions = Sessions(servers)
    try:
        for run in range(1, options.runs + 1):
            for question in questions:
                for name, spec in sources.items():
                    if run > spec.get("max_runs", options.runs):
                        continue  # a source capped to fewer runs, e.g. one run with robots ignored
                    print(f"run {run}: {question['id']} on {name} ...", file=sys.stderr, flush=True)
                    measurements.append(measure(name, spec, sessions, question, run))
                    time.sleep(PAUSE_S)
    finally:
        sessions.close()

    table = tabulate(measurements, questions, list(sources))
    vendor_hosted = {name: bool(spec.get("vendor_hosted")) for name, spec in sources.items()}
    ranking = standings(table, vendor_hosted)
    today = date.today()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    raw = RESULTS_DIR / f"{options.category}-{today.isoformat()}.json"
    raw.write_text(
        json.dumps(
            {
                "category": options.category,
                "date": today.isoformat(),
                "runs": options.runs,
                "measurements": [asdict(m) for m in measurements],
            },
            indent=2,
        )
        + "\n"
    )
    report = render(options.category, questions, table, ranking, options.runs, today, intro)
    if notes:
        report += f"\n## Notes\n\n{notes}\n"
    (DOCS_DIR / f"{options.category}.md").write_text(report)
    print(report)
    print(f"Raw measurements: {raw.relative_to(ROOT)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
