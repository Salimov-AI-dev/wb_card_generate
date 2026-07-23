"""Вспомогательные утилиты: валидация файлов, JSON-парсинг, очистка, форматирование."""
from __future__ import annotations

import base64
import json
import logging
import re
import time
from pathlib import Path

from PIL import Image

logger = logging.getLogger(__name__)

MAX_PNG_SIZE_BYTES = 10 * 1024 * 1024


def validate_png(file_path: str) -> tuple[bool, str | None]:
    """Проверяет, что файл — PNG с альфа-каналом и размером < 10 МБ."""
    path = Path(file_path)
    if not path.exists():
        return False, "Файл не найден."

    if path.stat().st_size > MAX_PNG_SIZE_BYTES:
        return False, "Файл слишком большой (максимум 10 МБ)."

    try:
        with Image.open(path) as img:
            if img.format != "PNG":
                return False, "Нужен файл в формате PNG."
            if img.mode not in ("RGBA", "LA") and "transparency" not in img.info:
                return (
                    False,
                    "Нужен PNG с прозрачным фоном. Убери фон бесплатно на remove.bg и пришли заново.",
                )
            if img.mode in ("RGBA", "LA"):
                alpha = img.convert("RGBA").split()[-1]
                if alpha.getextrema() == (255, 255):
                    return (
                        False,
                        "Нужен PNG с прозрачным фоном. Убери фон бесплатно на remove.bg и пришли заново.",
                    )
    except Exception as e:
        logger.error("Ошибка валидации PNG %s: %s", file_path, e)
        return False, "Не удалось прочитать изображение. Попробуй другой файл."

    return True, None


def image_to_base64(file_path: str) -> str:
    with open(file_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def extract_json_from_text(text: str) -> dict:
    """Извлекает JSON из ответа модели, даже если он обёрнут в markdown code-fence."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("В ответе модели не найден JSON-объект.")

    json_str = text[start : end + 1]
    return json.loads(json_str)


def truncate_by_word(text: str, max_len: int) -> str:
    """Обрезает текст до max_len символов по границе слова."""
    if not text or len(text) <= max_len:
        return text
    truncated = text[:max_len]
    last_space = truncated.rfind(" ")
    if last_space > 0:
        truncated = truncated[:last_space]
    return truncated.rstrip(" ,.;:-")


def cleanup_old_files(directory: str, days: int) -> int:
    """Удаляет файлы старше `days` дней в директории (рекурсивно). Возвращает число удалённых файлов."""
    root = Path(directory)
    if not root.exists():
        return 0

    cutoff = time.time() - days * 86400
    removed = 0
    for path in root.rglob("*"):
        if path.is_file() and path.stat().st_mtime < cutoff:
            try:
                path.unlink()
                removed += 1
            except OSError as e:
                logger.warning("Не удалось удалить файл %s: %s", path, e)
    return removed


def timestamp() -> str:
    return time.strftime("%Y%m%d_%H%M%S")


def is_effectively_unlimited(user: dict) -> bool:
    """Админы всегда безлимитны, независимо от users.is_unlimited/unlimited_until."""
    return bool(user.get("is_admin")) or bool(user.get("is_unlimited"))


def marketplace_label(marketplace: str) -> str:
    return {"wb": "Wildberries", "ozon": "Ozon", "both": "Wildberries + Ozon"}.get(
        marketplace, marketplace
    )
