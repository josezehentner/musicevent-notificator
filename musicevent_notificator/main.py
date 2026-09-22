"""Composition root: the only module that constructs concrete adapters and
wires them into the orchestration logic. Invoked once daily by launchd;
does one pass (process Telegram commands, scan RA, notify) and exits.
"""

import asyncio
import logging

from musicevent_notificator import commands
from musicevent_notificator.adapters.json_state_store import JsonStateStore
from musicevent_notificator.adapters.ra_client import RAClient
from musicevent_notificator.adapters.telegram_client import TelegramClient
from musicevent_notificator.domain.matcher import matches
from musicevent_notificator.domain.models import City, Event, State, WatchRule
from musicevent_notificator.logging_config import configure_logging
from musicevent_notificator.ports import EventSource, Messenger, StateStore, WatchLookup
from musicevent_notificator.settings import CITIES, Settings

logger = logging.getLogger(__name__)


def _format_notification(event: Event, city: City) -> str:
    lines = [event.title, f"{event.date:%a %d %b %Y} - {city.label}"]
    if event.venue_name:
        lines.append(event.venue_name)
    if event.artists:
        lines.append("Artists: " + ", ".join(event.artists))
    if event.genres:
        lines.append("Genres: " + ", ".join(event.genres))
    lines.append(event.url)
    return "\n".join(lines)


async def _process_commands(
    state: State, messenger: Messenger
) -> tuple[list[tuple[int, str]], list[tuple[int, WatchRule]]]:
    """Reads new Telegram messages, applies watchlist changes to `state`,
    and returns ((chat_id, reply_text) pairs still to be sent, (chat_id,
    rule) pairs for rules that were genuinely newly added this run - as
    opposed to already present, or removed).
    """
    outgoing: list[tuple[int, str]] = []
    newly_added: list[tuple[int, WatchRule]] = []
    updates = await messenger.get_updates(state.telegram_update_offset)

    for update in updates:
        state.telegram_update_offset = update.update_id + 1

        if state.authorized_chat_id is None:
            # Bot not yet claimed by anyone - only accept /start to claim it,
            # so a stranger who finds the bot before you do can't touch state.
            if not update.text.strip().lower().startswith("/start"):
                logger.info("ignoring pre-claim message from chat_id=%s", update.chat_id)
                continue
        elif update.chat_id != state.authorized_chat_id:
            logger.warning("ignoring message from unauthorized chat_id=%s", update.chat_id)
            continue

        watchlist_before = list(state.watchlist)
        reply = commands.handle_message(state, update.chat_id, update.text)
        outgoing.append((update.chat_id, reply))

        newly_added.extend(
            (update.chat_id, rule) for rule in state.watchlist if rule not in watchlist_before
        )

    return outgoing, newly_added


def _fetch_events_by_area(
    cities: list[City], event_source: EventSource, days_ahead: int
) -> tuple[dict[int, list[Event]], set[int]]:
    """Fetches once per distinct area_id (Salzburg/Graz share one). Returns
    the events plus the set of area_ids whose fetch raised, so callers can
    tell "genuinely nothing new" apart from "couldn't reach RA" - both look
    like an empty events_by_area entry otherwise.
    """
    events_by_area: dict[int, list[Event]] = {}
    failed_area_ids: set[int] = set()
    for city in cities:
        if city.area_id in events_by_area:
            continue
        try:
            events = event_source.fetch_events(city.area_id, days_ahead)
            events_by_area[city.area_id] = events
            logger.info("fetched %d events for area_id=%s", len(events), city.area_id)
        except Exception:
            logger.exception("failed to fetch events for area_id=%s", city.area_id)
            events_by_area[city.area_id] = []
            failed_area_ids.add(city.area_id)
    return events_by_area, failed_area_ids


def _iter_events(
    cities: list[City], events_by_area: dict[int, list[Event]]
):
    for city in cities:
        for event in events_by_area.get(city.area_id, []):
            yield city, event


def _find_new_matches(
    cities: list[City], events_by_area: dict[int, list[Event]], state: State
) -> list[tuple[Event, City]]:
    return [
        (event, city)
        for city, event in _iter_events(cities, events_by_area)
        if event.id not in state.notified_events and matches(event, city, state.watchlist)
    ]


def _rule_has_any_match(
    rule: WatchRule, cities: list[City], events_by_area: dict[int, list[Event]]
) -> bool:
    """Whether `rule` alone (ignoring the rest of the watchlist, ignoring
    whether an event was already notified about) matches anything currently
    fetched - used only to decide whether to tell the user "nothing upcoming
    yet" right after they add a rule, not part of the notification logic.
    """
    return any(matches(event, city, [rule]) for city, event in _iter_events(cities, events_by_area))


def _describe_match(rule: WatchRule, watch_lookup: WatchLookup) -> str | None:
    """Looks up `rule`'s typed value against RA's own data and returns a
    one-line description of the closest match, or None if nothing matched.
    Raises nothing - a lookup failure is the caller's problem to swallow.
    """
    if rule.type == "artist":
        match = watch_lookup.find_artist(rule.value)
        return f"Closest RA match: {match.name}\n{match.profile_url}" if match else None

    if rule.type == "genre":
        match = watch_lookup.find_genre(rule.value)
        return f"Matched RA genre: {match.name}\n{match.profile_url}" if match else None

    match = watch_lookup.find_location(rule.value)
    return f"Closest RA match: {match.name} ({match.kind})\n{match.profile_url}" if match else None


def _confirm_new_rule(
    chat_id: int, rule: WatchRule, watch_lookup: WatchLookup
) -> tuple[int, str] | None:
    """For a just-added watch rule, looks up RA's closest matching entity
    (artist profile, genre, or venue/area) so the user can confirm it's
    what they meant - substrings can be ambiguous (e.g. artist "Ben"
    resolving to "Ben Böhmer" rather than "Ben Klock"). A lookup failure
    must never break the whole run, so it's swallowed and simply skipped.
    """
    try:
        description = _describe_match(rule, watch_lookup)
    except Exception:
        logger.exception("watch-rule lookup failed for %s %r", rule.type, rule.value)
        return None

    if description is None:
        return (
            chat_id,
            f'Couldn\'t find a matching {rule.type} on RA for "{rule.value}" - '
            "I'll still match events using this exact text, but double-check the spelling.",
        )

    return (
        chat_id,
        f"{description}\n"
        f"If that's not what you meant, /unwatch {rule.type} {rule.value} and try again.",
    )


async def _send_all(messenger: Messenger, outgoing: list[tuple[int, str]]) -> None:
    for chat_id, text in outgoing:
        try:
            await messenger.send(chat_id, text)
        except Exception:
            logger.exception("failed to send message to chat_id=%s", chat_id)


async def _alert_failure(messenger: Messenger, chat_id: int | None, error: BaseException) -> None:
    if chat_id is None:
        return
    try:
        await messenger.send(chat_id, f"Daily run failed: {error}")
    except Exception:
        logger.exception("failed to send failure alert")


async def run(
    settings: Settings,
    event_source: EventSource,
    watch_lookup: WatchLookup,
    messenger: Messenger,
    state_store: StateStore,
) -> None:
    state = state_store.load()

    try:
        events_by_area, failed_area_ids = _fetch_events_by_area(
            CITIES, event_source, settings.lookahead_days
        )

        outgoing, newly_added_rules = await _process_commands(state, messenger)

        for chat_id, rule in newly_added_rules:
            confirmation = _confirm_new_rule(chat_id, rule, watch_lookup)
            if confirmation is not None:
                outgoing.append(confirmation)

            if not _rule_has_any_match(rule, CITIES, events_by_area):
                outgoing.append(
                    (
                        chat_id,
                        f"No upcoming events found for {rule.type}: {rule.value} yet - "
                        "I'll let you know as soon as one shows up.",
                    )
                )

        new_matches = _find_new_matches(CITIES, events_by_area, state)

        for event, city in new_matches:
            if state.authorized_chat_id is not None:
                outgoing.append((state.authorized_chat_id, _format_notification(event, city)))
                state.notified_events[event.id] = event.date

        if state.authorized_chat_id is not None:
            attempted_area_ids = {city.area_id for city in CITIES}
            if failed_area_ids >= attempted_area_ids:
                outgoing.append(
                    (
                        state.authorized_chat_id,
                        "Couldn't reach Resident Advisor for any tracked city this run - "
                        "skipped the scan. I'll try again next time.",
                    )
                )
            elif not new_matches and state.watchlist:
                outgoing.append(
                    (state.authorized_chat_id, "No new events matching your watchlist today.")
                )

        await _send_all(messenger, outgoing)
        state_store.save(state)
    except Exception as error:
        logger.exception("daily run failed")
        await _alert_failure(messenger, state.authorized_chat_id, error)
        raise


def main() -> None:
    configure_logging()
    settings = Settings()
    ra_client = RAClient()  # satisfies both EventSource and WatchLookup
    messenger = TelegramClient(settings.telegram_bot_token)
    state_store = JsonStateStore(settings.state_path)
    asyncio.run(run(settings, ra_client, ra_client, messenger, state_store))


if __name__ == "__main__":
    main()
