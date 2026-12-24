import logging
import os
from datetime import timedelta
from html import escape as esc
from io import BytesIO

import segno
from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    CopyTextButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    WebAppInfo,
)
from asgiref.sync import sync_to_async
from django.conf import settings
from django.utils import timezone

from apps.bot.services import (
    build_invitation,
    build_overdue_summary_text,
    get_display_name,
    get_webapp_url,
)
from apps.fleet.excel import generate_tenant_excel_report
from apps.fleet.models import Driver
from apps.users.models import (
    INVITE_PAYLOAD_PREFIX,
    ArendatorTenant,
    User,
    UserSetting,
    is_superadmin_telegram_id,
)
from apps.users.services import (
    cancel_tenant_link,
    check_invite,
    connect_by_invite,
    decide_tenant_request,
    pending_tenant_requests,
    refresh_invite_code,
)

logger = logging.getLogger(__name__)
router = Router()


class RegistrationStates(StatesGroup):
    waiting_for_role = State()
    waiting_for_owner_phone = State()
    waiting_for_renter_phone = State()  # after an invite link the data holds invite_code


OnboardingState = RegistrationStates

CANCEL_TEXT = "❌ Bekor qilish"
HOW_TO_CONNECT_TEXT = (
    "Arendatoringizdan taklif havolasini yoki QR kodini so'rang. Havolani ochib, «Start» "
    "tugmasini bosing — kod yozish shart emas.\n\n"
    "Shartnomangiz allaqachon tuzilgan bo'lsa, pastdagi tugma orqali telefon raqamingizni "
    "yuboring — u avtomatik ulanadi."
)
PENDING_REQUESTS_SHOWN = 10


def get_role_selection_keyboard() -> ReplyKeyboardMarkup:
    """Reply keyboard for role selection."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="🚗 Men Arendatorman"),
                KeyboardButton(text="👤 Men Foydalanuvchiman (Ijarachi)"),
            ]
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def is_own_contact(message) -> bool:
    """True only for the sender's own contact, as sent by the "share my phone" button.

    A contact card can be attached for anyone; when its owner hides their number from search
    (or isn't on Telegram) the card has no user_id at all. The phone it carries is unverified,
    and save_user_phone links driver records by phone, so a missing user_id must be refused,
    not waved through.
    """
    contact = getattr(message, "contact", None)
    sender = getattr(message, "from_user", None)
    if not contact or not sender:
        return False
    contact_user_id = getattr(contact, "user_id", None)
    return isinstance(contact_user_id, int) and contact_user_id == sender.id


def get_phone_kb() -> ReplyKeyboardMarkup:
    """Reply keyboard with request_contact=True. Appears only when phone is needed."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(
                    text="📱 Telefon raqamni yuborish",
                    request_contact=True,
                )
            ]
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


get_contact_request_keyboard = get_phone_kb


def get_webapp_kb(url: str | None = None) -> InlineKeyboardMarkup:
    """Inline WebApp keyboard with dynamic URL."""
    target_url = url or get_webapp_url()
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🚗 Carenda'ni ochish",
                    web_app=WebAppInfo(url=target_url),
                )
            ]
        ]
    )


get_miniapp_inline_keyboard = get_webapp_kb


def get_main_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="🚨 Qarzdorlar ro'yxati"),
                KeyboardButton(text="📥 Excel hisobot"),
            ],
            [
                KeyboardButton(text="📊 Mening obunam"),
            ],
        ],
        resize_keyboard=True,
    )


def get_client_miniapp_inline_keyboard() -> InlineKeyboardMarkup:
    webapp_url = get_webapp_url()
    client_url = f"{webapp_url.rstrip('/')}/client"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📱 To'lov jadvalimni ko'rish",
                    web_app=WebAppInfo(url=client_url),
                )
            ]
        ]
    )


def get_superadmin_inline_keyboard() -> InlineKeyboardMarkup:
    webapp_url = get_webapp_url()
    admin_url = f"{webapp_url.rstrip('/')}/superadmin"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="👑 Superadmin Panelni ochish",
                    web_app=WebAppInfo(url=admin_url),
                )
            ]
        ]
    )


@sync_to_async
def ensure_superadmin_user(from_user) -> User | None:
    if not from_user:
        return None
    tg_id = getattr(from_user, "id", None)
    if not tg_id:
        return None
    existing = User.objects.filter(telegram_id=tg_id).first()
    is_env_admin = is_superadmin_telegram_id(tg_id)
    if not is_env_admin and not (existing and existing.is_superadmin):
        return None

    if existing:
        fields = []
        if not existing.is_superuser:
            existing.is_superuser = True
            fields.append("is_superuser")
        if not existing.is_staff:
            existing.is_staff = True
            fields.append("is_staff")
        if not existing.is_onboarded:
            existing.is_onboarded = True
            fields.append("is_onboarded")
        if not existing.is_registered:
            existing.is_registered = True
            fields.append("is_registered")
        if fields:
            existing.save(update_fields=fields)
        return existing

    from apps.users.authentication import resolve_unique_username

    first_name = getattr(from_user, "first_name", "") or ""
    last_name = getattr(from_user, "last_name", "") or ""
    full_name = (
        f"{first_name} {last_name}".strip() or getattr(from_user, "username", None) or "Superadmin"
    )
    username = resolve_unique_username(
        getattr(from_user, "username", None) or f"tg_{tg_id}", tg_id
    )
    user = User.objects.create(
        telegram_id=tg_id,
        username=username,
        full_name=full_name,
        first_name=first_name,
        last_name=last_name,
        role=User.RoleChoices.ARENDATOR,
        is_superuser=True,
        is_staff=True,
        is_onboarded=True,
        is_registered=True,
    )
    UserSetting.objects.get_or_create(owner=user)
    return user


@sync_to_async
def get_existing_user(user_or_id) -> User | None:
    if isinstance(user_or_id, int):
        tg_id = user_or_id
        from_user = None
    else:
        from_user = user_or_id
        tg_id = getattr(from_user, "id", None) if from_user else None

    if not tg_id:
        return None

    try:
        user = User.objects.get(telegram_id=tg_id)
    except User.DoesNotExist:
        return None

    if from_user:
        first_name = getattr(from_user, "first_name", "") or ""
        last_name = getattr(from_user, "last_name", "") or ""
        full_name = f"{first_name} {last_name}".strip()
        raw_username = getattr(from_user, "username", None)
        fields = []

        if full_name and user.full_name != full_name:
            user.full_name = full_name
            fields.append("full_name")
        if first_name and user.first_name != first_name:
            user.first_name = first_name
            fields.append("first_name")
        if last_name and user.last_name != last_name:
            user.last_name = last_name
            fields.append("last_name")
        if (
            raw_username
            and user.username != raw_username
            and not User.objects.filter(username=raw_username).exclude(pk=user.pk).exists()
        ):
            user.username = raw_username
            fields.append("username")
        if fields:
            user.save(update_fields=fields)

    return user


@sync_to_async
def register_owner_user(from_user, phone_number: str) -> User:
    tg_id = from_user.id
    first_name = from_user.first_name or ""
    last_name = from_user.last_name or ""
    full_name = f"{first_name} {last_name}".strip() or (from_user.username or f"tg_{tg_id}")
    username = from_user.username or f"tg_{tg_id}"

    cleaned_phone = phone_number.strip()
    if not cleaned_phone.startswith("+"):
        cleaned_phone = f"+{cleaned_phone}"

    from apps.users.authentication import resolve_unique_username
    from apps.users.models import SubscriptionSettings

    sub_settings = SubscriptionSettings.get_settings()
    now = timezone.now()
    trial_end = now + timedelta(days=sub_settings.free_duration_days)
    safe_username = resolve_unique_username(username, tg_id)

    user, _created = User.objects.get_or_create(
        telegram_id=tg_id,
        defaults={
            "username": safe_username,
            "full_name": full_name,
            "first_name": first_name,
            "last_name": last_name,
            "phone": cleaned_phone,
            "phone_number": cleaned_phone,
            "telegram_phone": cleaned_phone,
            "role": User.RoleChoices.ARENDATOR,
            "plan": User.Plan.FREE,
            "cars_limit": sub_settings.free_max_contracts,
            "is_registered": True,
            "is_onboarded": True,
            "trial_ends_at": trial_end,
            "expires_at": trial_end,
        },
    )

    user.phone = cleaned_phone
    user.phone_number = cleaned_phone
    user.telegram_phone = cleaned_phone
    user.role = User.RoleChoices.ARENDATOR
    user.is_registered = True
    user.is_onboarded = True
    fields = [
        "phone",
        "phone_number",
        "telegram_phone",
        "role",
        "is_registered",
        "is_onboarded",
    ]
    if full_name and user.full_name != full_name:
        user.full_name = full_name
        fields.append("full_name")
    if first_name and user.first_name != first_name:
        user.first_name = first_name
        fields.append("first_name")
    if last_name and user.last_name != last_name:
        user.last_name = last_name
        fields.append("last_name")
    if (
        from_user.username
        and user.username != from_user.username
        and not User.objects.filter(username=from_user.username).exclude(pk=user.pk).exists()
    ):
        user.username = from_user.username
        fields.append("username")
    user.save(update_fields=fields)

    UserSetting.objects.get_or_create(owner=user)
    return user


@sync_to_async
def save_user_phone(from_user, phone_number: str, as_renter: bool = False) -> User:
    """Saves or updates phone number for user and links matching driver if exists.

    With as_renter (an invite link) someone who is not onboarded yet becomes a registered
    renter right here, without the Mini App form. An onboarded user keeps their role.
    """
    tg_id = from_user.id
    first_name = getattr(from_user, "first_name", "") or ""
    last_name = getattr(from_user, "last_name", "") or ""
    full_name = (
        f"{first_name} {last_name}".strip()
        or getattr(from_user, "username", None)
        or f"tg_{tg_id}"
    )
    username = getattr(from_user, "username", None) or f"tg_{tg_id}"

    cleaned_phone = phone_number.strip()
    if not cleaned_phone.startswith("+"):
        cleaned_phone = f"+{cleaned_phone}"

    from apps.users.authentication import resolve_unique_username

    safe_username = resolve_unique_username(username, tg_id)

    user = User.objects.filter(telegram_id=tg_id).first()
    if not user:
        user = User.objects.create(
            telegram_id=tg_id,
            username=safe_username,
            full_name=full_name,
            first_name=first_name,
            last_name=last_name,
            phone=cleaned_phone,
            phone_number=cleaned_phone,
            telegram_phone=cleaned_phone,
            is_registered=False,
            is_onboarded=False,
        )
    else:
        user.phone = cleaned_phone
        user.phone_number = cleaned_phone
        user.telegram_phone = cleaned_phone
        fields = ["phone", "phone_number", "telegram_phone"]
        if full_name and (not user.full_name or user.full_name.startswith("tg_")):
            user.full_name = full_name
            fields.append("full_name")
        if first_name and not user.first_name:
            user.first_name = first_name
            fields.append("first_name")
        if last_name and not user.last_name:
            user.last_name = last_name
            fields.append("last_name")
        user.save(update_fields=fields)

    if as_renter and not user.is_onboarded:
        user.role = User.RoleChoices.IJARACHI
        user.is_registered = True
        user.is_onboarded = True
        user.save(update_fields=["role", "is_registered", "is_onboarded"])

    # Link every unlinked driver record with this (Telegram-verified) phone number: the
    # same renter can have several, e.g. one per arendator. An arendator who rejected or
    # unlinked this person, or has not answered their request yet, has to approve them first.
    not_approved_by = (
        ArendatorTenant.objects.filter(tenant=user)
        .exclude(status=ArendatorTenant.Status.APPROVED)
        .values("arendator")
    )
    if user.telegram_phone:
        unlinked = Driver.objects.filter(user__isnull=True).exclude(owner__in=not_approved_by)
        for driver in unlinked.select_related("owner"):
            if driver.has_phone(user.telegram_phone):
                driver.user = user
                driver.save(update_fields=["user"])
                # Never demote a working arendator or a superadmin who also rents a car
                # elsewhere. (New web users are provisional arendators until onboarded.)
                is_real_arendator = user.is_onboarded and user.role == User.RoleChoices.ARENDATOR
                if not user.parent_owner and not (user.is_superadmin or is_real_arendator):
                    user.parent_owner = driver.owner
                    user.linked_arendator = driver.owner
                    user.role = User.RoleChoices.IJARACHI
                    user.save(update_fields=["parent_owner", "linked_arendator", "role"])

    UserSetting.objects.get_or_create(owner=user)

    from apps.fleet.services import invalidate_tenant_cache

    owner_id = user.tenant_owner.id if user.tenant_owner else user.id
    invalidate_tenant_cache(owner_id, tg_id)

    return user


# -----------------------------------------------------------------------------
# Handlers
# -----------------------------------------------------------------------------

LOGO_ASSET_PATH = os.path.join(settings.BASE_DIR, "apps", "bot", "assets", "logo.jpg")


async def send_welcome_banner(message: Message, text: str, reply_markup=None):
    """Sends greeting message with clean HTML formatting."""
    return await message.answer(text, parse_mode="HTML", reply_markup=reply_markup)


# Registered before handle_start: CommandStart() also matches /start with a payload.
@router.message(CommandStart(deep_link=True))
async def handle_invite_start(message: Message, state: FSMContext, command: CommandObject):
    """/start a_<invite_code>: someone opened an arendator's invite link or QR code."""
    if not message.from_user:
        return

    payload = command.args or ""
    if not payload.startswith(INVITE_PAYLOAD_PREFIX):
        await handle_start(message, state)
        return

    user = await ensure_superadmin_user(message.from_user)
    user = user or await get_existing_user(message.from_user)
    await show_invite(message, state, user, payload.removeprefix(INVITE_PAYLOAD_PREFIX))


@router.message(CommandStart())
async def handle_start(message: Message, state: FSMContext):
    if not message.from_user:
        return

    tg_id = message.from_user.id
    super_user = await ensure_superadmin_user(message.from_user)
    user = super_user or await get_existing_user(message.from_user)

    user_has_phone = bool(user and (user.phone or user.phone_number))

    # Still registering as a renter: a second /start must neither lose the invite code nor
    # lead them into the arendator registration below.
    current_state = await state.get_state()
    if current_state == RegistrationStates.waiting_for_renter_phone.state and not (
        user_has_phone and user.is_registered
    ):
        await handle_renter_phone_non_contact(message)
        return

    # 1. Agar raqami bo'lmasa: faqat bitta "📱 Telefon raqamni yuborish" tugmasini chiqarish
    if not user_has_phone:
        await state.clear()
        await state.set_state(RegistrationStates.waiting_for_owner_phone)
        prompt_text = (
            f"Assalomu alaykum, <b>{esc(message.from_user.full_name or '')}</b>!\n\n"
            "Tizimdan foydalanish uchun telefon raqamingizni tasdiqlang:"
        )
        await send_welcome_banner(
            message,
            prompt_text,
            reply_markup=get_phone_kb(),
        )
        return

    # 2. Agar bazada raqami allaqachon mavjud bo'lsa:
    await state.clear()

    # Eski pastki tugmalar qolib ketgan bo'lsa, tozalab yuboramiz
    # (o'chirmaymiz, aks holda Telegram tugmalarni qaytarib qo'yadi)
    await message.answer(
        "🚗 <b>Carenda</b>",
        parse_mode="HTML",
        reply_markup=ReplyKeyboardRemove(),
    )

    webapp_url = get_webapp_url()
    if user and user.role in (User.RoleChoices.USER, User.RoleChoices.IJARACHI):
        webapp_url = f"{webapp_url.rstrip('/')}/client"

    kb_buttons = [
        [
            InlineKeyboardButton(
                text="🚗 Carenda'ni ochish",
                web_app=WebAppInfo(url=webapp_url),
            )
        ]
    ]
    kb_buttons += await get_invite_menu_rows(user)

    if is_superadmin_telegram_id(tg_id) or (user and user.is_superuser):
        admin_url = f"{get_webapp_url().rstrip('/')}/superadmin"
        kb_buttons.append(
            [
                InlineKeyboardButton(
                    text="👑 Superadmin Panelni ochish",
                    web_app=WebAppInfo(url=admin_url),
                )
            ]
        )

    super_line = (
        (
            "\n\n👑 <i>Superadmin sifatida boshqaruv paneliga kirish uchun /admin buyrug'idan ham "
            "foydalanishingiz mumkin.</i>"
        )
        if (is_superadmin_telegram_id(tg_id) or (user and user.is_superuser))
        else ""
    )

    welcome_text = (
        f"Assalomu alaykum, <b>{esc(user.full_name or '')}</b>!\n\n"
        f"Carenda tizimiga xush kelibsiz!\n\n"
        f"Quyidagi tugma orqali ilovani oching:{super_line}"
    )

    await send_welcome_banner(
        message,
        welcome_text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_buttons),
    )

    # A renter without a linked contract (never approved, or unlinked by the arendator)
    # needs an invite link. An existing contract can also be linked by sharing their
    # Telegram-verified number: the general contact handler matches it to the arendator's
    # driver records.
    if (
        user
        and user.role in (User.RoleChoices.USER, User.RoleChoices.IJARACHI)
        and not await renter_has_linked_contract(user.id)
    ):
        waiting_for = await get_arendator_names(user.id, ArendatorTenant.Status.PENDING)
        if waiting_for:
            await message.answer(
                f"⏳ Bog'lanish so'rovingiz yuborilgan: <b>{esc(', '.join(waiting_for))}</b>.\n\n"
                "Arendator javob bersa, shu yerga xabar keladi.",
                parse_mode="HTML",
            )
            return
        text = f"📄 Shartnomangiz hali hisobingizga ulanmagan.\n\n{HOW_TO_CONNECT_TEXT}"
        refused_by = await get_arendator_names(user.id, ArendatorTenant.Status.REJECTED)
        if refused_by:
            # Their phone alone does not reconnect them (see save_user_phone).
            text += (
                f"\n\nℹ️ Bog'lanish rad etilgan yoki uzilgan: {', '.join(refused_by)}. Qayta "
                "bog'lanish uchun taklif havolasini oching: arendator tasdiqlasa, bog'lanasiz."
            )
        await message.answer(text, reply_markup=get_phone_kb())


@sync_to_async
def renter_has_linked_contract(user_id: int) -> bool:
    return Driver.objects.filter(user_id=user_id).exists()


@sync_to_async
def get_arendator_names(user_id: int, status: str) -> list[str]:
    links = ArendatorTenant.objects.filter(tenant_id=user_id, status=status).select_related(
        "arendator"
    )
    return [get_display_name(link.arendator) for link in links]


cmd_start = handle_start


@router.message(Command("admin"))
async def handle_admin_command(message: Message):
    if not message.from_user:
        return
    super_user = await ensure_superadmin_user(message.from_user)
    if not super_user:
        await message.answer(
            "⛔ Sizda Superadmin paneliga kirish huquqi mavjud emas.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    await send_welcome_banner(
        message,
        "👑 <b>Carenda Superadmin Paneli</b>\n\n"
        "Arendatorlarni nazorat qilish, hisoblarni muzlatish, obunalarni faollashtirish va "
        "tarif/Paynet sozlamalarini boshqarish uchun quyidagi tugmani bosing:",
        reply_markup=get_superadmin_inline_keyboard(),
    )


# --- Invite links: a renter asks an arendator to connect ---


def get_renter_phone_kb() -> ReplyKeyboardMarkup:
    """Contact button and a way out for someone registering as a renter."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📱 Telefon raqamni yuborish", request_contact=True)],
            [KeyboardButton(text=CANCEL_TEXT)],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


async def get_invite_menu_rows(user: User | None) -> list[list[InlineKeyboardButton]]:
    """Menu rows of an arendator: the invite link and, if any, requests waiting for an answer."""
    if not user or not user.invite_link:
        return []
    rows = [[InlineKeyboardButton(text="🤝 Ijarachi taklif qilish", callback_data="inv_menu")]]
    pending = await sync_to_async(pending_tenant_requests(user.telegram_id).count)()
    if pending:
        text = f"📥 Kutilayotgan so'rovlar ({pending})"
        rows.append([InlineKeyboardButton(text=text, callback_data="inv_pending")])
    return rows


def get_invite_answer(step: str, arendator: User | None) -> str:
    """What to tell whoever opened an invite link, see show_invite."""
    name = f"<b>{esc(get_display_name(arendator))}</b>" if arendator else ""
    return {
        "invalid": (
            "❌ Bu taklif havolasi noto'g'ri yoki eskirgan.\n\n"
            "Arendatoringizdan yangi havola yoki QR kod so'rang."
        ),
        "own_link": (
            "ℹ️ Bu sizning o'z taklif havolangiz. Uni ijarachingizga yuboring: ochishi bilan "
            "sizga bog'lanadi."
        ),
        "phone_needed": (
            f"🤝 {name} sizni ijarachi sifatida taklif qilmoqda.\n\n"
            "Bog'lanish uchun pastdagi tugma orqali telefon raqamingizni yuboring:"
        ),
        "connected": (
            f"✅ Siz {name} bilan bog'landingiz.\n\n"
            "Shartnoma va to'lov jadvalingiz ilovada ko'rinadi."
        ),
        "asked_again": (
            f"⏳ {name} avval siz bilan bog'lanishni bekor qilgan, shuning uchun unga so'rov "
            "yuborildi. Javob bersa, shu yerga xabar keladi."
        ),
        "pending": (
            f"⏳ {name} so'rovingizni hali ko'rib chiqmagan. Javob bersa, shu yerga xabar keladi."
        ),
        "approved": (
            f"✅ Siz {name} bilan allaqachon bog'langansiz.\n\n"
            "Shartnoma va to'lov jadvalingiz ilovada ko'rinadi."
        ),
    }[step]


async def show_invite(message: Message, state: FSMContext, user: User | None, code: str | None):
    """Connects whoever opened an invite link, or tells them what stands in the way."""
    step, arendator = await sync_to_async(check_invite)(code, user)
    link = None
    if step == "can_connect":
        link, changed = await sync_to_async(connect_by_invite)(arendator=arendator, tenant=user)
        approved = link.status == ArendatorTenant.Status.APPROVED
        step = ("connected" if approved else "asked_again") if changed else link.status

    reply_markup = None
    if step == "phone_needed":
        reply_markup = get_renter_phone_kb()
        await state.set_state(RegistrationStates.waiting_for_renter_phone)
        await state.update_data(invite_code=code)
    elif step != "invalid":  # a bad link must not break a registration already in progress
        await state.clear()
    if step in ("connected", "approved") and user.is_ijarachi:
        reply_markup = get_client_miniapp_inline_keyboard()
    await message.answer(
        get_invite_answer(step, arendator), parse_mode="HTML", reply_markup=reply_markup
    )

    if step == "connected":
        await send_new_tenant(message.bot, link)
    elif step == "asked_again":
        await send_tenant_request(message.bot, link)


@router.message(RegistrationStates.waiting_for_renter_phone, F.contact)
async def handle_renter_contact(message: Message, state: FSMContext):
    if not message.from_user or not message.contact:
        return

    if not is_own_contact(message):
        await message.answer(
            "⚠️ Iltimos, boshqa birovning emas, o'zingizning telefon raqamingizni yuboring:",
            reply_markup=get_renter_phone_kb(),
        )
        return

    code = (await state.get_data()).get("invite_code")
    user = await save_user_phone(message.from_user, message.contact.phone_number, as_renter=True)
    await state.clear()
    await message.answer(
        "✅ Telefon raqamingiz qabul qilindi!", reply_markup=ReplyKeyboardRemove()
    )
    if code:
        # Checked again: the arendator may have replaced the link in the meantime.
        await show_invite(message, state, user, code)
    else:
        await handle_start(message, state)


@router.message(RegistrationStates.waiting_for_renter_phone, F.text == CANCEL_TEXT)
async def handle_renter_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Bekor qilindi. Davom etish uchun /start buyrug'ini bosing.",
        reply_markup=ReplyKeyboardRemove(),
    )


@router.message(RegistrationStates.waiting_for_renter_phone)
async def handle_renter_phone_non_contact(message: Message):
    await message.answer(
        (
            "📱 Iltimos, telefon raqamingizni qo'lda yozmasdan, pastdagi <b>«📱 Telefon "
            "raqamni yuborish»</b> tugmasini bosing:"
        ),
        parse_mode="HTML",
        reply_markup=get_renter_phone_kb(),
    )


def build_invite_message(arendator: User) -> tuple[BufferedInputFile, str, InlineKeyboardMarkup]:
    """QR code, caption and buttons of the arendator's current invite link."""
    link = arendator.invite_link
    png = BytesIO()
    # micro=False: phone cameras do not read Micro QR codes.
    segno.make(link, error="m", micro=False).save(png, kind="png", scale=16, border=4)
    text = (
        "🤝 <b>Ijarachi taklif qilish</b>\n\n"
        "«Ulashish» tugmasini bosing va tayyor xabarni ijarachingizga uzating yoki QR kodni "
        "uning telefoni bilan skanerlang.\n\n"
        f"Havola: {esc(link)}\n\n"
        "Ijarachi havolani ochib, telefon raqamini yuborishi bilan sizga bog'lanadi va shu "
        "yerga xabar keladi.\n\n"
        "<i>Havolani faqat ijarachilaringizga bering. «Havolani yangilash» bosilsa, eski "
        "havola va QR kod ishlamay qoladi, bog'langan ijarachilaringiz saqlanadi.</i>"
    )
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📤 Ulashish", callback_data="inv_share"),
                InlineKeyboardButton(text="📋 Nusxalash", copy_text=CopyTextButton(text=link)),
            ],
            [
                InlineKeyboardButton(
                    text="🔄 Havolani yangilash", callback_data=f"inv_new:{arendator.invite_code}"
                )
            ],
        ]
    )
    return BufferedInputFile(png.getvalue(), filename="carenda_taklif.png"), text, keyboard


async def send_invite_message(bot: Bot, arendator: User) -> None:
    photo, text, keyboard = build_invite_message(arendator)
    chat_id = arendator.telegram_id
    try:
        await bot.send_photo(
            chat_id, photo, caption=text, parse_mode="HTML", reply_markup=keyboard
        )
    except TelegramAPIError:
        logger.warning("Could not send the invite QR code, sending the link", exc_info=True)
        await bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=keyboard)


async def get_pressing_arendator(callback: CallbackQuery) -> User | None:
    """The arendator who pressed the button; anyone else is told it is not for them."""
    user = await get_existing_user(callback.from_user.id)
    if user and user.invite_link:
        return user
    await callback.answer("Bu bo'lim faqat arendatorlar uchun.", show_alert=True)
    return None


@router.callback_query(F.data == "inv_menu")
async def handle_invite_menu(callback: CallbackQuery):
    arendator = await get_pressing_arendator(callback)
    if arendator:
        await callback.answer()
        await send_invite_message(callback.bot, arendator)


@router.callback_query(F.data == "inv_share")
async def handle_invite_share(callback: CallbackQuery):
    arendator = await get_pressing_arendator(callback)
    if not arendator:
        return
    text, keyboard = build_invitation(arendator)
    await callback.bot.send_message(
        arendator.telegram_id, text, parse_mode="HTML", reply_markup=keyboard
    )
    await callback.answer(
        "Pastdagi yangi xabar ijarachingiz uchun tayyor. Uni bosib turing, «Uzatish» "
        "(Forward) ni tanlang va ijarachingizga yuboring.",
        show_alert=True,
    )


@router.callback_query(F.data.startswith("inv_new:"))
async def handle_invite_refresh(callback: CallbackQuery):
    current_code = callback.data.partition(":")[2]
    arendator = await sync_to_async(refresh_invite_code)(callback.from_user.id, current_code)
    if arendator is None:
        await callback.answer(
            "Bu havola allaqachon yangilangan. Yangisini «Ijarachi taklif qilish» tugmasi orqali "
            "oling.",
            show_alert=True,
        )
        return

    await callback.answer("✅ Havola yangilandi")
    photo, text, keyboard = build_invite_message(arendator)
    try:
        # In place, so that the old QR code does not stay in the chat.
        await callback.bot.edit_message_media(
            InputMediaPhoto(media=photo, caption=text, parse_mode="HTML"),
            chat_id=callback.message.chat.id,
            message_id=callback.message.message_id,
            reply_markup=keyboard,
        )
    except TelegramAPIError:
        logger.debug("Could not replace the old invite message", exc_info=True)
        await send_invite_message(callback.bot, arendator)


async def edit_pressed_message(callback: CallbackQuery, text: str, reply_markup=None) -> None:
    """Shows the result in the message whose button was pressed.

    Sent through the bot, because an old message comes as InaccessibleMessage, which cannot
    edit itself.
    """
    try:
        await callback.bot.edit_message_text(
            text,
            chat_id=callback.message.chat.id,
            message_id=callback.message.message_id,
            parse_mode="HTML",
            reply_markup=reply_markup,
        )
    except TelegramAPIError:
        logger.debug("Could not update the message of a pressed button", exc_info=True)


async def notify_user(bot: Bot, user: User, text: str, reply_markup=None) -> None:
    """Messages the other side. They may have blocked the bot: the request is saved anyway."""
    try:
        await bot.send_message(
            user.telegram_id, text, parse_mode="HTML", reply_markup=reply_markup
        )
    except TelegramAPIError:
        logger.warning("Could not notify user %s about a link request", user.pk, exc_info=True)


def get_tenant_lines(tenant: User) -> str:
    name = esc(get_display_name(tenant))
    return (
        f'👤 Ijarachi: <a href="tg://user?id={tenant.telegram_id}">{name}</a>\n'
        f"📱 Telefon: {esc(tenant.telegram_phone)}"
    )


async def send_tenant_request(bot: Bot, link: ArendatorTenant) -> None:
    """A renter whom the arendator refused or unlinked asks again: buttons to decide it."""
    buttons = [
        InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"inv_ok:{link.pk}"),
        InlineKeyboardButton(text="❌ Rad etish", callback_data=f"inv_no:{link.pk}"),
    ]
    await notify_user(
        bot,
        link.arendator,
        f"🔔 <b>Bog'lanish so'rovi</b>\n\n{get_tenant_lines(link.tenant)}\n\n"
        "Bu odam bilan bog'lanish uchun sizning tasdig'ingiz kerak. Tasdiqlasangiz, u bilan "
        "shartnoma tuza olasiz.",
        InlineKeyboardMarkup(inline_keyboard=[buttons]),
    )


async def send_new_tenant(bot: Bot, link: ArendatorTenant) -> None:
    """Tells the arendator who has connected. The link may have reached a stranger, so there is
    a button to undo it."""
    cancel = InlineKeyboardButton(
        text="❌ Bog'lanishni bekor qilish", callback_data=f"inv_cut:{link.pk}"
    )
    keyboard = get_miniapp_inline_keyboard()
    keyboard.inline_keyboard.append([cancel])
    await notify_user(
        bot,
        link.arendator,
        f"🤝 <b>Yangi ijarachi bog'landi</b>\n\n{get_tenant_lines(link.tenant)}\n\n"
        "Endi u bilan ilovada shartnoma tuzishingiz mumkin. Uni tanimasangiz, bog'lanishni "
        "bekor qiling.",
        keyboard,
    )


@router.callback_query(F.data.startswith("inv_cut:"))
async def handle_invite_cancel(callback: CallbackQuery):
    """An arendator pressed «Bog'lanishni bekor qilish» under a new renter."""
    link_id = callback.data.partition(":")[2]
    link, cancelled = None, False
    if link_id.isdecimal():
        # As in handle_invite_decision, the ID alone is not trusted.
        link, cancelled = await sync_to_async(cancel_tenant_link)(
            link_id=int(link_id), telegram_id=callback.from_user.id
        )
    if link is None:
        await callback.answer("Bog'lanish topilmadi yoki u sizga tegishli emas.", show_alert=True)
        return
    if link.status == ArendatorTenant.Status.APPROVED:
        await callback.answer(
            "Bu ijarachi bilan shartnoma bor. Uni ilovadagi mashina sahifasida «Telegramdan "
            "uzish» tugmasi bilan uzing.",
            show_alert=True,
        )
        return

    await callback.answer("❌ Bog'lanish bekor qilindi")
    await edit_pressed_message(
        callback, f"❌ <b>Bog'lanish bekor qilindi</b>\n\n{get_tenant_lines(link.tenant)}"
    )
    if cancelled:
        await notify_user(
            callback.bot,
            link.tenant,
            f"❌ <b>{esc(get_display_name(link.arendator))}</b> siz bilan bog'lanishni bekor "
            "qildi.\n\nBu xato bo'lsa, arendator bilan gaplashing va taklif havolasini qayta "
            "oching.",
        )


@router.callback_query(F.data == "inv_pending")
async def handle_pending_requests(callback: CallbackQuery):
    links = await sync_to_async(list)(pending_tenant_requests(callback.from_user.id))
    if not links:
        await callback.answer("Kutilayotgan so'rovlar yo'q.", show_alert=True)
        return
    await callback.answer()
    for link in links[:PENDING_REQUESTS_SHOWN]:
        await send_tenant_request(callback.bot, link)
    if len(links) > PENDING_REQUESTS_SHOWN:
        await callback.bot.send_message(
            callback.from_user.id,
            f"Yana {len(links) - PENDING_REQUESTS_SHOWN} ta so'rov bor. Avval yuqoridagilarga "
            "javob bering.",
        )


@router.callback_query(F.data.startswith(("inv_ok:", "inv_no:")))
async def handle_invite_decision(callback: CallbackQuery):
    """An arendator pressed «Tasdiqlash» or «Rad etish» under a request."""
    action, _, link_id = callback.data.partition(":")
    link, decided = None, False
    if link_id.isdecimal():
        # The ID is not trusted: the link is looked up together with the presser's Telegram ID.
        link, decided = await sync_to_async(decide_tenant_request)(
            link_id=int(link_id),
            telegram_id=callback.from_user.id,
            approve=action == "inv_ok",
        )
    if link is None:
        await callback.answer("So'rov topilmadi yoki u sizga tegishli emas.", show_alert=True)
        return

    approved = link.status == ArendatorTenant.Status.APPROVED
    if decided:
        await callback.answer("✅ Tasdiqlandi" if approved else "❌ Rad etildi")
    else:
        await callback.answer(
            f"Bu so'rovga allaqachon javob berilgan: {link.get_status_display()}.",
            show_alert=True,
        )

    tenant_lines = get_tenant_lines(link.tenant)
    if approved:
        await edit_pressed_message(
            callback,
            f"✅ <b>Tasdiqlandi</b>\n\n{tenant_lines}\n\n"
            "Endi u bilan ilovada shartnoma tuzishingiz mumkin.",
            get_miniapp_inline_keyboard(),
        )
    else:
        await edit_pressed_message(callback, f"❌ <b>Rad etildi</b>\n\n{tenant_lines}")
    if decided:
        await notify_tenant_decision(callback.bot, link)


async def notify_tenant_decision(bot: Bot, link: ArendatorTenant) -> None:
    """Tells the renter how their request was answered, in the bot or in the Mini App."""
    name = f"<b>{esc(get_display_name(link.arendator))}</b>"
    if link.status == ArendatorTenant.Status.APPROVED:
        await notify_user(
            bot,
            link.tenant,
            f"✅ {name} bog'lanish so'rovingizni tasdiqladi.\n\n"
            "Shartnoma va to'lov jadvalingiz ilovada ko'rinadi.",
            get_client_miniapp_inline_keyboard() if link.tenant.is_ijarachi else None,
        )
    else:
        await notify_user(
            bot,
            link.tenant,
            f"❌ {name} bog'lanish so'rovingizni rad etdi.\n\n"
            "Bu xato bo'lsa, arendator bilan gaplashing va taklif havolasini qayta oching.",
        )


# --- Flow A: Arendator ---


@router.message(F.text.func(lambda t: bool(t and "arendator" in t.lower())))
async def handle_choose_owner(message: Message, state: FSMContext):
    try:
        user = await get_existing_user(message.from_user)
        if user and user.is_onboarded:
            # They have a role already, and a renter writes this word about their arendator.
            await handle_fallback_text(message, state)
            return
        await state.set_state(RegistrationStates.waiting_for_owner_phone)
        await message.answer(
            "Arendator sifatida ro'yxatdan o'tish uchun iltimos, "
            "pastdagi tugmani bosib telefon raqamingizni yuboring:",
            reply_markup=get_contact_request_keyboard(),
        )
    except Exception:
        logger.exception("Error in handle_choose_owner")
        await message.answer("Texnik xatolik yuz berdi. Iltimos, /start buyrug'ini bosing.")


@router.message(RegistrationStates.waiting_for_owner_phone, F.contact)
async def handle_owner_contact(message: Message, state: FSMContext):
    if not message.from_user or not message.contact:
        return

    try:
        if not is_own_contact(message):
            await message.answer(
                "⚠️ Iltimos, boshqa birovning emas, o'zingizning telefon raqamingizni yuboring:",
                reply_markup=get_phone_kb(),
            )
            return

        user = await get_existing_user(message.from_user)
        if user and user.is_onboarded and user.is_ijarachi:
            # Registered as a renter in the Mini App after /start had shown this button.
            await handle_general_contact(message, state)
            return

        user = await register_owner_user(message.from_user, message.contact.phone_number)
        await state.clear()

        # Pastdagi tugmani butunlay yo'qotish
        await message.answer(
            "✅ Telefon raqamingiz qabul qilindi!",
            reply_markup=ReplyKeyboardRemove(),
        )

        webapp_url = get_webapp_url()
        kb_buttons = [
            [
                InlineKeyboardButton(
                    text="🚗 Carenda'ni ochish",
                    web_app=WebAppInfo(url=webapp_url),
                )
            ]
        ]
        kb_buttons += await get_invite_menu_rows(user)
        tg_id = message.from_user.id
        if is_superadmin_telegram_id(tg_id) or (user and user.is_superuser):
            admin_url = f"{get_webapp_url().rstrip('/')}/superadmin"
            kb_buttons.append(
                [
                    InlineKeyboardButton(
                        text="👑 Superadmin Panelni ochish",
                        web_app=WebAppInfo(url=admin_url),
                    )
                ]
            )

        # Mini App tugmasini chiqarish
        await message.answer(
            "Endi ilovani ochishingiz mumkin:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_buttons),
        )
    except Exception:
        logger.exception("Error in handle_owner_contact")
        await message.answer("Texnik xatolik yuz berdi. Iltimos, /start buyrug'ini bosing.")


@router.message(RegistrationStates.waiting_for_owner_phone)
async def handle_owner_phone_non_contact(message: Message):
    await message.answer(
        (
            "📱 Iltimos, telefon raqamingizni qo'lda yozmasdan, pastdagi <b>«📱 Telefon "
            "raqamni yuborish»</b> tugmasini bosing:"
        ),
        parse_mode="HTML",
        reply_markup=get_phone_kb(),
    )


# --- Flow B: User (Driver / Ijarachi) ---


@router.message(
    F.text.func(lambda t: bool(t and ("ijarachi" in t.lower() or "foydalanuvchiman" in t.lower())))
)
async def handle_choose_user(message: Message, state: FSMContext):
    try:
        await state.clear()
        user = await get_existing_user(message.from_user)
        if user and user.invite_link:
            await send_invite_message(message.bot, user)
            return
        keyboard = get_phone_kb()
        if not (user and user.is_registered and user.phone):
            # Their contact will register them as a renter, not as an arendator.
            await state.set_state(RegistrationStates.waiting_for_renter_phone)
            keyboard = get_renter_phone_kb()
        await message.answer(f"🔗 {HOW_TO_CONNECT_TEXT}", reply_markup=keyboard)
    except Exception:
        logger.exception("Error in handle_choose_user")
        await message.answer("Texnik xatolik yuz berdi. Iltimos, /start buyrug'ini bosing.")


handle_choose_client = handle_choose_user


# --- Default Fallback Contact handler ---


@router.message(F.contact)
async def handle_general_contact(message: Message, state: FSMContext):
    if not message.from_user or not message.contact:
        return

    if not is_own_contact(message):
        await message.answer(
            "⚠️ Iltimos, boshqa birovning emas, o'zingizning telefon raqamingizni yuboring:",
            reply_markup=get_phone_kb(),
        )
        return

    raw_phone = message.contact.phone_number
    user = await save_user_phone(message.from_user, raw_phone)
    await state.clear()

    webapp_url = get_webapp_url()
    if user and user.role in (User.RoleChoices.USER, User.RoleChoices.IJARACHI):
        webapp_url = f"{webapp_url.rstrip('/')}/client"

    kb_buttons = [
        [
            InlineKeyboardButton(
                text="🚗 Carenda'ni ochish",
                web_app=WebAppInfo(url=webapp_url),
            )
        ]
    ]

    tg_id = message.from_user.id
    if is_superadmin_telegram_id(tg_id) or (user and user.is_superuser):
        admin_url = f"{get_webapp_url().rstrip('/')}/superadmin"
        kb_buttons.append(
            [
                InlineKeyboardButton(
                    text="👑 Superadmin Panelni ochish",
                    web_app=WebAppInfo(url=admin_url),
                )
            ]
        )

    if not user.is_onboarded:
        await message.answer(
            f"✅ Telefon raqamingiz qabul qilindi: <b>{user.phone}</b>.\n\n"
            "Endi Mini App ilovasiga qaytib ro'yxatdan o'tishni yakunlang.",
            parse_mode="HTML",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    # Pastdagi tugmani butunlay yo'qotish
    await message.answer(
        "✅ Telefon raqamingiz qabul qilindi!",
        reply_markup=ReplyKeyboardRemove(),
    )

    # Mini App tugmasini chiqarish
    await message.answer(
        "Endi ilovani ochishingiz mumkin:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_buttons),
    )


handle_contact = handle_general_contact


# --- Arendator Reply Keyboard Commands ---


@router.message(F.text == "🚨 Qarzdorlar ro'yxati")
async def handle_overdue_list(message: Message):
    if not message.from_user:
        return

    user = await get_existing_user(message.from_user.id)
    if not user or not user.is_registered or not user.phone:
        await message.answer(
            "Iltimos, avval /start buyrug'i orqali ro'yxatdan o'ting.",
            reply_markup=get_contact_request_keyboard(),
        )
        return

    if user.role in (User.RoleChoices.USER, User.RoleChoices.IJARACHI):
        await message.answer(
            (
                "Siz foydalanuvchi (ijarachi) maqomidasiz. Ushbu amal faqat arendatorlar uchun "
                "mo'ljallangan."
            ),
            reply_markup=get_client_miniapp_inline_keyboard(),
        )
        return

    tenant_owner = await sync_to_async(lambda: user.tenant_owner)()
    summary_text = await sync_to_async(build_overdue_summary_text)(tenant_owner)

    if not summary_text:
        await message.answer(
            "🎉 <b>Hozircha kechikkan yoki bugungi to'lovlar mavjud emas!</b>\n"
            "Barcha to'lovlar to'liq va o'z vaqtida amalga oshirilgan.",
            parse_mode="HTML",
            reply_markup=ReplyKeyboardRemove(),
        )
        await message.answer(
            "Boshqaruv panelini ochish uchun:",
            reply_markup=get_miniapp_inline_keyboard(),
        )
    else:
        await message.answer(
            summary_text,
            parse_mode="HTML",
            reply_markup=ReplyKeyboardRemove(),
        )
        await message.answer(
            "Boshqaruv panelini ochish uchun:",
            reply_markup=get_miniapp_inline_keyboard(),
        )


@router.message(F.text == "📥 Excel hisobot")
async def handle_excel_export(message: Message):
    if not message.from_user:
        return

    user = await get_existing_user(message.from_user.id)
    if not user or not user.is_registered or not user.phone:
        await message.answer(
            "Iltimos, avval /start buyrug'i orqali ro'yxatdan o'ting.",
            reply_markup=get_contact_request_keyboard(),
        )
        return

    if user.role in (User.RoleChoices.USER, User.RoleChoices.IJARACHI):
        await message.answer(
            (
                "Siz foydalanuvchi (ijarachi) maqomidasiz. Excel hisobot faqat arendatorlar uchun "
                "mo'ljallangan."
            ),
            reply_markup=get_client_miniapp_inline_keyboard(),
        )
        return

    tenant_owner = await sync_to_async(lambda: user.tenant_owner)()
    await message.answer("⏳ Hisobot tayyorlanmoqda, iltimos kuting...")

    excel_bytes = await sync_to_async(generate_tenant_excel_report)(tenant_owner)
    document = BufferedInputFile(excel_bytes, filename="carenda_hisobot.xlsx")

    await message.answer_document(
        document=document,
        caption="📊 <b>Carenda</b> — Mashinalar, shartnomalar va to'lovlar jadvali hisoboti.",
        parse_mode="HTML",
        reply_markup=ReplyKeyboardRemove(),
    )


@router.message(F.text == "📊 Mening obunam")
async def handle_subscription_info(message: Message):
    if not message.from_user:
        return

    user = await get_existing_user(message.from_user.id)
    if not user or not user.is_registered or not user.phone:
        await message.answer(
            "Iltimos, avval /start buyrug'i orqali ro'yxatdan o'ting.",
            reply_markup=get_contact_request_keyboard(),
        )
        return

    if user.role in (User.RoleChoices.USER, User.RoleChoices.IJARACHI):
        await message.answer(
            f"👤 Foydalanuvchi: <b>{esc(user.full_name or '')}</b>\n\n"
            "Sizning shartnomangiz va to'lov jadvalingiz bilan quyidagi tugma orqali "
            "tanishishingiz mumkin:",
            parse_mode="HTML",
            reply_markup=get_client_miniapp_inline_keyboard(),
        )
        return

    @sync_to_async
    def get_user_sub_details():
        from apps.users.models import SubscriptionSettings

        owner = user.tenant_owner
        setting, _ = UserSetting.objects.get_or_create(owner=owner)
        sub_settings = SubscriptionSettings.get_settings()

        if owner.is_standard_plan:
            plan_label = "Standart"
            limit_str = "Cheksiz"
            exp_date = owner.subscription_expires_at or owner.expires_at
        else:
            plan_label = f"Free ({sub_settings.free_duration_days} kun)"
            limit_str = f"{sub_settings.free_max_contracts} ta"
            exp_date = owner.trial_ends_at or owner.expires_at

        used_count = owner.contracts.filter(is_active=True).count()

        now = timezone.now()
        if owner.is_frozen:
            status_badge = "❄️ Muzlatilgan"
            remaining_str = "Muzlatilgan"
        elif owner.is_subscription_active:
            status_badge = "✅ Faol"
            if exp_date and exp_date > now:
                days_left = (exp_date - now).days
                remaining_str = f"{days_left} kun qoldi"
            else:
                remaining_str = "Muddatsiz"
        else:
            status_badge = "❌ Muddati tugagan"
            remaining_str = "Tugagan"

        date_str = (
            timezone.localtime(exp_date).strftime("%d.%m.%Y %H:%M") if exp_date else "Muddatsiz"
        )

        return {
            "full_name": user.full_name or user.username,
            "role": user.get_role_display(),
            "plan_label": plan_label,
            "status_badge": status_badge,
            "usage": f"{used_count} / {limit_str}",
            "percent": round(setting.default_annual_percent),
            "expires_at": f"{date_str} ({remaining_str})",
        }

    info = await get_user_sub_details()
    sub_text = (
        f"📊 <b>Mening Obuna Ma'lumotlarim:</b>\n\n"
        f"👤 Foydalanuvchi: <b>{esc(info['full_name'] or '')}</b>\n"
        f"🛡 Rol: <b>{info['role']}</b>\n"
        f"📦 Tarif: <b>{info['plan_label']}</b> ({info['status_badge']})\n"
        f"🚗 Shartnomalar: <b>{info['usage']}</b>\n"
        f"📈 Standart yillik foiz: <b>{info['percent']}%</b>\n"
        f"⏳ Amal qilish muddati: <b>{info['expires_at']}</b>"
    )

    await message.answer(
        sub_text,
        parse_mode="HTML",
        reply_markup=ReplyKeyboardRemove(),
    )
    await message.answer(
        "Mini App ilovasini ochish:",
        reply_markup=get_miniapp_inline_keyboard(),
    )


def _is_bot_admin(admin_tg_id: int) -> bool:
    if is_superadmin_telegram_id(admin_tg_id):
        return True
    return (
        User.objects.filter(telegram_id=admin_tg_id, role=User.RoleChoices.SUPERADMIN).exists()
        or User.objects.filter(telegram_id=admin_tg_id, is_superuser=True).exists()
    )


@router.callback_query(F.data.startswith("sub_approve:"))
async def handle_sub_approve_callback(callback: CallbackQuery):
    if not callback.from_user:
        return

    admin_tg_id = callback.from_user.id
    admin_username = callback.from_user.username or str(admin_tg_id)

    try:
        sub_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Noto'g'ri so'rov identifikatori.", show_alert=True)
        return

    @sync_to_async
    def do_approve():
        from apps.users.models import SubscriptionRequest
        from apps.users.services import process_subscription_approval

        if not _is_bot_admin(admin_tg_id):
            return "NO_PERMISSION", None

        try:
            sub_req = SubscriptionRequest.objects.select_related("user").get(id=sub_id)
        except SubscriptionRequest.DoesNotExist:
            return "NOT_FOUND", None

        if process_subscription_approval(sub_request=sub_req, reviewer_label=f"@{admin_username}"):
            return "SUCCESS", sub_req
        sub_req.refresh_from_db(fields=["status"])  # somebody else may have just decided
        return "ALREADY_PROCESSED", sub_req

    status_res, sub_req = await do_approve()

    if status_res == "NO_PERMISSION":
        await callback.answer(
            "Sizda ushbu amalni bajarish uchun admin huquqi yo'q!", show_alert=True
        )
        return
    elif status_res == "NOT_FOUND":
        await callback.answer("Obuna so'rovi topilmadi.", show_alert=True)
        return
    elif status_res == "ALREADY_PROCESSED":
        label = sub_req.get_status_display() if sub_req else ""
        await callback.answer(f"Bu so'rov allaqachon ko'rib chiqilgan ({label})!", show_alert=True)
        return

    await callback.answer("✅ Obuna 30 kunga faollashtirildi!", show_alert=False)
    orig_text = esc(callback.message.text or "") if callback.message else ""
    updated_text = (
        f"{orig_text}\n\n✅ <b>Tasdiqlandi (30 kun qo'shildi)</b>\n👮‍♂️ Admin: @{admin_username}"
    )
    try:
        if callback.message:
            await callback.message.edit_text(updated_text, parse_mode="HTML", reply_markup=None)
    except TelegramAPIError:
        logger.debug("Could not update the subscription request message", exc_info=True)


@router.callback_query(F.data.startswith("sub_reject:"))
async def handle_sub_reject_callback(callback: CallbackQuery):
    if not callback.from_user:
        return

    admin_tg_id = callback.from_user.id
    admin_username = callback.from_user.username or str(admin_tg_id)

    try:
        sub_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Noto'g'ri so'rov identifikatori.", show_alert=True)
        return

    @sync_to_async
    def do_reject():
        from apps.users.models import SubscriptionRequest
        from apps.users.services import process_subscription_rejection

        if not _is_bot_admin(admin_tg_id):
            return "NO_PERMISSION", None

        try:
            sub_req = SubscriptionRequest.objects.select_related("user").get(id=sub_id)
        except SubscriptionRequest.DoesNotExist:
            return "NOT_FOUND", None

        if process_subscription_rejection(
            sub_request=sub_req, reviewer_label=f"@{admin_username}"
        ):
            return "SUCCESS", sub_req
        sub_req.refresh_from_db(fields=["status"])  # somebody else may have just decided
        return "ALREADY_PROCESSED", sub_req

    status_res, sub_req = await do_reject()

    if status_res == "NO_PERMISSION":
        await callback.answer(
            "Sizda ushbu amalni bajarish uchun admin huquqi yo'q!", show_alert=True
        )
        return
    elif status_res == "NOT_FOUND":
        await callback.answer("Obuna so'rovi topilmadi.", show_alert=True)
        return
    elif status_res == "ALREADY_PROCESSED":
        label = sub_req.get_status_display() if sub_req else ""
        await callback.answer(f"Bu so'rov allaqachon ko'rib chiqilgan ({label})!", show_alert=True)
        return

    await callback.answer("❌ Obuna so'rovi rad etildi.", show_alert=False)
    orig_text = esc(callback.message.text or "") if callback.message else ""
    updated_text = f"{orig_text}\n\n❌ <b>Rad etildi</b>\n👮‍♂️ Admin: @{admin_username}"
    try:
        if callback.message:
            await callback.message.edit_text(updated_text, parse_mode="HTML", reply_markup=None)
    except TelegramAPIError:
        logger.debug("Could not update the subscription request message", exc_info=True)


# --- Catch-All Fallback Handler (Prevents Silent Bot) ---


@router.message(F.text)
async def handle_fallback_text(message: Message, state: FSMContext):
    if not message.from_user or not message.text:
        return

    try:
        user = await get_existing_user(message.from_user.id)
        if user and user.is_registered and user.phone:
            if user.role in (User.RoleChoices.USER, User.RoleChoices.IJARACHI):
                await message.answer(
                    (
                        "To'lovlar jadvalingiz va shartnomangizni ko'rish uchun pastdagi tugmani "
                        "bosing:"
                    ),
                    reply_markup=get_client_miniapp_inline_keyboard(),
                )
            else:
                keyboard = get_miniapp_inline_keyboard()
                keyboard.inline_keyboard += await get_invite_menu_rows(user)
                await message.answer(
                    "Boshqaruv panelini ochish uchun pastdagi tugmalardan foydalaning:",
                    reply_markup=keyboard,
                )
            return

        await handle_start(message, state)
    except Exception:
        logger.exception("Error in handle_fallback_text")
        await message.answer(
            "Iltimos, davom etish uchun /start buyrug'ini bosing.",
            reply_markup=ReplyKeyboardRemove(),
        )
