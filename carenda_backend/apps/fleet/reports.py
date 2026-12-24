"""What an arendator received in one month, and for which cars."""

import calendar
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db.models import Min, Sum
from django.utils import timezone

from apps.fleet.models import Contract, PaymentEntry
from apps.users.models import User

ZERO = Decimal("0.00")


def _first_month(owner: User, current: date) -> date:
    """The month of the oldest money or contract; the current one while there is neither."""
    received = PaymentEntry.objects.filter(payment__contract__owner=owner).aggregate(
        first=Min("received_at")
    )["first"]
    days = [
        Contract.objects.filter(owner=owner).aggregate(first=Min("start_date"))["first"],
        timezone.localtime(received).date() if received else None,
    ]
    return min([d.replace(day=1) for d in days if d] + [current])


def get_month_report(owner: User, month: date) -> dict:
    """
    Money received in the month of `month`, counted as the home page counts the current one:
    installments by the day each sum arrived (local time), initial payments by the day the
    contract starts, once that day has come.
    """
    today = timezone.localdate()
    current = today.replace(day=1)
    start = month.replace(day=1)
    first = _first_month(owner, current)

    # (car id, name, plate) -> [installments, initial payments]
    cars: dict[tuple, list[Decimal]] = {}
    # Nothing is older than the first month, so there is nothing to ask the database for
    if start >= first:
        end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
        installments = (
            PaymentEntry.objects.filter(
                payment__contract__owner=owner,
                received_at__gte=timezone.make_aware(datetime.combine(start, time.min)),
                received_at__lt=timezone.make_aware(
                    datetime.combine(end + timedelta(days=1), time.min)
                ),
            )
            .values_list(
                "payment__contract__car_id",
                "payment__contract__car__name",
                "payment__contract__car__plate_number",
            )
            .annotate(total=Sum("amount"))
            .order_by()
        )
        initial = (
            Contract.objects.filter(
                owner=owner, start_date__gte=start, start_date__lte=min(end, today)
            )
            .values_list("car_id", "car__name", "car__plate_number")
            .annotate(total=Sum("initial_payment"))
            .order_by()
        )
        for column, rows in enumerate((installments, initial)):
            for *car, total in rows:
                cars.setdefault(tuple(car), [ZERO, ZERO])[column] += total

    received = sorted(
        ((car, parts) for car, parts in cars.items() if sum(parts)),
        key=lambda row: (-sum(row[1]), row[0][1], row[0][0]),
    )
    installments_usd = sum((parts[0] for parts in cars.values()), ZERO)
    initial_usd = sum((parts[1] for parts in cars.values()), ZERO)
    return {
        "month": f"{start:%Y-%m}",
        "first_month": f"{first:%Y-%m}",
        "last_month": f"{current:%Y-%m}",
        "received_usd": f"{installments_usd + initial_usd:.2f}",
        "received_installments_usd": f"{installments_usd:.2f}",
        "received_initial_usd": f"{initial_usd:.2f}",
        "cars": [
            {
                "car_id": car_id,
                "car_name": name,
                "plate_number": plate,
                "installments_usd": f"{parts[0]:.2f}",
                "initial_usd": f"{parts[1]:.2f}",
                "received_usd": f"{sum(parts):.2f}",
            }
            for (car_id, name, plate), parts in received
        ],
    }
