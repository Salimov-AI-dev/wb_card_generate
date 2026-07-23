"""Начальные значения таблицы settings."""
import aiosqlite

DEFAULT_SETTINGS = {
    "price_10_gen": ("990", "Цена тарифа '10 генераций', руб."),
    "price_50_gen": ("3990", "Цена тарифа '50 генераций', руб."),
    "price_unlimited_30d": ("1990", "Цена тарифа 'Безлимит 30 дней', руб."),
    "referral_bonus_gen": ("10", "Бонус генераций за приведённого друга"),
    "referral_min_payment": ("1", "Минимальная сумма оплаты друга для начисления бонуса, руб."),
    "bot_active": ("1", "Бот активен (1) или на техработах (0)"),
    "welcome_text": (
        "Привет! Я создаю профессиональные карточки для WB и Ozon.\n"
        "📸 Пришли мне PNG товара на прозрачном фоне\n"
        "🤖 Я определю категорию, подберу фон, вставлю товар, нанесу инфографику "
        "и напишу SEO-описание\n"
        "📐 Готовые слайды в формате 900×1200\n\n"
        "🎁 Первая генерация — бесплатно!",
        "Приветственный текст /start",
    ),
    "max_description_edits": ("3", "Максимум правок SEO-описания на карточку"),
    "max_slide_text_edits": ("3", "Максимум правок текста на слайд"),
}


async def seed_settings(conn: aiosqlite.Connection) -> None:
    for key, (value, description) in DEFAULT_SETTINGS.items():
        await conn.execute(
            "INSERT OR IGNORE INTO settings (key, value, description) VALUES (?, ?, ?)",
            (key, value, description),
        )
    await conn.commit()
