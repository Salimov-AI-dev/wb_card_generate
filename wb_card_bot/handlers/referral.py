"""Реферальная система: показ ссылки и начисление бонуса после оплаты друга."""
from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery

import config
from database import models
from keyboards.user_kb import referral_kb

logger = logging.getLogger(__name__)
router = Router(name="referral")


async def send_referral_info(tg_id: int, answer_func) -> None:
    user = await models.get_user(tg_id)
    bonus = await models.get_setting_int("referral_bonus_gen", 10)
    bot_username = config.BOT_USERNAME or "your_bot"
    link = f"https://t.me/{bot_username}?start=ref_{tg_id}"

    text = (
        f"Пригласи друга и получи {bonus} бесплатных генераций!\n\n"
        f"Твоя ссылка:\n{link}\n\n"
        f"👥 Приглашено: {user['referrals_count']} чел.\n"
        "🎁 Бонус начисляется после первой оплаты друга."
    )
    await answer_func(text, reply_markup=referral_kb(link))


@router.callback_query(F.data == "show_referral")
async def show_referral_callback(callback: CallbackQuery) -> None:
    await send_referral_info(callback.from_user.id, callback.message.answer)
    await callback.answer()


async def process_referral_reward(bot: Bot, payment: dict) -> None:
    """Вызывается после подтверждения оплаты админом. Начисляет бонус рефереру, если применимо."""
    user = await models.get_user(payment["user_tg_id"])
    if not user or not user["referred_by"]:
        return

    referrer_tg_id = user["referred_by"]
    if await models.has_referral_reward(referrer_tg_id, payment["user_tg_id"]):
        return

    min_payment = await models.get_setting_int("referral_min_payment", 1)
    if payment["amount"] < min_payment:
        return

    bonus = await models.get_setting_int("referral_bonus_gen", 10)
    await models.add_referral_bonus(referrer_tg_id, bonus)
    await models.create_referral_reward(referrer_tg_id, payment["user_tg_id"], bonus, payment["id"])

    friend_name = user["full_name"] or user["username"] or "Друг"
    try:
        await bot.send_message(
            referrer_tg_id,
            f"🎉 Твой друг {friend_name} оплатил тариф! Тебе начислено {bonus} генераций.",
        )
    except Exception as e:
        logger.warning("Не удалось уведомить реферера %s: %s", referrer_tg_id, e)
