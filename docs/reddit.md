# Reddit as a source: access, options and the decision

This file records the investigation behind `docs/tools.md`, "Reddit through `tavily`", and the
`reddit-mcp-buddy` and `reddit-keyless-mcp` rows under "Failing or dropped". The registry keeps
the status; this file keeps the evidence and the options, so nobody repeats the work.

**Status, 2026-12-16:** `reddit-archive` is wired (`scripts/reddit_archive.py`). It reads
Reddit threads from Arctic Shift, an independent archive, not from Reddit. The owner has no
Reddit app that had API access before Reddit closed new requests, so the official API is not
available; the owner approved the archive route the same day (see "Decision").

- Wired: `get_thread` (a post and up to 100 comments, by thread URL or post id) and
  `search_threads` (the archive's keyword search in one subreddit, which is required).
  On 2026-12-16 `get_thread` worked (smoke case passed; a later run read 5 comments in 32 s,
  one retry included) and `search_threads` failed: the archive answered 422 "Timeout. Maybe
  slow down a bit" to every keyword search tried that day. On 2026-12-27 one more search
  failed (HTTP 500, "Technical difficulties", the archive was down): no live keyword search has
  worked yet.
- Not used: DuckDuckGo. It was the first discovery path and was removed the same day (see
  "Decision").
- Also wired since 2027-01-01, by the owner's decision: `reddinbox` (`scripts/reddinbox.py`), in
  front of Reddinbox, a third-party gateway. It is the second source, for when the archive does
  not answer. Its status is in [tools.md](tools.md).
- Not wired: live Reddit, the official API, Devvit, PullPush, any other paid scraper or
  gateway, any proxy.
- What it cannot catch: content deleted or removed on Reddit **after the archive last looked
  at it**. The archive reads a post when it is made and again about 36 hours later
  (`retrieved_on`, `_meta.retrieved_2nd_on`); a deletion after that is not in the archive, so
  the reader still shows that text. Everything the archive does mark as removed or deleted is
  dropped.
- The archive may stop when Reddit ends public API access in March 2027.

## Why Reddit blocks, and why it is not the User-Agent

Reddit's Data API wiki (updated 2026-05-11) requires OAuth for every client and says: "Traffic
not using OAuth or login credentials will be blocked, and the default rate limit will not
apply." It also says its robots.txt is for search engines, not Data API users, and that a client
must delete content that has been deleted from Reddit (it recommends keeping stored user data
no longer than 48 hours).

The block got harder in the second half of 2026, and Reddit gives the reason in its own
changelog: moving API apps to the Developer Platform is "part of efforts to reduce scraping and
automated abuse" ([changelog, 2026-10-08](https://support.reddithelp.com/hc/en-us/articles/54353370049684-Changelog-October-8-2026)).

| Date | What happened |
|---|---|
| 2026-10-31 | Reddit stopped accepting new requests for public API access. |
| 2026-11-13 | RSS feeds ended. The changelog says there is "no replacement" for feeds outside a moderated community. |
| 2026-11-30 | Registration closed for the migration bounty. |
| 2027-01-12 | Reddit starts removing API access from apps and users that have not registered at `developers.reddit.com/app-registration`. |
| March 2027 | Remaining public API access ends. |

The replacement is the Developer Platform (Devvit). A Devvit app gets Reddit access through
the `reddit` permission without an app id or key, and "External Endpoints" let an external
service call into the app with a managed token. That is the only official route that survives
March 2027, but it is limited-access (request form), needs a Devvit app deployed and installed
on a subreddit or user profile, and is built for community apps, not for a personal reader.

## What is reachable from this machine (2026-12-16)

All tests used an honest User-Agent naming this project, no login and no proxy.

| Request | Result | Reading |
|---|---|---|
| `GET https://www.reddit.com/r/ItalyTravel/top.json?limit=3` | 403, HTML block page | anonymous JSON is closed |
| `GET https://api.reddit.com/r/ItalyTravel/top?limit=3` | 403 | same |
| `GET https://old.reddit.com/r/ItalyTravel/top.json?limit=3` | 302 | redirect, no JSON |
| `GET https://www.reddit.com/r/ItalyTravel/.rss` | 404 | RSS is gone |
| `GET https://www.reddit.com/r/ItalyTravel/top/.rss` | 429 | rate-limited, not a feed |
| `POST https://www.reddit.com/api/v1/access_token` with a fake client id and secret | 401 `{"message":"Unauthorized","error":401}` | the OAuth endpoint is reachable; a valid approved app is the missing piece |
| `GET https://arctic-shift.photon-reddit.com/api/posts/search?subreddit=ItalyTravel&limit=2` | 200, real posts, newest 2026-12-15 | independent archive, no key, current |
| `GET .../api/comments/search?link_id=16o1bmw&limit=5` | 200, real comments | flat comments work |
| `GET .../api/comments/tree?link_id=16o1bmw&limit=10` | `Timeout. Maybe slow down a bit` (repeated) | the tree endpoint is not usable |
| `GET .../api/posts/search?...&query=Matera` and `title=Matera` | timeout (repeated) | keyword search is unreliable; a plain subreddit listing worked |
| `GET https://api.pullpush.io/reddit/search/submission/?subreddit=ItalyTravel&size=2` | 200 | second archive; returned the same comments as Arctic Shift, so not an independent confirmation |
| `GET https://html.duckduckgo.com/html/?q=site%3Areddit.com+Matera+restaurant+recommendation` | 200, Reddit thread URLs | a search engine still indexes Reddit; discovery works |

The earlier tests in `docs/tools.md` (2026-12-16): `tavily_search` filtered to `reddit.com`,
`www.reddit.com` and `old.reddit.com` returned empty; without the filter it returned ten results,
none from Reddit; Claude Code's `WebSearch` refused the domain; `firefox` on a subreddit search
page got "You've been blocked by network security."

## What the archive gives, and what it does not

- **Current enough for travel.** New posts appeared within a day (newest 2026-12-15 on
  2026-12-16). The archive stores a post when it is created and updates its counters later; the
  API's docs say scores settle after about 36 hours.
- **Scores are not reliable.** In the 2023 thread tested, every comment came back with
  `score: 1` and `retrieved_on` 12 seconds after `created_utc`: the creation-time snapshot, not
  the final score. Do not rank comments by score or call anything "top".
- **The tree endpoint fails.** Read flat comments with `comments/search?link_id=<id>` and rebuild
  the conversation from `parent_id`; do not depend on `comments/tree`.
- **It keeps removed content.** The first post tested carried
  `_meta.removal_type: "moderator"` and `_meta.was_deleted_later: true`. Reddit's terms require
  deleting content that was deleted from Reddit, so a reader must drop anything flagged removed
  or deleted.
- **It is a volunteer service with no guarantee.** The API docs say "No uptime or performance
  guarantees"; the tests hit `Timeout. Maybe slow down a bit` several times. Retry once after
  20-30 seconds, never in a loop; it returns `X-RateLimit-Reset` when it rate-limits.
- **PullPush is the same lineage.** It answered, but with the same comments as Arctic Shift for
  the thread tested. Two archives agreeing is not two sources.

## The three links the owner found (2026-12-16)

| Link | What it proposes | Why it does not solve this |
|---|---|---|
| [r/AI_Agents: "Reddit scraper Agentic AI application"](https://www.reddit.com/r/AI_Agents/comments/1jfwasu/reddit_scraper_agentic_ai_application/) (2025-03-20) | A question, not a tool. The answers say "just use PRAW", point to Agno's `reddit_tools.py`, and one warns about Reddit's API terms. | All of them need an approved Reddit app. PRAW with no credentials cannot read anything today. |
| [AlterLab: "How to Give Your AI Agent Access to Reddit Data"](https://alterlab.io/blog/how-to-give-your-ai-agent-access-to-reddit-data) (updated 2026-12-07) | A paid Extract/Scrape API with rotating proxies and anti-bot handling; its FAQ cites *hiQ v. LinkedIn* for legality. | It is the "disguise the client / get around the block" category this repo forbids, and it sends every query to a third party. Reddit's 2026 changelog says the API closure is meant to stop exactly this. Not run. |
| [Dharm3438/Reddit-AI-Agent](https://github.com/Dharm3438/Reddit-AI-Agent) | A Gradio demo: PRAW + Groq + FAISS + Hugging Face embeddings, with `REDDIT_API_CLIENT_ID`, `REDDIT_API_SECRET` and a User-Agent. | It needs an approved Reddit app, is not an MCP server, and does nothing the official API does not do. Dead without credentials. |

## Industry standard

There is no free, official, live Reddit API for a new agent in December 2026. The standard used
to be an OAuth app (PRAW and every Reddit MCP server tested are built on it); Reddit is retiring
that for external apps in favour of Devvit. What remains in common use is licensed or paid
scraping, which this repo rejects (with one exception since 2027-01-01, Reddinbox), and
independent archives for historical data. Both are in the options below.

## Options

| Option | Works today | Official | Fits this repo | Cost | Verdict |
|---|---|---|---|---|---|
| An app that already had API access before 2026-10-31, read through `reddit-mcp-buddy` (read-only tools) | Only with existing credentials; the owner has none | Yes | Yes | Free, 100 QPM | First choice if an approved app ever appears; access ends March 2027 |
| Devvit app + External Endpoint | In principle | Yes | Yes, but gated | Free | Only if Reddit becomes central; too heavy for a personal reader |
| Arctic Shift (DuckDuckGo for discovery was tried and removed) | Yes, verified | No: independent archive | Needed the owner's exception to the no-mirror rule, given on 2026-12-16 | Free | **Chosen**: wired as `reddit-archive` |
| Reddinbox, a third-party gateway with an MCP server | By its docs; see its status in [tools.md](tools.md) | No: it does not say where its Reddit data comes from | Needed the owner's second exception, to the no-gateway rule, given on 2027-01-01 | Free trial of 200,000 tokens a month; paid plans from 39 USD a month, not used | **Chosen as the second source**: wired as `reddinbox` |
| Other paid scraping APIs (AlterLab, SocialCrawl, `web2md`) | Yes | No | No: defeats the block, third-party gateway, against the repo's rule | Paid | Rejected; the Reddinbox exception does not cover them |
| Owner pastes a thread | Yes | n/a | Yes | Free | Fallback until a source is wired |

## Decision

- **2026-12-16:** the owner has no Reddit app approved before the closure. No Reddit source is
  wired. The archive route is documented, not approved and not built. `CLAUDE.md` and the
  routing table stay as they are: Reddit is not a live source; use `tavily_search` with
  `community.ricksteves.com` and `tripadvisor.com`, or ask the owner for the thread's text.
- **2026-12-16, later:** the owner approved the archive route and an exception for this one
  archive to the rule that no third-party mirror of a site is used. The rest of the rule
  stands: no proxy, no disguised client, no login, no paid scraper, no request to reddit.com.
  The exception and the server's rules are recorded in `docs/tools.md`, `reddit-archive`
  notes, and in `CLAUDE.md`, "Reddit archive". (An earlier version of this file said
  `docs/tools.md` held a sentence "no disguised browser, proxy or third-party mirror"; it never
  did. The rule was unwritten until this decision, and is now written in those notes.)
- **2026-12-16, DuckDuckGo removed** (orchestrator's decision). Its HTML page answered curl
  with 200 and ten thread links, three times. The server's own client (Python's `urllib`,
  the same User-Agent and query) got HTTP 202, a refusal, twice in a row, with a curl 200 in
  between. The requests differed in their headers: `urllib` sends no `Accept` and adds
  `Accept-Encoding: identity` and `Connection: close`, where curl sends `Accept: */*`; the
  TLS libraries differ too. The headers were not changed to get past the refusal, on purpose:
  that would be working around a refusal, which this repo does not do. Two more findings
  made it a weak source anyway: it never answers "no results" for `site:reddit.com` (a
  nonsense query got ten unrelated pages, some adult), and its acceptable use policy forbids
  displaying "any portion of the services within another service". `search_threads` now uses
  the archive only, so a subreddit is required; a thread URL the owner pastes also works.
- What else differs from the first sketch here, all from probes on 2026-12-16: the archive's
  keyword search needs a subreddit (400 without one) and often answers 422 "Timeout. Maybe
  slow down a bit" at once; a post whose row cannot be read has an unknown deletion status,
  so its title and text are withheld and only its comments that pass the filter are shown;
  adult threads are dropped from a search; and the archive's scores are never shown.
- **2027-01-01, Reddinbox:** the owner approved a second exception, for Reddinbox alone, to the
  rule against third-party gateways and mirrors. The rest of the rule stands: no proxy, no
  disguised client, no login, no request to reddit.com, and no other gateway or paid scraper.
  - Context: the archive's keyword search has not answered one live search, and the archive
    itself was down on 2026-12-27 and again on 2027-01-01 (HTTP 500, "Technical difficulties",
    on two calls), so the only other way to a thread was the owner pasting it. Reddinbox
    documents an MCP endpoint made for assistants, with a key and a free trial, so nothing has
    to be worked around.
  - The risks the owner accepted, from its pages read that day:
    - It is run by neither Reddit nor the archive, and does not say where its Reddit data comes
      from.
    - Its [privacy policy](https://reddinbox.com/privacy) (2025-11-11) says search queries may be
      used to improve its AI models, and describes no opt-out from that. So a query holds a
      place and a topic, nothing personal.
    - Its [terms](https://reddinbox.com/terms) (2026-04-08) forbid using "automated systems to
      scrape or harvest data" and do not mention the MCP server. Its robots.txt disallows
      `/api/`, which is also where the MCP server is. So only the documented MCP endpoint is
      used, for single questions, and never its website or another `/api/` address.
    - Its answers carry usernames and votes. `scripts/reddinbox.py` takes them out.
    - The free trial's 200,000 tokens a month are shared with the account's web chat, and a key
      allows 30 calls a minute. Nobody upgrades or pays.
    - It may stop when Reddit ends public API access in March 2027.
  - Three of its five tools are not offered here: `summarize_feedback`, `list_briefs` and
    `run_research`. They spend the budget on work the assistant does itself.
  - What it cannot catch: a deletion it does not mark. A `[deleted]` or missing author and a
    `[removed]` text are dropped; its docs show no other mark, and none for adult threads.

## Probes while building (2026-12-16)

| Request | Result |
|---|---|
| `posts/ids?ids=<one id>`, twice | 200 in about 3 s both times; another session saw about five timeouts the same day: intermittent |
| `posts/ids` with three ids | 200, three posts |
| `comments/search?link_id=<id>&limit=3&sort=asc` | 200, oldest first |
| `posts/search?subreddit=<sub>&query=tram` | 422 in about 1 s, "Timeout. Maybe slow down a bit" |
| `posts/search?query=...` with no subreddit | 400, "'query' query parameter requires one of: author, subreddit" |
| 100 posts of one travel subreddit | `_meta.removal_type` and `was_deleted_later` on 20, `edited_title` "[ Removed by moderator ]" on 26, `removed_by_category` set on 38, `selftext` "[removed]" on 38 |
| Any archive answer | `X-RateLimit-Reset` is sent on every answer, as a window counter; it means "wait" only with a 429 |
| `html.duckduckgo.com/html/`, curl, a generic User-Agent | 200, ten thread links, no challenge, three times |
| The same page from the server's Python client, same User-Agent | 202, twice in a row; not retried, and DuckDuckGo was removed |

## Sources

- Reddit Data API Wiki, updated 2026-05-11:
  <https://support.reddithelp.com/hc/en-us/articles/16160319875092-Reddit-Data-API-Wiki>
- Reddit changelog, 2026-10-08:
  <https://support.reddithelp.com/hc/en-us/articles/54353370049684-Changelog-October-8-2026>
- r/redditdev migration post, 2026-09-30, read through Arctic Shift by id `1wubcvf`:
  <https://www.reddit.com/r/redditdev/comments/1wubcvf/moving_data_api_apps_to_the_developer_platform/>
- Reddit for Developers, PRAW → Devvit overview:
  <https://developers.reddit.com/docs/guides/migrate/public-api>
- Devvit External Endpoints: <https://developers.reddit.com/docs/capabilities/server/external-endpoints>
- Devvit Reddit API: <https://developers.reddit.com/docs/capabilities/server/reddit-api>
- `reddit-mcp-buddy` README (closure dates, credential requirements):
  <https://github.com/karanb192/reddit-mcp-buddy>
- Arctic Shift API docs:
  <https://github.com/ArthurHeitmann/arctic_shift/blob/master/api/README.md>
- PullPush: <https://api.pullpush.io>
- Reddinbox, read 2027-01-01: [MCP docs](https://reddinbox.com/mcp),
  [terms](https://reddinbox.com/terms), [privacy](https://reddinbox.com/privacy),
  [pricing](https://reddinbox.com/pricing)
