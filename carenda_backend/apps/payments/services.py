import base64
import logging
import math
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.fleet.models import Payment
from apps.fleet.services import record_payment_service
from apps.users.models import SubscriptionRequest, SubscriptionSettings, User
from apps.users.services import grant_arendator_subscription

from .models import MerchantAccount, Provider, Transaction
from .rates import RateUnavailable, get_usd_uzs_rate

logger = logging.getLogger(__name__)

# How long a checkout link stays payable. Rent orders lock an exchange rate, so keep it short.
ORDER_TTL = timedelta(hours=2)
SUBSCRIPTION_DAYS = 30
MIN_AMOUNT_UZS = 1000  # both providers refuse smaller sums


class CheckoutError(Exception):
    """Shown to the user who tried to start a payment."""


class OrderNotPayable(Exception):
    """The order can no longer be paid; the provider must refuse the payment."""


# --- Checkout ---------------------------------------------------------------------------


def _merchant_for(owner: User | None, provider: str) -> MerchantAccount:
    merchant = MerchantAccount.objects.filter(
        owner=owner, provider=provider, is_active=True
    ).first()
    if not merchant:
        if owner is None:
            raise CheckoutError(f"{Provider(provider).label} orqali to'lov hozircha ulanmagan.")
        raise CheckoutError(
            f"Arendatoringiz {Provider(provider).label} orqali to'lov qabul qilishni hali "
            "ulamagan."
        )
    return merchant


def available_providers(owner: User | None) -> list[str]:
    return list(
        MerchantAccount.objects.filter(owner=owner, is_active=True)
        .order_by("provider")
        .values_list("provider", flat=True)
    )


def create_subscription_checkout(*, user: User, provider: str) -> Transaction:
    if not user.is_arendator:
        raise CheckoutError("Obunani faqat arendator to'lay oladi.")
    merchant = _merchant_for(None, provider)
    price = SubscriptionSettings.get_settings().standart_price
    if price < MIN_AMOUNT_UZS:
        raise CheckoutError("Obuna narxi sozlanmagan.")
    return Transaction.objects.create(
        purpose=Transaction.Purpose.SUBSCRIPTION,
        provider=provider,
        merchant=merchant,
        user=user,
        amount=price,
    )


def renter_installment(user: User, installment_id: int) -> Payment:
    """The installment, only if it belongs to an active contract of this renter."""
    installment = (
        Payment.objects.select_related("contract", "contract__owner")
        .filter(
            pk=installment_id,
            contract__driver__user=user,
            contract__is_active=True,
        )
        .first()
    )
    if not installment:
        raise CheckoutError("To'lov topilmadi.")
    return installment


def _check_installment_payable(installment: Payment, usd_amount: Decimal) -> None:
    """The same rules record_payment_service applies, checked before any money moves."""
    if installment.status not in Payment.OPEN_STATUSES:
        raise OrderNotPayable("Bu oy to'lovi allaqachon yopilgan.")
    if not installment.contract.is_active:
        raise OrderNotPayable("Shartnoma yopilgan.")
    if (
        Payment.objects.filter(
            contract_id=installment.contract_id, month_number__lt=installment.month_number
        )
        .exclude(status=Payment.Status.PAID)
        .exists()
    ):
        raise OrderNotPayable("Avval oldingi oylar to'lovini yoping.")
    remaining = sum(
        (
            p.remaining_amount
            for p in Payment.objects.filter(
                contract_id=installment.contract_id,
                month_number__gte=installment.month_number,
                status__in=Payment.OPEN_STATUSES,
            )
        ),
        Decimal("0.00"),
    )
    if usd_amount <= 0 or usd_amount > remaining:
        raise OrderNotPayable(f"Summa shartnoma qarzidan ({remaining}$) oshib ketdi.")


def _to_uzs(usd: Decimal, rate: Decimal) -> int:
    """Rounded up to whole so'm so the renter never underpays."""
    return math.ceil(usd * rate)


def rent_quote(installment: Payment) -> dict | None:
    """
    What the installment costs in so'm right now, shown before the renter starts paying.
    None when the rate cannot be had: the checkout then explains it.
    """
    try:
        rate = get_usd_uzs_rate()
    except RateUnavailable:
        return None
    usd = installment.remaining_amount
    return {
        "usd_amount": f"{usd:.2f}",
        "exchange_rate": f"{rate:.2f}",
        "amount": _to_uzs(usd, rate),
    }


def create_rent_checkout(
    *, user: User, provider: str, installment_id: int, usd_amount: Decimal | None = None
) -> Transaction:
    if not user.is_ijarachi:
        raise CheckoutError("Ijara to'lovini faqat ijarachi to'lay oladi.")
    installment = renter_installment(user, installment_id)
    merchant = _merchant_for(installment.contract.owner, provider)

    usd = (usd_amount or installment.remaining_amount).quantize(Decimal("0.01"))
    try:
        _check_installment_payable(installment, usd)
    except OrderNotPayable as exc:
        raise CheckoutError(str(exc)) from exc

    rate = get_usd_uzs_rate()
    amount = _to_uzs(usd, rate)
    if amount < MIN_AMOUNT_UZS:
        raise CheckoutError(f"Eng kam to'lov {MIN_AMOUNT_UZS} so'm.")

    return Transaction.objects.create(
        purpose=Transaction.Purpose.RENT,
        provider=provider,
        merchant=merchant,
        user=user,
        installment=installment,
        amount=amount,
        usd_amount=usd,
        exchange_rate=rate,
    )


def return_url(tx: Transaction) -> str:
    base = getattr(settings, "WEBAPP_URL", "").rstrip("/")
    page = "subscription" if tx.purpose == Transaction.Purpose.SUBSCRIPTION else "client"
    return f"{base}/{page}?payment={tx.pk}"


def checkout_url(tx: Transaction) -> str:
    m = tx.merchant
    if tx.provider == Provider.CLICK:
        query = urlencode(
            {
                "service_id": m.service_id,
                "merchant_id": m.merchant_id,
                "amount": tx.amount,
                "transaction_param": tx.pk,
                "return_url": return_url(tx),
            }
        )
        return f"https://my.click.uz/services/pay?{query}"

    params = f"m={m.merchant_id};ac.order_id={tx.pk};a={tx.amount_tiyin};c={return_url(tx)}"
    host = "checkout.test.paycom.uz" if m.test_mode else "checkout.paycom.uz"
    return f"https://{host}/{base64.b64encode(params.encode()).decode()}"


# --- Called from the provider webhooks ---------------------------------------------------


def ensure_payable(tx: Transaction) -> None:
    """Raises OrderNotPayable when the provider must refuse this order."""
    if tx.state == Transaction.State.PAID:
        raise OrderNotPayable("Buyurtma allaqachon to'langan.")
    if tx.state == Transaction.State.CANCELLED:
        raise OrderNotPayable("Buyurtma bekor qilingan.")
    if tx.state == Transaction.State.CREATED and timezone.now() - tx.created_at > ORDER_TTL:
        raise OrderNotPayable("Buyurtma muddati o'tgan. Qaytadan to'lovni boshlang.")
    if tx.purpose == Transaction.Purpose.RENT:
        installment = Payment.objects.select_related("contract").get(pk=tx.installment_id)
        _check_installment_payable(installment, tx.usd_amount)
    elif not tx.user.is_arendator:
        raise OrderNotPayable("Foydalanuvchi arendator emas.")


@transaction.atomic
def fulfill(tx: Transaction) -> Transaction:
    """
    Money has arrived: credit it. Idempotent, so a repeated callback never credits twice.
    Raises OrderNotPayable (and changes nothing) if the order can no longer be credited.
    """
    tx = Transaction.objects.select_for_update().select_related("user").get(pk=tx.pk)
    if tx.state == Transaction.State.PAID:
        return tx
    if tx.state == Transaction.State.CANCELLED:
        raise OrderNotPayable("Buyurtma bekor qilingan.")

    label = f"{tx.get_provider_display()} onlayn #{tx.pk}"
    if tx.purpose == Transaction.Purpose.RENT:
        installment = Payment.objects.select_related("contract", "contract__owner").get(
            pk=tx.installment_id
        )
        try:
            record_payment_service(
                owner=installment.contract.owner,
                payment=installment,
                amount=tx.usd_amount,
                comment=label,
            )
        except ValidationError as exc:
            raise OrderNotPayable(" ".join(exc.messages)) from exc
    else:
        tx.subscription_request = SubscriptionRequest.objects.create(
            user=tx.user,
            amount=tx.amount,
            status=SubscriptionRequest.Status.APPROVED,
            note=label,
            admin_note=f"Avtomatik tasdiqlandi: {label}",
            reviewed_at=timezone.now(),
        )
        grant_arendator_subscription(user=tx.user, days=SUBSCRIPTION_DAYS, notify=False)
        user_id = tx.user_id
        transaction.on_commit(lambda: _notify_subscription_paid(user_id))

    tx.state = Transaction.State.PAID
    tx.perform_time = timezone.now()
    tx.save(update_fields=["state", "perform_time", "subscription_request", "updated_at"])
    return tx


def cancel(tx: Transaction, reason: int | None = None, note: str = "") -> Transaction:
    """Cancels an order that was never credited. A paid order is never cancelled here."""
    if tx.state in (Transaction.State.CREATED, Transaction.State.PENDING):
        tx.state = Transaction.State.CANCELLED
        tx.cancel_time = timezone.now()
        tx.cancel_reason = reason
        tx.error_note = note[:255]
        tx.save(
            update_fields=["state", "cancel_time", "cancel_reason", "error_note", "updated_at"]
        )
    return tx


def _notify_subscription_paid(user_id: int) -> None:
    """Sends the usual 'subscription activated' message after the payment is committed."""
    bot_token = getattr(settings, "TELEGRAM_BOT_TOKEN", None)
    user = User.objects.filter(pk=user_id).first()
    if not user or not user.telegram_id or not bot_token or bot_token == "dev_bot_token_123456":
        return
    import asyncio

    from aiogram import Bot

    from apps.bot.handlers import get_miniapp_inline_keyboard

    expires_str = timezone.localtime(user.expires_at).strftime("%d.%m.%Y")
    msg = (
        "✅ <b>To'lov qabul qilindi!</b>\n\n"
        f"<b>{user.get_plan_display()}</b> obunangiz <b>{SUBSCRIPTION_DAYS} kunga</b> "
        f"faollashtirildi.\n⏳ Amal qilish muddati: <b>{expires_str}</b> gacha."
    )

    async def _send():
        bot = Bot(token=bot_token)
        try:
            await bot.send_message(
                chat_id=user.telegram_id,
                text=msg,
                parse_mode="HTML",
                reply_markup=get_miniapp_inline_keyboard(),
            )
        finally:
            await bot.session.close()

    try:
        asyncio.run(_send())
    except Exception:
        logger.warning("Could not notify user %s of the paid subscription", user_id, exc_info=True)
