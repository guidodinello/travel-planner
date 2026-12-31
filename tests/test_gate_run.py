"""The gate run's command line: what is refused before the server is ever started.

Nothing here starts the sandbox or a server: `converse` is replaced.
"""

import sys
from pathlib import Path

import gate_run
import pytest


class GateRun:
    """gate_run.main() over a made-up staged directory, recording what it would have started."""

    def __init__(self, staged: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.staged = staged
        self.recordings = staged.with_name("staged.gate")
        self.started: list[tuple[list[str], str | None, dict]] = []
        self._monkeypatch = monkeypatch
        monkeypatch.setattr(gate_run, "converse", self._converse)

    def _converse(self, command: list[str], tool: str | None, arguments: dict) -> str:
        self.started.append((command, tool, arguments))
        return "0 tools"

    def run(self, *flags: str) -> int:
        argv = ["gate_run.py", "--dir", str(self.staged), *flags, "--", "node", "server.js"]
        self._monkeypatch.setattr(sys, "argv", argv)
        return gate_run.main()


@pytest.fixture
def gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GateRun:
    staged = tmp_path / "staged"
    staged.mkdir()
    return GateRun(staged, monkeypatch)


def test_good_arguments_reach_both_runs(gate: GateRun) -> None:
    gate.run("--env", "MODE=a=b", "--env", "EMPTY=", "--tool", "search", "--args", '{"q": "x"}')

    (first, no_tool, _), (_, tool, arguments) = gate.started
    assert first[first.index("--env") : first.index("--trace")] == [
        "--env",
        "MODE=a=b",
        "--env",
        "EMPTY=",
    ]
    assert first[-3:] == ["--", "node", "server.js"]
    assert (no_tool, tool, arguments) == (None, "search", {"q": "x"})
    assert gate.recordings.is_dir()


@pytest.mark.parametrize(
    ("flags", "said"),
    [
        (("--args", "{q: 1}"), "--args is not JSON"),
        (("--args", '["x"]'), "--args must be a JSON object"),
        (("--args", "null"), "--args must be a JSON object"),
        (("--env", "OK=1", "--env", "made-up-secret"), "--env number 2 is not KEY=VALUE"),
        (("--env", "=made-up-secret"), "--env number 1 is not KEY=VALUE"),
    ],
)
def test_a_bad_argument_is_refused_before_anything_is_created_or_started(
    gate: GateRun, capsys: pytest.CaptureFixture[str], flags: tuple[str, ...], said: str
) -> None:
    with pytest.raises(SystemExit) as stopped:
        gate.run(*flags)

    output = capsys.readouterr()
    assert stopped.value.code == 2
    assert said in output.err
    assert "made-up-secret" not in output.out + output.err
    assert gate.started == []
    assert not gate.recordings.exists()


@pytest.mark.parametrize(
    "make", [lambda path: None, lambda path: path.write_text("x")], ids=["missing", "a file"]
)
def test_a_dir_that_is_no_directory_is_refused_before_anything_is_created_or_started(
    gate: GateRun, capsys: pytest.CaptureFixture[str], make
) -> None:
    gate.staged.rmdir()
    make(gate.staged)

    with pytest.raises(SystemExit) as stopped:
        gate.run()

    assert stopped.value.code == 2
    assert "--dir is not a directory" in capsys.readouterr().err
    assert gate.started == []
    assert not gate.recordings.exists()
