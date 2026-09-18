import pytest
from pydantic import ValidationError

from musicevent_notificator.settings import Settings


def test_loads_token_from_env(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    settings = Settings(_env_file=None)
    assert settings.telegram_bot_token == "test-token"
    assert settings.lookahead_days == 60


def test_missing_token_fails_fast(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_lookahead_days_overridable_from_env(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("LOOKAHEAD_DAYS", "30")
    settings = Settings(_env_file=None)
    assert settings.lookahead_days == 30
