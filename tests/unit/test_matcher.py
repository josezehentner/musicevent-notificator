from musicevent_notificator.domain.matcher import matches
from musicevent_notificator.domain.models import WatchRule


def test_empty_watchlist_matches_nothing(make_event, vienna):
    event = make_event()
    assert matches(event, vienna, []) is False


def test_artist_match_is_case_insensitive_substring(make_event, vienna):
    event = make_event(artists=["Amelie Lens"])
    rule = WatchRule(type="artist", value="amelie")
    assert matches(event, vienna, [rule]) is True


def test_artist_no_match(make_event, vienna):
    event = make_event(artists=["Charlotte de Witte"])
    rule = WatchRule(type="artist", value="Amelie Lens")
    assert matches(event, vienna, [rule]) is False


def test_genre_match(make_event, vienna):
    event = make_event(genres=["Techno", "Trance"])
    rule = WatchRule(type="genre", value="techno")
    assert matches(event, vienna, [rule]) is True


def test_genre_no_match_on_empty_genres(make_event, vienna):
    event = make_event(genres=[])
    rule = WatchRule(type="genre", value="Techno")
    assert matches(event, vienna, [rule]) is False


def test_location_matches_venue_name(make_event, vienna):
    event = make_event(venue_name="Grelle Forelle")
    rule = WatchRule(type="location", value="grelle")
    assert matches(event, vienna, [rule]) is True


def test_location_matches_city_label(make_event, vienna):
    event = make_event(venue_name="Some Unrelated Venue")
    rule = WatchRule(type="location", value="Vienna")
    assert matches(event, vienna, [rule]) is True


def test_rules_are_or_ed_together(make_event, vienna):
    event = make_event(artists=["Unknown DJ"], genres=["House"])
    rules = [
        WatchRule(type="artist", value="Amelie Lens"),
        WatchRule(type="genre", value="House"),
    ]
    assert matches(event, vienna, rules) is True


def test_country_wide_city_matches_when_name_in_venue(make_event, salzburg):
    event = make_event(venue_name="Rockhouse Salzburg", title="Rave Night")
    rule = WatchRule(type="genre", value="Techno")
    event = event.model_copy(update={"genres": ["Techno"]})
    assert matches(event, salzburg, [rule]) is True


def test_country_wide_city_matches_when_name_in_title(make_event, salzburg):
    event = make_event(venue_name="Some Club", title="Salzburg Underground Rave", genres=["Techno"])
    rule = WatchRule(type="genre", value="Techno")
    assert matches(event, salzburg, [rule]) is True


def test_country_wide_city_excludes_unrelated_event(make_event, salzburg):
    event = make_event(venue_name="Grelle Forelle", title="Vienna Rave", genres=["Techno"])
    rule = WatchRule(type="genre", value="Techno")
    assert matches(event, salzburg, [rule]) is False
