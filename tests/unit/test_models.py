from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from musicevent_notificator.domain.models import Event, State, WatchRule


def test_watch_rule_rejects_invalid_type():
    with pytest.raises(ValidationError):
        WatchRule(type="promoter", value="x")


def test_watch_rule_accepts_valid_types():
    for type_ in ("artist", "genre", "location"):
        rule = WatchRule(type=type_, value="x")
        assert rule.type == type_


def test_event_url_property():
    event = Event(
        id="1",
        title="T",
        date=datetime(2026, 1, 1, tzinfo=UTC),
        content_url="/events/1",
        venue_name="V",
        area_name="Vienna",
    )
    assert event.url == "https://ra.co/events/1"


def test_event_defaults():
    event = Event(
        id="1",
        title="T",
        date=datetime(2026, 1, 1, tzinfo=UTC),
        content_url="/events/1",
        venue_name="V",
        area_name="Vienna",
    )
    assert event.artists == []
    assert event.genres == []
    assert event.attending == 0
    assert event.start_time is None


def test_state_roundtrips_through_json():
    state = State(
        watchlist=[WatchRule(type="artist", value="Amelie Lens")],
        notified_events={"1": datetime(2026, 1, 1, tzinfo=UTC)},
        authorized_chat_id=111,
        telegram_update_offset=42,
    )

    restored = State.model_validate_json(state.model_dump_json())

    assert restored == state


def test_state_defaults_are_empty():
    state = State()
    assert state.watchlist == []
    assert state.notified_events == {}
    assert state.authorized_chat_id is None
    assert state.telegram_update_offset is None
