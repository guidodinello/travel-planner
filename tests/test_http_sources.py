"""How the readers over plain HTTP fail: an error that names the source, never data.

Strikes and fuel name the address they asked, Transitous its own name. All of them run against
sockets on this machine. No test reaches a network.
"""

import http.server
import json
import re
import socket
import threading
import traceback
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import italy_fuel
import italy_strikes
import pytest
import transitous

# How long the reader is given in the timeout case, and how long the server stays silent: a
# reader that ignores its timeout gets a dropped connection, and the test fails, not hangs.
TIMEOUT_S = 0.2
SILENT_S = 5.0

FILE_READERS = pytest.mark.parametrize(
    "reader", [italy_strikes, italy_fuel], ids=["strikes", "fuel"]
)


class Quiet(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


class Dropping(Quiet):
    """Closes the connection without a word."""

    def do_GET(self) -> None:  # noqa: N802
        return


class CutShort(Quiet):
    """Promises more than it sends, then closes."""

    def do_GET(self) -> None:  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Length", "1000")
        self.end_headers()
        self.wfile.write(b"Estrazione del ")


class Redirecting(Quiet):
    def do_GET(self) -> None:  # noqa: N802
        self.send_response(302)
        self.send_header("Location", "http://127.0.0.1:1/elsewhere")
        self.end_headers()


class BadRedirect(Quiet):
    """A redirect whose target cannot be parsed: urllib raises before it can be refused."""

    def do_GET(self) -> None:  # noqa: N802
        self.send_response(302)
        self.send_header("Location", "http://[bad")
        self.end_headers()


TRANSITOUS_SAID = "Unknown fromPlace: it_no_such_stop"


class Refusing(Quiet):
    """HTTP 400 with the JSON body Transitous sends for a request it cannot answer."""

    def do_GET(self) -> None:  # noqa: N802
        body = json.dumps({"error": TRANSITOUS_SAID}).encode()
        self.send_response(400)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@contextmanager
def serving(handler: type[Quiet]) -> Iterator[str]:
    server = http.server.HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/data.csv"
    finally:
        server.shutdown()
        server.server_close()


@dataclass(frozen=True, slots=True)
class Script:
    """One script's own way to read an address, and the name its errors give the source."""

    read: Callable[[str, float], object]
    error: type[Exception]
    named: Callable[[str], str]


@pytest.fixture(params=["strikes", "fuel", "transitous"])
def script(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Script:
    if request.param == "transitous":

        def read(url: str, timeout: float) -> object:
            monkeypatch.setattr(transitous, "REQUEST_TIMEOUT_S", timeout)
            return transitous.http_fetch(url, "agent")

        return Script(read, transitous.SourceError, lambda url: "Transitous")
    module = {"strikes": italy_strikes, "fuel": italy_fuel}[request.param]
    return Script(module.http_get, module.SourceError, lambda url: url)


@pytest.mark.parametrize("handler", [Dropping, CutShort], ids=["dropped", "body cut short"])
def test_a_connection_that_breaks_off_is_an_error_naming_the_source(
    script: Script, handler: type[Quiet]
) -> None:
    with serving(handler) as url:
        said = f"the answer from {script.named(url)} broke off"
        with pytest.raises(script.error, match=re.escape(said)):
            script.read(url, 5.0)


def test_a_body_that_stalls_is_an_error_naming_the_source_and_the_time_given(
    script: Script,
) -> None:
    release = threading.Event()

    class Stalling(Quiet):
        def do_GET(self) -> None:  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Length", "1000")
            self.end_headers()
            self.wfile.write(b"Estrazione del ")
            self.wfile.flush()
            release.wait(SILENT_S)

    with serving(Stalling) as url:
        try:
            said = f"{script.named(url)} did not answer within {TIMEOUT_S} s"
            with pytest.raises(script.error, match=re.escape(said)):
                script.read(url, TIMEOUT_S)
        finally:
            release.set()


def test_a_redirect_is_an_error_naming_the_source(script: Script) -> None:
    with serving(Redirecting) as url:
        said = f"{script.named(url)} answered HTTP 302, a redirect to"
        with pytest.raises(script.error, match=re.escape(said)):
            script.read(url, 5.0)


def test_a_redirect_target_that_cannot_be_parsed_is_an_error_naming_the_source(
    script: Script,
) -> None:
    with serving(BadRedirect) as url:
        said = f"{script.named(url)} could not be asked, or its answer could not be read"
        with pytest.raises(script.error, match=re.escape(said)):
            script.read(url, 5.0)


# Printable, so the guard on the contact lets it through, but no HTTP header can carry it.
UNSENDABLE = "https://example.org/a\u2192b"


def test_a_contact_no_header_can_carry_is_an_error_that_does_not_repeat_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TRANSITOUS_CONTACT", UNSENDABLE)
    with serving(Dropping) as url:
        monkeypatch.setattr(transitous, "API", url)
        with pytest.raises(
            RuntimeError, match="^Transitous: Transitous could not be asked"
        ) as said:
            transitous.find_place("Roma")
    # The whole traceback, as a server log would print it.
    assert "example.org" not in "".join(traceback.format_exception(said.value))


@FILE_READERS
def test_an_http_500_with_a_body_that_looks_like_data_is_an_error(reader: ModuleType) -> None:
    class Failing(Quiet):
        def do_GET(self) -> None:  # noqa: N802
            body = b"Estrazione del 2027-03-09\nidImpianto|descCarburante\n1|Benzina\n"
            self.send_response(500)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with (
        serving(Failing) as url,
        pytest.raises(reader.SourceError, match=re.escape(f"HTTP 500 from {url}")),
    ):
        reader.http_get(url, 5.0)


@FILE_READERS
def test_a_refused_connection_is_an_error(reader: ModuleType) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    # Closed now, so nothing listens there.
    url = f"http://127.0.0.1:{port}/data.csv"

    with pytest.raises(reader.SourceError, match=re.escape(f"{url} could not be reached")):
        reader.http_get(url, 5.0)


@FILE_READERS
def test_a_server_that_never_answers_is_an_error(reader: ModuleType) -> None:
    release = threading.Event()

    class Silent(Quiet):
        def do_GET(self) -> None:  # noqa: N802
            release.wait(SILENT_S)

    with serving(Silent) as url:
        try:
            said = f"{url} did not answer within {TIMEOUT_S} s"
            with pytest.raises(reader.SourceError, match=re.escape(said)):
                reader.http_get(url, TIMEOUT_S)
        finally:
            release.set()


# The tools build a fresh reader and an empty cache, so no kept file can answer for the network.


def test_the_strikes_tool_names_the_calendars_and_the_address_when_the_connection_drops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with serving(Dropping) as url:
        monkeypatch.setattr(italy_strikes, "RAW", url)
        monkeypatch.setattr(italy_strikes, "RUNS", url)
        monkeypatch.setattr(italy_strikes, "READER", italy_strikes.Reader())
        said = f"Strike calendars: the answer from {url}/mit/mit_data.csv broke off"
        with pytest.raises(RuntimeError, match="^" + re.escape(said)):
            italy_strikes.strikes("2027-03-01", "2027-03-31")


def test_the_fuel_tool_names_the_prices_and_the_address_when_the_connection_drops(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with serving(Dropping) as url:
        monkeypatch.setattr(italy_fuel, "BASE", url)
        monkeypatch.setattr(italy_fuel, "CACHE", italy_fuel.DayCache(root=tmp_path))
        said = f"Fuel prices: the answer from {url}/"
        with pytest.raises(RuntimeError, match="^" + re.escape(said) + r".+\.csv broke off"):
            italy_fuel.fuel_prices("Siena")


def test_the_transitous_tool_passes_on_what_the_body_of_an_error_says(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with serving(Refusing) as url:
        monkeypatch.setattr(transitous, "API", url)
        monkeypatch.setenv(transitous.CONTACT_VARIABLE, "https://example.com/contact")
        with pytest.raises(RuntimeError, match="^Transitous: .*" + re.escape(TRANSITOUS_SAID)):
            transitous.find_place("Roma Termini")
