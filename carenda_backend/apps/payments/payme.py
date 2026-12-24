"""Payme Merchant API (JSON-RPC). Payme always expects HTTP 200 with a result or an error."""

import base64
import binascii
import hmac
import logging
import time
from datetime import datetime

from django.db import transaction

from . import services
from .models import MerchantAccount, Provider, Transaction

logger = logging.getLogger(__name__)

INSUFFICIENT_PRIVILEGE = -32504
INVALID_JSON = -32700
METHOD_NOT_FOUND = -32601
WRONG_AMOUNT = -31001
TRANSACTION_NOT_FOUND = -31003
CANNOT_CANCEL = -31007
CANNOT_PERFORM = -31008
ORDER_NOT_FOUND = -31050
ORDER_BUSY = -31051

# Payme cancels a transaction that was created but not performed within 12 hours.
TIMEOUT_MS = 12 * 60 * 60 * 1000
REASON_TIMEOUT = 4

STATE_CREATED = 1
STATE_PAID = 2
STATE_CANCELLED = -1
STATE_CANCELLED_AFTER_PAID = -2


class PaymeError(Exception):
    def __init__(self, code: int, message: str, data: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def _msg(text: str) -> dict:
    return {"uz": text, "ru": text, "en": text}


def _now_ms() -> int:
    return int(time.time() * 1000)


def _ms(dt: datetime | None) -> int:
    return int(dt.timestamp() * 1000) if dt else 0


def is_authorized(merchant: MerchantAccount, header: str) -> bool:
    if not header.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(header[6:]).decode()
    except (binascii.Error, UnicodeDecodeError):
        return False
    login, _, key = decoded.partition(":")
    return login == "Paycom" and hmac.compare_digest(key, merchant.secret_key)


def _payme_state(tx: Transaction) -> int:
    if tx.state == Transaction.State.PAID:
        return STATE_PAID
    if tx.state == Transaction.State.CANCELLED:
        return STATE_CANCELLED
    return STATE_CREATED


def _order(merchant: MerchantAccount, params: dict, lock: bool = False) -> Transaction:
    account = params.get("account") or {}
    try:
        order_id = int(account.get("order_id"))
    except (TypeError, ValueError):
        raise PaymeError(ORDER_NOT_FOUND, "Buyurtma topilmadi", "order_id") from None
    qs = Transaction.objects.filter(pk=order_id, merchant=merchant, provider=Provider.PAYME)
    tx = (qs.select_for_update() if lock else qs).first()
    if not tx:
        raise PaymeError(ORDER_NOT_FOUND, "Buyurtma topilmadi", "order_id")
    if params.get("amount") != tx.amount_tiyin:
        raise PaymeError(WRONG_AMOUNT, "Summa noto'g'ri")
    return tx


def _by_payme_id(merchant: MerchantAccount, params: dict) -> Transaction:
    tx = (
        Transaction.objects.select_for_update()
        .filter(
            merchant=merchant,
            provider=Provider.PAYME,
            provider_transaction_id=str(params.get("id") or ""),
        )
        .exclude(provider_transaction_id="")
        .first()
    )
    if not tx:
        raise PaymeError(TRANSACTION_NOT_FOUND, "Tranzaksiya topilmadi")
    return tx


def _check_payable(tx: Transaction) -> None:
    try:
        services.ensure_payable(tx)
    except services.OrderNotPayable as exc:
        raise PaymeError(ORDER_NOT_FOUND, str(exc), "order_id") from exc


def check_perform_transaction(merchant, params):
    tx = _order(merchant, params)
    if tx.state == Transaction.State.PENDING:
        raise PaymeError(ORDER_BUSY, "Buyurtma to'lanmoqda", "order_id")
    _check_payable(tx)
    return {"allow": True}


def create_transaction(merchant, params):
    payme_id = str(params.get("id") or "")
    existing = (
        Transaction.objects.select_for_update()
        .filter(merchant=merchant, provider=Provider.PAYME, provider_transaction_id=payme_id)
        .first()
    )
    if existing:
        if existing.state != Transaction.State.PENDING:
            raise PaymeError(CANNOT_PERFORM, "Tranzaksiyani bajarib bo'lmaydi")
        if _now_ms() - (existing.provider_create_time or 0) > TIMEOUT_MS:
            services.cancel(existing, reason=REASON_TIMEOUT)
            raise PaymeError(CANNOT_PERFORM, "Tranzaksiya muddati o'tgan")
        return {
            "create_time": existing.provider_create_time,
            "transaction": str(existing.pk),
            "state": STATE_CREATED,
        }

    tx = _order(merchant, params, lock=True)
    if tx.state == Transaction.State.PENDING:
        # Another Payme transaction already holds this order.
        raise PaymeError(ORDER_BUSY, "Buyurtma to'lanmoqda", "order_id")
    _check_payable(tx)

    tx.state = Transaction.State.PENDING
    tx.provider_transaction_id = payme_id
    tx.provider_create_time = int(params.get("time") or _now_ms())
    tx.save(
        update_fields=["state", "provider_transaction_id", "provider_create_time", "updated_at"]
    )
    return {"create_time": tx.provider_create_time, "transaction": str(tx.pk), "state": 1}


def perform_transaction(merchant, params):
    tx = _by_payme_id(merchant, params)
    if tx.state == Transaction.State.PENDING:
        if _now_ms() - (tx.provider_create_time or 0) > TIMEOUT_MS:
            services.cancel(tx, reason=REASON_TIMEOUT)
            raise PaymeError(CANNOT_PERFORM, "Tranzaksiya muddati o'tgan")
        try:
            tx = services.fulfill(tx)
        except services.OrderNotPayable as exc:
            logger.warning("Payme order %s could not be credited: %s", tx.pk, exc)
            raise PaymeError(CANNOT_PERFORM, str(exc)) from exc
    if tx.state != Transaction.State.PAID:
        raise PaymeError(CANNOT_PERFORM, "Tranzaksiyani bajarib bo'lmaydi")
    return {"transaction": str(tx.pk), "perform_time": _ms(tx.perform_time), "state": STATE_PAID}


def cancel_transaction(merchant, params):
    tx = _by_payme_id(merchant, params)
    if tx.state == Transaction.State.PAID:
        # The subscription or installment is already credited; refunds are handled by hand.
        raise PaymeError(CANNOT_CANCEL, "To'lov bajarilgan, bekor qilib bo'lmaydi")
    if tx.state == Transaction.State.PENDING:
        services.cancel(tx, reason=params.get("reason"))
    return {
        "transaction": str(tx.pk),
        "cancel_time": _ms(tx.cancel_time),
        "state": _payme_state(tx),
    }


def _details(tx: Transaction) -> dict:
    return {
        "create_time": tx.provider_create_time or 0,
        "perform_time": _ms(tx.perform_time),
        "cancel_time": _ms(tx.cancel_time),
        "transaction": str(tx.pk),
        "state": _payme_state(tx),
        "reason": tx.cancel_reason,
    }


def check_transaction(merchant, params):
    return _details(_by_payme_id(merchant, params))


def get_statement(merchant, params):
    start, end = int(params.get("from") or 0), int(params.get("to") or 0)
    txs = (
        Transaction.objects.filter(
            merchant=merchant,
            provider=Provider.PAYME,
            provider_create_time__gte=start,
            provider_create_time__lte=end,
        )
        .exclude(provider_transaction_id="")
        .order_by("provider_create_time")
    )
    return {
        "transactions": [
            {
                "id": tx.provider_transaction_id,
                "time": tx.provider_create_time,
                "amount": tx.amount_tiyin,
                "account": {"order_id": str(tx.pk)},
                **_details(tx),
            }
            for tx in txs
        ]
    }


METHODS = {
    "CheckPerformTransaction": check_perform_transaction,
    "CreateTransaction": create_transaction,
    "PerformTransaction": perform_transaction,
    "CancelTransaction": cancel_transaction,
    "CheckTransaction": check_transaction,
    "GetStatement": get_statement,
}


def handle(merchant: MerchantAccount, auth_header: str, body: dict | None) -> dict:
    request_id = body.get("id") if isinstance(body, dict) else None

    def error(code: int, message: str, data: str | None = None) -> dict:
        err = {"code": code, "message": _msg(message)}
        if data:
            err["data"] = data
        return {"jsonrpc": "2.0", "id": request_id, "error": err}

    if not is_authorized(merchant, auth_header):
        return error(INSUFFICIENT_PRIVILEGE, "Ruxsat yo'q")
    if not isinstance(body, dict) or not isinstance(body.get("params"), dict):
        return error(INVALID_JSON, "Noto'g'ri so'rov")
    method = METHODS.get(body.get("method"))
    if not method:
        return error(METHOD_NOT_FOUND, "Metod topilmadi")

    with transaction.atomic():
        # Caught inside the block on purpose: a timeout cancellation made just before the
        # error must still be committed. Crediting runs in its own savepoint (services.fulfill)
        # and is rolled back by itself when it fails.
        try:
            result = method(merchant, body["params"])
        except PaymeError as exc:
            return error(exc.code, exc.message, exc.data)
    return {"jsonrpc": "2.0", "id": request_id, "result": result}
