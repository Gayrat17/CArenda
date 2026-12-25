import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from django.conf import settings
from django.core.management.base import BaseCommand

from apps.bot.handlers import router
from apps.bot.services import send_scheduled_reminders
from apps.users.models import UserSetting

logger = logging.getLogger(__name__)


def get_fsm_storage():
    """Uses persistent RedisStorage when Redis is online, falling back to MemoryStorage."""
    if getattr(settings, "REDIS_ONLINE", False):
        try:
            from aiogram.fsm.storage.redis import RedisStorage

            redis_url = getattr(settings, "REDIS_URL", "redis://127.0.0.1:6379/0")
            storage = RedisStorage.from_url(redis_url)
            logger.info("Bot FSM storage initialized with RedisStorage (%s).", redis_url)
            return storage
        except Exception as e:
            logger.warning(
                "Failed to initialize RedisStorage (%s), falling back to MemoryStorage.",
                e,
                exc_info=True,
            )
    return MemoryStorage()


async def ensure_bot_profile_photo(bot: Bot):
    """Sets official Carenda logo as the Telegram bot profile avatar if available."""
    import os

    from aiogram.types import FSInputFile, InputProfilePhotoStatic

    logo_path = os.path.join(settings.BASE_DIR, "apps", "bot", "assets", "logo.jpg")
    if os.path.exists(logo_path):
        try:
            photo = FSInputFile(logo_path)
            await bot.set_my_profile_photo(photo=InputProfilePhotoStatic(photo=photo))
            logger.info("Bot profile photo successfully synchronized from %s", logo_path)
        except Exception as e:
            logger.debug(
                "Bot profile photo update skipped or already current: %s", e, exc_info=True
            )


REMINDER_TZ = "Asia/Tashkent"


def schedule_reminders(scheduler, bot: Bot) -> None:
    """
    Registers the hourly reminders, plus a run at the start for the hours when the bot was off.
    Both are safe to repeat: whoever has had today's reminders is skipped.
    """
    job_options = {
        "args": [bot],
        "replace_existing": True,
        "misfire_grace_time": 3600,  # a sleeping laptop, a busy loop: until the next run
        "coalesce": True,
        "max_instances": 1,
    }
    scheduler.add_job(
        send_scheduled_reminders,
        trigger="cron",
        hour=f"{UserSetting.FIRST_HOUR}-{UserSetting.LAST_HOUR}",
        minute=0,
        id="hourly_reminders",
        **job_options,
    )
    scheduler.add_job(
        send_scheduled_reminders,
        trigger="date",
        run_date=datetime.now(ZoneInfo(REMINDER_TZ)),
        id="reminders_at_start",
        **job_options,
    )


async def main():
    logging.basicConfig(level=logging.INFO)

    bot_token = getattr(settings, "TELEGRAM_BOT_TOKEN", None)
    if not bot_token or bot_token == "dev_bot_token_123456":
        logger.warning(
            "TELEGRAM_BOT_TOKEN is using the dev fallback token. "
            "Ensure BOT_TOKEN is configured in .env for production."
        )

    bot = Bot(token=bot_token)
    dp = Dispatcher(storage=get_fsm_storage())
    dp.include_router(router)

    try:
        await bot.delete_webhook(drop_pending_updates=False)
    except Exception as e:
        logger.warning("Could not delete webhook before polling: %s", e, exc_info=True)

    # Synchronize bot profile avatar (logo)
    await ensure_bot_profile_photo(bot)

    scheduler = AsyncIOScheduler(timezone=REMINDER_TZ)
    schedule_reminders(scheduler, bot)
    scheduler.start()
    logger.info("APScheduler started: payment reminders every hour, Asia/Tashkent.")

    try:
        logger.info("Starting Telegram Bot long-polling...")
        await dp.start_polling(bot)
    finally:
        scheduler.shutdown()
        await bot.session.close()


class Command(BaseCommand):
    help = "Starts the Carenda Aiogram 3 Telegram Bot and the APScheduler of the reminders."

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS("Launching Carenda Telegram Bot..."))
        try:
            asyncio.run(main())
        except (KeyboardInterrupt, SystemExit):
            self.stdout.write(self.style.WARNING("Carenda Bot stopped gracefully."))
