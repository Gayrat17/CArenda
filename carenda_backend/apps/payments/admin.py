from django import forms
from django.contrib import admin

from .models import MerchantAccount, Transaction


class MerchantAccountForm(forms.ModelForm):
    """The stored key is never sent to the browser; an empty field keeps it."""

    secret_key = forms.CharField(
        label="Maxfiy kalit",
        max_length=255,
        required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Saqlangan kalit ko'rsatilmaydi. O'zgarmasin desangiz, bo'sh qoldiring.",
    )

    def clean_secret_key(self):
        key = self.cleaned_data["secret_key"] or self.instance.secret_key
        if not key:
            raise forms.ValidationError("Maxfiy kalitni kiriting.")
        return key


@admin.register(MerchantAccount)
class MerchantAccountAdmin(admin.ModelAdmin):
    form = MerchantAccountForm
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
    """View only: it is the record of money that Click or Payme has moved."""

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

    def has_delete_permission(self, request, obj=None):
        return False
