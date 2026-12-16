# Reddit as a source: access, options and the decision

This file records the investigation behind `docs/tools.md`, "Reddit through `tavily`", and the
`reddit-mcp-buddy` and `reddit-keyless-mcp` rows under "Failing or dropped". The registry keeps
the status; this file keeps the evidence and the options, so nobody repeats the work.

**Status, 2026-12-16:** no Reddit source is wired. The owner has no Reddit app that already had
API access before Reddit closed new requests, so the official API is not available. The
independent-archive route below works, but it is a change to this repo's rules and the owner has
not approved it. Until then, Reddit is read only when the owner pastes a thread.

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
scraping, which this repo rejects, and independent archives for historical data, which is the
option below.

## Options

| Option | Works today | Official | Fits this repo | Cost | Verdict |
|---|---|---|---|---|---|
| An app that already had API access before 2026-10-31, read through `reddit-mcp-buddy` (read-only tools) | Only with existing credentials; the owner has none | Yes | Yes | Free, 100 QPM | First choice if an approved app ever appears; access ends March 2027 |
| Devvit app + External Endpoint | In principle | Yes | Yes, but gated | Free | Only if Reddit becomes central; too heavy for a personal reader |
| Arctic Shift/PullPush + DuckDuckGo for discovery | Yes, verified | No: independent archive | **Policy change**: `docs/tools.md` currently says no third-party mirror | Free | Best automated option if the owner approves the rule change |
| Paid scraping APIs (AlterLab, SocialCrawl, `web2md`) | Yes | No | No: defeats the block, third-party gateway, against the repo's rule | Paid | Rejected |
| Owner pastes a thread | Yes | n/a | Yes | Free | Fallback until a source is wired |

## Decision

- **2026-12-16:** the owner has no Reddit app approved before the closure. No Reddit source is
  wired. The archive route is documented, not approved and not built. `CLAUDE.md` and the
  routing table stay as they are: Reddit is not a live source; use `tavily_search` with
  `community.ricksteves.com` and `tripadvisor.com`, or ask the owner for the thread's text.
- **If the owner approves the archive route**, the next step is a thin server like
  `scripts/kombo_trains.py`:
  - `scripts/reddit_archive.py`, stdio, read-only, no key, pinned in `.mcp.json`.
  - `search_threads(query, subreddit?, after?)`: DuckDuckGo HTML with `site:reddit.com` first,
    the archive's keyword search as a fallback; one page, no loops.
  - `get_thread(url_or_id, limit)`: the post by id and flat comments by `link_id`, rebuilt by
    `parent_id`; drop anything with `_meta.removal_type` or `_meta.was_deleted_later`; show the
    archive date and never call a score final.
  - Caps: one search and one thread per question; one retry after 20-30 seconds; no pagination
    over many pages or dates.
  - Every answer is labelled: "archived copy of a Reddit thread, archived on <date>, not live
    Reddit". In a trip file, write the fact and the thread URL, not the whole thread.
  - Smoke case: search "Matera food" → one r/ItalyTravel thread → at least three comments with
    dates.
  - Registry: add it to "In use" only after the security gate and a real query; say it is an
    archive, not Reddit, and record the robots/ToS position.
  - The sentence "no disguised browser, proxy or third-party mirror" in `docs/tools.md` becomes
    "no proxy or disguised browser; an independent archive is allowed only through this
    server", so the rule distinguishes defeating a block from reading a public archive.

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
