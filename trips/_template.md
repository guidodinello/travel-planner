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

## Flights

Every row carries its source and search date. Prices are search results, not quotes.

| Route and date | Airline, stops, duration | Price | Source | Searched | Link | Verdict |
|---|---|---|---|---|---|---|
| | | | | | | |

**Decision:** <chosen option and why, or "open">

## Lodging

| Place | Area | Dates | Price | Source | Searched | Link | Verdict |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

**Decision:** <chosen option and why, or "open">

## Day by day

One line per item: an optional time, a kind in brackets (`flight`, `lodging`, `car`, `train`,
`bus`, `ferry`, `activity`), then what it is. Price, link and notes go on sub-lines. The
`trip-page` skill builds the family's page from this section, so write it in Spanish.
`place:` is optional: the name of the place as a map knows it. The `wanderlog-sync` skill
puts an item with a `place:` on the map; every other item becomes a note on its day.
`checkout:` goes on a `lodging` item with a `place:`: the day you leave it. The last stay needs
it; the others end at the next stay unless it says otherwise.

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

## Booked by the owner

Filled in by the owner after booking by hand. Confirmation codes only if the owner wants them here.

- <what, when, with whom>

## Wanderlog

<link, once the owner has asked for a sync>
