#!/usr/bin/env -S uv run --frozen python
"""Read a strace recording made by scripts/sandbox.sh and report what the program did.

    scripts/gate_trace.py TRACE --allow-host api.example.com --allow-host '*.example.net'

It lists the hosts the program connected to (with the DNS names it looked up for them), the
programs it started, and every path it touched outside its sandbox directory and the system
directories. It exits 1 if a host it connected to or a name it looked up is not on the allow
list, if the recording shows something other than a lookup sent to the resolver, or if a path
looks like a secret, so the default answer for anything unexplained is "fail".

An address gets a name only from an answer received from the local resolver. A call that never
finished is judged like any other.

The trace shows where a program connects and which files it asks for. It does not show what
is sent inside an encrypted connection. Only the calls scripts/sandbox.sh records are judged: a
descriptor copied, or data sent, by a call outside them is not seen (issue #99). The gate is for
a careless server, not for a program written to get past this script.
"""

import argparse
import fnmatch
import ipaddress
import posixpath
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

WORK_DIR = "/work"
SANDBOX_HOME = "/home/sandbox"

# Read-only system locations the sandbox mounts, plus its scratch space. Touching these is
# not reported.
QUIET_PREFIXES = (
    WORK_DIR,
    "/usr",
    "/lib",
    "/lib32",
    "/lib64",
    "/libx32",
    "/bin",
    "/sbin",
    "/opt/node",
    "/opt/uv",
    "/opt/uv-python",
    "/proc",
    "/sys",
    "/dev",
    "/tmp",
    "/etc/ssl",
    "/etc/ca-certificates",
    "/etc/resolv.conf",
    "/etc/hosts",
    "/etc/nsswitch.conf",
    "/etc/ld.so.cache",
    "/etc/localtime",
)

# Names that suggest a credential or a personal configuration file, wherever they are.
SECRET_PATTERNS = (
    ".ssh",
    ".aws",
    ".gnupg",
    ".netrc",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
    ".docker",
    ".kube",
    "credentials",
    "id_rsa",
    "id_ed25519",
    "secrets",
    "keyring",
    ".env",
)

# Look-ups the Node runtime makes for every program (its legacy module search path). They say
# nothing about the program being judged.
RUNTIME_PROBES = (
    SANDBOX_HOME + "/.node_modules",
    SANDBOX_HOME + "/.node_libraries",
)

FILE_SYSCALLS = {
    "open",
    "openat",
    "openat2",
    "stat",
    "lstat",
    "statx",
    "newfstatat",
    "access",
    "faccessat",
    "faccessat2",
    "readlink",
    "readlinkat",
    "unlink",
    "unlinkat",
    "rename",
    "renameat",
    "renameat2",
    "mkdir",
    "mkdirat",
    "chmod",
    "truncate",
    "statfs",
    "getxattr",
    "lgetxattr",
    "chdir",
    "inotify_add_watch",
}
SEND_SYSCALLS = {"sendto", "sendmsg", "sendmmsg"}
DNS_SYSCALLS = SEND_SYSCALLS | {"recvfrom", "recvmsg", "recvmmsg"}
ADDRESS_SYSCALLS = SEND_SYSCALLS | {"connect"}
# Each of these hands out descriptor numbers, which may have been the resolver's before.
NEW_SOCKET_SYSCALLS = {"socket", "socketpair", "accept", "accept4"}
# Each of these starts a thread or a process.
PROCESS_SYSCALLS = {"clone", "clone3", "fork", "vfork"}
RESOLVER_PORT = 53
# How the EDNS record that resolvers add to a lookup begins: the root name, then type 41.
OPT_START = b"\x00\x00\x29"
# Looking this name up needs no allowing: it means this machine. Connecting to it normally fails,
# as for any address the resolver gave no name.
LOCAL_NAME = "localhost"

LINE = re.compile(r"^(?P<pid>\d+)\s+(?P<rest>.*)$")
CALL = re.compile(
    r"^(?P<name>\w+)\((?P<args>.*)\)\s+=\s+(?P<result>-?\d+|\?|0x[0-9a-f]+)(?:\s+(?P<errno>E[A-Z]+))?"
)
UNFINISHED = re.compile(r"^(?P<name>\w+)\((?P<args>.*) <unfinished \.\.\.>$")
# After the result of a call that started a thread or process inside the sandbox's own PID
# namespace: the number its lines carry. The result itself is the number inside.
TRANSLATED = re.compile(r"\s*/\* (\d+) in strace's PID NS \*/")
RESUMED = re.compile(r"^<\.\.\. (?P<name>\w+) resumed>(?P<tail>.*)$")
# A call with no result: strace was stopped before it returned.
CUT_OFF = re.compile(r"^(?P<name>\w+)\((?P<args>.*?)(?: <detached \.\.\.>)?$")
HEX_STRING = re.compile(r'"((?:\\x[0-9a-f]{2})*)"')
INET4 = re.compile(r'sin_port=htons\((\d+)\), sin_addr=inet_addr\("((?:\\x[0-9a-f]{2})*)"\)')
INET6 = re.compile(r'sin6_port=htons\((\d+)\),.*?inet_pton\(AF_INET6, "((?:\\x[0-9a-f]{2})*)"')
UNIX = re.compile(r'sa_family=AF_UNIX, sun_path=@?"((?:\\x[0-9a-f]{2})*)"')
# What sendto and recvfrom carry, and what each message of the other calls carries.
BUFFER = re.compile(r'^\d+,\s+"((?:\\x[0-9a-f]{2})*)"')
IOV = re.compile(r'iov_base="((?:\\x[0-9a-f]{2})*)"')
MSG_NAME = re.compile(r"msg_name=\{([^{}]*)\}")
SOCKET_PAIR = re.compile(r"\[(\d+), (\d+)\]")
SHARES_DESCRIPTORS = re.compile(r"\bCLONE_FILES\b")


@dataclass(frozen=True)
class Call:
    pid: int
    name: str
    args: str
    result: str
    errno: str | None
    child: int | None = None  # the number on the lines of the thread or process it started

    @property
    def finished(self) -> bool:
        return self.result != "?"


@dataclass(frozen=True)
class Message:
    """One message of a send or receive call."""

    pieces: tuple[bytes, ...]
    address: tuple[str, int] | None  # where it goes or came from, when the call names it


@dataclass(frozen=True)
class DnsMessage:
    name: str
    is_response: bool
    addresses: tuple[str, ...]


@dataclass(frozen=True)
class Connection:
    address: str
    port: int
    names: tuple[str, ...]
    reached: bool

    @property
    def label(self) -> str:
        return ", ".join(self.names) if self.names else "(no DNS name)"


@dataclass
class Report:
    connections: list[Connection] = field(default_factory=list)
    lookups: list[str] = field(default_factory=list)
    unix_sockets: list[str] = field(default_factory=list)
    programs: list[str] = field(default_factory=list)
    outside_paths: dict[str, str] = field(default_factory=dict)
    env_files: dict[str, str] = field(default_factory=dict)
    unreadable_lookups: int = 0


def unhex(text: str) -> bytes:
    r"""Turn strace's ``\x2f\x65`` form into bytes."""
    return bytes.fromhex(text.replace("\\x", ""))


def parse_calls(lines: list[str]) -> list[Call]:
    """Parse strace -f output, joining calls that were split by another thread's output.

    A call stands where it returned, or where it started if it never returned. So do a send, a
    connect to the resolver and a call that starts a process: other threads' lines can come
    before these return.
    """
    calls: list[tuple[int, Call]] = []  # each with the number of the line it stands at
    pending: dict[tuple[int, str], tuple[int, str]] = {}
    for number, line in enumerate(lines):
        outer = LINE.match(line.rstrip("\n"))
        if not outer:
            continue
        pid, rest = int(outer["pid"]), outer["rest"]
        unfinished = UNFINISHED.match(rest)
        if unfinished:
            pending[(pid, unfinished["name"])] = (number, unfinished["args"])
            continue
        started_at = number
        resumed = RESUMED.match(rest)
        if resumed:
            started_at, head = pending.pop((pid, resumed["name"]), (number, ""))
            rest = f"{resumed['name']}({head}{resumed['tail']}"
        if done := CALL.match(rest):
            translated = TRANSLATED.match(rest, done.end())
            child = int(translated[1]) if translated else None
            call = Call(pid, done["name"], done["args"], done["result"], done["errno"], child)
            early = not call.finished or call.name in PROCESS_SYSCALLS | SEND_SYSCALLS
            if call.name == "connect":
                early = early or any(is_resolver(*peer) for peer in socket_addresses(call.args))
            calls.append((started_at if early else number, call))
        elif cut := CUT_OFF.match(rest):
            calls.append((started_at, Call(pid, cut["name"], cut["args"], "?", None)))
    calls.extend(
        (number, Call(pid, name, args, "?", None))
        for (pid, name), (number, args) in pending.items()
    )
    return [call for _, call in sorted(calls, key=lambda placed: placed[0])]


def _read_name(data: bytes, offset: int, depth: int = 0) -> tuple[str, int]:
    """Read a DNS name at offset. Returns the name and the offset after it."""
    labels: list[str] = []
    end: int | None = None
    while True:
        if offset >= len(data) or depth > 10:
            raise ValueError("truncated name")
        length = data[offset]
        if length == 0:
            offset += 1
            break
        if length & 0xC0 == 0xC0:
            if offset + 1 >= len(data):
                raise ValueError("truncated pointer")
            target = ((length & 0x3F) << 8) | data[offset + 1]
            if end is None:
                end = offset + 2
            rest, _ = _read_name(data, target, depth + 1)
            if rest:
                labels.append(rest)
            return ".".join(labels), end
        if length > 63 or offset + 1 + length > len(data):
            raise ValueError("bad label")
        label = data[offset + 1 : offset + 1 + length]
        if not all(0x21 <= byte <= 0x7E for byte in label):
            raise ValueError("label is not printable")
        labels.append(label.decode("ascii").lower())
        offset += 1 + length
    return ".".join(labels), end if end is not None else offset


def parse_dns(data: bytes) -> DnsMessage | None:
    """Parse a DNS message with exactly one question. None if the bytes are not one."""
    if len(data) < 17:
        return None
    flags = int.from_bytes(data[2:4], "big")
    questions = int.from_bytes(data[4:6], "big")
    answers = int.from_bytes(data[6:8], "big")
    if questions != 1 or answers > 50:
        return None
    try:
        name, offset = _read_name(data, 12)
        if not name or offset + 4 > len(data):
            return None
        record_class = int.from_bytes(data[offset + 2 : offset + 4], "big")
        if record_class != 1:
            return None
        offset += 4
        is_response = bool(flags & 0x8000)
        addresses: list[str] = []
        for _ in range(answers if is_response else 0):
            _, offset = _read_name(data, offset)
            if offset + 10 > len(data):
                raise ValueError("truncated record")
            record_type = int.from_bytes(data[offset : offset + 2], "big")
            size = int.from_bytes(data[offset + 8 : offset + 10], "big")
            value = data[offset + 10 : offset + 10 + size]
            if len(value) != size:
                raise ValueError("truncated value")
            if record_type == 1 and size == 4:
                addresses.append(str(ipaddress.IPv4Address(value)))
            elif record_type == 28 and size == 16:
                addresses.append(str(ipaddress.IPv6Address(value)))
            offset += 10 + size
    except ValueError:
        return None
    return DnsMessage(name, is_response, tuple(addresses))


def is_lookup(data: bytes) -> bool:
    """True for one question with nothing after it but, at most, one EDNS record."""
    message = parse_dns(data)
    if message is None or message.is_response:
        return False
    answers, authority, extra = (int.from_bytes(data[i : i + 2], "big") for i in (6, 8, 10))
    if answers or authority or extra > 1:
        return False
    end = _read_name(data, 12)[1] + 4
    if extra:
        # An empty name, the type OPT, six more bytes, then the length of what it carries.
        if data[end : end + 3] != OPT_START or len(data) < end + 11:
            return False
        end += 11 + int.from_bytes(data[end + 9 : end + 11], "big")
    return end == len(data)


def resolve_path(args: str) -> str | None:
    """The absolute path a file call names. Relative paths are relative to the work directory."""
    match = HEX_STRING.search(args)
    if not match:
        return None
    try:
        path = unhex(match[1]).decode("utf-8", "replace")
    except ValueError:
        return None
    if not path:
        return None
    if not path.startswith("/"):
        path = posixpath.join(WORK_DIR, path)
    return posixpath.normpath(path)


def is_quiet(path: str) -> bool:
    return any(path == prefix or path.startswith(prefix + "/") for prefix in QUIET_PREFIXES)


def looks_secret(path: str) -> bool:
    """True for anything under a home directory or with a credential-like name."""
    if path in (SANDBOX_HOME, "/home", "/root", "/", *RUNTIME_PROBES):
        return False
    if path.startswith(("/home/", "/root/")):
        return True
    return any(
        part == pattern or part.startswith(pattern + ".")
        for part in path.split("/")
        for pattern in SECRET_PATTERNS
    )


def is_env_file(path: str) -> bool:
    name = posixpath.basename(path)
    return name == ".env" or name.startswith(".env.")


def host_allowed(names: tuple[str, ...], patterns: list[str]) -> bool:
    """A connection is allowed only if it has a DNS name and every name matches a pattern."""
    if not names:
        return False
    return all(any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns) for name in names)


def is_loopback(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False


def is_resolver(address: str, port: int) -> bool:
    return port == RESOLVER_PORT and is_loopback(address)


def socket_addresses(text: str) -> list[tuple[str, int]]:
    """Every internet address and port written in a call's arguments."""
    return [
        (str(ipaddress.ip_address(unhex(raw).decode("ascii"))), int(port))
        for pattern in (INET4, INET6)
        for port, raw in pattern.findall(text)
    ]


def socket_messages(call: Call) -> list[Message]:
    """The messages of a send or receive call, each with its own payload and address."""
    if call.name in ("sendto", "recvfrom"):
        buffer = BUFFER.match(call.args)
        pieces = (unhex(buffer[1]),) if buffer else ()
        addresses = socket_addresses(call.args)
        return [Message(pieces, addresses[0] if addresses else None)]
    several = call.name.endswith("mmsg")
    messages = []
    for part in call.args.split("{msg_hdr=")[1:] if several else [call.args]:
        name = MSG_NAME.search(part)
        addresses = socket_addresses(name[1]) if name else []
        pieces = tuple(unhex(raw) for raw in IOV.findall(part))
        messages.append(Message(pieces, addresses[0] if addresses else None))
    return messages


# A descriptor number and an address and port it may point at.
Entry = tuple[str, tuple[str, int]]


class Descriptors:
    """Where each thread's descriptors point, if at the resolver or at port 0.

    Threads of a process share one table and a new process gets a copy of its parent's. A
    thread whose start is not in the recording may share with anyone: it takes nothing away,
    and what it connects counts for everyone. The tables are only used to find something to
    fail, never to believe an answer.
    """

    def __init__(self, first_pid: int) -> None:
        self._tables: dict[int, set[Entry]] = {first_pid: set()}
        self._by_unknown: set[Entry] = set()
        self._by_anyone: set[Entry] = set()

    def peers(self, pid: int, descriptor: str) -> set[tuple[str, int]]:
        table = self._tables.get(pid)
        entries = self._by_anyone if table is None else table | self._by_unknown
        return {peer for number, peer in entries if number == descriptor}

    def follow(self, call: Call) -> None:
        table = self._tables.get(call.pid)
        if call.name in PROCESS_SYSCALLS:
            self._start(call, table)
        elif call.name in ("execve", "execveat") and call.result == "0" and table is not None:
            self._tables[call.pid] = set(table)  # running a program ends any sharing
        elif call.name in NEW_SOCKET_SYSCALLS and table is not None:
            pair = SOCKET_PAIR.search(call.args) if call.name == "socketpair" else None
            self._release(table, pair.groups() if pair else [call.result])
        elif call.name == "connect":
            self._connect(call, table)

    def _start(self, call: Call, parent: set[Entry] | None) -> None:
        if call.child is None:
            return  # it failed, or the recording does not say which child it made
        flags_shown = call.name in ("fork", "vfork") or "flags=" in call.args
        if parent is None or not flags_shown:
            self._tables.pop(call.child, None)
            return
        self._tables[call.child] = parent if SHARES_DESCRIPTORS.search(call.args) else set(parent)

    def _connect(self, call: Call, table: set[Entry] | None) -> None:
        descriptor = call.args.split(",", 1)[0]
        if table is not None and call.finished and call.errno in (None, "EINPROGRESS"):
            self._release(table, [descriptor])
        for peer in socket_addresses(call.args):
            if is_resolver(*peer) or (peer[1] == 0 and call.errno is None):
                self._by_anyone.add((descriptor, peer))
                (self._by_unknown if table is None else table).add((descriptor, peer))

    @staticmethod
    def _release(table: set[Entry], numbers: list[str] | tuple[str, ...]) -> None:
        table.difference_update([entry for entry in table if entry[0] in numbers])


def is_from_resolver(call: Call, message: Message) -> bool:
    """True for a successful read whose message names the resolver as its source."""
    return (
        call.finished
        and call.errno is None
        and "MSG_ERRQUEUE" not in call.args
        and message.address is not None
        and is_resolver(*message.address)
    )


def read_dns(
    call: Call,
    report: Report,
    names_by_address: dict[str, list[str]],
    descriptors: Descriptors,
) -> None:
    """Note the names a call looked up, the addresses the resolver gave, and unreadable sends."""
    sending = call.name in SEND_SYSCALLS
    descriptor = call.args.split(",", 1)[0]
    for message in socket_messages(call):
        payload = b"".join(message.pieces)
        for data in (*message.pieces, payload):
            found = parse_dns(data)
            if found and found.name not in report.lookups:
                report.lookups.append(found.name)
        if sending:
            to_resolver = (
                is_resolver(*message.address)
                if message.address
                else any(is_resolver(*peer) for peer in descriptors.peers(call.pid, descriptor))
            )
            if to_resolver and payload and not is_lookup(payload):
                report.unreadable_lookups += 1
        elif is_from_resolver(call, message) and (whole := parse_dns(payload)):
            for address in whole.addresses:
                known = names_by_address.setdefault(address, [])
                if whole.name not in known:
                    known.append(whole.name)


def after_sandbox_start(calls: list[Call]) -> list[Call]:
    """Drop bubblewrap's own set-up: keep what follows the second successful execve."""
    seen = 0
    for index, call in enumerate(calls):
        if call.name == "execve" and call.result == "0":
            seen += 1
            if seen == 2:
                return calls[index:]
    return []


def build_report(calls: list[Call]) -> Report:
    report = Report()
    names_by_address: dict[str, list[str]] = {}
    attempts: dict[tuple[str, int], bool] = {}
    descriptors = Descriptors(calls[0].pid if calls else 0)

    for call in calls:
        descriptors.follow(call)
        if call.name in DNS_SYSCALLS:
            read_dns(call, report, names_by_address, descriptors)
        if call.name in ADDRESS_SYSCALLS:
            reached = call.finished and call.errno in (None, "EINPROGRESS")
            addresses = socket_addresses(call.args)
            if call.name in SEND_SYSCALLS and any(m.address is None for m in socket_messages(call)):
                # A connect to port 0 sends nothing, but a send on that descriptor goes there.
                peers = descriptors.peers(call.pid, call.args.split(",", 1)[0])
                addresses += [peer for peer in peers if peer[1] == 0]
            for key in addresses:
                if key[1] == 0 and call.name == "connect":
                    continue  # the resolver sorting addresses; nothing is sent
                attempts[key] = attempts.get(key, False) or reached
            if call.name == "connect":
                for raw in UNIX.findall(call.args):
                    path = unhex(raw).decode("utf-8", "replace")
                    if path not in report.unix_sockets:
                        report.unix_sockets.append(path)
        if call.name == "execve" and call.result == "0":
            program = resolve_path(call.args)
            if program and program not in report.programs:
                report.programs.append(program)
        if call.name in FILE_SYSCALLS:
            path = resolve_path(call.args)
            if not path:
                continue
            outcome = call.errno or ("ok" if call.finished else "unfinished")
            if is_env_file(path):
                report.env_files[path] = _merge(report.env_files.get(path), outcome)
            if not is_quiet(path):
                report.outside_paths[path] = _merge(report.outside_paths.get(path), outcome)

    for (address, port), reached in sorted(attempts.items()):
        names = tuple(names_by_address.get(address, ()))
        report.connections.append(Connection(address, port, names, reached))
    return report


def group_by_host(connections: list[Connection]) -> dict[tuple[str, int], list[Connection]]:
    """Connections that are not the local DNS resolver, grouped by DNS name and port."""
    groups: dict[tuple[str, int], list[Connection]] = {}
    for connection in connections:
        if is_resolver(connection.address, connection.port):
            continue
        key = (connection.label if connection.names else connection.address, connection.port)
        groups.setdefault(key, []).append(connection)
    return groups


def _merge(previous: str | None, outcome: str) -> str:
    return "ok" if "ok" in (previous, outcome) else outcome


def findings(report: Report, allow_hosts: list[str], allow_paths: list[str]) -> list[str]:
    """Everything that makes the gate fail. Empty means nothing unexplained was seen."""
    problems: list[str] = []
    reported_names: set[str] = set()
    for (label, port), group in group_by_host(report.connections).items():
        if not host_allowed(group[0].names, allow_hosts):
            reported_names.update(group[0].names)
            addresses = ", ".join(connection.address for connection in group[:3])
            more = f" and {len(group) - 3} more" if len(group) > 3 else ""
            problems.append(f"host not on the allow list: {label} port {port} ({addresses}{more})")
    for name in report.lookups:
        if name == LOCAL_NAME or name in reported_names or host_allowed((name,), allow_hosts):
            continue
        problems.append(f"looked up a name not on the allow list: {name}")
    if report.unreadable_lookups:
        problems.append(
            "messages sent to the resolver that do not read as a one-question lookup: "
            f"{report.unreadable_lookups}"
        )
    for path, outcome in sorted(report.outside_paths.items()):
        if any(path == allowed or path.startswith(allowed + "/") for allowed in allow_paths):
            continue
        if looks_secret(path):
            problems.append(f"asked for a personal or secret path: {path} ({outcome})")
    for path, outcome in sorted(report.env_files.items()):
        if path in report.outside_paths:
            continue
        if any(path == allowed for allowed in allow_paths):
            continue
        problems.append(f"asked for an env file: {path} ({outcome})")
    return problems


def render(report: Report, problems: list[str]) -> str:
    lines = ["Hosts connected to:"]
    groups = group_by_host(report.connections)
    if not groups:
        lines.append("  none")
    for (label, port), group in groups.items():
        reached = sum(connection.reached for connection in group)
        named = "" if group[0].names else "  (no DNS name)"
        lines.append(f"  {label} port {port}{named}: {reached} of {len(group)} addresses reached")
    lines.append("DNS names looked up: " + (", ".join(report.lookups) or "none"))
    lines.append("Programs started: " + (", ".join(report.programs) or "none"))
    if report.unix_sockets:
        lines.append("Local sockets tried: " + ", ".join(report.unix_sockets))
    lines.append("Paths touched outside the work and system directories:")
    if not report.outside_paths:
        lines.append("  none")
    for path, outcome in sorted(report.outside_paths.items()):
        lines.append(f"  {path}  ({outcome})")
    if report.env_files:
        lines.append("Env files asked for:")
        for path, outcome in sorted(report.env_files.items()):
            lines.append(f"  {path}  ({outcome})")
    lines.append("")
    if problems:
        lines.append(f"FAIL: {len(problems)} unexplained")
        lines.extend(f"  - {problem}" for problem in problems)
    else:
        lines.append("PASS: nothing outside the allow lists")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Report what a sandboxed program did.")
    parser.add_argument("trace", type=Path, help="strace output written by scripts/sandbox.sh")
    parser.add_argument(
        "--allow-host",
        action="append",
        default=[],
        metavar="PATTERN",
        help="a host name the program may look up or connect to; * matches any text (repeatable)",
    )
    parser.add_argument(
        "--allow-path",
        action="append",
        default=[],
        metavar="PATH",
        help="a path outside the sandbox directory that is explained (repeatable)",
    )
    options = parser.parse_args()
    try:
        lines = options.trace.read_text(errors="replace").splitlines()
    except OSError as error:
        print(f"gate_trace: cannot read {options.trace}: {error.strerror}", file=sys.stderr)
        return 2
    calls = after_sandbox_start(parse_calls(lines))
    if not calls:
        print("gate_trace: the trace has no program start in it; nothing to judge", file=sys.stderr)
        return 2
    report = build_report(calls)
    problems = findings(report, options.allow_host, options.allow_path)
    print(render(report, problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
