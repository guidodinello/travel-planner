#!/usr/bin/env -S uv run --frozen python
"""Compare the sources of one category on the same fixed questions.

    ./run scripts/evaluate.py flights            three runs of every question on every source
    ./run scripts/evaluate.py flights --runs 1   a quick look

Reads eval/questions/<category>.json (the questions) and eval/sources/<category>.json (how
each source is asked and where the results sit in its answer). Every server is started as
.mcp.json configures it. Calls go out one at a time with a pause between them: this is a
handful of searches per site, never a crawl.

Writes the raw measurements to eval/results/<category>-<date>.json and the table to
docs/eval/<category>.md. It calls real services, so it runs on the owner's machine only.

The ranking rule is fixed here, before any run:
  1. a source must answer at least MIN_ANSWERED of the questions, or it is out;
  2. more questions with at least one usable result is better;
  3. then more questions where it has the lowest price (ties shared);
  4. then a source run by the vendor of its data beats an unofficial one;
  5. then the lower median latency.
"""

import argparse
import json
import re
import statistics
import sys
import time
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any

from mcpclient import (
    MCP_CONFIG,
    ROOT,
    McpFailure,
    call_tool_result,
    handshake,
    lookup,
    open_session,
    result_document,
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

TOKEN = re.compile(r"\{([a-z_]+)(?:\|([^}]+))?\}")
OMIT = object()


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


def optional(document: Any, path: str | None) -> Any:
    if not path:
        return None
    try:
        return lookup(document, path)
    except McpFailure:
        return None


def extract(spec: dict[str, Any], document: Any) -> dict[str, Any]:
    """Result count, prices, currency and the stops of the cheapest result, per the source spec."""
    items = optional(document, spec["results"])
    if not isinstance(items, list):
        raise McpFailure(f"no list at `{spec['results']}` in the answer")
    priced = []
    for item in items:
        price = optional(item, spec["price"])
        if isinstance(price, int | float) and not isinstance(price, bool) and price > 0:
            priced.append((float(price), item))
    if not priced:
        return {"count": 0, "lowest": None, "median": None, "currency": None, "lowest_stops": None}
    lowest, cheapest_item = min(priced, key=lambda pair: pair[0])
    currency = optional(cheapest_item, spec.get("item_currency")) or optional(
        document, spec.get("root_currency")
    )
    stops = optional(cheapest_item, spec.get("stops"))
    legs = optional(cheapest_item, spec.get("stops_from_legs"))
    if stops is None and isinstance(legs, list):
        stops = max(len(legs) - 1, 0)
    return {
        "count": len(priced),
        "lowest": lowest,
        "median": statistics.median(price for price, _ in priced),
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


def measure(
    source: str, spec: dict[str, Any], sessions: Sessions, question: dict[str, Any], run: int
) -> Measurement:
    """One real call. Failures are recorded, never raised: a failure is a measurement."""
    arguments = fill(spec["arguments"], question, date.today())
    started = time.monotonic()
    try:
        session, tools = sessions.get(spec["server"])
        if spec["tool"] not in tools:
            raise McpFailure(f"tool `{spec['tool']}` not offered")
        started = time.monotonic()  # time the search, not the server start
        result = call_tool_result(session, spec["tool"], arguments)
        seconds = time.monotonic() - started
        values = extract(spec, result_document(result))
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
    )


def cheapest_shares(cells: dict[str, Cell]) -> dict[str, float]:
    """For one question: which sources have the lowest price. Ties share the point.

    Prices in different currencies are not compared: nobody gets the point.
    """
    priced = {name: cell for name, cell in cells.items() if cell.lowest is not None}
    if not priced or len({cell.currency for cell in priced.values()}) > 1:
        return {}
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
    if cell.lowest is None:
        return "no result" if not cell.failures else "failed"
    stops = f", {cell.lowest_stops} stop(s)" if show_stops and cell.lowest_stops is not None else ""
    return f"{cell.lowest:,.0f} {cell.currency or '?'}{stops}"


def render(
    category: str,
    questions: list[dict[str, Any]],
    table: dict[str, dict[str, Cell]],
    ranking: list[Standing],
    runs: int,
    today: date,
) -> str:
    sources = [standing.source for standing in ranking]
    lines = [
        f"# Evaluation: {category}",
        "",
        f"Measured {today.isoformat()} on the owner's machine by `scripts/evaluate.py {category}`,",
        f"{runs} run(s) per question. Do not edit by hand: rerun the script.",
        "",
        "A price is what a search returned at that moment, not a quote. Each cell is the lowest",
        "price the source returned (median over the runs), with the stops of that itinerary",
        "for one-way questions.",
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


def load(category: str) -> tuple[list[dict[str, Any]], dict[str, Any], str]:
    questions_file = json.loads((QUESTIONS_DIR / f"{category}.json").read_text())
    sources = {
        name: spec
        for name, spec in json.loads((SOURCES_DIR / f"{category}.json").read_text()).items()
        if not name.startswith("_")
    }
    return questions_file["questions"], sources, questions_file.get("notes", "")


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare the sources of one category.")
    parser.add_argument("category", help="a file name under eval/questions, without .json")
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS, help="runs per question")
    parser.add_argument("--only", nargs="*", default=[], help="only these sources")
    options = parser.parse_args()

    questions, sources, notes = load(options.category)
    if options.only:
        sources = {name: spec for name, spec in sources.items() if name in options.only}
    servers = json.loads(MCP_CONFIG.read_text())["mcpServers"]
    unknown = [name for name, spec in sources.items() if spec["server"] not in servers]
    if unknown:
        print(f"evaluate: not configured in .mcp.json: {', '.join(unknown)}", file=sys.stderr)
        return 2

    measurements: list[Measurement] = []
    sessions = Sessions(servers)
    try:
        for run in range(1, options.runs + 1):
            for question in questions:
                for name, spec in sources.items():
                    print(f"run {run}: {question['id']} on {name} ...", file=sys.stderr, flush=True)
                    measurements.append(measure(name, spec, sessions, question, run))
                    time.sleep(PAUSE_S)
    finally:
        sessions.close()

    table = {
        question["id"]: {
            name: combine(
                [m for m in measurements if m.source == name and m.question == question["id"]]
            )
            for name in sources
        }
        for question in questions
    }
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
    report = render(options.category, questions, table, ranking, options.runs, today)
    if notes:
        report += f"\n## Notes\n\n{notes}\n"
    (DOCS_DIR / f"{options.category}.md").write_text(report)
    print(report)
    print(f"Raw measurements: {raw.relative_to(ROOT)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
