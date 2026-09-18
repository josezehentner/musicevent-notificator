"""Ports: the interfaces the domain/orchestration layer depends on, never
the concrete adapters. `main.py` is the only place concrete adapters get
constructed and handed in as these types.
"""

from typing import Protocol

from musicevent_notificator.domain.models import (
    ArtistMatch,
    Event,
    GenreMatch,
    LocationMatch,
    State,
    TelegramUpdate,
)


class EventSource(Protocol):
    def fetch_events(self, area_id: int, days_ahead: int) -> list[Event]: ...


class WatchLookup(Protocol):
    """Resolves a just-added watch rule's typed text against RA's own
    entities, so the user can be shown what it actually matched - one
    method per watch rule type, all implemented by the RA adapter.
    """

    def find_artist(self, name: str) -> ArtistMatch | None: ...

    def find_genre(self, value: str) -> GenreMatch | None: ...

    def find_location(self, value: str) -> LocationMatch | None: ...


class Messenger(Protocol):
    async def send(self, chat_id: int, text: str) -> None: ...

    async def get_updates(self, offset: int | None) -> list[TelegramUpdate]: ...


class StateStore(Protocol):
    def load(self) -> State: ...

    def save(self, state: State) -> None: ...
