"""Middleware: проверка режима 'бот выключен' (settings.bot_active)."""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

import config
from database import models


class BotActiveMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user and user.id in config.ADMIN_TG_IDS:
            return await handler(event, data)

        is_active = await models.get_setting_int("bot_active", 1)
        if is_active:
            return await handler(event, data)

        db_user = await models.get_user(user.id) if user else None
        if db_user and db_user["is_admin"]:
            return await handler(event, data)

        text = "🔧 Технические работы. Вернёмся совсем скоро!"
        if isinstance(event, Message):
            await event.answer(text)
        elif isinstance(event, CallbackQuery):
            await event.answer(text, show_alert=True)
        return None
