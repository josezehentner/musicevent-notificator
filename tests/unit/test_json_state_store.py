from datetime import UTC, datetime, timedelta

import pytest

from musicevent_notificator.adapters.json_state_store import JsonStateStore
from musicevent_notificator.domain.models import State, WatchRule


def test_load_missing_file_returns_default_state(tmp_path):
    store = JsonStateStore(tmp_path / "state.json")
    assert store.load() == State()


def test_save_then_load_roundtrips(tmp_path):
    store = JsonStateStore(tmp_path / "state.json")
    state = State(
        watchlist=[WatchRule(type="artist", value="Amelie Lens")],
        authorized_chat_id=111,
        telegram_update_offset=7,
    )

    store.save(state)
    loaded = store.load()

    assert loaded.watchlist == state.watchlist
    assert loaded.authorized_chat_id == 111
    assert loaded.telegram_update_offset == 7


def test_save_creates_parent_directory(tmp_path):
    store = JsonStateStore(tmp_path / "nested" / "state.json")
    store.save(State())
    assert (tmp_path / "nested" / "state.json").exists()


def test_load_prunes_expired_notified_events(tmp_path):
    store = JsonStateStore(tmp_path / "state.json")
    past = datetime.now(UTC) - timedelta(days=1)
    future = datetime.now(UTC) + timedelta(days=1)
    store.save(State(notified_events={"expired": past, "upcoming": future}))

    loaded = store.load()

    assert "expired" not in loaded.notified_events
    assert "upcoming" in loaded.notified_events


def test_load_corrupt_file_raises_clearly(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{not valid json")
    store = JsonStateStore(path)

    with pytest.raises(ValueError, match="Corrupt state file"):
        store.load()
