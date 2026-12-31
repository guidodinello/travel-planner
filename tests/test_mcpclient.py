"""Tests for the MCP client: a local server it starts, and one over HTTP that hangs up,
redirects or asks it to wait.

Every server here is a made-up one on this machine. Nothing reaches the network.
"""

import json
import socket
import socketserver
import struct
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import mcpclient
import pytest
from mcpclient import HttpSession, McpFailure, call_tool, handshake, open_session, request

import smoke

Answer = Callable[[socket.socket, bytes], None]

LOCAL_SERVER = Path(__file__).parent / "fixtures" / "mcp_server.py"


def read_request(connection: socket.socket) -> bytes:
    """One whole request, headers and body, so that closing afterwards is a clean hang-up."""
    received = b""
    while b"\r\n\r\n" not in received:
        received += connection.recv(65536)
    head, body = received.split(b"\r\n\r\n", 1)
    length = 0
    for line in head.lower().split(b"\r\n"):
        if line.startswith(b"content-length:"):
            length = int(line.split(b":")[1])
    while len(body) < length:
        body += connection.recv(65536)
    return head + b"\r\n\r\n" + body


class Local(socketserver.ThreadingTCPServer):
    """A server on 127.0.0.1 that reads each request and then does what `answer` says."""

    daemon_threads = True

    def __init__(self, answer: Answer) -> None:
        super().__init__(("127.0.0.1", 0), socketserver.BaseRequestHandler)
        self.answer = answer
        self.received: list[bytes] = []
        self.url = f"http://127.0.0.1:{self.server_address[1]}/mcp"

    def finish_request(self, connection, client_address) -> None:
        received = read_request(connection)
        self.received.append(received)
        self.answer(connection, received)

    def shutdown_request(self, connection) -> None:
        self.close_request(connection)  # no half-close first, so that a reset stays a reset


def hang_up(connection: socket.socket, received: bytes) -> None:
    return None


def sends(reply: str | bytes) -> Answer:
    data = reply.encode() if isinstance(reply, str) else reply
    return lambda connection, received: connection.sendall(data)


def reset_mid_answer(connection: socket.socket, received: bytes) -> None:
    connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n{")
    time.sleep(0.05)
    connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))


def mcp_server(connection: socket.socket, received: bytes) -> None:
    """A server with one tool, `ping`."""
    message = json.loads(received.split(b"\r\n\r\n", 1)[1])
    results = {
        "tools/list": {"tools": [{"name": "ping"}]},
        "tools/call": {"content": [{"type": "text", "text": "pong"}]},
    }
    result = results.get(message["method"], {})
    body = json.dumps({"jsonrpc": "2.0", "id": message.get("id"), "result": result})
    head = f"HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n"
    connection.sendall((head + body).encode())


@pytest.fixture
def serve() -> Iterator[Callable[..., Local]]:
    servers: list[Local] = []

    def start(answer: Answer = hang_up) -> Local:
        server = Local(answer)
        servers.append(server)
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        return server

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize(
    "answer",
    [
        hang_up,
        reset_mid_answer,
        sends("not a status line\r\n\r\n"),
        sends(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n{\xc3"),
        sends(b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\n\r\n\xff"),
    ],
    ids=[
        "hang-up",
        "reset mid-answer",
        "garbled status line",
        "cut inside a character",
        "body not UTF-8",
    ],
)
def test_a_connection_that_breaks_is_a_failure_of_that_server(serve, answer):
    session = HttpSession(serve(answer).url, {})

    with pytest.raises(McpFailure, match="no usable answer from http://127.0.0.1") as caught:
        session.call(request(1, "initialize"), 5)

    assert "\n" not in str(caught.value)


def test_the_failure_shows_the_server_s_text_without_its_control_characters(serve):
    session = HttpSession(serve(sends("\x1b[31mnot\ta status\x07 line\r\n\r\n")).url, {})

    with pytest.raises(McpFailure) as caught:
        session.call(request(1, "initialize"), 5)

    assert str(caught.value).isprintable()
    assert str(caught.value).endswith(": [31mnot a status line")


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_a_redirect_is_a_failure_and_nothing_reaches_the_address_it_names(serve, status):
    other = serve()
    moved = f"HTTP/1.1 {status} Moved\r\nLocation: {other.url}\r\nContent-Length: 0\r\n\r\n"
    session = HttpSession(serve(sends(moved)).url, {"Authorization": "Bearer made-up"})

    with pytest.raises(McpFailure, match=f"HTTP {status} from .*: a redirect, which is not"):
        session.call(request(1, "initialize"), 5)

    assert other.received == []


def test_a_redirect_to_an_address_that_cannot_be_read_is_the_same_failure(serve):
    moved = "HTTP/1.1 302 Moved\r\nLocation: http://[bad\r\nContent-Length: 0\r\n\r\n"
    session = HttpSession(serve(sends(moved)).url, {})

    with pytest.raises(McpFailure, match="HTTP 302 from .*: a redirect, which is not"):
        session.call(request(1, "initialize"), 5)


def test_the_smoke_check_goes_on_after_a_server_that_hangs_up(
    serve, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    servers = {"a-hangs-up": serve(), "b-answers": serve(mcp_server)}
    config = tmp_path / ".mcp.json"
    config.write_text(
        json.dumps({"mcpServers": {name: {"url": s.url} for name, s in servers.items()}})
    )
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps({name: {"tool": "ping"} for name in servers}))
    monkeypatch.setattr(smoke, "MCP_CONFIG", config)
    monkeypatch.setattr(smoke, "CASES_FILE", cases)
    monkeypatch.setattr(sys, "argv", ["smoke.py"])

    status = smoke.main()

    rows = {line.split()[0]: line.split()[1] for line in capsys.readouterr().out.splitlines()[3:5]}
    assert rows == {"a-hangs-up": "FAIL", "b-answers": "PASS"}
    assert status == 1


def local_server(*arguments: str, env: dict[str, str] | None = None) -> dict:
    """The made-up server as .mcp.json would configure it."""
    return {"command": sys.executable, "args": [str(LOCAL_SERVER), *arguments], "env": env or {}}


def environment_of(config: dict) -> list[str]:
    session = open_session(config)
    try:
        assert handshake(session) == ["environment"]
        return json.loads(call_tool(session, "environment", {}))
    finally:
        session.close()


def test_a_local_server_is_started_and_answers_a_call_without_another_s_secret(monkeypatch):
    monkeypatch.setenv("OWN_SECRET", "made-up")
    monkeypatch.setenv("OTHER_SERVERS_SECRET", "made-up")

    names = environment_of(local_server(env={"OWN_KEY": "${OWN_SECRET}"}))

    assert "OWN_KEY" in names
    assert "OWN_SECRET" not in names
    assert "OTHER_SERVERS_SECRET" not in names


def test_a_server_that_exits_is_reported_with_its_own_error_text():
    session = open_session(local_server("--exits"))

    try:
        with pytest.raises(McpFailure, match="server exited with status 3: made-up server: no key"):
            handshake(session)
    finally:
        session.close()


class Clock:
    """Stands in for `time` inside mcpclient: each wait is recorded and none happens."""

    monotonic = staticmethod(time.monotonic)

    def __init__(self) -> None:
        self.waits: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    made = Clock()
    monkeypatch.setattr(mcpclient, "time", made)
    return made


def too_many(*headers: str) -> Answer:
    lines = ["HTTP/1.1 429 Too Many Requests", *headers, "Content-Length: 0", "Connection: close"]
    return sends("\r\n".join(lines) + "\r\n\r\n")


def in_turn(*answers: Answer) -> Answer:
    remaining = iter(answers)
    return lambda connection, received: next(remaining)(connection, received)


def test_a_server_that_says_how_long_to_wait_is_asked_again_after_that(serve, clock):
    server = serve(in_turn(too_many("Retry-After: 5"), mcp_server))

    reply = HttpSession(server.url, {}).call(request(1, "tools/list"), 5)

    assert reply["result"] == {"tools": [{"name": "ping"}]}
    assert clock.waits == [6.0]  # a second more than it said
    assert len(server.received) == 2


def test_a_server_that_keeps_refusing_is_given_up_on_after_two_waits(serve, clock):
    server = serve(too_many("Retry-After: 5"))

    with pytest.raises(McpFailure, match="HTTP 429 from "):
        HttpSession(server.url, {}).call(request(1, "tools/list"), 5)

    assert clock.waits == [6.0, 6.0]
    assert len(server.received) == 3


def test_a_server_that_gives_no_waiting_time_is_not_asked_again(serve, clock):
    server = serve(too_many())

    with pytest.raises(McpFailure, match="HTTP 429 from "):
        HttpSession(server.url, {}).call(request(1, "tools/list"), 5)

    assert clock.waits == []
    assert len(server.received) == 1
