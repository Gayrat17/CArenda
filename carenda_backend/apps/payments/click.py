"""Click Shop API: Click calls Prepare (action=0) and then Complete (action=1)."""

import hashlib
import hmac
import logging
from decimal import Decimal, InvalidOperation

from django.db import transaction

from . import services
from .models import MerchantAccount, Provider, Transaction

logger = logging.getLogger(__name__)

SUCCESS = 0
SIGN_FAILED = -1
WRONG_AMOUNT = -2
ACTION_NOT_FOUND = -3
ALREADY_PAID = -4
ORDER_NOT_FOUND = -5
TRANSACTION_NOT_FOUND = -6
BAD_REQUEST = -8
CANCELLED = -9

PREPARE = "0"
COMPLETE = "1"


def _sign(p: dict, secret: str, with_prepare_id: bool) -> str:
    parts = [p["click_trans_id"], p["service_id"], secret, p["merchant_trans_id"]]
    if with_prepare_id:
        parts.append(p.get("merchant_prepare_id", ""))
    parts += [p["amount"], p["action"], p["sign_time"]]
    return hashlib.md5("".join(str(x) for x in parts).encode()).hexdigest()


REQUIRED = (
    "click_trans_id",
    "service_id",
    "merchant_trans_id",
    "amount",
    "action",
    "sign_time",
    "sign_string",
)


def handle(merchant: MerchantAccount, params: dict, expected_action: str) -> dict:
    p = {k: str(v) for k, v in params.items()}
    reply = {
        "click_trans_id": p.get("click_trans_id"),
        "merchant_trans_id": p.get("merchant_trans_id"),
    }

    def error(code: int, note: str) -> dict:
        return {**reply, "error": code, "error_note": note}

    if any(not p.get(k) for k in REQUIRED):
        return error(BAD_REQUEST, "Error in request from click")

    is_complete = expected_action == COMPLETE
    expected_sign = _sign(p, merchant.secret_key, with_prepare_id=is_complete)
    if not hmac.compare_digest(expected_sign, p["sign_string"].lower()):
        return error(SIGN_FAILED, "SIGN CHECK FAILED!")
    if p["service_id"] != merchant.service_id:
        return error(BAD_REQUEST, "Error in request from click")
    if p["action"] != expected_action:
        return error(ACTION_NOT_FOUND, "Action not found")

    try:
        amount = Decimal(p["amount"])
        order_id = int(p["merchant_trans_id"])
    except (InvalidOperation, ValueError):
        return error(BAD_REQUEST, "Error in request from click")

    with transaction.atomic():
        tx = (
            Transaction.objects.select_for_update()
            .filter(pk=order_id, merchant=merchant, provider=Provider.CLICK)
            .first()
        )
        if not tx:
            return error(ORDER_NOT_FOUND, "Order not found")
        if amount != Decimal(tx.amount):
            return error(WRONG_AMOUNT, "Incorrect parameter amount")

        if is_complete:
            return _complete(tx, p, reply, error)
        return _prepare(tx, p, reply, error)


def _prepare(tx: Transaction, p: dict, reply: dict, error) -> dict:
    if tx.state == Transaction.State.PAID:
        return error(ALREADY_PAID, "Already paid")
    if tx.state == Transaction.State.PENDING and tx.provider_transaction_id != p["click_trans_id"]:
        return error(CANCELLED, "Order is being paid by another transaction")
    try:
        services.ensure_payable(tx)
    except services.OrderNotPayable as exc:
        return error(CANCELLED, str(exc))

    tx.state = Transaction.State.PENDING
    tx.provider_transaction_id = p["click_trans_id"]
    tx.save(update_fields=["state", "provider_transaction_id", "updated_at"])
    return {**reply, "merchant_prepare_id": tx.pk, "error": SUCCESS, "error_note": "Success"}


def _complete(tx: Transaction, p: dict, reply: dict, error) -> dict:
    if p.get("merchant_prepare_id") != str(tx.pk) or (
        tx.provider_transaction_id != p["click_trans_id"]
    ):
        return error(TRANSACTION_NOT_FOUND, "Transaction does not exist")
    if tx.state == Transaction.State.PAID:
        return error(ALREADY_PAID, "Already paid")
    if tx.state == Transaction.State.CANCELLED:
        return error(CANCELLED, "Transaction cancelled")

    # Click reports its own failure (e.g. not enough money) through a negative `error`.
    try:
        click_error = int(p.get("error") or 0)
    except ValueError:
        click_error = 0
    if click_error < 0:
        services.cancel(tx, note=p.get("error_note", "Click error"))
        return error(CANCELLED, "Transaction cancelled")

    try:
        services.fulfill(tx)
    except services.OrderNotPayable as exc:
        logger.warning("Click order %s could not be credited: %s", tx.pk, exc)
        services.cancel(tx, note=str(exc))
        return error(CANCELLED, str(exc))
    return {**reply, "merchant_confirm_id": tx.pk, "error": SUCCESS, "error_note": "Success"}
