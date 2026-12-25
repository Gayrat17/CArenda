import secrets
import string
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.utils import timezone


def is_superadmin_telegram_id(telegram_id: int | None) -> bool:
    """Checks whether a Telegram ID is listed in SUPERADMIN_TELEGRAM_IDS or ADMIN_TELEGRAM_ID."""
    if not telegram_id:
        return False
    from django.conf import settings

    try:
        tid = int(telegram_id)
    except (ValueError, TypeError):
        return False
    super_ids = getattr(settings, "SUPERADMIN_TELEGRAM_IDS", []) or []
    admin_id = getattr(settings, "ADMIN_TELEGRAM_ID", None)
    return tid in super_ids or (admin_id is not None and tid == int(admin_id))


def get_default_expires_at():
    return timezone.now() + timedelta(days=60)


INVITE_CODE_LENGTH = 16
INVITE_CODE_MIN_LENGTH = 10
INVITE_CODE_ALPHABET = string.ascii_letters + string.digits
# /start payload of an invite link: a_<invite_code>
INVITE_PAYLOAD_PREFIX = "a_"


def generate_invite_code() -> str:
    """Random code for an arendator's invite link, never derived from an ID or a phone."""
    while True:
        code = "".join(secrets.choice(INVITE_CODE_ALPHABET) for _ in range(INVITE_CODE_LENGTH))
        if not User.objects.filter(invite_code=code).exists():
            return code


def is_valid_invite_code(code: str | None) -> bool:
    """Codes that are too short or contain other characters are refused: they link nobody."""
    return bool(code and len(code) >= INVITE_CODE_MIN_LENGTH and code.isascii() and code.isalnum())


class User(AbstractUser):
    class Plan(models.TextChoices):
        FREE = "free", "Free"
        STANDARD = "standard", "Standart"

    class RoleChoices(models.TextChoices):
        SUPERADMIN = "superadmin", "Super Admin"
        ARENDATOR = "arendator", "Arendator"
        IJARACHI = "ijarachi", "Ijarachi (Mijoz)"
        USER = "user", "Foydalanuvchi (Ijarachi)"

    RoleChoices.OWNER = RoleChoices.ARENDATOR

    role = models.CharField(
        max_length=20,
        choices=RoleChoices.choices,
        default=RoleChoices.ARENDATOR,
        db_index=True,
        verbose_name="Foydalanuvchi roli",
    )
    parent_owner = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="sub_users",
        help_text="If role is user (driver), points to the Arendator owner",
        verbose_name="Arendator rahbari",
    )
    linked_arendator = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ijarachilar",
        help_text="Points to the linked Arendator if role is ijarachi/client",
        verbose_name="Bog'langan Arendator",
    )
    invite_code = models.CharField(
        max_length=32,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
        help_text="Random code of the Arendator's invite link (t.me/<bot>?start=a_<code>)",
        verbose_name="Arendator taklif kodi",
    )
    is_registered = models.BooleanField(
        default=False,
        verbose_name="Ro'yxatdan o'tgan",
        help_text="True only after phone verification in Telegram Bot",
    )
    is_onboarded = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name="Onboarding yakunlangan",
        help_text="True faqat rol tanlanib, telefon tasdiqlangandan so'ng",
    )
    is_frozen = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name="Muzlatilgan (Frozen)",
        help_text="Superadmin tomonidan muzlatilgan yoki to'lov qilinmagan",
    )
    can_monitor_renters = models.BooleanField(
        default=True,
        verbose_name="Mijozlar monitoringi ruxsati",
        help_text="Arendator o'z mijozlarining to'lovlarini va monitoringini ko'rish ruxsati",
    )
    last_overdue_alert_date = models.DateField(
        null=True,
        blank=True,
        verbose_name="Oxirgi qarzdorlik xabari sanasi",
        help_text="Kunlik qarzdorlar xabari bir kunda bir marta yuborilishi uchun",
    )
    telegram_id = models.BigIntegerField(
        unique=True,
        null=True,
        blank=True,
        db_index=True,
        verbose_name="Telegram ID",
    )
    full_name = models.CharField(
        max_length=150,
        blank=True,
        verbose_name="Full Name",
    )
    phone = models.CharField(
        max_length=25,
        blank=True,
        db_index=True,
        verbose_name="Phone Number",
    )
    phone_number = models.CharField(
        max_length=25,
        blank=True,
        default="",
        db_index=True,
        verbose_name="Telefon raqam",
    )
    telegram_phone = models.CharField(
        max_length=25,
        blank=True,
        default="",
        help_text="From the user's own Telegram contact. phone can also be typed by hand.",
        verbose_name="Telegram tasdiqlagan raqam",
    )
    plan = models.CharField(
        max_length=20,
        choices=Plan.choices,
        default=Plan.FREE,
        verbose_name="Subscription Plan",
    )
    cars_limit = models.PositiveIntegerField(
        default=3,
        verbose_name="Cars Limit",
    )
    trial_ends_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Free Trial Ends At",
    )
    subscription_expires_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Paid Subscription Expires At",
    )
    expires_at = models.DateTimeField(
        default=get_default_expires_at,
        verbose_name="Subscription Expires At",
    )

    class Meta:
        verbose_name = "User"
        verbose_name_plural = "Users"
        indexes = [
            models.Index(fields=["role", "is_registered"]),
            models.Index(fields=["parent_owner", "role"]),
        ]

    def save(self, *args, **kwargs):
        if self.role:
            self.role = self.role.lower()
        # Auto-generate the invite code ONLY for arendator if not set
        code_before = self.invite_code
        if self.role == self.RoleChoices.ARENDATOR:
            if not is_valid_invite_code(self.invite_code):
                self.invite_code = generate_invite_code()
        elif self.role not in (self.RoleChoices.ARENDATOR, "owner") and self.invite_code:
            self.invite_code = None
        # save(update_fields=[...]) would silently drop a code changed here, and an invite link
        # built from this instance would then point to a code that is not in the database.
        if kwargs.get("update_fields") is not None and self.invite_code != code_before:
            kwargs["update_fields"] = {*kwargs["update_fields"], "invite_code"}

        # Keep phone and phone_number in sync
        if self.phone and not self.phone_number:
            self.phone_number = self.phone
        elif self.phone_number and not self.phone:
            self.phone = self.phone_number

        # Keep is_registered and is_onboarded in sync
        if self.is_registered and not self.is_onboarded and (self.phone or self.phone_number):
            self.is_onboarded = True
        elif self.is_onboarded and not self.is_registered:
            self.is_registered = True
        if is_superadmin_telegram_id(self.telegram_id):
            self.is_superuser = True
            self.is_staff = True
        if self.is_superuser or self.role == self.RoleChoices.SUPERADMIN:
            self.is_onboarded = True
            self.is_registered = True

        # Free tier trial period calculation (60 days)
        if not self.trial_ends_at:
            base_date = self.date_joined if self.date_joined else timezone.now()
            self.trial_ends_at = base_date + timedelta(days=60)

        # Do not overwrite self.expires_at if already set
        if not self.expires_at:
            self.expires_at = self.subscription_expires_at or self.trial_ends_at

        if (
            self.expires_at
            and self.trial_ends_at
            and self.expires_at < self.trial_ends_at
            and not self.is_standard_plan
        ):
            self.trial_ends_at = self.expires_at

        super().save(*args, **kwargs)

    @property
    def tenant_owner(self):
        """
        Returns the tenant owner for row-level multi-tenancy.
        If user is an ijarachi/driver with parent_owner or linked_arendator, returns that
        arendator.
        Otherwise, returns self.
        """
        if self.role in (self.RoleChoices.USER, self.RoleChoices.IJARACHI):
            return self.linked_arendator or self.parent_owner or self
        return self

    @property
    def invite_link(self) -> str | None:
        """Link (also in the QR code) that a renter opens to ask this arendator to connect."""
        from django.conf import settings

        if not (
            self.is_arendator and self.is_onboarded and is_valid_invite_code(self.invite_code)
        ):
            return None
        payload = f"{INVITE_PAYLOAD_PREFIX}{self.invite_code}"
        return f"https://t.me/{settings.TELEGRAM_BOT_USERNAME}?start={payload}"

    @property
    def is_superadmin(self) -> bool:
        return bool(
            self.role == self.RoleChoices.SUPERADMIN
            or self.is_superuser
            or is_superadmin_telegram_id(self.telegram_id)
        )

    @property
    def is_arendator(self) -> bool:
        return bool(self.role == self.RoleChoices.ARENDATOR)

    @property
    def is_owner(self) -> bool:
        return self.is_arendator

    @property
    def is_ijarachi(self) -> bool:
        return bool(self.role in (self.RoleChoices.IJARACHI, self.RoleChoices.USER))

    @property
    def is_user(self) -> bool:
        return bool(self.role in (self.RoleChoices.USER, self.RoleChoices.IJARACHI))

    @property
    def is_standard_plan(self) -> bool:
        """There are exactly two plans: anything that is not Standart is Free."""
        return self.plan == self.Plan.STANDARD

    @property
    def is_subscription_active(self) -> bool:
        owner = self.tenant_owner
        if owner.is_frozen or not owner.is_active:
            return False
        now = timezone.now()
        if not owner.expires_at or owner.expires_at < now:
            return False
        if owner.is_standard_plan:
            return not (owner.subscription_expires_at and now > owner.subscription_expires_at)
        return not (owner.trial_ends_at and now > owner.trial_ends_at)

    def check_can_create_contract(self) -> tuple[bool, str]:
        owner = self.tenant_owner
        now = timezone.now()
        sub_settings = SubscriptionSettings.get_settings()

        if owner.is_frozen:
            return (
                False,
                "Hisobingiz muzlatilgan. Qayta ochish uchun administrator bilan bog'laning.",
            )

        if not owner.is_subscription_active:
            if not owner.is_standard_plan:
                return (
                    False,
                    (
                        f"Free tarif limiti tugadi (maksimum {sub_settings.free_max_contracts} ta "
                        f"shartnoma yoki {sub_settings.free_duration_days} kunlik muddat). Davom "
                        "etish uchun Standart tarifga o'ting."
                    ),
                )
            return (
                False,
                "Standart tarif obuna muddati tugagan. Davom etish uchun Standart tarifga o'ting.",
            )

        if not owner.is_standard_plan:
            trial_end = owner.trial_ends_at or owner.expires_at
            if trial_end and now > trial_end:
                return (
                    False,
                    (
                        f"Free tarif limiti tugadi (maksimum {sub_settings.free_max_contracts} ta "
                        f"shartnoma yoki {sub_settings.free_duration_days} kunlik muddat). Davom "
                        "etish uchun Standart tarifga o'ting."
                    ),
                )

            active_contracts = owner.contracts.filter(is_active=True).count()
            if active_contracts >= sub_settings.free_max_contracts:
                return (
                    False,
                    (
                        f"Free tarif limiti tugadi (maksimum {sub_settings.free_max_contracts} ta "
                        f"shartnoma yoki {sub_settings.free_duration_days} kunlik muddat). Davom "
                        "etish uchun Standart tarifga o'ting."
                    ),
                )
            return True, ""

        # Standart / Paid tier
        exp = owner.subscription_expires_at or owner.expires_at
        if not exp or now > exp:
            return (
                False,
                "Standart tarif obuna muddati tugagan. Davom etish uchun Standart tarifga o'ting.",
            )

        return True, ""

    @property
    def can_add_car(self) -> bool:
        return self.can_add_car_with_count(self.tenant_owner.cars.in_fleet().count())

    def can_add_car_with_count(self, cars_count: int) -> bool:
        """can_add_car for callers that already counted the tenant's cars (saves a query)."""
        owner = self.tenant_owner
        if not owner.is_subscription_active:
            return False
        if cars_count >= owner.cars_limit:
            return False
        can_create, _ = owner.check_can_create_contract()
        return can_create

    def __str__(self):
        role_label = self.get_role_display() if hasattr(self, "get_role_display") else self.role
        name = self.full_name or self.username or str(self.telegram_id or self.pk)
        return f"{name} ({role_label})"


class UserSetting(models.Model):
    # Reminders go out on the full hour, and never at night
    FIRST_HOUR = 7
    LAST_HOUR = 21
    DAYS_BEFORE = [
        (0, "Eslatilmasin"),
        (1, "1 kun oldin"),
        (3, "3 kun oldin"),
        (5, "5 kun oldin"),
        (7, "7 kun oldin"),
    ]
    OVERDUE_EVERY = [
        (0, "Eslatilmasin"),
        (1, "Har kuni"),
        (3, "3 kunda bir marta"),
        (7, "Haftada bir marta"),
    ]

    owner = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="settings",
        verbose_name="Owner",
    )
    default_annual_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("20.00"),
        verbose_name="Default Annual Percent (%)",
    )
    reminder_hour = models.PositiveSmallIntegerField(
        default=9,
        validators=[MinValueValidator(FIRST_HOUR), MaxValueValidator(LAST_HOUR)],
        verbose_name="Eslatma soati (Toshkent vaqti)",
    )
    reminder_days_before = models.PositiveSmallIntegerField(
        default=7,
        choices=DAYS_BEFORE,
        verbose_name="To'lov kunidan oldin",
    )
    reminder_on_due_day = models.BooleanField(default=True, verbose_name="To'lov kuni")
    reminder_overdue_every = models.PositiveSmallIntegerField(
        default=1,
        choices=OVERDUE_EVERY,
        verbose_name="Muddati o'tganda",
    )
    daily_summary = models.BooleanField(
        default=True,
        verbose_name="Arendatorning o'ziga kunlik ro'yxat",
    )
    # Starts as done: whoever has just joined gets until tomorrow to enter their old contracts,
    # before the bot writes to the renters about the late months.
    reminders_done_on = models.DateField(
        null=True,
        blank=True,
        default=timezone.localdate,
        verbose_name="Eslatmalar yuborib bo'lingan kun",
    )

    class Meta:
        verbose_name = "User Setting"
        verbose_name_plural = "User Settings"

    def __str__(self):
        return f"Settings for {self.owner}"


class SubscriptionSettings(models.Model):
    standart_price = models.PositiveIntegerField(
        default=150000,
        verbose_name="Standart tarif narxi (UZS / oy)",
    )
    free_max_contracts = models.PositiveIntegerField(
        default=3,
        verbose_name="Free tarif maksimal shartnomalar soni",
    )
    free_duration_days = models.PositiveIntegerField(
        default=60,
        verbose_name="Free tarif muddati (kun)",
    )
    paynet_url = models.URLField(
        max_length=500,
        blank=True,
        null=True,
        verbose_name="Paynet to'lov havolasi (P2P / QR URL)",
    )
    paynet_qr_image = models.FileField(
        upload_to="payment_qr/",
        validators=[FileExtensionValidator(["png", "jpg", "jpeg", "webp"])],
        blank=True,
        null=True,
        verbose_name="Paynet QR-kod rasmi",
    )
    card_number = models.CharField(
        max_length=30,
        blank=True,
        default="",
        verbose_name="Karta raqami",
    )
    card_holder = models.CharField(
        max_length=100,
        blank=True,
        default="",
        verbose_name="Karta egasi",
    )
    support_telegram = models.CharField(
        max_length=100,
        blank=True,
        default="",
        verbose_name="Qo'llab-quvvatlash Telegrami (@username)",
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Oxirgi tahrir")

    class Meta:
        verbose_name = "Obuna va To'lov sozlamalari (Superadmin)"
        verbose_name_plural = "Obuna va To'lov sozlamalari"

    @property
    def standard_plan_price(self):
        return self.standart_price

    @standard_plan_price.setter
    def standard_plan_price(self, val):
        self.standart_price = val

    @classmethod
    def get_settings(cls):
        from django.conf import settings

        instance, created = cls.objects.get_or_create(id=1)
        if created:
            instance.paynet_url = getattr(settings, "DEFAULT_PAYNET_URL", "") or None
            instance.card_number = getattr(settings, "DEFAULT_CARD_NUMBER", "")
            instance.card_holder = getattr(settings, "DEFAULT_CARD_HOLDER", "")
            instance.save(update_fields=["paynet_url", "card_number", "card_holder"])
        return instance

    def save(self, *args, **kwargs):
        """Carry a changed free limit over to free tenants that still have the old default.

        ``User.cars_limit`` is copied from ``free_max_contracts`` at registration, so without
        this a raised limit would never reach existing users. Individually set limits differ
        from the old default and are left alone.
        """
        old_limit = (
            SubscriptionSettings.objects.filter(pk=self.pk)
            .values_list("free_max_contracts", flat=True)
            .first()
        )
        with transaction.atomic():
            super().save(*args, **kwargs)
            if old_limit is not None and old_limit != self.free_max_contracts:
                User.objects.filter(plan=User.Plan.FREE, cars_limit=old_limit).update(
                    cars_limit=self.free_max_contracts
                )

    def __str__(self):
        return "Obuna va To'lov sozlamalari (Yagona konfiguratsiya)"


PaymentSettings = SubscriptionSettings


class SubscriptionRequest(models.Model):
    class PlanType(models.TextChoices):
        STANDARD = "standard", "Standart"

    class Status(models.TextChoices):
        PENDING = "pending", "Kutilmoqda"
        APPROVED = "approved", "Tasdiqlandi"
        REJECTED = "rejected", "Rad etildi"

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="subscription_requests",
        verbose_name="Foydalanuvchi",
    )
    plan_type = models.CharField(
        max_length=20,
        choices=PlanType.choices,
        default=PlanType.STANDARD,
        verbose_name="So'ralgan tarif",
    )
    amount = models.PositiveIntegerField(
        default=0,
        verbose_name="To'lov summasi (UZS)",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
        verbose_name="Holati",
    )
    note = models.TextField(
        blank=True,
        default="",
        verbose_name="Mijoz izohi / tranzaksiya",
    )
    admin_note = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="Admin izohi",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
        verbose_name="So'rov vaqti",
    )
    reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Ko'rib chiqilgan vaqt",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Obuna so'rovi"
        verbose_name_plural = "Obuna so'rovlari"
        indexes = [
            models.Index(fields=["user", "status"]),
        ]

    def __str__(self):
        return (
            f"So'rov #{self.id} - {self.user} ({self.get_plan_type_display()}: "
            f"{self.get_status_display()})"
        )


class SuperadminAction(models.Model):
    """
    One line of the journal of what superadmins do. The names are kept as they were then: the
    accounts may be renamed or deleted later.
    """

    class Kind(models.TextChoices):
        REQUEST_APPROVED = "request_approved", "To'lov so'rovi tasdiqlandi"
        REQUEST_REJECTED = "request_rejected", "To'lov so'rovi rad etildi"
        PLAN_GRANTED = "plan_granted", "Tarif berildi"
        FROZEN = "frozen", "Hisob muzlatildi"
        UNFROZEN = "unfrozen", "Hisob qayta ochildi"
        SETTINGS_CHANGED = "settings_changed", "Tarif sozlamalari o'zgardi"
        REMINDERS_SENT = "reminders_sent", "Hammaga eslatma yuborildi"
        ACCOUNT_ADDED = "account_added", "Hisob qo'shildi"
        ACCOUNT_CHANGED = "account_changed", "Hisob o'zgartirildi"
        ACCOUNT_DELETED = "account_deleted", "Hisob o'chirildi"

    class Place(models.TextChoices):
        PANEL = "panel", "Panel"
        BOT = "bot", "Bot"
        ADMIN = "admin", "Django admin"

    kind = models.CharField(max_length=20, choices=Kind.choices, verbose_name="Amal")
    actor = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name="+", verbose_name="Superadmin"
    )
    actor_name = models.CharField(max_length=255, verbose_name="Kim")
    place = models.CharField(max_length=10, choices=Place.choices, verbose_name="Qayerdan")
    target = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name="+", verbose_name="Hisob"
    )
    target_name = models.CharField(max_length=255, blank=True, verbose_name="Kimning hisobi")
    details = models.TextField(blank=True, verbose_name="Tafsilot")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Qachon")

    class Meta:
        verbose_name = "Superadmin amali"
        verbose_name_plural = "Superadmin amallari jurnali"
        ordering = ["-id"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.actor_name}"


class ArendatorTenant(models.Model):
    """Link between an arendator and a renter who opened the arendator's invite link.

    One renter can be linked to several arendators. Contracts are created only while the link
    is approved, which it is at once. A row the arendator has rejected is reused: opening the
    link again makes it pending until they answer.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Kutilmoqda"
        APPROVED = "approved", "Tasdiqlandi"
        REJECTED = "rejected", "Rad etildi"

    arendator = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="tenant_links",
        verbose_name="Arendator",
    )
    tenant = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="arendator_links",
        verbose_name="Ijarachi",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name="Holati",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="So'rov vaqti")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Arendator va ijarachi bog'lanishi"
        verbose_name_plural = "Arendator va ijarachi bog'lanishlari"
        constraints = [
            models.UniqueConstraint(
                fields=["arendator", "tenant"], name="unique_arendator_tenant"
            ),
            models.CheckConstraint(
                condition=~models.Q(arendator=models.F("tenant")),
                name="arendator_tenant_not_self",
            ),
        ]
        indexes = [
            models.Index(fields=["arendator", "status"]),
        ]

    def __str__(self):
        return f"{self.arendator} / {self.tenant}: {self.get_status_display()}"

    @classmethod
    def is_approved(cls, arendator_id: int, tenant_id: int | None) -> bool:
        return (
            tenant_id is not None
            and cls.objects.filter(
                arendator_id=arendator_id, tenant_id=tenant_id, status=cls.Status.APPROVED
            ).exists()
        )
