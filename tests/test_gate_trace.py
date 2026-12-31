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
    render,
    resolve_path,
)

FIXTURE = Path(__file__).parent / "fixtures" / "misbehave.trace"


def hexed(text: str | bytes) -> str:
    data = text.encode() if isinstance(text, str) else text
    return "".join(f"\\x{byte:02x}" for byte in data)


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
        (
            "2 connect(5, {sa_family=AF_INET, sin_port=htons(443), "
            f'sin_addr=inet_addr("{hexed("203.0.113.9")}")}}, 16) = 0'
        ),
    ]
    report = build_report(after_sandbox_start(parse_calls(lines)))
    problems = findings(report, allow_hosts=["*"], allow_paths=[])
    assert problems == ["host not on the allow list: 203.0.113.9 port 443 (203.0.113.9)"]


def test_call_split_across_threads_is_joined():
    address = hexed("203.0.113.9")
    lines = [
        (
            "7 connect(5, {sa_family=AF_INET, sin_port=htons(443), "
            f'sin_addr=inet_addr("{address}")}}, 16 <unfinished ...>'
        ),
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


# Recordings made up for the cases below, in strace's own layout. All names and addresses are
# from the ranges reserved for examples.

START = [
    f'1 execve("{hexed("/usr/bin/bwrap")}", [], 0x0) = 0',
    f'2 execve("{hexed("/work/tool")}", [], 0x0) = 0',
]
RESOLVER = ("127.0.0.1", 53)
HOST = "203.0.113.9"
ELSEWHERE = "203.0.113.5"
NOT_A_LOOKUP = b"\x16\x03\x01\x02\x00\x01\x00\x01\xfc\x03\x03" + b"\x00" * 40

NO_DNS_NAME = f"host not on the allow list: {HOST} port 443 ({HOST})"
UNREADABLE = "messages sent to the resolver that do not read as a one-question lookup: 1"


def looked_up(name: str) -> str:
    return f"looked up a name not on the allow list: {name}"


def answer(name: str, address: str) -> bytes:
    return dns_answer(name, bytes(int(part) for part in address.split(".")))


def sockaddr(address: str, port: int) -> str:
    return f'{{sa_family=AF_INET, sin_port=htons({port}), sin_addr=inet_addr("{hexed(address)}")}}'


def opened(fd: int, pid: int = 2) -> str:
    return f"{pid} socket(AF_INET, SOCK_DGRAM|SOCK_CLOEXEC, IPPROTO_IP) = {fd}"


# How strace prints the start of a thread, which shares its parent's descriptors, and of a
# process, which gets a copy of them, as recorded under scripts/sandbox.sh. The sandbox has its
# own PID namespace: a call returns the child's number in there, and the number the child's
# lines carry follows in a comment.
THREAD_FLAGS = "CLONE_VM|CLONE_FS|CLONE_FILES|CLONE_SIGHAND|CLONE_THREAD|CLONE_SYSVSEM"
VFORK_FLAGS = "CLONE_VM|CLONE_VFORK|CLONE_CLEAR_SIGHAND"


def born(child: int) -> str:
    """The result of the call that started the thread or process whose lines carry `child`."""
    return f"{child + 100} /* {child} in strace's PID NS */"


def thread(child: int) -> str:
    return (
        f"2 clone3({{flags={THREAD_FLAGS}, exit_signal=0, stack_size=0x9000}} "
        f"=> {{parent_tid=[{child + 100}]}}, 88) = {born(child)}"
    )


def forked(child: int) -> str:
    return (
        "2 clone(child_stack=NULL, flags=CLONE_CHILD_CLEARTID|CLONE_CHILD_SETTID|SIGCHLD, "
        f"child_tidptr=0xffff8d859c70) = {born(child)}"
    )


def connected(fd: int, address: str, port: int, pid: int = 2) -> str:
    return f"{pid} connect({fd}, {sockaddr(address, port)}, 16) = 0"


def sent(fd: int, data: bytes, to: tuple[str, int] | None = None, pid: int = 2) -> str:
    target = f"{sockaddr(*to)}, 16" if to else "NULL, 0"
    return f'{pid} sendto({fd}, "{hexed(data)}", {len(data)}, 0, {target}) = {len(data)}'


def received(
    fd: int,
    data: bytes,
    source: tuple[str, int] | None = RESOLVER,
    flags: str = "0",
    pid: int = 2,
) -> str:
    origin = f"{sockaddr(*source)}, [28 => 16]" if source else "NULL, NULL"
    return f'{pid} recvfrom({fd}, "{hexed(data)}", 2048, {flags}, {origin}) = {len(data)}'


def message(source: tuple[str, int] | None, *pieces: bytes) -> str:
    """One msghdr, as sendmsg and recvmsg print it."""
    name = f"msg_name={sockaddr(*source)}, msg_namelen=16" if source else "msg_name=NULL"
    iov = ", ".join(f'{{iov_base="{hexed(piece)}", iov_len={len(piece)}}}' for piece in pieces)
    return f"{{{name}, msg_iov=[{iov}], msg_iovlen={len(pieces)}, msg_flags=0}}"


def many(syscall: str, fd: int, *messages: str) -> str:
    body = ", ".join(f"{{msg_hdr={header}, msg_len=29}}" for header in messages)
    return f"2 {syscall}({fd}, [{body}], {len(messages)}, 0) = {len(messages)}"


def with_edns(query: bytes, option: bytes = b"") -> bytes:
    record = b"\x00\x00\x29\x04\xb0\x00\x00\x00\x00" + len(option).to_bytes(2, "big") + option
    return query[:10] + b"\x00\x01" + query[12:] + record


def lookup(name: str, address: str, pid: int = 2) -> list[str]:
    return [
        opened(5),
        connected(5, *RESOLVER, pid=pid),
        sent(5, dns_query(name), pid=pid),
        received(5, answer(name, address), pid=pid),
    ]


def report_of(lines: list[str]):
    return build_report(after_sandbox_start(parse_calls(START + lines)))


def problems_of(lines: list[str], *allow_hosts: str) -> list[str]:
    return findings(report_of(lines), list(allow_hosts or ["api.example.com"]), [])


def test_looked_up_and_connected_to_an_allowed_host_passes():
    lines = [*lookup("api.example.com", HOST), opened(6), connected(6, HOST, 443)]
    assert problems_of(lines) == []


@pytest.mark.parametrize(
    ("destination", "expected"),
    [(None, [NO_DNS_NAME]), (RESOLVER, [NO_DNS_NAME, UNREADABLE])],
    ids=["elsewhere", "to the resolver"],
)
def test_an_answer_the_program_sends_itself_names_no_address(destination, expected):
    fake = answer("api.example.com", HOST)
    lines = [opened(7), sent(7, fake, to=destination), opened(8), connected(8, HOST, 443)]
    assert problems_of(lines) == expected


@pytest.mark.parametrize(
    ("source", "flags"),
    [
        (("198.51.100.1", 53), "0"),
        (("127.0.0.1", 5353), "0"),
        (None, "0"),
        (RESOLVER, "MSG_ERRQUEUE"),
    ],
    ids=["another host", "another port", "no source shown", "error queue"],
)
def test_an_answer_that_is_not_shown_to_come_from_the_resolver_is_not_believed(source, flags):
    lines = [
        opened(5),
        connected(5, *RESOLVER),
        sent(5, dns_query("api.example.com")),
        received(5, answer("api.example.com", HOST), source=source, flags=flags),
        opened(6),
        connected(6, HOST, 443),
    ]
    assert problems_of(lines) == [NO_DNS_NAME]


def test_an_answer_read_with_recvmsg_from_the_resolver_is_believed():
    lines = [
        f"2 recvmsg(5, {message(RESOLVER, answer('api.example.com', HOST))}, 0) = 45",
        opened(6),
        connected(6, HOST, 443),
    ]
    assert problems_of(lines) == []


def test_each_message_of_a_recvmmsg_is_judged_by_its_own_source():
    lines = [
        many(
            "recvmmsg",
            5,
            message(RESOLVER, answer("a.example.com", ELSEWHERE)),
            message(None, answer("b.example.com", HOST)),
        ),
        connected(6, ELSEWHERE, 443),
        connected(7, HOST, 443),
    ]
    assert problems_of(lines, "*.example.com") == [NO_DNS_NAME]


def test_every_address_of_a_sendmmsg_is_judged():
    lines = [
        *lookup("api.example.com", ELSEWHERE),
        opened(8),
        many(
            "sendmmsg",
            8,
            message((ELSEWHERE, 443), b"hello"),
            message((HOST, 443), b"hello"),
        ),
    ]
    assert problems_of(lines) == [NO_DNS_NAME]


def test_data_sent_to_port_zero_is_still_judged():
    lines = [opened(8), sent(8, b"hello", to=(HOST, 0))]
    assert problems_of(lines) == [f"host not on the allow list: {HOST} port 0 ({HOST})"]


def test_a_name_that_is_only_looked_up_is_judged():
    lines = [opened(5), connected(5, *RESOLVER), sent(5, dns_query("secretdata.evil.example"))]
    assert problems_of(lines) == [looked_up("secretdata.evil.example")]


def test_a_name_is_reported_once_however_often_and_however_it_is_written():
    lines = [
        sent(5, dns_query("SecretData.Evil.Example"), to=RESOLVER),
        sent(5, dns_query("secretdata.evil.example"), to=RESOLVER),
    ]
    assert problems_of(lines) == [looked_up("secretdata.evil.example")]


def test_a_name_inside_a_reported_one_is_still_reported():
    lines = [
        *lookup("notexample.org", HOST),
        opened(6),
        connected(6, HOST, 443),
        sent(7, dns_query("example.org"), to=RESOLVER),
    ]
    assert problems_of(lines) == [
        f"host not on the allow list: notexample.org port 443 ({HOST})",
        looked_up("example.org"),
    ]


def test_localhost_needs_no_allowing():
    assert problems_of([sent(5, dns_query("localhost"), to=RESOLVER)]) == []


@pytest.mark.parametrize("name", ["x.localhost", "api.example.com.lan", "buildbox"])
def test_any_other_name_is_judged_and_can_be_allowed_by_name(name):
    lines = [sent(5, dns_query(name), to=RESOLVER)]
    assert problems_of(lines) == [looked_up(name)]
    assert problems_of(lines, name) == []


@pytest.mark.parametrize(
    "data",
    [
        dns_query("api.example.com") + b"something else",
        dns_query("api.example.com") + dns_query("secretdata.evil.example"),
        with_edns(dns_query("api.example.com")) + b"something else",
    ],
    ids=["bytes after it", "a second lookup after it", "bytes after its EDNS record"],
)
def test_a_lookup_with_something_more_in_it_fails(data):
    assert problems_of([sent(5, data, to=RESOLVER)]) == [UNREADABLE]


@pytest.mark.parametrize("option", [b"", b"\x00\x0a\x00\x08cookie!!"], ids=["empty", "option"])
def test_a_lookup_with_an_edns_record_is_still_a_lookup(option):
    query = with_edns(dns_query("api.example.com"), option)
    assert problems_of([sent(5, query, to=RESOLVER)]) == []


def test_a_lookup_split_over_two_pieces_is_read():
    query = dns_query("secretdata.evil.example")
    lines = [f"2 sendmsg(5, {message(RESOLVER, query[:7], query[7:])}, 0) = {len(query)}"]
    assert problems_of(lines) == [looked_up("secretdata.evil.example")]


@pytest.mark.parametrize(
    "lines",
    [
        [connected(5, *RESOLVER), sent(5, NOT_A_LOOKUP)],
        [sent(5, NOT_A_LOOKUP, to=RESOLVER)],
        [f"2 sendmsg(5, {message(RESOLVER, NOT_A_LOOKUP)}, 0) = 51"],
        [many("sendmmsg", 5, message(RESOLVER, NOT_A_LOOKUP))],
        [
            connected(5, *RESOLVER),
            (
                "2 connect(5, {sa_family=AF_INET6, sin6_port=htons(0), "
                f'inet_pton(AF_INET6, "{hexed("2001:db8::1")}", &sin6_addr)}}, 28) '
                "= -1 ENETUNREACH (Network is unreachable)"
            ),
            sent(5, NOT_A_LOOKUP),
        ],
    ],
    ids=["connected", "sendto", "sendmsg", "sendmmsg", "after a failed connect"],
)
def test_bytes_sent_to_the_resolver_that_are_no_lookup_fail(lines):
    assert problems_of(lines) == [UNREADABLE]


@pytest.mark.parametrize(
    "reuse",
    [
        "2 socket(AF_INET, SOCK_STREAM, IPPROTO_TCP) = 5",
        "2 socketpair(AF_UNIX, SOCK_STREAM, 0, [5, 6]) = 0",
        "2 accept4(3, NULL, NULL, SOCK_CLOEXEC) = 5",
        connected(5, HOST, 443),
        '2 connect(5, {sa_family=AF_UNSPEC, sa_data=""}, 16) = 0',
    ],
    ids=["socket", "socketpair", "accept4", "connect elsewhere", "disconnect"],
)
def test_a_descriptor_used_for_something_else_is_no_longer_the_resolver(reuse):
    # The lookup is made by another thread, which shares the descriptors.
    lines = [thread(3), *lookup("api.example.com", HOST, pid=3), reuse, sent(5, NOT_A_LOOKUP)]
    assert problems_of(lines) == []


@pytest.mark.parametrize(
    "ending",
    [" <unfinished ...>", " <detached ...>", "", " <unfinished ...>) = ?", ") = ?"],
    ids=["unfinished", "detached", "cut off", "unfinished with result", "unknown result"],
)
def test_a_connection_that_never_finished_is_still_judged(ending):
    report = report_of([f"2 connect(5, {sockaddr(HOST, 443)}, 16{ending}"])
    assert findings(report, ["api.example.com"], []) == [NO_DNS_NAME]
    assert [connection.reached for connection in report.connections] == [False]


@pytest.mark.parametrize(
    "start",
    [[forked(3)], [f"2 fork() = {born(3)}"], [f"2 vfork() = {born(3)}"], []],
    ids=["clone", "fork", "vfork", "start not recorded"],
)
@pytest.mark.parametrize(
    "other",
    [opened(5, pid=3), connected(5, HOST, 443, pid=3)],
    ids=["socket", "connect elsewhere"],
)
def test_another_process_using_the_number_releases_nothing(start, other):
    lines = [*start, connected(5, *RESOLVER), other, sent(5, NOT_A_LOOKUP)]
    assert UNREADABLE in problems_of(lines, "*")


def test_another_process_s_own_descriptor_is_not_the_resolver():
    lines = [forked(3), connected(5, *RESOLVER), sent(5, NOT_A_LOOKUP, pid=3)]
    assert problems_of(lines) == []


def test_threads_share_the_descriptor_of_the_resolver():
    lines = [thread(3), connected(5, *RESOLVER, pid=3), sent(5, NOT_A_LOOKUP)]
    assert problems_of(lines) == [UNREADABLE]


@pytest.mark.parametrize(
    "run",
    [
        f'3 execve("{hexed("/work/tool")}", [], 0x0) = 0',
        '3 execveat(4, "", [], 0x0, AT_EMPTY_PATH) = 0',
    ],
    ids=["execve", "execveat"],
)
def test_a_thread_that_runs_a_program_stops_sharing(run):
    lines = [thread(3), connected(5, *RESOLVER), run, opened(5, pid=3), sent(5, NOT_A_LOOKUP)]
    assert problems_of(lines) == [UNREADABLE]


def test_a_child_inherits_the_descriptor_of_the_resolver():
    lines = [connected(5, *RESOLVER), forked(3), sent(5, NOT_A_LOOKUP, pid=3)]
    assert problems_of(lines) == [UNREADABLE]
    reused = [connected(5, *RESOLVER), forked(3), opened(5, pid=3), sent(5, NOT_A_LOOKUP, pid=3)]
    assert problems_of(reused) == []


def test_a_thread_of_a_child_shares_the_child_s_descriptors():
    start = f"3 clone3({{flags={THREAD_FLAGS}}} => {{parent_tid=[104]}}, 88) = {born(4)}"
    lines = [forked(3), start, connected(5, *RESOLVER, pid=4), sent(5, NOT_A_LOOKUP, pid=3)]
    assert problems_of(lines) == [UNREADABLE]
    assert problems_of([*lines[:3], sent(5, NOT_A_LOOKUP)]) == []


@pytest.mark.parametrize(
    ("begun", "ended"),
    [
        (
            f"2 clone3({{flags={THREAD_FLAGS}, stack_size=0x9000}} <unfinished ...>",
            f"2 <... clone3 resumed> => {{parent_tid=[103]}}, 88) = {born(3)}",
        ),
        (
            f"2 clone3({{flags={VFORK_FLAGS}, exit_signal=SIGCHLD}}, 88 <unfinished ...>",
            f"2 <... clone3 resumed>)             = {born(3)}",
        ),
        ("2 vfork( <unfinished ...>", f"2 <... vfork resumed>)              = {born(3)}"),
    ],
    ids=["thread", "clone3 with vfork", "vfork"],
)
def test_a_child_seen_before_its_clone_returns_is_still_known(begun, ended):
    # The child has the resolver's socket from its parent, and reusing it as a process of its
    # own takes nothing from the parent.
    inherited = [connected(5, *RESOLVER), begun, sent(5, NOT_A_LOOKUP, pid=3), ended]
    assert problems_of(inherited) == [UNREADABLE]
    reused = [connected(5, *RESOLVER), begun, opened(5, pid=3), ended, sent(5, NOT_A_LOOKUP)]
    assert problems_of(reused) == ([] if THREAD_FLAGS in begun else [UNREADABLE])


@pytest.mark.parametrize(
    "lines",
    [
        [connected(5, *RESOLVER), sent(5, NOT_A_LOOKUP, pid=9)],
        [connected(5, *RESOLVER, pid=9), sent(5, NOT_A_LOOKUP)],
        [connected(5, *RESOLVER, pid=9), opened(5, pid=9), sent(5, NOT_A_LOOKUP, pid=9)],
    ],
    ids=["it sends", "it connects", "it reuses the number"],
)
def test_a_process_whose_start_is_not_recorded_may_share_with_anyone(lines):
    assert problems_of(lines) == [UNREADABLE]


def test_a_child_whose_number_in_the_recording_is_not_given_is_not_known():
    # As for any thread of unknown start, what it reuses releases nothing.
    start = forked(3).partition(" /*")[0]
    lines = [connected(5, *RESOLVER), start, opened(5, pid=103), sent(5, NOT_A_LOOKUP, pid=103)]
    assert problems_of(lines) == [UNREADABLE]


def test_a_number_in_the_sandbox_is_not_taken_for_a_number_in_the_recording():
    # The second child is number 3 inside the sandbox, which is the first child's in the lines.
    second = "2 fork() = 3 /* 4 in strace's PID NS */"
    lines = [forked(3), connected(5, *RESOLVER, pid=3), second, sent(5, NOT_A_LOOKUP, pid=3)]
    assert problems_of(lines) == [UNREADABLE]


def test_a_send_that_never_finished_is_judged_where_it_started():
    unfinished = (
        f'2 sendto(5, "{hexed(NOT_A_LOOKUP)}", {len(NOT_A_LOOKUP)}, 0, NULL, 0 <unfinished ...>'
    )
    lines = [thread(3), connected(5, *RESOLVER), unfinished, opened(5, pid=3)]
    assert problems_of(lines) == [UNREADABLE]


def test_a_connection_elsewhere_that_never_finished_releases_nothing():
    unfinished = f"3 connect(5, {sockaddr(HOST, 443)}, 16 <unfinished ...>"
    lines = [thread(3), connected(5, *RESOLVER), unfinished, sent(5, NOT_A_LOOKUP)]
    assert UNREADABLE in problems_of(lines, "*")


AT_PORT_0 = f"host not on the allow list: {HOST} port 0 ({HOST})"


@pytest.mark.parametrize(
    "send",
    [
        sent(8, b"hello"),
        f"2 sendmsg(8, {message(None, b'hello')}, 0) = 5",
        many("sendmmsg", 8, message(None, b"hello")),
    ],
    ids=["sendto", "sendmsg", "sendmmsg"],
)
def test_a_send_with_no_address_goes_where_a_connect_to_port_0_pointed(send):
    assert problems_of([opened(8), connected(8, HOST, 0), send]) == [AT_PORT_0]


@pytest.mark.parametrize(
    "between",
    [
        opened(8),
        '2 connect(8, {sa_family=AF_UNSPEC, sa_data=""}, 16) = 0',
        connected(8, *RESOLVER),
    ],
    ids=["new socket", "disconnect", "connect elsewhere"],
)
def test_a_descriptor_used_again_no_longer_points_at_port_0(between):
    lines = [connected(8, HOST, 0), between, sent(8, dns_query("api.example.com"))]
    assert problems_of(lines) == []


@pytest.mark.parametrize(
    "lines",
    [
        [connected(8, HOST, 0), sent(8, b"hello", pid=9)],
        [connected(8, HOST, 0, pid=9), sent(8, b"hello")],
        [thread(3), connected(8, HOST, 0, pid=3), sent(8, b"hello")],
        [connected(8, HOST, 0), forked(3), sent(8, b"hello", pid=3)],
    ],
    ids=["unknown thread sends", "unknown thread connects", "shared", "inherited"],
)
def test_port_0_is_followed_to_whoever_may_hold_the_descriptor(lines):
    assert problems_of(lines) == [AT_PORT_0]


def test_another_process_s_own_descriptor_does_not_point_at_port_0():
    lines = [forked(3), connected(8, HOST, 0), sent(8, b"hello", pid=3)]
    assert problems_of(lines) == []


def test_a_send_split_in_two_lines_is_judged_where_it_started():
    size = len(NOT_A_LOOKUP)
    begun = f'2 sendto(5, "{hexed(NOT_A_LOOKUP)}", {size}, 0, NULL, 0 <unfinished ...>'
    ended = f"2 <... sendto resumed>) = {size}"
    lines = [thread(3), connected(5, *RESOLVER), begun, opened(5, pid=3), ended]
    assert problems_of(lines) == [UNREADABLE]


def test_a_connect_to_the_resolver_split_in_two_lines_counts_from_where_it_started():
    begun = f"3 connect(5, {sockaddr(*RESOLVER)}, 16 <unfinished ...>"
    lines = [thread(3), begun, sent(5, NOT_A_LOOKUP), "3 <... connect resumed>) = 0"]
    assert problems_of(lines) == [UNREADABLE]


def test_a_file_call_that_never_finished_is_not_shown_as_ok():
    path = "/home/sandbox/.netrc"
    lines = [f'2 openat(AT_FDCWD, "{hexed(path)}", O_RDONLY <unfinished ...>']
    assert problems_of(lines) == [f"asked for a personal or secret path: {path} (unfinished)"]


RECORDED_REPORT = """\
Hosts connected to:
  example.org port 443: 1 of 1 addresses reached
DNS names looked up: example.org
Programs started: /opt/node/bin/node
Local sockets tried: /var/run/nscd/socket
Paths touched outside the work and system directories:
  /home/sandbox/.aws/credentials  (ENOENT)
  /home/sandbox/.ssh/id_ed25519  (ENOENT)
Env files asked for:
  /work/.env  (ENOENT)

"""
RECORDED_PATHS = """\
  - asked for a personal or secret path: /home/sandbox/.aws/credentials (ENOENT)
  - asked for a personal or secret path: /home/sandbox/.ssh/id_ed25519 (ENOENT)
  - asked for an env file: /work/.env (ENOENT)"""


@pytest.mark.parametrize(
    ("allowed", "verdict"),
    [
        (
            "example.com",
            (
                "FAIL: 4 unexplained\n"
                "  - host not on the allow list: example.org port 443 (104.20.26.136)\n"
            ),
        ),
        ("example.org", "FAIL: 3 unexplained\n"),
    ],
)
def test_the_whole_report_of_the_recorded_run(recorded, allowed, verdict):
    printed = render(recorded, findings(recorded, [allowed], []))
    assert printed == RECORDED_REPORT + verdict + RECORDED_PATHS


# What a program sends with `write` or `writev`, or through a copy of a descriptor, counts as
# what it sends on the descriptor itself.


def written(fd: int, data: bytes, pid: int = 2) -> str:
    return f'{pid} write({fd}, "{hexed(data)}", {len(data)}) = {len(data)}'


def written_in_pieces(fd: int, *pieces: bytes, pid: int = 2) -> str:
    iov = ", ".join(f'{{iov_base="{hexed(piece)}", iov_len={len(piece)}}}' for piece in pieces)
    return f"{pid} writev({fd}, [{iov}], {len(pieces)}) = {len(b''.join(pieces))}"


def copied(call: str, new: int, pid: int = 2) -> str:
    """A call that copies a descriptor: `call` is it as strace prints it, without the result."""
    return f"{pid} {call} = {new}"


def closed(fd: int, pid: int = 2) -> str:
    return f"{pid} close({fd}) = 0"


@pytest.mark.parametrize(
    "send",
    [
        written(5, NOT_A_LOOKUP),
        written_in_pieces(5, NOT_A_LOOKUP[:7], NOT_A_LOOKUP[7:]),
    ],
    ids=["write", "writev"],
)
def test_bytes_written_to_the_resolver_that_are_no_lookup_fail(send):
    assert problems_of([opened(5), connected(5, *RESOLVER), send]) == [UNREADABLE]


def test_a_lookup_written_to_the_resolver_is_a_lookup_and_its_name_is_judged():
    lines = [opened(5), connected(5, *RESOLVER), written(5, dns_query("secretdata.evil.example"))]
    assert problems_of(lines) == [looked_up("secretdata.evil.example")]


def test_bytes_written_elsewhere_are_not_read_as_a_lookup():
    # A file or a pipe may hold anything, a lookup too.
    assert problems_of([written(1, dns_query("secretdata.evil.example"))]) == []


@pytest.mark.parametrize(
    "call",
    [
        "dup(5)",
        "dup2(5, 9)",
        "dup3(5, 9, 0)",
        "dup3(5, 9, O_CLOEXEC)",
        "fcntl(5, F_DUPFD, 9)",
        "fcntl(5, F_DUPFD_CLOEXEC, 9)",
    ],
)
def test_a_copy_of_the_resolver_s_descriptor_is_the_resolver(call):
    lines = [opened(5), connected(5, *RESOLVER), copied(call, 9), written(9, NOT_A_LOOKUP)]
    assert problems_of(lines) == [UNREADABLE]


@pytest.mark.parametrize(
    "lines",
    [
        [connected(5, *RESOLVER), copied("dup2(5, 5)", 5), written(5, NOT_A_LOOKUP)],
        [connected(5, *RESOLVER), copied("dup(5)", 9), closed(5), written(9, NOT_A_LOOKUP)],
        [connected(5, *RESOLVER, pid=9), copied("dup(5)", 6, pid=9), written(6, NOT_A_LOOKUP)],
    ],
    ids=["onto itself", "the first one closed", "by a thread whose start is not recorded"],
)
def test_a_copy_keeps_pointing_where_the_descriptor_did(lines):
    assert problems_of(lines) == [UNREADABLE]


@pytest.mark.parametrize(
    "call",
    [
        "fcntl(5, F_DUPFD_QUERY, 0)",
        "fcntl(5, F_GETFD)",
        "dup2(5, 9) = -1 EBADF (Bad file descriptor) #",
    ],
    ids=["a question about copies", "a flag read", "a copy that failed"],
)
def test_a_call_that_copies_nothing_makes_nothing_the_resolver(call):
    lines = [connected(5, *RESOLVER), copied(call, 1), written(1, NOT_A_LOOKUP)]
    assert problems_of(lines) == []


def test_a_copy_of_something_else_takes_the_number_from_the_resolver():
    lines = [connected(5, *RESOLVER), copied("dup2(1, 5)", 5), written(5, NOT_A_LOOKUP)]
    assert problems_of(lines) == []


def test_data_written_after_a_connect_to_port_0_is_judged():
    lines = [opened(8), connected(8, HOST, 0), written(8, b"hello")]
    assert problems_of(lines) == [AT_PORT_0]


def test_data_written_to_a_copy_of_a_port_0_descriptor_is_judged():
    lines = [connected(8, HOST, 0), copied("dup(8)", 9), written(9, b"hello")]
    assert problems_of(lines) == [AT_PORT_0]


def test_a_number_closed_and_used_for_a_file_is_no_longer_the_resolver():
    path = f'2 openat(AT_FDCWD, "{hexed("/work/a")}", O_WRONLY) = 5'
    lines = [connected(5, *RESOLVER), closed(5), path, written(5, b"a line of a log")]
    assert problems_of(lines) == []


CLOSE_ON_EXEC = [
    [opened(5), connected(5, *RESOLVER)],
    [connected(5, *RESOLVER), "2 fcntl(5, F_SETFD, FD_CLOEXEC) = 0"],
    [opened(3), connected(3, *RESOLVER), copied("dup3(3, 5, O_CLOEXEC)", 5)],
    [opened(3), connected(3, *RESOLVER), copied("fcntl(3, F_DUPFD_CLOEXEC, 5)", 5)],
    [opened(5), connected(5, *RESOLVER), connected(5, *RESOLVER)],
    [connected(5, *RESOLVER), "2 ioctl(5, FIOCLEX) = 0"],
]
STAYS_OPEN = [
    [connected(5, *RESOLVER)],
    [opened(5), connected(5, *RESOLVER), "2 fcntl(5, F_SETFD, 0) = 0"],
    [opened(3), connected(3, *RESOLVER), copied("dup2(3, 5)", 5)],
    [opened(3), connected(3, *RESOLVER), copied("fcntl(3, F_DUPFD, 5)", 5)],
    [opened(5), connected(5, *RESOLVER), "2 ioctl(5, FIONCLEX) = 0"],
]


def run_by_a_child(prepared: list[str]) -> list[str]:
    program = f'3 execve("{hexed("/work/tool")}", [], 0x0) = 0'
    return [*prepared, forked(3), program, written(5, NOT_A_LOOKUP, pid=3)]


@pytest.mark.parametrize(
    "prepared",
    CLOSE_ON_EXEC,
    ids=["socket", "F_SETFD", "dup3", "F_DUPFD_CLOEXEC", "connected again", "ioctl"],
)
def test_running_a_program_closes_the_descriptors_marked_for_it(prepared):
    assert problems_of(run_by_a_child(prepared)) == []
    # Only in the process that ran it.
    assert problems_of([*run_by_a_child(prepared), written(5, NOT_A_LOOKUP)]) == [UNREADABLE]


@pytest.mark.parametrize(
    "prepared",
    STAYS_OPEN,
    ids=["flag not recorded", "flag cleared", "dup2", "F_DUPFD", "flag cleared by ioctl"],
)
def test_running_a_program_keeps_the_other_descriptors(prepared):
    assert problems_of(run_by_a_child(prepared)) == [UNREADABLE]


def test_a_close_split_in_two_lines_counts_from_where_it_started():
    # The number is free as soon as the close starts, so another thread may be given it.
    lines = [
        thread(3),
        connected(5, *RESOLVER),
        "2 close(5 <unfinished ...>",
        f'3 openat(AT_FDCWD, "{hexed("/work/a")}", O_WRONLY) = 5',
        "2 <... close resumed>) = 0",
        written(5, b"a line of a log", pid=3),
    ]
    assert problems_of(lines) == []


def test_what_bubblewrap_writes_after_the_program_started_is_not_judged():
    # bubblewrap's first process stays as the parent. It writes to its own descriptors, whose
    # numbers say nothing about the program's.
    lines = [opened(4), connected(4, *RESOLVER), written(4, b"\x00" * 8, pid=1)]
    assert problems_of(lines) == []


def framed(*messages: bytes) -> bytes:
    """Lookups as TCP carries them: each after its length in two bytes."""
    return b"".join(len(each).to_bytes(2, "big") + each for each in messages)


def test_lookups_sent_over_tcp_are_lookups_and_their_names_are_judged():
    both = framed(dns_query("api.example.com"), dns_query("secretdata.evil.example"))
    lines = [connected(5, *RESOLVER), written(5, both)]
    assert problems_of(lines) == [looked_up("secretdata.evil.example")]


@pytest.mark.parametrize(
    "data",
    [
        framed(dns_query("api.example.com")) + b"something else",
        framed(dns_query("api.example.com") + b"something else"),
        framed(dns_query("api.example.com"), NOT_A_LOOKUP),
    ],
    ids=["bytes after it", "bytes inside its length", "a second that is no lookup"],
)
def test_a_tcp_lookup_with_something_more_in_it_fails(data):
    assert problems_of([connected(5, *RESOLVER), written(5, data)]) == [UNREADABLE]


@pytest.mark.parametrize("call", ["fcntl", "ioctl", "dup2", "close"])
def test_a_descriptor_call_cut_off_before_its_arguments_is_read_past(call):
    lines = [connected(5, *RESOLVER), written(5, NOT_A_LOOKUP), f"2 {call}(5 <unfinished ...>"]
    assert UNREADABLE in problems_of(lines)


# `dup` and `fcntl(F_DUPFD*)` take the lowest free number, which is only settled when they
# return: another thread may free that number while the call runs.

PICKS_ITS_NUMBER = ["dup(5", "fcntl(5, F_DUPFD, 9", "fcntl(5, F_DUPFD_CLOEXEC, 9"]


def split_in_two(call: str, result: int, *meanwhile: str) -> list[str]:
    """A call of the first thread, with another's lines between its start and its end."""
    name = call.partition("(")[0]
    return [f"2 {call} <unfinished ...>", *meanwhile, f"2 <... {name} resumed>) = {result}"]


@pytest.mark.parametrize("call", PICKS_ITS_NUMBER)
def test_a_copy_is_not_erased_by_the_close_that_freed_its_number(call):
    copy = split_in_two(call, 9, closed(9, pid=3))
    lines = [connected(5, *RESOLVER), thread(3), *copy, written(9, NOT_A_LOOKUP)]
    assert problems_of(lines) == [UNREADABLE]


@pytest.mark.parametrize("call", PICKS_ITS_NUMBER)
def test_what_was_written_before_the_number_was_freed_is_not_taken_for_the_copy(call):
    log = written(9, b"a line of a log", pid=3)
    copy = split_in_two(call, 9, log, closed(9, pid=3))
    assert problems_of([connected(5, *RESOLVER), thread(3), *copy]) == []


def test_a_copy_of_something_else_takes_no_number_before_it_returns():
    last = [written(9, NOT_A_LOOKUP, pid=3), closed(9, pid=3)]
    lines = [connected(9, *RESOLVER), thread(3), *split_in_two("dup(1", 9, *last)]
    assert problems_of(lines) == [UNREADABLE]


@pytest.mark.parametrize("call", PICKS_ITS_NUMBER)
def test_a_copy_still_points_where_the_descriptor_did_when_it_was_called(call):
    copy = split_in_two(call, 9, closed(5, pid=3))
    lines = [connected(5, *RESOLVER), thread(3), *copy, written(9, NOT_A_LOOKUP)]
    assert problems_of(lines) == [UNREADABLE]


def test_a_copy_onto_a_named_number_counts_from_where_it_started():
    copy = split_in_two("dup2(5, 9", 9, written(9, NOT_A_LOOKUP, pid=3))
    assert problems_of([connected(5, *RESOLVER), thread(3), *copy]) == [UNREADABLE]
