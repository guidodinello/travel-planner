"""What the Reddit archive reader returns. Every answer is stubbed: no test reaches a network.

The fixtures are invented: names, ids, subreddits and text do not come from Reddit.
"""

import json
import urllib.parse

import pytest
from reddit_archive import (
    ARCHIVE,
    DDG,
    Net,
    Reply,
    SourceError,
    Unreachable,
    archive,
    parse_thread,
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
        self.slept: list[float] = []
        self.now = 0.0

    def fetch(self, url: str, data: bytes | None, timeout: float) -> Reply:
        self.asked.append(url if data is None else f"{url} {data.decode()}")
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds

    def net(self) -> Net:
        return Net(fetch=self.fetch, sleep=self.sleep, clock=lambda: self.now)


def ok(rows: list[dict]) -> Reply:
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


def ddg_page(*links: tuple[str, str]) -> Reply:
    rows = "".join(
        f'<a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg='
        f'{urllib.parse.quote(url, safe="")}&amp;rut=x">{title}</a>'
        for url, title in links
    )
    return Reply(200, {}, f"<html><body>{rows}</body></html>".encode())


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
        {"author": "[deleted]"},
    ],
)
def test_a_removed_or_deleted_post_shows_nothing_and_its_comments_are_not_asked_for(
    gone: dict,
) -> None:
    network = Scripted(ok([post(**gone)]))

    answer = thread(network.net(), POST_ID)

    assert answer["post_status"] == "removed"
    assert answer["title"] is None
    assert answer["text"] is None
    assert answer["comments"] is None
    assert len(network.asked) == 1


@pytest.mark.parametrize(
    "gone",
    [
        {"body": "[removed]"},
        {"body": "[deleted]"},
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


def test_a_short_rate_limit_is_waited_out_once() -> None:
    limited = archive_error(429, "Too many requests", {"x-ratelimit-reset": "12"})
    network = Scripted(limited, ok([post()]), ok([]))

    thread(network.net(), POST_ID)

    assert network.slept == [12.0]


def test_a_long_rate_limit_is_an_error_naming_the_wait() -> None:
    network = Scripted(archive_error(429, "Too many requests", {"x-ratelimit-reset": "300"}))

    with pytest.raises(SourceError, match="rate-limited, try again in 300 s"):
        archive(network.net().start(), "posts/ids", {"ids": POST_ID})
    assert network.slept == []


def test_the_reset_header_on_a_good_answer_causes_no_wait() -> None:
    network = Scripted(ok([post()]), ok([]))

    thread(network.net(), POST_ID)

    assert network.slept == []


# --- search -----------------------------------------------------------------------------------


def test_search_returns_relevant_threads_dated_and_checked_by_the_archive() -> None:
    network = Scripted(
        ddg_page(
            (thread_url(POST_ID), "Tram tips for Sampleville? : r/SampleTravel"),
            ("https://www.reddit.com/r/SampleTravel/", "r/SampleTravel"),
            (thread_url("zzz9999", "OtherSub", "cat_pictures"), "Cute cats"),
        ),
        ok([post()]),
    )

    answer = search(network.net(), "Sampleville tram tips")

    assert answer["results"] == [
        {
            "url": thread_url(POST_ID, slug="").rstrip("/") + "/",
            "id": POST_ID,
            "subreddit": "SampleTravel",
            "title": "Tram tips for Sampleville?",
            "date": "2026-01-01",
            "found_by": "duckduckgo",
            "removal_checked": True,
        }
    ]
    assert network.asked[0] == f"{DDG} " + urllib.parse.urlencode(
        {"q": "site:reddit.com Sampleville tram tips"}
    )
    assert network.asked[1] == f"{ARCHIVE}/posts/ids?ids={POST_ID}"
    assert "1 links dropped as unrelated" in " ".join(answer["notes"])


def test_words_match_without_accents_or_case_and_short_words_count() -> None:
    network = Scripted(
        ddg_page((thread_url(POST_ID, slug="ztl_zones"), "Zona ZTL in São Paulo")),
        ok([post(title="Zona ZTL in São Paulo")]),
    )

    answer = search(network.net(), "sao paulo ztl")

    assert [r["id"] for r in answer["results"]] == [POST_ID]


def test_a_query_with_no_word_of_three_letters_is_not_filtered_and_says_so() -> None:
    network = Scripted(ddg_page((thread_url(POST_ID), "Anything")), ok([post()]))

    answer = search(network.net(), "a b")

    assert [r["id"] for r in answer["results"]] == [POST_ID]
    assert "not filtered by word" in " ".join(answer["notes"])


def test_an_all_unrelated_page_is_an_honest_no_relevant_threads() -> None:
    network = Scripted(ddg_page((thread_url("zzz9999", "OtherSub", "cats"), "Cute cats")))

    answer = search(network.net(), "Sampleville tram")

    assert answer["results"] == []
    assert "no relevant threads" in answer["notes"]


def test_a_thread_from_another_subreddit_than_asked_is_dropped() -> None:
    network = Scripted(ddg_page((thread_url(POST_ID, "OtherSub"), "Sampleville tram")))

    answer = search(network.net(), "Sampleville tram", subreddit="SampleTravel")

    assert answer["results"] == []
    assert "site%3Areddit.com%2Fr%2FSampleTravel" in network.asked[0]


@pytest.mark.parametrize("gone", [{"selftext": "[removed]"}, {"over_18": True}])
def test_removed_and_adult_threads_are_dropped_from_a_search(gone: dict) -> None:
    network = Scripted(ddg_page((thread_url(POST_ID), "Sampleville tram")), ok([post(**gone)]))

    answer = search(network.net(), "Sampleville tram")

    assert answer["results"] == []
    assert answer["dropped_removed_or_adult"] == 1


def test_a_failed_archive_check_keeps_results_marked_unchecked() -> None:
    timeout = archive_error(422, "Timeout. Maybe slow down a bit")
    network = Scripted(ddg_page((thread_url(POST_ID), "Sampleville tram")), timeout, timeout)

    answer = search(network.net(), "Sampleville tram")

    assert answer["results"][0]["removal_checked"] is False
    assert answer["results"][0]["date"] is None
    assert "read a thread with get_thread before citing it" in " ".join(answer["notes"])


@pytest.mark.parametrize(
    "refusal",
    [
        Reply(202, {}, b"<html>please wait</html>"),
        Reply(200, {}, b'<html><div class="anomaly-modal">are you human</div></html>'),
        Unreachable("timed out"),
        Reply(200, {}, b"<html>a page with no result list</html>"),
    ],
)
def test_a_duckduckgo_refusal_falls_back_to_the_archive_search_once(
    refusal: Reply | Exception,
) -> None:
    network = Scripted(refusal, ok([post()]))

    answer = search(network.net(), "Sampleville tram", subreddit="SampleTravel")

    assert [r["found_by"] for r in answer["results"]] == ["archive"]
    assert sum(url.startswith(DDG) for url in network.asked) == 1
    assert network.asked[1].startswith(f"{ARCHIVE}/posts/search?subreddit=SampleTravel&query=")
    assert network.slept == []


def test_a_duckduckgo_refusal_without_a_subreddit_is_an_error_saying_why() -> None:
    network = Scripted(Reply(202, {}, b"<html>please wait</html>"))

    with pytest.raises(SourceError, match="needs a subreddit"):
        search(network.net(), "Sampleville tram")
    assert len(network.asked) == 1


def test_when_both_discovery_paths_fail_the_error_names_both() -> None:
    timeout = archive_error(422, "Timeout. Maybe slow down a bit")
    network = Scripted(Reply(202, {}, b"<html>please wait</html>"), timeout, timeout)

    with pytest.raises(SourceError, match=r"DuckDuckGo refused \(HTTP 202\).*archive.*Timeout"):
        search(network.net(), "Sampleville tram", subreddit="SampleTravel")


def test_no_username_and_no_score_get_out_of_a_search() -> None:
    network = Scripted(
        ddg_page((thread_url(POST_ID), f"Sampleville tram, asked by u/{USER}")),
        ok([post(title=f"Sampleville tram, asked by u/{USER}")]),
    )

    shown = json.dumps(search(network.net(), "Sampleville tram"))

    assert USER not in shown
    assert str(SCORE) not in shown
    assert '"score"' not in shown


@pytest.mark.parametrize(("query", "sub"), [("", None), ("x" * 201, None), ("tram", "bad/sub")])
def test_bad_search_input_is_refused_before_any_request(query: str, sub: str | None) -> None:
    network = Scripted()

    with pytest.raises(ValueError):
        search(network.net(), query, sub)
    assert network.asked == []
