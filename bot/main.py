import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from .config import load_config
from .db import Database
from .handlers import admin, user
from .utils import setup_logging


async def main():
    cfg = load_config()
    setup_logging()
    db = Database(cfg.database_url)
    await db.init()

    bot = Bot(cfg.token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.workflow_data.update(db=db, cfg=cfg)
    dp.include_router(admin.router)  # первым: у него приоритет (FSM)
    dp.include_router(user.router)

    await bot.set_my_commands([
        BotCommand(command="start", description="Инструкция"),
        BotCommand(command="fof", description="/fof ссылка цена"),
    ])
    logging.getLogger(__name__).info("Bot started")
    try:
        await dp.start_polling(bot)
    finally:
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
