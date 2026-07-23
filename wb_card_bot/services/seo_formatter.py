"""Форматирование SEO-вывода под Wildberries / Ozon (см. ТЗ п.6.9)."""
from __future__ import annotations

import json


def _loads(value: str | None, default):
    if not value:
        return default
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return default


def format_wb_message(gen: dict) -> str:
    keywords = _loads(gen.get("seo_keywords_wb"), [])
    bullets = _loads(gen.get("seo_bullets_wb"), [])

    bullets_text = "\n".join(f"• {b}" for b in bullets) if bullets else "—"
    infographic = _loads(gen.get("seo_infographic_wb"), [])
    infographic_text = "\n".join(
        f"  {s.get('slide_number', i + 1)}. {s.get('title', '')}" for i, s in enumerate(infographic)
    ) or "—"

    return (
        "🟣 WILDBERRIES\n\n"
        f"📌 Заголовок:\n{gen.get('seo_title_wb', '')}\n\n"
        f"📝 Описание:\n{gen.get('seo_description_wb', '')}\n\n"
        f"🔑 Ключевые слова:\n{', '.join(keywords)}\n\n"
        f"✅ Буллиты для карточки:\n{bullets_text}\n\n"
        f"🖼 Рекомендации по инфографике:\n{infographic_text}"
    )


def format_ozon_message(gen: dict) -> str:
    keywords = _loads(gen.get("seo_keywords_ozon"), [])
    attributes = _loads(gen.get("seo_attributes_ozon"), {})
    rich_blocks = _loads(gen.get("seo_rich_content_ozon"), [])

    attrs_text = "\n".join(f"• {k}: {v}" for k, v in attributes.items()) if attributes else "—"
    rich_text = "\n".join(f"  {i + 1}. {b}" for i, b in enumerate(rich_blocks)) if rich_blocks else "—"

    return (
        "🔵 OZON\n\n"
        f"📌 Заголовок:\n{gen.get('seo_title_ozon', '')}\n\n"
        f"📝 Описание:\n{gen.get('seo_description_ozon', '')}\n\n"
        f"🔑 Ключевые слова:\n{', '.join(keywords)}\n\n"
        f"📋 Атрибуты для заполнения:\n{attrs_text}\n\n"
        f"📑 Блоки для Rich-контента:\n{rich_text}"
    )


def format_wb_plain(gen: dict) -> str:
    """Чистый текст WB без эмодзи и markdown - для вставки в личный кабинет."""
    keywords = _loads(gen.get("seo_keywords_wb"), [])
    bullets = _loads(gen.get("seo_bullets_wb"), [])
    bullets_text = "\n".join(bullets) if bullets else ""

    parts = [
        "Заголовок:",
        gen.get("seo_title_wb", ""),
        "",
        "Описание:",
        gen.get("seo_description_wb", ""),
        "",
        "Ключевые слова:",
        ", ".join(keywords),
    ]
    if bullets_text:
        parts += ["", "Буллиты:", bullets_text]
    return "\n".join(parts)


def format_ozon_plain(gen: dict) -> str:
    """Чистый текст Ozon без эмодзи и markdown - для вставки в личный кабинет."""
    keywords = _loads(gen.get("seo_keywords_ozon"), [])
    attributes = _loads(gen.get("seo_attributes_ozon"), {})
    attrs_text = "\n".join(f"{k}: {v}" for k, v in attributes.items())

    parts = [
        "Заголовок:",
        gen.get("seo_title_ozon", ""),
        "",
        "Описание:",
        gen.get("seo_description_ozon", ""),
        "",
        "Ключевые слова:",
        ", ".join(keywords),
    ]
    if attrs_text:
        parts += ["", "Атрибуты:", attrs_text]
    return "\n".join(parts)
