import re
from datetime import date, timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from apps.fleet.history import cancellable_payment, received_payments
from apps.fleet.models import Car, Contract, Driver, Payment
from apps.fleet.services import CAR_IS_TRANSFERRED
from apps.users.models import ArendatorTenant

UZBEK_PHONE_REGEX = re.compile(r"^\+998(90|91|93|94|95|97|98|99|33|50|55|71|77|78|88)\d{7}$")

UZBEK_CAR_NUMBER_REGEX = re.compile(
    r"^(01|10|20|25|30|40|50|60|70|75|80|85|90|95)\s?([A-Z]\s?\d{3}\s?[A-Z]{2}|\d{3}\s?[A-Z]{3})$"
)

CYRILLIC_TO_LATIN = {
    "А": "A",
    "В": "B",
    "С": "C",
    "Е": "E",
    "Н": "H",
    "К": "K",
    "М": "M",
    "О": "O",
    "Р": "P",
    "Т": "T",
    "Х": "X",
    "У": "Y",
}


def validate_phone(value: str) -> str:
    """
    Validates Uzbekistan phone number strictly against official operator codes.
    Requires format +998XXXXXXXXX.
    """
    if not value or not str(value).strip():
        raise serializers.ValidationError("Telefon raqami kiritilishi shart.")
    clean = re.sub(r"[\s\(\)\-]", "", str(value).strip())
    if not clean.startswith("+") and clean.startswith("998"):
        clean = "+" + clean
    if not UZBEK_PHONE_REGEX.match(clean):
        raise serializers.ValidationError(
            "Telefon raqami noto'g'ri. Namuna: +998901234567 (haqiqiy O'zbekiston operator kodi "
            "bilan)."
        )
    return clean


def validate_car_number(value: str) -> str:
    """
    Validates Uzbekistan car license plate strictly against official region codes and patterns:
    - Individual: 01 A 777 AA (or 01A777AA)
    - Legal entity: 01 777 AAA (or 01777AAA)
    """
    if not value or not str(value).strip():
        raise serializers.ValidationError("Davlat raqami kiritilishi shart.")
    clean = str(value).strip().upper()
    for cyr, lat in CYRILLIC_TO_LATIN.items():
        clean = clean.replace(cyr, lat)
    clean = re.sub(r"\s+", " ", clean)
    if not UZBEK_CAR_NUMBER_REGEX.match(clean):
        raise serializers.ValidationError(
            "Davlat raqami formati noto'g'ri. Namuna: 01 A 777 AA yoki 01 777 AAA"
        )
    return clean


UZBEK_PLATE_REGEX = UZBEK_CAR_NUMBER_REGEX


class DriverSerializer(serializers.ModelSerializer):
    # A contract can be made only with an approved driver (see create_contract_service).
    is_approved = serializers.SerializerMethodField()
    telegram_linked = serializers.SerializerMethodField()
    contracts = serializers.SerializerMethodField()

    def get_is_approved(self, obj: Driver) -> bool:
        approved_ids = self.context.get("approved_tenant_ids")  # set by the list view
        if approved_ids is not None:
            return obj.user_id in approved_ids
        return ArendatorTenant.is_approved(obj.owner_id, obj.user_id)

    def get_telegram_linked(self, obj: Driver) -> bool:
        return obj.user_id is not None

    def get_contracts(self, obj: Driver) -> list[dict]:
        """Running ones first, then the newest."""
        contracts = sorted(obj.contracts.all(), key=lambda c: (c.is_active, c.pk), reverse=True)
        return [
            {
                "id": c.id,
                "is_active": c.is_active,
                "transferred_on": c.transferred_on,
                "car_id": c.car_id,
                "car_name": c.car.name,
                "plate_number": c.car.plate_number,
            }
            for c in contracts
        ]

    class Meta:
        model = Driver
        fields = [
            "id",
            "full_name",
            "phone",
            "secondary_phone",
            "passport_info",
            "notes",
            "is_approved",
            "telegram_linked",
            "contracts",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate_phone(self, value):
        return validate_phone(value)

    def validate_secondary_phone(self, value):
        if not value or not str(value).strip():
            return ""
        return validate_phone(value)


class PaymentSerializer(serializers.ModelSerializer):
    remaining_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    is_postponed = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = [
            "id",
            "contract",
            "month_number",
            "due_date",
            "expected_amount",
            "paid_amount",
            "remaining_amount",
            "status",
            "paid_at",
            "comment",
            "is_postponed",
            "promised_date",
        ]
        read_only_fields = [
            "id",
            "contract",
            "month_number",
            "due_date",
            "expected_amount",
            "paid_amount",
            "remaining_amount",
            "status",
            "paid_at",
            "is_postponed",
            "promised_date",
        ]

    def get_is_postponed(self, obj: Payment) -> bool:
        return bool(obj.is_postponed or ("[1 oyga surildi]" in (obj.comment or "")))

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["status"] = instance.effective_status
        return data


class ContractSummarySerializer(serializers.ModelSerializer):
    driver_name = serializers.CharField(source="driver.full_name", read_only=True)
    driver_phone = serializers.CharField(source="driver.phone", read_only=True)
    driver_secondary_phone = serializers.CharField(
        source="driver.secondary_phone", read_only=True, default=""
    )
    driver_id = serializers.IntegerField(read_only=True)
    driver_telegram_linked = serializers.SerializerMethodField()
    car_name = serializers.CharField(source="car.name", read_only=True)
    plate_number = serializers.CharField(source="car.plate_number", read_only=True)
    car_year = serializers.IntegerField(source="car.year", read_only=True, default=None)
    car_notes = serializers.CharField(source="car.notes", read_only=True, default="")

    cancelled_amount = serializers.SerializerMethodField()

    def get_driver_telegram_linked(self, obj: Contract) -> bool:
        return obj.driver.user_id is not None

    def get_cancelled_amount(self, obj: Contract) -> str:
        """The debt that closing the contract cancelled: "0.00" when everything was paid."""
        cancelled = (p for p in obj.payments.all() if p.status == Payment.Status.CANCELLED)
        return f"{sum((p.expected_amount - p.paid_amount for p in cancelled), Decimal(0)):.2f}"

    class Meta:
        model = Contract
        fields = [
            "id",
            "contract_code",
            "invite_code",
            "car",
            "car_name",
            "plate_number",
            "car_year",
            "car_notes",
            "driver",
            "driver_id",
            "driver_telegram_linked",
            "driver_name",
            "driver_phone",
            "driver_secondary_phone",
            "car_price",
            "initial_payment",
            "annual_percent",
            "months_count",
            "payment_day",
            "principal_amount",
            "total_amount",
            "monthly_amount",
            "start_date",
            "is_active",
            "closed_at",
            "close_note",
            "cancelled_amount",
            "transferred_on",
            "created_at",
        ]


class ContractDetailSerializer(ContractSummarySerializer):
    payments = PaymentSerializer(many=True, read_only=True)
    payment_history = serializers.SerializerMethodField()
    can_transfer_car = serializers.BooleanField(read_only=True)

    class Meta(ContractSummarySerializer.Meta):
        fields = ContractSummarySerializer.Meta.fields + [
            "payments",
            "payment_history",
            "can_transfer_car",
        ]

    def get_payment_history(self, obj: Contract) -> list[dict]:
        """
        Every sum received on the contract, newest first. A payment that covered several months
        was received once, so it is one row here.
        """
        rows = received_payments(obj)
        cancellable = cancellable_payment(obj, rows)
        return [
            {
                "id": row.id,
                "received_at": timezone.localtime(row.received_at).isoformat(),
                "amount": f"{row.amount:.2f}",
                "comment": row.comment,
                "months": [
                    {"month_number": e.payment.month_number, "amount": f"{e.amount:.2f}"}
                    for e in row.entries
                ],
                "cancel_note": row.cancel_note,
                "can_cancel": row is cancellable,
            }
            for row in rows
        ]


class CarListSerializer(serializers.ModelSerializer):
    active_contract_summary = serializers.SerializerMethodField()

    class Meta:
        model = Car
        fields = [
            "id",
            "name",
            "plate_number",
            "year",
            "notes",
            "default_price",
            "status",
            "created_at",
            "active_contract_summary",
        ]

    def get_active_contract_summary(self, obj: Car):
        if obj.status != Car.Status.RENTED:
            return None

        if hasattr(obj, "active_contracts_list"):
            active_contract = obj.active_contracts_list[0] if obj.active_contracts_list else None
        else:
            active_contract = obj.contracts.filter(is_active=True).select_related("driver").first()

        if not active_contract:
            return None

        if hasattr(active_contract, "pending_payments"):
            next_payment = (
                active_contract.pending_payments[0] if active_contract.pending_payments else None
            )
        else:
            next_payment = (
                active_contract.payments.filter(status__in=Payment.OPEN_STATUSES)
                .order_by("due_date")
                .first()
            )

        return {
            "contract_id": active_contract.id,
            "driver_id": active_contract.driver_id,
            "driver_name": active_contract.driver.full_name,
            "driver_phone": active_contract.driver.phone,
            "driver_secondary_phone": active_contract.driver.secondary_phone,
            "monthly_amount": str(active_contract.monthly_amount),
            "next_due_date": str(next_payment.due_date) if next_payment else None,
        }


class CarDetailSerializer(serializers.ModelSerializer):
    active_contract = serializers.SerializerMethodField()
    past_contracts = serializers.SerializerMethodField()

    class Meta:
        model = Car
        fields = [
            "id",
            "name",
            "plate_number",
            "year",
            "notes",
            "default_price",
            "status",
            "created_at",
            "active_contract",
            "past_contracts",
        ]

    def get_active_contract(self, obj: Car):
        active = (
            obj.contracts.filter(is_active=True)
            .select_related("driver")
            .prefetch_related("payments")
            .first()
        )
        if not active:
            return None
        return ContractDetailSerializer(active).data

    def get_past_contracts(self, obj: Car):
        past = (
            obj.contracts.filter(is_active=False)
            .select_related("driver")
            .prefetch_related("payments")
            .order_by("-closed_at")[:5]
        )
        return ContractSummarySerializer(past, many=True).data


class CarCreateUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Car
        fields = ["name", "plate_number", "year", "notes", "default_price", "status"]
        extra_kwargs = {
            "status": {"required": False},
            "default_price": {"required": False},
            "year": {"required": False, "allow_null": True},
            "notes": {"required": False, "allow_blank": True},
        }

    def validate_plate_number(self, value):
        plate = validate_car_number(value)
        same = Car.objects.filter(owner=self.context["owner"], plate_number=plate)
        if self.instance:
            same = same.exclude(pk=self.instance.pk)
        taken = same.first()
        if taken:
            raise serializers.ValidationError(
                CAR_IS_TRANSFERRED
                if taken.status == Car.Status.TRANSFERRED
                else "Bu davlat raqamli mashina ro'yxatda bor."
            )
        return plate

    def validate_status(self, value):
        """Only a contract makes a car rented, and only closing it makes the car free again."""
        car = self.instance
        if (
            car
            and value != car.status
            and (value == Car.Status.RENTED or car.contracts.filter(is_active=True).exists())
        ):
            raise serializers.ValidationError(
                "«Ijarada» holatini faqat shartnoma tuzish yoki yopish o'zgartiradi."
            )
        if car and value != car.status and Car.Status.TRANSFERRED in (value, car.status):
            raise serializers.ValidationError(
                "«Ijarachiga o'tgan» belgisi yopilgan shartnomaning o'zida o'zgartiriladi."
            )
        return value


class ContractTermsSerializer(serializers.Serializer):
    """What the payment schedule is made from."""

    car_price = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("0.01")
    )
    initial_payment = serializers.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00"), min_value=Decimal("0.00")
    )
    annual_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, required=False, allow_null=True, min_value=Decimal("0.00")
    )
    months_count = serializers.IntegerField(min_value=1)
    payment_day = serializers.IntegerField(min_value=1, max_value=31)
    start_date = serializers.DateField()

    def validate_start_date(self, value):
        """A year typed by hand is easy to get wrong ("0026")."""
        if not date(2000, 1, 1) <= value <= timezone.localdate() + timedelta(days=366):
            raise serializers.ValidationError("Boshlanish sanasi noto'g'ri, yilini tekshiring.")
        return value


class CalculateContractSerializer(ContractTermsSerializer):
    """The dates are optional: without them there is no schedule in the answer."""

    payment_day = serializers.IntegerField(min_value=1, max_value=31, required=False)
    start_date = serializers.DateField(required=False)


class ContractUpdateSerializer(ContractTermsSerializer):
    annual_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal("0.00")
    )


class ContractCreateSerializer(ContractTermsSerializer):
    car_id = serializers.IntegerField(required=False, allow_null=True)
    car_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    plate_number = serializers.CharField(max_length=30, required=False, allow_blank=True)
    car_year = serializers.IntegerField(required=False, allow_null=True)
    car_notes = serializers.CharField(
        max_length=1000, required=False, allow_blank=True, default=""
    )
    driver_id = serializers.IntegerField(required=False, allow_null=True)
    driver_full_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    driver_phone = serializers.CharField(max_length=25, required=False, allow_blank=True)
    driver_secondary_phone = serializers.CharField(
        max_length=150, required=False, allow_blank=True, default=""
    )

    def validate_phone(self, value):
        return validate_phone(value)

    def validate_driver_phone(self, value):
        if not value or not str(value).strip():
            return value
        return validate_phone(value)

    def validate_driver_secondary_phone(self, value):
        if not value or not str(value).strip():
            return ""
        return validate_phone(value)

    def validate_car_number(self, value):
        return validate_car_number(value)

    def validate_plate_number(self, value):
        if not value or not str(value).strip():
            return value
        return validate_car_number(value)

    def validate(self, data):
        car_id = data.get("car_id")
        car_name = (data.get("car_name") or "").strip()
        plate_number = (data.get("plate_number") or "").strip()

        if not car_id:
            if not car_name or not plate_number:
                raise serializers.ValidationError(
                    "Mashina tanlang yoki yangi mashina ma'lumotlarini (nomi va davlat raqami) "
                    "kiriting."
                )
            data["plate_number"] = validate_car_number(plate_number)

        driver_id = data.get("driver_id")
        full_name = (data.get("driver_full_name") or "").strip()
        phone = (data.get("driver_phone") or "").strip()

        if not driver_id:
            if not full_name or not phone:
                raise serializers.ValidationError(
                    "Mavjud ijarachini tanlang yoki yangi ijarachining ism-familiyasi va telefon "
                    "raqamini kiriting."
                )
            data["driver_phone"] = validate_phone(phone)

        if data.get("driver_secondary_phone"):
            data["driver_secondary_phone"] = validate_phone(data["driver_secondary_phone"])

        return data


# Common aliases
ContractSerializer = ContractCreateSerializer
CarSerializer = CarCreateUpdateSerializer


def _grouped(value: Decimal) -> str:
    """12650.00 -> "12 650", with spaces at which a line does not break."""
    return f"{value:,}".removesuffix(".00").replace(",", "\u00a0")


class RecordPaymentSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    comment = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    promised_date = serializers.DateField(required=False, allow_null=True)
    received_on = serializers.DateField(required=False, allow_null=True)
    # Money that came in so'm: `amount` is what it makes at this rate
    amount_uzs = serializers.DecimalField(
        max_digits=14, decimal_places=0, required=False, min_value=Decimal(1)
    )
    exchange_rate = serializers.DecimalField(
        max_digits=9, decimal_places=2, required=False, min_value=Decimal(1)
    )

    def validate(self, data):
        uzs, rate = data.get("amount_uzs"), data.get("exchange_rate")
        if (uzs is None) != (rate is None):
            raise serializers.ValidationError("So'mdagi summa va kurs birga yuborilishi kerak.")
        if uzs is None:
            return data
        if abs(uzs / rate - data["amount"]) > Decimal("0.01"):
            raise serializers.ValidationError("So'mdagi summa, kurs va dollar mos kelmadi.")
        data["paid_in"] = f"{_grouped(uzs)} so'm, kurs {_grouped(rate)}"
        return data


class PromisedDateSerializer(serializers.Serializer):
    promised_date = serializers.DateField(allow_null=True)


class CancelPaymentSerializer(serializers.Serializer):
    payment_id = serializers.IntegerField(min_value=1)


class CloseContractSerializer(serializers.Serializer):
    close_note = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default=""
    )
    car_transferred = serializers.BooleanField(required=False, default=False)


class CarTransferredSerializer(serializers.Serializer):
    transferred = serializers.BooleanField()
