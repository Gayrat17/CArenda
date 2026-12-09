# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Context

Carenda is a multi-tenant car-rental management platform delivered as a Telegram Mini App. This directory is the Django backend; the git root is the parent monorepo (`../`), which also holds `carenda_frontend/` (Next.js), `docker-compose.yml`, `Caddyfile`, `DEPLOYMENT.md` (Uzbek-language deploy guide) and `start_fast.sh`. User-facing strings (bot messages, permission errors, verbose names) are in Uzbek — keep new ones consistent.

## Commands

Dependencies are managed with `uv` (Python ≥ 3.12, Django 6, DRF).

```bash
uv sync                                         # install deps
uv run python manage.py migrate
uv run python manage.py runserver 0.0.0.0:8000  # API at /api/v1/, health at /api/v1/health/
uv run python manage.py runbot                  # Telegram bot (aiogram 3, polling) + APScheduler
uv run celery -A config worker -l info          # only meaningful when Redis is reachable
uv run celery -A config beat -l info

uv run python manage.py test                                   # all tests
uv run python manage.py test apps.fleet                        # one app
uv run python manage.py test apps.users.test_security          # one module
uv run python manage.py test apps.fleet.tests.FleetModelTests.test_x  # one test

uv run python manage.py seed_demo               # demo fleet data
uv run python manage.py trigger_notifications   # fire payment notifications manually
uv run python manage.py send_alerts
```

Tests need a running PostgreSQL (there is no SQLite fallback). `config/test_runner.OfflineTelegramTestRunner` (set as `TEST_RUNNER`) makes every aiogram request fail fast, so tests never reach Telegram with the real token. Lint and format with ruff (config in `pyproject.toml`: PEP 8 checks, 99-column lines, migrations excluded): `uv run ruff check .` and `uv run ruff format .` must both stay clean.

Whole local stack in one command, from the repo root: `./start.sh` (backend, Celery worker if Redis is up, bot, Next.js dev, and a Cloudflare quick tunnel whose URL is written to `WEBAPP_URL` in both `.env` files and set as the bot's menu button). Flags: `--prod` (build + start frontend), `--no-tunnel`. Logs go to `../.logs/`.

Full stack: `docker compose up` from the repo root (db, redis, backend, bot, celery_worker, celery_beat, frontend). `entrypoint.sh` dispatches on its first arg: `runserver` (migrate + collectstatic + gunicorn), `runbot`, `worker`, `beat`.

## Configuration (`config/settings.py`)

- Env is loaded from `../.env` then `./.env` (the latter overrides), read via `python-decouple`. `DATABASE_URL` takes precedence over `DB_NAME/DB_USER/DB_PASSWORD/DB_HOST/DB_PORT`.
- **Redis is optional and auto-detected** at import time by a socket probe. If unreachable (and always during `manage.py test`), cache falls back to LocMem and Celery runs with `CELERY_TASK_ALWAYS_EAGER=True` on a `memory://` broker — so `.delay()` calls execute inline. The bot's FSM storage similarly falls back from Redis to memory.
- Timezone is `Asia/Tashkent` everywhere (Django, Celery, APScheduler); daily notifications run at 09:00 local.
- `SUPERADMIN_TELEGRAM_IDS` (comma list) plus `ADMIN_TELEGRAM_ID` define superadmins by Telegram ID.

## Architecture

### Apps
- `apps/users` — custom `User` model (`AUTH_USER_MODEL = 'users.User'`), Telegram auth, onboarding, subscriptions (`SubscriptionSettings` singleton via `get_settings()`, `SubscriptionRequest`), superadmin APIs.
- `apps/fleet` — `Car`, `Driver`, `Contract` (alias `RentalContract`), `Payment` (installment schedule), Excel export (`excel.py`), contract code generation (`contract_code.py`).
- `apps/bot` — aiogram router in `handlers.py` (registration FSM, `/admin`, subscription approve/reject callbacks), notification logic in `services.py`, Celery tasks in `tasks.py`. No models.
- `apps/contracts` — utility module only; not in `INSTALLED_APPS`.

Both `users.urls` and `fleet.urls` are mounted under `/api/v1/` **and** a legacy `/api/` prefix. Many endpoints also have duplicate alias paths kept for frontend compatibility.

### Roles and multi-tenancy
Roles: `superadmin`, `arendator` (the fleet owner / tenant; `owner` is a legacy alias), `ijarachi` and `user` (both mean the renter/client and are treated identically by `is_ijarachi`). Tenancy is row-level: every fleet model has an `owner` FK to the arendator, and views scope querysets with `owner=` / `contract__owner=`. Renters resolve their tenant via `User.tenant_owner` (`linked_arendator` or `parent_owner`). Renters are linked to a `Driver` record only via a contract code or a Telegram-verified contact shared with the bot (`save_user_phone`); a driver already linked to another account is never re-linked, and failed code guesses are capped per Telegram account (`code_attempts_blocked` / `register_code_failure` in `apps/users/throttling.py`, shared by web and bot). Always scope new queries by owner — `apps/users/test_security.py` covers IDOR/RBAC regressions.

Superadmin status is checked three ways (role, `is_superuser`, or Telegram ID in settings) — use `User.is_superadmin` / `is_superadmin_telegram_id()` rather than comparing the role directly. Permission classes live in `apps/users/permissions.py` (`IsOnboarded`, `IsArendatorOnly`, `IsIjarachiOnly`, `IsSuperAdminUser`, `IsActiveSubscriptionOrTrial`). Subscription limits are enforced via `User.check_can_create_contract()` / `can_add_car()`.

### Authentication
`apps/users/authentication.TelegramWebAppAuthentication` validates `Authorization: tma <initData>` (HMAC-SHA256 against the bot token, max age `TELEGRAM_INIT_DATA_MAX_AGE`, replay-protected) and auto-registers users. When `DEBUG=True`, `Authorization: tma dev` or an `X-Dev-Telegram-Id` header yields a dev user — this is how local frontend/dev testing works without Telegram (the frontend sends `tma dev` when it has no initData). Dev login is refused for superadmin IDs, for existing non-dev users, for requests carrying `Cf-Connecting-Ip` (Cloudflare tunnel), and entirely when `DEV_AUTH_ENABLED=False`.

### Business logic layer
Mutations go through service functions, not views or serializers: `apps/fleet/services.py` (`create_car_service`, `create_contract_service`, `record_payment_service`, `postpone_contract_payments_service`, `close_contract_service`, `calculate_contract_totals`) and `apps/users/services.py` (subscription grant/approve/reject). Money is `Decimal` (USD). `record_payment_service` locks the contract's open installments with `select_for_update`, carries any amount above the current installment forward to the following months, and rejects amounts above the contract's remaining balance. The last scheduled installment absorbs the rounding remainder so the schedule sums exactly to `total_amount`.

### Caching
Dashboard, car list and bootstrap responses are cached ~60s under keys like `tenant_dashboard:{owner_id}:{date}`, `tenant_bootstrap:...`, `auth_user:{telegram_id}`. Any write that affects tenant data must call `invalidate_tenant_cache(owner_id, telegram_id)` from `apps/fleet/services.py`.

### Notifications (two schedulers)
- `runbot` starts an APScheduler job calling `send_daily_overdue_notifications` at 09:00.
- Celery beat (`CELERY_BEAT_SCHEDULE` in settings) runs `apps.bot.tasks.send_daily_overdue_alerts_task` and `send_payment_notifications` at 09:00.
Renter (ijarachi) reminders follow 7-days-before / due-today / overdue rules and are deduplicated per day by atomically claiming the `Payment` row (`last_notified_date`) before sending and releasing it on failure (`_claim_payment_notification_sync` / `_release_payment_notification_sync` in `apps/bot/services.py`). Arendator overdue summaries are deduplicated the same way via `User.last_overdue_alert_date`, so both schedulers (and manual triggers) send at most one per day. Celery tasks wrap async aiogram code via `_run_with_bot`.

### Contract codes
`Contract.save()` generates a unique `contract_code` and retries on `IntegrityError` collisions (`_save_with_contract_code`); see `apps/fleet/contract_code.py` and `test_contract_code.py`.
