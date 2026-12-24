"""Sums and dates in the bot's messages about payments."""

from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.test import override_settings

from apps.bot.services import build_overdue_summary_text, format_ijarachi_payment_notification
from apps.bot.tasks import send_payment_receipt_notification_task
from apps.fleet.models import Payment
from apps.fleet.services import close_contract_service, record_payment_service
from apps.fleet.test_home import TODAY, HomeTestCase, at


@override_settings(TELEGRAM_BOT_TOKEN="123456:TEST")
class ReceiptTests(HomeTestCase):
    def setUp(self):
        super().setUp()
        clock = at(TODAY)
        clock.start()
        self.addCleanup(clock.stop)
        self.contract = self.make_contract(
            self.owner,
            "Cobalt",
            [(date(2026, 12, 24), "1500.00"), (date(2027, 1, 24), "1500.00")],
        )
        renter = self.contract.driver.user
        renter.is_onboarded = True
        renter.save(update_fields=["is_onboarded"])
        self.payment = self.contract.payments.first()

    def receipt(self, amount):
        with mock.patch("aiogram.Bot.send_message", new_callable=mock.AsyncMock) as send_message:
            self.assertTrue(send_payment_receipt_notification_task(self.payment.pk, amount))
        return send_message.await_args.kwargs["text"]

    def pay(self, amount):
        record_payment_service(owner=self.owner, payment=self.payment, amount=Decimal(amount))
        self.payment.refresh_from_db()

    def test_debt_is_that_of_the_whole_contract(self):
        self.pay("1500.00")
        text = self.receipt("1500.00")
        self.assertIn("<b>$1,500.00</b>", text)
        self.assertIn("1-oy to'lovi (24.12.2026)", text)
        self.assertIn("Shartnoma bo'yicha qolgan qarz: <b>$1,500.00</b>", text)

    def test_payment_over_several_months_leaves_only_what_is_left(self):
        self.pay("2000.00")
        self.assertIn("qolgan qarz: <b>$1,000.00</b>", self.receipt("2000.00"))

    def test_fully_paid_and_closed_contracts_owe_nothing(self):
        self.pay("1000.00")
        close_contract_service(owner=self.owner, contract=self.contract)
        self.assertIn("qolgan qarz: <b>$0.00</b>", self.receipt("1000.00"))


class ReminderTextTests(HomeTestCase):
    def setUp(self):
        super().setUp()
        clock = at(TODAY)
        clock.start()
        self.addCleanup(clock.stop)

    def test_renter_reads_the_date_the_usual_way(self):
        for days, shown in ((7, "31.12.2026"), (-10, "14.12.2026")):
            with self.subTest(days):
                contract = self.make_contract(
                    self.owner, "Gentra", [(TODAY + timedelta(days=days), "1250.50")]
                )
                payment = Payment.objects.select_related(
                    "contract__car", "contract__driver__user", "contract__owner"
                ).get(contract=contract)
                _, text = format_ijarachi_payment_notification(payment, TODAY)
                self.assertIn(shown, text)
                self.assertIn("$1,250.50", text)
                self.assertNotIn("2026-12", text)

    def test_arendator_summary_too(self):
        self.make_contract(self.owner, "Nexia", [(date(2026, 12, 5), "1250.50")])
        text = build_overdue_summary_text(self.owner)
        self.assertIn("05.12.2026 (⚠️ 19 kun kechikkan)", text)
        self.assertIn("Jami undirilishi kerak: $1,250.50", text)
        self.assertNotIn("2026-12", text)
