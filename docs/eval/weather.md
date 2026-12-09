# Evaluation: weather

Measured 2026-12-09 on the owner's machine by `scripts/evaluate.py weather`,
3 run(s) per question. Do not edit by hand: rerun the script.

There is no price in this category. Each cell is the day's highest temperature as the
source gave it. An answer outside the range the question fixed beforehand is marked and
does not count as a result.

## Ranking

| Rank | Source | Answered | With results | Lowest price (questions) | Median latency |
|---|---|---|---|---|---|
| 1 | `open-meteo` | 5 of 5 | 5 of 5 | 0 | 0.0 s |
| 2 | `open-meteo-cyanheads` | 5 of 5 | 5 of 5 | 0 | 0.9 s |

Order: enough questions answered, then questions with results, then questions where it
had the lowest price (a tie within 1% is shared), then vendor-run before unofficial,
then latency.

## By question

| Question | `open-meteo` | `open-meteo-cyanheads` |
|---|---|---|
| Lisbon, highest temperature tomorrow (expected 4 to 26 °C) | 14.7 °C | 14.7 °C |
| Reykjavik, highest temperature tomorrow (expected -20 to 14 °C) | 4.3 °C | 4.3 °C |
| Singapore, highest temperature tomorrow (expected 23 to 38 °C) | 32.2 °C | 32.2 °C |
| Sydney, highest temperature tomorrow (expected 14 to 46 °C) | 26.6 °C | 26.6 °C |
| Hallstatt, highest temperature one year ago (hard; expected -20 to 22 °C) | 15.3 °C | 15.3 °C |

## Results returned and latency

| Question | `open-meteo` | `open-meteo-cyanheads` |
|---|---|---|
| Lisbon, highest temperature tomorrow (expected 4 to 26 °C) | 1 results, 0.0 s | 1 results, 1.0 s |
| Reykjavik, highest temperature tomorrow (expected -20 to 14 °C) | 1 results, 0.0 s | 1 results, 1.0 s |
| Singapore, highest temperature tomorrow (expected 23 to 38 °C) | 1 results, 0.0 s | 1 results, 0.9 s |
| Sydney, highest temperature tomorrow (expected 14 to 46 °C) | 1 results, 0.0 s | 1 results, 0.9 s |
| Hallstatt, highest temperature one year ago (hard; expected -20 to 22 °C) | 1 results, 0.0 s | 1 results, 0.7 s |

## Failures

None.

## Notes

Every source here reads the same public service, Open-Meteo, so they should agree; the comparison shows which server can answer each kind of question, not whose weather is better. The ranges are wide on purpose: they catch a wrong place, a wrong unit or a wrong day, not a forecast that changed. Places are given by coordinates, so finding the place is not part of the question. Google's maps server also has a weather tool; it needs a key nobody supplied and is not in this table. A third Open-Meteo server (gbrigandi's) is not in this table either: the registry says why. The `open-meteo` server keeps an answer it already gave, and the comparison keeps one session open, so its second and third runs return at once and pull its median latency to near zero; a first answer took about a second, the same as the other server.
