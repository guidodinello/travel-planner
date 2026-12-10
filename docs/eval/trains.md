# Evaluation: trains

Measured 2026-12-10 on the owner's machine by `scripts/evaluate.py trains`,
3 run(s) per question. Do not edit by hand: rerun the script.

A price is what a search returned at that moment, not a quote. Each cell is the lowest
price of a train the source returned for one adult (median over the runs), with the
changes of that train. Buses, flights and carpools are left out.

## Ranking

| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |
|---|---|---|---|---|---|
| 1 | `kombo` | 5 of 5 | 5 of 5 | 1 | 3.0 s |
| 2 | `virail` | 5 of 5 | 2 of 5 | 2 | 0.8 s |
| 3 | `italian-trains` (out: too many failures) | 3 of 5 | 3 of 5 | 2 | 13.5 s |

Order: enough questions answered, then questions with results, then questions where it
had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,
then latency.

## By question

| Question | `kombo` | `virail` | `italian-trains` |
|---|---|---|---|
| Rome to Naples, in 30 days (a bus is cheaper) | 15 EUR, 0 stop(s) | no result | 13 EUR, 0 stop(s) |
| Bologna to Venice, in 21 days (a bus is cheaper) | 14 EUR, 0 stop(s) | 13 EUR, 1 stop(s) | 14 EUR, 0 stop(s) |
| Madrid to Barcelona, in 30 days | 26 EUR, 0 stop(s) | 25 EUR, 0 stop(s) | failed |
| Milan to Paris, in 45 days | 69 EUR, 0 stop(s) | failed | failed |
| Milan to Rome, in 120 days (hard: far ahead) | 19 EUR, 0 stop(s) | failed | 18 EUR, 1 stop(s) |

## Results returned and latency

| Question | `kombo` | `virail` | `italian-trains` |
|---|---|---|---|
| Rome to Naples, in 30 days (a bus is cheaper) | 25 results, 3.0 s | 0 results, 0.6 s | 49 results, 13.5 s |
| Bologna to Venice, in 21 days (a bus is cheaper) | 25 results, 2.9 s | 10 results, 0.7 s | 35 results, 7.5 s |
| Madrid to Barcelona, in 30 days | 25 results, 3.0 s | 10 results, 0.9 s | 0 results, 0.0 s |
| Milan to Paris, in 45 days | 3 results, 4.2 s | 0 results, 0.8 s | 0 results, 0.0 s |
| Milan to Rome, in 120 days (hard: far ahead) | 25 results, 5.5 s | 0 results, 0.8 s | 45 results, 16.5 s |

## Failures

- `virail`, Bologna to Venice, in 21 days (a bus is cheaper): no answer to tools/call in the HTTP response
- `italian-trains`, Madrid to Barcelona, in 30 days: tool returned an error: origin is required
- `virail`, Milan to Paris, in 45 days: no answer to tools/call in the HTTP response
- `italian-trains`, Milan to Paris, in 45 days: tool returned an error: origin is required
- `virail`, Milan to Rome, in 120 days (hard: far ahead): no answer to tools/call in the HTTP response

## Notes

Every source was asked for one adult, one way, prices in EUR, and read at its trains only. `kombo` returns at most 25 trains for one search, and not the 25 cheapest, so its lowest price can be above a train it did not list (Rome to Naples: 15 EUR against 13 EUR on `italian-trains`); a time window shows the rest. `virail` returns its 10 cheapest connections of any kind: where a bus, a carpool or a flight is cheaper it has no train to show (Rome to Naples, Milan to Paris, Milan to Rome), and the one train it had for Bologna to Venice needs a change. That is the gap this comparison was set up to measure. Its failures are its empty first reply to a search it has not cached; the later runs answered. `italian-trains` covers Italy only and was asked for Trenitalia only, so the two questions outside Italy fail by design and put it out under the ranking rule; on the three Italian questions it listed the most trains. A source that needs a key nobody supplied (`apify-trains`) is not in this table.
