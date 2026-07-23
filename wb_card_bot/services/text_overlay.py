"""Нанесение текстовой инфографики на готовый слайд (заголовки, буллиты, бейджи, CTA)."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import config

logger = logging.getLogger(__name__)

CANVAS_SIZE = (config.CANVAS_WIDTH, config.CANVAS_HEIGHT)

# Размеры шрифтов для холста 900x1200. Текст ложится прямо на фон (без подложки),
# поэтому крупнее, чем в среднем по рынку - должен читаться без блока-заливки за счёт
# обводки и цветокора под яркость фона (см. colors_for_region).
FONT_SIZES = {
    "title_large": 78,
    "title_medium": 54,
    "subtitle": 40,
    "body": 32,
    "bullet": 30,
    "badge": 24,
    "small_note": 20,
}
MIN_FONT_SIZE = 22

# Файлы Montserrat, как указано в ТЗ (кладутся в FONTS_PATH или ./fonts)
MONTSERRAT_FILES = {
    "bold": "Montserrat-Bold.ttf",
    "semibold": "Montserrat-SemiBold.ttf",
    "regular": "Montserrat-Regular.ttf",
    "medium": "Montserrat-Medium.ttf",
}

# ВАЖНО: пакет "fonts-montserrat" из исходного ТЗ не существует в стандартных
# репозиториях Debian/Ubuntu, поэтому его нет в Dockerfile. Если реальные файлы
# Montserrat-*.ttf лежат в FONTS_PATH/./fonts - используются они (см. README,
# как их туда добавить). Если нет - надёжный fallback на DejaVu Sans (пакет
# fonts-dejavu-core, который в Dockerfile ставится через apt и гарантированно
# существует), у него полная поддержка кириллицы. Самый последний fallback -
# встроенный шрифт Pillow без поддержки кириллицы (с предупреждением в лог).
DEJAVU_FILES = {
    "bold": "DejaVuSans-Bold.ttf",
    "semibold": "DejaVuSans-Bold.ttf",
    "regular": "DejaVuSans.ttf",
    "medium": "DejaVuSans.ttf",
}
DEJAVU_SEARCH_DIRS = [
    "/usr/share/fonts/truetype/dejavu",
    "/usr/share/fonts/dejavu",
    "/usr/share/fonts/truetype/DejaVuSans",
]

_font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}
_warned_fallback = False
_warned_no_font = False


def _find_font_path(weight: str) -> str | None:
    search_dirs = [config.FONTS_PATH, str(Path(__file__).resolve().parent.parent / "fonts")]
    for directory in search_dirs:
        candidate = Path(directory) / MONTSERRAT_FILES[weight]
        if candidate.is_file():
            return str(candidate)

    global _warned_fallback
    for directory in DEJAVU_SEARCH_DIRS:
        candidate = Path(directory) / DEJAVU_FILES[weight]
        if candidate.is_file():
            if not _warned_fallback:
                logger.warning(
                    "Montserrat не найден в %s - использую DejaVu Sans как fallback "
                    "(положи Montserrat-*.ttf в FONTS_PATH для фирменной типографики).",
                    search_dirs,
                )
                _warned_fallback = True
            return str(candidate)

    return None


def get_font(weight: str, size: int) -> ImageFont.ImageFont:
    key = (weight, size)
    if key in _font_cache:
        return _font_cache[key]

    path = _find_font_path(weight)
    if path:
        font = ImageFont.truetype(path, size)
    else:
        global _warned_no_font
        if not _warned_no_font:
            logger.warning(
                "Ни Montserrat, ни DejaVu Sans не найдены - использую стандартный шрифт Pillow "
                "(кириллица может отображаться некорректно)."
            )
            _warned_no_font = True
        try:
            font = ImageFont.load_default(size=size)
        except TypeError:
            font = ImageFont.load_default()

    _font_cache[key] = font
    return font


# ==================== Цвета ====================

RU_COLOR_MAP = {
    "красн": (214, 48, 49), "оранж": (230, 126, 34), "желт": (241, 196, 15),
    "зелен": (39, 174, 96), "голуб": (52, 152, 219), "син": (41, 84, 214),
    "фиолет": (155, 89, 182), "розов": (233, 30, 99), "черн": (30, 30, 30),
    "бел": (245, 245, 245), "сер": (127, 140, 141), "коричнев": (121, 85, 72),
    "бежев": (222, 184, 135), "золот": (212, 175, 55), "серебр": (192, 192, 192),
}
DEFAULT_ACCENT = (230, 70, 60)


def parse_accent_color(color_scheme: str) -> tuple[int, int, int]:
    """Пытается вытащить акцентный RGB-цвет из текстового описания color_scheme."""
    text = (color_scheme or "").lower()
    for key, rgb in RU_COLOR_MAP.items():
        if key in text:
            return rgb
    return DEFAULT_ACCENT


def sample_brightness(image: Image.Image, box: tuple[int, int, int, int]) -> float:
    x0, y0, x1, y1 = box
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(image.width, x1), min(image.height, y1)
    if x1 <= x0 or y1 <= y0:
        return 128.0
    region = image.crop((x0, y0, x1, y1)).convert("L")
    pixels = list(region.getdata())
    return sum(pixels) / len(pixels)


def colors_for_region(image: Image.Image, box: tuple[int, int, int, int]) -> dict:
    """
    Текст ложится прямо на фон без подложки-заливки: цвет текста и его обводки
    (stroke) подбираются под яркость фона в зоне текста, чтобы читалось само по
    себе (за счёт цветокора и контраста), а не за счёт полупрозрачного блока.
    """
    brightness = sample_brightness(image, box)
    if brightness < 140:
        return {"text_color": (255, 255, 255), "stroke_color": (25, 25, 25)}
    return {"text_color": (20, 20, 20), "stroke_color": (255, 255, 255)}


# ==================== Измерение и перенос текста ====================

def _measure(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0], bbox[3] - bbox[1]


def _wrap_greedy(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        w, _ = _measure(draw, candidate, font)
        if w <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    weight: str,
    start_size: int,
    max_width: int,
    max_lines: int,
    min_size: int = MIN_FONT_SIZE,
) -> tuple[ImageFont.ImageFont, list[str]]:
    """Подбирает размер шрифта и переносит текст, пока не влезет в max_lines строк."""
    size = start_size
    while size >= min_size:
        font = get_font(weight, size)
        lines = _wrap_greedy(draw, text, font, max_width)
        if len(lines) <= max_lines:
            return font, lines
        size -= 2

    font = get_font(weight, min_size)
    lines = _wrap_greedy(draw, text, font, max_width)[:max_lines]
    if lines:
        last = lines[-1]
        while _measure(draw, last + "…", font)[0] > max_width and len(last) > 1:
            last = last[:-1]
        lines[-1] = last + "…"
    return font, lines


# ==================== Примитивы рисования ====================

def draw_text_block(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    lines: list[str],
    font: ImageFont.ImageFont,
    fill: tuple,
    stroke_fill: tuple = (0, 0, 0),
    stroke_width: int = 3,
    align: str = "left",
    line_gap: float = 1.3,
) -> int:
    """
    Рисует текст без подложки: мягкая тень для глубины + обводка (stroke) для
    читаемости прямо на фоне. Возвращает итоговую высоту блока.
    """
    x, y = xy
    _, line_h = _measure(draw, "Ёq", font)
    line_height = int(line_h * line_gap)

    for line in lines:
        w, _ = _measure(draw, line, font)
        line_x = x
        if align == "center":
            line_x = x - w // 2
        elif align == "right":
            line_x = x - w
        draw.text((line_x + 3, y + 4), line, font=font, fill=(0, 0, 0, 80))
        draw.text((line_x, y), line, font=font, fill=fill, stroke_width=stroke_width, stroke_fill=stroke_fill)
        y += line_height

    return y - xy[1]


def draw_badge(
    draw: ImageDraw.ImageDraw,
    canvas_size: tuple[int, int],
    text: str,
    font: ImageFont.ImageFont,
    bg_color: tuple,
    text_color: tuple = (255, 255, 255),
    corner: str = "top_right",
) -> None:
    cw, _ = canvas_size
    pad_x, pad_y = 12, 6
    w, h = _measure(draw, text, font)
    margin = 24

    if corner == "top_right":
        x0 = cw - margin - (w + pad_x * 2)
    else:
        x0 = margin
    y0 = margin

    box = (x0, y0, x0 + w + pad_x * 2, y0 + h + pad_y * 2)
    draw.rounded_rectangle(box, radius=8, fill=bg_color)
    draw.text((x0 + pad_x, y0 + pad_y), text, font=font, fill=text_color)


def draw_cta_button(
    draw: ImageDraw.ImageDraw,
    canvas_size: tuple[int, int],
    text: str,
    font: ImageFont.ImageFont,
    bg_color: tuple,
    text_color: tuple = (255, 255, 255),
    y_ratio: float = 0.90,
) -> None:
    cw, ch = canvas_size
    pad_x, pad_y = 20, 12
    w, h = _measure(draw, text, font)
    box_w = w + pad_x * 2
    x0 = (cw - box_w) // 2
    y0 = int(ch * y_ratio)
    box = (x0, y0, x0 + box_w, y0 + h + pad_y * 2)
    draw.rounded_rectangle(box, radius=12, fill=bg_color)
    draw.text((x0 + pad_x, y0 + pad_y), text, font=font, fill=text_color)


def draw_bullets(
    draw: ImageDraw.ImageDraw,
    items: list[str],
    start_xy: tuple[int, int],
    font: ImageFont.ImageFont,
    text_color: tuple,
    accent_color: tuple,
    max_width: int,
    stroke_color: tuple = (0, 0, 0),
) -> int:
    x, y = start_xy
    marker_d = 16
    text_x = x + marker_d + 18

    for item in items:
        lines = _wrap_greedy(draw, item, font, max_width - marker_d - 18)[:2]
        _, line_h = _measure(draw, "Ёq", font)
        marker_y = y + line_h // 2 - marker_d // 2
        draw.ellipse(
            (x, marker_y, x + marker_d, marker_y + marker_d), fill=accent_color, outline=stroke_color, width=2
        )

        for line in lines:
            draw.text((text_x + 2, y + 3), line, font=font, fill=(0, 0, 0, 80))
            draw.text((text_x, y), line, font=font, fill=text_color, stroke_width=2, stroke_fill=stroke_color)
            y += int(line_h * 1.4)
        y += 8

    return y - start_xy[1]


# ==================== Макеты по типам слайдов ====================

MARGIN = 45
CONTENT_WIDTH = config.CANVAS_WIDTH - 2 * MARGIN


def _layout_hero(draw, canvas, cfg, colors, accent):
    cw, ch = canvas.size
    top_box = (0, 0, cw, int(ch * 0.36))
    rc = colors_for_region(canvas, top_box)

    if cfg.get("badge"):
        draw_badge(draw, canvas.size, cfg["badge"], get_font("bold", FONT_SIZES["badge"]), accent)

    title_font, title_lines = fit_text(
        draw, cfg["title"], "bold", FONT_SIZES["title_large"], CONTENT_WIDTH, max_lines=2
    )

    y = int(ch * 0.07)
    y += draw_text_block(draw, (MARGIN, y), title_lines, title_font, rc["text_color"], rc["stroke_color"], stroke_width=4)

    if cfg.get("subtitle"):
        y += 14
        subtitle_font, subtitle_lines = fit_text(
            draw, cfg["subtitle"], "semibold", FONT_SIZES["subtitle"], CONTENT_WIDTH, max_lines=3
        )
        draw_text_block(draw, (MARGIN, y), subtitle_lines, subtitle_font, rc["text_color"], rc["stroke_color"])


def _layout_specs(draw, canvas, cfg, colors, accent):
    cw, ch = canvas.size
    # Товар размещён слева (см. product_placement="left" в slide_builder) - текст в правой колонке
    col_x = int(cw * 0.44)
    col_width = cw - col_x - MARGIN
    box = (col_x, int(ch * 0.30), cw - MARGIN, int(ch * 0.85))
    rc = colors_for_region(canvas, box)

    y = box[1]
    title_font, title_lines = fit_text(draw, cfg["title"], "bold", FONT_SIZES["title_medium"], col_width, 2)
    y += draw_text_block(draw, (col_x, y), title_lines, title_font, rc["text_color"], rc["stroke_color"], stroke_width=3)
    y += 20

    body_font = get_font("medium", FONT_SIZES["bullet"])
    for item in cfg.get("items", []):
        lines = _wrap_greedy(draw, item, body_font, col_width)[:2]
        y += draw_text_block(draw, (col_x, y), lines, body_font, rc["text_color"], rc["stroke_color"], stroke_width=2)
        y += 10


def _layout_benefits(draw, canvas, cfg, colors, accent):
    cw, ch = canvas.size
    box = (MARGIN, int(ch * 0.05), cw - MARGIN, int(ch * 0.62))
    rc = colors_for_region(canvas, box)

    y = box[1]
    title_font, title_lines = fit_text(draw, cfg["title"], "bold", FONT_SIZES["title_medium"], CONTENT_WIDTH, 2)
    y += draw_text_block(draw, (MARGIN, y), title_lines, title_font, rc["text_color"], rc["stroke_color"], stroke_width=3)
    y += 22

    bullet_font = get_font("medium", FONT_SIZES["bullet"])
    draw_bullets(
        draw, cfg.get("items", []), (MARGIN, y), bullet_font, rc["text_color"], accent, CONTENT_WIDTH, rc["stroke_color"]
    )


def _layout_use_case(draw, canvas, cfg, colors, accent):
    cw, ch = canvas.size
    box = (MARGIN, int(ch * 0.58), cw - MARGIN, ch - 30)
    rc = colors_for_region(canvas, box)

    y = box[1]
    title_font, title_lines = fit_text(draw, cfg["title"], "bold", FONT_SIZES["title_medium"], CONTENT_WIDTH, 2)
    y += draw_text_block(draw, (MARGIN, y), title_lines, title_font, rc["text_color"], rc["stroke_color"], stroke_width=3)
    y += 16

    body_font = get_font("regular", FONT_SIZES["body"])
    _, body_lines = fit_text(draw, cfg.get("text", ""), "regular", FONT_SIZES["body"], CONTENT_WIDTH, 4)
    draw_text_block(draw, (MARGIN, y), body_lines, body_font, rc["text_color"], rc["stroke_color"], stroke_width=2)


def _layout_trust(draw, canvas, cfg, colors, accent):
    cw, ch = canvas.size
    box = (MARGIN, int(ch * 0.40), cw - MARGIN, int(ch * 0.82))
    rc = colors_for_region(canvas, box)

    y = box[1]
    title_font, title_lines = fit_text(draw, cfg["title"], "bold", FONT_SIZES["title_medium"], CONTENT_WIDTH, 2)
    y += draw_text_block(draw, (MARGIN, y), title_lines, title_font, rc["text_color"], rc["stroke_color"], stroke_width=3)
    y += 20

    bullet_font = get_font("medium", FONT_SIZES["bullet"])
    draw_bullets(
        draw, cfg.get("items", []), (MARGIN, y), bullet_font, rc["text_color"], accent, CONTENT_WIDTH, rc["stroke_color"]
    )

    if cfg.get("cta"):
        draw_cta_button(draw, canvas.size, cfg["cta"], get_font("semibold", FONT_SIZES["subtitle"]), accent, y_ratio=0.90)


def _layout_extra(draw, canvas, cfg, colors, accent):
    # Слайды 6+: как "benefits", если есть items, иначе как "use_case"
    if cfg.get("items"):
        _layout_benefits(draw, canvas, cfg, colors, accent)
    else:
        _layout_use_case(draw, canvas, cfg, colors, accent)


SLIDE_LAYOUTS = {
    "hero": _layout_hero,
    "specs": _layout_specs,
    "benefits": _layout_benefits,
    "use_case": _layout_use_case,
    "trust": _layout_trust,
    "extra": _layout_extra,
}


def apply_text_overlay(canvas: Image.Image, slide_config: dict, color_scheme: str = "") -> Image.Image:
    """
    Наносит текстовую инфографику на уже скомпонованный слайд (товар на фоне).
    slide_config - структура, собранная services/slide_builder.py.
    """
    canvas = canvas.convert("RGB")
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    accent = parse_accent_color(color_scheme)
    layout_fn = SLIDE_LAYOUTS.get(slide_config.get("slide_type", "extra"), _layout_extra)
    layout_fn(draw, canvas, slide_config, {}, accent)

    result = Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")
    return result


def save_as_jpeg(image: Image.Image, output_path: str) -> None:
    directory = os.path.dirname(output_path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    image.convert("RGB").save(output_path, format="JPEG", quality=config.JPEG_QUALITY)
