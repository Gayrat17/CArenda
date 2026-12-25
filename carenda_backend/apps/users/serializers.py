from rest_framework import serializers

from apps.users.models import (
    PaymentSettings,
    SubscriptionRequest,
    SubscriptionSettings,
    SuperadminAction,
    User,
    UserSetting,
)


class ReminderSettingsSerializer(serializers.ModelSerializer):
    """When the bot reminds of payments, as the arendator has chosen."""

    hour = serializers.IntegerField(
        source="reminder_hour",
        min_value=UserSetting.FIRST_HOUR,
        max_value=UserSetting.LAST_HOUR,
    )
    days_before = serializers.ChoiceField(
        source="reminder_days_before", choices=UserSetting.DAYS_BEFORE
    )
    on_due_day = serializers.BooleanField(source="reminder_on_due_day")
    overdue_every = serializers.ChoiceField(
        source="reminder_overdue_every", choices=UserSetting.OVERDUE_EVERY
    )

    class Meta:
        model = UserSetting
        fields = ["hour", "days_before", "on_due_day", "overdue_every", "daily_summary"]


class UserMeSerializer(serializers.ModelSerializer):
    role = serializers.CharField(read_only=True)
    invite_link = serializers.CharField(read_only=True)
    is_registered = serializers.BooleanField(read_only=True)
    is_onboarded = serializers.BooleanField(read_only=True)
    phone_number = serializers.CharField(read_only=True)
    linked_arendator = serializers.PrimaryKeyRelatedField(read_only=True)
    username = serializers.SerializerMethodField()
    parent_owner = serializers.PrimaryKeyRelatedField(read_only=True)
    parent_owner_name = serializers.SerializerMethodField()
    driver_id = serializers.SerializerMethodField()
    cars_count = serializers.SerializerMethodField()
    cars_limit = serializers.SerializerMethodField()
    free_max_contracts = serializers.SerializerMethodField()
    plan = serializers.SerializerMethodField()
    is_subscription_active = serializers.SerializerMethodField()
    can_add_car = serializers.SerializerMethodField()
    default_annual_percent = serializers.SerializerMethodField()
    reminders = serializers.SerializerMethodField()
    trial_ends_at = serializers.SerializerMethodField()
    subscription_expires_at = serializers.SerializerMethodField()
    is_frozen = serializers.SerializerMethodField()
    remaining_days = serializers.SerializerMethodField()
    is_superuser = serializers.BooleanField(read_only=True)
    is_superadmin = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "telegram_id",
            "username",
            "full_name",
            "phone",
            "phone_number",
            "role",
            "is_superuser",
            "is_superadmin",
            "invite_link",
            "is_registered",
            "is_onboarded",
            "parent_owner",
            "parent_owner_name",
            "linked_arendator",
            "driver_id",
            "plan",
            "cars_limit",
            "cars_count",
            "free_max_contracts",
            "expires_at",
            "is_subscription_active",
            "can_add_car",
            "default_annual_percent",
            "reminders",
            "trial_ends_at",
            "subscription_expires_at",
            "is_frozen",
            "remaining_days",
        ]
        read_only_fields = [
            "id",
            "telegram_id",
            "role",
            "is_superuser",
            "is_staff",
            "is_superadmin",
            "is_frozen",
            "plan",
            "trial_ends_at",
            "subscription_expires_at",
            "expires_at",
            "invite_link",
            "is_registered",
            "is_onboarded",
            "parent_owner",
            "linked_arendator",
            "driver_id",
            "cars_limit",
        ]

    def get_username(self, obj: User) -> str | None:
        if obj.username and not obj.username.startswith("tg_"):
            return obj.username.lstrip("@")
        return None

    def get_parent_owner_name(self, obj: User) -> str | None:
        if obj.parent_owner:
            return (
                obj.parent_owner.full_name or obj.parent_owner.username or str(obj.parent_owner.id)
            )
        return None

    def get_driver_id(self, obj: User) -> int | None:
        # Only renters are linked to a driver record; skip the lookup for everyone else.
        if not obj.is_user:
            return None
        return obj.driver_profiles.values_list("id", flat=True).order_by("id").first()

    def _tenant_cars_count(self, obj: User) -> int:
        # cars_count and can_add_car both need it; count once per serialized user
        cache = self.__dict__.setdefault("_cars_count_cache", {})
        if obj.pk not in cache:
            cache[obj.pk] = obj.tenant_owner.cars.in_fleet().count()
        return cache[obj.pk]

    def get_cars_count(self, obj: User) -> int:
        return self._tenant_cars_count(obj)

    def get_cars_limit(self, obj: User) -> int:
        return obj.tenant_owner.cars_limit

    def get_free_max_contracts(self, obj: User) -> int:
        return SubscriptionSettings.get_settings().free_max_contracts

    def get_plan(self, obj: User) -> str:
        return obj.tenant_owner.plan

    def get_is_subscription_active(self, obj: User) -> bool:
        return obj.tenant_owner.is_subscription_active

    def get_can_add_car(self, obj: User) -> bool:
        return obj.can_add_car_with_count(self._tenant_cars_count(obj))

    def _tenant_settings(self, obj: User) -> UserSetting:
        owner = obj.tenant_owner
        try:
            return owner.settings  # usually already loaded by the authentication
        except UserSetting.DoesNotExist:
            return UserSetting.objects.get_or_create(owner=owner)[0]

    def get_default_annual_percent(self, obj: User) -> str:
        return str(self._tenant_settings(obj).default_annual_percent)

    def get_reminders(self, obj: User) -> dict | None:
        if obj.is_ijarachi:  # when they are reminded is the arendator's own business
            return None
        return ReminderSettingsSerializer(self._tenant_settings(obj)).data

    def get_trial_ends_at(self, obj: User):
        return obj.tenant_owner.trial_ends_at

    def get_subscription_expires_at(self, obj: User):
        return obj.tenant_owner.subscription_expires_at

    def get_is_frozen(self, obj: User) -> bool:
        return obj.tenant_owner.is_frozen

    def get_remaining_days(self, obj: User) -> int:
        owner = obj.tenant_owner
        if owner.is_frozen:
            return 0
        from django.utils import timezone

        now = timezone.now()
        target = owner.subscription_expires_at or owner.trial_ends_at or owner.expires_at
        if not target or now > target:
            return 0
        return max(0, (target - now).days)

    def get_is_superadmin(self, obj: User) -> bool:
        return bool(obj.is_superadmin)


class UserMeUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    default_annual_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, required=False, min_value=0
    )
    reminders = ReminderSettingsSerializer(required=False)


class PaymentSettingsSerializer(serializers.ModelSerializer):
    paynet_qr_image = serializers.SerializerMethodField()

    class Meta:
        model = PaymentSettings
        fields = [
            "id",
            "standart_price",
            "free_max_contracts",
            "free_duration_days",
            "paynet_url",
            "paynet_qr_image",
            "card_number",
            "card_holder",
            "support_telegram",
            "standard_plan_price",
            "updated_at",
        ]

    def get_paynet_qr_image(self, obj: PaymentSettings) -> str | None:
        # Same-origin path ("/media/..."), proxied by Next.js like /api/v1. An absolute URL
        # built from the request would carry the internal backend host (127.0.0.1:8000),
        # since the Next.js rewrite replaces the Host header.
        if not obj.paynet_qr_image:
            return None
        return obj.paynet_qr_image.url


class PaymentSettingsUpdateSerializer(serializers.ModelSerializer):
    standard_plan_price = serializers.IntegerField(required=False, min_value=0)

    class Meta:
        model = PaymentSettings
        fields = [
            "standart_price",
            "free_max_contracts",
            "free_duration_days",
            "paynet_url",
            "paynet_qr_image",
            "card_number",
            "card_holder",
            "support_telegram",
            "standard_plan_price",
        ]
        extra_kwargs = {
            "standart_price": {"required": False, "min_value": 0},
            "free_max_contracts": {"required": False, "min_value": 1},
            "free_duration_days": {"required": False, "min_value": 1},
            "paynet_url": {"required": False, "allow_null": True, "allow_blank": True},
            "paynet_qr_image": {"required": False, "allow_null": True},
            "card_number": {"required": False, "allow_blank": True},
            "card_holder": {"required": False, "allow_blank": True},
            "support_telegram": {"required": False, "allow_blank": True},
        }

    QR_MAX_BYTES = 2 * 1024 * 1024
    # PNG, JPEG, WEBP ("RIFF....WEBP") signatures: the extension alone can be renamed.
    _IMAGE_MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")

    def validate_paynet_qr_image(self, f):
        if f is None:
            return f
        if f.size > self.QR_MAX_BYTES:
            raise serializers.ValidationError("QR rasm hajmi 2 MB dan oshmasligi kerak.")
        head = f.read(12)
        f.seek(0)
        if not (
            head.startswith(self._IMAGE_MAGIC) or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")
        ):
            raise serializers.ValidationError("Faqat PNG, JPG yoki WEBP rasm yuklash mumkin.")
        return f

    def update(self, instance, validated_data):
        if "standard_plan_price" in validated_data and "standart_price" not in validated_data:
            validated_data["standart_price"] = validated_data.pop("standard_plan_price")
        return super().update(instance, validated_data)


SubscriptionSettingsSerializer = PaymentSettingsSerializer
SubscriptionSettingsUpdateSerializer = PaymentSettingsUpdateSerializer


class SubscriptionRequestCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubscriptionRequest
        fields = ["plan_type", "amount", "note"]
        extra_kwargs = {
            "amount": {"required": False},
            "note": {"required": False, "allow_blank": True},
        }


class SubscriptionRequestSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    user_name = serializers.CharField(source="user.full_name", read_only=True)
    user_phone = serializers.CharField(source="user.phone", read_only=True)
    user_username = serializers.CharField(source="user.username", read_only=True)
    plan_display = serializers.CharField(source="get_plan_type_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = SubscriptionRequest
        fields = [
            "id",
            "user_id",
            "plan_type",
            "plan_display",
            "amount",
            "status",
            "status_display",
            "note",
            "admin_note",
            "user_name",
            "user_phone",
            "user_username",
            "created_at",
            "reviewed_at",
        ]


class SuperadminActionSerializer(serializers.ModelSerializer):
    title = serializers.CharField(source="get_kind_display")
    place = serializers.CharField(source="get_place_display")

    class Meta:
        model = SuperadminAction
        fields = [
            "id",
            "kind",
            "title",
            "actor_name",
            "target_name",
            "details",
            "place",
            "created_at",
        ]


class SuperadminArendatorSerializer(serializers.ModelSerializer):
    username = serializers.SerializerMethodField()
    plan = serializers.SerializerMethodField()
    plan_label = serializers.SerializerMethodField()
    cars_count = serializers.SerializerMethodField()
    active_contracts_count = serializers.SerializerMethodField()
    is_subscription_active = serializers.SerializerMethodField()
    status_category = serializers.SerializerMethodField()
    days_delta = serializers.SerializerMethodField()
    expires_date = serializers.SerializerMethodField()
    pending_request = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "telegram_id",
            "username",
            "full_name",
            "phone",
            "plan",
            "plan_label",
            "cars_limit",
            "cars_count",
            "active_contracts_count",
            "is_frozen",
            "is_superuser",
            "is_onboarded",
            "is_subscription_active",
            "status_category",
            "days_delta",
            "date_joined",
            "trial_ends_at",
            "subscription_expires_at",
            "expires_at",
            "expires_date",
            "pending_request",
        ]

    def get_username(self, obj: User) -> str | None:
        if obj.username and not obj.username.startswith("tg_"):
            return obj.username.lstrip("@")
        return None

    def get_plan(self, obj: User) -> str:
        return User.Plan.STANDARD if obj.is_standard_plan else User.Plan.FREE

    def get_plan_label(self, obj: User) -> str:
        return "Standart" if self.get_plan(obj) == "standard" else "Free"

    def get_cars_count(self, obj: User) -> int:
        val = getattr(obj, "annotated_cars_count", None)
        return val if val is not None else obj.cars.in_fleet().count()

    def get_active_contracts_count(self, obj: User) -> int:
        val = getattr(obj, "annotated_active_contracts", None)
        return val if val is not None else obj.contracts.filter(is_active=True).count()

    def get_is_subscription_active(self, obj: User) -> bool:
        return obj.is_subscription_active

    def _expires_at(self, obj: User):
        p = self.get_plan(obj)
        if p == "standard":
            return obj.subscription_expires_at or obj.expires_at
        return obj.trial_ends_at or obj.expires_at

    def get_expires_date(self, obj: User) -> str | None:
        """Expiry as a local (Tashkent) calendar date "YYYY-MM-DD"; a raw UTC datetime
        was rendered verbatim in the superadmin lessor list."""
        from django.utils import timezone

        target = self._expires_at(obj)
        return timezone.localtime(target).date().isoformat() if target else None

    def get_pending_request(self, obj: User) -> dict | None:
        """The payment request waiting for a decision (the list view prefetches it)."""
        waiting = getattr(obj, "waiting_requests", None)
        if waiting is None:
            waiting = obj.subscription_requests.filter(status=SubscriptionRequest.Status.PENDING)
        latest = next(iter(waiting), None)
        if latest is None:
            return None
        return {"id": latest.id, "amount": latest.amount, "created_at": latest.created_at}

    def get_status_category(self, obj: User) -> str:
        if obj.is_frozen:
            return "frozen"
        if not obj.is_subscription_active:
            return "expired"
        return self.get_plan(obj)

    def get_days_delta(self, obj: User) -> int:
        from django.utils import timezone

        target = self._expires_at(obj)
        if not target:
            return 0
        delta = (target - timezone.now()).days
        return delta
