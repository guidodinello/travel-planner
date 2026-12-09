# Evaluation: lodging

Measured 2026-12-09 on the owner's machine by `scripts/evaluate.py lodging`,
3 run(s) per question. Do not edit by hand: rerun the script.

A price is what a search returned at that moment, not a quote. Each cell is the lowest
price per night the source returned (median over the runs).

## Ranking

| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |
|---|---|---|---|---|---|
| 1 | `skiplagged-hotels` | 5 of 5 | 5 of 5 | 3 | 0.7 s |
| 2 | `trivago` | 5 of 5 | 5 of 5 | 2 | 1.5 s |
| 3 | `maqami` | 5 of 5 | 5 of 5 | 0 | 0.7 s |

Order: enough questions answered, then questions with results, then questions where it
had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,
then latency.

## By question

| Question | `skiplagged-hotels` | `trivago` | `maqami` |
|---|---|---|---|
| Lisbon, 2 adults, 3 nights, in 60 days | 13 USD | 52 USD | 67 USD |
| Tokyo, 2 adults, 5 nights, in 120 days | 56 USD | 81 USD | 120 USD |
| Buenos Aires, 1 adult, 2 nights, in 14 days | 19 USD | 38 USD | 41 USD |
| Hallstatt, 2 adults, 2 nights, in 45 days (a village) | 141 USD | 133 USD | 135 USD |
| Ushuaia, 4 adults in one room, 7 nights, in 300 days (hard: remote, far ahead, a group) | 61 USD | 57 USD | 195 USD |

## Results returned and latency

| Question | `skiplagged-hotels` | `trivago` | `maqami` |
|---|---|---|---|
| Lisbon, 2 adults, 3 nights, in 60 days | 20 results, 0.7 s | 25 results, 1.6 s | 19 results, 0.6 s |
| Tokyo, 2 adults, 5 nights, in 120 days | 20 results, 0.9 s | 25 results, 0.9 s | 19 results, 0.7 s |
| Buenos Aires, 1 adult, 2 nights, in 14 days | 20 results, 0.7 s | 25 results, 2.0 s | 19 results, 11.0 s |
| Hallstatt, 2 adults, 2 nights, in 45 days (a village) | 6 results, 0.6 s | 25 results, 1.1 s | 11 results, 0.5 s |
| Ushuaia, 4 adults in one room, 7 nights, in 300 days (hard: remote, far ahead, a group) | 8 results, 0.5 s | 25 results, 1.5 s | 6 results, 0.9 s |

## Failures

None.

## Notes

Every source was asked for the same stay: the adults of the question in one room, prices in USD, for a traveller browsing from the United States (a fixed generic market, not the owner's). Prices are per night for the whole room; a source that prices the whole stay is divided by the nights. Taxes and fees are not normalised: sources differ on whether a city tax is in the price, so check before comparing two specific offers. The lowest price is the cheapest thing a source returned, which can be a bed in a shared room on one source and a private room on another. Trivago takes coordinates and has no price sort, so it is read at the cheapest offer among the results it chose to return; Skiplagged and MAQAMI were asked cheapest first. Trivago and MAQAMI were asked around the city centre coordinates, MAQAMI within 5 km; Skiplagged takes a city name. Latency includes any wait a server asked for when it limited the rate.
