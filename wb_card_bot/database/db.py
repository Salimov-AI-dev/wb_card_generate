"""Инициализация БД и управление соединением aiosqlite."""
import logging
import os
from pathlib import Path

import aiosqlite

import config

logger = logging.getLogger(__name__)

_connection: aiosqlite.Connection | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER UNIQUE NOT NULL,
    username TEXT,
    full_name TEXT,
    is_admin INTEGER DEFAULT 0,
    generations_used INTEGER DEFAULT 0,
    generations_limit INTEGER DEFAULT 1,
    is_unlimited INTEGER DEFAULT 0,
    unlimited_until TEXT,
    default_marketplace TEXT DEFAULT 'both',
    referred_by INTEGER DEFAULT NULL,
    referral_link TEXT,
    referrals_count INTEGER DEFAULT 0,
    referral_bonus_given INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    last_active TEXT
);

CREATE TABLE IF NOT EXISTS generations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_tg_id INTEGER NOT NULL,
    product_name TEXT,
    product_category TEXT,
    product_subcategory TEXT,
    marketplace TEXT NOT NULL,
    slide_count INTEGER DEFAULT 3,
    background_prompt TEXT,
    model_used TEXT,
    image_source TEXT,
    seo_title_wb TEXT,
    seo_description_wb TEXT,
    seo_keywords_wb TEXT,
    seo_bullets_wb TEXT,
    seo_infographic_wb TEXT,
    seo_title_ozon TEXT,
    seo_description_ozon TEXT,
    seo_keywords_ozon TEXT,
    seo_attributes_ozon TEXT,
    seo_rich_content_ozon TEXT,
    input_file_path TEXT,
    output_dir TEXT,
    status TEXT DEFAULT 'pending',
    description_edits_used INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS slides (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    generation_id INTEGER NOT NULL,
    slide_number INTEGER NOT NULL,
    slide_type TEXT NOT NULL,
    background_prompt TEXT,
    output_file_wb TEXT,
    output_file_ozon TEXT,
    output_file_ozon_thumb TEXT,
    text_elements_json TEXT,
    edits_used INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_tg_id INTEGER NOT NULL,
    tariff_name TEXT,
    amount INTEGER,
    generations_added INTEGER,
    status TEXT DEFAULT 'pending',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    description TEXT
);

CREATE TABLE IF NOT EXISTS referrals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    referrer_tg_id INTEGER NOT NULL,
    referred_tg_id INTEGER NOT NULL,
    bonus_gen INTEGER DEFAULT 0,
    triggered_by_payment_id INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- Шаблон дизайна: шрифт + акцентный цвет + предпочитаемый стиль сцены (поверхность/
-- свет/настроение), чтобы можно было делать новые карточки в уже понравившемся стиле.
-- Количество слайдов и площадка НЕ сохраняются - их всегда спрашиваем заново
-- (пользователь может каждый раз хотеть другое количество/площадку).
CREATE TABLE IF NOT EXISTS design_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_tg_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    font_family_key TEXT NOT NULL,
    accent_color_hex TEXT NOT NULL,
    surface_description TEXT,
    lighting TEXT,
    mood TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_generations_user ON generations(user_tg_id);
CREATE INDEX IF NOT EXISTS idx_slides_generation ON slides(generation_id);
CREATE INDEX IF NOT EXISTS idx_payments_user ON payments(user_tg_id);
CREATE INDEX IF NOT EXISTS idx_payments_status ON payments(status);
CREATE INDEX IF NOT EXISTS idx_referrals_referrer ON referrals(referrer_tg_id);
CREATE INDEX IF NOT EXISTS idx_design_templates_user ON design_templates(user_tg_id);
"""


async def init_db() -> aiosqlite.Connection:
    """Создаёт директории, подключается к БД, создаёт таблицы и сидит настройки."""
    global _connection

    Path(config.DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)
    Path(config.UPLOADS_PATH).mkdir(parents=True, exist_ok=True)
    Path(config.RESULTS_PATH).mkdir(parents=True, exist_ok=True)

    _connection = await aiosqlite.connect(config.DATABASE_PATH)
    _connection.row_factory = aiosqlite.Row
    await _connection.execute("PRAGMA journal_mode=WAL;")
    await _connection.execute("PRAGMA foreign_keys=ON;")
    await _connection.executescript(SCHEMA)
    await _connection.commit()

    from database import seed

    await seed.seed_settings(_connection)

    logger.info("База данных инициализирована: %s", config.DATABASE_PATH)
    return _connection


def get_conn() -> aiosqlite.Connection:
    if _connection is None:
        raise RuntimeError("БД не инициализирована. Вызови init_db() перед использованием.")
    return _connection


async def close_db() -> None:
    global _connection
    if _connection is not None:
        await _connection.close()
        _connection = None
        logger.info("Соединение с БД закрыто.")
