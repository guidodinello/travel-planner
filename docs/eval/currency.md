# Evaluation: currency

Measured 2026-12-09 on the owner's machine by `scripts/evaluate.py currency`,
3 run(s) per question. Do not edit by hand: rerun the script.

There is no price in this category. Each cell is the rate the source gave: how many
units of the second currency one unit of the first buys. An answer outside the range
the question fixed beforehand is marked and does not count as a result.

## Ranking

| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |
|---|---|---|---|---|---|
| 1 | `frankfurter` | 4 of 5 | 4 of 5 | 0 | 0.2 s |
| 2 | `wesbos-currency` | 5 of 5 | 4 of 5 | 0 | 0.5 s |

Order: enough questions answered, then questions with results, then questions where it
had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,
then latency.

## By question

| Question | `frankfurter` | `wesbos-currency` |
|---|---|---|
| US dollar to euro (expected 0.7 to 1.15) | 0.9191 | 0.9191 |
| Euro to Japanese yen (expected 120 to 220) | 175.3800 | 175.3800 |
| Pound sterling to US dollar (expected 1.0 to 1.7) | 1.3047 | 1.3047 |
| US dollar to Brazilian real (expected 3.5 to 8.0) | 5.6887 | 5.6887 |
| US dollar to Vietnamese dong, outside the central bank's list (hard; expected 20,000 to 33,000) | failed | no result |

## Results returned and latency

| Question | `frankfurter` | `wesbos-currency` |
|---|---|---|
| US dollar to euro (expected 0.7 to 1.15) | 1 results, 0.2 s | 1 results, 0.1 s |
| Euro to Japanese yen (expected 120 to 220) | 1 results, 0.2 s | 1 results, 0.6 s |
| Pound sterling to US dollar (expected 1.0 to 1.7) | 1 results, 0.2 s | 1 results, 0.6 s |
| US dollar to Brazilian real (expected 3.5 to 8.0) | 1 results, 0.2 s | 1 results, 0.2 s |
| US dollar to Vietnamese dong, outside the central bank's list (hard; expected 20,000 to 33,000) | 0 results, 0.0 s | 0 results, 0.5 s |

## Failures

- `frankfurter`, US dollar to Vietnamese dong, outside the central bank's list (hard; expected 20,000 to 33,000): tool returned an error: Error: Frankfurter returned 404

## Notes

Both sources answer with the same public data, the Frankfurter service, which publishes the European Central Bank's daily reference rates: a reference rate once a day for about thirty currencies, not the rate a bank or a card will charge. The hard question asks for a currency outside that list. The ranges are wide on purpose: they catch a wrong pair or an inverted rate, not a rate that moved.
