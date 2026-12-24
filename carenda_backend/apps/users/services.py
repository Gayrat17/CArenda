import logging
from datetime import timedelta
from html import escape as esc

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import QuerySet
from django.utils import timezone

from apps.fleet.models import Contract, Driver
from apps.fleet.services import invalidate_tenant_cache, unlink_driver_telegram_service
from apps.users.models import (
    ArendatorTenant,
    SubscriptionRequest,
    User,
    generate_invite_code,
    is_valid_invite_code,
)

logger = logging.getLogger(__name__)


def grant_arendator_subscription(
    user: User,
    days: int = 30,
    notify: bool = True,
) -> User:
    """
    Upgrades/extends an Arendator's subscription to Standart for `days` days,
    unfreezes the account, clears tenant caches, and sends a Telegram confirmation message.
    """
    user.plan = User.Plan.STANDARD
    user.cars_limit = 9999
    user.is_frozen = False

    now = timezone.now()
    base_time = (
        user.subscription_expires_at
        if (user.subscription_expires_at and user.subscription_expires_at > now)
        else (user.expires_at if (user.expires_at and user.expires_at > now) else now)
    )
    new_expires = base_time + timedelta(days=days)
    user.subscription_expires_at = new_expires
    user.expires_at = new_expires
    user.save(
        update_fields=["plan", "cars_limit", "is_frozen", "subscription_expires_at", "expires_at"]
    )

    invalidate_tenant_cache(user.id, user.telegram_id)

    if notify and user.telegram_id:
        bot_token = getattr(settings, "TELEGRAM_BOT_TOKEN", None)
        if bot_token and bot_token != "dev_bot_token_123456":
            import asyncio

            from aiogram import Bot

            from apps.bot.handlers import get_miniapp_inline_keyboard

            plan_name = user.get_plan_display()
            expires_str = timezone.localtime(user.expires_at).strftime("%d.%m.%Y")
            msg = (
                f"🎉 <b>Tabriklaymiz!</b>\n\n"
                f"Sizning <b>{plan_name}</b> obunangiz <b>{days} kunga</b> faollashtirildi!\n"
                f"⏳ Yangi amal qilish muddati: <b>{expires_str}</b> gacha.\n\n"
                f"<i>Carenda xizmatidan foydalanganingiz uchun rahmat!</i>"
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
            except Exception as e:
                logger.warning("Failed to notify user of subscription grant: %s", e, exc_info=True)

    return user


def grant_subscription_by_hand(*, user: User, days: int, reviewer_label: str) -> bool:
    """
    The superadmin gives the subscription without waiting for a payment request. A request that
    is still open is closed by the same action, otherwise approving it later would add another
    30 days. Returns whether there was one.
    """
    closed = SubscriptionRequest.objects.filter(
        user=user, status=SubscriptionRequest.Status.PENDING
    ).update(
        status=SubscriptionRequest.Status.APPROVED,
        reviewed_at=timezone.now(),
        admin_note=f"Qo'lda {days} kun berdi: {reviewer_label}"[:255],
    )
    grant_arendator_subscription(user=user, days=days, notify=True)
    return bool(closed)


def _claim_pending_request(
    sub_request: SubscriptionRequest, new_status: str, admin_note: str
) -> bool:
    """
    Atomically moves a request out of PENDING. Only one caller can win, so a double tap,
    two admins, or the bot and the web panel acting at once cannot grant the subscription twice.
    """
    now = timezone.now()
    claimed = SubscriptionRequest.objects.filter(
        pk=sub_request.pk, status=SubscriptionRequest.Status.PENDING
    ).update(status=new_status, reviewed_at=now, admin_note=admin_note)
    if not claimed:
        return False
    sub_request.status = new_status
    sub_request.reviewed_at = now
    sub_request.admin_note = admin_note
    return True


def process_subscription_approval(
    sub_request: SubscriptionRequest,
    reviewer_label: str = "Admin",
) -> bool:
    """
    Approves a pending subscription request:
    1. Sets sub_request.status = 'approved'
    2. Grants/extends Standart subscription via grant_arendator_subscription
    """
    if not _claim_pending_request(
        sub_request, SubscriptionRequest.Status.APPROVED, f"Tasdiqladi: {reviewer_label}"
    ):
        return False

    grant_arendator_subscription(
        user=sub_request.user,
        days=30,
        notify=True,
    )
    return True


def process_subscription_rejection(
    sub_request: SubscriptionRequest,
    reviewer_label: str = "Admin",
    reason: str = "",
) -> bool:
    """
    Rejects a pending subscription request and tells the arendator, with the reason if given.
    """
    reason = reason.strip()[:200]
    if not _claim_pending_request(
        sub_request,
        SubscriptionRequest.Status.REJECTED,
        (f"Rad etdi: {reviewer_label}" + (f" ({reason})" if reason else ""))[:255],
    ):
        return False

    user = sub_request.user
    if user.telegram_id:
        bot_token = getattr(settings, "TELEGRAM_BOT_TOKEN", None)
        if bot_token and bot_token != "dev_bot_token_123456":
            import asyncio

            from aiogram import Bot

            plan_name = sub_request.get_plan_type_display()
            msg = (
                f"❌ <b>Obuna to'lovi tasdiqlanmadi</b>\n\n"
                f"Sizning <b>{plan_name}</b> tarifi uchun yuborgan to'lov so'rovingiz "
                "tasdiqlanmadi.\n"
                + (f"Sabab: <b>{esc(reason)}</b>\n" if reason else "")
                + "\nIltimos, to'lov muvaffaqiyatli amalga oshganini tekshiring yoki "
                "administrator bilan bog'laning."
            )

            async def _send():
                bot = Bot(token=bot_token)
                try:
                    await bot.send_message(
                        chat_id=user.telegram_id,
                        text=msg,
                        parse_mode="HTML",
                    )
                finally:
                    await bot.session.close()

            try:
                asyncio.run(_send())
            except Exception as e:
                logger.warning(
                    "Failed to notify user of subscription rejection: %s", e, exc_info=True
                )

    return True


def find_arendator_by_invite_code(code: str | None) -> User | None:
    """Arendator whose current invite link has this code. None for a wrong or replaced code."""
    if not is_valid_invite_code(code):
        return None
    return User.objects.filter(
        invite_code=code,
        role=User.RoleChoices.ARENDATOR,
        is_onboarded=True,
        is_active=True,
        telegram_id__isnull=False,  # requests are decided in the bot
    ).first()


def refresh_invite_code(telegram_id: int, current_code: str) -> User | None:
    """
    Gives the arendator with this Telegram ID a new invite code, so the old link stops working.
    Links with renters are not touched. Returns None when `current_code` is not theirs or was
    already replaced, so a double tap cannot replace the link that was just created.
    """
    updated = User.objects.filter(
        telegram_id=telegram_id, role=User.RoleChoices.ARENDATOR, invite_code=current_code
    ).update(invite_code=generate_invite_code())
    if not updated:
        return None
    arendator = User.objects.get(telegram_id=telegram_id)
    invalidate_tenant_cache(arendator.id, telegram_id)
    return arendator


def check_invite(code: str | None, tenant: User | None) -> tuple[str, User | None]:
    """
    What an invite link means for the Telegram user who opened it, and whose link it is:
    - "invalid": wrong or replaced code (the arendator is None);
    - "own_link": the arendator opened their own link;
    - "approved": they are already connected;
    - "pending": the arendator has not answered their request yet;
    - "phone_needed": they must share their Telegram contact first. A number typed in the
      Mini App is not enough: the arendator recognises the renter by it;
    - "can_connect": opening the link connects them, see connect_by_invite().
    """
    arendator = find_arendator_by_invite_code(code)
    if arendator is None:
        return "invalid", None
    if tenant and tenant.pk == arendator.pk:
        return "own_link", arendator
    link = tenant and ArendatorTenant.objects.filter(arendator=arendator, tenant=tenant).first()
    if link and link.status != ArendatorTenant.Status.REJECTED:
        return link.status, arendator
    if not (tenant and tenant.is_registered and tenant.telegram_phone):
        return "phone_needed", arendator
    return "can_connect", arendator


def connect_by_invite(*, arendator: User, tenant: User) -> tuple[ArendatorTenant, bool]:
    """
    Connects a renter who opened the arendator's invite link: whoever has the link needs no
    approval. Only after the arendator has refused or unlinked them does opening it just send
    a request (pending), otherwise the old link would undo that decision.
    Returns the link and whether it changed now.
    """
    if arendator.pk == tenant.pk:
        raise ValidationError("O'zingizga bog'lana olmaysiz.")
    if not tenant.telegram_phone:
        raise ValidationError("Avval telefon raqamingizni Telegram orqali tasdiqlang.")
    with transaction.atomic():
        link, created = ArendatorTenant.objects.select_related(
            "arendator", "tenant"
        ).get_or_create(
            arendator=arendator,
            tenant=tenant,
            defaults={"status": ArendatorTenant.Status.APPROVED},
        )
        if created:
            _add_tenant_to_drivers(link)
    if created:
        _invalidate_link_caches(link)
        return link, True
    asked_again = ArendatorTenant.objects.filter(
        pk=link.pk, status=ArendatorTenant.Status.REJECTED
    ).update(status=ArendatorTenant.Status.PENDING)
    link.refresh_from_db(fields=["status"])
    return link, bool(asked_again)


def pending_tenant_requests(telegram_id: int) -> QuerySet[ArendatorTenant]:
    """Requests waiting for the arendator with this Telegram ID, oldest first."""
    return (
        ArendatorTenant.objects.filter(
            arendator__telegram_id=telegram_id,
            arendator__role=User.RoleChoices.ARENDATOR,
            status=ArendatorTenant.Status.PENDING,
        )
        .select_related("arendator", "tenant")
        .order_by("created_at")
    )


def decide_tenant_request(
    *, link_id: int, telegram_id: int, approve: bool
) -> tuple[ArendatorTenant | None, bool]:
    """
    Approves or rejects a pending request. `telegram_id` is whoever pressed the button: the link
    is looked up together with it, so another arendator's request is simply not found (None).
    The second value is False when the request was already decided; its result never changes.
    """
    link = _find_own_link(link_id, telegram_id)
    if link is None:
        return None, False

    status = ArendatorTenant.Status.APPROVED if approve else ArendatorTenant.Status.REJECTED
    with transaction.atomic():
        decided = ArendatorTenant.objects.filter(
            pk=link.pk, status=ArendatorTenant.Status.PENDING
        ).update(status=status)
        if decided and approve:
            _add_tenant_to_drivers(link)
    link.refresh_from_db(fields=["status"])
    if decided:
        _invalidate_link_caches(link)
    return link, bool(decided)


def cancel_tenant_link(*, link_id: int, telegram_id: int) -> tuple[ArendatorTenant | None, bool]:
    """
    Undoes a connection made through the invite link, for example with a stranger who got the
    link from somebody else. The link is looked up as in decide_tenant_request(). Returns False
    when nothing changed: it was undone before, or there is a contract with this renter, and
    then they are unlinked in the app, next to that contract.
    """
    link = _find_own_link(link_id, telegram_id)
    if link is None:
        return None, False
    drivers = Driver.objects.filter(owner=link.arendator, user=link.tenant)
    if (
        link.status != ArendatorTenant.Status.APPROVED
        or Contract.objects.filter(driver__in=drivers).exists()
    ):
        return link, False

    with transaction.atomic():
        for driver in drivers:
            unlink_driver_telegram_service(owner=link.arendator, driver=driver)
        ArendatorTenant.objects.filter(pk=link.pk).update(status=ArendatorTenant.Status.REJECTED)
    link.refresh_from_db(fields=["status"])
    _invalidate_link_caches(link)
    return link, True


def _find_own_link(link_id: int, telegram_id: int) -> ArendatorTenant | None:
    return (
        ArendatorTenant.objects.filter(
            pk=link_id,
            arendator__telegram_id=telegram_id,
            arendator__role=User.RoleChoices.ARENDATOR,
        )
        .select_related("arendator", "tenant")
        .first()
    )


def _invalidate_link_caches(link: ArendatorTenant) -> None:
    invalidate_tenant_cache(link.arendator_id, link.arendator.telegram_id)
    invalidate_tenant_cache(link.tenant_id, link.tenant.telegram_id)


def _add_tenant_to_drivers(link: ArendatorTenant) -> None:
    """Contracts are made with driver records, so an approved renter needs one."""
    arendator, tenant = link.arendator, link.tenant
    drivers = Driver.objects.filter(owner=arendator)
    # Records the arendator typed with this phone, maybe with a contract, get the account.
    same_phone = [
        d.pk for d in drivers.filter(user__isnull=True) if d.has_phone(tenant.telegram_phone)
    ]
    drivers.filter(pk__in=same_phone, user__isnull=True).update(user=tenant)
    if not drivers.filter(user=tenant).exists():
        Driver.objects.create(
            owner=arendator,
            user=tenant,
            full_name=tenant.full_name or tenant.username,
            phone=tenant.telegram_phone,
        )
    # Not parent_owner: that foreign key would delete the renter together with the arendator.
    if tenant.is_ijarachi and not tenant.linked_arendator_id:
        tenant.linked_arendator = arendator
        tenant.save(update_fields=["linked_arendator"])
