# Evaluation: ferries

Measured 2026-12-09 on the owner's machine by `scripts/evaluate.py ferries`,
3 run(s) per question. Do not edit by hand: rerun the script.

A price is what a search returned at that moment, not a quote. Each cell is the lowest
price the source returned for one passenger on foot (median over the runs).

## Ranking

| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |
|---|---|---|---|---|---|
| 1 | `ferryhopper` | 5 of 5 | 2 of 5 | 2 | 1.2 s |

Order: enough questions answered, then questions with results, then questions where it
had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,
then latency.

## By question

| Question | `ferryhopper` |
|---|---|
| Piraeus to Santorini, in 60 days | 59 (currency not stated) |
| Naples to Capri, in 30 days | no result |
| Split to Hvar, in 45 days | no result |
| Barcelona to Palma de Mallorca, in 90 days | 30 (currency not stated) |
| Santorini to Rhodes, in 150 days (hard: few sailings a week, far ahead) | no result |

## Results returned and latency

| Question | `ferryhopper` |
|---|---|
| Piraeus to Santorini, in 60 days | 1 results, 1.2 s |
| Naples to Capri, in 30 days | 0 results, 1.1 s |
| Split to Hvar, in 45 days | 0 results, 1.2 s |
| Barcelona to Palma de Mallorca, in 90 days | 3 results, 1.4 s |
| Santorini to Rhodes, in 150 days (hard: few sailings a week, far ahead) | 0 results, 1.3 s |

## Failures

None.

## Notes

Ferryhopper was asked for one-way sailings by port name. Its answer gives prices in cents and states no currency; its site prices in euros, so confirm the currency on the booking page. The price read is the cheapest seat or deck class of the first segment of a sailing, so a sailing with a change of ship is understated. Winter timetables are thinner than summer ones and far-ahead dates may not be published yet: a question with no result says the source had no sailing to show for that date, not that the route does not exist. With one source in the category the ranking decides nothing; the source is kept if it answers at least four of the five questions.
