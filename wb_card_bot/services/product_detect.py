"""Анализ товара по фото + генерация SEO-текстов через OpenRouter (vision LLM)."""
from __future__ import annotations

import json
import logging
from typing import Any

import httpx

import config
from utils.helpers import extract_json_from_text, image_to_base64, truncate_by_word
from utils.http_client import new_client

logger = logging.getLogger(__name__)


class ProductDetectError(Exception):
    """Все модели в fallback-цепочке не смогли проанализировать товар."""


ANALYSIS_PROMPT_TEMPLATE = """Ты — эксперт по маркетплейсам Wildberries и Ozon, SEO-специалист
и арт-директор продуктовой съёмки.
{user_hint_block}

Проанализируй изображение товара и верни СТРОГО JSON
без markdown-обёртки, без пояснений, без текста до и после JSON:

{{
  "product_analysis": {{
    "product_name": "точное название товара на русском",
    "category": "одна из: косметика, электроника, одежда, обувь, аксессуары, дом_и_сад, детские_товары, спорт, продукты, автотовары, зоотовары, другое",
    "subcategory": "уточняющая подкатегория",
    "color_scheme": "основные цвета товара, 2-3 цвета",
    "material": "предполагаемый материал",
    "style": "минимализм / премиум / яркий / уютный / технологичный / эко",
    "target_audience": "для кого этот товар",
    "price_segment": "эконом / средний / премиум"
  }},

  "image_placement": {{
    "placement": "center / left / right / bottom_center",
    "product_scale": 0.55,
    "placement_reason": "почему именно такое размещение",
    "background_description": "подробное описание идеального фона для этого товара",
    "surface_description": "КОНКРЕТНАЯ поверхность или опора под товар, естественная именно для НЕГО (не общими словами): например для колонки/техники - тёмный дубовый стол или бетонный подиум, для парфюма/косметики - белый мраморный подиум с отражением, для детской игрушки - светлая деревянная полка или мягкий текстильный подиум, для еды/продукта - разделочная доска или керамическая тарелка, для телефона/гаджета - стеклянная витрина или матовый акриловый подиум. Товар должен на ней СТОЯТЬ ИЛИ ЛЕЖАТЬ, а не висеть в воздухе.",
    "lighting": "тип освещения для фона",
    "mood": "настроение картинки"
  }},

  "seo_wb": {{
    "title": "SEO-заголовок для WB. СТРОГО до 60 символов. Формат: [Тип товара] [Бренд или NoName] [Ключевая характеристика] [Для кого/чего]. Без слов уникальный, лучший, хит, топ. Без капса. Без эмодзи.",
    "description": "SEO-описание для WB. СТРОГО до 1000 символов. Первые 2 предложения — главная выгода. Далее характеристики через выгоды. Естественно вплести 5-7 ключевых слов. Без HTML. Без эмодзи. Без капса. Плотность ключей не более 7%.",
    "keywords": ["10-15 ключевых слов для WB, от высокочастотных к низкочастотным, без повторов слов из заголовка"],
    "bullet_points": ["характеристика -> выгода", "5 штук"],
    "infographic_slides": [
      {{"slide_number": 1, "slide_type": "hero", "title": "крупный заголовок для главного слайда", "subtitle": "подзаголовок или главная выгода", "badge": "ХИТ / НОВИНКА / -30% / или null"}},
      {{"slide_number": 2, "slide_type": "specs", "title": "Характеристики", "items": ["Материал: XXX", "Размер: XXX", "Вес: XXX", "Цвет: XXX"]}},
      {{"slide_number": 3, "slide_type": "benefits", "title": "Почему выбирают нас", "items": ["Буллит 1", "Буллит 2", "Буллит 3", "Буллит 4"]}},
      {{"slide_number": 4, "slide_type": "use_case", "title": "Для кого / Для чего", "text": "описание сценария использования, 2-3 предложения"}},
      {{"slide_number": 5, "slide_type": "trust", "title": "Гарантия качества", "items": ["Гарантия 12 месяцев", "Комплектация: ...", "Сделано в России"], "cta": "Добавь в корзину прямо сейчас!"}},
      {{"slide_number": 6, "slide_type": "extra", "title": "заголовок", "items": ["дополнительная информация"]}},
      {{"slide_number": 7, "slide_type": "extra", "title": "заголовок", "items": ["дополнительная информация"]}}
    ]
  }},

  "seo_ozon": {{
    "title": "SEO-заголовок для Ozon. СТРОГО до 255 символов. Формат: [Тип товара] [Бренд] [Модель/Серия] [Ключевые характеристики через запятую].",
    "description": "SEO-описание для Ozon. До 4000 символов. Структурированное. Абзацы по 2-3 предложения. Первый абзац - главная выгода. Включить ключевые слова естественно. Можно использовать простые списки.",
    "keywords": ["10-15 ключевых слов для Ozon"],
    "attributes": {{
      "Бренд": "...",
      "Материал": "...",
      "Цвет": "...",
      "Назначение": "...",
      "Особенности": "..."
    }},
    "rich_content_blocks": ["Блок 1: заголовок + текст", "Блок 2: ...", "Блок 3: ..."]
  }}
}}

ВАЖНО:
- Верни ТОЛЬКО JSON, без пояснений, без markdown-обёртки
- Заголовок WB: СТРОГО <= 60 символов
- Заголовок Ozon: СТРОГО <= 255 символов
- Описание WB: СТРОГО <= 1000 символов
- НЕ используй слова: уникальный, лучший, эксклюзивный, хит продаж, топ
- НЕ используй капс и эмодзи в SEO-текстах (эмодзи допустимы ТОЛЬКО в infographic_slides)
- Ключевые слова в описании вплетены естественно, плотность <= 7%
- SEO для WB и Ozon должны РАЗЛИЧАТЬСЯ: разные структуры, разные акценты, разная длина
- Поле infographic_slides должно содержать ровно {slide_count} элементов
- Если slide_count < 7 -> включи только первые N слайдов по приоритету:
  hero -> specs -> benefits -> use_case -> trust -> extra -> extra
- slide_count для этого запроса = {slide_count}
"""

STRICT_JSON_RETRY_SUFFIX = (
    "\n\nТвой предыдущий ответ не был валидным JSON. "
    "Верни СТРОГО валидный JSON без пояснений, без markdown-обёртки, без текста до/после."
)


async def _call_openrouter(model: str, prompt: str, image_b64: str, web_search: bool = False) -> str:
    """
    web_search=True - добавляет к модели суффикс ":online" (документированная фича
    OpenRouter: https://openrouter.ai/docs/features/web-search). Перед ответом модель
    делает реальный веб-поиск и получает результаты как часть контекста - используем
    это, когда пользователь указал точное название/модель товара (user_hint), чтобы
    характеристики брались из реального поиска, а не выдумывались моделью по памяти.
    Стоит небольшую отдельную плату (~$0.005/запрос), поэтому включается не всегда.
    """
    headers = {
        "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": f"{model}:online" if web_search else model,
        "temperature": config.OPENROUTER_TEMPERATURE,
        "max_tokens": config.OPENROUTER_MAX_TOKENS,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{image_b64}"},
                    },
                ],
            }
        ],
    }

    async with new_client(config.OPENROUTER_TIMEOUT) as client:
        response = await client.post(config.OPENROUTER_URL, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"]


def _postprocess(result: dict) -> dict:
    """Подстраховка: принудительно обрезаем заголовки/описание по лимитам площадок."""
    seo_wb = result.get("seo_wb", {})
    seo_ozon = result.get("seo_ozon", {})

    if "title" in seo_wb:
        seo_wb["title"] = truncate_by_word(seo_wb["title"], 60)
    if "description" in seo_wb:
        seo_wb["description"] = truncate_by_word(seo_wb["description"], 1000)
    if "title" in seo_ozon:
        seo_ozon["title"] = truncate_by_word(seo_ozon["title"], 255)
    if "description" in seo_ozon:
        seo_ozon["description"] = truncate_by_word(seo_ozon["description"], 4000)

    return result


def _build_user_hint_block(user_hint: str | None) -> str:
    """
    Формирует блок с описанием товара от пользователя - чтобы модель не угадывала
    название/модель товара по фото (а угадывает она иногда неверно: например,
    путает похожие модели телефонов одного бренда и указывает неверные
    характеристики), а использовала точные данные, введённые продавцом.
    """
    if not user_hint or not user_hint.strip():
        return ""

    return (
        f'\nПОЛЬЗОВАТЕЛЬ ТОЧНО УКАЗАЛ, ЧТО ЭТО ЗА ТОВАР: "{user_hint.strip()}"\n'
        "Это точные данные от продавца - используй ИМЕННО их как источник истины для "
        "названия, модели и категории товара. НЕ пытайся угадывать другую модель "
        "или версию товара по фото и не заменяй эту информацию своим предположением, "
        "даже если на фото товар кажется похожим на другую модель того же бренда.\n"
        "У тебя ЕСТЬ доступ к веб-поиску - ОБЯЗАТЕЛЬНО воспользуйся им, чтобы найти "
        "актуальные технические характеристики именно этой модели (объём памяти, "
        "размеры, материалы, комплектация и т.п.), и впиши в JSON только те цифры и "
        "факты, которые реально нашёл в результатах поиска. Если по какой-то конкретной "
        "характеристике поиск не дал точного ответа - НЕ выдумывай цифру и не пиши "
        "приблизительно: сформулируй пункт обобщённо (например, через ключевое "
        "преимущество без точной цифры) вместо того, чтобы указать неверное значение.\n"
    )


async def analyze_product(image_path: str, slide_count: int, user_hint: str | None = None) -> tuple[dict, str]:
    """
    Прогоняет изображение товара через fallback-цепочку моделей OpenRouter.
    user_hint - опциональное описание товара от пользователя (точное название/модель/
    характеристики), чтобы модель не угадывала их по фото (см. _build_user_hint_block).
    Если user_hint задан, запрос идёт с включённым веб-поиском OpenRouter (":online") -
    модель ищет реальные характеристики указанного товара вместо того, чтобы гадать
    по памяти (актуально для новых моделей техники, которых модель может не знать).
    Возвращает (результат_анализа, имя_использованной_модели).
    Бросает ProductDetectError, если ни одна модель не справилась.
    """
    image_b64 = image_to_base64(image_path)
    prompt = ANALYSIS_PROMPT_TEMPLATE.format(
        slide_count=slide_count, user_hint_block=_build_user_hint_block(user_hint)
    )
    web_search = bool(user_hint and user_hint.strip())

    last_error: Exception | None = None

    for model in config.OPENROUTER_MODELS:
        current_prompt = prompt
        for attempt in range(config.OPENROUTER_MAX_JSON_RETRIES + 1):
            try:
                raw_text = await _call_openrouter(model, current_prompt, image_b64, web_search=web_search)
                result = extract_json_from_text(raw_text)
                result = _postprocess(result)
                logger.info(
                    "Анализ товара успешно выполнен моделью %s (веб-поиск: %s)", model, web_search
                )
                return result, model
            except (ValueError, KeyError) as e:
                # Невалидный JSON или неожиданная структура ответа - повторяем с той же моделью
                logger.warning(
                    "Модель %s вернула невалидный JSON (попытка %d): %s", model, attempt + 1, e
                )
                current_prompt = prompt + STRICT_JSON_RETRY_SUFFIX
                last_error = e
                continue
            except (httpx.HTTPError, httpx.TimeoutException) as e:
                logger.warning("Модель %s недоступна: %s", model, e)
                last_error = e
                break  # переходим к следующей модели в цепочке

    raise ProductDetectError(
        "Сервис анализа товара временно недоступен. Попробуй через минуту. Генерация НЕ списана."
    ) from last_error


REVISE_PROMPT_TEMPLATE = """Ты - SEO-копирайтер маркетплейса {marketplace_label}.

Вот текущее описание товара "{product_name}":
---
{current_description}
---

Пользователь просит внести правку: "{edit_instruction}"

Перепиши описание с учётом этой правки. Сохрани стиль и структуру, соблюди лимит {max_len} символов.
Верни СТРОГО JSON без markdown-обёртки: {{"description": "новый текст описания"}}
"""


async def revise_description(
    product_name: str, current_description: str, edit_instruction: str, marketplace: str
) -> str:
    """Переписывает SEO-описание с учётом правки пользователя (без изображения)."""
    marketplace_label = "Wildberries" if marketplace == "wb" else "Ozon"
    max_len = 1000 if marketplace == "wb" else 4000

    prompt = REVISE_PROMPT_TEMPLATE.format(
        marketplace_label=marketplace_label,
        product_name=product_name,
        current_description=current_description,
        edit_instruction=edit_instruction,
        max_len=max_len,
    )

    last_error: Exception | None = None
    for model in config.OPENROUTER_MODELS:
        try:
            headers = {
                "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
            }
            payload = {
                "model": model,
                "temperature": config.OPENROUTER_TEMPERATURE,
                "max_tokens": config.OPENROUTER_MAX_TOKENS,
                "messages": [{"role": "user", "content": prompt}],
            }
            async with new_client(config.OPENROUTER_TIMEOUT) as client:
                response = await client.post(config.OPENROUTER_URL, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
                text = data["choices"][0]["message"]["content"]
                result = extract_json_from_text(text)
                return truncate_by_word(result["description"], max_len)
        except Exception as e:
            logger.warning("Модель %s не смогла переписать описание: %s", model, e)
            last_error = e
            continue

    raise ProductDetectError("Не удалось изменить описание. Попробуй позже.") from last_error


async def generate_extra_slides_content(product_name: str, category: str, count: int) -> list[dict]:
    """Генерирует контент для слайдов 8-10, когда карточке нужно больше слайдов, чем есть в базовом наборе."""
    prompt = (
        f'Придумай контент для {count} дополнительных слайдов инфографики карточки товара '
        f'"{product_name}" (категория: {category}). Это могут быть: FAQ, размерная сетка, варианты цветов, отзывы.\n'
        f'Верни СТРОГО JSON без markdown-обёртки: '
        f'{{"slides": [{{"title": "...", "items": ["...", "..."]}}]}} - ровно {count} элементов в "slides".'
    )

    last_error: Exception | None = None
    for model in config.OPENROUTER_MODELS:
        try:
            headers = {
                "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
            }
            payload = {
                "model": model,
                "temperature": config.OPENROUTER_TEMPERATURE,
                "max_tokens": config.OPENROUTER_MAX_TOKENS,
                "messages": [{"role": "user", "content": prompt}],
            }
            async with new_client(config.OPENROUTER_TIMEOUT) as client:
                response = await client.post(config.OPENROUTER_URL, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
                text = data["choices"][0]["message"]["content"]
                result = extract_json_from_text(text)
                return result.get("slides", [])
        except Exception as e:
            logger.warning("Модель %s не смогла сгенерировать доп. слайды: %s", model, e)
            last_error = e
            continue

    logger.error("Не удалось сгенерировать доп. слайды: %s", last_error)
    return [{"title": f"Дополнительно {i + 1}", "items": []} for i in range(count)]


REGENERATE_SLIDE_PROMPT_TEMPLATE = """Ты - копирайтер маркетплейса, пишешь текст для слайда карточки товара "{product_name}" (категория: {category}).

Тип слайда: {slide_type}
Текущий текст на этом слайде (JSON): {current_json}

Перепиши текст для этого слайда: сохрани фактическую суть (никаких новых цифр и характеристик не выдумывай),
но сформулируй ПО-ДРУГОМУ - другая структура фразы, другие слова, чем сейчас. Не используй капс.
Эмодзи - только если они были в текущем тексте.

Верни СТРОГО JSON с ТЕМИ ЖЕ ключами, что и в текущем тексте выше (только теми, что не null/не отсутствуют),
без markdown-обёртки и без пояснений.
"""


async def regenerate_slide_content(product_name: str, category: str, slide_type: str, current: dict) -> dict:
    """
    Просит модель переписать текст конкретного слайда по-другому (другая формулировка
    того же смысла), сохранив тип полей. Используется кнопкой "Перегенерировать текст"
    (handlers/user.py) - бесплатная правка (как и editfield), лимитирована max_slide_text_edits.
    """
    fields = {k: v for k, v in current.items() if k in ("title", "subtitle", "badge", "items", "text", "cta") and v}
    prompt = REGENERATE_SLIDE_PROMPT_TEMPLATE.format(
        product_name=product_name or "товар",
        category=category or "",
        slide_type=slide_type,
        current_json=json.dumps(fields, ensure_ascii=False),
    )

    last_error: Exception | None = None
    for model in config.OPENROUTER_MODELS:
        try:
            headers = {
                "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
            }
            payload = {
                "model": model,
                "temperature": 0.8,  # выше обычного - нужна другая формулировка, а не почти та же самая
                "max_tokens": config.OPENROUTER_MAX_TOKENS,
                "messages": [{"role": "user", "content": prompt}],
            }
            async with new_client(config.OPENROUTER_TIMEOUT) as client:
                response = await client.post(config.OPENROUTER_URL, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
                text = data["choices"][0]["message"]["content"]
                result = extract_json_from_text(text)
                return {k: v for k, v in result.items() if k in fields}
        except Exception as e:
            logger.warning("Модель %s не смогла перегенерировать текст слайда: %s", model, e)
            last_error = e
            continue

    raise ProductDetectError("Не удалось перегенерировать текст слайда. Попробуй позже.") from last_error
