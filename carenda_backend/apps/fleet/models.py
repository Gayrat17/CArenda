import re
import secrets
import string
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import IntegrityError, models, transaction
from django.utils import timezone


def generate_contract_invite_code() -> str:
    """Generate a unique 8-character invite code for contract (e.g. CR7K29QX)."""
    from apps.fleet.models import Contract

    while True:
        suffix = "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))
        code = f"CR{suffix}"
        if not Contract.objects.filter(invite_code=code).exists():
            return code


def normalize_phone(phone: str) -> str:
    """
    Digits by which phone numbers are compared: an Uzbek number without its prefix, a foreign
    one in full, because +7 990 123-45-67 ends exactly like +998 90 123-45-67.
    For example: '+998 (90) 123-45-67' -> '901234567'
                 '998901234567'        -> '901234567'
                 '901234567'           -> '901234567'
                 '+7 990 123-45-67'    -> '79901234567'
    """
    if not phone:
        return ""
    digits = re.sub(r"\D", "", str(phone))
    uzbek = re.fullmatch(r"(?:998|8)?(\d{9})", digits)
    return uzbek[1] if uzbek else digits


class CarQuerySet(models.QuerySet):
    def in_fleet(self):
        """Without the cars that have become the renters' own: those are only history."""
        return self.exclude(status=Car.Status.TRANSFERRED)


class Car(models.Model):
    class Status(models.TextChoices):
        AVAILABLE = "available", "Bo'sh"
        RENTED = "rented", "Ijarada"
        MAINTENANCE = "maintenance", "Ta'mirda"
        TRANSFERRED = "transferred", "Ijarachiga o'tgan"

    objects = CarQuerySet.as_manager()

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="cars",
        verbose_name="Owner",
    )
    name = models.CharField(max_length=100, verbose_name="Car Name / Model")
    plate_number = models.CharField(max_length=20, verbose_name="Plate Number")
    year = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name="Manufacture Year",
    )
    notes = models.TextField(
        blank=True,
        default="",
        verbose_name="Special Features / Notes",
    )
    default_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name="Default Price ($)",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.AVAILABLE,
        db_index=True,
        verbose_name="Status",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Created At")

    class Meta:
        verbose_name = "Car"
        verbose_name_plural = "Cars"
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "plate_number"],
                name="unique_owner_plate",
            )
        ]
        indexes = [
            models.Index(fields=["owner", "status"]),
            models.Index(fields=["owner", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.plate_number})"


class Driver(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="drivers",
        verbose_name="Owner",
    )
    # A ForeignKey, not one-to-one: the same person can be a driver record at several
    # arendators, or twice at one arendator when a contract was made with "new driver".
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="driver_profiles",
        help_text="Linked Telegram User account for this driver",
        verbose_name="Bog'langan Telegram foydalanuvchisi",
    )
    full_name = models.CharField(max_length=150, verbose_name="Full Name")
    phone = models.CharField(max_length=25, verbose_name="Phone Number")
    secondary_phone = models.CharField(
        max_length=150,
        blank=True,
        default="",
        verbose_name="Secondary Phone Number(s)",
    )
    passport_info = models.CharField(max_length=50, blank=True, verbose_name="Passport Info")
    notes = models.TextField(blank=True, verbose_name="Notes")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Created At")

    class Meta:
        verbose_name = "Driver"
        verbose_name_plural = "Drivers"
        indexes = [
            models.Index(fields=["owner", "phone"]),
        ]

    @property
    def normalized_phone(self) -> str:
        return normalize_phone(self.phone)

    @property
    def all_phones(self) -> list[str]:
        phones = [self.phone] if self.phone else []
        if self.secondary_phone:
            for part in re.split(r"[,;/\n]+", self.secondary_phone):
                part = part.strip()
                if part and part not in phones:
                    phones.append(part)
        return phones

    def has_phone(self, phone: str) -> bool:
        wanted = normalize_phone(phone)
        return bool(wanted) and any(normalize_phone(p) == wanted for p in self.all_phones)

    def __str__(self):
        return f"{self.full_name} ({self.phone})"


class Contract(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="contracts",
        verbose_name="Owner",
    )
    car = models.ForeignKey(
        Car,
        on_delete=models.PROTECT,
        related_name="contracts",
        verbose_name="Car",
    )
    driver = models.ForeignKey(
        Driver,
        on_delete=models.PROTECT,
        related_name="contracts",
        verbose_name="Driver",
    )

    # Financial Inputs (USD)
    car_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="Car Price ($)",
    )
    initial_payment = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name="Initial Payment ($)",
    )
    annual_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        verbose_name="Annual Percent (%)",
    )
    months_count = models.PositiveSmallIntegerField(verbose_name="Duration (Months)")
    payment_day = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(31)],
        verbose_name="Payment Day (1-31)",
    )

    # Calculated Financial Outputs (USD)
    principal_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        blank=True,
        verbose_name="Principal Amount ($)",
    )
    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        blank=True,
        verbose_name="Total Amount ($)",
    )
    monthly_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        blank=True,
        verbose_name="Monthly Amount ($)",
    )

    # Status & Dates
    start_date = models.DateField(verbose_name="Start Date")
    is_active = models.BooleanField(default=True, db_index=True, verbose_name="Is Active")
    invite_code = models.CharField(
        max_length=12,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
        verbose_name="Shartnoma raqami",
    )
    contract_code = models.CharField(
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
        editable=False,
        verbose_name="Shartnoma kodi (CRD-YYYY-XXXXX)",
    )
    closed_at = models.DateTimeField(null=True, blank=True, verbose_name="Closed At")
    close_note = models.CharField(max_length=255, blank=True, verbose_name="Close Note")
    transferred_on = models.DateField(
        null=True,
        blank=True,
        help_text="Paid in full, and the car has become the renter's own",
        verbose_name="Mashina ijarachiga o'tgan kun",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Created At")

    class Meta:
        verbose_name = "Contract"
        verbose_name_plural = "Contracts"
        indexes = [
            models.Index(fields=["owner", "is_active"]),
            models.Index(fields=["car", "is_active"]),
            models.Index(fields=["driver", "is_active"]),
        ]

    @property
    def is_paid_in_full(self) -> bool:
        """An installment cancelled by closing was not paid."""
        return all(p.status == Payment.Status.PAID for p in self.payments.all())

    @property
    def can_transfer_car(self) -> bool:
        """
        Whether the car can be marked as the renter's own now: the contract is over and paid in
        full, and the car has not been rented again.
        """
        same_day = models.Q(start_date=self.start_date, pk__gt=self.pk)
        return (
            not self.is_active
            and self.car.status in (Car.Status.AVAILABLE, Car.Status.MAINTENANCE)
            and self.is_paid_in_full
            and not self.car.contracts.filter(
                models.Q(start_date__gt=self.start_date) | same_day
            ).exists()
        )

    def calculate_totals(self):
        """Helper to calculate financial outputs if not manually populated."""
        if self.car_price is not None:
            initial = self.initial_payment or Decimal("0.00")
            if not self.principal_amount or self.principal_amount == Decimal("0.00"):
                self.principal_amount = max(Decimal("0.00"), self.car_price - initial)
            if (
                (not self.total_amount or self.total_amount == Decimal("0.00"))
                and self.months_count
                and self.annual_percent is not None
            ):
                interest = (
                    self.principal_amount
                    * (self.annual_percent / Decimal("100.00"))
                    * (Decimal(self.months_count) / Decimal("12.00"))
                )
                self.total_amount = (self.principal_amount + interest).quantize(Decimal("0.01"))
            if (
                (not self.monthly_amount or self.monthly_amount == Decimal("0.00"))
                and self.total_amount
                and self.months_count
            ):
                self.monthly_amount = (self.total_amount / Decimal(self.months_count)).quantize(
                    Decimal("0.01")
                )

    def save(self, *args, **kwargs):
        if not self.invite_code:
            self.invite_code = generate_contract_invite_code()
        self.calculate_totals()

        # Enforce immutability on subsequent updates
        if self.pk:
            orig = (
                Contract.objects.filter(pk=self.pk).values_list("contract_code", flat=True).first()
            )
            if orig and self.contract_code != orig:
                raise ValidationError("contract_code is immutable and cannot be modified.")

        # Generate contract_code only on initial creation
        if not self.contract_code:
            self._save_with_contract_code(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def _save_with_contract_code(self, *args, max_retries: int = 10, **kwargs):
        """Attempt to save with a unique contract_code, retrying on collision.

        Uses ``transaction.atomic()`` savepoints so that an IntegrityError
        from a duplicate ``contract_code`` does not break the outer
        transaction.
        """
        from apps.fleet.contract_code import generate_contract_code

        for attempt in range(max_retries):
            self.contract_code = generate_contract_code()
            try:
                with transaction.atomic():
                    super().save(*args, **kwargs)
                return  # success
            except IntegrityError:
                if attempt == max_retries - 1:
                    raise RuntimeError(
                        f"Could not generate a unique contract_code after {max_retries} attempts."
                    )

    def __str__(self):
        return f"Contract #{self.pk or 'New'} - {self.car} / {self.driver}"


# Canonical alias for Contract model
RentalContract = Contract


class Payment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Kutilmoqda"
        PARTIAL = "partial", "Qisman"
        OVERDUE = "overdue", "Muddati o'tgan"
        PAID = "paid", "To'langan"
        CANCELLED = "cancelled", "Bekor qilingan"

    OPEN_STATUSES = (Status.PENDING, Status.PARTIAL, Status.OVERDUE)

    contract = models.ForeignKey(
        Contract,
        on_delete=models.CASCADE,
        related_name="payments",
        verbose_name="Contract",
    )
    month_number = models.PositiveSmallIntegerField(verbose_name="Month Number")
    due_date = models.DateField(db_index=True, verbose_name="Due Date")
    expected_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="Expected Amount ($)",
    )
    paid_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name="Paid Amount ($)",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
        verbose_name="Status",
    )
    paid_at = models.DateTimeField(null=True, blank=True, verbose_name="Paid At")
    comment = models.CharField(max_length=255, blank=True, verbose_name="Comment")
    promised_date = models.DateField(
        null=True,
        blank=True,
        verbose_name="Va'da qilingan sana",
        help_text="Ijarachi qarzni to'lashga va'da qilgan sana (ixtiyoriy).",
    )
    is_postponed = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name="Is Postponed",
        help_text="Har bir oy to'lovi faqat bir marta 1 oyga surilishi mumkin.",
    )
    last_notified_date = models.DateField(
        null=True,
        blank=True,
        db_index=True,
        verbose_name="Last Notified Date",
    )
    notified_7days_before = models.BooleanField(
        default=False,
        verbose_name="Notified 7 Days Before",
    )

    class Meta:
        ordering = ["due_date", "month_number"]
        verbose_name = "Payment"
        verbose_name_plural = "Payments"
        indexes = [
            models.Index(fields=["contract", "status", "due_date"]),
            models.Index(fields=["contract", "due_date"]),
            models.Index(fields=["contract", "month_number"]),
            models.Index(fields=["status", "due_date"]),
        ]

    @property
    def remaining_amount(self) -> Decimal:
        """What is still owed; nothing on an installment cancelled together with its contract."""
        if self.status == self.Status.CANCELLED:
            return Decimal("0.00")
        return max(Decimal("0.00"), self.expected_amount - self.paid_amount)

    @property
    def effective_status(self) -> str:
        """Status as of today: an open installment past its due date is overdue even before
        the day's reminder run has stored that (e.g. a contract entered with a past start date).
        """
        if (
            self.status in (self.Status.PENDING, self.Status.PARTIAL)
            and self.paid_amount < self.expected_amount
            and self.due_date < timezone.localdate()
        ):
            return self.Status.OVERDUE
        return self.status

    def __str__(self):
        return (
            f"Payment #{self.month_number} for Contract #{self.contract_id} "
            f"(${self.expected_amount} - {self.get_status_display()})"
        )


class PaymentEntry(models.Model):
    """Money received on one installment. Payment.paid_amount is the sum of its entries."""

    payment = models.ForeignKey(
        Payment,
        on_delete=models.CASCADE,
        related_name="entries",
        verbose_name="Payment",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Amount ($)")
    received_at = models.DateTimeField(db_index=True, verbose_name="Received At")
    comment = models.CharField(max_length=255, blank=True, verbose_name="Comment")

    class Meta:
        ordering = ["received_at", "id"]
        verbose_name = "Payment Entry"
        verbose_name_plural = "Payment Entries"

    def __str__(self):
        return f"${self.amount} for Payment #{self.payment_id}"
