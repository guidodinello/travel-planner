"""One made-up example for each entry of the privacy word lists in scripts/trip_page.py, and
for each way an entry's pattern lets it be written: an accent, a plural, a hyphen, a dot.

Each sentence is refused because of its entry and nothing else, so removing the entry fails its
row. With a neutral word in the entry's place the same sentence is kept."""

import pytest
from trip_page import link_reason, text_reason

NEUTRAL = "mapa"

DOCUMENT = "looks like a document or ID number"
BIRTH = "looks like a date of birth"
PAYMENT = "looks like payment details"
BOOKING = "mentions a booking reference"
ADDRESS = "looks like a street address"
LINK_PARAMETER = "the link carries a booking or personal parameter"
# As long as a street name may be, 40 characters: after a shorter one the dot of an
# abbreviation is taken as part of the name, and nothing shows the pattern allows it.
LONG_NAME = "Coronel Inventado de los Ejemplos Largos"


def example(entry, template, reason, row=None):
    return pytest.param(entry, template, reason, id=row or entry)


# A document, payment or birth word only counts next to a number. A1234 and 3 are too short for
# the long-number and booking-code rules.
TEXT_EXAMPLES = [
    *[
        example(word, "Traer {} A1234 el lunes", DOCUMENT)
        for word in (
            "pasaportes",
            "pasaporte",
            "passports",
            "passport",
            "dni",
            "cédula",
            "cedula",
            "documento",
            "document",
            "licencia",
            "carnet",
            "carnét",
            "carne",
            "carné",
            "ID",
            "C.I.",
        )
    ],
    *[
        example(word, "{} el 3 de mayo", BIRTH)
        for word in ("nacimiento", "nació", "nacio", "born", "birth", "dob")
    ],
    *[
        example(word, "Traer {} A1234 el lunes", PAYMENT)
        for word in ("tarjeta", "card", "cvv", "cvc", "cbu", "iban", "cuenta")
    ],
    *[
        example(words, "Anotar el {} hoy", BOOKING)
        for words in (
            "pnr",
            "localizador",
            "record locator",
            "e-ticket",
            "eticket",
            "confirmation",
            "código de reserva",
            "codigo de reserva",
            "código de confirmación",
            "código de confirmacion",
            "número de reserva",
            "numero de reserva",
            "número de confirmación",
            "número de confirmacion",
            "reserva nº",
            "reserva n°",
            "reserva no",
            "reserva n.",
            "booking ref",
            # "booking ref" matches this one too, as the pattern has no closing \b: it is the
            # one entry no sentence can catch alone. Kept for the day the pattern gets one.
            "booking reference",
            "booking code",
            "booking number",
        )
    ],
    *[
        example(word, "Ver la {} del hotel", ADDRESS)
        for word in ("domicilio", "dirección", "direccion")
    ],
    example("address", "Check the {} of the hotel", ADDRESS),
    # A street word before the name, then the number.
    *[
        example(word, "Cenar en {} Falsa 123", ADDRESS, row=f"{word} before")
        for word in (
            "calle",
            "av.",
            "avda.",
            "avda",
            "avenida",
            "bulevar",
            "bvar.",
            "bvar",
            "rambla",
            "pasaje",
            "rua",
            "travessa",
            "praça",
            "street",
            "road",
            "avenue",
            "boulevard",
            "blvd",
            "rue",
            "strasse",
            "straße",
            "piazza",
            "viale",
            "c/",
        )
    ],
    # The street word joined to the name, the number right after it.
    *[
        example(word, "Cenar en Haupt{} 12", ADDRESS, row=f"{word} joined")
        for word in ("strasse", "straße", "straat", "str.")
    ],
    # What the number may look like, and what may stand before it.
    *[
        example("straat", f"Cenar en Kalver{{}}{after}", ADDRESS, row=f"straat joined, {after!r}")
        for after in (", 12", " nº 12", " no. 12", " 12a", " 12-14")
    ],
    example("straat", "Cenar en {} 5", ADDRESS, row="straat alone"),
    # "Nr." for "number", as German and Dutch write it.
    *[
        example("straat", f"Cenar en Kalver{{}}{after}", ADDRESS, row=f"straat joined, {after!r}")
        for after in (" Nr. 12", " nr. 12", " nr 12", ", Nr.12")
    ],
    example("str.", "Cenar en Haupt{} Nr. 12", ADDRESS, row="str. joined, Nr."),
    *[
        example(word, f"Cenar en {{}} {LONG_NAME} 123", ADDRESS, row=f"{word} before, long name")
        for word in ("avda.", "bvar.", "blvd.")
    ],
    # What may stand between the name and the number: a comma, and a mark for "number".
    example("calle", "Cenar en {} Falsa, 123", ADDRESS, row="calle, comma"),
    *[
        example("calle", f"Cenar en {{}} Falsa, {mark} 123", ADDRESS, row=f"calle, {mark}")
        for mark in ("nº", "n°", "no", "nº.")
    ],
    # The number first, then the name and the street word.
    *[
        example(word, "Cenar en 123 Fake {}", ADDRESS, row=f"{word} after")
        for word in (
            "street",
            "st",
            "road",
            "rd",
            "avenue",
            "ave",
            "lane",
            "drive",
            # The three with a dot are refused whether the pattern allows the dot or not, as
            # the word ends before it: no sentence can catch losing that.
            "st.",
            "rd.",
            "ave.",
        )
    ],
]

LINK_EXAMPLES = [
    "pnr",
    "booking",
    "confirmation",
    "reserva",
    "locator",
    "lastname",
    "last_name",
    "surname",
    "apellido",
    "email",
    "token",
]


@pytest.mark.parametrize(("entry", "template", "reason"), TEXT_EXAMPLES)
def test_the_word_gets_the_sentence_refused(entry, template, reason):
    assert text_reason(template.format(entry)) == reason


@pytest.mark.parametrize(("entry", "template", "reason"), TEXT_EXAMPLES)
def test_the_sentence_is_kept_without_the_word(entry, template, reason):
    assert text_reason(template.format(NEUTRAL)) is None


@pytest.mark.parametrize(
    "text",
    [
        "Cenar en la Hauptstrasse",
        "Cenar en la Hauptstraße",
        "Cenar en la Kalverstraat",
        # A joined name takes a number only right after it: this one is a price or a time.
        "Kalverstraat por 20 EUR",
        "Bahnhofstrasse a las 10:30",
        # Without its dot "str" is not taken for the abbreviation.
        "Hauptstr 12",
    ],
)
def test_a_joined_street_word_with_no_house_number_is_kept(text):
    assert text_reason(text) is None


@pytest.mark.parametrize("name", LINK_EXAMPLES)
def test_the_parameter_gets_the_link_refused(name):
    assert link_reason(f"https://example.com/x?{name}=1") == LINK_PARAMETER


def test_the_link_is_kept_without_the_parameter():
    assert link_reason(f"https://example.com/x?{NEUTRAL}=1") is None
