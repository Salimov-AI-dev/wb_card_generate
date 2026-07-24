"""Распределение контента (из анализа OpenRouter) по слайдам: макеты, фон-промпты, позиционирование."""
from __future__ import annotations

import logging
from typing import Any

import config
from services import font_catalog, product_detect

logger = logging.getLogger(__name__)

# Параметры размещения товара по типу слайда (placement, product_scale, vertical_bias, opacity).
# vertical_bias: 0.0 = верх холста, 1.0 = низ холста (центр товара).
# opacity: прозрачность товара (для "benefits" - полупрозрачно на фоне буллитов).
LAYOUT_DEFAULTS: dict[str, dict[str, Any]] = {
    "hero": {"product_placement": None, "product_scale": None, "vertical_bias": 0.64, "opacity": 1.0},
    "specs": {"product_placement": "left", "product_scale": 0.45, "vertical_bias": 0.55, "opacity": 1.0},
    "benefits": {"product_placement": "bottom_center", "product_scale": 0.42, "vertical_bias": 0.84, "opacity": 0.5},
    "use_case": {"product_placement": "center", "product_scale": 0.45, "vertical_bias": 0.30, "opacity": 1.0},
    "trust": {"product_placement": "center", "product_scale": 0.38, "vertical_bias": 0.20, "opacity": 1.0},
    "extra": {"product_placement": "right", "product_scale": 0.40, "vertical_bias": 0.50, "opacity": 1.0},
}

# Приоритет типов слайдов при обрезке до N < 7 (см. ТЗ п.6.5)
SLIDE_TYPE_PRIORITY = ["hero", "specs", "benefits", "use_case", "trust", "extra", "extra"]

# Ракурс/сцена для перерисовки товара нейросетью (Kontext) по типу слайда - для
# разнообразия между слайдами. Не используется для hero (там всегда настоящее фото).
ANGLE_BY_SLIDE_TYPE = {
    "specs": "close-up three-quarter angle shot, slightly from above, emphasizing build quality and materials",
    "benefits": "dynamic low angle shot from slightly below, product looks premium and impressive",
    "use_case": "product shown at a natural human eye-level angle, as if seen while using it",
    "trust": "clean straight-on frontal angle with soft rim lighting outlining the edges",
    "extra": "alternate side angle, different composition and framing from the other slides",
}

# Общая "премиальная витрина дорогого магазина" формулировка - используется во ВСЕХ
# промптах фона (и для обычной генерации фона, и как часть промпта для Kontext),
# чтобы товар всегда стоял/лежал на подходящей поверхности, а не висел в воздухе.
PREMIUM_BOUTIQUE_STYLE = (
    "luxury boutique store showcase presentation, the product resting naturally on {surface}, "
    "elegant premium retail display, soft directional studio lighting with gentle shadows and highlights, "
    "shallow depth of field, high-end e-commerce product photography"
)


def _surface(ip: dict) -> str:
    return ip.get("surface_description") or "a premium display surface appropriate for this product"


def _background_prompt(slide_type: str, variation: int, pa: dict, ip: dict) -> str:
    category = pa.get("category", "товар")
    style = pa.get("style", "")
    color_scheme = pa.get("color_scheme", "")
    price_segment = pa.get("price_segment", "средний")
    background_description = ip.get("background_description", "")
    lighting = ip.get("lighting", "мягкое равномерное освещение")
    mood = ip.get("mood", "")
    placement = ip.get("placement", "center")
    surface = _surface(ip)
    boutique = PREMIUM_BOUTIQUE_STYLE.format(surface=surface)

    if slide_type == "hero":
        return (
            f"Professional hero product photography background. Category: {category}, style: {style}. "
            f"{background_description}. {boutique}. Dramatic, eye-catching. Lighting: {lighting}. "
            f"{price_segment} segment. Leave clear space in {placement} where the product will stand on {surface}. "
            f"Aspect ratio 3:4, photorealistic, 4K."
        )
    if slide_type == "specs":
        return (
            f"Clean minimal product photography background. Category: {category}. {boutique}. "
            f"Neutral, uncluttered. Soft even lighting. Leave right area clear for text overlay. "
            f"Aspect ratio 3:4, photorealistic."
        )
    if slide_type == "benefits":
        return (
            f"Soft blurred product photography background. Category: {category}, mood: {mood}. {boutique}. "
            f"Bokeh effect, gentle colors complementing {color_scheme}. Slightly darkened for text readability. "
            f"Aspect ratio 3:4, photorealistic."
        )
    if slide_type == "use_case":
        return (
            f"Lifestyle scene background for {category} product. {background_description}. {boutique}. "
            f"In-use context, natural setting. Natural lighting, warm tones. "
            f"Leave space for product and text. Aspect ratio 3:4, photorealistic."
        )
    if slide_type == "trust":
        return (
            f"Trustworthy clean product photography background. Category: {category}. {boutique}. "
            f"Calm, professional, reassuring. Soft lighting. "
            f"Space for product and text elements. Aspect ratio 3:4, photorealistic."
        )
    # extra
    return (
        f"Additional product photography background, variation {variation}. "
        f"Category: {category}, style: {style}. {boutique}. Different angle and composition from previous slides. "
        f"Aspect ratio 3:4, photorealistic."
    )


def _angle_prompt(slide_type: str, pa: dict, ip: dict) -> str:
    """Промпт для Kontext: перерисовать товар в новой сцене под другим ракурсом."""
    category = pa.get("category", "товар")
    style = pa.get("style", "")
    surface = _surface(ip)
    angle = ANGLE_BY_SLIDE_TYPE.get(slide_type, ANGLE_BY_SLIDE_TYPE["extra"])
    boutique = PREMIUM_BOUTIQUE_STYLE.format(surface=surface)

    return (
        "Recreate this exact product as a professional product photograph in a new scene. "
        f"Keep the product's shape, proportions, colors, logo and any text on it EXACTLY unchanged - "
        f"only change the camera angle, background and lighting. Category: {category}, style: {style}. "
        f"Camera angle: {angle}. {boutique}. Photorealistic, sharp focus on the product, 4K, "
        "aspect ratio 3:4."
    )


def _build_slide_config(
    slide_number: int,
    slide_type: str,
    content: dict,
    pa: dict,
    ip: dict,
    extra_photo_path: str | None = None,
    font_family_key: str = font_catalog.DEFAULT_FONT_KEY,
    accent_color_hex: str | None = None,
) -> dict:
    layout = dict(LAYOUT_DEFAULTS.get(slide_type, LAYOUT_DEFAULTS["extra"]))

    if slide_type == "hero":
        layout["product_placement"] = ip.get("placement", "center")
        layout["product_scale"] = float(ip.get("product_scale", 0.55) or 0.55)

    badge = content.get("badge")
    if badge in (None, "null", ""):
        badge = None

    # hero всегда использует настоящее фото товара (безопасный режим "composite") -
    # это единственный слайд, где 100% гарантирована точность внешнего вида товара.
    #
    # Для остальных слайдов приоритет такой:
    #   1. "photo" - если пользователь прислал ещё реальные фото товара с других
    #      ракурсов, используем ИХ (это точнее и дешевле любой перерисовки);
    #   2. "kontext" - если реальных фото на этот слайд не хватило, но включена
    #      ENABLE_PRODUCT_ANGLE_VARIATION, перерисовываем ракурс нейросетью;
    #   3. "composite" - иначе как hero, то же настоящее фото на новом фоне.
    scene_mode = "composite"
    angle_prompt = None
    product_photo_path = None
    if slide_type != "hero":
        if extra_photo_path:
            scene_mode = "photo"
            product_photo_path = extra_photo_path
        elif config.ENABLE_PRODUCT_ANGLE_VARIATION:
            scene_mode = "kontext"
            angle_prompt = _angle_prompt(slide_type, pa, ip)

    return {
        "slide_number": slide_number,
        "slide_type": slide_type,
        "background_prompt": _background_prompt(slide_type, slide_number, pa, ip),
        "scene_mode": scene_mode,
        "angle_prompt": angle_prompt,
        "product_photo_path": product_photo_path,
        "font_family_key": font_family_key,
        "accent_color_hex": accent_color_hex or font_catalog.accent_for_font(font_family_key),
        "product_placement": layout["product_placement"],
        "product_scale": layout["product_scale"],
        "vertical_bias": layout["vertical_bias"],
        "opacity": layout["opacity"],
        "material": pa.get("material", ""),
        "color_scheme": pa.get("color_scheme", ""),
        "title": content.get("title", ""),
        "subtitle": content.get("subtitle"),
        "badge": badge,
        "items": content.get("items"),
        "text": content.get("text"),
        "cta": content.get("cta"),
    }


async def build_slides(analysis: dict, slide_count: int, extra_photos: list[str] | None = None) -> list[dict]:
    """
    Строит список конфигураций слайдов (для compositing.py + text_overlay.py)
    на основе результата анализа товара и запрошенного количества слайдов.

    extra_photos - дополнительные реальные фото товара с других ракурсов (кроме
    главного, которое всегда идёт на hero-слайд). Раздаются по не-hero слайдам по
    порядку - на них НЕ будет тратиться перерисовка ракурса нейросетью. Если фото
    не хватает на все слайды - оставшиеся либо перерисовываются (Kontext), либо
    используют то же главное фото (см. _build_slide_config).
    """
    pa = analysis.get("product_analysis", {})
    ip = analysis.get("image_placement", {})
    seo_wb = analysis.get("seo_wb", {})
    infographic_slides = seo_wb.get("infographic_slides", []) or []
    extra_photos = list(extra_photos or [])
    photo_idx = 0

    # Шрифт и акцентный цвет подбираются один раз на всю карточку по категории
    # товара (см. services/font_catalog.py) - единый стиль на всех слайдах.
    # Пользователь может переопределить вручную кнопкой "Изменить шрифт/цвет"
    # после генерации (см. handlers/user.py).
    font_family_key = font_catalog.font_for_category(pa.get("category", ""))
    accent_color_hex = font_catalog.accent_for_font(font_family_key)

    def _next_photo(slide_type: str) -> str | None:
        nonlocal photo_idx
        if slide_type == "hero" or photo_idx >= len(extra_photos):
            return None
        photo = extra_photos[photo_idx]
        photo_idx += 1
        return photo

    slides: list[dict] = []

    base_count = min(slide_count, 7, len(infographic_slides) or 7)
    for i in range(base_count):
        item = infographic_slides[i] if i < len(infographic_slides) else {}
        slide_type = item.get("slide_type") or SLIDE_TYPE_PRIORITY[min(i, len(SLIDE_TYPE_PRIORITY) - 1)]
        slide_number = item.get("slide_number", i + 1)
        slides.append(
            _build_slide_config(
                slide_number, slide_type, item, pa, ip, _next_photo(slide_type), font_family_key, accent_color_hex
            )
        )

    if slide_count > 7:
        extra_needed = slide_count - 7
        try:
            extra_content = await product_detect.generate_extra_slides_content(
                pa.get("product_name", "товар"), pa.get("category", ""), extra_needed
            )
        except Exception as e:
            logger.error("Не удалось получить контент для доп. слайдов: %s", e)
            extra_content = [{"title": f"Дополнительно {i + 1}", "items": []} for i in range(extra_needed)]

        for i, content in enumerate(extra_content[:extra_needed]):
            slides.append(
                _build_slide_config(
                    8 + i, "extra", content, pa, ip, _next_photo("extra"), font_family_key, accent_color_hex
                )
            )

    return slides
