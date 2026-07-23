"""/start, приветствие, инструкция, вход по реферальной ссылке."""
from __future__ import annotations

import logging
from pathlib import Path

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message

import config
from database import models
from handlers.referral import send_referral_info
from keyboards.user_kb import start_kb
from services.stats import get_user_stats_text

logger = logging.getLogger(__name__)
router = Router(name="start")


def _parse_referrer(payload: str | None) -> int | None:
    if not payload or not payload.startswith("ref_"):
        return None
    try:
        return int(payload[len("ref_"):])
    except ValueError:
        return None


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()

    payload = None
    if message.text and " " in message.text:
        payload = message.text.split(" ", 1)[1].strip()

    referred_by = _parse_referrer(payload)
    if referred_by == message.from_user.id:
        referred_by = None  # нельзя пригласить самого себя

    user, created = await models.get_or_create_user(
        message.from_user.id, message.from_user.username, message.from_user.full_name, referred_by
    )
    await models.update_last_active(message.from_user.id)

    if message.from_user.id in config.ADMIN_TG_IDS and not user["is_admin"]:
        await models.set_admin(message.from_user.id, True)

    welcome_text = await models.get_setting("welcome_text", "Привет!")
    welcome_video = Path(config.MEDIA_PATH) / "welcome.mp4"

    if welcome_video.is_file():
        await message.answer_video(
            FSInputFile(str(welcome_video)), caption=welcome_text, reply_markup=start_kb()
        )
    else:
        await message.answer(welcome_text, reply_markup=start_kb())


@router.callback_query(F.data == "show_my_stats")
async def show_my_stats_callback(callback: CallbackQuery) -> None:
    text = await get_user_stats_text(callback.from_user.id)
    await callback.message.answer(text)
    await callback.answer()


@router.callback_query(F.data == "start_generation")
async def start_generation_callback(callback: CallbackQuery) -> None:
    await callback.message.answer(
        "📸 Пришли мне PNG товара на прозрачном фоне.\n\n"
        "⚠️ Важно: отправь файл как ДОКУМЕНТ (📎 → Файл), а не как фото - "
        "иначе Telegram сожмёт изображение и сотрёт прозрачность фона."
    )
    await callback.answer()
