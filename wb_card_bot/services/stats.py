"""Подсчёт статистики: общая (админ-панель) и по пользователю."""
from __future__ import annotations

from datetime import datetime, timedelta

from database import models
from database.db import get_conn
from utils.helpers import is_effectively_unlimited, marketplace_label

MODEL_LABELS = [
    ("gemini", "Gemini Flash"),
    ("gpt-4o", "GPT-4o-mini"),
    ("claude", "Claude"),
]


def _label_for_model(model_id: str) -> str:
    model_id = (model_id or "").lower()
    for key, label in MODEL_LABELS:
        if key in model_id:
            return label
    return model_id or "неизвестно"


async def _slide_count_buckets() -> dict[str, int]:
    conn = get_conn()
    cur = await conn.execute(
        "SELECT slide_count, COUNT(*) AS c FROM generations WHERE status='done' GROUP BY slide_count"
    )
    rows = await cur.fetchall()
    buckets = {"3": 0, "5": 0, "7": 0, "other": 0}
    for row in rows:
        key = str(row["slide_count"]) if str(row["slide_count"]) in ("3", "5", "7") else "other"
        buckets[key] += row["c"]
    return buckets


async def get_admin_stats() -> dict:
    today_iso = datetime.utcnow().strftime("%Y-%m-%d")

    total_users = await models.count_users()
    new_today = await models.count_users_since(today_iso)
    total_generations = await models.count_generations()
    gen_today = await models.count_generations_since(today_iso)
    total_slides = await models.count_slides()

    total_payments_amount, paid_count = await models.count_payments()
    payments_today = await models.count_payments_since(today_iso)

    by_marketplace = {r["k"]: r["c"] for r in await models.count_generations_by("marketplace")}
    by_model = await models.count_generations_by("model_used")
    by_source = {r["k"]: r["c"] for r in await models.count_generations_by("image_source")}
    slide_buckets = await _slide_count_buckets()

    total_referrals = await models.count_referrals()
    conversion = (paid_count / total_users * 100) if total_users else 0.0

    conn = get_conn()
    cur = await conn.execute("SELECT COALESCE(SUM(description_edits_used),0) AS c FROM generations")
    edit_count = (await cur.fetchone())["c"]
    cur = await conn.execute("SELECT COALESCE(SUM(edits_used),0) AS c FROM slides")
    slide_edit_count = (await cur.fetchone())["c"]

    regen_count = await models.get_setting_int("stat_regenerations", 0)

    model_counts: dict[str, int] = {}
    for row in by_model:
        label = _label_for_model(row["k"])
        model_counts[label] = model_counts.get(label, 0) + row["c"]

    top_categories = await models.top_categories(3)

    return {
        "total_users": total_users,
        "new_today": new_today,
        "total_generations": total_generations,
        "gen_today": gen_today,
        "total_slides": total_slides,
        "total_payments_amount": total_payments_amount,
        "payments_today": payments_today,
        "paid_count": paid_count,
        "wb_count": by_marketplace.get("wb", 0),
        "ozon_count": by_marketplace.get("ozon", 0),
        "both_count": by_marketplace.get("both", 0),
        "slides_3": slide_buckets["3"],
        "slides_5": slide_buckets["5"],
        "slides_7": slide_buckets["7"],
        "slides_other": slide_buckets["other"],
        "model_counts": model_counts,
        "hf_count": by_source.get("huggingface", 0),
        "replicate_count": by_source.get("replicate", 0),
        "total_referrals": total_referrals,
        "conversion": round(conversion, 1),
        "regen_count": regen_count,
        "edit_count": edit_count,
        "slide_edit_count": slide_edit_count,
        "top_categories": top_categories,
    }


def format_admin_stats(s: dict) -> str:
    model_lines = "\n".join(f"   • {label}: {count}" for label, count in s["model_counts"].items()) or "   —"
    top_cat_lines = "\n".join(
        f"{i + 1}. {c['category']} — {c['c']}" for i, c in enumerate(s["top_categories"])
    ) or "—"

    return (
        "📊 Статистика бота:\n\n"
        f"👥 Всего пользователей: {s['total_users']}\n"
        f"🆕 За сегодня: {s['new_today']}\n"
        f"🖼 Всего генераций: {s['total_generations']}\n"
        f"🖼 За сегодня: {s['gen_today']}\n"
        f"🖼 Всего слайдов создано: {s['total_slides']}\n\n"
        f"💰 Всего платежей: {s['total_payments_amount']} ₽\n"
        f"💰 За сегодня: {s['payments_today']} ₽\n"
        f"💳 Успешных оплат: {s['paid_count']}\n\n"
        "🛒 По площадкам:\n"
        f"   • WB: {s['wb_count']}\n"
        f"   • Ozon: {s['ozon_count']}\n"
        f"   • Обе: {s['both_count']}\n\n"
        "🖼 По количеству слайдов:\n"
        f"   • 3 слайда: {s['slides_3']}\n"
        f"   • 5 слайдов: {s['slides_5']}\n"
        f"   • 7 слайдов: {s['slides_7']}\n"
        f"   • Другое: {s['slides_other']}\n\n"
        f"🤖 По моделям анализа:\n{model_lines}\n\n"
        "🖼 По источникам фона:\n"
        f"   • Hugging Face: {s['hf_count']}\n"
        f"   • Replicate: {s['replicate_count']}\n\n"
        f"👥 Рефералов всего: {s['total_referrals']}\n"
        f"📈 Конверсия (триал → оплата): {s['conversion']}%\n\n"
        f"🔁 Перегенерации фона: {s['regen_count']}\n"
        f"✏️ Правки описаний: {s['edit_count']}\n"
        f"🎨 Правки текста на слайдах: {s['slide_edit_count']}\n\n"
        f"Топ категорий:\n{top_cat_lines}"
    )


async def get_user_stats_text(tg_id: int) -> str:
    user = await models.get_user(tg_id)
    if not user:
        return "Пользователь не найден."

    remaining = "∞" if is_effectively_unlimited(user) else max(0, user["generations_limit"] - user["generations_used"])
    unlimited_text = "нет"
    if user["is_admin"]:
        unlimited_text = "да (админ)"
    elif user["is_unlimited"] and user["unlimited_until"]:
        until = user["unlimited_until"][:10]
        unlimited_text = f"да, до {until}"

    generations = await models.list_user_generations(tg_id, limit=3)
    if generations:
        gen_lines = "\n".join(
            f"• {g['product_name'] or 'товар'} ({g['product_category'] or '—'}) — "
            f"{marketplace_label(g['marketplace'])} — {g['slide_count']} слайдов — {g['created_at'][:16]}"
            for g in generations
        )
    else:
        gen_lines = "Пока нет генераций."

    return (
        "📊 Твоя статистика:\n\n"
        f"🖼 Генераций использовано: {user['generations_used']}\n"
        f"🎯 Осталось: {remaining}\n"
        f"♾️ Безлимит: {unlimited_text}\n"
        f"🛒 Площадка по умолчанию: {marketplace_label(user['default_marketplace'])}\n\n"
        f"👥 Приглашено друзей: {user['referrals_count']}\n"
        f"🎁 Бонусных генераций получено: {user['referral_bonus_given']}\n\n"
        f"📅 Дата регистрации: {user['created_at'][:10]}\n\n"
        f"Последние генерации:\n{gen_lines}"
    )
