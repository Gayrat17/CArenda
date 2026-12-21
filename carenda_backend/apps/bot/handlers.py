import logging
import os
from datetime import timedelta
from html import escape as esc

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    WebAppInfo,
)
from asgiref.sync import sync_to_async
from django.conf import settings
from django.utils import timezone

from apps.bot.services import build_overdue_summary_text, get_webapp_url
from apps.fleet.excel import generate_tenant_excel_report
from apps.fleet.models import Driver, normalize_phone
from apps.users.models import User, UserSetting, is_superadmin_telegram_id
from apps.users.throttling import (
    CODE_ATTEMPTS_BLOCKED_MESSAGE,
    code_attempts_blocked,
    register_code_failure,
)

logger = logging.getLogger(__name__)
router = Router()


class RegistrationStates(StatesGroup):
    waiting_for_role = State()
    waiting_for_owner_phone = State()
    waiting_for_tenant_code = State()
    waiting_for_user_phone = State()


# Aliases for OnboardingState compatibility
RegistrationStates.waiting_for_code = RegistrationStates.waiting_for_tenant_code
RegistrationStates.waiting_for_phone = RegistrationStates.waiting_for_user_phone
OnboardingState = RegistrationStates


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


def _normalize_code_variants(raw_code: str) -> list[str]:
    clean = raw_code.strip().upper().replace(" ", "")
    variants = [clean]
    if clean.startswith("AR") and "-" not in clean and len(clean) >= 5:
        variants.append(f"AR-{clean[2:]}")
    if clean.startswith("CR") and "-" in clean:
        variants.append(clean.replace("-", ""))
    return list(dict.fromkeys(variants))


@sync_to_async
def find_code_target(code: str) -> dict | None:
    if not code:
        return None
    from django.db.models import Q

    from apps.fleet.models import Contract

    for candidate in _normalize_code_variants(code):
        contract = (
            Contract.objects.filter(invite_code__iexact=candidate, is_active=True)
            .select_related("owner", "car", "driver")
            .first()
        )
        if contract:
            owner = contract.owner
            return {
                "type": "contract",
                "owner": owner,
                "contract": contract,
                "contract_id": contract.id,
                "car_name": contract.car.name if contract.car else None,
                "plate_number": contract.car.plate_number if contract.car else None,
                "driver_name": contract.driver.full_name if contract.driver else None,
                "code": candidate,
            }
        owner = User.objects.filter(
            Q(tenant_code__iexact=candidate) | Q(invite_code__iexact=candidate),
            role=User.RoleChoices.ARENDATOR,
        ).first()
        if owner:
            return {
                "type": "arendator",
                "owner": owner,
                "contract": None,
                "contract_id": None,
                "car_name": None,
                "plate_number": None,
                "driver_name": None,
                "code": candidate,
            }
    return None


@sync_to_async
def find_owner_by_code(code: str) -> User | None:
    if not code:
        return None
    clean = code.strip().upper()
    from django.db.models import Q

    from apps.fleet.models import Contract

    contract = (
        Contract.objects.filter(invite_code__iexact=clean, is_active=True)
        .select_related("owner")
        .first()
    )
    if contract:
        return contract.owner
    return User.objects.filter(
        Q(tenant_code__iexact=clean) | Q(invite_code__iexact=clean),
        role=User.RoleChoices.ARENDATOR,
    ).first()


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
    user.role = User.RoleChoices.ARENDATOR
    user.is_registered = True
    user.is_onboarded = True
    fields = ["phone", "phone_number", "role", "is_registered", "is_onboarded"]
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
def match_and_register_user_driver(
    from_user,
    phone_number: str,
    target_owner_id: int,
    target_contract_id: int | None = None,
    invite_code: str | None = None,
) -> tuple[User | None, str | None]:
    normalized_incoming = normalize_phone(phone_number)
    cleaned_phone = phone_number.strip()
    if not cleaned_phone.startswith("+"):
        cleaned_phone = f"+{cleaned_phone}"

    tg_id = from_user.id
    first_name = from_user.first_name or ""
    last_name = from_user.last_name or ""
    full_name = f"{first_name} {last_name}".strip()
    username = from_user.username or f"tg_{tg_id}"

    from apps.fleet.models import Contract

    matched_driver = None

    # 1. If target_contract_id was provided
    if target_contract_id:
        contract = (
            Contract.objects.filter(id=target_contract_id)
            .select_related("driver", "owner")
            .first()
        )
        if contract and contract.driver:
            matched_driver = contract.driver
            if not matched_driver.phone:
                matched_driver.phone = cleaned_phone
                matched_driver.save(update_fields=["phone"])

    # 2. If no contract or driver not matched yet, search by phone
    if not matched_driver and normalized_incoming:
        drivers = Driver.objects.filter(owner_id=target_owner_id)
        for d in drivers:
            driver_norm_phones = [normalize_phone(p) for p in d.all_phones]
            if normalized_incoming in driver_norm_phones:
                matched_driver = d
                break

    # 3. If invite_code provided and matches a contract
    if not matched_driver and invite_code:
        contract = (
            Contract.objects.filter(invite_code__iexact=invite_code.strip())
            .select_related("driver", "owner")
            .first()
        )
        if contract and contract.driver:
            matched_driver = contract.driver
            if not matched_driver.phone:
                matched_driver.phone = cleaned_phone
                matched_driver.save(update_fields=["phone"])

    if not matched_driver:
        return None, None

    # Never take over a driver record that already belongs to another Telegram account.
    if matched_driver.user_id and getattr(matched_driver.user, "telegram_id", None) != tg_id:
        return None, None

    if matched_driver and matched_driver.full_name:
        full_name = matched_driver.full_name
    elif not full_name:
        full_name = username

    from apps.users.authentication import resolve_unique_username

    safe_username = resolve_unique_username(username, tg_id)

    user, _ = User.objects.get_or_create(
        telegram_id=tg_id,
        defaults={
            "username": safe_username,
            "full_name": full_name,
            "first_name": first_name,
            "last_name": last_name,
            "phone": cleaned_phone,
            "phone_number": cleaned_phone,
            "role": User.RoleChoices.USER,
            "parent_owner_id": target_owner_id,
            "linked_arendator_id": target_owner_id,
            "is_registered": True,
            "is_onboarded": True,
        },
    )

    user.phone = cleaned_phone
    user.phone_number = cleaned_phone
    user.role = User.RoleChoices.USER
    user.parent_owner_id = target_owner_id
    user.linked_arendator_id = target_owner_id
    user.is_registered = True
    user.is_onboarded = True

    fields = [
        "phone",
        "phone_number",
        "role",
        "parent_owner_id",
        "linked_arendator_id",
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

    if matched_driver:
        matched_driver.user = user
        matched_driver.save(update_fields=["user"])

    from apps.fleet.services import invalidate_tenant_cache

    invalidate_tenant_cache(target_owner_id, tg_id)

    return user, (matched_driver.full_name if matched_driver else full_name)


match_and_register_client_driver = match_and_register_user_driver


@sync_to_async
def save_user_phone(from_user, phone_number: str) -> User:
    """Saves or updates phone number for user and links matching driver if exists."""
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
    normalized_incoming = normalize_phone(cleaned_phone)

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
            is_registered=False,
            is_onboarded=False,
        )
    else:
        user.phone = cleaned_phone
        user.phone_number = cleaned_phone
        fields = ["phone", "phone_number"]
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

    # Link every unlinked driver record with this (Telegram-verified) phone number: the
    # same renter can have several, e.g. one per arendator.
    if normalized_incoming:
        for driver in Driver.objects.filter(user__isnull=True).select_related("owner"):
            if normalized_incoming in [normalize_phone(p) for p in driver.all_phones]:
                driver.user = user
                driver.save(update_fields=["user"])
                if not user.parent_owner:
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


@router.message(CommandStart())
async def handle_start(message: Message, state: FSMContext):
    if not message.from_user:
        return

    tg_id = message.from_user.id
    super_user = await ensure_superadmin_user(message.from_user)
    user = super_user or await get_existing_user(message.from_user)

    user_has_phone = bool(user and (user.phone or user.phone_number))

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

    tenant_code_line = (
        f"\n🔑 Maxsus kodingiz: <b>{user.tenant_code}</b>\n"
        if (
            user and getattr(user, "tenant_code", None) and user.role == User.RoleChoices.ARENDATOR
        )
        else ""
    )

    welcome_text = (
        f"Assalomu alaykum, <b>{esc(user.full_name or '')}</b>!\n\n"
        f"Carenda tizimiga xush kelibsiz!{tenant_code_line}"
        f"Quyidagi tugma orqali ilovani oching:{super_line}"
    )

    await send_welcome_banner(
        message,
        welcome_text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_buttons),
    )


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


# --- Flow A: Arendator ---


@router.message(F.text.func(lambda t: bool(t and "arendator" in t.lower())))
async def handle_choose_owner(message: Message, state: FSMContext):
    try:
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
        await state.set_state(RegistrationStates.waiting_for_tenant_code)
        await message.answer(
            (
                "🔑 Iltimos, arendatoringiz bergan maxsus kodni kiriting (masalan: AR-4829 yoki "
                "CR4829):"
            ),
            reply_markup=ReplyKeyboardRemove(),
        )
    except Exception:
        logger.exception("Error in handle_choose_user")
        await message.answer("Texnik xatolik yuz berdi. Iltimos, /start buyrug'ini bosing.")


handle_choose_client = handle_choose_user


@router.message(RegistrationStates.waiting_for_tenant_code, F.text)
async def handle_user_tenant_code(message: Message, state: FSMContext):
    try:
        code = (message.text or "").strip().upper()
        if not code:
            await message.answer(
                "❌ Iltimos, maxsus kodni matn ko'rinishida kiriting (masalan: AR-4829):"
            )
            return

        tg_id = message.from_user.id if message.from_user else None
        if tg_id and await sync_to_async(code_attempts_blocked)(tg_id):
            await message.answer(f"⛔️ {CODE_ATTEMPTS_BLOCKED_MESSAGE}")
            return

        target_info = await find_code_target(code)

        if not target_info:
            if tg_id:
                await sync_to_async(register_code_failure)(tg_id)
            await message.answer(
                "❌ Bunday kodli arendator topilmadi! Kiritilgan maxsus kod xato, iltimos "
                "tekshirib qaytadan kiriting:"
            )
            return

        owner = target_info["owner"]
        await state.update_data(
            target_owner_id=owner.id,
            target_owner_name=owner.full_name or owner.username,
            target_contract_id=target_info.get("contract_id"),
            target_code=target_info.get("code") or code,
        )
        await state.set_state(RegistrationStates.waiting_for_user_phone)

        car_msg = ""
        if target_info.get("car_name"):
            plate = (
                f" ({esc(target_info['plate_number'])})" if target_info.get("plate_number") else ""
            )
            car_msg = f"\n🚗 Shartnoma avtomobili: <b>{esc(target_info['car_name'])}{plate}</b>"

        await message.answer(
            f"✅ Kod tasdiqlandi! Arendator: <b>{esc(owner.full_name or owner.username or '')}</b>"
            f"{car_msg}\n\n"
            "Endi tizim va to'lov eslatmalari ishlashi uchun pastdagi tugma orqali "
            "telefon raqamingizni yuboring:",
            parse_mode="HTML",
            reply_markup=get_contact_request_keyboard(),
        )
    except Exception:
        logger.exception("Error in handle_user_tenant_code")
        await message.answer(
            "Texnik xatolik yuz berdi. Iltimos, /start buyrug'ini bosib qaytadan urinib ko'ring."
        )


handle_client_tenant_code = handle_user_tenant_code


@router.message(RegistrationStates.waiting_for_user_phone, F.contact)
async def handle_user_contact(message: Message, state: FSMContext):
    if not message.from_user or not message.contact:
        return

    try:
        if not is_own_contact(message):
            await message.answer(
                (
                    "⚠️ Iltimos, boshqa birovning emas, o'zingizning telefon raqamingizni pastdagi "
                    "tugma orqali yuboring:"
                ),
                reply_markup=get_contact_request_keyboard(),
            )
            return

        data = await state.get_data()
        target_owner_id = data.get("target_owner_id")
        target_contract_id = data.get("target_contract_id")
        target_code = data.get("target_code")

        if not target_owner_id:
            await state.clear()
            await message.answer(
                "Xatolik yuz berdi. Iltimos, /start buyrug'ini bosib qaytadan boshlang.",
                reply_markup=ReplyKeyboardRemove(),
            )
            return

        raw_phone = message.contact.phone_number
        user, driver_name = await match_and_register_user_driver(
            message.from_user,
            raw_phone,
            target_owner_id,
            target_contract_id=target_contract_id,
            invite_code=target_code,
        )

        if not user:
            await state.clear()
            await message.answer(
                "🚫 Bazada bunday foydalanuvchi yo'q! "
                "Avval arendatoringiz sizni o'z tizimiga kiritishi kerak.\n\n"
                "Boshidan boshlash uchun /start buyrug'ini bosing.",
                reply_markup=ReplyKeyboardRemove(),
            )
            return

        await state.clear()
        success_text = (
            f"✅ Tasdiqlandi! Xush kelibsiz, <b>{esc(driver_name or '')}</b>.\n\n"
            f"🎉 Ro'yxatdan o'tish muvaffaqiyatli yakunlandi! "
            f"Shartnomangiz va to'lovlar jadvalini ko'rish uchun pastdagi tugmani bosing:"
        )
        await message.answer(
            success_text,
            parse_mode="HTML",
            reply_markup=ReplyKeyboardRemove(),
        )
        await message.answer(
            "Mijoz kabinetini ochish:",
            reply_markup=get_client_miniapp_inline_keyboard(),
        )
    except Exception:
        logger.exception("Error in handle_user_contact")
        await message.answer(
            "Texnik xatolik yuz berdi. Iltimos, /start buyrug'ini bosib qaytadan urinib ko'ring.",
            reply_markup=ReplyKeyboardRemove(),
        )


handle_client_contact = handle_user_contact


@router.message(RegistrationStates.waiting_for_user_phone)
async def handle_user_phone_non_contact(message: Message):
    await message.answer(
        (
            "📱 Iltimos, telefon raqamingizni qo'lda yozmasdan, pastdagi <b>«📞 Telefon "
            "raqamni yuborish»</b> tugmasini bosing:"
        ),
        parse_mode="HTML",
        reply_markup=get_contact_request_keyboard(),
    )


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

    current_state = await state.get_state()
    if current_state == RegistrationStates.waiting_for_user_phone.state:
        await handle_user_contact(message, state)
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
            plan_label = "Standart (To'liq)"
            limit_str = "Cheksiz"
            exp_date = owner.subscription_expires_at or owner.expires_at
        else:
            plan_label = f"Free ({sub_settings.free_duration_days} kunlik sinov)"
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
            "tenant_code": owner.tenant_code or "AR-XXXX",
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
        f"🛡 Rol: <b>{info['role']}</b>\n🔑 Maxsus kod: <code>{info['tenant_code']}</code>\n"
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

        if sub_req.status != SubscriptionRequest.Status.PENDING:
            return "ALREADY_PROCESSED", sub_req

        success = process_subscription_approval(
            sub_request=sub_req,
            reviewer_label=f"@{admin_username}",
        )
        return ("SUCCESS" if success else "FAILED"), sub_req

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
    orig_text = callback.message.text or "" if callback.message else ""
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

        if sub_req.status != SubscriptionRequest.Status.PENDING:
            return "ALREADY_PROCESSED", sub_req

        success = process_subscription_rejection(
            sub_request=sub_req,
            reviewer_label=f"@{admin_username}",
        )
        return ("SUCCESS" if success else "FAILED"), sub_req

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
    orig_text = callback.message.text or "" if callback.message else ""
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
        text = message.text.strip()
        # Check if user pasted a valid invite code directly (e.g. AR-V5WX or CRXUQA)
        if 4 <= len(text) <= 16 and any(ch.isalnum() for ch in text):
            target_info = await find_code_target(text)
            if target_info:
                await handle_user_tenant_code(message, state)
                return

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
                await message.answer(
                    "Boshqaruv panelini ochish uchun pastdagi tugmalardan foydalaning:",
                    reply_markup=get_miniapp_inline_keyboard(),
                )
            return

        await handle_start(message, state)
    except Exception:
        logger.exception("Error in handle_fallback_text")
        await message.answer(
            "Iltimos, davom etish uchun /start buyrug'ini bosing.",
            reply_markup=ReplyKeyboardRemove(),
        )
