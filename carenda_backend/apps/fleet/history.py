"""What was received on a contract, one row for every time the renter paid."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from apps.fleet.models import Contract, PaymentEntry

ADMIN_COMMENT = "Admin panelda o'zgartirildi"
CANCEL_PREFIX = "Bekor qilindi: "


@dataclass
class ReceivedPayment:
    """
    Money received at once: one entry per month it covered, all with the same time and comment.
    A cancelled one keeps its entries; the opposite ones, with the same time, give the note.
    """

    entries: list[PaymentEntry]
    cancel_note: str = ""

    @property
    def id(self) -> int:
        return max(entry.pk for entry in self.entries)

    @property
    def received_at(self) -> datetime:
        return self.entries[0].received_at

    @property
    def comment(self) -> str:
        return self.entries[0].comment

    @property
    def amount(self) -> Decimal:
        return sum((entry.amount for entry in self.entries), Decimal("0.00"))


def received_payments(contract: Contract) -> list[ReceivedPayment]:
    """All of them, newest first. Corrections made in the admin panel are rows of their own."""
    entries = (
        PaymentEntry.objects.filter(payment__contract=contract)
        .select_related("payment")
        .order_by("-received_at", "payment__month_number", "id")
    )
    rows: dict[tuple, ReceivedPayment] = {}
    cancel_notes: dict[datetime, str] = {}
    for entry in entries:
        if entry.amount < 0 and entry.comment.startswith(CANCEL_PREFIX):
            cancel_notes[entry.received_at] = entry.comment
            continue
        key = (entry.received_at, entry.comment)
        rows.setdefault(key, ReceivedPayment([])).entries.append(entry)
    for row in rows.values():
        if row.comment != ADMIN_COMMENT:
            row.cancel_note = cancel_notes.get(row.received_at, "")
    return list(rows.values())


def cancellable_payment(contract: Contract, rows: list[ReceivedPayment]) -> ReceivedPayment | None:
    """
    The only payment the arendator may take back: the one entered last, by hand, while the
    contract is running. Months are paid in order, so an older one has to wait for the newer.
    """
    live = [row for row in rows if not row.cancel_note]
    if not contract.is_active or not live:
        return None
    last = max(live, key=lambda row: row.id)
    if last.comment == ADMIN_COMMENT or _is_online(contract, last):
        return None
    return last


def _is_online(contract: Contract, row: ReceivedPayment) -> bool:
    from apps.payments.models import Transaction

    paid = Transaction.objects.filter(installment__contract=contract, state=Transaction.State.PAID)
    return row.comment in {tx.label for tx in paid}
