"""The guard in conftest.py: a test that reaches for another machine fails, even when the code
under test swallows the error.

Each case is an inner pytest run over a copy of the guard. The addresses are reserved ones
(192.0.2.1, `.invalid`), and the guard refuses the call before anything is sent.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

GUARD = Path(__file__).parent / "conftest.py"

PRELUDE = """\
import os, socket, subprocess, sys, threading
import pytest

def quietly(call):
    try:
        call()
    except OSError:
        pass  # what the scripts do with a network error

def udp():
    return socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
"""


def inner_run(tmp_path: Path, body: str) -> subprocess.CompletedProcess[str]:
    shutil.copy(GUARD, tmp_path / "conftest.py")
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    (tmp_path / "test_inner.py").write_text(PRELUDE + body)
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "."]
    return subprocess.run(
        command, cwd=tmp_path, capture_output=True, text=True, timeout=60, check=False
    )


FAILED, ERROR = "1 failed", "1 error"  # as pytest's last line says it


def one_test(line: str) -> str:
    return f"def test_it():\n    {line}\n"


@pytest.mark.parametrize(
    ("body", "named", "outcome"),
    [
        (
            one_test("quietly(lambda: socket.create_connection(('192.0.2.1', 80), 1))"),
            "192.0.2.1",
            FAILED,
        ),
        (
            one_test("quietly(lambda: socket.socket().connect(('192.0.2.1', 80)))"),
            "192.0.2.1",
            FAILED,
        ),
        (one_test("quietly(lambda: udp().sendto(b'x', ('192.0.2.1', 9)))"), "192.0.2.1", FAILED),
        (
            one_test("quietly(lambda: socket.getaddrinfo('nowhere.invalid', 80))"),
            "nowhere.invalid",
            FAILED,
        ),
        (
            one_test("quietly(lambda: socket.gethostbyname('nowhere.invalid'))"),
            "nowhere.invalid",
            FAILED,
        ),
        (one_test("quietly(lambda: socket.gethostbyaddr('192.0.2.1'))"), "192.0.2.1", FAILED),
        (
            one_test("quietly(lambda: socket.getnameinfo(('192.0.2.1', 80), 0))"),
            "192.0.2.1",
            FAILED,
        ),
        (
            one_test("quietly(lambda: subprocess.run(['made-up-program']))"),
            "made-up-program",
            FAILED,
        ),
        (one_test("quietly(lambda: subprocess.run('true', shell=True))"), "/bin/sh", FAILED),
        (one_test("quietly(lambda: os.system('true'))"), "os.system", FAILED),
        (
            one_test("quietly(lambda: os.execv('/made-up-program', ['x']))"),
            "made-up-program",
            FAILED,
        ),
        (
            (
                "def test_it():\n"
                "    reach = lambda: quietly(lambda: socket.gethostbyname('thread.invalid'))\n"
                "    thread = threading.Thread(target=reach)\n"
                "    thread.start()\n"
                "    thread.join()\n"
            ),
            "thread.invalid",
            FAILED,
        ),
        (
            (
                "@pytest.fixture(scope='module')\n"
                "def late():\n"
                "    yield\n"
                "    quietly(lambda: socket.gethostbyname('teardown.invalid'))\n\n"
                "def test_it(late):\n"
                "    pass\n"
            ),
            "teardown.invalid",
            ERROR,
        ),
        (
            (
                "@pytest.fixture\n"
                "def early():\n"
                "    quietly(lambda: socket.gethostbyname('setup.invalid'))\n\n"
                "def test_it(early):\n"
                "    pass\n"
            ),
            "setup.invalid",
            ERROR,
        ),
        # No test to blame: the whole run fails.
        (
            "quietly(lambda: socket.gethostbyname('import.invalid'))\n",
            "import.invalid",
            "no tests ran",
        ),
    ],
    ids=[
        "http-style connection",
        "socket connect",
        "udp send",
        "name lookup",
        "old name lookup",
        "reverse lookup",
        "name of an address",
        "another program",
        "a shell",
        "os.system",
        "exec",
        "from a thread",
        "in a shared fixture's teardown",
        "in a fixture's setup",
        "while collecting",
    ],
)
def test_a_test_that_reaches_outside_fails_and_names_what_it_reached_for(
    tmp_path: Path, body: str, named: str, outcome: str
) -> None:
    run = inner_run(tmp_path, body)

    assert run.returncode == 1, run.stdout
    assert outcome in run.stdout.splitlines()[-1], run.stdout  # the test itself, not only the run
    said = run.stdout + run.stderr
    assert "reached outside this machine" in said
    assert named in said


def test_a_test_may_talk_to_this_machine_and_start_what_the_suite_needs(tmp_path: Path) -> None:
    body = """
def test_loopback():
    with socket.create_server(("127.0.0.1", 0)) as server:
        socket.create_connection(("localhost", server.getsockname()[1]), 1).close()
    socket.getaddrinfo(None, 80)
    socket.getfqdn()
    udp().sendto(b"x", ("127.0.0.1", 9))

def test_unix_socket(tmp_path_factory):
    with socket.socket(socket.AF_UNIX) as server:
        os.chdir(tmp_path_factory.mktemp("s"))  # a socket path has a short length limit
        server.bind("s")
        server.listen()
        socket.socket(socket.AF_UNIX).connect("s")

def test_programs():
    subprocess.run(["git", "--version"], check=True, capture_output=True)
    subprocess.run([sys.executable, "-c", "pass"], check=True)
"""

    run = inner_run(tmp_path, body)

    assert run.returncode == 0, run.stdout
    assert "3 passed" in run.stdout


def test_a_proxy_of_this_machine_cannot_carry_a_request_out(tmp_path: Path) -> None:
    body = """
def test_it():
    proxies = {name: os.environ[name] for name in os.environ if name.lower().endswith("_proxy")}
    assert proxies == {"no_proxy": "*"}
"""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
        patch.setenv("all_proxy", "http://127.0.0.1:9")
        run = inner_run(tmp_path, body)

    assert run.returncode == 0, run.stdout
