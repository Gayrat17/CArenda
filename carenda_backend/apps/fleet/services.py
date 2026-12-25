import calendar
import logging
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from dateutil.relativedelta import relativedelta
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from apps.bot.tasks import (
    send_payment_cancelled_notification_task,
    send_payment_receipt_notification_task,
)
from apps.fleet.history import (
    ADMIN_COMMENT,
    CANCEL_PREFIX,
    cancellable_payment,
    received_payments,
)
from apps.fleet.models import Car, Contract, Driver, Payment, PaymentEntry
from apps.users.models import ArendatorTenant, User, UserSetting

logger = logging.getLogger(__name__)


# Such a car is not in the list of cars, so the refusal has to tell where to find it.
CAR_IS_TRANSFERRED = (
    "Bu mashina ijarachiga o'tgan deb belgilangan. Qaytarib olgan bo'lsangiz, yopilgan "
    "shartnomasini ochib, «Belgini olib tashlash» tugmasini bosing."
)


class ContractLimitReached(ValidationError):
    """The tenant's plan does not allow one more contract."""


def invalidate_tenant_cache(owner_id: int, telegram_id: int | None = None) -> None:
    """
    Clears cached dashboard and car lists for the given tenant owner,
    and optionally clears auth cache for the user's telegram_id.
    """
    try:
        today_str = timezone.localdate().isoformat()
        direct_keys = [
            f"tenant_dashboard:{owner_id}:{today_str}",
            f"tenant_cars_list:{owner_id}",
            f"tenant_bootstrap:{owner_id}:{today_str}",
        ]
        if telegram_id:
            direct_keys.append(f"auth_user:{telegram_id}")

        for k in direct_keys:
            cache.delete(k)

        if hasattr(cache, "delete_pattern"):
            cache.delete_pattern(f"tenant_dashboard:{owner_id}:*")
            cache.delete_pattern(f"tenant_bootstrap:{owner_id}:*")
            cache.delete_pattern("user_bootstrap:*")
    except Exception:
        # Cache is an optimisation: a failing backend must never break the write itself.
        logger.warning("Tenant cache invalidation failed for owner %s", owner_id, exc_info=True)


def _lock_contract(contract_id: int) -> bool:
    """
    Changes of one contract's money wait for each other here, so none of them works with sums
    that another one is changing. Returns whether the contract is still active.
    """
    contract = Contract.objects.select_for_update().filter(pk=contract_id).first()
    return contract is not None and contract.is_active


def queue_after_commit(task, *args) -> None:
    """Sends a bot message once the change is saved. A broker outage only skips the message."""

    def dispatch():
        try:
            task.apply_async(args=args, retry=False)
        except Exception:
            logger.warning("Could not queue %s%s", task.name, args, exc_info=True)

    transaction.on_commit(dispatch)


@transaction.atomic
def unlink_driver_telegram_service(*, owner: User, driver: Driver) -> None:
    """
    Detaches a driver record from its Telegram account. If the renter has no other
    driver records with this owner, their link becomes rejected: to see the contract or get
    a new one they need a new request through the invite link and the owner's approval.
    Raises ValidationError when the driver is not linked.
    """
    if driver.user_id is None:
        raise ValidationError("Bu ijarachi Telegram akkauntga bog'lanmagan.")

    user = driver.user
    driver.user = None
    driver.save(update_fields=["user"])

    has_other = Driver.objects.filter(owner=owner, user=user).exists()
    if not has_other:
        # Also when they were linked by phone alone: without this row, sharing the same
        # contact again would undo the unlinking (see save_user_phone).
        if user.pk != owner.pk:
            ArendatorTenant.objects.update_or_create(
                arendator=owner,
                tenant=user,
                defaults={"status": ArendatorTenant.Status.REJECTED},
            )
        update_fields = []
        if user.linked_arendator_id == owner.id:
            user.linked_arendator = None
            update_fields.append("linked_arendator")
        if user.parent_owner_id == owner.id:
            user.parent_owner = None
            update_fields.append("parent_owner")
        if update_fields:
            user.save(update_fields=update_fields)

    invalidate_tenant_cache(owner.id, owner.telegram_id)
    try:
        cache.delete(f"auth_user:{user.telegram_id}")
        if hasattr(cache, "delete_pattern"):
            cache.delete_pattern(f"user_bootstrap:{user.id}:*")
    except Exception:
        logger.warning("Unlinked user cache invalidation failed for %s", user.id, exc_info=True)


@transaction.atomic
def update_driver_service(*, owner: User, driver: Driver, **fields) -> Driver:
    """
    Changes a renter's name, phones or notes. With a corrected main or second phone the record
    also gets its Telegram account, if a renter connected to this arendator has verified that
    number: a mistyped phone is why it was not linked before.
    """
    if driver.owner_id != owner.id:
        raise ValidationError("Ushbu ijarachi sizga tegishli emas.")

    for name, value in fields.items():
        setattr(driver, name, value)
    if driver.user_id is None and {"phone", "secondary_phone"} & fields.keys():
        links = owner.tenant_links.filter(status=ArendatorTenant.Status.APPROVED)
        for link in links.exclude(tenant__telegram_phone="").select_related("tenant"):
            if driver.has_phone(link.tenant.telegram_phone):
                driver.user = link.tenant
                invalidate_tenant_cache(link.tenant_id, link.tenant.telegram_id)
                break
    driver.save()
    invalidate_tenant_cache(owner.id, owner.telegram_id)
    return driver


def delete_driver_service(*, owner: User, driver: Driver) -> None:
    """Removes a renter who has no contract, for example one entered or connected by mistake."""
    if driver.owner_id != owner.id:
        raise ValidationError("Ushbu ijarachi sizga tegishli emas.")
    if driver.user_id is not None:
        raise ValidationError("Avval ijarachini Telegramdan uzing.")
    if driver.contracts.exists():
        raise ValidationError("Shartnomasi bor ijarachini o'chirib bo'lmaydi.")
    driver.delete()
    invalidate_tenant_cache(owner.id, owner.telegram_id)


def calculate_contract_totals(
    *,
    car_price: Decimal,
    initial_payment: Decimal,
    annual_percent: Decimal,
    months_count: int,
) -> dict:
    """
    Calculates principal amount, total markup, total contract amount and monthly payment
    amount in USD.
    Quantizes values to 2 decimal places using ROUND_HALF_UP.
    """
    if car_price <= Decimal("0.00"):
        raise ValidationError("Mashina narxi 0 dan katta bo'lishi kerak.")
    if initial_payment < Decimal("0.00"):
        raise ValidationError("Boshlang'ich to'lov manfiy bo'lishi mumkin emas.")
    if initial_payment >= car_price:
        raise ValidationError("Boshlang'ich to'lov mashina narxidan kam bo'lishi kerak.")
    if months_count < 1:
        raise ValidationError("Muddat kamida 1 oy bo'lishi kerak.")
    if annual_percent < Decimal("0.00"):
        raise ValidationError("Yillik foiz manfiy bo'lishi mumkin emas.")

    cents = Decimal("0.01")
    principal_amount = (car_price - initial_payment).quantize(cents, rounding=ROUND_HALF_UP)
    years = Decimal(months_count) / Decimal("12.00")
    total_markup = principal_amount * (annual_percent / Decimal("100.00")) * years
    total_amount = (principal_amount + total_markup).quantize(cents, rounding=ROUND_HALF_UP)
    monthly_amount = (total_amount / Decimal(months_count)).quantize(cents, rounding=ROUND_HALF_UP)

    return {
        "principal_amount": principal_amount,
        "total_amount": total_amount,
        "monthly_amount": monthly_amount,
    }


def payment_schedule(
    *,
    start_date: date,
    payment_day: int,
    months_count: int,
    total_amount: Decimal,
    monthly_amount: Decimal,
) -> list[tuple[int, date, Decimal]]:
    """
    (month number, due date, amount) of every installment, the first one a month after the
    start. The last one absorbs the rounding remainder, so they sum to total_amount exactly.
    """
    schedule = []
    for month in range(1, months_count + 1):
        target = start_date + relativedelta(months=month)
        day = min(payment_day, calendar.monthrange(target.year, target.month)[1])
        schedule.append((month, target.replace(day=day), monthly_amount))
    month, due_date, _ = schedule[-1]
    schedule[-1] = (month, due_date, total_amount - monthly_amount * (months_count - 1))
    return schedule


def _contract_schedule(contract: Contract) -> list[tuple[int, date, Decimal]]:
    return payment_schedule(
        start_date=contract.start_date,
        payment_day=contract.payment_day,
        months_count=contract.months_count,
        total_amount=contract.total_amount,
        monthly_amount=contract.monthly_amount,
    )


@transaction.atomic
def create_car_service(
    *,
    owner: User,
    name: str,
    plate_number: str,
    default_price: Decimal = Decimal("0.00"),
    year: int | None = None,
    notes: str = "",
) -> Car:
    """
    Validates tenant subscription and vehicle limits before creating a new car.
    """
    if not owner.is_subscription_active:
        raise ValidationError("Obuna muddatingiz tugagan.")

    can_create, err = owner.check_can_create_contract()
    if not can_create:
        raise ValidationError(err)

    if owner.cars.in_fleet().count() >= owner.cars_limit:
        raise ValidationError("Tarif bo'yicha mashinalar limiti to'lgan.")

    normalized_plate = plate_number.strip().upper()

    car = Car.objects.create(
        owner=owner,
        name=name.strip(),
        plate_number=normalized_plate,
        default_price=default_price,
        year=year,
        notes=notes.strip() if notes else "",
        status=Car.Status.AVAILABLE,
    )
    invalidate_tenant_cache(owner.id, getattr(owner, "telegram_id", None))
    return car


@transaction.atomic
def create_contract_service(
    *,
    owner: User,
    car: Car | None = None,
    car_name: str | None = None,
    plate_number: str | None = None,
    car_year: int | None = None,
    car_notes: str | None = None,
    driver: Driver,
    car_price: Decimal,
    initial_payment: Decimal,
    months_count: int,
    payment_day: int,
    start_date: date,
    annual_percent: Decimal | None = None,
) -> Contract:
    """
    Validates multi-tenant ownership and car availability, computes financial breakdown,
    creates the contract, sets car status to 'rented', and schedules monthly payments safely.
    Supports either passing an existing available car or inline car_name and plate_number.
    The driver's Telegram account must have an approved link with the owner.
    """
    # Lock the owner so two parallel requests cannot both pass the plan limit
    locked_owner = User.objects.select_for_update().get(pk=owner.pk)
    can_create, err = locked_owner.check_can_create_contract()
    if not can_create:
        raise ContractLimitReached(err)

    if driver.owner_id != owner.id:
        raise ValidationError("Mashina yoki ijarachi sizga tegishli emas.")
    if not ArendatorTenant.is_approved(owner.id, driver.user_id):
        raise ValidationError(
            "Shartnoma faqat sizga bog'langan ijarachi bilan tuziladi. Avval unga taklif "
            "havolasini yuboring."
        )

    if car is None:
        if not car_name or not car_name.strip():
            raise ValidationError("Mashina nomi kiritilishi shart.")
        if not plate_number or not plate_number.strip():
            raise ValidationError("Mashina davlat raqami kiritilishi shart.")

        normalized_plate = plate_number.strip().upper()
        existing_car = Car.objects.filter(owner=owner, plate_number=normalized_plate).first()
        if existing_car:
            if (
                existing_car.status == Car.Status.RENTED
                or Contract.objects.filter(car=existing_car, is_active=True).exists()
            ):
                raise ValidationError("Bu davlat raqamli mashinada faol shartnoma mavjud.")
            if existing_car.status == Car.Status.TRANSFERRED:
                raise ValidationError(CAR_IS_TRANSFERRED)

            # Reuse existing available car
            existing_car.name = car_name.strip()
            existing_car.default_price = car_price
            existing_car.status = Car.Status.AVAILABLE
            update_fields = ["name", "default_price", "status"]
            if car_year is not None:
                existing_car.year = car_year
                update_fields.append("year")
            if car_notes is not None:
                existing_car.notes = car_notes.strip()
                update_fields.append("notes")
            existing_car.save(update_fields=update_fields)
            car = existing_car
        else:
            car = create_car_service(
                owner=owner,
                name=car_name.strip(),
                plate_number=normalized_plate,
                default_price=car_price,
                year=car_year,
                notes=car_notes or "",
            )
    else:
        if car.owner_id != owner.id:
            raise ValidationError("Mashina yoki ijarachi sizga tegishli emas.")

        car.refresh_from_db(fields=["status"])  # it was read before the owner was locked
        if car.status == Car.Status.TRANSFERRED:
            raise ValidationError(CAR_IS_TRANSFERRED)
        if car.status != Car.Status.AVAILABLE:
            raise ValidationError("Mashina band yoki ta'mirda.")

        if Contract.objects.filter(car=car, is_active=True).exists():
            raise ValidationError("Bu mashina bo'yicha faol shartnoma bor.")

        # Update car year and notes if provided
        car_update_fields = []
        if car_year is not None and car.year != car_year:
            car.year = car_year
            car_update_fields.append("year")
        if car_notes is not None and car.notes != car_notes.strip():
            car.notes = car_notes.strip()
            car_update_fields.append("notes")
        if car_update_fields:
            car.save(update_fields=car_update_fields)

    if annual_percent is None:
        user_setting, _ = UserSetting.objects.get_or_create(owner=owner)
        annual_percent = user_setting.default_annual_percent

    totals = calculate_contract_totals(
        car_price=car_price,
        initial_payment=initial_payment,
        annual_percent=annual_percent,
        months_count=months_count,
    )

    contract = Contract.objects.create(
        owner=owner,
        car=car,
        driver=driver,
        car_price=car_price,
        initial_payment=initial_payment,
        annual_percent=annual_percent,
        months_count=months_count,
        payment_day=payment_day,
        principal_amount=totals["principal_amount"],
        total_amount=totals["total_amount"],
        monthly_amount=totals["monthly_amount"],
        start_date=start_date,
        is_active=True,
    )

    car.status = Car.Status.RENTED
    car.save(update_fields=["status"])

    Payment.objects.bulk_create(
        Payment(contract=contract, month_number=month, due_date=due_date, expected_amount=amount)
        for month, due_date, amount in _contract_schedule(contract)
    )
    invalidate_tenant_cache(owner.id, getattr(owner, "telegram_id", None))
    return contract


def _lock_mistaken_contract(owner: User, contract: Contract) -> None:
    """A contract may be corrected or removed while it runs and no monthly payment is in."""
    if contract.owner_id != owner.id:
        raise ValidationError("Ushbu shartnoma sizga tegishli emas.")
    if not _lock_contract(contract.pk):
        raise ValidationError("Shartnoma yopilgan, uni o'zgartirib bo'lmaydi.")
    if contract.payments.filter(paid_amount__gt=0).exists():
        raise ValidationError(
            "Bu shartnoma bo'yicha oylik to'lov qabul qilingan, endi uni o'zgartirib "
            "bo'lmaydi. To'lov xato kiritilgan bo'lsa, avval uni bekor qiling."
        )


@transaction.atomic
def update_contract_service(*, owner: User, contract: Contract, **terms) -> Contract:
    """
    Corrects the terms of a contract (price, initial payment, percent, months, payment day,
    start) and makes its schedule again. An installment keeps its row, as cancelled payments
    and online orders belong to it.
    """
    _lock_mistaken_contract(owner, contract)
    contract.refresh_from_db()
    if all(getattr(contract, name) == value for name, value in terms.items()):
        return contract
    for name, value in terms.items():
        setattr(contract, name, value)
    totals = calculate_contract_totals(
        car_price=contract.car_price,
        initial_payment=contract.initial_payment,
        annual_percent=contract.annual_percent,
        months_count=contract.months_count,
    )
    for name, value in totals.items():
        setattr(contract, name, value)
    contract.save()

    extra = contract.payments.filter(month_number__gt=contract.months_count)
    used = extra.filter(Q(entries__isnull=False) | Q(online_transactions__isnull=False))
    last_used = used.aggregate(month=Max("month_number"))["month"]
    if last_used:
        raise ValidationError(
            f"{last_used}-oy bo'yicha to'lov yozuvi bor, muddat undan qisqa bo'lmaydi."
        )
    extra.delete()

    today = timezone.localdate()
    installments = {p.month_number: p for p in contract.payments.select_for_update()}
    for month, due_date, amount in _contract_schedule(contract):
        payment = installments.get(month) or Payment(contract=contract, month_number=month)
        payment.due_date = due_date
        payment.expected_amount = amount
        payment.status = Payment.Status.PENDING
        payment.notified_7days_before = False
        if payment.is_postponed:
            # The new due date is the one agreed now
            payment.is_postponed = False
            payment.comment = ""
        if due_date >= today:
            payment.promised_date = None
        payment.save()

    invalidate_tenant_cache(owner.id, owner.telegram_id)
    return contract


@transaction.atomic
def delete_contract_service(*, owner: User, contract: Contract) -> None:
    """Removes a contract made by mistake. The car is free again, and the renter stays."""
    _lock_mistaken_contract(owner, contract)
    if contract.payments.filter(online_transactions__isnull=False).exists():
        raise ValidationError(
            "Bu shartnoma bo'yicha onlayn to'lov boshlangan, shuning uchun uni o'chirib "
            "bo'lmaydi. Uni yopishingiz mumkin."
        )
    car = contract.car
    contract.delete()
    car.status = Car.Status.AVAILABLE
    car.save(update_fields=["status"])
    invalidate_tenant_cache(owner.id, owner.telegram_id)


@transaction.atomic
def record_payment_service(
    *,
    owner: User,
    payment: Payment,
    amount: Decimal,
    comment: str = "",
    received_on: date | None = None,
    paid_in: str = "",
) -> Payment:
    """
    Safely records a partial or full payment on a tenant contract installment, and one
    PaymentEntry for every installment it credits. `received_on` is the day the money came, if
    it is entered later; `paid_in` tells the sum in another currency and goes to the comment.
    """
    if payment.contract.owner_id != owner.id:
        raise ValidationError("Ushbu to'lov sizga tegishli emas.")

    if amount <= Decimal("0.00"):
        raise ValidationError("To'lov summasi 0 dan katta bo'lishi kerak.")

    received_at = timezone.now()
    today = timezone.localdate(received_at)
    if received_on and received_on != today:
        if received_on > today:
            raise ValidationError("Pul olingan sana bugundan keyin bo'lmaydi.")
        if received_on < payment.contract.start_date:
            raise ValidationError(
                "Pul olingan sana shartnoma boshlanishidan "
                f"({payment.contract.start_date:%d.%m.%Y}) oldin bo'lmaydi."
            )
        hour = timezone.localtime(received_at).time()
        received_at = timezone.make_aware(datetime.combine(received_on, hour))
    max_comment = PaymentEntry._meta.get_field("comment").max_length
    comment = " · ".join(filter(None, (paid_in, comment.strip())))[:max_comment]

    # Concurrent submissions must not overwrite each other
    _lock_contract(payment.contract_id)
    open_payments = list(
        Payment.objects.select_for_update()
        .filter(
            contract_id=payment.contract_id,
            month_number__gte=payment.month_number,
            status__in=Payment.OPEN_STATUSES,
        )
        .order_by("month_number")
    )
    if not open_payments or open_payments[0].pk != payment.pk:
        raise ValidationError("To'langan yoki bekor qilingan to'lovga pul qabul qilib bo'lmaydi.")

    # Ensure all previous installments for this contract are paid
    has_unpaid_prior_months = (
        Payment.objects.filter(
            contract_id=payment.contract_id,
            month_number__lt=payment.month_number,
        )
        .exclude(status=Payment.Status.PAID)
        .exists()
    )

    if has_unpaid_prior_months:
        raise ValidationError(
            f"{payment.month_number}-oy to'lovini amalga oshirishdan oldin undan oldingi "
            "oylarning to'lovi to'liq yopilishi kerak."
        )

    total_remaining = sum((p.remaining_amount for p in open_payments), Decimal("0.00"))
    if amount > total_remaining:
        raise ValidationError(
            f"To'lov summasi shartnoma bo'yicha qolgan qarzdan ({total_remaining}$) oshib ketdi."
        )

    # Any excess over this installment is carried forward to the following months.
    left = amount
    entries = []
    for p in open_payments:
        if left <= Decimal("0.00"):
            break
        share = min(left, p.remaining_amount)
        p.paid_amount += share
        left -= share
        p.status = (
            Payment.Status.PAID if p.paid_amount >= p.expected_amount else Payment.Status.PARTIAL
        )
        p.paid_at = received_at
        if p.pk == payment.pk and comment:
            p.comment = comment
        p.save(update_fields=["paid_amount", "status", "paid_at", "comment"])
        if share:
            entries.append(
                PaymentEntry(payment=p, amount=share, received_at=received_at, comment=comment)
            )
    PaymentEntry.objects.bulk_create(entries)

    # A promise that is still ahead is about the whole debt: when this payment closes the
    # installment it was noted on, it stays with the next overdue one.
    promised = open_payments[0].promised_date
    rest = next((p for p in open_payments if p.status != Payment.Status.PAID), None)
    if (
        promised
        and promised >= today
        and rest
        and rest.due_date < today
        and not rest.promised_date
    ):
        rest.promised_date = promised
        rest.save(update_fields=["promised_date"])

    payment = open_payments[0]
    invalidate_tenant_cache(owner.id, getattr(owner, "telegram_id", None))

    receipt = [payment.id, str(amount)]
    if paid_in or timezone.localdate(received_at) != today:
        receipt += [timezone.localdate(received_at).isoformat(), paid_in]
    queue_after_commit(send_payment_receipt_notification_task, *receipt)
    return payment


@transaction.atomic
def cancel_payment_service(*, owner: User, contract: Contract, payment_id: int) -> None:
    """
    Takes back the last payment of a contract, entered by mistake. `payment_id` is the id of its
    row in the payment history. The months it covered are open again, and the history keeps it
    as cancelled: the opposite entries stand at the same time, so the month in which it was
    booked loses the money that was never received.
    """
    if contract.owner_id != owner.id:
        raise ValidationError("Ushbu shartnoma sizga tegishli emas.")
    if not _lock_contract(contract.pk):
        raise ValidationError("Yopilgan shartnomadagi to'lovni bekor qilib bo'lmaydi.")

    rows = received_payments(contract)
    row = next((r for r in rows if r.id == payment_id), None)
    if row is None:
        raise ValidationError("To'lov topilmadi. Sahifani yangilab, qayta urinib ko'ring.")
    if row.cancel_note:
        raise ValidationError("Bu to'lov allaqachon bekor qilingan.")
    if row is not cancellable_payment(contract, rows):
        raise ValidationError(
            "Faqat eng oxirgi, qo'lda kiritilgan to'lovni bekor qilish mumkin. Onlayn to'lov "
            "va undan oldingilari bekor qilinmaydi."
        )

    kept = [e for r in rows if r is not row and not r.cancel_note for e in r.entries]
    installments = contract.payments.select_for_update().in_bulk()
    for entry in row.entries:
        payment = installments[entry.payment_id]
        payment.paid_amount -= entry.amount
        payment.status = (
            Payment.Status.PARTIAL
            if payment.paid_amount > Decimal("0.00")
            else Payment.Status.PENDING
        )
        # paid_at and comment belong to the last payment, which is now the one before
        before = max(
            (e for e in kept if e.payment_id == payment.pk), key=lambda e: e.pk, default=None
        )
        payment.paid_at = before.received_at if before else None
        note, _, rest = payment.comment.partition(" | ")
        if note and note == entry.comment:
            payment.comment = rest or (before.comment if before else "")
        payment.save(update_fields=["paid_amount", "status", "paid_at", "comment"])

    cancel_note = f"{CANCEL_PREFIX}{timezone.localtime():%d.%m.%Y %H:%M}"
    PaymentEntry.objects.bulk_create(
        [
            PaymentEntry(
                payment_id=entry.payment_id,
                amount=-entry.amount,
                received_at=entry.received_at,
                comment=cancel_note,
            )
            for entry in row.entries
        ]
    )
    invalidate_tenant_cache(owner.id, getattr(owner, "telegram_id", None))
    queue_after_commit(
        send_payment_cancelled_notification_task,
        contract.pk,
        str(row.amount),
        timezone.localdate(row.received_at).isoformat(),
    )


def sync_payment_entries(payment: Payment, *, paid_at_changed: bool = False) -> None:
    """
    Carries a hand edit of an installment (Django admin) over to its entries: a changed
    paid_amount is booked as the difference, otherwise a changed paid_at moves the last entry.
    """
    entries = list(payment.entries.all())
    diff = payment.paid_amount - sum((e.amount for e in entries), Decimal("0.00"))
    last = entries[-1] if entries else None
    if diff:
        # Money taken back belongs to the month in which it was booked
        fallback = last.received_at if last and diff < 0 else timezone.now()
        PaymentEntry.objects.create(
            payment=payment,
            amount=diff,
            received_at=payment.paid_at or fallback,
            comment=ADMIN_COMMENT,
        )
    elif paid_at_changed and last and payment.paid_at:
        last.received_at = payment.paid_at
        last.save(update_fields=["received_at"])


@transaction.atomic
def set_promised_date_service(
    *,
    owner: User,
    payment: Payment,
    promised_date: date | None,
) -> Payment:
    """
    Stores the date by which the renter promised to pay an open installment; None clears it.
    Only a note for the arendator: due dates, statuses and reminders do not depend on it.
    """
    if payment.contract.owner_id != owner.id:
        raise ValidationError("Ushbu to'lov sizga tegishli emas.")

    _lock_contract(payment.contract_id)
    payment = (
        Payment.objects.select_for_update(of=("self",))
        .select_related("contract")
        .get(pk=payment.pk)
    )
    if not payment.contract.is_active:
        raise ValidationError("Yopilgan shartnoma to'loviga sana belgilab bo'lmaydi.")

    if payment.status not in Payment.OPEN_STATUSES:
        raise ValidationError("To'langan yoki bekor qilingan to'lovga sana belgilab bo'lmaydi.")

    if promised_date is not None:
        today = timezone.localdate()
        if promised_date < today:
            raise ValidationError("Va'da qilingan sana bugundan oldin bo'lmasin.")
        if promised_date > today + timedelta(days=366):
            raise ValidationError("Va'da qilingan sana bir yildan uzoq bo'lmasin.")

    payment.promised_date = promised_date
    payment.save(update_fields=["promised_date"])
    invalidate_tenant_cache(owner.id, getattr(owner, "telegram_id", None))
    return payment


@transaction.atomic
def postpone_contract_payments_service(
    *,
    owner: User,
    payment: Payment,
    comment: str = "",
) -> list[Payment]:
    """
    Shifts the current unpaid installment and all subsequent unpaid installments
    forward by exactly 1 calendar month, clamping to the contract payment day.
    Appends a postponement note to the triggered payment's comment.
    """
    if payment.contract.owner_id != owner.id:
        raise ValidationError("Ushbu to'lov sizga tegishli emas.")

    if not _lock_contract(payment.contract_id):
        raise ValidationError("Yopilgan shartnoma to'lovlarini surib bo'lmaydi.")
    payment.refresh_from_db()  # a second tap must see that the month is already postponed

    if payment.status in (Payment.Status.PAID, Payment.Status.CANCELLED):
        raise ValidationError(
            "Faqat kutilayotgan yoki qisman to'langan to'lovlarni surish mumkin."
        )

    if payment.is_postponed or "[1 oyga surildi]" in (payment.comment or ""):
        raise ValidationError(
            "Ushbu oy to'lovi allaqachon 1 marta surilgan. Har bir oy to'lovini faqat bir marta "
            "surishga ruxsat berilgan."
        )

    has_unpaid_prior_months = (
        Payment.objects.filter(
            contract=payment.contract,
            month_number__lt=payment.month_number,
        )
        .exclude(status=Payment.Status.PAID)
        .exists()
    )

    if has_unpaid_prior_months:
        raise ValidationError(
            f"{payment.month_number}-oy to'lovini surishdan oldin undan oldingi oylarning to'lovi "
            "to'liq yopilishi kerak."
        )

    payments_to_shift = list(
        Payment.objects.select_for_update()
        .filter(
            contract=payment.contract,
            status__in=Payment.OPEN_STATUSES,
            month_number__gte=payment.month_number,
        )
        .order_by("month_number")
    )

    if not payments_to_shift:
        raise ValidationError("Surish uchun to'lovlar topilmadi.")

    today = timezone.localdate()
    contract_day = payment.contract.payment_day
    for p in payments_to_shift:
        target = p.due_date + relativedelta(months=1)
        max_days = calendar.monthrange(target.year, target.month)[1]
        p.due_date = date(target.year, target.month, min(contract_day, max_days))
        p.notified_7days_before = False
        if p.due_date >= today:
            # The new due date replaces what the renter promised for the old one
            p.promised_date = None
        if p.status == Payment.Status.OVERDUE and p.due_date >= today:
            p.status = (
                Payment.Status.PARTIAL
                if p.paid_amount > Decimal("0.00")
                else Payment.Status.PENDING
            )

    clean_comment = (comment or "").strip()
    note = f"[1 oyga surildi] {clean_comment}" if clean_comment else "[1 oyga surildi]"
    for p in payments_to_shift:
        if p.id == payment.id:
            p.is_postponed = True
            if p.comment:
                p.comment = f"{p.comment} | {note}" if note not in p.comment else p.comment
            else:
                p.comment = note
            payment.comment = p.comment
            payment.is_postponed = True

    Payment.objects.bulk_update(
        payments_to_shift,
        [
            "due_date",
            "comment",
            "is_postponed",
            "status",
            "notified_7days_before",
            "promised_date",
        ],
    )
    invalidate_tenant_cache(owner.id, getattr(owner, "telegram_id", None))
    return payments_to_shift


@transaction.atomic
def close_contract_service(
    *,
    owner: User,
    contract: Contract,
    close_note: str = "",
    car_transferred: bool = False,
) -> Contract:
    """
    Closes an active contract, frees the linked car to 'available', and cancels pending payments.
    With `car_transferred`, only for a contract that is paid in full, the car has become the
    renter's own and leaves the fleet instead.
    """
    if contract.owner_id != owner.id:
        raise ValidationError("Ushbu shartnoma sizga tegishli emas.")

    if not _lock_contract(contract.pk):
        raise ValidationError("Shartnoma allaqachon yopilgan.")
    if car_transferred and not contract.is_paid_in_full:
        raise ValidationError(
            "Shartnoma to'liq to'lanmagan, shuning uchun mashinani ijarachiga o'tgan deb "
            "belgilab bo'lmaydi."
        )

    contract.payments.filter(status__in=Payment.OPEN_STATUSES).update(
        status=Payment.Status.CANCELLED
    )

    contract.is_active = False
    contract.closed_at = timezone.now()
    contract.close_note = close_note.strip()
    contract.save(update_fields=["is_active", "closed_at", "close_note"])
    _set_transferred(contract, car_transferred)
    invalidate_tenant_cache(owner.id, getattr(owner, "telegram_id", None))

    return contract


def _set_transferred(contract: Contract, transferred: bool) -> None:
    """The car's status and the day on the contract always change together."""
    contract.transferred_on = timezone.localdate() if transferred else None
    contract.save(update_fields=["transferred_on"])
    contract.car.status = Car.Status.TRANSFERRED if transferred else Car.Status.AVAILABLE
    contract.car.save(update_fields=["status"])


@transaction.atomic
def set_car_transferred_service(*, owner: User, contract: Contract, transferred: bool) -> Contract:
    """
    Marks the car of a closed contract as the renter's own, or takes the mark back: then the car
    is in the fleet again. A repeated request changes nothing.
    """
    if contract.owner_id != owner.id:
        raise ValidationError("Ushbu shartnoma sizga tegishli emas.")
    # The same lock as in create_contract_service: the car may be rented again right now
    User.objects.select_for_update().get(pk=owner.pk)
    if _lock_contract(contract.pk):
        raise ValidationError("Avval shartnomani yakunlang.")

    # Again under the lock: the state may have changed since the contract was read
    contract = Contract.objects.select_related("car", "driver").get(pk=contract.pk)
    if transferred == (contract.transferred_on is not None):
        return contract
    if transferred and not contract.can_transfer_car:
        raise ValidationError(
            "Faqat to'liq to'langan shartnomaning mashinasi ijarachiga o'tadi."
            if not contract.is_paid_in_full
            else "Bu mashina shu shartnomadan keyin yana ijaraga berilgan."
        )
    _set_transferred(contract, transferred)
    invalidate_tenant_cache(owner.id, owner.telegram_id)
    return contract
