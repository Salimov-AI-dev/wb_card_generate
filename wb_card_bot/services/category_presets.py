"""
Пресеты структуры карточки по категории товара.

Идея (см. разбор реальных карточек WB конкурентов): большинство успешных карточек -
это НЕ "товар в AI-сцене на каждом слайде", а графический дизайн (плоский/градиентный
фон, текстовые пилюли-бейджи, логотип) с ОДНИМ-ДВУМЯ реальными фото товара на всю
карточку. Ракурсы важны только там, где важен внешний вид/посадка (одежда, обувь,
спорт) - для остальных категорий второе фото товара не нужно вообще.

Каждой категории сопоставлен один из 3 профилей:
  - PHOTO_HEAVY - одежда, обувь, спорт: несколько РЕАЛЬНЫХ ракурсов товара важны.
  - TEXT_HEAVY  - большинство категорий: только hero-слайд с товаром, остальное -
                  чистый графический дизайн (без Kontext вообще - дешевле и надёжнее).
  - BALANCED    - косметика: хero + 1-2 доп. фото (текстура/упаковка), остальное текст.

Сейчас настроены только 3 категории (одежда, обувь, спорт -> photo_heavy;
косметика -> balanced), под которые это уже "эталонно" по договорённости.
Остальные категории пока используют text_heavy как безопасный дефолт - их можно
donастроить позже такими же профилями.
"""
from __future__ import annotations

PROFILE_PHOTO_HEAVY = "photo_heavy"
PROFILE_TEXT_HEAVY = "text_heavy"
PROFILE_BALANCED = "balanced"

CATEGORY_PROFILE_MAP: dict[str, str] = {
    "одежда": PROFILE_PHOTO_HEAVY,
    "обувь": PROFILE_PHOTO_HEAVY,
    "спорт": PROFILE_PHOTO_HEAVY,
    "косметика": PROFILE_BALANCED,
    # Остальные категории (электроника, аксессуары, дом_и_сад, детские_товары,
    # продукты, автотовары, зоотовары, другое) -> text_heavy по умолчанию.
}
DEFAULT_PROFILE = PROFILE_TEXT_HEAVY


def profile_for_category(category: str) -> str:
    return CATEGORY_PROFILE_MAP.get((category or "").strip(), DEFAULT_PROFILE)


# has_product[profile][slide_type] - показывать ли на этом слайде реальный товар,
# или это чисто графический слайд (плоский/градиентный фон + текст/бейджи, без товара).
# "extra" - общий флаг для ЛЮБОГО дополнительного слайда (6-й и далее).
HAS_PRODUCT_BY_PROFILE: dict[str, dict[str, bool]] = {
    PROFILE_TEXT_HEAVY: {
        "hero": True,
        "specs": False,
        "benefits": False,
        "use_case": False,
        "trust": False,
        "extra": False,
    },
    PROFILE_PHOTO_HEAVY: {
        "hero": True,
        "specs": False,
        "benefits": True,
        "use_case": True,
        "trust": False,
        "extra": True,
    },
    PROFILE_BALANCED: {
        "hero": True,
        "specs": False,
        "benefits": False,
        "use_case": True,
        "trust": False,
        "extra": True,
    },
}

# Разрешена ли перерисовка ракурса нейросетью (Kontext) для этого профиля, когда
# у слайда has_product=True, но у слайда нет реального доп. фото от пользователя.
# text_heavy никогда не доходит до этого (там has_product=True только у hero),
# но флаг всё равно объявлен явно - для ясности и на случай кастомизации в будущем.
ALLOW_ANGLE_VARIATION_BY_PROFILE: dict[str, bool] = {
    PROFILE_TEXT_HEAVY: False,
    PROFILE_PHOTO_HEAVY: True,
    PROFILE_BALANCED: True,
}


def has_product(profile: str, slide_type: str) -> bool:
    flags = HAS_PRODUCT_BY_PROFILE.get(profile, HAS_PRODUCT_BY_PROFILE[DEFAULT_PROFILE])
    return flags.get(slide_type, flags["extra"])


def allow_angle_variation(profile: str) -> bool:
    return ALLOW_ANGLE_VARIATION_BY_PROFILE.get(profile, False)
