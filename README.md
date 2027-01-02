# travel-planner

A Claude Code project for planning trips by talking to Claude in the terminal. Claude searches
flights, researches destinations and keeps each trip in a markdown file. There is no app: the
product is this repo's MCP configuration, its instructions for Claude and the trip files.

It searches, plans and manages. It never books or pays.

- How Claude works here: [CLAUDE.md](CLAUDE.md)
- Every data source, its pinned version, docs and status: [docs/tools.md](docs/tools.md)
- Why the project exists and its constraints: [docs/BRIEF.md](docs/BRIEF.md)

## This repo is public; your trips are not

Trip files hold personal data (dates, companions, budgets). `.gitignore` ignores everything
under `trips/` except `trips/_template.md`, so trip files stay on your machine and are never
pushed. Back them up yourself. Secrets are ignored the same way (see [Secrets](#secrets)).
The only thing this repo publishes from a trip is a [trip site](#trip-site), and only when you
approve it. Trip details still leave your machine when you sync to Wanderlog or search for
flights, hotels and cars.

## Sources

Flights come from three servers (`skiplagged`, `kiwi`, `fli`), hotels from `skiplagged` and
`bluepillow`, tours and activities from `viator`, homes from `airbnb`, travel times and places from `osm`, ferries from `ferryhopper`, trains from
`kombo`, buses from `virail`, Reddit threads from `reddit-archive` (an independent archive, not live Reddit) and then `reddinbox` (a third-party gateway), public transport lines and times from `transitous`, Italian transport strikes from `italy-strikes`, Italian fuel prices from `italy-fuel`, car hire from `cheapcarrent`, `skiplagged` and `octotrip-cars`, weather from `open-meteo`, exchange rates from `frankfurter`, visa rules from
`easyonward`, research from `tavily`, the itinerary view from `wanderlog`, and a `firefox`
browser is the fallback for pages no server covers. Skiplagged and Kiwi are run by their
vendors; the others can break when a site changes, and each one can be removed without
touching the rest.

Public transport timetables come from [Transitous](https://transitous.org), from the public
sources listed at [transitous.org/sources](https://transitous.org/sources/), with map data ©
[OpenStreetMap contributors](https://www.openstreetmap.org/copyright). Transitous is run by
volunteers: [donate](https://transitous.org/donate/).

Which source is enabled in a category is decided by measurement, not by reading: see
[Comparing sources](#comparing-sources).

The [source registry](docs/tools.md) is the one place that says which version is pinned, where
its docs are, when it was last checked and whether it works. It also lists what was tried and
dropped (the Reddit servers: no API key, and new API access closed on 2026-10-31) and why, and
each source's security gate verdict. The Reddit investigation, and why Reddit is read from an
archive and a third-party gateway, are in [docs/reddit.md](docs/reddit.md).

**Not yet verified:** the `new-trip` skill has not run end to end. The registry has the
details. If the first real run shows a mistake, fix it there and in the configuration.

## Setup

Requirements: Node 22 or newer, [uv](https://docs.astral.sh/uv/), Claude Code. The Python side
needs Python 3.14 or newer; `.python-version` pins 3.14, and uv downloads it if the machine
has none (unless its downloads are switched off: then run `uv python install 3.14`).

```bash
npm ci --ignore-scripts     # the Node servers, from package-lock.json
uv sync --frozen            # fli and the dev tools, from uv.lock
cp secrets.env.example secrets.env    # then fill it in, see "Secrets"
./run scripts/smoke.py      # one real query per server
./run claude                # start Claude Code with the secrets loaded
```

The first time, Claude Code asks you to approve the servers in `.mcp.json`. After that,
`./run claude mcp list` shows each one's connection status.

`npm ci` also installs `world-atlas`, Natural Earth's map data as TopoJSON: data files only, no
server. `scripts/trip_site.py` draws the trip site's maps from it; its pin and licence are in
the registry, [docs/tools.md](docs/tools.md), "Data packages". It also links
`vendor/domutils-compat`, a two-line local package that keeps `airbnb` working on a patched `domutils`:
see "Dependency overrides" there.

Servers are installed from lockfiles instead of `npx -y <package>`, so every dependency is
pinned with a hash and no server downloads code when a session starts. If a Node tool hangs on
a network that breaks IPv6, that is the first thing to check.

## Secrets

Two values and four optional ones, supplied by you. They are never committed and Claude is told never to read them.

| Variable | What it is | Where to get it |
|---|---|---|
| `TAVILY_API_KEY` | Tavily API key | [app.tavily.com](https://app.tavily.com) |
| `WANDERLOG_COOKIE` | Your Wanderlog session cookie. It gives full access to your Wanderlog account. | Log in to wanderlog.com, open the browser's DevTools, Application (Storage in Firefox), Cookies, `wanderlog.com`, and copy the value of `connect.sid` (it starts with `s%3A`) |
| `GOOGLE_MAPS_API_KEY` | Optional. A Google Maps API key, for the `google-maps` server, which is switched off. | A [Maps Demo Key](https://developers.google.com/maps/demo-key) is free (personal Google account, 100 requests a day) but its [terms](https://cloud.google.com/terms/maps-platform/demo-project-terms) allow evaluation and testing only: enough for `scripts/evaluate.py maps` and the smoke check. To switch the server on for trip planning, use a key from a billed project (it has a free monthly allowance). Either way Google does not allow its Maps content to be stored: `CLAUDE.md`, "Google Maps". |
| `APIFY_API_TOKEN` | Optional. An Apify API token, for the `apify-trains` server, the second train source. Every search spends Apify credit (about 0.05 to 0.10 USD), and so does every smoke check. | [Apify Console, API tokens](https://docs.apify.com/platform/integrations/api#api-token): Apify has a free plan with no card. |
| `BLUEPILLOW_API_KEY` | Optional, for the `bluepillow` server, a hotel source: an anonymous Blue Pillow key. Free, no account, it does not expire. `.mcp.json` sends it as a header, never as a tool argument. | `curl -X POST https://api.b2a.bluepillow.com/v1/keys -H "Content-Type: application/json" -d '{"agent":"mcp-client"}'` and copy `key` from the answer ([docs](https://b2a.bluepillow.com/docs/api/keys/)). The label is stored with the key: keep your name and this project out of it. Blue Pillow counts searches and booking-link clicks per key. |
| `REDDINBOX_API_KEY` | Optional. A Reddinbox API key (`rdb_...`), for the `reddinbox` server, the second Reddit source. Its free trial has 200,000 tokens a month, shared with the account's web chat. Reddinbox keeps the searches and may train its models on them. | You create the key at [reddinbox.com](https://reddinbox.com/dashboard/settings?tab=api-keys) and type it in yourself. Stay on the free trial: no source here is paid for. |

`.mcp.json` only references the variables. `./run <command>` puts the values in the command's
environment, from the first of these that exists:

1. `secrets.op.env` with the 1Password CLI installed: one `op://` reference per line, resolved
   by `op run`. Start from `secrets.op.env.example`.
2. `secrets.env`: plain `KEY=VALUE` lines. Start from `secrets.env.example`.

Do not name the file `.env`: `tavily-mcp` loads `.env` from the working directory and would
receive the Wanderlog cookie too.

A server whose variable is missing does not start; the others keep working, and the smoke
check reports it as `SKIP`. When Wanderlog
logs you out, the cookie changes: copy the new one.

## Smoke check

```bash
./run scripts/smoke.py            # every server in .mcp.json
./run scripts/smoke.py kiwi skiplagged   # only these
```

It starts each server exactly as `.mcp.json` configures it, sends the one call that
`smoke/cases.json` holds for it, and checks the expected signal (for example: a Montevideo to
Madrid search returns at least one itinerary with a price above zero). It exits non-zero if any
server fails, and a configured server with no case counts as a failure.

Each server ends as `PASS`, `FAIL` or `SKIP`. `SKIP` means "not checked", in two situations
only: the server's secret is not set (the line names the variable), or the server needs an
OAuth sign-in the script cannot do, its case says so, and the endpoint answered 401 as expected.
A skip does not fail the run. A server that should ask for a sign-in and no longer does fails.

It calls the real services, so it runs on your machine only, never in CI. CI runs lint and the
unit tests for the script's own logic (`uv run pytest`).

## Comparing sources

```bash
./run scripts/evaluate.py flights            # three runs of every question on every source
./run scripts/evaluate.py flights --runs 1   # a quick look
./run scripts/evaluate.py lodging            # hotel sources
./run scripts/evaluate.py homes --runs 1     # home sources, on the lodging questions
./run scripts/evaluate.py maps               # travel times and a place lookup
./run scripts/evaluate.py ferries
./run scripts/evaluate.py rail-bus
./run scripts/evaluate.py trains             # trains only, with a price
./run scripts/evaluate.py cars               # car hire
./run scripts/evaluate.py weather
./run scripts/evaluate.py currency
./run scripts/evaluate.py visas
```

Each category has a fixed set of questions (`eval/questions/<category>.json`: generic routes,
relative dates, no personal data) and a description of how each source is asked
(`eval/sources/<category>.json`). The script asks every source the same questions, one call at
a time, and records the number of results, the lowest price, the latency and the failures. It
writes the raw numbers to `eval/results/` and the table to `docs/eval/<category>.md`.

The ranking rule is fixed in the script before any run: enough questions answered, then
questions with results, then lowest price, then vendor-run before unofficial, then latency.
Like the smoke check, it calls real services and never runs in CI.

An unknown key in a source, a question or a smoke case stops the run before any call. So do an
unknown category or `--only` name and, in the evaluation files, a private flag out of place, a
price key next to `values`, and a name under `values`, `expect`, `by_kind` or `translate` that
the questions or the sources do not share. A new key or question field is added to the lists
at the top of `scripts/evaluate.py` or `scripts/smoke.py`, and a new key of a `then` step to
`STEP_KEYS` in `scripts/mcpclient.py`.

A category without prices (maps, weather, currency, visas) is answered with a reading:
minutes, coordinates, a temperature, a rate, or what a passport needs. Each of its questions
fixes beforehand the range a right answer falls in, or the few answers that are right; any
other answer does not count as a result.

Lodging prices are compared per night. A source run with robots.txt ignored, or one that
spends the owner's credit on every search (`apify-trains`), is capped to one run per question.
A source that starts a job and answers with where its results are is followed to them. A
source that prices in a currency it picks from the connection's location has its results counted and no price recorded. A source that mixes kinds of result
(trains with buses) is read at one kind only. Prices in different currencies are not
compared: the lowest-price point is decided among the sources that share the currency most
of them use.

Every source stays in `.mcp.json`. The ones that did not win are switched off in
`.claude/settings.json` under `disabledMcpjsonServers`; remove a name from that list to switch
it on. Some sources are on although they did not win, such as `fli` on flights and `bluepillow`
on hotels: `CLAUDE.md` lists the exceptions, with who decided each and why.
Skiplagged's car search is routed next to the car hire winner although it ranked third: it
prices in USD only, so the comparison could not rank its prices (the registry says why).
A source that needs a sign-in or a key nobody supplied is left out of the comparison. The smoke check and the comparison still run them, so their status stays known.

## Firefox fallback

For pages no server covers (a lodging search page, a forum thread), Claude can drive a real
browser through Mozilla's Firefox MCP. It is added at local scope, in your own Claude config,
because it carries a path on your machine; it is not in `.mcp.json`.

It passed the security gate only with the settings below (the verdict is in the
[registry](docs/tools.md#security-gate)). First put Mozilla's geckodriver on your `PATH`, checked
against the digest GitHub lists for the release, so that nothing is downloaded at run time:

```bash
d=$(mktemp -d) && cd "$d"
gh release download v0.37.1 -R mozilla/geckodriver -p 'geckodriver-v0.37.1-linux64.tar.gz'
gh api repos/mozilla/geckodriver/releases/tags/v0.37.1 \
  --jq '.assets[] | select(.name == "geckodriver-v0.37.1-linux64.tar.gz") | .digest'
sha256sum geckodriver-v0.37.1-linux64.tar.gz    # must match the digest above
tar xzf geckodriver-v0.37.1-linux64.tar.gz && install -m 755 geckodriver ~/.local/bin/
```

Then add the server:

```bash
claude mcp add -s local firefox \
  -e SE_AVOID_STATS=true -e SE_OFFLINE=true -e NODE_ENV=production \
  -- npx -y @mozilla/firefox-mcp@0.11.2 \
  --profile-path <path to a new, dedicated Firefox profile> --tool-preset slim
```

- `SE_AVOID_STATS=true` stops Selenium Manager, which the server uses to find geckodriver, from
  sending usage statistics to `plausible.io`. `SE_OFFLINE=true` stops it downloading geckodriver
  and checking versions online; it then uses the one on your `PATH`. `NODE_ENV=production`
  keeps the server from loading a `.env` file.

- Give it a brand-new profile directory used for nothing else. Never your main profile: the
  server controls everything that profile is signed in to.
- Claude is told never to sign in, enter payment details or submit a booking form with it
  (see `CLAUDE.md`).
- Restart Claude Code after adding it.
- The smoke check only covers the servers in `.mcp.json`, so `firefox` is outside it. Check it
  with `claude mcp get firefox`.
- Unlike the other servers, it is started with `npx`, so it is pinned by version only.

## Security gate

Most of these servers are other people's code running on your machine, some of it holding a
secret. Before one is wired, and again for each new version, it goes through a gate: its
published package is read, then it runs for the first time inside a sandbox with no home
directory, no secrets and an empty environment, while every connection and file request is
recorded. The steps are in the `add-tool` skill; the verdict for each source is in the
[registry](docs/tools.md#security-gate).

```bash
scripts/sandbox.sh --dir <staged dir> -- <command>      # run anything in the sandbox
scripts/gate_run.py --dir <staged dir> --allow-host <host> --tool <tool> -- <server command>
scripts/gate_trace.py <recording> --allow-host <host>   # read a recording again
```

It needs Linux with `bwrap` (bubblewrap) and `strace` 5.9 or later; nothing else, and no root. The sandbox
is for the first run of a source, not for daily use: the servers in `.mcp.json` start directly.

`./run` refuses to start while a file named `.env` exists in this directory, because two of the
servers load a file with that name.

## Adding, removing or updating a source

Follow the `add-tool` skill ([.claude/skills/add-tool/SKILL.md](.claude/skills/add-tool/SKILL.md)),
or ask Claude to "add a data source". In short: read the current docs and the published source,
pass the security gate, run one real query, pin it through a lockfile, then wire it in `.mcp.json`, `smoke/cases.json`,
`CLAUDE.md` and the registry.

**Updating a server is the same decision as adding it.** Dependabot opens pull requests for new
versions; read what changed in the server before merging one. `npm audit` currently reports
issues in the HTTP transport code of the MCP SDK these servers bundle; they run over stdio here,
which does not use that code.

## Trip page

`scripts/trip_page.py trips/<trip>.md` writes `trips/<trip>.html`: one page in Spanish for
people who will read the trip on a phone, to send as a file. It is self-contained (inline CSS
and icons, no script) and loads nothing from the network, so it opens offline and prints to
PDF. It leaves out anything that looks like a document number, payment details, a booking
reference or a street address, and prints what it left out. In a session, ask for the trip
page: the `trip-page` skill prepares the trip file and runs it. To see one without a trip of
your own:

```bash
scripts/trip_page.py tests/fixtures/trip-page/2027-03-lisboa.md --out /tmp/lisboa.html
```

## Trip site

`scripts/trip_site.py trips/<trip>.md` writes `trips/<trip>.site.html`: a page with a map of the
route, the flights on a globe, the day by day, the prices, what is decided and what is not,
votes on what is still open, and notes the family leaves (`--json` writes only
`trips/<trip>.site.json`, the data it is drawn from). It reads the trip file's `## Page` section (`trips/_template.md` describes it) and, if
they exist, `trips/<trip>.notes.json` and `trips/<trip>.votes.json`, the copies of the family's
notes and votes. The same privacy rules as the trip page leave things out, and its report flags
travellers' names and private words that would show, and quotes every copied note and vote comment
for you to approve.

It is meant to be published as a claude.ai artifact that anyone with the link can open. In a
session, ask for the trip site: the `trip-site` skill fills `## Page`, runs the script, goes
through the report with you, shows you the page, and publishes it only when you say so, after
`scripts/trip_site.py trips/<trip>.md --check` confirms that the page matches its sources (a
comment you turned down stays on the old page until the script runs again). Readers
signed in with write access can save notes and vote on the page; everyone else sends both by
WhatsApp. Signed-in readers see who wrote each live note and cast each live vote (the claude.ai
profile name); signed-out readers see no names, and votes only as counts and comments. A vote is
an opinion: it books and decides nothing. Live notes and vote comments are shown as written: only
the copies built into the page are screened. To see one without a trip of your own:

```bash
scripts/trip_site.py tests/fixtures/trip-page/2027-03-lisboa-site.md \
  --out /tmp/lisboa.json --html-out /tmp/lisboa.html
```

The page is one HTML file, `scripts/trip_site.html`, with the trip's JSON put into it. It loads
nothing from the network but Google Fonts: the stylesheet from `fonts.googleapis.com` and the
font files from `fonts.gstatic.com`. It has no Content-Security-Policy:
one could not be tested against what the artifact host adds to the page.

## Wanderlog sync

`scripts/wanderlog_sync.py trips/<trip>.md` shows, without sending anything, the calls that
would create a confirmed trip in your Wanderlog account: the trip, a place for each day item
with a `place:` line, a hotel for a `lodging` item with one, and a note for everything else
(Wanderlog's server cannot create flights or transfers). `./run scripts/wanderlog_sync.py
trips/<trip>.md --apply` sends them: the first run creates the trip and stops so you can
check where Wanderlog placed it, the second shows the place each name matched and stops,
and the third adds the items. It keeps
`trips/<trip>.wanderlog.json` so a repeat sends nothing twice. It only adds, and no tool
can delete a Wanderlog trip: that is done by hand. In a session, ask to sync the trip to
Wanderlog: the `wanderlog-sync` skill runs it and waits for your yes after the preview.

## Development

```bash
uv run ruff format . && uv run ruff check .
uv run pyright
uv run pytest
uv run pre-commit install    # once per clone
```

CI, Dependabot and the pre-commit configuration come from the
[dev-standards](https://github.com/guidodinello/dev-standards) template
(`.copier-answers.yml` records the template version).

The repo is registered with dev-standards and `main` has its ruleset (applied 2026-12-14 with
`./init.py travel-planner --apply`), with the aggregate `CI` check required.

## Next candidates

Not built yet: price tracking over time, reading airline miles balances.
