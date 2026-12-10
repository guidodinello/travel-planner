# Evaluation: maps

Measured 2026-12-10 on the owner's machine by `scripts/evaluate.py maps`,
3 run(s) per question. Do not edit by hand: rerun the script.

There is no price in this category. Each cell is what the source answered: minutes of
travel, or the coordinates of the place. An answer outside the range the question fixed
beforehand is marked and does not count as a result. Google's terms do not allow its Maps
content to be stored, so for `google-maps` the value is checked and not written: its
cells say only whether the answer was inside the range.

## Ranking

| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |
|---|---|---|---|---|---|
| 1 | `google-maps` | 6 of 6 | 6 of 6 | 0 | 1.2 s |
| 2 | `osm` | 5 of 6 | 5 of 6 | 0 | 1.9 s |
| 3 | `openstreetmap` (out: too many failures) | 1 of 6 | 1 of 6 | 0 | 0.2 s |

Order: enough questions answered, then questions with results, then questions where it
had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,
then latency.

## By question

| Question | `google-maps` | `osm` | `openstreetmap` |
|---|---|---|---|
| Lisbon to Porto by car (expected 160 to 240 min) | inside the expected range, value not stored | 207 min | failed |
| Eiffel Tower to the Louvre Museum on foot (expected 40 to 75 min) | inside the expected range, value not stored | 50 min | failed |
| Munich to Salzburg by car (expected 80 to 140 min) | inside the expected range, value not stored | 102 min | failed |
| Where is the Sagrada Família, Barcelona (expected 41.39 to 41.42, 2.16 to 2.19) | inside the expected range, value not stored | 41.4035, 2.1744 | 41.4035, 2.1744 |
| Ushuaia to Punta Arenas by car (hard: a border and a ferry crossing; expected 420 to 900 min) | inside the expected range, value not stored | 522 min | failed |
| Roma Termini to the Colosseum by public transport (expected 5 to 30 min) | inside the expected range, value not stored | failed | failed |

## Results returned and latency

| Question | `google-maps` | `osm` | `openstreetmap` |
|---|---|---|---|
| Lisbon to Porto by car (expected 160 to 240 min) | 1 results, 1.4 s | 1 results, 3.8 s | 0 results, 0.0 s |
| Eiffel Tower to the Louvre Museum on foot (expected 40 to 75 min) | 1 results, 0.7 s | 1 results, 2.3 s | 0 results, 0.0 s |
| Munich to Salzburg by car (expected 80 to 140 min) | 1 results, 1.2 s | 1 results, 1.9 s | 0 results, 0.0 s |
| Where is the Sagrada Família, Barcelona (expected 41.39 to 41.42, 2.16 to 2.19) | 1 results, 1.7 s | 1 results, 0.2 s | 1 results, 0.2 s |
| Ushuaia to Punta Arenas by car (hard: a border and a ferry crossing; expected 420 to 900 min) | 1 results, 1.2 s | 1 results, 1.7 s | 0 results, 0.0 s |
| Roma Termini to the Colosseum by public transport (expected 5 to 30 min) | 1 results, 1.3 s | 0 results, 0.0 s | 0 results, 0.0 s |

## Failures

- `osm`, Lisbon to Porto by car (expected 160 to 240 min): tool returned an error: osm-mcp: fetch failed
- `openstreetmap`, Lisbon to Porto by car (expected 160 to 240 min): the source has no tool for a `route` question
- `osm`, Eiffel Tower to the Louvre Museum on foot (expected 40 to 75 min): tool returned an error: osm-mcp: fetch failed
- `openstreetmap`, Eiffel Tower to the Louvre Museum on foot (expected 40 to 75 min): the source has no tool for a `route` question
- `openstreetmap`, Munich to Salzburg by car (expected 80 to 140 min): the source has no tool for a `route` question
- `openstreetmap`, Ushuaia to Punta Arenas by car (hard: a border and a ferry crossing; expected 420 to 900 min): the source has no tool for a `route` question
- `osm`, Roma Termini to the Colosseum by public transport (expected 5 to 30 min): the source has no tool for a `transit` question
- `openstreetmap`, Roma Termini to the Colosseum by public transport (expected 5 to 30 min): the source has no tool for a `transit` question

## Notes

Car and foot travel times are without live traffic and without a departure time; the public transport question leaves at 10:00 local time a few days after the run. The expected ranges are wide on purpose: they catch a wrong place or a wrong unit, not a difference between routing engines. Each source was asked with place names, not coordinates, so finding the place is part of the question. A source with no tool for a kind of question fails that question. `osm` has no public transport tool, so it fails that one question; that is the measurement, not an error. `google-maps` was asked with the owner's demo key (100 requests a day). Its minutes and coordinates are compared with the range in memory and never written to this report or to `eval/results/`: Google's terms forbid caching or storing Maps content beyond 30 days, and this repository is public and permanent. Whether an answer was inside a range fixed beforehand, and how long the call took, are this project's own measurements. Mapbox needs a sign-in and is not in this table. The `osm` server keeps an answer it already gave for an hour and the comparison keeps one session open, so a repeated question can return at once; after a failed call the comparison starts the server again and that memory is lost, so its latency depends on how many calls failed in the run.
