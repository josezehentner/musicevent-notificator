from datetime import UTC, datetime, timedelta

import pytest

from musicevent_notificator.domain.models import City, Event


@pytest.fixture
def vienna() -> City:
    return City(label="Vienna", area_id=450)


@pytest.fixture
def salzburg() -> City:
    return City(label="Salzburg", area_id=159, country_wide=True)


@pytest.fixture
def make_event():
    def _make(
        id: str = "1",
        title: str = "Test Rave",
        date: datetime | None = None,
        content_url: str | None = None,
        venue_name: str = "Grelle Forelle",
        area_name: str = "Vienna",
        artists: list[str] | None = None,
        genres: list[str] | None = None,
        attending: int = 0,
    ) -> Event:
        return Event(
            id=id,
            title=title,
            date=date or (datetime.now(UTC) + timedelta(days=5)),
            content_url=content_url or f"/events/{id}",
            venue_name=venue_name,
            area_name=area_name,
            artists=artists or [],
            genres=genres or [],
            attending=attending,
        )

    return _make
