"""Whether the browser tests skip or fail when a program they need is missing.

Kept apart from them: their module is the one that skips.
"""

import pytest
import webdriver

PROGRAMS = ("firefox", "geckodriver")


def installed(monkeypatch, *programs: str) -> None:
    monkeypatch.setattr(
        webdriver.shutil, "which", lambda name: f"/bin/{name}" if name in programs else None
    )


@pytest.mark.parametrize("missing", PROGRAMS)
def test_on_a_laptop_a_missing_program_is_a_reason_to_skip(monkeypatch, missing):
    monkeypatch.delenv("CI", raising=False)
    installed(monkeypatch, *(p for p in PROGRAMS if p != missing))

    assert webdriver.skip_reason() == f"{missing} is not installed"


@pytest.mark.parametrize("missing", PROGRAMS)
def test_in_ci_a_missing_program_fails_and_is_named(monkeypatch, missing):
    monkeypatch.setenv("CI", "true")
    installed(monkeypatch, *(p for p in PROGRAMS if p != missing))

    with pytest.raises(RuntimeError, match=f"{missing} is not installed"):
        webdriver.skip_reason()


@pytest.mark.parametrize("ci", ["true", ""])
def test_with_both_programs_nothing_is_skipped(monkeypatch, ci):
    monkeypatch.setenv("CI", ci)
    installed(monkeypatch, *PROGRAMS)

    assert webdriver.skip_reason() is None


def test_the_browser_is_told_to_send_what_is_not_this_machine_nowhere(monkeypatch, tmp_path):
    asked: list[dict | None] = []

    def answered(self, method: str, path: str, body: dict | None = None) -> dict:
        asked.append(body)
        return {"ready": True, "sessionId": "made-up"}

    monkeypatch.setattr(webdriver.subprocess, "Popen", lambda *args, **kwargs: None)
    monkeypatch.setattr(webdriver.Firefox, "_call", answered)

    webdriver.Firefox(tmp_path / "geckodriver.log")

    assert asked[-1]["capabilities"]["alwaysMatch"]["proxy"] == {
        "proxyType": "manual",
        "httpProxy": "127.0.0.1:9",
        "sslProxy": "127.0.0.1:9",
        "noProxy": ["localhost", "127.0.0.1"],
    }


def test_firefox_takes_the_proxy_so_a_page_elsewhere_does_not_load(tmp_path):
    reason = webdriver.skip_reason()
    if reason:
        pytest.skip(reason)
    firefox = webdriver.Firefox(tmp_path / "geckodriver.log")
    try:
        with pytest.raises(webdriver.WebDriverError, match="proxyConnectFailure"):
            firefox.open("http://elsewhere.invalid/")
    finally:
        firefox.close()
