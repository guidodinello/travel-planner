---
name: add-tool
description: "Trigger: add a data source, wire a new MCP server, replace a broken source, update or re-check a server, is there a tool for X. Docs first, then source, then one real query from this machine, then pin it and record it. Also the routine for re-checking a wired source against its current docs."
---

# Add or re-check a data source

A source here is an MCP server (or a CLI) that runs on the owner's machine with network access,
and may be handed a secret. Work from its current documentation and its published code, never
from memory of how it used to behave. Do the steps in order; stop at the first one that fails
and record the failure in the registry instead of wiring it anyway.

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

Look for: every host it talks to, where a credential is sent and whether it is logged or
written to disk, file and process access, install scripts, anything that loads `.env` or other
files from the working directory, and any option that bypasses a site's rules (robots.txt,
rate limits). If it sends data to a party the owner did not expect, or bypasses a site's rules
by default, stop.

## 3. Spike one real query

Start the pinned version outside the repo and send `initialize`, `tools/list` and one real
call. The live `tools/list` is the authority on tool and parameter names; where it differs
from the docs, trust the live list and note the difference.

Write down what came back: the signal that proves it works (for example "at least one result
with a price above zero"), how long it took, and anything it needed. A server that only works
with a rule-bypassing option does not pass.

If the spike needs a secret the owner has not supplied, say exactly which one and continue
with the wiring; the source is recorded as `unverified`.

## 4. Pin it through a lockfile

- Node: `npm install --ignore-scripts --save-exact <pkg>@<version>`, started in `.mcp.json` as
  `node ${CLAUDE_PROJECT_DIR:-.}/node_modules/<pkg>/<entry file>`.
- Python: add `<pkg>==<version>` to `pyproject.toml`, `uv lock`, started as
  `uv run --frozen --project ${CLAUDE_PROJECT_DIR:-.} <command>`.
- A vendor-hosted server needs no install: `"type": "http"` and its URL.
- Never `npx -y <pkg>` or `uvx <pkg>` in `.mcp.json`: that pins nothing below the top package.

## 5. Wire it, all five places

1. `.mcp.json`: the server entry. Secrets as `${VAR}` with no default, so a missing value
   fails that server alone. Give it only its own variables.
2. `secrets.env.example` and `secrets.op.env.example`: the variable name, if it needs one, and
   a row in the README's "Secrets" table saying where the value comes from.
3. `smoke/cases.json`: one read-only call with the signal from step 3 as its `expect` rules.
   Use `{today+N|format}` for dates.
4. `CLAUDE.md`: a row in "Which tool for which question", plus any rule the source needs.
5. `docs/tools.md`: a registry row with the pinned version, the docs links, today's date and
   the status. This is the only place those facts are written.

## 6. Verify

```bash
./run scripts/smoke.py <name>    # the new server
./run scripts/smoke.py           # everything, to see nothing else broke
uv run pytest && uv run ruff check .
```

Status is `verified` only if the smoke case passed today. Otherwise `unverified` (could not
run) or `failing` (ran and did not work), with the reason in the registry notes.

## Removing a source

Undo the five places in step 5 and the dependency from step 4, then move its registry row to
"Failing or dropped" with the reason. Keep the row: it stops the next attempt from repeating
the work.

## Re-checking a wired source

Run steps 1 and 3 against what is configured: compare the docs' flags, variable names and tool
names, and the latest version, with `.mcp.json` and the lockfile. Fix what drifted. An upgrade
is step 2 again for the new version: read what changed before pinning it. Update "Last
checked" in the registry.
