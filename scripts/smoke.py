#!/usr/bin/env -S uv run --frozen python
"""Smoke check: one real query per MCP server configured in .mcp.json.

    ./run scripts/smoke.py              check every configured server
    ./run scripts/smoke.py kiwi fli     check only these

Each server is started exactly as .mcp.json configures it (same command, arguments and
`env` block), asked for its tool list, then sent the one call that smoke/cases.json
holds for it. The call passes when it is not an error and every `expect` rule holds.
A configured server with no case fails: a source cannot be wired in without a check.

Exit status is 0 only when every checked server passes. Standard library only.
"""

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from mcpclient import (
    MCP_CONFIG,
    ROOT,
    call_tool_result,
    handshake,
    lookup,
    open_session,
    result_text,
)
from mcpclient import McpFailure as SmokeFailure

CASES_FILE = ROOT / "smoke" / "cases.json"

DATE_TOKEN = re.compile(r"\{today\+(\d+)\|([^}]+)\}")


@dataclass(frozen=True, slots=True)
class Outcome:
    server: str
    passed: bool
    detail: str
    seconds: float


def expand_dates(value: Any, today: date) -> Any:
    """Replace {today+N|strftime-format} so a case never holds a date that goes stale."""
    if isinstance(value, str):
        return DATE_TOKEN.sub(
            lambda m: (today + timedelta(days=int(m.group(1)))).strftime(m.group(2)), value
        )
    if isinstance(value, list):
        return [expand_dates(item, today) for item in value]
    if isinstance(value, dict):
        return {key: expand_dates(item, today) for key, item in value.items()}
    return value


def check_rule(rule: dict[str, Any], text: str) -> None:
    """Raise SmokeFailure unless the tool's text output satisfies one `expect` rule."""
    if "text_matches" in rule:
        if not re.search(rule["text_matches"], text):
            raise SmokeFailure(f"output does not match /{rule['text_matches']}/")
        return
    try:
        document = json.loads(text)
    except ValueError:
        raise SmokeFailure("output is not JSON, but the case expects a JSON field") from None
    actual = lookup(document, rule["path"])
    if "equals" in rule and actual != rule["equals"]:
        raise SmokeFailure(f"`{rule['path']}` is {actual!r}, expected {rule['equals']!r}")
    if "greater_than" in rule and not (
        isinstance(actual, int | float) and actual > rule["greater_than"]
    ):
        raise SmokeFailure(
            f"`{rule['path']}` is {actual!r}, expected more than {rule['greater_than']}"
        )
    if "min_length" in rule and not (
        isinstance(actual, list | dict | str) and len(actual) >= rule["min_length"]
    ):
        raise SmokeFailure(f"`{rule['path']}` has fewer than {rule['min_length']} items")


def summarise(case: dict[str, Any], text: str) -> str:
    """The fields a case asks to show on a pass, e.g. `resultsCount=15`."""
    shown = []
    for path in case.get("show", []):
        try:
            shown.append(f"{path}={lookup(json.loads(text), path)}")
        except (SmokeFailure, ValueError):
            continue
    return ", ".join(shown) or f"{len(text)} characters returned"


def run_case(config: dict[str, Any], case: dict[str, Any]) -> str:
    session = open_session(config)
    try:
        tools = handshake(session)
        if case["tool"] not in tools:
            raise SmokeFailure(
                f"tool `{case['tool']}` not offered; the server has: {', '.join(tools)}"
            )
        arguments = expand_dates(case.get("arguments", {}), date.today())
        result = call_tool_result(session, case["tool"], arguments)
        # Some servers answer in prose and put the data in structuredContent: check that.
        structured = result.get("structuredContent")
        text = json.dumps(structured) if structured else result_text(result)
        for rule in case.get("expect", []):
            check_rule(rule, text)
        return summarise(case, text)
    finally:
        session.close()


def check_server(name: str, servers: dict[str, Any], cases: dict[str, Any]) -> Outcome:
    started = time.monotonic()
    try:
        if name not in servers:
            raise SmokeFailure("has a smoke case but is not configured in .mcp.json")
        if name not in cases:
            raise SmokeFailure("configured in .mcp.json but has no case in smoke/cases.json")
        detail = run_case(servers[name], cases[name])
        passed = True
    except SmokeFailure as failure:
        detail, passed = str(failure), False
    return Outcome(name, passed, detail, time.monotonic() - started)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="One real query per MCP server configured in .mcp.json."
    )
    parser.add_argument("servers", nargs="*", help="server names to check (default: all)")
    selected = parser.parse_args().servers

    servers = json.loads(MCP_CONFIG.read_text())["mcpServers"]
    cases = {
        name: case
        for name, case in json.loads(CASES_FILE.read_text()).items()
        if not name.startswith("_")
    }
    names = selected or sorted({*servers, *cases})

    outcomes = []
    for name in names:
        print(f"checking {name} ...", file=sys.stderr, flush=True)
        outcomes.append(check_server(name, servers, cases))

    width = max(len(outcome.server) for outcome in outcomes)
    print(f"\nSmoke check, {date.today().isoformat()}\n")
    for outcome in outcomes:
        status = "PASS" if outcome.passed else "FAIL"
        print(f"{outcome.server:<{width}}  {status}  {outcome.seconds:5.1f} s  {outcome.detail}")
    failed = [outcome.server for outcome in outcomes if not outcome.passed]
    print(
        f"\n{len(outcomes) - len(failed)} passed, {len(failed)} failed"
        + (f": {', '.join(failed)}" if failed else "")
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
