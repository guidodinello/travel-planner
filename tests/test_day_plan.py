"""The rule of "Day by day": a line is read as the template writes it, or it is unread.

An unread line is reported, stops the Wanderlog sync and never moves what is under it to another
item. These tests change every line of a well-written plan in every way listed here, and check the
opposite too: no valid line is taken for a mistake. Every trip is invented.
"""

import re
from pathlib import Path

import pytest
from trip_page import Item, Report, Trip, build, parse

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


def details(item: Item) -> set[str]:
    """What hangs from an item: its price, link, notes, place and check-out."""
    lines = (item.price, item.link, item.place, item.checkout, *item.notes)
    return {line.text.strip() for line in lines if line}


def owners(trip: Trip) -> dict[str, tuple[str, str]]:
    """The day and the title of the item each detail is under."""
    return {
        detail: (str(day.when), item.title)
        for day in trip.days
        for item in day.items
        for detail in details(item)
    }


def meaning(trip: Trip) -> list:
    """The days with no line numbers."""
    return [
        (str(day.when), day.number, item.start, item.end, item.kind, item.title, details(item))
        for day in trip.days
        for item in day.items
    ]


CLEAN = read(PLAN)[0]
OWNERS = owners(CLEAN)
DAY_OF = {item.title: str(day.when) for day in CLEAN.days for item in day.items}


def is_another_value(old: str, new: str) -> bool:
    """Whether the change is one nobody can tell from what the owner could have meant."""
    if old.startswith("### ") and re.match(r"\s{2,}- ", new):
        return True  # a note under an item can name a day
    # A digit more or less in a day's number, a date or a time that still exist.
    return re.sub(r"\d", "", old) == re.sub(r"\d", "", new)


@pytest.mark.parametrize("number", [n for n in range(FIRST, LAST) if re.search(r"\w", LINES[n])])
def test_a_changed_line_is_read_the_same_or_is_unread_and_nothing_moves(number):
    for line in sorted(changes(LINES[number])):
        text = "\n".join([*LINES[:number], line, *LINES[number + 1 :]]) + "\n"
        trip, report = read(text)
        where = f"line {number + 1} written {line!r}"

        if is_another_value(LINES[number], line):
            continue
        if meaning(trip) != meaning(CLEAN):
            assert number + 1 in trip.unread, where
            assert [n for n in report.notes if n.startswith(f"line {number + 1}: ")], where
        for detail, (day, title) in owners(trip).items():
            if detail in OWNERS:  # a day whose date can't be read is shown with none
                assert title == OWNERS[detail][1], f"{where}: {detail} moved to {title}"
                assert day in (OWNERS[detail][0], "None"), f"{where}: {detail} moved to {day}"
        for day in trip.days:
            for item in day.items:
                if item.title in DAY_OF and day.when:
                    assert str(day.when) == DAY_OF[item.title], f"{where}: {item.title} moved"


@pytest.mark.parametrize("path", FIXTURES, ids=lambda path: path.stem)
def test_no_line_of_a_well_written_trip_is_unread(path):
    assert read(path.read_text(encoding="utf-8"))[0].unread == ()


NOTES = [
    "Día 2: entrada a la torre",
    "Día 2 (opcional)",
    "Día 2 del pase",
    "Day 2, 2027-05-02",
    "2027-05-04",
    "21:00 cierra la boletería",
    "09:00-10:30 desayuno",
    "Lodging",
    "**Lodging**",
    "Budget: ver la tabla".replace(":", ","),
    "Checkout a las 11",
    "[opcional] subir a la torre",
    "ver [el mapa](https://example.com/mapa)",
    "#3 del ranking",
    "* con asterisco",
    "1. primero la torre",
    "precio | horario",
]


@pytest.mark.parametrize("note", NOTES)
@pytest.mark.parametrize("key", ["", "note: "])
def test_a_note_is_a_note_whatever_it_says(note, key):
    price = "  - price: 102 EUR (Kiwi, searched 2026-12-02)"
    trip, report = read(PLAN.replace(price, f"  - {key}{note}\n{price}"))

    assert trip.unread == () and report.notes == []
    assert note in owners(trip)
    assert {k: v for k, v in owners(trip).items() if k != note} == OWNERS


@pytest.mark.parametrize(
    "wrapped", ["    10:00 y sigue", "  y sigue el 2027-05-02", "\tDía 2, y más"]
)
def test_a_wrapped_line_is_unread_and_its_item_keeps_its_price(wrapped):
    price = "  - price: 103 EUR (Kiwi, searched 2026-12-03)"
    trip, _ = read(PLAN.replace(price, f"{wrapped}\n{price}"))

    assert len(trip.unread) == 1
    assert owners(trip) == OWNERS


@pytest.mark.parametrize("bullet", ["  * ", "  + ", "  1. ", "\t- ", "  -", "  "])
def test_the_price_of_an_item_that_is_not_read_never_goes_to_the_one_above(bullet):
    lost = f"{bullet}10:00 [ferry] Cruce\n    - price: 9 EUR (Kiwi, searched 2026-12-09)\n"
    trip, _ = read(PLAN.replace("- 18:00 [car]", f"{lost}- 18:00 [car]"))

    assert len(trip.unread) == 1
    assert owners(trip) == OWNERS


def test_every_line_that_is_not_read_is_named():
    trip, report = read(
        PLAN.replace("- 18:00 [car]", "*10:00 Uno\n+11:00 Dos\nTres\n- 18:00 [car]")
    )

    assert len(trip.unread) == 3
    assert [int(re.findall(r"\d+", note)[0]) for note in report.notes] == list(trip.unread)


@pytest.mark.parametrize(
    "heading",
    ["## 2027-05-02", "## Day2, 2027-05-02", "## **Day 2, 2027-05-02**", "## Segundo tramo"],
)
def test_a_section_that_cuts_the_day_plan_in_two_is_unread(heading):
    text = PLAN.replace("### Day 2, 2027-05-02", heading)
    trip, report = read(text)

    number = text.splitlines().index(heading) + 1
    assert trip.unread == (number,)
    assert len([n for n in report.notes if n.startswith(f"line {number}: ")]) == 1


def test_an_added_section_with_only_text_below_the_day_plan_is_the_owners():
    trip, report = read(PLAN.replace("## Flights", "## Seguro\n\nPóliza anual.\n\n## Flights"))

    assert trip.unread == () and report.notes == []


LEFTOVERS = [
    ("- 18:00 [car] Vuelta", "- 18:00 [car] Vuelta <a confirmar>"),
    ("- 18:00 [car] Vuelta", "- 18:00 [car] Vuelta <https://example.com/a>"),
    ("  - link: https://example.com/cuatro", "  - link: <https://example.com/cuatro>"),
    ("  - note: Aviso tres.", "  - note: ver <a confirmar>"),
]


@pytest.mark.parametrize("old, new", LEFTOVERS)
def test_a_line_with_a_leftover_placeholder_is_unread(old, new):
    text = PLAN.replace(old, new)
    trip, report = read(text)

    number = text.splitlines().index(new) + 1
    assert trip.unread == (number,)
    [note] = report.notes
    assert note.startswith(f"line {number}: ") and "<...>" in note
    assert {k: v for k, v in owners(trip).items() if k in OWNERS}.items() <= OWNERS.items()


def test_the_untouched_template_gives_one_line_for_its_day():
    template = Path(__file__).parents[1] / "trips" / "_template.md"
    _, report = build(template.read_text(encoding="utf-8"))

    assert len([note for note in report.notes if "<...>" in note]) == 1


def test_an_item_with_almost_a_known_kind_is_shown_and_stops_the_sync():
    trip, report = read(PLAN.replace("[lodging]", "[lodgin]"))

    assert len(trip.unread) == 1
    assert "unknown kind" in report.notes[0]
    assert "Casa azul" in [item.title for day in trip.days for item in day.items]


def test_the_explanation_above_the_first_day_is_not_part_of_the_plan():
    text = "Una línea por ítem.\n`place:` es opcional.\n  Y sigue acá.\n\n### Day 1, 2027-05-01"
    trip, report = read(PLAN.replace("### Day 1, 2027-05-01", text))

    assert trip.unread == () and report.notes == []
