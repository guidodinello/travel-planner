"""How the two file readers over plain HTTP fail: an error that names the address, never data.

Both run the same cases, against sockets on this machine. No test reaches a network.
"""

import http.server
import re
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from types import ModuleType

import italy_fuel
import italy_strikes
import pytest

# How long the reader is given in the timeout case, and how long the server stays silent: a
# reader that ignores its timeout gets a dropped connection, and the test fails, not hangs.
TIMEOUT_S = 0.2
SILENT_S = 5.0

pytestmark = pytest.mark.parametrize("reader", [italy_strikes, italy_fuel], ids=["strikes", "fuel"])


class Quiet(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


@contextmanager
def serving(handler: type[Quiet]) -> Iterator[str]:
    server = http.server.HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/data.csv"
    finally:
        server.shutdown()
        server.server_close()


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


def test_a_refused_connection_is_an_error(reader: ModuleType) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    # Closed now, so nothing listens there.
    url = f"http://127.0.0.1:{port}/data.csv"

    with pytest.raises(reader.SourceError, match=re.escape(f"no answer from {url}")):
        reader.http_get(url, 5.0)


def test_a_server_that_never_answers_is_an_error(reader: ModuleType) -> None:
    release = threading.Event()

    class Silent(Quiet):
        def do_GET(self) -> None:  # noqa: N802
            release.wait(SILENT_S)

    with serving(Silent) as url:
        try:
            with pytest.raises(reader.SourceError, match=re.escape(f"no answer from {url}")):
                reader.http_get(url, TIMEOUT_S)
        finally:
            release.set()
