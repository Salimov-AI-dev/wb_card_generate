"""Админ-панель: цены, реферальный бонус, статистика, пользователи, оплата, вкл/выкл бота."""
from __future__ import annotations

from typing import Any

from aiogram import Bot, F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, TelegramObject

from database import models
from handlers import referral
from utils.helpers import is_effectively_unlimited
from keyboards.admin_kb import (
    admin_main_kb,
    back_to_admin_kb,
    pending_payments_kb,
    prices_kb,
    user_profile_kb,
)
from services import stats
from utils.states import AdminStates

router = Router(name="admin")

TARIFF_LABELS = {
    "price_10_gen": "10 генераций",
    "price_50_gen": "50 генераций",
    "price_unlimited_30d": "Безлимит 30 дней",
}


class IsAdminFilter(BaseFilter):
    async def __call__(self, event: TelegramObject, **kwargs: Any) -> bool:
        user_id = event.from_user.id
        user = await models.get_user(user_id)
        return bool(user and user["is_admin"])


router.callback_query.filter(IsAdminFilter())


@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext) -> None:
    await state.clear()
    user = await models.get_user(message.from_user.id)
    if not user or not user["is_admin"]:
        await message.answer("⛔ У тебя нет доступа к админ-панели")
        return
    await message.answer("Админ-панель:", reply_markup=admin_main_kb())


@router.callback_query(F.data == "admin:back")
async def admin_back(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.answer("Админ-панель:", reply_markup=admin_main_kb())
    await callback.answer()


# ==================== Цены ====================

@router.callback_query(F.data == "admin:prices")
async def admin_prices(callback: CallbackQuery) -> None:
    p10 = await models.get_setting("price_10_gen")
    p50 = await models.get_setting("price_50_gen")
    pu = await models.get_setting("price_unlimited_30d")
    text = f"Текущие цены:\n🔹 10 генераций: {p10}₽\n🔹 50 генераций: {p50}₽\n🔹 Безлимит 30 дней: {pu}₽\n\nЧто изменить?"
    await callback.message.answer(text, reply_markup=prices_kb())
    await callback.answer()


@router.callback_query(F.data.startswith("setprice:"))
async def admin_setprice_start(callback: CallbackQuery, state: FSMContext) -> None:
    key = callback.data.split(":", 1)[1]
    await state.update_data(price_key=key)
    await state.set_state(AdminStates.waiting_price_value)
    await callback.message.answer(f"Введи новую цену для «{TARIFF_LABELS.get(key, key)}» (число):", reply_markup=back_to_admin_kb())
    await callback.answer()


@router.message(AdminStates.waiting_price_value, IsAdminFilter())
async def admin_setprice_apply(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    if not text.isdigit():
        await message.answer("Нужно целое число. Попробуй снова:")
        return

    data = await state.get_data()
    key = data["price_key"]
    await models.set_setting(key, text)
    await message.answer(f"✅ Цена «{TARIFF_LABELS.get(key, key)}» изменена на {text}₽", reply_markup=admin_main_kb())
    await state.clear()


# ==================== Реферальный бонус ====================

@router.callback_query(F.data == "admin:referral_bonus")
async def admin_referral_bonus(callback: CallbackQuery, state: FSMContext) -> None:
    bonus = await models.get_setting_int("referral_bonus_gen", 10)
    await callback.message.answer(
        f"Текущий бонус за друга: {bonus} генераций.\nВведи новое число:", reply_markup=back_to_admin_kb()
    )
    await state.set_state(AdminStates.waiting_referral_bonus_value)
    await callback.answer()


@router.message(AdminStates.waiting_referral_bonus_value, IsAdminFilter())
async def admin_referral_bonus_apply(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    if not text.isdigit():
        await message.answer("Нужно целое число. Попробуй снова:")
        return

    await models.set_setting("referral_bonus_gen", text)
    await message.answer(f"✅ Бонус за друга: {text} генераций", reply_markup=admin_main_kb())
    await state.clear()


# ==================== Статистика ====================

@router.callback_query(F.data == "admin:stats")
async def admin_stats(callback: CallbackQuery) -> None:
    s = await stats.get_admin_stats()
    await callback.message.answer(stats.format_admin_stats(s), reply_markup=back_to_admin_kb())
    await callback.answer()


# ==================== Пользователи ====================

@router.callback_query(F.data == "admin:users")
async def admin_users_start(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.answer("Введи tg_id или username пользователя для поиска:", reply_markup=back_to_admin_kb())
    await state.set_state(AdminStates.waiting_user_search)
    await callback.answer()


@router.message(AdminStates.waiting_user_search, IsAdminFilter())
async def admin_users_search(message: Message, state: FSMContext) -> None:
    query = (message.text or "").strip()
    results = await models.search_users(query)

    if not results:
        await message.answer("Никого не найдено. Попробуй снова или нажми Назад.", reply_markup=back_to_admin_kb())
        return

    for u in results[:5]:
        remaining = "∞" if is_effectively_unlimited(u) else max(0, u["generations_limit"] - u["generations_used"])
        unlimited_label = "да (админ)" if u["is_admin"] else ("да" if u["is_unlimited"] else "нет")
        text = (
            f"👤 {u['full_name'] or '—'} (@{u['username'] or '—'})\n"
            f"tg_id: {u['tg_id']}\n"
            f"Генераций использовано: {u['generations_used']} / осталось: {remaining}\n"
            f"Безлимит: {unlimited_label}\n"
            f"Админ: {'да' if u['is_admin'] else 'нет'}\n"
            f"Рефералов: {u['referrals_count']}\n"
            f"Регистрация: {u['created_at'][:10]}"
        )
        await message.answer(text, reply_markup=user_profile_kb(u["tg_id"], bool(u["is_admin"]), bool(u["is_unlimited"])))

    await state.clear()


@router.callback_query(F.data.startswith("admin_user:"))
async def admin_user_action(callback: CallbackQuery) -> None:
    parts = callback.data.split(":")
    action, tg_id = parts[1], int(parts[2])

    if action == "add_gen":
        amount = int(parts[3])
        await models.add_generations(tg_id, amount)
        await callback.message.answer(f"✅ Начислено {amount} генераций пользователю {tg_id}")
    elif action == "unlimited_on":
        await models.set_unlimited(tg_id, 30)
        await callback.message.answer(f"✅ Безлимит на 30 дней выдан пользователю {tg_id}")
    elif action == "unlimited_off":
        await models.clear_unlimited(tg_id)
        await callback.message.answer(f"✅ Безлимит снят у пользователя {tg_id}")
    elif action == "admin_on":
        await models.set_admin(tg_id, True)
        await callback.message.answer(f"✅ Пользователь {tg_id} назначен админом")
    elif action == "admin_off":
        await models.set_admin(tg_id, False)
        await callback.message.answer(f"✅ У пользователя {tg_id} сняты права админа")

    await callback.answer()


# ==================== Подтверждение оплаты ====================

@router.callback_query(F.data == "admin:payments")
async def admin_payments(callback: CallbackQuery) -> None:
    payments = await models.get_pending_payments()
    if not payments:
        await callback.message.answer("Нет ожидающих подтверждения оплат.", reply_markup=back_to_admin_kb())
    else:
        await callback.message.answer("Ожидают подтверждения:", reply_markup=pending_payments_kb(payments))
    await callback.answer()


@router.callback_query(F.data.startswith("confirm_payment:"))
async def admin_confirm_payment(callback: CallbackQuery, bot: Bot) -> None:
    payment_id = int(callback.data.split(":", 1)[1])
    payment_row = await models.get_payment(payment_id)

    if not payment_row or payment_row["status"] != "pending":
        await callback.answer("Платёж уже обработан или не найден.", show_alert=True)
        return

    await models.update_payment_status(payment_id, "paid")

    if payment_row["tariff_name"] == TARIFF_LABELS["price_unlimited_30d"]:
        await models.set_unlimited(payment_row["user_tg_id"], 30)
    else:
        await models.add_generations(payment_row["user_tg_id"], payment_row["generations_added"])

    await referral.process_referral_reward(bot, payment_row)

    await callback.message.answer(f"✅ Оплата #{payment_id} подтверждена.")
    try:
        await bot.send_message(
            payment_row["user_tg_id"],
            f"✅ Оплата подтверждена! Тариф «{payment_row['tariff_name']}» активирован.",
        )
    except Exception:
        pass
    await callback.answer()


# ==================== Вкл/выкл бота ====================

@router.callback_query(F.data == "admin:toggle_bot")
async def admin_toggle_bot(callback: CallbackQuery) -> None:
    current = await models.get_setting_int("bot_active", 1)
    new_value = 0 if current else 1
    await models.set_setting("bot_active", str(new_value))
    status_text = "включен ✅" if new_value else "выключен 🔧"
    await callback.message.answer(f"Бот теперь {status_text}", reply_markup=admin_main_kb())
    await callback.answer()


# ==================== Приветствие ====================

@router.callback_query(F.data == "admin:welcome")
async def admin_welcome_start(callback: CallbackQuery, state: FSMContext) -> None:
    current = await models.get_setting("welcome_text")
    await callback.message.answer(f"Текущее приветствие:\n\n{current}\n\nПришли новый текст:", reply_markup=back_to_admin_kb())
    await state.set_state(AdminStates.waiting_welcome_text)
    await callback.answer()


@router.message(AdminStates.waiting_welcome_text, IsAdminFilter())
async def admin_welcome_apply(message: Message, state: FSMContext) -> None:
    await models.set_setting("welcome_text", message.text)
    await message.answer("✅ Приветствие обновлено.", reply_markup=admin_main_kb())
    await state.clear()
