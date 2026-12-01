# Music Event Notificator

A single-operator tool that scans Resident Advisor for upcoming events,
matches them against a watchlist of artists/genres/locations, and notifies
you on Telegram. You manage the watchlist by chatting with the bot — no
config files to edit.

By default it tracks Vienna, Munich, Salzburg, Prague, Graz and Budapest,
but the tracked cities are just configuration (`musicevent_notificator/settings.py`)
and can be changed to any area Resident Advisor covers.

Runs as a single script, once a day, via macOS `launchd` — not a server,
not an always-on process. See `CLAUDE.md` for the product background,
architecture decisions, and RA API research.

Each instance is meant for one operator: one bot token, one Telegram chat,
one watchlist. Running it for multiple people means running separate
instances.

## Requirements

- **macOS** — the included scheduling setup uses `launchd`. The
  application code itself isn't macOS-specific, so it could run on
  another OS with a different scheduler (e.g. cron) swapped in instead.
- **Python 3.12+**
- **[uv](https://docs.astral.sh/uv/)** — used to install dependencies and
  run the project; see its site for installation instructions.
- **A Telegram bot and account** — see [Setup](#setup) below.
- Python dependencies (installed automatically by `uv sync`): `httpx`,
  `pydantic`, `pydantic-settings`, `python-telegram-bot`. Full list in
  `pyproject.toml`.

## Known limitations

- **Salzburg and Graz coverage is best-effort.** Resident Advisor only
  tracks Vienna as a dedicated area for Austria — there's no separate RA
  area for Salzburg or Graz. Events for those two are pulled from RA's
  country-wide Austria listing and kept only if the city name shows up in
  the venue name or event title. This will miss events that don't mention
  the city, and may occasionally include a false positive.
- **Once a day, but "on" needs care.** A locked screen is fine — the job
  runs normally either way, since locking doesn't stop your login session.
  If the Mac is genuinely **asleep** at 09:00 (lid closed, not plugged into
  an external display), launchd generally runs the missed job shortly after
  you next wake it, rather than skipping it — though this catch-up isn't
  100% guaranteed on every macOS version. If the Mac is fully **shut down**
  at 09:00, that day's run is skipped outright with no catch-up. Either way
  nothing is silently lost long-term: events aren't marked notified until
  they're actually sent, so the next successful run still picks them up.
- **Genre tags are sometimes empty on RA.** An event with no genre tagged
  on RA won't match a genre-based watch rule, even if it's an obvious fit —
  RA's own data, not something this tool can fix.
- **Artist/genre/location matching is a case-insensitive substring check**,
  not an exact match — e.g. watching artist "Ben" would also match "Benny
  Benassi". To help catch this, every `/watch <type> <value>` replies with
  RA's own closest match — an artist profile, a genre from RA's fixed genre
  list, or a venue/area — with a link, so you can confirm it's what you
  meant right away; if it's not, `/unwatch` and try again with a more
  specific value. This confirmation only fires once, right when you add
  the rule — not on every later run.

## Setup

1. Install dependencies:
   ```
   uv sync
   ```

2. Create a Telegram bot: message [@BotFather](https://t.me/BotFather) on
   Telegram, send `/newbot`, follow the prompts, and copy the token it
   gives you. See Telegram's own [Bots documentation](https://core.telegram.org/bots)
   for more background on how bots and tokens work if anything is unclear.

3. Copy `.env.example` to `.env` and paste the token in:
   ```
   cp .env.example .env
   ```

4. Run it once manually to check it works (no chat is authorized yet, so
   this won't send anything, just confirms there's no crash):
   ```
   uv run python -m musicevent_notificator.main
   ```

5. Open a chat with your bot on Telegram and send `/start` — this claims
   the bot for your chat (the first `/start` ever received is remembered;
   everyone else is ignored after that). Then add a few things to watch:
   ```
   /watch artist Amelie Lens
   /watch genre Techno
   /watch location Grelle Forelle
   /list
   ```

6. Run the script again manually — it'll pick up the commands you just
   sent, reply to them, and notify you about any already-upcoming events
   that match:
   ```
   uv run python -m musicevent_notificator.main
   ```

7. Install the daily scheduled job:
   ```
   ./scripts/install_launchd.sh
   ```
   This runs once a day at 09:00 by default. To change the time, edit
   `launchd/local.musicevent-notificator.plist` (the `StartCalendarInterval`
   block) and re-run the install script.

   Scheduled-run logs go to `~/Library/Logs/musicevent-notificator/`, not
   into the repo: macOS blocks launchd from opening log files inside
   protected folders such as `~/Desktop`, which makes the job exit with
   code 78 before it starts. If the job stops running silently, check
   `launchctl print gui/$(id -u)/local.musicevent-notificator` for the last
   exit code.

   To uninstall: `launchctl unload ~/Library/LaunchAgents/local.musicevent-notificator.plist`.

## Bot commands

- `/watch <artist|genre|location> <value>` — add something to your watchlist
- `/unwatch <artist|genre|location> <value>` — remove it
- `/list` — show your current watchlist
- `/help` — show usage

## Development

```
uv sync --group dev
uv run pytest              # unit + integration tests, no network
uv run pytest -m live      # also runs the opt-in live RA smoke test
```

Project structure follows a lightweight hexagonal (ports & adapters)
architecture:

- `musicevent_notificator/domain/` — pure domain models and matching logic, no I/O
- `musicevent_notificator/ports.py` — the interfaces (`EventSource`, `WatchLookup`,
  `Messenger`, `StateStore`) the orchestration logic depends on
- `musicevent_notificator/adapters/` — concrete implementations of those ports
  (Resident Advisor GraphQL client, Telegram client, JSON state file)
- `musicevent_notificator/commands.py` — Telegram bot command handling
- `musicevent_notificator/main.py` — composition root; wires adapters together
  and runs the daily orchestration
