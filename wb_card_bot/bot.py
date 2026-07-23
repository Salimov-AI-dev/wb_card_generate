"""Точка входа: инициализация БД, регистрация хендлеров, запуск polling."""
from __future__ import annotations

import asyncio
import logging
import signal
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession

import config
from database.db import close_db, init_db
from handlers import admin, payment, referral, start, user
from utils.helpers import cleanup_old_files
from utils.http_client import proxy_url_for_aiogram
from utils.middlewares import BotActiveMiddleware


def setup_logging() -> None:
    Path(config.ERRORS_LOG_PATH).parent.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(logging.INFO)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    root.addHandler(console_handler)

    file_handler = logging.FileHandler(config.ERRORS_LOG_PATH, encoding="utf-8")
    file_handler.setLevel(logging.ERROR)
    file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    root.addHandler(file_handler)


async def main() -> None:
    setup_logging()
    logger = logging.getLogger(__name__)

    if not config.BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN не задан. Проверь файл .env.")

    await init_db()

    removed = cleanup_old_files(config.UPLOADS_PATH, config.FILE_RETENTION_DAYS)
    removed += cleanup_old_files(config.RESULTS_PATH, config.FILE_RETENTION_DAYS)
    if removed:
        logger.info("Очистка старых файлов: удалено %d файлов.", removed)

    # Без parse_mode: все сообщения отправляются как обычный текст (без HTML/Markdown),
    # т.к. SEO-тексты приходят от LLM и могут случайно содержать символы,
    # которые сломали бы разметку (например "<" или "*").
    session = None
    if config.PROXY_URL:
        if config.PROXY_URL.startswith("https://"):
            logger.warning(
                "PROXY_URL со схемой https:// не поддерживается для соединения с Telegram "
                "(aiogram/aiohttp_socks понимает только socks5, socks4, http). "
                "Используй socks5, если провайдер прокси даёт только https - подключение к Telegram скорее всего не заработает."
            )
        aiogram_proxy = proxy_url_for_aiogram(config.PROXY_URL)
        session = AiohttpSession(proxy=aiogram_proxy)
        logger.info("Используется прокси для соединения с Telegram.")
    bot = Bot(token=config.BOT_TOKEN, session=session)
    dp = Dispatcher()

    dp.message.middleware(BotActiveMiddleware())
    dp.callback_query.middleware(BotActiveMiddleware())

    dp.include_router(admin.router)
    dp.include_router(start.router)
    dp.include_router(payment.router)
    dp.include_router(referral.router)
    dp.include_router(user.router)

    stop_event = asyncio.Event()

    def _handle_stop(*_args) -> None:
        logger.info("Получен сигнал остановки, завершаю работу...")
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, _handle_stop)
        except NotImplementedError:
            # Windows не поддерживает add_signal_handler для части сигналов
            signal.signal(sig, lambda *_: _handle_stop())

    try:
        logger.info("Бот запущен.")
        polling_task = asyncio.create_task(dp.start_polling(bot))
        stop_task = asyncio.create_task(stop_event.wait())

        done, pending = await asyncio.wait({polling_task, stop_task}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
    finally:
        await bot.session.close()
        await close_db()
        logger.info("Бот остановлен.")


if __name__ == "__main__":
    asyncio.run(main())
