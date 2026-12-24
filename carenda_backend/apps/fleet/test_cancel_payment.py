"""Taking back the last payment, entered by mistake."""

import threading
from datetime import date
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connections
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.fleet.models import Contract, Payment, PaymentEntry
from apps.fleet.services import (
    cancel_payment_service,
    close_contract_service,
    postpone_contract_payments_service,
    record_payment_service,
    sync_payment_entries,
)
from apps.fleet.test_home import TODAY, FleetMixin, at
from apps.fleet.test_payment_history import HistoryTestCase
from apps.payments.services import fulfill
from apps.users.models import User

YESTERDAY = date(2026, 12, 23)


class CancelTestCase(HistoryTestCase):
    def url(self, contract=None):
        return reverse("fleet-contract-cancel-payment", args=[(contract or self.contract).pk])

    def history(self):
        response = self.api(self.owner).get(f"/api/v1/contracts/{self.contract.pk}/")
        return response.json()["payment_history"]

    def cancel(self, payment_id, user=None, contract=None):
        return self.api(user or self.owner).post(
            self.url(contract), {"payment_id": payment_id}, format="json"
        )

    def months(self):
        return list(
            self.contract.payments.order_by("month_number").values_list(
                "paid_amount", "status", "comment"
            )
        )

    def assert_refused(self, response, text):
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn(text, response.json()["detail"])
        self.assert_history_matches()


class CancelPaymentTests(CancelTestCase):
    def test_all_its_months_are_open_again(self):
        self.record("250.00", "Naqd")
        [row] = self.history()
        self.assertTrue(row["can_cancel"])

        response = self.cancel(row["id"])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.months(), [(Decimal("0.00"), "pending", "")] * 3)
        self.assertFalse(self.contract.payments.filter(paid_at__isnull=False).exists())
        self.assert_history_matches()

        # The row stays in the history, marked, and cannot be cancelled once more
        [cancelled] = response.json()["payment_history"]
        self.assertEqual(
            {k: cancelled[k] for k in ("id", "amount", "cancel_note", "can_cancel")},
            {
                "id": row["id"],
                "amount": "250.00",
                "cancel_note": "Bekor qilindi: 24.12.2026 10:00",
                "can_cancel": False,
            },
        )
        self.assertEqual(cancelled["months"], row["months"])

    def test_the_payment_before_it_is_kept(self):
        with at(YESTERDAY):
            self.record("30.00", "Birinchi qism")
            earlier = timezone.now()
        self.record("120.00", "Xato")
        newest, older = self.history()
        self.assertEqual([newest["can_cancel"], older["can_cancel"]], [True, False])

        self.assertEqual(self.cancel(newest["id"]).status_code, 200)
        self.first.refresh_from_db()
        self.assertEqual(
            (self.first.paid_amount, self.first.status, self.first.comment, self.first.paid_at),
            (Decimal("30.00"), "partial", "Birinchi qism", earlier),
        )
        self.second.refresh_from_db()
        self.assertEqual(
            (self.second.paid_amount, self.second.status), (Decimal("0.00"), "pending")
        )

        # Now the older one is the last
        self.assertEqual([row["can_cancel"] for row in self.history()], [False, True])
        self.assertEqual(self.cancel(older["id"]).status_code, 200)
        self.assertEqual(self.months()[0], (Decimal("0.00"), "pending", ""))
        self.assert_history_matches()

    def test_only_the_last_payment(self):
        with at(YESTERDAY):
            self.record("100.00")
        self.record("100.00", payment=self.second)
        _, older = self.history()
        self.assert_refused(self.cancel(older["id"]), "Faqat eng oxirgi")
        self.assertEqual([paid for paid, _, _ in self.months()], [100, 100, 0])

    def test_second_tap_changes_nothing(self):
        self.record("100.00")
        [row] = self.history()
        self.assertEqual(self.cancel(row["id"]).status_code, 200)
        self.assert_refused(self.cancel(row["id"]), "allaqachon bekor qilingan")
        self.assertEqual(PaymentEntry.objects.count(), 2)

    def test_the_right_sum_can_be_entered_after_it(self):
        self.record("300.00")
        [row] = self.history()
        self.cancel(row["id"])
        with at(TODAY, 11):
            self.record("100.00", "To'g'risi")
        self.assertEqual([paid for paid, _, _ in self.months()], [100, 0, 0])
        rows = self.history()
        self.assertEqual(
            [(r["amount"], bool(r["cancel_note"]), r["can_cancel"]) for r in rows],
            [("100.00", False, True), ("300.00", True, False)],
        )
        self.assert_history_matches()

    def test_two_payments_at_the_same_moment_with_different_notes(self):
        self.record("10.00", "Birinchi")
        self.record("20.00", "Ikkinchi")
        rows = {row["comment"]: row for row in self.history()}
        self.assertTrue(rows["Ikkinchi"]["can_cancel"])
        self.assertFalse(rows["Birinchi"]["can_cancel"])

    def test_note_of_a_postponement_stays(self):
        self.record("40.00", "Naqd")
        self.first.refresh_from_db()
        postpone_contract_payments_service(owner=self.owner, payment=self.first, comment="kasal")
        [row] = self.history()
        self.assertEqual(self.cancel(row["id"]).status_code, 200)
        self.first.refresh_from_db()
        self.assertEqual(self.first.comment, "[1 oyga surildi] kasal")
        self.assertTrue(self.first.is_postponed)

    def test_promised_date_stays_with_the_debt(self):
        self.promise(self.first, date(2026, 12, 30))
        self.record("100.00")
        [row] = self.history()
        self.cancel(row["id"])
        self.assertEqual(self.promises()[0], date(2026, 12, 30))


class WhoAndWhatTests(CancelTestCase):
    def test_another_arendator_and_the_renter(self):
        self.record("100.00")
        [row] = self.history()
        stranger = self.make_owner("stranger", 700199)
        self.assertEqual(self.cancel(row["id"], user=stranger).status_code, 404)
        self.assertEqual(self.cancel(row["id"], user=self.contract.driver.user).status_code, 403)

        # A row of one contract cannot be cancelled through another one
        other = self.make_contract(self.owner, "Gentra", [(date(2026, 12, 5), "100.00")])
        self.assert_refused(self.cancel(row["id"], contract=other), "topilmadi")
        own = self.make_contract(stranger, "Nexia", [(date(2026, 12, 5), "100.00")])
        response = self.cancel(row["id"], user=stranger, contract=own)
        self.assert_refused(response, "topilmadi")
        self.assertEqual(self.months()[0][0], Decimal("100.00"))

    def test_account_without_subscription(self):
        self.record("100.00")
        [row] = self.history()
        User.objects.filter(pk=self.owner.pk).update(is_frozen=True)
        self.owner.refresh_from_db()
        self.assertEqual(self.cancel(row["id"]).status_code, 403)

    def test_bad_request(self):
        for value in (None, "", "abc", 0, -5, {"a": 1}):
            with self.subTest(value):
                self.assertEqual(self.cancel(value).status_code, 400)
            cache.clear()  # the limit of requests per minute
        self.assert_refused(self.cancel(999_999), "topilmadi")

    def test_online_payment_and_what_came_before_it(self):
        self.record("30.00")
        with at(TODAY, 12):
            fulfill(self.online_order("40.00"))
        online, manual = self.history()
        self.assertIn("onlayn", online["comment"])
        for row in (online, manual):
            self.assertFalse(row["can_cancel"])
            self.assert_refused(self.cancel(row["id"]), "Faqat eng oxirgi")
        self.assertEqual(self.months()[0][0], Decimal("70.00"))

    def test_correction_made_in_the_admin_panel(self):
        self.record("80.00", "Naqd")
        self.first.refresh_from_db()
        self.first.paid_amount = Decimal("50.00")
        self.first.save()
        sync_payment_entries(self.first)
        for row in self.history():
            self.assertEqual((row["can_cancel"], row["cancel_note"]), (False, ""))
            self.assert_refused(self.cancel(row["id"]), "Faqat eng oxirgi")

    def test_closed_contract(self):
        self.record("100.00")
        [row] = self.history()
        close_contract_service(owner=self.owner, contract=self.contract)
        [closed] = self.history()
        self.assertFalse(closed["can_cancel"])
        self.assert_refused(self.cancel(row["id"]), "Yopilgan shartnoma")


class CancelledMoneyInReportsTests(CancelTestCase):
    def test_it_leaves_the_month_in_which_it_was_booked(self):
        with at(date(2026, 11, 20)):
            self.record("100.00")
        self.record("60.00", payment=self.second)
        self.assertEqual(self.dashboard()["this_month_received_usd"], "60.00")
        self.assertEqual(self.dashboard(date(2026, 11, 25))["this_month_received_usd"], "100.00")

        self.cancel(self.history()[0]["id"])
        self.assertEqual(self.dashboard()["this_month_received_usd"], "0.00")
        self.cancel(self.history()[1]["id"])
        self.assertEqual(self.dashboard()["this_month_received_usd"], "0.00")
        self.assertEqual(self.dashboard(date(2026, 11, 25))["this_month_received_usd"], "0.00")

    def test_debt_is_back_on_the_home_page_at_once(self):
        api = self.api(self.owner)
        self.record("200.00")
        self.assertEqual(api.get("/api/v1/dashboard/").json()["overdue_payments"], [])  # cached
        self.cancel(self.history()[0]["id"])
        data = api.get("/api/v1/dashboard/").json()
        self.assertEqual(data["total_overdue_usd"], "200.00")
        self.assertEqual(data["overdue_payments"][0]["overdue_months"], 2)
        self.assertEqual(data["total_collected_usd"], "0.00")


@override_settings(TELEGRAM_BOT_TOKEN="123456:TEST")
class CancelMessageTests(CancelTestCase):
    def cancel_last(self):
        with (
            mock.patch("aiogram.Bot.send_message", new_callable=mock.AsyncMock) as send,
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.assertEqual(self.cancel(self.history()[0]["id"]).status_code, 200)
        return send

    def test_renter_is_told(self):
        with at(YESTERDAY):
            self.record("150.00")
        send = self.cancel_last()
        self.assertEqual(send.await_args.kwargs["chat_id"], self.contract.driver.user.telegram_id)
        text = send.await_args.kwargs["text"]
        self.assertIn("bekor qilindi", text)
        self.assertIn("<b>$150.00</b> (23.12.2026 dagi to'lov)", text)
        self.assertIn("qolgan qarz: <b>$300.00</b>", text)
        self.assertIn("Cobalt", text)

    def test_unlinked_renter_gets_nothing(self):
        self.record("150.00")
        driver = self.contract.driver
        driver.user = None
        driver.save()
        self.cancel_last().assert_not_awaited()

    def test_message_that_cannot_be_queued_does_not_undo_the_change(self):
        self.record("150.00")
        [row] = self.history()
        with (
            mock.patch(
                "apps.bot.tasks.send_payment_cancelled_notification_task.apply_async",
                side_effect=ConnectionError,
            ),
            self.assertLogs("apps.fleet.services", "WARNING"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.assertEqual(self.cancel(row["id"]).status_code, 200)
        self.assertEqual(self.months()[0][0], Decimal("0.00"))


class CancelRaceTests(FleetMixin, TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.owner = self.make_owner()
        self.contract = self.make_contract(
            self.owner,
            "Cobalt",
            [(date(2026, 11, 5), "100.00"), (date(2026, 12, 5), "100.00")],
        )
        self.first, self.second = self.contract.payments.order_by("month_number")
        record_payment_service(owner=self.owner, payment=self.first, amount=Decimal("100.00"))
        self.payment_id = PaymentEntry.objects.get().pk

    def together(self, *actions):
        """Runs the actions in threads that start at the same moment; returns what they raised."""
        barrier = threading.Barrier(len(actions), timeout=10)
        errors = []

        def run(action):
            try:
                barrier.wait()
                action()
            except ValidationError as e:
                errors.append(e)
            finally:
                connections.close_all()

        threads = [threading.Thread(target=run, args=(action,)) for action in actions]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        return errors

    def cancel(self):
        cancel_payment_service(
            owner=self.owner,
            contract=Contract.objects.get(pk=self.contract.pk),
            payment_id=self.payment_id,
        )

    def assert_consistent(self):
        paid = []
        for payment in self.contract.payments.order_by("month_number"):
            entries = sum((e.amount for e in payment.entries.all()), Decimal(0))
            self.assertEqual(payment.paid_amount, entries)
            self.assertGreaterEqual(payment.paid_amount, 0)
            paid.append(payment.paid_amount)
        # A later month is never paid before an earlier one
        self.assertFalse(paid[1] and paid[0] < 100, paid)
        return paid

    def test_two_cancellations_take_the_money_back_once(self):
        errors = self.together(self.cancel, self.cancel)
        self.assertEqual(len(errors), 1)
        self.assertIn("allaqachon bekor qilingan", str(errors[0]))
        self.assertEqual(self.assert_consistent(), [0, 0])

    def test_cancelling_while_the_next_payment_comes(self):
        def pay_next():
            record_payment_service(
                owner=self.owner,
                payment=Payment.objects.get(pk=self.second.pk),
                amount=Decimal("50.00"),
            )

        # Whoever is first wins; the other one is refused
        self.assertEqual(len(self.together(self.cancel, pay_next)), 1)
        self.assertIn(self.assert_consistent(), ([0, 0], [100, 50]))

    def test_cancelling_while_the_contract_is_closed(self):
        def close():
            close_contract_service(
                owner=self.owner, contract=Contract.objects.get(pk=self.contract.pk)
            )

        errors = self.together(self.cancel, close)
        self.contract.refresh_from_db()
        self.assertFalse(self.contract.is_active)
        self.assertFalse(self.contract.payments.filter(status__in=Payment.OPEN_STATUSES).exists())
        self.assertIn(len(errors), (0, 1))
        self.assert_consistent()
