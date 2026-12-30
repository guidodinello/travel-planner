"""The trip site's public JSON and the reports, pinned for the three site fixtures.

The site's twin of tests/test_trip_page_golden.py: a change to the trip-file parser that moves
anything a reader gets, or adds noise to a report, shows up here. Built on the invented map of
tests/atlas.py.

The outlines of the land are left out of the hash: they are drawn from the map data and move
with every visual adjustment. The places, their names and positions, the lines of the legs and
flights and everything taken from the trip file are pinned.
"""

import hashlib
import json
from pathlib import Path

import pytest
import trip_page
import trip_site
from atlas import write_atlas

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "tests" / "fixtures" / "trip-page"
# One file per fixture and builder, holding the report as printed.
REPORTS = REPO / "tests" / "fixtures" / "trip-reports"

# Where the JSON holds the land's outlines.
OUTLINES = (("map", "land_stops"), ("map", "land_other"), ("globe", "land"))

# sha256 of each fixture's public JSON without the outlines. A change here means the site shows
# something else. To see what, write the test's `kept` to a file outside the repo before and
# after the change and diff the two (one value a line). If the change is meant, paste the new
# hash from the failure.
GOLDEN = {
    "2027-03-lisboa-site": "e8487cceeecd687aef52fe6fbf64abff186c106a0775b15ca64548259bf74d1f",
    "2027-05-costa-site": "045029d6dee056af242d8cca8d79c3e7576c499c7b36bfa9eaf3deb2069d1434",
    "2027-07-pacifico-site": "72f81d5af4cefddc3b0dab148e2d5378bfeabdc8f2b05e66d514202ac7d8b325",
}


@pytest.fixture(scope="module")
def atlas(tmp_path_factory) -> Path:
    return write_atlas(tmp_path_factory.mktemp("atlas"))


def fixture(name: str) -> str:
    return (FIXTURES / f"{name}.md").read_text(encoding="utf-8")


def without_outlines(document: str) -> str:
    data = json.loads(document)
    for part, key in OUTLINES:
        # A missing part or key raises: a renamed one must not slip back into the hash unseen.
        if data[part] is not None:  # a trip with no flight has no globe
            data[part][key] = ["outline"] * len(data[part][key])
    return json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1)


@pytest.mark.parametrize("name", sorted(GOLDEN))
def test_the_sites_public_json_is_unchanged(name, atlas):
    document, _ = trip_site.build(fixture(name), atlas)

    kept = without_outlines(document)

    assert hashlib.sha256(kept.encode("utf-8")).hexdigest() == GOLDEN[name]


# A report that changed on purpose: write the new one, and a newline, into its file.
@pytest.mark.parametrize("builder", ["site", "page"])
@pytest.mark.parametrize("name", sorted(GOLDEN))
def test_the_report_keeps_its_lines(name, builder, atlas):
    text = fixture(name)

    _, report = trip_site.build(text, atlas) if builder == "site" else trip_page.build(text)

    assert report.text() + "\n" == (REPORTS / f"{name}.{builder}.txt").read_text(encoding="utf-8")
