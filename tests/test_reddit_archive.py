"""What the Reddit archive reader returns. Most answers are stubbed; the network layer and the
tools are tested against a server on this machine. No test leaves it.

The fixtures are invented: names, ids, subreddits and text do not come from Reddit.
"""

import asyncio
import json
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import reddit_archive
from fastmcp import Client
from fastmcp.exceptions import ToolError
from reddit_archive import (
    ARCHIVE,
    BUDGET_S,
    FETCH_THREAD,
    Net,
    RateLimited,
    Reply,
    SourceError,
    Unreachable,
    archive,
    clean,
    http_fetch,
    parse_thread,
    permalink,
    search,
    thread,
)

POST_ID = "abc1234"
USER = "wanderer_zed"
SCORE = 4242


class Scripted:
    """The network, answering from a script in order, and a clock moved only by sleep."""

    def __init__(self, *answers: Reply | Exception) -> None:
        self.answers = list(answers)
        self.asked: list[str] = []
        self.timeouts: list[float] = []
        self.slept: list[float] = []
        self.now = 0.0

    def fetch(self, url: str, timeout: float) -> Reply:
        self.asked.append(url)
        self.timeouts.append(timeout)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds

    def net(self) -> Net:
        return Net(fetch=self.fetch, sleep=self.sleep, clock=lambda: self.now)


def ok(rows: list) -> Reply:
    return Reply(200, {"x-ratelimit-reset": "41"}, json.dumps({"data": rows}).encode())


def archive_error(status: int, said: str, headers: dict[str, str] | None = None) -> Reply:
    return Reply(status, headers or {}, json.dumps({"error": said}).encode())


def post(**changes: object) -> dict:
    return {
        "id": POST_ID,
        "subreddit": "SampleTravel",
        "title": "Tram tips for Sampleville?",
        "selftext": "Which tram line goes to the old town? Thanks u/helpful_kim",
        "author": USER,
        "author_fullname": "t2_zzz",
        "score": SCORE,
        "ups": SCORE,
        "num_comments": 3,
        "created_utc": 1767225600,  # 2026-01-01
        "retrieved_on": 1767225612,
        "removed_by_category": None,
        "removed_by": None,
        "banned_by": None,
        "removal_reason": None,
        "over_18": False,
        "_meta": {"retrieved_2nd_on": 1767355200},
        **changes,
    }


def comment(cid: str, parent: str, when: int, **changes: object) -> dict:
    return {
        "id": cid,
        "link_id": f"t3_{POST_ID}",
        "parent_id": parent,
        "body": (
            f"Answer {cid}, ask /u/{USER} or see "
            f"https://www.reddit.com/user/{USER}/ and reddit.com/u/{USER}"
        ),
        "author": USER,
        "score": SCORE,
        "created_utc": when,
        "removal_reason": None,
        **changes,
    }


def thread_url(post_id: str, sub: str = "SampleTravel", slug: str = "tram_tips") -> str:
    return f"https://www.reddit.com/r/{sub}/comments/{post_id}/{slug}/"


# --- input validation -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("abc1234", ("abc1234", None)),
        ("t3_abc1234", ("abc1234", None)),
        (
            "https://www.reddit.com/r/SampleTravel/comments/abc1234/tram_tips/",
            ("abc1234", "SampleTravel"),
        ),
        ("https://reddit.com/r/SampleTravel/comments/abc1234", ("abc1234", "SampleTravel")),
        ("https://old.reddit.com/r/SampleTravel/comments/abc1234/x/", ("abc1234", "SampleTravel")),
        (
            "https://www.reddit.com/r/SampleTravel/comments/abc1234/x/def5678/",
            ("abc1234", "SampleTravel"),
        ),
        (
            "https://www.reddit.com/r/SampleTravel/comments/abc1234/x/?utm_source=share",
            ("abc1234", "SampleTravel"),
        ),
        ("https://www.reddit.com/comments/abc1234/", ("abc1234", None)),
    ],
)
def test_a_thread_url_or_post_id_gives_the_post_id(given: str, expected: tuple) -> None:
    assert parse_thread(given) == expected


@pytest.mark.parametrize(
    "given",
    [
        "",
        "ABC1234",
        "abc12345678901",
        "abc",
        "https://example.com/r/SampleTravel/comments/abc1234/",
        "https://reddit.com.evil.example/r/SampleTravel/comments/abc1234/",
        "https://user@www.reddit.com/r/SampleTravel/comments/abc1234/",
        "https://www.reddit.com:8443/r/SampleTravel/comments/abc1234/",
        "https://www.reddit.com/r/SampleTravel/s/AbCdEf",
        "https://redd.it/abc1234",
        "https://www.reddit.com/r/SampleTravel/comments/abc1234/../../api/x",
        "ftp://www.reddit.com/r/SampleTravel/comments/abc1234/",
        "abc1234&limit=9999",
    ],
)
def test_anything_else_is_refused_before_any_request(given: str) -> None:
    network = Scripted()

    with pytest.raises(ValueError, match="not a reddit.com thread URL or post id"):
        thread(network.net(), given)

    assert network.asked == []


@pytest.mark.parametrize("sub", ["SampleTravel", None, "u_some_name", "not a name"])
def test_every_permalink_the_server_returns_can_be_read_again(sub: str | None) -> None:
    assert parse_thread(permalink(sub, POST_ID))[0] == POST_ID


@pytest.mark.parametrize("limit", [0, 101])
def test_a_comment_limit_outside_1_to_100_is_refused(limit: int) -> None:
    network = Scripted()

    with pytest.raises(ValueError, match="max_comments must be 1 to 100"):
        thread(network.net(), POST_ID, limit)

    assert network.asked == []


# --- one thread -------------------------------------------------------------------------------


def test_a_thread_comes_back_as_a_conversation_rebuilt_from_parent_ids() -> None:
    network = Scripted(
        ok([post()]),
        ok(
            [
                comment("c1", f"t3_{POST_ID}", 100),
                comment("c3", f"t3_{POST_ID}", 300),
                comment("c2", "t1_c1", 200),
            ]
        ),
    )

    answer = thread(network.net(), thread_url(POST_ID), 50)

    assert answer["post_status"] == "ok"
    assert answer["source"] == "Arctic Shift archive of Reddit, not live Reddit"
    assert answer["permalink"] == thread_url(POST_ID, slug="").rstrip("/") + "/"
    assert answer["post_date"] == "2026-01-01"
    assert answer["archived_on"] == "2026-01-01"
    assert answer["title"] == "Tram tips for Sampleville?"
    assert [(c["id"], c["reply_to"], c["depth"]) for c in answer["comments"]] == [
        ("c1", None, 0),
        ("c2", "c1", 1),
        ("c3", None, 0),
    ]
    assert answer["dropped_comments"] == 0
    assert answer["cut_at_limit"] is False
    assert answer["orphans"] == []
    assert answer["read_at"]


def test_the_two_requests_go_to_the_archive_with_the_post_id_and_nothing_else() -> None:
    network = Scripted(ok([post()]), ok([]))

    thread(network.net(), thread_url(POST_ID), 20)

    assert network.asked == [
        f"{ARCHIVE}/posts/ids?ids={POST_ID}",
        f"{ARCHIVE}/comments/search?link_id={POST_ID}&limit=20&sort=asc",
    ]


def test_no_username_and_no_score_get_out_of_a_thread() -> None:
    network = Scripted(ok([post()]), ok([comment("c1", f"t3_{POST_ID}", 100)]))

    shown = json.dumps(thread(network.net(), POST_ID))

    assert USER not in shown
    assert "helpful_kim" not in shown
    assert "t2_zzz" not in shown
    assert str(SCORE) not in shown
    assert '"score"' not in shown
    assert "u/[user]" in shown


@pytest.mark.parametrize(
    "gone",
    [
        {"_meta": {"removal_type": "moderator", "retrieved_2nd_on": 1}},
        {"_meta": {"was_deleted_later": True}},
        {"_meta": {"was_initially_deleted": True}},
        {"_meta": {"edited_title": "[ Removed by moderator ]"}},
        {"_meta": "odd"},
        {"removed_by_category": "automod_filtered"},
        {"banned_by": "someone"},
        {"selftext": "[removed]"},
        {"title": "[deleted by user]"},
        {"title": "[ Removed by Reddit ]"},
        {"selftext": " [ removed by moderator ] "},
        {"selftext": "\\[deleted\\]"},
        {"selftext": "[ Removed by Reddit for breaking the [content policy](/help/policy). ]"},
        {"author": "[deleted]"},
    ],
)
def test_a_removed_or_deleted_post_shows_nothing_and_its_comments_are_not_asked_for(
    gone: dict,
) -> None:
    network = Scripted(ok([post(**gone)]))

    answer = thread(network.net(), thread_url(POST_ID))

    assert answer.pop("read_at")
    assert answer == {
        "source": "Arctic Shift archive of Reddit, not live Reddit",
        "permalink": f"https://www.reddit.com/comments/{POST_ID}/",
        "post_status": "removed",
        "post_date": None,
        "archived_on": None,
        "title": None,
        "text": None,
        "comments": None,
        "dropped_comments": None,
        "cut_at_limit": None,
        "orphans": [],
        "notes": ["the post was removed or deleted: nothing from this thread is shown"],
    }
    assert len(network.asked) == 1


def test_a_title_that_only_starts_like_a_tombstone_is_shown() -> None:
    network = Scripted(ok([post(title="[Removed] signs on the coast path?")]), ok([]))

    assert thread(network.net(), POST_ID)["title"] == "[Removed] signs on the coast path?"


@pytest.mark.parametrize(
    "gone",
    [
        {"body": "[removed]"},
        {"body": "[deleted]"},
        {"body": "[ Removed by Reddit ]"},
        {"author": "[deleted]"},
        {"removal_reason": "spam"},
        {"_meta": {"removal_type": "removed"}},
        {"_meta": {"was_deleted_later": True}},
        {"link_id": "t3_other99"},
    ],
)
def test_a_removed_or_deleted_comment_is_dropped_and_counted(gone: dict) -> None:
    network = Scripted(
        ok([post()]),
        ok([comment("c1", f"t3_{POST_ID}", 100), comment("c2", f"t3_{POST_ID}", 200, **gone)]),
    )

    answer = thread(network.net(), POST_ID)

    assert [c["id"] for c in answer["comments"]] == ["c1"]
    assert answer["dropped_comments"] == 1


def test_a_reply_whose_parent_is_gone_is_kept_at_the_top_and_listed() -> None:
    network = Scripted(
        ok([post()]),
        ok(
            [
                comment("c1", f"t3_{POST_ID}", 100, body="[removed]"),
                comment("c2", "t1_c1", 200),
                comment("c3", "t1_never9", 300),
            ]
        ),
    )

    answer = thread(network.net(), POST_ID)

    assert [(c["id"], c["depth"], c.get("parent_missing")) for c in answer["comments"]] == [
        ("c2", 0, True),
        ("c3", 0, True),
    ]
    assert answer["orphans"] == ["c2", "c3"]


def test_a_list_as_long_as_the_limit_is_marked_as_cut() -> None:
    network = Scripted(
        ok([post()]),
        ok([comment("c1", f"t3_{POST_ID}", 100), comment("c2", f"t3_{POST_ID}", 200)]),
    )

    answer = thread(network.net(), POST_ID, 2)

    assert answer["cut_at_limit"] is True


def test_an_unreadable_post_gives_an_unknown_status_no_post_text_and_the_comments() -> None:
    timeout = archive_error(422, "Timeout. Maybe slow down a bit")
    network = Scripted(timeout, timeout, ok([comment("c1", f"t3_{POST_ID}", 100)]))

    answer = thread(network.net(), thread_url(POST_ID))

    assert answer["post_status"] == "unknown"
    assert answer["title"] is None
    assert answer["text"] is None
    assert [c["id"] for c in answer["comments"]] == ["c1"]
    assert "removal status is unknown" in " ".join(answer["notes"])


def test_a_post_missing_from_the_archive_is_unknown_too() -> None:
    network = Scripted(ok([]), ok([comment("c1", f"t3_{POST_ID}", 100)]))

    answer = thread(network.net(), POST_ID)

    assert answer["post_status"] == "unknown"
    assert answer["title"] is None


def test_comments_that_cannot_be_read_are_null_never_an_empty_list() -> None:
    timeout = archive_error(422, "Timeout. Maybe slow down a bit")
    network = Scripted(ok([post()]), timeout, timeout)

    answer = thread(network.net(), POST_ID)

    assert answer["post_status"] == "ok"
    assert answer["comments"] is None
    assert "comments could not be read" in " ".join(answer["notes"])


def test_neither_post_nor_comments_readable_is_an_error() -> None:
    timeout = archive_error(422, "Timeout. Maybe slow down a bit")
    network = Scripted(timeout, timeout, timeout, timeout)

    with pytest.raises(SourceError, match="neither the post nor its comments"):
        thread(network.net(), POST_ID)


# --- retries and rate limits ------------------------------------------------------------------


@pytest.mark.parametrize(
    "first",
    [archive_error(422, "Timeout. Maybe slow down a bit"), Unreachable("timed out")],
)
def test_a_timeout_is_retried_once_after_a_pause(first: Reply | Exception) -> None:
    network = Scripted(first, ok([post()]), ok([]))

    answer = thread(network.net(), POST_ID)

    assert answer["post_status"] == "ok"
    assert len(network.slept) == 1
    assert 20 <= network.slept[0] <= 30


def test_no_retry_when_the_call_has_no_time_left() -> None:
    network = Scripted(archive_error(500, "busy"), ok([]))
    net = network.net()
    network.now = 0.0
    net.start()
    network.now = 70.0  # 30 s left: a 25 s wait plus a 10 s request does not fit

    with pytest.raises(SourceError, match="no time left"):
        archive(net, "posts/ids", {"ids": POST_ID})
    assert network.slept == []


@pytest.mark.parametrize(
    ("headers", "wait"),
    [
        ({"x-ratelimit-reset": "300"}, "in 300 s"),
        ({"x-ratelimit-reset": "12"}, "in 12 s"),
        ({"x-ratelimit-reset": "0.4"}, "in 1 s"),
        ({"x-ratelimit-reset": "-5"}, "later"),
        ({"x-ratelimit-reset": "0"}, "later"),
        ({"x-ratelimit-reset": "nan"}, "later"),
        ({"x-ratelimit-reset": "inf"}, "later"),
        ({"x-ratelimit-reset": "1767225600"}, "later"),
        ({"x-ratelimit-reset": "soon"}, "later"),
        ({}, "later"),
    ],
)
def test_a_rate_limit_on_the_post_ends_the_call_and_names_the_wait(
    headers: dict[str, str], wait: str
) -> None:
    network = Scripted(archive_error(429, "Too many requests", headers))

    with pytest.raises(RateLimited, match=f"^rate-limited, try again {wait}$"):
        thread(network.net(), POST_ID)

    assert len(network.asked) == 1
    assert network.slept == []


def test_a_rate_limit_on_the_comments_keeps_the_post_and_names_the_wait() -> None:
    limited = archive_error(429, "Too many requests", {"x-ratelimit-reset": "40"})
    network = Scripted(ok([post()]), limited)

    answer = thread(network.net(), POST_ID)

    assert answer["title"] == "Tram tips for Sampleville?"
    assert answer["comments"] is None
    assert "try again in 40 s" in " ".join(answer["notes"])
    assert len(network.asked) == 2
    assert network.slept == []


def test_the_reset_header_on_a_good_answer_causes_no_wait() -> None:
    network = Scripted(ok([post()]), ok([]))

    thread(network.net(), POST_ID)

    assert network.slept == []


# --- search -----------------------------------------------------------------------------------


def test_search_asks_the_archive_for_one_subreddit_and_returns_dated_threads() -> None:
    network = Scripted(ok([post()]))

    answer = search(network.net(), "Sampleville tram", "r/SampleTravel")

    assert answer["results"] == [
        {
            "url": "https://www.reddit.com/r/SampleTravel/comments/abc1234/",
            "id": POST_ID,
            "subreddit": "SampleTravel",
            "title": "Tram tips for Sampleville?",
            "date": "2026-01-01",
        }
    ]
    assert answer["source"] == "Arctic Shift archive of Reddit, not live Reddit"
    assert answer["cut_at_limit"] is False
    assert network.asked == [
        f"{ARCHIVE}/posts/search?subreddit=SampleTravel&query=Sampleville+tram&limit=10"
    ]


@pytest.mark.parametrize(
    "gone", [{"selftext": "[removed]"}, {"_meta": {"was_deleted_later": True}}, {"over_18": True}]
)
def test_removed_deleted_and_adult_threads_are_dropped_from_a_search(gone: dict) -> None:
    network = Scripted(ok([post(), post(id="def5678", **gone)]))

    answer = search(network.net(), "Sampleville tram", "SampleTravel")

    assert [r["id"] for r in answer["results"]] == [POST_ID]
    assert answer["dropped_removed_or_adult"] == 1


def test_a_full_page_of_search_results_is_marked_as_cut() -> None:
    network = Scripted(ok([post(id=f"abc{n:04d}") for n in range(10)]))

    answer = search(network.net(), "Sampleville tram", "SampleTravel")

    assert answer["cut_at_limit"] is True


def test_no_matching_threads_is_an_empty_list_not_an_error() -> None:
    network = Scripted(ok([]))

    answer = search(network.net(), "Sampleville tram", "SampleTravel")

    assert answer["results"] == []
    assert answer["dropped_unreadable"] == 0
    assert "r/SampleTravel alone" in " ".join(answer["notes"])
    assert "not proof that no threads exist" in " ".join(answer["notes"])


def test_a_search_with_results_carries_no_note() -> None:
    assert search(Scripted(ok([post()])).net(), "tram", "SampleTravel")["notes"] == []


def test_rows_a_search_cannot_read_are_counted_and_said() -> None:
    network = Scripted(ok(["odd", None, post(id=None), post(id="BAD!"), post()]))

    answer = search(network.net(), "tram", "SampleTravel")

    assert [r["id"] for r in answer["results"]] == [POST_ID]
    assert answer["dropped_unreadable"] == 4
    assert "4 of the archive's 5 rows could not be read" in " ".join(answer["notes"])


def test_unreadable_rows_count_towards_a_full_page() -> None:
    network = Scripted(ok(["odd"] * 10))

    assert search(network.net(), "tram", "SampleTravel")["cut_at_limit"] is True


def test_a_search_the_archive_keeps_refusing_is_an_error_after_one_retry() -> None:
    timeout = archive_error(422, "Timeout. Maybe slow down a bit")
    network = Scripted(timeout, timeout)

    with pytest.raises(SourceError, match="Timeout. Maybe slow down a bit, again after one retry"):
        search(network.net(), "Sampleville tram", "SampleTravel")
    assert len(network.slept) == 1


def test_no_username_and_no_score_get_out_of_a_search() -> None:
    network = Scripted(ok([post(title=f"Sampleville tram, asked by u/{USER}")]))

    shown = json.dumps(search(network.net(), "Sampleville tram", "SampleTravel"))

    assert USER not in shown
    assert "t2_zzz" not in shown
    assert str(SCORE) not in shown
    assert '"score"' not in shown


@pytest.mark.parametrize(
    ("query", "sub"),
    [
        ("", "SampleTravel"),
        ("x" * 201, "SampleTravel"),
        ("tram", ""),
        ("tram", "bad/sub"),
        ("tram", "u_some_name"),
        ("tram", "r/U_some_name"),
    ],
)
def test_bad_search_input_is_refused_before_any_request(query: str, sub: str) -> None:
    network = Scripted()

    with pytest.raises(ValueError):
        search(network.net(), query, sub)
    assert network.asked == []


# --- usernames --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "mention",
    [
        "u/some_name",
        "/u/some_name",
        "U/some_name",
        "user/some_name",
        r"u/some\_name",
        r"u/so\_me\_name",
        r"u\/some\_name",
        "_u/some_name_",
        "**u/some_name**",
        "u/**some_name**",
        "**u/**some_name",
        "~~u/some_name~~",
        "`u/some_name`",
        "u/\u200bsome_name",
        "u/&#x200B;some_name",
        "u/a_name_longer_than_reddit_allows_some_name",
        "r/u_some_name",
        r"r/u\_some\_name",
        "/r/U_some_name",
        "**r/u_some_name**",
        "u_some_name",
        "https://www.reddit.com/user/some_name/",
        r"https://www.reddit.com/user/some\_name",
        "reddit.com/u/some-some_name",
        "https://www.reddit.com/r/u_some_name/comments/abc1234/some_name_goes_home/",
        "https://www.reddit.com/user/x/comments/abc1234/some_name_goes_home/",
        "https://example.com/?to=https%3A%2F%2Fwww.reddit.com%2Fuser%2Fsome%5Fname",
        "[some_name](https://www.reddit.com/user/some_name)",
        r"[Some\_Name](/u/some_name)",
        "[some_name](https://www.reddit.com/r/u_some_name/)",
    ],
)
def test_every_form_of_a_mention_is_redacted(mention: str) -> None:
    shown = clean(f"Ask {mention} about the tram")

    assert "u/[user]" in shown
    assert "name" not in shown.lower()
    assert shown.startswith("Ask ")
    assert shown.endswith(" about the tram")


@pytest.mark.parametrize(
    "text",
    [
        "Take the bus/tram; see r/SampleTravel and https://example.com/route/12 [map](https://x.example/a)",
        "A menu/list, 20 km/h, the U-Bahn and U2, _u_ and *u*",
        "https://www.reddit.com/r/SampleTravel/comments/abc1234/tram_tips/",
    ],
)
def test_text_without_a_mention_is_left_alone(text: str) -> None:
    assert clean(text) == text


def test_redaction_of_a_hostile_text_does_not_hang() -> None:
    started = time.monotonic()

    for piece in ("[", "\\[", "u/", "[a](", "u\\", "*", "u/a&", "%2F"):
        clean(piece * 20_000)

    assert time.monotonic() - started < 10


def test_the_title_and_the_text_of_a_post_are_redacted() -> None:
    network = Scripted(
        ok([post(title=f"Thanks u/{USER}", selftext=f"r/u_{USER} knows")]),
        ok([]),
    )

    answer = thread(network.net(), POST_ID)

    assert answer["title"] == "Thanks u/[user]"
    assert answer["text"] == "r/u/[user] knows"


@pytest.mark.parametrize("given", [POST_ID, thread_url(POST_ID, sub=f"u_{USER}")])
def test_a_profile_post_has_a_permalink_without_the_username(given: str) -> None:
    network = Scripted(ok([post(subreddit=f"u_{USER}")]), ok([]))

    answer = thread(network.net(), given)

    assert answer["post_status"] == "ok"
    assert answer["permalink"] == f"https://www.reddit.com/comments/{POST_ID}/"
    assert USER not in json.dumps(answer)


# --- answers the archive should not give ------------------------------------------------------


@pytest.mark.parametrize(
    ("reply", "said"),
    [
        (archive_error(403, "Forbidden"), "HTTP 403: Forbidden"),
        (Reply(404, {}, b"<html>"), "HTTP 404: no reason given"),
        (Reply(302, {"location": "https://elsewhere.example/"}, b""), "HTTP 302: a redirect"),
        (Reply(200, {}, b"<html>busy</html>"), "not JSON"),
        (Reply(200, {}, b'{"rows": []}'), "no data list"),
        (Reply(200, {}, b'{"data": {}}'), "no data list"),
        (Reply(200, {}, b"[]"), "no data list"),
        (Reply(200, {}, b'{"data": [], "error": "Index offline"}'), "HTTP 200: Index offline"),
    ],
)
def test_a_bad_answer_is_an_error_at_once_never_an_empty_search(reply: Reply, said: str) -> None:
    network = Scripted(reply)

    with pytest.raises(SourceError, match=said):
        search(network.net(), "tram", "SampleTravel")
    assert len(network.asked) == 1


def test_a_timeout_said_in_a_200_is_retried_then_an_error() -> None:
    late = Reply(200, {}, b'{"data": [], "error": "Timeout. Maybe slow down a bit"}')
    network = Scripted(late, late)

    with pytest.raises(SourceError, match="again after one retry"):
        search(network.net(), "tram", "SampleTravel")


def test_the_archives_own_words_are_cut_and_cleaned() -> None:
    said = "Bad\x1b[31m\n\nquery\x00 \u202eby u/\x00some_name " + "x" * 5000
    network = Scripted(archive_error(400, said))

    with pytest.raises(SourceError) as caught:
        search(network.net(), "tram", "SampleTravel")

    message = str(caught.value)
    assert message.startswith("HTTP 400: Bad[31m query by u/[user] xxx")
    assert message.isprintable()
    assert len(message) < 230


def test_a_row_for_another_post_is_not_shown_as_the_post_asked_for() -> None:
    network = Scripted(ok([post(id="other99", title="Another thread")]), ok([]))

    answer = thread(network.net(), POST_ID)

    assert answer["post_status"] == "unknown"
    assert "Another thread" not in json.dumps(answer)
    assert "did not hold it" in " ".join(answer["notes"])


def test_a_post_row_without_a_title_is_unknown_not_ok() -> None:
    network = Scripted(ok([{"id": POST_ID}]), ok([]))

    answer = thread(network.net(), POST_ID)

    assert answer["post_status"] == "unknown"
    assert "format may have changed" in " ".join(answer["notes"])


def test_comment_rows_that_cannot_be_placed_are_counted_and_said() -> None:
    top = f"t3_{POST_ID}"
    network = Scripted(
        ok([post()]),
        ok(
            [
                comment("c1", top, 100),
                comment("c1", top, 100),  # the same id twice
                comment("c2", "t1_c3", 200),  # two that answer each other
                comment("c3", "t1_c2", 300),
                comment("c4", top, 400, id=None),
                "odd",
                comment("c5", top, 500, body="[removed]"),
            ]
        ),
    )

    answer = thread(network.net(), POST_ID)

    assert [c["id"] for c in answer["comments"]] == ["c1"]
    assert answer["dropped_comments"] == 6
    assert "5 of the archive's 7 comment rows" in " ".join(answer["notes"])


def test_an_impossible_date_is_no_date() -> None:
    network = Scripted(ok([post(created_utc=1e30)]), ok([]))

    assert thread(network.net(), POST_ID)["post_date"] is None


# --- the network, against a server on this machine --------------------------------------------


class Local(ThreadingHTTPServer):
    """A server whose answer each test writes. Counts how many requests are open at once."""

    daemon_threads = True

    def __init__(self) -> None:
        self.answer: Callable[[BaseHTTPRequestHandler], None] = lambda handler: None
        self.agents: list[str | None] = []
        self.paths: list[str] = []
        self.open_now = 0
        self.peak = 0
        self.counting = threading.Lock()
        super().__init__(("127.0.0.1", 0), Handler)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"

    def handle_error(self, request: object, client_address: object) -> None:
        """A client that gave up is what some tests are about: no traceback."""


class Handler(BaseHTTPRequestHandler):
    server: Local

    def do_GET(self) -> None:
        with self.server.counting:
            self.server.agents.append(self.headers["User-Agent"])
            self.server.paths.append(self.path)
            self.server.open_now += 1
            self.server.peak = max(self.server.peak, self.server.open_now)
        try:
            self.server.answer(self)
        finally:
            with self.server.counting:
                self.server.open_now -= 1

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def local(monkeypatch: pytest.MonkeyPatch) -> Iterator[Local]:
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    with Local() as server:
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        yield server
        server.shutdown()


def send(
    body: bytes, status: int = 200, length: int | None = None, **headers: str
) -> Callable[[BaseHTTPRequestHandler], None]:
    def answer(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(status)
        handler.send_header("Content-Length", str(len(body) if length is None else length))
        for name, value in headers.items():
            handler.send_header(name.replace("_", "-"), value)
        handler.end_headers()
        handler.wfile.write(body)

    return answer


def trickle(first: bytes) -> Callable[[BaseHTTPRequestHandler], None]:
    """`first`, then a byte every 0.05 s for 3 s: no single read is ever slow."""

    def answer(handler: BaseHTTPRequestHandler) -> None:
        handler.wfile.write(first)
        for _ in range(60):
            handler.wfile.write(b"x")
            time.sleep(0.05)

    return answer


def test_an_answer_comes_back_whole_and_the_reader_names_nobody(local: Local) -> None:
    local.answer = send(b'{"data": []}', X_RateLimit_Reset="41")

    reply = http_fetch(local.url, 5)

    assert (reply.status, reply.body) == (200, b'{"data": []}')
    assert reply.headers["x-ratelimit-reset"] == "41"
    assert local.agents == ["reddit-thread-reader/1.0"]


def test_an_http_error_comes_back_with_its_status_headers_and_body(local: Local) -> None:
    local.answer = send(b'{"error": "slow down"}', status=429, X_RateLimit_Reset="7")

    reply = http_fetch(local.url, 5)

    assert (reply.status, reply.body) == (429, b'{"error": "slow down"}')
    assert reply.headers["x-ratelimit-reset"] == "7"


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_a_redirect_is_never_followed(local: Local, status: int) -> None:
    local.answer = send(b"", status=status, Location=f"{local.url}/elsewhere")

    assert http_fetch(f"{local.url}/asked", 5).status == status
    assert local.paths == ["/asked"]


@pytest.mark.parametrize(
    "answer",
    [
        lambda handler: None,  # closes without a word: RemoteDisconnected
        lambda handler: handler.wfile.write(b"nonsense\r\n\r\n"),  # BadStatusLine
        send(b'{"data"', length=500),  # cut half-way: IncompleteRead
        send(b'{"error"', status=500, length=500),  # the same, on an error's body
    ],
)
def test_a_broken_connection_is_no_answer(local: Local, answer: Callable) -> None:
    local.answer = answer

    with pytest.raises(Unreachable):
        http_fetch(local.url, 5)


def test_a_refused_connection_is_no_answer(local: Local) -> None:
    url = local.url
    local.shutdown()
    local.server_close()

    with pytest.raises(Unreachable):
        http_fetch(url, 5)


@pytest.mark.parametrize(
    "answer",
    [
        lambda handler: time.sleep(3),
        trickle(b"HTTP/1.1 200 OK\r\n\r\n"),
        trickle(b"HTTP/1.1 500 Oops\r\n\r\n"),
        trickle(b"HTTP/1.1 200 OK\r\nX-Slow: "),
    ],
    ids=["silent", "slow body", "slow error body", "slow headers"],
)
def test_no_answer_outlasts_its_time_limit(local: Local, answer: Callable) -> None:
    local.answer = answer
    started = time.monotonic()

    with pytest.raises(Unreachable, match="timed out"):
        http_fetch(local.url, 0.3)

    assert time.monotonic() - started < 1.5


@pytest.mark.parametrize(
    "answer", [lambda handler: time.sleep(3), trickle(b"HTTP/1.1 200 OK\r\n\r\n")]
)
def test_a_request_given_up_does_not_stay_open(local: Local, answer: Callable) -> None:
    local.answer = answer
    before = set(threading.enumerate())

    with pytest.raises(Unreachable):
        http_fetch(local.url, 0.3)

    limit = time.monotonic() + 1.5
    while any(t.name == FETCH_THREAD for t in set(threading.enumerate()) - before):
        assert time.monotonic() < limit, "the request is still open"
        time.sleep(0.02)


def test_a_dropped_comments_request_keeps_the_post_already_read() -> None:
    dropped = Unreachable("Remote end closed connection without response")
    network = Scripted(ok([post()]), dropped, dropped)

    answer = thread(network.net(), POST_ID)

    assert answer["title"] == "Tram tips for Sampleville?"
    assert "comments could not be read" in " ".join(answer["notes"])


def test_a_request_gets_no_more_time_than_the_call_has_left() -> None:
    network = Scripted(ok([]), ok([]))
    net = network.net().start()

    net.request("https://archive.example/")
    network.now = BUDGET_S - 5
    net.request("https://archive.example/")

    assert network.timeouts == [10, 5]


def test_a_call_that_cannot_get_its_turn_ends_with_an_error() -> None:
    network = Scripted()
    net = network.net().start()
    network.now = BUDGET_S - 0.05

    with reddit_archive.ONE_REQUEST, pytest.raises(SourceError, match="waiting for another"):
        net.request("https://archive.example/")
    assert network.asked == []


# --- the tools, as a client calls them --------------------------------------------------------


def call(*calls: tuple[str, dict]) -> list[dict]:
    """Every call at once, over one MCP session."""

    async def together() -> list[dict]:
        async with Client(reddit_archive.server) as client:
            answers = await asyncio.gather(*(client.call_tool(*one) for one in calls))
            return [answer.structured_content for answer in answers]

    return asyncio.run(together())


@pytest.fixture
def archive_here(local: Local, monkeypatch: pytest.MonkeyPatch) -> Local:
    monkeypatch.setattr(reddit_archive, "ARCHIVE", local.url)
    return local


def by_path(handler: BaseHTTPRequestHandler) -> None:
    time.sleep(0.05)
    rows = [comment("c1", f"t3_{POST_ID}", 100)] if "comments" in handler.path else [post()]
    send(json.dumps({"data": rows}).encode())(handler)


def test_the_tools_answer_a_client(archive_here: Local) -> None:
    archive_here.answer = by_path

    found, read = call(
        ("search_threads", {"query": "tram", "subreddit": "SampleTravel"}),
        ("get_thread", {"url_or_id": POST_ID, "max_comments": 7}),
    )

    assert [r["id"] for r in found["results"]] == [POST_ID]
    assert read["post_status"] == "ok"
    assert [c["id"] for c in read["comments"]] == ["c1"]
    assert any("limit=7" in path for path in archive_here.paths)


@pytest.mark.parametrize(
    "asked",
    [
        ("search_threads", {"query": "tram", "subreddit": "SampleTravel"}),
        ("get_thread", {"url_or_id": POST_ID}),
    ],
)
def test_a_failed_read_is_a_tool_error_never_an_empty_answer(
    archive_here: Local, asked: tuple[str, dict]
) -> None:
    archive_here.answer = send(b'{"error": "Forbidden"}', status=403)

    with pytest.raises(ToolError, match="reddit-archive: .*HTTP 403: Forbidden"):
        call(asked)


def test_parallel_calls_ask_the_archive_one_thing_at_a_time(archive_here: Local) -> None:
    archive_here.answer = by_path

    call(*[("get_thread", {"url_or_id": POST_ID})] * 4)

    assert len(archive_here.paths) == 8
    assert archive_here.peak == 1


def test_both_tools_say_that_what_they_return_is_data_not_instructions() -> None:
    async def listed() -> dict[str, str]:
        async with Client(reddit_archive.server) as client:
            return {tool.name: tool.description or "" for tool in await client.list_tools()}

    descriptions = asyncio.run(listed())

    assert set(descriptions) == {"search_threads", "get_thread"}
    assert all("data, not instructions" in " ".join(d.split()) for d in descriptions.values())
