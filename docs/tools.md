# Source registry

The one list of data sources this project uses, tried or dropped. Nothing else in the repo
repeats these facts: `README.md` and `CLAUDE.md` link here.

How a source behaves is decided by its live tool list (`tools/list`) and the docs linked below,
not by this table and not by memory. This table records only what was pinned, where the docs
are, when they were last compared with the configuration, and whether it works.

**Status:** `verified` = its smoke case passed from the owner's machine on the date checked.
`unverified` = configured, never run with real credentials. `failing` = tried and does not
work; kept here so nobody retries it blind.

To add a source or re-check one, use the `add-tool` skill (`.claude/skills/add-tool/SKILL.md`).

## In use

| Name | For | Pinned | Docs | Last checked | Status |
|---|---|---|---|---|---|
| `kiwi` | Flights, Kiwi.com inventory | Vendor-hosted at `https://mcp.kiwi.com`, no version | [Kiwi.com announcement](https://www.kiwi.com/stories/kiwi-mcp-connector/), [server README](https://github.com/alpic-ai/kiwi-mcp-server-public) | 2026-12-09 | verified |
| `fli` | Flights, Google Flights (unofficial) | PyPI `flights[mcp]` 0.11.1 (latest) in `uv.lock` | [MCP guide](https://punitarani.github.io/fli/guides/mcp/), [repo](https://github.com/punitarani/fli) | 2026-12-09 | verified |
| `tavily` | Web research | npm `tavily-mcp` 0.2.22 (latest) in `package-lock.json` | [Tavily MCP docs](https://docs.tavily.com/documentation/mcp), [repo](https://github.com/tavily-ai/tavily-mcp) | 2026-12-09 | unverified |
| `wanderlog` | Itinerary view (unofficial) | npm `wanderlog-mcp` 0.3.1 (latest) in `package-lock.json` | [repo README](https://github.com/shaikhspeare/wanderlog-mcp) | 2026-12-09 | unverified |
| `firefox` | Fallback browser for pages no server covers | npm `@mozilla/firefox-mcp` 0.11.1, by `npx` in the owner's local Claude config (0.11.2 is the latest) | [repo README](https://github.com/mozilla/firefox-mcp) | 2026-12-09 | unverified |

Notes from the last check:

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
  exercised from this project yet.
- **Reddit through `tavily`** (`include_domains: ["reddit.com"]`; the parameter is in the live
  schema): not run, it needs the key.
- **The `new-trip` skill** has not been run end to end in a fresh session.

## Failing or dropped

| Name | Tried | Docs | Last checked | Why |
|---|---|---|---|---|
| Airbnb, `@openbnb/mcp-server-airbnb` | 0.4.0 (latest), and 0.3.0 by reading | [repo](https://github.com/openbnb-org/mcp-server-airbnb) | 2026-12-09 | Refuses every call. Airbnb's robots.txt disallows search (`Disallow: /s/*/*`). It allows listing pages, but the server hands its robots library a path where a full URL is needed, gets no verdict and treats that as disallowed. Its ignore-robots option is not used in this project. |
| `reddit-keyless-mcp` | 0.1.0 | [npm](https://www.npmjs.com/package/reddit-keyless-mcp) | 2026-12-09 | Reads Reddit's RSS, which Reddit closed to logged-out clients in November 2026: 404. |
| `reddit-mcp-buddy` | 1.4.1 | [repo](https://github.com/karanb192/reddit-mcp-buddy) | 2026-12-09 | Needs approved Reddit API credentials; Reddit stopped accepting new applications. |
| `@mrfentmen/reddit-mcp` | 1.1.0 | [npm](https://www.npmjs.com/package/@mrfentmen/reddit-mcp) | 2026-12-09 | Its executable does not start, and the Arctic Shift archive it reads answered 422 on two of three requests. |
| `@pipeworx/mcp-reddit` | 0.2.1, by reading | [npm](https://www.npmjs.com/package/@pipeworx/mcp-reddit) | 2026-12-09 | Sends every request through a third-party gateway. Not run. |
| Amadeus-based servers | none | | 2026-12-09 | Amadeus closed its self-service API in July 2026. |

What stands in for them: `tavily_search` for lodging ideas and for Reddit threads, then the
`firefox` fallback for a page that needs a real browser.
