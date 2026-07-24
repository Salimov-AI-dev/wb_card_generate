"""Основной пользовательский сценарий: загрузка PNG, выбор площадки/слайдов, генерация карточки."""
from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import uuid
from datetime import datetime
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, InputMediaPhoto, Message
from PIL import Image

import config
from database import models
from handlers import payment
from keyboards.user_kb import (
    cancel_kb,
    color_list_kb,
    copy_seo_marketplace_kb,
    edit_marketplace_kb,
    font_list_kb,
    logo_choice_kb,
    marketplace_keep_or_change_kb,
    marketplace_kb,
    photos_done_kb,
    result_actions_kb,
    skip_hint_kb,
    slide_choice_kb,
    slide_count_kb,
    slide_field_kb,
    template_choice_kb,
)
from services import compositing, font_catalog, product_detect, seo_formatter, slide_builder, slide_render, text_overlay
from services.image_gen import ImageGenError
from services.product_detect import ProductDetectError
from utils.helpers import is_effectively_unlimited, marketplace_label, timestamp, validate_png
from utils.states import EditStates, GenerationStates

logger = logging.getLogger(__name__)
router = Router(name="user")

MAX_UPLOAD_SIZE = 10 * 1024 * 1024


# ==================== Общие утилиты лимитов ====================

async def _get_user_with_unlimited_check(tg_id: int) -> dict:
    user = await models.get_user(tg_id)
    if user["is_unlimited"] and user["unlimited_until"]:
        try:
            until = datetime.fromisoformat(user["unlimited_until"])
        except ValueError:
            until = None
        if until and until < datetime.utcnow():
            await models.clear_unlimited(tg_id)
            user = await models.get_user(tg_id)
    return user


def _has_enough_generations(user: dict, cost: int) -> bool:
    if is_effectively_unlimited(user):
        return True
    return (user["generations_limit"] - user["generations_used"]) >= cost


@router.callback_query(F.data == "cancel_action")
async def cancel_action(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.answer("Отменено.")
    await callback.answer()


# ==================== Загрузка PNG ====================

@router.message(F.photo)
async def handle_photo_warning(message: Message) -> None:
    await message.answer(
        "Похоже, файл отправлен как фото - Telegram сжимает такие изображения и "
        "стирает прозрачность фона.\n\n"
        "Пришли PNG как ФАЙЛ (📎 → Файл / Документ), чтобы прозрачность сохранилась."
    )


@router.message(GenerationStates.waiting_logo_upload, F.document)
async def handle_logo_upload(message: Message, state: FSMContext, bot: Bot) -> None:
    """
    Зарегистрирован ДО общего handle_document (F.document без фильтра состояния) -
    иначе тот перехватил бы этот же PNG-документ как ещё одно фото товара.
    """
    doc = message.document
    file_name = (doc.file_name or "").lower()
    is_png = (doc.mime_type == "image/png") or file_name.endswith(".png")

    if not is_png:
        await message.answer("Нужен файл в формате PNG (логотип без фона).")
        return

    if doc.file_size and doc.file_size > MAX_UPLOAD_SIZE:
        await message.answer("Файл слишком большой (максимум 10 МБ).")
        return

    tg_id = message.from_user.id
    upload_dir = Path(config.UPLOADS_PATH) / str(tg_id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_path = str(upload_dir / f"logo_{timestamp()}_{uuid.uuid4().hex[:8]}.png")

    await bot.download(doc, destination=file_path)

    ok, error = validate_png(file_path)
    if not ok:
        os.remove(file_path)
        await message.answer(error)
        return

    await state.update_data(logo_path=file_path)
    await message.answer("Логотип получен ✅")
    await _ask_marketplace(message, state, tg_id)


@router.message(F.document)
async def handle_document(message: Message, state: FSMContext, bot: Bot) -> None:
    doc = message.document
    file_name = (doc.file_name or "").lower()
    is_png = (doc.mime_type == "image/png") or file_name.endswith(".png")

    if not is_png:
        if doc.mime_type and doc.mime_type.startswith("image/"):
            await message.answer("Нужен файл в формате PNG.")
        return

    if doc.file_size and doc.file_size > MAX_UPLOAD_SIZE:
        await message.answer("Файл слишком большой (максимум 10 МБ).")
        return

    tg_id = message.from_user.id
    upload_dir = Path(config.UPLOADS_PATH) / str(tg_id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    # uuid-суффикс - защита от коллизии имён, если несколько фото приходят в течение
    # одной секунды (timestamp() имеет секундную точность, а фото при подборе
    # ракурсов часто шлют одно за другим быстро)
    file_path = str(upload_dir / f"input_{timestamp()}_{uuid.uuid4().hex[:8]}.png")

    await bot.download(doc, destination=file_path)

    ok, error = validate_png(file_path)
    if not ok:
        os.remove(file_path)
        await message.answer(error)
        return

    current_state = await state.get_state()
    if current_state == GenerationStates.collecting_photos.state:
        data = await state.get_data()
        photos = data.get("product_photos", [])
    else:
        photos = []

    if len(photos) >= config.MAX_SLIDES:
        await message.answer(f"Уже собрано максимум фото ({config.MAX_SLIDES}). Нажми «Готово», чтобы продолжить.")
        return

    photos.append(file_path)
    await state.update_data(product_photos=photos)
    await state.set_state(GenerationStates.collecting_photos)

    if len(photos) == 1:
        text = (
            "Фото получено ✅\n\n"
            "Можешь прислать ещё фото ЭТОГО ЖЕ товара с других ракурсов - тогда для дополнительных "
            "слайдов будут использованы твои настоящие фото вместо перерисовки нейросетью.\n\n"
            "Когда закончишь - нажми «Готово»."
        )
    else:
        text = f"Фото {len(photos)} добавлено ✅\n\nЕщё фото или жми «Готово»?"

    await message.answer(text, reply_markup=photos_done_kb())


@router.callback_query(GenerationStates.collecting_photos, F.data == "photos_done")
async def photos_done(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    photos = data.get("product_photos", [])

    if not photos:
        await callback.answer("Сначала пришли хотя бы одно фото товара.", show_alert=True)
        return

    await state.update_data(input_file_path=photos[0], extra_photos=photos[1:])
    await state.set_state(GenerationStates.waiting_product_hint)
    await callback.message.answer(
        "Опиши товар: точное название/модель и ключевые характеристики "
        "(например: «Samsung Galaxy S26 Ultra, 512 ГБ, титановый чёрный»).\n\n"
        "Это поможет нейросети не гадать по фото и не перепутать модель с похожей.\n\n"
        "Если не хочешь указывать - нажми «Пропустить».",
        reply_markup=skip_hint_kb(),
    )
    await callback.answer()


@router.callback_query(GenerationStates.waiting_product_hint, F.data == "skip_product_hint")
async def skip_product_hint(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(product_hint=None)
    await _ask_logo(callback.message, state)
    await callback.answer()


@router.message(GenerationStates.waiting_product_hint)
async def product_hint_message(message: Message, state: FSMContext) -> None:
    await state.update_data(product_hint=(message.text or "").strip())
    await _ask_logo(message, state)


async def _ask_logo(message: Message, state: FSMContext) -> None:
    await state.set_state(GenerationStates.waiting_logo_choice)
    await message.answer(
        "Добавить логотип бренда на слайды карточки?",
        reply_markup=logo_choice_kb(),
    )


@router.callback_query(GenerationStates.waiting_logo_choice, F.data == "logo_no")
async def logo_choice_no(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(logo_path=None)
    await _ask_marketplace(callback.message, state, callback.from_user.id)
    await callback.answer()


@router.callback_query(GenerationStates.waiting_logo_choice, F.data == "logo_yes")
async def logo_choice_yes(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(GenerationStates.waiting_logo_upload)
    await callback.message.answer(
        "Пришли логотип бренда PNG-файлом (📎 → Файл/Документ) без фона (с прозрачностью).",
        reply_markup=cancel_kb(),
    )
    await callback.answer()


async def _ask_marketplace(message: Message, state: FSMContext, tg_id: int) -> None:
    user = await models.get_user(tg_id)
    prior_generations = await models.list_user_generations(tg_id, limit=1)

    if prior_generations:
        await message.answer(
            f"В прошлый раз: {marketplace_label(user['default_marketplace'])}. Оставить или изменить?",
            reply_markup=marketplace_keep_or_change_kb(user["default_marketplace"]),
        )
    else:
        await message.answer("Куда готовим карточку?", reply_markup=marketplace_kb())

    await state.set_state(GenerationStates.waiting_marketplace)


@router.callback_query(GenerationStates.waiting_marketplace, F.data.startswith("mp_keep:"))
@router.callback_query(GenerationStates.waiting_marketplace, F.data.startswith("mp:"))
async def choose_marketplace(callback: CallbackQuery, state: FSMContext) -> None:
    marketplace = callback.data.split(":", 1)[1]
    await models.set_default_marketplace(callback.from_user.id, marketplace)
    await state.update_data(marketplace=marketplace)
    await callback.message.answer("Сколько слайдов для карточки?", reply_markup=slide_count_kb())
    await state.set_state(GenerationStates.waiting_slide_count)
    await callback.answer()


@router.callback_query(GenerationStates.waiting_marketplace, F.data == "mp_change")
async def change_marketplace(callback: CallbackQuery) -> None:
    await callback.message.answer("Куда готовим карточку?", reply_markup=marketplace_kb())
    await callback.answer()


@router.callback_query(GenerationStates.waiting_slide_count, F.data.startswith("slides:"))
async def choose_slide_count(callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    value = callback.data.split(":", 1)[1]
    await callback.answer()

    if value == "custom":
        await callback.message.answer("Введи число слайдов от 1 до 10:", reply_markup=cancel_kb())
        await state.set_state(GenerationStates.waiting_custom_slide_count)
        return

    await _proceed_to_generation(callback.message, state, callback.from_user.id, int(value), bot)


@router.message(GenerationStates.waiting_custom_slide_count)
async def custom_slide_count(message: Message, state: FSMContext, bot: Bot) -> None:
    text = (message.text or "").strip()
    if not text.isdigit() or not (config.MIN_SLIDES <= int(text) <= config.MAX_SLIDES):
        await message.answer(f"Введи целое число от {config.MIN_SLIDES} до {config.MAX_SLIDES}.")
        return

    await _proceed_to_generation(message, state, message.from_user.id, int(text), bot)


async def _proceed_to_generation(message: Message, state: FSMContext, tg_id: int, slide_count: int, bot: Bot) -> None:
    data = await state.get_data()
    input_file_path = data.get("input_file_path")
    marketplace = data.get("marketplace")
    extra_photos = data.get("extra_photos", [])
    product_hint = data.get("product_hint")
    logo_path = data.get("logo_path")

    if not input_file_path or not marketplace:
        await message.answer("Что-то пошло не так, начни заново: пришли PNG товара.")
        await state.clear()
        return

    cost = 1 if slide_count <= config.SLIDES_PER_GENERATION else 2
    user = await _get_user_with_unlimited_check(tg_id)

    if not _has_enough_generations(user, cost):
        await message.answer("Бесплатные генерации закончились 😔 Выбери тариф:")
        await payment.send_tariffs(message.answer)
        await state.clear()
        return

    # Количество слайдов и площадка НЕ входят в шаблон дизайна - их спрашиваем
    # всегда заново (пользователь может каждый раз хотеть другое количество).
    # Шаг выбора шаблона показываем, только если у пользователя вообще есть
    # сохранённые шаблоны - иначе не усложняем сценарий для новых пользователей.
    templates = await models.list_design_templates(tg_id)
    if templates:
        await state.update_data(slide_count=slide_count, cost=cost)
        await state.set_state(GenerationStates.waiting_template_choice)
        await message.answer(
            "Использовать сохранённый шаблон дизайна (шрифт/цвет/стиль сцены)?",
            reply_markup=template_choice_kb(templates),
        )
        return

    await state.clear()
    await _run_generation_pipeline(
        message, tg_id, marketplace, slide_count, input_file_path, cost, bot, extra_photos, product_hint,
        logo_path=logo_path,
    )


@router.callback_query(GenerationStates.waiting_template_choice, F.data.startswith("usetemplate:"))
async def template_choice_chosen(callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    target = callback.data.split(":", 1)[1]
    data = await state.get_data()

    style_template = None
    if target != "none":
        style_template = await models.get_design_template(int(target))

    await state.clear()
    await callback.answer()
    await _run_generation_pipeline(
        callback.message,
        callback.from_user.id,
        data["marketplace"],
        data["slide_count"],
        data["input_file_path"],
        data["cost"],
        bot,
        data.get("extra_photos", []),
        data.get("product_hint"),
        style_template=style_template,
        logo_path=data.get("logo_path"),
    )


# ==================== Основной пайплайн генерации ====================

async def _run_generation_pipeline(
    message: Message,
    tg_id: int,
    marketplace: str,
    slide_count: int,
    input_file_path: str,
    cost: int,
    bot: Bot,
    extra_photos: list[str] | None = None,
    product_hint: str | None = None,
    style_template: dict | None = None,
    logo_path: str | None = None,
) -> None:
    status_msg = await message.answer("🤖 Анализирую товар...")

    try:
        analysis, model_used = await product_detect.analyze_product(
            input_file_path, slide_count, user_hint=product_hint
        )
    except ProductDetectError as e:
        await status_msg.edit_text(str(e))
        return
    except Exception as e:
        logger.exception("Неожиданная ошибка анализа товара: %s", e)
        await status_msg.edit_text("Сервис временно недоступен. Попробуй через минуту. Генерация НЕ списана.")
        return

    pa = analysis.get("product_analysis", {})
    ts = timestamp()
    output_dir = str(Path(config.RESULTS_PATH) / str(tg_id) / ts)
    generation_id = await models.create_generation(tg_id, marketplace, slide_count, input_file_path, output_dir)

    await status_msg.edit_text("🎨 Готовлю фоны и собираю слайды...")

    try:
        slides_cfg = await slide_builder.build_slides(
            analysis, slide_count, extra_photos=extra_photos, style_template=style_template, logo_path=logo_path
        )
        rendered = await asyncio.gather(
            *[slide_render.generate_and_render(cfg, input_file_path, output_dir) for cfg in slides_cfg]
        )
    except ImageGenError as e:
        await models.update_generation(generation_id, status="failed")
        await status_msg.edit_text(str(e))
        return
    except Exception as e:
        logger.exception("Неожиданная ошибка генерации слайдов: %s", e)
        await models.update_generation(generation_id, status="failed")
        await status_msg.edit_text("Сервис временно недоступен. Попробуй через минуту. Генерация НЕ списана.")
        return

    marketplaces_list = ["wb", "ozon"] if marketplace == "both" else [marketplace]

    # Единая цветовая тема текста на ВСЮ карточку (по средней яркости всех сгенерированных
    # сцен), а не отдельно для каждого слайда - иначе от слайда к слайду "прыгает" белый/
    # чёрный текст и карточка выглядит несогласованной. Пере-рендер текста дешёвый
    # (без обращений к AI - просто Pillow поверх уже готовых fон/сцен).
    theme = text_overlay.decide_card_theme(
        [Image.open(io.BytesIO(bg_bytes)) for _img, bg_bytes, _src in rendered]
    )
    rendered_final: list[tuple[Image.Image, bytes, str]] = []
    for cfg, (_old_image, bg_bytes, source) in zip(slides_cfg, rendered):
        cfg["text_color"] = list(theme["text_color"])
        cfg["stroke_color"] = list(theme["stroke_color"])
        image = slide_render.render_from_bg(cfg, input_file_path, bg_bytes)
        rendered_final.append((image, bg_bytes, source))
    rendered = rendered_final

    for cfg, (image, _bg_bytes, _source) in zip(slides_cfg, rendered):
        paths = slide_render.save_final(image, output_dir, ts, cfg["slide_number"], marketplaces_list)
        slide_id = await models.create_slide(
            generation_id, cfg["slide_number"], cfg["slide_type"], cfg["background_prompt"], cfg
        )
        await models.update_slide(
            slide_id, output_file_wb=paths.get("wb"), output_file_ozon=paths.get("ozon")
        )

    ozon_thumb_path = None
    if "ozon" in marketplaces_list:
        thumb = compositing.make_ozon_thumbnail(input_file_path)
        ozon_thumb_path = str(Path(output_dir) / f"result_{ts}_thumb_ozon.jpg")
        thumb.save(ozon_thumb_path, format="JPEG", quality=config.JPEG_QUALITY)

    seo_wb = analysis.get("seo_wb", {})
    seo_ozon = analysis.get("seo_ozon", {})
    image_source = rendered[0][2] if rendered else ""

    await models.update_generation(
        generation_id,
        product_name=pa.get("product_name", ""),
        product_category=pa.get("category", ""),
        product_subcategory=pa.get("subcategory", ""),
        background_prompt=slides_cfg[0]["background_prompt"] if slides_cfg else "",
        model_used=model_used,
        image_source=image_source,
        seo_title_wb=seo_wb.get("title", ""),
        seo_description_wb=seo_wb.get("description", ""),
        seo_keywords_wb=json.dumps(seo_wb.get("keywords", []), ensure_ascii=False),
        seo_bullets_wb=json.dumps(seo_wb.get("bullet_points", []), ensure_ascii=False),
        seo_infographic_wb=json.dumps(seo_wb.get("infographic_slides", []), ensure_ascii=False),
        seo_title_ozon=seo_ozon.get("title", ""),
        seo_description_ozon=seo_ozon.get("description", ""),
        seo_keywords_ozon=json.dumps(seo_ozon.get("keywords", []), ensure_ascii=False),
        seo_attributes_ozon=json.dumps(seo_ozon.get("attributes", {}), ensure_ascii=False),
        seo_rich_content_ozon=json.dumps(seo_ozon.get("rich_content_blocks", []), ensure_ascii=False),
        status="done",
    )
    await models.increment_generations_used(tg_id, cost)

    await status_msg.edit_text("📤 Отправляю результат...")
    await _send_generation_result(
        message, generation_id, pa, marketplace, slide_count, marketplaces_list, ozon_thumb_path, model_used, image_source
    )


async def _send_generation_result(
    message: Message,
    generation_id: int,
    pa: dict,
    marketplace: str,
    slide_count: int,
    marketplaces_list: list[str],
    ozon_thumb_path: str | None,
    model_used: str,
    image_source: str,
) -> None:
    slides = await models.list_slides(generation_id)
    product_name = pa.get("product_name", "товар")

    for mp in marketplaces_list:
        field = "output_file_wb" if mp == "wb" else "output_file_ozon"
        paths = [s[field] for s in slides if s.get(field)]
        if not paths:
            continue

        caption = f"📦 {product_name} | 🛒 {marketplace_label(mp)} | 📐 900×1200 | 🖼 {len(paths)} слайдов"
        if len(paths) == 1:
            # Telegram не позволяет отправить альбом из одного элемента (нужно 2-10)
            await message.answer_photo(FSInputFile(paths[0]), caption=caption)
        else:
            media = [
                InputMediaPhoto(media=FSInputFile(p), caption=caption if i == 0 else None)
                for i, p in enumerate(paths)
            ]
            await message.answer_media_group(media=media)

    if ozon_thumb_path:
        await message.answer_photo(FSInputFile(ozon_thumb_path), caption="Миниатюра Ozon 200×200 (без текста)")

    generation = await models.get_generation(generation_id)
    if marketplace in ("wb", "both"):
        await message.answer(seo_formatter.format_wb_message(generation))
    if marketplace in ("ozon", "both"):
        await message.answer(seo_formatter.format_ozon_message(generation))

    user = await models.get_user(generation["user_tg_id"])
    remaining = "∞" if is_effectively_unlimited(user) else max(0, user["generations_limit"] - user["generations_used"])

    n_keywords = len(json.loads(generation["seo_keywords_wb"] or "[]")) or len(
        json.loads(generation["seo_keywords_ozon"] or "[]")
    )

    summary = (
        "✅ Карточка готова!\n\n"
        f"📦 Товар: {product_name}\n"
        f"📂 Категория: {pa.get('category', '—')}\n"
        f"🛒 Площадка: {marketplace_label(marketplace)}\n"
        f"🖼 Слайдов: {slide_count}\n"
        f"🤖 Модель: {model_used}\n"
        f"🎨 Источник фона: {image_source}\n\n"
        f"📐 Форматы: 900×1200 × {slide_count} шт.\n"
        f"📝 SEO: заголовок + описание + {n_keywords} ключей\n\n"
        f"Осталось генераций: {remaining}"
    )
    await message.answer(summary, reply_markup=result_actions_kb(generation_id))


# ==================== Перегенерация фона ====================

@router.callback_query(F.data.startswith("regen:"))
async def regen_ask_slide(callback: CallbackQuery) -> None:
    generation_id = int(callback.data.split(":", 1)[1])
    generation = await models.get_generation(generation_id)

    if not generation or generation["user_tg_id"] != callback.from_user.id:
        await callback.answer("Карточка не найдена.", show_alert=True)
        return

    user = await _get_user_with_unlimited_check(callback.from_user.id)
    if not _has_enough_generations(user, 1):
        await callback.message.answer("Не хватает генераций для перегенерации фона. Выбери тариф:")
        await payment.send_tariffs(callback.message.answer)
        await callback.answer()
        return

    await callback.message.answer(
        f"Какой слайд перегенерировать? (1–{generation['slide_count']}) или все?",
        reply_markup=slide_choice_kb(generation_id, generation["slide_count"], "regen_slide"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("regen_slide:"))
async def regen_slide(callback: CallbackQuery, bot: Bot) -> None:
    _, generation_id_str, target = callback.data.split(":")
    generation_id = int(generation_id_str)
    generation = await models.get_generation(generation_id)

    if not generation or generation["user_tg_id"] != callback.from_user.id:
        await callback.answer("Карточка не найдена.", show_alert=True)
        return

    user = await _get_user_with_unlimited_check(callback.from_user.id)
    if not _has_enough_generations(user, 1):
        await callback.answer("Не хватает генераций.", show_alert=True)
        return

    await callback.answer("Перегенерирую фон...")
    all_slides = await models.list_slides(generation_id)
    targets = all_slides if target == "all" else [s for s in all_slides if s["slide_number"] == int(target)]

    ts = Path(generation["output_dir"]).name
    marketplaces_list = ["wb", "ozon"] if generation["marketplace"] == "both" else [generation["marketplace"]]

    updated_paths: list[str] = []
    for slide in targets:
        cfg = json.loads(slide["text_elements_json"])
        try:
            image, _bg, _source = await slide_render.generate_and_render(
                cfg, generation["input_file_path"], generation["output_dir"]
            )
        except ImageGenError as e:
            await callback.message.answer(str(e))
            continue

        paths = slide_render.save_final(image, generation["output_dir"], ts, slide["slide_number"], marketplaces_list)
        updated_paths.append(paths.get("wb") or paths.get("ozon"))
        # generate_and_render мог откатить scene_mode с "kontext" на "composite" при сбое -
        # сохраняем актуальный cfg, чтобы следующие правки/перегенерации это учитывали
        await models.update_slide(slide["id"], text_elements=cfg)

    await models.increment_generations_used(callback.from_user.id, 1)
    await models.increment_setting_counter("stat_regenerations")

    if len(updated_paths) == 1:
        await callback.message.answer_photo(FSInputFile(updated_paths[0]), caption="🔄 Фон перегенерирован")
    elif updated_paths:
        media = [
            InputMediaPhoto(media=FSInputFile(p), caption="🔄 Фон перегенерирован" if i == 0 else None)
            for i, p in enumerate(updated_paths)
        ]
        await callback.message.answer_media_group(media=media)
    else:
        await callback.message.answer("Не удалось перегенерировать фон. Попробуй позже.")


# ==================== Изменить описание ====================

@router.callback_query(F.data.startswith("editdesc:"))
async def editdesc_start(callback: CallbackQuery, state: FSMContext) -> None:
    generation_id = int(callback.data.split(":", 1)[1])
    generation = await models.get_generation(generation_id)

    if not generation or generation["user_tg_id"] != callback.from_user.id:
        await callback.answer("Карточка не найдена.", show_alert=True)
        return

    max_edits = await models.get_setting_int("max_description_edits", 3)
    if generation["description_edits_used"] >= max_edits:
        await callback.answer(f"Достигнут лимит правок описания ({max_edits}) для этой карточки.", show_alert=True)
        return

    if generation["marketplace"] == "both":
        await callback.message.answer("Для какой площадки изменить описание?", reply_markup=edit_marketplace_kb(generation_id))
    else:
        await state.update_data(generation_id=generation_id, marketplace=generation["marketplace"])
        await state.set_state(EditStates.waiting_description_edit)
        await callback.message.answer("Что изменить в описании?", reply_markup=cancel_kb())

    await callback.answer()


@router.callback_query(F.data.startswith("editdesc_mp:"))
async def editdesc_choose_marketplace(callback: CallbackQuery, state: FSMContext) -> None:
    _, generation_id_str, mp = callback.data.split(":")
    await state.update_data(generation_id=int(generation_id_str), marketplace=mp)
    await state.set_state(EditStates.waiting_description_edit)
    await callback.message.answer("Что изменить в описании?", reply_markup=cancel_kb())
    await callback.answer()


@router.message(EditStates.waiting_description_edit)
async def editdesc_apply(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    generation = await models.get_generation(data["generation_id"])
    mp = data["marketplace"]

    if not generation:
        await message.answer("Карточка не найдена.")
        await state.clear()
        return

    current_description = generation["seo_description_wb"] if mp == "wb" else generation["seo_description_ozon"]

    try:
        new_description = await product_detect.revise_description(
            generation["product_name"] or "товар", current_description or "", message.text, mp
        )
    except ProductDetectError as e:
        await message.answer(str(e))
        await state.clear()
        return

    field = "seo_description_wb" if mp == "wb" else "seo_description_ozon"
    await models.update_generation(generation["id"], **{field: new_description})
    await models.increment_description_edits(generation["id"])

    updated = await models.get_generation(generation["id"])
    text = seo_formatter.format_wb_message(updated) if mp == "wb" else seo_formatter.format_ozon_message(updated)
    await message.answer(f"✅ Описание обновлено:\n\n{text}")
    await state.clear()


# ==================== Скопировать SEO ====================

@router.callback_query(F.data.startswith("copyseo:"))
async def copyseo_start(callback: CallbackQuery) -> None:
    generation_id = int(callback.data.split(":", 1)[1])
    generation = await models.get_generation(generation_id)

    if not generation or generation["user_tg_id"] != callback.from_user.id:
        await callback.answer("Карточка не найдена.", show_alert=True)
        return

    if generation["marketplace"] == "both":
        await callback.message.answer("Для какой площадки скопировать SEO?", reply_markup=copy_seo_marketplace_kb(generation_id))
    else:
        text = (
            seo_formatter.format_wb_plain(generation)
            if generation["marketplace"] == "wb"
            else seo_formatter.format_ozon_plain(generation)
        )
        await callback.message.answer(text)

    await callback.answer()


@router.callback_query(F.data.startswith("copyseo_mp:"))
async def copyseo_marketplace(callback: CallbackQuery) -> None:
    _, generation_id_str, mp = callback.data.split(":")
    generation = await models.get_generation(int(generation_id_str))
    text = seo_formatter.format_wb_plain(generation) if mp == "wb" else seo_formatter.format_ozon_plain(generation)
    await callback.message.answer(text)
    await callback.answer()


# ==================== Изменить текст на слайдах ====================

FIELD_LABELS = {
    "title": "Заголовок",
    "subtitle": "Подзаголовок",
    "badge": "Бейдж",
    "items": "Пункты/буллиты",
    "text": "Текст-абзац",
    "cta": "Кнопка (CTA)",
}

# Какие поля можно редактировать - зависит от макета конкретного типа слайда
# (см. services/text_overlay.py: _layout_hero/_layout_specs/... используют именно эти поля).
EDITABLE_FIELDS_BY_TYPE = {
    "hero": ["title", "subtitle", "badge"],
    "specs": ["title", "items"],
    "benefits": ["title", "items"],
    "use_case": ["title", "text"],
    "trust": ["title", "items", "cta"],
    "extra": ["title", "items", "text"],
}


@router.callback_query(F.data.startswith("edittext:"))
async def edittext_ask_slide(callback: CallbackQuery) -> None:
    generation_id = int(callback.data.split(":", 1)[1])
    generation = await models.get_generation(generation_id)

    if not generation or generation["user_tg_id"] != callback.from_user.id:
        await callback.answer("Карточка не найдена.", show_alert=True)
        return

    await callback.message.answer(
        f"Какой слайд изменить? (1–{generation['slide_count']})",
        reply_markup=slide_choice_kb(generation_id, generation["slide_count"], "editslide"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("editslide:"))
async def editslide_start(callback: CallbackQuery) -> None:
    _, generation_id_str, slide_number_str = callback.data.split(":")
    generation_id, slide_number = int(generation_id_str), int(slide_number_str)

    slide = await models.get_slide_by_number(generation_id, slide_number)
    if not slide:
        await callback.answer("Слайд не найден.", show_alert=True)
        return

    max_edits = await models.get_setting_int("max_slide_text_edits", 3)
    if slide["edits_used"] >= max_edits:
        await callback.answer(f"Достигнут лимит правок текста на слайде ({max_edits}).", show_alert=True)
        return

    field_keys = EDITABLE_FIELDS_BY_TYPE.get(slide["slide_type"], ["title"])
    fields = [(key, FIELD_LABELS[key]) for key in field_keys]
    await callback.message.answer(
        f"Что изменить на слайде {slide_number}?",
        reply_markup=slide_field_kb(generation_id, slide_number, fields),
    )
    await callback.answer()


def _format_current_field_value(cfg: dict, field: str) -> str:
    if field == "items":
        items = cfg.get("items") or []
        return "\n".join(items) if items else "(пусто)"
    value = cfg.get(field)
    return str(value) if value else "(пусто)"


@router.callback_query(F.data.startswith("editfield:"))
async def editfield_start(callback: CallbackQuery, state: FSMContext) -> None:
    _, generation_id_str, slide_number_str, field = callback.data.split(":")
    generation_id, slide_number = int(generation_id_str), int(slide_number_str)

    slide = await models.get_slide_by_number(generation_id, slide_number)
    if not slide:
        await callback.answer("Слайд не найден.", show_alert=True)
        return

    cfg = json.loads(slide["text_elements_json"])
    current_value = _format_current_field_value(cfg, field)
    prompt = "Пришли новые пункты - каждый с новой строки:" if field == "items" else "Пришли новый текст:"

    await state.update_data(generation_id=generation_id, slide_number=slide_number, edit_field=field)
    await state.set_state(EditStates.waiting_slide_text_edit)
    await callback.message.answer(
        f"Текущее значение «{FIELD_LABELS.get(field, field)}»:\n{current_value}\n\n{prompt}",
        reply_markup=cancel_kb(),
    )
    await callback.answer()


@router.message(EditStates.waiting_slide_text_edit)
async def editslide_apply(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    generation_id, slide_number, field = data["generation_id"], data["slide_number"], data["edit_field"]

    generation = await models.get_generation(generation_id)
    slide = await models.get_slide_by_number(generation_id, slide_number)
    if not generation or not slide:
        await message.answer("Слайд не найден.")
        await state.clear()
        return

    bg_bytes = slide_render.load_cached_bg(generation["output_dir"], slide_number)
    if bg_bytes is None:
        await message.answer("Не удалось найти сохранённый фон этого слайда. Перегенерируй карточку заново.")
        await state.clear()
        return

    cfg = json.loads(slide["text_elements_json"])
    if field == "items":
        cfg["items"] = [line.strip() for line in message.text.split("\n") if line.strip()]
    else:
        cfg[field] = message.text

    image = slide_render.render_from_bg(cfg, generation["input_file_path"], bg_bytes)
    ts = Path(generation["output_dir"]).name
    marketplaces_list = ["wb", "ozon"] if generation["marketplace"] == "both" else [generation["marketplace"]]
    paths = slide_render.save_final(image, generation["output_dir"], ts, slide_number, marketplaces_list)

    await models.update_slide(
        slide["id"], text_elements=cfg, output_file_wb=paths.get("wb"), output_file_ozon=paths.get("ozon")
    )
    await models.increment_slide_edits(slide["id"])

    path = paths.get("wb") or paths.get("ozon")
    await message.answer_photo(
        FSInputFile(path), caption=f"✅ «{FIELD_LABELS.get(field, field)}» на слайде {slide_number} обновлено."
    )
    await state.clear()


# ==================== Перегенерировать текст ====================
# Бесплатно (как и editfield) - общий с ним лимит max_slide_text_edits на слайд.
# В отличие от editfield (пользователь сам печатает новый текст), здесь LLM сама
# переписывает формулировку заново, сохраняя факты и тип полей слайда.

@router.callback_query(F.data.startswith("regentext:"))
async def regentext_ask_slide(callback: CallbackQuery) -> None:
    generation_id = int(callback.data.split(":", 1)[1])
    generation = await models.get_generation(generation_id)

    if not generation or generation["user_tg_id"] != callback.from_user.id:
        await callback.answer("Карточка не найдена.", show_alert=True)
        return

    await callback.message.answer(
        f"Какой слайд перегенерировать? (1–{generation['slide_count']}) или все сразу?",
        reply_markup=slide_choice_kb(generation_id, generation["slide_count"], "regentext_slide"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("regentext_slide:"))
async def regentext_slide_apply(callback: CallbackQuery) -> None:
    _, generation_id_str, target = callback.data.split(":")
    generation_id = int(generation_id_str)
    generation = await models.get_generation(generation_id)

    if not generation or generation["user_tg_id"] != callback.from_user.id:
        await callback.answer("Карточка не найдена.", show_alert=True)
        return

    await callback.answer("Перегенерирую текст...")

    all_slides = await models.list_slides(generation_id)
    targets = all_slides if target == "all" else [s for s in all_slides if s["slide_number"] == int(target)]

    max_edits = await models.get_setting_int("max_slide_text_edits", 3)
    ts = Path(generation["output_dir"]).name
    marketplaces_list = ["wb", "ozon"] if generation["marketplace"] == "both" else [generation["marketplace"]]

    updated_paths: list[str] = []
    skipped_limit = 0
    for slide in targets:
        if slide["edits_used"] >= max_edits:
            skipped_limit += 1
            continue

        bg_bytes = slide_render.load_cached_bg(generation["output_dir"], slide["slide_number"])
        if bg_bytes is None:
            continue

        cfg = json.loads(slide["text_elements_json"])
        try:
            new_content = await product_detect.regenerate_slide_content(
                generation["product_name"] or "товар",
                generation["product_category"] or "",
                slide["slide_type"],
                cfg,
            )
        except ProductDetectError as e:
            await callback.message.answer(f"Слайд {slide['slide_number']}: {e}")
            continue

        cfg.update(new_content)
        image = slide_render.render_from_bg(cfg, generation["input_file_path"], bg_bytes)
        paths = slide_render.save_final(image, generation["output_dir"], ts, slide["slide_number"], marketplaces_list)
        await models.update_slide(
            slide["id"], text_elements=cfg, output_file_wb=paths.get("wb"), output_file_ozon=paths.get("ozon")
        )
        await models.increment_slide_edits(slide["id"])
        updated_paths.append(paths.get("wb") or paths.get("ozon"))

    if skipped_limit:
        await callback.message.answer(
            f"⚠️ Для {skipped_limit} слайд(ов) достигнут лимит правок текста ({max_edits}) - пропущены."
        )

    if not updated_paths:
        if not skipped_limit:
            await callback.message.answer("Не удалось перегенерировать текст. Попробуй позже.")
        return

    if len(updated_paths) == 1:
        await callback.message.answer_photo(FSInputFile(updated_paths[0]), caption="✅ Текст перегенерирован")
    else:
        media = [
            InputMediaPhoto(media=FSInputFile(p), caption="✅ Текст перегенерирован" if i == 0 else None)
            for i, p in enumerate(updated_paths)
        ]
        await callback.message.answer_media_group(media=media)


# ==================== Изменить шрифт / цвет ====================
# Правки рендеринга (без обращений к внешним API) - как и правки текста, бесплатны
# и не тратят генерацию. Работают на кэшированном фоне слайда (load_cached_bg).

@router.callback_query(F.data.startswith("changefont:"))
async def changefont_ask_scope(callback: CallbackQuery) -> None:
    generation_id = int(callback.data.split(":", 1)[1])
    generation = await models.get_generation(generation_id)

    if not generation or generation["user_tg_id"] != callback.from_user.id:
        await callback.answer("Карточка не найдена.", show_alert=True)
        return

    await callback.message.answer(
        f"Для какого слайда изменить шрифт? (1–{generation['slide_count']}) или для всех сразу?",
        reply_markup=slide_choice_kb(generation_id, generation["slide_count"], "font_scope"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("font_scope:"))
async def font_scope_chosen(callback: CallbackQuery) -> None:
    _, generation_id_str, target = callback.data.split(":")
    await callback.message.answer("Выбери шрифт:", reply_markup=font_list_kb(int(generation_id_str), target))
    await callback.answer()


@router.callback_query(F.data.startswith("setfont:"))
async def setfont_apply(callback: CallbackQuery) -> None:
    _, generation_id_str, target, font_key = callback.data.split(":")
    await callback.answer("Применяю...")
    await _apply_style_change(
        callback.message, int(generation_id_str), target, callback.from_user.id, font_family_key=font_key
    )


@router.callback_query(F.data.startswith("changecolor:"))
async def changecolor_ask_scope(callback: CallbackQuery) -> None:
    generation_id = int(callback.data.split(":", 1)[1])
    generation = await models.get_generation(generation_id)

    if not generation or generation["user_tg_id"] != callback.from_user.id:
        await callback.answer("Карточка не найдена.", show_alert=True)
        return

    await callback.message.answer(
        f"Для какого слайда изменить цвет? (1–{generation['slide_count']}) или для всех сразу?",
        reply_markup=slide_choice_kb(generation_id, generation["slide_count"], "color_scope"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("color_scope:"))
async def color_scope_chosen(callback: CallbackQuery) -> None:
    _, generation_id_str, target = callback.data.split(":")
    await callback.message.answer("Выбери цвет:", reply_markup=color_list_kb(int(generation_id_str), target))
    await callback.answer()


@router.callback_query(F.data.startswith("setcolor:"))
async def setcolor_apply(callback: CallbackQuery) -> None:
    _, generation_id_str, target, font_key = callback.data.split(":")
    accent_hex = font_catalog.accent_for_font(font_key)
    await callback.answer("Применяю...")
    await _apply_style_change(
        callback.message, int(generation_id_str), target, callback.from_user.id, accent_color_hex=accent_hex
    )


@router.callback_query(F.data.startswith("setcolor_custom:"))
async def setcolor_custom_start(callback: CallbackQuery, state: FSMContext) -> None:
    _, generation_id_str, target = callback.data.split(":")
    await state.update_data(generation_id=int(generation_id_str), target=target)
    await state.set_state(EditStates.waiting_custom_color)
    await callback.message.answer(
        "Пришли цвет в формате HEX, например #2F6FED:", reply_markup=cancel_kb()
    )
    await callback.answer()


@router.message(EditStates.waiting_custom_color)
async def setcolor_custom_apply(message: Message, state: FSMContext) -> None:
    hex_value = (message.text or "").strip()
    if not font_catalog.is_valid_hex_color(hex_value):
        await message.answer(
            "Не похоже на HEX-цвет. Пришли в формате #RRGGBB, например #2F6FED, или нажми «Отмена».",
            reply_markup=cancel_kb(),
        )
        return

    data = await state.get_data()
    await state.clear()
    normalized = hex_value if hex_value.startswith("#") else f"#{hex_value}"
    await _apply_style_change(message, data["generation_id"], data["target"], message.from_user.id, accent_color_hex=normalized)


async def _apply_style_change(
    message: Message,
    generation_id: int,
    target: str,
    tg_id: int,
    font_family_key: str | None = None,
    accent_color_hex: str | None = None,
) -> None:
    """Перерисовывает один слайд или все слайды карточки с новым шрифтом/цветом (без вызовов AI)."""
    generation = await models.get_generation(generation_id)
    if not generation or generation["user_tg_id"] != tg_id:
        await message.answer("Карточка не найдена.")
        return

    all_slides = await models.list_slides(generation_id)
    targets = all_slides if target == "all" else [s for s in all_slides if s["slide_number"] == int(target)]

    ts = Path(generation["output_dir"]).name
    marketplaces_list = ["wb", "ozon"] if generation["marketplace"] == "both" else [generation["marketplace"]]

    updated_paths: list[str] = []
    for slide in targets:
        bg_bytes = slide_render.load_cached_bg(generation["output_dir"], slide["slide_number"])
        if bg_bytes is None:
            continue

        cfg = json.loads(slide["text_elements_json"])
        if font_family_key:
            cfg["font_family_key"] = font_family_key
        if accent_color_hex:
            cfg["accent_color_hex"] = accent_color_hex

        image = slide_render.render_from_bg(cfg, generation["input_file_path"], bg_bytes)
        paths = slide_render.save_final(image, generation["output_dir"], ts, slide["slide_number"], marketplaces_list)
        await models.update_slide(
            slide["id"], text_elements=cfg, output_file_wb=paths.get("wb"), output_file_ozon=paths.get("ozon")
        )
        updated_paths.append(paths.get("wb") or paths.get("ozon"))

    if not updated_paths:
        await message.answer("Не удалось применить изменения (не найден сохранённый фон слайда). Попробуй перегенерировать карточку.")
        return

    if len(updated_paths) == 1:
        await message.answer_photo(FSInputFile(updated_paths[0]), caption="✅ Готово")
    else:
        media = [
            InputMediaPhoto(media=FSInputFile(p), caption="✅ Готово" if i == 0 else None)
            for i, p in enumerate(updated_paths)
        ]
        await message.answer_media_group(media=media)


# ==================== Сохранить как шаблон дизайна ====================
# Шаблон хранит только шрифт/цвет/предпочитаемый стиль сцены (surface/lighting/mood) -
# НЕ количество слайдов и НЕ площадку, их продолжаем спрашивать при каждой генерации.

@router.callback_query(F.data.startswith("savetemplate:"))
async def savetemplate_start(callback: CallbackQuery, state: FSMContext) -> None:
    generation_id = int(callback.data.split(":", 1)[1])
    generation = await models.get_generation(generation_id)

    if not generation or generation["user_tg_id"] != callback.from_user.id:
        await callback.answer("Карточка не найдена.", show_alert=True)
        return

    slides = await models.list_slides(generation_id)
    if not slides:
        await callback.answer("В карточке нет слайдов.", show_alert=True)
        return

    await state.update_data(generation_id=generation_id)
    await state.set_state(EditStates.waiting_template_name)
    await callback.message.answer("Как назвать шаблон?", reply_markup=cancel_kb())
    await callback.answer()


@router.message(EditStates.waiting_template_name)
async def savetemplate_apply(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if not name:
        await message.answer("Название не может быть пустым. Пришли текст или нажми «Отмена».", reply_markup=cancel_kb())
        return

    data = await state.get_data()
    slides = await models.list_slides(data["generation_id"])
    cfg = json.loads(slides[0]["text_elements_json"])

    await models.create_design_template(
        message.from_user.id,
        name,
        cfg.get("font_family_key") or font_catalog.DEFAULT_FONT_KEY,
        cfg.get("accent_color_hex") or font_catalog.accent_for_font(font_catalog.DEFAULT_FONT_KEY),
        cfg.get("surface_description", ""),
        cfg.get("lighting", ""),
        cfg.get("mood", ""),
    )
    await message.answer(
        f"✅ Шаблон «{name}» сохранён. В следующий раз при генерации сможешь выбрать его вместо автоподбора стиля."
    )
    await state.clear()
