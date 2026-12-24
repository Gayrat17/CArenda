from django.contrib import admin

from .models import MerchantAccount, Transaction


@admin.register(MerchantAccount)
class MerchantAccountAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "provider",
        "owner",
        "merchant_id",
        "service_id",
        "test_mode",
        "is_active",
    )
    list_filter = ("provider", "is_active", "test_mode")
    search_fields = ("merchant_id", "owner__full_name", "owner__username")
    readonly_fields = ("public_id", "created_at", "updated_at")
    raw_id_fields = ("owner",)


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "purpose",
        "provider",
        "user",
        "amount",
        "usd_amount",
        "state",
        "provider_transaction_id",
        "created_at",
    )
    list_filter = ("purpose", "provider", "state")
    search_fields = ("id", "provider_transaction_id", "user__full_name", "user__username")
    raw_id_fields = ("user", "installment", "subscription_request", "merchant")
    readonly_fields = [f.name for f in Transaction._meta.fields]

    def has_add_permission(self, request):
        return False
