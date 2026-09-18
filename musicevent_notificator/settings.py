from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from musicevent_notificator.domain.models import City

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    telegram_bot_token: str
    lookahead_days: int = 60
    state_path: Path = DATA_DIR / "state.json"


# RA area IDs, resolved via RA's GraphQL `area(areaUrlName, countryUrlCode)`
# query (see CLAUDE.md). Salzburg and Graz have no dedicated RA area - RA
# only tracks Vienna for Austria - so both fall back to the country-wide
# "Austria" area (159) and get filtered by matching the city name against
# venue/title text in domain.matcher. Coverage for those two is best-effort.
CITIES: list[City] = [
    City(label="Vienna", area_id=450),
    City(label="Munich", area_id=151),
    City(label="Prague", area_id=451),
    City(label="Budapest", area_id=449),
    City(label="Salzburg", area_id=159, country_wide=True),
    City(label="Graz", area_id=159, country_wide=True),
]
