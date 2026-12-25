import asyncio
import logging
import re
from datetime import timedelta
from html import escape as esc

import segno
from django.conf import settings
from django.db.models import Count, Prefetch, Q, Sum
from django.db.models.functions import Coalesce, TruncMonth
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.bot.services import get_display_name
from apps.bot.tasks import send_tenant_decision_task
from apps.fleet.models import Car, Contract, Driver
from apps.fleet.services import invalidate_tenant_cache, queue_after_commit
from apps.users.authentication import TelegramWebAppAuthentication
from apps.users.journal import Actor, record_action, save_settings
from apps.users.models import (
    PaymentSettings,
    SubscriptionRequest,
    SubscriptionSettings,
    SuperadminAction,
    User,
    UserSetting,
    is_superadmin_telegram_id,
)
from apps.users.permissions import (
    IsArendatorOnly,
    IsOnboarded,
    IsSuperAdmin,
    IsSuperAdminOnly,
)
from apps.users.serializers import (
    PaymentSettingsSerializer,
    PaymentSettingsUpdateSerializer,
    SubscriptionRequestSerializer,
    SubscriptionSettingsSerializer,
    SubscriptionSettingsUpdateSerializer,
    SuperadminActionSerializer,
    SuperadminArendatorSerializer,
    UserMeSerializer,
    UserMeUpdateSerializer,
)
from apps.users.services import (
    decide_tenant_request,
    grant_subscription_by_hand,
    pending_tenant_requests,
    process_subscription_approval,
    process_subscription_rejection,
    set_account_frozen,
)
from apps.users.throttling import AuthRateThrottle, InviteShareThrottle

logger = logging.getLogger(__name__)


def format_uzbek_phone(raw_phone: str) -> str:
    """Formats phone number into normalized +998 XX XXX XX XX representation."""
    digits = re.sub(r"\D", "", str(raw_phone or ""))
    if len(digits) == 9:
        digits = "998" + digits
    elif digits.startswith("8") and len(digits) == 10:
        digits = "998" + digits[1:]
    if digits.startswith("998") and len(digits) == 12:
        return f"+{digits[:3]} {digits[3:5]} {digits[5:8]} {digits[8:10]} {digits[10:12]}"
    if len(digits) >= 9:
        last9 = digits[-9:]
        return f"+998 {last9[:2]} {last9[2:5]} {last9[5:7]} {last9[7:9]}"
    return raw_phone


class MeAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = UserMeSerializer(request.user)
        return Response(serializer.data)

    def patch(self, request):
        serializer = UserMeUpdateSerializer(data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = request.user
        validated_data = serializer.validated_data

        user_fields_to_update = []
        if "full_name" in validated_data:
            user.full_name = validated_data["full_name"]
            user_fields_to_update.append("full_name")

        if user_fields_to_update:
            user.save(update_fields=user_fields_to_update)

        settings_to_update = dict(validated_data.get("reminders", {}))
        if "default_annual_percent" in validated_data:
            settings_to_update["default_annual_percent"] = validated_data["default_annual_percent"]

        if settings_to_update:
            user_role = (user.role or "").lower()
            if (
                user_role not in (User.RoleChoices.ARENDATOR, "owner", User.RoleChoices.SUPERADMIN)
                and not user.is_superadmin
            ):
                return Response(
                    {"error": "Bu sozlamani faqat arendator o'zgartira oladi."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            target_owner = user.tenant_owner
            setting, _ = UserSetting.objects.get_or_create(owner=target_owner)
            for name, value in settings_to_update.items():
                setattr(setting, name, value)
            setting.save(update_fields=list(settings_to_update))
            target_owner.settings = setting  # the response must not show the cached old value

        invalidate_tenant_cache(user.tenant_owner.id, getattr(user, "telegram_id", None))
        response_serializer = UserMeSerializer(user)
        return Response(response_serializer.data)


def notify_admins_of_subscription_request(sub_request: SubscriptionRequest) -> bool:
    bot_token = getattr(settings, "TELEGRAM_BOT_TOKEN", None)
    if not bot_token or bot_token == "dev_bot_token_123456":
        return False

    admin_ids = []
    for sid in getattr(settings, "SUPERADMIN_TELEGRAM_IDS", []) or []:
        if sid not in admin_ids:
            admin_ids.append(sid)
    admin_tg_id = getattr(settings, "ADMIN_TELEGRAM_ID", None)
    if admin_tg_id and admin_tg_id not in admin_ids:
        admin_ids.append(admin_tg_id)

    superadmins = User.objects.filter(
        Q(role=User.RoleChoices.SUPERADMIN) | Q(is_superuser=True),
        telegram_id__isnull=False,
    )
    for sa in superadmins:
        if sa.telegram_id and sa.telegram_id not in admin_ids:
            admin_ids.append(sa.telegram_id)

    if not admin_ids:
        logger.info("No admin Telegram IDs configured for subscription notification.")
        return False

    user = sub_request.user
    plan_name = sub_request.get_plan_type_display()
    amount_str = f"{sub_request.amount:,}".replace(",", " ")
    created_str = timezone.localtime(sub_request.created_at).strftime("%d.%m.%Y %H:%M")

    text = (
        "🔔 <b>Yangi obuna so'rovi (Paynet / Karta)!</b>\n\n"
        f"👤 <b>Arendator:</b> {esc(user.full_name or user.username or '')}"
        f" (@{esc(user.username or 'mavjud emas')})\n"
        f"📱 <b>Telefon:</b> {esc(user.phone or 'kiritilmagan')}\n"
        f"📦 <b>Tarif:</b> <b>{plan_name}</b>\n💰 <b>Summa:</b> <b>{amount_str} UZS</b>\n"
        f"📝 <b>Izoh:</b> {esc((sub_request.note or 'Kiritilmagan')[:500])}\n"
        f"📅 <b>Vaqt:</b> {created_str}\n\n"
        "<i>To'lov kelib tushganini tekshirib, quyidagi tugmalar orqali tasdiqlang:</i>"
    )

    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Tasdiqlash (+30 kun)",
                    callback_data=f"sub_approve:{sub_request.id}",
                ),
                InlineKeyboardButton(
                    text="❌ Rad etish",
                    callback_data=f"sub_reject:{sub_request.id}",
                ),
            ]
        ]
    )

    from aiogram import Bot

    async def _send():
        bot = Bot(token=bot_token)
        try:
            for aid in admin_ids:
                try:
                    await bot.send_message(
                        chat_id=aid,
                        text=text,
                        parse_mode="HTML",
                        reply_markup=keyboard,
                    )
                except Exception as ex:
                    logger.warning(
                        "Failed to send subscription alert to admin %s: %s", aid, ex, exc_info=True
                    )
            return True
        finally:
            await bot.session.close()

    try:
        return asyncio.run(_send())
    except Exception:
        logger.exception("Error sending subscription admin alerts")
        return False


class InviteShareAPIView(APIView):
    """Prepares the arendator's own invitation for the Mini App's share dialog."""

    permission_classes = [IsAuthenticated, IsOnboarded, IsArendatorOnly]
    throttle_classes = [InviteShareThrottle]

    def post(self, request):
        from aiogram import Bot
        from aiogram.exceptions import TelegramAPIError
        from aiogram.utils.token import TokenValidationError

        from apps.bot.services import prepare_invitation

        arendator = request.user
        if not arendator.invite_link:
            return Response(
                {"detail": "Taklif havolasi faqat arendatorlarda bo'ladi."},
                status=status.HTTP_403_FORBIDDEN,
            )

        async def _prepare():
            bot = Bot(token=settings.TELEGRAM_BOT_TOKEN)
            try:
                return await prepare_invitation(bot, arendator)
            finally:
                await bot.session.close()

        try:
            message_id = asyncio.run(_prepare())
        except (TelegramAPIError, TokenValidationError) as e:
            logger.warning("Could not prepare an invitation: %s", e)
            return Response(
                {"detail": "Telegram taklif xabarini tayyorlay olmadi."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({"prepared_message_id": message_id})


class InviteQrAPIView(APIView):
    """The arendator's invite link and its QR code, for the Mini App to show."""

    permission_classes = [IsAuthenticated, IsOnboarded, IsArendatorOnly]

    def get(self, request):
        link = request.user.invite_link
        if not link:
            return Response(
                {"detail": "Taklif havolasi faqat arendatorlarda bo'ladi."},
                status=status.HTTP_403_FORBIDDEN,
            )
        # micro=False: phone cameras do not read Micro QR codes. The white background keeps
        # the code scannable on any page colour.
        qr = segno.make(link, error="m", micro=False)
        return Response(
            {"invite_link": link, "qr": qr.svg_data_uri(scale=8, border=4, light="#fff")}
        )


class TenantRequestsAPIView(APIView):
    """Renters whom the arendator once refused or unlinked and who ask to be connected again."""

    permission_classes = [IsAuthenticated, IsOnboarded, IsArendatorOnly]

    def get(self, request):
        links = pending_tenant_requests(request.user.telegram_id or 0)
        return Response(
            [
                {
                    "id": link.pk,
                    "name": get_display_name(link.tenant),
                    "phone": link.tenant.telegram_phone,
                }
                for link in links
            ]
        )


class TenantRequestDecisionAPIView(APIView):
    """POST {"approve": true | false}: the same answer as under the bot's message."""

    permission_classes = [IsAuthenticated, IsOnboarded, IsArendatorOnly]

    def post(self, request, pk):
        approve = request.data.get("approve") if isinstance(request.data, dict) else None
        if not isinstance(approve, bool):
            return Response(
                {"detail": "Javob ko'rsatilmagan."}, status=status.HTTP_400_BAD_REQUEST
            )
        # Looked up together with the arendator's Telegram ID: another one's is not found
        link, decided = decide_tenant_request(
            link_id=pk, telegram_id=request.user.telegram_id or 0, approve=approve
        )
        if link is None:
            return Response({"detail": "So'rov topilmadi."}, status=status.HTTP_404_NOT_FOUND)
        if not decided:
            answer = link.get_status_display()
            return Response(
                {"detail": f"Bu so'rovga allaqachon javob berilgan: {answer}."},
                status=status.HTTP_409_CONFLICT,
            )
        queue_after_commit(send_tenant_decision_task, link.pk)
        return Response({"status": link.status})


def _panel_actor(request) -> Actor:
    return Actor.of(request.user, SuperadminAction.Place.PANEL)


class PaymentSettingsAPIView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated(), IsSuperAdminOnly()]

    def get(self, request):
        settings_obj = PaymentSettings.get_settings()
        serializer = PaymentSettingsSerializer(settings_obj, context={"request": request})
        return Response(serializer.data)

    def patch(self, request):
        settings_obj = PaymentSettings.get_settings()
        serializer = PaymentSettingsUpdateSerializer(settings_obj, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        save_settings(_panel_actor(request), serializer.save)
        response_serializer = PaymentSettingsSerializer(settings_obj, context={"request": request})
        return Response(response_serializer.data)

    def put(self, request):
        return self.patch(request)


SubscriptionSettingsAPIView = PaymentSettingsAPIView


class SubscriptionRequestAPIView(APIView):
    permission_classes = [IsAuthenticated, IsOnboarded, IsArendatorOnly]

    def get(self, request):
        requests = SubscriptionRequest.objects.filter(user=request.user).order_by("-created_at")
        serializer = SubscriptionRequestSerializer(requests, many=True)
        return Response(serializer.data)

    def post(self, request):
        user = request.user

        # Check existing pending request
        pending = SubscriptionRequest.objects.filter(user=user, status="pending").first()
        if pending:
            return Response(
                {
                    "detail": (
                        "Sizda allaqachon ko'rib chiqilayotgan obuna so'rovi mavjud. "
                        "Iltimos, admin tasdiqlashini kuting."
                    ),
                    "pending_request": SubscriptionRequestSerializer(pending).data,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Standart is the only paid plan, and its price comes from the settings: an amount
        # sent by the client is ignored, otherwise the admin would be shown a forged sum.
        settings_obj = SubscriptionSettings.get_settings()
        note = str(request.data.get("note") or "").strip()

        sub_req = SubscriptionRequest.objects.create(
            user=user,
            plan_type=SubscriptionRequest.PlanType.STANDARD,
            amount=settings_obj.standart_price,
            note=note,
        )

        # Asynchronously or directly notify admin via Telegram
        notify_admins_of_subscription_request(sub_req)

        serializer = SubscriptionRequestSerializer(sub_req)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class SubscriptionStatusAPIView(APIView):
    permission_classes = [IsAuthenticated, IsOnboarded, IsArendatorOnly]

    def get(self, request):
        owner = request.user.tenant_owner
        settings_obj = SubscriptionSettings.get_settings()
        pending = SubscriptionRequest.objects.filter(user=owner, status="pending").first()

        if owner.is_standard_plan:
            plan_code = "standard"
            plan_label = "Standart"
        else:
            plan_code = "free"
            plan_label = "Free"

        now = timezone.now()
        target_expiry = (
            owner.subscription_expires_at
            if plan_code == "standard"
            else (
                owner.trial_ends_at
                or (owner.date_joined + timedelta(days=settings_obj.free_duration_days))
            )
        )
        remaining_days = (
            max(0, (target_expiry - now).days)
            if (target_expiry and owner.is_subscription_active and not owner.is_frozen)
            else 0
        )

        active_contracts_count = owner.contracts.filter(is_active=True).count()
        can_create, cannot_reason = owner.check_can_create_contract()

        return Response(
            {
                "plan": plan_code,
                "plan_label": plan_label,
                "is_active": owner.is_subscription_active,
                "is_frozen": owner.is_frozen,
                "trial_ends_at": owner.trial_ends_at,
                "subscription_expires_at": owner.subscription_expires_at,
                "expires_at": target_expiry,
                "remaining_days": remaining_days,
                "contracts_count": active_contracts_count,
                "active_contracts_count": active_contracts_count,
                "max_contracts": settings_obj.free_max_contracts if plan_code == "free" else 9999,
                "can_create_contract": can_create,
                "cannot_create_reason": cannot_reason,
                "standart_price": settings_obj.standart_price,
                "cars_count": owner.cars.in_fleet().count(),
                "cars_limit": owner.cars_limit,
                "settings": SubscriptionSettingsSerializer(
                    settings_obj, context={"request": request}
                ).data,
                "pending_request": SubscriptionRequestSerializer(pending).data
                if pending
                else None,
            }
        )


class TelegramAuthAPIView(APIView):
    """
    Dedicated endpoint for Telegram Mini App authentication.
    Returns the authenticated user's current status and onboarding state.
    """

    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            # Try authenticating via TelegramWebAppAuthentication if init_data was supplied in body
            init_data = request.data.get("init_data") or request.data.get("initData")
            if init_data:
                auth = TelegramWebAppAuthentication()
                try:
                    res = auth._validate_telegram_init_data(init_data)
                    if res:
                        user = res[0]
                except AuthenticationFailed as e:
                    return Response({"detail": str(e)}, status=status.HTTP_401_UNAUTHORIZED)

        if not user or not user.is_authenticated:
            return Response(
                {"detail": "Avtorizatsiya amalga oshmadi. Telegram initData talab qilinadi."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if is_superadmin_telegram_id(getattr(user, "telegram_id", None)) and not (
            user.is_superuser and user.is_staff and user.is_onboarded
        ):
            user.is_superuser = True
            user.is_staff = True
            user.is_onboarded = True
            user.is_registered = True
            user.save(update_fields=["is_superuser", "is_staff", "is_onboarded", "is_registered"])

        return Response(UserMeSerializer(user).data, status=status.HTTP_200_OK)


class CompleteOnboardingAPIView(APIView):
    """
    Completes user onboarding by setting the role and saving the phone.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        if getattr(user, "is_onboarded", False) and getattr(user, "is_registered", False):
            return Response(
                {
                    "detail": (
                        "Foydalanuvchi allaqachon ro'yxatdan o'tgan va rolni o'zgartirib "
                        "bo'lmaydi."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        role = str(request.data.get("role") or "").strip().lower()
        if role not in (User.RoleChoices.ARENDATOR, User.RoleChoices.IJARACHI, "user", "owner"):
            return Response(
                {
                    "detail": (
                        "Noto'g'ri rol tanlandi. Iltimos, 'arendator' yoki 'ijarachi' tanlang."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if role == "owner":
            role = User.RoleChoices.ARENDATOR
        elif role == "user":
            role = User.RoleChoices.IJARACHI

        raw_phone = str(
            request.data.get("phone_number") or request.data.get("phone") or ""
        ).strip()
        digits = re.sub(r"\D", "", raw_phone)
        if len(digits) < 9:
            return Response(
                {"detail": "Telefon raqami noto'g'ri. Kamida 9 ta raqam kiritilishi lozim."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        formatted_phone = format_uzbek_phone(raw_phone)

        full_name = str(request.data.get("full_name") or "").strip()

        user.role = role
        if role == User.RoleChoices.ARENDATOR:
            user.linked_arendator = None
            user.parent_owner = None
        # An ijarachi is not linked to anyone here: the phone typed in this form is unverified,
        # so matching on it (or on a name) would let anyone claim a contract. Linking happens
        # in the bot, through the arendator's invite link and approval.

        user.phone = formatted_phone
        user.phone_number = formatted_phone
        user.is_onboarded = True
        user.is_registered = True
        if full_name and (not user.full_name or user.full_name.startswith("tg_")):
            user.full_name = full_name

        user.save()
        invalidate_tenant_cache(user.tenant_owner.id, getattr(user, "telegram_id", None))

        return Response(UserMeSerializer(user).data, status=status.HTTP_200_OK)


class LogoutAPIView(APIView):
    """
    Terminates the user's active session and clears server-side caches.
    Accessible without requiring authentication so that expired tokens or
    network errors never block users from logging out.
    """

    permission_classes = [AllowAny]

    def post(self, request):
        user = getattr(request, "user", None)
        if user and getattr(user, "is_authenticated", False):
            try:
                invalidate_tenant_cache(
                    getattr(user, "id", None), getattr(user, "telegram_id", None)
                )
            except Exception as e:
                logger.warning(
                    "Failed to invalidate cache on logout for user %s: %s",
                    user.id,
                    e,
                    exc_info=True,
                )
            try:
                from django.contrib.auth import logout as django_logout

                django_logout(request)
            except Exception:
                logger.warning("Session logout failed", exc_info=True)

        return Response(
            {"detail": "Muvaffaqiyatli chiqildi.", "success": True},
            status=status.HTTP_200_OK,
        )


class SwitchRoleAPIView(APIView):
    """
    Allows a user who mistakenly selected the wrong role or wishes to reset onboarding
    to reset their onboarding and role state safely, so they can re-select arendator or ijarachi.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        if user.is_superuser:
            return Response(
                {"detail": "Superadmin hisobi rolini o'zgartirib bo'lmaydi."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # If user is an arendator and has active contracts with real clients,
        # block the destructive switch

        if user.role == User.RoleChoices.ARENDATOR:
            active_contracts_count = Contract.objects.filter(owner=user, is_active=True).count()
            if active_contracts_count > 0:
                return Response(
                    {
                        "detail": (
                            f"Sizda {active_contracts_count} ta faol shartnoma mavjud "
                            "bo'lgani sababli "
                            "rolni bekor qilib bo'lmaydi. Avval shartnomalarni yopishingiz lozim."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # invite_code stays: the link works only while its arendator is onboarded, and a
        # shared link or printed QR code must not die when the same role is chosen again.
        user.is_onboarded = False
        user.is_registered = False
        user.linked_arendator = None
        user.parent_owner = None
        user.save(
            update_fields=["is_onboarded", "is_registered", "linked_arendator", "parent_owner"]
        )

        invalidate_tenant_cache(user.id, getattr(user, "telegram_id", None))

        return Response(
            {
                "detail": (
                    "Rol muvaffaqiyatli bekor qilindi. Boshlang'ich rol tanlash sahifasiga "
                    "o'tishingiz mumkin."
                ),
                "success": True,
            },
            status=status.HTTP_200_OK,
        )


# =============================================================================
# Superadmin Endpoints (Protected strictly by IsSuperAdmin)
# =============================================================================


def _matches_search(user: User, query: str) -> bool:
    """By name, username or phone; a phone is found however it is stored or typed."""
    phones = [user.phone or "", user.phone_number or ""]
    if query in " ".join([user.full_name or "", user.username or "", *phones]).lower():
        return True
    digits = re.sub(r"[\s()+-]", "", query)
    return digits.isdecimal() and any(digits in re.sub(r"\D", "", phone) for phone in phones)


class SuperadminArendatorsAPIView(APIView):
    """
    Lists all Arendators (lessors) with top KPI metrics, search, and status filter.
    GET /api/superadmin/arendators/?search=...&filter=all|standard|free|expired|frozen
    """

    permission_classes = [IsAuthenticated, IsSuperAdmin]

    def get(self, request):
        base_qs = (
            User.objects.filter(
                role__in=[User.RoleChoices.ARENDATOR, "owner", User.RoleChoices.SUPERADMIN]
            )
            .annotate(
                annotated_cars_count=Count(
                    "cars", filter=~Q(cars__status=Car.Status.TRANSFERRED), distinct=True
                ),
                annotated_active_contracts=Count(
                    "contracts", filter=Q(contracts__is_active=True), distinct=True
                ),
                annotated_total_contracts=Count("contracts", distinct=True),
            )
            .prefetch_related(
                Prefetch(
                    "subscription_requests",
                    queryset=SubscriptionRequest.objects.filter(
                        status=SubscriptionRequest.Status.PENDING
                    ),
                    to_attr="waiting_requests",
                )
            )
            .order_by("-date_joined")
        )

        # Compute global KPIs across all registered Arendators and platform stats
        total_cars = Car.objects.in_fleet().count()
        total_contracts = Contract.objects.count()
        active_contracts = Contract.objects.filter(is_active=True).count()
        total_drivers = Driver.objects.count()

        kpi = {
            "total": 0,
            "standard": 0,
            "free": 0,
            "expired": 0,
            "frozen": 0,
            "pending_requests": SubscriptionRequest.objects.filter(
                status=SubscriptionRequest.Status.PENDING
            ).count(),
            "total_cars": total_cars,
            "total_contracts": total_contracts,
            "active_contracts": active_contracts,
            "total_drivers": total_drivers,
        }
        # A superadmin may also run a fleet; only then is it counted as an arendator.
        all_arendators = [
            u
            for u in base_qs
            if u.role != User.RoleChoices.SUPERADMIN
            or u.annotated_cars_count
            or u.annotated_total_contracts
        ]
        for u in all_arendators:
            kpi["total"] += 1
            if u.is_frozen:
                kpi["frozen"] += 1
            elif not u.is_subscription_active:
                kpi["expired"] += 1
            else:
                if u.is_standard_plan:
                    kpi["standard"] += 1
                else:
                    kpi["free"] += 1

        search_q = str(request.query_params.get("search") or "").strip().lower()
        filter_tab = str(request.query_params.get("filter") or "all").strip().lower()

        filtered = []
        for u in all_arendators:
            if search_q and not _matches_search(u, search_q):
                continue

            if (
                filter_tab == "frozen"
                and not u.is_frozen
                or filter_tab == "expired"
                and (u.is_frozen or u.is_subscription_active)
            ):
                continue
            if filter_tab in ("standard", "free") and (
                u.is_frozen
                or not u.is_subscription_active
                or u.is_standard_plan != (filter_tab == "standard")
            ):
                continue

            filtered.append(u)

        serializer = SuperadminArendatorSerializer(filtered, many=True)
        return Response(
            {
                "kpi": kpi,
                "arendators": serializer.data,
            }
        )


class SuperadminToggleFreezeAPIView(APIView):
    """
    Freezes or unfreezes an Arendator account.
    POST /api/superadmin/arendators/<int:pk>/toggle-freeze/ {"frozen": true|false}
    Without "frozen" the current state is reversed; with it a repeated request changes nothing.
    """

    permission_classes = [IsAuthenticated, IsSuperAdmin]

    def post(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        frozen = request.data.get("frozen")
        if not isinstance(frozen, bool):
            frozen = not target.is_frozen
        if target.pk == request.user.pk and frozen:
            return Response(
                {"detail": "O'zingizning superadmin hisobingizni muzlatib qo'ya olmaysiz."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        set_account_frozen(user=target, frozen=frozen, by=_panel_actor(request))

        msg = (
            f"❄️ {target.full_name or target.username} hisobi muzlatildi."
            if target.is_frozen
            else f"▶️ {target.full_name or target.username} hisobi muzlatishdan chiqarildi."
        )
        return Response(
            {
                "detail": msg,
                "arendator": SuperadminArendatorSerializer(target).data,
            }
        )


class SuperadminGrantSubscriptionAPIView(APIView):
    """
    Activates or extends an Arendator's Standart subscription (+30 days by default).
    POST /api/superadmin/arendators/<int:pk>/grant-subscription/
    """

    permission_classes = [IsAuthenticated, IsSuperAdmin]

    def post(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        try:
            days = int(request.data.get("days") or 30)
            if days < 1 or days > 3650:
                days = 30
        except (ValueError, TypeError):
            days = 30

        request_closed = grant_subscription_by_hand(
            user=target, days=days, by=_panel_actor(request)
        )
        detail = f"✅ Standart obuna {days} kunga faollashtirildi!"
        if request_closed:
            detail += " Kutilayotgan to'lov so'rovi ham yopildi."
        return Response(
            {
                "detail": detail,
                "arendator": SuperadminArendatorSerializer(target).data,
            }
        )


class SuperadminSettingsAPIView(APIView):
    """
    Reads and updates global SubscriptionSettings (pricing, Paynet URL, Paynet QR, card info).
    GET / PUT / PATCH /api/superadmin/settings/
    """

    permission_classes = [IsAuthenticated, IsSuperAdmin]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        settings_obj = SubscriptionSettings.get_settings()
        return Response(
            SubscriptionSettingsSerializer(settings_obj, context={"request": request}).data
        )

    def patch(self, request):
        settings_obj = SubscriptionSettings.get_settings()
        serializer = SubscriptionSettingsUpdateSerializer(
            settings_obj, data=request.data, partial=True
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        save_settings(_panel_actor(request), serializer.save)
        return Response(
            SubscriptionSettingsSerializer(settings_obj, context={"request": request}).data
        )

    def put(self, request):
        return self.patch(request)


class SuperadminSubscriptionRequestsAPIView(APIView):
    """
    Lists incoming payment/subscription requests submitted by Arendators.
    GET /api/superadmin/requests/?status=pending|approved|rejected|all|reviewed
    "reviewed": the last 100 that are no longer waiting, by the time of the decision.
    """

    permission_classes = [IsAuthenticated, IsSuperAdmin]

    def get(self, request):
        status_filter = str(request.query_params.get("status") or "pending").strip().lower()
        qs = SubscriptionRequest.objects.select_related("user").order_by("-created_at")
        if status_filter == "reviewed":
            qs = qs.exclude(status=SubscriptionRequest.Status.PENDING).order_by(
                Coalesce("reviewed_at", "created_at").desc(), "-id"
            )[:100]
        elif status_filter != "all":
            qs = qs.filter(status=status_filter)
        serializer = SubscriptionRequestSerializer(qs, many=True)
        return Response(serializer.data)


class SuperadminIncomeAPIView(APIView):
    """
    GET /api/v1/superadmin/income/: what the approved subscription requests brought in (so'm),
    for all time and by month of the approval, at most the last 12 months, newest first.
    """

    permission_classes = [IsAuthenticated, IsSuperAdmin]

    def get(self, request):
        rows = (
            SubscriptionRequest.objects.filter(status=SubscriptionRequest.Status.APPROVED)
            # The month by the clock in Tashkent, the project's time zone
            .annotate(month=TruncMonth(Coalesce("reviewed_at", "created_at")))
            .values("month")
            .annotate(amount=Sum("amount"), count=Count("id"))
            .order_by()
        )
        income = {f"{r['month']:%Y-%m}": (r["amount"], r["count"]) for r in rows}
        oldest = min(income, default=None)
        day = timezone.localdate().replace(day=1)
        months = []
        while True:
            month = f"{day:%Y-%m}"
            amount, count = income.get(month, (0, 0))
            months.append({"month": month, "amount": amount, "count": count})
            if len(months) == 12 or oldest is None or month <= oldest:
                break
            day = (day - timedelta(days=1)).replace(day=1)
        return Response(
            {
                "total": sum(amount for amount, _ in income.values()),
                "count": sum(count for _, count in income.values()),
                "months": months,
            }
        )


class SuperadminActionsAPIView(APIView):
    """
    GET /api/v1/superadmin/actions/?before=<id>: the journal of what superadmins did, newest
    first; `before` is the last line already shown.
    """

    permission_classes = [IsAuthenticated, IsSuperAdmin]
    PAGE = 30

    def get(self, request):
        rows = SuperadminAction.objects.all()
        before = request.query_params.get("before", "")
        if before.isdecimal():
            rows = rows.filter(pk__lt=int(before))
        rows = list(rows[: self.PAGE + 1])
        return Response(
            {
                "actions": SuperadminActionSerializer(rows[: self.PAGE], many=True).data,
                "has_more": len(rows) > self.PAGE,
            }
        )


def _already_reviewed(sub_req: SubscriptionRequest) -> Response:
    """For a request that another admin (or the bot) has decided, maybe a moment ago."""
    sub_req.refresh_from_db(fields=["status"])
    return Response(
        {"detail": f"Bu so'rov allaqachon ko'rib chiqilgan ({sub_req.get_status_display()})."},
        status=status.HTTP_400_BAD_REQUEST,
    )


class SuperadminApproveRequestAPIView(APIView):
    """
    Approves a pending SubscriptionRequest from Superadmin Web UI.
    POST /api/superadmin/requests/<int:pk>/approve/
    """

    permission_classes = [IsAuthenticated, IsSuperAdmin]

    def post(self, request, pk):
        sub_req = get_object_or_404(SubscriptionRequest.objects.select_related("user"), pk=pk)
        if not process_subscription_approval(sub_request=sub_req, by=_panel_actor(request)):
            return _already_reviewed(sub_req)
        return Response(
            {
                "detail": "✅ To'lov tasdiqlandi va Standart obuna (+30 kun) faollashtirildi!",
                "request": SubscriptionRequestSerializer(sub_req).data,
            }
        )


class SuperadminRejectRequestAPIView(APIView):
    """
    Rejects a pending SubscriptionRequest from Superadmin Web UI.
    POST /api/superadmin/requests/<int:pk>/reject/
    """

    permission_classes = [IsAuthenticated, IsSuperAdmin]

    def post(self, request, pk):
        sub_req = get_object_or_404(SubscriptionRequest.objects.select_related("user"), pk=pk)
        reason = str(request.data.get("reason") or "").strip()
        if not process_subscription_rejection(
            sub_request=sub_req, by=_panel_actor(request), reason=reason
        ):
            return _already_reviewed(sub_req)
        return Response(
            {
                "detail": "❌ To'lov so'rovi rad etildi.",
                "request": SubscriptionRequestSerializer(sub_req).data,
            }
        )


class SuperadminTriggerNotificationsAPIView(APIView):
    """
    Manually triggers both Arendator overdue alerts and Ijarachi payment notifications.
    Strictly protected by IsAuthenticated and IsSuperAdminOnly.
    POST /api/superadmin/trigger-notifications/
    """

    permission_classes = [IsAuthenticated, IsSuperAdminOnly]

    def post(self, request):
        from apps.bot.tasks import (
            send_daily_overdue_alerts_task,
            send_payment_notifications,
        )

        arendator_alerts = send_daily_overdue_alerts_task()
        ijarachi_alerts = send_payment_notifications()
        record_action(
            _panel_actor(request),
            SuperadminAction.Kind.REMINDERS_SENT,
            details=f"Arendatorlarga {arendator_alerts} ta, ijarachilarga {ijarachi_alerts} ta",
        )
        return Response(
            {
                "detail": "Bildirishnoma yuborish vazifasi muvaffaqiyatli bajarildi.",
                "arendator_alerts_sent": arendator_alerts,
                "ijarachi_alerts_sent": ijarachi_alerts,
            }
        )
