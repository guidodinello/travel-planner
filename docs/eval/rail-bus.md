# Evaluation: rail-bus

Measured 2026-12-09 on the owner's machine by `scripts/evaluate.py rail-bus`,
3 run(s) per question. Do not edit by hand: rerun the script.

A price is what a search returned at that moment, not a quote. Each cell is the lowest
price the source returned for one adult (median over the runs), with the changes of
that connection.

## Ranking

| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |
|---|---|---|---|---|---|
| 1 | `virail` | 5 of 5 | 5 of 5 | 5 | 0.5 s |

Order: enough questions answered, then questions with results, then questions where it
had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,
then latency.

## By question

| Question | `virail` |
|---|---|
| Madrid to Barcelona, in 30 days | 25 EUR, 0 stop(s) |
| Paris to Lyon, in 21 days | 18 EUR, 0 stop(s) |
| Rome to Florence, in 14 days | 14 EUR, 0 stop(s) |
| Berlin to Prague, in 45 days | 13 EUR, 0 stop(s) |
| Lisbon to Madrid, in 60 days (hard: no direct train) | 11 EUR, 0 stop(s) |

## Results returned and latency

| Question | `virail` |
|---|---|
| Madrid to Barcelona, in 30 days | 10 results, 0.6 s |
| Paris to Lyon, in 21 days | 10 results, 0.4 s |
| Rome to Florence, in 14 days | 10 results, 0.5 s |
| Berlin to Prague, in 45 days | 10 results, 0.9 s |
| Lisbon to Madrid, in 60 days (hard: no direct train) | 10 results, 0.5 s |

## Failures

None.

## Notes

Virail was asked for one adult, prices in EUR. It searches trains, buses, flights, ferries and carpools together, so the lowest price can be a bus or a flight and not a train: read the connection before quoting it. With one source in the category the ranking decides nothing; the source is kept if it answers at least four of the five questions.
