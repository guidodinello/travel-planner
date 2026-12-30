---
name: add-tool
description: "Trigger: add a data source, wire a new MCP server, replace a broken source, update or re-check a server, is there a tool for X. Docs first, then source, then the security gate (first run in a sandbox), then one real query, then pin it and record it. Also the routine for re-checking a wired source against its current docs."
---

# Add or re-check a data source

A source here is an MCP server (or a CLI) that runs on the owner's machine with network access,
and may be handed a secret. Work from its current documentation and its published code, never
from memory of how it used to behave. Do the steps in order; stop at the first one that fails
and record the failure in the registry instead of wiring it anyway.

No official API and no decent package for the data? See "Building a source in-house" before
reading a site's own requests.

## 1. Docs and version

- Find the official docs: the vendor's docs site first, then the package page, then the repo
  README. Fetch them now; do not rely on recollection.
- Get the latest published version from the registry itself (`npm view <pkg> version time`,
  `https://pypi.org/pypi/<pkg>/json`). Note its release date: a release only days old has had
  little time for a hijack to be noticed.
- From the docs, note: how to start it, every flag and environment variable, the tool names,
  what credentials it needs, and any stated limits or terms.
- Check `docs/tools.md` first: if the source is listed as failing, read why before retrying.

## 2. Read the published source

Read the package as published (the tarball or wheel is what runs), not only the repository.
Download it into its own empty directory outside the repo and do not run it yet.

## 3. Security gate (mandatory)

Required for every source whose code runs on this machine, before it is installed into the
repo, and again for every new version. A vendor-hosted endpoint (`"type": "http"`, run by the
company whose data it serves) runs no code here: record it as `vendor-hosted` and go to step 4.
A remote endpoint run by anyone else is recorded as `third-party hosted` and only ever gets
queries with no personal data in them.

**3a. Static review of the published package.** Stage it in its own empty directory outside
the repo (`~/.cache/travel-planner-gate/<name>-<version>/`). Do not run it yet. Write down:

- every network host in the code, and every host its dependencies add;
- every environment variable and file it reads or writes;
- child processes, `eval`, `new Function`, dynamic imports from a computed path;
- minified or obfuscated files (a very long line is the sign), and binary blobs;
- install scripts, in the package and anywhere in its dependency tree;
- telemetry, update checks, error reporting;
- the publisher, how old the package and this version are, and anything unexpected in the
  dependency tree;
- whether the published package matches its repository: a registry provenance attestation
  (`npm audit signatures`, PyPI's provenance) settles it; without one, compare with the tagged
  commit; if only compiled output ships, say so and read the compiled output.

**3b. First run in the sandbox.** Install inside the sandbox too:

```bash
stage=~/.cache/travel-planner-gate/<name>-<version>
scripts/sandbox.sh --dir "$stage" -- npm install --ignore-scripts --save-exact <pkg>@<version>
scripts/gate_run.py --dir "$stage" --allow-host <host it declares> \
  --tool <tool> --args '<json>' -- node node_modules/<pkg>/<entry file>
```

`scripts/sandbox.sh` uses bubblewrap: no home directory, no SSH keys or secrets, an empty
environment, only the staged directory writable. `gate_run.py` starts the server twice under
`strace`, once without network and once with one real call, and reports the hosts reached, the
programs started and every path asked for outside the staged directory. Linux only; if
`bwrap` or `strace` is missing, stop and tell the owner what to install. Do not run the
package outside the sandbox to get around that.

If the server needs a secret, give the sandbox a made-up value of the right shape. Never a
real one.

**3c. Verdict.** The source fails if it:

- reaches or looks up a host it does not declare, or reaches one that has no DNS name (a name
  counts once it is looked up; looking up `localhost` needs no allowing, connecting to it fails);
- sends requests through a gateway that is neither the data's owner nor the vendor;
- phones home (telemetry, update checks, error reporting) and that cannot be switched off;
- asks for files beyond what it needs (anything under the home directory, credential files).

The gate judges only the calls `scripts/sandbox.sh` records, so a clean run does not show that
nothing else was sent: rarer ways of sending are not seen.

Allow a host or a path (`--allow-host`, `--allow-path`) only when you can say what it is for.
A name with this machine's search domain added (`api.example.com.lan`) fails like any other:
if that is what it is, allow that exact name.
If a setting makes a failing run clean, the verdict is "pass, with that setting", and the
setting goes into `.mcp.json`. A failed source is not wired; its registry row says why.

Record the verdict, the date, the hosts observed and the reason in the registry's "Security
gate" section.

## 4. Spike one real query

The gate's run with the network is the spike: `initialize`, `tools/list` and one real call.
The live `tools/list` is the authority on tool and parameter names; where it differs from the
docs, trust the live list and note the difference.

Write down what came back: the signal that proves it works (for example "at least one result
with a price above zero"), how long it took, and anything it needed.

A source may be run with a site's robots.txt ignored (the rule is in `CLAUDE.md`, "Sites'
robots.txt"); record that in the registry's "Robots ignored" column. A source that only works
by getting past a login, a paywall or a bot challenge does not pass.

If the spike needs a secret the owner has not supplied, say exactly which one and continue
with the wiring; the source is recorded as `unverified`.

## 5. Pin it through a lockfile

- Node: `npm install --ignore-scripts --save-exact <pkg>@<version>`, started in `.mcp.json` as
  `node ${CLAUDE_PROJECT_DIR:-.}/node_modules/<pkg>/<entry file>`.
  Then `npm ls --all` must exit 0 with no `invalid` (why: `docs/tools.md`, "Dependency overrides").
- Python: add `<pkg>==<version>` to `pyproject.toml`, `uv lock`, started as
  `uv run --frozen --project ${CLAUDE_PROJECT_DIR:-.} <command>`.
- A vendor-hosted server needs no install: `"type": "http"` and its URL.
- Never `npx -y <pkg>` or `uvx <pkg>` in `.mcp.json`: that pins nothing below the top package.

## 6. Wire it, all five places

1. `.mcp.json`: the server entry. Secrets as `${VAR}` with no default, so a missing value
   fails that server alone. Give it only its own variables.
2. `secrets.env.example` and `secrets.op.env.example`: the variable name, if it needs one, and
   a row in the README's "Secrets" table saying where the value comes from.
3. `smoke/cases.json`: one read-only call with the signal from step 4 as its `expect` rules.
   Use `{today+N|format}` for dates, `{today-N|format}` for a past one.
4. `CLAUDE.md`: a row in "Which tool for which question", plus any rule the source needs.
   A source that gives prices also gets a row in `SOURCES` in `scripts/trip_site.py`, public
   or not and why: without one, the public trip site leaves its prices out.
5. `docs/tools.md`: a registry row with the pinned version, the docs links, today's date, the
   status, the gate verdict and whether robots.txt is ignored. This is the only place those facts are written.

## 7. Verify

```bash
./run scripts/smoke.py <name>    # the new server
./run scripts/smoke.py           # everything, to see nothing else broke
uv run pytest && uv run ruff check .
```

Status is `verified` only if the smoke case passed today. Otherwise `unverified` (could not
run) or `failing` (ran and did not work), with the reason in the registry notes.

## Building a source in-house

Writing our own client for an endpoint its site does not document is the last resort: every
breakage is ours to find and fix. Do it only when all four hold, and the owner says yes:

1. **The gap matters.** A real trip needs the data, and no official API or decent package gives
   it. Search for both first (step 1).
2. **The request is simple.** The site's page gets the data from a plain request: no signed
   headers, no login, no bot check. If there is one, stop; never work around it (`CLAUDE.md`,
   "Never").
3. **The use is personal.** Low volume, as `CLAUDE.md` "Sites' robots.txt" sets it, and the
   site's terms read first. Write what they say in the registry.
4. **It stays small.** One file in `scripts/`, one kind of query, and a smoke case that fails
   loudly when the answer changes shape: an error, never an empty list that reads as "none".

For a question asked a few times a year, use `firefox` on the site instead.

`scripts/kombo_trains.py` is the example. From here the steps are the same, with two
differences: there is no package to review in steps 2, 3 and 5, so review our own file in the
PR, and the registry row says that the endpoint is undocumented and can change or close
without notice.

## Removing a source

Undo the five places in step 6 and the dependency from step 5, then move its registry row to
"Failing or dropped" with the reason. Keep the row: it stops the next attempt from repeating
the work.

## Re-checking a wired source

Run steps 1 and 4 against what is configured: compare the docs' flags, variable names and tool
names, and the latest version, with `.mcp.json` and the lockfile. Fix what drifted. An upgrade
is steps 2 and 3 again for the new version: read what changed and rerun the gate before
pinning it. Update "Last
checked" in the registry.
