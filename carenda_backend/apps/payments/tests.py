import base64
import hashlib
import json
import time
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.fleet.models import Car, Contract, Driver, Payment
from apps.users.models import SubscriptionRequest, User

from . import payme
from .models import MerchantAccount, Provider, Transaction
from .rates import RateUnavailable

RATE = "12500"


def click_sign(p: dict, secret: str) -> str:
    parts = [p["click_trans_id"], p["service_id"], secret, p["merchant_trans_id"]]
    if p["action"] == "1":
        parts.append(p["merchant_prepare_id"])
    parts += [p["amount"], p["action"], p["sign_time"]]
    return hashlib.md5("".join(str(x) for x in parts).encode()).hexdigest()


@override_settings(PAYMENTS_USD_UZS_RATE=RATE, WEBAPP_URL="https://app.test")
class PaymentsTestBase(TestCase):
    def setUp(self):
        self.arendator = User.objects.create_user(
            username="aren",
            telegram_id=5001,
            role=User.RoleChoices.ARENDATOR,
            is_onboarded=True,
            phone="+998901000001",
        )
        self.other_arendator = User.objects.create_user(
            username="aren2",
            telegram_id=5002,
            role=User.RoleChoices.ARENDATOR,
            is_onboarded=True,
            phone="+998901000002",
        )
        self.renter = User.objects.create_user(
            username="renter",
            telegram_id=5003,
            role=User.RoleChoices.IJARACHI,
            is_onboarded=True,
            phone="+998901000003",
        )
        car = Car.objects.create(
            owner=self.arendator, name="Cobalt", plate_number="01A001AA", default_price=1000
        )
        driver = Driver.objects.create(
            owner=self.arendator, full_name="Renter", phone="998901000003", user=self.renter
        )
        self.contract = Contract.objects.create(
            owner=self.arendator,
            car=car,
            driver=driver,
            car_price=Decimal("1200.00"),
            months_count=2,
            annual_percent=Decimal(0),
            payment_day=10,
            start_date=date(2026, 1, 1),
        )
        self.month1 = Payment.objects.create(
            contract=self.contract,
            month_number=1,
            due_date=date(2026, 2, 10),
            expected_amount=Decimal("100.00"),
        )
        self.month2 = Payment.objects.create(
            contract=self.contract,
            month_number=2,
            due_date=date(2026, 3, 10),
            expected_amount=Decimal("100.00"),
        )

        self.click_rent = MerchantAccount.objects.create(
            owner=self.arendator,
            provider=Provider.CLICK,
            merchant_id="111",
            service_id="222",
            secret_key="click-secret",
        )
        self.payme_rent = MerchantAccount.objects.create(
            owner=self.arendator,
            provider=Provider.PAYME,
            merchant_id="payme-merchant",
            secret_key="payme-key",
        )
        self.click_platform = MerchantAccount.objects.create(
            provider=Provider.CLICK, merchant_id="900", service_id="901", secret_key="plat-secret"
        )
        self.payme_platform = MerchantAccount.objects.create(
            provider=Provider.PAYME, merchant_id="plat-payme", secret_key="plat-key"
        )

        self.renter_api = APIClient()
        self.renter_api.force_authenticate(self.renter)
        self.aren_api = APIClient()
        self.aren_api.force_authenticate(self.arendator)

    # helpers
    def rent_checkout(self, provider="click", **extra):
        return self.renter_api.post(
            "/api/v1/payments/checkout/rent/",
            {"provider": provider, "installment_id": self.month1.pk, **extra},
            format="json",
        )

    def click_call(self, merchant, tx, action, trans_id="9001", amount=None, **extra):
        p = {
            "click_trans_id": trans_id,
            "service_id": merchant.service_id,
            "click_paydoc_id": "777",
            "merchant_trans_id": str(tx.pk),
            "amount": str(amount if amount is not None else tx.amount),
            "action": action,
            "error": "0",
            "error_note": "Success",
            "sign_time": "2026-12-24 10:00:00",
        }
        if action == "1":
            p["merchant_prepare_id"] = str(tx.pk)
        p.update(extra)
        p["sign_string"] = click_sign(p, merchant.secret_key)
        url = "prepare" if action == "0" else "complete"
        return self.client.post(f"/api/v1/payments/click/{merchant.public_id}/{url}/", p).json()

    def payme_call(self, merchant, method, params, key=None):
        token = base64.b64encode(f"Paycom:{key or merchant.secret_key}".encode()).decode()
        return self.client.post(
            f"/api/v1/payments/payme/{merchant.public_id}/",
            data=json.dumps({"id": 1, "method": method, "params": params}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Basic {token}",
        ).json()


class CheckoutTests(PaymentsTestBase):
    def test_rent_checkout_converts_usd_and_builds_click_url(self):
        res = self.rent_checkout()
        self.assertEqual(res.status_code, 201, res.data)
        tx = Transaction.objects.get(pk=res.data["transaction"]["id"])
        self.assertEqual(tx.amount, 1_250_000)
        self.assertEqual(tx.usd_amount, Decimal("100.00"))
        self.assertEqual(tx.merchant, self.click_rent)
        self.assertIn("service_id=222", res.data["checkout_url"])
        self.assertIn(f"transaction_param={tx.pk}", res.data["checkout_url"])

    def test_payme_url_encodes_tiyin(self):
        res = self.rent_checkout("payme")
        tx = Transaction.objects.get(pk=res.data["transaction"]["id"])
        encoded = res.data["checkout_url"].split("paycom.uz/", 1)[1]
        decoded = base64.b64decode(encoded).decode()
        self.assertIn(f"ac.order_id={tx.pk};a=125000000;", decoded)

    def test_cannot_pay_someone_elses_installment(self):
        other = User.objects.create_user(
            username="x",
            telegram_id=5009,
            role=User.RoleChoices.IJARACHI,
            is_onboarded=True,
            phone="+998901000009",
        )
        api = APIClient()
        api.force_authenticate(other)
        res = api.post(
            "/api/v1/payments/checkout/rent/",
            {"provider": "click", "installment_id": self.month1.pk},
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        self.assertFalse(Transaction.objects.exists())

    def test_cannot_skip_an_unpaid_month(self):
        res = self.renter_api.post(
            "/api/v1/payments/checkout/rent/",
            {"provider": "click", "installment_id": self.month2.pk},
            format="json",
        )
        self.assertEqual(res.status_code, 400)

    def test_amount_above_debt_is_refused(self):
        self.assertEqual(self.rent_checkout(amount_usd="500.00").status_code, 400)

    def test_no_merchant_means_no_checkout(self):
        self.click_rent.is_active = False
        self.click_rent.save()
        self.assertEqual(self.rent_checkout().status_code, 400)

    def test_arendator_cannot_pay_rent_and_renter_cannot_buy_subscription(self):
        res = self.aren_api.post(
            "/api/v1/payments/checkout/rent/",
            {"provider": "click", "installment_id": self.month1.pk},
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        res = self.renter_api.post(
            "/api/v1/payments/checkout/subscription/", {"provider": "click"}, format="json"
        )
        self.assertEqual(res.status_code, 403)

    def test_subscription_checkout_uses_platform_merchant(self):
        res = self.aren_api.post(
            "/api/v1/payments/checkout/subscription/", {"provider": "payme"}, format="json"
        )
        self.assertEqual(res.status_code, 201, res.data)
        tx = Transaction.objects.get(pk=res.data["transaction"]["id"])
        self.assertEqual(tx.merchant, self.payme_platform)
        self.assertEqual(tx.amount, 150000)

    def test_providers_endpoint(self):
        res = self.renter_api.get(
            f"/api/v1/payments/providers/?purpose=rent&installment_id={self.month1.pk}"
        )
        self.assertEqual(res.data["providers"], ["click", "payme"])

    def test_renter_sees_the_sum_in_uzs_before_paying(self):
        self.month1.paid_amount = Decimal("33.33")
        self.month1.save(update_fields=["paid_amount"])
        url = f"/api/v1/payments/providers/?purpose=rent&installment_id={self.month1.pk}"

        quote = self.renter_api.get(url).data["quote"]
        self.assertEqual(
            quote, {"usd_amount": "66.67", "exchange_rate": "12500.00", "amount": 833_375}
        )
        self.assertEqual(self.rent_checkout().data["transaction"]["amount"], quote["amount"])

        with mock.patch("apps.payments.services.get_usd_uzs_rate", side_effect=RateUnavailable):
            res = self.renter_api.get(url)
        self.assertEqual(res.data, {"providers": ["click", "payme"], "quote": None})

        MerchantAccount.objects.filter(owner=self.arendator).update(is_active=False)
        self.assertEqual(self.renter_api.get(url).data, {"providers": [], "quote": None})

    def test_another_renter_gets_no_quote(self):
        self.renter_api.force_authenticate(self.other_arendator)
        res = self.renter_api.get(
            f"/api/v1/payments/providers/?purpose=rent&installment_id={self.month1.pk}"
        )
        self.assertEqual(res.data, {"providers": [], "quote": None})

    def test_status_is_private(self):
        tx_id = self.rent_checkout().data["transaction"]["id"]
        self.assertEqual(
            self.renter_api.get(f"/api/v1/payments/transactions/{tx_id}/").status_code, 200
        )
        self.assertEqual(
            self.aren_api.get(f"/api/v1/payments/transactions/{tx_id}/").status_code, 404
        )


class MerchantSettingsTests(PaymentsTestBase):
    def test_secret_is_write_only_and_webhooks_are_returned(self):
        res = self.aren_api.post(
            "/api/v1/payments/merchant-accounts/",
            {"provider": "click", "merchant_id": "5", "service_id": "6", "secret_key": "new"},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertNotIn("secret_key", res.data)
        self.assertIn("prepare_url", res.data["webhook_urls"])
        self.click_rent.refresh_from_db()
        self.assertEqual(self.click_rent.secret_key, "new")

        res = self.aren_api.get("/api/v1/payments/merchant-accounts/")
        self.assertEqual(len(res.data), 2)
        self.assertNotIn("click-secret", json.dumps(res.data))

    def test_renter_cannot_touch_merchant_settings(self):
        self.assertEqual(
            self.renter_api.get("/api/v1/payments/merchant-accounts/").status_code, 403
        )


class PaymentsAdminTests(PaymentsTestBase):
    def setUp(self):
        super().setUp()
        boss = User.objects.create_superuser(username="boss", password="pass", telegram_id=5009)
        self.client.force_login(boss)

    def save_merchant(self, **changes):
        url = reverse("admin:payments_merchantaccount_change", args=[self.click_rent.pk])
        data = {
            "owner": self.arendator.pk,
            "provider": "click",
            "merchant_id": "111",
            "service_id": "222",
            "secret_key": "",
            "is_active": "on",
            **changes,
        }
        self.assertRedirects(
            self.client.post(url, data), reverse("admin:payments_merchantaccount_changelist")
        )
        self.click_rent.refresh_from_db()

    def test_secret_key_is_never_shown(self):
        page = self.client.get(
            reverse("admin:payments_merchantaccount_change", args=[self.click_rent.pk])
        )
        self.assertContains(page, "Maxfiy kalit")
        self.assertNotContains(page, "click-secret")

    def test_empty_key_keeps_the_stored_one(self):
        self.save_merchant(merchant_id="112")
        self.assertEqual(
            (self.click_rent.merchant_id, self.click_rent.secret_key), ("112", "click-secret")
        )
        self.save_merchant(secret_key="new-secret")
        self.assertEqual(self.click_rent.secret_key, "new-secret")

    def test_a_new_account_needs_a_key(self):
        page = self.client.post(
            reverse("admin:payments_merchantaccount_add"),
            {"owner": self.other_arendator.pk, "provider": "click", "merchant_id": "5"},
        )
        self.assertContains(page, "Maxfiy kalitni kiriting.")

    def test_online_payment_cannot_be_deleted(self):
        self.rent_checkout()
        tx = Transaction.objects.get()
        delete = reverse("admin:payments_transaction_delete", args=[tx.pk])
        self.assertEqual(self.client.post(delete, {"post": "yes"}).status_code, 403)
        self.client.post(
            reverse("admin:payments_transaction_changelist"),
            {"action": "delete_selected", "_selected_action": [tx.pk], "post": "yes"},
        )
        self.assertTrue(Transaction.objects.filter(pk=tx.pk).exists())


class ClickWebhookTests(PaymentsTestBase):
    def setUp(self):
        super().setUp()
        self.tx = Transaction.objects.get(pk=self.rent_checkout().data["transaction"]["id"])

    def test_full_flow_credits_installment_once(self):
        r = self.click_call(self.click_rent, self.tx, "0")
        self.assertEqual(r["error"], 0, r)
        self.assertEqual(r["merchant_prepare_id"], self.tx.pk)
        with self.captureOnCommitCallbacks(execute=False):
            r = self.click_call(self.click_rent, self.tx, "1")
        self.assertEqual(r["error"], 0, r)
        self.month1.refresh_from_db()
        self.assertEqual(self.month1.status, Payment.Status.PAID)
        self.assertEqual(self.month1.paid_amount, Decimal("100.00"))

        r = self.click_call(self.click_rent, self.tx, "1")
        self.assertEqual(r["error"], -4)
        self.month1.refresh_from_db()
        self.assertEqual(self.month1.paid_amount, Decimal("100.00"))

    def test_bad_signature(self):
        p = {"sign_string": "0" * 32}
        r = self.client.post(
            f"/api/v1/payments/click/{self.click_rent.public_id}/prepare/",
            {
                "click_trans_id": "1",
                "service_id": "222",
                "merchant_trans_id": str(self.tx.pk),
                "amount": str(self.tx.amount),
                "action": "0",
                "sign_time": "x",
                **p,
            },
        ).json()
        self.assertEqual(r["error"], -1)

    def test_wrong_amount(self):
        r = self.click_call(self.click_rent, self.tx, "0", amount=1000)
        self.assertEqual(r["error"], -2)

    def test_other_merchants_url_cannot_reach_order(self):
        r = self.click_call(self.click_platform, self.tx, "0")
        self.assertEqual(r["error"], -5)

    def test_click_side_error_cancels(self):
        self.click_call(self.click_rent, self.tx, "0")
        r = self.click_call(self.click_rent, self.tx, "1", error="-5017")
        self.assertEqual(r["error"], -9)
        self.tx.refresh_from_db()
        self.assertEqual(self.tx.state, Transaction.State.CANCELLED)
        self.month1.refresh_from_db()
        self.assertEqual(self.month1.paid_amount, Decimal(0))

    def test_installment_paid_in_cash_meanwhile_is_refused(self):
        self.click_call(self.click_rent, self.tx, "0")
        Payment.objects.filter(pk=self.month1.pk).update(
            paid_amount=Decimal("100.00"), status=Payment.Status.PAID
        )
        Payment.objects.filter(pk=self.month2.pk).update(
            paid_amount=Decimal("100.00"), status=Payment.Status.PAID
        )
        r = self.click_call(self.click_rent, self.tx, "1")
        self.assertEqual(r["error"], -9)
        self.tx.refresh_from_db()
        self.assertEqual(self.tx.state, Transaction.State.CANCELLED)

    def test_expired_order(self):
        Transaction.objects.filter(pk=self.tx.pk).update(
            created_at=timezone.now() - timedelta(hours=3)
        )
        r = self.click_call(self.click_rent, self.tx, "0")
        self.assertEqual(r["error"], -9)


class PaymeWebhookTests(PaymentsTestBase):
    def setUp(self):
        super().setUp()
        res = self.aren_api.post(
            "/api/v1/payments/checkout/subscription/", {"provider": "payme"}, format="json"
        )
        self.tx = Transaction.objects.get(pk=res.data["transaction"]["id"])
        self.account = {"order_id": str(self.tx.pk)}
        self.now = int(time.time() * 1000)

    def create(self, payme_id="pm-1"):
        return self.payme_call(
            self.payme_platform,
            "CreateTransaction",
            {"id": payme_id, "time": self.now, "amount": 15_000_000, "account": self.account},
        )

    def test_auth_required(self):
        r = self.payme_call(self.payme_platform, "CheckPerformTransaction", {}, key="wrong")
        self.assertEqual(r["error"]["code"], -32504)

    def test_check_perform(self):
        r = self.payme_call(
            self.payme_platform,
            "CheckPerformTransaction",
            {"amount": 15_000_000, "account": self.account},
        )
        self.assertEqual(r["result"], {"allow": True})
        r = self.payme_call(
            self.payme_platform, "CheckPerformTransaction", {"amount": 1, "account": self.account}
        )
        self.assertEqual(r["error"]["code"], -31001)
        r = self.payme_call(
            self.payme_platform,
            "CheckPerformTransaction",
            {"amount": 15_000_000, "account": {"order_id": "999999"}},
        )
        self.assertEqual(r["error"]["code"], -31050)

    def test_full_flow_grants_subscription(self):
        r = self.create()
        self.assertEqual(r["result"]["state"], 1, r)
        self.assertEqual(self.create()["result"]["transaction"], str(self.tx.pk))  # idempotent
        self.assertEqual(self.create("pm-2")["error"]["code"], -31051)  # order busy

        with self.captureOnCommitCallbacks(execute=False):
            r = self.payme_call(self.payme_platform, "PerformTransaction", {"id": "pm-1"})
        self.assertEqual(r["result"]["state"], 2, r)
        self.arendator.refresh_from_db()
        self.assertEqual(self.arendator.plan, User.Plan.STANDARD)
        self.assertTrue(
            SubscriptionRequest.objects.filter(
                user=self.arendator, status=SubscriptionRequest.Status.APPROVED
            ).exists()
        )
        expires = self.arendator.subscription_expires_at

        r = self.payme_call(self.payme_platform, "PerformTransaction", {"id": "pm-1"})
        self.assertEqual(r["result"]["state"], 2)
        self.arendator.refresh_from_db()
        self.assertEqual(self.arendator.subscription_expires_at, expires)  # not granted twice

        r = self.payme_call(self.payme_platform, "CancelTransaction", {"id": "pm-1", "reason": 5})
        self.assertEqual(r["error"]["code"], -31007)

        r = self.payme_call(self.payme_platform, "CheckTransaction", {"id": "pm-1"})
        self.assertEqual(r["result"]["state"], 2)
        r = self.payme_call(
            self.payme_platform, "GetStatement", {"from": self.now - 1000, "to": self.now + 1000}
        )
        self.assertEqual(len(r["result"]["transactions"]), 1)

    def test_cancel_before_perform(self):
        self.create()
        r = self.payme_call(self.payme_platform, "CancelTransaction", {"id": "pm-1", "reason": 3})
        self.assertEqual(r["result"]["state"], -1)
        r = self.payme_call(self.payme_platform, "PerformTransaction", {"id": "pm-1"})
        self.assertEqual(r["error"]["code"], -31008)
        self.arendator.refresh_from_db()
        self.assertNotEqual(self.arendator.plan, User.Plan.STANDARD)

    def test_timeout_cancels_and_is_saved(self):
        self.create()
        Transaction.objects.filter(pk=self.tx.pk).update(
            provider_create_time=self.now - payme.TIMEOUT_MS - 1
        )
        r = self.payme_call(self.payme_platform, "PerformTransaction", {"id": "pm-1"})
        self.assertEqual(r["error"]["code"], -31008)
        self.tx.refresh_from_db()
        self.assertEqual(self.tx.state, Transaction.State.CANCELLED)
        self.assertEqual(self.tx.cancel_reason, 4)

    def test_unknown_transaction(self):
        r = self.payme_call(self.payme_platform, "CheckTransaction", {"id": "nope"})
        self.assertEqual(r["error"]["code"], -31003)

    def test_rent_via_payme(self):
        tx = Transaction.objects.get(pk=self.rent_checkout("payme").data["transaction"]["id"])
        params = {
            "id": "pm-rent",
            "time": self.now,
            "amount": tx.amount_tiyin,
            "account": {"order_id": str(tx.pk)},
        }
        self.assertIn("result", self.payme_call(self.payme_rent, "CreateTransaction", params))
        with self.captureOnCommitCallbacks(execute=False):
            r = self.payme_call(self.payme_rent, "PerformTransaction", {"id": "pm-rent"})
        self.assertEqual(r["result"]["state"], 2, r)
        self.month1.refresh_from_db()
        self.assertEqual(self.month1.status, Payment.Status.PAID)


class RateTests(TestCase):
    @override_settings(PAYMENTS_USD_UZS_RATE=None)
    def test_cbu_rate_is_cached(self):
        from django.core.cache import cache

        from . import rates

        cache.delete(rates.CACHE_KEY)
        with mock.patch.object(rates, "_fetch_cbu_rate", return_value=Decimal("12600.5")) as f:
            self.assertEqual(rates.get_usd_uzs_rate(), Decimal("12600.5"))
            self.assertEqual(rates.get_usd_uzs_rate(), Decimal("12600.5"))
        self.assertEqual(f.call_count, 1)

    @override_settings(PAYMENTS_USD_UZS_RATE=None)
    def test_rate_failure(self):
        from django.core.cache import cache

        from . import rates

        cache.delete(rates.CACHE_KEY)
        with (
            mock.patch.object(rates, "_fetch_cbu_rate", side_effect=OSError),
            self.assertRaises(rates.RateUnavailable),
        ):
            rates.get_usd_uzs_rate()
