"""The offline page's bytes, pinned.

`scripts/trip_site.py` adds a `## Page` section and the `Page` and `Page note` columns to the
trip file, and shares `scripts/trip_page.py`'s parser and privacy screen. None of that may change
what the offline page shows. These hashes were taken on the code before the trip site existed; a
change here means the offline page changed, which needs its own reason.
"""

import hashlib
from pathlib import Path

import pytest
from trip_page import build

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "tests" / "fixtures" / "trip-page"
LISBOA = FIXTURES / "2027-03-lisboa.md"
PLAN_SECTIONS = FIXTURES / "plan-trip-sections.md"
TEMPLATE = REPO / "trips" / "_template.md"


def lisboa() -> str:
    return LISBOA.read_text(encoding="utf-8")


def with_plan_sections() -> str:
    plan = PLAN_SECTIONS.read_text(encoding="utf-8")
    return lisboa().replace("## Flights", plan + "## Flights", 1)


def template() -> str:
    return TEMPLATE.read_text(encoding="utf-8")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# (page sha256, report sha256), computed before trip_site.py existed.
GOLDEN = {
    "lisboa": (
        "141abe6edfa34a8c5e6489e69ff2d27d3a40ca8d88c922fe894ac3d4201da9d0",
        "b952f1221520f6a74427d466fe8e99863a685de871285751d266853e43353158",
    ),
    "template": (
        "04a8b2488e3fa50f9d5abff2a2841a4bbe753d7d02e8ef221605d016225d552d",
        "d1ea1116aa066d3249d6ede97e72fc626d8b6e7676e311c6ee4fb60cea92786c",
    ),
    "plan-trip-sections": (
        "141abe6edfa34a8c5e6489e69ff2d27d3a40ca8d88c922fe894ac3d4201da9d0",
        "cadd2d4978985a4dce9b471644066fc6b8b229a253c5940efa110d6ab1422b60",
    ),
}

SOURCES = {"lisboa": lisboa, "template": template, "plan-trip-sections": with_plan_sections}


@pytest.mark.parametrize("name", sorted(GOLDEN))
def test_the_offline_page_and_its_report_keep_their_bytes(name):
    page, report = build(SOURCES[name]())

    assert (sha(page), sha(report.text())) == GOLDEN[name]
