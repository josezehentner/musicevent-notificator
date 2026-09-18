# Music Event Notificator

## Problem

Music events (raves, club nights) are easy to miss because announcements are
scattered across many websites, with no single place to check. This project
aggregates event listings from external sources and notifies an operator
only about events matching things they actually care about.

It is designed as a **single-operator** tool, not a multi-tenant product:
no accounts system, and no auth beyond keeping the Telegram bot's commands
restricted to the one chat that claims it. Someone adopting this project
runs their own instance, with their own bot token and their own watchlist —
it's not intended to be run as a shared service for multiple people.

## Product requirements (confirmed)

- **Filters**: the operator can filter/watch by **artist**, **location**
  (city or venue), and **music genre**. An event triggers a notification if
  it matches *any* active watch rule (OR across rules) — the goal is not to
  miss things, not to build a precise recommender.
- **Notification channel**: **Telegram bot**. Chosen over email (too easy to
  miss/bury) and generic push services (more setup, less natural for
  two-way interaction). The bot is also the interface for managing the
  watchlist (see below) — no separate web UI for that in v1.
- **Watchlist management**: via **Telegram bot commands** (not a config
  file), e.g. `/watch artist <name>`, `/watch genre <name>`,
  `/watch location <name>`, `/unwatch ...`, `/list`. This was an explicit
  choice over a YAML/JSON config file — the goal is to manage the watchlist
  conversationally from a phone, not by editing files.
- **Deployment**: runs on a **local machine**, triggered by a
  **scheduled/cron job** — not an always-on server, self-hosted box, or
  cloud deployment. This has architectural consequences (see below).
- **Data sources for v1**: **Resident Advisor (RA) only**. Other
  sources (promoter sites, ticketing platforms like DICE/Eventbrite) are
  explicitly out of scope for v1 but may be added later behind the same
  scraper interface.
- **Instagram is explicitly out of scope for v1.** Reasoning: Instagram
  aggressively blocks scraping, ToS-prohibits it, and unofficial scraping
  risks account/IP blocks. Most promoters relevant to this use case also
  list on RA. Revisit only if RA coverage proves insufficient — and if so,
  prefer the official Graph API (limited to Business/Creator accounts the
  operator controls) over unofficial scraping.
- **Cities tracked in the reference configuration**: Vienna, Munich,
  Salzburg, Prague, Graz, Budapest (see coverage caveat below — Salzburg/Graz
  are not first-class on RA). This list is configuration (`settings.py`),
  not a hardcoded product constraint — any RA-covered area can be tracked
  instead.

## Non-goals for v1

- No multi-user/multi-tenant support, no web frontend, no accounts/auth
  beyond restricting the bot to the single Telegram chat that claims it.
- No Instagram scraping.
- No sources beyond RA.
- No always-on daemon/server — must work as a periodically-invoked script.

## Key technical constraint: "local cron script" + "Telegram bot commands"

Normally a Telegram bot that responds to commands runs as a long-lived
process (long polling or a webhook). This project is deliberately a
**scheduled script**, not an always-on process. The reconciliation: each
scheduled run does **both** of these in sequence:

1. Poll Telegram's `getUpdates` (long-polling API, not webhooks — no public
   endpoint available on a local machine) once for any new messages/commands
   since the last stored `update_id` offset, and apply any watchlist changes.
2. Scrape RA for the tracked cities, match new events against the current
   watchlist, and send Telegram notifications for new matches.

Trade-off accepted: bot commands are only processed with the granularity of
the cron interval (e.g. every 30–60 min), not instantly. This is fine for
this use case and avoids needing a persistent process.

**Security note**: since there's no auth system, the bot should only ever
act on messages from the operator's own Telegram chat. Plan: capture and
persist the chat ID on first `/start` and ignore messages from any other
chat ID thereafter.

## Resident Advisor data source — research findings

RA's HTML pages (e.g. `ra.co/events/at/vienna`) are protected by **DataDome**
bot protection and return a JS challenge page to plain HTTP clients — direct
HTML scraping is not viable.

However, RA's own frontend calls an **internal GraphQL API** that is *not*
behind the same protection and works fine with plain `POST` requests (no
auth/API key required):

- Endpoint: `https://ra.co/graphql`
- Required headers: `Content-Type: application/json`, a `Referer` set to any
  `ra.co/events/...` URL, and a normal browser `User-Agent` (requests without
  these were not separately tested as failing, but the reference
  implementation below always sets them — keep doing so to stay boring and
  unblocked).
- Confirmed working operation: `GET_EVENT_LISTINGS`, paginated
  (`pageSize`/`page`), filterable by `filters.areas.eq` (numeric area ID)
  and `filters.listingDate.gte`/`lte` (ISO datetimes).
- The schema supports introspection (`__type`, `__schema` queries work),
  which is how the fields below were discovered — no reverse-engineered
  guessing needed if requirements change later.
- Per-event fields confirmed available and useful: `id`, `title`, `date`,
  `startTime`, `endTime`, `contentUrl` (path, prefix with `https://ra.co` for
  a full link), `attending`, `venue { id name contentUrl }`,
  `artists { id name }`, `genres { id name }` (RA's own genre taxonomy, e.g.
  "Techno", "Trance", "Progressive House" — often empty for smaller/unlisted
  events), `area { id name }`.
- A reference implementation (payload shape, headers, pagination pattern)
  exists at github.com/djb-gt/resident-advisor-events-scraper — useful as a
  sanity check for query shape, not as a dependency.

### Resolving city → area ID

RA's GraphQL schema exposes `area(areaUrlName: String, countryUrlCode: String)`
and `areas(searchTerm, ids, limit)` queries to resolve area IDs — no need to
hardcode a scraped mapping table. Resolved and confirmed working for the
target cities:

| City | RA area ID | Notes |
|---|---|---|
| Vienna | 450 | dedicated area |
| Munich | 151 | dedicated area |
| Prague | 451 | dedicated area |
| Budapest | 449 | dedicated area |
| Salzburg | *(none)* | **not tracked as its own RA area** |
| Graz | *(none)* | **not tracked as its own RA area** |

**Coverage caveat (important, user-facing):** RA only tracks **Vienna** as a
distinct area for Austria. Area ID `159` is the country-wide "Austria"
catch-all (`urlName: "austria"`, `name: "All"`). There is no sibling area for
Salzburg or Graz (confirmed via `Area.siblings`, which was empty for
Vienna). For those two cities, v1 must query the country-wide Austria area
and then **filter results client-side** by matching "Salzburg"/"Graz"
against venue name / event title text — this is best-effort and will likely
have both false negatives (events without the city name anywhere in the
text) and requires the country-wide query to stay cheap enough to run every
cycle. This limitation should be surfaced explicitly wherever a tracked
city falls into the same situation (any country where RA has no dedicated
area for it); it's not a bug to silently fix, RA simply doesn't structure
the data that way.

## Notification / dedup semantics (proposed, not yet locked in)

- Only *new* events that match the current watchlist should trigger a
  notification — already-notified events must be tracked (e.g. by RA event
  ID) to avoid repeat pings on every run.
- Open design question carried into the planning discussion: whether
  non-matching events should also be marked "seen" (cheaper, but a later
  watchlist change won't retroactively surface already-fetched events that
  now match) or left unmarked so every run re-evaluates all upcoming events
  against the current watchlist (simpler mental model, still cheap given RA's
  event volume for these cities, but means non-matches are re-checked
  every run indefinitely).
- First run behavior is a backfill: any already-upcoming event that matches
  the watchlist will be reported the first time the matcher sees it, which
  could mean a batch of several notifications on the very first run after a
  watchlist is set up. This is expected, not a bug.

## Tech-stack and structure decisions (resolved)

The open questions originally deferred here have since been resolved by the
implementation:

- **Project/module structure**: a lightweight hexagonal (ports & adapters)
  layout — `domain/` (pure models + matching logic, no I/O), `ports.py`
  (the `EventSource`/`WatchLookup`/`Messenger`/`StateStore` interfaces),
  `adapters/` (concrete RA GraphQL, Telegram, and JSON-file
  implementations), `commands.py` (bot command handling), and `main.py`
  (composition root wiring adapters together for the daily run).
- **Persistence**: a local JSON file (`data/state.json`) via a
  `JsonStateStore` adapter — not SQLite. Simpler than a DB for the data
  volume involved (a watchlist and a set of notified event IDs), and
  avoids a schema-migration story for something this small.
- **HTTP client**: `httpx`, used directly by the RA GraphQL adapter.
- **Telegram client**: `python-telegram-bot`, but only its plain `Bot`
  class as a typed one-off API wrapper — not its `Application`/polling-loop
  machinery, which assumes a persistent process this script deliberately
  isn't.
- **Scheduling**: macOS `launchd`, installed/managed via
  `scripts/install_launchd.sh` and a template `.plist` in `launchd/`,
  running once daily by default (see README for the exact time and how to
  change it).
- **Secrets**: the Telegram bot token is supplied via a local `.env` file
  (not committed; see `.env.example`), loaded with `pydantic-settings`.
- **Testing**: `pytest` (+ `pytest-asyncio`), split into `tests/unit/`
  (no I/O, using fakes for each port) and `tests/integration/` (wiring
  through `main.py` against fakes, plus one real-network test against the
  live RA API gated behind an opt-in `live` marker).
