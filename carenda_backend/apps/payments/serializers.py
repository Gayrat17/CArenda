from decimal import Decimal

from django.conf import settings
from django.urls import reverse
from rest_framework import serializers

from .models import MerchantAccount, Provider, Transaction


def _public_url(path: str) -> str:
    # The Next.js app proxies /api to Django, so the Mini App URL is also the API's public URL.
    return getattr(settings, "WEBAPP_URL", "").rstrip("/") + path


class MerchantAccountSerializer(serializers.ModelSerializer):
    secret_key = serializers.CharField(write_only=True, required=False, max_length=255)
    has_secret_key = serializers.SerializerMethodField()
    webhook_urls = serializers.SerializerMethodField()

    class Meta:
        model = MerchantAccount
        fields = [
            "provider",
            "merchant_id",
            "service_id",
            "secret_key",
            "has_secret_key",
            "test_mode",
            "is_active",
            "webhook_urls",
            "updated_at",
        ]
        read_only_fields = ["updated_at"]

    def get_has_secret_key(self, obj) -> bool:
        return bool(obj.secret_key)

    def get_webhook_urls(self, obj) -> dict:
        """What the arendator pastes into the Click / Payme merchant cabinet."""
        if obj.provider == Provider.CLICK:
            return {
                "prepare_url": _public_url(
                    reverse("payments-click-prepare", args=[obj.public_id])
                ),
                "complete_url": _public_url(
                    reverse("payments-click-complete", args=[obj.public_id])
                ),
            }
        return {"endpoint_url": _public_url(reverse("payments-payme", args=[obj.public_id]))}

    def validate(self, attrs):
        provider = attrs.get("provider") or getattr(self.instance, "provider", None)
        service_id = attrs.get("service_id", getattr(self.instance, "service_id", ""))
        if provider == Provider.CLICK and not service_id:
            raise serializers.ValidationError({"service_id": "Click uchun Service ID kerak."})
        if not self.instance and not attrs.get("secret_key"):
            raise serializers.ValidationError({"secret_key": "Maxfiy kalitni kiriting."})
        for field in ("merchant_id", "service_id", "secret_key"):
            if field in attrs:
                attrs[field] = attrs[field].strip()
        return attrs


class CheckoutSubscriptionSerializer(serializers.Serializer):
    provider = serializers.ChoiceField(choices=Provider.choices)


class CheckoutRentSerializer(serializers.Serializer):
    provider = serializers.ChoiceField(choices=Provider.choices)
    installment_id = serializers.IntegerField(min_value=1)
    amount_usd = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("0.01"), required=False
    )


class TransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transaction
        fields = [
            "id",
            "purpose",
            "provider",
            "state",
            "amount",
            "usd_amount",
            "exchange_rate",
            "installment",
            "perform_time",
            "created_at",
        ]
        read_only_fields = fields
