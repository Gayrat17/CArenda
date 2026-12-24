"""Payment history entries and the promised date."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from importlib import import_module

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.fleet.models import Contract, Payment, PaymentEntry
from apps.fleet.services import (
    postpone_contract_payments_service,
    record_payment_service,
    set_promised_date_service,
    sync_payment_entries,
)
from apps.fleet.test_home import TODAY, HomeTestCase, at
from apps.fleet.views import get_dashboard_data_for_owner
from apps.payments.models import MerchantAccount, Provider, Transaction
from apps.payments.services import fulfill
from apps.users.models import User

SOON = TODAY + timedelta(days=5)


class HistoryTestCase(HomeTestCase):
    """Three installments of 100: two overdue (November, December) and one in January."""

    def setUp(self):
        super().setUp()
        clock = at(TODAY)
        clock.start()
        self.addCleanup(clock.stop)
        self.contract = self.make_contract(
            self.owner,
            "Cobalt",
            [
                (date(2026, 11, 5), "100.00"),
                (date(2026, 12, 5), "100.00"),
                (date(2027, 1, 5), "100.00"),
            ],
        )
        self.first, self.second, self.third = self.contract.payments.order_by("month_number")

    def record(self, amount, comment="", payment=None):
        record_payment_service(
            owner=self.owner,
            payment=payment or self.first,
            amount=Decimal(amount),
            comment=comment,
        )

    def entries(self, payment):
        return sorted(entry.amount for entry in payment.entries.all())

    def assert_history_matches(self):
        for payment in Payment.objects.all():
            self.assertEqual(sum(self.entries(payment), Decimal(0)), payment.paid_amount)

    def promises(self):
        return list(
            self.contract.payments.order_by("month_number").values_list("promised_date", flat=True)
        )

    def promise(self, payment, value):
        Payment.objects.filter(pk=payment.pk).update(promised_date=value)

    def online_order(self, usd):
        merchant = MerchantAccount.objects.create(
            owner=self.owner,
            provider=Provider.CLICK,
            merchant_id="111",
            service_id="222",
            secret_key="secret",
        )
        return Transaction.objects.create(
            purpose=Transaction.Purpose.RENT,
            provider=Provider.CLICK,
            merchant=merchant,
            user=self.contract.driver.user,
            installment=self.first,
            amount=500_000,
            usd_amount=Decimal(usd),
            exchange_rate=Decimal(12500),
        )

    def close_contract(self):
        Contract.objects.filter(pk=self.contract.pk).update(is_active=False)


class ServiceEntryTests(HistoryTestCase):
    def test_one_entry_per_credited_installment(self):
        self.record("30.00", "Birinchi qism")
        [entry] = PaymentEntry.objects.all()
        self.assertEqual(
            (entry.payment_id, entry.amount, entry.comment, entry.received_at),
            (self.first.pk, Decimal("30.00"), "Birinchi qism", timezone.now()),
        )

        with at(TODAY, 15):
            self.record("250.00", "Hammasi birga")
            moment = timezone.now()

        spread = PaymentEntry.objects.exclude(pk=entry.pk).order_by("payment__month_number")
        self.assertEqual(
            [(e.payment_id, e.amount, e.comment, e.received_at) for e in spread],
            [
                (self.first.pk, Decimal("70.00"), "Hammasi birga", moment),
                (self.second.pk, Decimal("100.00"), "Hammasi birga", moment),
                (self.third.pk, Decimal("80.00"), "Hammasi birga", moment),
            ],
        )
        self.assert_history_matches()

    def test_refused_payment_writes_nothing(self):
        for amount in ("0.00", "-1.00", "300.01"):
            with self.subTest(amount), self.assertRaises(ValidationError):
                self.record(amount)
        with self.assertRaises(ValidationError):
            self.record("10.00", payment=self.second)  # the first month is still unpaid
        self.assertFalse(PaymentEntry.objects.exists())

    def test_online_payment_writes_an_entry(self):
        order = self.online_order("40.00")
        fulfill(order)
        fulfill(order)  # a repeated callback credits nothing

        [entry] = PaymentEntry.objects.all()
        self.assertEqual((entry.payment_id, entry.amount), (self.first.pk, Decimal("40.00")))
        self.assertIn(f"onlayn #{order.pk}", entry.comment)
        self.assert_history_matches()


class PromiseServiceTests(HistoryTestCase):
    def set(self, value, payment=None, owner=None):
        set_promised_date_service(
            owner=owner or self.owner, payment=payment or self.first, promised_date=value
        )

    def fresh(self):
        return Payment.objects.select_related("contract").get(pk=self.first.pk)

    def test_allowed_dates_and_clearing(self):
        for value in (TODAY, SOON, TODAY + timedelta(days=366), None):
            with self.subTest(value=value):
                self.set(value, self.fresh())
                self.assertEqual(self.fresh().promised_date, value)

    def assert_refused(self, value, payment=None, owner=None):
        with self.assertRaises(ValidationError):
            self.set(value, payment, owner)
        self.assertEqual(self.promises(), [None, None, None])

    def test_dates_out_of_range(self):
        self.assert_refused(TODAY - timedelta(days=1))
        self.assert_refused(TODAY + timedelta(days=367))

    def test_foreign_owner(self):
        self.assert_refused(SOON, owner=self.make_owner("other", 700200))

    def test_paid_and_cancelled_installments(self):
        for state in (Payment.Status.PAID, Payment.Status.CANCELLED):
            with self.subTest(state):
                Payment.objects.filter(pk=self.first.pk).update(status=state)
                self.assert_refused(SOON, self.fresh())

    def test_closed_contract(self):
        self.close_contract()
        self.assert_refused(SOON, self.fresh())


class PromiseEndpointTests(HistoryTestCase):
    def setUp(self):
        super().setUp()
        self.client_api = self.api(self.owner)
        self.url = f"/api/v1/payments/{self.first.pk}/promise/"

    def patch(self, body, client=None):
        return (client or self.client_api).patch(self.url, body, format="json")

    def test_set_and_clear(self):
        named = reverse("fleet-payment-promise", args=[self.first.pk])
        self.assertTrue(self.url.endswith(named.removeprefix("/api/")), named)
        response = self.patch({"promised_date": str(SOON)})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["id"], self.first.pk)
        self.assertEqual(response.json()["promised_date"], str(SOON))

        response = self.patch({"promised_date": None})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIsNone(response.json()["promised_date"])
        self.assertEqual(self.promises(), [None, None, None])

    def test_bad_requests(self):
        self.promise(self.first, SOON)
        for body in (
            {},
            {"promised_date": str(TODAY - timedelta(days=1))},
            {"promised_date": str(TODAY + timedelta(days=367))},
            {"promised_date": "ertaga"},
            {"promised_date": "2026-02-30"},
        ):
            with self.subTest(body=body):
                response = self.patch(body)
                self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(self.promises(), [SOON, None, None])

    def test_closed_contract(self):
        self.close_contract()
        self.assertEqual(self.patch({"promised_date": str(SOON)}).status_code, 400)
        self.assertEqual(self.promises(), [None, None, None])

    def test_access(self):
        foreign = self.api(self.make_owner("other", 700200))
        renter = self.api(self.contract.driver.user)
        body = {"promised_date": str(SOON)}
        self.assertEqual(self.patch(body, foreign).status_code, 404)
        self.assertEqual(self.patch(body, renter).status_code, 403)
        self.assertEqual(self.promises(), [None, None, None])

    def test_cached_dashboard_is_dropped(self):
        row = get_dashboard_data_for_owner(self.owner)["overdue_payments"][0]
        self.assertIsNone(row["promised_date"])
        self.patch({"promised_date": str(SOON)})
        row = get_dashboard_data_for_owner(self.owner)["overdue_payments"][0]
        self.assertEqual((row["promised_date"], row["promised_in_days"]), (str(SOON), 5))


class PayWithPromiseTests(HistoryTestCase):
    def pay(self, amount, payment=None, **body):
        cache.clear()  # the throttle allows only a few payments a minute
        payment = payment or self.first
        return self.api(self.owner).post(
            reverse("fleet-payment-pay", args=[payment.pk]),
            {"amount": amount, **body},
            format="json",
        )

    def assert_paid(self, response):
        self.assertEqual(response.status_code, 200, response.content)

    def test_partial_payment_keeps_the_promise_on_the_same_installment(self):
        self.assert_paid(self.pay("40.00", promised_date=str(SOON)))
        self.assertEqual(self.promises(), [SOON, None, None])

    def test_promise_moves_to_the_next_overdue_installment(self):
        self.assert_paid(self.pay("100.00", promised_date=str(SOON)))
        self.assertEqual(self.promises(), [None, SOON, None])
        row = get_dashboard_data_for_owner(self.owner)["overdue_payments"][0]
        self.assertEqual((row["id"], row["promised_date"]), (self.second.pk, str(SOON)))

    def test_ignored_when_nothing_overdue_is_left(self):
        self.assert_paid(self.pay("200.00", promised_date=str(SOON)))
        self.assertEqual(self.promises(), [None, None, None])
        self.assert_history_matches()

    def test_installment_due_today_is_not_overdue(self):
        Payment.objects.filter(pk=self.second.pk).update(due_date=TODAY)
        self.assert_paid(self.pay("100.00", promised_date=str(SOON)))
        self.assertEqual(self.promises(), [None, None, None])

    def test_absent_key_leaves_the_promise_and_null_clears_it(self):
        self.promise(self.first, SOON)
        self.assert_paid(self.pay("10.00"))
        self.assertEqual(self.promises(), [SOON, None, None])
        self.assert_paid(self.pay("10.00", promised_date=None))
        self.assertEqual(self.promises(), [None, None, None])

    def test_invalid_date_records_no_money(self):
        for value in (
            str(TODAY - timedelta(days=1)),
            str(TODAY + timedelta(days=367)),
            "ertaga",
        ):
            with self.subTest(value):
                response = self.pay("40.00", promised_date=value)
                self.assertEqual(response.status_code, 400, response.content)
                # Not a date at all is a field error of the serializer, like a wrong amount
                key = "promised_date" if value == "ertaga" else "detail"
                self.assertIn(key, response.json())
                self.first.refresh_from_db()
                self.assertEqual(self.first.paid_amount, Decimal("0.00"))
                self.assertFalse(PaymentEntry.objects.exists())
                self.assertEqual(self.promises(), [None, None, None])


class PromiseFollowsTheDebtTests(HistoryTestCase):
    """A payment without promised_date keeps a promise that is still ahead."""

    def test_moves_when_its_installment_is_closed(self):
        for value in (TODAY, SOON):
            for amount in ("100.00", "150.00"):
                with self.subTest(value=value, amount=amount):
                    Payment.objects.update(
                        paid_amount=0, status=Payment.Status.PENDING, promised_date=None
                    )
                    self.promise(self.first, value)
                    self.record(amount)
                    self.assertEqual(self.promises()[1:], [value, None])

    def test_moves_after_an_online_payment(self):
        self.promise(self.first, SOON)
        fulfill(self.online_order("100.00"))
        self.assertEqual(self.promises()[1:], [SOON, None])

    def test_passed_promise_does_not_move(self):
        self.promise(self.first, TODAY - timedelta(days=1))
        self.record("100.00")
        self.assertEqual(self.promises()[1:], [None, None])

    def test_next_installment_not_overdue_yet(self):
        Payment.objects.filter(pk=self.second.pk).update(due_date=TODAY)
        self.promise(self.first, SOON)
        self.record("100.00")
        self.assertEqual(self.promises()[1:], [None, None])

    def test_own_promise_of_the_next_one_is_kept(self):
        own = TODAY + timedelta(days=20)
        self.promise(self.first, SOON)
        self.promise(self.second, own)
        self.record("100.00")
        self.assertEqual(self.promises()[1:], [own, None])

    def test_part_payment_leaves_it_in_place(self):
        self.promise(self.first, SOON)
        self.record("99.00")
        self.assertEqual(self.promises(), [SOON, None, None])

    def test_null_in_the_request_still_clears(self):
        self.promise(self.first, SOON)
        response = self.api(self.owner).post(
            reverse("fleet-payment-pay", args=[self.first.pk]),
            {"amount": "100.00", "promised_date": None},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.promises()[1:], [None, None])


class PostponePromiseTests(HistoryTestCase):
    def test_only_a_still_overdue_installment_keeps_its_promise(self):
        # Shifted to 24 November (overdue), 24 December (today) and 24 February
        Contract.objects.filter(pk=self.contract.pk).update(payment_day=24)
        Payment.objects.filter(pk=self.first.pk).update(due_date=date(2026, 10, 5))
        Payment.objects.filter(pk=self.second.pk).update(due_date=date(2026, 11, 5))
        Payment.objects.filter(contract=self.contract).update(promised_date=SOON)

        payment = Payment.objects.select_related("contract").get(pk=self.first.pk)
        postpone_contract_payments_service(owner=self.owner, payment=payment)

        self.assertEqual(
            list(
                self.contract.payments.order_by("month_number").values_list("due_date", flat=True)
            ),
            [date(2026, 11, 24), TODAY, date(2027, 2, 24)],
        )
        self.assertEqual(self.promises(), [SOON, None, None])


class RenterDoesNotSeePromiseTests(HistoryTestCase):
    def test_renter_endpoints(self):
        self.record("10.00")
        self.promise(self.first, SOON)
        renter = self.api(self.contract.driver.user)
        for path in (
            "/api/v1/client/dashboard/",
            "/api/v1/client/my-contracts/",
            "/api/v1/my-schedule/",
            "/api/v1/bootstrap/",
        ):
            with self.subTest(path):
                response = renter.get(path)
                self.assertEqual(response.status_code, 200, response.content)
                self.assertIn(b"paid_amount", response.content)
                self.assertNotIn(b"promised", response.content)
                self.assertNotIn(b"payment_history", response.content)


class ContractWindowTests(HistoryTestCase):
    """payment_history: what the arendator sees in the contract window."""

    def detail(self, user=None):
        return self.api(user or self.owner).get(f"/api/v1/cars/{self.contract.car_id}/")

    def history(self):
        """Without what belongs to cancelling, see test_cancel_payment."""
        response = self.detail()
        self.assertEqual(response.status_code, 200, response.content)
        history = response.json()["active_contract"]["payment_history"]
        contract = self.api(self.owner).get(f"/api/v1/contracts/{self.contract.pk}/").json()
        self.assertEqual(contract["payment_history"], history)
        for row in history:
            for key in ("id", "cancel_note", "can_cancel"):
                del row[key]
        return history

    def test_one_row_per_received_payment_newest_first(self):
        self.assertEqual(self.history(), [])
        with at(date(2026, 11, 10), 23):
            self.record("30.00", "Naqd berildi")
        self.record("120.00", "Karta orqali")

        self.assertEqual(
            self.history(),
            [
                {
                    "received_at": "2026-12-24T10:00:00+05:00",
                    "amount": "120.00",
                    "comment": "Karta orqali",
                    "months": [
                        {"month_number": 1, "amount": "70.00"},
                        {"month_number": 2, "amount": "50.00"},
                    ],
                },
                {
                    # Local time: 18:00 UTC
                    "received_at": "2026-11-10T23:00:00+05:00",
                    "amount": "30.00",
                    "comment": "Naqd berildi",
                    "months": [{"month_number": 1, "amount": "30.00"}],
                },
            ],
        )

    def test_correction_is_a_row_of_its_own(self):
        self.record("80.00", "Naqd berildi")
        self.first.refresh_from_db()
        self.first.paid_amount = Decimal("50.00")
        self.first.save()
        sync_payment_entries(self.first)

        rows = [(row["amount"], row["comment"]) for row in self.history()]
        self.assertEqual(
            rows, [("80.00", "Naqd berildi"), ("-30.00", "Admin panelda o'zgartirildi")]
        )

    def test_only_this_contract_and_only_its_owner(self):
        other = self.make_contract(self.owner, "Gentra", [(date(2026, 12, 5), "100.00")])
        self.record("55.00", payment=other.payments.get())
        self.assertEqual(self.history(), [])

        stranger = self.make_owner("stranger", 700199)
        self.assertEqual(self.detail(stranger).status_code, 404)

    def test_query_count_does_not_grow_with_payments(self):
        self.record("10.00")
        with CaptureQueriesContext(connection) as few:
            self.history()
        for hour in (11, 12, 13):
            unpaid = self.contract.payments.exclude(status=Payment.Status.PAID).first()
            with at(TODAY, hour):
                self.record("80.00", payment=unpaid)
        with CaptureQueriesContext(connection) as many:
            self.assertEqual(len(self.history()), 4)
        self.assertEqual(len(many), len(few))


def post_data(form):
    """What the browser would send back for an unchanged admin form."""
    data = {}
    for field in form:
        value, widget = field.value(), field.field.widget
        if hasattr(widget, "widgets"):
            parts = value if isinstance(value, list) else widget.decompress(value)
            for i, part in enumerate(parts):
                data[f"{field.html_name}_{i}"] = "" if part is None else str(part)
        elif isinstance(value, bool):
            if value:
                data[field.html_name] = "on"
        else:
            data[field.html_name] = "" if value is None else str(value)
    return data


class AdminEntryTests(HistoryTestCase):
    def setUp(self):
        super().setUp()
        admin = User.objects.create_superuser("boss", "boss@example.com", "pass")
        self.client.force_login(admin)

    def save(self, url, changes, in_inline=False):
        """Posts an admin page back with `changes` to the first installment."""
        page = self.client.get(url)
        data = post_data(page.context["adminform"].form)
        if not in_inline:
            data.update(changes)
        for inline in page.context["inline_admin_formsets"]:
            data.update(post_data(inline.formset.management_form))
            for form in inline.formset.forms:
                data.update(post_data(form))
                if in_inline and form.instance.pk == self.first.pk:
                    data.update({form.add_prefix(k): v for k, v in changes.items()})
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, self.errors(response))

    def save_payment(self, **changes):
        self.save(reverse("admin:fleet_payment_change", args=[self.first.pk]), changes)

    def save_inline(self, **changes):
        url = reverse("admin:fleet_contract_change", args=[self.contract.pk])
        self.save(url, changes, in_inline=True)

    def errors(self, response):
        if response.context is None:
            return response.content[:500]
        return (
            response.context["adminform"].form.errors,
            [f.formset.errors for f in response.context["inline_admin_formsets"]],
        )

    def record_at(self, day, amount):
        """The service gives the entry and paid_at the same time."""
        with at(day, 15):
            self.record(amount)
            return timezone.now()

    def history(self):
        return [(e.amount, e.received_at) for e in self.first.entries.order_by("id")]

    def assert_edits_are_recorded(self, save):
        paid_at = self.record_at(date(2026, 12, 9), "30.00")

        save()  # nothing changed
        self.assertEqual(self.history(), [(Decimal("30.00"), paid_at)])

        save(paid_amount="80.00")
        added = self.first.entries.get(amount=Decimal("50.00"))
        self.assertEqual(added.received_at, paid_at)

        save(paid_amount="20.00")
        removed = self.first.entries.get(amount=Decimal("-60.00"))
        self.assertEqual(removed.received_at, paid_at)
        self.assert_history_matches()

    def assert_time_edit_moves_the_last_entry(self, save):
        earlier = self.record_at(date(2026, 12, 2), "30.00")
        self.record_at(date(2026, 12, 9), "20.00")

        save(paid_at_0="2026-11-28", paid_at_1="11:00:00")

        moved = timezone.make_aware(datetime(2026, 11, 28, 11))
        self.assertEqual(self.history(), [(Decimal("30.00"), earlier), (Decimal("20.00"), moved)])

    def assert_taken_back_without_time(self, save):
        paid_at = self.record_at(date(2026, 12, 9), "30.00")

        save(paid_amount="10.00", paid_at_0="", paid_at_1="")

        self.assertEqual(
            self.history(), [(Decimal("30.00"), paid_at), (Decimal("-20.00"), paid_at)]
        )

    def test_time_only_edit_in_payment_admin(self):
        self.assert_time_edit_moves_the_last_entry(self.save_payment)

    def test_time_only_edit_in_contract_inline(self):
        self.assert_time_edit_moves_the_last_entry(self.save_inline)

    def test_lowered_with_empty_time_in_payment_admin(self):
        self.assert_taken_back_without_time(self.save_payment)

    def test_lowered_with_empty_time_in_contract_inline(self):
        self.assert_taken_back_without_time(self.save_inline)

    def test_editing_the_note_does_not_move_history(self):
        """Money added with an earlier time leaves a later entry as the last one."""
        later = self.record_at(date(2026, 12, 9), "30.00")
        self.save_payment(paid_amount="80.00", paid_at_0="2026-12-01", paid_at_1="11:00:00")
        earlier = timezone.make_aware(datetime(2026, 12, 1, 11))
        expected = [(Decimal("30.00"), later), (Decimal("50.00"), earlier)]
        self.assertEqual(self.history(), expected)

        self.save_payment(comment="Izoh")  # neither the amount nor the time was touched

        self.assertEqual(self.history(), expected)

    def test_payment_admin(self):
        self.assert_edits_are_recorded(self.save_payment)

    def test_contract_inline(self):
        self.assert_edits_are_recorded(self.save_inline)
        self.assertFalse(self.second.entries.exists())

    def test_edit_without_paid_at_is_dated_now(self):
        self.save_payment(paid_amount="25.00")
        [entry] = self.first.entries.all()
        self.assertEqual((entry.amount, entry.received_at), (Decimal("25.00"), timezone.now()))


class PaymentHistoryMigrationTests(TransactionTestCase):
    before = [("fleet", "0011_driver_user_many"), ("users", "0016_arendator_invites")]
    schema = [("fleet", "0012_payment_history"), ("users", "0016_arendator_invites")]
    after = [("fleet", "0013_fill_payment_history"), ("users", "0016_arendator_invites")]

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return MigrationExecutor(connection).loader.project_state(targets).apps

    def setUp(self):
        latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
        self.addCleanup(self.migrate, latest)

    def test_old_money_gets_one_entry(self):
        apps = self.migrate(self.before)
        model = apps.get_model
        owner = model("users", "User").objects.create(
            username="old_owner", telegram_id=1, role="arendator"
        )
        car = model("fleet", "Car").objects.create(
            owner=owner, name="Cobalt", plate_number="01A001AA"
        )
        driver = model("fleet", "Driver").objects.create(
            owner=owner, full_name="Ali", phone="+998901234567"
        )
        contract = model("fleet", "Contract").objects.create(
            owner=owner,
            car=car,
            driver=driver,
            car_price=Decimal("1000.00"),
            annual_percent=Decimal("0.00"),
            months_count=4,
            payment_day=5,
            start_date=date(2026, 1, 1),
        )
        paid_at = timezone.make_aware(datetime(2026, 3, 9, 15, 30))

        def payment(month, paid, when=None, state="partial"):
            return model("fleet", "Payment").objects.create(
                contract=contract,
                month_number=month,
                due_date=date(2026, month + 1, 5),
                expected_amount=Decimal("250.00"),
                paid_amount=Decimal(paid),
                paid_at=when,
                status=state,
            )

        dated = payment(1, "250.00", paid_at, "paid")
        undated = payment(2, "100.00", state="cancelled")
        payment(3, "0.00", state="pending")
        recorded = payment(4, "40.00", paid_at)

        apps = self.migrate(self.schema)
        apps.get_model("fleet", "PaymentEntry").objects.create(
            payment_id=recorded.pk, amount=Decimal("40.00"), received_at=paid_at
        )
        apps = self.migrate(self.after)

        def history():
            return sorted(
                apps.get_model("fleet", "PaymentEntry").objects.values_list(
                    "payment_id", "amount", "received_at"
                )
            )

        noon = timezone.make_aware(datetime(2026, 3, 5, 12))
        expected = sorted(
            [
                (dated.pk, Decimal("250.00"), paid_at),
                (undated.pk, Decimal("100.00"), noon),
                (recorded.pk, Decimal("40.00"), paid_at),
            ]
        )
        self.assertEqual(history(), expected)

        # Running it again adds nothing
        module = import_module("apps.fleet.migrations.0013_fill_payment_history")
        [operation] = module.Migration.operations
        with connection.schema_editor() as editor:
            operation.code(apps, editor)
        self.assertEqual(history(), expected)
