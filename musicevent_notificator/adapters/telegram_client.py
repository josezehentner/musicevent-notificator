"""Adapter for the Telegram Bot API via python-telegram-bot (PTB).

Uses PTB's plain `telegram.Bot` class as a typed one-off API wrapper, not
its `Application`/polling-loop machinery - that assumes a persistent
process, which this script isn't. Bot methods are coroutines; callers
(main.py) are async.
"""

from telegram import Bot

from musicevent_notificator.domain.models import TelegramUpdate


class TelegramClient:
    def __init__(self, token: str) -> None:
        self._bot = Bot(token=token)

    async def send(self, chat_id: int, text: str) -> None:
        await self._bot.send_message(chat_id=chat_id, text=text)

    async def get_updates(self, offset: int | None) -> list[TelegramUpdate]:
        raw_updates = await self._bot.get_updates(offset=offset, timeout=0)
        updates: list[TelegramUpdate] = []
        for update in raw_updates:
            message = update.message
            if message is None or message.text is None:
                continue
            updates.append(
                TelegramUpdate(
                    update_id=update.update_id,
                    chat_id=message.chat_id,
                    text=message.text,
                )
            )
        return updates
