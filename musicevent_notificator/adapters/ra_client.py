"""Adapter for Resident Advisor's internal GraphQL API (https://ra.co/graphql).

RA's website HTML is behind DataDome bot protection, but the GraphQL
endpoint the site itself calls is not - plain POST requests work with a
browser-like User-Agent and a ra.co Referer, no auth/API key required. See
CLAUDE.md for how this was discovered and validated.

This module is the anti-corruption layer for RA: raw JSON is parsed into
the `_Raw*` models below (mirroring RA's actual field names) before being
explicitly mapped into the domain `Event`. A shape change on RA's side
fails loudly here, as a Pydantic validation error, instead of silently or
confusingly deeper in domain code.
"""

import logging
import time
from datetime import UTC, datetime, timedelta

import httpx
from pydantic import BaseModel, ConfigDict, Field

from musicevent_notificator.domain.models import ArtistMatch, Event, GenreMatch, LocationMatch

logger = logging.getLogger(__name__)

GRAPHQL_URL = "https://ra.co/graphql"
PAGE_SIZE = 20
REQUEST_DELAY_SECONDS = 1.0

HEADERS = {
    "Content-Type": "application/json",
    "Referer": "https://ra.co/events/de/berlin",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:106.0) "
        "Gecko/20100101 Firefox/106.0"
    ),
}

EVENT_LISTINGS_QUERY = (
    "query GET_EVENT_LISTINGS("
    "$filters: FilterInputDtoInput, $filterOptions: FilterOptionsInputDtoInput, "
    "$page: Int, $pageSize: Int) {"
    "eventListings(filters: $filters, filterOptions: $filterOptions, "
    "pageSize: $pageSize, page: $page) {"
    "data {"
    "id listingDate "
    "event { id date startTime endTime title contentUrl attending "
    "venue { id name contentUrl } artists { id name } genres { id name } "
    "area { id name } } "
    "} totalResults } }"
)


class _RawArtist(BaseModel):
    id: str
    name: str


class _RawGenre(BaseModel):
    id: str
    name: str


class _RawVenue(BaseModel):
    id: str
    name: str


class _RawArea(BaseModel):
    id: str
    name: str


class _RawEvent(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    title: str
    date: datetime
    start_time: datetime | None = Field(default=None, alias="startTime")
    content_url: str = Field(alias="contentUrl")
    attending: int = 0
    venue: _RawVenue | None = None
    area: _RawArea | None = None
    artists: list[_RawArtist] = Field(default_factory=list)
    genres: list[_RawGenre] = Field(default_factory=list)


class _RawListing(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    listing_date: datetime = Field(alias="listingDate")
    event: _RawEvent


class _RawEventListings(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    data: list[_RawListing]
    total_results: int = Field(alias="totalResults")


class _RawResponseData(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    event_listings: _RawEventListings = Field(alias="eventListings")


class _RawGraphQLResponse(BaseModel):
    data: _RawResponseData | None = None
    errors: list[dict] | None = None


class _RawSearchResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    value: str
    content_url: str | None = Field(default=None, alias="contentUrl")
    score: float | None = None
    search_type: str | None = Field(default=None, alias="searchType")


class _RawSearchResponseData(BaseModel):
    search: list[_RawSearchResult]


class _RawSearchResponse(BaseModel):
    data: _RawSearchResponseData | None = None
    errors: list[dict] | None = None


class _RawGenreTaxonomyEntry(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str
    content_url: str | None = Field(default=None, alias="contentUrl")


class _RawGenresResponseData(BaseModel):
    genres: list[_RawGenreTaxonomyEntry]


class _RawGenresResponse(BaseModel):
    data: _RawGenresResponseData | None = None
    errors: list[dict] | None = None


ARTIST_SEARCH_QUERY = (
    "query GET_ARTIST_SEARCH($searchTerm: String!, $limit: Int) {"
    "search(searchTerm: $searchTerm, limit: $limit, indices: [ARTIST]) {"
    "id value contentUrl score searchType } }"
)

# RA's search index for venues is (confusingly) named CLUB, not VENUE -
# combining it with AREA lets a single "location" watch value resolve to
# either a specific venue or a whole city, matching how domain.matcher's
# location rule already checks both.
LOCATION_SEARCH_QUERY = (
    "query GET_LOCATION_SEARCH($searchTerm: String!, $limit: Int) {"
    "search(searchTerm: $searchTerm, limit: $limit, indices: [CLUB, AREA]) {"
    "id value contentUrl score searchType } }"
)

# RA's genre list is a small, fixed taxonomy (~70 entries) with no search
# ranking of its own - `find_genre` fetches the whole thing and matches
# locally using the same substring rule domain.matcher uses for genres.
GENRES_QUERY = "query GET_GENRES { genres { name contentUrl } }"


def _build_payload(area_id: int, date_from: datetime, date_to: datetime, page: int) -> dict:
    return {
        "operationName": "GET_EVENT_LISTINGS",
        "variables": {
            "filters": {
                "areas": {"eq": area_id},
                "listingDate": {
                    "gte": date_from.strftime("%Y-%m-%dT00:00:00.000Z"),
                    "lte": date_to.strftime("%Y-%m-%dT23:59:59.999Z"),
                },
            },
            "filterOptions": {"genre": True},
            "pageSize": PAGE_SIZE,
            "page": page,
        },
        "query": EVENT_LISTINGS_QUERY,
    }


def _to_domain_event(raw: _RawListing) -> Event:
    event = raw.event
    return Event(
        id=str(event.id),
        title=event.title,
        date=event.date,
        start_time=event.start_time,
        content_url=event.content_url,
        venue_name=event.venue.name if event.venue else "",
        area_name=event.area.name if event.area else "",
        artists=[artist.name for artist in event.artists],
        genres=[genre.name for genre in event.genres],
        attending=event.attending,
    )


def fetch_events(
    area_id: int,
    days_ahead: int,
    client: httpx.Client | None = None,
) -> list[Event]:
    """Fetch all upcoming events for a single RA area ID, paginating until exhausted."""
    owns_client = client is None
    client = client or httpx.Client(timeout=30.0)
    try:
        date_from = datetime.now(UTC)
        date_to = date_from + timedelta(days=days_ahead)

        events: list[Event] = []
        page = 1
        while True:
            payload = _build_payload(area_id, date_from, date_to, page)
            response = client.post(GRAPHQL_URL, headers=HEADERS, json=payload)
            response.raise_for_status()

            parsed = _RawGraphQLResponse.model_validate(response.json())
            if parsed.data is None:
                raise RuntimeError(f"RA GraphQL error for area {area_id}: {parsed.errors}")

            listings = parsed.data.event_listings.data
            if not listings:
                break

            events.extend(_to_domain_event(listing) for listing in listings)
            logger.debug("area %s page %s: %d events", area_id, page, len(listings))

            if len(listings) < PAGE_SIZE:
                break

            page += 1
            time.sleep(REQUEST_DELAY_SECONDS)

        return events
    finally:
        if owns_client:
            client.close()


def search_artist(name: str, client: httpx.Client | None = None) -> ArtistMatch | None:
    """Looks up `name` against RA's artist search and returns its single
    closest match (RA already returns results ranked by relevance score,
    highest first) - or None if nothing was found. Used to let the user
    confirm, right after /watch artist, which real RA artist profile their
    text actually resolved to (name substrings can be ambiguous, e.g.
    "Ben" resolving to "Ben Böhmer" rather than "Ben Klock").
    """
    owns_client = client is None
    client = client or httpx.Client(timeout=30.0)
    try:
        payload = {
            "operationName": "GET_ARTIST_SEARCH",
            "variables": {"searchTerm": name, "limit": 5},
            "query": ARTIST_SEARCH_QUERY,
        }
        response = client.post(GRAPHQL_URL, headers=HEADERS, json=payload)
        response.raise_for_status()

        parsed = _RawSearchResponse.model_validate(response.json())
        if parsed.data is None:
            raise RuntimeError(f"RA GraphQL error searching for artist {name!r}: {parsed.errors}")

        results = parsed.data.search
        if not results or not results[0].content_url:
            return None

        best = results[0]
        return ArtistMatch(name=best.value, profile_url=f"https://ra.co{best.content_url}")
    finally:
        if owns_client:
            client.close()


def search_location(name: str, client: httpx.Client | None = None) -> LocationMatch | None:
    """Looks up `name` against RA's venue+area search (combined, ranked
    together) and returns the single closest match, or None. Used to let
    the user confirm, right after /watch location, whether their text
    resolved to a specific venue or to a whole city/area.
    """
    owns_client = client is None
    client = client or httpx.Client(timeout=30.0)
    try:
        payload = {
            "operationName": "GET_LOCATION_SEARCH",
            "variables": {"searchTerm": name, "limit": 5},
            "query": LOCATION_SEARCH_QUERY,
        }
        response = client.post(GRAPHQL_URL, headers=HEADERS, json=payload)
        response.raise_for_status()

        parsed = _RawSearchResponse.model_validate(response.json())
        if parsed.data is None:
            raise RuntimeError(f"RA GraphQL error searching for location {name!r}: {parsed.errors}")

        results = parsed.data.search
        if not results or not results[0].content_url:
            return None

        best = results[0]
        kind = "venue" if best.search_type == "VENUE" else "area"
        return LocationMatch(name=best.value, kind=kind, profile_url=f"https://ra.co{best.content_url}")
    finally:
        if owns_client:
            client.close()


def list_genres(client: httpx.Client | None = None) -> list[GenreMatch]:
    """Fetches RA's whole fixed genre taxonomy."""
    owns_client = client is None
    client = client or httpx.Client(timeout=30.0)
    try:
        payload = {"operationName": "GET_GENRES", "variables": {}, "query": GENRES_QUERY}
        response = client.post(GRAPHQL_URL, headers=HEADERS, json=payload)
        response.raise_for_status()

        parsed = _RawGenresResponse.model_validate(response.json())
        if parsed.data is None:
            raise RuntimeError(f"RA GraphQL error listing genres: {parsed.errors}")

        return [
            GenreMatch(name=genre.name, profile_url=f"https://ra.co{genre.content_url}")
            for genre in parsed.data.genres
            if genre.content_url
        ]
    finally:
        if owns_client:
            client.close()


def find_genre(value: str, client: httpx.Client | None = None) -> GenreMatch | None:
    """Matches `value` against RA's genre taxonomy using the same
    case-insensitive substring rule domain.matcher uses for genre rules,
    so the confirmation reflects what will actually match events later.
    Prefers an exact match, else the shortest (most specific) candidate.
    """
    needle = value.strip().lower()
    candidates = [genre for genre in list_genres(client=client) if needle in genre.name.lower()]
    if not candidates:
        return None

    exact = [genre for genre in candidates if genre.name.lower() == needle]
    if exact:
        return exact[0]
    return min(candidates, key=lambda genre: len(genre.name))


class RAClient:
    """Thin class wrapper so this module satisfies the `EventSource` and
    `WatchLookup` ports (objects with `fetch_events`/`find_artist`/
    `find_genre`/`find_location` instance methods). The module-level
    functions above stay free-standing so tests (and the opt-in live smoke
    test) can call them directly without constructing this.
    """

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client

    def fetch_events(self, area_id: int, days_ahead: int) -> list[Event]:
        return fetch_events(area_id, days_ahead, client=self._client)

    def find_artist(self, name: str) -> ArtistMatch | None:
        return search_artist(name, client=self._client)

    def find_genre(self, value: str) -> GenreMatch | None:
        return find_genre(value, client=self._client)

    def find_location(self, value: str) -> LocationMatch | None:
        return search_location(value, client=self._client)
