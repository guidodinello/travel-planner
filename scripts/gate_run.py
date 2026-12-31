#!/usr/bin/env -S uv run --frozen python
"""First run of an MCP server inside the sandbox, for the security gate.

    scripts/gate_run.py --dir STAGED_DIR --allow-host api.example.com \\
        --tool search --args '{"query": "x"}' -- node node_modules/pkg/index.js

Starts the server twice with scripts/sandbox.sh, both times under strace:

1. with no network: `initialize` and `tools/list` only, to see what it tries at start-up;
2. with the network: the same, then one real tool call.

Then prints what scripts/gate_trace.py makes of each recording. Exits 1 if either run did
something outside the allow lists, or if the server did not answer.

The command is run with /work as its directory, which is STAGED_DIR. Recordings are written
next to STAGED_DIR, in STAGED_DIR.gate/.
"""

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import gate_trace
from mcpclient import McpFailure, StdioSession, call_tool, handshake

SANDBOX = Path(__file__).resolve().parent / "sandbox.sh"


def converse(command: list[str], tool: str | None, arguments: dict) -> str:
    """Speak MCP to the server. Returns a one-line account of what it answered."""
    # The wrapper needs PATH and HOME to find the toolchains; the sandbox passes neither on.
    outer_env = {name: os.environ[name] for name in ("PATH", "HOME") if name in os.environ}
    session = StdioSession(command, outer_env)
    try:
        account = f"{len(handshake(session))} tools"
        if tool:
            try:
                text = call_tool(session, tool, arguments)
                account += f"; {tool}: ok, {len(text)} characters: {text[:160]!r}"
            except McpFailure as failure:
                account += f"; {tool}: {failure}"
        return account
    finally:
        session.close()


def judge(trace: Path, allow_hosts: list[str], allow_paths: list[str]) -> bool:
    """Print the report for one recording. True if nothing unexplained was seen."""
    calls = gate_trace.after_sandbox_start(
        gate_trace.parse_calls(trace.read_text(errors="replace").splitlines())
    )
    if not calls:
        print("The recording has no program start in it: the command never ran.")
        return False
    report = gate_trace.build_report(calls)
    problems = gate_trace.findings(report, allow_hosts, allow_paths)
    print(gate_trace.render(report, problems))
    return not problems


@dataclass(frozen=True, slots=True)
class Options:
    staged: Path
    allow_hosts: tuple[str, ...]
    allow_paths: tuple[str, ...]
    env: tuple[str, ...]
    tool: str | None
    arguments: dict[str, Any]
    command: tuple[str, ...]


def options_of(argv: list[str]) -> Options:
    """The command line, checked whole before anything is created or started."""
    parser = argparse.ArgumentParser(description="First sandboxed run of an MCP server.")
    parser.add_argument("--dir", type=Path, required=True, help="the staged directory")
    parser.add_argument("--allow-host", action="append", default=[], metavar="PATTERN")
    parser.add_argument("--allow-path", action="append", default=[], metavar="PATH")
    parser.add_argument("--env", action="append", default=[], metavar="KEY=VALUE")
    parser.add_argument("--tool", help="the tool to call in the run with the network")
    parser.add_argument("--args", default="{}", help="its arguments, as JSON")
    parser.add_argument("command", nargs="+", help="the server command, after --")
    args = parser.parse_args(argv)
    try:
        arguments = json.loads(args.args)
    except ValueError as error:
        parser.error(f"--args is not JSON: {error}")
    if not isinstance(arguments, dict):
        parser.error("--args must be a JSON object")
    for number, pair in enumerate(args.env, start=1):
        name, equals, _ = pair.partition("=")
        if not (name and equals):
            # By position: what was typed there may be a secret.
            parser.error(f"--env number {number} is not KEY=VALUE")
    if not args.dir.is_dir():
        parser.error(f"--dir is not a directory: {args.dir}")
    return Options(
        staged=args.dir.resolve(),
        allow_hosts=tuple(args.allow_host),
        allow_paths=tuple(args.allow_path),
        env=tuple(args.env),
        tool=args.tool,
        arguments=arguments,
        command=tuple(args.command),
    )


def main() -> int:
    options = options_of(sys.argv[1:])
    staged = options.staged
    out = staged.with_name(staged.name + ".gate")
    out.mkdir(exist_ok=True)
    env_flags = [flag for pair in options.env for flag in ("--env", pair)]

    passed = True
    for label, net_flags, tool in (
        ("no network", ["--no-net"], None),
        ("with network", [], options.tool),
    ):
        trace = out / f"{label.replace(' ', '-')}.trace"
        command = [
            str(SANDBOX),
            *net_flags,
            *env_flags,
            "--trace",
            str(trace),
            "--dir",
            str(staged),
            "--",
            *options.command,
        ]
        print(f"=== Run: {label}")
        try:
            print("Server answered: " + converse(command, tool, options.arguments))
        except McpFailure as failure:
            print(f"Server did not answer: {failure}")
            passed = False
        if trace.exists():
            passed = judge(trace, [*options.allow_hosts], [*options.allow_paths]) and passed
        else:
            print("No recording was written.")
            passed = False
        print()
    print("GATE RUN: " + ("PASS" if passed else "FAIL"))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
