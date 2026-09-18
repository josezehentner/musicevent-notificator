"""In-memory implementations of the `EventSource`, `Messenger` and
`StateStore` ports, used across unit and integration tests instead of any
real network/filesystem I/O.
"""

from musicevent_notificator.domain.models import (
    ArtistMatch,
    Event,
    GenreMatch,
    LocationMatch,
    State,
    TelegramUpdate,
)


class FakeEventSource:
    def __init__(
        self,
        events_by_area: dict[int, list[Event]] | None = None,
        raise_for: set[int] | None = None,
    ) -> None:
        self._events_by_area = events_by_area or {}
        self._raise_for = raise_for or set()
        self.calls: list[tuple[int, int]] = []

    def fetch_events(self, area_id: int, days_ahead: int) -> list[Event]:
        self.calls.append((area_id, days_ahead))
        if area_id in self._raise_for:
            raise RuntimeError(f"simulated RA failure for area_id={area_id}")
        return self._events_by_area.get(area_id, [])


class FakeWatchLookup:
    """Fake for the `WatchLookup` port. `raise_for` entries are
    (rule_type, value) pairs, e.g. {("artist", "Ben")}.
    """

    def __init__(
        self,
        artist_matches: dict[str, ArtistMatch] | None = None,
        genre_matches: dict[str, GenreMatch] | None = None,
        location_matches: dict[str, LocationMatch] | None = None,
        raise_for: set[tuple[str, str]] | None = None,
    ) -> None:
        self._artist_matches = artist_matches or {}
        self._genre_matches = genre_matches or {}
        self._location_matches = location_matches or {}
        self._raise_for = raise_for or set()
        self.calls: list[tuple[str, str]] = []

    def _lookup(self, kind: str, value: str, matches: dict) -> object | None:
        self.calls.append((kind, value))
        if (kind, value) in self._raise_for:
            raise RuntimeError(f"simulated {kind} lookup failure for {value!r}")
        return matches.get(value)

    def find_artist(self, name: str) -> ArtistMatch | None:
        return self._lookup("artist", name, self._artist_matches)

    def find_genre(self, value: str) -> GenreMatch | None:
        return self._lookup("genre", value, self._genre_matches)

    def find_location(self, value: str) -> LocationMatch | None:
        return self._lookup("location", value, self._location_matches)


class FakeMessenger:
    def __init__(self, updates: list[TelegramUpdate] | None = None) -> None:
        self._updates = updates or []
        self.sent: list[tuple[int, str]] = []

    async def send(self, chat_id: int, text: str) -> None:
        self.sent.append((chat_id, text))

    async def get_updates(self, offset: int | None) -> list[TelegramUpdate]:
        return self._updates


class FakeStateStore:
    def __init__(self, state: State | None = None) -> None:
        self._state = state or State()
        self.saved: State | None = None

    def load(self) -> State:
        return self._state

    def save(self, state: State) -> None:
        self.saved = state
