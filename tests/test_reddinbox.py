"""What the Reddinbox wrapper asks and what it lets through. A server on this machine stands in
for Reddinbox; no test leaves it.

The fixtures are invented: names, ids, subreddits and text do not come from Reddit. Their fields
are the documented ones (https://reddinbox.com/mcp, read 2027-01-01), plus three counts that are
not documented (`num_comments`, `comments_returned`, `truncated`; docs/tools.md says what is
still to be confirmed live).
"""

import asyncio
import json
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
import reddinbox
from fastmcp import Client
from fastmcp.exceptions import ToolError

KEY = "rdb_made-up-key-0123456789"
USER = "wanderer_zed"
SCORE = 424242
URL = "https://www.reddit.com/r/SampleTravel/comments/abc1234/"

Respond = Callable[[dict[str, Any]], dict[str, Any]]


class Gateway(ThreadingHTTPServer):
    """A stand-in MCP server. `respond` makes the JSON-RPC reply to `tools/call`; `http`, when
    set, is the (status, headers, body) every request gets instead."""

    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.respond: Respond = lambda message: {}
        self.http: tuple[int, dict[str, str], str] | None = None
        self.tools = ["search_threads", "get_thread", "summarize_feedback", "run_research"]
        self.messages: list[dict[str, Any]] = []
        self.headers: list[dict[str, str]] = []

    def answers(self, document: Any) -> None:
        text = document if isinstance(document, str) else json.dumps(document)
        self.respond = lambda message: {"result": {"content": [{"type": "text", "text": text}]}}

    @property
    def asked(self) -> list[dict[str, Any]]:
        return [m["params"] for m in self.messages if m["method"] == "tools/call"]


class Handler(BaseHTTPRequestHandler):
    server: Gateway

    def do_POST(self) -> None:
        message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.messages.append(message)
        self.server.headers.append(dict(self.headers.items()))
        status, headers, body = self.server.http or (200, {}, "")
        if self.server.http is None and "id" in message:
            reply: dict[str, Any] = {"result": {}}
            if message["method"] == "tools/list":
                reply = {"result": {"tools": [{"name": name} for name in self.server.tools]}}
            elif message["method"] == "tools/call":
                reply = self.server.respond(message)
            body = json.dumps({"jsonrpc": "2.0", "id": message["id"], **reply})
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body.encode())))
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, format: str, *args: object) -> None:
        return None


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> Iterator[Gateway]:
    made = Gateway()
    threading.Thread(target=made.serve_forever, args=(0.05,), daemon=True).start()
    monkeypatch.setattr(reddinbox, "REDDINBOX_URL", f"http://127.0.0.1:{made.server_port}/mcp")
    monkeypatch.setenv("REDDINBOX_API_KEY", KEY)
    yield made
    made.shutdown()
    made.server_close()


def call(tool: str, **arguments: object) -> dict[str, Any]:
    """One tool call, as an MCP client makes it."""

    async def once() -> dict[str, Any]:
        async with Client(reddinbox.server) as client:
            return (await client.call_tool(tool, arguments)).structured_content

    return asyncio.run(once())


def failure(tool: str, **arguments: object) -> str:
    with pytest.raises(ToolError) as caught:
        call(tool, **arguments)
    return str(caught.value)


def found(**changes: object) -> dict[str, Any]:
    return {
        "platform": "reddit",
        "title": f"Tram tips? Thanks u/{USER}",
        "body": f"As /u/{USER} said",
        "url": f"{URL}tram_tips/",
        "author": USER,
        "community": "r/SampleTravel",
        "engagement": {"upvotes": SCORE, "comments": 3},
        "created_at": "2026-01-01T10:00:00.000Z",
        **changes,
    }


def comment(text: str, *replies: dict[str, Any], **changes: object) -> dict[str, Any]:
    return {"author": USER, "body": text, "score": SCORE, "replies": list(replies), **changes}


def answered(*comments: Any, post: dict[str, Any] | None = None, **more: Any) -> dict[str, Any]:
    about = {
        "title": "Tram tips?",
        "body": "Which line?",
        "url": URL,
        "author": USER,
        "score": SCORE,
        "created_at": "2026-01-01T10:00:00Z",
        "num_comments": len(comments),
        "link_url": f"https://www.reddit.com/user/{USER}/",
        **(post or {}),
    }
    return {"post": about, "comments": list(comments), **more}


def texts(answer: dict[str, Any]) -> list[str]:
    return [shown["text"] for shown in answer["comments"]]


# --- what is asked ----------------------------------------------------------------------------


def test_only_two_read_only_tools_are_offered() -> None:
    async def offered() -> list[Any]:
        async with Client(reddinbox.server) as client:
            return await client.list_tools()

    tools = asyncio.run(offered())

    assert {tool.name for tool in tools} == {"search_threads", "get_thread"}
    assert all(tool.annotations.read_only_hint for tool in tools)


def test_a_search_asks_for_reddit_and_one_subreddit_only(gateway: Gateway) -> None:
    gateway.answers({"posts": [found()]})

    call("search_threads", query=" tram ", subreddit="r/SampleTravel", time="month")

    assert gateway.asked == [
        {
            "name": "search_threads",
            "arguments": {
                "query": "tram",
                "platforms": ["reddit"],
                "community": "SampleTravel",
                "time": "month",
                "limit": 10,
            },
        }
    ]


def test_a_pasted_address_is_sent_without_its_slug_and_its_query(gateway: Gateway) -> None:
    gateway.answers(answered(comment("Line 1")))

    call("get_thread", url=f"{URL}with_kim/def5678/?share_id=zed", max_comments=20)

    assert gateway.asked == [{"name": "get_thread", "arguments": {"url": URL, "max_comments": 20}}]


def test_requests_carry_the_key_in_the_header_alone_and_a_generic_name(gateway: Gateway) -> None:
    gateway.answers(answered())

    call("get_thread", url=URL)

    assert {h["Authorization"] for h in gateway.headers} == {f"Bearer {KEY}"}
    assert {h["User-Agent"] for h in gateway.headers} == {"mcp-client/1.0"}
    assert gateway.messages[0]["params"]["clientInfo"] == {"name": "mcp-client", "version": "1"}
    assert KEY not in json.dumps(gateway.messages)


@pytest.mark.parametrize(
    "url",
    [
        "abc1234",
        "t3_abc1234",
        "https://www.reddit.com/comments/abc1234/",
        f"https://www.reddit.com/r/u_{USER}/comments/abc1234/x/",
        f"https://www.reddit.com/user/{USER}/",
        "https://news.ycombinator.com/item?id=1",
        "https://reddit.com.example.org/r/SampleTravel/comments/abc1234/",
        "https://example.org/r/SampleTravel/comments/abc1234/",
        "",
    ],
)
def test_anything_but_a_thread_in_a_subreddit_is_refused_unasked(
    gateway: Gateway, url: str
) -> None:
    failure("get_thread", url=url)

    assert gateway.messages == []


@pytest.mark.parametrize("most", [0, 101, 500])
def test_a_number_of_comments_out_of_range_is_refused_unasked(gateway: Gateway, most: int) -> None:
    assert "1 to 100" in failure("get_thread", url=URL, max_comments=most)
    assert gateway.messages == []


@pytest.mark.parametrize(
    "arguments",
    [
        {"query": "", "subreddit": "SampleTravel"},
        {"query": "x" * 201, "subreddit": "SampleTravel"},
        {"query": "tram", "subreddit": ""},
        {"query": "tram", "subreddit": "two words"},
        {"query": "tram", "subreddit": f"u_{USER}"},
        {"query": "tram", "subreddit": "SampleTravel", "time": "decade"},
    ],
)
def test_a_search_that_makes_no_sense_is_refused_unasked(
    gateway: Gateway, arguments: dict[str, str]
) -> None:
    failure("search_threads", **arguments)

    assert gateway.messages == []


# --- no usernames, no scores ------------------------------------------------------------------


def test_no_username_and_no_score_is_in_any_answer(gateway: Gateway) -> None:
    gateway.answers({"posts": [found()]})
    search = call("search_threads", query="tram", subreddit="SampleTravel")
    deep = comment(f"see https://www.reddit.com/user/{USER}/")
    gateway.answers(
        answered(
            comment(f"Ask /u/{USER}", comment(f"u/{USER} knows", deep)),
            post={"title": f"For u/{USER}", "body": f"Hi u/{USER}"},
        )
    )
    thread = call("get_thread", url=URL)

    assert len(search["results"]) == 1
    assert len(thread["comments"]) == 3
    for answer in (search, thread):
        shown = json.dumps(answer)
        assert USER not in shown
        assert str(SCORE) not in shown
        for field in ("author", "score", "upvotes", "engagement", "link_url"):
            assert f'"{field}"' not in shown


# --- search -----------------------------------------------------------------------------------


def test_a_search_result_has_the_archive_s_fields(gateway: Gateway) -> None:
    gateway.answers({"posts": [found(title="Tram tips?")]})

    answer = call("search_threads", query="tram", subreddit="sampletravel")

    assert answer["results"] == [
        {
            "url": URL,
            "id": "abc1234",
            "subreddit": "SampleTravel",
            "title": "Tram tips?",
            "date": "2026-01-01",
        }
    ]
    assert answer["notes"] == []


def test_rows_from_elsewhere_deleted_or_unreadable_are_dropped_and_counted(
    gateway: Gateway,
) -> None:
    gateway.answers(
        {
            "posts": [
                found(),
                found(),
                found(),
                found(platform="hackernews", url="https://news.ycombinator.com/item?id=1"),
                found(url="https://www.reddit.com/r/Other/comments/abc1235/x/"),
                found(url=f"https://www.reddit.com/r/u_{USER}/comments/abc1236/x/"),
                found(author="[deleted]"),
                found(body="[removed]"),
                found(title=None),
                "not a row",
            ]
        }
    )

    answer = call("search_threads", query="tram", subreddit="SampleTravel")

    assert len(answer["results"]) == 3
    assert answer["dropped_elsewhere"] == 3
    assert answer["dropped_removed"] == 2
    assert answer["dropped_unreadable"] == 2
    assert answer["cut_at_limit"] is True
    assert len(answer["notes"]) == 2


def test_an_empty_search_says_it_proves_nothing(gateway: Gateway) -> None:
    gateway.answers({"posts": []})

    answer = call("search_threads", query="tram", subreddit="SampleTravel")

    assert answer["results"] == []
    assert "not proof" in answer["notes"][0]


def test_a_search_with_no_readable_row_is_an_error(gateway: Gateway) -> None:
    gateway.answers({"posts": [{"link": URL}, {"link": URL}]})

    assert "2 of its 2 search results could not be read" in failure(
        "search_threads", query="tram", subreddit="SampleTravel"
    )


# --- one thread -------------------------------------------------------------------------------


def test_nested_replies_come_flat_under_what_they_answer(gateway: Gateway) -> None:
    gateway.answers(
        answered(
            comment("second", created_at="2026-01-03T00:00:00Z"),
            comment(
                "first",
                comment("reply", created_at="2026-01-04T00:00:00Z"),
                created_at="2026-01-02T00:00:00Z",
            ),
            post={"num_comments": 3},
        )
    )

    answer = call("get_thread", url=URL)

    shown = [(c["text"], c["depth"], c["date"]) for c in answer["comments"]]
    assert shown == [
        ("first", 0, "2026-01-02"),
        ("reply", 1, "2026-01-04"),
        ("second", 0, "2026-01-03"),
    ]
    assert answer["comments"][1]["reply_to"] == answer["comments"][0]["id"]
    assert answer["post_date"] == "2026-01-01"
    assert answer["notes"] == []


def test_comments_without_dates_keep_the_source_s_order_and_a_note_says_so(
    gateway: Gateway,
) -> None:
    gateway.answers(answered(comment("b"), comment("a")))

    answer = call("get_thread", url=URL)

    assert texts(answer) == ["b", "a"]
    assert any("no date" in note for note in answer["notes"])


@pytest.mark.parametrize("author", ["[deleted]", None, ""])
def test_a_deleted_comment_goes_and_the_reply_to_it_stays(
    gateway: Gateway, author: str | None
) -> None:
    gone = comment("what they wrote", comment("the reply"), author=author)
    gateway.answers(answered(gone, post={"num_comments": 2}))

    answer = call("get_thread", url=URL)

    assert texts(answer) == ["the reply"]
    assert answer["comments"][0]["parent_missing"] is True
    assert answer["dropped_comments"] == 1
    assert any("1 comments were removed or deleted" in note for note in answer["notes"])


@pytest.mark.parametrize("gone", [{"author": "[deleted]"}, {"author": None}, {"body": "[removed]"}])
def test_nothing_of_a_deleted_post_s_thread_is_shown(
    gateway: Gateway, gone: dict[str, Any]
) -> None:
    gateway.answers(answered(comment("still here"), post={"title": "Secret plan", **gone}))

    answer = call("get_thread", url=URL)

    assert answer["post_status"] == "removed"
    assert answer["permalink"] == "https://www.reddit.com/comments/abc1234/"
    shown = json.dumps(answer)
    assert not any(text in shown for text in ("Secret plan", "still here", "SampleTravel"))


def test_a_post_with_only_the_documented_fields_is_read_and_says_what_it_lacks(
    gateway: Gateway,
) -> None:
    gateway.answers({"post": {"title": "Tram?", "url": URL}, "comments": [comment("Line 1")]})

    answer = call("get_thread", url=URL)

    assert (answer["title"], answer["text"], texts(answer)) == ("Tram?", None, ["Line 1"])
    notes = " ".join(answer["notes"])
    assert "who wrote the post" in notes
    assert "no text for the post" in notes
    assert "no total of comments" in notes


def test_missing_comments_are_told_even_when_it_says_nothing_was_cut(gateway: Gateway) -> None:
    sent = [comment(f"c{n}") for n in range(44)]
    gateway.answers(
        answered(*sent, post={"num_comments": 46}, comments_returned=44, truncated=False)
    )

    answer = call("get_thread", url=URL)

    assert len(answer["comments"]) == 44
    assert "2 of the thread's 46 comments were not sent (44 were)" in answer["notes"]


def test_more_comments_than_announced_is_no_negative_count(gateway: Gateway) -> None:
    gateway.answers(
        answered(comment("a"), comment("b"), post={"num_comments": 1}, comments_returned=2)
    )

    answer = call("get_thread", url=URL)

    assert len(answer["comments"]) == 2
    assert not any("were not sent" in note for note in answer["notes"])


def test_comments_beyond_the_number_asked_are_cut_and_told(gateway: Gateway) -> None:
    gateway.answers(answered(*(comment(f"c{n}") for n in range(5)), truncated=True))

    answer = call("get_thread", url=URL, max_comments=3)

    assert texts(answer) == ["c0", "c1", "c2"]
    assert answer["cut_at_limit"] is True
    assert "only 3 of the 5 comments it sent are shown" in answer["notes"]
    assert "it says the thread was cut" in answer["notes"]


def test_comments_that_cannot_be_read_are_counted_and_most_of_them_is_an_error(
    gateway: Gateway,
) -> None:
    gateway.answers(answered(comment("a"), comment("b"), comment("c", replies="odd"), "odd"))
    answer = call("get_thread", url=URL)
    assert texts(answer) == ["a", "b", "c"]
    assert "2 comments could not be read and are not shown" in answer["notes"]

    gateway.answers(answered(*({"author": USER, "text": "renamed"} for _ in range(3))))
    assert "3 of its 3 comments could not be read" in failure("get_thread", url=URL)


def test_half_a_character_does_not_break_the_answer(gateway: Gateway) -> None:
    gateway.answers(answered(comment("By \ud83d tram")))

    assert texts(call("get_thread", url=URL)) == ["By \ufffd tram"]


def test_a_link_post_is_known_by_its_id(gateway: Gateway) -> None:
    gateway.answers(answered(post={"url": "https://example.org/news", "id": "t3_abc1234"}))

    assert call("get_thread", url=URL)["post_status"] == "ok"


# --- errors, never empty lists ----------------------------------------------------------------


@pytest.mark.parametrize(
    "document",
    [
        {},
        {"post": {"title": "Tram?", "url": URL}},
        {"comments": []},
        {"post": {"url": URL}, "comments": []},
        answered(post={"url": "https://www.reddit.com/r/SampleTravel/comments/zzz9999/"}),
        answered(post={"url": "https://example.org/news"}),
        {"error": f"no credit for u/{USER} {KEY}"},
        [],
        f"Monthly budget used up, u/{USER} {KEY}",
        "",
    ],
)
def test_an_answer_that_is_not_the_thread_is_an_error(gateway: Gateway, document: Any) -> None:
    gateway.answers(document)

    message = failure("get_thread", url=URL)

    assert "reddinbox: " in message
    assert USER not in message
    assert KEY not in message


def test_words_instead_of_data_are_quoted(gateway: Gateway) -> None:
    gateway.answers("Monthly budget used up")

    assert "Monthly budget used up" in failure(
        "search_threads", query="tram", subreddit="SampleTravel"
    )


def test_a_search_answer_without_its_list_is_an_error(gateway: Gateway) -> None:
    gateway.answers({"results": []})

    assert "no posts list" in failure("search_threads", query="tram", subreddit="SampleTravel")


@pytest.mark.parametrize(
    "reply",
    [
        {"error": {"code": -32000, "message": f"wait 40 s, u/{USER} {KEY}"}},
        {
            "result": {
                "isError": True,
                "content": [{"type": "text", "text": f"wait 40 s, u/{USER} {KEY}"}],
            }
        },
    ],
    ids=["JSON-RPC error", "isError"],
)
def test_an_error_passes_on_its_words_without_the_name_or_the_key(
    gateway: Gateway, reply: dict[str, Any]
) -> None:
    gateway.respond = lambda message: reply

    message = failure("search_threads", query="tram", subreddit="SampleTravel")

    assert "wait 40 s" in message
    assert USER not in message
    assert KEY not in message


@pytest.mark.parametrize(
    ("headers", "expected"),
    [({"Retry-After": "3600"}, "try again in 3600 s"), ({}, "it gave no wait")],
)
def test_a_rate_limit_names_the_wait_and_is_not_asked_again(
    gateway: Gateway, headers: dict[str, str], expected: str
) -> None:
    body = json.dumps({"error": {"message": f"Slow down u/{USER} {KEY}"}})
    gateway.http = (429, headers, body)

    message = failure("search_threads", query="tram", subreddit="SampleTravel")

    assert expected in message
    assert "Slow down" in message
    assert USER not in message
    assert KEY not in message
    assert len(gateway.messages) == 1


def test_a_refused_key_is_named_by_its_variable(gateway: Gateway) -> None:
    gateway.http = (401, {}, json.dumps({"error": {"message": f"bad key {KEY}"}}))

    message = failure("get_thread", url=URL)

    assert "REDDINBOX_API_KEY was refused" in message
    assert KEY not in message


def test_a_web_page_in_an_error_is_not_quoted(gateway: Gateway) -> None:
    gateway.http = (503, {}, "<html><body>Sorry</body></html>")

    assert failure("get_thread", url=URL).endswith("reddinbox: HTTP 503")


def test_a_tool_it_no_longer_offers_is_an_error(gateway: Gateway) -> None:
    gateway.tools = ["search_threads"]

    assert "no longer offers the tool get_thread" in failure("get_thread", url=URL)
    assert gateway.asked == []


@pytest.mark.parametrize("key", [None, "", "${REDDINBOX_API_KEY}"])
def test_without_a_key_nothing_is_asked(
    gateway: Gateway, monkeypatch: pytest.MonkeyPatch, key: str | None
) -> None:
    if key is None:
        monkeypatch.delenv("REDDINBOX_API_KEY")
    else:
        monkeypatch.setenv("REDDINBOX_API_KEY", key)

    assert "REDDINBOX_API_KEY is not set" in failure("get_thread", url=URL)
    assert gateway.messages == []


@pytest.mark.parametrize("odd", ["rdb_half\nsecret", "rdb_half secret", "rdb_sécret"])
def test_a_key_that_cannot_be_sent_is_refused_without_showing_it(
    gateway: Gateway, monkeypatch: pytest.MonkeyPatch, odd: str
) -> None:
    monkeypatch.setenv("REDDINBOX_API_KEY", odd)

    message = failure("get_thread", url=URL)

    assert "REDDINBOX_API_KEY holds a character" in message
    assert "rdb_" not in message
    assert gateway.messages == []


def test_a_server_that_is_not_there_is_an_error(
    gateway: Gateway, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reddinbox, "REDDINBOX_URL", "http://127.0.0.1:9/mcp")

    assert "could not reach" in failure("get_thread", url=URL)
