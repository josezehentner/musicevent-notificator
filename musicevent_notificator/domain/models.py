from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class City(BaseModel):
    label: str
    area_id: int
    # True when this area_id is a country-wide RA catch-all rather than a
    # dedicated city area (RA has no distinct area for Salzburg or Graz).
    # See CLAUDE.md for why.
    country_wide: bool = False


class Event(BaseModel):
    id: str
    title: str
    date: datetime
    start_time: datetime | None = None
    content_url: str
    venue_name: str
    area_name: str
    artists: list[str] = Field(default_factory=list)
    genres: list[str] = Field(default_factory=list)
    attending: int = 0

    @property
    def url(self) -> str:
        return f"https://ra.co{self.content_url}"


class WatchRule(BaseModel):
    type: Literal["artist", "genre", "location"]
    value: str


class ArtistMatch(BaseModel):
    """RA's closest known artist for a searched name - shown to the user
    right after /watch artist so they can confirm it's who they meant.
    """

    name: str
    profile_url: str


class GenreMatch(BaseModel):
    """RA's closest known genre (from RA's fixed genre taxonomy) for a
    searched value - shown to the user right after /watch genre.
    """

    name: str
    profile_url: str


class LocationMatch(BaseModel):
    """RA's closest known venue or area for a searched value - shown to
    the user right after /watch location.
    """

    name: str
    kind: Literal["venue", "area"]
    profile_url: str


class TelegramUpdate(BaseModel):
    """Minimal shape commands.py needs, mapped from PTB's richer Update."""

    update_id: int
    chat_id: int
    text: str


class State(BaseModel):
    watchlist: list[WatchRule] = Field(default_factory=list)
    # RA event id -> the event's own date, kept only so it can be pruned
    # once the event has passed.
    notified_events: dict[str, datetime] = Field(default_factory=dict)
    authorized_chat_id: int | None = None
    telegram_update_offset: int | None = None
