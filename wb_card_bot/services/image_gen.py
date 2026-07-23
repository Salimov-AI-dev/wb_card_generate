"""
Генерация изображений: Hugging Face (основной источник) -> Replicate (fallback).

Два независимых сценария:
- generate_background()      - обычный текстовый промпт -> фон (FLUX.1-dev).
- generate_product_scene()   - реальное фото товара + промпт -> новая сцена/ракурс
                                с этим же товаром (FLUX.1-Kontext-dev, image-to-image).
"""
from __future__ import annotations

import asyncio
import base64
import io
import logging

from huggingface_hub import AsyncInferenceClient, ImageToImageTargetSize
from PIL import Image

import config
from services import compositing
from utils.http_client import new_client

logger = logging.getLogger(__name__)

_semaphore: asyncio.Semaphore | None = None
_hf_client: AsyncInferenceClient | None = None


class ImageGenError(Exception):
    """Ни HF, ни Replicate не смогли сгенерировать фон."""


class ProductSceneError(Exception):
    """Ни HF, ни Replicate не смогли перерисовать ракурс товара (Kontext)."""


def _get_semaphore() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(config.IMAGE_GEN_CONCURRENCY)
    return _semaphore


def _get_hf_client() -> AsyncInferenceClient:
    global _hf_client
    if _hf_client is None:
        # provider="auto" - клиент сам находит провайдера (together/nscale/fal-ai/...),
        # у которого модель сейчас доступна, вместо жёстко прибитого к коду endpoint'а.
        _hf_client = AsyncInferenceClient(
            token=config.HF_API_KEY, provider=config.HF_PROVIDER, timeout=config.HF_TIMEOUT
        )
    return _hf_client


# ==================== Генерация фона по тексту ====================

async def _generate_via_huggingface(prompt: str) -> bytes:
    client = _get_hf_client()
    image = await client.text_to_image(
        prompt,
        model=config.HF_MODEL,
        width=config.HF_IMAGE_WIDTH,
        height=config.HF_IMAGE_HEIGHT,
        num_inference_steps=config.HF_NUM_INFERENCE_STEPS,
        guidance_scale=config.HF_GUIDANCE_SCALE,
    )
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


async def _generate_via_replicate(prompt: str) -> bytes:
    payload = {
        "input": {
            "prompt": prompt,
            "aspect_ratio": "3:4",
            "num_inference_steps": 4,
            "output_format": "png",
        }
    }
    return await _replicate_predict(config.REPLICATE_MODEL, payload, config.REPLICATE_TIMEOUT)


async def generate_background(prompt: str) -> tuple[bytes, str]:
    """Генерирует один фон. Возвращает (байты_изображения, источник)."""
    async with _get_semaphore():
        try:
            image_bytes = await asyncio.wait_for(
                _generate_via_huggingface(prompt), timeout=config.HF_TIMEOUT
            )
            return image_bytes, "huggingface"
        except Exception as e:
            logger.warning("Hugging Face не смог сгенерировать фон, пробуем Replicate: %s", e)

        try:
            image_bytes = await asyncio.wait_for(
                _generate_via_replicate(prompt), timeout=config.REPLICATE_TIMEOUT
            )
            return image_bytes, "replicate"
        except Exception as e:
            logger.error("Replicate тоже не смог сгенерировать фон: %s", e)
            raise ImageGenError(
                "Генерация фона временно недоступна. Генерация НЕ списана."
            ) from e


async def generate_backgrounds_for_slides(prompts: list[str]) -> list[tuple[bytes, str]]:
    """Параллельно генерирует фоны для всех слайдов (не более IMAGE_GEN_CONCURRENCY одновременно)."""
    tasks = [generate_background(prompt) for prompt in prompts]
    return await asyncio.gather(*tasks)


# ==================== Перерисовка ракурса товара (Kontext, image-to-image) ====================

def _prepare_reference_image(product_png_path: str) -> bytes:
    """Кладёт настоящее фото товара на нейтральный фон - референс для Kontext."""
    product = compositing.load_product(product_png_path)
    canvas_size = (config.HF_IMAGE_WIDTH, config.HF_IMAGE_HEIGHT)
    scaled = compositing._scale_product(product, canvas_size, product_scale=0.72, max_width_ratio=0.85)

    canvas = Image.new("RGB", canvas_size, (235, 235, 235))
    x = (canvas_size[0] - scaled.width) // 2
    y = (canvas_size[1] - scaled.height) // 2
    canvas.paste(scaled, (x, y), scaled)

    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()


async def _generate_scene_via_huggingface(reference_bytes: bytes, prompt: str) -> bytes:
    client = _get_hf_client()
    image = await client.image_to_image(
        reference_bytes,
        prompt=prompt,
        model=config.KONTEXT_MODEL,
        guidance_scale=config.KONTEXT_GUIDANCE_SCALE,
        target_size=ImageToImageTargetSize(width=config.HF_IMAGE_WIDTH, height=config.HF_IMAGE_HEIGHT),
    )
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


async def _generate_scene_via_replicate(reference_bytes: bytes, prompt: str) -> bytes:
    reference_b64 = base64.b64encode(reference_bytes).decode("ascii")
    payload = {
        "input": {
            "prompt": prompt,
            "input_image": f"data:image/png;base64,{reference_b64}",
            "aspect_ratio": "3:4",
            "output_format": "png",
            "guidance": config.KONTEXT_GUIDANCE_SCALE,
        }
    }
    return await _replicate_predict(config.KONTEXT_REPLICATE_MODEL, payload, config.KONTEXT_TIMEOUT)


async def generate_product_scene(product_png_path: str, prompt: str) -> tuple[bytes, str]:
    """
    Перерисовывает товар в новой сцене/ракурсе (HF Kontext -> Replicate fallback).
    Возвращает (байты_готовой_сцены_с_товаром, источник).

    Бросает ProductSceneError, если не получилось ни на одном из источников -
    вызывающий код (services/slide_render.py) должен в этом случае откатиться на
    обычный композитинг настоящего фото, а НЕ прерывать генерацию всей карточки.
    """
    reference_bytes = _prepare_reference_image(product_png_path)

    async with _get_semaphore():
        try:
            image_bytes = await asyncio.wait_for(
                _generate_scene_via_huggingface(reference_bytes, prompt), timeout=config.KONTEXT_TIMEOUT
            )
            return image_bytes, "huggingface"
        except Exception as e:
            logger.warning("Kontext (HF) не смог перерисовать ракурс товара, пробуем Replicate: %s", e)

        try:
            image_bytes = await asyncio.wait_for(
                _generate_scene_via_replicate(reference_bytes, prompt), timeout=config.KONTEXT_TIMEOUT
            )
            return image_bytes, "replicate"
        except Exception as e:
            logger.warning("Replicate тоже не смог перерисовать ракурс товара: %s", e)
            raise ProductSceneError("Не удалось перерисовать ракурс товара") from e


# ==================== Общий helper для Replicate ====================

async def _replicate_predict(model: str, payload: dict, timeout: float) -> bytes:
    """Создаёт prediction на Replicate (shorthand-эндпоинт owner/model) и дожидается результата."""
    headers = {
        "Authorization": f"Token {config.REPLICATE_API_TOKEN}",
        "Content-Type": "application/json",
        "Prefer": "wait=60",
    }
    url = f"https://api.replicate.com/v1/models/{model}/predictions"

    async with new_client(timeout) as client:
        response = await client.post(url, headers=headers, json=payload)
        response.raise_for_status()
        prediction = response.json()

        # Если синхронный "wait" не успел - опрашиваем статус до готовности
        get_url = prediction.get("urls", {}).get("get")
        elapsed = 0
        poll_interval = 2
        while prediction.get("status") not in ("succeeded", "failed", "canceled"):
            if elapsed >= timeout or not get_url:
                raise TimeoutError(f"Replicate ({model}): превышено время ожидания генерации.")
            await asyncio.sleep(poll_interval)
            elapsed += poll_interval
            poll_resp = await client.get(get_url, headers=headers)
            poll_resp.raise_for_status()
            prediction = poll_resp.json()

        if prediction.get("status") != "succeeded":
            raise RuntimeError(f"Replicate ({model}): генерация завершилась со статусом {prediction.get('status')}")

        output = prediction.get("output")
        image_url = output[0] if isinstance(output, list) else output
        if not image_url:
            raise RuntimeError(f"Replicate ({model}): пустой результат генерации.")

        img_resp = await client.get(image_url)
        img_resp.raise_for_status()
        return img_resp.content
