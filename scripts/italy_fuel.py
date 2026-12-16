#!/usr/bin/env -S uv run --frozen python
"""Fuel prices in an Italian municipality or province, from the ministry's daily open data.

The Ministero delle Imprese e del Made in Italy (MIMIT) publishes every day the price each
station reported, as in force at 08:00 of the day before, and the list of active stations,
under IODL 2.0:
https://www.mimit.gov.it/it/open-data/elenco-dataset/carburanti-prezzi-praticati-e-anagrafica-degli-impianti

Read-only, no key. One host, www.mimit.gov.it. The two files (about 4 MB each) are downloaded
once a day into `.cache/italy-fuel/` in the repo, which git ignores; older days are deleted.
No answer names a station's operator: they can be a person.

    uv run --frozen python scripts/italy_fuel.py      started by .mcp.json as `italy-fuel`
"""

import csv
import io
import re
import statistics
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from italy_places import key, places

BASE = "https://www.mimit.gov.it/images/exportCSV"
PRICES_FILE = "prezzo_alle_8.csv"
STATIONS_FILE = "anagrafica_impianti_attivi.csv"
DATASET_PAGE = (
    "https://www.mimit.gov.it/it/open-data/elenco-dataset/"
    "carburanti-prezzi-praticati-e-anagrafica-degli-impianti"
)
LIVE_SEARCH = "https://carburanti.mise.gov.it/ospzSearch/home"
CACHE_DIR = Path(__file__).resolve().parent.parent / ".cache" / "italy-fuel"
# Generic and honest: names neither this project nor its owner.
USER_AGENT = "fuel-price-reader/1.0"
REQUEST_TIMEOUT_S = 90.0
# Separator of both files since 2026-02-10 (the dataset page's notice).
SEPARATOR = "|"
EXTRACTION_PREFIX = "Estrazione del "

PRICE_COLUMNS = ("idImpianto", "descCarburante", "prezzo", "isSelf", "dtComu")
STATION_COLUMNS = (
    "idImpianto", "Gestore", "Bandiera", "Tipo Impianto", "Nome Impianto", "Indirizzo",
    "Comune", "Provincia", "Latitudine", "Longitudine",
)  # fmt: skip
REPORTED_AT = "%d/%m/%Y %H:%M:%S"
SELF_FLAGS = {"1": True, "0": False}
PROVINCE_CODE = re.compile(r"[A-Z]{2}")
# More than this share of a file's rows unreadable: the file, not the rows, is wrong.
MOST = 0.5
# The ministry publishes every day; an extraction older than this may mean it stopped.
OLD_EXTRACTION = timedelta(days=3)
MOTORWAY = "Autostradale"

# The base fuels, and the unit each is sold by. Branded variants (Blue Diesel, HVO, ...) are
# other products, counted apart, so they do not move "typical".
FUELS = {"Benzina": "EUR per litre", "Gasolio": "EUR per litre", "GPL": "EUR per litre",
         "Metano": "EUR per kg"}  # fmt: skip
# A price the station has not confirmed for longer than this is left out as stale.
STALE_AFTER = timedelta(days=14)
# A price outside these multiples of the national median, for the same fuel and service,
# is left out as absurd (0.10 EUR or 4.999 EUR for methane were in the file of 2026-12-15).
ABSURD_BELOW = 0.5
ABSURD_ABOVE = 2.0

# The licence link as the dataset page gives it.
IODL = "http://www.dati.gov.it/iodl/2.0/"
ATTRIBUTION = (
    "Fuel prices: Ministero delle Imprese e del Made in Italy, 'Carburanti - Prezzi praticati "
    f"e anagrafica degli impianti', {DATASET_PAGE}, licensed IODL 2.0 ({IODL}). "
    "Summarised here: medians and minimum per fuel, stale and absurd prices left out."
)


class SourceError(Exception):
    """The source failed: never to be read as "no prices"."""


# --- the files ---------------------------------------------------------------------------------


def http_get(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        raise SourceError(f"HTTP {error.code} from {url}") from error
    except (urllib.error.URLError, TimeoutError) as error:
        reason = getattr(error, "reason", error)
        raise SourceError(f"no answer from {url} ({reason})") from error


@dataclass(slots=True)
class DayCache:
    """The two files of one day on disk. The network and the date are injected."""

    get: Callable[[str, float], bytes] = http_get
    today: Callable[[], date] = date.today
    root: Path = CACHE_DIR

    def read(self, name: str) -> bytes:
        day = self.root / self.today().isoformat()
        path = day / name
        if path.exists():
            return path.read_bytes()
        body = self.get(f"{BASE}/{name}", REQUEST_TIMEOUT_S)
        day.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        partial.write_bytes(body)
        partial.replace(path)
        for old in self.root.iterdir():
            if old.is_dir() and old != day:
                for file in old.iterdir():
                    file.unlink()
                old.rmdir()
        return body


def table(
    name: str, body: bytes, columns: tuple[str, ...]
) -> tuple[str, list[list[str]], list[list[str]]]:
    """The extraction date, the rows with the expected number of fields, and the rows with
    another number (a separator inside a field)."""
    text = body.decode("utf-8", errors="replace")
    lines = text.splitlines()
    if not lines or not lines[0].startswith(EXTRACTION_PREFIX):
        raise SourceError(f"{name}: no 'Estrazione del' line; its format may have changed")
    extracted = lines[0].removeprefix(EXTRACTION_PREFIX).strip()
    reader = csv.reader(io.StringIO("\n".join(lines[1:])), delimiter=SEPARATOR,
                        quoting=csv.QUOTE_NONE)  # fmt: skip
    header = next(reader, [])
    if tuple(header) != columns:
        raise SourceError(f"{name}: its columns are {header}; its format may have changed")
    rows: list[list[str]] = []
    ragged: list[list[str]] = []
    for row in reader:
        if len(row) == len(columns):
            rows.append(row)
        elif row:
            ragged.append(row)
    if (rows or ragged) and len(ragged) > (len(rows) + len(ragged)) * MOST:
        raise SourceError(
            f"{name}: {len(ragged)} of {len(rows) + len(ragged)} rows cannot be split into its "
            "columns; its format may have changed"
        )
    return extracted, rows, ragged


# --- prices ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Price:
    station: str
    fuel: str
    price: float
    self_service: bool
    reported: datetime


@dataclass(frozen=True, slots=True)
class Station:
    brand: str
    kind: str
    address: str
    municipality: str
    province: str


def read_prices(rows: list[list[str]]) -> tuple[list[Price], list[str]]:
    """The readable prices, and the station ids of the rows that could not be read."""
    prices: list[Price] = []
    unreadable: list[str] = []
    for station, fuel, price, is_self, reported in rows:
        try:
            if is_self not in SELF_FLAGS:
                raise ValueError(f"isSelf {is_self!r}")
            prices.append(
                Price(
                    station,
                    fuel,
                    float(price),
                    SELF_FLAGS[is_self],
                    datetime.strptime(reported, REPORTED_AT),
                )  # fmt: skip
            )
        except ValueError:
            unreadable.append(station)
    if rows and len(unreadable) > len(rows) * MOST:
        raise SourceError(
            f"{PRICES_FILE}: {len(unreadable)} of {len(rows)} prices are unreadable; "
            "its format may have changed"
        )
    return prices, unreadable


def read_stations(rows: list[list[str]]) -> dict[str, Station]:
    return {
        row[0]: Station(
            brand=row[2], kind=row[3], address=row[5].strip(), municipality=row[6], province=row[7]
        )  # fmt: skip
        for row in rows
    }


def place_broken_stations(ragged: list[list[str]]) -> dict[str, Station]:
    """Station rows with a separator inside a field. The id is the first field and the
    municipality and province are fourth and third from the end, so the station can still be
    placed; its brand, kind and address cannot be read."""
    return {
        row[0]: Station(brand="", kind="", address="", municipality=row[-4], province=row[-3])
        for row in ragged
        if len(row) > len(STATION_COLUMNS) and PROVINCE_CODE.fullmatch(row[-3])
    }


def national_medians(prices: list[Price], extracted: date) -> dict[tuple[str, bool], float]:
    by_kind: dict[tuple[str, bool], list[float]] = defaultdict(list)
    for price in prices:
        if price.fuel in FUELS and extracted - price.reported.date() <= STALE_AFTER:
            by_kind[(price.fuel, price.self_service)].append(price.price)
    return {kind: statistics.median(values) for kind, values in by_kind.items()}


def summary(found: list[tuple[Price, Station]]) -> dict[str, Any] | None:
    if not found:
        return None
    cheapest_price, cheapest_station = min(found, key=lambda pair: pair[0].price)
    return {
        "stations": len(found),
        "typical": round(statistics.median(price.price for price, _ in found), 3),
        "cheapest": {
            "price": cheapest_price.price,
            "brand": cheapest_station.brand,
            "address": cheapest_station.address,
            "municipality": cheapest_station.municipality,
            "reported": cheapest_price.reported.isoformat(sep=" "),
        },
    }


@dataclass(slots=True)
class Area:
    name: str
    matches: Callable[[Station], bool]
    dropped: Counter[str] = field(default_factory=Counter)


def area_prices(
    area: Area,
    prices: list[Price],
    stations: dict[str, Station],
    medians: dict[tuple[str, bool], float],
    extracted: date,
    broken_stations: dict[str, Station],
    unreadable_at: list[str],
) -> dict[str, Any]:
    grouped: dict[tuple[str, bool, bool], list[tuple[Price, Station]]] = defaultdict(list)
    station_ids: set[str] = set()
    other_products = 0
    for price in prices:
        station = stations.get(price.station)
        if station is None:
            broken = broken_stations.get(price.station)
            if broken and area.matches(broken):
                area.dropped["station_row_unreadable"] += 1
            continue
        if not area.matches(station):
            continue
        station_ids.add(price.station)
        if price.fuel not in FUELS:
            other_products += 1
            continue
        if extracted - price.reported.date() > STALE_AFTER:
            area.dropped["stale"] += 1
            continue
        median = medians.get((price.fuel, price.self_service))
        if median is None or not ABSURD_BELOW * median <= price.price <= ABSURD_ABOVE * median:
            area.dropped["absurd"] += 1
            continue
        grouped[(price.fuel, price.self_service, station.kind == MOTORWAY)].append((price, station))
    for station_id in unreadable_at:
        station = stations.get(station_id) or broken_stations.get(station_id)
        if station and area.matches(station):
            area.dropped["price_unreadable"] += 1
    fuels = {
        fuel: {
            "unit": unit,
            "self_service": {
                "road": summary(grouped[(fuel, True, False)]),
                "motorway": summary(grouped[(fuel, True, True)]),
            },
            "served": {
                "road": summary(grouped[(fuel, False, False)]),
                "motorway": summary(grouped[(fuel, False, True)]),
            },
        }
        for fuel, unit in FUELS.items()
    }
    return {"stations": len(station_ids), "fuels": fuels, "other_products": other_products}


@dataclass(frozen=True, slots=True)
class Where:
    municipality: str | None  # as compared, see italy_places.key
    province: str | None  # 2-letter code

    @property
    def name(self) -> str:
        if self.municipality and self.province:
            return f"municipality {self.municipality} ({self.province})"
        return (
            f"municipality {self.municipality}"
            if self.municipality
            else f"province {self.province}"
        )


def where_of(municipality: str | None, province: str | None) -> Where:
    if not municipality and not province:
        raise ValueError("give a municipality, a province, or both")
    code = None
    if province:
        code = places().province_code(province)
        if code is None:
            raise ValueError(f"unknown province {province!r}: give its name or its 2-letter code")
    return Where(key(municipality) if municipality else None, code)


def area_of(where: Where, stations: dict[str, Station]) -> Area:
    """The stations of the place asked. A province the station list does not hold is an error,
    and so is a municipality name found in more than one province, unless one is given."""
    if where.province and not any(s.province == where.province for s in stations.values()):
        raise SourceError(
            f"the ministry's station list has no province {where.province}; "
            "its codes may have changed"
        )
    if where.municipality and not where.province:
        provinces = sorted(
            {s.province for s in stations.values() if key(s.municipality) == where.municipality}
        )
        if len(provinces) > 1:
            raise ValueError(
                f"{where.municipality} is a municipality in provinces {', '.join(provinces)}: "
                "give the province too"
            )

    def matches(station: Station) -> bool:
        return (not where.province or station.province == where.province) and (
            not where.municipality or key(station.municipality) == where.municipality
        )

    return Area(where.name, matches)


def fuel_report(cache: DayCache, municipality: str | None, province: str | None) -> dict[str, Any]:
    where = where_of(municipality, province)
    extracted, price_rows, ragged_prices = table(
        PRICES_FILE, cache.read(PRICES_FILE), PRICE_COLUMNS
    )
    listed, station_rows, ragged_stations = table(
        STATIONS_FILE, cache.read(STATIONS_FILE), STATION_COLUMNS
    )
    try:
        extracted_day = date.fromisoformat(extracted)
    except ValueError as error:
        raise SourceError(f"unreadable extraction date {extracted!r}") from error
    prices, unreadable_at = read_prices(price_rows)
    stations = read_stations(station_rows)
    broken = place_broken_stations(ragged_stations)
    area = area_of(where, stations)
    found = area_prices(
        area,
        prices,
        stations,
        national_medians(prices, extracted_day),
        extracted_day,
        broken,
        unreadable_at,
    )
    if found["stations"] == 0:
        if municipality and not places().regions_of(municipality):
            raise ValueError(f"no municipality {municipality!r} in Italy's list, nor in the file")
        coverage_zero = [f"No station with prices is listed for {area.name}."]
    else:
        coverage_zero = []
    notes = coverage_zero + [
        "Prices are what each station reported to the ministry, in force at 08:00 of the "
        "extraction date; a station's price may have changed since.",
        f"Prices older than {STALE_AFTER.days} days, and prices below {ABSURD_BELOW} or above "
        f"{ABSURD_ABOVE} times the national median for the same fuel and service, are left "
        "out: see `dropped`.",
        "`typical` is the median over the area's stations. Motorway stations are counted "
        "apart: they usually charge more.",
        "Only petrol (Benzina), diesel (Gasolio), LPG (GPL) and methane (Metano) are "
        "summarised; branded products are counted in `other_products`.",
        f"For live prices by station: {LIVE_SEARCH}.",
    ]
    if listed != extracted:
        notes.append(f"The station list is of {listed}, the prices of {extracted}.")
    if cache.today() - extracted_day > OLD_EXTRACTION:
        notes.append(
            f"The ministry's file is of {extracted}, more than {OLD_EXTRACTION.days} days ago: "
            "it may have stopped updating, so these prices may be old."
        )
    if area.dropped["station_row_unreadable"]:
        notes.append(
            f"{area.dropped['station_row_unreadable']} prices in {area.name} belong to stations "
            "whose row in the station list the file breaks (a separator inside a field): they "
            "are left out, so a cheaper station may be missing."
        )
    if area.dropped["price_unreadable"]:
        notes.append(
            f"{area.dropped['price_unreadable']} price rows of stations in {area.name} could "
            "not be read and are left out."
        )
    unplaced = sum(price.station not in stations for price in prices)
    return {
        "area": area.name,
        "extracted": extracted,
        "stations": found["stations"],
        "fuels": found["fuels"],
        "other_products": found["other_products"],
        "dropped": {
            reason: area.dropped[reason]
            for reason in ("stale", "absurd", "price_unreadable", "station_row_unreadable")
        },
        "file_problems": {
            "price_rows_unreadable": len(ragged_prices) + len(unreadable_at),
            "station_rows_unreadable": len(ragged_stations),
            "station_rows_placed_anyway": len(broken),
            "prices_of_unlisted_stations": unplaced,
            "note": "Counted over the whole country. A broken station row is still placed by "
            "its municipality and province when they can be read; its prices are counted in "
            "`dropped.station_row_unreadable` for that area.",
        },
        "coverage": notes,
        "attribution": ATTRIBUTION,
    }


server = FastMCP("italy-fuel")
CACHE = DayCache()


@server.tool(annotations={"readOnlyHint": True})
def fuel_prices(municipality: str | None = None, province: str | None = None) -> dict[str, Any]:
    """Typical and cheapest fuel prices in an Italian municipality or province, from the
    ministry's daily open data.

    Give `municipality` ("Siena"), `province` (its name, "Siena", or its code, "SI"), or both
    when a municipality's name is found in more than one province. For petrol, diesel, LPG and
    methane, self-service and served apart, road and motorway stations apart: the number of
    stations, the median (`typical`) and the cheapest, with brand and address. `extracted` is
    the day the prices were in force at 08:00. `dropped`
    counts stale and absurd prices left out. Give `attribution` with the answer.
    """
    try:
        return fuel_report(CACHE, municipality, province)
    except SourceError as failure:
        raise RuntimeError(f"Fuel prices: {failure}") from failure


if __name__ == "__main__":
    server.run()
