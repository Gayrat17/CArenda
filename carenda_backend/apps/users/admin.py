from functools import partial

from django.contrib import admin
from django.contrib.admin.utils import unquote
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.db import transaction

from apps.fleet.services import invalidate_tenant_cache

from .journal import (
    Actor,
    record_account_change,
    record_account_deletion,
    record_action,
    save_settings,
)
from .models import (
    ArendatorTenant,
    SubscriptionRequest,
    SubscriptionSettings,
    SuperadminAction,
    User,
    UserSetting,
)


def _admin_actor(request) -> Actor:
    return Actor.of(request.user, SuperadminAction.Place.ADMIN)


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

    # Every change made here goes to the journal of superadmin actions

    def save_model(self, request, obj, form, change):
        before = User.objects.get(pk=obj.pk) if change else None
        super().save_model(request, obj, form, change)
        by = _admin_actor(request)
        if before is None:
            record_action(by, SuperadminAction.Kind.ACCOUNT_ADDED, obj)
            return
        rights = {"groups": "Guruhlar", "user_permissions": "Alohida ruxsatlar"}
        also = (f"{rights[f]}: o'zgartirildi" for f in form.changed_data if f in rights)
        record_account_change(by, before, tuple(also))
        for telegram_id in {before.telegram_id, obj.telegram_id}:
            invalidate_tenant_cache(obj.id, telegram_id)

    def user_change_password(self, request, id, form_url=""):
        with transaction.atomic():
            before = self.get_object(request, unquote(id))
            response = super().user_change_password(request, id, form_url)
            if before is not None and request.method == "POST":
                record_account_change(_admin_actor(request), before)
        return response

    def delete_model(self, request, obj):
        record_account_deletion(_admin_actor(request), obj)
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        with transaction.atomic():
            for account in queryset:
                record_account_deletion(_admin_actor(request), account)
            super().delete_queryset(request, queryset)


@admin.register(SuperadminAction)
class SuperadminActionAdmin(admin.ModelAdmin):
    """View only: a journal that can be edited proves nothing."""

    list_display = ("created_at", "kind", "actor_name", "target_name", "place")
    list_filter = ("kind", "place", "created_at")
    search_fields = ("actor_name", "target_name", "details")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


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

    def save_model(self, request, obj, form, change):
        save_settings(
            _admin_actor(request), partial(super().save_model, request, obj, form, change)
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
            if process_subscription_approval(req, by=_admin_actor(request)):
                count += 1
        self.message_user(request, f"{count} ta obuna so'rovi tasdiqlandi.")

    @admin.action(description="Tanlangan so'rovlarni rad etish")
    def reject_requests(self, request, queryset):
        from apps.users.services import process_subscription_rejection

        count = 0
        for req in queryset.filter(status=SubscriptionRequest.Status.PENDING):
            if process_subscription_rejection(req, by=_admin_actor(request)):
                count += 1
        self.message_user(request, f"{count} ta obuna so'rovi rad etildi.")
