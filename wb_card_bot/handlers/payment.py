"""Тарифы и оплата (заглушка: ручное подтверждение админом, см. ТЗ п.7)."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery

import config
from database import models

router = Router(name="payment")

TARIFFS = {
    "10": ("10 генераций", "price_10_gen", 10, False),
    "50": ("50 генераций", "price_50_gen", 50, False),
    "unlimited": ("Безлимит 30 дней", "price_unlimited_30d", 0, True),
}


async def send_tariffs(answer_func) -> None:
    price_10 = await models.get_setting("price_10_gen", "990")
    price_50 = await models.get_setting("price_50_gen", "3990")
    price_unlimited = await models.get_setting("price_unlimited_30d", "1990")

    text = (
        "Выбери тариф:\n\n"
        f"🔹 10 генераций — {price_10}₽\n"
        f"🔹 50 генераций — {price_50}₽\n"
        f"🔹 Безлимит 30 дней — {price_unlimited}₽\n\n"
        "1 генерация = карточка до 5 слайдов + SEO-описание.\n"
        "6–10 слайдов = 2 генерации."
    )
    from keyboards.user_kb import tariffs_kb

    await answer_func(text, reply_markup=tariffs_kb(price_10, price_50, price_unlimited))


@router.callback_query(F.data == "show_tariffs")
async def show_tariffs_callback(callback: CallbackQuery) -> None:
    await send_tariffs(callback.message.answer)
    await callback.answer()


@router.callback_query(F.data.startswith("buy:"))
async def buy_tariff_callback(callback: CallbackQuery) -> None:
    tariff_key = callback.data.split(":", 1)[1]
    tariff_name, price_key, generations_added, _is_unlimited = TARIFFS[tariff_key]
    amount = await models.get_setting_int(price_key, 0)

    payment_id = await models.create_payment(
        callback.from_user.id, tariff_name, amount, generations_added
    )

    await callback.message.answer(
        f"Для оплаты напиши администратору: @{config.ADMIN_CONTACT_USERNAME}\n"
        f"Укажи номер заказа: {payment_id}"
    )
    await callback.answer()
