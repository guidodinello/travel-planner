# <Destination>, <month year>

Status: idea | planning | decided | booked by owner | done
Last updated: <yyyy-mm-dd>

No passport, ID or card numbers in this file.
Free text is written in Spanish: the page for the family copies it as it is.

## Basics

- **Dates:** <from> to <to> (<fixed | flexible by N days>)
- **From:** <origin city and airport code>
- **Travellers:** <how many adults, children; first names only>
- **Budget:** <total or per person, with currency> (<hard limit | guide>)
- **Purpose and must-haves:** <what would make this trip a success>
- **Constraints:** <baggage, direct flights only, mobility, diet, work days>
- **Wanderlog destination:** <one city in English, country; only for the wanderlog-sync skill>

## Preferences

What the owner said in the plan-trip skill's discovery. Not shown on the family's page.

- **Pace:** <many places or few, early starts or slow mornings>
- **Interests:** <what the travellers want to do>
- **Must see:** <places or things not to miss>
- **Avoid:** <places or things to leave out>
- **Driving:** <yes or no, how many hours a day at most>
- **Lodging style:** <hotels, homes or mixed; private room or the cheapest>

## Route

Every outline proposed, the rejected ones with the reason. Not shown on the family's page.

| Route | Nights per stop | Why | Verdict |
|---|---|---|---|
| | | | |

**Decision:** <chosen route and why, or "open">

## Transport

One subsection per leg between stops of the route, with every option the scan and the check
found; every row carries its source and search date. Not shown on the family's page: the
chosen leg goes to "Day by day" as an item of its kind (`car`, `train`, `bus`, `flight`,
`ferry`). The flights to and from home go under "Flights".

### Leg 1, <desde> a <hasta>

| Mode | Carrier and detail | Duration | Price | Source | Searched | Link | Verdict | Page | Page note | Page id |
|---|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | | |

**Decision:** <chosen mode and option and why, or "open">

## Flights

The flights to and from home. Every row carries its source and search date. Prices are search
results, not quotes.

| Route and date | Airline, stops, duration | Price | Source | Searched | Link | Verdict | Page | Page note | Page id |
|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | |

**Decision:** <chosen option and why, or "open">

## Lodging

| Place | Area | Dates | Price | Source | Searched | Link | Verdict | Page | Page note | Page id |
|---|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | | |

**Decision:** <chosen option and why, or "open">

## Day by day

One line per item: an optional time, a kind in brackets (`flight`, `lodging`, `car`, `train`,
`bus`, `ferry`, `activity`), then what it is. Price, link and notes go on sub-lines. The
`trip-page` skill builds the family's page from this section, so write it in Spanish.
`place:` is optional: the name of the place as a map knows it. The `wanderlog-sync` skill
puts an item with a `place:` on the map; every other item becomes a note on its day.
`checkout:` goes on a `lodging` item with a `place:`: the day you leave it. The last stay needs
it; the others end at the next stay unless it says otherwise.
This section is read whole or nothing is made: a line written another way stops the scripts, and
so does a part of a plan in any other section. A line with one or two hashes ends it. To keep a
discarded plan (a "Plan B"), put it in another section as plain text: no heading that starts with
a day or a date, no kind in brackets, and no line that starts with `- price:`, `- link:`,
`- note:`, `- place:` or `- checkout:`.

### Day 1, <yyyy-mm-dd>

- <HH:MM or HH:MM-HH:MM> [<kind>] <what and where>
  - price: <price line: amount, currency (source, searched yyyy-mm-dd)>
  - link: <source link>
  - place: <name of the place on the map, only if it is one>
  - checkout: <yyyy-mm-dd, on a lodging item: the day you leave>
  - note: <anything a reader should know>

## Research notes

- <fact> (<source URL>, read <yyyy-mm-dd>)

## Budget

| Item | Estimate | Actual | Notes |
|---|---|---|---|
| Flights | | | |
| Lodging | | | |
| Food | | | |
| Transport | | | |
| Activities | | | |
| **Total** | | | |

## Open questions

- [ ] <question, and who answers it>

## Tips

Short advice for each stop, gathered by the plan-trip skill once the route and lodging are set.
The trip site shows it in its "Tips" tab; the offline page does not. Written in Spanish. This
paragraph is not shown.

- One `### <stop>` per stop, named as in `## Page` "Stops"; the site puts them in the route's
  order. A heading that names no stop is shown last, under its own name, and the report says so.
  The tips under a mistyped one (`###Sintra`, `#### Sintra`) are left out and reported.
- One tip per bullet: a bold lead, optional text, then its sources at the end of the line, each
  in brackets, in one of three kinds:
  - `(Oficial: [label](https://...))` or `(Oficial, <date>: ...)`: the official site of the place,
    the operator or the authority. Write the date read when the tip states a price.
  - `(Viajeros, <month and year of the post, or "sin fecha a la vista">: [label](https://...))`:
    a travellers' forum.
  - `(Guía: [label](https://...))` or `(Guía, <date>: ...)`: a guide, a blog or a company's
    page; the date is optional.

  The site shows the last two as unverified. Links in one source are separated by commas;
  several sources follow each other, with a space or a comma between them. A link may also sit
  in the text.
- A tip with no source of those kinds that has an https link is left out of the site and
  reported with the reason: no link, no tip. Everything goes through the same privacy rules as
  the rest of the site.

### <Parada>

- **<Consejo corto>** <texto> (Oficial: [<etiqueta>](<enlace>))

## Page

Optional: what `scripts/trip_site.py` needs for the trip site, a public page with a map. Without
this section it stops and says what to add. The offline page (`trip-page`) never reads it.
Everything here, and every `Page` and `Page note` cell, goes through the same privacy rules as
the offline page; a traveller's name or a private word is flagged in the run report, not dropped.

- `Total:` one line of text for the price header, written by hand.
- `Currency:` optional, the currency the site converts prices to and opens in: `USD`, `EUR` or
  `UYU`. Left out, or as the placeholder, it is USD. Any other value stops the script, and so do
  two lines that differ and one with a bullet, bold or lowercase (`- Currency: EUR`). With no
  `:`, `Currency EUR` stops it too, but any other such line, as `Currency GBP`, is only reported and
  the page stays in USD. Write it above the first `###`. The rates
  copy must be made against it (`scripts/fx_rates.py <trip> --base EUR ...`).
- `Private words:` names or words to flag, separated by commas. Never shown. Fill it: it is the
  reliable list. Only when it is empty, or still holds a `<...>`, does the script guess names
  from the capitalised words of `Travellers`, which misses a name written in lowercase and
  flags words that are not names.
- Stops: in the trip's order. `Arrive` is `yyyy-mm-dd`; each day of "Day by day" goes to the last
  stop that arrived on or before it. `Nights` is optional. `By` is how you get there: `flight`,
  `train`, `bus`, `car` or `ferry`. `Coordinates` is `lat, lon` in decimal degrees, rounded to 2
  decimals by the script: write a station or a landmark, never a home. `Label` is optional: `left`,
  `right`, `top` or `bottom` puts the name on that side instead of the automatic one. A stop's id
  on the site is its name in lowercase without accents (`sao-paulo`): renaming a stop changes it.
  It stays the same while the name is unique; a repeated name gets `-2`, `-3` in table order.
  A row that cannot be used (no name, or a bad `Arrive`, `By` or `Coordinates`) stops the script,
  and so does a heading inside the table: the days of that stop would show under another.
- Waypoints: unnumbered dots. `Kind` is `airport`, `via` or `visit`. For an `airport`, `Between`
  names a flight (`ida`, `vuelta`): airports with the same name, in table order, make one flight
  on the globe. For a `via`, `Between` is `<stop> > <stop>`: the leg between those stops passes
  there. A `visit` is a place seen on a day trip from a stop: a dot and its name on the map, on
  no leg, with `Between` left empty.
- Decided: one bullet per decision already made, in Spanish. A leading bold part
  (`**Auto:** lo alquilamos en Lisboa.`) becomes the card's title on the site.
- To decide: optional, the questions for the family, bullets like Decided. When this subsection
  has anything written, the site shows its bullets and not "Open questions", which can stay
  notes for the owner: a line that can't be shown is reported and nothing takes its place. Left
  as the placeholder, or empty, the site shows the unchecked "Open questions". Put no other
  heading inside it: the lines under one are left out.
- A row of "Flights", "Lodging" or a "Transport" leg shows on the site only with a `Page` cell:
  the title it gets there, in Spanish. `Page note` is optional: its conditions in plain Spanish
  (what the price covers, seats, deposit, excess). Price, source, date and link come from the row.
  `Page id` is optional: a short id (`a-z`, `0-9`, `-`, at most 40, unique in the file, never
  `ninguna`) that a vote points at. Like every id, it goes through the privacy rules.
- Vote: one `### Vote <id>` per question the family votes on in the site's "Votar" tab. `<id>`
  (`a-z`, `0-9`, `-`, at most 40) is what readers' votes are stored under: once the page is
  published, never change it; edit the question instead. `Question:` is required, `Detail:`
  optional (dates, how many people). `Status:` is `open`, `decided` (with `Chosen:` naming one
  of its options) or `draft` (not on the page). Write each field once: two different values hold
  the vote back. Each `Option <Page id>` points at a row of
  "Flights", "Lodging" or "Transport" with that `Page id` and a `Page` cell: its title, price
  and link come from there. Under it, `pro:` and `con:` sub-bullets in Spanish. A vote needs 2
  options; "Ninguna me convence" is added to every vote. A vote stored for an option no longer
  listed is not counted. Votes are advice: nothing on the page books or decides.

Total: <one line, e.g. unos 3600 USD para los tres>
Currency: <USD, EUR or UYU; leave as is for USD>
Private words: <names or words, comma-separated>

### Stops

| Stop | Arrive | Nights | By | Coordinates | Label |
|---|---|---|---|---|---|
| | | | | | |

### Waypoints

| Place | Coordinates | Kind | Between |
|---|---|---|---|
| | | | |

### Decided

- <decision already made, in Spanish>

### To decide

- <question for the family, in Spanish>

### Vote <id>

- Question: <la pregunta, en español>
- Detail: <fechas, cuántas personas>
- Status: <open | decided | draft>
- Option <Page id>
  - pro: <a favor>
  - con: <en contra>
- Option <Page id>
- Chosen: <Page id, only when decided>

## Booked by the owner

Filled in by the owner after booking by hand. Confirmation codes only if the owner wants them here.

- <what, when, with whom>

## Wanderlog

<link, once the owner has asked for a sync>

## Trip site

Filled in by the `trip-site` skill after the owner approves publishing. `Id` is never shown on any
page; `Link` goes into the WhatsApp text of the trip site's votes, when it has a vote.

- Link: <the artifact's claude.ai link>
- Id: <the artifact's id>
