"""
Рендеринг одного слайда: генерация фона + компоситинг + текст.

Фон каждого слайда кэшируется на диске (bg_slideN.png) отдельно от финального
JPEG с наложенным текстом. Это позволяет дёшево (без повторного вызова AI):
  - перерисовать слайд с новым текстом, сохранив тот же фон и товар
    ("Изменить текст на слайдах" из ТЗ, п.6.11);
  - перегенерировать только фон, наложив тот же текст заново
    ("Перегенерировать фон" из ТЗ, п.6.11).
"""
from __future__ import annotations

import io
import logging
import os

from PIL import Image

from services import compositing, image_gen, text_overlay
from services.image_gen import ProductSceneError

logger = logging.getLogger(__name__)


def bg_path(output_dir: str, slide_number: int) -> str:
    return os.path.join(output_dir, f"bg_slide{slide_number}.png")


def final_path(output_dir: str, timestamp: str, slide_number: int, marketplace: str) -> str:
    return os.path.join(output_dir, f"result_{timestamp}_slide{slide_number}_{marketplace}.jpg")


def render_from_bg(slide_config: dict, product_path: str, bg_bytes: bytes) -> Image.Image:
    """
    Собирает финальный кадр (без обращений к внешним API) и накладывает текст.

    scene_mode="kontext"    - bg_bytes уже содержит товар, перерисованный нейросетью
                               в новой сцене/ракурсе (см. image_gen.generate_product_scene) -
                               просто вписываем его в холст, повторно вставлять товар не нужно.
    scene_mode="graphic"    - слайд без товара вообще (has_product=False, см.
                               category_presets.py) - bg_bytes уже готовый графический
                               фон под текст/бейджи, товар не вставляется.
    scene_mode="photo"      - как "composite", но вместо основного фото товара
                               используется другое реальное фото с ракурса, который
                               прислал пользователь (slide_config["product_photo_path"]).
    scene_mode="composite" (по умолчанию) - bg_bytes это ЧИСТЫЙ фон, товар (основное
                               настоящее фото) вставляется поверх через compositing.composite_slide.
    """
    if slide_config.get("scene_mode") in ("kontext", "graphic"):
        canvas = compositing.prepare_background(bg_bytes)
    else:
        actual_product_path = slide_config.get("product_photo_path") or product_path
        canvas = compositing.composite_slide(
            background_bytes=bg_bytes,
            product_png_path=actual_product_path,
            placement=slide_config["product_placement"],
            product_scale=slide_config["product_scale"],
            vertical_bias=slide_config["vertical_bias"],
            opacity=slide_config.get("opacity", 1.0),
            material=slide_config.get("material", ""),
        )
    return text_overlay.apply_text_overlay(canvas, slide_config, color_scheme=slide_config.get("color_scheme", ""))


async def generate_and_render(slide_config: dict, product_path: str, output_dir: str) -> tuple[Image.Image, bytes, str]:
    """
    Генерирует сцену для слайда (HF/Replicate), рендерит его, кэширует результат на диске.

    Если у слайда scene_mode="kontext" (перерисовка ракурса), но Kontext не смог
    отработать (недоступен провайдер, лицензия не принята и т.п.) - откатываемся
    на безопасный режим "composite" (обычный фон + настоящее фото товара) прямо
    для этого слайда, вместо того чтобы обрушивать всю генерацию карточки.
    slide_config мутируется на месте, чтобы дальнейшие правки/перегенерации этого
    слайда (см. handlers/user.py) знали актуальный режим.
    """
    if slide_config.get("scene_mode") == "kontext":
        try:
            bg_bytes, source = await image_gen.generate_product_scene(
                product_path, slide_config["angle_prompt"]
            )
        except ProductSceneError as e:
            logger.warning(
                "Слайд %s: Kontext не смог перерисовать ракурс, откатываюсь на обычный фон: %s",
                slide_config.get("slide_number"), e,
            )
            slide_config["scene_mode"] = "composite"
            bg_bytes, source = await image_gen.generate_background(slide_config["background_prompt"])
    else:
        bg_bytes, source = await image_gen.generate_background(slide_config["background_prompt"])

    image = render_from_bg(slide_config, product_path, bg_bytes)

    os.makedirs(output_dir, exist_ok=True)
    with open(bg_path(output_dir, slide_config["slide_number"]), "wb") as f:
        f.write(bg_bytes)

    return image, bg_bytes, source


def load_cached_bg(output_dir: str, slide_number: int) -> bytes | None:
    path = bg_path(output_dir, slide_number)
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as f:
        return f.read()


def save_final(image: Image.Image, output_dir: str, timestamp: str, slide_number: int, marketplaces: list[str]) -> dict[str, str]:
    """Сохраняет один и тот же результат под именами для каждой выбранной площадки (WB/Ozon)."""
    paths: dict[str, str] = {}
    buf = io.BytesIO()
    image.convert("RGB").save(buf, format="JPEG", quality=95)
    data = buf.getvalue()

    for mp in marketplaces:
        path = final_path(output_dir, timestamp, slide_number, mp)
        os.makedirs(output_dir, exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        paths[mp] = path

    return paths
