# travel-planner: project brief

## What this is

A Claude Code project for planning trips by talking to Claude in the terminal. Claude searches
flights and lodging, researches destinations, and keeps each trip organized. There is no UI and
no app: the product is this repo's MCP configuration, skills and trip files.

Booking and paying are out of scope. The owner does those by hand afterwards. The project only
searches, plans and manages.

## What matters most

Giving Claude good data. The value is in which tools are wired in and whether they return
real, current results. Planning prose is cheap; a working flight search is not.

## Decided so far

- Used through Claude Code in the terminal. No standalone app.
- One markdown file per trip under `trips/` is the source of truth. Wanderlog is the visual
  view of a trip, not the store.
- Starting tool set (each one must be verified by running it, not assumed):

| Need | Candidate | Notes |
|---|---|---|
| Flights | Kiwi.com MCP, remote at `https://mcp.kiwi.com` | Vendor-run, no key. Kiwi inventory only. |
| Flights | `fli` (github.com/punitarani/fli), Google Flights | Unofficial, reverse-engineered. Has a date-price search. |
| Lodging | `@openbnb/mcp-server-airbnb` | Unofficial, no key. Check its robots.txt behaviour and defaults. |
| Itinerary | `wanderlog-mcp` (github.com/shaikhspeare/wanderlog-mcp) | Unofficial. Auth is the owner's Wanderlog session cookie. Also has place search, guides, expenses, checklists, and an unreleased hotel search. |
| Research | Tavily MCP | Needs an API key. |
| Research | A Reddit reader that needs no Reddit API key | Several exist; pick one by reading its source. |

- Amadeus is not an option: its self-service API closed in July 2026. Skip any server that
  depends on it.
- Only Kiwi is vendor-run. Every other source can break when a site changes, so each one must
  be easy to remove or swap without touching the rest.

## Constraints

- Secrets (Tavily key, Wanderlog cookie) never go in git and are never printed. `.mcp.json`
  references environment variables; the values come from 1Password (`op run`) or a gitignored
  env file. The owner supplies the values: say exactly which ones are needed and stop there.
- Trip files hold personal data (dates, companions, budgets). The repo is public, so trip files
  are gitignored (everything under `trips/` except the template) and never pushed. Keep passport
  or document numbers out of the repo and out of trip files entirely.
- A trip site (the page with a map and family notes) may be published as a claude.ai artifact
  that anyone with the link can open: only through the `trip-site` skill, only after the owner
  approves every line its report flags, and only when the owner says so. The trip file and the
  files generated from it stay under `trips/`.
- Read each third-party MCP server's source before wiring it in: it runs on the owner's laptop
  with network access, and one of them receives a session cookie. Pin versions.
- This laptop sits behind a VPN that breaks IPv6, which makes Node/pnpm hang. If an `npx`
  server hangs on start, that is the first thing to check.

## First slice

Get the tool layer working end to end, with the smallest planning layer that proves it:

1. `.mcp.json` with the servers above, pinned, secrets by env var.
2. A repeatable smoke check: one real query per server, with the expected signal written down
   (for example: a Montevideo to Madrid flight search returns priced itineraries).
3. `CLAUDE.md` saying how Claude should work in this repo: which tool to use for which
   question, cross-check prices across the two flight sources, always give the search date
   with a price, never claim a booking.
4. A trip file template under `trips/` and one short skill that starts a new trip from it.
5. A README with setup steps, including where each secret comes from.

Not in the first slice: maps and travel times, ground transport, weather, visa rules, currency,
price tracking over time, and reading Itaú Volar miles from `~/projects/itau-volar-cli`. List
them in the README as next candidates.

## Done when

From a fresh Claude Code session in this repo, every configured server shows as connected and
the smoke check passes for each one, or a failing one is documented with the reason and what
would replace it.

## Open questions for the plan

- Does each candidate actually work today from this laptop? Spike before committing to it.
- `fli` as an MCP server or as a CLI called from Bash: which is less fragile?
- Is the dev-standards Copier template (github.com/guidodinello/dev-standards) a fit for a repo
  that is mostly config and markdown, or only once there is Python code?
