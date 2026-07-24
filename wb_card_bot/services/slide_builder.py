"""Распределение контента (из анализа OpenRouter) по слайдам: макеты, фон-промпты, позиционирование."""
from __future__ import annotations

import logging
from typing import Any

import config
from services import category_presets, font_catalog, product_detect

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

# КРИТИЧНО: без этой инструкции Kontext сам решает, куда поставить товар в кадре,
# и часто ставит его туда, где наш код рисует текст (см. text_overlay.py - там у
# каждого типа слайда СВОЯ фиксированная текстовая зона). Зоны ниже подобраны так,
# чтобы зеркально совпадать с реальными координатами текста в _layout_* функциях
# text_overlay.py - иначе получается наложение текста на товар вместо "обтекания".
TEXT_ZONE_BY_SLIDE_TYPE = {
    "specs": (
        "CRITICAL COMPOSITION RULE: position the product entirely within the LEFT 40% of the frame, "
        "roughly centered vertically. The RIGHT 55% of the frame MUST remain a clear, uncluttered, "
        "low-detail area (plain background only, no product parts crossing into it) - text will be "
        "overlaid there."
    ),
    "benefits": (
        "CRITICAL COMPOSITION RULE: position the product entirely within the BOTTOM 35% of the frame. "
        "The TOP 60% of the frame MUST remain a clear, uncluttered, low-detail area (plain background "
        "only, no product parts crossing into it) - text will be overlaid there."
    ),
    "use_case": (
        "CRITICAL COMPOSITION RULE: position the product entirely within the TOP 55% of the frame. "
        "The BOTTOM 40% of the frame MUST remain a clear, uncluttered, low-detail area (plain "
        "background only, no product parts crossing into it) - text will be overlaid there."
    ),
    "trust": (
        "CRITICAL COMPOSITION RULE: position the product small, entirely within the TOP 35% of the "
        "frame. The MIDDLE and BOTTOM of the frame MUST remain a clear, uncluttered, low-detail area "
        "(plain background only, no product parts crossing into it) - text and a call-to-action "
        "button will be overlaid there."
    ),
    "extra": (
        "CRITICAL COMPOSITION RULE: position the product to one side or within the bottom third of "
        "the frame, leaving a large clear, uncluttered, low-detail area elsewhere in the frame - "
        "text will be overlaid there."
    ),
}

# Общая "премиальная витрина дорогого магазина" формулировка - используется в промптах
# обычной генерации фона (НЕ в Kontext - там товар настоящий, см. _angle_prompt).
# ВАЖНО: раньше здесь было "the product resting naturally on {surface}" - эта фраза
# прямо просила модель нарисовать КАКОЙ-ТО товар на поверхности, не уточняя какой,
# и модель придумывала свой (часто не тот и не туда) - именно так на фоне появлялся
# посторонний товар/человек. Теперь просим только ПУСТУЮ сцену под будущий композитинг.
PREMIUM_BOUTIQUE_STYLE = (
    "luxury boutique store showcase presentation featuring {surface}, empty space where a product "
    "will be placed afterwards, elegant premium retail display, soft directional studio lighting with "
    "gentle shadows and highlights, shallow depth of field, high-end e-commerce photography backdrop"
)

# КРИТИЧНО: без этой инструкции text-to-image модель по умолчанию рисует "product
# photography" СО своим собственным товаром/человеком/манекеном в кадре - а мы потом
# вставляем поверх настоящее фото клиента, из-за чего на выходе получается два товара
# сразу (например "клиент прислал платье на девушке - а на фоне ещё одна девушка").
EMPTY_SCENE_INSTRUCTION = (
    "IMPORTANT: this image must be completely EMPTY of any product, item, clothing, person, mannequin, "
    "model, animal or object of any kind - do not generate any of these. Show ONLY the empty backdrop, "
    "surface and environment. The real product will be composited into this scene separately afterwards."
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
            f"{price_segment} segment. Leave clear empty space in {placement} where a product will be "
            f"placed afterwards on {surface}. {EMPTY_SCENE_INSTRUCTION} "
            f"Aspect ratio 3:4, photorealistic, 4K."
        )
    if slide_type == "specs":
        return (
            f"Clean minimal product photography background. Category: {category}. {boutique}. "
            f"Neutral, uncluttered. Soft even lighting. Leave right area clear for text overlay. "
            f"{EMPTY_SCENE_INSTRUCTION} "
            f"Aspect ratio 3:4, photorealistic."
        )
    if slide_type == "benefits":
        return (
            f"Soft blurred product photography background. Category: {category}, mood: {mood}. {boutique}. "
            f"Bokeh effect, gentle colors complementing {color_scheme}. Slightly darkened for text readability. "
            f"{EMPTY_SCENE_INSTRUCTION} "
            f"Aspect ratio 3:4, photorealistic."
        )
    if slide_type == "use_case":
        return (
            f"Lifestyle scene background for {category} product. {background_description}. {boutique}. "
            f"In-use context, natural setting. Natural lighting, warm tones. "
            f"Leave space for product and text. {EMPTY_SCENE_INSTRUCTION} "
            f"Aspect ratio 3:4, photorealistic."
        )
    if slide_type == "trust":
        return (
            f"Trustworthy clean product photography background. Category: {category}. {boutique}. "
            f"Calm, professional, reassuring. Soft lighting. "
            f"Space for product and text elements. {EMPTY_SCENE_INSTRUCTION} "
            f"Aspect ratio 3:4, photorealistic."
        )
    # extra
    return (
        f"Additional product photography background, variation {variation}. "
        f"Category: {category}, style: {style}. {boutique}. Different angle and composition from previous slides. "
        f"{EMPTY_SCENE_INSTRUCTION} "
        f"Aspect ratio 3:4, photorealistic."
    )


def _angle_prompt(slide_type: str, pa: dict, ip: dict) -> str:
    """Промпт для Kontext: перерисовать товар в новой сцене под другим ракурсом."""
    category = pa.get("category", "товар")
    style = pa.get("style", "")
    surface = _surface(ip)
    angle = ANGLE_BY_SLIDE_TYPE.get(slide_type, ANGLE_BY_SLIDE_TYPE["extra"])
    boutique = PREMIUM_BOUTIQUE_STYLE.format(surface=surface)
    text_zone = TEXT_ZONE_BY_SLIDE_TYPE.get(slide_type, TEXT_ZONE_BY_SLIDE_TYPE["extra"])

    return (
        "Recreate this exact product as a professional product photograph in a new scene. "
        f"Keep the product's shape, proportions, colors, logo and any text on it EXACTLY unchanged - "
        f"only change the camera angle, background, lighting and its position/scale within the frame. "
        f"Category: {category}, style: {style}. Camera angle: {angle}. {boutique}. "
        f"{text_zone} "
        "Photorealistic, sharp focus on the product, 4K, aspect ratio 3:4."
    )


# Стиль фона для слайдов БЕЗ товара (has_product=False, см. category_presets.py) -
# ПЛОСКИЙ графический дизайн (как баннер/экран приложения), а НЕ AI-фотореалистичная
# сцена. Это ключевой вывод из разбора реальных карточек WB конкурентов: большинство
# слайдов там - это цветной/градиентный фон под текстовые пилюли-бейджи, вообще без
# попытки сгенерировать "фотографию", а товар показан только на 1-2 слайдах.
GRAPHIC_BACKGROUND_STYLE = (
    "flat graphic design background for a marketplace product card, NOT a photorealistic scene, NOT "
    "studio photography, NOT a 3D render - this is a 2D graphic design composition like a mobile app "
    "screen or premium banner ad. Solid color fill or smooth soft gradient, clean geometric or organic "
    "abstract shapes, subtle decorative elements allowed (soft blurred circles, thin diagonal stripes, "
    "minimal abstract patterns). Flat design aesthetic, no realistic lighting, no shadows, no depth, no "
    "material textures, no photography of any kind."
)


def _graphic_prompt(slide_type: str, pa: dict, ip: dict) -> str:
    """Промпт для слайдов без товара: чистый графический фон под текст/бейджи."""
    category = pa.get("category", "товар")
    color_scheme = pa.get("color_scheme", "") or ip.get("mood", "")
    mood = ip.get("mood", "")

    return (
        f"{GRAPHIC_BACKGROUND_STYLE} "
        f"Category context: {category}. Color palette inspired by: {color_scheme or 'premium neutral tones'}. "
        f"Mood: {mood or 'clean, trustworthy, premium'}. Keep the whole frame calm and uncluttered so text "
        f"badges and bullet points can be overlaid anywhere on it. "
        f"Aspect ratio 3:4, 4K, no text, no letters, no numbers, no logos, no watermarks generated in the image."
    )


def _build_slide_config(
    slide_number: int,
    slide_type: str,
    content: dict,
    pa: dict,
    ip: dict,
    profile: str,
    extra_photo_path: str | None = None,
    font_family_key: str = font_catalog.DEFAULT_FONT_KEY,
    accent_color_hex: str | None = None,
    logo_path: str | None = None,
) -> dict:
    layout = dict(LAYOUT_DEFAULTS.get(slide_type, LAYOUT_DEFAULTS["extra"]))

    if slide_type == "hero":
        layout["product_placement"] = ip.get("placement", "center")
        layout["product_scale"] = float(ip.get("product_scale", 0.55) or 0.55)

    badge = content.get("badge")
    if badge in (None, "null", ""):
        badge = None

    has_product = slide_type == "hero" or category_presets.has_product(profile, slide_type)

    # hero всегда использует настоящее фото товара (безопасный режим "composite") -
    # единственный слайд, где 100% гарантирована точность внешнего вида. Остальные
    # слайды без товара (has_product=False, см. category_presets.py) - чистый
    # графический дизайн-фон под текст/бейджи: как у реальных карточек WB, там НЕ
    # каждый слайд показывает товар. Если товар всё же нужен, приоритет такой:
    #   1. "photo" - если пользователь прислал ещё реальные фото товара с других
    #      ракурсов, используем ИХ (это точнее и дешевле любой перерисовки);
    #   2. "kontext" - если реальных фото не хватило, но включена
    #      ENABLE_PRODUCT_ANGLE_VARIATION И профиль категории вообще допускает
    #      вариацию ракурса (photo_heavy/balanced - для text_heavy сюда не попадаем,
    #      там has_product=False везде кроме hero);
    #   3. "composite" - иначе как hero, то же настоящее фото на новом фоне.
    if not has_product:
        scene_mode = "graphic"
        background_prompt = _graphic_prompt(slide_type, pa, ip)
        angle_prompt = None
        product_photo_path = None
        product_placement = None
        product_scale = None
    else:
        background_prompt = _background_prompt(slide_type, slide_number, pa, ip)
        product_placement = layout["product_placement"]
        product_scale = layout["product_scale"]
        scene_mode = "composite"
        angle_prompt = None
        product_photo_path = None
        if slide_type != "hero":
            if extra_photo_path:
                scene_mode = "photo"
                product_photo_path = extra_photo_path
            elif config.ENABLE_PRODUCT_ANGLE_VARIATION and category_presets.allow_angle_variation(profile):
                scene_mode = "kontext"
                angle_prompt = _angle_prompt(slide_type, pa, ip)

    return {
        "slide_number": slide_number,
        "slide_type": slide_type,
        "background_prompt": background_prompt,
        "scene_mode": scene_mode,
        "angle_prompt": angle_prompt,
        "product_photo_path": product_photo_path,
        "font_family_key": font_family_key,
        "accent_color_hex": accent_color_hex or font_catalog.accent_for_font(font_family_key),
        "product_placement": product_placement,
        "product_scale": product_scale,
        "vertical_bias": layout["vertical_bias"],
        "opacity": layout["opacity"],
        "material": pa.get("material", ""),
        "color_scheme": pa.get("color_scheme", ""),
        # Сохраняются на каждом слайде, чтобы при "Сохранить как шаблон" можно было
        # взять эти значения с любого слайда готовой карточки (см. handlers/user.py).
        "surface_description": ip.get("surface_description", ""),
        "lighting": ip.get("lighting", ""),
        "mood": ip.get("mood", ""),
        "has_product": has_product,
        "logo_path": logo_path,
        "title": content.get("title", ""),
        "subtitle": content.get("subtitle"),
        "badge": badge,
        "items": content.get("items"),
        "text": content.get("text"),
        "cta": content.get("cta"),
    }


async def build_slides(
    analysis: dict,
    slide_count: int,
    extra_photos: list[str] | None = None,
    style_template: dict | None = None,
    logo_path: str | None = None,
) -> list[dict]:
    """
    Строит список конфигураций слайдов (для compositing.py + text_overlay.py)
    на основе результата анализа товара и запрошенного количества слайдов.

    extra_photos - дополнительные реальные фото товара с других ракурсов (кроме
    главного, которое всегда идёт на hero-слайд). Раздаются по слайдам, которые
    показывают товар (см. category_presets.has_product), по порядку - на них НЕ
    будет тратиться перерисовка ракурса нейросетью. Если фото не хватает - либо
    перерисовываются (Kontext, если профиль категории это допускает), либо
    используют то же главное фото (см. _build_slide_config).

    style_template - сохранённый пользователем шаблон дизайна (database.models
    .design_templates): переопределяет автоподбор шрифта/цвета по категории и,
    если заданы, предпочитаемые поверхность/свет/настроение сцены - чтобы новая
    карточка была в уже понравившемся стиле, даже для другого товара. Количество
    слайдов и площадка в шаблоне НЕ хранятся - их продолжаем спрашивать каждый раз.

    logo_path - путь к PNG-логотипу бренда без фона (если пользователь согласился
    его добавить, см. handlers/user.py), накладывается поверх каждого слайда в
    text_overlay.py.
    """
    pa = analysis.get("product_analysis", {})
    ip = dict(analysis.get("image_placement", {}))  # копия - не мутируем результат анализа
    seo_wb = analysis.get("seo_wb", {})
    infographic_slides = seo_wb.get("infographic_slides", []) or []
    extra_photos = list(extra_photos or [])
    photo_idx = 0

    # Профиль структуры карточки по категории товара (photo_heavy/text_heavy/balanced,
    # см. services/category_presets.py) - определяет, какие слайды вообще показывают
    # реальный товар, а какие - чистый графический дизайн под текст/бейджи.
    profile = category_presets.profile_for_category(pa.get("category", ""))

    if style_template:
        # Товар-специфичные факты (placement/product_scale/background_description)
        # остаются из СВЕЖЕГО анализа - переопределяем только "стилевые" поля.
        if style_template.get("surface_description"):
            ip["surface_description"] = style_template["surface_description"]
        if style_template.get("lighting"):
            ip["lighting"] = style_template["lighting"]
        if style_template.get("mood"):
            ip["mood"] = style_template["mood"]
        font_family_key = style_template["font_family_key"]
        accent_color_hex = style_template["accent_color_hex"]
    else:
        # Шрифт и акцентный цвет подбираются один раз на всю карточку по категории
        # товара (см. services/font_catalog.py) - единый стиль на всех слайдах.
        # Пользователь может переопределить вручную кнопкой "Изменить шрифт/цвет"
        # после генерации (см. handlers/user.py).
        font_family_key = font_catalog.font_for_category(pa.get("category", ""))
        accent_color_hex = font_catalog.accent_for_font(font_family_key)

    def _next_photo(slide_type: str) -> str | None:
        nonlocal photo_idx
        # Не тратим реальное доп. фото на слайд, который по профилю категории
        # вообще не показывает товар (has_product=False) - иначе фото было бы
        # загружено, но проигнорировано, а слайдам, которым оно действительно
        # нужно, могло бы не хватить.
        if slide_type == "hero" or photo_idx >= len(extra_photos):
            return None
        if not category_presets.has_product(profile, slide_type):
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
                slide_number,
                slide_type,
                item,
                pa,
                ip,
                profile,
                _next_photo(slide_type),
                font_family_key,
                accent_color_hex,
                logo_path,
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
                    8 + i,
                    "extra",
                    content,
                    pa,
                    ip,
                    profile,
                    _next_photo("extra"),
                    font_family_key,
                    accent_color_hex,
                    logo_path,
                )
            )

    return slides
