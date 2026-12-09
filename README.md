# travel-planner

A Claude Code project for planning trips by talking to Claude in the terminal. Claude searches
flights, researches destinations and keeps each trip in a markdown file. There is no app: the
product is this repo's MCP configuration, its instructions for Claude and the trip files.

It searches, plans and manages. It never books or pays.

- How Claude works here: [CLAUDE.md](CLAUDE.md)
- Why the project exists and its constraints: [docs/BRIEF.md](docs/BRIEF.md)

## This repo is public; your trips are not

Trip files hold personal data (dates, companions, budgets). `.gitignore` ignores everything
under `trips/` except `trips/_template.md`, so trip files stay on your machine and are never
pushed. Back them up yourself. Secrets are ignored the same way (see [Secrets](#secrets)).

## Sources

| Need | Server | Runs as | Status |
|---|---|---|---|
| Flights | `kiwi`: Kiwi.com's own MCP server | remote, `https://mcp.kiwi.com`, no key | Works |
| Flights | `fli`: [fli](https://github.com/punitarani/fli) 0.11.1, Google Flights, unofficial | local, Python | Works |
| Research | `tavily`: [tavily-mcp](https://github.com/tavily-ai/tavily-mcp) 0.2.22 | local, Node, needs `TAVILY_API_KEY` | **Unverified with a key** (see below) |
| Itinerary | `wanderlog`: [wanderlog-mcp](https://github.com/shaikhspeare/wanderlog-mcp) 0.3.1, unofficial | local, Node, needs `WANDERLOG_COOKIE` | **Unverified** (see below) |
| Any other page | `firefox`: a browser, added per machine | local, not in `.mcp.json` | See [Firefox fallback](#firefox-fallback) |

Only Kiwi is run by its vendor. The others can break when a site changes. Each one is
independent: see [Adding or removing a source](#adding-or-removing-a-source).

### Unverified until the secrets exist

These parts are written but have not run with real credentials. Fix them here if the first real
run shows a mistake.

- **`tavily`:** one search worked without a key (the server has a keyless mode limited to about
  one request a minute). The configuration with `TAVILY_API_KEY`, and its smoke case, have not
  run.
- **`wanderlog`:** the server exits at startup without a valid cookie, so nothing was run: not
  the connection, not its smoke case (`wanderlog_list_trips`), not any tool. Its source was
  read: the cookie is sent only to `wanderlog.com`.
- **Reddit through Tavily** (`include_domains: ["reddit.com"]`): not run.
- **The `new-trip` skill:** not run end to end in a fresh session.

### Sources that do not work (checked 2026-12-09)

| Source | Why it fails | What replaces it |
|---|---|---|
| Airbnb, `@openbnb/mcp-server-airbnb` 0.4.0 | The server checks Airbnb's robots.txt and refuses every call. Search really is disallowed by robots.txt (`Disallow: /s/*/*`). Listing pages are allowed, but the server passes a path where its robots library needs a full URL, gets no verdict and treats that as "disallowed". The only way to make it answer is its ignore-robots option, which this project does not use. | `tavily_search` for lodging ideas, then the listing in a browser. |
| Reddit without an API key | Reddit closed logged-out access to its JSON and RSS endpoints in November 2026 and stopped accepting new API applications. Every keyless reader tried returned 403 or 404. | `tavily_search` with `include_domains: ["reddit.com"]`. Not tested yet: it needs the Tavily key. |
| Wanderlog hotel search | Not released; not in `wanderlog-mcp` 0.3.1. | None yet. |
| Amadeus | Its self-service API closed in July 2026. | The two flight sources above. |

## Setup

Requirements: Node 22 or newer, [uv](https://docs.astral.sh/uv/), Claude Code.

```bash
npm ci --ignore-scripts     # the Node servers, from package-lock.json
uv sync --frozen            # fli, from uv.lock
cp secrets.env.example secrets.env    # then fill it in, see "Secrets"
./run scripts/smoke.py      # one real query per server
./run claude                # start Claude Code with the secrets loaded
```

The first time, Claude Code asks you to approve the servers in `.mcp.json`. After that,
`./run claude mcp list` shows each one's connection status.

Servers are installed from lockfiles instead of `npx -y <package>`, so every dependency is
pinned with a hash and no server downloads code when a session starts. If a Node tool hangs on
a network that breaks IPv6, that is the first thing to check.

## Secrets

Two values, supplied by you. They are never committed and Claude is told never to read them.

| Variable | What it is | Where to get it |
|---|---|---|
| `TAVILY_API_KEY` | Tavily API key | [app.tavily.com](https://app.tavily.com) |
| `WANDERLOG_COOKIE` | Your Wanderlog session cookie. It gives full access to your Wanderlog account. | Log in to wanderlog.com, open the browser's DevTools, Application, Cookies, `wanderlog.com`, and copy the value of `connect.sid` (it starts with `s%3A`) |

`.mcp.json` only references the variables. `./run <command>` puts the values in the command's
environment, from the first of these that exists:

1. `secrets.op.env` with the 1Password CLI installed: one `op://` reference per line, resolved
   by `op run`. Start from `secrets.op.env.example`.
2. `secrets.env`: plain `KEY=VALUE` lines. Start from `secrets.env.example`.

Do not name the file `.env`: `tavily-mcp` loads `.env` from the working directory and would
receive the Wanderlog cookie too.

A server whose variable is missing fails on its own; the others keep working. When Wanderlog
logs you out, the cookie changes: copy the new one.

## Smoke check

```bash
./run scripts/smoke.py            # every configured server
./run scripts/smoke.py kiwi fli   # only these
```

It starts each server exactly as `.mcp.json` configures it, sends the one call that
`smoke/cases.json` holds for it, and checks the expected signal (for example: a Montevideo to
Madrid search returns at least one itinerary with a price above zero). It exits non-zero if any
server fails, and a configured server with no case counts as a failure.

It calls the real services, so it runs on your machine only, never in CI. CI runs the unit tests
for the script's own logic (`uv run pytest`).

## Firefox fallback

For pages no server covers (a lodging search page, a forum thread), Claude can drive a real
browser through Mozilla's [Firefox MCP](https://github.com/mozilla/firefox-mcp). It is added
at local scope, in your own Claude config, because it carries a path on your machine; it is
not in `.mcp.json`:

```bash
claude mcp add -s local firefox -- npx -y @mozilla/firefox-mcp@0.11.1 \
  --profile-path <path to a new, dedicated Firefox profile> --tool-preset slim
```

- Give it a brand-new profile directory used for nothing else. Never your main profile: the
  server controls everything that profile is signed in to.
- Claude is told never to sign in, enter payment details or submit a booking form with it
  (see `CLAUDE.md`).
- Restart Claude Code after adding it.
- The smoke check only covers the servers in `.mcp.json`, so `firefox` is outside it. Check it
  with `claude mcp get firefox`.
- Unlike the other servers, it is started with `npx`, so it is pinned by version only.

## Adding or removing a source

A source is four things. Remove or replace all four and nothing else changes:

1. Its entry in `.mcp.json`.
2. Its dependency in `package.json` or `pyproject.toml` (then refresh the lockfile).
3. Its case in `smoke/cases.json`.
4. Its row in `CLAUDE.md` and in the table above.

Before adding one: read its source (it runs on your machine with network access), pin an exact
version, and run the smoke check.

**Updating a server is the same decision as adding it.** Dependabot opens pull requests for new
versions; read what changed in the server before merging one. `npm audit` currently reports
issues in the HTTP transport code of the MCP SDK these servers bundle; they run over stdio here,
which does not use that code.

## Next candidates

Not built yet: maps and travel times, ground transport, weather, visa rules, currency
conversion, price tracking over time, reading airline miles balances, a working lodging search.
