import asyncio
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from html import escape as esc

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
)
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQueryResultArticle,
    InputTextMessageContent,
    WebAppInfo,
)
from aiogram.utils.token import TokenValidationError
from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.cache import cache
from django.db import connections, transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.fleet.models import Contract, Payment
from apps.users.models import User, UserSetting

logger = logging.getLogger(__name__)


def get_webapp_url() -> str:
    """
    Returns current WebApp URL.
    Checks .env directly for zero-restart live tunnel updates,
    falling back to settings.WEBAPP_URL.
    """
    try:
        import re

        env_file = settings.BASE_DIR / ".env"
        if env_file.exists():
            content = env_file.read_text(encoding="utf-8")
            m = re.search(r"^WEBAPP_URL=['\"]?([^'\"\s]+)['\"]?", content, re.MULTILINE)
            if m and m.group(1).startswith("https://"):
                return m.group(1).strip()
    except (OSError, ValueError):
        logger.debug("Could not read WEBAPP_URL from .env", exc_info=True)
    return getattr(settings, "WEBAPP_URL", "http://localhost:3000")


def get_display_name(user: User) -> str:
    return user.full_name or user.username


def build_invitation(arendator: User) -> tuple[str, InlineKeyboardMarkup]:
    """
    The message a renter gets. The bot writes it and the arendator only passes it on: some
    third-party clients (iMe) replace the t.me links their user sends, and a replaced link
    opens in that client instead of Telegram.
    """
    link = arendator.invite_link
    text = (
        f"🤝 <b>{esc(get_display_name(arendator))}</b> sizni Carenda botiga ijarachi sifatida "
        "taklif qilmoqda.\n\n"
        "Bog'lanish uchun havolani oching va «Start» tugmasini bosing:\n"
        f"{esc(link)}"
    )
    button = InlineKeyboardButton(text="🤝 Bog'lanish", url=link)
    return text, InlineKeyboardMarkup(inline_keyboard=[[button]])


async def prepare_invitation(bot: Bot, arendator: User) -> str:
    """Stores the invitation at Telegram; the Mini App sends it by this ID (shareMessage)."""
    text, keyboard = build_invitation(arendator)
    prepared = await bot.save_prepared_inline_message(
        arendator.telegram_id,
        InlineQueryResultArticle(
            id="invitation",
            title="Ijarachi taklif qilish",
            input_message_content=InputTextMessageContent(message_text=text, parse_mode="HTML"),
            reply_markup=keyboard,
        ),
        allow_user_chats=True,
        allow_group_chats=True,
        request_timeout=8,  # the arendator is waiting; the app has a fallback
    )
    return prepared.id


def build_overdue_summary_text(owner: User) -> str | None:
    """
    Builds a structured Uzbek alert message listing overdue or due-today payments for the tenant.
    Returns None if no overdue or due-today payments exist.
    """
    today = timezone.localdate()

    overdue_qs = (
        Payment.objects.filter(
            contract__owner=owner,
            contract__is_active=True,
            status__in=Payment.OPEN_STATUSES,
            due_date__lte=today,
        )
        .select_related("contract__car", "contract__driver")
        .order_by("due_date")
    )

    if not overdue_qs.exists():
        return None

    lines = ["🚨 <b>Diqqat! To'lovi kechikkan / bugungi to'lovlar mavjud:</b>\n"]

    total_overdue = Decimal("0.00")
    for idx, p in enumerate(overdue_qs, start=1):
        days_overdue = (today - p.due_date).days
        status_label = (
            f"⚠️ {days_overdue} kun kechikkan" if days_overdue > 0 else "📌 Bugun to'lanishi kerak"
        )
        total_overdue += p.remaining_amount

        lines.append(
            f"{idx}. 🚗 <b>{esc(p.contract.car.name)}</b> ({esc(p.contract.car.plate_number)})\n"
            f"   👤 Ijarachi: {esc(p.contract.driver.full_name)}"
            f" ({esc(p.contract.driver.phone)})\n"
            f"   📅 Sana: {p.due_date:%d.%m.%Y} ({status_label})\n"
            f"   💵 Qarz: <b>${p.remaining_amount:,.2f}</b>\n"
        )

    lines.append(f"💰 <b>Jami undirilishi kerak: ${total_overdue:,.2f}</b>")
    lines.append("\nTo'lovlarni qabul qilish uchun quyidagi tugma orqali ilovani oching:")

    return "\n".join(lines)


def build_client_contract_keyboard() -> InlineKeyboardMarkup:
    """Button under a renter's reminder that opens their contract in the Mini App."""
    client_url = f"{get_webapp_url().rstrip('/')}/client"
    button = InlineKeyboardButton(
        text="🚗 Shartnomani ko'rish (Mini App)",
        web_app=WebAppInfo(url=client_url),
    )
    return InlineKeyboardMarkup(inline_keyboard=[[button]])


def _reminder_settings(owner: User) -> UserSetting:
    """What the arendator has chosen, or the defaults for an account without a row yet."""
    return getattr(owner, "settings", None) or UserSetting()


def format_ijarachi_payment_notification(
    payment: Payment,
    today: date | None = None,
) -> tuple[str, str] | None:
    """
    Formats the Uzbek Telegram reminder for an unpaid Ijarachi installment.
    Returns `(kind, text)` for the day the arendator has chosen before the due date ("before"),
    the due date ("today") or an overdue installment ("overdue"); otherwise `None`.
    """
    target_today = today or timezone.localdate()
    if payment.status in (Payment.Status.PAID, Payment.Status.CANCELLED):
        return None

    remaining = payment.remaining_amount
    if remaining <= Decimal("0.00"):
        return None

    contract = payment.contract
    driver_user = getattr(contract.driver, "user", None)
    client_name = (
        getattr(contract.driver, "full_name", "")
        or getattr(driver_user, "full_name", "")
        or "ijarachi"
    )
    car_model = contract.car.name
    car_plate = contract.car.plate_number
    arendator_name = contract.owner.full_name or contract.owner.username or "Arendator"
    arendator_phone = (
        getattr(contract.owner, "phone", None)
        or getattr(contract.owner, "phone_number", None)
        or "—"
    )
    remaining_str = f"{remaining:,.2f}"
    due = f"{payment.due_date:%d.%m.%Y}"
    days_left = (payment.due_date - target_today).days
    chosen = _reminder_settings(contract.owner)

    if days_left > 0:
        if days_left != chosen.reminder_days_before or payment.notified_7days_before:
            return None
        return (
            "before",
            (
                f"🔔 Eslatma!\n\n"
                f"Hurmatli {client_name}, {car_model} ({car_plate}) mashinasi uchun navbatdagi "
                f"to'lov sanasiga {days_left} kun qoldi.\n\n"
                f"📅 To'lov sanasi: {due}\n💵 To'lov summasi: ${remaining_str}\n"
                f"👤 Arendator: {arendator_name} ({arendator_phone})"
            ),
        )

    if days_left == 0:
        if not chosen.reminder_on_due_day:
            return None
        return (
            "today",
            (
                f"📅 Bugun to'lov kuni!\n\n"
                f"Hurmatli {client_name}, bugun {car_model} ({car_plate}) mashinasi uchun oylik "
                "to'lovni amalga oshirish kuni.\n\n"
                f"💵 To'lanishi kerak: ${remaining_str}\n"
                f"👤 Arendator: {arendator_name} ({arendator_phone})"
            ),
        )

    return (
        "overdue",
        (
            f"⚠️ To'lov muddati o'tib ketdi!\n\n"
            f"Hurmatli {client_name}, {car_model} ({car_plate}) mashinasi uchun "
            f"{due} sanadagi to'lovingiz {-days_left} kunga kechikmoqda.\n\n"
            f"❗ Qarzdorlik summasi: ${remaining_str}\n"
            f"Iltimos, to'lovni tezroq amalga oshiring!\n"
            f"👤 Arendator: {arendator_name} ({arendator_phone})"
        ),
    )


def _contracts_to_remind_of_debt(payments: list[Payment], today: date) -> set[int]:
    """
    Contracts whose renter hears of late payments today. The arendator's interval counts for the
    whole contract, so that several late months come on one day; a month that has just become
    late is told at once.
    """
    late: dict[int, list[Payment]] = {}
    for payment in payments:
        if payment.due_date < today:
            late.setdefault(payment.contract_id, []).append(payment)

    chosen = set()
    for contract_id, months in late.items():
        every = _reminder_settings(months[0].contract.owner).reminder_overdue_every
        told = [
            p.last_notified_date
            for p in months
            if p.last_notified_date and p.last_notified_date > p.due_date
        ]
        days_since = (today - max(told)).days if len(told) == len(months) else 0
        # 0 days: a new late month, or only a part of today's messages has been sent
        if every and (days_since == 0 or days_since >= every):
            chosen.add(contract_id)
    return chosen


def collect_ijarachi_payment_notifications(
    today: date | None = None, owner_ids: list[int] | None = None
) -> list[dict]:
    """
    Marks past-due unpaid installments on active contracts as 'overdue' and
    collects eligible Ijarachi notifications respecting daily deduplication and the settings of
    each arendator. `owner_ids` limits it to some of them.
    """
    target_today = today or timezone.localdate()
    longest_notice = max(days for days, _ in UserSetting.DAYS_BEFORE)

    # Mark all past-due unpaid installments on active contracts as OVERDUE
    Payment.objects.filter(
        contract__is_active=True,
        status__in=[Payment.Status.PENDING, Payment.Status.PARTIAL],
        paid_amount__lt=F("expected_amount"),
        due_date__lt=target_today,
    ).update(status=Payment.Status.OVERDUE)

    payments_qs = (
        Payment.objects.filter(
            contract__is_active=True,
            contract__owner__is_frozen=False,
            status__in=Payment.OPEN_STATUSES,
            paid_amount__lt=F("expected_amount"),
            contract__driver__user__isnull=False,
            contract__driver__user__telegram_id__isnull=False,
            contract__driver__user__is_onboarded=True,
            due_date__lte=target_today + timedelta(days=longest_notice),
        )
        .select_related("contract__car", "contract__driver__user", "contract__owner__settings")
        .order_by("due_date", "contract_id", "month_number")
    )
    if owner_ids is not None:
        payments_qs = payments_qs.filter(contract__owner_id__in=owner_ids)
    payments = list(payments_qs)
    debts_today = _contracts_to_remind_of_debt(payments, target_today)

    notifications = []
    for payment in payments:
        if payment.last_notified_date == target_today:
            continue
        if payment.due_date < target_today and payment.contract_id not in debts_today:
            continue

        driver_user = payment.contract.driver.user
        driver_phone = (
            getattr(driver_user, "phone_number", None) or getattr(driver_user, "phone", None) or ""
        ).strip()
        if not driver_phone:
            continue

        formatted = format_ijarachi_payment_notification(payment, target_today)
        if not formatted:
            continue

        kind, text = formatted
        notifications.append(
            {
                "payment_id": payment.id,
                "owner_id": payment.contract.owner_id,
                "telegram_id": driver_user.telegram_id,
                "kind": kind,
                "text": text,
                "prev_last_notified_date": payment.last_notified_date,
            }
        )

    return notifications


def _close_idle_connections() -> None:
    """Safely closes obsolete DB connections without disrupting TestCase atomic blocks."""
    for conn in connections.all():
        if not getattr(conn, "in_atomic_block", False):
            conn.close_if_unusable_or_obsolete()


@sync_to_async
def _collect_ijarachi_notifications_sync(today: date, owner_ids: list[int] | None) -> list[dict]:
    _close_idle_connections()
    try:
        return collect_ijarachi_payment_notifications(today=today, owner_ids=owner_ids)
    finally:
        _close_idle_connections()


@sync_to_async
def _claim_payment_notification_sync(payment_id: int, today: date, in_advance: bool) -> bool:
    try:
        update_kwargs = {"last_notified_date": today}
        if in_advance:
            update_kwargs["notified_7days_before"] = True
        updated = (
            Payment.objects.filter(id=payment_id)
            .filter(Q(last_notified_date__isnull=True) | ~Q(last_notified_date=today))
            .update(**update_kwargs)
        )
        return updated > 0
    finally:
        _close_idle_connections()


@sync_to_async
def _release_payment_notification_sync(
    payment_id: int,
    today: date,
    prev_date: date | None,
    in_advance: bool,
) -> None:
    try:
        update_kwargs = {"last_notified_date": prev_date}
        if in_advance:
            update_kwargs["notified_7days_before"] = False
        Payment.objects.filter(id=payment_id, last_notified_date=today).update(**update_kwargs)
    finally:
        _close_idle_connections()


def _is_refusal(error: Exception) -> bool:
    """The person has blocked the bot or never opened it: no use in trying again today."""
    return isinstance(error, (TelegramForbiddenError, TelegramBadRequest))


def _may_have_arrived(error: Exception) -> bool:
    """No answer in time, or one that could not be read: the message may be delivered."""
    if isinstance(error, TelegramNetworkError):
        return isinstance(error.__context__, asyncio.TimeoutError)
    return not isinstance(error, TelegramAPIError)


async def _is_kept_as_sent(error: Exception, message: str) -> bool:
    """
    A message that may have arrived gets one more try that day, not one every hour. `message`
    names the message and the day.
    """
    return _may_have_arrived(error) and not await cache.aadd(
        f"reminder_retry:{message}", 1, timeout=24 * 3600
    )


async def _send_to_renters(
    bot: Bot, today: date, owner_ids: list[int] | None = None
) -> tuple[int, set[int]]:
    """
    Sends the renters' reminders of this day. Returns how many were sent, and the arendators who
    may have one left: Telegram did not answer, or the other scheduler is sending it right now.
    """
    notifications = await _collect_ijarachi_notifications_sync(today, owner_ids)
    if not notifications:
        return 0, set()

    client_keyboard = build_client_contract_keyboard()

    sent_count = 0
    unfinished = set()
    for item in notifications:
        in_advance = item["kind"] == "before"
        claimed = await _claim_payment_notification_sync(item["payment_id"], today, in_advance)
        if not claimed:
            unfinished.add(item["owner_id"])
            continue

        try:
            await bot.send_message(
                chat_id=item["telegram_id"],
                text=item["text"],
                reply_markup=client_keyboard,
            )
            sent_count += 1
            await asyncio.sleep(0.05)
        except Exception as e:
            if not await _is_kept_as_sent(e, f"payment:{item['payment_id']}:{today}"):
                await _release_payment_notification_sync(
                    item["payment_id"],
                    today,
                    item["prev_last_notified_date"],
                    in_advance,
                )
                if not _is_refusal(e):
                    unfinished.add(item["owner_id"])
            logger.exception(
                "Failed to send Ijarachi notification for payment %s to %s",
                item["payment_id"],
                item["telegram_id"],
            )

    return sent_count, unfinished


async def send_ijarachi_payment_notifications(bot: Bot, today: date | None = None) -> int:
    """
    Sends the reminders of this day to the renters of every arendator, whatever hour they have
    chosen: before the due date, on it, and while a payment is overdue.
    """
    sent_count, _ = await _send_to_renters(bot, today or timezone.localdate())
    return sent_count


# Manual reminder: the arendator previews the text and confirms it. It shares
# Payment.last_notified_date with the scheduled ones, so a renter gets at most one per day.

REMINDER_DETAILS = {
    "nothing_due": "Bu shartnomada muddati o'tgan to'lov yo'q.",
    "not_linked": (
        "Ijarachi botga ulanmagan, shuning uchun eslatma yetib bormaydi. Unga taklif "
        "havolasini yuboring."
    ),
    "sent_today": "Bugun bu ijarachiga eslatma yuborilgan. Keyingisini ertaga yuborish mumkin.",
    "text_changed": "Qarz holati o'zgardi. Yangi matnni ko'rib, qayta tasdiqlang.",
    "blocked": "Ijarachi botni bloklagan, eslatma yetib bormadi. Unga qo'ng'iroq qiling.",
    "unknown": (
        "Telegram javob bermadi. Eslatma yetib borgan bo'lishi mumkin, shuning uchun bugun "
        "qayta yuborilmaydi."
    ),
    "telegram_error": "Telegram eslatmani qabul qilmadi. Birozdan keyin qayta urinib ko'ring.",
}


class ReminderError(Exception):
    """A manual reminder that was not sent (or may not have been); `code` says why."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code
        self.detail = REMINDER_DETAILS[code]


def _overdue_installments(contract: Contract, today: date):
    return Payment.objects.filter(
        contract_id=contract.pk,
        contract__is_active=True,
        status__in=Payment.OPEN_STATUSES,
        paid_amount__lt=F("expected_amount"),
        due_date__lt=today,
    ).order_by("due_date", "month_number")


def _build_reminder_text(contract: Contract, payments: list[Payment], today: date) -> str:
    owner = contract.owner
    lines = "\n".join(
        f"• {p.due_date:%d.%m.%Y}: ${p.remaining_amount:,.2f}, "
        f"{(today - p.due_date).days} kun o'tdi"
        for p in payments
    )
    total = sum((p.remaining_amount for p in payments), Decimal("0.00"))
    return (
        "⚠️ To'lov muddati o'tib ketdi!\n\n"
        f"Hurmatli {contract.driver.full_name}, {contract.car.name} "
        f"({contract.car.plate_number}) mashinasi uchun to'lov kechikmoqda:\n"
        f"{lines}\n\n"
        f"❗ Jami qarz: ${total:,.2f}\n"
        "Iltimos, to'lovni tezroq amalga oshiring!\n"
        f"👤 Arendator: {owner.full_name or owner.username} ({owner.phone or '—'})"
    )


def _reminder_state(
    contract: Contract, overdue: list[Payment], today: date
) -> tuple[str, list[Payment]]:
    """Status of the reminder and the installments it would list."""
    if not overdue:
        return "nothing_due", []
    user = contract.driver.user
    if not user or not user.telegram_id:
        return "not_linked", []
    fresh = [p for p in overdue if p.last_notified_date != today]
    if not fresh:
        return "sent_today", []
    return "ready", fresh


def preview_contract_reminder(contract: Contract) -> dict:
    today = timezone.localdate()
    overdue = list(_overdue_installments(contract, today))
    state, payments = _reminder_state(contract, overdue, today)
    ready = state == "ready"
    return {
        "status": state,
        "text": _build_reminder_text(contract, payments, today) if ready else "",
        "detail": "" if ready else REMINDER_DETAILS[state],
    }


def send_manual_reminder(contract: Contract, confirmed_text: str | None) -> None:
    """
    Sends the reminder if the text rebuilt here is the one the arendator confirmed. The day's
    slot is claimed and committed before sending. Raises ReminderError.
    """
    from apps.fleet.services import invalidate_tenant_cache

    today = timezone.localdate()
    with transaction.atomic():
        overdue = list(_overdue_installments(contract, today).select_for_update(of=("self",)))
        state, payments = _reminder_state(contract, overdue, today)
        if state != "ready":
            raise ReminderError(state)
        text = _build_reminder_text(contract, payments, today)
        if confirmed_text != text:
            raise ReminderError("text_changed")
        Payment.objects.filter(pk__in=[p.pk for p in payments]).update(last_notified_date=today)

    owner = contract.owner
    invalidate_tenant_cache(owner.id, owner.telegram_id)

    async def _send():
        bot = Bot(token=settings.TELEGRAM_BOT_TOKEN)
        try:
            await bot.send_message(
                chat_id=contract.driver.user.telegram_id,
                text=text,
                reply_markup=build_client_contract_keyboard(),
                request_timeout=8,  # the arendator is waiting
            )
        finally:
            await bot.session.close()

    try:
        asyncio.run(_send())
    except (TelegramAPIError, TokenValidationError) as e:
        logger.warning("Manual reminder for contract %s failed: %s", contract.pk, e)
        if isinstance(e, TelegramNetworkError) and _may_have_arrived(e):
            raise ReminderError("unknown") from e  # the claim stays: never sent twice
        # Release: put the previous dates back
        for p in payments:
            Payment.objects.filter(pk=p.pk, last_notified_date=today).update(
                last_notified_date=p.last_notified_date
            )
        invalidate_tenant_cache(owner.id, owner.telegram_id)
        if isinstance(e, TelegramForbiddenError):
            raise ReminderError("blocked") from e
        if isinstance(e, TelegramBadRequest) and "chat not found" in e.message.lower():
            raise ReminderError("not_linked") from e
        raise ReminderError("telegram_error") from e
    except Exception as e:
        # E.g. an unreadable answer: the message may be delivered, so the claim stays here too.
        logger.exception("Manual reminder for contract %s: unexpected error", contract.pk)
        raise ReminderError("unknown") from e


@sync_to_async
def _claim_arendator_alert_sync(user_id: int, today: date) -> bool:
    """Atomically marks today's alert as taken.

    The Celery beat and runbot schedulers therefore never both send it.
    """
    try:
        return (
            User.objects.filter(pk=user_id)
            .exclude(last_overdue_alert_date=today)
            .update(last_overdue_alert_date=today)
        ) > 0
    finally:
        _close_idle_connections()


@sync_to_async
def _release_arendator_alert_sync(user_id: int, today: date, prev_date: date | None) -> None:
    try:
        User.objects.filter(pk=user_id, last_overdue_alert_date=today).update(
            last_overdue_alert_date=prev_date
        )
    finally:
        _close_idle_connections()


async def _send_to_arendators(
    bot: Bot, today: date, owner_ids: list[int] | None = None
) -> tuple[int, set[int]]:
    """
    Sends the arendators their own list of today's and late payments, unless switched off.
    Returns the same as _send_to_renters.
    """

    @sync_to_async
    def _get_active_arendator_alerts():
        _close_idle_connections()
        try:
            active_users = User.objects.filter(
                is_active=True,
                is_frozen=False,
                expires_at__gt=timezone.now(),
                telegram_id__isnull=False,
                role__in=[User.RoleChoices.ARENDATOR, "owner"],
            ).exclude(settings__daily_summary=False)
            if owner_ids is not None:
                active_users = active_users.filter(pk__in=owner_ids)
            user_alerts = []
            for u in active_users.exclude(last_overdue_alert_date=today):
                text = build_overdue_summary_text(u)
                if text:
                    user_alerts.append((u.pk, u.telegram_id, u.last_overdue_alert_date, text))
            return user_alerts
        finally:
            _close_idle_connections()

    alerts = await _get_active_arendator_alerts()
    if not alerts:
        return 0, set()

    webapp_url = get_webapp_url()
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📱 Ilovani ochish (To'lovni kiritish)",
                    web_app=WebAppInfo(url=webapp_url),
                )
            ]
        ]
    )

    notified_count = 0
    unfinished = set()
    for user_id, telegram_id, prev_date, text in alerts:
        if not await _claim_arendator_alert_sync(user_id, today):
            unfinished.add(user_id)
            continue
        try:
            await bot.send_message(
                chat_id=telegram_id,
                text=text,
                parse_mode="HTML",
                reply_markup=keyboard,
            )
            notified_count += 1
            await asyncio.sleep(0.05)
        except Exception as e:
            if not await _is_kept_as_sent(e, f"arendator:{user_id}:{today}"):
                await _release_arendator_alert_sync(user_id, today, prev_date)
                if not _is_refusal(e):
                    unfinished.add(user_id)
            logger.exception("Failed to send overdue notification to %s", telegram_id)

    return notified_count, unfinished


async def send_arendator_overdue_notifications(bot: Bot, today: date | None = None) -> int:
    """
    Sends every active arendator their list of today's and late payments, whatever hour they
    have chosen, at most once a day.
    """
    notified_count, _ = await _send_to_arendators(bot, today or timezone.localdate())
    return notified_count


async def send_daily_overdue_notifications(bot: Bot) -> int:
    """
    Dispatches daily overdue and reminder alerts to both Arendators and Ijarachi clients, all at
    once (`manage.py send_alerts`). The schedulers use send_scheduled_reminders.
    """
    arendator_count = ijarachi_count = 0
    try:
        arendator_count = await send_arendator_overdue_notifications(bot)
    except Exception:
        logger.exception("Daily arendator overdue alerts failed")
    try:
        ijarachi_count = await send_ijarachi_payment_notifications(bot)
    except Exception:
        logger.exception("Daily ijarachi payment notifications failed")
    return arendator_count + ijarachi_count


@sync_to_async
def _owners_to_remind(today: date, hour: int) -> list[int]:
    _close_idle_connections()
    try:
        # An account made in the Django admin has no settings until its owner opens the app
        without = User.objects.filter(settings__isnull=True, contracts__is_active=True).distinct()
        UserSetting.objects.bulk_create(
            [UserSetting(owner=owner) for owner in without], ignore_conflicts=True
        )
        return list(
            UserSetting.objects.filter(reminder_hour__lte=hour)
            .exclude(reminders_done_on=today)
            .values_list("owner_id", flat=True)
        )
    finally:
        _close_idle_connections()


@sync_to_async
def _mark_reminders_done(owner_ids: set[int], today: date) -> None:
    try:
        UserSetting.objects.filter(owner_id__in=owner_ids).update(reminders_done_on=today)
    finally:
        _close_idle_connections()


async def send_scheduled_reminders(bot: Bot, now: datetime | None = None) -> int:
    """
    The hourly run of both schedulers: today's reminders of every arendator whose hour has come.

    Afterwards the arendator is marked as done for the day, so a contract entered later waits
    for tomorrow. Whoever has an unsent message is not marked and gets it with the next run, and
    so does everybody after a run that was cut short: each message is claimed on its own, so
    what has been sent is not sent again.
    """
    now = timezone.localtime(now)
    if not UserSetting.FIRST_HOUR <= now.hour <= UserSetting.LAST_HOUR:
        return 0
    today = now.date()
    owner_ids = await _owners_to_remind(today, now.hour)
    if not owner_ids:
        return 0

    total, unfinished = 0, set()
    for send in (_send_to_arendators, _send_to_renters):
        try:
            count, left = await send(bot, today, owner_ids)
        except Exception:
            logger.exception("Scheduled reminders failed in %s", send.__name__)
            count, left = 0, set(owner_ids)
        total += count
        unfinished |= left
    await _mark_reminders_done(set(owner_ids) - unfinished, today)
    return total
