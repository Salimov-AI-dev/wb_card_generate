"""Загрузка конфигурации бота из переменных окружения (.env)."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent

# === Telegram ===
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
BOT_USERNAME = os.getenv("BOT_USERNAME", "")
ADMIN_CONTACT_USERNAME = os.getenv("ADMIN_CONTACT_USERNAME", "admin")

# === API-ключи ===
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
HF_API_KEY = os.getenv("HF_API_KEY", "")
REPLICATE_API_TOKEN = os.getenv("REPLICATE_API_TOKEN", "")

# === Администраторы ===
ADMIN_TG_IDS = {
    int(x) for x in os.getenv("ADMIN_TG_IDS", "").replace(" ", "").split(",") if x.isdigit()
}

# === Прокси ===
# Используется и для aiogram (соединение с Telegram), и для httpx-запросов
# к OpenRouter/Hugging Face/Replicate. Рекомендуемые схемы: socks5://, socks4://,
# http:// (работают везде). socks5h:// и https:// работают только для httpx-части
# (внешние API) - для Telegram socks5h автоматически понижается до socks5,
# а https для Telegram не поддерживается вовсе (ограничение aiohttp_socks).
# См. подробности в .env.example и utils/http_client.py. Пусто - прокси не используется.
PROXY_URL = os.getenv("PROXY_URL", "").strip() or None

if PROXY_URL:
    # huggingface_hub (services/image_gen.py) создаёт свой httpx-клиент и не принимает
    # прокси параметром напрямую - он читает стандартные переменные окружения
    # (httpx trust_env=True по умолчанию). Проставляем их здесь один раз, чтобы прокси
    # применялся одинаково везде, включая такие "непрозрачные" сторонние клиенты.
    os.environ.setdefault("HTTP_PROXY", PROXY_URL)
    os.environ.setdefault("HTTPS_PROXY", PROXY_URL)
    os.environ.setdefault("ALL_PROXY", PROXY_URL)

# === Пути ===
DATABASE_PATH = os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "bot.db"))
MEDIA_PATH = os.getenv("MEDIA_PATH", str(BASE_DIR / "media"))
FONTS_PATH = os.getenv("FONTS_PATH", str(BASE_DIR / "fonts"))
UPLOADS_PATH = os.getenv("UPLOADS_PATH", str(BASE_DIR / "data" / "uploads"))
RESULTS_PATH = os.getenv("RESULTS_PATH", str(BASE_DIR / "data" / "results"))
ERRORS_LOG_PATH = os.getenv("ERRORS_LOG_PATH", str(Path(DATABASE_PATH).parent / "errors.log"))

# === OpenRouter: fallback-цепочка моделей для анализа товара + SEO ===
# ВАЖНО: id моделей в OpenRouter меняются ПОСТОЯННО - старые снимаются с публикации
# и запрос на них возвращает 404 Not Found (это не баг, а естественное устаревание
# захардкоженных id). Если в логах видишь "404 Not Found" на openrouter.ai для
# одной из моделей ниже - значит именно она устарела, зайди на
# https://openrouter.ai/models (можно отфильтровать по "input modalities: image",
# нужна поддержка vision, т.к. в запрос передаётся фото товара как base64) и
# замени её на актуальный id.
#
# Ниже - флагманские (не "мини/flash") модели каждого провайдера: точнее следуют
# формату JSON и лучше разбирают детали на фото (материал, стиль, ракурс), чем
# младшие модели, но дороже и чуть медленнее за запрос. Если это не критично
# для бюджета - можно вернуть младшие модели (gemini-3.5-flash, gpt-chat-latest
# и т.п.), фоллбэк-логика от этого не зависит.
OPENROUTER_MODELS = [
    "google/gemini-3.5-pro",
    "openai/gpt-5.6-sol",
    "anthropic/claude-sonnet-5",
]
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_TEMPERATURE = 0.3
OPENROUTER_MAX_TOKENS = 4096
OPENROUTER_TIMEOUT = 60
OPENROUTER_MAX_JSON_RETRIES = 2

# === Hugging Face: генерация фонов и перерисовка ракурса товара ===
# ВАЖНО: старый прямой endpoint "https://api-inference.huggingface.co/models/..."
# отключён - Hugging Face полностью перевёл serverless-инференс на новую систему
# "Inference Providers" (маршрутизация через router.huggingface.co к разным
# провайдерам: together, nscale, fal-ai и т.д., с автовыбором доступного).
# Из-за этого используем официальный клиент huggingface_hub (services/image_gen.py),
# а не голый httpx-запрос по старому URL - он сам находит провайдера, у которого
# сейчас "тёплая" (доступная) модель, и приводит запрос/ответ к единому формату.
#
# FLUX.1-dev даёт заметно более качественную, "связную" картинку, чем schnell,
# но: (1) это gated-модель - на huggingface.co нужно один раз зайти на страницу
# https://huggingface.co/black-forest-labs/FLUX.1-dev тем же аккаунтом, к которому
# привязан HF_API_KEY, и принять лицензию (иначе будет 403 Forbidden); (2) она
# медленнее и дороже schnell за генерацию. Если это неважно - можно вернуть
# "black-forest-labs/FLUX.1-schnell" (Apache-2.0, без гейта, быстрее и дешевле).
HF_MODEL = "black-forest-labs/FLUX.1-dev"
HF_PROVIDER = "auto"
HF_IMAGE_WIDTH = 1024
HF_IMAGE_HEIGHT = 1365
HF_NUM_INFERENCE_STEPS = 28  # у FLUX.1-dev (в отличие от schnell) больше шагов = заметно лучше качество
HF_GUIDANCE_SCALE = 3.5
HF_TIMEOUT = 120

# === Kontext: перерисовка товара под новым ракурсом/сценой (см. slide_builder.py) ===
# FLUX.1-Kontext-dev - модель для редактирования изображений по текстовой инструкции
# с сохранением исходного объекта. Используется НЕ для главного (hero) слайда
# (там всегда вставляется настоящее фото товара 1:1 - это подстраховка на случай,
# если нейросеть исказит лого/надписи), а для дополнительных слайдов, чтобы
# показать товар на разном фоне/ракурсе, а не одну и ту же вклеенную фотографию.
# Тоже gated-модель - прими лицензию на
# https://huggingface.co/black-forest-labs/FLUX.1-Kontext-dev тем же HF-аккаунтом.
# ENABLE_PRODUCT_ANGLE_VARIATION=0 в .env полностью отключает эту фичу и
# возвращает старое поведение (одна и та же фотография на всех слайдах).
KONTEXT_MODEL = "black-forest-labs/FLUX.1-Kontext-dev"
KONTEXT_REPLICATE_MODEL = "black-forest-labs/flux-kontext-dev"
KONTEXT_GUIDANCE_SCALE = 2.5
KONTEXT_TIMEOUT = 120
ENABLE_PRODUCT_ANGLE_VARIATION = os.getenv("ENABLE_PRODUCT_ANGLE_VARIATION", "1").strip() != "0"

# === Replicate: fallback для генерации фонов и перерисовки ракурса ===
# Эндпоинт и формат запроса верны (см. https://replicate.com/docs/reference/http).
# Если в логах видишь "402 Payment Required" или частые "429 Too Many Requests" -
# это НЕ баг кода, а означает, что к аккаунту Replicate не привязан способ оплаты:
# Replicate требует карту на файле даже для небольшого pay-as-you-go использования
# и резко режет rate-limit аккаунтам без неё. Добавь способ оплаты на
# https://replicate.com/account/billing.
REPLICATE_MODEL = "black-forest-labs/flux-dev"
REPLICATE_TIMEOUT = 120

# Максимум одновременных запросов на генерацию фона/ракурса (rate-limit HF/Replicate)
IMAGE_GEN_CONCURRENCY = 3

# === Размеры финальных изображений ===
CANVAS_WIDTH = 900
CANVAS_HEIGHT = 1200
OZON_THUMB_SIZE = 200
JPEG_QUALITY = 95

# === Лимиты слайдов ===
MIN_SLIDES = 1
MAX_SLIDES = 10
SLIDES_PER_GENERATION = 5  # 1 генерация = карточка до 5 слайдов

# === Хранение файлов ===
FILE_RETENTION_DAYS = 7
