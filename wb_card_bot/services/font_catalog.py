"""
Каталог шрифтов и акцентных цветов для инфографики на карточках.

Данные (шрифт -> лучшая категория -> сочетание цветов) взяты из ручного подбора
пользователя (таблица из 13 шрифтов Google Fonts с рейтингом читаемости/уместности
под WB/Ozon). Каждому шрифту сопоставлен один акцентный HEX-цвет (для бейджей,
CTA-кнопки, маркеров буллитов) - используется как первый явно заданный цвет,
если он был доминирующим/самым насыщенным в исходной паре/тройке цветов.

Реальные файлы шрифтов лежат в FONTS_PATH в подпапках с именем семейства
(так, как они распаковываются из zip с Google Fonts), например:
    fonts/Montserrat/static/Montserrat-Bold.ttf
    fonts/Golos_Text/static/GolosText-SemiBold.ttf
    fonts/Nunito_Sans/NunitoSans-VariableFont_YTLC,opsz,wdth,wght.ttf
Поиск и подбор конкретного файла происходит в services/text_overlay.py
(там же обработка variable-font шрифтов, у которых нет отдельных статичных
файлов на каждое начертание - например Nunito Sans).
"""
from __future__ import annotations

FONT_CATALOG: dict[str, dict[str, str]] = {
    "montserrat": {
        "label": "Montserrat",
        "folder_key": "montserrat",
        "accent": "#2F6FED",
        "swatch": "🔵",
    },
    "golos_text": {
        "label": "Golos Text",
        "folder_key": "golostext",
        "accent": "#3E8EF7",
        "swatch": "🟦",
    },
    "inter": {
        "label": "Inter",
        "folder_key": "inter",
        "accent": "#00C2FF",
        "swatch": "🔷",
    },
    "manrope": {
        "label": "Manrope",
        "folder_key": "manrope",
        "accent": "#4FD1C5",
        "swatch": "🟢",
    },
    "pt_sans": {
        "label": "PT Sans",
        "folder_key": "ptsans",
        "accent": "#6B7C4E",
        "swatch": "🟫",
    },
    "rubik": {
        "label": "Rubik",
        "folder_key": "rubik",
        "accent": "#C97B5D",
        "swatch": "🟠",
    },
    "nunito_sans": {
        "label": "Nunito Sans",
        "folder_key": "nunitosans",
        "accent": "#06D6A0",
        "swatch": "🟩",
    },
    "oswald": {
        "label": "Oswald",
        "folder_key": "oswald",
        "accent": "#E63946",
        "swatch": "🔴",
    },
    # ВАЖНО: Bebas Neue исключён из каталога - проверено через fontTools, что
    # скачанный с Google Fonts файл BebasNeue-Regular.ttf НЕ содержит кириллических
    # глифов вообще (в cmap отсутствуют все буквы А-Я). С этим шрифтом весь русский
    # текст на карточке отображался бы квадратиками. Если нужен именно этот шрифт -
    # придётся найти его кириллизованную версию отдельно и добавить в каталог вручную.
    "unbounded": {
        "label": "Unbounded",
        "folder_key": "unbounded",
        "accent": "#A855F7",
        "swatch": "🟣",
    },
    "playfair_display": {
        "label": "Playfair Display",
        "folder_key": "playfairdisplay",
        "accent": "#C9A227",
        "swatch": "🟡",
    },
    "cormorant_garamond": {
        "label": "Cormorant Garamond",
        "folder_key": "cormorantgaramond",
        "accent": "#6E1E2C",
        "swatch": "🟥",
    },
    "comfortaa": {
        "label": "Comfortaa",
        "folder_key": "comfortaa",
        "accent": "#E9D8FD",
        "swatch": "🟪",
    },
}

DEFAULT_FONT_KEY = "montserrat"

# Автовыбор шрифта по категории товара (см. product_detect.ANALYSIS_PROMPT_TEMPLATE
# для списка категорий). Пользователь может переопределить вручную кнопкой
# "Изменить шрифт" после генерации карточки - см. handlers/user.py.
CATEGORY_FONT_MAP: dict[str, str] = {
    "косметика": "playfair_display",
    "электроника": "montserrat",
    "одежда": "rubik",
    "обувь": "rubik",
    "аксессуары": "montserrat",
    "дом_и_сад": "pt_sans",
    "детские_товары": "nunito_sans",
    "спорт": "oswald",
    "продукты": "pt_sans",
    "автотовары": "oswald",
    "зоотовары": "nunito_sans",
    "другое": DEFAULT_FONT_KEY,
}


def font_for_category(category: str) -> str:
    return CATEGORY_FONT_MAP.get((category or "").strip(), DEFAULT_FONT_KEY)


def accent_for_font(font_key: str) -> str:
    entry = FONT_CATALOG.get(font_key) or FONT_CATALOG[DEFAULT_FONT_KEY]
    return entry["accent"]


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """'#2F6FED' / '2F6FED' / '#2fe' -> (r, g, b). Бросает ValueError на некорректный HEX."""
    value = hex_color.strip().lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    if len(value) != 6:
        raise ValueError(f"Некорректный HEX-цвет: {hex_color!r}")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def is_valid_hex_color(value: str) -> bool:
    try:
        hex_to_rgb(value)
        return True
    except ValueError:
        return False
