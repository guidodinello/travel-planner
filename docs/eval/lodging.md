# Evaluation: lodging

Measured 2026-12-16 on the owner's machine by `scripts/evaluate.py lodging`,
3 run(s) per question. Do not edit by hand: rerun the script.

A price is what a search returned at that moment, not a quote. Each cell is the lowest
price per night the source returned (median over the runs).

## Ranking

| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |
|---|---|---|---|---|---|
| 1 | `skiplagged-hotels` | 5 of 5 | 5 of 5 | 3 | 0.5 s |
| 2 | `trivago` | 5 of 5 | 5 of 5 | 1 | 1.2 s |
| 3 | `bluepillow` | 5 of 5 | 5 of 5 | 1 | 1.5 s |
| 4 | `maqami` | 5 of 5 | 5 of 5 | 0 | 0.5 s |

Order: enough questions answered, then questions with results, then questions where it
had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,
then latency.

## By question

| Question | `skiplagged-hotels` | `trivago` | `bluepillow` | `maqami` |
|---|---|---|---|---|
| Lisbon, 2 adults, 3 nights, in 60 days | 31 USD | 61 USD | 36 USD | 67 USD |
| Tokyo, 2 adults, 5 nights, in 120 days | 32 USD | 101 USD | 52 USD | 114 USD |
| Buenos Aires, 1 adult, 2 nights, in 14 days | 20 USD | 43 USD | 21 USD | 70 USD |
| Hallstatt, 2 adults, 2 nights, in 45 days (a village) | 127 USD | 83 USD | 63 USD | 118 USD |
| Ushuaia, 4 adults in one room, 7 nights, in 300 days (hard: remote, far ahead, a group) | 68 USD | 38 USD | 84 USD | 223 USD |

## Results returned and latency

| Question | `skiplagged-hotels` | `trivago` | `bluepillow` | `maqami` |
|---|---|---|---|---|
| Lisbon, 2 adults, 3 nights, in 60 days | 20 results, 0.7 s | 25 results, 2.1 s | 19 results, 1.6 s | 19 results, 0.7 s |
| Tokyo, 2 adults, 5 nights, in 120 days | 20 results, 0.7 s | 25 results, 1.2 s | 19 results, 1.5 s | 19 results, 0.6 s |
| Buenos Aires, 1 adult, 2 nights, in 14 days | 20 results, 0.5 s | 25 results, 1.6 s | 19 results, 1.4 s | 15 results, 0.5 s |
| Hallstatt, 2 adults, 2 nights, in 45 days (a village) | 6 results, 0.5 s | 25 results, 0.8 s | 19 results, 1.2 s | 13 results, 0.4 s |
| Ushuaia, 4 adults in one room, 7 nights, in 300 days (hard: remote, far ahead, a group) | 5 results, 0.4 s | 25 results, 1.1 s | 19 results, 1.5 s | 6 results, 0.4 s |

## Failures

None.

## Notes

Every source was asked for the same stay: the adults of the question in one room, prices in USD, for a traveller browsing from the United States (a fixed generic market, not the owner's). Prices are per night for the whole room; a source that prices the whole stay is divided by the nights. Taxes and fees are not normalised: sources differ on whether a city tax is in the price, so check before comparing two specific offers. The lowest price is the cheapest thing a source returned, which can be a bed in a shared room on one source and a private room on another. Trivago takes coordinates and has no price sort, so it is read at the cheapest offer among the results it chose to return; Skiplagged and MAQAMI were asked cheapest first. Trivago, MAQAMI and Blue Pillow were asked around the city centre coordinates, MAQAMI and Blue Pillow within 5 km, so a village's search can reach its neighbours; Skiplagged takes a city name. Blue Pillow was asked cheapest first and is read at the cheapest of the booking sites' offers it lists for each property (`amount_per_night`); asked for 20 properties, it gave 19 with a priced offer on every question. Latency includes any wait a server asked for when it limited the rate.
