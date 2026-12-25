"""The journal of what superadmins do. It is written together with the change itself."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from django.db import models, transaction
from django.utils import timezone

from apps.bot.services import get_display_name
from apps.users.models import SubscriptionSettings, SuperadminAction, User

SETTINGS_FIELDS = {
    "standart_price": "Standart tarif narxi, so'm",
    "free_duration_days": "Free muddati, kun",
    "free_max_contracts": "Free limiti",
    "card_number": "Karta raqami",
    "card_holder": "Karta egasi",
    "paynet_url": "Paynet havolasi",
    "paynet_qr_image": "Paynet QR kodi",
    "support_telegram": "Yordam uchun Telegram",
}
# Freezing has a line of its own
ACCOUNT_FIELDS = {
    "username": "Login",
    "password": "Parol",
    "full_name": "Ism",
    "first_name": "Ism (Django)",
    "last_name": "Familiya (Django)",
    "email": "Email",
    "phone": "Telefon",
    "telegram_id": "Telegram ID",
    "role": "Rol",
    "is_registered": "Ro'yxatdan o'tgan",
    "parent_owner": "Arendatori",
    "plan": "Tarif",
    "cars_limit": "Mashina limiti",
    "trial_ends_at": "Bepul muddat oxiri",
    "subscription_expires_at": "Pullik muddat oxiri",
    "expires_at": "Tarif oxiri",
    "is_active": "Kirishga ruxsat",
    "is_staff": "Django admin huquqi",
    "is_superuser": "Superadmin huquqi",
    "date_joined": "Ro'yxatdan o'tgan kun",
}


@dataclass(frozen=True)
class Actor:
    """Who acts and from where. An admin from SUPERADMIN_TELEGRAM_IDS may have no account."""

    name: str
    place: str
    account: User | None = None

    @classmethod
    def of(cls, account: User, place: str) -> "Actor":
        return cls(get_display_name(account), place, account)


def record_action(by: Actor, kind: str, target: User | None = None, details: str = "") -> None:
    """Call it in the transaction of the change: without the line there is no change either."""
    SuperadminAction.objects.create(
        kind=kind,
        actor=by.account,
        actor_name=by.name[:255],
        place=by.place,
        target=target,
        target_name=get_display_name(target)[:255] if target else "",
        details=details,
    )


def _shown(row: models.Model, field: str) -> str:
    value = getattr(row, field)
    if value is None or value == "":
        return "—"
    if field == "card_number":  # enough to tell the cards apart
        return f"•••• {re.sub(r'[^0-9]', '', value)[-4:]}"
    if field == "standart_price":
        return f"{value:,}".replace(",", " ")
    if isinstance(value, bool):
        return "ha" if value else "yo'q"
    if isinstance(value, datetime):
        return timezone.localtime(value).strftime("%d.%m.%Y %H:%M")
    if hasattr(row, f"get_{field}_display"):
        return getattr(row, f"get_{field}_display")()
    text = str(value)
    return text if len(text) <= 60 else f"{text[:40]}…{text[-15:]}"


def _is_same(old, new) -> bool:
    if isinstance(old, datetime) and isinstance(new, datetime):
        # A form of Django admin drops the microseconds of a time that nobody has touched
        return old.replace(microsecond=0) == new.replace(microsecond=0)
    return (old or None) == (new or None)


def _changes(before: models.Model, after: models.Model, fields: dict[str, str]) -> list[str]:
    """«Name: old → new» for each field that differs."""
    lines = []
    for field, name in fields.items():
        new = getattr(after, field)
        if _is_same(getattr(before, field), new):
            continue
        if field == "password":
            lines.append(f"{name}: almashtirildi")
        elif field == "paynet_qr_image":
            lines.append(f"{name}: {'yangilandi' if new else 'olib tashlandi'}")
        else:
            lines.append(f"{name}: {_shown(before, field)} → {_shown(after, field)}")
    return lines


@transaction.atomic
def save_settings(by: Actor, save: Callable[[], object]) -> None:
    """Runs `save` on the subscription settings and writes down what it has changed."""
    before = SubscriptionSettings.get_settings()
    save()
    lines = _changes(before, SubscriptionSettings.get_settings(), SETTINGS_FIELDS)
    if lines:
        record_action(by, SuperadminAction.Kind.SETTINGS_CHANGED, details="\n".join(lines))


def record_account_change(by: Actor, before: User, also: tuple[str, ...] = ()) -> None:
    """`before` is the account as it was; `also` are the changes that its fields do not show."""
    after = User.objects.get(pk=before.pk)
    if before.is_frozen != after.is_frozen:
        kinds = SuperadminAction.Kind
        record_action(by, kinds.FROZEN if after.is_frozen else kinds.UNFROZEN, after)
    lines = [*_changes(before, after, ACCOUNT_FIELDS), *also]
    if lines:
        record_action(by, SuperadminAction.Kind.ACCOUNT_CHANGED, after, "\n".join(lines))


def record_account_deletion(by: Actor, account: User) -> None:
    """Call it before deleting. The line keeps what tells the account apart from others."""
    SuperadminAction.objects.create(
        kind=SuperadminAction.Kind.ACCOUNT_DELETED,
        actor=by.account,
        actor_name=by.name[:255],
        place=by.place,
        target_name=get_display_name(account)[:255],
        details=", ".join(filter(None, [account.get_role_display(), account.phone])),
    )
