"""A small W3C WebDriver client for headless Firefox through geckodriver, on the standard library.

Only what the trip site's browser tests use. No dependency: when Firefox or geckodriver is not
installed, `skip_reason()` says so and the tests skip, except in CI, where that is a failure.
"""

import base64
import json
import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

ELEMENT = "element-6066-11e4-a52e-4f735466cecf"  # the W3C key of an element reference
START_TIMEOUT = 30.0
OLD_PAGE = "__webdriverLeftThisPage"  # set on a page before `open` leaves it
# Firefox is another program, which the guard in conftest.py does not reach into: what it asks
# of another machine goes to a port nothing listens on. Such a request is blocked and does not
# fail the test, because Firefox also makes requests of its own.
NOWHERE = "127.0.0.1:9"
PROXY = {
    "proxyType": "manual",
    "httpProxy": NOWHERE,
    "sslProxy": NOWHERE,
    "noProxy": ["localhost", "127.0.0.1"],
}


def skip_reason() -> str | None:
    """Why to skip the browser tests here, or None to run them.

    With `CI` set they are never skipped: a missing program raises, so a runner that loses one
    cannot stay green without the only tests that open the page in a browser.
    """
    for program in ("firefox", "geckodriver"):
        if shutil.which(program) is None:
            missing = f"{program} is not installed"
            if os.environ.get("CI"):
                raise RuntimeError(f"{missing}: in CI the browser tests must run, not skip")
            return missing
    return None


def free_port() -> int:
    """A port nothing listens on now: the OS picks it."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class WebDriverError(Exception):
    """geckodriver answered with an error."""


class Firefox:
    """One headless Firefox session."""

    def __init__(self, log: Path) -> None:
        self.port = free_port()
        self._log = log.open("w", encoding="utf-8")
        self._driver = subprocess.Popen(
            [shutil.which("geckodriver") or "geckodriver", "--port", str(self.port)],
            stdout=self._log,
            stderr=subprocess.STDOUT,
        )
        self.base = f"http://127.0.0.1:{self.port}"
        deadline = time.monotonic() + START_TIMEOUT
        while True:
            try:
                if self._call("GET", "/status").get("ready"):
                    break
            except OSError, WebDriverError:
                pass
            if time.monotonic() > deadline:
                self.close()
                raise WebDriverError("geckodriver did not start")
            time.sleep(0.1)
        capabilities = {
            "browserName": "firefox",
            "pageLoadStrategy": "eager",
            "proxy": PROXY,
            "moz:firefoxOptions": {"args": ["-headless"]},
        }
        session = self._call("POST", "/session", {"capabilities": {"alwaysMatch": capabilities}})
        self.session = f"/session/{session['sessionId']}"

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(
            self.base + path, data=data, method=method, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                answer = json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            answer = json.loads(error.read() or b"{}")
            value = answer.get("value", {})
            raise WebDriverError(f"{value.get('error')}: {value.get('message')}") from None
        return answer.get("value") if isinstance(answer.get("value"), dict | list) else answer

    def _value(self, method: str, path: str, body: dict | None = None) -> object:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(
            self.base + self.session + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.loads(response.read() or b"{}").get("value")
        except urllib.error.HTTPError as error:
            value = json.loads(error.read() or b"{}").get("value", {})
            raise WebDriverError(f"{value.get('error')}: {value.get('message')}") from None

    def size(self, width: int, height: int) -> None:
        self._value("POST", "/window/rect", {"width": width, "height": height})

    def open(self, url: str) -> None:
        """Load `url` in the top-level page and return once its document has been parsed.

        Navigate alone is not enough: geckodriver does not wait when the old and the new
        address hold the same fragment (`a?x=1#` to `a?x=2#`: Marionette's isLoadEventExpected
        compares the hashes only), so it returns while the old page is still there. A script
        sent then runs in the old page, or gets `null` when that page is torn down under it
        (Marionette does not retry executeScript). So the old document is marked first, and
        this waits for a document without the mark, at `url`, parsed: a page in between (an
        about:blank swapped in during the load) has no mark either.
        """
        self._value("POST", "/frame", {"id": None})  # the top-level page, out of any iframe
        self.js(f"window.{OLD_PAGE}=true")
        self._value("POST", "/url", {"url": url})
        answers: list[object] = []

        def loaded() -> bool:
            # `null` here means the old page was being torn down: the answer is lost, wait on.
            answers.append(
                self.js(
                    f"return [!window.{OLD_PAGE}, location.href===new URL(arguments[0]).href,"
                    "document.readyState]",
                    url,
                )
            )
            return answers[-1] in ([True, True, "interactive"], [True, True, "complete"])

        self.until(
            loaded,
            message=lambda: (
                f"{url} did not load; the driver last answered "
                f"{answers[-1] if answers else 'nothing'!r}"
            ),
        )

    def enter_frame(self, css: str) -> None:
        """Run what follows inside this iframe, until the next `open`."""
        self._value("POST", "/frame", {"id": {ELEMENT: self.find(css)}})

    def js(self, script: str, *args: object) -> object:
        return self._value("POST", "/execute/sync", {"script": script, "args": list(args)})

    def find(self, css: str) -> str:
        found = self._value("POST", "/element", {"using": "css selector", "value": css})
        if not isinstance(found, dict):
            raise WebDriverError(f"no element for {css}")
        return found[ELEMENT]

    def click(self, css: str) -> None:
        self._value("POST", f"/element/{self.find(css)}/click", {})

    def type(self, css: str, text: str) -> None:
        self._value("POST", f"/element/{self.find(css)}/value", {"text": text})

    def screenshot(self, path: Path) -> None:
        path.write_bytes(base64.b64decode(str(self._value("GET", "/screenshot"))))

    def full_screenshot(self, path: Path) -> None:
        """The whole page, not only what is in the window (a geckodriver extension)."""
        path.write_bytes(base64.b64decode(str(self._value("GET", "/moz/screenshot/full"))))

    def until(
        self,
        check: Callable[[], object],
        timeout: float = 5.0,
        message: Callable[[], str] | None = None,
    ) -> object:
        """Poll `check` until it gives something true; fail after `timeout` seconds."""
        deadline = time.monotonic() + timeout
        while True:
            found = check()
            if found:
                return found
            if time.monotonic() > deadline:
                raise AssertionError(
                    message() if message else "the page did not reach the expected state in time"
                )
            time.sleep(0.05)

    def close(self) -> None:
        try:
            if hasattr(self, "session"):
                self._value("DELETE", "")
        except OSError, WebDriverError:
            pass
        self._driver.terminate()
        try:
            self._driver.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self._driver.kill()
        self._log.close()
