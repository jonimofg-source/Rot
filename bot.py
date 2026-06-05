"""
Точка входа — инициализация бота и запуск polling.

Запуск:
    BOT_TOKEN=<ваш_токен> python bot.py
или создайте файл .env на основе .env.example и установите переменную окружения.
"""
import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from config import BOT_TOKEN
from database.db import init_db
from handlers import main_menu, manage, raid, shop

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  [%(levelname)s]  %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def main() -> None:
    # 1. Создаём таблицы БД (при первом запуске)
    await init_db()
    logger.info("База данных инициализирована.")

    # 2. Создаём объект бота с HTML-разметкой по умолчанию
    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    # 3. Создаём диспетчер и регистрируем роутеры
    dp = Dispatcher()
    dp.include_router(main_menu.router)   # /start, /my, collect, top, back
    dp.include_router(shop.router)        # магазин
    dp.include_router(manage.router)      # управление ангаром
    dp.include_router(raid.router)        # налёты

    logger.info("Бот запущен. Ожидание сообщений...")
    # 4. Запускаем long-polling; передаём только нужные типы апдейтов
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
