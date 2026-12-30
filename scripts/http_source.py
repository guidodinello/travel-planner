"""One GET over HTTP for the readers in this folder: every way it can fail is a SourceError.

It knows nothing about any source: the caller gives the name the error starts from, the headers
and the time limit. A redirect is refused, not followed, and nothing is retried.
"""

import http.client
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass

# How much of a redirect's target an error repeats.
MAX_ECHO = 200


class SourceError(Exception):
    """A source failed or could not be asked: never to be read as "there is nothing"."""


@dataclass(frozen=True, slots=True)
class Reply:
    status: int
    body: bytes
    retry_after: str | None = None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect comes back as the 3xx it is: no request ever goes to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(_NoRedirect())


def fetch(url: str, *, who: str, headers: Mapping[str, str], timeout: float) -> Reply:
    """The server's answer, an HTTP error included, with its body and Retry-After. A redirect,
    a connection that fails at any point, or a header or answer that urllib cannot handle is a
    SourceError that names `who`."""
    request = urllib.request.Request(url, headers=dict(headers))
    timed_out = f"{who} did not answer within {timeout:g} s"
    try:
        with OPENER.open(request, timeout=timeout) as response:
            return Reply(response.status, response.read())
    except urllib.error.HTTPError as error:
        if 300 <= error.code < 400:
            location = repr(error.headers.get("Location"))
            if len(location) > MAX_ECHO:
                location = location[:MAX_ECHO] + "..."
            raise SourceError(
                f"{who} answered HTTP {error.code}, a redirect to {location}; redirects "
                "are not followed"
            ) from error
        try:
            body = error.read() or b""
        except (OSError, http.client.HTTPException) as broken:
            raise SourceError(
                f"{who} answered HTTP {error.code}, and its answer broke off or stalled "
                f"while it was read: {broken!r}"
            ) from broken
        return Reply(error.code, body, error.headers.get("Retry-After"))
    except TimeoutError as error:
        raise SourceError(timed_out) from error
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise SourceError(timed_out) from error
        raise SourceError(f"{who} could not be reached: {error.reason}") from error
    except (OSError, http.client.HTTPException) as error:
        raise SourceError(f"the answer from {who} broke off: {error!r}") from error
    except ValueError as error:
        # A redirect target urllib cannot parse, or a header it cannot send. The error can hold
        # that whole header, the contact in it included, so neither its text nor it is kept.
        raise SourceError(
            f"{who} could not be asked, or its answer could not be read ({type(error).__name__})"
        ) from None


def http_get(url: str, timeout: float, *, agent: str) -> bytes:
    """The body of a 200 answer. Anything else is a SourceError that names the address."""
    reply = fetch(url, who=url, headers={"User-Agent": agent}, timeout=timeout)
    if reply.status != 200:
        raise SourceError(f"HTTP {reply.status} from {url}")
    return reply.body
