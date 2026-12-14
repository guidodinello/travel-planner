---
name: new-trip
description: "Trigger: start the trip file, new trip file, the destination and the dates are already known, or called by the plan-trip skill. Not for a vague idea (that is plan-trip). Creates the trip file under trips/ from the template, asks for the missing basics, and runs the first flight search on both flight sources."
---

# New trip

Start a trip file and fill it with the first real data. The rules in `CLAUDE.md` apply
throughout (prices, never claim a booking, no document numbers).

A vague idea, with no dates or no route yet, goes to the `plan-trip` skill, which calls this one
once the destination and the dates are set.

## Steps

1. **Collect the basics** from what the owner already said: destination, dates (or a range),
   origin, travellers, budget. Ask for what is missing, one question at a time. Dates and
   destination are required; for the rest, a missing answer is written as `open` and listed
   under "Open questions".

2. **Create the file.** Copy `trips/_template.md` to `trips/<yyyy-mm>-<destination>.md`
   (month of departure, destination in lowercase with hyphens, for example
   `trips/2027-03-madrid.md`). If the file exists, stop and ask whether to continue that trip
   instead. Fill in "Basics", set `Status: planning` and today's date. Write the file's free
   text in Spanish: the `trip-page` skill, an optional later step, copies it onto a page for
   the family.

3. **Search flights on all three sources.**
   - Fixed dates: `skiplagged` `sk_flights_search`, `kiwi` `search-flight` and `fli` `search_flights` for the outbound date, and
     again for the return if there is one.
   - Flexible dates: `skiplagged` `sk_flex_departure_calendar` around the preferred date first, then all three sources on the two or
     three cheapest dates.
   - Resolve airport codes with `skiplagged` `sk_resolve_iata` when unsure.

4. **Write the results** in the "Flights" table: the three best options per direction at most,
   each with its price line, and the offer link the source returned in the `Link` column
   (`CLAUDE.md`, "Prices").
   Where the sources disagree on the same flight, write both prices.

5. **Report** in a few lines: the file created, the best option on each source with its price
   line and offer link, anything that failed, and the open questions. Do not start lodging or the day plan
   unless asked.

If a flight source fails, write the results from the others, note the failure in the file
under "Open questions", and suggest `./run scripts/smoke.py`.
