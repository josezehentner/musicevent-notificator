import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from musicevent_notificator.adapters import ra_client

FIXTURE_PATH = Path(__file__).parent.parent / "fixtures" / "ra_event_listings_response.json"


def _mock_response(payload: dict) -> MagicMock:
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json.return_value = payload
    return response


def _raw_listing(i: int) -> dict:
    return {
        "id": str(i),
        "listingDate": "2026-10-01T00:00:00.000",
        "event": {
            "id": str(i),
            "title": f"Event {i}",
            "date": "2026-10-01T00:00:00.000",
            "startTime": None,
            "contentUrl": f"/events/{i}",
            "attending": 0,
            "venue": {"id": "1", "name": "Venue"},
            "area": {"id": "450", "name": "Vienna"},
            "artists": [],
            "genres": [],
        },
    }


def test_fetch_events_parses_fixture_into_domain_events():
    payload = json.loads(FIXTURE_PATH.read_text())
    client = MagicMock()
    client.post.return_value = _mock_response(payload)

    events = ra_client.fetch_events(area_id=450, days_ahead=60, client=client)

    assert len(events) == 3
    assert events[0].title == "Summer series at ZOKU"
    assert events[0].genres == ["Progressive House"]
    assert events[0].venue_name == "Zoku Hotel Vienna"
    assert events[0].url == "https://ra.co/events/2391918"

    donnerstag = next(e for e in events if e.title == "Donnerstag Nacht")
    assert donnerstag.genres == []  # empty-genres case observed for real

    krachklub = next(e for e in events if e.title == "KRACHKLUB")
    assert krachklub.artists == ["ZEQ (1)", "WO.IZZY", "COBRA"]
    assert krachklub.genres == ["Trance", "Techno"]


def test_fetch_events_paginates_until_short_page(monkeypatch):
    monkeypatch.setattr(ra_client.time, "sleep", lambda _seconds: None)

    page1 = {
        "data": {
            "eventListings": {
                "data": [_raw_listing(i) for i in range(20)],
                "totalResults": 22,
            }
        }
    }
    page2 = {
        "data": {
            "eventListings": {
                "data": [_raw_listing(i) for i in range(20, 22)],
                "totalResults": 22,
            }
        }
    }
    client = MagicMock()
    client.post.side_effect = [_mock_response(page1), _mock_response(page2)]

    events = ra_client.fetch_events(area_id=450, days_ahead=60, client=client)

    assert len(events) == 22
    assert client.post.call_count == 2


def test_fetch_events_raises_clearly_on_malformed_response():
    bad_payload = {
        "data": {
            "eventListings": {
                "data": [{"id": "1", "listingDate": "2026-10-01T00:00:00.000", "event": {"id": "1"}}],
                "totalResults": 1,
            }
        }
    }
    client = MagicMock()
    client.post.return_value = _mock_response(bad_payload)

    with pytest.raises(ValidationError):
        ra_client.fetch_events(area_id=450, days_ahead=60, client=client)


def test_fetch_events_raises_on_graphql_error_response():
    error_payload = {"data": None, "errors": [{"message": "boom"}]}
    client = MagicMock()
    client.post.return_value = _mock_response(error_payload)

    with pytest.raises(RuntimeError):
        ra_client.fetch_events(area_id=450, days_ahead=60, client=client)


def test_ra_client_class_delegates_to_function(monkeypatch):
    called = {}

    def fake_fetch_events(area_id, days_ahead, client=None):
        called["args"] = (area_id, days_ahead)
        return []

    monkeypatch.setattr(ra_client, "fetch_events", fake_fetch_events)

    adapter = ra_client.RAClient()
    result = adapter.fetch_events(450, 60)

    assert result == []
    assert called["args"] == (450, 60)


def test_search_artist_returns_top_ranked_match():
    payload = {
        "data": {
            "search": [
                {"id": "53404", "value": "Ben Böhmer", "contentUrl": "/dj/benbohmer", "score": 100},
                {"id": "966", "value": "Ben Klock", "contentUrl": "/dj/benklock", "score": 99},
            ]
        }
    }
    client = MagicMock()
    client.post.return_value = _mock_response(payload)

    match = ra_client.search_artist("Ben", client=client)

    assert match.name == "Ben Böhmer"
    assert match.profile_url == "https://ra.co/dj/benbohmer"


def test_search_artist_returns_none_when_no_results():
    payload = {"data": {"search": []}}
    client = MagicMock()
    client.post.return_value = _mock_response(payload)

    assert ra_client.search_artist("Asdkjfhqwkejh", client=client) is None


def test_search_artist_returns_none_when_top_result_has_no_content_url():
    payload = {"data": {"search": [{"id": "1", "value": "Someone", "contentUrl": None, "score": 1}]}}
    client = MagicMock()
    client.post.return_value = _mock_response(payload)

    assert ra_client.search_artist("Someone", client=client) is None


def test_search_artist_raises_on_graphql_error_response():
    payload = {"data": None, "errors": [{"message": "boom"}]}
    client = MagicMock()
    client.post.return_value = _mock_response(payload)

    with pytest.raises(RuntimeError):
        ra_client.search_artist("Amelie Lens", client=client)


def test_ra_client_find_artist_delegates_to_function(monkeypatch):
    called = {}

    def fake_search_artist(name, client=None):
        called["name"] = name
        return None

    monkeypatch.setattr(ra_client, "search_artist", fake_search_artist)

    adapter = ra_client.RAClient()
    result = adapter.find_artist("Amelie Lens")

    assert result is None
    assert called["name"] == "Amelie Lens"


def test_search_location_returns_top_ranked_match_labeled_by_kind():
    payload = {
        "data": {
            "search": [
                {
                    "id": "450",
                    "value": "Vienna",
                    "contentUrl": "/guide/at/vienna",
                    "score": 112,
                    "searchType": "AREA",
                },
                {
                    "id": "12661",
                    "value": "Vienna City Beach Club",
                    "contentUrl": "/clubs/12661",
                    "score": 33,
                    "searchType": "VENUE",
                },
            ]
        }
    }
    client = MagicMock()
    client.post.return_value = _mock_response(payload)

    match = ra_client.search_location("Vienna", client=client)

    assert match.name == "Vienna"
    assert match.kind == "area"
    assert match.profile_url == "https://ra.co/guide/at/vienna"


def test_search_location_labels_venue_results_correctly():
    payload = {
        "data": {
            "search": [
                {"id": "55135", "value": "Grelle Forelle", "contentUrl": "/clubs/55135", "searchType": "VENUE"}
            ]
        }
    }
    client = MagicMock()
    client.post.return_value = _mock_response(payload)

    match = ra_client.search_location("Grelle Forelle", client=client)

    assert match.kind == "venue"
    assert match.profile_url == "https://ra.co/clubs/55135"


def test_search_location_returns_none_when_no_results():
    payload = {"data": {"search": []}}
    client = MagicMock()
    client.post.return_value = _mock_response(payload)

    assert ra_client.search_location("Nowhereville", client=client) is None


def test_ra_client_find_location_delegates_to_function(monkeypatch):
    called = {}

    def fake_search_location(name, client=None):
        called["name"] = name
        return None

    monkeypatch.setattr(ra_client, "search_location", fake_search_location)

    result = ra_client.RAClient().find_location("Grelle Forelle")

    assert result is None
    assert called["name"] == "Grelle Forelle"


def _genres_payload(names: list[str]) -> dict:
    return {
        "data": {
            "genres": [
                {"name": name, "contentUrl": f"/music/genre/{name.lower().replace(' ', '')}"}
                for name in names
            ]
        }
    }


def test_list_genres_parses_full_taxonomy():
    client = MagicMock()
    client.post.return_value = _mock_response(_genres_payload(["Techno", "Trance", "Tech House"]))

    genres = ra_client.list_genres(client=client)

    assert [g.name for g in genres] == ["Techno", "Trance", "Tech House"]
    assert genres[0].profile_url == "https://ra.co/music/genre/techno"


def test_find_genre_prefers_exact_match_over_substring_matches():
    client = MagicMock()
    client.post.return_value = _mock_response(
        _genres_payload(["House", "Tech House", "Deep House", "Afro House"])
    )

    match = ra_client.find_genre("house", client=client)

    assert match.name == "House"


def test_find_genre_falls_back_to_shortest_substring_match():
    client = MagicMock()
    client.post.return_value = _mock_response(_genres_payload(["Tech House", "Deep House"]))

    match = ra_client.find_genre("house", client=client)

    assert match.name in ("Tech House", "Deep House")  # both same length, either is fine
    assert "house" in match.name.lower()


def test_find_genre_returns_none_when_nothing_contains_the_value():
    client = MagicMock()
    client.post.return_value = _mock_response(_genres_payload(["Techno", "Trance"]))

    assert ra_client.find_genre("Drum and Bass", client=client) is None


def test_find_genre_raises_on_graphql_error_response():
    payload = {"data": None, "errors": [{"message": "boom"}]}
    client = MagicMock()
    client.post.return_value = _mock_response(payload)

    with pytest.raises(RuntimeError):
        ra_client.find_genre("Techno", client=client)


def test_ra_client_find_genre_delegates_to_function(monkeypatch):
    called = {}

    def fake_find_genre(value, client=None):
        called["value"] = value
        return None

    monkeypatch.setattr(ra_client, "find_genre", fake_find_genre)

    result = ra_client.RAClient().find_genre("Techno")

    assert result is None
    assert called["value"] == "Techno"
