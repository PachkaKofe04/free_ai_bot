import asyncio

from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties

from bot import router
from config import get_settings
from storage import init_db
from utils import get_logger

log = get_logger(__name__)


async def main() -> None:
    settings = get_settings()

    await init_db()
    log.info("База данных инициализирована")

    bot = Bot(
        token=settings.telegram_bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    dp = Dispatcher()
    dp.include_router(router)

    log.info("Бот запущен, начинаем polling")
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        log.info("Бот остановлен вручную")
