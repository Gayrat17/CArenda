from datetime import datetime, time

from django.db import migrations
from django.utils import timezone


def fill_history(apps, schema_editor):
    """
    One entry for everything received on an installment before the history existed. Only the
    time of its last payment was stored; without it the entry gets the due date.
    """
    Payment = apps.get_model("fleet", "Payment")
    PaymentEntry = apps.get_model("fleet", "PaymentEntry")
    paid = Payment.objects.filter(paid_amount__gt=0, entries__isnull=True)
    PaymentEntry.objects.bulk_create(
        [
            PaymentEntry(
                payment_id=pk,
                amount=amount,
                received_at=paid_at
                or timezone.make_aware(datetime.combine(due_date, time(hour=12))),
            )
            for pk, amount, paid_at, due_date in paid.values_list(
                "pk", "paid_amount", "paid_at", "due_date"
            )
        ],
        batch_size=500,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("fleet", "0012_payment_history"),
    ]

    operations = [
        # Backwards: nothing to do, 0012 drops the table
        migrations.RunPython(fill_history, migrations.RunPython.noop),
    ]
