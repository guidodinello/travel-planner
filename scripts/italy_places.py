"""Italian places: which region a region, province or municipality name lies in.

The table, `scripts/data/italy_places.json`, is built from ISTAT's list of Italian
municipalities (CC-BY-4.0) and kept in the repo, so no server asks ISTAT at run time:

    uv run --frozen python scripts/italy_places.py <Elenco-comuni-italiani.csv> <list date>

ISTAT publishes the list at
https://www.istat.it/classificazione/codici-dei-comuni-delle-province-e-delle-regioni/.
"""

import csv
import json
import sys
import unicodedata
from dataclasses import dataclass
from functools import cache
from pathlib import Path

TABLE = Path(__file__).resolve().parent / "data" / "italy_places.json"
ISTAT_PAGE = (
    "https://www.istat.it/classificazione/codici-dei-comuni-delle-province-e-delle-regioni/"
)
ISTAT_LICENSE = "CC-BY-4.0"
ISTAT_LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"

# Columns of ISTAT's CSV (latin-1, `;`), by their header text.
COL_REGION = "Denominazione Regione"
COL_PROVINCE = "Denominazione dell'Unità territoriale sovracomunale"
COL_CODE = "Sigla automobilistica"
COL_MUNICIPALITY = "Denominazione in italiano"


def key(name: str) -> str:
    """A place name as compared: no accents, no apostrophes or hyphens, upper case.

    Only the part before a `/` is kept, so ISTAT's bilingual names ("Bolzano/Bozen",
    "Trentino-Alto Adige/Südtirol") match the Italian name the calendars use.
    """
    plain = unicodedata.normalize("NFKD", name.split("/")[0]).encode("ascii", "ignore").decode()
    for mark in ("-", "'", "’", "."):
        plain = plain.replace(mark, " ")
    return " ".join(plain.upper().split())


@dataclass(frozen=True, slots=True)
class Places:
    regions: dict[str, str]  # key -> region name as ISTAT writes it
    provinces: dict[str, dict[str, str]]  # key -> {"code": "FI", "region": key}
    municipalities: dict[str, list[str]]  # key -> region keys (a name can repeat)
    list_date: str

    def region_key(self, name: str) -> str | None:
        found = key(name)
        return found if found in self.regions else None

    def regions_of(self, place: str) -> list[str]:
        """The regions a place name can be in: a region, a province, then a municipality.

        Empty when the name is none of them. More than one when a municipality's name repeats.
        """
        found = key(place)
        if found in self.regions:
            return [found]
        if found in self.provinces:
            return [self.provinces[found]["region"]]
        return list(self.municipalities.get(found, []))

    def province_code(self, name: str) -> str | None:
        """The two-letter code of a province given by its name or its code."""
        found = key(name)
        if found in self.provinces:
            return self.provinces[found]["code"]
        codes = {entry["code"] for entry in self.provinces.values()}
        return found if found in codes else None


@cache
def places() -> Places:
    table = json.loads(TABLE.read_text(encoding="utf-8"))
    return Places(
        regions=table["regions"],
        provinces=table["provinces"],
        municipalities=table["municipalities"],
        list_date=table["list_date"],
    )


def header_index(header: list[str], name: str) -> int:
    for index, column in enumerate(header):
        if " ".join(column.split()).startswith(name):
            return index
    raise ValueError(f"ISTAT's list has no column {name!r}; its format may have changed")


def build(istat_csv: Path, list_date: str) -> dict:
    with istat_csv.open(encoding="latin-1", newline="") as handle:
        rows = list(csv.reader(handle, delimiter=";"))
    header, body = rows[0], rows[1:]
    region_at, province_at, code_at, town_at = (
        header_index(header, name)
        for name in (COL_REGION, COL_PROVINCE, COL_CODE, COL_MUNICIPALITY)
    )
    regions: dict[str, str] = {}
    provinces: dict[str, dict[str, str]] = {}
    municipalities: dict[str, list[str]] = {}
    for row in body:
        if len(row) <= max(region_at, province_at, code_at, town_at):
            continue
        region = key(row[region_at])
        regions[region] = row[region_at]
        for province in row[province_at].split("/"):
            provinces[key(province)] = {"code": row[code_at], "region": region}
        found = municipalities.setdefault(key(row[town_at]), [])
        if region not in found:
            found.append(region)
    return {
        "source": f"ISTAT, Elenco dei comuni italiani, {ISTAT_PAGE}",
        "license": ISTAT_LICENSE,
        "license_url": ISTAT_LICENSE_URL,
        "changes": "derived: names without accents, apostrophes or hyphens, in upper case; "
        "bilingual names cut to their Italian part; only region, province and municipality",
        "list_date": list_date,
        "regions": dict(sorted(regions.items())),
        "provinces": dict(sorted(provinces.items())),
        "municipalities": dict(sorted(municipalities.items())),
    }


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: italy_places.py <Elenco-comuni-italiani.csv> <list date YYYY-MM-DD>")
    table = build(Path(sys.argv[1]), sys.argv[2])
    TABLE.parent.mkdir(exist_ok=True)
    TABLE.write_text(json.dumps(table, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(
        f"{len(table['regions'])} regions, {len(table['provinces'])} province names, "
        f"{len(table['municipalities'])} municipality names -> {TABLE}"
    )
