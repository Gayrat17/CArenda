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

Whole local stack in one command, from the repo root: `./start.sh` (backend, Celery worker if Redis is up, bot, Next.js dev, and a Cloudflare quick tunnel whose URL is written to `WEBAPP_URL` in both `.env` files and set as the bot's menu button). Flags: `--prod` (build + start frontend), `--no-tunnel`, `--stop`. A quick tunnel gets a new address every time it is opened, so the script keeps it open for 30 minutes after Ctrl+C and reuses it on the next start; it also opens a new one by itself when Cloudflare has dropped the old one (usually after the Mac slept) and then restarts the backend with the new `WEBAPP_URL`. Logs go to `../.logs/`.

Full stack: `docker compose up` from the repo root (db, redis, backend, bot, celery_worker, celery_beat, frontend). `entrypoint.sh` dispatches on its first arg: `runserver` (migrate + collectstatic + gunicorn), `runbot`, `worker`, `beat`.

## Configuration (`config/settings.py`)

- Env is loaded from `../.env` then `./.env` (the latter overrides), read via `python-decouple`. `DATABASE_URL` takes precedence over `DB_NAME/DB_USER/DB_PASSWORD/DB_HOST/DB_PORT`.
- **Redis is optional and auto-detected** at import time by a socket probe. If unreachable (and always during `manage.py test`), cache falls back to LocMem and Celery runs with `CELERY_TASK_ALWAYS_EAGER=True` on a `memory://` broker (`cache+memory://` for results) — so `.delay()` calls execute inline. The bot's FSM storage similarly falls back from Redis to memory.
- Timezone is `Asia/Tashkent` everywhere (Django, Celery, APScheduler); each arendator's reminders go out at the hour they chose (09:00 by default).
- `SUPERADMIN_TELEGRAM_IDS` (comma list) plus `ADMIN_TELEGRAM_ID` define superadmins by Telegram ID.
- `BOT_USERNAME` (default `C_arenda_bot`) is the bot that invite links open; set it when running another bot.

## Architecture

### Apps
- `apps/users` — custom `User` model (`AUTH_USER_MODEL = 'users.User'`), Telegram auth, onboarding, subscriptions (`SubscriptionSettings` singleton via `get_settings()`, `SubscriptionRequest`), superadmin APIs and the journal of superadmin actions (`journal.py`).
- `apps/fleet` — `Car`, `Driver`, `Contract` (alias `RentalContract`), `Payment` (installment schedule), `PaymentEntry` (history of received money, read through `history.py`), month report (`reports.py`), Excel export (`excel.py`), contract code generation (`contract_code.py`).
- `apps/bot` — aiogram router in `handlers.py` (registration FSM, `/admin`, subscription approve/reject callbacks), notification logic in `services.py`, Celery tasks in `tasks.py`. No models.
- `apps/contracts` — utility module only; not in `INSTALLED_APPS`.

Both `users.urls` and `fleet.urls` are mounted under `/api/v1/` **and** a legacy `/api/` prefix. Many endpoints also have duplicate alias paths kept for frontend compatibility.

### Roles and multi-tenancy
Roles: `superadmin`, `arendator` (the fleet owner / tenant; `owner` is a legacy alias), `ijarachi` and `user` (both mean the renter/client and are treated identically by `is_ijarachi`). Tenancy is row-level: every fleet model has an `owner` FK to the arendator, and views scope querysets with `owner=` / `contract__owner=`. Renters resolve their tenant via `User.tenant_owner` (`linked_arendator` or `parent_owner`). Renters are linked to a `Driver` record only through an invite link (below) or a Telegram-verified contact shared with the bot (`save_user_phone`); a driver already linked to another account is never re-linked. Always scope new queries by owner — `apps/users/test_security.py` covers IDOR/RBAC regressions.

**Invite links.** An arendator and a renter are connected through `ArendatorTenant` (many-to-many, `pending` / `approved` / `rejected`), and `create_contract_service` accepts only a driver whose `user` is `approved` for that owner. The arendator shares `User.invite_link` (`https://t.me/<BOT_USERNAME>?start=a_<invite_code>`, also as a QR code); `invite_code` is random and replaceable. The message a renter gets is written by the bot (`build_invitation` in `apps/bot/services.py`) and only passed on by the arendator: the bot's «Ulashish» button sends one to forward, and `POST /api/v1/invite/share/` stores one for the Mini App's `WebApp.shareMessage()`. A link sent as the arendator's own text (`t.me/share/url`, only a fallback now) can be replaced by a third-party client: iMe turned it into `t.imem.me`, which opens iMe instead of Telegram. The Mini App shows the QR code from `GET /api/v1/invite/qr/` (`invite_link` plus `qr`, an SVG data URI on a white background, made with `segno`). Opening the link connects the renter at once (`approved`, no request and no approval), after they have shared their own Telegram contact once (`User.telegram_phone`; `phone` may have been typed by hand in the Mini App). The arendator is told and can undo it with a button. Only a renter whom the arendator refused or unlinked goes to `pending` by opening the link again and needs an approval in the bot, otherwise the old link would undo that decision. The rules live in `apps/users/services.py` (`check_invite`, `connect_by_invite`, `cancel_tenant_link`, `decide_tenant_request`, `refresh_invite_code`), the bot side in the "Invite links" section of `apps/bot/handlers.py`. Decisions are looked up by link ID together with the presser's Telegram ID, so never trust an ID from `callback_data` alone. The Mini App shows and answers the same requests (`GET /api/v1/invite/requests/`, `POST /api/v1/invite/requests/<id>/`) through the same `decide_tenant_request`, and the renter gets the same message (`notify_tenant_decision`). Unlinking a driver's Telegram account makes the link `rejected`. `save_user_phone` never links by phone to an arendator whose link with that person is `rejected` or `pending`: only an approval does. A registered renter's role never changes in the bot (they may just be writing about their "arendator"); it is switched only in the Mini App (`SwitchRoleAPIView`).

Superadmin status is checked three ways (role, `is_superuser`, or Telegram ID in settings) — use `User.is_superadmin` / `is_superadmin_telegram_id()` rather than comparing the role directly. Permission classes live in `apps/users/permissions.py` (`IsOnboarded`, `IsArendatorOnly`, `IsIjarachiOnly`, `IsSuperAdminUser`, `IsActiveSubscriptionOrTrial`). Subscription limits are enforced via `User.check_can_create_contract()` / `can_add_car()`. Only an admin freezes an account (`is_frozen`), so messages to a frozen arendator name the administrator, not an unpaid subscription. Days given by a superadmin by hand go through `grant_subscription_by_hand`, which also closes the arendator's pending request: approving it later would add the days twice.

**The journal of superadmin actions.** Everything a superadmin does to an account, a payment request or the subscription settings leaves one `SuperadminAction` row: who, when, from where (panel, bot, Django admin) and what exactly. The row is written by `record_action` (`apps/users/journal.py`) inside the transaction of the change, so there is no change without a row; the Telegram message goes out after it. A service that only a superadmin can call therefore takes `by: Actor` (`grant_subscription_by_hand`, `process_subscription_approval`, `process_subscription_rejection`, `set_account_frozen`, `save_settings`), and so must a new one. A repeated request that changes nothing writes nothing. `ACCOUNT_FIELDS` and `SETTINGS_FIELDS` name the fields whose old and new values are written; a test fails when the Django admin can change a field they do not know. Of the card number only the last four digits are kept. A subscription paid online is not an action (`fulfill` calls `grant_arendator_subscription` directly). Read with `GET /superadmin/actions/?before=<id>`, view only in the Django admin.

### Authentication
`apps/users/authentication.TelegramWebAppAuthentication` validates `Authorization: tma <initData>` (HMAC-SHA256 against the bot token, max age `TELEGRAM_INIT_DATA_MAX_AGE`, replay-protected) and auto-registers users. When `DEBUG=True`, `Authorization: tma dev` or an `X-Dev-Telegram-Id` header yields a dev user — this is how local frontend/dev testing works without Telegram (the frontend sends `tma dev` when it has no initData). Dev login is refused for superadmin IDs, for existing non-dev users, for requests carrying `Cf-Connecting-Ip` (Cloudflare tunnel), and entirely when `DEV_AUTH_ENABLED=False`.

### Business logic layer
Mutations go through service functions, not views or serializers: `apps/fleet/services.py` (`create_car_service`, `update_driver_service`, `create_contract_service`, `update_contract_service`, `delete_contract_service`, `record_payment_service`, `cancel_payment_service`, `set_promised_date_service`, `postpone_contract_payments_service`, `close_contract_service`, `set_car_transferred_service`, `calculate_contract_totals`) and `apps/users/services.py` (subscription grant/approve/reject). Money is `Decimal` (USD). `record_payment_service` locks the contract's open installments with `select_for_update`, carries any amount above the current installment forward to the following months, and rejects amounts above the contract's remaining balance. The last scheduled installment absorbs the rounding remainder so the schedule sums exactly to `total_amount`. Closing a contract cancels its open installments, and a cancelled installment owes nothing (`Payment.remaining_amount` is 0), so a closed contract has no debt on any screen, in Excel or in the bot. The frontend shows the arendator beforehand how a payment is spread over the months (`spreadPayment` in `src/lib/utils.ts`), so change both together. `create_contract_service` locks the owner row before checking the plan limit and raises `ContractLimitReached`.

Every service that changes a contract or its payments takes `_lock_contract` first and the installments after it; the other order can deadlock. Bot messages go out through `queue_after_commit`.

**Correcting mistakes.** Three things can be undone, each within its own limit:
- *A payment:* `cancel_payment_service` takes back only the last one that was entered by hand, while the contract is active. Nothing is deleted: opposite `PaymentEntry` rows are written at the original `received_at` with the comment «Bekor qilindi: …», so the figures of that month are right again, the history shows the payment crossed out, and Excel has a plus and a minus row. A Click/Payme payment and a hand edit from the Django admin cannot be cancelled this way (`cancellable_payment` in `history.py`).
- *The terms of a contract:* `update_contract_service`, until its first monthly payment. The schedule is made again in the same rows, so postponements are gone and a promise stays only with an overdue month.
- *A whole contract:* `delete_contract_service`, also until the first monthly payment and never once an online payment was started. The car becomes free, the renter stays. A contract that really ran is closed, not deleted.

**A car that went to the renter.** When a contract is paid in full, the car may become the renter's own: `close_contract_service(car_transferred=True)`, or later `POST /contracts/<id>/transfer/ {"transferred": true|false}` (`set_car_transferred_service`), which also takes the mark back. It sets `Contract.transferred_on` and `Car.Status.TRANSFERRED` together and is never changed in any other way (`CarCreateUpdateSerializer.validate_status` refuses it). Such a car is history: use `cars.in_fleet()` wherever the arendator's cars are listed, counted or compared with the plan limit. It stays in Excel and in the month report, its plate stays taken, and it cannot be rented until the mark is taken back. The renter sees the mark in their page; the bot sends nothing.

**Money in so'm and an earlier date.** Contracts are in USD. `POST /payments/<id>/pay/` also takes `amount_uzs` with `exchange_rate`: `amount` must be what they make, and the so'm sum and the rate are kept in the comment (there is no column for them). `received_on` is the day the money came: not in the future and not before the contract started; reports count the payment on that day. `GET /payments/rate/` gives today's rate, or 503.

Reports: `GET /reports/monthly/?month=YYYY-MM` (one month with the income per car) and the Excel sheet «To'lovlar tarixi» read the same entries as the dashboard, so their sums agree. For the superadmin, `GET /superadmin/income/` counts every approved subscription request by month, also one that was closed by a manual grant.

Dashboard month figures: `this_month_pending_usd` is the open installments due from today to the month end; `this_month_received_usd` is the `PaymentEntry` rows received this month plus initial payments by contract `start_date`.

`record_payment_service` writes one `PaymentEntry` for every installment a payment credits, and `Payment.paid_amount` is always the sum of its entries; `paid_at` and `comment` on the installment keep only the last payment. Never change `paid_amount` past the service: a hand edit in the Django admin is booked by `sync_payment_entries`. The arendator sees the history in the contract window (`payment_history` of `ContractDetailSerializer`, one row per received payment even when it covered several months); renter endpoints do not send it.

`Payment.promised_date` is the arendator's own note of when the renter promised to pay (`PATCH /api/v1/payments/<id>/promise/`, or `promised_date` sent with a payment). Due dates, statuses and reminders do not depend on it, and it is never sent to the renter. A promise that is still ahead stays with the remaining debt: when a payment closes its installment, it moves to the next overdue one.

### Caching
Dashboard, car list and bootstrap responses are cached ~60s under keys like `tenant_dashboard:{owner_id}:{date}`, `tenant_bootstrap:...`, `auth_user:{telegram_id}`. Any write that affects tenant data must call `invalidate_tenant_cache(owner_id, telegram_id)` from `apps/fleet/services.py`.

### Notifications (two schedulers)
Each arendator chooses in the settings when the bot reminds (`UserSetting`: `reminder_hour`, `reminder_days_before`, `reminder_on_due_day`, `reminder_overdue_every`, `daily_summary`; `reminders` in `GET/PATCH /me/`). The defaults are what everybody had before: 09:00, 7 days before, on the due day, every day while late, and the arendator's own daily list.
- `runbot` runs `send_scheduled_reminders` on every full hour from 7 to 21 (`schedule_reminders`) and once at its start, for the hours when it was off.
- Celery beat (`CELERY_BEAT_SCHEDULE` in settings) runs the same as `send_scheduled_reminders_task` five minutes later: the second try, when the bot is down or Telegram did not answer it.

`send_scheduled_reminders` takes the arendators whose hour has come and who are not done today (`UserSetting.reminders_done_on`). Whoever has an unsent message stays not done and gets it with the next run. A new `UserSetting` starts as done, so the first reminders go out on the next day, after the old contracts have been entered. `reminder_overdue_every` counts per contract, so several late months come together, and a month that has just become late is told at once.

Each message is also claimed on its own, once a day, by atomically updating the `Payment` row (`last_notified_date`, for the renter) or `User.last_overdue_alert_date` (for the arendator's list) before sending, and released on failure (`_claim_payment_notification_sync` / `_release_payment_notification_sync` in `apps/bot/services.py`), so two schedulers and a manual run send it once. A message that may have arrived (no answer in time) gets one more try that day, not one every hour. The superadmin's button, `send_alerts` and `trigger_notifications` do not wait for the hour but follow the other settings. Celery tasks wrap async aiogram code via `_run_with_bot`.

An arendator can also remind one renter by hand: `GET/POST /api/v1/contracts/<id>/reminder/` (`preview_contract_reminder` / `send_manual_reminder` in `apps/bot/services.py`). It shares `Payment.last_notified_date` with the scheduled reminders, so a renter gets at most one reminder per installment per day, and the text the arendator confirmed is compared with the one rebuilt on the server before sending.

### Contract codes
`Contract.save()` generates a unique `contract_code` and retries on `IntegrityError` collisions (`_save_with_contract_code`); see `apps/fleet/contract_code.py` and `test_contract_code.py`.
