# Evaluation: cars

Measured 2026-12-10 on the owner's machine by `scripts/evaluate.py cars`,
3 run(s) per question. Do not edit by hand: rerun the script.

A price is what a search returned at that moment, not a quote. Each cell is the lowest
total for the whole hire that the source returned (median over the runs), for the
cheapest car of any size.

## Ranking

| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |
|---|---|---|---|---|---|
| 1 | `cheapcarrent` | 5 of 5 | 5 of 5 | 3 | 0.9 s |
| 2 | `carrentalbrain` | 5 of 5 | 5 of 5 | 1 | 11.4 s |
| 3 | `skiplagged-cars` | 5 of 5 | 5 of 5 | 0 | 1.6 s |
| 4 | `octotrip-cars` | 4 of 5 | 4 of 5 | 1 | 3.7 s |

Order: enough questions answered, then questions with results, then questions where it
had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,
then latency.

## By question

| Question | `cheapcarrent` | `carrentalbrain` | `skiplagged-cars` | `octotrip-cars` |
|---|---|---|---|---|
| Malaga airport, 3 days, in 30 days | 17 EUR | 18 EUR | 22 USD | 18 EUR |
| Rome Fiumicino airport, 7 days, in 60 days | 64 EUR | 26 EUR | 34 USD | 26 EUR |
| Lisbon airport, 2 days, in 7 days | 9 EUR | 16 EUR | 12 USD | 17 EUR |
| Palma de Mallorca airport, 5 days, in 150 days | 145 EUR | 112 EUR | 118 USD | 112 EUR |
| Santorini airport, 4 days, in 45 days (hard: small island, off season) | 30 EUR | 31 EUR | 46 USD | failed |

## Results returned and latency

| Question | `cheapcarrent` | `carrentalbrain` | `skiplagged-cars` | `octotrip-cars` |
|---|---|---|---|---|
| Malaga airport, 3 days, in 30 days | 8 results, 0.9 s | 20 results, 4.1 s | 20 results, 1.7 s | 32 results, 3.3 s |
| Rome Fiumicino airport, 7 days, in 60 days | 8 results, 0.9 s | 20 results, 15.1 s | 20 results, 1.6 s | 34 results, 4.5 s |
| Lisbon airport, 2 days, in 7 days | 8 results, 1.0 s | 20 results, 18.0 s | 20 results, 1.6 s | 30 results, 2.5 s |
| Palma de Mallorca airport, 5 days, in 150 days | 8 results, 0.9 s | 20 results, 11.4 s | 20 results, 1.1 s | 34 results, 4.0 s |
| Santorini airport, 4 days, in 45 days (hard: small island, off season) | 8 results, 1.0 s | 20 results, 8.5 s | 20 results, 1.2 s | 0 results, 0.0 s |

## Failures

- `octotrip-cars`, Santorini airport, 4 days, in 45 days (hard: small island, off season): no list at `results` in the answer

## Notes

Every source was asked for the same hire: pick-up and return at the airport at 12:00, any size of car, the driver's age left at the source's default. Each price is the total for the hire. Skiplagged prices in USD only and the other three in EUR. Prices in different currencies are not compared, so the lowest-price point was decided among the EUR sources and Skiplagged's rank says nothing about its prices. What a total includes is not normalised (excess, mileage limit, deposit, fees paid at the desk), so check before comparing two offers. `cheapcarrent` lists its own marketplace, at most 8 offers a search. `carrentalbrain` and `octotrip-cars` both read DiscoverCars, which is why their prices match: that is one data point, not two. `carrentalbrain` allows only a few searches per conversation and was run once. `octotrip-cars` returned no offer list for Santorini.
