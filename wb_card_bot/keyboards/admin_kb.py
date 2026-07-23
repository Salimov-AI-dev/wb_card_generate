"""Inline-клавиатуры для админ-панели."""
from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def admin_main_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="💰 Изменить цены", callback_data="admin:prices")
    b.button(text="🎁 Реферальный бонус", callback_data="admin:referral_bonus")
    b.button(text="📊 Общая статистика", callback_data="admin:stats")
    b.button(text="👥 Пользователи", callback_data="admin:users")
    b.button(text="✅ Подтвердить оплату", callback_data="admin:payments")
    b.button(text="⚙️ Вкл/Выкл бота", callback_data="admin:toggle_bot")
    b.button(text="📝 Изменить приветствие", callback_data="admin:welcome")
    b.adjust(1)
    return b.as_markup()


def prices_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="10 генераций", callback_data="setprice:price_10_gen")
    b.button(text="50 генераций", callback_data="setprice:price_50_gen")
    b.button(text="Безлимит 30 дней", callback_data="setprice:price_unlimited_30d")
    b.button(text="⬅️ Назад", callback_data="admin:back")
    b.adjust(1)
    return b.as_markup()


def pending_payments_kb(payments: list[dict]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for p in payments:
        b.button(
            text=f"#{p['id']} — {p['tariff_name']} — {p['amount']}₽ (tg_id {p['user_tg_id']})",
            callback_data=f"confirm_payment:{p['id']}",
        )
    b.button(text="⬅️ Назад", callback_data="admin:back")
    b.adjust(1)
    return b.as_markup()


def user_profile_kb(tg_id: int, is_admin: bool, is_unlimited: bool) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="➕ Начислить 10 генераций", callback_data=f"admin_user:add_gen:{tg_id}:10")
    if is_unlimited:
        b.button(text="🚫 Снять безлимит", callback_data=f"admin_user:unlimited_off:{tg_id}")
    else:
        b.button(text="♾️ Выдать безлимит 30д", callback_data=f"admin_user:unlimited_on:{tg_id}")
    if is_admin:
        b.button(text="🚫 Снять права админа", callback_data=f"admin_user:admin_off:{tg_id}")
    else:
        b.button(text="👑 Назначить админом", callback_data=f"admin_user:admin_on:{tg_id}")
    b.button(text="⬅️ Назад", callback_data="admin:back")
    b.adjust(1)
    return b.as_markup()


def back_to_admin_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="⬅️ Назад", callback_data="admin:back")
    b.adjust(1)
    return b.as_markup()
