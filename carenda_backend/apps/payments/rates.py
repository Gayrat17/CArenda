"""USD -> UZS rate for rent payments: contracts are kept in USD, Click and Payme only take so'm."""

import json
import logging
import urllib.request
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

CBU_URL = "https://cbu.uz/uz/arkhiv-kursov-valyut/json/USD/"
CACHE_KEY = "payments:usd_uzs_rate"
CACHE_SECONDS = 60 * 60


class RateUnavailable(Exception):
    pass


def _fetch_cbu_rate() -> Decimal:
    with urllib.request.urlopen(CBU_URL, timeout=5) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return Decimal(str(data[0]["Rate"]))


def get_usd_uzs_rate() -> Decimal:
    """
    PAYMENTS_USD_UZS_RATE in .env wins (a fixed rate the business chose); otherwise the
    Central Bank rate, cached for an hour.
    """
    fixed = getattr(settings, "PAYMENTS_USD_UZS_RATE", None)
    if fixed:
        return Decimal(str(fixed))

    cached = cache.get(CACHE_KEY)
    if cached:
        return Decimal(cached)

    try:
        rate = _fetch_cbu_rate()
    except (OSError, ValueError, KeyError, IndexError, InvalidOperation) as exc:
        logger.warning("Could not fetch the CBU USD rate", exc_info=True)
        raise RateUnavailable(
            "Valyuta kursini olib bo'lmadi. Birozdan so'ng urinib ko'ring."
        ) from exc
    if rate <= 0:
        raise RateUnavailable("Valyuta kursi noto'g'ri.")
    cache.set(CACHE_KEY, str(rate), CACHE_SECONDS)
    return rate
