"""Нанесение текстовой инфографики на готовый слайд (заголовки, буллиты, бейджи, CTA)."""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import config
from services import font_catalog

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

# ==================== Поиск файлов шрифтов ====================
#
# Шрифты кладутся в FONTS_PATH (или ./fonts) в подпапках по имени семейства -
# именно так распаковывается zip-архив с Google Fonts, например:
#   fonts/Montserrat/static/Montserrat-Bold.ttf
#   fonts/Golos_Text/static/GolosText-SemiBold.ttf
# Если у семейства нет отдельных статичных файлов на каждое начертание (как у
# Nunito Sans - только variable-font), используется variable-font файл с выбором
# начертания через named instance (Pillow: set_variation_by_name).
# Список семейств и их соответствие категориям товара - см. services/font_catalog.py.

WEIGHT_FALLBACK_ORDER = {
    "bold": ["bold", "semibold", "medium", "regular"],
    "semibold": ["semibold", "medium", "bold", "regular"],
    "medium": ["medium", "regular", "semibold", "bold"],
    "regular": ["regular", "medium", "semibold", "bold"],
}
WEIGHT_TO_INSTANCE_NAME = {"bold": "Bold", "semibold": "SemiBold", "medium": "Medium", "regular": "Regular"}

# Fallback, если запрошенное семейство не нашлось на диске вообще.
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

_font_cache: dict[tuple[str, str, int], ImageFont.ImageFont] = {}
_family_dirs_cache: dict[str, Path] | None = None
_warned_families: set[str] = set()
_warned_no_font = False


def _normalize(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _weight_token(stem: str) -> str:
    """'Montserrat-SemiBold' -> 'semibold'; 'Inter_18pt-Bold' -> 'bold'."""
    return stem.rsplit("-", 1)[-1].lower()


def _font_search_roots() -> list[str]:
    return [config.FONTS_PATH, str(Path(__file__).resolve().parent.parent / "fonts")]


def _list_family_dirs() -> dict[str, Path]:
    """{нормализованное_имя_папки: путь} для всех подпапок в FONTS_PATH (кэшируется)."""
    global _family_dirs_cache
    if _family_dirs_cache is not None:
        return _family_dirs_cache

    result: dict[str, Path] = {}
    for root in _font_search_roots():
        p = Path(root)
        if not p.is_dir():
            continue
        for child in p.iterdir():
            if child.is_dir():
                result.setdefault(_normalize(child.name), child)
    _family_dirs_cache = result
    return result


def _resolve_family_font(folder_key: str, weight: str) -> tuple[str, str | None] | None:
    """
    Ищет файл шрифта для семейства/начертания.
    Возвращает (путь, instance_name) - instance_name задан только для variable-font
    файлов (нужно вызвать font.set_variation_by_name(instance_name)).
    None - семейство не найдено на диске вообще.
    """
    family_dir = _list_family_dirs().get(folder_key)

    if family_dir is not None:
        ttfs = list(family_dir.rglob("*.ttf")) + list(family_dir.rglob("*.otf"))
    else:
        # Плоская раскладка (файлы лежат прямо в fonts/, без подпапок) - ищем по префиксу имени
        ttfs = []
        for root in _font_search_roots():
            p = Path(root)
            if p.is_dir():
                ttfs.extend(
                    f for f in p.iterdir()
                    if f.is_file() and f.suffix.lower() in (".ttf", ".otf") and _normalize(f.stem).startswith(folder_key)
                )

    if not ttfs:
        return None

    non_italic = [f for f in ttfs if "italic" not in _normalize(f.stem)]
    if not non_italic:
        non_italic = ttfs  # курсив лучше, чем совсем ничего

    variable = [f for f in non_italic if "variablefont" in _normalize(f.stem)]
    static = [f for f in non_italic if f not in variable]

    for weight_kw in WEIGHT_FALLBACK_ORDER.get(weight, [weight]):
        for f in static:
            if _weight_token(f.stem) == weight_kw:
                return str(f), None

    if variable:
        return str(variable[0]), WEIGHT_TO_INSTANCE_NAME.get(weight, "Regular")

    if static:
        return str(static[0]), None

    return None


def _find_dejavu(weight: str) -> str | None:
    for directory in DEJAVU_SEARCH_DIRS:
        candidate = Path(directory) / DEJAVU_FILES[weight]
        if candidate.is_file():
            return str(candidate)
    return None


def get_font(family_key: str, weight: str, size: int) -> ImageFont.ImageFont:
    cache_key = (family_key, weight, size)
    if cache_key in _font_cache:
        return _font_cache[cache_key]

    entry = font_catalog.FONT_CATALOG.get(family_key) or font_catalog.FONT_CATALOG[font_catalog.DEFAULT_FONT_KEY]
    font = None

    resolved = _resolve_family_font(entry["folder_key"], weight)
    if resolved:
        path, instance_name = resolved
        try:
            font = ImageFont.truetype(path, size)
            if instance_name:
                try:
                    font.set_variation_by_name(instance_name)
                except Exception:
                    pass  # используем начертание по умолчанию для этого variable-font
        except Exception as e:
            logger.warning("Не удалось загрузить файл шрифта %s: %s", path, e)
            font = None

    if font is None:
        if family_key not in _warned_families:
            logger.warning(
                "Шрифт «%s» не найден в FONTS_PATH (%s) - использую DejaVu Sans как fallback.",
                entry["label"], _font_search_roots(),
            )
            _warned_families.add(family_key)

        dejavu_path = _find_dejavu(weight)
        if dejavu_path:
            font = ImageFont.truetype(dejavu_path, size)
        else:
            global _warned_no_font
            if not _warned_no_font:
                logger.warning(
                    "Ни один шрифт, ни DejaVu Sans не найдены - использую стандартный шрифт Pillow "
                    "(кириллица может отображаться некорректно)."
                )
                _warned_no_font = True
            try:
                font = ImageFont.load_default(size=size)
            except TypeError:
                font = ImageFont.load_default()

    _font_cache[cache_key] = font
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
    """Фоллбэк на случай, если у слайда не задан accent_color_hex: вытаскиваем цвет из текста color_scheme."""
    text = (color_scheme or "").lower()
    for key, rgb in RU_COLOR_MAP.items():
        if key in text:
            return rgb
    return DEFAULT_ACCENT


def _luminance(rgb: tuple[int, int, int]) -> float:
    r, g, b = rgb
    return 0.299 * r + 0.587 * g + 0.114 * b


def _readable_text_color(bg_rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    """Белый или тёмный текст поверх заливки bg_rgb - в зависимости от её яркости."""
    return (255, 255, 255) if _luminance(bg_rgb) < 150 else (20, 20, 20)


def _title_fill_color(accent: tuple[int, int, int], theme_text_color: tuple[int, int, int]) -> tuple[int, int, int]:
    """
    Заголовок красится в акцентный цвет карточки - это то, что реально видно при
    смене цвета кнопкой "Изменить цвет" (не только маркеры буллитов). НО: если
    акцент недостаточно контрастен относительно темы карточки (например, тёмный
    бордовый акцент на теме с белым текстом на тёмном фоне - тогда заголовок
    получился бы тёмным по тёмному и стал бы нечитаем), откатываемся на нейтральный
    цвет темы вместо акцента.
    """
    accent_l = _luminance(accent)
    theme_l = _luminance(theme_text_color)
    if theme_l > 128:  # тема ожидает светлый текст (фон тёмный) - акцент не должен быть слишком тёмным
        return accent if accent_l > 90 else theme_text_color
    return accent if accent_l < 180 else theme_text_color  # тема ожидает тёмный текст (фон светлый)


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
    Фоллбэк для старых слайдов (созданных до появления единой темы карточки, см.
    decide_card_theme): цвет текста и обводки подбираются под яркость фона именно
    в этой зоне. Раньше это вызывалось для КАЖДОГО слайда отдельно, из-за чего
    один слайд получал белый текст, другой - чёрный, и карточка выглядела
    несогласованно. Теперь тема решается один раз на всю карточку.
    """
    brightness = sample_brightness(image, box)
    if brightness < 140:
        return {"text_color": (255, 255, 255), "stroke_color": (25, 25, 25)}
    return {"text_color": (20, 20, 20), "stroke_color": (255, 255, 255)}


def decide_card_theme(backgrounds: list[Image.Image]) -> dict:
    """
    Определяет ЕДИНУЮ на всю карточку тему текста (light/dark) по средней яркости
    всех сгенерированных фонов/сцен - чтобы все слайды карточки выглядели как один
    согласованный дизайн, а не менялись местами белый/чёрный текст от слайда к слайду.
    """
    total = 0.0
    count = 0
    for img in backgrounds:
        gray = img.convert("L")
        pixels = list(gray.getdata())
        total += sum(pixels)
        count += len(pixels)

    brightness = total / count if count else 128.0
    if brightness < 140:
        return {"text_color": (255, 255, 255), "stroke_color": (25, 25, 25)}
    return {"text_color": (20, 20, 20), "stroke_color": (255, 255, 255)}


def _theme_colors(cfg: dict, canvas: Image.Image, box: tuple[int, int, int, int]) -> dict:
    """Единая тема карточки (cfg["text_color"]/["stroke_color"]), либо фоллбэк на сэмплинг по месту."""
    if cfg.get("text_color") and cfg.get("stroke_color"):
        return {"text_color": tuple(cfg["text_color"]), "stroke_color": tuple(cfg["stroke_color"])}
    return colors_for_region(canvas, box)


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
    family_key: str,
    weight: str,
    start_size: int,
    max_width: int,
    max_lines: int,
    min_size: int = MIN_FONT_SIZE,
) -> tuple[ImageFont.ImageFont, list[str]]:
    """Подбирает размер шрифта и переносит текст, пока не влезет в max_lines строк."""
    size = start_size
    while size >= min_size:
        font = get_font(family_key, weight, size)
        lines = _wrap_greedy(draw, text, font, max_width)
        if len(lines) <= max_lines:
            return font, lines
        size -= 2

    font = get_font(family_key, weight, min_size)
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
    text_color: tuple | None = None,
    corner: str = "top_right",
) -> None:
    text_color = text_color or _readable_text_color(bg_color)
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
    text_color: tuple | None = None,
    y_ratio: float = 0.90,
) -> None:
    text_color = text_color or _readable_text_color(bg_color)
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


def draw_pill(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.ImageFont,
    bg_color: tuple,
    text_color: tuple | None = None,
) -> tuple[int, int]:
    """Рисует одну пилюлю (stadium-бейдж) в точке xy (левый верхний угол).
    Возвращает (width, height) занятого места - для раскладки потоком, см. draw_pill_flow."""
    text_color = text_color or _readable_text_color(bg_color)
    pad_x, pad_y = 22, 14
    x, y = xy
    w, h = _measure(draw, text, font)
    box = (x, y, x + w + pad_x * 2, y + h + pad_y * 2)
    radius = (box[3] - box[1]) // 2
    draw.rounded_rectangle(box, radius=radius, fill=bg_color)
    draw.text((x + pad_x, y + pad_y), text, font=font, fill=text_color)
    return box[2] - box[0], box[3] - box[1]


def draw_pill_flow(
    draw: ImageDraw.ImageDraw,
    items: list[str],
    start_xy: tuple[int, int],
    family_key: str,
    weight: str,
    size: int,
    max_width: int,
    bg_color: tuple,
    text_color: tuple | None = None,
    gap_x: int = 16,
    gap_y: int = 16,
) -> int:
    """
    Раскладывает бейджи-пилюли "облаком тегов" (поток слева направо, перенос на новую
    строку при нехватке места) - именно так на реальных карточках WB показывают
    характеристики товара (см. category_presets.py), вместо колонки обычного текста
    рядом с товаром.

    Принимает family_key/weight/size, а не готовый font (в отличие от draw_bullets и
    похожих функций) - шрифт нужно уметь уменьшать индивидуально для одной пилюли,
    если её текст не помещается по ширине даже на отдельной строке.
    """
    pad_x = 22
    x0, y0 = start_xy
    x, y = x0, y0
    row_h = 0

    for item in items:
        cur_size = size
        font = get_font(family_key, weight, cur_size)
        w, _ = _measure(draw, item, font)
        while w + pad_x * 2 > max_width and cur_size > MIN_FONT_SIZE:
            cur_size -= 2
            font = get_font(family_key, weight, cur_size)
            w, _ = _measure(draw, item, font)

        pill_w = w + pad_x * 2
        if x != x0 and x + pill_w > x0 + max_width:
            x = x0
            y += row_h + gap_y
            row_h = 0

        actual_w, actual_h = draw_pill(draw, (x, y), item, font, bg_color, text_color)
        x += actual_w + gap_x
        row_h = max(row_h, actual_h)

    return (y + row_h) - y0


# ==================== Макеты по типам слайдов ====================

MARGIN = 45
CONTENT_WIDTH = config.CANVAS_WIDTH - 2 * MARGIN


def _has_product(cfg: dict) -> bool:
    """cfg["has_product"] отсутствует у слайдов, сохранённых до этой фичи - тогда
    считаем True (старое поведение: настоящий товар был на любом non-hero слайде)."""
    return cfg.get("has_product", True)


# Логотип (см. _paste_logo ниже) накладывается поверх ВСЕГО в самом конце рендера,
# по центру сверху - но макеты рисуют свой текст независимо от этого и по умолчанию
# начинают контент близко к верху холста (особенно hero/benefits/full-width-варианты
# без товара), из-за чего заголовок оказывался нарисован ПОД логотипом. _top_offset
# резервирует то же место сверху, что займёт логотип, если он вообще задан на карточке.
LOGO_MAX_HEIGHT_RATIO = 0.08
LOGO_MARGIN_TOP = 30
LOGO_RESERVED_TOP = LOGO_MARGIN_TOP + int(config.CANVAS_HEIGHT * LOGO_MAX_HEIGHT_RATIO) + 24


def _top_offset(cfg: dict) -> int:
    return LOGO_RESERVED_TOP if cfg.get("logo_path") else 0


def _layout_hero(draw, canvas, cfg, colors, accent, family_key):
    cw, ch = canvas.size
    top_box = (0, 0, cw, int(ch * 0.36))
    rc = _theme_colors(cfg, canvas, top_box)
    title_fill = _title_fill_color(accent, rc["text_color"])

    if cfg.get("badge"):
        draw_badge(draw, canvas.size, cfg["badge"], get_font(family_key, "bold", FONT_SIZES["badge"]), accent)

    title_font, title_lines = fit_text(
        draw, cfg["title"], family_key, "bold", FONT_SIZES["title_large"], CONTENT_WIDTH, max_lines=2
    )

    y = int(ch * 0.07) + _top_offset(cfg)
    y += draw_text_block(draw, (MARGIN, y), title_lines, title_font, title_fill, rc["stroke_color"], stroke_width=4)

    if cfg.get("subtitle"):
        y += 14
        subtitle_font, subtitle_lines = fit_text(
            draw, cfg["subtitle"], family_key, "semibold", FONT_SIZES["subtitle"], CONTENT_WIDTH, max_lines=3
        )
        draw_text_block(draw, (MARGIN, y), subtitle_lines, subtitle_font, rc["text_color"], rc["stroke_color"])


def _layout_specs(draw, canvas, cfg, colors, accent, family_key):
    cw, ch = canvas.size

    if not _has_product(cfg):
        # Слайд-характеристики без товара (has_product=False, см. category_presets.py) -
        # как на реальных карточках WB: крупный заголовок + "облако" пилюль-бейджей на
        # всю ширину холста, вместо узкой колонки текста рядом с товаром.
        box = (MARGIN, int(ch * 0.08) + _top_offset(cfg), cw - MARGIN, ch - MARGIN)
        rc = _theme_colors(cfg, canvas, box)
        title_fill = _title_fill_color(accent, rc["text_color"])

        y = box[1]
        title_font, title_lines = fit_text(
            draw, cfg["title"], family_key, "bold", FONT_SIZES["title_large"], CONTENT_WIDTH, 2
        )
        y += draw_text_block(draw, (MARGIN, y), title_lines, title_font, title_fill, rc["stroke_color"], stroke_width=4)
        y += 36

        draw_pill_flow(
            draw, cfg.get("items", []) or [], (MARGIN, y), family_key, "semibold", FONT_SIZES["bullet"],
            CONTENT_WIDTH, accent,
        )
        return

    # Товар размещён слева (см. product_placement="left" в slide_builder) - текст в правой колонке
    col_x = int(cw * 0.44)
    col_width = cw - col_x - MARGIN
    box = (col_x, int(ch * 0.30) + _top_offset(cfg), cw - MARGIN, int(ch * 0.85))
    rc = _theme_colors(cfg, canvas, box)
    title_fill = _title_fill_color(accent, rc["text_color"])

    y = box[1]
    title_font, title_lines = fit_text(draw, cfg["title"], family_key, "bold", FONT_SIZES["title_medium"], col_width, 2)
    y += draw_text_block(draw, (col_x, y), title_lines, title_font, title_fill, rc["stroke_color"], stroke_width=3)
    y += 20

    body_font = get_font(family_key, "medium", FONT_SIZES["bullet"])
    for item in cfg.get("items", []):
        lines = _wrap_greedy(draw, item, body_font, col_width)[:2]
        y += draw_text_block(draw, (col_x, y), lines, body_font, rc["text_color"], rc["stroke_color"], stroke_width=2)
        y += 10


def _layout_benefits(draw, canvas, cfg, colors, accent, family_key):
    cw, ch = canvas.size
    box = (MARGIN, int(ch * 0.05) + _top_offset(cfg), cw - MARGIN, int(ch * 0.62))
    rc = _theme_colors(cfg, canvas, box)
    title_fill = _title_fill_color(accent, rc["text_color"])

    y = box[1]
    title_font, title_lines = fit_text(draw, cfg["title"], family_key, "bold", FONT_SIZES["title_medium"], CONTENT_WIDTH, 2)
    y += draw_text_block(draw, (MARGIN, y), title_lines, title_font, title_fill, rc["stroke_color"], stroke_width=3)
    y += 22

    bullet_font = get_font(family_key, "medium", FONT_SIZES["bullet"])
    draw_bullets(
        draw, cfg.get("items", []), (MARGIN, y), bullet_font, rc["text_color"], accent, CONTENT_WIDTH, rc["stroke_color"]
    )


def _layout_use_case(draw, canvas, cfg, colors, accent, family_key):
    cw, ch = canvas.size
    has_product = _has_product(cfg)
    # Без товара сверху не нужно резервировать место под него (см. LAYOUT_DEFAULTS -
    # у use_case товар обычно вверху, vertical_bias=0.30) - текст занимает весь холст.
    top_ratio = 0.58 if has_product else 0.10
    max_body_lines = 4 if has_product else 8
    box = (MARGIN, int(ch * top_ratio) + _top_offset(cfg), cw - MARGIN, ch - 30)
    rc = _theme_colors(cfg, canvas, box)
    title_fill = _title_fill_color(accent, rc["text_color"])

    y = box[1]
    title_font, title_lines = fit_text(draw, cfg["title"], family_key, "bold", FONT_SIZES["title_medium"], CONTENT_WIDTH, 2)
    y += draw_text_block(draw, (MARGIN, y), title_lines, title_font, title_fill, rc["stroke_color"], stroke_width=3)
    y += 16

    body_font = get_font(family_key, "regular", FONT_SIZES["body"])
    _, body_lines = fit_text(draw, cfg.get("text", ""), family_key, "regular", FONT_SIZES["body"], CONTENT_WIDTH, max_body_lines)
    draw_text_block(draw, (MARGIN, y), body_lines, body_font, rc["text_color"], rc["stroke_color"], stroke_width=2)


def _layout_trust(draw, canvas, cfg, colors, accent, family_key):
    cw, ch = canvas.size
    # Без товара сверху не нужно резервировать место под него (см. LAYOUT_DEFAULTS -
    # у trust товар обычно маленький вверху, vertical_bias=0.20) - текст выше и просторнее.
    top_ratio = 0.40 if _has_product(cfg) else 0.12
    box = (MARGIN, int(ch * top_ratio) + _top_offset(cfg), cw - MARGIN, int(ch * 0.82))
    rc = _theme_colors(cfg, canvas, box)
    title_fill = _title_fill_color(accent, rc["text_color"])

    y = box[1]
    title_font, title_lines = fit_text(draw, cfg["title"], family_key, "bold", FONT_SIZES["title_medium"], CONTENT_WIDTH, 2)
    y += draw_text_block(draw, (MARGIN, y), title_lines, title_font, title_fill, rc["stroke_color"], stroke_width=3)
    y += 20

    bullet_font = get_font(family_key, "medium", FONT_SIZES["bullet"])
    draw_bullets(
        draw, cfg.get("items", []), (MARGIN, y), bullet_font, rc["text_color"], accent, CONTENT_WIDTH, rc["stroke_color"]
    )

    if cfg.get("cta"):
        draw_cta_button(
            draw, canvas.size, cfg["cta"], get_font(family_key, "semibold", FONT_SIZES["subtitle"]), accent, y_ratio=0.90
        )


def _layout_extra(draw, canvas, cfg, colors, accent, family_key):
    # Слайды 6+: как "benefits", если есть items, иначе как "use_case"
    if cfg.get("items"):
        _layout_benefits(draw, canvas, cfg, colors, accent, family_key)
    else:
        _layout_use_case(draw, canvas, cfg, colors, accent, family_key)


SLIDE_LAYOUTS = {
    "hero": _layout_hero,
    "specs": _layout_specs,
    "benefits": _layout_benefits,
    "use_case": _layout_use_case,
    "trust": _layout_trust,
    "extra": _layout_extra,
}

# Логотип не должен доминировать в кадре: ограничиваем и по высоте (LOGO_MAX_HEIGHT_RATIO,
# см. выше - используется и макетами для _top_offset), и по ширине (берётся более строгое
# ограничение) - широкий логотип-вордмарк не должен растягиваться на всю ширину холста
# (см. аналогичный фикс _scale_product в services/compositing.py). min(..., 1.0) -
# маленький логотип не увеличиваем.
LOGO_MAX_WIDTH_RATIO = 0.45


def _paste_logo(canvas: Image.Image, logo_path: str) -> None:
    """
    Накладывает логотип бренда (PNG без фона - пользователь загружает его отдельно,
    см. handlers/user.py) поверх готового слайда, сверху по центру. Вызывается
    последним, после всего текста - логотип должен быть самым верхним слоем и не
    может оказаться перекрыт текстовым блоком.
    """
    try:
        logo = Image.open(logo_path).convert("RGBA")
    except Exception as e:
        logger.warning("Не удалось открыть логотип %s: %s", logo_path, e)
        return

    cw, ch = canvas.size
    max_h = int(ch * LOGO_MAX_HEIGHT_RATIO)
    max_w = int(cw * LOGO_MAX_WIDTH_RATIO)
    scale = min(max_h / logo.height, max_w / logo.width, 1.0)
    if scale < 1.0:
        logo = logo.resize((max(1, int(logo.width * scale)), max(1, int(logo.height * scale))), Image.LANCZOS)

    x = (cw - logo.width) // 2
    canvas.paste(logo, (x, LOGO_MARGIN_TOP), logo)


def apply_text_overlay(canvas: Image.Image, slide_config: dict, color_scheme: str = "") -> Image.Image:
    """
    Наносит текстовую инфографику на уже скомпонованный слайд (товар на фоне).
    slide_config - структура, собранная services/slide_builder.py. Шрифт и акцентный
    цвет берутся из slide_config["font_family_key"] / ["accent_color_hex"], если
    заданы (автоподбор по категории или ручная правка пользователем - см.
    handlers/user.py), иначе используются шрифт по умолчанию и старый эвристический
    подбор цвета по описанию color_scheme.
    """
    canvas = canvas.convert("RGB")
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    family_key = slide_config.get("font_family_key") or font_catalog.DEFAULT_FONT_KEY
    if family_key not in font_catalog.FONT_CATALOG:
        family_key = font_catalog.DEFAULT_FONT_KEY

    accent_hex = slide_config.get("accent_color_hex")
    if accent_hex and font_catalog.is_valid_hex_color(accent_hex):
        accent = font_catalog.hex_to_rgb(accent_hex)
    else:
        accent = parse_accent_color(color_scheme)

    layout_fn = SLIDE_LAYOUTS.get(slide_config.get("slide_type", "extra"), _layout_extra)
    layout_fn(draw, canvas, slide_config, {}, accent, family_key)

    result = Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")

    logo_path = slide_config.get("logo_path")
    if logo_path:
        _paste_logo(result, logo_path)

    return result


def save_as_jpeg(image: Image.Image, output_path: str) -> None:
    directory = os.path.dirname(output_path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    image.convert("RGB").save(output_path, format="JPEG", quality=config.JPEG_QUALITY)
