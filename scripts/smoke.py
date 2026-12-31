#!/usr/bin/env -S uv run --frozen python
"""Smoke check: one real query per MCP server configured in .mcp.json.

    ./run scripts/smoke.py              check every configured server
    ./run scripts/smoke.py kiwi fli     check only these

Each server is started exactly as .mcp.json configures it (same command, arguments and
`env` block), asked for its tool list, then sent the one call that smoke/cases.json
holds for it. The call passes when it is not an error and every `expect` rule holds.
A case whose tool starts a job and answers with where the results will be declares `then`:
the calls that follow, each built from the answer before it, as in scripts/evaluate.py. The
`expect` rules read the last answer.
A configured server with no case fails: a source cannot be wired in without a check.

A server is skipped, not failed, in two situations only: its configuration names an
environment variable that has no value, or its case declares `"sign_in": "oauth"` and the
server answers 401. A skip means "not checked", so it never hides a broken source: a server
that declares a sign-in and answers anything else fails.

Exit status is 0 when no checked server fails, and 2, with nothing checked, when a case holds
a key this script would ignore. Standard library only.
"""

import argparse
import json
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from functools import partial
from typing import Any

from mcpclient import (
    MCP_CONFIG,
    ROOT,
    BadDeclaration,
    MissingSecret,
    SignInRequired,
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
from mcpclient import McpFailure as SmokeFailure

CASES_FILE = ROOT / "smoke" / "cases.json"

DATE_TOKEN = re.compile(r"\{today([+-]\d+)\|([^}]+)\}")

# Every key a case and its `expect` rules may hold. Any other stops the run: a rule with a
# mistyped comparison would otherwise always pass.
CASE_KEYS = frozenset({"tool", "arguments", "then", "expect", "show", "sign_in"})
# A rule is `text_matches` alone, or a `path` with any of the comparisons.
TEXT_RULE_KEYS = frozenset({"text_matches"})
PATH_RULE_KEYS = frozenset({"path", "equals", "greater_than", "min_length"})


class Status(StrEnum):
    PASS = "PASS"
    SKIP = "SKIP"
    FAIL = "FAIL"


class SignIn(StrEnum):
    """What a case may declare under `sign_in`: a sign-in this script cannot do."""

    OAUTH = "oauth"


@dataclass(frozen=True, slots=True)
class Outcome:
    server: str
    status: Status
    detail: str
    seconds: float


def expand_dates(value: Any, today: date) -> Any:
    """Replace {today+N|strftime-format} (or today-N) so a case never holds a stale date."""
    if isinstance(value, str):
        return DATE_TOKEN.sub(
            lambda m: (today + timedelta(days=int(m.group(1)))).strftime(m.group(2)), value
        )
    if isinstance(value, list):
        return [expand_dates(item, today) for item in value]
    if isinstance(value, dict):
        return {key: expand_dates(item, today) for key, item in value.items()}
    return value


def check_rule(rule: dict[str, Any], text: str, document: Any = None) -> None:
    """Raise SmokeFailure unless the tool's output satisfies one `expect` rule.

    `text_matches` reads the text; a `path` rule reads `document`, the answer's data, or the
    text as JSON when no data is given.
    """
    if "text_matches" in rule:
        if not re.search(rule["text_matches"], text):
            raise SmokeFailure(f"output does not match /{rule['text_matches']}/")
        return
    if document is None:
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
        except SmokeFailure, ValueError:
            continue
    return ", ".join(shown) or f"{len(text)} characters returned"


def check_case(session: Any, case: dict[str, Any]) -> str:
    """Make a case's call, and the calls it declares under `then`, and check the last answer."""
    tools = handshake(session)
    steps = case.get("then", [])
    for tool in [case["tool"], *(step["tool"] for step in steps)]:
        if tool not in tools:
            raise SmokeFailure(f"tool `{tool}` not offered; the server has: {', '.join(tools)}")
    arguments = expand_dates(case.get("arguments", {}), date.today())
    result = call_tool_result(session, case["tool"], arguments)
    result = follow(steps, result, partial(call_tool_result, session))
    # Some servers answer in prose and put the data in structuredContent: check that.
    structured = result.get("structuredContent")
    text = json.dumps(structured) if structured else result_text(result)
    try:
        document = result_document(result)
    except SmokeFailure:
        document = None
    for rule in case.get("expect", []):
        check_rule(rule, text, document)
    return summarise(case, text)


def run_case(config: dict[str, Any], case: dict[str, Any]) -> str:
    session = open_session(config)
    try:
        return check_case(session, case)
    finally:
        session.close()


def answers_without_sign_in(config: dict[str, Any]) -> str:
    """For a case that declares a sign-in: only knock. Raises SignInRequired when it holds."""
    session = open_session(config)
    try:
        handshake(session)
        return "answered"
    finally:
        session.close()


def judge(case: dict[str, Any], run: Callable[[], str]) -> tuple[Status, str]:
    """Run one case and decide its status. `run` returns the detail of a pass or raises."""
    declares_sign_in = "sign_in" in case and SignIn(case["sign_in"]) is SignIn.OAUTH
    try:
        detail = run()
    except MissingSecret as skipped:
        return Status.SKIP, str(skipped)
    except SignInRequired as wanted:
        if declares_sign_in:
            return Status.SKIP, "needs an OAuth sign-in; the endpoint answered 401 as expected"
        return Status.FAIL, str(wanted)
    except SmokeFailure as failure:
        return Status.FAIL, str(failure)
    if declares_sign_in:
        return Status.FAIL, "the case declares a sign-in but the server answered without one"
    return Status.PASS, detail


def check_expectation(where: str, rule: Any) -> None:
    if isinstance(rule, dict) and "text_matches" in rule:
        check_keys(where, rule, TEXT_RULE_KEYS)
        return
    check_keys(where, rule, PATH_RULE_KEYS)
    if "path" not in rule:
        raise BadDeclaration(f"{where}: needs `path` or `text_matches`")


def load_cases() -> dict[str, Any]:
    """The smoke cases, every key in them checked."""
    cases = {
        name: case
        for name, case in json.loads(CASES_FILE.read_text()).items()
        if not name.startswith("_")
    }
    for name, case in cases.items():
        where = f"smoke/cases.json, {name}"
        check_keys(where, case, CASE_KEYS)
        check_steps(where, case.get("then", []))
        for rule in case.get("expect", []):
            check_expectation(f"{where}, expect", rule)
        if "sign_in" in case and case["sign_in"] not in SignIn:
            raise BadDeclaration(
                f"{where}: `sign_in` is {case['sign_in']!r}, not one of {[*SignIn]}"
            )
    return cases


def check_server(name: str, servers: dict[str, Any], cases: dict[str, Any]) -> Outcome:
    started = time.monotonic()
    if name not in servers:
        status, detail = Status.FAIL, "has a smoke case but is not configured in .mcp.json"
    elif name not in cases:
        status, detail = Status.FAIL, "configured in .mcp.json but has no case in smoke/cases.json"
    else:
        case = cases[name]
        run = answers_without_sign_in if "sign_in" in case else partial(run_case, case=case)
        status, detail = judge(case, partial(run, servers[name]))
    return Outcome(name, status, detail, time.monotonic() - started)


def summary(outcomes: list[Outcome]) -> str:
    counts = {status: [o.server for o in outcomes if o.status is status] for status in Status}
    text = (
        f"{len(counts[Status.PASS])} passed, {len(counts[Status.SKIP])} skipped, "
        f"{len(counts[Status.FAIL])} failed"
    )
    return text + (f": {', '.join(counts[Status.FAIL])}" if counts[Status.FAIL] else "")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="One real query per MCP server configured in .mcp.json."
    )
    parser.add_argument("servers", nargs="*", help="server names to check (default: all)")
    selected = parser.parse_args().servers

    servers = json.loads(MCP_CONFIG.read_text())["mcpServers"]
    try:
        cases = load_cases()
    except BadDeclaration as problem:
        print(f"smoke: {problem}", file=sys.stderr)
        return 2
    names = selected or sorted({*servers, *cases})

    outcomes = []
    for name in names:
        print(f"checking {name} ...", file=sys.stderr, flush=True)
        outcomes.append(check_server(name, servers, cases))

    width = max(len(outcome.server) for outcome in outcomes)
    print(f"\nSmoke check, {date.today().isoformat()}\n")
    for outcome in outcomes:
        print(
            f"{outcome.server:<{width}}  {outcome.status}  "
            f"{outcome.seconds:5.1f} s  {outcome.detail}"
        )
    print(f"\n{summary(outcomes)}")
    return 1 if any(outcome.status is Status.FAIL for outcome in outcomes) else 0


if __name__ == "__main__":
    sys.exit(main())
