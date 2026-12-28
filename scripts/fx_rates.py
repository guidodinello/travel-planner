#!/usr/bin/env -S uv run --frozen python
"""Exchange rates for the trip site: write a trip's rates copy from Frankfurter.

    scripts/fx_rates.py trips/2027-03-lisboa.md EUR UYU    writes trips/2027-03-lisboa.rates.json
    scripts/fx_rates.py <trip.md> --base EUR USD UYU       rates against EUR instead of USD
    scripts/fx_rates.py <trip.md> EUR --out <file>         writes there instead

The base is the trip's currency, the `Currency:` line of its `## Page` (USD when there is
none); trip_site.py refuses a copy made against another base. The codes are the currencies of
the trip's prices other than the base; trip_site.py's report names any price whose currency has
no rate in the copy. Each run replaces the whole copy: pass every code again, not only a new one.

The trip site converts its prices to the base at these rates (scripts/trip_site.py, "The rates
file"). The page cannot ask a rates service and trip_site.py reads no network, so the rates are
a copy, made here before each render.

One request to Frankfurter's v2 API, `https://api.frankfurter.dev/v2/rates?base=EUR&quotes=USD,UYU`:
each currency's rate against the base, with that rate's own date. The request carries the currency
codes and nothing else; the trip file must exist but is not read. Frankfurter blends the rates that
central banks publish (https://frankfurter.dev): a reference rate, not what a bank or a card
charges. Its v1 API, and the `frankfurter` MCP server, which reads it, have no UYU.

The file written is {"source": "Frankfurter", "base": <code>, "rates": {<code>: {"rate":
number, "date": "yyyy-mm-dd"}}}. Nothing is written unless the whole answer is good: a failed
request or an odd answer exits 1 and leaves the existing file as it was. Like trip_site.py, it
refuses to write anywhere git does not ignore. Standard library only.

Every rate asked for must be in the answer. A code Frankfurter does not know is refused by it
(HTTP 422, "invalid currency"), and nothing is written.
"""

import argparse
import http.client
import json
import math
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import date
from pathlib import Path

from trip_page import output_refusal

API = "https://api.frankfurter.dev/v2/rates"
SOURCE = "Frankfurter"
DEFAULT_BASE = "USD"
SUFFIX = ".rates.json"
TIMEOUT = 20  # seconds
# A generic client name: nothing about the owner or this project goes out with the request.
USER_AGENT = "fx-rates/1.0"
CODE = re.compile(r"^[A-Z]{3}$")


class OddAnswer(Exception):
    """Frankfurter's answer is not a list of rates against the base asked for."""


def url(codes: list[str], base: str = DEFAULT_BASE) -> str:
    return f"{API}?{urllib.parse.urlencode({'base': base, 'quotes': ','.join(codes)}, safe=',')}"


def fetch(address: str) -> bytes:
    request = urllib.request.Request(
        address, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        # Frankfurter says why in a JSON body: {"status": 422, "message": "invalid currency: X"}
        said = error.read(500).decode("utf-8", "replace")
        raise urllib.error.URLError(f"HTTP {error.code}: {said}") from None


def parse_answer(body: bytes, codes: list[str], base: str = DEFAULT_BASE) -> dict[str, dict]:
    """The rates asked for, by code. A record that is not a rate against `base`, or a code
    missing from the answer, makes the answer odd."""
    try:
        records = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise OddAnswer(f"the answer is not JSON ({error})") from None
    if not isinstance(records, list) or not records:
        raise OddAnswer("the answer is not a list of rates")
    rates = {}
    for number, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            raise OddAnswer(f"record {number} is not an object")
        quote, rate, day = record.get("quote"), record.get("rate"), record.get("date")
        if record.get("base") != base:
            raise OddAnswer(f"record {number}: its base is not {base}")
        if not isinstance(quote, str) or not CODE.match(quote):
            raise OddAnswer(f"record {number}: its quote is not a currency code")
        if isinstance(rate, bool) or not isinstance(rate, int | float):
            raise OddAnswer(f"record {number} ({quote}): its rate is not a number")
        if not math.isfinite(rate) or rate <= 0:
            raise OddAnswer(f"record {number} ({quote}): its rate is not a positive number")
        try:
            date.fromisoformat(day if isinstance(day, str) and len(day) == 10 else "")
        except ValueError:
            raise OddAnswer(f"record {number} ({quote}): its date is not yyyy-mm-dd") from None
        if quote in rates:
            raise OddAnswer(f"record {number}: {quote} is in the answer twice")
        if quote != base:  # the answer's own line for the base, at 1
            rates[quote] = {"rate": rate, "date": day}
    if missing := [code for code in codes if code not in rates]:
        raise OddAnswer(f"no rate for {', '.join(missing)}")
    return {code: rates[code] for code in sorted(codes)}


def write(path: Path, base: str, rates: dict[str, dict]) -> None:
    """The rates file, put in place in one step: a reader sees the old file or the new one."""
    text = json.dumps({"source": SOURCE, "base": base, "rates": rates}, indent=1) + "\n"
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None, get: Callable[[str], bytes] = fetch) -> int:
    parser = argparse.ArgumentParser(description="Write a trip's exchange rates copy.")
    parser.add_argument("trip", type=Path, help="the trip file, trips/<yyyy-mm>-<destination>.md")
    parser.add_argument("codes", nargs="+", help="currency codes, other than the base: EUR UYU")
    parser.add_argument(
        "--base",
        default=DEFAULT_BASE,
        help="the trip's currency, its `Currency:` line (default USD)",
    )
    parser.add_argument("--out", type=Path, help="write here instead of <trip>.rates.json")
    args = parser.parse_args(argv)
    base = args.base.upper()
    if not CODE.match(base):
        print(f"fx-rates: the base is not a currency code: {args.base}", file=sys.stderr)
        return 2
    codes = sorted({code.upper() for code in args.codes})
    if bad := [code for code in codes if not CODE.match(code) or code == base]:
        print(f"fx-rates: not a currency code other than {base}: {', '.join(bad)}", file=sys.stderr)
        return 2

    if not args.trip.is_file():
        print(f"fx-rates: no such trip file: {args.trip}", file=sys.stderr)
        return 2
    stem = args.trip.with_suffix("")
    out = args.out or stem.with_name(stem.name + SUFFIX)
    if refusal := output_refusal(out):
        print(f"fx-rates: refusing to write: {refusal}", file=sys.stderr)
        return 2
    try:
        rates = parse_answer(get(url(codes, base)), codes, base)
    # A cut or garbled answer is an HTTPException, which is not an OSError.
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as error:
        print(
            f"fx-rates: Frankfurter could not be read ({error}); {out} unchanged", file=sys.stderr
        )
        return 1
    except OddAnswer as error:
        print(f"fx-rates: odd answer from Frankfurter: {error}; {out} unchanged", file=sys.stderr)
        return 1
    write(out, base, rates)
    print(f"fx-rates: wrote {len(rates)} rates against {base} to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
