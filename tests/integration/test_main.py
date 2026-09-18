"""Integration tests: exercise the real main.run() orchestration wired to
fakes for EventSource/WatchLookup/Messenger/StateStore (plus, in one case,
the real JsonStateStore) - no real network.
"""

from datetime import UTC, datetime, timedelta

import pytest

from musicevent_notificator import main
from musicevent_notificator.adapters.json_state_store import JsonStateStore
from musicevent_notificator.domain.models import (
    ArtistMatch,
    GenreMatch,
    LocationMatch,
    State,
    TelegramUpdate,
    WatchRule,
)
from musicevent_notificator.settings import Settings
from tests.fakes import FakeEventSource, FakeMessenger, FakeStateStore, FakeWatchLookup

VIENNA_AREA_ID = 450
MUNICH_AREA_ID = 151


def make_settings(**overrides) -> Settings:
    defaults = {"telegram_bot_token": "test-token"}
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)


def make_event(id="1", **overrides):
    from musicevent_notificator.domain.models import Event

    defaults = dict(
        id=id,
        title="Rave Night",
        date=datetime.now(UTC) + timedelta(days=5),
        content_url=f"/events/{id}",
        venue_name="Grelle Forelle",
        area_name="Vienna",
        artists=[],
        genres=[],
    )
    defaults.update(overrides)
    return Event(**defaults)


async def test_no_watchlist_means_no_notifications():
    event = make_event(artists=["Amelie Lens"])
    state_store = FakeStateStore(State())
    messenger = FakeMessenger()

    await main.run(
        make_settings(),
        FakeEventSource({VIENNA_AREA_ID: [event]}),
        FakeWatchLookup(),
        messenger,
        state_store,
    )

    assert messenger.sent == []
    assert state_store.saved.notified_events == {}


async def test_watch_command_triggers_notification_in_same_run():
    event = make_event(artists=["Amelie Lens"])
    state = State(authorized_chat_id=111)
    update = TelegramUpdate(update_id=1, chat_id=111, text="/watch artist Amelie Lens")
    messenger = FakeMessenger(updates=[update])
    state_store = FakeStateStore(state)

    await main.run(
        make_settings(),
        FakeEventSource({VIENNA_AREA_ID: [event]}),
        FakeWatchLookup(),
        messenger,
        state_store,
    )

    texts = [text for _, text in messenger.sent]
    assert any("Added" in t for t in texts)
    assert any("Rave Night" in t for t in texts)
    assert not any("No upcoming events found" in t for t in texts)
    assert "1" in state_store.saved.notified_events


async def test_watch_command_with_no_matches_gets_a_no_matches_reply():
    # No events at all are fetched for Vienna, so the new rule has nothing to match.
    state = State(authorized_chat_id=111)
    update = TelegramUpdate(update_id=1, chat_id=111, text="/watch artist Amelie Lens")
    messenger = FakeMessenger(updates=[update])
    state_store = FakeStateStore(state)

    await main.run(
        make_settings(),
        FakeEventSource({VIENNA_AREA_ID: []}),
        FakeWatchLookup(),
        messenger,
        state_store,
    )

    texts = [text for _, text in messenger.sent]
    assert any("Added" in t for t in texts)
    assert any("No upcoming events found for artist: Amelie Lens" in t for t in texts)
    assert state_store.saved.notified_events == {}


async def test_rerun_does_not_repeat_the_no_matches_reply():
    # The rule already exists from a previous run (no /watch this time), and
    # still has no matches - a plain rerun (manual, or the daily launchd
    # tick) must not re-announce "no matches yet" every time.
    state = State(
        authorized_chat_id=111,
        watchlist=[WatchRule(type="artist", value="Amelie Lens")],
    )
    messenger = FakeMessenger(updates=[])  # no new Telegram messages this run
    state_store = FakeStateStore(state)

    await main.run(
        make_settings(),
        FakeEventSource({VIENNA_AREA_ID: []}),
        FakeWatchLookup(),
        messenger,
        state_store,
    )

    assert messenger.sent == []


async def test_watch_artist_gets_ra_profile_confirmation_when_found():
    state = State(authorized_chat_id=111)
    update = TelegramUpdate(update_id=1, chat_id=111, text="/watch artist Amelie Lens")
    messenger = FakeMessenger(updates=[update])
    state_store = FakeStateStore(state)
    watch_lookup = FakeWatchLookup(
        artist_matches={
            "Amelie Lens": ArtistMatch(name="Amelie Lens", profile_url="https://ra.co/dj/amelielens")
        }
    )

    await main.run(
        make_settings(),
        FakeEventSource({VIENNA_AREA_ID: []}),
        watch_lookup,
        messenger,
        state_store,
    )

    texts = [text for _, text in messenger.sent]
    assert any("Closest RA match: Amelie Lens" in t and "ra.co/dj/amelielens" in t for t in texts)
    assert watch_lookup.calls == [("artist", "Amelie Lens")]


async def test_watch_genre_gets_ra_genre_confirmation_when_found():
    state = State(authorized_chat_id=111)
    update = TelegramUpdate(update_id=1, chat_id=111, text="/watch genre Techno")
    messenger = FakeMessenger(updates=[update])
    state_store = FakeStateStore(state)
    watch_lookup = FakeWatchLookup(
        genre_matches={"Techno": GenreMatch(name="Techno", profile_url="https://ra.co/music/genre/techno")}
    )

    await main.run(
        make_settings(),
        FakeEventSource({VIENNA_AREA_ID: []}),
        watch_lookup,
        messenger,
        state_store,
    )

    texts = [text for _, text in messenger.sent]
    assert any("Matched RA genre: Techno" in t and "ra.co/music/genre/techno" in t for t in texts)
    assert ("genre", "Techno") in watch_lookup.calls


async def test_watch_location_gets_ra_location_confirmation_when_found():
    state = State(authorized_chat_id=111)
    update = TelegramUpdate(update_id=1, chat_id=111, text="/watch location Grelle Forelle")
    messenger = FakeMessenger(updates=[update])
    state_store = FakeStateStore(state)
    watch_lookup = FakeWatchLookup(
        location_matches={
            "Grelle Forelle": LocationMatch(
                name="Grelle Forelle", kind="venue", profile_url="https://ra.co/clubs/55135"
            )
        }
    )

    await main.run(
        make_settings(),
        FakeEventSource({VIENNA_AREA_ID: []}),
        watch_lookup,
        messenger,
        state_store,
    )

    texts = [text for _, text in messenger.sent]
    assert any(
        "Closest RA match: Grelle Forelle (venue)" in t and "ra.co/clubs/55135" in t for t in texts
    )
    assert ("location", "Grelle Forelle") in watch_lookup.calls


async def test_watch_gets_fallback_message_when_ra_has_no_match():
    state = State(authorized_chat_id=111)
    update = TelegramUpdate(update_id=1, chat_id=111, text="/watch artist Asdkjfhqwkejh")
    messenger = FakeMessenger(updates=[update])
    state_store = FakeStateStore(state)
    watch_lookup = FakeWatchLookup()  # no matches configured for anything

    await main.run(
        make_settings(),
        FakeEventSource({VIENNA_AREA_ID: []}),
        watch_lookup,
        messenger,
        state_store,
    )

    texts = [text for _, text in messenger.sent]
    assert any("Couldn't find a matching artist" in t for t in texts)


async def test_watch_lookup_failure_does_not_break_the_run():
    state = State(authorized_chat_id=111)
    update = TelegramUpdate(update_id=1, chat_id=111, text="/watch artist Amelie Lens")
    messenger = FakeMessenger(updates=[update])
    state_store = FakeStateStore(state)
    watch_lookup = FakeWatchLookup(raise_for={("artist", "Amelie Lens")})

    await main.run(
        make_settings(),
        FakeEventSource({VIENNA_AREA_ID: []}),
        watch_lookup,
        messenger,
        state_store,
    )

    texts = [text for _, text in messenger.sent]
    assert any("Added" in t for t in texts)  # the run completes and still confirms the add
    assert state_store.saved is not None  # and state still gets saved


async def test_already_notified_event_is_not_resent():
    event = make_event(artists=["Amelie Lens"])
    state = State(
        authorized_chat_id=111,
        watchlist=[WatchRule(type="artist", value="Amelie Lens")],
        notified_events={"1": event.date},
    )
    messenger = FakeMessenger()
    state_store = FakeStateStore(state)

    await main.run(
        make_settings(),
        FakeEventSource({VIENNA_AREA_ID: [event]}),
        FakeWatchLookup(),
        messenger,
        state_store,
    )

    assert messenger.sent == []


async def test_one_area_failure_does_not_block_other_cities():
    vienna_event = make_event(id="1", artists=["Amelie Lens"])
    state = State(authorized_chat_id=111, watchlist=[WatchRule(type="artist", value="Amelie Lens")])
    event_source = FakeEventSource(
        {VIENNA_AREA_ID: [vienna_event]},
        raise_for={MUNICH_AREA_ID},
    )
    messenger = FakeMessenger()
    state_store = FakeStateStore(state)

    await main.run(make_settings(), event_source, FakeWatchLookup(), messenger, state_store)

    assert "1" in state_store.saved.notified_events
    assert (MUNICH_AREA_ID, 60) in event_source.calls  # Munich was still attempted


async def test_message_from_unauthorized_chat_is_ignored():
    state = State(authorized_chat_id=111)
    update = TelegramUpdate(update_id=1, chat_id=999, text="/watch artist Test")
    messenger = FakeMessenger(updates=[update])
    state_store = FakeStateStore(state)

    await main.run(make_settings(), FakeEventSource({}), FakeWatchLookup(), messenger, state_store)

    assert state_store.saved.watchlist == []
    assert messenger.sent == []


async def test_first_start_claims_the_bot():
    state = State()
    update = TelegramUpdate(update_id=1, chat_id=555, text="/start")
    messenger = FakeMessenger(updates=[update])
    state_store = FakeStateStore(state)

    await main.run(make_settings(), FakeEventSource({}), FakeWatchLookup(), messenger, state_store)

    assert state_store.saved.authorized_chat_id == 555
    assert len(messenger.sent) == 1


async def test_pre_claim_non_start_message_is_ignored():
    state = State()
    update = TelegramUpdate(update_id=1, chat_id=555, text="/watch artist Test")
    messenger = FakeMessenger(updates=[update])
    state_store = FakeStateStore(state)

    await main.run(make_settings(), FakeEventSource({}), FakeWatchLookup(), messenger, state_store)

    assert state_store.saved.authorized_chat_id is None
    assert state_store.saved.watchlist == []
    assert messenger.sent == []


async def test_full_run_persists_updated_state():
    event = make_event(id="1", artists=["Amelie Lens"])
    state = State(authorized_chat_id=111)
    update = TelegramUpdate(update_id=42, chat_id=111, text="/watch artist Amelie Lens")
    messenger = FakeMessenger(updates=[update])
    state_store = FakeStateStore(state)

    await main.run(
        make_settings(),
        FakeEventSource({VIENNA_AREA_ID: [event]}),
        FakeWatchLookup(),
        messenger,
        state_store,
    )

    saved = state_store.saved
    assert saved.telegram_update_offset == 43
    assert saved.watchlist == [WatchRule(type="artist", value="Amelie Lens")]
    assert "1" in saved.notified_events


async def test_unhandled_exception_triggers_best_effort_failure_alert():
    class ExplodingMessenger(FakeMessenger):
        async def get_updates(self, offset):
            raise RuntimeError("telegram down")

    state = State(authorized_chat_id=111)
    messenger = ExplodingMessenger()
    state_store = FakeStateStore(state)

    with pytest.raises(RuntimeError):
        await main.run(make_settings(), FakeEventSource({}), FakeWatchLookup(), messenger, state_store)

    assert any("Daily run failed" in text for _, text in messenger.sent)


async def test_failure_alert_is_skipped_without_a_known_chat_id():
    class ExplodingMessenger(FakeMessenger):
        async def get_updates(self, offset):
            raise RuntimeError("telegram down")

    state = State()  # no authorized_chat_id yet
    messenger = ExplodingMessenger()
    state_store = FakeStateStore(state)

    with pytest.raises(RuntimeError):
        await main.run(make_settings(), FakeEventSource({}), FakeWatchLookup(), messenger, state_store)

    assert messenger.sent == []


async def test_expired_notified_events_are_pruned_via_real_state_store(tmp_path):
    state_path = tmp_path / "state.json"
    state_store = JsonStateStore(state_path)
    past = datetime.now(UTC) - timedelta(days=1)
    state_store.save(State(notified_events={"old": past}, authorized_chat_id=111))

    messenger = FakeMessenger()

    await main.run(make_settings(), FakeEventSource({}), FakeWatchLookup(), messenger, state_store)

    reloaded = state_store.load()
    assert "old" not in reloaded.notified_events
