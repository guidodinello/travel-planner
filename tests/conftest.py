"""No test may contact anything but this machine.

An audit hook refuses a connection, a datagram or a name lookup that goes elsewhere, and the
test that tried it fails, naming what it reached for: the scripts catch network errors, so
refusing alone would let such a test pass.

The hook does not reach into another program, so a test may start only the ones in PROGRAMS
and this Python. Firefox is kept in by a proxy setting, in webdriver.py.

Not covered:
- what a started program does, and a `multiprocessing` child under `spawn` or `forkserver`
  (the defaults on macOS and Linux), which starts without the hook;
- failing a test whose forked child reaches out, or a test marked `xfail`, which takes the
  failure as the expected one. The call is refused in both;
- the name lookup Python makes inside `socket.connect` when it is handed a host name. The
  connection is still refused.
"""

import ipaddress
import os
import socket
import sys
from collections.abc import Generator

import pytest

PROGRAMS = ("git", "geckodriver")
LOCAL_NAMES = frozenset({"localhost", socket.gethostname()})

# A proxy on this machine would carry a request out, the hook seeing only the proxy. `*` also
# keeps urllib from asking the system for one.
for name in [name for name in os.environ if name.lower().endswith("_proxy")]:
    del os.environ[name]
os.environ["no_proxy"] = "*"

_reached: list[str] = []  # what was refused since the last test phase was looked at


class ReachedOutside(OSError):
    """Raised where the call is made, so nothing is sent."""


def _outside_host(host: str | bytes | None) -> str | None:
    """The host if it is another machine. No host at all means this one."""
    if isinstance(host, bytes):
        host = host.decode(errors="replace")
    if not host or host in LOCAL_NAMES:
        return None
    try:
        return None if ipaddress.ip_address(host).is_loopback else host
    except ValueError:
        return host


def _outside(event: str, args: tuple) -> str | None:
    """What an audit event would reach that a test may not, or None."""
    match event:
        case "socket.connect" | "socket.sendto" | "socket.sendmsg":
            used, address = args
            if used.family == socket.AF_UNIX or address is None:  # None: already connected
                return None
            return _outside_host(address[0])
        case "socket.getaddrinfo" | "socket.gethostbyname" | "socket.gethostbyaddr":
            return _outside_host(args[0])
        case "socket.getnameinfo":
            return _outside_host(args[0][0])
        case "subprocess.Popen" | "os.posix_spawn" | "os.exec":
            program = os.fsdecode(args[0])
            if program == sys.executable or os.path.basename(program) in PROGRAMS:
                return None
            return f"the program {program}"
        case "os.system":
            return "os.system"
    return None


def _refuse(event: str, args: tuple) -> None:
    target = _outside(event, args)
    if target is not None:
        _reached.append(target)
        raise ReachedOutside(f"a test reached outside this machine: {target}")


sys.addaudithook(_refuse)


def _taken() -> str:
    targets = ", ".join(dict.fromkeys(_reached))
    _reached.clear()
    return targets


@pytest.hookimpl(wrapper=True)
def _fail_if_reached(item: pytest.Item) -> Generator[None, object, object]:
    try:
        return (yield)
    finally:
        if _reached:
            pytest.fail(f"reached outside this machine: {_taken()}", pytrace=False)


pytest_runtest_setup = pytest_runtest_call = pytest_runtest_teardown = _fail_if_reached


def pytest_sessionfinish(session: pytest.Session) -> None:
    """What no test phase saw: while collecting with no test to run, or from a late thread."""
    if _reached:
        print(f"\nreached outside this machine: {_taken()}", file=sys.stderr)
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
