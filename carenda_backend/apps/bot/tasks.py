import asyncio
import logging
from datetime import date
from decimal import Decimal
from html import escape as esc

from aiogram import Bot
from celery import shared_task
from django.conf import settings

from apps.bot.services import (
    send_arendator_overdue_notifications,
    send_ijarachi_payment_notifications,
    send_scheduled_reminders,
)

logger = logging.getLogger(__name__)


def _run_with_bot(coro_factory, task_name: str) -> int:
    """Initializes the Aiogram Bot safely, executes `coro_factory(bot)`, and closes the session."""
    bot_token = getattr(settings, "TELEGRAM_BOT_TOKEN", None)
    if not bot_token or bot_token == "dev_bot_token_123456":
        logger.info("Bot token not configured or default dev token; skipping %s.", task_name)
        return 0

    async def _runner():
        bot = Bot(token=bot_token)
        try:
            return await coro_factory(bot)
        finally:
            await bot.session.close()

    try:
        return asyncio.run(_runner())
    except Exception:
        logger.exception("Error executing %s", task_name)
        return 0


@shared_task(name="apps.bot.tasks.send_scheduled_reminders_task")
def send_scheduled_reminders_task() -> int:
    """Celery beat's hourly run; the bot process has its own (see send_scheduled_reminders)."""
    count = _run_with_bot(send_scheduled_reminders, "send_scheduled_reminders_task")
    logger.info("%s scheduled reminders sent via Celery task.", count)
    return count


@shared_task(name="apps.bot.tasks.send_daily_overdue_alerts_task")
def send_daily_overdue_alerts_task() -> int:
    """
    Celery background task to send all Arendators their overdue alerts now (manual trigger).
    """
    count = _run_with_bot(send_arendator_overdue_notifications, "send_daily_overdue_alerts_task")
    logger.info("Overdue alerts sent to %s tenants via Celery task.", count)
    return count


@shared_task(name="apps.bot.tasks.send_payment_notifications")
def send_payment_notifications() -> int:
    """
    Celery background task to send all onboarded Ijarachi clients their payment
    notifications of this day now (manual trigger).
    """
    count = _run_with_bot(send_ijarachi_payment_notifications, "send_payment_notifications")
    logger.info("Payment notifications sent to %s Ijarachi installments.", count)
    return count


def _send_to_renter(contract, text: str) -> bool:
    """Writes to the contract's renter, if they have finished registration in the bot."""
    from apps.bot.handlers import get_client_miniapp_inline_keyboard

    user = contract.driver.user
    if not user or not user.telegram_id:
        return False
    if not user.is_onboarded or not (user.phone_number or user.phone):
        logger.info("Renter %s has not completed onboarding; no message sent.", user.id)
        return False

    async def send(bot: Bot) -> bool:
        await bot.send_message(
            chat_id=user.telegram_id,
            text=text,
            parse_mode="HTML",
            reply_markup=get_client_miniapp_inline_keyboard(),
        )
        return True

    return bool(_run_with_bot(send, f"message to the renter of contract {contract.pk}"))


def _contract_lines(contract) -> str:
    owner = contract.owner
    return (
        f"🚗 Mashina: <b>{esc(contract.car.name)} ({esc(contract.car.plate_number)})</b>\n"
        f"🏢 Arendator: <b>{esc(owner.full_name or owner.username or '')}</b>\n"
    )


def _debt_line(contract) -> str:
    """A payment may cover several months, so the whole contract's debt is named."""
    owed = sum((p.remaining_amount for p in contract.payments.all()), Decimal(0))
    return f"📊 Shartnoma bo'yicha qolgan qarz: <b>${owed:,.2f}</b>\n\n"


@shared_task(name="apps.bot.tasks.send_payment_receipt_notification_task")
def send_payment_receipt_notification_task(
    payment_id: int, amount_paid: str, received_on: str = "", paid_in: str = ""
) -> bool:
    """
    Receipt to the renter when a payment is recorded. `received_on` is given when the money came
    on another day, `paid_in` when it came in another currency.
    """
    from apps.fleet.models import Payment

    payment = (
        Payment.objects.select_related(
            "contract__car", "contract__driver__user", "contract__owner"
        )
        .filter(pk=payment_id)
        .first()
    )
    if payment is None:
        logger.warning("Payment %s not found for its receipt.", payment_id)
        return False

    contract = payment.contract
    in_currency = f" ({esc(paid_in)})" if paid_in else ""
    day = ""
    if received_on:
        day = f"🗓 Pul olingan kun: <b>{date.fromisoformat(received_on):%d.%m.%Y}</b>\n"
    return _send_to_renter(
        contract,
        "💳 <b>To'lov qabul qilindi!</b>\n\n"
        f"{_contract_lines(contract)}"
        f"💵 Qabul qilingan summa: <b>${Decimal(amount_paid):,.2f}</b>{in_currency}\n"
        f"{day}"
        f"📅 Sana: <b>{payment.month_number}-oy to'lovi ({payment.due_date:%d.%m.%Y})</b>\n"
        f"{_debt_line(contract)}"
        "<i>To'lovlar jadvali bilan shaxsiy kabinetingizda tanishishingiz mumkin.</i>",
    )


@shared_task(name="apps.bot.tasks.send_payment_cancelled_notification_task")
def send_payment_cancelled_notification_task(
    contract_id: int, amount: str, received_on: str
) -> bool:
    """Tells the renter that the arendator has taken back a payment entered by mistake."""
    from apps.fleet.models import Contract

    contract = (
        Contract.objects.select_related("car", "driver__user", "owner")
        .filter(pk=contract_id)
        .first()
    )
    if contract is None:
        logger.warning("Contract %s not found for a cancelled payment.", contract_id)
        return False

    return _send_to_renter(
        contract,
        "↩️ <b>To'lov yozuvi bekor qilindi</b>\n\n"
        f"{_contract_lines(contract)}"
        f"💵 Summa: <b>${Decimal(amount):,.2f}</b> "
        f"({date.fromisoformat(received_on):%d.%m.%Y} dagi to'lov)\n"
        f"{_debt_line(contract)}"
        "<i>Arendator bu to'lovni xato kiritgan deb belgiladi. Savolingiz bo'lsa, u bilan "
        "bog'laning.</i>",
    )


@shared_task(name="apps.bot.tasks.send_tenant_decision_task")
def send_tenant_decision_task(link_id: int) -> None:
    """Tells a renter that the arendator has answered their request in the Mini App."""
    from apps.bot.handlers import notify_tenant_decision
    from apps.users.models import ArendatorTenant

    link = ArendatorTenant.objects.select_related("arendator", "tenant").filter(pk=link_id).first()
    if link:
        _run_with_bot(lambda bot: notify_tenant_decision(bot, link), f"decision on link {link_id}")
