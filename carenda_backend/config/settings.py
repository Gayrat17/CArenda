import os
import socket
import sys
import urllib.parse
from pathlib import Path

import dj_database_url
from celery.schedules import crontab
from decouple import config
from dotenv import load_dotenv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent
PARENT_DIR = BASE_DIR.parent

# Reliably load .env from project root and carenda_backend
if (PARENT_DIR / ".env").exists():
    load_dotenv(PARENT_DIR / ".env")
if (BASE_DIR / ".env").exists():
    load_dotenv(BASE_DIR / ".env", override=True)

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = config(
    "SECRET_KEY",
    default="django-insecure-_nv3o$sz0pc9l3o3-pt$2)+13xo!#7tglkt&=0o!@0g$&=z6(6",
)

# SECURITY WARNING: don't run with debug turned on in production! Off unless the
# environment says otherwise (start.sh turns it on for local development).
DEBUG = config("DEBUG", default=False, cast=bool)

# Production must never run on a default/placeholder SECRET_KEY: it signs sessions,
# admin logins and password-reset tokens. Fail fast instead of starting insecurely.
_PLACEHOLDER_SECRET_KEYS = {
    "generate-a-strong-secret-key-for-production",
    "juda-uzun-va-maxfiy-kalit-yozing-bu-yerga",
}


def _is_insecure_secret_key(key: str) -> bool:
    key = (key or "").strip()
    return (
        key.startswith("django-insecure")
        or key in _PLACEHOLDER_SECRET_KEYS
        or len(key) < 40
        or len(set(key)) < 10
    )


if not DEBUG and "test" not in os.sys.argv and _is_insecure_secret_key(SECRET_KEY):
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured(
        "DEBUG=False, lekin SECRET_KEY standart yoki zaif qiymatda. Serverdagi .env faylida "
        "kuchli kalit o'rnating, masalan: "
        'python -c "import secrets; print(secrets.token_urlsafe(50))"'
    )

# Next.js proxies /api/v1 with changeOrigin, so Django sees the internal host
# (127.0.0.1 locally, "backend" in docker compose); the public host comes from WEBAPP_URL.
ALLOWED_HOSTS = config(
    "ALLOWED_HOSTS",
    default="localhost,127.0.0.1,backend",
    cast=lambda v: [s.strip() for s in v.split(",") if s.strip()],
)

# Application definition
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party apps
    "rest_framework",
    "corsheaders",
    # Local apps
    "apps.users",
    "apps.fleet",
    "apps.bot",
    "apps.payments",
]

MIDDLEWARE = [
    "django.middleware.gzip.GZipMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# CORS & CSRF Hardening
CORS_ALLOWED_ORIGIN_REGEXES = [
    r"^https:\/\/.*\.loca\.lt$",
    r"^https:\/\/.*\.ngrok-free\.app$",
    r"^https:\/\/.*\.ngrok\.io$",
]
if not DEBUG:
    # Public tunnel domains are for local testing only; anyone can register one.
    CORS_ALLOWED_ORIGIN_REGEXES = []

CORS_ALLOWED_ORIGINS = config(
    "CORS_ALLOWED_ORIGINS",
    default="http://localhost:3000,http://127.0.0.1:3000,http://localhost:8000,http://127.0.0.1:8000",
    cast=lambda v: [s.strip() for s in v.split(",") if s.strip()],
)

_env_webapp_url = config("WEBAPP_URL", default="").strip()
if _env_webapp_url and _env_webapp_url not in CORS_ALLOWED_ORIGINS:
    CORS_ALLOWED_ORIGINS.append(_env_webapp_url)
_webapp_host = urllib.parse.urlparse(_env_webapp_url).hostname if _env_webapp_url else None
if _webapp_host and "*" not in ALLOWED_HOSTS and _webapp_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_webapp_host)

CSRF_TRUSTED_ORIGINS = config(
    "CSRF_TRUSTED_ORIGINS",
    default="http://localhost:3000,http://127.0.0.1:3000,http://localhost:8000,http://127.0.0.1:8000",
    cast=lambda v: [s.strip() for s in v.split(",") if s.strip()],
)
if _env_webapp_url and _env_webapp_url not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append(_env_webapp_url)

CORS_ALLOW_ALL_ORIGINS = config("CORS_ALLOW_ALL_ORIGINS", default=False, cast=bool)
# The Mini App reads it to tell whether the bot has really sent the Excel file
CORS_EXPOSE_HEADERS = ["X-Sent-To-Bot"]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Database (Strict PostgreSQL Configuration)
IS_TESTING = "test" in sys.argv
CONN_MAX_AGE = 0 if IS_TESTING else config("CONN_MAX_AGE", default=60, cast=int)
DATABASE_URL = config("DATABASE_URL", default=None)

DB_NAME = config("DB_NAME", default="carenda_db")
DB_USER = config("DB_USER", default="postgres")
DB_PASSWORD = config("DB_PASSWORD", default="1")
DB_HOST = config("DB_HOST", default="localhost")
DB_PORT = config("DB_PORT", default="5432")

# Normalize common username quirks (e.g. POSTGRES -> postgres)
if DB_USER and DB_USER.upper() == "POSTGRES":
    DB_USER = "postgres"

if DATABASE_URL:
    DATABASES = {"default": dj_database_url.parse(DATABASE_URL, conn_max_age=CONN_MAX_AGE)}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": DB_NAME,
            "USER": DB_USER,
            "PASSWORD": DB_PASSWORD,
            "HOST": DB_HOST,
            "PORT": str(DB_PORT),
            "CONN_MAX_AGE": CONN_MAX_AGE,
        }
    }

# Redis & Resilient Caching Configuration
REDIS_URL = config("REDIS_URL", default="redis://127.0.0.1:6379/0")


def _is_redis_reachable(url: str, timeout: float = 0.15) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 6379
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


REDIS_ONLINE = False if IS_TESTING else _is_redis_reachable(REDIS_URL, timeout=0.15)

if REDIS_ONLINE:
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": REDIS_URL,
            "OPTIONS": {
                "CLIENT_CLASS": "django_redis.client.DefaultClient",
                "IGNORE_EXCEPTIONS": True,
                "SOCKET_CONNECT_TIMEOUT": 0.2,
                "SOCKET_TIMEOUT": 0.2,
                "CONNECTION_POOL_KWARGS": {"max_connections": 50},
            },
            "KEY_PREFIX": "carenda",
        }
    }
    CELERY_BROKER_URL = config("CELERY_BROKER_URL", default=REDIS_URL)
    CELERY_RESULT_BACKEND = config("CELERY_RESULT_BACKEND", default=REDIS_URL)
    CELERY_TASK_ALWAYS_EAGER = False
    DJANGO_REDIS_IGNORE_EXCEPTIONS = True
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "carenda-fast-locmem-cache",
        }
    }
    CELERY_BROKER_URL = "memory://"
    CELERY_RESULT_BACKEND = "cache+memory://"
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = True
    DJANGO_REDIS_IGNORE_EXCEPTIONS = True

CELERY_TIMEZONE = "Asia/Tashkent"
CELERY_ENABLE_UTC = False
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"

CELERY_BEAT_SCHEDULE = {
    # Hourly, because every arendator chooses their own hour (UserSetting.reminder_hour). The
    # bot process does the same on the full hour: this is the second try, for when the bot is
    # down or Telegram did not answer it.
    "send_scheduled_reminders": {
        "task": "apps.bot.tasks.send_scheduled_reminders_task",
        "schedule": crontab(hour="7-21", minute=5),
    },
}

# Custom User Model
AUTH_USER_MODEL = "users.User"

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# Internationalization
LANGUAGE_CODE = "en-us"

TIME_ZONE = "Asia/Tashkent"

USE_I18N = True

USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Media files (User uploads, Payment QR, etc.)
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


def _parse_int_list(raw_val: str | None) -> list[int]:
    if not raw_val:
        return []
    ids: list[int] = []
    for part in str(raw_val).split(","):
        part = part.strip()
        if part:
            try:
                ids.append(int(part))
            except (ValueError, TypeError):
                pass
    return ids


# Telegram Mini App Configuration
TELEGRAM_BOT_TOKEN = config(
    "BOT_TOKEN",
    default=config("TELEGRAM_BOT_TOKEN", default="dev_bot_token_123456"),
)
# Invite links point to this bot: https://t.me/<username>?start=a_<code>
TELEGRAM_BOT_USERNAME = config("BOT_USERNAME", default="C_arenda_bot").strip().lstrip("@")
WEBAPP_URL = config("WEBAPP_URL", default="http://localhost:3000")
ADMIN_TELEGRAM_ID = config("ADMIN_TELEGRAM_ID", default=None, cast=lambda v: int(v) if v else None)
SUPERADMIN_TELEGRAM_IDS = _parse_int_list(config("SUPERADMIN_TELEGRAM_IDS", default=""))
if not SUPERADMIN_TELEGRAM_IDS and ADMIN_TELEGRAM_ID:
    SUPERADMIN_TELEGRAM_IDS = [ADMIN_TELEGRAM_ID]
elif ADMIN_TELEGRAM_ID and ADMIN_TELEGRAM_ID not in SUPERADMIN_TELEGRAM_IDS:
    SUPERADMIN_TELEGRAM_IDS.append(ADMIN_TELEGRAM_ID)

# Payment Defaults / Fallbacks from Environment
DEFAULT_PAYNET_URL = config("NEXT_PUBLIC_PAYNET_P2P_URL", default="")
DEFAULT_CLICK_URL = config("NEXT_PUBLIC_CLICK_P2P_URL", default="")
DEFAULT_PAYME_URL = config("NEXT_PUBLIC_PAYME_P2P_URL", default="")
DEFAULT_CARD_NUMBER = config("NEXT_PUBLIC_ADMIN_CARD_NUMBER", default="")
DEFAULT_CARD_HOLDER = config("NEXT_PUBLIC_ADMIN_CARD_HOLDER", default="")

# Unsigned "tma dev" / X-Dev-Telegram-Id logins; only ever honoured when DEBUG is also True.
DEV_AUTH_ENABLED = config("DEV_AUTH_ENABLED", default=DEBUG, cast=bool)

TELEGRAM_INIT_DATA_MAX_AGE = config("TELEGRAM_INIT_DATA_MAX_AGE", default=3600, cast=int)

# Online payments (apps/payments). Rent is kept in USD; Click/Payme charge so'm at the CBU rate
# unless a fixed rate is set here.
PAYMENTS_USD_UZS_RATE = config("PAYMENTS_USD_UZS_RATE", default="") or None

# Django Rest Framework Configuration
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.users.authentication.TelegramWebAppAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    # Client IP for throttling = the X-Forwarded-For entry added by the outermost proxy we
    # run. Chain: Cloudflare (or Caddy) -> Next.js rewrite (appends its peer) -> Django,
    # so the real client is 2 hops back. Without this DRF trusted the whole header and any
    # client could fake a new IP per request. Set NUM_PROXIES to match another setup.
    "NUM_PROXIES": config("NUM_PROXIES", default=2, cast=int),
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "120/minute",
        "user": "300/minute",
        "auth": "10/minute",
        "sensitive": "5/minute",
    },
}


TEST_RUNNER = "config.test_runner.OfflineTelegramTestRunner"
