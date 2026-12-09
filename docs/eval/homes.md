# Evaluation: homes

Measured 2026-12-09 on the owner's machine by `scripts/evaluate.py homes`,
1 run(s) per question. Do not edit by hand: rerun the script.

No price is recorded for a source that prices in a currency it picks from where the
connection comes from: such a price cannot be compared and is not published.

## Ranking

| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |
|---|---|---|---|---|---|
| 1 | `airbnb` | 5 of 5 | 5 of 5 | 0 | 1.1 s |

Order: enough questions answered, then questions with results, then questions where it
had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,
then latency.

## By question

| Question | `airbnb` |
|---|---|
| Lisbon, 2 adults, 3 nights, in 60 days | price not recorded |
| Tokyo, 2 adults, 5 nights, in 120 days | price not recorded |
| Buenos Aires, 1 adult, 2 nights, in 14 days | price not recorded |
| Hallstatt, 2 adults, 2 nights, in 45 days (a village) | price not recorded |
| Ushuaia, 4 adults in one room, 7 nights, in 300 days (hard: remote, far ahead, a group) | price not recorded |

## Results returned and latency

| Question | `airbnb` |
|---|---|
| Lisbon, 2 adults, 3 nights, in 60 days | 18 results, 1.2 s |
| Tokyo, 2 adults, 5 nights, in 120 days | 18 results, 1.2 s |
| Buenos Aires, 1 adult, 2 nights, in 14 days | 18 results, 1.1 s |
| Hallstatt, 2 adults, 2 nights, in 45 days (a village) | 18 results, 1.1 s |
| Ushuaia, 4 adults in one room, 7 nights, in 300 days (hard: remote, far ahead, a group) | 18 results, 0.8 s |

## Failures

None.

## Notes

Airbnb was asked for the adults of the question and the dates, by place name, with robots.txt ignored and one run per question (five searches in all), as the project's rule for such sources asks. It has no currency setting: it prices the whole stay in a currency chosen from the connection's location, so the report keeps only how many priced listings came back. With one source in the category the ranking decides nothing; the source is kept if it answers at least four of the five questions.
