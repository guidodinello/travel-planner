---
name: plan-trip
description: "Trigger: quiero ir a X, I want to go to X, plan a trip to X, help me plan a trip, where should I go, a trip idea with no dates, route or places yet. Takes the owner from a vague idea to a full plan: preferences, route options, transport for each leg, lodging and the day by day, all in the trip file."
---

# Plan a trip

From a vague idea ("quiero ir a Sudáfrica") to a full plan in the trip file. The work goes in
phases, and **each phase ends with a stop**: show what was found, recommend, and wait for the
owner's choice before the next phase.

This skill says what to do and in what order. **How** each tool is used is not here: every step
names the `CLAUDE.md` section that owns it ("Which tool for which question", "Prices",
"Lodging", "Car hire", "Trains", "Maps and ground transport", "Weather, money and visas",
"Never", "Trip files"). Read that section and follow it; do not work from memory of it.

## Phase 1: discovery

Find out, from what the owner already said first, then one question at a time (never a list):

- who travels (how many adults, children) and from which city;
- when, and for how long; fixed dates or a range;
- budget, total or per person, and whether it is a hard limit;
- pace: many places or few, early starts or slow mornings;
- interests, must-see places, things to avoid;
- willingness to drive (and on which side of the road), long drives or not; if a hire is
  likely, what "Car hire" asks to know before a search;
- lodging style: hotels, homes, mixed; private room or whatever is cheapest.

Skip a question the owner already answered. An answer the owner does not know is `open`, and
goes to "Open questions" later. Nothing about the traveller beyond these goes to any tool
(`CLAUDE.md`, "Never" and each source's rules say what a tool may receive).

**Stop:** sum up the answers in a few lines and go on only when the owner agrees.

## Phase 2: research and route proposal

Ask the sources the routing table names, a handful of calls in all:

- the destination: `tavily`, one general search and one on the travellers' forums the
  routing table names, about regions, how long each needs, and how people get around;
- good places to visit: `wanderlog` `wanderlog_search_guides`, then `wanderlog_get_guide`
  for one guide. Read tools only: never a `wanderlog` write tool here (writing goes through
  `wanderlog-sync`, "Trip files"). Guides are per city, so search each candidate stop by
  name, not the country (a country resolves to its most popular city). Check the `geo` or
  `resolved_geo` it answers with: a park can resolve to a park of the same kind in another
  country. A `no_guides` answer lists popular cities anywhere, not nearby ones; ignore them
  and take that stop's places from `tavily` or `osm`;
- the season: weather for the dates or the month ("Weather, money and visas": a forecast if
  the dates are in range, otherwise past weather for the same dates, said to be past weather);
- the visa: one check for the travellers' passport and the destination, with its official
  links and the caveats "Weather, money and visas" asks for.

**What may come from memory and what may not.** Regions, ideas and the shape of a route may
be brainstormed from general knowledge. Every place recommended to the owner gets a sourced
check before it goes into the trip file: a `wanderlog` guide, a `tavily` result with its URL,
or `osm` (`geocode`, `find_nearby_pois`). A place no source confirms is offered as an idea to
check, not written down. Prices, times, opening hours and rules always come from a tool
(`CLAUDE.md`: never fill a gap with a price or fact from memory).

Then propose **2 or 3 route outlines**, each with: the regions in order, nights per stop, how
the legs would roughly be covered, and why it fits the owner's answers (and what it gives up).
Every fact carries its source, as `CLAUDE.md` asks; each stop and each place named in an
outline carries the URL or tool that confirmed it, so the owner sees which are checked.

**Stop:** the owner picks a route, changes one, or asks for another.

## Phase 3: the trip file

Once the destination and dates are set, run the `new-trip` skill: it creates the file from
`trips/_template.md` and searches the flights to and from home. Then fill, in Spanish:

- "Preferences" with the discovery answers;
- "Route" with every outline proposed, each with its verdict (the rejected ones keep the
  reason), and `**Decision:**` with the chosen one;
- "Research notes" with the facts from Phase 2 and their sources.

**Stop:** report the file and the flights `new-trip` found.

## Phase 4: transport for each leg

A leg is the move from one stop of the chosen route to the next. For each leg:

1. **Cheap scan.** Only what is needed to choose the mode:
   - driving time with `osm` `route` ("Maps and ground transport");
   - one `virail` `search_transport` (mind its empty first reply and its 10-cheapest list,
     "Maps and ground transport");
   - one flight source, only where flying is plausible (a long leg with an airport at each
     end). This one-source search follows the mode-choice rule in "Prices".
   - a ferry or a train source only where the research says one runs.
2. **Recommend** a mode with reasons: time door to door, price floor, the owner's driving
   answer, what the next stops need (a car for a region without transport).
3. **Stop:** the owner picks the mode.
4. **Full check on the picked mode only**, as `CLAUDE.md` requires it: the three flight
   sources for a flight ("Prices", "Skiplagged"), the car sources for a hire ("Car hire"),
   `kombo` for a train ("Trains"), `virail` and the operator's site for a bus. One hire
   that covers several legs is searched once. Open the link of the offer you recommend
   ("Prices").
5. **Write the leg** under "Transport", `### Leg N, <desde> a <hasta>`: every option the
   scan and the check found, each with its price line and its offer link ("Prices"), the
   rejected ones with the reason, and `**Decision:**`. The chosen leg also becomes a "Day by day" item of its kind (`[car]`,
   `[train]`, `[bus]`, `[flight]`, `[ferry]`), which is how it reaches the family's page.

## Phase 5: lodging, day by day, budget

- **Lodging for each stop**, as "Lodging" says (hotels and homes for the same dates and
  guests, one search each). Write the options under "Lodging" with verdicts, each with its
  offer link ("Prices").
  **Stop** at each stop for the owner's choice, or once for all stops if the owner prefers.
- **Day by day**: one `### Day N, yyyy-mm-dd` per day, from the flights, the legs, the stays
  and the research, in the format the template describes. Respect the pace from Phase 1.
- **Tips for each stop**, once the route, the lodging and the day by day are set: 3 to 5 per
  stop, written under `## Tips` in the format `trips/_template.md` describes, in Spanish.
  - Ideas come from the travellers' forums, through the routing table ("What travellers say").
  - Anything that can cost money or a visit (a restricted traffic zone, a ticket to buy ahead,
    opening hours, a closing day) is checked on the official site of the place, the operator or
    the authority, and its source is `Oficial`. A tip that only a forum supports stays
    `Viajeros`; one from a guide, a blog or a company's page is `Guía`. When an official page
    exists, a `Guía` source is never enough on its own for something that can cost money.
  - Each tip links the page it came from: no link, no tip. Open each link once to check that
    the page says it: `tavily` `tavily_extract` first, else `firefox` as a page no other tool
    covers ("Firefox"), within "Sites' robots.txt". Drop a tip whose page does not say it.
  - A `Viajeros` source gives the post's date, or says `sin fecha a la vista`. A `Guía`
    source gives the page's date when it shows one.
  - Check each tip against the trip's own dates and times in "Day by day": a car that must
    leave before a restricted zone opens, a museum closed on the day it is planned, a ticket
    that sells out before the date. Say the clash to the owner; never quietly drop it.

  **Stop:** show the tips with their links; the owner keeps, changes or drops each.
- **Budget**: estimates from the price lines already in the file; a converted amount follows
  "Weather, money and visas". What no source priced stays empty and goes to "Open questions".
- **Open questions**: everything still `open`, and who answers it.

Then offer the `trip-page` skill. Never sync to Wanderlog unless the owner asks for it by name
(`wanderlog-sync`).

## Call budget

These servers have limits; a plan touches many of them, so the limits matter more here than
in one search:

- no sweep over dates, legs or places: one scan per leg, the full check only on the mode
  picked;
- `apify-trains` only when the owner asks for it, one search ("Trains");
- one `airbnb` search a stay ("Lodging", "Sites' robots.txt");
- `skiplagged` limits searches in a row: wait as it says ("Skiplagged");
- if a question would need more than a handful of requests to one source, say so and ask the
  owner to narrow it.

## When no source answers

Say which tools were asked and what each returned, give the operator's or seller's own site,
and never fill the gap from memory. If the question is new, add a row to "Gaps" in
`docs/tools.md` with what was tried. An empty answer is not "it does not run": the source rules
say how to read each one.
