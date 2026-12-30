"""The rule of "Day by day": a day is read whole or it is left out whole.

A line is read when it is written as the template writes it. A day with any other line in it is
left out, named, and stops the Wanderlog sync. These tests change every line of a well-written
plan in every way listed here, put a heading at every place of it, and check the opposite too: no
valid line is taken for a mistake.
Every trip is invented.
"""

import re
from pathlib import Path

import pytest
from trip_page import SECTIONS, Item, Report, Trip, build, parse

FIXTURES = [
    path
    for path in sorted((Path(__file__).parent / "fixtures" / "trip-page").glob("*.md"))
    if "\n## Day by day\n" in path.read_text(encoding="utf-8")
]

PLAN = """\
# Oporto, mayo 2027

## Basics

- **Dates:** 2027-05-01 to 2027-05-06 (fixed)
- **Travellers:** 2 adultos; Ana y Luis

## Day by day

### Day 1, 2027-05-01

- 09:00-10:30 [flight] Montevideo a Oporto
  - price: 101 EUR (Kiwi, searched 2026-12-01)
  - link: https://example.com/uno
  - note: Aviso uno.
- [lodging] Casa azul
  - price: 102 EUR (Kiwi, searched 2026-12-02)
  - place: Hotel Inventado
  - checkout: 2027-05-02

### Day 2, 2027-05-02

- 12:00 [ferry] Cruce del río
  - note: Aviso tres.
  - price: 103 EUR (Kiwi, searched 2026-12-03)
  - link: https://example.com/tres

---

- 18:00 [car] Vuelta
  - price: 104 EUR (Kiwi, searched 2026-12-04)
  - link: https://example.com/cuatro

### Day 3, 2027-05-03

- 08:00 [train] Tren al sur
  - link: https://example.com/cinco
  - note: Aviso cinco.

## Flights

## Lodging

## Open questions
"""
LINES = PLAN.splitlines()
FIRST, LAST = LINES.index("## Day by day") + 1, LINES.index("## Flights")

MARKS = ("### ", "  - ", "- ")
STARTS = [
    indent + mark
    for indent in ("", " ", "  ", "   ", "    ", "\t", "\t\t", "> ", "  > ")
    for mark in ("", "-", "- ", "* ", "*", "+ ", "+", "– ", "• ", "1. ", "1) ", "- - ", "-  ",
                 "# ", "## ", "##", "### ", "###", "#### ", "##### ", "**", "- [ ] ")
]  # fmt: skip
EXTRA = ("x", " ", "*", "-", ".", ":", "[", "]", "#", "|", "<", "`")


def markup(line: str) -> int:
    """How far the line is markup: its mark, its time and kind, or its name and colon."""
    head = re.match(
        r"### Day \d+, [\d-]+|- (?:[\d:-]+ )?\[\w+\]|  - \w+:",
        line,
    )
    assert head, line
    return head.end()


def changes(line: str) -> set[str]:
    mark = next(mark for mark in MARKS if line.startswith(mark))
    text = line.removeprefix(mark)
    end = markup(line)
    changed = {start + text for start in STARTS}
    changed |= {line[:at] + line[at + 1 :] for at in range(end)}
    changed |= {line[:at] + extra + line[at:] for at in range(end) for extra in EXTRA}
    return changed - {line}


def read(text: str) -> tuple[Trip, Report]:
    report = Report()
    return parse(text, report), report


def content(trip: Trip) -> dict[str, tuple]:
    """What each day says, by its date, with no line numbers."""

    def item_content(item: Item) -> tuple:
        lines = (item.price, item.link, item.place, item.checkout, *item.notes)
        texts = tuple(line and line.text.strip() for line in lines)
        return (item.start, item.end, item.kind, item.title, texts)

    return {
        str(day.when): (day.number, day.label, *map(item_content, day.items)) for day in trip.days
    }


CLEAN = content(read(PLAN)[0])
ONE, TWO, THREE = CLEAN  # the dates of the three days
UNDER_TWO = "  - price: 103 EUR (Kiwi, searched 2026-12-03)"  # a line of day 2's first item
LAST_OF_TWO = "- 18:00 [car] Vuelta"  # day 2's second item


def left_out(text: str, *days: str) -> list[int]:
    """Check that the plan lacks exactly these days, each named in the report, and that the
    others are as they were. Returns the lines that are not read, each with its own report line."""
    trip, report = read(text)
    assert content(trip) == {day: said for day, said in CLEAN.items() if day not in days}
    for day in days:
        assert [n for n in report.notes if f"day {CLEAN[day][0]} is left out whole" in n], day
    about = [int(note.split(":")[0].removeprefix("line ")) for note in report.notes]
    assert sorted(about) == sorted([*trip.unread, *_headings(text, days)])
    return list(trip.unread)


def _headings(text: str, days: tuple[str, ...]) -> list[int]:
    lines = text.splitlines()
    return [
        n for n, line in enumerate(lines, 1) for day in days if re.match(rf"### .*{day}$", line)
    ]


def is_another_value(old: str, new: str) -> bool:
    """Whether only digits changed and the line is still well written: another day, date or time
    that nobody can tell from a mistake."""
    well_written = r"### Day \d+, 2027-05-0[1-9]|- \d?\d:\d\d(-\d?\d:\d\d)? \[.*"
    same = re.sub(r"\d", "", old) == re.sub(r"\d", "", new)
    return same and bool(re.fullmatch(well_written, new))


@pytest.mark.parametrize("number", [n for n in range(FIRST, LAST) if re.search(r"\w", LINES[n])])
def test_after_a_change_to_a_line_each_day_is_the_same_or_left_out_and_named(number):
    heading = LINES[number] if LINES[number].startswith("### ") else ""
    for line in sorted(changes(LINES[number])):
        if is_another_value(LINES[number], line):
            continue
        trip, report = read("\n".join([*LINES[:number], line, *LINES[number + 1 :]]) + "\n")
        where = f"line {number + 1} written {line!r}"
        days = content(trip)

        assert days.items() <= CLEAN.items(), where
        about = [note for note in report.notes if note.startswith(f"line {number + 1}: ")]
        assert (len(days) < len(CLEAN)) == (number + 1 in trip.unread) == bool(about), where
        cut = any("everything from here to '## Flights'" in note for note in about)
        for day in CLEAN.keys() - days.keys():
            named = [n for n in report.notes if f"day {CLEAN[day][0]} is left out whole" in n]
            below = cut and LINES.index(f"### Day {CLEAN[day][0]}, {day}") > number
            assert named or below or heading.endswith(day), f"{where}: {day} is not named"


HEADINGS = sorted(SECTIONS) + ["Tarde", "Plan B (descartado)", "Lodgin", "Research note", "lodging"]


@pytest.mark.parametrize("at", range(FIRST, LAST + 1))
def test_after_a_heading_at_any_place_each_day_is_the_same_or_left_out_and_named(at):
    for heading in [
        f"{'#' * n}{gap}{name}" for n in (1, 2, 3, 4) for gap in (" ", "") for name in HEADINGS
    ]:
        text = "\n".join([*LINES[:at], heading, *LINES[at:]]) + "\n"
        trip, report = read(text)
        where = f"{heading!r} at line {at + 1}"
        days = content(trip)

        assert days.items() <= CLEAN.items(), where
        assert (len(days) < len(CLEAN)) <= bool(trip.unread), where
        cut = any(
            note.startswith(f"line {at + 1}: ") and "everything from here to '## " in note
            for note in report.notes
        )
        below = [day for day in CLEAN if LINES.index(f"### Day {CLEAN[day][0]}, {day}") >= at]
        assert not cut or not days.keys() & set(below), where
        for day in CLEAN.keys() - days.keys():
            named = [n for n in report.notes if f"day {CLEAN[day][0]} is left out whole" in n]
            assert named or (cut and day in below), f"{where}: {day} is not named"


@pytest.mark.parametrize("path", FIXTURES, ids=lambda path: path.stem)
def test_no_line_of_a_well_written_trip_is_unread(path):
    assert read(path.read_text(encoding="utf-8"))[0].unread == ()


NOTES = [
    "Día 2: entrada a la torre",
    "Día 2 (opcional)",
    "Día 2 del pase",
    "2027-05-04",
    "Lodging",
    "**Lodging**",
    "Checkout a las 11",
    "Checkout 11:00",
    "Check-out: 11:00",
    "[opcional] subir a la torre",
    "ver [el mapa](https://example.com/mapa)",
    "Horarios del [bus](https://example.com/h)",
    "#3 del ranking",
    "* con asterisco",
    "1. primero la torre",
    "precio | horario",
]
# Without `note: ` these could be an item or a day of their own.
ONLY_WITH_ITS_NAME = [
    "21:00 Cena",
    "21:00 cierra la boletería",
    "10:00 abre la boletería",
    "09:00-10:30 desayuno",
    "10:00 - 12:00 [flights] AB123",
    "[ferry] Cruce",
    "Day 2, 2027-05-02",
    "Ojo: llevar abrigo",
    "hotel: Casa B",
    "price 9 EUR",
    "Price 9 EUR",
    "**Price** 9 EUR",
    "Día 2, y más",
    "Día 2: 13/3",
    "[lodgin] Hotel Sol",
    "ver [ferri]",
]


@pytest.mark.parametrize(
    "line",
    [f"  - {note}" for note in NOTES]
    + [f"  - note: {note}" for note in NOTES + ONLY_WITH_ITS_NAME]
    + [
        "  -  note: llevar agua",
        "  -  llevar agua",
        "    - llevar agua",
        "      - note: llevar agua",
    ],
)
def test_a_remark_is_read_whatever_it_says(line):
    trip, report = read(PLAN.replace(UNDER_TWO, f"{line}\n{UNDER_TWO}"))

    assert trip.unread == () and report.notes == []
    remark = re.sub(r"^\s+-\s+(note: )?", "", line)
    first, second = trip.days[1].items
    assert remark in [note.text for note in first.notes]
    assert first.price and "103 EUR" in first.price.text and second.notes == ()


ITEMS = [
    "-  10:00 [bus] Traslado",
    "- 10:00 - 12:00 [flight] AB123",
    "- 10:00 [activity] Sala ##3",
    "- 10:00 [activity] Museo, entrada del 2027-05-04",
    "- 10:00 Visita a [Sintra](https://en.wikipedia.org/wiki/Sintra_(Portugal))",
    "- Museo [opcional]",
    "- Check-out",
    "- Cena en Ramiro",
    "- ???",
    "- 🎉",
    "- 21:00 [taxi] Taxi al hotel",
]


@pytest.mark.parametrize("line", ITEMS)
def test_an_item_keeps_its_own_price(line):
    trip, _ = read(PLAN.replace(LAST_OF_TWO, line))

    first, second = trip.days[1].items
    assert trip.unread == ()
    assert first.price and "103 EUR" in first.price.text
    assert second.price and "104 EUR" in second.price.text


# Each goes under day 2's first item, above its price.
UNDER_AN_ITEM = [
    *(f"  - {remark}" for remark in ONLY_WITH_ITS_NAME),
    "  -  Ojo: llevar abrigo",
    "    10:00 sigue la nota",
    "    [ojo] sigue la nota",
    "  y sigue el 2027-05-02",
    "\tDía 2, y más",
    "  * 10:00 [ferry] Cruce",
    "  + 10:00 [ferry] Cruce",
    "  1. [ferry] Cruce",
    "  1. 10:00 Museo",
    " 10:00 Museo",
    "  21:00 Cena en Ramiro",
    "\t- 10:00 [ferry] Cruce",
    "  -10:00 [ferry] Cruce",
    "  10.00 [ferry] Cruce",
    "*10:00 [ferry] Cruce",
    "+10:00 [ferry] Cruce",
    "Una idea suelta.",
    "**Ojo:** llevar **abrigo**",
    "* * *",
    "###",
    "#### Tarde",
    "### Sábado",
    "- 10:00 [lodgin] Casa",
    "- 10:00 [ferry]",
    "- price: 90 EUR (Kiwi, searched 2026-12-09)",
    "- 12:00 [activity] Museo <https://example.com>",
    "- 12:00 [activity] Museo <a confirmar>",
    "  - link: <https://example.com/x>",
    "  - note: ver <a confirmar>",
]


@pytest.mark.parametrize("line", UNDER_AN_ITEM)
def test_a_line_that_is_not_read_leaves_its_whole_day_out(line):
    text = PLAN.replace(UNDER_TWO, f"{line}\n{UNDER_TWO}")

    assert left_out(text, TWO) == [text.splitlines().index(line) + 1]


DAY_HEADINGS = [
    "Day 2: 2027-05-02",
    "Day 2 (2027-05-02)",
    "**Day 2** 2027-05-02",
    "- Day 2: 2027-05-02",
    "- Day 2 2027-05-02",
    "- **Day 2, 2027-05-02**",
    "  - Day 2, 2027-05-02",
    "  - Day 2: 2027-05-02",
    "  - Day 2 2027-05-02",
    "  - **Day 2, 2027-05-02**",
    "  - Day 2, 2027-05-02, Sintra",
    "2027-05-02",
    "### 2027-05-02",
    "#### Day 2, 2027-05-02",
    "###Day 2, 2027-05-02",
    "### Day 2, 13 de marzo",
    "### Day 2, 2027-02-30",
    "### Day 2, 2027-05-02, Sintra",
    "### Day 2, 2027-05-02 - 10:00 [flight] TP123",
]


@pytest.mark.parametrize("heading", DAY_HEADINGS)
def test_a_mistyped_day_leaves_itself_and_the_day_above_out(heading):
    text = PLAN.replace("### Day 2, 2027-05-02", heading)
    trip, report = read(text)

    number = text.splitlines().index(heading) + 1
    assert list(content(trip)) == [THREE]
    assert trip.unread == (number,)
    assert [int(re.findall(r"\d+", note)[0]) for note in report.notes] == [number, FIRST + 2]
    assert "day 1 is left out whole" in report.notes[1]


# What cuts the plan: nothing from its line to the next section is read, a good day included.
CUTS = [
    "##Day 2, 2027-05-02",
    "# Day 2, 2027-05-02",
    "## 2027-05-02",
    "## Day2, 2027-05-02",
    "## Day 2, 2027-05-02",
    "## **Day 2, 2027-05-02**",
    "## Segundo tramo",
    "## Tarde\nLibre.\n\n## Noche\n\n### Day 2, 2027-05-02",
    "##",
]


@pytest.mark.parametrize("heading", CUTS)
def test_a_heading_in_the_middle_leaves_out_the_day_above_and_all_to_the_next_section(heading):
    text = PLAN.replace("### Day 2, 2027-05-02", heading)
    trip, report = read(text)

    number = text.splitlines().index(heading.splitlines()[0]) + 1
    assert trip.days == () and trip.unread == (number,)
    [above, cut] = sorted(report.notes)
    assert "day 1 is left out whole" in above
    assert "everything from here to '## Flights' is left out" in cut


def test_with_no_section_after_the_plan_all_to_the_end_is_left_out():
    text = PLAN.partition("## Flights")[0].replace("### Day 3, 2027-05-03", "## Otro")
    trip, report = read(text)

    assert list(content(trip)) == [ONE]
    assert "everything from here to the end of the file" in report.text()


@pytest.mark.parametrize(
    "section", ["## Day 4\n\n* 10:00 Museo", "## Day 4\n\n1. 10:00 Museo", "## Plan 2027-05-04"]
)
def test_a_section_with_a_day_in_its_name_far_from_the_plan_leaves_no_day_out(section):
    text = PLAN.replace("## Lodging\n", f"{section}\n\n## Lodging\n")

    assert left_out(text) == [text.splitlines().index(section.splitlines()[0]) + 1]


@pytest.mark.parametrize(
    "section", ["## Seguro\n\n### Contacto\n\nPóliza anual.", "## Valijas\n\n---\n"]
)
def test_an_added_section_with_only_text_below_the_day_plan_is_the_owners(section):
    trip, report = read(PLAN.replace("## Flights", f"{section}\n\n## Flights"))

    assert trip.unread == () and report.notes == []


@pytest.mark.parametrize(
    "section",
    [
        "## Valijas\n\n- Una de mano",
        "## Gastos\n\n| 10 EUR | Museo |",
        "## Mis notas\n\nTexto.\n\n## Day 4\n\n* 10:00 Museo",
        "##Lodging\n\n| Place | Searched |\n|---|---|\n| Casa | 2026-12-09 |",
    ],
)
def test_an_added_section_with_more_than_text_could_be_part_of_the_last_day(section):
    text = PLAN.replace("## Flights", f"{section}\n\n## Flights")

    assert left_out(text, THREE) == [text.splitlines().index(section.splitlines()[0]) + 1]


@pytest.mark.parametrize(
    "notes",
    [
        "- Falta la valija.",
        "- [Ferry](https://example.com/f) sale a las 9",
        "- 10:00 [Bus](https://example.com/b), el primero",
        "### Día 2\n\nTexto.",
        "### Día 2, Sintra\n\n- Palacio",
        "* 10:00 abre el museo\n\n| Museo | 2027-05-02 |",
    ],
)
def test_what_is_under_the_next_section_is_that_sections(notes):
    text = PLAN.replace("## Flights\n", f"## Research notes\n\n{notes}\n\n## Flights\n")
    trip, report = read(text)

    assert content(trip) == CLEAN and trip.unread == () and report.notes == []


# The examples of the reviews of this reader, as the reviews wrote them.
MARCH = """\
# Lisboa, marzo 2027

## Day by day

### Day 1, 2027-03-12
- 09:00 [flight] Vuelo
{}
  - price: 41 EUR (Skiplagged, searched 2026-12-09)
- 21:00 [activity] Cena

## Flights
"""
READ_IN_REVIEWS = [
    "  - Día 2: entrada a la torre",
    "  - 2027-03-13",
    "  - Día 2 (opcional)",
    "  - Día 2 del pase",
    "  -  note: llevar agua",
    "  - Checkout 11:00",
    "  - Check-out: 11:00",
    "- Check-out",
    "- ???",
    "-  10:00 [bus] Traslado",
    "- 10:00 [activity] Sala ##3",
    "- 10:00 Visita a [Sintra](https://en.wikipedia.org/wiki/Sintra_(Portugal))",
    "  - Horarios del [bus](https://example.com/h)",
]
LEFT_OUT_IN_REVIEWS = [
    "## 2027-05-02",
    "## Day2, 2027-05-02",
    "## **Day 2, 2027-05-02**",
    "  * 10:00 [ferry] Cruce\n    - price: 90 EUR (Kiwi, searched 2026-12-09)",
    "  + 10:00 [ferry] Cruce\n    - link: https://example.com/x",
    "  1. 10:00 [ferry] Cruce",
    "\t- 10:00 [ferry] Cruce",
    "  -10:00 [ferry] Cruce",
    "  10.00 [ferry] Cruce\n    - price: 90 EUR (Kiwi, searched 2026-12-09)",
    "*10:00 [ferry] X",
    "*[ferry] X",
    "+10:00 [ferry] X",
    "- 12:00 [activity] Museo <https://example.com>",
    "  - link: <https://example.com/x>",
    "  - note: ver <https://example.com/x>",
    "###",
    "## Mis notas\n\n## Day 2, 2027-03-13\n- 10:00 [activity] Duomo",
    "## Day 2\n* 10:00 Museo",
    "## Day 2\n1. 10:00 Museo",
    "  -  Ojo: llevar abrigo",
    "  - 10:00 - 12:00 [flights] AB123",
    "- Day 2: 2027-03-13",
    "- Day 2 2027-03-13",
    "Day 2: 2027-03-13",
    "Day 2 (2027-03-13)",
    "**Day 2** 2027-03-13",
    "  21:00 Cena en Ramiro",
    "  1. 10:00 Museo",
    " 10:00 Museo",
    "  - hotel: Casa B\n    - price: 90 EUR (Kiwi, searched 2026-12-09)",
    "**Ojo:** llevar **abrigo**",
    "### Day 2, 2027-03-13 - 10:00 [flight] TP123",
    "### Day 2, 2027-03-13, Sintra",
    "### Day 2, 13 de marzo",
    "## Tarde\nLibre.\n\n## Noche\n\n### Day 2, 2027-03-13",
    "## Plan B (descartado)\n\n### Day 2, 2027-03-13\n- 09:00 [activity] PLAN DESCARTADO",
    "##Lodging",
    "# Tips",
    "# Budget",
    "##Research notes",
    "  - Día 2, 13 de marzo",
    "  - Day 2, 2/5/2027",
    "  - [lodgin] Hotel Sol",
    "  - **Price:** 51 EUR (Viator, searched 2026-12-16)",
    "  - Price : 51 EUR (Viator, searched 2026-12-16)",
]


@pytest.mark.parametrize("lines", READ_IN_REVIEWS)
def test_what_the_reviews_found_refused_by_mistake_is_read(lines):
    trip, _ = read(MARCH.format(lines))

    assert len(trip.days) == 1 and trip.unread == ()


@pytest.mark.parametrize("lines", LEFT_OUT_IN_REVIEWS)
def test_what_the_reviews_found_read_by_mistake_leaves_its_day_out(lines):
    trip, report = read(MARCH.format(lines))

    assert trip.days == () and trip.unread
    assert "day 1 is left out whole" in report.text()


def test_a_day_in_a_section_of_the_owners_never_takes_the_place_of_the_real_one():
    plan_b = (
        "## Plan B (descartado)\n\n### Day 2, 2027-05-02\n- 09:00 [activity] PLAN DESCARTADO\n"
        "  - price: 999 EUR (Kiwi, searched 2026-12-16)\n\n"
    )
    page, report = build(PLAN.replace("## Flights", f"{plan_b}## Flights"))

    assert "DESCARTADO" not in page and "999 EUR" not in page and "DESCARTADO" not in report.text()
    assert "Cruce del río" in page and "Tren al sur" not in page


def test_each_line_that_is_not_read_is_named_and_the_day_once():
    lines = "*10:00 Uno\n+11:00 Dos\nTres\n"
    text = PLAN.replace(LAST_OF_TWO, lines + LAST_OF_TWO)

    assert len(left_out(text, TWO)) == 3


@pytest.mark.parametrize(
    "above",
    [
        "Una línea por ítem.\n`place:` es opcional.\n  Y sigue acá.",
        "3 dias en Lisboa.",
        "**Nota:** horarios locales.",
        "Llegamos el día 1 a la tarde.",
    ],
)
def test_the_explanation_above_the_first_day_is_not_part_of_the_plan(above):
    trip, report = read(PLAN.replace("### Day 1,", f"{above}\n\n### Day 1,"))

    assert trip.unread == () and report.notes == []


@pytest.mark.parametrize("above", ["- 10:00 [bus] Uno", "* Dos", "10:00 Tres", "El 2027-05-01"])
def test_a_line_of_the_plan_above_the_first_day_is_unread_and_leaves_no_day_out(above):
    text = PLAN.replace("### Day 1,", f"{above}\n\n### Day 1,")

    assert left_out(text) == [text.splitlines().index(above) + 1]


def test_the_untouched_template_gives_one_line_for_its_day():
    template = Path(__file__).parents[1] / "trips" / "_template.md"
    page, report = build(template.read_text(encoding="utf-8"))

    assert len([note for note in report.notes if "<...>" in note]) == 1
    assert not [note for note in report.notes if "Day" in note or "first day" in note]


@pytest.mark.parametrize(
    "line", ["- 10:00 Privado Sosa", "  * nota de Privado Sosa", "### Sosa", "## Sosa", "#Sosa"]
)
def test_the_report_never_quotes_a_line_that_is_not_read(line):
    text = PLAN.replace(UNDER_TWO, f"{line} <a confirmar>\n{line.replace('- ', '-')}\n{UNDER_TWO}")
    _, report = read(text)

    assert report.notes and "Sosa" not in report.text()
