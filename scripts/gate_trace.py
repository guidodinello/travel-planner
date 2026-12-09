#!/usr/bin/env -S uv run --frozen python
"""Read a strace recording made by scripts/sandbox.sh and report what the program did.

    scripts/gate_trace.py TRACE --allow-host api.example.com --allow-host '*.example.net'

It lists the hosts the program connected to (with the DNS names it looked up for them), the
programs it started, and every path it touched outside its sandbox directory and the system
directories. It exits 1 if a host is not on the allow list or a path looks like a secret, so
the default answer for anything unexplained is "fail".

The trace shows where a program connects and which files it asks for. It does not show what
is sent inside an encrypted connection.
"""

from __future__ import annotations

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
DNS_SYSCALLS = {"sendto", "sendmsg", "sendmmsg", "recvfrom", "recvmsg", "recvmmsg"}
ADDRESS_SYSCALLS = {"connect", "sendto", "sendmsg"}

LINE = re.compile(r"^(?P<pid>\d+)\s+(?P<rest>.*)$")
CALL = re.compile(
    r"^(?P<name>\w+)\((?P<args>.*)\)\s+=\s+(?P<result>-?\d+|\?|0x[0-9a-f]+)(?:\s+(?P<errno>E[A-Z]+))?"
)
UNFINISHED = re.compile(r"^(?P<name>\w+)\((?P<args>.*) <unfinished \.\.\.>$")
RESUMED = re.compile(r"^<\.\.\. (?P<name>\w+) resumed>(?P<tail>.*)$")
HEX_STRING = re.compile(r'"((?:\\x[0-9a-f]{2})*)"')
INET4 = re.compile(r'sin_port=htons\((\d+)\), sin_addr=inet_addr\("((?:\\x[0-9a-f]{2})*)"\)')
INET6 = re.compile(r'sin6_port=htons\((\d+)\),.*?inet_pton\(AF_INET6, "((?:\\x[0-9a-f]{2})*)"')
UNIX = re.compile(r'sa_family=AF_UNIX, sun_path=@?"((?:\\x[0-9a-f]{2})*)"')


@dataclass(frozen=True)
class Call:
    pid: int
    name: str
    args: str
    result: str
    errno: str | None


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


def unhex(text: str) -> bytes:
    r"""Turn strace's ``\x2f\x65`` form into bytes."""
    return bytes.fromhex(text.replace("\\x", ""))


def parse_calls(lines: list[str]) -> list[Call]:
    """Parse strace -f output, joining calls that were split by another thread's output."""
    calls: list[Call] = []
    pending: dict[tuple[int, str], str] = {}
    for line in lines:
        outer = LINE.match(line.rstrip("\n"))
        if not outer:
            continue
        pid, rest = int(outer["pid"]), outer["rest"]
        unfinished = UNFINISHED.match(rest)
        if unfinished:
            pending[(pid, unfinished["name"])] = unfinished["args"]
            continue
        resumed = RESUMED.match(rest)
        if resumed:
            start = pending.pop((pid, resumed["name"]), "")
            rest = f"{resumed['name']}({start}{resumed['tail']}"
        call = CALL.match(rest)
        if call:
            calls.append(Call(pid, call["name"], call["args"], call["result"], call["errno"]))
    return calls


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

    for call in calls:
        if call.name in DNS_SYSCALLS:
            for raw in HEX_STRING.findall(call.args):
                message = parse_dns(unhex(raw)) if raw else None
                if not message:
                    continue
                if message.name not in report.lookups:
                    report.lookups.append(message.name)
                for address in message.addresses:
                    known = names_by_address.setdefault(address, [])
                    if message.name not in known:
                        known.append(message.name)
        if call.name in ADDRESS_SYSCALLS:
            reached = call.errno in (None, "EINPROGRESS")
            for pattern in (INET4, INET6):
                for port, raw in pattern.findall(call.args):
                    address = str(ipaddress.ip_address(unhex(raw).decode("ascii")))
                    if int(port) == 0:
                        continue  # the resolver sorting addresses; nothing is sent
                    key = (address, int(port))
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
            outcome = call.errno or "ok"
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
        if is_loopback(connection.address) and connection.port == 53:
            continue
        key = (connection.label if connection.names else connection.address, connection.port)
        groups.setdefault(key, []).append(connection)
    return groups


def _merge(previous: str | None, outcome: str) -> str:
    return "ok" if "ok" in (previous, outcome) else outcome


def findings(report: Report, allow_hosts: list[str], allow_paths: list[str]) -> list[str]:
    """Everything that makes the gate fail. Empty means nothing unexplained was seen."""
    problems: list[str] = []
    for (label, port), group in group_by_host(report.connections).items():
        if not host_allowed(group[0].names, allow_hosts):
            addresses = ", ".join(connection.address for connection in group[:3])
            more = f" and {len(group) - 3} more" if len(group) > 3 else ""
            problems.append(f"host not on the allow list: {label} port {port} ({addresses}{more})")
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
        help="a host name the program may connect to; * matches any text (repeatable)",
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
