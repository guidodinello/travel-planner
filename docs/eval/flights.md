# Evaluation: flights

Measured 2026-12-09 on the owner's machine by `scripts/evaluate.py flights`,
3 run(s) per question. Do not edit by hand: rerun the script.

A price is what a search returned at that moment, not a quote. Each cell is the lowest
price the source returned (median over the runs), with the stops of that itinerary
for one-way questions.

## Ranking

| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |
|---|---|---|---|---|---|
| 1 | `skiplagged` | 5 of 5 | 5 of 5 | 3.5 | 0.6 s |
| 2 | `kiwi` | 5 of 5 | 5 of 5 | 1 | 2.0 s |
| 3 | `fli` | 5 of 5 | 4 of 5 | 0.5 | 0.9 s |

Order: enough questions answered, then questions with results, then questions where it
had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,
then latency.

## By question

| Question | `skiplagged` | `kiwi` | `fli` |
|---|---|---|---|
| Lisbon to Madrid, one way, in 60 days | 45 USD, 0 stop(s) | 54 USD, 0 stop(s) | 59 USD, 0 stop(s) |
| London Heathrow to New York JFK, return, in 45 days for 7 nights | 522 USD | 578 USD | 522 USD |
| São Paulo to Buenos Aires, one way, in 30 days | 149 USD, 1 stop(s) | 154 USD, 1 stop(s) | 166 USD, 0 stop(s) |
| Barcelona to Tokyo Haneda, one way, in 120 days | 396 USD, 2 stop(s) | 401 USD, 2 stop(s) | 769 USD, 1 stop(s) |
| Ushuaia to Tromsø, one way, in 200 days (hard: two small airports, far ahead) | 2,541 USD, 4 stop(s) | 1,207 USD, 3 stop(s) | no result |

## Results returned and latency

| Question | `skiplagged` | `kiwi` | `fli` |
|---|---|---|---|
| Lisbon to Madrid, one way, in 60 days | 20 results, 0.7 s | 15 results, 1.5 s | 17 results, 0.9 s |
| London Heathrow to New York JFK, return, in 45 days for 7 nights | 20 results, 0.6 s | 15 results, 2.3 s | 15 results, 1.8 s |
| São Paulo to Buenos Aires, one way, in 30 days | 20 results, 0.5 s | 15 results, 2.0 s | 7 results, 0.6 s |
| Barcelona to Tokyo Haneda, one way, in 120 days | 20 results, 0.7 s | 15 results, 2.5 s | 9 results, 0.9 s |
| Ushuaia to Tromsø, one way, in 200 days (hard: two small airports, far ahead) | 15 results, 0.4 s | 15 results, 1.7 s | 0 results, 0.7 s |

## Failures

None.

## Notes

All sources were asked for one adult, economy, prices in USD, cheapest first. Skiplagged was asked without hidden-city fares, because those are not a ticket to the destination asked for. Self-transfer itineraries (separate tickets) are allowed on Kiwi and Skiplagged, which is their default. Baggage differs by source and fare and is not normalised here: check it before comparing two specific flights. Latency is the time one search took as a session would feel it, including any wait a server asked for when it limited the rate; Skiplagged does that after a couple of searches in a row.
