---
name: trip-page
description: "Trigger: trip page, page for the family, share the trip, something to send by WhatsApp, regenerate the page, the trip file changed. Renders a trip file as one offline HTML page in Spanish for non-technical readers, with scripts/trip_page.py, and reports what was left out for privacy."
---

# Trip page

Turn a trip file into one HTML page that family can read on a phone: `trips/<trip>.html`,
next to `trips/<trip>.md`. An optional step, run when the owner asks, after `new-trip` or
whenever the trip file changed.

The trip file is the source of truth. `scripts/trip_page.py` writes the page from it, the same
way every time. Never write or edit the HTML by hand, and never "fix" the page: fix the trip
file and run the script again.

## What the script reads

Only these parts of the trip file reach the page. Everything else ("Booked by the owner",
"Constraints", "Research notes", "Wanderlog", `From`) never does.

| On the page | From the trip file |
|---|---|
| Header | The title, `Dates`, `Travellers`, and the Budget `**Total**` estimate divided by the number of travellers |
| Day by day | "Day by day" |
| "Falta decidir" | Unchecked "Open questions", and the rows of "Flights" or "Lodging" while that section's `**Decision:**` is `open` |

A day item is one line, with optional sub-lines:

```markdown
### Day 1, 2027-03-12

- 08:40-13:05 [flight] Montevideo (MVD) a Madrid (MAD), Iberia
  - price: 664 USD (Skiplagged, searched 2026-12-09)
  - link: https://...
  - note: Una valija de 23 kg incluida.
```

- The kind is one of `flight`, `lodging`, `car`, `train`, `bus`, `ferry`, `activity`.
- The time is optional: `HH:MM` or `HH:MM-HH:MM`.
- `price:` is the price line exactly as `CLAUDE.md` defines it, copied from where the trip
  file already records it. `link:` is one address. `note:` can repeat.
- `place:` and `checkout:` are for the `wanderlog-sync` skill and are not shown on the page.
- The header total needs a Budget `**Total**` estimate written as a number and a currency code
  (`2400 USD`), and `Travellers` saying how many travel before the first `;`, `:` or `(`: a
  number, or parts such as `2 adultos y una niña de 8 años; ...` (`4 personas` only on its own).
  A number is digits or a word from `un` to `diez`. Anything else there shows "A definir". Names
  are counted only when no such number and no word for people is written.

## Steps

1. **Get the trip file into shape.** Read it and check:
   - every day item the family should see follows the format above, with its kind;
   - the text a reader sees (day items, notes, open questions, the verdicts of an open
     comparison) is in plain Spanish, without jargon or airline shorthand;
   - a decision that is still open says `open`.

   Fix what is off in the trip file itself, then show the owner the diff. Do not invent a
   time, a price or a link: what is missing stays missing. Do not move anything out of
   "Booked by the owner" into the day plan.

2. **Render.** `scripts/trip_page.py trips/<trip>.md`. It refuses to write anywhere git does
   not ignore.

3. **Relay the run report in full**, the "Left out for privacy" lines first. The script
   leaves out anything that looks like a document number, a date of birth, payment details,
   a booking reference or a street address, and says which line and whether it dropped a
   whole item or one sub-line. For each one, tell the owner what it was:
   - really sensitive: say it belongs in no trip file (a document or card number) or only
     under "Booked by the owner" (a booking reference);
   - a false alarm (a word in capitals, a hotel's phone): reword the line in the trip file
     and render again. Never work around the filter by editing the page.

   `day N is left out whole` means that the page lacks that day, because of a line in it that
   is not written as above: the report names each one. `everything from here to '## ...' is left
   out` means the same for every day below that heading: move it, and what is under it, out of
   the plan. Fix them and render again before the page is handed over.

4. **Hand over** the path of the page, and say that it is a file to send, not a link. Say
   nothing that suggests a booking: the page shows search results.

## Rules

- Never paste the page, or any trip detail, into a tracked file, a commit or a pull request.
- The page loads nothing from the network. Do not add an image, a font, a map or a script.
- A change to how the page looks is a change to `scripts/trip_page.py`, with its tests
  (`uv run pytest tests/test_trip_page.py`), checked on the invented trip in
  `tests/fixtures/trip-page/`. Never test with a real trip file.
