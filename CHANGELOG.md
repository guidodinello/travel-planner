# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Python 3.14 or newer is required (it was 3.12 or 3.13), and `.python-version` pins 3.14.
  On a machine that already has the project: `git pull`, then `uv sync --frozen`
- `scripts/wanderlog_sync.py` runs in the project's environment through uv, like the other
  scripts, instead of with whatever `python3` is on PATH

### Added

- `reddinbox`, a second Reddit source for when the archive does not answer: a thin server of this
  repo's (`scripts/reddinbox.py`) in front of a third-party gateway, without usernames or scores.
  It needs the optional `REDDINBOX_API_KEY`
- Initial project bootstrap with dev-standards baseline
- `plan-trip` skill: from a vague idea to a plan in phases (discovery, route options, transport
  leg by leg with a cheap scan before the full check, lodging, day by day); the template gains
  Preferences, Route and Transport sections, which the family page does not show; `new-trip`
  is now for a known destination and dates
- `wanderlog-sync` skill and `scripts/wanderlog_sync.py`: a confirmed trip file is created in
  the owner's Wanderlog account (trip, places, hotels, a note for each transfer), after a
  preview, without sending anything twice; day items take an optional `place:` sub-line
- Train and car hire sources chosen by measurement: `kombo` for trains (through a thin
  server of this repo's, `scripts/kombo_trains.py`), `cheapcarrent` for car hire with
  Skiplagged's car search next to it; `italian-trains`, `apify-trains`, `carrentalbrain` and
  `octotrip-cars` configured and switched off
- `apify-trains` measured in the trains comparison and switched on as the second train
  source: the whole day of a route in Italy or Spain, Italo next to Trenitalia
- Comparison harness follows a source that starts a job and answers with where its results
  are (`then`)
- Comparison harness reads a source at one kind of result (`only`), reads an answer from its
  text when its structured content only wraps it (`answer_in`), and decides the lowest price
  among the sources that share the majority currency
- Lodging sources chosen by measurement: Skiplagged for hotels, Airbnb for homes; Trivago and
  MAQAMI configured and switched off (Google Hotels through Smithery was removed: the host of
  its server has no address)
- Weather, currency and visa sources chosen by measurement: `open-meteo`, `frankfurter` and,
  for visas, `easyonward` (a tie the measurement did not separate; `visamundi` ranked first);
  `open-meteo-cyanheads`, `wesbos-currency`, `visamundi`, `orizn` and `tavily-remote`
  configured and switched off
- `trip-page` skill and `scripts/trip_page.py`: one offline HTML page per trip, in Spanish, for
  family to read on a phone; a privacy filter that fails closed; "Day by day" items in the
  trip template get a kind and sub-lines
- Comparison harness reads a number from a sentence and maps a source's wording to a fixed
  set of answers
- Maps comparison with `google-maps` and a public transport question: it ranked first and
  stays switched off (a demo key is for testing only); rules for Google Maps content, which
  may not be stored; the harness checks a `reading_private` source's answer without
  recording it
- Maps and ground transport sources chosen by measurement: `osm` for travel times and places,
  `ferryhopper` for ferries, `virail` for trains and buses; `openstreetmap`, `google-maps` and
  `mapbox` configured and switched off
- Comparison harness answers a category without prices with a reading checked against a range
  fixed in the question, and lets a source use a different tool per kind of question
- Smoke check reports `SKIP` for a server whose secret is not set or that needs an OAuth sign-in
- Comparison harness reads several offers per result, prices written as text and whole-stay
  prices, and can cap the runs of one source

## [0.1.0] - YYYY-MM-DD

### Added

- Project scaffolded
