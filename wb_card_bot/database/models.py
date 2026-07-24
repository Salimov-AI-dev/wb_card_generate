"""Функции работы с БД: users, generations, slides, payments, settings, referrals."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any, Optional

from database.db import get_conn


def _row(row) -> Optional[dict]:
    return dict(row) if row else None


def _rows(rows) -> list[dict]:
    return [dict(r) for r in rows]


# ==================== USERS ====================

async def get_user(tg_id: int) -> Optional[dict]:
    conn = get_conn()
    cur = await conn.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))
    return _row(await cur.fetchone())


async def get_user_by_username(username: str) -> Optional[dict]:
    conn = get_conn()
    cur = await conn.execute("SELECT * FROM users WHERE username = ?", (username.lstrip("@"),))
    return _row(await cur.fetchone())


async def get_or_create_user(
    tg_id: int, username: str | None, full_name: str | None, referred_by: int | None = None
) -> tuple[dict, bool]:
    user = await get_user(tg_id)
    if user:
        return user, False

    conn = get_conn()
    referral_link_placeholder = f"ref_{tg_id}"
    await conn.execute(
        """
        INSERT INTO users (tg_id, username, full_name, referred_by, referral_link, last_active)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (tg_id, username, full_name, referred_by, referral_link_placeholder, datetime.utcnow().isoformat()),
    )
    await conn.commit()

    if referred_by:
        await conn.execute(
            "UPDATE users SET referrals_count = referrals_count + 1 WHERE tg_id = ?",
            (referred_by,),
        )
        await conn.commit()

    user = await get_user(tg_id)
    return user, True


async def update_last_active(tg_id: int) -> None:
    conn = get_conn()
    await conn.execute(
        "UPDATE users SET last_active = ? WHERE tg_id = ?", (datetime.utcnow().isoformat(), tg_id)
    )
    await conn.commit()


async def set_default_marketplace(tg_id: int, marketplace: str) -> None:
    conn = get_conn()
    await conn.execute(
        "UPDATE users SET default_marketplace = ? WHERE tg_id = ?", (marketplace, tg_id)
    )
    await conn.commit()


async def increment_generations_used(tg_id: int, amount: int = 1) -> None:
    conn = get_conn()
    await conn.execute(
        "UPDATE users SET generations_used = generations_used + ? WHERE tg_id = ?", (amount, tg_id)
    )
    await conn.commit()


async def add_generations(tg_id: int, amount: int) -> None:
    conn = get_conn()
    await conn.execute(
        "UPDATE users SET generations_limit = generations_limit + ? WHERE tg_id = ?", (amount, tg_id)
    )
    await conn.commit()


async def set_unlimited(tg_id: int, days: int) -> None:
    conn = get_conn()
    until = (datetime.utcnow() + timedelta(days=days)).isoformat()
    await conn.execute(
        "UPDATE users SET is_unlimited = 1, unlimited_until = ? WHERE tg_id = ?", (until, tg_id)
    )
    await conn.commit()


async def clear_unlimited(tg_id: int) -> None:
    conn = get_conn()
    await conn.execute(
        "UPDATE users SET is_unlimited = 0, unlimited_until = NULL WHERE tg_id = ?", (tg_id,)
    )
    await conn.commit()


async def set_admin(tg_id: int, is_admin: bool) -> None:
    conn = get_conn()
    await conn.execute(
        "UPDATE users SET is_admin = ? WHERE tg_id = ?", (1 if is_admin else 0, tg_id)
    )
    await conn.commit()


async def add_referral_bonus(tg_id: int, bonus: int) -> None:
    conn = get_conn()
    await conn.execute(
        """
        UPDATE users
        SET generations_limit = generations_limit + ?, referral_bonus_given = referral_bonus_given + ?
        WHERE tg_id = ?
        """,
        (bonus, bonus, tg_id),
    )
    await conn.commit()


async def search_users(query: str, limit: int = 10) -> list[dict]:
    conn = get_conn()
    if query.isdigit():
        cur = await conn.execute(
            "SELECT * FROM users WHERE tg_id = ? LIMIT ?", (int(query), limit)
        )
    else:
        cur = await conn.execute(
            "SELECT * FROM users WHERE username LIKE ? LIMIT ?", (f"%{query.lstrip('@')}%", limit)
        )
    return _rows(await cur.fetchall())


async def count_users() -> int:
    conn = get_conn()
    cur = await conn.execute("SELECT COUNT(*) AS c FROM users")
    row = await cur.fetchone()
    return row["c"]


async def count_users_since(since_iso: str) -> int:
    conn = get_conn()
    cur = await conn.execute("SELECT COUNT(*) AS c FROM users WHERE created_at >= ?", (since_iso,))
    row = await cur.fetchone()
    return row["c"]


# ==================== GENERATIONS ====================

async def create_generation(
    user_tg_id: int,
    marketplace: str,
    slide_count: int,
    input_file_path: str,
    output_dir: str,
) -> int:
    conn = get_conn()
    cur = await conn.execute(
        """
        INSERT INTO generations (user_tg_id, marketplace, slide_count, input_file_path, output_dir, status)
        VALUES (?, ?, ?, ?, ?, 'pending')
        """,
        (user_tg_id, marketplace, slide_count, input_file_path, output_dir),
    )
    await conn.commit()
    return cur.lastrowid


async def update_generation(generation_id: int, **fields: Any) -> None:
    if not fields:
        return
    conn = get_conn()
    columns = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [generation_id]
    await conn.execute(f"UPDATE generations SET {columns} WHERE id = ?", values)
    await conn.commit()


async def get_generation(generation_id: int) -> Optional[dict]:
    conn = get_conn()
    cur = await conn.execute("SELECT * FROM generations WHERE id = ?", (generation_id,))
    return _row(await cur.fetchone())


async def list_user_generations(tg_id: int, limit: int = 3) -> list[dict]:
    conn = get_conn()
    cur = await conn.execute(
        "SELECT * FROM generations WHERE user_tg_id = ? ORDER BY id DESC LIMIT ?", (tg_id, limit)
    )
    return _rows(await cur.fetchall())


async def count_generations() -> int:
    conn = get_conn()
    cur = await conn.execute("SELECT COUNT(*) AS c FROM generations WHERE status = 'done'")
    return (await cur.fetchone())["c"]


async def count_generations_since(since_iso: str) -> int:
    conn = get_conn()
    cur = await conn.execute(
        "SELECT COUNT(*) AS c FROM generations WHERE status = 'done' AND created_at >= ?", (since_iso,)
    )
    return (await cur.fetchone())["c"]


async def count_generations_by(column: str) -> list[dict]:
    conn = get_conn()
    cur = await conn.execute(
        f"SELECT {column} AS k, COUNT(*) AS c FROM generations WHERE status='done' GROUP BY {column}"
    )
    return _rows(await cur.fetchall())


async def top_categories(limit: int = 3) -> list[dict]:
    conn = get_conn()
    cur = await conn.execute(
        """
        SELECT product_category AS category, COUNT(*) AS c FROM generations
        WHERE status = 'done' AND product_category IS NOT NULL
        GROUP BY product_category ORDER BY c DESC LIMIT ?
        """,
        (limit,),
    )
    return _rows(await cur.fetchall())


async def increment_description_edits(generation_id: int) -> int:
    conn = get_conn()
    await conn.execute(
        "UPDATE generations SET description_edits_used = description_edits_used + 1 WHERE id = ?",
        (generation_id,),
    )
    await conn.commit()
    gen = await get_generation(generation_id)
    return gen["description_edits_used"]


# ==================== SLIDES ====================

async def create_slide(
    generation_id: int,
    slide_number: int,
    slide_type: str,
    background_prompt: str,
    text_elements: dict | list,
) -> int:
    conn = get_conn()
    cur = await conn.execute(
        """
        INSERT INTO slides (generation_id, slide_number, slide_type, background_prompt, text_elements_json)
        VALUES (?, ?, ?, ?, ?)
        """,
        (generation_id, slide_number, slide_type, background_prompt, json.dumps(text_elements, ensure_ascii=False)),
    )
    await conn.commit()
    return cur.lastrowid


async def update_slide(slide_id: int, **fields: Any) -> None:
    if not fields:
        return
    if "text_elements" in fields:
        fields["text_elements_json"] = json.dumps(fields.pop("text_elements"), ensure_ascii=False)
    conn = get_conn()
    columns = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [slide_id]
    await conn.execute(f"UPDATE slides SET {columns} WHERE id = ?", values)
    await conn.commit()


async def get_slide_by_number(generation_id: int, slide_number: int) -> Optional[dict]:
    conn = get_conn()
    cur = await conn.execute(
        "SELECT * FROM slides WHERE generation_id = ? AND slide_number = ?",
        (generation_id, slide_number),
    )
    return _row(await cur.fetchone())


async def list_slides(generation_id: int) -> list[dict]:
    conn = get_conn()
    cur = await conn.execute(
        "SELECT * FROM slides WHERE generation_id = ? ORDER BY slide_number", (generation_id,)
    )
    return _rows(await cur.fetchall())


async def increment_slide_edits(slide_id: int) -> int:
    conn = get_conn()
    await conn.execute("UPDATE slides SET edits_used = edits_used + 1 WHERE id = ?", (slide_id,))
    await conn.commit()
    cur = await conn.execute("SELECT edits_used FROM slides WHERE id = ?", (slide_id,))
    return (await cur.fetchone())["edits_used"]


async def count_slides() -> int:
    conn = get_conn()
    cur = await conn.execute("SELECT COUNT(*) AS c FROM slides")
    return (await cur.fetchone())["c"]


# ==================== PAYMENTS ====================

async def create_payment(user_tg_id: int, tariff_name: str, amount: int, generations_added: int) -> int:
    conn = get_conn()
    cur = await conn.execute(
        """
        INSERT INTO payments (user_tg_id, tariff_name, amount, generations_added, status)
        VALUES (?, ?, ?, ?, 'pending')
        """,
        (user_tg_id, tariff_name, amount, generations_added),
    )
    await conn.commit()
    return cur.lastrowid


async def get_payment(payment_id: int) -> Optional[dict]:
    conn = get_conn()
    cur = await conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,))
    return _row(await cur.fetchone())


async def update_payment_status(payment_id: int, status: str) -> None:
    conn = get_conn()
    await conn.execute("UPDATE payments SET status = ? WHERE id = ?", (status, payment_id))
    await conn.commit()


async def get_pending_payments(limit: int = 20) -> list[dict]:
    conn = get_conn()
    cur = await conn.execute(
        "SELECT * FROM payments WHERE status = 'pending' ORDER BY id DESC LIMIT ?", (limit,)
    )
    return _rows(await cur.fetchall())


async def count_payments() -> tuple[int, int]:
    """Возвращает (сумма всех успешных оплат, количество успешных оплат)."""
    conn = get_conn()
    cur = await conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS c FROM payments WHERE status = 'paid'"
    )
    row = await cur.fetchone()
    return row["total"], row["c"]


async def count_payments_since(since_iso: str) -> int:
    conn = get_conn()
    cur = await conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM payments WHERE status = 'paid' AND created_at >= ?",
        (since_iso,),
    )
    return (await cur.fetchone())["total"]


# ==================== SETTINGS ====================

async def get_setting(key: str, default: str = "") -> str:
    conn = get_conn()
    cur = await conn.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = await cur.fetchone()
    return row["value"] if row else default


async def get_setting_int(key: str, default: int = 0) -> int:
    value = await get_setting(key, str(default))
    try:
        return int(value)
    except ValueError:
        return default


async def set_setting(key: str, value: str) -> None:
    conn = get_conn()
    await conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    await conn.commit()


async def get_all_settings() -> dict[str, str]:
    conn = get_conn()
    cur = await conn.execute("SELECT key, value FROM settings")
    rows = await cur.fetchall()
    return {r["key"]: r["value"] for r in rows}


async def increment_setting_counter(key: str, by: int = 1) -> int:
    """Инкрементирует числовой счётчик, хранящийся в settings (для статистики: регенерации, правки и т.п.)."""
    current = await get_setting_int(key, 0)
    new_value = current + by
    await set_setting(key, str(new_value))
    return new_value


# ==================== REFERRALS ====================

async def has_referral_reward(referrer_tg_id: int, referred_tg_id: int) -> bool:
    conn = get_conn()
    cur = await conn.execute(
        "SELECT 1 FROM referrals WHERE referrer_tg_id = ? AND referred_tg_id = ?",
        (referrer_tg_id, referred_tg_id),
    )
    return (await cur.fetchone()) is not None


async def create_referral_reward(
    referrer_tg_id: int, referred_tg_id: int, bonus_gen: int, payment_id: int
) -> None:
    conn = get_conn()
    await conn.execute(
        """
        INSERT INTO referrals (referrer_tg_id, referred_tg_id, bonus_gen, triggered_by_payment_id)
        VALUES (?, ?, ?, ?)
        """,
        (referrer_tg_id, referred_tg_id, bonus_gen, payment_id),
    )
    await conn.commit()


async def count_referrals() -> int:
    conn = get_conn()
    cur = await conn.execute("SELECT COUNT(*) AS c FROM referrals")
    return (await cur.fetchone())["c"]


# ==================== DESIGN TEMPLATES ====================

async def create_design_template(
    user_tg_id: int,
    name: str,
    font_family_key: str,
    accent_color_hex: str,
    surface_description: str = "",
    lighting: str = "",
    mood: str = "",
) -> int:
    conn = get_conn()
    cur = await conn.execute(
        """
        INSERT INTO design_templates
            (user_tg_id, name, font_family_key, accent_color_hex, surface_description, lighting, mood)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (user_tg_id, name, font_family_key, accent_color_hex, surface_description, lighting, mood),
    )
    await conn.commit()
    return cur.lastrowid


async def list_design_templates(user_tg_id: int) -> list[dict]:
    conn = get_conn()
    cur = await conn.execute(
        "SELECT * FROM design_templates WHERE user_tg_id = ? ORDER BY id DESC", (user_tg_id,)
    )
    return _rows(await cur.fetchall())


async def get_design_template(template_id: int) -> Optional[dict]:
    conn = get_conn()
    cur = await conn.execute("SELECT * FROM design_templates WHERE id = ?", (template_id,))
    return _row(await cur.fetchone())


async def delete_design_template(template_id: int, user_tg_id: int) -> bool:
    conn = get_conn()
    cur = await conn.execute(
        "DELETE FROM design_templates WHERE id = ? AND user_tg_id = ?", (template_id, user_tg_id)
    )
    await conn.commit()
    return cur.rowcount > 0
