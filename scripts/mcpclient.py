"""A small MCP client: enough to start a server as .mcp.json configures it and call one tool.

Used by the smoke check, the evaluation and the security gate. Standard library only.
"""

import http.client
import json
import os
import queue
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
MCP_CONFIG = ROOT / ".mcp.json"

PROTOCOL_VERSION = "2025-06-18"
USER_AGENT = "mcp-client/1.0"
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


# When a remote server answers "too many requests" and says how long to wait, wait and try
# again, this many times at most and never longer than the cap. Anything else is a failure.
RATE_LIMIT_RETRIES = 2
RATE_LIMIT_MAX_WAIT_S = 60
HTTP_UNAUTHORIZED = 401
ERROR_BODY_BYTES = 4000
CLIENT_NAME = "travel-planner"


class BadDeclaration(Exception):
    """A declaration file (evaluation sources or questions, smoke cases) says something the
    scripts would ignore. Not an McpFailure: it stops the run, it is not a measurement."""


def check_keys(where: str, mapping: Any, known: frozenset[str]) -> None:
    """Refuse a key that is not in `known`: a mistyped one would be ignored."""
    if not isinstance(mapping, dict):
        raise BadDeclaration(f"{where}: not an object")
    unknown = sorted(set(mapping) - known)
    if unknown:
        raise BadDeclaration(
            f"{where}: unknown key {', '.join(map(repr, unknown))}; "
            f"known: {', '.join(sorted(known))}"
        )


class McpFailure(Exception):
    """A server could not be started or did not answer usefully. The message says why."""


class HttpFailure(McpFailure):
    """A remote server answered with an HTTP error. `retry_after` is the wait it asked for in
    seconds, None when it gave none that can be read; `body` is the start of what it said."""

    def __init__(self, url: str, status: int, retry_after: float | None, body: str) -> None:
        super().__init__(f"HTTP {status} from {url}")
        self.status = status
        self.retry_after = retry_after
        self.body = body


class ToolError(McpFailure):
    """A tool answered with `isError`. `text` is its whole answer, for a caller that must tell
    one kind of error from another; the message keeps a short form of it."""

    def __init__(self, text: str) -> None:
        super().__init__(f"tool returned an error: {' '.join(text.split())[:160]}")
        self.text = text


class MissingSecret(McpFailure):
    """The configuration names an environment variable that has no value."""


class SignInRequired(McpFailure):
    """A remote server answered 401: it wants a sign-in this client does not do."""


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


def request(request_id: int, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    message: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    return message


def initialize_params(client_name: str) -> dict[str, Any]:
    return {
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": {},
        "clientInfo": {"name": client_name, "version": "1"},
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
            raise McpFailure(f"could not start `{command[0]}`: {error.strerror}") from error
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
            raise McpFailure(self._exit_reason()) from error

    def call(self, message: dict[str, Any], timeout_s: float) -> dict[str, Any]:
        self.send(message)
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            try:
                reply = self._messages.get(timeout=0.25)
            except queue.Empty:
                if self._process.poll() is not None and self._messages.empty():
                    raise McpFailure(self._exit_reason()) from None
                continue
            if reply.get("id") == message["id"]:
                return reply
        raise McpFailure(f"no answer to {message['method']} within {timeout_s:.0f} s")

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


class _RefuseRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect comes back as the 3xx it is: nothing, keys included, goes where it points."""

    def http_error_302(self, req, fp, code, msg, headers):
        return None  # before the standard handler, which reads `Location` and may raise on it

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


OPENER = urllib.request.build_opener(_RefuseRedirects())


class HttpSession:
    """One remote MCP server, spoken to over streamable HTTP.

    `rate_limit_retries` is how many times a "too many requests" is waited out and asked again;
    `send_timeout_s` is the time limit of a message that wants no answer.
    """

    def __init__(
        self,
        url: str,
        headers: dict[str, str],
        *,
        rate_limit_retries: int = RATE_LIMIT_RETRIES,
        send_timeout_s: float = STARTUP_TIMEOUT_S,
    ) -> None:
        self._url = url
        self._rate_limit_retries = rate_limit_retries
        self._send_timeout_s = send_timeout_s
        self._headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            # Says what this is. Some hosts refuse the library's default name outright.
            "User-Agent": USER_AGENT,
            **headers,
        }

    def send(self, message: dict[str, Any]) -> None:
        self._post(message, self._send_timeout_s)

    def call(self, message: dict[str, Any], timeout_s: float) -> dict[str, Any]:
        body = self._post(message, timeout_s)
        for candidate in self._json_documents(body):
            if isinstance(candidate, dict) and candidate.get("id") == message["id"]:
                return candidate
        raise McpFailure(f"no answer to {message['method']} in the HTTP response")

    def _post(self, message: dict[str, Any], timeout_s: float) -> str:
        http_request = urllib.request.Request(
            self._url, data=json.dumps(message).encode(), headers=self._headers, method="POST"
        )
        for attempt in range(self._rate_limit_retries + 1):
            try:
                with OPENER.open(http_request, timeout=timeout_s) as response:
                    session_id = response.headers.get("Mcp-Session-Id")
                    if session_id:
                        self._headers["Mcp-Session-Id"] = session_id
                    return read_body(response)
            except urllib.error.HTTPError as error:
                if error.code == HTTP_UNAUTHORIZED:
                    raise SignInRequired(f"HTTP 401 from {self._url}: sign-in needed") from error
                if 300 <= error.code < 400:
                    raise McpFailure(
                        f"HTTP {error.code} from {self._url}: a redirect, which is not followed"
                    ) from error
                header = error.headers.get("Retry-After")
                wait_s = retry_after_seconds(error.code, header)
                if wait_s is None or attempt == self._rate_limit_retries:
                    raise HttpFailure(
                        self._url, error.code, seconds_in(header), error_body(error)
                    ) from error
                time.sleep(wait_s)
            except (urllib.error.URLError, TimeoutError) as error:
                raise McpFailure(f"could not reach {self._url}: {error}") from error
            except (OSError, http.client.HTTPException, UnicodeDecodeError) as error:
                # The server hung up, reset the connection, did not speak HTTP or sent a body
                # that is not UTF-8. The error can quote it: keep only what prints.
                quoted = " ".join(str(error).split())
                reason = "".join(char for char in quoted if char.isprintable())[:160]
                raise McpFailure(f"no usable answer from {self._url}: {reason}") from error
        raise McpFailure(f"no answer from {self._url}")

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


def read_body(response: Any) -> str:
    """The response body. A body the server cut short is returned as far as it came.

    Some servers answer a notification with an empty chunked body and no closing chunk;
    that is an answer with nothing in it, not a failure. A cut-short answer to a call
    still fails, later, because the expected reply is not in it.
    """
    try:
        return response.read().decode()
    except http.client.IncompleteRead as cut_short:
        return cut_short.partial.decode()


def error_body(error: urllib.error.HTTPError) -> str:
    """The start of what came with an HTTP error, or nothing: the error stands without it."""
    try:
        return error.read(ERROR_BODY_BYTES).decode(errors="replace")
    except OSError, http.client.HTTPException:
        return ""


def open_session(config: dict[str, Any]) -> StdioSession | HttpSession:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": os.environ.get("CLAUDE_PROJECT_DIR", str(ROOT))}
    missing: set[str] = set()
    expanded = expand_env(config, env, missing)
    if missing:
        raise MissingSecret(f"environment variable not set: {', '.join(sorted(missing))}")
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
        except KeyError, IndexError, ValueError, TypeError:
            raise McpFailure(f"`{path}` is missing from the result (stopped at `{part}`)") from None
    return current


def seconds_in(header: str | None) -> float | None:
    """The seconds a `Retry-After` header names, or None: no header, a date, or no real wait."""
    try:
        seconds = float(header or "")
    except ValueError:
        return None
    return seconds if 0 <= seconds < float("inf") else None


def retry_after_seconds(status: int, header: str | None) -> float | None:
    """How long to wait before retrying, or None when the request should not be retried."""
    seconds = seconds_in(header)
    if status != 429 or seconds is None or seconds > RATE_LIMIT_MAX_WAIT_S:
        return None
    return seconds + 1


def handshake(
    session: StdioSession | HttpSession,
    *,
    client_name: str = CLIENT_NAME,
    timeout_s: float = STARTUP_TIMEOUT_S,
) -> list[str]:
    """Initialize the session and return the names of the tools the server offers."""
    reply = session.call(request(1, "initialize", initialize_params(client_name)), timeout_s)
    if "result" not in reply:
        raise McpFailure(f"initialize failed: {reply.get('error')}")
    session.send(INITIALIZED)
    reply = session.call(request(2, "tools/list"), timeout_s)
    return [tool["name"] for tool in reply.get("result", {}).get("tools", [])]


def call_tool_result(
    session: StdioSession | HttpSession,
    tool: str,
    arguments: dict[str, Any],
    *,
    timeout_s: float = CALL_TIMEOUT_S,
) -> dict[str, Any]:
    """Call one tool and return its result object. An error answer raises McpFailure."""
    reply = session.call(
        request(3, "tools/call", {"name": tool, "arguments": arguments}), timeout_s
    )
    if "result" not in reply:
        raise McpFailure(f"call failed: {reply.get('error')}")
    result = reply["result"]
    if result.get("isError"):
        raise ToolError(result_text(result))
    return result


def result_text(result: dict[str, Any]) -> str:
    return "".join(part.get("text", "") for part in result.get("content", []))


def call_tool(session: StdioSession | HttpSession, tool: str, arguments: dict[str, Any]) -> str:
    """Call one tool and return its text output. An error answer raises McpFailure."""
    return result_text(call_tool_result(session, tool, arguments))


JSON_START = re.compile(r"[\[{]")


def result_document(result: dict[str, Any]) -> Any:
    """The structured answer of a tool.

    `structuredContent` when given, else its text as JSON, else the first JSON value inside
    its text: some servers put a sentence before the data.
    """
    if isinstance(result.get("structuredContent"), dict | list):
        return result["structuredContent"]
    text = result_text(result)
    try:
        return json.loads(text)
    except ValueError:
        pass
    for start in JSON_START.finditer(text):
        try:
            return json.JSONDecoder().raw_decode(text, start.start())[0]
        except ValueError:
            continue
    raise McpFailure("the answer is not JSON and has no structured content")


# In a follow-up call's arguments: `{runId}` or `{storages.datasets.default.id}`, a dotted path
# into the answer before it.
ANSWER_TOKEN = re.compile(r"\{([A-Za-z0-9_.]+)\}")


def from_answer(template: Any, document: Any) -> Any:
    """Build a follow-up call's arguments from the answer before it.

    `{path}` becomes the value at that path in the answer, keeping its type when the token
    is the whole string. A path the answer does not have is a failure: the job did not say
    where its results are.
    """
    if isinstance(template, dict):
        return {key: from_answer(value, document) for key, value in template.items()}
    if isinstance(template, list):
        return [from_answer(value, document) for value in template]
    if not isinstance(template, str):
        return template
    whole = ANSWER_TOKEN.fullmatch(template)
    if whole:
        return lookup(document, whole[1])
    return ANSWER_TOKEN.sub(lambda match: str(lookup(document, match[1])), template)


# The keys of one step under `then`, which `follow` reads.
STEP_KEYS = frozenset({"tool", "arguments", "require"})


def check_steps(where: str, steps: list[Any]) -> None:
    for step in steps:
        check_keys(f"{where}, then", step, STEP_KEYS)


def follow(
    steps: list[dict[str, Any]],
    result: dict[str, Any],
    call: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """Make the calls a source declares under `then` and return the last answer.

    Each step names a `tool` and its `arguments`, filled from the answer before it. A step
    may `require` values in that answer (`{"status": "SUCCEEDED"}`): reading the results of
    a job that has not finished would give a part of them, so anything else is a failure.
    """
    for step in steps:
        document = result_document(result)
        for path, wanted in step.get("require", {}).items():
            actual = lookup(document, path)
            if actual != wanted:
                raise McpFailure(f"`{path}` is {actual!r} before `{step['tool']}`, not {wanted!r}")
        result = call(step["tool"], from_answer(step["arguments"], document))
    return result
