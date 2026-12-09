# Evaluation: visas

Measured 2026-12-09 on the owner's machine by `scripts/evaluate.py visas`,
3 run(s) per question. Do not edit by hand: rerun the script.

There is no price in this category. Each cell is what the source said a tourist with
that passport needs, put in the same few words for every source. An answer other than
the ones the question fixed beforehand is marked and does not count as a result.

## Ranking

| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |
|---|---|---|---|---|---|
| 1 | `visamundi` | 5 of 5 | 5 of 5 | 0 | 0.4 s |
| 2 | `easyonward` | 5 of 5 | 5 of 5 | 0 | 0.4 s |
| 3 | `orizn` | 5 of 5 | 5 of 5 | 0 | 0.5 s |

Order: enough questions answered, then questions with results, then questions where it
had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,
then latency.

## By question

| Question | `visamundi` | `easyonward` | `orizn` |
|---|---|---|---|
| US passport to Japan (expected: visa free) | visa free | visa free | visa free |
| Indian passport to France (expected: visa required) | visa required | visa required | visa required |
| Brazilian passport to Argentina (expected: visa free) | visa free | visa free | visa free |
| US passport to Australia (expected: eta or e visa) | eta | eta | eta |
| Japanese passport to Bhutan, a rarely asked pair (hard; expected: e visa or visa required) | e visa | e visa | e visa |

## Results returned and latency

| Question | `visamundi` | `easyonward` | `orizn` |
|---|---|---|---|
| US passport to Japan (expected: visa free) | 1 results, 0.5 s | 1 results, 0.4 s | 1 results, 0.9 s |
| Indian passport to France (expected: visa required) | 1 results, 0.3 s | 1 results, 0.4 s | 1 results, 0.5 s |
| Brazilian passport to Argentina (expected: visa free) | 1 results, 0.4 s | 1 results, 0.4 s | 1 results, 0.4 s |
| US passport to Australia (expected: eta or e visa) | 1 results, 0.4 s | 1 results, 0.3 s | 1 results, 0.5 s |
| Japanese passport to Bhutan, a rarely asked pair (hard; expected: e visa or visa required) | 1 results, 0.3 s | 1 results, 0.4 s | 1 results, 0.9 s |

## Failures

None.

## Notes

Visa rules change: these answers were right when the questions were written (2026-12-09) and a question may need a new expected answer later. A right answer here means the source agrees with a well-documented rule; it is not a substitute for the destination's official site. Where a country asks for an online application, sources differ on whether to call it an e-visa or a visa, so those questions accept both. EasyOnward gives a sentence and a list of requirements, not a code: its answer is read from the title of the requirement, and "straightforward" is read as visa-free. None of the sources lets a question state a transit, so the transit condition the plan asked for could not be put as a question; the hard question is a rarely asked pair instead. Orizn answers ten questions a day without a key, so it was asked once per question.
