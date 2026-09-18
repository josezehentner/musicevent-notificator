from musicevent_notificator import commands
from musicevent_notificator.domain.models import State, WatchRule


def test_start_sets_chat_id_only_when_unset():
    state = State()
    commands.handle_start(state, 111, [])
    assert state.authorized_chat_id == 111

    commands.handle_start(state, 222, [])
    assert state.authorized_chat_id == 111


def test_watch_adds_rule_and_confirms():
    state = State()
    reply = commands.handle_watch(state, 111, ["artist", "Amelie", "Lens"])
    assert state.watchlist == [WatchRule(type="artist", value="Amelie Lens")]
    assert "Added" in reply


def test_watch_duplicate_is_reported_not_duplicated():
    state = State(watchlist=[WatchRule(type="artist", value="Amelie Lens")])
    reply = commands.handle_watch(state, 111, ["artist", "amelie", "lens"])
    assert len(state.watchlist) == 1
    assert "Already watching" in reply


def test_watch_rejects_invalid_type():
    state = State()
    reply = commands.handle_watch(state, 111, ["promoter", "x"])
    assert state.watchlist == []
    assert "Usage" in reply


def test_watch_rejects_missing_value():
    state = State()
    reply = commands.handle_watch(state, 111, ["artist"])
    assert state.watchlist == []
    assert "Usage" in reply


def test_unwatch_removes_existing_rule():
    state = State(watchlist=[WatchRule(type="genre", value="Techno")])
    reply = commands.handle_unwatch(state, 111, ["genre", "techno"])
    assert state.watchlist == []
    assert "Removed" in reply


def test_unwatch_missing_rule_is_a_clean_noop():
    state = State()
    reply = commands.handle_unwatch(state, 111, ["genre", "Techno"])
    assert state.watchlist == []
    assert "Not watching" in reply


def test_list_reports_empty_watchlist():
    state = State()
    reply = commands.handle_list(state, 111, [])
    assert "empty" in reply.lower()


def test_list_groups_by_type():
    state = State(
        watchlist=[
            WatchRule(type="artist", value="Amelie Lens"),
            WatchRule(type="genre", value="Techno"),
        ]
    )
    reply = commands.handle_list(state, 111, [])
    assert "artist: Amelie Lens" in reply
    assert "genre: Techno" in reply


def test_help_mentions_watch_command():
    state = State()
    reply = commands.handle_help(state, 111, [])
    assert "/watch" in reply


def test_dispatch_table_routes_watch_command():
    state = State()
    reply = commands.handle_message(state, 111, "/watch artist Amelie Lens")
    assert state.watchlist == [WatchRule(type="artist", value="Amelie Lens")]
    assert "Added" in reply


def test_dispatch_table_routes_list_command():
    state = State(watchlist=[WatchRule(type="genre", value="Techno")])
    reply = commands.handle_message(state, 111, "/list")
    assert "genre: Techno" in reply


def test_dispatch_unrecognized_command():
    state = State()
    reply = commands.handle_message(state, 111, "/bogus")
    assert "didn't understand" in reply.lower()


def test_dispatch_non_command_text():
    state = State()
    reply = commands.handle_message(state, 111, "hello there")
    assert "only understand commands" in reply.lower()


def test_dispatch_bare_slash():
    state = State()
    reply = commands.handle_message(state, 111, "/")
    assert "didn't understand" in reply.lower()
