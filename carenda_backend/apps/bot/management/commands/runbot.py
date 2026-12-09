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
from apps.bot.services import send_daily_overdue_notifications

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


DAILY_ALERT_TZ = "Asia/Tashkent"
DAILY_ALERT_HOUR = 9
# Fire a run that was missed (sleeping laptop, busy loop, restart) up to 3 hours late.
DAILY_ALERT_MISFIRE_GRACE = 3 * 3600


def schedule_daily_alerts(scheduler, bot: Bot, now: datetime | None = None) -> None:
    """Registers the daily 09:00 alert job, plus a one-off catch-up run when started later.

    The catch-up is safe to run repeatedly: notifications are claimed per day
    (``last_notified_date`` / ``last_overdue_alert_date``), so nothing is sent twice.
    """
    tz = ZoneInfo(DAILY_ALERT_TZ)
    now = (now or datetime.now(tz)).astimezone(tz)
    job_options = {
        "args": [bot],
        "replace_existing": True,
        "misfire_grace_time": DAILY_ALERT_MISFIRE_GRACE,
        "coalesce": True,
        "max_instances": 1,
    }
    scheduler.add_job(
        send_daily_overdue_notifications,
        trigger="cron",
        hour=DAILY_ALERT_HOUR,
        minute=0,
        id="daily_overdue_alerts",
        **job_options,
    )
    if now.hour >= DAILY_ALERT_HOUR:
        scheduler.add_job(
            send_daily_overdue_notifications,
            trigger="date",
            run_date=now,
            id="daily_overdue_alerts_catchup",
            **job_options,
        )
        logger.info("Started after %02d:00; running today's alerts now.", DAILY_ALERT_HOUR)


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

    # Initialize APScheduler for daily 09:00 alerts in Tashkent timezone
    scheduler = AsyncIOScheduler(timezone=DAILY_ALERT_TZ)
    schedule_daily_alerts(scheduler, bot)
    scheduler.start()
    logger.info("APScheduler started: Daily overdue alerts scheduled at 09:00 Asia/Tashkent.")

    try:
        logger.info("Starting Telegram Bot long-polling...")
        await dp.start_polling(bot)
    finally:
        scheduler.shutdown()
        await bot.session.close()


class Command(BaseCommand):
    help = "Starts the Carenda Aiogram 3 Telegram Bot and the daily APScheduler."

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS("Launching Carenda Telegram Bot..."))
        try:
            asyncio.run(main())
        except (KeyboardInterrupt, SystemExit):
            self.stdout.write(self.style.WARNING("Carenda Bot stopped gracefully."))
