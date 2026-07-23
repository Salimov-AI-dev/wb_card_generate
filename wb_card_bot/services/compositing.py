"""Вставка товара на сгенерированный фон: масштаб, позиционирование, тень, отражение, цветокоррекция."""
from __future__ import annotations

import io
import logging

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

import config

logger = logging.getLogger(__name__)

CANVAS_SIZE = (config.CANVAS_WIDTH, config.CANVAS_HEIGHT)

GLOSSY_MATERIAL_HINTS = (
    "стекл", "метал", "хром", "глянц", "зеркал", "лак", "керамик", "пластик глянц",
)


def is_glossy_material(material: str) -> bool:
    material = (material or "").lower()
    return any(hint in material for hint in GLOSSY_MATERIAL_HINTS)


def prepare_background(image_bytes: bytes) -> Image.Image:
    """Открывает сгенерированный фон и приводит к финальному холсту 900x1200 (cover-crop)."""
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    return ImageOps.fit(img, CANVAS_SIZE, method=Image.LANCZOS, centering=(0.5, 0.5))


def load_product(product_png_path: str) -> Image.Image:
    """Открывает PNG товара и обрезает прозрачные поля по границе объекта."""
    img = Image.open(product_png_path).convert("RGBA")
    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)
    return img


def _scale_product(
    product: Image.Image,
    canvas_size: tuple[int, int],
    product_scale: float,
    max_width_ratio: float = 0.82,
) -> Image.Image:
    """
    Масштабирует товар так, чтобы он помещался в кадре и по высоте (product_scale
    от высоты холста), и по ширине (не более max_width_ratio от ширины холста).
    Без этого широкие товары (колонки, коробки, ноутбуки) при масштабировании
    только по высоте вылезают за края холста и закрывают собой весь фон.
    """
    product_scale = max(0.2, min(product_scale, 0.85))  # защита от аномальных значений из LLM

    target_height = canvas_size[1] * product_scale
    ratio_by_height = target_height / product.height

    max_width = canvas_size[0] * max_width_ratio
    ratio_by_width = max_width / product.width

    ratio = min(ratio_by_height, ratio_by_width)

    new_width = max(1, int(product.width * ratio))
    new_height = max(1, int(product.height * ratio))
    return product.resize((new_width, new_height), Image.LANCZOS)


def _compute_position(
    canvas_size: tuple[int, int], product_size: tuple[int, int], placement: str, vertical_bias: float
) -> tuple[int, int]:
    cw, ch = canvas_size
    pw, ph = product_size

    if placement == "left":
        x = int(cw * 0.08)
    elif placement == "right":
        x = cw - pw - int(cw * 0.08)
    else:  # center / bottom_center
        x = (cw - pw) // 2

    x = max(0, min(x, cw - pw))

    center_y = int(ch * vertical_bias)
    y = center_y - ph // 2
    y = max(0, min(y, ch - ph))
    return x, y


def _add_shadow(canvas: Image.Image, product: Image.Image, position: tuple[int, int]) -> None:
    """Рисует мягкую тень товара прямо на холсте (модифицирует canvas in-place)."""
    x, y = position
    offset_x, offset_y = 10, 12

    shadow_layer = Image.new("L", canvas.size, 0)
    shadow_layer.paste(product.split()[-1], (x + offset_x, y + offset_y))
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=14))
    shadow_layer = shadow_layer.point(lambda a: int(a * 0.7))  # opacity ~70%

    shadow_rgba = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    shadow_rgba.putalpha(shadow_layer)

    blended = Image.alpha_composite(canvas.convert("RGBA"), shadow_rgba).convert("RGB")
    canvas.paste(blended, (0, 0))


def _add_reflection(canvas: Image.Image, product: Image.Image, position: tuple[int, int]) -> None:
    """Добавляет лёгкое отражение под товаром (для глянцевых/стеклянных материалов)."""
    x, y = position
    reflection = ImageOps.flip(product)

    # Линейное затухание непрозрачности с 20% до 0% сверху вниз отражения
    gradient = Image.linear_gradient("L").resize(reflection.size)
    gradient = ImageOps.flip(gradient).point(lambda v: int(v / 255 * 0.20 * 255))

    reflection_alpha = Image.composite(reflection.split()[-1], Image.new("L", reflection.size, 0), gradient)
    reflection.putalpha(reflection_alpha)

    reflect_y = y + product.height
    if reflect_y < canvas.height:
        canvas.paste(reflection, (x, reflect_y), reflection)


def _color_correct(product: Image.Image, background: Image.Image, position: tuple[int, int]) -> Image.Image:
    """Слегка подстраивает яркость товара под среднюю яркость фона в зоне размещения (в пределах ±10%)."""
    x, y = position
    region = background.crop((
        max(0, x), max(0, y), min(background.width, x + product.width), min(background.height, y + product.height)
    )).convert("L")
    if region.width == 0 or region.height == 0:
        return product

    bg_brightness = sum(region.getdata()) / (region.width * region.height)

    rgb_product = product.convert("RGB")
    product_l = rgb_product.convert("L")
    product_brightness = sum(product_l.getdata()) / (product_l.width * product_l.height) or 1

    ratio = bg_brightness / product_brightness
    factor = max(0.9, min(1.1, ratio))  # ограничиваем коррекцию ±10%

    enhancer = ImageEnhance.Brightness(rgb_product)
    corrected_rgb = enhancer.enhance(factor)

    corrected = Image.merge("RGBA", (*corrected_rgb.split(), product.split()[-1]))
    return corrected


def composite_slide(
    background_bytes: bytes,
    product_png_path: str,
    placement: str = "center",
    product_scale: float = 0.55,
    vertical_bias: float = 0.55,
    opacity: float = 1.0,
    material: str = "",
) -> Image.Image:
    """
    Собирает один слайд: товар на сгенерированном фоне, с тенью, опциональным отражением
    и лёгкой цветокоррекцией. Возвращает RGB-изображение размера CANVAS_WIDTH x CANVAS_HEIGHT.
    Текст на этом этапе ещё не наносится (см. services/text_overlay.py).
    """
    background = prepare_background(background_bytes)
    product = load_product(product_png_path)
    product = _scale_product(product, background.size, product_scale)

    position = _compute_position(background.size, product.size, placement, vertical_bias)
    product = _color_correct(product, background, position)

    canvas = background.convert("RGB")
    _add_shadow(canvas, product, position)

    if is_glossy_material(material):
        _add_reflection(canvas, product, position)

    if opacity < 1.0:
        alpha = product.split()[-1].point(lambda a: int(a * opacity))
        product = Image.merge("RGBA", (*product.convert("RGB").split(), alpha))

    canvas.paste(product, position, product)
    return canvas


def make_ozon_thumbnail(product_png_path: str) -> Image.Image:
    """Миниатюра для Ozon: товар по центру на белом фоне, БЕЗ текста, 200x200."""
    size = (config.OZON_THUMB_SIZE, config.OZON_THUMB_SIZE)
    canvas = Image.new("RGB", size, (255, 255, 255))

    product = load_product(product_png_path)
    target = int(size[1] * 0.8)
    ratio = target / max(product.width, product.height)
    new_size = (max(1, int(product.width * ratio)), max(1, int(product.height * ratio)))
    product = product.resize(new_size, Image.LANCZOS)

    x = (size[0] - product.width) // 2
    y = (size[1] - product.height) // 2
    canvas.paste(product, (x, y), product)
    return canvas
