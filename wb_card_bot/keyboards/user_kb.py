"""Inline-клавиатуры для пользовательского сценария."""
from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from services.font_catalog import FONT_CATALOG
from utils.helpers import marketplace_label


def start_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="🎁 Бесплатная генерация", callback_data="start_generation")
    b.button(text="💰 Тарифы", callback_data="show_tariffs")
    b.button(text="👥 Привести друга", callback_data="show_referral")
    b.button(text="📊 Моя статистика", callback_data="show_my_stats")
    b.adjust(1)
    return b.as_markup()


def marketplace_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="🟣 Wildberries", callback_data="mp:wb")
    b.button(text="🔵 Ozon", callback_data="mp:ozon")
    b.button(text="🟣🔵 Обе сразу", callback_data="mp:both")
    b.adjust(1)
    return b.as_markup()


def marketplace_keep_or_change_kb(current: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text=f"✅ Оставить {marketplace_label(current)}", callback_data=f"mp_keep:{current}")
    b.button(text="🔄 Изменить", callback_data="mp_change")
    b.adjust(1)
    return b.as_markup()


def slide_count_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="3 слайда", callback_data="slides:3")
    b.button(text="5 слайдов", callback_data="slides:5")
    b.button(text="7 слайдов", callback_data="slides:7")
    b.button(text="Своё число", callback_data="slides:custom")
    b.adjust(3, 1)
    return b.as_markup()


def tariffs_kb(price_10: str, price_50: str, price_unlimited: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text=f"🔹 10 генераций — {price_10}₽", callback_data="buy:10")
    b.button(text=f"🔹 50 генераций — {price_50}₽", callback_data="buy:50")
    b.button(text=f"🔹 Безлимит 30 дней — {price_unlimited}₽", callback_data="buy:unlimited")
    b.adjust(1)
    return b.as_markup()


def referral_kb(link: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="📤 Поделиться", url=f"https://t.me/share/url?url={link}")
    b.adjust(1)
    return b.as_markup()


def result_actions_kb(generation_id: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="💰 Пополнить", callback_data="show_tariffs")
    b.button(text="👥 Привести друга", callback_data="show_referral")
    b.button(text="📊 Статистика", callback_data="show_my_stats")
    b.button(text="🔄 Перегенерировать фон", callback_data=f"regen:{generation_id}")
    b.button(text="✏️ Изменить описание", callback_data=f"editdesc:{generation_id}")
    b.button(text="📋 Скопировать SEO", callback_data=f"copyseo:{generation_id}")
    b.button(text="🎨 Изменить текст на слайдах", callback_data=f"edittext:{generation_id}")
    b.button(text="🔁 Перегенерировать текст", callback_data=f"regentext:{generation_id}")
    b.button(text="🔤 Изменить шрифт", callback_data=f"changefont:{generation_id}")
    b.button(text="🎨 Изменить цвет", callback_data=f"changecolor:{generation_id}")
    b.button(text="💾 Сохранить как шаблон", callback_data=f"savetemplate:{generation_id}")
    b.adjust(1)
    return b.as_markup()


def template_choice_kb(templates: list[dict]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for t in templates:
        b.button(text=f"📐 {t['name']}", callback_data=f"usetemplate:{t['id']}")
    b.button(text="🚫 Без шаблона (автоподбор)", callback_data="usetemplate:none")
    b.button(text="❌ Отмена", callback_data="cancel_action")
    b.adjust(1)
    return b.as_markup()


# Действия, для которых в slide_choice_kb добавляется кнопка "Все слайды"
# (в отличие от, например, "editslide", где правка всегда применяется к одному слайду)
_SCOPE_ACTIONS_WITH_ALL = {"regen_slide", "font_scope", "color_scope", "regentext_slide"}


def slide_choice_kb(generation_id: int, slide_count: int, action: str) -> InlineKeyboardMarkup:
    """action: 'regen_slide' | 'editslide' | 'font_scope' | 'color_scope' | 'regentext_slide'"""
    b = InlineKeyboardBuilder()
    for i in range(1, slide_count + 1):
        b.button(text=str(i), callback_data=f"{action}:{generation_id}:{i}")
    if action in _SCOPE_ACTIONS_WITH_ALL:
        b.button(text="Все слайды", callback_data=f"{action}:{generation_id}:all")
    b.adjust(5)
    return b.as_markup()


def font_list_kb(generation_id: int, target: str) -> InlineKeyboardMarkup:
    """target - номер слайда или 'all'."""
    b = InlineKeyboardBuilder()
    for font_key, entry in FONT_CATALOG.items():
        b.button(text=f"{entry['swatch']} {entry['label']}", callback_data=f"setfont:{generation_id}:{target}:{font_key}")
    b.button(text="❌ Отмена", callback_data="cancel_action")
    b.adjust(1)
    return b.as_markup()


def color_list_kb(generation_id: int, target: str) -> InlineKeyboardMarkup:
    """target - номер слайда или 'all'."""
    b = InlineKeyboardBuilder()
    for font_key, entry in FONT_CATALOG.items():
        b.button(
            text=f"{entry['swatch']} {entry['label']} ({entry['accent']})",
            callback_data=f"setcolor:{generation_id}:{target}:{font_key}",
        )
    b.button(text="🖌 Свой цвет (HEX)", callback_data=f"setcolor_custom:{generation_id}:{target}")
    b.button(text="❌ Отмена", callback_data="cancel_action")
    b.adjust(1)
    return b.as_markup()


def copy_seo_marketplace_kb(generation_id: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="🟣 WB", callback_data=f"copyseo_mp:{generation_id}:wb")
    b.button(text="🔵 Ozon", callback_data=f"copyseo_mp:{generation_id}:ozon")
    b.adjust(2)
    return b.as_markup()


def edit_marketplace_kb(generation_id: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="🟣 WB", callback_data=f"editdesc_mp:{generation_id}:wb")
    b.button(text="🔵 Ozon", callback_data=f"editdesc_mp:{generation_id}:ozon")
    b.adjust(2)
    return b.as_markup()


def slide_field_kb(generation_id: int, slide_number: int, fields: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    """fields: список (field_key, label), напр. [("title", "Заголовок"), ("items", "Пункты/буллиты")]."""
    b = InlineKeyboardBuilder()
    for field_key, label in fields:
        b.button(text=label, callback_data=f"editfield:{generation_id}:{slide_number}:{field_key}")
    b.button(text="❌ Отмена", callback_data="cancel_action")
    b.adjust(1)
    return b.as_markup()


def photos_done_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="✅ Готово", callback_data="photos_done")
    b.button(text="❌ Отмена", callback_data="cancel_action")
    b.adjust(1)
    return b.as_markup()


def skip_hint_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="⏭ Пропустить", callback_data="skip_product_hint")
    b.button(text="❌ Отмена", callback_data="cancel_action")
    b.adjust(1)
    return b.as_markup()


def logo_choice_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="✅ Да, добавить логотип", callback_data="logo_yes")
    b.button(text="🚫 Без логотипа", callback_data="logo_no")
    b.adjust(1)
    return b.as_markup()


def cancel_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="❌ Отмена", callback_data="cancel_action")
    b.adjust(1)
    return b.as_markup()
