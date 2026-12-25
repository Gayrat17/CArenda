from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (
    ArendatorTenant,
    SubscriptionRequest,
    SubscriptionSettings,
    User,
    UserSetting,
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = (
        "id",
        "username",
        "full_name",
        "role",
        "is_registered",
        "parent_owner",
        "phone",
        "telegram_id",
        "plan",
        "is_frozen",
        "cars_limit",
        "expires_at",
        "is_subscription_active",
        "is_active",
    )
    list_filter = (
        "role",
        "is_registered",
        "plan",
        "is_frozen",
        "is_active",
        "is_staff",
        "is_superuser",
    )
    search_fields = ("username", "full_name", "phone", "telegram_id", "email")
    ordering = ("-id",)
    raw_id_fields = ("parent_owner",)

    fieldsets = (
        (None, {"fields": ("username", "password")}),
        (
            "Personal info",
            {
                "fields": (
                    "full_name",
                    "first_name",
                    "last_name",
                    "email",
                    "phone",
                    "telegram_id",
                )
            },
        ),
        (
            "Carenda Role & Multi-Tenancy",
            {"fields": ("role", "is_registered", "parent_owner")},
        ),
        (
            "Carenda SaaS Subscription",
            {
                "fields": (
                    "plan",
                    "is_frozen",
                    "cars_limit",
                    "trial_ends_at",
                    "subscription_expires_at",
                    "expires_at",
                )
            },
        ),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                ),
            },
        ),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )


@admin.register(UserSetting)
class UserSettingAdmin(admin.ModelAdmin):
    list_display = ("id", "owner", "default_annual_percent", "reminder_hour")
    search_fields = ("owner__username", "owner__full_name", "owner__phone")
    raw_id_fields = ("owner",)
    readonly_fields = ("reminders_done_on",)


@admin.register(ArendatorTenant)
class ArendatorTenantAdmin(admin.ModelAdmin):
    """View only: a request is decided by its arendator in the bot, not by an admin."""

    list_display = ("id", "arendator", "tenant", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = (
        "arendator__full_name",
        "arendator__phone",
        "tenant__full_name",
        "tenant__phone",
    )
    list_select_related = ("arendator", "tenant")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(SubscriptionSettings)
class SubscriptionSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "standart_price",
        "free_max_contracts",
        "free_duration_days",
        "paynet_url",
        "card_number",
        "card_holder",
        "support_telegram",
        "updated_at",
    )
    fieldsets = (
        (
            "Free tarif sozlamalari",
            {
                "fields": (
                    "free_max_contracts",
                    "free_duration_days",
                )
            },
        ),
        (
            "Standart (Pullik) tarif sozlamalari",
            {"fields": ("standart_price",)},
        ),
        (
            "Paynet Sozlamalari",
            {
                "fields": (
                    "paynet_url",
                    "paynet_qr_image",
                )
            },
        ),
        (
            "Plastik Karta Sozlamalari (Muqobil)",
            {
                "fields": (
                    "card_number",
                    "card_holder",
                )
            },
        ),
        (
            "Qo'llab-quvvatlash",
            {"fields": ("support_telegram",)},
        ),
    )

    def has_add_permission(self, request):
        return not SubscriptionSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SubscriptionRequest)
class SubscriptionRequestAdmin(admin.ModelAdmin):
    """Decided only by the actions: a status changed by hand would give no subscription."""

    list_display = (
        "id",
        "user",
        "plan_type",
        "amount",
        "status",
        "created_at",
        "reviewed_at",
    )
    list_filter = ("status", "plan_type", "created_at")
    search_fields = ("user__username", "user__full_name", "user__phone", "note", "admin_note")
    readonly_fields = [f.name for f in SubscriptionRequest._meta.fields]
    actions = ["approve_requests", "reject_requests"]

    def has_add_permission(self, request):
        return False

    @admin.action(description="Tanlangan so'rovlarni tasdiqlash (30 kun faollashtirish)")
    def approve_requests(self, request, queryset):
        from apps.users.services import process_subscription_approval

        count = 0
        for req in queryset.filter(status=SubscriptionRequest.Status.PENDING):
            if process_subscription_approval(req, reviewer_label=f"Admin {request.user.username}"):
                count += 1
        self.message_user(request, f"{count} ta obuna so'rovi tasdiqlandi.")

    @admin.action(description="Tanlangan so'rovlarni rad etish")
    def reject_requests(self, request, queryset):
        from apps.users.services import process_subscription_rejection

        count = 0
        for req in queryset.filter(status=SubscriptionRequest.Status.PENDING):
            if process_subscription_rejection(
                req, reviewer_label=f"Admin {request.user.username}"
            ):
                count += 1
        self.message_user(request, f"{count} ta obuna so'rovi rad etildi.")
