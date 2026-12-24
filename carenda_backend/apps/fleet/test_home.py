"""Home page numbers, the plan limit race and the manual reminder to a renter."""

import threading
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest import mock

from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramServerError,
)
from asgiref.sync import async_to_sync
from django.core.cache import cache
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bot.services import send_ijarachi_payment_notifications, send_manual_reminder
from apps.fleet.models import Car, Contract, Driver, Payment, PaymentEntry
from apps.fleet.services import record_payment_service
from apps.fleet.views import ContractListCreateAPIView, get_dashboard_data_for_owner
from apps.users.models import SubscriptionSettings, User
from apps.users.test_helpers import approve_driver

TODAY = date(2026, 12, 24)
FAR = datetime(2027, 12, 31, tzinfo=UTC)


def at(day: date, hour: int = 10):
    """Freezes the clock at this local time."""
    moment = timezone.make_aware(datetime(day.year, day.month, day.day, hour))
    return mock.patch("django.utils.timezone.now", return_value=moment)


class FleetMixin:
    def make_owner(self, name="home", telegram_id=700100, **extra):
        fields = {
            "username": name,
            "password": "pass",
            "role": User.RoleChoices.ARENDATOR,
            "full_name": "Anvar Aliyev",
            "phone": "+998901112233",
            "telegram_id": telegram_id,
            "cars_limit": 20,
            "expires_at": FAR,
            "trial_ends_at": FAR,
            "is_registered": True,
            "is_onboarded": True,
        }
        fields.update(extra)
        return User.objects.create_user(**fields)

    def make_contract(
        self, owner, car_name, installments=(), start=date(2026, 9, 1), initial="0.00", **extra
    ):
        """installments: (due_date, expected) or (due_date, expected, field overrides)."""
        number = Car.objects.count() + 1
        car = Car.objects.create(
            owner=owner,
            name=car_name,
            plate_number=f"01A{number:03d}AA",
            status=Car.Status.RENTED,
        )
        driver = Driver.objects.create(
            owner=owner, full_name=f"Ijarachi {number}", phone=f"+99890000{number:04d}"
        )
        approve_driver(driver)
        contract = Contract.objects.create(
            owner=owner,
            car=car,
            driver=driver,
            car_price=Decimal("10000.00"),
            initial_payment=Decimal(initial),
            annual_percent=Decimal("0.00"),
            months_count=12,
            payment_day=5,
            start_date=start,
            **extra,
        )
        for month, item in enumerate(installments, start=1):
            due, expected, *rest = item
            payment = Payment.objects.create(
                contract=contract,
                month_number=month,
                due_date=due,
                expected_amount=Decimal(expected),
                **(rest[0] if rest else {}),
            )
            self.add_history(payment)
        return contract

    def add_history(self, payment):
        """Money set directly on an installment needs its entry: paid_amount == sum(entries)."""
        if not payment.paid_amount:
            return
        noon = datetime(payment.due_date.year, payment.due_date.month, payment.due_date.day, 12)
        PaymentEntry.objects.create(
            payment=payment,
            amount=payment.paid_amount,
            received_at=payment.paid_at or timezone.make_aware(noon),
            comment="",
        )

    def api(self, user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client


class HomeTestCase(FleetMixin, TestCase):
    def setUp(self):
        cache.clear()
        SubscriptionSettings.get_settings()
        self.owner = self.make_owner()

    def dashboard(self, today=TODAY):
        cache.clear()
        with at(today):
            return get_dashboard_data_for_owner(self.owner)


class DashboardNumbersTests(HomeTestCase):
    def test_owner_case_overdue_is_not_pending(self):
        cobalt = self.make_contract(
            self.owner,
            "Cobalt",
            [
                (
                    date(2026, 11, 5),
                    "900.00",
                    {
                        "paid_amount": Decimal("300.00"),
                        "status": Payment.Status.PARTIAL,
                        "paid_at": timezone.make_aware(datetime(2026, 12, 9, 15)),
                        "comment": "Qolganini keyingi haftada to'lashini aytdi",
                    },
                ),
                (date(2026, 12, 5), "900.00"),
                (date(2027, 1, 5), "900.00"),
            ],
        )
        gentra = self.make_contract(
            self.owner,
            "Gentra",
            [(date(2026, 12, 12), "776.11"), (date(2027, 1, 12), "776.11")],
        )
        third = self.make_contract(
            self.owner,
            "Nexia",
            [(date(2026, 12, 20), "479.17"), (date(2027, 1, 20), "479.17")],
        )

        data = self.dashboard()

        self.assertEqual(data["this_month_pending_usd"], "0.00")
        self.assertEqual(data["this_month_pending_count"], 0)
        self.assertEqual(data["total_overdue_usd"], "2755.28")
        self.assertEqual(data["upcoming_payments"], [])
        rows = data["overdue_payments"]
        self.assertEqual([r["contract_id"] for r in rows], [cobalt.id, gentra.id, third.id])
        first = rows[0]
        self.assertEqual(
            [(i["remaining_amount"], i["days_overdue"]) for i in first["installments"]],
            [("600.00", 49), ("900.00", 19)],
        )
        self.assertEqual(
            set(first["installments"][0]),
            {"id", "month_number", "due_date", "remaining_amount", "days_overdue"},
        )
        self.assertEqual(first["installments"][0]["due_date"], "2026-11-05")
        self.assertEqual(first["comment_date"], "2026-12-09")
        self.assertFalse(first["reminded_today"])
        self.assertIsNone(rows[1]["comment_date"])
        for key in (
            "this_month_expected_usd",
            "this_month_collected_usd",
            "this_month_remaining_usd",
            "this_month_collection_rate",
        ):
            self.assertNotIn(key, data)

    def test_reminded_today_needs_every_overdue_installment(self):
        contract = self.make_contract(
            self.owner,
            "Cobalt",
            [
                (date(2026, 11, 5), "100.00", {"last_notified_date": TODAY}),
                (date(2026, 12, 5), "100.00"),
            ],
        )
        self.assertFalse(self.dashboard()["overdue_payments"][0]["reminded_today"])
        contract.payments.update(last_notified_date=TODAY)
        self.assertTrue(self.dashboard()["overdue_payments"][0]["reminded_today"])

    def test_pending_borders(self):
        contract = self.make_contract(
            self.owner,
            "Cobalt",
            [
                (date(2026, 12, 23), "1.00"),
                (date(2026, 12, 24), "20.00"),
                (date(2026, 12, 31), "300.00", {"paid_amount": Decimal("100.00")}),
                (date(2027, 1, 1), "4000.00"),
            ],
        )
        self.make_contract(
            self.owner, "Closed", [(date(2026, 12, 25), "50000.00")], is_active=False
        )
        other = self.make_owner("other", 700200)
        self.make_contract(other, "Other", [(date(2026, 12, 25), "60000.00")])

        data = self.dashboard()

        self.assertEqual(data["this_month_pending_usd"], "220.00")
        self.assertEqual(data["this_month_pending_count"], 2)
        yesterday, today, month_end, _ = contract.payments.order_by("month_number")
        self.assertEqual([r["id"] for r in data["overdue_payments"]], [yesterday.id])
        self.assertEqual(data["total_overdue_usd"], "1.00")
        # The last day of the month is exactly 7 days ahead, so it is upcoming too
        self.assertEqual([r["id"] for r in data["upcoming_payments"]], [today.id, month_end.id])
        self.assertIsNone(data["upcoming_payments"][0]["comment_date"])

    def test_received_this_month(self):
        def paid(amount, moment):
            return (
                date(2026, 12, 5),
                "1000.00",
                {
                    "paid_amount": Decimal(amount),
                    "paid_at": moment.replace(tzinfo=UTC),
                    "status": Payment.Status.PARTIAL,
                },
            )

        self.make_contract(
            self.owner,
            "Borders",
            [
                paid("1.00", datetime(2026, 11, 30, 20, 0)),  # 1 December 01:00 local
                paid("20.00", datetime(2026, 11, 30, 18, 0)),  # still November
                paid("300.00", datetime(2026, 12, 31, 19, 30)),  # 1 January local
            ],
        )
        self.make_contract(
            self.owner,
            "Closed",
            [paid("4000.00", datetime(2026, 12, 10, 8))],
            is_active=False,
        )
        self.make_contract(self.owner, "New", start=date(2026, 12, 1), initial="50000.00")
        self.make_contract(self.owner, "Today", start=TODAY, initial="7.00")
        self.make_contract(self.owner, "Later", start=date(2026, 12, 25), initial="800000.00")
        self.make_contract(self.owner, "Old", start=date(2026, 11, 30), initial="900000.00")
        other = self.make_owner("other", 700200)
        self.make_contract(
            other,
            "Other",
            [paid("999.00", datetime(2026, 12, 10, 8))],
            start=date(2026, 12, 2),
            initial="999.00",
        )

        data = self.dashboard()

        self.assertEqual(data["this_month_received_installments_usd"], "4001.00")
        self.assertEqual(data["this_month_received_initial_usd"], "50007.00")
        self.assertEqual(data["this_month_received_usd"], "54008.00")

    def pay(self, payment, amount, day):
        with at(day):
            record_payment_service(owner=self.owner, payment=payment, amount=Decimal(amount))

    def received(self, today):
        return self.dashboard(today)["this_month_received_installments_usd"]

    def test_each_part_counts_in_the_month_it_was_received(self):
        contract = self.make_contract(self.owner, "Cobalt", [(date(2026, 11, 5), "900.00")])
        installment = contract.payments.get()
        self.pay(installment, "300.00", date(2026, 11, 10))
        self.pay(installment, "600.00", date(2026, 12, 9))

        self.assertEqual(self.received(date(2026, 11, 30)), "300.00")
        self.assertEqual(self.received(TODAY), "600.00")

    def test_payment_spread_over_months_counts_once(self):
        contract = self.make_contract(
            self.owner,
            "Cobalt",
            [
                (date(2026, 11, 5), "100.00"),
                (date(2026, 12, 5), "100.00"),
                (date(2027, 1, 5), "100.00"),
            ],
        )
        self.pay(contract.payments.get(month_number=1), "250.00", date(2026, 12, 9))

        self.assertEqual(self.received(TODAY), "250.00")
        self.assertEqual(self.received(date(2027, 1, 15)), "0.00")

    def test_promised_date_of_the_oldest_overdue_installment(self):
        contract = self.make_contract(
            self.owner,
            "Cobalt",
            [(date(2026, 11, 5), "100.00"), (date(2026, 12, 5), "100.00")],
        )
        oldest, newer = contract.payments.order_by("month_number")
        # A promise on a newer installment is not the row's
        Payment.objects.filter(pk=newer.pk).update(promised_date=TODAY + timedelta(days=9))
        for promised, shown, days in (
            (None, None, None),
            (TODAY + timedelta(days=3), "2026-12-27", 3),
            (TODAY, "2026-12-24", 0),
            (TODAY - timedelta(days=2), "2026-12-22", -2),
        ):
            with self.subTest(promised=promised):
                Payment.objects.filter(pk=oldest.pk).update(promised_date=promised)
                row = self.dashboard()["overdue_payments"][0]
                self.assertEqual(row["promised_date"], shown)
                self.assertEqual(row["promised_in_days"], days)

    def test_query_count_does_not_grow_with_contracts(self):
        def add():
            self.make_contract(
                self.owner,
                "Car",
                [(date(2026, 11, 5), "10.00"), (date(2026, 12, 5), "10.00")],
            )

        def count():
            self.owner = User.objects.get(pk=self.owner.pk)
            with CaptureQueriesContext(connection) as queries:
                data = self.dashboard()
            return len(queries), data["overdue_count"]

        add()
        one, rows = count()
        self.assertEqual(rows, 1)
        for _ in range(3):
            add()
        four, rows = count()
        self.assertEqual(rows, 4)
        self.assertEqual(one, four)

    def assert_limit(self, allowed):
        data = self.dashboard()
        self.assertIs(data["can_create_contract"], allowed)
        self.assertEqual(data["create_contract_error"] == "", allowed)
        with at(TODAY):
            self.assertEqual(
                data["create_contract_error"], self.owner.check_can_create_contract()[1]
            )

    def test_can_create_contract(self):
        SubscriptionSettings.objects.update(free_max_contracts=2)
        self.make_contract(self.owner, "One")
        self.assert_limit(True)
        self.make_contract(self.owner, "Two")
        self.assert_limit(False)

        self.owner.plan = User.Plan.STANDARD
        self.owner.subscription_expires_at = FAR
        self.owner.save()
        self.assert_limit(True)

        self.owner.is_frozen = True
        self.owner.save()
        self.assert_limit(False)

        expired = timezone.make_aware(datetime(2026, 12, 1))
        self.owner = self.make_owner("expired", 700300, expires_at=expired, trial_ends_at=expired)
        self.assert_limit(False)


class ContractLimitRaceTests(FleetMixin, TransactionTestCase):
    def test_two_parallel_requests_create_one_contract(self):
        cache.clear()
        sub_settings = SubscriptionSettings.get_settings()
        sub_settings.free_max_contracts = 1
        sub_settings.save()
        owner = self.make_owner(cars_limit=5)
        driver = Driver.objects.create(owner=owner, full_name="Renter", phone="+998901234567")
        approve_driver(driver)

        # Both requests have passed the early check and inserted their driver record
        barrier = threading.Barrier(2, timeout=10)
        get_driver = ContractListCreateAPIView._get_driver

        def get_driver_together(owner, data):
            record = get_driver(owner, data)
            barrier.wait()
            return record

        responses = []

        def post(plate):
            try:
                client = self.api(User.objects.get(pk=owner.pk))
                responses.append(
                    client.post(
                        reverse("fleet-contracts-list-create"),
                        {
                            "car_name": "Cobalt",
                            "plate_number": plate,
                            "driver_full_name": "Renter",
                            "driver_phone": "+998901234567",
                            "car_price": "1200.00",
                            "months_count": 12,
                            "payment_day": 5,
                            "start_date": str(timezone.localdate()),
                        },
                        format="json",
                    )
                )
            finally:
                connections.close_all()

        with mock.patch.object(
            ContractListCreateAPIView, "_get_driver", staticmethod(get_driver_together)
        ):
            threads = [
                threading.Thread(target=post, args=(plate,)) for plate in ("01A111AA", "01B222BB")
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=30)

        self.assertEqual(sorted(r.status_code for r in responses), [201, 403])
        refused = next(r for r in responses if r.status_code == 403)
        self.assertEqual(refused.json()["code"], "subscription_limit_reached")
        self.assertIn("Free tarif limiti", refused.json()["detail"])
        self.assertEqual(Contract.objects.count(), 1)
        self.assertEqual(Car.objects.count(), 1)
        self.assertEqual(Driver.objects.count(), 2)  # the old one and the winner's


def telegram_error(cls, message):
    return cls(method=mock.MagicMock(), message=message)


async def time_out(*args, **kwargs):
    """What aiogram raises when its request times out."""
    try:
        raise TimeoutError
    except TimeoutError as e:
        raise telegram_error(TelegramNetworkError, "Request timeout error") from e


class ReminderMixin(FleetMixin):
    def start_reminders(self):
        cache.clear()
        token = override_settings(TELEGRAM_BOT_TOKEN="123456:TEST-TOKEN")
        token.enable()
        self.addCleanup(token.disable)
        clock = at(TODAY)
        clock.start()
        self.addCleanup(clock.stop)
        sender = mock.patch("aiogram.Bot.send_message", new_callable=mock.AsyncMock)
        self.send = sender.start()
        self.addCleanup(sender.stop)
        self.owner = self.make_owner()
        self.contract = self.make_contract(
            self.owner,
            "Cobalt",
            [
                (date(2026, 11, 5), "900.00", {"paid_amount": Decimal("300.00")}),
                (date(2026, 12, 5), "900.00"),
                (date(2027, 1, 5), "900.00"),
            ],
        )
        self.client_api = self.api(self.owner)
        self.url = reverse("fleet-contract-reminder", args=[self.contract.pk])
        self.first, self.second, _ = self.contract.payments.order_by("month_number")

    def preview(self):
        response = self.client_api.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def post(self, text):
        return self.client_api.post(self.url, {"text": text}, format="json")

    def notified(self):
        return list(
            self.contract.payments.order_by("month_number").values_list(
                "last_notified_date", flat=True
            )
        )


class ReminderTests(ReminderMixin, TestCase):
    def setUp(self):
        self.start_reminders()

    def assert_refused(self, response, status, code):
        self.assertEqual(response.status_code, status, response.content)
        self.assertEqual(response.json()["code"], code)
        self.assertTrue(response.json()["detail"])

    def test_preview_of_several_installments(self):
        driver = self.contract.driver
        car = self.contract.car
        self.assertEqual(
            self.preview(),
            {
                "status": "ready",
                "text": (
                    "⚠️ To'lov muddati o'tib ketdi!\n\n"
                    f"Hurmatli {driver.full_name}, Cobalt ({car.plate_number}) mashinasi uchun "
                    "to'lov kechikmoqda:\n"
                    "• 05.11.2026: $600.00, 49 kun o'tdi\n"
                    "• 05.12.2026: $900.00, 19 kun o'tdi\n\n"
                    "❗ Jami qarz: $1,500.00\n"
                    "Iltimos, to'lovni tezroq amalga oshiring!\n"
                    "👤 Arendator: Anvar Aliyev (+998901112233)"
                ),
                "detail": "",
            },
        )

    def test_preview_of_one_installment(self):
        self.second.delete()
        text = self.preview()["text"]
        self.assertEqual(text.count("•"), 1)
        self.assertIn("• 05.11.2026: $600.00, 49 kun o'tdi\n\n❗ Jami qarz: $600.00\n", text)

    def test_send_once_a_day(self):
        text = self.preview()["text"]
        self.assertFalse(
            get_dashboard_data_for_owner(self.owner)["overdue_payments"][0]["reminded_today"]
        )
        response = self.post(text)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {"status": "sent", "detail": "Eslatma yuborildi."})
        kwargs = self.send.await_args.kwargs
        self.assertEqual(kwargs["text"], text)
        self.assertEqual(kwargs["chat_id"], self.contract.driver.user.telegram_id)
        self.assertEqual(kwargs["request_timeout"], 8)
        button = kwargs["reply_markup"].inline_keyboard[0][0]
        self.assertTrue(button.web_app.url.endswith("/client"))
        self.assertEqual(self.notified(), [TODAY, TODAY, None])
        # The cached dashboard was dropped
        self.assertTrue(
            get_dashboard_data_for_owner(self.owner)["overdue_payments"][0]["reminded_today"]
        )

        self.assert_refused(self.post(text), 409, "sent_today")
        self.assertEqual(self.preview()["status"], "sent_today")
        self.assertEqual(self.preview()["text"], "")
        self.assertEqual(self.send.await_count, 1)

        with at(TODAY + timedelta(days=1)):
            preview = self.preview()
            self.assertIn("50 kun o'tdi", preview["text"])
            self.assertEqual(self.post(preview["text"]).status_code, 200)
        self.assertEqual(self.send.await_count, 2)

    def test_job_does_not_repeat_a_manual_reminder(self):
        self.assertEqual(self.post(self.preview()["text"]).status_code, 200)
        bot = mock.MagicMock()
        bot.send_message = mock.AsyncMock()
        self.assertEqual(async_to_sync(send_ijarachi_payment_notifications)(bot), 0)
        bot.send_message.assert_not_awaited()

    def test_manual_reminder_is_refused_after_the_job(self):
        text = self.preview()["text"]
        bot = mock.MagicMock()
        bot.send_message = mock.AsyncMock()
        self.assertEqual(async_to_sync(send_ijarachi_payment_notifications)(bot), 2)
        self.assertEqual(self.preview()["status"], "sent_today")
        self.assert_refused(self.post(text), 409, "sent_today")
        self.send.assert_not_awaited()

    def test_unexpected_error_keeps_the_claim(self):
        text = self.preview()["text"]
        self.send.side_effect = ValueError("unreadable answer")
        with self.assertLogs("apps.bot.services", level="ERROR"):
            self.assert_refused(self.post(text), 503, "unknown")
        self.assertEqual(self.notified(), [TODAY, TODAY, None])

    def test_only_installments_not_reminded_today(self):
        Payment.objects.filter(pk=self.first.pk).update(last_notified_date=TODAY)
        preview = self.preview()
        self.assertNotIn("05.11.2026", preview["text"])
        self.assertIn("05.12.2026", preview["text"])
        self.assertIn("Jami qarz: $900.00", preview["text"])
        self.assertEqual(self.post(preview["text"]).status_code, 200)
        self.assertEqual(self.send.await_args.kwargs["text"], preview["text"])

    def test_changed_debt_needs_a_new_confirmation(self):
        text = self.preview()["text"]
        record_payment_service(owner=self.owner, payment=self.first, amount=Decimal("100.00"))
        response = self.post(text)
        self.assert_refused(response, 409, "text_changed")
        self.assertEqual(
            response.json()["detail"],
            "Qarz holati o'zgardi. Yangi matnni ko'rib, qayta tasdiqlang.",
        )
        self.assert_refused(self.client_api.post(self.url, {}, format="json"), 409, "text_changed")
        self.assert_refused(
            self.client_api.post(self.url, [1], format="json"), 409, "text_changed"
        )
        self.send.assert_not_awaited()
        self.assertEqual(self.notified(), [None, None, None])

    def test_nothing_due(self):
        self.contract.payments.filter(due_date__lt=TODAY).update(status=Payment.Status.PAID)
        self.assertEqual(self.preview()["status"], "nothing_due")
        self.assert_refused(self.post("x"), 409, "nothing_due")

    def test_closed_contract_has_nothing_due(self):
        Contract.objects.filter(pk=self.contract.pk).update(is_active=False)
        self.assertEqual(self.preview()["status"], "nothing_due")
        self.assert_refused(self.post("x"), 409, "nothing_due")
        self.send.assert_not_awaited()

    def test_not_linked(self):
        text = self.preview()["text"]
        User.objects.filter(pk=self.contract.driver.user_id).update(telegram_id=None)
        self.assertEqual(self.preview()["status"], "not_linked")
        self.assert_refused(self.post(text), 409, "not_linked")
        Driver.objects.filter(pk=self.contract.driver_id).update(user=None)
        self.assertEqual(self.preview()["status"], "not_linked")
        self.send.assert_not_awaited()

    def test_access(self):
        foreign = self.api(self.make_owner("other", 700200))
        self.assertEqual(foreign.get(self.url).status_code, 404)
        self.assertEqual(foreign.post(self.url, {"text": "x"}).status_code, 404)
        renter = self.api(self.contract.driver.user)
        self.assertEqual(renter.get(self.url).status_code, 403)
        self.assertEqual(renter.post(self.url, {"text": "x"}).status_code, 403)

        text = self.preview()["text"]
        self.owner.is_frozen = True
        self.owner.save()
        self.assertEqual(self.client_api.get(self.url).status_code, 200)
        self.assertEqual(self.post(text).status_code, 403)
        self.send.assert_not_awaited()

    def test_failures(self):
        yesterday = TODAY - timedelta(days=1)
        Payment.objects.filter(pk=self.first.pk).update(last_notified_date=yesterday)
        text = self.preview()["text"]
        cases = (
            (telegram_error(TelegramForbiddenError, "bot was blocked"), 409, "blocked"),
            (telegram_error(TelegramBadRequest, "Bad Request: chat not found"), 409, "not_linked"),
            (telegram_error(TelegramBadRequest, "Bad Request: other"), 503, "telegram_error"),
            (telegram_error(TelegramServerError, "Bad Gateway"), 503, "telegram_error"),
            (telegram_error(TelegramNetworkError, "Connection refused"), 503, "telegram_error"),
        )
        for error, status, code in cases:
            with self.subTest(str(error)):
                self.send.side_effect = error
                self.assert_refused(self.post(text), status, code)
                self.assertEqual(self.notified(), [yesterday, None, None])
                row = get_dashboard_data_for_owner(self.owner)["overdue_payments"][0]
                self.assertFalse(row["reminded_today"])

    def test_invalid_bot_token_releases_the_claim(self):
        text = self.preview()["text"]
        with override_settings(TELEGRAM_BOT_TOKEN="broken"):
            self.assert_refused(self.post(text), 503, "telegram_error")
        self.assertEqual(self.notified(), [None, None, None])

    def test_timeout_keeps_the_claim(self):
        text = self.preview()["text"]
        self.send.side_effect = time_out
        self.assert_refused(self.post(text), 503, "unknown")
        self.assertEqual(self.notified(), [TODAY, TODAY, None])
        self.send.side_effect = None
        self.assert_refused(self.post(text), 409, "sent_today")
        self.assertEqual(self.send.await_count, 1)


class ReminderRaceTests(ReminderMixin, TransactionTestCase):
    def setUp(self):
        self.start_reminders()

    def test_two_parallel_posts_send_one_message(self):
        text = self.preview()["text"]
        barrier = threading.Barrier(2, timeout=10)

        def send_together(contract, confirmed):
            barrier.wait()
            send_manual_reminder(contract, confirmed)

        responses = []

        def post():
            try:
                client = self.api(User.objects.get(pk=self.owner.pk))
                responses.append(client.post(self.url, {"text": text}, format="json"))
            finally:
                connections.close_all()

        with mock.patch("apps.fleet.views.send_manual_reminder", send_together):
            threads = [threading.Thread(target=post) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=30)

        self.assertEqual(sorted(r.status_code for r in responses), [200, 409])
        refused = next(r for r in responses if r.status_code == 409)
        self.assertEqual(refused.json()["code"], "sent_today")
        self.assertEqual(self.send.await_count, 1)


class RenamedDriverTests(HomeTestCase):
    def test_home_page_shows_the_new_name_at_once(self):
        contract = self.make_contract(self.owner, "Cobalt", [(TODAY - timedelta(days=3), "100")])
        api = self.api(self.owner)
        name = "Yangi Ism"
        self.assertNotIn(name, str(api.get("/api/v1/dashboard/").json()))  # now it is cached
        api.patch(f"/api/v1/drivers/{contract.driver_id}/", {"full_name": name}, format="json")
        self.assertIn(name, str(api.get("/api/v1/dashboard/").json()))
