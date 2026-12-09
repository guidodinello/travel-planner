# Evaluation: maps

Measured 2026-12-09 on the owner's machine by `scripts/evaluate.py maps`,
3 run(s) per question. Do not edit by hand: rerun the script.

There is no price in this category. Each cell is what the source answered: minutes of
travel, or the coordinates of the place. An answer outside the range the question fixed
beforehand is marked and does not count as a result.

## Ranking

| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |
|---|---|---|---|---|---|
| 1 | `osm` | 5 of 5 | 5 of 5 | 0 | 0.0 s |
| 2 | `openstreetmap` (out: too many failures) | 1 of 5 | 1 of 5 | 0 | 0.1 s |

Order: enough questions answered, then questions with results, then questions where it
had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,
then latency.

## By question

| Question | `osm` | `openstreetmap` |
|---|---|---|
| Lisbon to Porto by car (expected 160 to 240 min) | 207 min | failed |
| Eiffel Tower to the Louvre Museum on foot (expected 40 to 75 min) | 50 min | failed |
| Munich to Salzburg by car (expected 80 to 140 min) | 102 min | failed |
| Where is the Sagrada Família, Barcelona (expected 41.39 to 41.42, 2.16 to 2.19) | 41.4035, 2.1744 | 41.4035, 2.1744 |
| Ushuaia to Punta Arenas by car (hard: a border and a ferry crossing; expected 420 to 900 min) | 522 min | failed |

## Results returned and latency

| Question | `osm` | `openstreetmap` |
|---|---|---|
| Lisbon to Porto by car (expected 160 to 240 min) | 1 results, 0.0 s | 0 results, 0.0 s |
| Eiffel Tower to the Louvre Museum on foot (expected 40 to 75 min) | 1 results, 0.0 s | 0 results, 0.0 s |
| Munich to Salzburg by car (expected 80 to 140 min) | 1 results, 0.0 s | 0 results, 0.0 s |
| Where is the Sagrada Família, Barcelona (expected 41.39 to 41.42, 2.16 to 2.19) | 1 results, 0.0 s | 1 results, 0.1 s |
| Ushuaia to Punta Arenas by car (hard: a border and a ferry crossing; expected 420 to 900 min) | 1 results, 0.0 s | 0 results, 0.0 s |

## Failures

- `openstreetmap`, Lisbon to Porto by car (expected 160 to 240 min): the source has no tool for a `route` question
- `openstreetmap`, Eiffel Tower to the Louvre Museum on foot (expected 40 to 75 min): the source has no tool for a `route` question
- `openstreetmap`, Munich to Salzburg by car (expected 80 to 140 min): the source has no tool for a `route` question
- `openstreetmap`, Ushuaia to Punta Arenas by car (hard: a border and a ferry crossing; expected 420 to 900 min): the source has no tool for a `route` question

## Notes

Travel times are without live traffic and without a departure time. The expected ranges are wide on purpose: they catch a wrong place or a wrong unit, not a difference between routing engines. Each source was asked with place names, not coordinates, so finding the place is part of the question. A source with no tool for a kind of question fails that question. Sources that need a key nobody supplied (Google's maps server, Mapbox) are not in this table. The `osm` server keeps an answer it already gave for an hour, and the comparison keeps one session open, so its second and third runs return at once and pull its median latency to near zero; a first answer took about two seconds for a route.
