# Source registry

The one list of data sources this project uses, tried or dropped. Nothing else in the repo
repeats these facts: `README.md` and `CLAUDE.md` link here.

How a source behaves is decided by its live tool list (`tools/list`) and the docs linked below,
not by this table and not by memory. This table records only what was pinned, where the docs
are, when they were last compared with the configuration, and whether it works.

**Status:** `verified` = its smoke case passed from the owner's machine on the date checked.
`unverified` = configured, never run with real credentials. `failing` = tried and does not
work; kept here so nobody retries it blind. `candidate` = passed the security gate, not wired
yet.

**Gate:** the result of the security gate (below). `vendor-hosted` = the vendor runs it, no code
of it runs here, so there is nothing to sandbox.

**Robots ignored:** whether the source is run with a site's robots.txt ignored. The rule for
that is in `CLAUDE.md`, "Sites' robots.txt".

**Enabled:** every source below is in `.mcp.json`. `off` means its name is listed under
`disabledMcpjsonServers` in `.claude/settings.json`, so Claude Code does not start it; delete
the name from that list to switch it on. Which one is on in a category is decided by the
measured comparison in `docs/eval/`.

To add a source or re-check one, use the `add-tool` skill (`.claude/skills/add-tool/SKILL.md`).

## In use

| Name | For | Pinned | Docs | Last checked | Status | Gate | Robots ignored | Enabled | Measured |
|---|---|---|---|---|---|---|---|---|---|
| `skiplagged` | Flights (also hotels and cars, not used yet) | Vendor-hosted at `https://mcp.skiplagged.com/mcp`, no version | None reachable: `skiplagged.com` refuses automated fetches (403). The live tool list is the reference. | 2026-12-09 | verified | vendor-hosted | no | on | [Flights](eval/flights.md): 1st of 3 |
| `kiwi` | Flights, Kiwi.com inventory | Vendor-hosted at `https://mcp.kiwi.com`, no version | [Kiwi.com announcement](https://www.kiwi.com/stories/kiwi-mcp-connector/), [server README](https://github.com/alpic-ai/kiwi-mcp-server-public) | 2026-12-09 | verified | vendor-hosted | no | on | [Flights](eval/flights.md): 2nd of 3 |
| `fli` | Flights, Google Flights (unofficial) | PyPI `flights[mcp]` 0.11.1 (latest) in `uv.lock` | [MCP guide](https://punitarani.github.io/fli/guides/mcp/), [repo](https://github.com/punitarani/fli) | 2026-12-09 | verified | pass, with two settings | no | on | [Flights](eval/flights.md): 3rd of 3, kept on as the independent cross-check |
| `tavily` | Web research | npm `tavily-mcp` 0.2.22 (latest) in `package-lock.json` | [Tavily MCP docs](https://docs.tavily.com/documentation/mcp), [repo](https://github.com/tavily-ai/tavily-mcp) | 2026-12-09 | unverified | pass, with one condition | no | on | not compared |
| `wanderlog` | Itinerary view (unofficial) | npm `wanderlog-mcp` 0.3.1 (latest) in `package-lock.json` | [repo README](https://github.com/shaikhspeare/wanderlog-mcp) | 2026-12-09 | unverified | pass, signed-out path only | no | on | not compared |
| `firefox` | Fallback browser for pages no server covers | npm `@mozilla/firefox-mcp` 0.11.1, by `npx` in the owner's local Claude config (0.11.2 is the latest) | [repo README](https://github.com/mozilla/firefox-mcp) | 2026-12-09 | unverified | not run | no | owner's config | not compared |

Notes from the last check:

- **`skiplagged`:** 15 tools in the live list; this project uses `sk_flights_search`,
  `sk_flex_departure_calendar`, `sk_destinations_anywhere` and `sk_resolve_iata`, each called
  once successfully. It returns hidden-city fares unless `includeHiddenCity` is false. It
  answers "too many requests" after a couple of searches in a row, with the seconds to wait.
  In one answer, 8 of 20 itineraries were sourced from Kiwi, so it is not fully independent of
  `kiwi`. No official docs page could be read, so its terms of use and limits are not known beyond what the server answers.
- **Flights comparison, 2026-12-09:** Skiplagged had the lowest price on 3.5 of 5 questions,
  Kiwi on 1, `fli` on 0.5, and `fli` returned nothing for the hard route. `fli` ranked third of
  three but stays on by the owner's decision (2026-12-09): Skiplagged resells part of Kiwi's
  inventory, and `fli` is the only source of Google Flights prices, which include airline-direct
  fares the other two may not have.
- **`kiwi`:** the docs list one tool, `search-flight`; the live server also offers
  `feedback-to-devs`, which this project never calls. Dates are `dd/mm/yyyy` per the live tool
  description.
- **`fli`:** the docs install plain `flights`; the MCP entry point needs the `mcp` extra, which
  is what is pinned. The repo README says `get_booking_options` is unavailable and that bag,
  emissions and basic-economy filters are not supported.
- **`tavily`:** unverified with a key. One keyless search worked; keyless mode allows about one
  request a minute. Tool names use underscores in the live list (`tavily_search`); the repo
  README still writes them with hyphens. Tavily also hosts a remote server with OAuth sign-in
  (`https://mcp.tavily.com/mcp`), which would need no key stored locally; not used here.
- **`wanderlog`:** unverified: it exits at startup without a valid `WANDERLOG_COOKIE`, so
  neither the connection nor any tool has run. Its hotel search is not in a released version.
- **`firefox`:** not in `.mcp.json` and outside the smoke check. Configured by the owner; not
  exercised from this project yet, and not put through the gate.
- **Reddit through `tavily`** (`include_domains: ["reddit.com"]`; the parameter is in the live
  schema): not run, it needs the key.
- **The `new-trip` skill** has not been run end to end in a fresh session.

## Candidates

| Name | For | Version | Docs | Last checked | Gate | Robots ignored |
|---|---|---|---|---|---|---|
| Airbnb, `@openbnb/mcp-server-airbnb` | Lodging | 0.4.0, published 2026-12-08 | [repo](https://github.com/openbnb-org/mcp-server-airbnb) | 2026-12-09 | pass, with one setting | yes: it answers nothing otherwise |

Airbnb comes back as a candidate now that robots.txt may be ignored. It is not wired yet: the
lodging comparison decides that.

## Security gate

Every source whose code runs on the owner's machine goes through this before it is wired, and
again for every new version. The steps are in the `add-tool` skill. In short: read the
published package, then run it for the first time inside a sandbox (`scripts/gate_run.py`):
no home directory, no secrets, an empty environment, every connection and file request
recorded. It fails if it reaches a host it does not declare, goes through someone else's
gateway, phones home, or asks for files it has no need for.

What the gate cannot see: what is sent inside an encrypted connection to a declared host.

Results, 2026-12-09. The three wired packages were installed from this repo's lockfiles, so
what was judged is what runs.

| Source | Verdict | Hosts reached | What was found |
|---|---|---|---|
| `fli` (`flights` 0.11.1) | pass, with two settings | `www.google.com` | As shipped it failed: its server framework (FastMCP) asked `pypi.org` for its newest version at every start and wrote a cache file in the home directory, and it loaded a `.env` from the working directory. `FASTMCP_CHECK_FOR_UPDATES=off` and `FASTMCP_ENV_FILE=/dev/null` in `.mcp.json` stop both; with them the run was clean. |
| `tavily` (`tavily-mcp` 0.2.22) | pass, with one condition | `api.tavily.com` | It loads a `.env` from the working directory and this cannot be switched off. Condition: no `.env` in the repo root. `./run` refuses to start if one exists, and the secrets file is named `secrets.env` for this reason. |
| `wanderlog` (`wanderlog-mcp` 0.3.1) | pass, signed-out path only | `wanderlog.com` | Run with a made-up cookie: it sent it to `wanderlog.com` only and reported that sign-in is needed. What it does once signed in has been read in its source, not observed. |
| Airbnb (`@openbnb/mcp-server-airbnb` 0.4.0) | pass, with one setting | `www.airbnb.com` | As shipped it failed: since 0.4.0 it sends the search location to two geocoding services, `photon.komoot.io` and `nominatim.openstreetmap.org`, before asking Airbnb. Its documented `DISABLE_GEOCODING=true` stops that; with it the run reached Airbnb only and one search returned listings. The version is one day old, which is little time for a problem to be noticed. |

Static review, same date:

| Source | Publisher and age | Published package versus repository | Install scripts, child processes, dynamic code |
|---|---|---|---|
| `flights` 0.11.1 | PyPI, first release 2025-01, 15 releases | PyPI provenance attestation present | None found. Reads `FLI_TIMEOUT`, `FLI_SOCS_COOKIE`. Its command-line tool (not used here) writes error logs under `~/.fli/logs`. 73 packages in its tree. |
| `tavily-mcp` 0.2.22 | npm, four maintainers, first release 2025-01 | No provenance attestation. Ships one compiled file of 951 readable lines; that file was read. | None. Reads `TAVILY_API_KEY`, `DEFAULT_PARAMETERS`, `TAVILY_HUMAN_ID`. |
| `wanderlog-mcp` 0.3.1 | npm, one maintainer, first release 2026-04, four releases | No provenance attestation. Ships 33 compiled files, 3,934 readable lines, not minified; read. | None. Reads `WANDERLOG_COOKIE` and three optional overrides of the Wanderlog address; leave those unset. |
| `@openbnb/mcp-server-airbnb` 0.4.0 | npm, one maintainer, first release 2025-03 | Provenance attestation present (built from its repository by CI) | None. Reads `IGNORE_ROBOTS_TXT`, `DISABLE_GEOCODING`. |

All 131 Node packages in `package-lock.json` have valid registry signatures (`npm audit
signatures`); no package in the tree has an install script, and installs run with
`--ignore-scripts` anyway.

## Failing or dropped

| Name | Tried | Docs | Last checked | Why |
|---|---|---|---|---|
| `reddit-keyless-mcp` | 0.1.0 | [npm](https://www.npmjs.com/package/reddit-keyless-mcp) | 2026-12-09 | Reads Reddit's RSS, which Reddit closed to logged-out clients in November 2026: 404. |
| `reddit-mcp-buddy` | 1.4.1 | [repo](https://github.com/karanb192/reddit-mcp-buddy) | 2026-12-09 | Needs approved Reddit API credentials; Reddit stopped accepting new applications. |
| `@mrfentmen/reddit-mcp` | 1.1.0 | [npm](https://www.npmjs.com/package/@mrfentmen/reddit-mcp) | 2026-12-09 | Its executable does not start, and the Arctic Shift archive it reads answered 422 on two of three requests. |
| `@pipeworx/mcp-reddit` | 0.2.1, by reading | [npm](https://www.npmjs.com/package/@pipeworx/mcp-reddit) | 2026-12-09 | Gate: fail. Sends every request through a third-party gateway. Not run. |
| Amadeus-based servers | none | | 2026-12-09 | Amadeus closed its self-service API in July 2026. |

What stands in for them: `tavily_search` for lodging ideas and for Reddit threads, then the
`firefox` fallback for a page that needs a real browser.
