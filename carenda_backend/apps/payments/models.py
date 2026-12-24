import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class Provider(models.TextChoices):
    CLICK = "click", "Click"
    PAYME = "payme", "Payme"


class MerchantAccount(models.Model):
    """
    Click or Payme merchant credentials.

    owner = NULL is Carenda's own account: arendators pay their subscription into it.
    owner = an arendator is that arendator's own account: their renters' monthly payments go
    straight to it, so Carenda never holds the renters' money.
    """

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="merchant_accounts",
        verbose_name="Arendator (bo'sh = Carenda)",
    )
    provider = models.CharField(max_length=10, choices=Provider.choices, verbose_name="Provayder")
    # Goes into the webhook URLs, so a callback can only reach the account it was set up for.
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    merchant_id = models.CharField(
        max_length=64,
        verbose_name="Merchant ID",
        help_text="Click: merchant_id. Payme: kassa ID si.",
    )
    service_id = models.CharField(
        max_length=64,
        blank=True,
        default="",
        verbose_name="Service ID (faqat Click)",
    )
    secret_key = models.CharField(
        max_length=255,
        verbose_name="Maxfiy kalit",
        help_text="Click: secret key. Payme: kassa kaliti (test yoki prod).",
    )
    test_mode = models.BooleanField(
        default=False,
        verbose_name="Test rejimi (Payme test kassasi)",
    )
    is_active = models.BooleanField(default=True, verbose_name="Faol")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Merchant hisobi"
        verbose_name_plural = "Merchant hisoblari"
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "provider"], name="uniq_merchant_owner_provider"
            ),
            models.UniqueConstraint(
                fields=["provider"],
                condition=Q(owner__isnull=True),
                name="uniq_platform_merchant_provider",
            ),
        ]

    def __str__(self):
        who = self.owner or "Carenda"
        return f"{self.get_provider_display()} — {who}"


class Transaction(models.Model):
    """One checkout attempt. Its id is the order number Click/Payme send back to us."""

    class Purpose(models.TextChoices):
        SUBSCRIPTION = "subscription", "Obuna"
        RENT = "rent", "Ijara to'lovi"

    class State(models.TextChoices):
        CREATED = "created", "Yaratildi"
        PENDING = "pending", "Provayderda kutilmoqda"
        PAID = "paid", "To'landi"
        CANCELLED = "cancelled", "Bekor qilindi"

    purpose = models.CharField(max_length=20, choices=Purpose.choices, db_index=True)
    provider = models.CharField(max_length=10, choices=Provider.choices)
    merchant = models.ForeignKey(
        MerchantAccount, on_delete=models.PROTECT, related_name="transactions"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="online_payments",
        verbose_name="To'lovchi",
    )
    installment = models.ForeignKey(
        "fleet.Payment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="online_transactions",
        verbose_name="Oylik to'lov",
    )
    subscription_request = models.OneToOneField(
        "users.SubscriptionRequest",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="online_transaction",
    )
    # Whole so'm. Payme works in tiyin (x100), Click in so'm.
    amount = models.PositiveBigIntegerField(verbose_name="Summa (so'm)")
    # Rent only: the USD sum credited to the installment and the rate locked at checkout.
    usd_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    exchange_rate = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    state = models.CharField(
        max_length=20, choices=State.choices, default=State.CREATED, db_index=True
    )
    provider_transaction_id = models.CharField(max_length=64, blank=True, default="")
    # Payme reports its own millisecond timestamps back to it; keep them as received.
    provider_create_time = models.BigIntegerField(null=True, blank=True)
    perform_time = models.DateTimeField(null=True, blank=True)
    cancel_time = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.SmallIntegerField(null=True, blank=True)
    error_note = models.CharField(max_length=255, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Onlayn to'lov"
        verbose_name_plural = "Onlayn to'lovlar"
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "provider_transaction_id"],
                condition=~Q(provider_transaction_id=""),
                name="uniq_provider_transaction_id",
            ),
        ]
        indexes = [models.Index(fields=["user", "state"])]

    def __str__(self):
        return f"#{self.pk} {self.get_provider_display()} {self.amount} so'm ({self.state})"

    @property
    def label(self) -> str:
        """How the payment is named where it is credited, e.g. in the payment history."""
        return f"{self.get_provider_display()} onlayn #{self.pk}"

    @property
    def amount_tiyin(self) -> int:
        return self.amount * 100
