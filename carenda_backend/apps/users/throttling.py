from rest_framework.throttling import AnonRateThrottle, UserRateThrottle


class InviteCodeRateThrottle(UserRateThrottle):
    """Rate limits verification of invite codes per account (not per IP, which a client
    can fake with X-Forwarded-For and which proxied users share)."""

    scope = "invite_code"
    rate = "5/minute"


class AuthRateThrottle(AnonRateThrottle):
    """Rate limits Telegram authentication requests to prevent replay and brute-force attempts."""

    scope = "auth"
    rate = "10/minute"


class SensitiveActionThrottle(UserRateThrottle):
    """Rate limits sensitive mutating actions such as manual payment recording."""

    scope = "sensitive"
    rate = "5/minute"


# Failed invite-code guesses are counted per Telegram account and shared by the
# web onboarding and the bot, so neither channel can be used to brute-force codes.
CODE_FAILURE_LIMIT = 10
CODE_FAILURE_WINDOW_SECONDS = 3600
CODE_ATTEMPTS_BLOCKED_MESSAGE = (
    "Juda ko'p noto'g'ri kod kiritildi. Iltimos, 1 soatdan keyin qayta urinib ko'ring."
)


def _code_failure_key(telegram_id) -> str:
    return f"invite_code_failures:{telegram_id}"


def code_attempts_blocked(telegram_id) -> bool:
    from django.core.cache import cache

    return (cache.get(_code_failure_key(telegram_id)) or 0) >= CODE_FAILURE_LIMIT


def register_code_failure(telegram_id) -> None:
    from django.core.cache import cache

    key = _code_failure_key(telegram_id)
    if not cache.add(key, 1, CODE_FAILURE_WINDOW_SECONDS):
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 1, CODE_FAILURE_WINDOW_SECONDS)
