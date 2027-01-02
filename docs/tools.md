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
| `skiplagged` | Flights, hotels and car hire | Vendor-hosted at `https://mcp.skiplagged.com/mcp`, no version | None reachable: `skiplagged.com` refuses automated fetches (403). The live tool list is the reference. | 2026-12-09 | verified | vendor-hosted | no | on | [Flights](eval/flights.md): 1st of 3. [Lodging](eval/lodging.md): 1st of 4. [Cars](eval/cars.md): 3rd of 4, routed as the second car source, see the notes |
| `kiwi` | Flights, Kiwi.com inventory | Vendor-hosted at `https://mcp.kiwi.com`, no version | [Kiwi.com announcement](https://www.kiwi.com/stories/kiwi-mcp-connector/), [server README](https://github.com/alpic-ai/kiwi-mcp-server-public) | 2026-12-09 | verified | vendor-hosted | no | on | [Flights](eval/flights.md): 2nd of 3 |
| `fli` | Flights, Google Flights (unofficial) | PyPI `flights[mcp]` 0.11.1 (latest) in `uv.lock` | [MCP guide](https://punitarani.github.io/fli/guides/mcp/), [repo](https://github.com/punitarani/fli) | 2026-12-14 | verified, `get_booking_options` fails | pass, with two settings | no | on | [Flights](eval/flights.md): 3rd of 3, kept on as the independent cross-check |
| `tavily` | Web research | npm `tavily-mcp` 0.2.22 (latest) in `package-lock.json` | [Tavily MCP docs](https://docs.tavily.com/documentation/mcp), [repo](https://github.com/tavily-ai/tavily-mcp) | 2026-12-09 | unverified | pass, with one condition | no | on | not compared |
| `wanderlog` | Itinerary view, read and written (unofficial) | npm `wanderlog-mcp` 0.3.1 (latest, published 2026-06-07) in `package-lock.json` | [repo README](https://github.com/shaikhspeare/wanderlog-mcp) | 2026-12-10 | verified | pass, signed-out path only | no | on | not compared: the only source |
| `airbnb` | Homes and apartments (unofficial) | npm `@openbnb/mcp-server-airbnb` 0.4.0 (published 2026-12-08; 0.5.0 of 2026-12-27 is not reviewed) in `package-lock.json` | [repo README](https://github.com/openbnb-org/mcp-server-airbnb) | 2026-12-09 | verified | pass, with one setting | yes: it answers nothing otherwise | on | [Homes](eval/homes.md): only source, answered 5 of 5. On by the owner's decision |
| `osm` | Travel times by car, foot and bike, place lookup, nearby places (unofficial, OpenStreetMap data) | npm `osm-mcp` 0.3.2 (latest, published 2026-10-15) in `package-lock.json` | [repo README](https://github.com/ni-c/osm-mcp) | 2026-12-09 | verified | pass | no | on | [Maps](eval/maps.md): 2nd of 3; routed although it did not rank first, see the notes |
| `ferryhopper` | Ferries | Vendor-hosted at `https://mcp.ferryhopper.com/mcp`, server 1.0.0 | None found beyond the live tool list | 2026-12-09 | verified | vendor-hosted | no | on | [Ferries](eval/ferries.md): only source, answered 5 of 5, sailings on 2 of 5 |
| `mozio` | Transfers between an airport and the city: shuttle, taxi, private car | Vendor-hosted at `https://mcp.mozio.com/mcp`, server `mozio-search` 1.30.0 | [server page](https://mcp.mozio.com/), [terms of service](https://www.mozio.com/terms-of-service) | 2026-12-14 | verified | vendor-hosted | no | on | not compared: only source |
| `viator` | Tours, activities and tickets (Viator, a Tripadvisor company) | Vendor-hosted at `https://exp-app-mcp.prod.ep.viator.com/mcp`, server `experiences-mcp` 1.0.0 | [MCP tool contract](https://docs.viator.com/partner-api/mcp/), [Claude connector page](https://claude.com/connectors/viator), [privacy policy](https://www.viator.com/support/privacyPolicy); terms not read (403) | 2026-12-16 | verified | vendor-hosted | no | on | not compared: the only routed activity source |
| `virail` | Buses, and the cheapest connection of any kind | Vendor-hosted at `https://virail.ai/mcp`, server 0.1.0 | [setup page](https://virail.ai/mcp-setup), [repo](https://github.com/viraildev/virail-mcp) | 2026-12-09 | verified | vendor-hosted | no | on | [Trains and buses](eval/rail-bus.md): only source, 5 of 5. [Trains](eval/trains.md): 2nd of 3, a train on 2 of 5 |
| `openstreetmap` | Place lookup; mainly an editor for OpenStreetMap (unofficial) | npm `openstreetmap-mcp` 0.3.0 (latest, published 2026-11-27) in `package-lock.json` | [repo README](https://github.com/TracksideTransport/OpenStreetMap-MCP) | 2026-12-09 | verified | pass, with one setting | no | off | [Maps](eval/maps.md): 3rd of 3, out: no travel times |
| `google-maps` | Travel times by car, foot, bike and public transport, places, weather | Vendor-hosted at `https://mapstools.googleapis.com/mcp`, no version | [Maps Experience agent tools](https://developers.google.com/maps/ai/grounding-lite) (formerly Grounding Lite), [service terms, section 10](https://cloud.google.com/maps-platform/terms/maps-service-terms), [platform terms](https://cloud.google.com/maps-platform/terms), [demo key terms](https://cloud.google.com/terms/maps-platform/demo-project-terms) | 2026-12-10 | verified | vendor-hosted | no | off | [Maps](eval/maps.md): 1st of 3; off by the owner's decision, see the notes |
| `mapbox` | Maps and routing | Vendor-hosted at `https://mcp.mapbox.com/mcp`, no version | [Mapbox MCP server](https://docs.mapbox.com/api/guides/mcp-server/) | 2026-12-09 | unverified | vendor-hosted | no | off | not compared: needs a sign-in |
| `open-meteo` | Weather forecasts and past weather (unofficial, Open-Meteo data) | npm `open-meteo-mcp-server` 2.5.8 (latest, published 2026-12-06: three days old) in `package-lock.json` | [repo README](https://github.com/cmer81/open-meteo-mcp) | 2026-12-09 | verified | pass, with one setting | no | on | [Weather](eval/weather.md): 1st of 2 |
| `frankfurter` | Currency conversion (unofficial, Frankfurter data) | npm `frankfurter-mcp` 1.0.2 (latest, published 2026-10-18) in `package-lock.json` | The package's own README; its listed repository is a collection, [mrfentmen/awesome-mcps](https://github.com/mrfentmen/awesome-mcps). Data: [frankfurter.dev](https://frankfurter.dev) | 2026-12-09 | verified | pass | no | on | [Currency](eval/currency.md): 1st of 2 |
| `easyonward` | Visa and entry requirements, with official source links | Vendor-hosted at `https://mcp.easyonward.com/mcp`, server 0.2.0 | None found beyond the live tool list; vendor site [easyonward.com](https://easyonward.com) | 2026-12-09 | verified | vendor-hosted | no | on | [Visas](eval/visas.md): 2nd of 3; routed although it did not rank first, see the notes |
| `open-meteo-cyanheads` | Weather forecasts and past weather (unofficial, Open-Meteo data) | npm `@cyanheads/open-meteo-mcp-server` 0.6.2 (latest, published 2026-11-30) in `package-lock.json` | [repo README](https://github.com/cyanheads/open-meteo-mcp-server) | 2026-12-09 | verified | pass, with one condition | no | off | [Weather](eval/weather.md): 2nd of 2 |
| `wesbos-currency` | Currency conversion | Third-party hosted at `https://currency-mcp.wesbos.com/mcp`, run by an individual, server 1.0.0 | None found beyond the live tool list | 2026-12-09 | verified | third-party hosted | no | off | [Currency](eval/currency.md): 2nd of 2 |
| `visamundi` | Visa requirements by nationality and destination | Vendor-hosted at `https://mcp.visamundi.io/`, server 2.0.0 | None found beyond the live tool list; vendor site [visamundi.io](https://www.visamundi.io) | 2026-12-09 | verified | vendor-hosted | no | off | [Visas](eval/visas.md): 1st of 3, ahead on latency only; not routed, see the notes |
| `orizn` | Visa requirements (unofficial client of Orizn's API) | npm `orizn-visa-mcp` 1.3.2 (latest, published 2026-09-06) in `package-lock.json` | [repo README](https://github.com/MattJeff/orizn-mcp-server) | 2026-12-09 | verified | pass | no | off | [Visas](eval/visas.md): 3rd of 3 |
| `tavily-remote` | Web research, Tavily's hosted server | Vendor-hosted at `https://mcp.tavily.com/mcp`, no version | [Tavily MCP docs](https://docs.tavily.com/documentation/mcp) | 2026-12-09 | unverified | vendor-hosted | no | off | not compared: needs a sign-in |
| `trivago` | Hotels, Trivago's metasearch | Vendor-hosted at `https://mcp.trivago.com/mcp`, server 0.6.0 | None found beyond the live tool list and the server's own instructions | 2026-12-09 | verified | vendor-hosted | no | off | [Lodging](eval/lodging.md): 2nd of 4 |
| `maqami` | Hotels, MAQAMI's own inventory | Vendor-hosted at `https://mcp.maqami.co/mcp`, server 1.0.9 | [maqami.co](https://maqami.co); the live tool list is the reference | 2026-12-09 | verified | vendor-hosted | no | off | [Lodging](eval/lodging.md): 4th of 4 |
| `bluepillow` | Hotels, B&Bs and stays: each booking site's offer (Booking.com, Agoda, Expedia, Trip.com and others) | Vendor-hosted at `https://mcp.b2a.bluepillow.com/`, server `bluepillow-hotels` 1.1.0 | [docs](https://b2a.bluepillow.com/docs/), [MCP tools](https://b2a.bluepillow.com/docs/mcp/tools/), [B2A terms](https://human.b2a.bluepillow.com/legal/terms), [B2A privacy notice](https://human.b2a.bluepillow.com/legal/privacy) | 2026-12-16 | verified | vendor-hosted | no | on | [Lodging](eval/lodging.md): 3rd of 4, on by the orchestrator's choice, see the notes |
| `kombo` | Trains with times and prices, Europe (Kombo's inventory) | Kombo's own server at `https://mcp.kombo.co/mcp`, server 0.1.0, reached through this repo's `scripts/kombo_trains.py` (FastMCP 4.2.7, already in `uv.lock`) | None: Kombo does not document the endpoint. The live tool list is the reference. Terms: [kombo.co legal notice](https://www.kombo.co/en/legal) | 2026-12-10 | verified | vendor-hosted; the wrapper is this repo's code | no | on | [Trains](eval/trains.md): 1st of 3 |
| `reddit-archive` | What travellers say on Reddit, read from an archive, not live Reddit | This repo's `scripts/reddit_archive.py` (FastMCP, already in `uv.lock`), in front of the Arctic Shift API at `https://arctic-shift.photon-reddit.com/api`, its only host | [Arctic Shift API README](https://github.com/ArthurHeitmann/arctic_shift/blob/master/api/README.md) ("No uptime or performance guarantees"), [its `_meta` fields](https://github.com/ArthurHeitmann/arctic_shift/blob/master/file_content_explanations.md). Terms of use: none found, see the notes | 2026-12-27 | `get_thread` verified 2026-12-16, archive down on 2026-12-27; `search_threads` has never answered a live search, see the notes | third-party hosted (Arctic Shift, a volunteer archive); the wrapper is this repo's code | no | on | not measured |
| `reddinbox` | What travellers say on Reddit, when the archive does not answer | This repo's `scripts/reddinbox.py` (FastMCP, already in `uv.lock`; requests through `scripts/mcpclient.py`), in front of Reddinbox's MCP server at `https://reddinbox.com/api/mcp`, its only host, no version | [MCP docs](https://reddinbox.com/mcp), [terms](https://reddinbox.com/terms), [privacy](https://reddinbox.com/privacy), [pricing](https://reddinbox.com/pricing) | 2027-01-01 | unverified: built from the docs, no call with a key yet, see the notes | third-party hosted (Reddinbox); the wrapper is this repo's code | its robots.txt disallows `/api/`, where its documented MCP server is, see the notes | on | not measured |
| `italy-strikes` | Transport strikes in Italy between two dates (rail, local transport, air, ferries) | This repo's `scripts/italy_strikes.py` (FastMCP, already in `uv.lock`; requests through `scripts/http_source.py`) and `scripts/italy_places.py`, reading onData's copy of the MIT and CGSSE strike calendars from `raw.githubusercontent.com` and onData's copy runs from `api.github.com` | [onData's scioperi README](https://github.com/ondata/liberiamoli-tutti/tree/main/scioperi) (fields of both files), [MIT calendar](https://scioperi.mit.gov.it/mit2/public/scioperi/ricerca), [CGSSE calendar](https://www.cgsse.it/calendario-scioperi) | 2026-12-16 | verified | reviewed, sandbox run pass | no | on | not compared: only source |
| `transitous` | Public transport journeys on a date: lines, stops, changes, local times; no prices | This repo's `scripts/transitous.py` (FastMCP, already in `uv.lock`; requests through `scripts/http_source.py`), in front of the Transitous MOTIS 2 API at `https://api.transitous.org/api` (server `v2.11.4`, read from `/api/v1/map/initial`), its only host | [usage policy](https://transitous.org/api/), [MOTIS 2.11.4 OpenAPI](https://raw.githubusercontent.com/motis-project/motis/refs/tags/v2.11.4/openapi.yaml), [sources and licences](https://transitous.org/sources/), [Italian feeds](https://github.com/public-transport/transitous/blob/main/feeds/it.json) | 2026-12-16 | verified | pass (this repo's code, run in the sandbox); third-party hosted (Transitous, a volunteer service) | no | on | not measured |
| `italy-fuel` | Fuel prices in an Italian municipality or province (petrol, diesel, LPG, methane) | This repo's `scripts/italy_fuel.py` (FastMCP, already in `uv.lock`; requests through `scripts/http_source.py`), reading the ministry's daily open data from `www.mimit.gov.it` | [MIMIT dataset page](https://www.mimit.gov.it/it/open-data/elenco-dataset/carburanti-prezzi-praticati-e-anagrafica-degli-impianti) (pipe-separated since 2026-02-10; a metadata PDF linked there) | 2026-12-16 | verified | reviewed, sandbox run pass | no | on | not compared: only source |
| `cheapcarrent` | Car hire, CheapCarRent's own marketplace | Vendor-hosted at `https://cheapcarent.com/mcp`, server 1.0.0 | [developers page](https://cheapcarent.com/developers), [repo](https://github.com/aleksandrjefimov4-crypto/cheapcarent-mcp), [terms](https://cheapcarent.com/terms) | 2026-12-10 | verified | vendor-hosted | no | on | [Cars](eval/cars.md): 1st of 4 |
| `carrentalbrain` | Car hire, DiscoverCars' inventory through Car Rental Brain | Third-party hosted at `https://app.carrentalbrain.com/mcp`, run by an individual, server 1.4.0 | [repo README](https://github.com/jimiwalters-cmyk/car-rental-brain-mcp) | 2026-12-10 | verified | third-party hosted | no | off | [Cars](eval/cars.md): 2nd of 4 |
| `octotrip-cars` | Car hire, DiscoverCars' inventory through OctoTrip | Third-party hosted at `https://mcp.octotrip.app/rental-cars/mcp`, run by a small developer, server 1.30.0 | [repo README](https://github.com/OctoTrip/rental-cars) | 2026-12-10 | verified | third-party hosted | no | on | [Cars](eval/cars.md): 4th of 4, on by the owner's decision |
| `italian-trains` | Trains in Italy: Trenitalia and Italo (unofficial) | npm `italian-travel-search` 0.3.8 (latest, published 2026-11-05) in `package-lock.json` | [repo README](https://github.com/Alexxanddr/italian-travel-search) | 2026-12-10 | verified | pass, asked for Trenitalia only | no | off | [Trains](eval/trains.md): 4th of 4, out: Italy only |
| `apify-trains` | Train fares in Italy and Spain through two Apify Actors | Third-party hosted at `https://mcp.apify.com/?tools=...`: Apify hosts it, the Actors are individuals', no version | [Apify MCP docs](https://docs.apify.com/platform/integrations/mcp), [Italy Actor](https://apify.com/polyglot-data/trenitalia-italo-train-prices), [Spain Actor](https://apify.com/phantom-x64/spain-train-fares-scraper) | 2026-12-10 | verified | third-party hosted | no | on | [Trains](eval/trains.md): 1st of 4 on one run a question, routed as the second train source, see the notes |
| `firefox` | Fallback browser for pages no server covers | npm `@mozilla/firefox-mcp` 0.11.2 (latest, published 2026-12-04), by `npx` in the owner's local Claude config | [repo README](https://github.com/mozilla/firefox-mcp), [Selenium Manager](https://www.selenium.dev/documentation/selenium_manager/) | 2026-12-14 | unverified | pass, with three settings and a local geckodriver | no | owner's config | not compared |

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
- **Lodging comparison, 2026-12-09:** Skiplagged's hotel search had the lowest price on 3 of 5
  questions and Trivago on 2 (the village and the hard one); MAQAMI on none. All three answered
  every question. The lowest price is often a bed in a shared room, and taxes are not
  normalised, so the ranking says which source finds the cheapest thing, not the best room.
- **Lodging comparison, 2026-12-16:** all four hotel sources run again, with `bluepillow`
  added. Skiplagged had the lowest price on 3 of 5 (Lisbon, Tokyo, Buenos Aires), Trivago on
  1 (Ushuaia) and Blue Pillow on 1 (Hallstatt, from a 5 km radius that reaches past the
  village); MAQAMI on none. Skiplagged's Lisbon figure moved from 13 to 31 USD between the two
  runs. The notes were edited after the run and the table was rendered again from
  `eval/results/lodging-2026-12-16.json`, with no new requests.
- **`bluepillow` (2026-12-16):** run by Blue Pillow S.p.A. ("the agent-facing surface operated
  by Blue Pillow S.p.A.", [privacy notice](https://human.b2a.bluepillow.com/legal/privacy)).
  Evidence: its docs give this URL ("Connection URL: https://mcp.b2a.bluepillow.com/"); the
  host is a subdomain of `bluepillow.com` (Azure DNS), a CNAME to an Azure Container App that
  also serves `api.b2a.bluepillow.com`; its TLS certificate is `CN=mcp.b2a.bluepillow.com`,
  issued by DigiCert (GeoTrust); `initialize` names it `bluepillow-hotels` 1.1.0, "Blue Pillow
  Hotels & Stays", website `b2a.bluepillow.com`; links go to `www.bluepillow.com`. Changelog:
  v1.4.0, "Public launch — anonymous API keys, MCP endpoint", 28 May 2026. 6 tools, 5 marked
  read-only: `resolve_destination`, `discover_destinations_near`, `search_stays`,
  `get_property_details`, `check_property_availability`; the sixth, `get_anonymous_key`,
  issues a key and is denied in `.claude/settings.json`. **Key:** a free anonymous key, no
  account, that does not expire ([keys](https://b2a.bluepillow.com/docs/api/keys/)), issued
  by `POST https://api.b2a.bluepillow.com/v1/keys` with a free-form label ("for telemetry");
  the one in use was issued on 2026-12-16 with a generic label. Limits: 120 requests a minute,
  60,000 a day. The docs say keys "are not sensitive secrets"; the B2A terms say "Treat them
  as you would any other secret"; this project treats it as a secret. The live schema
  describes the key as an `api_key` argument "Required by this tool" and leaves it out of
  `required`; the docs give the header `Authorization: Bearer`. The header alone worked on
  every call, so `.mcp.json` sends it there and the rules forbid `api_key`. The privacy
  notice says it logs "the requested path, response status, latency, and the anonymous key
  id", truncates IP addresses, and does "not log request bodies that would identify an
  end-user"; the tool description says the key lets Blue Pillow "count usage and
  booking-link referrals per key". **Answer:** `results[]` with `id`, `name`,
  `property_type`, location, rating, `web_url`, `price` (Blue Pillow's pick, "a small
  commercial component", not the cheapest) and `offers[]`, one per booking site, with `ota`,
  `amount` (the stay), `amount_per_night`, `currency`, `refundable`, `breakfast_included`,
  `rooms_left` and `deeplink_url`. Asked for 20 or 50, it returned 19 to 21. No field states
  taxes, and neither do its docs or OpenAPI; two offers were opened, see "Offer links".
  **Spike**, Porto, 2027-03-10 to 2027-03-13, 2 adults, USD, cheapest first: 10 properties
  from 53.86 USD a night (161.59 for the stay, Expedia) in 3.7 s. **Against Skiplagged**,
  Lisbon, 2 adults, 3 nights in 60 days: of Blue Pillow's 21 and Skiplagged's 50, two hotels
  were in both, and on both Skiplagged was lower (50.16 against 54.26 USD a night, Agoda;
  74.95 against 85.06, Trip.com); whether Skiplagged's prices include taxes is not known.
  Offers came from Booking.com (20 properties), Agoda (20), Trip.com (18), Expedia (17),
  Hotels.com (16) and Hostelworld (2). **Why on**, the orchestrator's choice (2026-12-16),
  which the owner can reverse: three conditions, independent prices, working links and totals
  with taxes (the last on two offers only). Its prices come from the booking sites themselves, Booking.com's included, which no other source here
  reads; both links opened showed the offer at the price returned. Trip.com's page said its
  total included taxes and fees; Agoda's said "before taxes and fees", and the total with taxes
  was worked out from the `TotalTax` in its link. No other site's offer was opened. It did not
  win on price. **Terms:** the B2A terms (2026-05-28) offer the API free
  "under fair-use limits", may revoke keys for "scraping at scale", and forbid users to
  "misrepresent the source of data returned by the API to end-users", so a price line names
  Blue Pillow and the booking site. They defer to `bluepillow.com/terms`, whose text did not
  load for an automated reader. No storage clause was found, so a Blue Pillow price is kept
  like any other price line.
- **`airbnb`:** measured apart from the hotel sources, because it lists homes, and kept on by
  the owner's decision (2026-12-09). It has no currency setting and prices in a currency it
  picks from where the connection comes from, so the comparison records only how many priced
  listings came back (18 on each of the 5 questions) and no amount. `.mcp.json` starts it with
  `--ignore-robots-txt` and `DISABLE_GEOCODING=true`.
- **`trivago`:** three tools; the radius search takes coordinates, not a place name, and has no
  price sort. Its answers include a block of instructions addressed to the assistant; they are
  data and are not followed. Prices come as text (`$90`), per night and per stay.
- **`maqami`:** 37 tools. This project's comparison used `post_hotels_rates` only. It requires a
  guest nationality on every search; the comparison sent `US`. The server also offers tools that
  lock a rate and that amend or cancel a booking: they are denied in `.claude/settings.json`.
  It refuses a client that does not name itself (HTTP 403 to the Python default), so
  `scripts/mcpclient.py` sends a client name.
- **Maps comparison, 2026-12-09:** `osm` answered the four travel-time questions and the place
  lookup inside the ranges fixed beforehand (Lisbon to Porto by car 207 min; the hard one,
  Ushuaia to Punta Arenas, 522 min). `openstreetmap` found the place and has no routing tool, so
  it answered 1 of 5 and is out.
- **`osm`:** 11 tools, no key. It asks public OpenStreetMap services: Nominatim and Photon for
  places, OSRM for routes, Overpass for nearby places, Valhalla for reachable areas. Those
  services ask for light use. It keeps answers for an hour. It can also use openrouteservice
  with an `ORS_API_KEY`; that is not set. No live traffic, no public transport.
- **`openstreetmap`:** 42 tools, most of them for editing OpenStreetMap after an OAuth login,
  which this project never does. Place search is off unless `OSM_ENABLE_GEOCODING=true`, which
  `.mcp.json` sets. It would write its login token under the home directory; no login, no file.
  A package of the same name on PyPI (1.0.1) is a different project and was not tried.
- **`ferryhopper`:** 7 tools. Prices come in cents with no currency stated. On 2026-12-09 it
  had sailings for Piraeus to Santorini and Barcelona to Palma, and none to show for Naples to
  Capri in 30 days, Split to Hvar in 45 days or Santorini to Rhodes in 150 days: it resolved the
  ports and returned an empty list. It is kept because it answered every question and is the
  only ferry source; expect gaps outside summer.
- **`mozio` (2026-12-14):** run by Mozio. Evidence: the host serves Mozio's own page for the
  server ([mcp.mozio.com](https://mcp.mozio.com/)), which gives this URL, "Authentication:
  none", calls all three tools read-only and gives `ai@mozio.com` for support; the host is a
  subdomain of `mozio.com` (Route 53 name servers, CloudFront, no CNAME to anyone else); its
  TLS certificate is `CN=mozio.com`, `*.mozio.com`, issued by Amazon; `initialize` names it
  `mozio-search` 1.30.0; every offer link is on `www.mozio.com`. No mozio.com marketing page
  or `llms.txt` names it, and only a directory listed it before. 3 tools: `search_transfers`,
  `search` (natural language) and `fetch` (by id); none books, pays or changes anything, so
  nothing is denied. Their descriptions instruct the assistant ("ALWAYS use this tool"): data.
  The answer's `AllTransfers[]` holds up to 5 of the cheapest, each with
  `total_price.total_price.value` (a string) and `currency`, vehicle type and category, time
  in minutes, cancellation, tolls and tip flags, and `booking_url`. The driving operator is
  shown as "Mozio". Spike, one passenger, 2027-02-15 10:00, EUR: FCO to Roma Termini 7.46 EUR
  shared bus 45 min, then sedans 67.48 to 79.58 EUR 55 min; LIS to Praça do Comércio sedans
  19.10 to 31.94 EUR 25 min; JNB to Sandton 26.59 to 37.93 EUR (sedan, van, SUV) 35 min; 3 to
  7 s each. No airport train or metro in any of them. Terms: no storage or caching clause and
  no usage limit stated. Two generic clauses touch reuse: §10, "Except as expressly
  authorized by Mozio, you agree not to sell, license, distribute, copy, modify, publicly
  perform or display, transmit, publish ... the Materials", and §8.1, no redistributing
  Materials; §8.9 bars commercial use without consent. Read here as boilerplate about the
  site's content, so a price line in a trip file follows the normal rule; the owner's
  decision (2026-12-14): a Mozio price is kept like any other price line, in the trip file
  and on the family trip page, because that page is private and non-commercial (§8.9 does
  not apply) and the terms have no storage clause; if the trip page is ever published
  openly, read §10 again. The trip site is such a page: until §10 is read again,
  `scripts/trip_site.py` leaves Mozio's prices and links out of it.
- **`viator` (2026-12-16):** run by Viator. Evidence: Viator's own docs page, "MCP Tool
  Contract - Viator Experiences" ([docs.viator.com](https://docs.viator.com/partner-api/mcp/)),
  gives this URL ("Configure this as the server URL in your MCP client"); Claude's connector
  page ([claude.com](https://claude.com/connectors/viator)) gives the same URL, "Made by
  Viator", "Sign-in Not required"; the host is a subdomain of `viator.com` (AWS Route 53 name
  servers, a CNAME to Fastly's CDN), its TLS certificate is `CN=exp-app-mcp.prod.ep.viator.com`,
  issued by Certainly (Fastly's certificate authority); `initialize` names it `experiences-mcp`
  1.0.0; every link is on `www.viator.com`. No key. 2 tools, both marked read-only:
  `search_experiences` and `get_experience_details`. Their descriptions also name
  `check_availability`, `hold_booking` (booking "limited to travel dates within 85 days of
  today") and `get_experience_itinerary`, which the live tool list does not offer and the docs
  do not document; `mcp__viator__hold_booking` is denied in `.claude/settings.json` in case it
  appears. The docs and the live list differ: the docs say `search_experiences` needs
  `sessionId` and that `endDate` is optional; the live list requires `searchTerm`,
  `startDate` and `endDate`, and makes `sessionId` optional, made by the server when left out.
  The live list wins. The docs give no rate limit numbers ("Rate limit exceeded. Please retry
  after X seconds") and ask callers with "unusually high call volumes" to write first. The
  answer's `experiences[]` holds `code`, `title`, `fromPrice` (per person, the cheapest
  option), `fromPriceBeforeDiscount` when discounted, duration, rating, review count, free
  cancellation and `clickOffToLander`; the details add options, inclusions, exclusions, age
  bands, meeting point, operator, time zone, cancellation policy and `clickOffToPDP`. Spike,
  walking tours in Porto, 2027-03-05 to 2027-03-07, EUR, 5 results in 1.0 s: 0.75 EUR (3.00
  before discount, a nominal price) to 162.83 EUR; details of the first, 50.99 EUR, in 1.2 s,
  with options with and without the Lello Bookshop ticket. Terms: Viator's terms pages
  (`/support/termsAndConditions`, `/terms`) and `llms.txt` answered 403 to an automated
  reader, so no storage or reuse clause was read. Until the owner reads them, a Viator price or link
  goes in a trip file's "Research notes" only, which the public trip site never reads; the
  rule is in `CLAUDE.md`, "Activities": the orchestrator's choice (2026-12-16), which the owner
  can reverse. `scripts/trip_site.py` checks it for the public site's price lines, `Source`
  cells and links, not for free text.
- **`virail`:** 10 tools; this project routes `search_transport` only. It answers with trains,
  buses, flights, ferries and carpools together. The first comparison run failed on every
  question because this project's source description pointed at the wrong field, not because
  of Virail; the committed run is the corrected one. Its server ends the reply to a
  notification without closing it, which `scripts/mcpclient.py` now reads as an empty answer.
  Measured 2026-12-10: a search it has not cached gets an empty reply (HTTP 200, no body) after
  about 11 s, and the same search repeated later answers in 1 to 2 s. It returns the 10 cheapest
  connections sorted by price, with no filter: Rome to Naples on three dates gave buses and
  carpools only (two regional train-plus-bus options a week ahead, no high-speed train), while
  Madrid to Barcelona gave 10 trains. So it cannot answer "which trains run" where buses are
  cheaper. Trains are routed to `kombo` since 2026-12-10.
- **Trains comparison, 2026-12-10:** `kombo` had a priced train on all five questions; `virail`,
  read at its trains only, on two (and the one it had for Bologna to Venice needs a change);
  `italian-trains` on the three Italian ones. `kombo` is on. It is not always the lowest:
  it shows 25 trains a search, and `italian-trains` listed a cheaper one for Rome to Naples.
- **Trains comparison with `apify-trains`, 2026-12-10 (second run of the day):** the
  numbers are in [eval/trains.md](eval/trains.md). `apify-trains` had a priced train on all
  five questions and the lowest or level price on each, because it returns the whole day
  where `kombo` returns 25 trains and `virail` its 10 cheapest connections. It was run once
  per question, the others three times, so its row is one reading. Its Trenitalia prices
  matched `italian-trains`, which reads `lefrecce.it`, on two of the three Italian
  questions and were 3% lower on the third; it had Italo on all three. It is slow: 16 to
  44 s a search against 3 to 5 s for `kombo`.
- **Train routing adds `apify-trains` to the winner of the first run.** The ranking rule
  puts it first, but `kombo` stays the first source asked: it is ten times faster, costs
  nothing and covers every country, while `apify-trains` spends the owner's credit on
  every search, covers Italy, Spain and Trenitalia's Milan to Paris, and is two Actors
  written by individuals. `apify-trains` is on for one use: the whole day of a chosen
  route and date, with Italo next to Trenitalia. This is the orchestrator's choice
  (2026-12-10), made by a rule written before the run (Italo priced on the three Italian
  questions, Trenitalia within 10% of `italian-trains`); the owner can reverse it by adding
  the name back to `disabledMcpjsonServers`.
- **`kombo`:** owner's decision, 2026-12-10: integrate it although Kombo does not document the
  endpoint (it was found by trying the address and looks like the backend of Kombo's ChatGPT
  app). It may change or close without notice; the smoke case will show it. One tool,
  `search-trips`, read-only: one adult, one way, optional kind of transport and time window.
  Its answer's text and structured content hold only a summary and a line telling the
  assistant not to list the options; the trips are in the answer's `_meta`, next to the
  operators' logos as pictures. An MCP client does not hand `_meta` to the model, so
  `.mcp.json` starts `scripts/kombo_trains.py`, which makes the same call and returns the
  trips as JSON. Whether Claude Code shows `_meta` was not tested: the pictures alone make
  the raw answer unfit to pass on. Kombo marks local times as UTC; the wrapper drops the
  mark. A time with a numeric offset is not read: none has been seen, and whose clock it would
  follow is a guess. An offer is left out and counted when its departure or arrival is not
  such a time, or its price is not a number above 0 with a currency; more than half left out
  is an error. A train with no price is kept, with a note that says whether Kombo gave none
  or the price field was missing from the answer. Any other field that is missing or of
  another type comes back `null`. The types were checked on 2026-12-30 against three
  real searches (Rome to Naples and Barcelona to Lyon by train, Madrid to Lisbon by bus; 42
  offers). Every link carries Kombo's partner tag, passed on as returned. Its legal notice
  allows personal and private use, so `scripts/trip_site.py` leaves its prices and links out
  of the public trip site until the owner decides (the orchestrator's choice, 2026-12-30). On
  2026-12-10 one fare was far off the operator's: a
  regional train Rome to Naples at 44.40 EUR, 14.05 EUR on Trenitalia's own site for the
  same train. The research found it selling fewer days ahead than the operators; the
  comparison's 120-day question did return trains.
- **`reddit-archive`:** owner's decision, 2026-12-16: Reddit refuses anonymous readers, so
  Reddit is read from Arctic Shift, an independent archive, through this repo's own server.
  This was the first exception to the rule that no third-party mirror of a site is used
  (`reddinbox` is the second); the rest of the rule stands: no proxy, no disguised client, no
  login, no other paid scraper and no request to reddit.com. The evidence and the options are in [reddit.md](reddit.md).
  - Two tools. `search_threads` asks the archive's keyword search for one subreddit
    (`posts/search`; a subreddit is required, the archive refuses a search without one) and
    returns up to 10 threads with date and title. `get_thread` reads the post (`posts/ids`)
    and its flat comments (`comments/search?link_id=`, oldest first), and rebuilds the
    conversation from `parent_id`.
  - DuckDuckGo was the first discovery path and was removed the same day: its HTML page
    answered curl with 200 but this server's client with 202 twice in a row, and the client
    was not changed to get past that (orchestrator's decision, 2026-12-16; details in
    [reddit.md](reddit.md)).
  - Fail closed on deleted content: a post or comment is dropped on any of `_meta`
    `removal_type`, `was_deleted_later`, `was_initially_deleted` (and any other `_meta` key
    naming a removal or deletion), an `edited_title` saying removed, `removed_by_category`,
    `removed_by`, `banned_by`, `removal_reason`, a text that is only a tombstone (`[removed]`,
    `[deleted by user]`, `[ Removed by Reddit ]`), or an author of `[deleted]`. A removed post
    shows its status and a permalink made of the id alone: no date, no subreddit. It cannot catch what
    was deleted on Reddit after the archive last looked (see [reddit.md](reddit.md)).
  - No author field and no scores in any answer. Mentions in the text are replaced, matched
    widely on purpose: `u/name` in Markdown, encoded or stuck to a word, profile, message and
    author-search links, and `u_name`, the subreddit of a profile, which is also kept out of
    permalinks and refused by the search. The price: "Corfu/Paxos" comes back as
    "Corfu/[user]". In a link of another site the same happens to `u/x`
    and `user/x`:
    - in the path, right after a sign other than `/`, `_`, `-` or `.` (`/a=u/b`), or as a part
      of its own after one of `= + & , ; :` or a space (`/a=/u/b`);
    - in the query, after anything but a letter or digit (`?next=/user/bookings`, `?x=a-u/b`);
    - after a style mark (`web/*/u/page`), and there to `u_x` too;
    - where text begins again: after a quote, a bracket, or a character that is neither ASCII
      nor a common Latin letter (a long dash, a curly apostrophe);
    - in an address without `https://` or `www.`, when its ending is not `.com`, `.org`,
      `.net`, `.gov`, `.edu` or two letters, or is two letters and goes straight on with
      `/u/` or `/user/`.

    A name of 1 or 2 characters is left while the address still counts as a link (`/u/0/`). A
    reddit link loses the rest of its address with the name, and a Markdown link goes whole.
    Known misses: a name written as an ordinary word; `u_name` right after a letter or digit
    (`byu_name`), after a word and an underscore (`by_u_name`), or in the title part of a
    thread's link (`/comments/abc123/thanks_u_name/`); the text of a reference-style link;
    `author: name` with a space; and, in a link to a site not known as reddit's, `u_name`,
    `author:name` and a profile in the path. Known as reddit's: "reddit", "teddit", "redlib" or
    "redd.it" in the host, "reddit", "libreddit", "teddit" or "redlib" as a part of the path,
    or a path with `r/<sub>/comments/`. The exact rules are above `redact`
    in the code. The archive's scores are a creation-time snapshot.
  - One request at a time, across parallel calls too (a lock). A request given up at its time
    limit has its connection cut and keeps the turn until it has ended. One still looking up
    the name or connecting cannot be cut: it can last longer than its limit, and make the next
    ones wait, and fail with an error that says it. At most one
    retry after 25 s. A 429 ends the requests of that call, and the answer passes on the wait from
    `X-RateLimit-Reset`. A redirect is an error, never followed. At most 100 s per call, however
    slowly the archive sends (`"timeout": 120000` in `.mcp.json`; the repo's own MCP client
    waits 150 s). Nothing cached or written. A
    generic User-Agent, `reddit-thread-reader/1.0`; queries carry the topic and the place.
  - A failure is an error or a line in `notes`, never a bare empty list: rows that cannot be
    read (no id, or the title or text field missing) are counted, and an empty search says it
    proves nothing about Reddit. A blank title or text is not a failure: it comes back as null.
  - robots.txt: `arctic-shift.photon-reddit.com` disallows nothing.
  - Terms of use: none found on 2026-12-27. Looked in the
    [repository](https://github.com/ArthurHeitmann/arctic_shift) (its README, its file list and
    the [API README](https://github.com/ArthurHeitmann/arctic_shift/blob/master/api/README.md)):
    no terms and no licence. The API README says "No uptime or performance guarantees"; the
    main README calls the API "(limited)" and links a form for removal requests. The site
    itself could not be read that day (`/` redirected to itself, `/search` answered "Technical
    difficulties"), so terms published only there would have been missed: look again when it
    is up.
  - Real runs, 2026-12-16. `get_thread` passed the smoke case (one thread, 6.6 s), and a
    later run read the same thread in 32.3 s, one retry included: post `ok`, 5 comments, none
    dropped, no orphans, not cut. `search_threads` (`"tram"` in `lisbon`) failed: the archive
    answered 422 "Timeout. Maybe slow down a bit" twice, 27.1 s with the retry. The archive's
    keyword search answered that way on every try that day, also from a probe outside the
    server. A thread URL the owner pastes, read with `get_thread`, is the working path.
  - Real runs, 2026-12-27, with the archive down. One live search (`"Matera day trip"` in
    `ItalyTravel`): HTTP 500 "Technical difficulties", twice. So `search_threads` has still had
    no successful live search, on any day. The smoke case (`get_thread`) failed too: the
    archive answered 301 with a `location` equal to the address asked.
- **`reddinbox`:** owner's decision, 2027-01-01: a second exception to the no-gateway and
  no-mirror rule, for this source alone. The reasons and the risks accepted are in
  [reddit.md](reddit.md), "Decision".
  - **Unverified.** No call with a key was made while building it. Without one the endpoint
    answers 401 to everything, `tools/list` included, so the tool names, the parameters and the
    answer fields are the docs' (2027-01-01). To confirm with the first live run: that
    `tools/list` matches; that a thread's address is accepted without its slug; that
    `get_thread` gives the post an `author`, a `body` and a `created_at` (the docs show only
    `title` and `url`) and comments a date; and where `num_comments`, `comments_returned` and
    `truncated` are, which the docs do not mention. A field that is missing makes a line in
    `notes`, and a list that is missing an error.
  - Two of Reddinbox's five tools, each asked one way. `search_threads`: `platforms: ["reddit"]`,
    one `community`, a `time` and `limit: 10`; rows from another platform or subreddit, from a
    profile, deleted or unreadable are dropped and counted. `get_thread`: a reddit.com address
    with its subreddit, sent without its slug and query, and at most 100 comments (the docs
    allow 500) to save budget; an answer about another post is an error.
  - Answers are built from allowed fields, so the authors, votes and any other field never
    pass. Mentions in the text are replaced by the archive's code, with the same gaps (above).
  - Deleted content: a comment whose author is `[deleted]` or missing, or whose text is a
    tombstone, is dropped and counted; its replies stay. A deleted post withholds the thread.
    No field marks adult threads, so that filter of the archive's cannot be applied.
  - Missing comments are told by comparing counts, whatever `truncated` says: one thread came
    with 44 of its 46 comments and `truncated` false (the owner's trial, 2027-01-01).
  - A failure is an error, never an empty list. A 429 gives the wait from `Retry-After`, or
    says there was none. Nothing is retried. Waits add up to at most 100 s for a server that
    stops answering; one that sends slowly is stopped by the 120 s in `.mcp.json`.
  - The key goes in the `Authorization` header only and is taken out of any error that repeats
    it. The User-Agent and the client name are generic (`mcp-client`).
  - Budget: 200,000 tokens a month on the free trial, shared with the account's web chat, and
    30 calls a minute for a key. One `get_thread` cost about 1,000 tokens (the owner's trial).
    The smoke check spends one thread of 10 comments each time.
  - robots.txt (2027-01-01) disallows `/api/`, and the MCP server is at `/api/mcp`. Only that
    documented address is called, with a key made for it. The terms forbid "automated systems
    to scrape or harvest data" and say nothing of the MCP server.
- **`italy-strikes`:** one tool, `strikes`, read-only, no key. Data: onData's
  `liberiamoli-tutti/scioperi`, CC-BY-4.0 (the repo's licence on GitHub): every answer
  carries the attribution, and it is passed on with the answer. onData copies two official
  calendars every night with a GitHub workflow: the Ministero delle Infrastrutture e dei
  Trasporti's (transport only, `mit_data.csv`) and the Commissione di Garanzia Scioperi's
  (every sector, `cgsse_data.csv`). The official sites did not answer from the owner's
  machine (owner's brief, 2026-12-16), so their own pages are not read.
  - What onData's copy reaches, read in its scripts on 2026-12-16: MIT is searched for the
    current and the previous year only, so nothing after 31 December of the copy's year;
    CGSSE from 1 January to 30 days after the copy. The answer gives each calendar's
    `covers_until` and says that after it the calendar is not read, so none listed there is
    "not covered", never "no strikes".
  - Freshness comes from the copy workflows' runs (`mit_scioperi.yml`, `cgsse.yml`): the last
    successful run, whether the latest run failed, and `possibly_stale` past 2 days. On
    2026-12-16 the MIT run had failed and the answer said so (data from 2026-12-15).
    `raw.githubusercontent.com` sends no Last-Modified header.
  - Region: MIT names a region, or "Italia" for a national strike. CGSSE names cities,
    provinces or regions, sometimes several. `scripts/data/italy_places.json` maps them to a
    region. It is built with `scripts/italy_places.py` from ISTAT's list of municipalities
    (CC-BY-4.0, list of 2026-02-21); the file names its licence link and how it was changed.
    On 2026-12-16 every place name in the 3,370 CGSSE rows and every MIT region was found. A
    region (MIT) or place (CGSSE) the table does not know is kept with `place_matched: false`,
    never dropped, and so is a CGSSE strike with no place. A MIT row whose `rilevanza` says
    national while `regione` names a region (one on 2026-12-16: a general strike of
    2026-10-30 tagged Toscana) comes with any region, flagged. A municipality whose name
    repeats in two regions matches both.
  - Sectors are mapped from each calendar's own names (`Ferroviario`, `Trasporto
    ferroviario`, `Appalti ferroviari`, `Aereo`, ...); general and multi-sector strikes
    (`Generale*`, `Plurisettoriale*`) are always included. Strikes in none of the four
    sectors (taxis, freight, helicopters, road traffic and non-transport sectors) are counted
    and named in `coverage` for the asked dates: for Toscana, 2026-12-16 to 2027-01-20, 2 in
    MIT and 27 in CGSSE. Revoked strikes are listed and marked.
  - Kept and flagged in `flags`, never dropped: an unreadable end date (the strike may last
    longer), an end before the start, and a status that does not say whether it was revoked
    (`revoked: null`): an unreadable CGSSE flag, or a MIT `stato` other than the three the file
    held on 2026-12-30 (`Effettuato`, `In Programma` and `Revocato (include le azioni di
    revoca, sospensione e differimento)`, 1,159 rows). A row with
    no readable start date is counted in `rows_unreadable` and said in `coverage`; more than
    half the rows unreadable, a failed download, a changed set of columns or an unreadable
    GitHub run time is an error. `coverage` also says when the asked range starts before a
    calendar's first date (`covers_from`).
  - Files are kept in memory for an hour; nothing is written. Four requests a question
    (two files, two run lists); GitHub allows 60 unauthenticated API requests an hour.
  - Real runs, 2026-12-16: Toscana, 2026-12-16 to 2027-01-20, all sectors: 17 strikes, 2
    revoked, 2.6 s. Lazio, March 2027, rail: 0 strikes, with both calendars reported as not
    reaching March. The smoke case (air, the last 60 days) found 72.
- **`transitous`:** added 2026-12-16 to answer public transport with lines, stops, changes
  and times that may be written into a trip file; until then only `google-maps` answered it,
  switched off and not storable.
  - Own server, not one of the three existing ones (`udondan/transitous`, Rust;
    `esikora/motis-mcp`, JavaScript; `Movm/transitous-mcp`, TypeScript): on 2026-12-16 none
    was published to npm, PyPI or another registry this repo pins through, all were days old
    with no users, so none could be pinned through a lockfile.
  - Two tools. `find_place` is one `/api/v1/geocode` request: up to 10 matches with kind,
    country, areas (region, province, town), time zone and the `place` value to pass on.
    `plan_journey` is one `/api/v6/plan` request with `detailedLegs=false`: the local time is
    sent with the place's own offset (so the summer time change on 2027-03-28 is handled), and
    a time the change skips or repeats (02:30 on that night or on 2027-10-31) is refused.
    Every time comes back converted from UTC to the local time of the place it belongs to; a
    time in another zone than the one given names its zone. The zone is checked at the place the
    time was given for (the start, or the end with `arrive_by`) or, when that place is
    coordinates, at the nearest stop in the answer: if it is not the one given, the answer is
    an error. When neither has a zone, the answer says the zone was not checked
    (`zone_check`), and names the other end's zone if it has one; the other end is never used
    for the check, as a journey can cross a zone line.
    Every plan says it holds only the few journeys near the time asked (`shown`), and
    `find_place` says when it returned as many matches as it asked for (`capped`). No retry,
    no paging, no redirect: a 3xx is an error and the other host is never asked.
  - Each match and journey is read once into a typed value (2026-12-30). What cannot be read
    is `null`, or its item is left out and counted in `left_out`; more than half of a list is
    an error. A new `mode` or `type` value is passed on as written. Types measured on
    2026-12-30 (30 geocode matches; 4 plans, 22 journeys, 33 transit legs): `id` is an empty
    string on every address; `intermediateStops` is `[]` between neighbouring stops and missing
    on walking legs; `cancelled` is missing on walks and `distance` on transit legs; the
    answer's own `from` and `to` have no `tz`; no `track` and no `loopedCalendarSince` was
    seen.
  - Usage policy, read 2026-12-16: open-source licence (this repo is MIT since this change),
    not commercial, light on resources (more than 720 `/plan` requests a day needs agreeing
    with them), a User-Agent with app, version and contact, and a visible link to
    https://transitous.org/sources/ plus OpenStreetMap's attribution. The User-Agent is
    `travel-planner-transit/0.1.0 (+https://github.com/guidodinello/travel-planner)`, the
    contact set in `.mcp.json` (`TRANSITOUS_CONTACT`, the owner's approval of 2026-12-16); with
    no contact the server sends nothing. Every answer carries both attributions, and every
    plan answer "no prices". The staging API and the internal hosts the policy names are never used. The
    README links the policy's donation page next to the attribution.
  - Default for public transport in a city since 2026-12-16 (orchestrator's decision);
    `google-maps` only when `transitous` lacks the operator and the session has it.
  - Smoke case, changed 2026-12-16: Napoli P. Garibaldi to Sorrento by coordinates, as EAV's
    timetable runs to 2030; the earlier Rome case would have failed once ATAC's feed ended. On
    2027-02-10 09:00 (40.8522,14.2729 to 40.624906,14.374836) it returned 5 journeys on EAV
    line 1. An earlier request for 2027-02-10 10:00 from 40.8526,14.2730 to 40.6262,14.3753,
    through the server as merged in #49, returned no journey and no place with a time zone;
    why was not tested. So if this case fails with "`journeys` has fewer than 1 items", the
    tool may be fine: Transitous may no longer match a stop near one of the two coordinates,
    or EAV's timetable may have changed. Check with `find_place` ("Napoli Piazza Garibaldi",
    "Sorrento", `kind` STOP, `near` each coordinate) that a stop is still there, then plan
    between the stops it returns before calling the tool broken.
  - **Coverage depends on each operator's published dates.** The API reports only the window
    of everything loaded (on 2026-12-16 a date in June 2028 answered 400, "outside of loaded
    timetable window [2026-11-15 00:00, 2027-12-16 00:00["), not each operator's. Napoli
    Centrale to the archaeological museum returned ANM metro line 1 and bus C56 on
    2026-12-21, and on 2027-03-10 only Trenitalia's line 2 (MET). ANM's processed feed covers
    2026-12-07 to 2026-12-31 only, and Bari's AMTAB the same, to 2026-12-31 (both published
    by BusOne). Rome Termini to the Colosseum: ATAC metro B and bus 75 on 2026-12-21, no
    journey at all on 2027-03-10; ATAC's feed covers 2026-11-30 to 2027-01-20. EAV
    (Circumvesuviana) declares dates from 2025-09-15 to 2030-12-31, which looks like a
    long-lived timetable rather than one published that far ahead, and answered Napoli P.
    Garibaldi to Sorrento on 2027-03-10 (departures 09:33, 10:03, 10:33, 11:03, 72
    minutes on the train). Bari to
    Altamura on 2027-03-10 returned nothing: FAL, which runs it, is not among Transitous'
    feeds. So an empty answer, or a missing operator, is said as "may not be in the data or
    its timetable may not reach that date", never "no service".
  - Wrong places seen in `find_place`, 2026-12-16: "Napoli Centrale" also matched a place in
    Stockholm, "Colosseo" a stop in Rimini, "Altamura" a stop in Rome, "Sorrento" a town in
    Louisiana. Each match carries its country and areas.
  - Compared with a seller, not yet with an operator's own timetable. Napoli Centrale to
    Caserta on 2027-01-12, 09:00 to 11:45: the four Trenitalia regional trains Transitous
    returned (09:04 to 09:53, 09:25 to 10:10, 11:17 to 12:07, 11:41 from Piazza Garibaldi to
    12:32) matched `kombo`'s to the minute. Kombo sells Trenitalia's tickets; it is not
    Trenitalia's site. The operators' own pages could not be read on 2026-12-16:
    `www.eavsrl.it` did not answer from this machine (connection timed out, twice), AMTAB's
    timetable page on `ro.autobus.it` answered 403, ATAC's sent automated readers to a bot
    challenge, which is not passed, and `firefox` did not start (its process closed at once,
    twice). Open: the EAV times above against EAV's timetable.
  - robots.txt: `api.transitous.org` is an API the policy invites applications to use.
- **`italy-fuel`:** one tool, `fuel_prices`, read-only, no key. Data: the Ministero delle
  Imprese e del Made in Italy's "Carburanti - Prezzi praticati e anagrafica degli impianti",
  IODL 2.0, published daily with the prices in force at 08:00 of the day before
  (`prezzo_alle_8.csv`) and the active stations (`anagrafica_impianti_attivi.csv`). Both start
  with an `Estrazione del <date>` line, then a `|`-separated header. Read on 2026-12-16:
  92,797 prices, 23,972 stations, extraction of 2026-12-15.
  - The two files (about 4 MB each) are downloaded into `.cache/italy-fuel/<date>/` in the
    repo (git ignores `/.cache/`); older days are deleted. A file is kept for the day only
    after it reads as the ministry's file (the `Estrazione` line, the columns, rows) and is of
    yesterday's extraction; an error page is an error and is not kept, and an older extraction
    is used, said in `coverage`, and asked for again on the next question. A redirect is
    refused, not followed. A cold call took 37 s on
    2026-12-16, so `.mcp.json` gives it `"timeout": 120000`. robots.txt does not disallow
    `/images/`. MIMIT accepts the generic User-Agent `fuel-price-reader/1.0`.
  - Per base fuel (Benzina, Gasolio, GPL, Metano; methane in EUR per kg), self-service and
    served apart, road and motorway (`Autostradale`) stations apart: stations, median
    (`typical`) and the cheapest with brand and address. Branded products (Blue Diesel, HVO,
    ...) are counted in `other_products`. No answer names a station's operator (`Gestore`),
    which can be a person.
  - Left out and counted: prices older than 14 days (`dtComu`; on 2026-12-15, 1,081 of
    92,797, some from 2013), and prices below 0.5 or above 2 times the national median for
    the same fuel and service (methane at 0.10 and 4.999 EUR were in that file).
  - Nothing unreadable is dropped without saying so. 116 station rows hold a `|` inside a
    field; each is still placed by its municipality and province (fourth and third field from
    the end), and its prices are counted per area in `dropped.station_row_unreadable`, with a
    note: Napoli province had 34 such prices on 2026-12-16. A price row that cannot be read
    (a price, a date, or an `isSelf` other than 0 or 1) is counted per area in
    `dropped.price_unreadable`. More than half of either file unreadable is an error, and an
    extraction more than 3 days old is said in `coverage`.
  - Places: a province by name or code, through `scripts/data/italy_places.json`. On
    2026-12-16 the station list's 107 province codes and ISTAT's were the same set; a code
    the station list lacks is an error, never "no stations". Six municipality names repeat
    across regions (Castro, Livo, Paternò, Peglio, Samone, San Teodoro): when stations of one
    name are in more than one province, the tool asks for the province.
  - The attribution names the IODL 2.0 licence link as the dataset page gives it
    (`http://www.dati.gov.it/iodl/2.0/`) and says the data was summarised.
  - Real runs, 2026-12-16: Siena (municipality), 26 stations, petrol self-service typical
    1.879 EUR per litre; Firenze (province), 297 stations, 8 stale and 1 absurd price left
    out; Lucca in the sandbox, 48 stations.
- **`kombo` and Trenitalia, one observation, 2026-12-12:** Rome to Naples, one time window on
  one day: `kombo` returned 2 trains, both Italo, where `apify-trains` listed 94 for the
  whole day, most of them Trenitalia. So `kombo` can leave Trenitalia out on an Italian
  route. Seen once; not measured.
- **`kombo` and airport trains, 2026-12-14:** "Fiumicino Aeroporto" to "Roma Termini" and
  "Fiumicino" to "Rome" (2027-02-15) were both read as "Aéroport de Rome Fiumicino" to Rome and
  returned 25 trains (the cap) from Aeroporto di Fiumicino: the Leonardo Express to Roma
  Termini, for example `16 EUR, Leonardo Express departing 05:38, 32 min (Kombo, searched 2026-12-14)`
  (17 EUR in the second search minutes later), and regional trains to Roma Ostiense and
  Tiburtina from 9 EUR. Malpensa was not found by name (see "Gaps").
- **`italian-trains`:** 8 tools, no key; the train ones are `search_train_locations`,
  `search_train_journeys`, `get_train_status`, `get_station_board`. It asks `lefrecce.it` for
  Trenitalia. For Italo it logs in anonymously, creates a booking on Italo's server to read
  the price and deletes it: nothing is paid and no traveller detail is sent, but it is a
  write on a seller's booking system, so this project asks it with `provider: "trenitalia"`
  only (the orchestrator's choice, 2026-12-10; the owner can reverse it). That is a
  parameter of each call, not a setting of the server: nothing but the rule in `CLAUDE.md`
  keeps the Italo path off, which is one more reason it stays switched off. It takes
  Trenitalia's station names, a search takes 7 to 17 s, and a price is the total for the
  passengers asked. Needs Node 22.18 or later.
- **`apify-trains`:** Apify's MCP server answers 401 without a token; `.mcp.json` sends
  `APIFY_API_TOKEN` as a bearer token and loads two Actors only. The live list has six
  tools: the two Actors (`polyglot-data--trenitalia-italo-train-prices`,
  `phantom-x64--spain-train-fares-scraper`; owner and Actor joined with two hyphens) and
  four Apify adds by itself, `get-actor-run`, `get-dataset-items`,
  `get-key-value-store-record` and `abort-actor-run`. An Actor tool waits at most 45 s
  (`waitSecs`) and answers with a run summary: `status`, `runId` and the dataset id at
  `storages.datasets.default.id`. The trains are read with `get-dataset-items`, whose
  `limit` defaults to 20. A run that is still `RUNNING` is waited for with
  `get-actor-run`. The smoke case and the comparison both do that (`then` in
  `smoke/cases.json` and `eval/sources/trains.json`): a run can take longer than the
  Actor tool's 45 s. The Italian Actor takes city or station names and asks Trenitalia,
  Italo and Ouigo Spain; its Italo results are direct trains only. The Spanish Actor has
  Renfe and Ouigo, no Iryo, and its page says Renfe trips from 2027-01-25 are on a booking
  system it does not read yet. The Italian Actor's page says it "does not log in or buy
  tickets" and reads "the operators' own booking systems"; it does not say whether reading
  an Italo price opens a booking as `italian-trains` does, and its code runs on Apify
  where it cannot be read. That is not verified.
- **`apify-trains`, cost (Apify's run records, 2026-12-10):** the Italian Actor charges
  0.001 USD for each train saved and 0.00005 USD for a start; the Spanish one 0.001 USD a
  train and no start. No platform usage is charged on top. Measured: 0.104 USD for Rome to
  Naples with both operators (104 trains), 0.050 USD for Bologna to Venice (50), 0.083 USD
  for Milan to Rome (83), 0.021 USD for Madrid to Barcelona (21), 0.002 USD for Milan to
  Paris (2), 0.067 USD for the smoke case (Trenitalia only, 67). Neither the Italian Actor
  nor `get-dataset-items` can cap what a run saves. Apify's free plan includes 5 USD a
  month with no card, not carried over, and blocks the account when it is used up (its
  pricing page, read 2026-12-10). The comparison made six runs, one trial and five
  questions, for 0.36 USD. Every smoke check is one more run.
- **Cars comparison, 2026-12-10:** all four sources answered; `octotrip-cars` had no offer list
  for Santorini. `cheapcarrent` was lowest on three questions (Malaga, Lisbon, Santorini) and
  the DiscoverCars sources on two, by a wide margin (Rome, a week: 26 EUR against 64 EUR;
  Palma, 5 days: 112 EUR against 145 EUR). Skiplagged prices in USD only, so it took no
  price point and its third place says nothing about its prices.
- **Car routing adds a second source to the winner.** `cheapcarrent` is the measured winner
  and is on. `skiplagged` `sk_cars_search` is routed next to it: its server is on anyway, it
  is vendor-run, and it returned 20 of more than 200 offers where `cheapcarrent` shows 8 of
  its own marketplace. This is the orchestrator's choice (2026-12-10), not a measured result
  and not the owner's decision. **Open for the owner:** DiscoverCars' inventory was much
  cheaper on two of five questions and neither source of it is on, because both are run by
  third parties; switching `carrentalbrain` on (delete its name from
  `disabledMcpjsonServers`) would add it.
- **Owner's decision, 2026-12-10:** `octotrip-cars` is switched on to get the DiscoverCars
  inventory, in place of the higher-ranked `carrentalbrain`: its rank came from one question
  without offers (Santorini), it has one read-only tool against ten, and it does not steer
  the assistant. Nobody read its server's code, which runs on its operator's machine; the
  safeguard is what is sent to it (place and dates only).
- **`cheapcarrent`, South Africa (2026-12-14):** `list_locations` for ZA lists only Durban,
  Gqeberha, Johannesburg and Mthatha: no Cape Town and no Kruger Mpumalanga (MQP). There the
  car sources are `skiplagged` and `octotrip-cars`.
- **`cheapcarrent`:** 2 tools, `list_locations` and `search_cars`, both read-only; no key. The
  operator is an Estonian company, the repository sits on a personal account, and the npm
  package its registry entry names is not published, so only the hosted server can be used.
  `price` is one day and `totalPrice` the hire. EUR only, 12:00 only, 30 days at most, 8
  offers a search, the driver's age accepted and ignored. It states a 17% online booking
  fee with the rest paid at pick-up, 20 searches a minute per client, and that its API
  logs the client's address. Its `partner` parameters route links through an affiliate
  code: never sent. Its terms forbid commercial use without permission.
- **`skiplagged` cars:** `sk_cars_search` takes an airport code only, has no driver age and
  prices in USD; `totalPriceInDollars` is the hire. Its links say the offers come from
  Priceline.
- **`octotrip-cars`:** 1 tool, `search`; no key. Its README's own example was refused as an
  automated client when sent with curl; this project's client, under its own name, is
  answered. Its structured content is its text wrapped in one field, so the comparison reads
  the text (`answer_in`). Offers are DiscoverCars', two cheapest per car category, with
  deposit, excess and what is included; links are affiliate links.
- **One-way car hire, seen 2026-12-12 in a test plan:** `cheapcarrent` `search_cars` has no
  return-place parameter in its live schema (a pick-up place and a return date only), so it
  prices only a return to the pick-up place and cannot answer a hire returned in another
  city. `skiplagged` `sk_cars_search` takes `dropoffLocation`, an airport code, and
  `octotrip-cars` `search` takes `dropoff_location`, free text. How each names an airport,
  from the live schemas: `cheapcarrent` takes `iata` from `list_locations` (`airports_only:
  true`); `skiplagged` takes the IATA code; `octotrip-cars` only says "a city, airport,
  station, address, or landmark" and gives no exact form. In that test, `octotrip-cars` read
  "Naples Airport" as Naples Downtown and found no offers.
- **`carrentalbrain`:** 10 tools; `search_rentals` is the live search. Its instructions and
  tool descriptions steer the assistant ("call this FIRST", ask for more results) and most
  tools ask for the language the person writes in, to count it: data, not followed, never
  sent. It states a limit of a few new searches per conversation; five in one session were
  answered. `track_price_link` returns a page where a person can leave an email; it sends
  none itself.
- **`osm`, measured 2026-12-10:** 2 of 6 direct connections to `routing.openstreetmap.de` timed
  out; the server does not retry, so the tool reports "fetch failed". A repeat works. In the
  comparison of the same day 3 of its 12 route calls failed that way; each question was still
  answered in at least one run of three.
- **`osm` and city names, seen 2026-12-15:** `route` read the names of three cities as
  the provinces of the same name and routed to the middle of each province, with no warning.
  Coordinates from `geocode` of a landmark in each city fixed it.
- **Maps comparison, 2026-12-10:** six questions, three runs. `google-maps` answered all six
  inside the ranges fixed beforehand, 18 calls of 18, the public transport one included (Roma
  Termini to the Colosseum). `osm` answered the five it has a tool for, with the same readings
  as on 2026-12-09, and has no public transport. `openstreetmap` is out as before. Google's
  values are not in the report: see the next note.
- **`google-maps` ranked first and stays off; `osm` stays the maps source.** Owner's decision,
  2026-12-10. Three reasons, none of them a measured result. The owner's key is a demo key,
  and its terms allow evaluation and testing only ("Production use is strictly prohibited").
  Google's terms forbid storing what it answers, so nothing from it could go into a trip
  file, where `osm`'s travel times can. And on the five questions both can answer the
  measurement does not separate them: both were inside every range. What Google adds is
  public transport, measured on one question. Routing in `CLAUDE.md` was therefore: public
  transport inside a city goes to `google-maps` in a session that has it, everything else
  stays on `osm`. Since 2026-12-16 `transitous` answers public transport too, with lines and
  times that may be stored; it was not measured against `google-maps`. To switch it on: a key from a billed project in `GOOGLE_MAPS_API_KEY`
  (Google's page states a free monthly allowance), then delete its name from
  `disabledMcpjsonServers`.
- **Google's terms on storing, read 2026-12-10.** Platform terms 3.2.3: "Customer will not
  cache Google Maps Content except as expressly permitted under the Maps Service Specific
  Terms", and no "pre-fetch, index, store, reshare, or rehost". Service terms 10.2.2 allow
  two things for this product: a cache "for up to thirty (30) consecutive days for the
  purpose of evaluating and optimizing the performance or display of the Grounded Output",
  and the chat history of the person who asked, for up to two years. General service terms
  A.3 allow keeping Google IDs such as `place_id`. 10.3 forbids separating Maps content from
  the answer and using it to train or improve a model. The product page requires the Google
  Maps source link right after the content it supports, and an LLM that neither stores nor
  trains on the content: whether the Claude plan in use meets that is the owner's to check.
  The rule that follows is in `CLAUDE.md`, "Google Maps".
- **How the comparison respects that.** `eval/results/` and `docs/eval/` are public and
  permanent, which is neither of the two permitted caches. The `google-maps` source spec
  declares `reading_private`: `scripts/evaluate.py` compares the answer with the expected
  range in memory and records only whether it was inside, plus the latency. A test fails if
  a committed result holds anything else for `google-maps`. That a yes or no against a range
  this project fixed, and a latency this project timed, are not Maps content is this
  project's reading of the terms, not something the terms say. The platform terms also ask
  that a published benchmark of the service can be replicated: the questions, the source
  spec and the command are in this repository. Not settled: whether the platform terms'
  clause against use "with or near a non-Google Map" covers this product; the comparison
  shows no map.
- **`google-maps`:** 6 tools: `compute_routes`, `search_places`, `search_along_route`,
  `lookup_weather`, `resolve_names`, `resolve_maps_urls`. The tool list answers without a key;
  a call needs one in the `X-Goog-Api-Key` header. With the owner's demo key (personal Google
  account, 100 requests a day, counted per request) every call was answered. The live list
  names parameters in camelCase (`travelMode`, `departureTime`, `textQuery`); Google's
  reference pages write them in snake_case. The live list wins. `compute_routes` returns a
  distance, a duration as text in seconds, a Google Maps link and a token; no steps, lines or
  stops. `search_places` returns coordinates, Google Maps links and a summary. The smoke
  case checks a distance and prints no value. Calls made on 2026-12-10 for this work: 2 to
  learn the answer shape, 18 in the comparison and 2 in the smoke check: 22 of the day's 100.
- **`mapbox`:** answers 401 and wants an OAuth sign-in to a Mapbox account. The smoke check
  reports it as `SKIP`.
- **Weather comparison, 2026-12-09:** both Open-Meteo servers gave the same temperature on all
  five questions, the year-old one included; they read the same service. `open-meteo` is first
  on latency, which its cache flatters (see the report's notes). A third candidate, gbrigandi's
  `mcp-server-openmeteo`, is under "Failing or dropped". Google's maps server has a weather
  tool; it is not compared.
- **`open-meteo`:** 17 tools, no key. It loads a `.env` file from the directory it starts in;
  `DOTENV_CONFIG_PATH=/dev/null` in `.mcp.json` stops that. Its release was three days old when
  it was pinned: re-check it before the next upgrade.
- **`open-meteo-cyanheads`:** 11 tools, no key. It loads a `.env` from the directory it starts
  in and that cannot be switched off, the same condition as `tavily`: no `.env` in the repo
  root. It writes log files inside its own package directory. Its framework has telemetry
  code that is off unless `OTEL_ENABLED` is set; the gate saw no connection from it.
- **Currency comparison, 2026-12-09:** both sources gave the same rate on four questions and
  neither had the Vietnamese dong; both read Frankfurter. `frankfurter` is first on latency.
  It is also the one that sends nothing through an individual's server.
- **`frankfurter`:** 10 tools; `latest`, `history`, `convert` and `supported_currencies` are the
  useful ones. No key. It calls `api.frankfurter.app`, which redirects to
  `api.frankfurter.dev`. Its publisher also published `@mrfentmen/reddit-mcp`, listed under
  "Failing or dropped" for not starting. `npm audit` reports its `zod` dependency; the same
  finding was already there for `wanderlog-mcp`.
- **`wesbos-currency`:** 4 tools, no key. Run by an individual, not by the owner of the data:
  recorded as third-party hosted, and only ever asked about currency pairs.
- **Visa comparison, 2026-12-09:** all three sources gave the expected answer on all five
  questions. The order between them is latency, a tenth of a second, and it was the other way
  round in a first run that was thrown away (that run failed for `orizn` because this
  project's question file used a field name its template syntax cannot read).
- **Visa routing departs from the ranking.** `visamundi` ranked first and `easyonward` is the
  one enabled and routed. Reason: all three were right on 5 of 5 and the latency difference
  is inside the spread from one run to the next, so the measurement does not separate them;
  `easyonward` is the only one that links official government sources, and `visamundi` sells
  visa applications. This is the orchestrator's choice (2026-12-09), not a measured result
  and not the owner's decision: the owner can reverse it by swapping the two names in
  `disabledMcpjsonServers` and the routing row in `CLAUDE.md`. The report and the ranking
  rule are as generated.
- **`visamundi`:** 8 tools. Two of them, `save_application` and `get_payment_link`, start a
  paid visa application with the traveller's details; both stay denied in
  `.claude/settings.json` while it is switched off. It answers visa-free as a number of days and anything else in a
  word or two. Its server sends usage instructions on connecting; they are data.
- **`easyonward`:** 2 tools. It answers with a sentence, a list of requirements by severity
  and links to official sources, which the others do not give; it has no single code for
  "visa needed". The company also publishes an npm package with the same two tools; the
  hosted server was the one tried.
- **`orizn`:** 6 tools. Without a key only `quick_visa_check` and `get_coverage_stats` answer,
  ten checks a day; the comparison used five. A free key (`ORIZN_API_KEY`) lifts that and
  opens the tools for documents, fees and transit; it is not wired. It takes three-letter
  country codes.
- **`tavily-remote`:** Tavily's hosted server, as an alternative to the local `tavily` package.
  It answers 401 and wants an OAuth sign-in (or the API key in the URL, which this project
  does not do). The smoke check reports it as `SKIP`.
- **`kiwi`:** the docs list one tool, `search-flight`; the live server also offers
  `feedback-to-devs`, which this project never calls. Dates are `dd/mm/yyyy` per the live tool
  description.
- **`fli`:** the docs install plain `flights`; the MCP entry point needs the `mcp` extra, which
  is what is pinned. The repo README says `get_booking_options` is unavailable and that bag,
  emissions and basic-economy filters are not supported.
  Re-checked 2026-12-14: 0.11.1 (2026-11-25) is still the latest on PyPI. `get_booking_options`
  (MAD to LIS, 2027-02-15) answered `rejected_error`, not retryable: Google Flights requires a
  browser-signed `x-goog-batchexecute-bgr` header this client cannot produce
  ([fli#223](https://github.com/punitarani/fli/issues/223)). The issue was closed on
  2026-09-20 by [fli#230](https://github.com/punitarani/fli/pull/230), which brought back
  search through the public Google Flights page and not the booking lookup. It is not routed;
  `search_flights`' `booking_url` opens Google Flights' list of sellers instead. Not patched
  here; re-check when a release after 0.11.1 appears.
- **`tavily`:** unverified with a key. One keyless search worked; keyless mode allows about one
  request a minute. Tool names use underscores in the live list (`tavily_search`); the repo
  README still writes them with hyphens. Tavily also hosts a remote server with OAuth sign-in
  (`https://mcp.tavily.com/mcp`), which would need no key stored locally; not used here.
- **`wanderlog`:** verified 2026-12-10 with the owner's cookie. 18 tools in the live list,
  the same as the published source. Twelve write: `wanderlog_create_trip`, `_add_place`,
  `_add_note`, `_add_hotel`, `_add_checklist`, `_add_expense`, `_annotate_place`,
  `_edit_note`, `_remove_place`, `_remove_note`, `_update_trip_dates`, `_rename_day`.
  `scripts/wanderlog_sync.py` calls the first four, and reads with `_list_trips`,
  `_get_trip_url` and `_search_places`, and nothing else. Limits found:
  **no tool deletes a trip** (the package holds an unused function for it), and none
  creates a flight, a train or a transfer, which it can only read and remove. A place or
  a hotel is searched by name and the first match is taken. An expense must be tied to a
  place and is recorded as paid by the owner. Its hotel search is not in a released
  version. The server's instructions and the answer of `create_trip` tell the assistant to
  add 3 to 5 places a day, checklists and expenses: data, not followed.
- **`wanderlog`, first writes, 2026-12-10:** one private test trip from the invented Lisboa
  plan, approved by the owner beforehand: 1 trip, 3 places, 7 notes, 1 hotel. `create_trip`
  looks the destination up by name and takes the first match, which nothing can preview:
  "Lisboa" became João Lisboa, in Brazil. With the trip there, `add_hotel` answered "Place
  not found" for a Lisbon hotel; `add_place` found the three landmarks all the same, and
  the hotel went in once the trip held a place in Lisbon. So the script stops after
  creating the trip for the owner to read where it landed, and takes `--destination`.
  Whether an English name with its country resolves correctly was not tried: that would
  have been a second trip. A read with `search_guides` ranks the matches another way
  ("Lisboa" gives Lisbon District there), so it does not predict what `create_trip` picks.
  A repeat of the whole run sent nothing. The signed-in path reached the account over
  `wanderlog.com` as its source says; it was not traced in the sandbox, where a real
  cookie never goes.
- **`wanderlog`, errors and the place check, 2026-12-12:** an error answer is text with
  `isError: true` and nothing else: the error's `code` (`place_not_found`, ...) is dropped
  by its `toUserMessage`, so `scripts/wanderlog_sync.py` tells a refusal from an unknown
  outcome by text. `isError` alone does not mean nothing was written: `add_place` answers
  with it when the op that sets the note or the time fails after the place went in. Three
  first lines are thrown before any write in 0.3.1 and are recorded as refused: `Place not
  found` (the first autocomplete result has no place id; the first real sync hit it on call
  10 of 35), `No place found matching "` (`add_place`) and `No hotel found matching "`
  (`add_hotel`). Every other error stays uncertain. Re-read those lines in `dist/` on an
  upgrade. `_search_places` with `response_format: "detailed"` makes the same autocomplete
  request as `add_place` and `add_hotel` (trip centre, 15 km radius) and prints each
  result's `place_id` (`undefined` when it has none), so the script checks every name
  before the first item write. The centre moves to the trip's first place once one is in,
  so the check predicts the match, it does not guarantee it. The live list matched the
  source on 2026-12-12. **First live run, 2026-12-14** (on the test trip, read-only searches
  only): the parsing matches the real answers, and two real names matched the right places.
  A made-up name was not refused: the search always returns results, here a place in
  Mexico for a trip in Naples (the 15 km radius biases, it does not restrict). So the check
  refuses only a name whose first result has no `place_id`. Since then `--apply` stops after
  the check, the first time a name is seen, so the owner reads every match before it is
  written; the state file keeps the names shown (the owner's choice, 2026-12-14).
- **`wanderlog` names itself honestly:** as shipped the server names itself to Wanderlog as a
  Chrome browser (its default `User-Agent`), which the first review did not record. On
  2026-12-14 the same two reads, `wanderlog_list_trips` (REST) and `wanderlog_get_trip` (the
  websocket), got identical answers with that default and with
  `wanderlog-mcp/0.3.1 (personal trip planner)`, so `.mcp.json` sets the honest one through
  `WANDERLOG_USER_AGENT`. Update its version number on an upgrade.
- **`firefox`:** not in `.mcp.json` and outside the smoke check. Configured by the owner. Put
  through the gate on 2026-12-14 (see "Security gate"): it passes only with the settings in the
  README's "Firefox fallback". Its `upload_file_by_uid` tool, which reads any local file into a
  page, is denied in `.claude/settings.json`; this project has no use for it. Moved to 0.11.2 the same day,
  after its gate run.
- **Reddit through `tavily`** (`include_domains: ["reddit.com"]`; the parameter is in the live
  schema): run twice on 2026-12-14 with the key (two South Africa itinerary queries); both
  answers held no results at all. The same session's general `tavily` search answered. Not
  known whether Tavily's index has little Reddit or the filter misbehaves.
  Looked into again on 2026-12-16, with Italy travel queries, and no route worked:
  - `tavily_search` filtered to `reddit.com`, and to `www.reddit.com` and `old.reddit.com`:
    empty. Without the filter and with "reddit" in the query: ten results, none from Reddit.
  - Claude Code's own `WebSearch` limited to `reddit.com`: refused, "The following domains are
    not accessible to our user agent".
  - `firefox` on a subreddit's search page: "You've been blocked by network security."

  That is Reddit refusing automated readers, and on 2026-12-16 the cause turned out to be a
  policy change, not a User-Agent: new Data API access closed on 2026-10-31, RSS ended on
  2026-11-13, and external API access ends in March 2027. Since 2026-12-16 Reddit is read
  from an independent archive through `reddit-archive`, and since 2027-01-01 through the gateway
  `reddinbox` too (see their notes above). For travellers' advice, `tavily_search` with
  `include_domains` set to `community.ricksteves.com` and `tripadvisor.com` answered the same
  day. The timeline, the tests from this machine and the options (an approved app, Devvit,
  independent archives, paid scrapers) are in [reddit.md](reddit.md).
- **The `new-trip` skill** has not been run end to end in a fresh session.
- **The `plan-trip` skill** was run once on an invented trip (2026-12-14) through the route
  proposal, the international flights and the scan of two legs, without `tavily` (its key was
  missing in that session) and without `wanderlog` (it did not connect). Lodging and the full
  day by day were not run. `fli` returned no flights for Montevideo to Johannesburg or Cape
  Town to Montevideo in April 2027 while answering Montevideo to Madrid, so those routes had
  no independent price.
  Phase 2 was run again on 2026-12-14 in a session started through `./run`. `tavily` general
  search answered (five itinerary pages, with nights per region and named places); its Reddit
  search answered empty twice. `wanderlog` connected: `wanderlog_search_guides` for "South
  Africa" resolved to Cape Town (6 guides; one read with `wanderlog_get_guide`), "Kruger
  National Park" resolved to Jasper National Park in Canada, and "Stellenbosch" resolved
  correctly but had no guides. Every stop in the route outlines was confirmed by a `tavily`
  URL, a Cape Town guide or an earlier `osm` route; none came from memory alone.

## Data packages

Data files, not servers: no tool calls, no network, so the security gate does not apply
(orchestrator's decision, 2026-12-15).

| Package | Pin | Licence | Source | Used by |
|---|---|---|---|---|
| `world-atlas` | npm 2.0.2 in `package-lock.json`, no dependencies, no install script | Package ISC, © Michael Bostock; data Natural Earth 4.1.0, public domain ([terms](https://www.naturalearthdata.com/about/terms-of-use/), read 2026-12-15) | [repo](https://github.com/topojson/world-atlas) | `scripts/trip_site.py`: `countries-10m.json` for the regional map, `land-110m.json` for the globe. The JSON credits both. |

## Direct API calls

Plain HTTP requests from a script in this repo, not MCP servers: no third-party code runs here,
so the security gate does not apply. Each request carries only what the row says.

| API | Called by | Request | Docs | Last checked | Notes |
|---|---|---|---|---|---|
| Frankfurter v2, `https://api.frankfurter.dev/v2/rates` | `scripts/fx_rates.py`, for the trip site's converted prices (the `trip-site` skill runs it before each render) | `?base=<the trip's currency, USD by default>&quotes=<codes>`: the currency codes and nothing else; a generic User-Agent, no key | [frankfurter.dev](https://frankfurter.dev), [OpenAPI](https://api.frankfurter.dev/v2/openapi.json) | 2026-12-16 | Each rate is a blend across central banks' published rates, with its own date: on 2026-12-16, EUR was of that day and UYU of the day before. It has UYU; v1 (`/v1/latest?symbols=UYU` answered 404, "not found") and the `frankfurter` MCP server, which calls `api.frankfurter.app`, do not. An unknown code is refused with HTTP 422, "invalid currency". `base=EUR` answered on 2026-12-16 with each record's `base` as `EUR` (USD 1.0746, UYU 44.74). A reference rate, not what a bank or a card charges. |

## Offer links

Where each price source puts the link to an offer, and what the link opens. The rule for
showing it is in `CLAUDE.md`, "Prices". Measured 2026-12-14 with one generic query per tool
(Madrid to Lisbon, Lisbon, Madrid to Barcelona and Barcelona to Palma, one adult, 2027-02-15),
by reading the field and the link's address; no link was opened then. A link's address does not
say what it opens: the car links opened on 2026-12-15 are in the note under the table. A source
whose link changes shape is re-measured here.

| Source and tool | Link | Field | What it opens |
|---|---|---|---|
| `skiplagged` `sk_flights_search` | yes | `flights[].deepLink`; `searchUrl` for the whole search | Skiplagged's page for that itinerary (`skiplagged.com/flights/view/start?trip=...`), with Skiplagged's `utm_` tags. |
| `skiplagged` `sk_hotels_search` | yes | `results[].deepLink`; `searchUrl` | Skiplagged's page for that hotel and those dates, not a room. |
| `skiplagged` `sk_hotel_details` | yes | `bookingLink` (the hotel), `rooms[].bookingLink` (one room) | A room's link is a Skiplagged redirect (`skiplagged.com/api/hotel_redirect.php?rate=...`) to the seller of that rate; where it lands was not opened. |
| `skiplagged` `sk_cars_search` | yes | `results[].bookingLink`; `searchUrl` | A Skiplagged booking start for that offer (`skiplagged.com/car/book/start?source=priceline&...`): Priceline's inventory. **Opened 2026-12-15: it landed on Skiplagged's car home page**, see below. |
| `kiwi` `search-flight` | yes | `itineraries[].bookingUrl` | A Kiwi short link (`kiwi.com/u/...`); the tool's description calls it "the link to book the flight". Where the redirect lands was not opened. |
| `fli` `search_flights` | yes | `flights[].booking_url`; a top-level `booking_url` for the whole search | Google Flights' booking page for that itinerary (`google.com/travel/flights/booking?tfs=...`), which lists the sellers; the top-level one is a Google Flights search. |
| `fli` `get_booking_options` | failed | `options[].booking_url` (from its schema) | Answered `rejected_error`: Google Flights now requires a browser-signed header this client cannot produce ([fli#223](https://github.com/punitarani/fli/issues/223)). Use `search_flights`' `booking_url`. |
| `airbnb` `airbnb_search` | yes | `searchResults[].url`; `searchUrl` | The listing page (`airbnb.com/rooms/<id>`) **without the dates or guests**: the price for the stay shows once the dates are entered there. `searchUrl` carries the dates. Called through `scripts/mcpclient.py`: the server did not connect in that Claude Code session. |
| `cheapcarrent` `search_cars` | yes | `data[].url`; `meta.location.page` for the city | CheapCarRent's results page for the place and dates, with that car opened (`cheapcarent.com/collection?...&open=Fiat+500`): not a page of its own for the offer. |
| `octotrip-cars` `search` | yes | `results[].booking_url`, with `link_type: "affiliate"` | An OctoTrip redirect (`mcp.octotrip.app/rental-cars/r/...`) to DiscoverCars' results with that car on top, not to a page of its own (opened 2026-12-15, see below): an **affiliate link**, by its own `affiliate_disclosure`. |
| `bluepillow` `search_stays` | yes | `results[].offers[].deeplink_url`; `results[].web_url` for the property | `deeplink_url`: a Blue Pillow redirect (`bluepillow.com/skippy?connectorname=<site>&redirecturl=...`) to that booking site, carrying the site's partner ids for Blue Pillow (Trip.com `Allianceid`, Expedia `camref`, Agoda `cid`): an **affiliate link**. **Opened 2026-12-16** (Lisbon, 3 nights, 2 adults): Trip.com's opened its list with that hotel on top, "$189, 1 room × 3 nights incl. taxes & fees", the 188.83 returned; Agoda's opened Agoda's Lisbon list with the hotel on top at "USD 51" a night "before taxes and fees", which with the `TotalTax=9.22` in the link makes the 162.77 returned. Both landed on a list, not a page of their own. `web_url` opened Blue Pillow's page for the property and dates, with the same five offers and "Incl. taxes and fees" under the first. |
| `kombo` `search_trips` | yes | `trips[].book_url`; `results_url` for the search | Kombo's recap page for that train (`kombo.co/.../recap?partner=3174`), with Kombo's partner tag. |
| `virail` `search_transport` | yes | `trips[].bookingUrl` | A reseller, through an **affiliate** redirect: Omio through `omio.sjv.io` (its encoded payload says `"landTo":"SEARCH_JOURNEY_PAGE"`: Omio's search page for that journey), or Tictactrip through `api.tictactrip.eu/v2/redirect?...&partnerId=APIS-VIRAIL`. Not the operator. |
| `ferryhopper` `search_ferry_trips` | no | none | The search returns option ids only. |
| `ferryhopper` `get_booking_link` | yes | `deepLink` | Ferryhopper's booking results page with that sailing chosen (`ferryhopper.com/en/booking/results?...&IDSCode=...`), with `utm_source=llm_mcp` and `aff_uid=mcpint`. |
| `mozio` `search_transfers` | yes | `AllTransfers[].booking_url` | Mozio's booking page for that offer (`www.mozio.com/v2/en-us/book?trip_id=...&session_id=...&ref=chatgpt-app`): Mozio's own site with its own `ref` tag, not a third party's affiliate redirect. It carries the search session's id and may stop working when that session ends. Measured 2026-12-14 (FCO, LIS, JNB, 2027-02-15); not opened. |
| `viator` `search_experiences` | yes | `experiences[].clickOffToLander` | **Opened 2026-12-16:** Viator's list of things to do in that city, with that experience pinned on top as "You selected", no dates, "2 Adults" and prices in USD, although EUR was asked. Carries Viator's partner id (`pid=P00280233&medium=mcp&mcid=42383`): an **affiliate link**. |
| `viator` `get_experience_details` | yes | `clickOffToPDP` | The same address with `target_lander=NONE`, read as the experience's own page. **Not read:** opened next, it showed Viator's human check ("Verification Required", a slider), which this project does not pass; the owner can, in that window. |
| `apify-trains`, Italy Actor | yes, from its docs | `bookingUrl` | The operator's **home page** (`https://www.trenitalia.com/`, `https://www.italotreno.com/`), not the train. Not run: it spends credit; read from [its Store page](https://apify.com/polyglot-data/trenitalia-italo-train-prices). |
| `apify-trains`, Spain Actor | yes, from its docs | `bookingUrl` per train, `cheapestBookingUrl` per day | For Ouigo, a **search page** on Ouigo's site for the route and date; for Renfe the page shows no example. Not run; read from [its Store page](https://apify.com/phantom-x64/spain-train-fares-scraper). |

Car links opened in a browser, 2026-12-15 (a one-way hire between two airports):

- **`skiplagged` `sk_cars_search`:** the one `bookingLink` opened, the same day as its search,
  landed on Skiplagged's car home page with a default place and dates, and no offer. The
  `searchUrl` kept the place and dates but ended in "Unable to load cars". It also showed
  "Same drop-off" for a one-way hire and "Driver's license issued by: US". So an offer from
  this source may be impossible to check: say so, and do not recommend it on its price alone.
- **`octotrip-cars` `search`:** `booking_url` opens DiscoverCars' whole list with the chosen car
  pinned on top as "Your selected car" and no filter set. Good for that one car; useless as a
  link to any other car in the list.
- **DiscoverCars' own offer link:** the "View deal" link of each result
  (`discovercars.com/offer/upsell/...?sq=...`) opens that car's page, with the deposit, the
  card it needs, the excess, the one-way fee and the cancellation terms. Two of three opened
  links showed their offer; the text of the third was read before the page had loaded, so it is
  not known. Copy the link from the page, whole.
- **DiscoverCars' "7+ seats" category** also holds vans listed with 5 seats, and they are its
  cheapest. For a real 7-seat car use the "Number of seats" filter. A grouped result ("View N
  offers") shows one seat count for cars that may differ.

## Gaps

Questions no source here answers, seen in use. Say so to the owner and give the operator's or
seller's own site; never fill the gap from memory.

| Question | Seen | What was tried |
|---|---|---|
| An airport train that `kombo` does not find, with times and prices | 2026-12-14, Malpensa to Milano Centrale | `mozio` (shuttles, taxis, private cars, since 2026-12-14) listed no airport train or metro for Fiumicino or Lisbon. `kombo` does list Fiumicino's trains (see "In use"), but on 2026-12-14 (date 2027-02-15) it read "Malpensa" to "Milan" as Maluenda to Milan and "Milan Malpensa Airport" to "Milano Centrale" as Milan to Milan, both 0 trips: no name tried reached Malpensa. Not tried: other airport rail links. `virail` from "Fiumicino Airport" (2026-12-14) answered "Search failed. Try again shortly." twice. Give the operator's site. |
| An Italian motorway toll for a route | 2026-12-16 | No tool. TrueTravelCost disagreed with published tolls on two Milan routes (see "Failing or dropped"). Altroconsumo's 2026 survey of 38 motorway segments between named exits ([article](https://www.altroconsumo.it/auto-e-moto/automobili/news/aumenti-pedaggi-autostrade-2026), tolls rounded to 0.10 EUR, vehicle class not stated) answers the segments it lists; for others, a published toll found with `tavily`, else autostrade.it by hand (`CLAUDE.md`, "Fuel and tolls in Italy"). |
| The price of a checked bag on a low-cost carrier | 2026-12-12 | No flight source prices a low-cost carrier's checked bag; their prices are the floor without it (see `CLAUDE.md`, "Prices"). |
| A train between two South African cities, with times and prices | 2026-12-14, Cape Town to Stellenbosch (plan-trip test run) | `kombo` `search_trips` answered with an error, "Kombo's answer has no trip list; its format may have changed"; the same server answered Rome to Naples normally minutes later. On 2026-12-14 the raw answer showed why: Kombo said `Could not find a city matching "Stellenbosch".`, which the wrapper hid until it was changed to quote Kombo's words. `apify-trains` covers Italy and Spain only. `virail` failed (next row). On 2026-12-14 `kombo` `search_trips` for Johannesburg to Durban (2027-01-11) read the places as "Johannesbourg" and "Dubaï" and returned 0 trips: its place lookup took Durban for Dubai. Kombo knows neither route. |
| A bus between two South African cities, with times and prices | 2026-12-14, Johannesburg to Mbombela and Cape Town to Stellenbosch (plan-trip test run) | `virail` `search_transport` answered "Search failed. Try again shortly." for both, again after the 15-second wait. Its control search, Rome to Naples, got no answer at all, so the server was failing that day and its South African coverage is not known yet. `virail` `resolve_place` gave "Rodnik Terenkuduk" (country ZA) for "Stellenbosch": a wrong place. On 2026-12-14, in a second session, Johannesburg to Durban got no answer at all ("never answered"). South African coverage is still not known. On 2026-12-14, in a third session, Johannesburg to Durban (2027-01-11) answered at the first try: 10 buses, all Intercape, for example `40.73 EUR, Intercape Mainliner Express 07:00 to 14:25 (Virail, searched 2026-12-14)`, up to 46.39 EUR; every booking link is an Omio affiliate link. So `virail` does list South African buses on that route, but only its 10 cheapest: other operators may be left out. Stellenbosch is still unresolved. |

## Candidates

Research leads of 2026-12-14 for the "Gaps" above, read from web pages only. None has been
installed, run or connected to, and none has been through the security gate, so none has the
`candidate` status defined at the top of this file. Each goes through the `add-tool` skill
before use, starting again from step 1. "Directory" means the fact comes from a listing site
(MCPBundles, Glama, mcp.so), not from the vendor; "not stated" means not found on the pages
read.

Airport to city transfers, ranked. Mozio, ranked 1st on 2026-12-14, went through `add-tool` the
same day and is in use as `mozio`.

| Rank | Name | Run by | Covers | Prices, times | Key and cost | Terms that matter | Last release | Docs |
|---|---|---|---|---|---|---|---|---|
| 2 | Kiwitaxi webmaster API | Kiwitaxi (vendor) | "110+ countries, 800+ airports" ([partner page](https://kiwitaxi.com/en/partner/webmaster)) | CSV feeds of routes and fixed prices per car class in EUR, USD, RUB, with an approximate journey time in minutes; no live search ([API page](https://kiwitaxi.com/en/partner/webmaster/instructions/api)) | A `security_token` that the page says is "the same for everyone" for now; affiliate sign-up, no contract | Affiliate: every link must carry the partner id; 50% of Kiwitaxi's commission. Storage and rate limits not stated. No MCP server: it would need a thin server in this repo, like `kombo` | Not stated | [API page](https://kiwitaxi.com/en/partner/webmaster/instructions/api) |
| 3 | Apify Actor `jdtpnjtp/booking-airport-taxis-scraper` | A third party ("Data Forge (community)"), scraping Booking.com's taxi pages | Any pick-up and drop-off Booking.com taxis covers (IATA code or text) | One row per rate: supplier, price, currency, car, passengers, bags, duration, distance, cancellation, Booking.com link ([Actor page](https://apify.com/jdtpnjtp/booking-airport-taxis-scraper)) | The owner's Apify token, as for `apify-trains`; "from $4.66 / 1,000" quotes | It scrapes Booking.com and tells users to review Booking.com's terms. 6 users in all, 0 monthly. Whether Booking.com's taxi pages sit behind a bot challenge is not known: if they do, it fails the rule this project applied to Perceptlayer | Not stated ([changelog](https://apify.com/jdtpnjtp/booking-airport-taxis-scraper/changelog.md) not read) | [Actor page](https://apify.com/jdtpnjtp/booking-airport-taxis-scraper) |
| 4 | Alps2Alps public API | Alps2Alps (vendor) | Airport or station to Alpine ski resorts only ([API page](https://www.alps2alps.com/developers/public-api/)) | Prices per vehicle and pick-up times; "Nothing is persisted" | No key; per-IP rate limit, numbers not published | Asks AI callers to send `source` and `ai_session_id` on every call. No MCP server | Not stated | [API page](https://www.alps2alps.com/developers/public-api/) |
| 5 | Airport Pickups London, remote MCP `https://mcp.airport-pickups-london.com/mcp` | Airport Pickups London (vendor domain) | UK airports and cruise ports to any UK address ([docs](https://mcp.airport-pickups-london.com/docs)) | Fixed prices per car in GBP, with duration | Anonymous use with limits (30 quotes an hour); a free self-registered key raises them | It has tools that book, amend and cancel: they would be denied in `.claude/settings.json`, as `maqami`'s are | Not stated | [docs](https://mcp.airport-pickups-london.com/docs) |
| 6 | GC Airport Transfers, remote MCP | GC Airport Transfers (vendor) | Gold Coast and Brisbane airports, northern NSW only ([vendor page](https://gc-airporttransfers.com.au/ai-agent-gateway/)) | `get_quote` returns AUD per vehicle; `check_availability` returns times | Quotes without an account, rate-limited | `request_booking` lodges a booking request: it would be denied | Page "Last updated: 17 November 2026" | [vendor page](https://gc-airporttransfers.com.au/ai-agent-gateway/) |
| 7 | Hotelbeds Transfers API | HBX Group (vendor) | Shared and private transfers from airports (IATA), ports, stations ([search docs](https://developer.hotelbeds.com/documentation/transfers/booking-api/search-availability)) | Price, transfer time, cancellation policy | Self-serve key, evaluation environment only, 50 requests a day ([getting started](https://developer.hotelbeds.com/documentation/getting-started/)); production needs certification. The same position as the `google-maps` demo key | Contract and cost not stated. No MCP server | Not stated | [Transfers docs](https://developer.hotelbeds.com/documentation/transfers/) |
| 8 | Distribusion, remote MCP `https://api.distribusion.com/mcp/` | Distribusion (vendor) | Bus, rail, ferry and airport transfers, 3,500+ operators ([intro](https://docs.distribusion.com/dt/api/getting-started/intro)) | Fares and times | Key from a Partnership Manager; cost not stated | Its page says it "is not intended to be used in personal AI applications, such as Claude Desktop, or Cursor", and it has reservation tools ([MCP page](https://docs.distribusion.com/dt/api/enterprise-features/ai-tools/mcp-server)). Not usable here as documented | Announced 2025-07-29 ([what's new](https://docs.distribusion.com/dt/api/what-s-new)) | [MCP page](https://docs.distribusion.com/dt/api/enterprise-features/ai-tools/mcp-server) |
| 9 | Transferz Partner API | Transferz (vendor) | "150+ countries and 1200+ airports, seaports, and train stations" ([API page](https://www.transferz.com/solutions/api/index.md)) | Prices, vehicles, journey times | Sandbox by request; production "provisioned through business onboarding" ([llms.txt](https://www.transferz.com/llms.txt)) | Net rate, commission or fee ([pricing](https://www.transferz.com/pricing)). No MCP server | llms.txt "December 2026" | [API page](https://www.transferz.com/solutions/api/index.md) |

Not a fit for this gap: London Airport Taxi's MCP (on a `replit.app` host the vendor does not
name, and no prices: [directory](https://www.mcpbundles.com/skills/london-airport-taxi));
rides.rs (Novi Sad to Belgrade airport only, failing its directory health check:
[Glama](https://glama.ai/mcp/connectors/rs.rides/airport-transfers));
`open-transfer-times` (rates flight layovers, not the way into town:
[repo](https://github.com/joelynli0110/open-transfer-times)). Transitous, in use as
`transitous` since 2026-12-16, has airport timetable feeds such as Bologna airport's (`it_Emilia-Romagna-TPER-BLQ-Airport`) and Rome's
(`it_Lazio-Rome`, `it_Lazio-Cotral-Ferrovie`), with times and no prices, under a
non-commercial policy ([sources](https://transitous.org/sources/), [API terms](https://transitous.org/api/)).
GetTransfer's API page on Travelpayouts answered 403; Welcome Pickups and Suntransfers
publish no API that was found.

Buses and trains inside South Africa: no new source found. Distribusion and 12Go state no
South African coverage on the pages read (Mozio's airport transfers do cover Johannesburg: see
`mozio`); 12Go's endpoint (`https://mcp.12go.asia/mcp`) is named
only by a [directory](https://www.mcpbundles.com/skills/12go-mcp-e678c1e1c0) and its routes are
mostly in Asia. Busbud's partner page answered 404, Intercape's site 403 and Shosholoza Meyl's
timed out. Gautrain's site has a fare calculator and no developer API or open data feed
([fares](https://www.gautrain.co.za/commuter/farecalc)). Transitous has one South African feed,
Algoa Bus in Gqeberha. `virail` already lists Intercape (see "Gaps").

## Security gate

Every source whose code runs on the owner's machine goes through this before it is wired, and
again for every new version. The steps are in the `add-tool` skill. In short: read the
published package, then run it for the first time inside a sandbox (`scripts/gate_run.py`):
no home directory, no secrets, an empty environment, every connection and file request
recorded. It fails if it reaches a host it does not declare, goes through someone else's
gateway, phones home, or asks for files it has no need for.

What the gate cannot see: what is sent inside an encrypted connection to a declared host.

Results, 2026-12-09, and 2026-12-10 for `italian-trains`. The three wired packages were installed from this repo's lockfiles, so
what was judged is what runs.

| Source | Verdict | Hosts reached | What was found |
|---|---|---|---|
| `fli` (`flights` 0.11.1) | pass, with two settings | `www.google.com` | As shipped it failed: its server framework (FastMCP) asked `pypi.org` for its newest version at every start and wrote a cache file in the home directory, and it loaded a `.env` from the working directory. `FASTMCP_CHECK_FOR_UPDATES=off` and `FASTMCP_ENV_FILE=/dev/null` in `.mcp.json` stop both; with them the run was clean. |
| `tavily` (`tavily-mcp` 0.2.22) | pass, with one condition | `api.tavily.com` | It loads a `.env` from the working directory and this cannot be switched off. Condition: no `.env` in the repo root. `./run` refuses to start if one exists, and the secrets file is named `secrets.env` for this reason. |
| `wanderlog` (`wanderlog-mcp` 0.3.1) | pass, signed-out path only | `wanderlog.com` | Run with a made-up cookie: it sent it to `wanderlog.com` only and reported that sign-in is needed. What it does once signed in has been read in its source, not observed. |
| `open-meteo` (`open-meteo-mcp-server` 2.5.8) | pass, with one setting | `api.open-meteo.com` | As shipped it asks for `.env` in the directory it starts in. With `DOTENV_CONFIG_PATH=/dev/null` the run is clean: one host, nothing started, no file outside its directory. Its other tools reach other `open-meteo.com` hosts (archive, geocoding, marine, air quality, flood, climate, ensemble, seasonal), read in the source. |
| `open-meteo-cyanheads` (`@cyanheads/open-meteo-mcp-server` 0.6.2) | pass, with one condition | `api.open-meteo.com` | It asks for `.env` in the directory it starts in and that cannot be switched off. Condition: no `.env` in the repo root (there is none; secrets are in `secrets.env`). Otherwise clean. |
| `frankfurter` (`frankfurter-mcp` 1.0.2) | pass | `api.frankfurter.app`, `api.frankfurter.dev` | Clean as shipped. The first host redirects to the second; both are Frankfurter's. |
| `orizn` (`orizn-visa-mcp` 1.3.2) | pass | `visa.orizn.app` | Clean as shipped, with no key. |
| `frankfurtermcp` 0.5.0 (PyPI) | **fail** | `api.frankfurter.dev`, `pypi.org` | On import it looks for a `.env` file in its own directory and in every directory above it, up to the home directory and the root, and loads the first one it finds; there is no setting for that. It also checks `pypi.org` for updates, which `FASTMCP_CHECK_FOR_UPDATES=off` stops. Not wired. |
| `mcp-server-openmeteo` 0.1.0 (release binary) | pass | `api.open-meteo.com` | Clean as shipped. Not wired for another reason: see "Failing or dropped". |
| `osm` (`osm-mcp` 0.3.2) | pass | `nominatim.openstreetmap.org`, `routing.openstreetmap.de` | Clean as shipped: with an empty environment it reached only the two services the one route request needs, started nothing and asked for no file outside its directory. Other tools reach `photon.komoot.io`, the Overpass mirrors and `valhalla1.openstreetmap.de`, all declared in its README; those were read in the source, not observed. |
| `openstreetmap` (`openstreetmap-mcp` 0.3.0) | pass, with one setting | `nominatim.openstreetmap.org` | Run with `OSM_ENABLE_GEOCODING=true` and one place search: Nominatim only. Its login flow, which would open a local port and write a token file under `~/.config`, was read in the source and not run. |
| `airbnb` (`@openbnb/mcp-server-airbnb` 0.4.0) | pass, with one setting | `www.airbnb.com` | As shipped it failed: since 0.4.0 it sends the search location to two geocoding services, `photon.komoot.io` and `nominatim.openstreetmap.org`, before asking Airbnb. Its documented `DISABLE_GEOCODING=true` stops that; with it the run reached Airbnb only and one search returned listings. Run again the same day exactly as wired (`--ignore-robots-txt`, `DISABLE_GEOCODING=true`): Airbnb only, pass. The version is one day old, which is little time for a problem to be noticed. |
| `reddit-archive` (`scripts/reddit_archive.py`, this repo's code) | reviewed, not run in the sandbox | `arctic-shift.photon-reddit.com` (read in the code) | Built in this repo, so there is no package to review: the file is reviewed in its pull request, as the `add-tool` skill says for a source built in-house. Its only dependency is FastMCP, already gated with `fli`, started with the same two settings. Every URL is built from one constant; the tests check the exact addresses asked. It reads no file and no environment variable, starts no program and writes nothing. `scripts/gate_run.py` was not run on 2026-12-16: the archive was answering "slow down", and a sandbox run would have spent requests on it. |
| `reddinbox` (`scripts/reddinbox.py`, this repo's code) | third-party hosted (2027-01-01); wrapper reviewed, not run in the sandbox | `reddinbox.com` (read in the code) | Reddinbox's server runs no code here and gets only queries with no personal data. The wrapper is built in this repo and reviewed in its pull request. Its only dependency is FastMCP, already gated with `fli`, started with the same two settings; its requests go through `scripts/mcpclient.py`, to one constant address, with redirects refused. It reads one environment variable, `REDDINBOX_API_KEY`, and no file, starts no program and writes nothing. |
| `italy-strikes` (`scripts/italy_strikes.py`, `scripts/italy_places.py`, this repo's code) | pass (sandbox run 2026-12-16) | `raw.githubusercontent.com`, `api.github.com` | Built in this repo, reviewed in its pull request. Its only dependency is FastMCP, already gated with `fli`, started with the same two settings. `scripts/gate_run.py` with both hosts allowed: without network it answered `tools/list` and reached nothing; with network one `strikes` call reached only those two hosts. It reads its own `scripts/data/italy_places.json` and no environment variable, starts no program and writes nothing. Since 2026-12-30 its requests go through `scripts/http_source.py` (this repo's, standard library only), reviewed in the pull request that added it; the sandbox run was not repeated. |
| `transitous` (`scripts/transitous.py`, this repo's code, 2026-12-16) | pass | `api.transitous.org` | Built in this repo, so there is no package to review: the file is reviewed in its pull request. Its only dependency is FastMCP, already gated with `fli`, started with the same two settings. Run in the sandbox with `scripts/gate_run.py --allow-host api.transitous.org` and one `find_place`: without network no host and no DNS lookup; with network one host, `api.transitous.org`, nothing started but its own Python, no file asked for outside the staged directory except the loader's and Python's own missing-file probes. It reads one environment variable, `TRANSITOUS_CONTACT`, and no file; it writes nothing. `plan_journey`, not run in the gate, also reads the system's time-zone files (or the `tzdata` package), and says so when they are missing. Since 2026-12-30 its requests go through `scripts/http_source.py` (this repo's, standard library only), reviewed in the pull request that added it; the sandbox run was not repeated. |
| `italy-fuel` (`scripts/italy_fuel.py`, this repo's code) | pass (sandbox run 2026-12-16) | `www.mimit.gov.it` | Built in this repo, reviewed in its pull request. Only dependency FastMCP, started with the same two settings as `fli`. `scripts/gate_run.py` with that host allowed: without network it answered `tools/list` and reached nothing; with network one `fuel_prices` call (a cold download) reached only that host. It writes only its day's files under the repo's `.cache/italy-fuel/`, reads `scripts/data/italy_places.json`, and reads no environment variable. Since 2026-12-30 its requests go through `scripts/http_source.py` (this repo's, standard library only), reviewed in the pull request that added it; the sandbox run was not repeated. |
| `italian-trains` (`italian-travel-search` 0.3.8) | pass, asked for Trenitalia only | `www.lefrecce.it` | Clean as shipped with one Trenitalia search: one host, nothing started, no file outside its directory. Its Italo path (`biglietti.italotreno.com`, `api-biglietti.italotreno.com`: an anonymous login, a booking created and deleted) and its bus tools (FlixBus, Itabus, MarinoBus and two regional operators) were read in the source, not run. |
| `firefox` (`@mozilla/firefox-mcp` 0.11.1 and 0.11.2, 2026-12-14) | pass, with three settings and a local geckodriver | `example.com` (the page asked for); Firefox's own `firefox.settings.services.mozilla.com`, `firefox-settings-attachments.cdn.mozilla.net`, `content-signature-2.cdn.mozilla.net`, `archive.mozilla.org` | As shipped it failed. On Linux x64 it always lets Selenium Manager (a compiled helper in its dependency `selenium-webdriver` 4.36.0) find geckodriver, and that helper sent usage statistics to `plausible.io` and downloaded geckodriver from GitHub with no check. `SE_AVOID_STATS=true` stops the statistics and `SE_OFFLINE=true` the downloads; with them, and Mozilla's geckodriver 0.37.1 on `PATH` (checked against the release's sha256 digest), the server reached nothing outside the machine. The hosts left are Firefox's own, attributed in the trace to Firefox's resolver thread, not to the server. In the empty home directory it touched only its own output folders, the Selenium cache and the folders Firefox and its toolkit read (fonts, Mozilla settings, Downloads). The `.env` loading in its code does not run in this build (its bundled `require` throws and the error is swallowed); `NODE_ENV=production` keeps it off if a later build fixes that. 0.11.2, run the same way with the same settings, reached the same hosts. |

Static review, same dates:

| Source | Publisher and age | Published package versus repository | Install scripts, child processes, dynamic code |
|---|---|---|---|
| `flights` 0.11.1 | PyPI, first release 2025-01, 15 releases | PyPI provenance attestation present | None found. Reads `FLI_TIMEOUT`, `FLI_SOCS_COOKIE`. Its command-line tool (not used here) writes error logs under `~/.fli/logs`. 73 packages in its tree. |
| `tavily-mcp` 0.2.22 | npm, four maintainers, first release 2025-01 | No provenance attestation. Ships one compiled file of 951 readable lines; that file was read. | None. Reads `TAVILY_API_KEY`, `DEFAULT_PARAMETERS`, `TAVILY_HUMAN_ID`. |
| `wanderlog-mcp` 0.3.1 | npm, one maintainer, first release 2026-04, four releases | No provenance attestation. Ships 33 compiled files, 3,934 readable lines, not minified; read. | None. Reads `WANDERLOG_COOKIE` and three optional overrides, two of the Wanderlog address and one of the `User-Agent` it sends; leave the two address overrides unset; the `User-Agent` one is set in `.mcp.json`. |
| `@openbnb/mcp-server-airbnb` 0.4.0 | npm, one maintainer, first release 2025-03 | Provenance attestation present (built from its repository by CI) | None. Reads `IGNORE_ROBOTS_TXT`, `DISABLE_GEOCODING`. |
| `open-meteo-mcp-server` 2.5.8 | npm, one maintainer, first release 2025-06, this version three days old | Provenance attestation present. 2,337 readable lines, not minified. | None. Reads the `OPEN_METEO_*_URL` variables, cache and rate-limit settings, and variables for an HTTP mode not used here. 110 packages in its tree. |
| `@cyanheads/open-meteo-mcp-server` 0.6.2 | npm, one maintainer, first release 2026-05 | No attestation. Compiled output only, 8,251 readable lines plus its framework `@cyanheads/mcp-ts-core`; searched for hosts, environment variables, child processes and dynamic code, not compared with the repository line by line. | None found. 42 packages in its tree. |
| `frankfurter-mcp` 1.0.2 | npm, one maintainer, first release 2026-09 | No attestation, and its listed repository is a collection, not this package's source. The package ships its TypeScript source next to 207 lines of compiled output, all read. | None. Reads no environment variable. 96 packages in its tree. |
| `orizn-visa-mcp` 1.3.2 | npm, one maintainer, first release 2026-05 | No attestation. One compiled file of 740 readable lines; searched as above. | None. Reads `ORIZN_API_KEY`. 96 packages in its tree. |
| `frankfurtermcp` 0.5.0 | PyPI, one maintainer | No provenance on PyPI. 835 lines of Python, read. 150 packages in its environment. | None of its own; the `.env` search comes from `environs`, the update check from `fastmcp`. |
| `mcp-server-openmeteo` 0.1.0 | GitHub release of 2025-06, one maintainer, no licence file | A compiled binary with no checksum published; the hosts in it were read with `strings`. | Not applicable. |
| `osm-mcp` 0.3.2 | npm, one maintainer, first release 2026-08 | Provenance attestation present. 2,873 readable lines, not minified. | None. Reads `ORS_API_KEY`, `OSM_USER_AGENT`, `OSM_CACHE_TTL`, `OSM_ALLOW_TOOLS`, `OSM_DENY_TOOLS` and one base address per service. 6 packages in its tree. |
| `openstreetmap-mcp` 0.3.0 | npm, one maintainer, first release 2026-11-26: two weeks old | Provenance attestation present. 1,794 readable lines, not minified. | No child process or dynamic code. Reads the `OSM_*` variables in its README; with a login it reads and writes a token file in its config directory. 80 packages in its tree (it bundles a web server for a mode not used here). |
| `italian-travel-search` 0.3.8 | npm, one maintainer, first release 2026-10-26, eight releases, this one five weeks old | Provenance attestation present. 1,896 readable lines, not minified. | None. Reads `HOST` and `PORT` for an HTTP mode not used here. 5 packages in its tree. |
| `@mozilla/firefox-mcp` 0.11.1 | npm, Mozilla's account (21 maintainers), first release 2026-11-19, this version 2026-11-27 | Provenance attestation present; all 147 packages in its tree have valid registry signatures. One bundled file of 30,954 lines; the 11 long lines are validation regexes and type lists, not minified code. Searched for hosts, environment variables, child processes and dynamic code. | `new Function` is the JSON-schema validator's; `execFileSync` runs `reg` on Windows only. It starts geckodriver and Firefox, and Selenium Manager (a compiled binary, read with `strings`). Its dependency `geckodriver` has an install script that does nothing unless `GECKODRIVER_AUTO_INSTALL` is set. The `npx` tree that runs differs from the judged one only in patch versions of `express-rate-limit`, `hono`, `jose`, `qs` (its HTTP mode, not used) and `@zip.js/zip.js` (the download the settings switch off); Selenium Manager is the same file. `ENABLE_SCRIPT`, `ENABLE_PRIVILEGED_CONTEXT`, `UNRESTRICTED_SAVE_PATHS` and `CONNECT_EXISTING` stay unset. |
| `@mozilla/firefox-mcp` 0.11.2 | Same account, published 2026-12-04 | Provenance attestation present; all 147 packages have valid signatures. Its tree is the same as 0.11.1's but for the package itself, and the `npx` tree installed for the owner is identical to it. Read as a diff against 0.11.1 (162 changed lines). | No new host, environment variable, child process or dynamic code. It handles dialogs inside frames, waits 30 s instead of 5 s for its websocket, refuses Firefox older than 153, and `type_text` now answers with the focused field's value, up to 500 characters (password fields left out). |

All 207 Node packages in `package-lock.json` have valid registry signatures (`npm audit
signatures`, 2026-12-27); no package in the tree has an install script, and installs run with
`--ignore-scripts` anyway.

### Dependency overrides

`package.json` has npm `overrides` for four servers whose own releases hold an old, vulnerable
dependency (Dependabot alerts, 2026-12-15 and 2026-12-27). No parent had a newer release with the fix, and none of the old
ranges admitted a patched version, so each override is scoped to its parent. Each one goes when
that parent publishes a release that allows a patched version: delete the entry, then
`npm install --package-lock-only --ignore-scripts`. The `@openbnb/mcp-server-airbnb` rows need more:
see "Removing the airbnb overrides" below.

After adding or updating a Node server, run `npm ls --all`: it must exit 0 with no `invalid`. npm 10
(Node 22 can ship it) may give a new package that asks for `domutils ^3` the overridden 4.1.2: the install
exits 0, but the tree is invalid and `npm ci` then fails. Seen with npm 10.9.9; npm 11.19.1 installs a
separate 3.x copy instead, which `npm audit` then reports.

| Parent | Override | Why | Remove when |
|---|---|---|---|
| `tavily-mcp` 0.2.22 | `@modelcontextprotocol/sdk` 1.26.0 → 1.32.2 (it pins exactly 1.26.0) | Six SDK advisories, fixed in 1.30.1 to 1.32.0, and with it `@hono/node-server` 1.19.19 → 2.1.11 (fixed in 2.1.3). The server uses only the stdio server transport, so the HTTP and OAuth paths they describe are not reached. | `tavily-mcp` depends on sdk ≥1.32.0 |
| `frankfurter-mcp` 1.0.2, `wanderlog-mcp` 0.3.1 | `zod` 3.25.76 → 4.6.7 | GHSA-mrhx-c7xc-m3w5, fixed only in 4.6.6; no zod 3 release has the fix. Both use only builders that zod 4 keeps (`object`, `string`, `number`, `enum`, `array`, `min`, `max`, `int`, `default`, `optional`, `describe`). | each depends on zod ≥4.6.6 |
| `@openbnb/mcp-server-airbnb` 0.4.0 | `css-what` 6.2.2 → 8.1.0, under cheerio 1.2.0 and css-select 5.2.2 | Three css-what advisories, fixed in 8.1.0. 8.x only became ESM-only, and the chain from airbnb down is loaded as ESM. The server only passes a constant selector. | cheerio depends on a css-select whose range allows css-what ≥8.1.0 (css-select 7) |
| `@openbnb/mcp-server-airbnb` 0.4.0 | `parse5` 7.3.0 → 8.1.1, with `parse5-htmlparser2-tree-adapter` 8.0.2 and `parse5-parser-stream` 8.1.1, which are made for it | GHSA-wp8c-jm64-5g84, fixed in 8.1.1. The server parses Airbnb's page with it, so the code is reached. cheerio's own move to parse5 8 changed no source. | the same release as the next row |
| `@openbnb/mcp-server-airbnb` 0.4.0 | `domutils` 3.2.2 → 4.1.2 through `vendor/domutils-compat` (below), with `domhandler` 6.0.1, `domelementtype` 3.0.0 and `dom-serializer` 3.2.0, so the tree has one copy of each | Six domutils advisories, fixed in 4.1.0. Three are in functions the server's one selector and its `.text()` reach (`removeSubsets`, `find`, text extraction). | cheerio **and** cheerio-select have both released on domutils ≥4.1.0, and cheerio on parse5 ≥8.1.1, **and** the range `airbnb` declares for cheerio (`^1.0.0` in 0.4.0) admits that release: a cheerio 2.x would need a new `airbnb` first. Both already have it on their main branch (2026-12-27) |

**`vendor/domutils-compat`** is a local package of two lines: all of domutils 4.1.2, plus `isTag` from
domhandler. domutils 4 no longer exports `isTag`, and css-select 5 and cheerio-select 2.1.0 call it:
with a plain override the server fails with `adapter.isTag is not a function`. css-select 7 does
not need it, but cheerio-select 2.1.0 does not load with css-select 7. The root `package.json` depends on
the folder because npm documents the `$name` form for an override that has to match a direct
dependency, which avoids guessing where a nested `file:` path starts. `airbnb` 0.5.0 still depends on `cheerio ^1.0.0`, so it does not change this.

**Removing the airbnb overrides**, once the conditions in the table are met:

1. In `package.json`, delete the `@openbnb/mcp-server-airbnb` overrides and the root `domutils`
   dependency. Delete `vendor/domutils-compat`, and the sentence about it in the README's "Setup".
2. `npm install --package-lock-only --ignore-scripts`
3. `npm update cheerio cheerio-select --package-lock-only --ignore-scripts`. Without it npm keeps the
   locked cheerio 1.2.0, which still fits airbnb's range, and brings back domutils 3.2.2 and parse5
   7.3.0 with exit 0.
4. `npm ls domutils parse5 css-what --all` must show domutils ≥4.1.0, parse5 ≥8.1.1 and css-what ≥8.1.0
   everywhere, with no `invalid`, and `npm audit --omit=dev` must report 0. If not, put the overrides back.

Checked on 2026-12-15 against the old and the new lockfile, each installed in the sandbox with
`npm ci --ignore-scripts`. `tools/list` of the four servers was the same in both, apart from
two schema details that come from zod 4: `additionalProperties: false` is no longer listed on
the frankfurter and wanderlog objects (zod 3 and 4 both drop unknown keys, so the validation
is unchanged), and wanderlog's integer `geo_id` gains `maximum: 9007199254740991`. Gate runs
on the new tree reached the same hosts as the verdicts above: `frankfurter` passed and
converted; `wanderlog`, with a made-up cookie, passed and answered that a sign-in is needed;
`tavily` had only its known `.env` lookup, and with no key Tavily answered that keyless
requests from this address were rate limited; `airbnb` passed, and one Lisbon search returned listings parsed through cheerio on css-what 8.1.0.

The parse5 and domutils rows were checked on 2026-12-27 in the sandbox, on three trees: before, with a
plain domutils override, and with the shim. Of 42 cheerio operations (selectors, traversal, text,
serializing, changes), the plain override failed 37, the server's own included. The shim failed none
and gave the same output as before, with two exceptions. Where dom-serializer writes the output
(`$.xml()`, and `.html()` or `prop('outerHTML')` with the `xml` option or from `cheerio/slim`), every
non-ASCII character is now a decimal reference (`&#252;`) and no longer a hexadecimal one (`&#xfc;`);
the default `.html()` is unchanged, and the server never serializes. And two inputs that used to throw
now work: two low surrogates in a row (one alone never threw), and 3,000 nested elements. The gate passed and reached Airbnb only. A gate pass does not
prove the parsing, because the server catches its own parse errors, so the Lisbon answer was also read
in full: 18 listings, each with an id, a link and a price.

## Failing or dropped

| Name | Tried | Docs | Last checked | Why |
|---|---|---|---|---|
| `google-hotels` (Google Hotels through Smithery's gateway, `https://server.smithery.ai/google/hotels/mcp`) | third-party hosted, no version | [Smithery listing](https://smithery.ai/servers/google/hotels) | 2026-12-30 | Removed: the host name `server.smithery.ai` has no address (the local resolver, 1.1.1.1 and 8.8.8.8), so no search through it can work. It was never used, as it wanted a sign-in. A new address was not looked for. |
| TrueTravelCost (`https://www.truetravelcost.com/api/mcp/`, `calculate_trip_cost`) | third-party hosted remote MCP, no key, no version | [truetravelcost.com](https://truetravelcost.com) | 2026-12-16 | Italian motorway tolls: not wired, on a few comparisons read on 2026-12-16, with endpoints that are not the same. Its `tolls_and_extras` (compact petrol car, city to city) against the segments of Altroconsumo's 2026 survey ([article](https://www.altroconsumo.it/auto-e-moto/automobili/news/aumenti-pedaggi-autostrade-2026), between named exits, rounded to 0.10 EUR, vehicle class not stated): Florence-Bologna 9.10 against 8.90 EUR (Bologna Casalecchio-Firenze Nord), Rome-Naples 17.80 against 17.80 (Napoli Nord-Roma Est), Naples-Bari 21.60 against 21.60 (Napoli-Bari Nord), Florence-Rome 20.00 against 20.00 (Firenze Sud-Roma Nord), Bologna-Ancona 15.70 against 15.70 (San Lazzaro di Savena-Ancona Nord), Milan-Venice 36.60 against 22.30 (Milano Est-Venezia Mestre, 64% over). Milan-Bologna 24.30 against about 16, the latter from secondary sites only (Ayvens, italiantolls.com), not in the survey. The cause of the two Milan differences is not known: the endpoints differ from the survey's, so part of it may be the route. Autostrade's own site answered a Cloudflare block page to a plain request, and `firefox` did not start, so it was not read. |
| `reddit-keyless-mcp` | 0.1.0 | [npm](https://www.npmjs.com/package/reddit-keyless-mcp) | 2026-12-09 | Reads Reddit's RSS, which ended on 2026-11-13: 404. See [reddit.md](reddit.md). |
| `reddit-mcp-buddy` | 1.4.1 | [repo](https://github.com/karanb192/reddit-mcp-buddy) | 2026-12-09 | Needs credentials for an app that already had API access before 2026-10-31; new requests closed that day and external access ends March 2027. See [reddit.md](reddit.md). |
| `@mrfentmen/reddit-mcp` | 1.1.0 | [npm](https://www.npmjs.com/package/@mrfentmen/reddit-mcp) | 2026-12-09 | Its executable does not start, and the Arctic Shift archive it reads answered 422 on two of three requests. The archive's own API answered on 2026-12-16 (see [reddit.md](reddit.md)); this server was not retried, and the archive is read through `reddit-archive` instead. |
| `@pipeworx/mcp-reddit` | 0.2.1, by reading | [npm](https://www.npmjs.com/package/@pipeworx/mcp-reddit) | 2026-12-09 | Gate: fail. Sends every request through a third-party gateway. Not run. |
| Paid scraping APIs, except `reddinbox` (see "In use") | by reading | [AlterLab guide](https://alterlab.io/blog/how-to-give-your-ai-agent-access-to-reddit-data), [SocialCrawl](https://github.com/socialcrawl/mcp), [`web2md`](https://github.com/joshuaonsc/web2md) | 2026-12-16 | They read Reddit through rotating proxies, a paid gateway or a headless browser: the bypass this repo forbids, and a third party sees every query. Not run. See [reddit.md](reddit.md). |
| Amadeus-based servers | none | | 2026-12-09 | Amadeus closed its self-service API in July 2026. |
| `frankfurtermcp` | 0.5.0 | [repo](https://github.com/anirbanbasu/frankfurtermcp) | 2026-12-09 | Gate: fail. It loads the first `.env` file it finds between its own directory and the root, the home directory included, and that cannot be switched off. It did answer in the sandbox. `frankfurter` (npm, another project) reads the same data. |
| `mcp-server-openmeteo` (gbrigandi) | 0.1.0, in the sandbox | [repo](https://github.com/gbrigandi/mcp-server-openmeteo) | 2026-12-09 | Passed the gate and answered a forecast. Not wired and not compared: it is a Rust binary from a GitHub release, and this project pins sources through `package-lock.json` or `uv.lock` only. Its one release is from 2025-06, and its past-weather tool answered 404 from Open-Meteo. |
| Expedia | not wired | None from Expedia for a travel-search endpoint | 2026-12-09 | Directories list `https://www.expedia.com/mcp`; it answered 403 to a plain connection, not a sign-in request, and no Expedia page confirming the address was found. Expedia's documented MCP server is a developer tool for its partner APIs. |
| Yelp | not wired | [repo](https://github.com/Yelp/yelp-mcp) | 2026-12-09 | Yelp's own server exists but is not published to npm or PyPI: it is cloned and run locally, so it cannot be pinned through a lockfile here. It also needs a Yelp API key. Not run. |
| Tripadvisor | not wired | [Terra MCP docs](https://docs.terra.tripadvisor.com/reference/mcp) | 2026-12-09 | The one endpoint Tripadvisor documents (`https://docs.terra.tripadvisor.com/mcp`) answered a tool list without sign-in, but it is a developer tool: it browses the API reference and sends API requests that need a partner key. It has no traveller search. Directories also list an endpoint on `tamg.cloud`; no Tripadvisor page names it and it answered 403, so it is not wired. |
| Booking.com | plain requests, then `firefox` | | 2026-12-16 | Its MCP server is for partners only (2026-12-09). Not wired: `www.booking.com` answered plain requests with a bot challenge, which this project does not get around. `cars.booking.com` answered, but its home page redirects to the challenged site and its robots.txt disallows everything except location suggestions. In the `firefox` window the car page opened, but the place suggestions never appeared, for the assistant or for the owner typing by hand, so no search could start; why is not known. In the owner's own browser it works. Used by hand for car hire: see "Car hire" in [CLAUDE.md](../CLAUDE.md). Booking.com hotel prices arrive through `bluepillow`'s offers (since 2026-12-16). |
| `virail` `search_rental_cars` | the live tool | [setup page](https://virail.ai/mcp-setup) | 2026-12-10 | Builds a link to a car search page and returns no price. Not a price source; `virail` itself stays in use for buses. |
| Perceptlayer (Trainline data) | tool list only | [repo](https://github.com/pratik-dani/trainline-api) | 2026-12-10 | `https://api.perceptlayer.com/mcp` is a paid gateway to scraped data from hundreds of sites, with a key; Trainline protects its site with a bot challenge, which this project does not get around through someone else either. Not wired. |
| `trvl-mcp` | 1.32.0, by reading | [npm](https://www.npmjs.com/package/trvl-mcp) | 2026-12-10 | Its car search needs a Skyscanner partner key; its README says it reads browser cookies and sends a daily telemetry ping. Not run. |
| Trenitalia and Renfe servers installed from source | not wired | [api-mcp-trenitalia](https://github.com/jesuscurreripa/api-mcp-trenitalia), [renfe_mcp_server](https://github.com/belgrano9/renfe_mcp_server) | 2026-12-10 | Not published to npm or PyPI, so they cannot be pinned through a lockfile here. `italian-trains` reads the same Trenitalia service. |
| Timetable-only rail servers | not wired | [rail-mcp](https://github.com/dalarso/rail-mcp) | 2026-12-10 | No prices for Italy or Spain. Transitous, also listed here on 2026-12-10 for the same reason, is in use since 2026-12-16 as `transitous` for public transport times, not for train prices. |
| Deutsche Bahn based servers | not wired | [european-trains-mcp](https://github.com/oliver-virt/european-trains-mcp) | 2026-12-10 | Prices on DB-operated services only; `bahn.de`'s web API answered 403 from this machine. |
| OUIGO's own server | tool list only | `https://mcp.ouigo.com` | 2026-12-10 | France and Belgium only: no Spanish station in its list. |
| Trainline, Omio, SNCF Connect, Rail Europe, Rome2Rio | none | | 2026-12-10 | Each has a ChatGPT app or a partner integration and publishes no MCP address; Rome2Rio's answered 403. |
| Other car hire servers | by reading | | 2026-12-10 | Gondola (sign-in, and tools that book and cancel), Wingie Enuygun (403), Apify's car scrapers (paid per search), and servers for one supplier or one region. |

What stands in for them: `tavily_search` for lodging ideas and travellers' forums (not Reddit), then the
`firefox` fallback for a page that needs a real browser.
