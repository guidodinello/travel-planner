# travel-planner

Plan trips by conversation: search flights, research destinations, keep each trip organized.
This project searches, plans and manages. It never books or pays; the owner does that by hand.

Setup, secrets and the list of sources that do not work are in [README.md](README.md).
The project's goals and constraints are in [docs/BRIEF.md](docs/BRIEF.md).

## Which tool for which question

| Question | Tool | Notes |
|---|---|---|
| Flights on a date | `kiwi` `search-flight` **and** `fli` `search_flights` | Always both. See "Prices". |
| Cheapest dates in a range | `fli` `search_dates` | Then confirm the best dates on `kiwi`. |
| Where can I fly from X on a budget | `fli` `search_explore` | |
| Airport codes | `fli` `find_airports` | `fli` takes IATA codes (MVD, MAD). `kiwi` takes city names or codes. |
| Destination research, opening hours, events, lodging ideas | `tavily` `tavily_search`, `tavily_extract` | Give the source URL with every fact. |
| What travellers say (Reddit) | `tavily_search` with `include_domains: ["reddit.com"]` | No direct Reddit reader works. See README. |
| Places, guides, the visual itinerary | `wanderlog` | Read tools freely. Write tools only as described below. |

`kiwi` dates are `dd/mm/yyyy`. `fli` dates are `yyyy-mm-dd`.

If a tool fails, say which tool failed and with what error, then continue with the others.
Never fill the gap with a price or fact from memory.

## Prices

- Cross-check every flight on both sources before recommending it. Report both prices. If they
  differ by more than about 10%, say so and say why if the results show it (different airline,
  baggage, a self-transfer itinerary on Kiwi).
- Every price is written with its source, currency and search date:
  `664 USD (Google Flights via fli, searched 2026-12-09)`. In a trip file too.
- A price is what a search returned at that moment. Never present it as a quote or a guarantee.
- Compare like for like: the same baggage and cabin. Kiwi results list baggage per itinerary.

## Never

- Never say or imply that something is booked, reserved, held or paid. Hand over the booking
  link and stop.
- Never call `kiwi` `feedback-to-devs`. It posts text to a third party.
- Never pass `ignoreRobotsText`, `--ignore-robots-txt` or any option that bypasses a site's
  robots.txt, on any server.
- Never read, print or copy `secrets.env`, `secrets.op.env`, or the values of `TAVILY_API_KEY`
  and `WANDERLOG_COOKIE`. If a server reports a missing or expired secret, tell the owner which
  variable and stop.
- Never write passport, ID or other document numbers, card numbers or dates of birth anywhere in
  this repo. If the owner pastes one, do not copy it into a file.
- Never add or change an MCP server without reading its source first and adding a case to
  `smoke/cases.json`.

## Trip files

- One markdown file per trip under `trips/`, named `<yyyy-mm>-<destination>.md`. It is the source
  of truth. Start one with the `new-trip` skill.
- **This repo is public and trip files are personal data.** `.gitignore` ignores everything under
  `trips/` except `_template.md`. Never force-add a trip file, never move one outside `trips/`,
  and never copy trip details (dates, companions, budgets, addresses) into a tracked file, a
  commit message, a pull request or an issue.
- Record decisions and the options considered, each with its price line as above. Keep rejected
  options with the reason: they answer "why not X" later.
- Wanderlog is a view of the trip, not the store. Write to it (create a trip, add or remove
  places, notes, expenses) only when the owner asks to sync, and only what the trip file already
  says. After a sync, put the Wanderlog link in the trip file.

## Checking the tools

`./run scripts/smoke.py` runs one real query per configured server and exits non-zero if any
fails. Run it when a tool misbehaves, before blaming the query.
