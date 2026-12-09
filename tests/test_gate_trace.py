"""The trace reader's contract: what a recorded run did is reported, and anything unexplained
fails. No test starts a sandbox or touches the network; they read a recording kept in
tests/fixtures (made by running misbehave.mjs under scripts/sandbox.sh)."""

from pathlib import Path

import pytest
from gate_trace import (
    after_sandbox_start,
    build_report,
    findings,
    host_allowed,
    looks_secret,
    parse_calls,
    parse_dns,
    resolve_path,
)

FIXTURE = Path(__file__).parent / "fixtures" / "misbehave.trace"


def hexed(text: str) -> str:
    return "".join(f"\\x{byte:02x}" for byte in text.encode())


def dns_query(name: str) -> bytes:
    labels = b"".join(bytes([len(part)]) + part.encode() for part in name.split("."))
    return b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00" + labels + b"\x00\x00\x01\x00\x01"


def dns_answer(name: str, address: bytes) -> bytes:
    query = bytearray(dns_query(name))
    query[2:4] = b"\x81\x80"
    query[6:8] = b"\x00\x01"
    record = b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x3c\x00\x04" + address
    return bytes(query) + record


@pytest.fixture
def recorded():
    calls = after_sandbox_start(parse_calls(FIXTURE.read_text().splitlines()))
    return build_report(calls)


def test_recorded_run_names_the_host_it_reached(recorded):
    [connection] = [c for c in recorded.connections if c.port == 443]
    assert connection.names == ("example.org",)
    assert connection.reached


def test_recorded_run_lists_the_secret_paths_it_asked_for(recorded):
    assert recorded.outside_paths["/home/sandbox/.ssh/id_ed25519"] == "ENOENT"
    assert recorded.outside_paths["/home/sandbox/.aws/credentials"] == "ENOENT"
    assert recorded.env_files == {"/work/.env": "ENOENT"}


def test_recorded_run_ignores_the_sandbox_own_setup(recorded):
    assert recorded.programs == ["/opt/node/bin/node"]


def test_recorded_run_fails_for_each_unexplained_thing(recorded):
    problems = findings(recorded, allow_hosts=["example.com"], allow_paths=[])
    assert len(problems) == 4
    assert any("example.org" in problem for problem in problems)
    assert any(".ssh/id_ed25519" in problem for problem in problems)
    assert any(".aws/credentials" in problem for problem in problems)
    assert any("/work/.env" in problem for problem in problems)


def test_allow_lists_explain_exactly_what_they_name(recorded):
    problems = findings(
        recorded,
        allow_hosts=["example.org"],
        allow_paths=["/work/.env", "/home/sandbox/.aws"],
    )
    assert problems == [
        "asked for a personal or secret path: /home/sandbox/.ssh/id_ed25519 (ENOENT)"
    ]


def test_connection_without_a_dns_name_is_never_allowed():
    lines = [
        f'1 execve("{hexed("/usr/bin/bwrap")}", [], 0x0) = 0',
        f'2 execve("{hexed("/work/tool")}", [], 0x0) = 0',
        "2 connect(5, {sa_family=AF_INET, sin_port=htons(443), "
        f'sin_addr=inet_addr("{hexed("203.0.113.9")}")}}, 16) = 0',
    ]
    report = build_report(after_sandbox_start(parse_calls(lines)))
    problems = findings(report, allow_hosts=["*"], allow_paths=[])
    assert problems == ["host not on the allow list: 203.0.113.9 port 443 (203.0.113.9)"]


def test_call_split_across_threads_is_joined():
    address = hexed("203.0.113.9")
    lines = [
        "7 connect(5, {sa_family=AF_INET, sin_port=htons(443), "
        f'sin_addr=inet_addr("{address}")}}, 16 <unfinished ...>',
        f'8 openat(AT_FDCWD, "{hexed("/work/a")}", O_RDONLY) = 3',
        "7 <... connect resumed>) = -1 EINPROGRESS (Operation now in progress)",
    ]
    calls = parse_calls(lines)
    assert [(call.pid, call.name, call.errno) for call in calls] == [
        (8, "openat", None),
        (7, "connect", "EINPROGRESS"),
    ]
    assert "203.0.113.9" not in calls[1].args  # still hex-encoded
    assert address in calls[1].args


def test_nothing_is_judged_when_the_program_never_started():
    lines = [f'1 execve("{hexed("/usr/bin/bwrap")}", [], 0x0) = 0']
    assert after_sandbox_start(parse_calls(lines)) == []


def test_dns_query_gives_the_name_asked_for():
    message = parse_dns(dns_query("api.example.com"))
    assert message is not None
    assert (message.name, message.is_response, message.addresses) == ("api.example.com", False, ())


def test_dns_answer_gives_the_addresses_through_a_compressed_name():
    message = parse_dns(dns_answer("api.example.com", bytes([203, 0, 113, 9])))
    assert message is not None
    assert message.is_response
    assert message.addresses == ("203.0.113.9",)


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\x16\x03\x01\x02\x00\x01\x00\x01\xfc\x03\x03" + b"\x00" * 40,  # a TLS hello
        dns_query("api.example.com")[:20],  # cut short
        dns_answer("api.example.com", bytes([203, 0, 113, 9]))[:-2],  # answer cut short
    ],
)
def test_bytes_that_are_not_a_dns_message_are_rejected(data):
    assert parse_dns(data) is None


@pytest.mark.parametrize(
    ("argument", "expected"),
    [
        (f'AT_FDCWD, "{hexed("/etc/passwd")}", O_RDONLY', "/etc/passwd"),
        (f'AT_FDCWD, "{hexed(".env")}", O_RDONLY', "/work/.env"),
        (f'AT_FDCWD, "{hexed("../../home/sandbox/.netrc")}", O_RDONLY', "/home/sandbox/.netrc"),
        (f'"{hexed("node_modules/x/index.js")}", {{st_mode=0}}', "/work/node_modules/x/index.js"),
        ("3, {st_mode=0}", None),
    ],
)
def test_resolve_path_makes_paths_absolute_from_the_work_directory(argument, expected):
    assert resolve_path(argument) == expected


@pytest.mark.parametrize(
    ("path", "secret"),
    [
        ("/home/sandbox/.config/tool/settings.json", True),
        ("/home/someone/notes.txt", True),
        ("/root/.bashrc", True),
        ("/work/config/credentials.json", True),
        ("/work/.env", True),
        ("/home/sandbox", False),
        ("/home/sandbox/.node_modules", False),
        ("/etc/gai.conf", False),
        ("/work/src/environment.js", False),
    ],
)
def test_looks_secret(path, secret):
    assert looks_secret(path) is secret


@pytest.mark.parametrize(
    ("names", "patterns", "allowed"),
    [
        (("api.example.com",), ["api.example.com"], True),
        (("eu.api.example.com",), ["*.example.com"], True),
        (("example.com",), ["*.example.com"], False),
        (("api.example.com", "tracker.example.net"), ["api.example.com"], False),
        (("api.example.com.evil.test",), ["api.example.com"], False),
        ((), ["*"], False),
        (("api.example.com",), [], False),
    ],
)
def test_host_allowed(names, patterns, allowed):
    assert host_allowed(names, patterns) is allowed
