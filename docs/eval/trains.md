# Evaluation: trains

Measured 2026-12-10 on the owner's machine by `scripts/evaluate.py trains`,
3 run(s) per question. Do not edit by hand: rerun the script.

A price is what a search returned at that moment, not a quote. Each cell is the lowest
price of a train the source returned for one adult (median over the runs), with the
changes of that train. Buses, flights and carpools are left out.

## Ranking

| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |
|---|---|---|---|---|---|
| 1 | `apify-trains` | 5 of 5 | 5 of 5 | 3.5 | 43.0 s |
| 2 | `kombo` | 5 of 5 | 5 of 5 | 0 | 4.3 s |
| 3 | `virail` | 5 of 5 | 2 of 5 | 0.5 | 0.7 s |
| 4 | `italian-trains` (out: too many failures) | 3 of 5 | 3 of 5 | 1 | 13.4 s |

Order: enough questions answered, then questions with results, then questions where it
had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,
then latency.

## By question

| Question | `apify-trains` | `kombo` | `virail` | `italian-trains` |
|---|---|---|---|---|
| Rome to Naples, in 30 days (a bus is cheaper) | 13 EUR, 0 stop(s) | 15 EUR, 0 stop(s) | failed | 13 EUR, 0 stop(s) |
| Bologna to Venice, in 21 days (a bus is cheaper) | 13 EUR, 0 stop(s) | 14 EUR, 0 stop(s) | 13 EUR, 1 stop(s) | 14 EUR, 0 stop(s) |
| Madrid to Barcelona, in 30 days | 25 EUR | 26 EUR, 0 stop(s) | 25 EUR, 0 stop(s) | failed |
| Milan to Paris, in 45 days | 55 EUR, 0 stop(s) | 57 EUR, 0 stop(s) | failed | failed |
| Milan to Rome, in 120 days (hard: far ahead) | 18 EUR, 0 stop(s) | 19 EUR, 0 stop(s) | no result | 18 EUR, 1 stop(s) |

## Results returned and latency

| Question | `apify-trains` | `kombo` | `virail` | `italian-trains` |
|---|---|---|---|---|
| Rome to Naples, in 30 days (a bus is cheaper) | 104 results, 43.9 s | 25 results, 5.2 s | 0 results, 0.8 s | 49 results, 13.4 s |
| Bologna to Venice, in 21 days (a bus is cheaper) | 50 results, 34.1 s | 25 results, 3.0 s | 9 results, 0.8 s | 35 results, 7.4 s |
| Madrid to Barcelona, in 30 days | 21 results, 43.0 s | 25 results, 3.1 s | 10 results, 0.5 s | 0 results, 0.0 s |
| Milan to Paris, in 45 days | 2 results, 16.1 s | 5 results, 4.5 s | 0 results, 0.4 s | 0 results, 0.0 s |
| Milan to Rome, in 120 days (hard: far ahead) | 83 results, 43.7 s | 25 results, 4.3 s | 0 results, 0.7 s | 45 results, 17.2 s |

## Failures

- `virail`, Rome to Naples, in 30 days (a bus is cheaper): no answer to tools/call in the HTTP response
- `virail`, Bologna to Venice, in 21 days (a bus is cheaper): no answer to tools/call in the HTTP response
- `virail`, Madrid to Barcelona, in 30 days: no answer to tools/call in the HTTP response
- `italian-trains`, Madrid to Barcelona, in 30 days: tool returned an error: origin is required
- `virail`, Milan to Paris, in 45 days: no answer to tools/call in the HTTP response
- `italian-trains`, Milan to Paris, in 45 days: tool returned an error: origin is required

## Notes

Every source was asked for one adult, one way, prices in EUR, and read at its trains only. `kombo` returns at most 25 trains for one search, and not the 25 cheapest, so its lowest price can be above a train it did not list (Rome to Naples: 15 EUR against 13 EUR on `italian-trains`); a time window shows the rest. `virail` returns its 10 cheapest connections of any kind: where a bus, a carpool or a flight is cheaper it has no train to show (Rome to Naples, Milan to Paris, Milan to Rome), and the one train it had for Bologna to Venice needs a change. That is the gap this comparison was set up to measure. Its failures are its empty first reply to a search it has not cached; the later runs answered. `italian-trains` covers Italy only and was asked for Trenitalia only, so the two questions outside Italy fail by design and put it out under the ranking rule; on the three Italian questions it listed the most trains. `apify-trains` was run once per question, not three times, because every run spends the owner's Apify credit: its cells are one reading, not a median. It starts an Apify Actor run and its trains are read with a second call, so a search takes 16 to 44 s. It asked one Actor for Trenitalia and Italo (the three Italian questions and Milan to Paris) and another for Renfe and Ouigo (Madrid to Barcelona); it has no Iryo. It returned the whole day, which is why it is lowest or level everywhere: 104 trains for Rome to Naples (29 of them Italo, from 14.90 EUR), 50 for Bologna to Venice (12 Italo, from 12.90 EUR, the lowest of the route), 83 for Milan to Rome (24 Italo, from 29.90 EUR). Its lowest Trenitalia price matched `italian-trains`, which reads Trenitalia's own site, on Rome to Naples and Milan to Rome (12.90 and 17.90 EUR) and was 13.45 against 13.90 EUR on Bologna to Venice. The six runs made for this table and its trial cost 0.36 USD of Apify credit (0.001 USD a train, 0.00005 USD a start; the Spanish Actor has no start charge).
