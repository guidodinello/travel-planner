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
import os
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
MCP_CONFIG = ROOT / ".mcp.json"
CASES_FILE = ROOT / "smoke" / "cases.json"

PROTOCOL_VERSION = "2025-06-18"
STARTUP_TIMEOUT_S = 60
CALL_TIMEOUT_S = 150

# A stdio server gets these from the caller's environment plus its own `env` block,
# and nothing else: a server never sees another server's secret.
BASE_ENV_NAMES = (
    "PATH",
    "HOME",
    "USER",
    "LANG",
    "LC_ALL",
    "TMPDIR",
    "XDG_CACHE_HOME",
    "XDG_DATA_HOME",
)

ENV_REFERENCE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")
DATE_TOKEN = re.compile(r"\{today\+(\d+)\|([^}]+)\}")


class SmokeFailure(Exception):
    """A server did not pass its smoke case. The message is the reason shown in the table."""


@dataclass(frozen=True, slots=True)
class Outcome:
    server: str
    passed: bool
    detail: str
    seconds: float


def expand_env(value: Any, env: dict[str, str], missing: set[str]) -> Any:
    """Expand ${VAR} and ${VAR:-default} the way Claude Code does for .mcp.json.

    A variable that is unset and has no default is recorded in `missing`.
    """
    if isinstance(value, str):

        def replace(match: re.Match[str]) -> str:
            name, default = match.group(1), match.group(2)
            if name in env:
                return env[name]
            if default is not None:
                return default
            missing.add(name)
            return match.group(0)

        return ENV_REFERENCE.sub(replace, value)
    if isinstance(value, list):
        return [expand_env(item, env, missing) for item in value]
    if isinstance(value, dict):
        return {key: expand_env(item, env, missing) for key, item in value.items()}
    return value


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


def request(request_id: int, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    message: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    return message


INITIALIZE_PARAMS = {
    "protocolVersion": PROTOCOL_VERSION,
    "capabilities": {},
    "clientInfo": {"name": "travel-planner-smoke", "version": "1"},
}
INITIALIZED = {"jsonrpc": "2.0", "method": "notifications/initialized"}


class StdioSession:
    """One MCP server process, spoken to over stdin/stdout with newline-delimited JSON."""

    def __init__(self, command: list[str], env: dict[str, str]) -> None:
        try:
            self._process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
                cwd=ROOT,
            )
        except OSError as error:
            raise SmokeFailure(f"could not start `{command[0]}`: {error.strerror}") from error
        self._messages: queue.Queue[dict[str, Any]] = queue.Queue()
        self._stderr_tail: list[str] = []
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def _read_stdout(self) -> None:
        assert self._process.stdout is not None
        for line in self._process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue  # a server that prints non-JSON to stdout; ignore the line
            if isinstance(message, dict):
                self._messages.put(message)

    def _read_stderr(self) -> None:
        assert self._process.stderr is not None
        for line in self._process.stderr:
            if line.strip():
                self._stderr_tail = [*self._stderr_tail[-4:], line.strip()]

    def send(self, message: dict[str, Any]) -> None:
        assert self._process.stdin is not None
        try:
            self._process.stdin.write(json.dumps(message) + "\n")
            self._process.stdin.flush()
        except OSError as error:
            raise SmokeFailure(self._exit_reason()) from error

    def call(self, message: dict[str, Any], timeout_s: float) -> dict[str, Any]:
        self.send(message)
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            try:
                reply = self._messages.get(timeout=0.25)
            except queue.Empty:
                if self._process.poll() is not None and self._messages.empty():
                    raise SmokeFailure(self._exit_reason()) from None
                continue
            if reply.get("id") == message["id"]:
                return reply
        raise SmokeFailure(f"no answer to {message['method']} within {timeout_s:.0f} s")

    def _exit_reason(self) -> str:
        time.sleep(0.2)  # let the stderr reader catch the last lines
        reason = self._stderr_tail[0] if self._stderr_tail else "no error output"
        return f"server exited with status {self._process.poll()}: {reason}"

    def close(self) -> None:
        if self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()


class HttpSession:
    """One remote MCP server, spoken to over streamable HTTP."""

    def __init__(self, url: str, headers: dict[str, str]) -> None:
        self._url = url
        self._headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            **headers,
        }

    def send(self, message: dict[str, Any]) -> None:
        self._post(message, timeout_s=STARTUP_TIMEOUT_S)

    def call(self, message: dict[str, Any], timeout_s: float) -> dict[str, Any]:
        body = self._post(message, timeout_s)
        for candidate in self._json_documents(body):
            if isinstance(candidate, dict) and candidate.get("id") == message["id"]:
                return candidate
        raise SmokeFailure(f"no answer to {message['method']} in the HTTP response")

    def _post(self, message: dict[str, Any], timeout_s: float) -> str:
        http_request = urllib.request.Request(
            self._url, data=json.dumps(message).encode(), headers=self._headers, method="POST"
        )
        try:
            with urllib.request.urlopen(http_request, timeout=timeout_s) as response:
                session_id = response.headers.get("Mcp-Session-Id")
                if session_id:
                    self._headers["Mcp-Session-Id"] = session_id
                return response.read().decode()
        except urllib.error.HTTPError as error:
            raise SmokeFailure(f"HTTP {error.code} from {self._url}") from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise SmokeFailure(f"could not reach {self._url}: {error}") from error

    @staticmethod
    def _json_documents(body: str) -> list[Any]:
        """The response is either one JSON document or a server-sent event stream of them."""
        texts = [line[5:].strip() for line in body.splitlines() if line.startswith("data:")] or [
            body
        ]
        documents = []
        for text in texts:
            try:
                documents.append(json.loads(text))
            except ValueError:
                continue
        return documents

    def close(self) -> None:
        return None


def open_session(config: dict[str, Any]) -> StdioSession | HttpSession:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": os.environ.get("CLAUDE_PROJECT_DIR", str(ROOT))}
    missing: set[str] = set()
    expanded = expand_env(config, env, missing)
    if missing:
        raise SmokeFailure(f"environment variable not set: {', '.join(sorted(missing))}")
    if "url" in expanded:
        return HttpSession(expanded["url"], expanded.get("headers", {}))
    server_env = {name: os.environ[name] for name in BASE_ENV_NAMES if name in os.environ}
    server_env.update(expanded.get("env", {}))
    return StdioSession([expanded["command"], *expanded.get("args", [])], server_env)


def lookup(document: Any, path: str) -> Any:
    """Follow a dotted path such as `itineraries.0.price` into parsed JSON."""
    current = document
    for part in path.split("."):
        try:
            current = current[int(part)] if isinstance(current, list) else current[part]
        except (KeyError, IndexError, ValueError, TypeError):
            raise SmokeFailure(
                f"`{path}` is missing from the result (stopped at `{part}`)"
            ) from None
    return current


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
        reply = session.call(request(1, "initialize", INITIALIZE_PARAMS), STARTUP_TIMEOUT_S)
        if "result" not in reply:
            raise SmokeFailure(f"initialize failed: {reply.get('error')}")
        session.send(INITIALIZED)

        reply = session.call(request(2, "tools/list"), STARTUP_TIMEOUT_S)
        tools = [tool["name"] for tool in reply.get("result", {}).get("tools", [])]
        if case["tool"] not in tools:
            raise SmokeFailure(
                f"tool `{case['tool']}` not offered; the server has: {', '.join(tools)}"
            )

        arguments = expand_dates(case.get("arguments", {}), date.today())
        reply = session.call(
            request(3, "tools/call", {"name": case["tool"], "arguments": arguments}), CALL_TIMEOUT_S
        )
        if "result" not in reply:
            raise SmokeFailure(f"call failed: {reply.get('error')}")
        result = reply["result"]
        text = "".join(part.get("text", "") for part in result.get("content", []))
        if result.get("isError"):
            raise SmokeFailure(f"tool returned an error: {' '.join(text.split())[:160]}")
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
