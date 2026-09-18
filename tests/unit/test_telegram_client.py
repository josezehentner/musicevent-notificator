from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from musicevent_notificator.adapters.telegram_client import TelegramClient

FAKE_TOKEN = "123456:FAKE-TEST-TOKEN"


def _raw_update(update_id: int, chat_id: int | None, text: str | None):
    message = None
    if chat_id is not None:
        message = SimpleNamespace(text=text, chat_id=chat_id)
    return SimpleNamespace(update_id=update_id, message=message)


def _client_with_stub_bot(**bot_methods) -> TelegramClient:
    # telegram.Bot instances are frozen (can't set attributes on them
    # directly), so tests replace the whole `_bot` with a plain stub
    # instead of patching methods on a real Bot.
    client = TelegramClient(token=FAKE_TOKEN)
    client._bot = MagicMock(**bot_methods)
    return client


async def test_get_updates_maps_text_messages_to_domain_updates():
    client = _client_with_stub_bot(
        get_updates=AsyncMock(
            return_value=[
                _raw_update(1, 111, "/start"),
                _raw_update(2, 111, "/watch artist Amelie Lens"),
            ]
        )
    )

    updates = await client.get_updates(offset=None)

    assert len(updates) == 2
    assert updates[0].update_id == 1
    assert updates[0].chat_id == 111
    assert updates[0].text == "/start"
    assert updates[1].text == "/watch artist Amelie Lens"


async def test_get_updates_drops_non_text_and_no_message_updates():
    client = _client_with_stub_bot(
        get_updates=AsyncMock(
            return_value=[
                _raw_update(3, 111, None),  # message with no text (e.g. a photo)
                _raw_update(4, None, None),  # no message at all
            ]
        )
    )

    updates = await client.get_updates(offset=None)

    assert updates == []


async def test_get_updates_passes_offset_through():
    client = _client_with_stub_bot(get_updates=AsyncMock(return_value=[]))

    await client.get_updates(offset=99)

    client._bot.get_updates.assert_awaited_once_with(offset=99, timeout=0)


async def test_send_calls_bot_send_message():
    client = _client_with_stub_bot(send_message=AsyncMock())

    await client.send(chat_id=111, text="hello")

    client._bot.send_message.assert_awaited_once_with(chat_id=111, text="hello")
