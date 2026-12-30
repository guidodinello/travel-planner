# Lisboa, marzo 2027

Status: planning
Last updated: 2026-12-10

No passport, ID or card numbers in this file.

This trip is invented: a fixture for `tests/test_trip_site.py`, the Lisboa fixture of
`tests/test_trip_page.py` with a `## Page` section, `Page`, `Page note` and `Page id` cells,
votes and a Transport section added. The people, prices, links and
the numbers that look sensitive are all made up. Some lines hold fake sensitive values on
purpose, to prove the page leaves them out.

## Basics

- **Dates:** 2027-03-12 to 2027-03-20 (fixed)
- **From:** Montevideo (MVD)
- **Travellers:** 2 adultos, 1 niña; Marta, Julián y Emilia
- **Budget:** 4000 USD total (guide)
- **Purpose and must-haves:** Conocer Lisboa y Sintra sin apuro.
- **Constraints:** Julián trabaja el lunes 15 por la mañana. Dieta sin gluten.
- **Wanderlog destination:** Lisbon, Portugal

## Transport

### Leg 1, Lisboa a Sintra

| Mode | Carrier and detail | Duration | Price | Source | Searched | Link | Verdict | Page | Page note | Page id |
|---|---|---|---|---|---|---|---|---|---|---|
| train | CP | 40 min | 2.40 EUR | Virail | 2026-12-14 | [enlace de afiliado](https://example.com/tren-sintra) | Elegido | Tren a Sintra | Un adulto, la clase no está indicada. | tren-sintra |
| car | Auto chico | 35 min | 40 EUR por 1 día | CheapCarRent | | https://example.com/auto?pnr=ZX81QP | Descartado | Auto por un día | | auto-dia |

### Leg 2, Sintra a Tróia, localizador del ferry

| Mode | Carrier and detail | Duration | Price | Source | Searched | Link | Verdict | Page | Page note |
|---|---|---|---|---|---|---|---|---|---|
| ferry | Atlantic Ferries | 20 min | 8 EUR | Ferryhopper | 2026-12-14 | | Elegido | Ferry a Tróia | |

**Decision:** open

## Flights

| Route and date | Airline, stops, duration | Price | Source | Searched | Link | Verdict | Page | Page note |
|---|---|---|---|---|---|---|---|---|
| MVD a LIS, 2027-03-12 | TAP, 1 escala, 16 h | 812 USD | Skiplagged | 2026-12-09 | [página de búsqueda](https://skiplagged.com/flights/MVD/LIS/2027-03-12) | Elegido | Ida con TAP | Incluye una valija de 23 kg por persona. |
| MVD a LIS, 2027-03-12 | Iberia, 1 escala, 18 h | 790 USD | Kiwi | 2026-12-09 | https://www.kiwi.com/es/search/results/montevideo/lisboa | Descartado: escala de 7 horas | Iberia, llamar al 0991234567 | |

**Decision:** TAP con una escala: llega de tarde y la diferencia de precio es chica.

## Lodging

| Place | Area | Dates | Price | Source | Searched | Link | Verdict | Page | Page note | Page id |
|---|---|---|---|---|---|---|---|---|---|---|
| Hotel Miradouro | Alfama | 12 al 20 de marzo | 96 USD por noche, impuestos no indicados | Skiplagged | 2026-12-09 | https://skiplagged.com/hotels/lisbon/hotel-miradouro | Cerca de todo, habitación chica | Hotel chico en Alfama | Seña a la cuenta UY12 3456 7890 1234 5678 9012 | miradouro |
| Apartamento con balcón | Graça | 12 al 20 de marzo | 780 USD por 8 noches | Airbnb | 2026-12-09 | [reserva QWKRTP](https://www.airbnb.com/rooms/1234567890123) | Más lugar, tiene cocina | Departamento con cocina | Tiene cocina; depósito de 200 USD que se devuelve. | graca |
| Casa de un conocido | Benfica | 12 al 20 de marzo | 0 USD | | | | Dirección: Rua Inventada 45, 3º B | | | casa-conocido |

**Decision:** open

## Day by day

### Day 1, 2027-03-12

- 08:40-23:55 [flight] Montevideo (MVD) a Lisboa (LIS), TAP, una escala en San Pablo
  - price: 812 USD (Skiplagged, searched 2026-12-09)
  - link: https://skiplagged.com/flights/MVD/LIS/2027-03-12
  - note: Incluye una valija de 23 kg por persona.
  - note: Pasaporte de Marta: X1234567
- 06:30 [car] Remise al aeropuerto desde Calle Falsa 1234
- [lodging] Primera noche en Alfama
  - price: 96 USD por noche, impuestos no indicados (Skiplagged, searched 2026-12-09)
  - note: Entrada desde las 15:00.

### Day 2, 2027-03-13

- 10:00 [activity] Tranvía 28 y Castillo de San Jorge
  - place: Castelo de São Jorge
  - price: 15 EUR (castelodesaojorge.pt, read 2026-12-09)
  - link: [página del castillo](https://castelodesaojorge.pt/es/)
- 13:30 Almuerzo en el Time Out Market
  - place: Time Out Market Lisboa
- 17:00 [activity] Check-in del vuelo de vuelta, localizador ZX81QP

### Day 3, 2027-03-14

- 09:10-09:50 [train] Lisboa Rossio a Sintra
  - price: 5 EUR (Virail, searched 2026-12-09)
  - note: Sale cada 20 minutos, no hace falta comprar antes.
- 11:00 [activity] Palacio da Pena
  - place: Palácio Nacional da Pena
  - price: 20 EUR (parquesdesintra.pt, read 2026-12-09)
  - link: https://www.parquesdesintra.pt/manage?pnr=ZX81QP&lastname=inventado
  - note: Se pagó con la tarjeta 4111 1111 1111 1111.

### Day 5, 2027-03-16

- 08:00 [car] Retiro del auto alquilado en el centro
  - price: 41 EUR por día (Skiplagged, searched 2026-12-09)
- 14:15-14:30 [ferry] Cruce de Setúbal a Tróia
  - price: 59, moneda no indicada por la fuente (Ferryhopper, searched 2026-12-09)
  - link: https://www.ferryhopper.com/es/booking/results/9876543210
- 19:00 [bus] Vuelta a Lisboa en ómnibus
  - price: 9 EUR (Virail, searched 2026-12-09)
- 21:00 [taxi] Taxi al hotel

## Research notes

- El Castillo de San Jorge abre de 9 a 18 en marzo (castelodesaojorge.pt, read 2026-12-09)

## Budget

| Item | Estimate | Actual | Notes |
|---|---|---|---|
| Flights | 2436 USD | | |
| Lodging | 780 USD | | |
| Food | 250 USD | | |
| Transport | 84 USD | | |
| Activities | 50 USD | | |
| **Total** | **3600 USD** | | |

## Open questions

- [ ] ¿Hotel en Alfama o apartamento en Graça? Decide Marta.
- [x] ¿Hace falta visa? No, según la fuente oficial.
- [ ] ¿Llevamos el cochecito de Emilia?
- [ ] Avisar al banco: cuenta 0012345678

## Booked by the owner

Filled in by the owner after booking by hand.

- Vuelo TAP del 12 de marzo, código de reserva QWE789, a nombre de Marta

## Wanderlog

https://wanderlog.com/view/inventado/lisboa

## Page

Total: 3600 USD en total, DNI 30123 456
Private words: Benfica, Tiburón, Marta, Julián, Emilia

### Stops

| Stop | Arrive | Nights | By | Coordinates | Label |
|---|---|---|---|---|---|
| Lisboa | 2027-03-12 | 2 | flight | 38.71, -9.14 | |
| Sintra | 2027-03-14 | 1 | train | 38.80, -9.38 | sideways |
| Lisboa | 2027-03-15 | 1 | train | 38.71, -9.14 | |
| Casa en Calle Falsa 1234 | 2027-03-15 | 1 | car | 38.75, -9.15 | |
| Tróia | 2027-03-16 | 1 | ferry | 38.49, -8.90 | top |
| Cascais | 2027-03-17 | 1 | tuktuk | 38.70, -9.42 | |
| Évora | 2027-03-18 | 1 | bus | cerca de Lisboa | |

### Waypoints

| Place | Coordinates | Kind | Between |
|---|---|---|---|
| MVD | -34.84, -56.03 | airport | ida |
| GRU | -23.43, -46.47 | airport | ida |
| LIS | 38.77, -9.13 | airport | ida |
| Setúbal | 38.52, -8.89 | via | Lisboa > Tróia |
| Punto ZX81QP | 38.60, -9.00 | via | Lisboa > Tróia |
| Faro | 37.01, -7.97 | lighthouse | Lisboa > Tróia |
| Belém | 38.69, -9.21 | via | Lisboa > Oporto |
| MAD | 40.47, -3.56 | airport | vuelo KXPLMB |
| LIS | 38.77, -9.13 | airport | vuelo KXPLMB |

### Decided

- Volamos con TAP, con una escala en San Pablo.
- Pagamos con la tarjeta 4111 1111 1111 1111.
- Julián elige los paseos del día 3.
- El último día almorzamos en Benfica.

### Vote alojamiento-lisboa

- Question: ¿Dónde dormimos en Lisboa?
- Detail: 12 al 20 de marzo, para los tres
- Status: open
- Option miradouro
  - pro: Cerca de todo
  - con: Seña a la cuenta UY12 3456 7890 1234 5678 9012
- Option graca
  - pro: Tiene cocina
  - pro: Julián puede trabajar en el balcón
  - con: Hay que subir una cuesta
- Option casa-conocido

### Vote ir-a-sintra

- Question: ¿Cómo vamos a Sintra?
- Detail: 14 de marzo
- Status: decided
- Option tren-sintra
  - pro: Sale cada 20 minutos
- Option auto-dia
- Chosen: tren-sintra

### Vote cochecito

- Question: ¿Llevamos el cochecito?
- Status: draft
- Option tren-sintra
- Option auto-dia

### Vote pago

- Question: ¿Pagamos con la tarjeta 4111 1111 1111 1111?
- Status: open
- Option tren-sintra
- Option auto-dia

## Trip site

- Link: https://claude.ai/public/artifacts/inventado-lisboa
- Id: 0000-inventado

## Tips

Invented: tips for the trip site's Tips tab. This paragraph is for the owner and is not read.

### Sintra

- **Sacar antes la entrada del palacio.** Se agota los fines de semana. (Oficial, 2026-12-16: [horarios](https://example.org/sintra/horarios), [reglas](https://example.org/sintra/reglas))
- **El bus 434 va lleno al mediodía.** Conviene salir temprano, mirá el [mapa de paradas](https://example.org/sintra/paradas). (Viajeros, mayo de 2024: [foro](https://example.org/foro/434))
- **Llevar calzado cómodo.** Hay muchas cuestas.
- **Un consejo con enlace sin cifrar.** (Viajeros, sin fecha a la vista: [foro](http://example.org/foro/viejo))

### Oporto

- **Probar la francesinha.** (Viajeros, sin fecha a la vista: [foro](https://example.org/foro/oporto))

### Lisboa

- **El tranvía 28 cobra a bordo más caro.** La tarjeta recargable sale menos. (Oficial: [tarifas](https://example.org/lisboa/tarifas)) (Viajeros, marzo de 2025: [foro](https://example.org/foro/28))
- **Dejar la seña de la reserva QWKRTP en el hotel.** (Oficial: [hotel](https://example.org/hotel))
- Sin negrita al principio. (Oficial: [x](https://example.org/x))
- **Pedir la mesa al lado de Marta.** (Viajeros, abril de 2025: [foro](https://example.org/foro/mesa))
Una línea suelta que no es un consejo.

### <Parada>

- **<Consejo>** <texto> (Oficial: [<etiqueta>](<enlace>))

### Tróia

- **El ferry de la mañana se llena en verano.** (Guía, junio de 2025: [guía](https://example.org/guia/ferry))
- **Llevar efectivo para el bar del barco.** (Guía: [blog](https://example.org/blog/bar))
- **Una fuente que no se lee.** (Blog: [blog](https://example.org/blog/otro))
