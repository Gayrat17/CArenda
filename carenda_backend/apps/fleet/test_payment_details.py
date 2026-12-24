"""A payment entered later than it came, and one that came in so'm."""

from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone

from apps.fleet.models import Contract, PaymentEntry
from apps.fleet.test_home import TODAY
from apps.fleet.test_payment_history import HistoryTestCase
from apps.payments.rates import RateUnavailable

YESTERDAY = TODAY - timedelta(days=1)
NBSP = "\u00a0"


class PayTestCase(HistoryTestCase):
    def pay(self, amount="100.00", **data):
        cache.clear()  # the limit of requests per minute
        with (
            mock.patch("aiogram.Bot.send_message", new_callable=mock.AsyncMock) as self.send,
            self.captureOnCommitCallbacks(execute=True),
        ):
            return self.api(self.owner).post(
                f"/api/v1/payments/{self.first.pk}/pay/", {"amount": amount, **data}, format="json"
            )

    def assert_refused(self, response, text):
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn(text, str(response.json()))
        self.assertFalse(PaymentEntry.objects.exists())


@override_settings(TELEGRAM_BOT_TOKEN="123456:TEST")
class ReceivedOnTests(PayTestCase):
    def test_money_counts_on_the_day_it_came(self):
        response = self.pay("150.00", received_on="2026-11-28")
        self.assertEqual(response.status_code, 200, response.content)
        days = {timezone.localdate(e.received_at) for e in PaymentEntry.objects.all()}
        self.assertEqual(days, {date(2026, 11, 28)})
        self.first.refresh_from_db()
        self.assertEqual(timezone.localdate(self.first.paid_at), date(2026, 11, 28))
        self.assertEqual(self.dashboard()["this_month_received_usd"], "0.00")
        self.assertEqual(self.dashboard(date(2026, 11, 30))["this_month_received_usd"], "150.00")

    def test_today_is_the_same_as_no_date(self):
        for data in ({"received_on": str(TODAY)}, {"received_on": None}, {}):
            self.assertEqual(self.pay("10.00", **data).status_code, 200)
        self.assertEqual({e.received_at for e in PaymentEntry.objects.all()}, {timezone.now()})

    def test_impossible_days(self):
        tomorrow = str(TODAY + timedelta(days=1))
        self.assert_refused(self.pay(received_on=tomorrow), "bugundan keyin")
        self.assert_refused(self.pay(received_on="2026-08-31"), "(01.09.2026) oldin")
        self.assert_refused(self.pay(received_on="abc"), "received_on")

    def test_paid_ahead_of_a_contract_that_has_not_started(self):
        Contract.objects.update(start_date=TODAY + timedelta(days=3))
        self.assert_refused(self.pay(received_on=str(YESTERDAY)), "oldin bo'lmaydi")
        self.assertEqual(self.pay(received_on=str(TODAY)).status_code, 200)

    def test_the_payment_entered_last_is_the_one_to_cancel(self):
        self.pay("50.00")
        self.pay("50.00", received_on=str(YESTERDAY))
        history = self.api(self.owner).get(f"/api/v1/contracts/{self.contract.pk}/").json()
        self.assertEqual(
            [(row["received_at"][:10], row["can_cancel"]) for row in history["payment_history"]],
            [(str(TODAY), False), (str(YESTERDAY), True)],
        )

    def test_receipt_names_the_day(self):
        self.pay("10.00", received_on=str(YESTERDAY))
        self.assertIn("Pul olingan kun: <b>23.12.2026</b>", self.send.await_args.kwargs["text"])
        self.pay("10.00", received_on=str(TODAY))
        self.assertNotIn("Pul olingan kun", self.send.await_args.kwargs["text"])


@override_settings(TELEGRAM_BOT_TOKEN="123456:TEST")
class SoumTests(PayTestCase):
    def test_sum_and_rate_are_kept_in_the_comment(self):
        response = self.pay("79.05", amount_uzs=1_000_000, exchange_rate="12650", comment="Naqd")
        self.assertEqual(response.status_code, 200, response.content)
        [entry] = PaymentEntry.objects.all()
        paid_in = f"1{NBSP}000{NBSP}000 so'm, kurs 12{NBSP}650"
        self.assertEqual((entry.amount, entry.comment), (Decimal("79.05"), f"{paid_in} · Naqd"))
        text = self.send.await_args.kwargs["text"]
        self.assertIn(f"<b>$79.05</b> (1{NBSP}000{NBSP}000 so&#x27;m, kurs 12{NBSP}650)", text)

    def test_rate_with_a_fraction_and_no_comment(self):
        self.assertEqual(
            self.pay("79.04", amount_uzs="1000000", exchange_rate="12651.45").status_code, 200
        )
        self.assertEqual(
            PaymentEntry.objects.get().comment,
            f"1{NBSP}000{NBSP}000 so'm, kurs 12{NBSP}651.45",
        )

    def test_dollars_must_be_what_the_arendator_saw(self):
        for amount in ("79.07", "790.50", "79.03"):
            with self.subTest(amount):
                response = self.pay(amount, amount_uzs=1_000_000, exchange_rate="12650")
                self.assert_refused(response, "mos kelmadi")
        self.assert_refused(self.pay(amount_uzs=1_000_000), "birga yuborilishi")
        self.assert_refused(self.pay(exchange_rate="12650"), "birga yuborilishi")
        self.assert_refused(self.pay(amount_uzs=0, exchange_rate="12650"), "amount_uzs")
        self.assert_refused(self.pay(amount_uzs=1, exchange_rate="0"), "exchange_rate")

    def test_long_comment_still_fits(self):
        response = self.pay(
            "79.05", amount_uzs=1_000_000, exchange_rate="12650", comment="a" * 255
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(PaymentEntry.objects.get().comment), 255)

    def test_such_a_payment_can_be_cancelled(self):
        self.pay("79.05", amount_uzs=1_000_000, exchange_rate="12650")
        response = self.api(self.owner).post(
            f"/api/v1/contracts/{self.contract.pk}/cancel-payment/",
            {"payment_id": PaymentEntry.objects.get().pk},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.first.refresh_from_db()
        self.assertEqual((self.first.paid_amount, self.first.comment), (Decimal("0.00"), ""))


class RateTests(HistoryTestCase):
    def rate(self, user=None):
        return self.api(user or self.owner).get("/api/v1/payments/rate/")

    def test_rate_for_the_arendator_only(self):
        with mock.patch("apps.payments.views.get_usd_uzs_rate", return_value=Decimal("12650.5")):
            self.assertEqual(self.rate().json(), {"usd_uzs": "12650.50"})
            self.assertEqual(self.rate(self.contract.driver.user).status_code, 403)

    def test_rate_that_cannot_be_had(self):
        with mock.patch(
            "apps.payments.views.get_usd_uzs_rate", side_effect=RateUnavailable("Kurs yo'q.")
        ):
            response = self.rate()
        self.assertEqual((response.status_code, response.json()), (503, {"detail": "Kurs yo'q."}))
