"""What the strike calendar reader returns. Every file is stubbed: no test reaches a network.

The rows are invented: companies, unions and dates do not come from the calendars.
"""

import csv
import http.server
import io
import json
import threading
from datetime import UTC, datetime

import italy_strikes
import pytest
from italy_places import places
from italy_strikes import (
    ATTRIBUTION,
    CACHE_S,
    RAW,
    RUNS,
    Reader,
    SourceError,
    ask_of,
    find_strikes,
)

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
MIT_COLUMNS = [
    "stato", "inizio", "fine", "sindacati", "settore", "categoria", "modalita", "rilevanza",
    "note", "data_proclamazione", "regione", "provincia", "data_ricezione", "inizio_iso",
    "fine_iso",
]  # fmt: skip
CGSSE_COLUMNS = [
    "data", "settore", "azienda", "sindacato", "ambito_geografico", "modalita", "dettagli_link",
    "revocato", "data_iso", "data_sort", "data_al_iso", "data_dal_iso",
]  # fmt: skip


def mit(**changes: str) -> dict[str, str]:
    row = dict.fromkeys(MIT_COLUMNS, "")
    row |= {
        "stato": "In Programma",
        "settore": "Ferroviario",
        "categoria": "PERSONALE SOC. FERROVIE INVENTATE",
        "modalita": "8 ORE: DALLE 9.00 ALLE 17.00",
        "rilevanza": "Regionale",
        "note": "null",
        "regione": "Toscana",
        "provincia": "Tutte",
        "inizio_iso": "2027-03-10",
        "fine_iso": "2027-03-10",
    }
    return row | changes


def cgsse(**changes: str) -> dict[str, str]:
    row = dict.fromkeys(CGSSE_COLUMNS, "")
    row |= {
        "settore": "Trasporto pubblico locale",
        "azienda": "AUTOBUS INVENTATI",
        "ambito_geografico": "FIRENZE",
        "modalita": "intera giornata",
        "dettagli_link": "https://www.cgsse.it/calendario-scioperi/dettaglio-sciopero/1",
        "revocato": "false",
        "data_iso": "2027-03-11",
        "data_dal_iso": "2027-03-11",
        "data_al_iso": "2027-03-11",
    }
    return row | changes


def csv_body(columns: list[str], rows: list[dict[str, str]]) -> bytes:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def runs(*conclusions: str, updated: str = "2026-12-16T04:00:00Z") -> bytes:
    return json.dumps(
        {
            "workflow_runs": [
                {"status": "completed", "conclusion": c, "updated_at": updated} for c in conclusions
            ]
        }
    ).encode()


class Files:
    """The network: each URL answers from a dict, and every URL asked is kept."""

    def __init__(self, answers: dict[str, bytes | Exception]) -> None:
        self.answers = answers
        self.asked: list[str] = []
        self.now = 0.0

    def get(self, url: str, timeout: float) -> bytes:
        self.asked.append(url)
        answer = self.answers[url]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def reader(self) -> Reader:
        return Reader(get=self.get, clock=lambda: self.now)


def files(
    mit_rows: list[dict[str, str]],
    cgsse_rows: list[dict[str, str]],
    mit_runs: bytes | None = None,
    cgsse_runs: bytes | None = None,
) -> Files:
    return Files(
        {
            f"{RAW}/mit/mit_data.csv": csv_body(MIT_COLUMNS, mit_rows),
            f"{RAW}/cgsse/cgsse_data.csv": csv_body(CGSSE_COLUMNS, cgsse_rows),
            f"{RUNS}/mit_scioperi.yml/runs?per_page=20": mit_runs or runs("success"),
            f"{RUNS}/cgsse.yml/runs?per_page=20": cgsse_runs or runs("success"),
        }
    )


def ask(region: str | None = None, sectors: list[str] | None = None) -> dict:
    return {"start": "2027-03-01", "end": "2027-03-31", "region": region, "sectors": sectors}


def found(source: Files, **asked: object) -> dict:
    return find_strikes(source.reader(), ask_of(**(ask() | asked)), NOW)


def test_reads_only_the_two_files_and_the_two_run_lists() -> None:
    source = files([mit()], [cgsse()])
    found(source)
    assert sorted(source.asked) == sorted(source.answers)


def test_lists_strikes_of_both_calendars_in_date_order_with_attribution() -> None:
    answer = found(files([mit()], [cgsse()]))
    assert [(s["calendar"], s["start"]) for s in answer["strikes"]] == [
        ("MIT", "2027-03-10"),
        ("CGSSE", "2027-03-11"),
    ]
    assert answer["attribution"] == ATTRIBUTION
    assert "CC-BY-4.0" in ATTRIBUTION
    assert "https://creativecommons.org/licenses/by/4.0/" in ATTRIBUTION


def test_keeps_strikes_that_overlap_the_range_and_drops_the_rest() -> None:
    rows = [
        mit(inizio_iso="2027-02-25", fine_iso="2027-03-02", categoria="ACROSS START"),
        mit(inizio_iso="2027-02-01", fine_iso="2027-02-02", categoria="BEFORE"),
        mit(inizio_iso="2027-04-01", fine_iso="2027-04-01", categoria="AFTER"),
    ]
    answer = found(files(rows, []))
    assert [s["who"] for s in answer["strikes"]] == ["ACROSS START"]


def test_region_keeps_its_own_and_national_strikes() -> None:
    rows = [
        mit(regione="Toscana", categoria="TUSCAN"),
        mit(regione="Lazio", categoria="ROMAN"),
        mit(regione="Italia", categoria="NATIONAL"),
    ]
    answer = found(files(rows, []), region="Toscana")
    assert sorted(s["who"] for s in answer["strikes"]) == ["NATIONAL", "TUSCAN"]
    assert answer["region"] == "Toscana"


def test_region_matches_cgsse_places_given_as_city_province_region_or_nation() -> None:
    rows = [
        cgsse(ambito_geografico="FIRENZE", azienda="CITY"),
        cgsse(ambito_geografico="MILANO, PISA", azienda="ONE OF TWO"),
        cgsse(ambito_geografico="TOSCANA", azienda="REGION"),
        cgsse(ambito_geografico="NAZIONALE", azienda="NATION"),
        cgsse(ambito_geografico="ROMA", azienda="ELSEWHERE"),
    ]
    answer = found(files([], rows), region="toscana")
    assert sorted(s["who"] for s in answer["strikes"]) == ["CITY", "NATION", "ONE OF TWO", "REGION"]
    assert all(s["place_matched"] for s in answer["strikes"])


def test_an_unknown_place_is_kept_and_flagged_not_dropped() -> None:
    answer = found(files([], [cgsse(ambito_geografico="LUOGO INVENTATO")]), region="Toscana")
    [strike] = answer["strikes"]
    assert strike["place_matched"] is False


def test_an_unknown_mit_region_is_kept_and_flagged_not_dropped() -> None:
    rows = [mit(regione="Regione Inventata", categoria="UNKNOWN"), mit(categoria="TUSCAN")]
    answer = found(files(rows, []), region="Toscana")
    flags = {s["who"]: s["place_matched"] for s in answer["strikes"]}
    assert flags == {"UNKNOWN": False, "TUSCAN": True}
    assert any("region (MIT)" in note for note in answer["coverage"])


def test_sectors_filter_and_general_strikes_always_pass() -> None:
    rows = [
        cgsse(settore="Trasporto aereo", azienda="AIR"),
        cgsse(settore="Trasporto ferroviario", azienda="RAIL"),
        cgsse(settore="Scuola", azienda="SCHOOL"),
        cgsse(settore="Generale nazionale", azienda="GENERAL"),
        cgsse(settore="Trasporto merci su rotaia, Trasporto ferroviario", azienda="MIXED"),
    ]
    answer = found(files([], rows), sectors=["rail"])
    by_who = {s["who"]: s["sectors"] for s in answer["strikes"]}
    assert by_who == {"RAIL": ["rail"], "GENERAL": ["general strike"], "MIXED": ["rail"]}


def test_revoked_strikes_are_listed_and_marked() -> None:
    rows = [mit(stato="Revocato (include le azioni di revoca, sospensione e differimento)")]
    answer = found(files(rows, [cgsse(revocato="true")]))
    assert [s["revoked"] for s in answer["strikes"]] == [True, True]
    assert answer["revoked"] == 2


def test_unreadable_rows_are_counted_and_said_in_coverage() -> None:
    answer = found(files([mit(), mit(inizio_iso="", fine_iso="")], [cgsse()]))
    assert answer["calendars"]["MIT"]["rows_unreadable"] == 1
    assert any("MIT: 1 of 2 rows have no readable start date" in n for n in answer["coverage"])


def test_most_rows_unreadable_is_an_error_not_an_empty_answer() -> None:
    rows = [mit(inizio_iso="10/03/2027", fine_iso="10/03/2027")] * 3 + [mit()]
    with pytest.raises(SourceError, match="3 of 4 rows have no readable start date"):
        found(files(rows, [cgsse()]))


def test_an_unreadable_revoked_flag_keeps_the_strike_and_flags_it() -> None:
    [strike] = found(files([], [cgsse(revocato="")]))["strikes"]
    assert strike["revoked"] is None
    assert any("revoked or not is unreadable" in flag for flag in strike["flags"])


def test_a_blank_place_is_kept_and_flagged_when_a_region_is_asked() -> None:
    answer = found(files([], [cgsse(ambito_geografico=" , ")]), region="Toscana")
    [strike] = answer["strikes"]
    assert strike["place_matched"] is False
    assert strike["flags"] == ["the calendar gives no place"]


def test_an_unreadable_end_date_keeps_a_strike_that_started_before_the_range() -> None:
    rows = [mit(inizio_iso="2027-02-25", fine_iso="2027-03-0x")]
    [strike] = found(files(rows, []))["strikes"]
    assert strike["end"] is None
    assert any("end date unreadable" in flag for flag in strike["flags"])


def test_an_end_before_the_start_is_kept_as_the_span_between_them_and_flagged() -> None:
    rows = [mit(inizio_iso="2027-03-12", fine_iso="2027-03-10")]
    [strike] = found(files(rows, []))["strikes"]
    assert (strike["start"], strike["end"]) == ("2027-03-10", "2027-03-12")
    assert any("before the start" in flag for flag in strike["flags"])


def test_strikes_outside_the_four_sectors_are_counted_and_named() -> None:
    rows = [cgsse(settore="Taxi"), cgsse(settore="Taxi"), cgsse(settore="Scuola"), cgsse()]
    answer = found(files([], rows))
    assert answer["count"] == 1
    assert answer["calendars"]["CGSSE"]["outside_sectors"] == {
        "count": 3,
        "names": ["Taxi", "Scuola"],
    }
    assert any("3 strikes on these dates" in n and "Taxi" in n for n in answer["coverage"])


def test_a_mit_row_marked_national_with_a_regional_region_comes_with_any_region() -> None:
    rows = [mit(rilevanza="Nazionale", regione="Toscana", settore="Plurisettoriale")]
    [strike] = found(files(rows, []), region="Lazio")["strikes"]
    assert any("marked national" in flag for flag in strike["flags"])


def test_a_range_before_the_calendar_data_is_said_not_covered() -> None:
    answer = found(files([mit()], [cgsse()]), start="2027-03-10")
    assert not any("MIT: onData's copy starts" in n for n in answer["coverage"])
    answer = found(files([mit()], [cgsse()]), start="2026-01-01")
    assert any("MIT: onData's copy starts at 2027-03-10" in n for n in answer["coverage"])


def test_an_unreadable_run_time_is_a_source_error() -> None:
    source = files([], [], mit_runs=runs("success", updated="yesterday"))
    with pytest.raises(SourceError, match="run time 'yesterday' is unreadable"):
        found(source)


def test_a_run_time_that_is_not_text_is_a_source_error() -> None:
    source = files([], [], mit_runs=runs("success", updated=1765000000))
    with pytest.raises(SourceError, match="run time 1765000000 is unreadable"):
        found(source)


@pytest.mark.parametrize("stamp", ["2026-12-16T04:00:00", "2027-03-10Z08:05:00"])
def test_a_run_time_without_a_time_zone_is_a_source_error(stamp: str) -> None:
    source = files([], [], mit_runs=runs("success", updated=stamp))
    with pytest.raises(SourceError, match=f"run time '{stamp}' is unreadable"):
        found(source)


def test_a_failed_download_is_an_error_never_an_empty_list() -> None:
    source = files([mit()], [cgsse()])
    source.answers[f"{RAW}/cgsse/cgsse_data.csv"] = SourceError("HTTP 503")
    with pytest.raises(SourceError, match="503"):
        found(source)


def test_a_changed_file_format_is_an_error() -> None:
    source = files([mit()], [cgsse()])
    source.answers[f"{RAW}/mit/mit_data.csv"] = b"other,columns\n1,2\n"
    with pytest.raises(SourceError, match="format may have changed"):
        found(source)


def test_says_how_far_each_copy_reaches_and_that_far_dates_are_not_covered() -> None:
    answer = found(files([], []))
    assert answer["count"] == 0
    assert answer["calendars"]["MIT"]["covers_until"] == "2026-12-31"
    assert answer["calendars"]["CGSSE"]["covers_until"] == "2027-01-15"
    coverage = " ".join(answer["coverage"])
    assert "MIT: onData's copy reaches 2026-12-31 only" in coverage
    assert "CGSSE: onData's copy reaches 2027-01-15 only" in coverage
    assert "none announced yet" in coverage


def test_a_failed_latest_copy_falls_back_to_the_last_success_and_says_so() -> None:
    source = files([], [], mit_runs=runs("failure", "success"))
    answer = found(source)
    assert answer["calendars"]["MIT"]["latest_copy_failed"] is True
    assert any("MIT: onData's latest copy failed" in note for note in answer["coverage"])


def test_an_old_copy_is_flagged_as_possibly_stale() -> None:
    source = files([], [], cgsse_runs=runs("success", updated="2026-12-01T04:00:00Z"))
    assert found(source)["calendars"]["CGSSE"]["possibly_stale"] is True


def test_files_are_read_once_an_hour() -> None:
    source = files([mit()], [cgsse()])
    reader = source.reader()
    find_strikes(reader, ask_of(**ask()), NOW)
    find_strikes(reader, ask_of(**ask()), NOW)
    assert len(source.asked) == 4
    source.now += CACHE_S + 1
    find_strikes(reader, ask_of(**ask()), NOW)
    assert len(source.asked) == 8


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"start": "10/03/2027"}, "YYYY-MM-DD"),
        ({"end": "2027-02-01"}, "before start"),
        ({"region": "Tuscany"}, "unknown region"),
        ({"sectors": ["taxi"]}, "sectors are among"),
    ],
)
def test_bad_questions_are_refused(changes: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        ask_of(**(ask() | changes))


@pytest.mark.parametrize(
    ("place", "regions"),
    [
        ("Emilia-Romagna", ["EMILIA ROMAGNA"]),
        ("EMILIA ROMAGNA", ["EMILIA ROMAGNA"]),
        ("Trentino-Alto Adige", ["TRENTINO ALTO ADIGE"]),
        ("BOLZANO", ["TRENTINO ALTO ADIGE"]),
        ("Forlì-Cesena", ["EMILIA ROMAGNA"]),
        ("COLLEGNO", ["PIEMONTE"]),
        ("Nowhere At All", []),
    ],
)
def test_place_table_finds_the_region(place: str, regions: list[str]) -> None:
    assert places().regions_of(place) == regions


def test_place_table_has_every_region() -> None:
    assert len(places().regions) == 20


def test_a_redirect_is_refused_not_followed() -> None:
    elsewhere_hit: list[str] = []

    class Elsewhere(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            elsewhere_hit.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    target = http.server.HTTPServer(("127.0.0.1", 0), Elsewhere)

    class Redirecting(Elsewhere):
        def do_GET(self) -> None:
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target.server_port}/x")
            self.end_headers()

    origin = http.server.HTTPServer(("127.0.0.1", 0), Redirecting)
    for server in (target, origin):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(SourceError, match="redirects are not followed"):
            italy_strikes.http_get(f"http://127.0.0.1:{origin.server_port}/", 5.0)
    finally:
        for server in (target, origin):
            server.shutdown()
    assert elsewhere_hit == []


def test_the_tool_names_the_strike_calendars_when_a_source_fails(monkeypatch) -> None:
    source = files([mit()], [cgsse()])
    source.answers[f"{RAW}/mit/mit_data.csv"] = SourceError("HTTP 503 from the file")
    monkeypatch.setattr(italy_strikes, "READER", source.reader())
    with pytest.raises(RuntimeError, match=r"^Strike calendars: HTTP 503 from the file$"):
        italy_strikes.strikes("2027-03-01", "2027-03-31")


def test_a_strike_on_the_first_or_the_last_day_is_listed_and_one_just_outside_is_not() -> None:
    rows = [
        mit(inizio_iso="2027-02-27", fine_iso="2027-03-01", categoria="ENDS ON THE FIRST DAY"),
        mit(inizio_iso="2027-02-27", fine_iso="2027-02-28", categoria="ENDS THE DAY BEFORE"),
        mit(inizio_iso="2027-03-31", fine_iso="2027-04-02", categoria="STARTS ON THE LAST DAY"),
        mit(inizio_iso="2027-04-01", fine_iso="2027-04-02", categoria="STARTS THE DAY AFTER"),
    ]
    answer = found(files(rows, []))
    assert [s["who"] for s in answer["strikes"]] == [
        "ENDS ON THE FIRST DAY",
        "STARTS ON THE LAST DAY",
    ]


def test_the_hours_are_the_calendars_own_words() -> None:
    answer = found(
        files(
            [mit(modalita="4 ORE: DALLE 10.01 ALLE 14.00")],
            [cgsse(modalita="24 ore con fasce di garanzia")],
        )
    )
    assert [(s["calendar"], s["hours"]) for s in answer["strikes"]] == [
        ("MIT", "4 ORE: DALLE 10.01 ALLE 14.00"),
        ("CGSSE", "24 ore con fasce di garanzia"),
    ]


def test_with_no_successful_copy_the_answer_says_the_data_may_be_old() -> None:
    answer = found(files([mit()], [], mit_runs=runs("failure")))
    calendar = answer["calendars"]["MIT"]
    assert calendar["possibly_stale"] is True
    assert (calendar["copied_at"], calendar["covers_until"]) == (None, None)
    assert (
        "MIT: no successful copy found in onData's recent runs; its data may be old."
        in answer["coverage"]
    )


def test_an_unknown_mit_region_is_named_in_the_flags() -> None:
    [strike] = found(files([mit(regione="Regione Inventata")], []), region="Toscana")["strikes"]
    assert strike["flags"] == ["region 'Regione Inventata' not in the place table"]


def test_the_tool_answers_for_the_dates_region_and_sectors_asked(monkeypatch) -> None:
    rows = [
        mit(categoria="ASKED"),
        mit(categoria="ANOTHER WEEK", inizio_iso="2027-03-20", fine_iso="2027-03-20"),
        mit(categoria="ANOTHER REGION", regione="Lazio"),
        mit(categoria="ANOTHER SECTOR", settore="Aereo"),
    ]
    monkeypatch.setattr(italy_strikes, "READER", files(rows, []).reader())

    answer = italy_strikes.strikes("2027-03-09", "2027-03-12", "Toscana", ["rail"])

    assert (answer["from"], answer["to"]) == ("2027-03-09", "2027-03-12")
    assert (answer["region"], answer["sectors"]) == ("Toscana", ["rail"])
    assert [s["who"] for s in answer["strikes"]] == ["ASKED"]


# The three values the MIT file holds, as measured on 2026-12-30.
REVOKED_AS_MIT_WRITES_IT = "Revocato (include le azioni di revoca, sospensione e differimento)"


@pytest.mark.parametrize(
    ("status", "revoked"),
    [("Effettuato", False), ("In Programma", False), (REVOKED_AS_MIT_WRITES_IT, True)],
)
def test_each_known_mit_status_says_whether_it_was_revoked(status: str, revoked: bool) -> None:
    [strike] = found(files([mit(stato=status)], []))["strikes"]
    assert strike["revoked"] is revoked
    assert strike["flags"] == []


@pytest.mark.parametrize("status", ["", "Sospeso", "Annullato", "Revocato in parte"])
def test_an_unknown_mit_status_is_unknown_and_flagged_never_not_revoked(status: str) -> None:
    answer = found(files([mit(stato=status)], []))
    [strike] = answer["strikes"]
    assert strike["revoked"] is None
    assert strike["flags"] == [f"revoked or not is unreadable ({status!r})"]
    assert answer["revoked"] == 0


def test_with_no_successful_copy_no_sentence_speaks_of_one() -> None:
    answer = found(files([mit()], [], mit_runs=runs("failure")))
    said = " ".join(note for note in answer["coverage"] if note.startswith("MIT: "))
    assert "no successful copy found" in said
    assert "None" not in said
    assert "from its copy of" not in said
    assert "older than" not in said
