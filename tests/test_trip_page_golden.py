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


# (page sha256, report sha256). The pages were computed before trip_site.py existed.
GOLDEN = {
    "lisboa": (
        "141abe6edfa34a8c5e6489e69ff2d27d3a40ca8d88c922fe894ac3d4201da9d0",
        "a07fa80947e95218d76808520454e6988046d3e8543c99155e7eb44c4a75cdab",
    ),
    "template": (
        "04a8b2488e3fa50f9d5abff2a2841a4bbe753d7d02e8ef221605d016225d552d",
        "acb7251784b5da68a0de704c0640b82b029f59a958713258c0d961cb49725fe4",
    ),
    "plan-trip-sections": (
        "141abe6edfa34a8c5e6489e69ff2d27d3a40ca8d88c922fe894ac3d4201da9d0",
        "afbbea48e00a7ff939a0374a4ff10f5906ac371286b177ab3714c58ea815373f",
    ),
}

SOURCES = {"lisboa": lisboa, "template": template, "plan-trip-sections": with_plan_sections}


@pytest.mark.parametrize("name", sorted(GOLDEN))
def test_the_offline_page_and_its_report_keep_their_bytes(name):
    page, report = build(SOURCES[name]())

    assert (sha(page), sha(report.text())) == GOLDEN[name]
