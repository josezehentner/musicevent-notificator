"""Pure matching logic: does an event belong to a city, and does it satisfy
the watchlist? No I/O, no dependencies beyond the domain models themselves.
"""

from musicevent_notificator.domain.models import City, Event, WatchRule


def _contains(haystack: str, needle: str) -> bool:
    return needle.strip().lower() in haystack.lower()


def _belongs_to_city(event: Event, city: City) -> bool:
    if not city.country_wide:
        return True
    # RA has no dedicated area for this city (e.g. Salzburg, Graz) - the
    # event was fetched via a country-wide area, so it's only treated as
    # belonging to `city` if the city name shows up in the venue or title.
    # Best-effort: see the Salzburg/Graz coverage caveat in CLAUDE.md.
    return _contains(event.venue_name, city.label) or _contains(event.title, city.label)


def _rule_matches(event: Event, city: City, rule: WatchRule) -> bool:
    if rule.type == "artist":
        return any(_contains(artist, rule.value) for artist in event.artists)
    if rule.type == "genre":
        return any(_contains(genre, rule.value) for genre in event.genres)
    if rule.type == "location":
        return _contains(event.venue_name, rule.value) or _contains(city.label, rule.value)
    return False


def matches(event: Event, city: City, rules: list[WatchRule]) -> bool:
    """An event matches if it belongs to `city` and satisfies at least one
    watch rule (OR across rules). An empty watchlist matches nothing.
    """
    if not _belongs_to_city(event, city):
        return False
    return any(_rule_matches(event, city, rule) for rule in rules)
