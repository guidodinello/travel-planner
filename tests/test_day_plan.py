"""The contract of "Day by day": it is read whole, or nothing is built and each line to fix is said.

A line is read when it is written as the template writes it. These tests change every line of a
well-written plan in every way listed here, put a heading at every place of it, and check that the
result is the whole plan or a refusal that names a line, never a part of the plan. They check the
opposite too: no valid line is taken for a mistake.
Every trip is invented.
"""

import re
from collections import Counter
from pathlib import Path

import pytest
from trip_page import SECTIONS, TEMPLATE_DAY, Item, Report, Trip, Unreadable, build, main, parse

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


def refused(text: str) -> list[int]:
    """Check that nothing is made from this file. Returns the lines the refusal names."""
    with pytest.raises(Unreadable) as error:
        parse(text, Report())
    return [number for number, _ in error.value.problems]


def content(trip: Trip) -> dict[str, tuple]:
    """What each day says, by its number, with no line numbers."""

    def item_content(item: Item) -> tuple:
        lines = (item.price, item.link, item.place, item.checkout, *item.notes)
        texts = tuple(line and line.text.strip() for line in lines)
        return (item.start, item.end, item.kind, item.title, texts)

    return {
        day.number: (str(day.when), day.label, *map(item_content, day.items)) for day in trip.days
    }


CLEAN = content(read(PLAN)[0])
UNDER_TWO = "  - price: 103 EUR (Kiwi, searched 2026-12-03)"  # a line of day 2's first item
LAST_OF_TWO = "- 18:00 [car] Vuelta"  # day 2's second item


def said(trip: Trip) -> Counter[str]:
    """The lines a plan is written with, as the days that were read say them."""
    lines: list[str] = []
    for day in trip.days:
        lines.append(f"### Day {day.number}, {day.when}")
        for item in day.items:
            time = f"{item.start}-{item.end} " if item.end else f"{item.start} " * bool(item.start)
            lines.append(f"- {time}[{item.kind}] {item.title}")
            keyed = {name: getattr(item, name) for name in ("price", "link", "place", "checkout")}
            lines += [f"  - {name}: {line.text}" for name, line in keyed.items() if line]
            lines += [f"  - note: {note.text}" for note in item.notes]
    return Counter(lines)


def number_of(text: str, line: str) -> int:
    return text.splitlines().index(line) + 1


def is_another_value(old: str, new: str) -> bool:
    """Whether only digits changed and the line is still well written: another day, date or time
    that nobody can tell from a mistake."""
    well_written = r"### Day \d+, 2027-05-0[1-9]|- \d?\d:\d\d(-\d?\d:\d\d)? \[.*"
    same = re.sub(r"\d", "", old) == re.sub(r"\d", "", new)
    return same and bool(re.fullmatch(well_written, new))


WRITTEN = [n for n in range(FIRST, LAST) if re.search(r"\w", LINES[n])]


def test_the_plan_says_every_line_it_is_written_with():
    assert said(read(PLAN)[0]) == Counter(LINES[number] for number in WRITTEN)
    assert read(PLAN)[1].notes == []


@pytest.mark.parametrize("number", WRITTEN)
def test_after_a_change_to_a_line_the_plan_is_whole_or_refused_by_line(number):
    below = next((n for n in WRITTEN if n > number), LAST)
    for line in sorted(changes(LINES[number])):
        if is_another_value(LINES[number], line):
            continue
        text = "\n".join([*LINES[:number], line, *LINES[number + 1 :]]) + "\n"
        try:
            days = content(read(text)[0])
        except Unreadable as error:
            # The changed line, or the next one when it no longer fits under it.
            assert error.problems[0][0] in (number + 1, below + 1), f"{line!r}: {error}"
        else:
            assert days == CLEAN, f"line {number + 1} written {line!r}"


HEADINGS = sorted(SECTIONS) + ["Tarde", "Plan B (descartado)", "Lodgin", "Research note", "lodging"]


@pytest.mark.parametrize("at", range(FIRST, LAST + 1))
def test_after_a_heading_at_any_place_the_plan_is_whole_or_refused_by_line(at):
    for heading in [
        f"{'#' * n}{gap}{name}" for n in (1, 2, 3, 4) for gap in (" ", "") for name in HEADINGS
    ]:
        try:
            trip, _ = read("\n".join([*LINES[:at], heading, *LINES[at:]]) + "\n")
        except Unreadable as error:
            assert all(number for number, _ in error.problems), f"{heading!r} at line {at + 1}"
        else:
            assert content(trip) == CLEAN, f"{heading!r} at line {at + 1}"


# The same plan with no kinds: an item can then look like any note.
BARE = [
    re.sub(r"^(- (?:[\d:-]+ )?)\[\w+\] ", r"\1", line)
    for line in LINES
    if line not in ("  - link: https://example.com/cinco", "  - note: Aviso cinco.")
]
BARE_LAST = BARE.index("## Flights")
# A section of the template that the file does not have, typed in the middle of the plan. With
# items that have no kind below it, nothing tells it from the real one. The named exception.
UNDECIDABLE = {f"## {name}" for name in SECTIONS if f"## {name}" not in LINES}


@pytest.mark.parametrize("at", range(FIRST, BARE_LAST + 1))
def test_after_a_heading_at_any_place_no_item_without_a_kind_is_lost_unsaid(at):
    whole = content(read("\n".join(BARE))[0])
    for heading in [
        f"{'#' * n}{gap}{name}" for n in (1, 2, 3, 4) for gap in (" ", "") for name in HEADINGS
    ]:
        try:
            trip, report = read("\n".join([*BARE[:at], heading, *BARE[at:]]) + "\n")
        except Unreadable as error:
            assert all(number for number, _ in error.problems)
            continue
        named = any(note.startswith(f"line {at + 1}: ") for note in report.notes)
        assert content(trip) == whole or named or heading in UNDECIDABLE, f"{heading!r}, {at + 1}"


@pytest.mark.parametrize("item", ["21:00 Cena en Ramiro", "Check-out", "Día libre"])
def test_the_last_item_with_no_kind_written_another_way_is_never_lost_unsaid(item):
    plan = PLAN.replace("## Flights", f"- {item}\n\n## Flights")
    whole = content(read(plan)[0])
    number = number_of(plan, f"- {item}")
    for start in STARTS:
        if start.strip(" -"):  # with only spaces and hyphens it is an item or a remark
            try:
                trip, report = read(plan.replace(f"- {item}", start + item))
            except Unreadable as error:
                assert [n for n, _ in error.problems] == [number], start
            else:
                named = any(note.startswith(f"line {number}: ") for note in report.notes)
                kept = [note for note in trip.days[-1].items[-1].notes if item in note.text]
                assert content(trip) == whole or named or kept, start  # kept as a remark


@pytest.mark.parametrize("mark", ["* ", "+ ", "-", "1. ", ""])
def test_the_lines_under_an_item_that_is_not_read_are_not_named_as_the_item_aboves(mark):
    text = PLAN.replace("- 18:00 [car] Vuelta", f"{mark}18:00 [car] Vuelta")

    assert refused(text) == [number_of(text, f"{mark}18:00 [car] Vuelta")]


def test_a_day_with_no_item_is_left_out_and_said():
    text = PLAN.replace("## Flights", "### Day 4, 2027-05-04\n\n## Flights")
    trip, report = read(text)

    assert content(trip) == CLEAN
    assert report.notes == [
        f"line {number_of(text, '### Day 4, 2027-05-04')}: a day with no item, left out"
    ]


@pytest.mark.parametrize("number", range(FIRST, LAST))
def test_after_an_indent_at_any_line_the_plan_is_whole_or_refused_by_line(number):
    for indent in (" ", "  ", "   ", "    ", "\t"):
        text = "\n".join([*LINES[:number], indent + LINES[number], *LINES[number + 1 :]]) + "\n"
        try:
            assert content(read(text)[0]) == CLEAN, f"{indent!r} at line {number + 1}"
        except Unreadable as error:
            assert all(n for n, _ in error.problems)


# The one exception: with a whole line deleted, or written twice, what is left can be a good plan
# too, and nobody can tell it from the one that was meant. Then it says what is written, no less
# and no more.
@pytest.mark.parametrize("number", range(FIRST, LAST))
@pytest.mark.parametrize("times", [0, 2])
def test_with_a_line_deleted_or_repeated_the_plan_says_what_is_written_or_is_refused(number, times):
    lines = [*LINES[:number], *[LINES[number]] * times, *LINES[number + 1 :]]
    try:
        trip, _ = read("\n".join(lines) + "\n")
    except Unreadable as error:
        assert all(n for n, _ in error.problems)
    else:
        written = Counter(
            line for line in lines[FIRST : lines.index("## Flights")] if line.strip("- ")
        )
        assert said(trip) == written


@pytest.mark.parametrize(
    ("old", "new", "jumps"),
    [
        ("### Day 2, 2027-05-02\n", "", 1),
        ("### Day 3, 2027-05-03", "### Day 4, 2027-05-03", 1),
        ("### Day 3, 2027-05-03", "### Day 3, 2027-05-04", 1),
        ("### Day 3, 2027-05-03", "### Day 3, Sintra", 0),
        # The last heading deleted: its items join the day above, and a plan can be half written.
        ("### Day 3, 2027-05-03\n", "", 0),
    ],
)
def test_a_jump_between_two_days_is_reported_and_stops_nothing(old, new, jumps):
    assert old in PLAN
    _, report = read(PLAN.replace(old, new))

    assert len([note for note in report.notes if "a day may be missing" in note]) == jumps
    assert len(report.notes) == jumps


@pytest.mark.parametrize("path", FIXTURES, ids=lambda path: path.stem)
def test_no_line_of_a_well_written_trip_is_unread(path):
    trip, _ = read(path.read_text(encoding="utf-8"))

    assert trip.days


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
    ],
)
def test_a_remark_is_read_whatever_it_says(line):
    trip, report = read(PLAN.replace(UNDER_TWO, f"{line}\n{UNDER_TWO}"))

    assert report.notes == []
    remark = re.sub(r"^\s+-\s+(note: )?", "", line)
    first, second = trip.days[1].items
    assert remark in [note.text for note in first.notes]
    assert first.price and "103 EUR" in first.price.text and second.notes == ()


@pytest.mark.parametrize("indent", ["  ", "   ", "    ", "      "])
def test_the_first_line_under_an_item_sets_the_indent_of_the_others(indent):
    text = PLAN.replace("\n  - ", f"\n{indent}- ")

    assert content(read(text)[0]) == CLEAN
    other = f"{indent}  - note: más adentro"
    text = text.replace(f"\n{indent}{UNDER_TWO.strip()}", f"\n{other}\n{indent}{UNDER_TWO.strip()}")
    assert refused(text) == [number_of(text, other)]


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
def test_a_line_that_is_not_read_stops_the_run(line):
    text = PLAN.replace(UNDER_TWO, f"{line}\n{UNDER_TWO}")

    assert refused(text) == [number_of(text, line)]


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
def test_a_mistyped_day_stops_the_run(heading):
    text = PLAN.replace("### Day 2, 2027-05-02", heading)

    assert refused(text)[0] == number_of(text, heading)


# Any `#` or `##` line ends the plan: the days and items below it are outside.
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
def test_a_heading_in_the_middle_stops_the_run(heading):
    text = PLAN.replace("### Day 2, 2027-05-02", heading)

    lines = refused(text)
    # Its days and items are named, and so are their prices: one run lists every line to move.
    for line in ("- 12:00 [ferry] Cruce del río", UNDER_TWO, "### Day 3, 2027-05-03"):
        assert number_of(text, line) in lines


@pytest.mark.parametrize("heading", ["## Otro", "# Otro", "## Research notes"])
def test_the_plan_ends_at_a_heading_and_no_day_or_item_is_read_after_it(heading):
    text = PLAN.partition("## Flights")[0].replace("### Day 3, 2027-05-03", f"{heading}")

    first = number_of(text, "- 08:00 [train] Tren al sur")
    named = [] if heading == "## Research notes" else [number_of(text, heading)]
    assert refused(text) == [*named, first, first + 1, first + 2]


# Lines of the plan that are outside it, under a section of the template and one of the owner's.
OUTSIDE = [
    "### Day 4, 2027-05-04",
    "### Día 2",
    "### Día 2, Sintra",
    "#### Day 2: 2027-05-02",
    "###Day 2",
    "## Day 4",
    "> ### Day 2",
    "- 10:00 [ferry] Cruce",
    "- 10:00-11:00 [ferri] Cruce",
    "* 10:00 [Ferry] Cruce",
    "  - price: 90 EUR (Kiwi, searched 2026-12-09)",
    "  - link: https://example.com/x",
    "    - note: algo",
]


@pytest.mark.parametrize("section", ["## Research notes", "## Notas mías"])
@pytest.mark.parametrize("line", OUTSIDE)
def test_a_line_of_the_plan_anywhere_else_stops_the_run(section, line):
    notes = f"{section}\n\nTexto.\n{line}\n\n"
    before = PLAN.replace("## Day by day", f"{notes}## Day by day")
    for text in (before, PLAN.replace("## Lodging\n", f"{notes}## Lodging\n"), f"{PLAN}\n{notes}"):
        assert refused(text) == [number_of(text, line)]


def test_an_item_with_no_time_is_a_note_only_under_a_section_of_the_template():
    note = "- [ferry] no sale en invierno (https://example.com/f, read 2026-12-16)"
    text = PLAN.replace("## Flights\n", f"## Research notes\n\n{note}\n\n## Flights\n")

    trip, report = read(text)
    assert content(trip) == CLEAN and report.notes == []
    text = text.replace("## Research notes", "## Plan B (descartado)")
    assert refused(text) == [number_of(text, "## Plan B (descartado)"), number_of(text, note)]


@pytest.mark.parametrize(
    "section",
    [
        "## Seguro\n\n### Contacto\n\nPóliza anual.",
        "## Valijas\n\n---\n",
        "## Valijas\n\n- Una de mano",
        "## Gastos\n\n| 10 EUR | Museo |",
        "## Plan B (descartado)\n\nEl segundo día, el ferry de las 10:00.\n\n- Museo, 90 EUR",
    ],
)
def test_an_added_section_with_nothing_of_a_plan_is_the_owners(section):
    text = PLAN.replace("## Flights", f"{section}\n\n## Flights")
    trip, report = read(text)

    assert content(trip) == CLEAN
    # Right below the plan it is said, once: a section further down is not.
    [note] = report.notes
    assert note.startswith(f"line {number_of(text, section.splitlines()[0])}: ")
    assert read(PLAN.replace("## Lodging", f"{section}\n\n## Lodging"))[1].notes == []


@pytest.mark.parametrize(
    ("section", "expected"),
    [
        ("## Mis notas\n\nTexto.\n\n## Day 4\n\n* 10:00 Museo", "## Day 4"),
        ("## Day 4\n\n1. 10:00 Museo", "## Day 4"),
        ("## Plan 2027-05-04\n\n* 10:00 Museo", None),
        ("##Lodging\n\n| Place | Searched |\n|---|---|\n| Casa | 2026-12-09 |", None),
    ],
)
@pytest.mark.parametrize("before", ["## Flights", "## Open questions"])
def test_a_section_named_as_a_day_stops_the_run_and_any_other_leaves_the_plan_whole(
    section, expected, before
):
    text = PLAN.replace(before, f"{section}\n\n{before}")

    if expected:
        assert number_of(text, expected) in refused(text)
    else:
        assert content(read(text)[0]) == CLEAN


@pytest.mark.parametrize(
    "notes",
    [
        "- Falta la valija.",
        "- [Ferry](https://example.com/f) sale a las 9",
        "- 10:00 [Bus](https://example.com/b), el primero",
        "* 10:00 abre el museo\n\n| Museo | 2027-05-02 |",
        "- [ ] ¿Ferry o tren?",
        "  - Horarios del ferry: en la web",
        "### Link: el mapa",
    ],
)
def test_what_is_under_the_next_section_is_that_sections(notes):
    text = PLAN.replace("## Flights\n", f"## Research notes\n\n{notes}\n\n## Flights\n")
    trip, report = read(text)

    assert content(trip) == CLEAN and report.notes == []


@pytest.mark.parametrize("name", sorted(SECTIONS))
def test_a_section_of_the_template_written_twice_stops_the_run(name):
    text = f"{PLAN}\n## {name}\n"
    if f"## {name}\n" in PLAN:
        assert refused(text) == [len(text.splitlines())]
    else:
        assert content(read(text)[0]) == CLEAN
        assert refused(f"{text}\n## {name}\n") == [len(text.splitlines()) + 2]


@pytest.mark.parametrize(
    "written", ["## Day by Day", "##Day by day", "# Day by day", "## Day by dya"]
)
def test_a_mistyped_heading_of_the_plan_is_named_with_the_lines_below_it(written):
    text = PLAN.replace("## Day by day", written)

    lines = refused(text)
    assert lines[0] == number_of(text, written)
    assert number_of(text, "### Day 1, 2027-05-01") in lines


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("### Day 3, 2027-05-03", "### Day 2, 2027-05-03"),
        ("### Day 3, 2027-05-03", "### Día 02, 2027-05-03"),
        ("### Day 3, 2027-05-03", "### Day 3, 2027-05-02"),
        ("  - note: Aviso cinco.", "  - link: https://example.com/seis"),
        ("  - note: Aviso cinco.", "  - LINK:"),
    ],
)
def test_a_day_a_date_or_a_line_of_an_item_written_twice_stops_the_run(old, new):
    text = PLAN.replace(old, new)

    assert refused(text) == [number_of(text, new)]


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
REFUSED_IN_REVIEWS = [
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
    "  - note: alternativa\n    - price: 90 EUR (Kiwi, searched 2026-12-09)",
    "### Plan B (descartado)\n\n### Day 2, 2027-03-13\n- 09:00 [activity] PLAN DESCARTADO",
    "#### Plan B (descartado)",
    "**Plan B**",
    "Plan B, descartado",
    "## Plan B (descartado)\n- [activity] PLAN DESCARTADO",
    "# Nota\n\n## Lodging\n\n### Day 2, 2027-03-13\n- 09:00 [activity] Paseo",
    "## Research notes\n\n### Day 2, Sintra\n- Palacio",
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

    assert len(trip.days) == 1


@pytest.mark.parametrize("lines", REFUSED_IN_REVIEWS)
def test_what_the_reviews_found_read_by_mistake_stops_the_run(lines):
    text = MARCH.format(lines)

    first = text.splitlines().index(lines.splitlines()[0]) + 1
    # A heading is not named when it is a good one: the lines it leaves outside the plan are.
    assert first <= refused(text)[0] <= first + len(lines.splitlines())


PLAN_B = """\
{}

### Day 2, 2027-05-02
- 09:00 [activity] PLAN DESCARTADO
  - price: 999 EUR (Kiwi, searched 2026-12-16)

"""


@pytest.mark.parametrize("before", ["### Day 3, 2027-05-03", "## Flights", "## Lodging"])
@pytest.mark.parametrize(
    "heading",
    [
        "## Plan B (descartado)",
        "### Plan B (descartado)",
        "#### Plan B",
        "**Plan B**",
        "Plan B",
        "",
    ],
)
def test_a_discarded_plan_never_takes_the_place_of_the_real_one(heading, before):
    text = PLAN.replace(before, PLAN_B.format(heading) + before)

    assert text.splitlines().index("- 09:00 [activity] PLAN DESCARTADO") in refused(text)


def test_a_file_with_problems_writes_no_page_and_lists_every_line_once(tmp_path, capsys):
    trip, out = tmp_path / "viaje.md", tmp_path / "viaje.html"
    text = PLAN.replace(LAST_OF_TWO, f"*10:00 Uno\n+11:00 Dos\nTres\n{LAST_OF_TWO}")
    text += "\n## Plan B\n\n### Day 2, 2027-05-02\n"
    trip.write_text(text, encoding="utf-8")

    assert main([str(trip), "--out", str(out)]) == 2
    err = capsys.readouterr().err
    assert not out.exists() and "earlier run" not in err
    numbers = [number_of(text, line) for line in ("*10:00 Uno", "+11:00 Dos", "Tres")]
    assert f"lines {', '.join(map(str, numbers))}: " in err
    assert f"line {len(text.splitlines())}: " in err

    out.write_text("la de ayer", encoding="utf-8")
    assert main([str(trip), "--out", str(out)]) == 2
    assert out.read_text(encoding="utf-8") == "la de ayer"
    assert f"{out} is from an earlier run" in capsys.readouterr().err


@pytest.mark.parametrize(
    "above",
    [
        "Llegamos el día 1 a la tarde.",
        "3 dias en Lisboa.",
        "**Nota:** horarios locales.",
        "10:00 Tres",
        "10:00 [Bus](https://example.com/b), el primero",
        "[bus] y tren según el día.",
        "[flights] Uno",
        "  Note: ...",
        "  price: 9 EUR (Kiwi, searched 2026-12-09)",
        "**09:00** [flight] Uno",
        "09.00 [flight] Uno",
        "**[flight]** Uno",
    ],
)
def test_other_text_above_the_first_day_is_said_and_stops_nothing(above):
    text = PLAN.replace("### Day 1,", f"{above}\n\n### Day 1,")

    trip, report = read(text)

    assert content(trip) == CLEAN
    assert report.notes == [not_read(f"line {number_of(text, above)}")]


def not_read(where: str) -> str:
    return f"text above the first day of '## Day by day' is not read: {where}"


def test_the_lines_above_the_first_day_are_said_in_one_line():
    text = PLAN.replace("### Day 1,", "Uno.\n\nDos.\n  Tres.\n\n### Day 1,")

    _, report = read(text)

    numbers = ", ".join(str(number_of(text, line)) for line in ("Uno.", "Dos.", "  Tres."))
    assert report.notes == [not_read(f"lines {numbers}")]


def test_the_templates_own_lines_above_the_first_day_are_not_said():
    template = (Path(__file__).parents[1] / "trips" / "_template.md").read_text(encoding="utf-8")
    start = template.index("## Day by day\n") + len("## Day by day\n")
    intro = template[start : template.index("### Day 1,", start)]

    _, report = read(PLAN.replace("### Day 1,", f"{intro}### Day 1,"))

    assert report.notes == []


@pytest.mark.parametrize("above", ["- 10:00 [bus] Uno", "* Dos", "- Tres", "**2027-05-01**"])
def test_a_line_of_the_plan_above_the_first_day_stops_the_run(above):
    text = PLAN.replace("### Day 1,", f"{above}\n\n### Day 1,")

    assert refused(text) == [number_of(text, above)]


@pytest.mark.parametrize("above", ["09:00 [flight] Uno", "  09:00-10:00 [ferry] Uno"])
def test_an_item_with_no_mark_above_the_first_day_stops_the_run(above):
    text = PLAN.replace("### Day 1,", f"{above}\n\n### Day 1,")

    assert refused(text) == [number_of(text, above)]
    with pytest.raises(Unreadable, match="above the first day of '## Day by day' is not read"):
        build(text)


@pytest.mark.parametrize("blank", ["", "\n"])
def test_a_heading_right_below_an_empty_plan_is_said(blank):
    text = f"# Oporto\n\n## Day by day\n{blank}## Mis notas\n\n* 10:00 Museo\n\n## Flights\n"

    _, report = read(text)

    number = number_of(text, "## Mis notas")
    [entry] = [note for note in report.notes if note.startswith(f"line {number}: ")]
    assert "ends at this heading" in entry


@pytest.mark.parametrize("below", ["## Flights", "\n## Research notes", "Todavía nada."])
def test_an_empty_plan_with_no_heading_of_the_owners_below_it_is_not_reported(below):
    text = f"# Oporto\n\n## Day by day\n{below}\n\n## Open questions\n"

    _, report = read(text)

    assert not [note for note in report.notes if "ends at this heading" in note]


def test_the_untouched_template_gives_one_line_for_its_day():
    template = Path(__file__).parents[1] / "trips" / "_template.md"
    page, report = build(template.read_text(encoding="utf-8"))

    assert len([note for note in report.notes if "<...>" in note]) == 1
    assert not [note for note in report.notes if "Day" in note or "first day" in note]


TEMPLATE_HEADING = "### Day 1, <yyyy-mm-dd>"


def test_the_templates_day_is_the_one_the_reader_knows():
    template = (Path(__file__).parents[1] / "trips" / "_template.md").read_text(encoding="utf-8")
    day = template[template.index(TEMPLATE_HEADING) : template.index("## Research notes")]

    assert {line for line in day.splitlines() if line} == TEMPLATE_DAY


@pytest.mark.parametrize(
    "day",
    [
        "### Day 1, <2027-05-01>\n\n- <09:00> [flight] TP123\n  - price: <90 EUR>",
        "### Day 1, <fecha>\n\n- <hora> [flight] TP123",
        "### Day 1, <yyyy-mm-dd>\n\n- <09:00> [flight] TP123",
        "### Day 1, <yyyy-mm-dd>\n\n- <HH:MM or HH:MM-HH:MM> [flight] TP123",
        "### Day 1, <yyyy-mm-dd>\n\n- <HH:MM or HH:MM-HH:MM> [<kind>] TP123",
    ],
)
def test_a_day_filled_in_and_left_in_brackets_is_not_the_templates(day):
    text = PLAN[: PLAN.index("### Day 1")] + f"{day}\n\n## Flights\n"

    assert number_of(text, day.splitlines()[0]) in refused(text)


def test_a_day_of_the_template_half_filled_in_stops_the_run():
    template = (Path(__file__).parents[1] / "trips" / "_template.md").read_text(encoding="utf-8")
    item = "- <HH:MM or HH:MM-HH:MM> [<kind>] <what and where>"
    assert TEMPLATE_HEADING in template and item in template

    filled = template.replace(item, "- 10:00 [bus] Traslado")
    assert number_of(filled, TEMPLATE_HEADING) in refused(filled)
    loose = template.replace(TEMPLATE_HEADING, "### Day 1, <fecha>").replace(
        item, "- 10:00 [flight] TP123 <confirmar>"
    )
    assert refused(loose)
    dated = template.replace(TEMPLATE_HEADING, "### Day 1, 2027-05-01")
    assert refused(dated)[0] == number_of(dated, item)
    below = template.replace(
        TEMPLATE_HEADING, f"### Day 1, 2027-05-01\n\n- [bus] Uno\n\n{TEMPLATE_HEADING}"
    )
    assert number_of(below, TEMPLATE_HEADING) in refused(below)


@pytest.mark.parametrize(
    "line",
    [
        "- 10:00 Privado Sosa",
        "  * nota de Privado Sosa",
        "### Sosa",
        "## Sosa\n- [bus] Sosa",
        "#Sosa\n- 10:00 [bus] Sosa",
        "### Day 2, 2027-05-02, Sosa",
        "  - price: Sosa",
        "### Day 1, Sosa",
        "    - note: Sosa",
    ],
)
def test_a_refusal_never_quotes_a_line(line):
    text = PLAN.replace(UNDER_TWO, f"{UNDER_TWO}\n{line} <a confirmar>\n{line}")

    with pytest.raises(Unreadable) as error:
        build(text)
    assert error.value.problems and "Sosa" not in str(error.value)
