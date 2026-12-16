# Costa inventada, mayo 2027

Status: planning
Last updated: 2026-12-16

No passport, ID or card numbers in this file.

This trip is invented: a fixture for `tests/test_trip_site.py` and
`tests/test_trip_site_browser.py`, with prices in pesos, euros and dollars for the page's USD
switch. Its places lie in the tests' invented world. The people, prices and links are made up.

## Basics

- **Dates:** 2027-05-01 to 2027-05-06 (fixed)
- **From:** Montevideo (MVD)
- **Travellers:** 2 adultos; Inés y Bruno
- **Budget:** 3000 USD total (guide)

## Transport

### Leg 1, Puerto Viejo a Cabo Norte

| Mode | Carrier and detail | Duration | Price | Source | Searched | Link | Verdict | Page | Page note | Page id |
|---|---|---|---|---|---|---|---|---|---|---|
| bus | Ómnibus de la costa | 2 h | 2,40 EUR | Virail | 2026-12-15 | https://example.com/omnibus | Elegido | Ómnibus a Cabo Norte | Un adulto. | omnibus |
| car | Remise | 1 h 40 min | 3.500 ARS | Virail | 2026-12-15 | https://example.com/remise | Descartado | Remise a Cabo Norte | | remise |

**Decision:** open

## Flights

| Route and date | Airline, stops, duration | Price | Source | Searched | Link | Verdict | Page | Page note |
|---|---|---|---|---|---|---|---|---|
| MVD a PVJ, 2027-05-01 | Aerolínea inventada, directo, 2 h | 1.250 USD | Kiwi | 2026-12-15 | https://www.kiwi.com/es/search/results/montevideo/puerto-viejo | Elegido | Vuelo a Puerto Viejo | Ida y vuelta, una valija por persona. |

**Decision:** el vuelo directo.

## Lodging

| Place | Area | Dates | Price | Source | Searched | Link | Verdict | Page | Page note | Page id |
|---|---|---|---|---|---|---|---|---|---|---|
| Posada del Faro | Centro | 1 al 3 de mayo | 14.714 UYU por dos noches (7.357 cada una) | Airbnb | 2026-12-15 | https://www.airbnb.com/rooms/1112223334 | Cerca del puerto | Posada del Faro | Impuestos incluidos. | posada |
| Hostel del Muelle | Muelle | 1 al 3 de mayo | 59.63 EUR por noche | Skiplagged | 2026-12-15 | https://skiplagged.com/hotels/puerto-viejo/hostel-del-muelle | Barato | Hostel del Muelle | Habitación privada. | hostel |

**Decision:** open

## Day by day

### Day 1, 2027-05-01

- 09:00-11:00 [flight] Montevideo a Puerto Viejo
  - price: 1.250 USD (Kiwi, searched 2026-12-15)
- [lodging] Posada del Faro
  - price: 14.714 UYU por dos noches (Airbnb, searched 2026-12-15)

### Day 3, 2027-05-03

- 10:00-12:00 [bus] Ómnibus a Cabo Norte
  - price: 2,40 EUR (Virail, searched 2026-12-15)
- [ferry] Lancha a la isla
  - price: 59 (Ferryhopper, searched 2026-12-15)

## Open questions

- [ ] ¿Posada o hostel en Puerto Viejo?

## Page

Total: 52.000 UYU para los dos, sin vuelos
Private words: Inés, Bruno

### Stops

| Stop | Arrive | Nights | By | Coordinates | Label |
|---|---|---|---|---|---|
| Puerto Viejo | 2027-05-01 | 2 | flight | 40.00, 2.00 | |
| Cabo Norte | 2027-05-03 | 3 | bus | 44.00, 5.00 | |

### Waypoints

| Place | Coordinates | Kind | Between |
|---|---|---|---|
| MVD | -34.84, -56.03 | airport | ida |
| PVJ | 40.10, 2.20 | airport | ida |

### Vote donde-dormir

- Question: ¿Dónde dormimos en Puerto Viejo?
- Detail: 1 al 3 de mayo, para los dos
- Status: open
- Option posada
  - pro: Cerca del puerto
- Option hostel
  - pro: Más barato
  - con: Lejos del centro

### Vote como-ir

- Question: ¿Cómo vamos a Cabo Norte?
- Status: open
- Option omnibus
- Option remise
