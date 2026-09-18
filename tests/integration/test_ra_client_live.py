"""Opt-in smoke test against the real RA API. Excluded from the default
`uv run pytest` run (see pyproject.toml `addopts = "-m 'not live'"`) - run
explicitly with `uv run pytest -m live` when the RA adapter is suspected
to have broken due to an upstream change.
"""

import pytest

from musicevent_notificator.adapters import ra_client

VIENNA_AREA_ID = 450

pytestmark = pytest.mark.live


def test_fetch_events_against_live_ra_api():
    events = ra_client.fetch_events(area_id=VIENNA_AREA_ID, days_ahead=14)

    assert isinstance(events, list)
    for event in events:
        assert event.id
        assert event.title
        assert event.url.startswith("https://ra.co/events/")
