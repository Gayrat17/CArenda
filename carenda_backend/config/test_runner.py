from unittest import mock

from django.test.runner import DiscoverRunner


class OfflineTelegramTestRunner(DiscoverRunner):
    """Runs the suite with every aiogram HTTP request failing fast, so tests never
    reach api.telegram.org with the real BOT_TOKEN or message real Telegram users."""

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        from aiogram.client.session.aiohttp import AiohttpSession
        from aiogram.exceptions import TelegramNetworkError

        async def _offline_request(session, bot, method, timeout=None):
            raise TelegramNetworkError(
                method=method, message="Telegram API is disabled during tests"
            )

        self._telegram_patch = mock.patch.object(AiohttpSession, "make_request", _offline_request)
        self._telegram_patch.start()

    def teardown_test_environment(self, **kwargs):
        self._telegram_patch.stop()
        super().teardown_test_environment(**kwargs)
