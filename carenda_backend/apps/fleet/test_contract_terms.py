"""A contract checked before it is made, and one made by mistake: corrected or removed."""

import threading
from datetime import date
from decimal import Decimal

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connections
from django.test import TransactionTestCase
from django.utils import timezone

from apps.fleet.models import Car, Contract, Driver, Payment, PaymentEntry
from apps.fleet.services import (
    cancel_payment_service,
    close_contract_service,
    delete_contract_service,
    postpone_contract_payments_service,
    record_payment_service,
    update_contract_service,
)
from apps.fleet.test_home import FleetMixin
from apps.fleet.test_payment_history import SOON, HistoryTestCase
from apps.payments.models import Transaction
from apps.users.models import User

TERMS = {
    "car_price": "12000.00",
    "initial_payment": "2000.00",
    "annual_percent": "20.00",
    "months_count": 7,
    "payment_day": 31,
    "start_date": "2026-10-20",
}


class TermsTestCase(HistoryTestCase):
    def setUp(self):
        super().setUp()
        self.url = f"/api/v1/contracts/{self.contract.pk}/"

    def patch(self, data, user=None):
        return self.api(user or self.owner).patch(self.url, data, format="json")

    def delete(self, user=None):
        return self.api(user or self.owner).delete(self.url)

    def schedule(self):
        return list(
            self.contract.payments.order_by("month_number").values_list(
                "month_number", "due_date", "expected_amount"
            )
        )

    def assert_refused(self, response, text):
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn(text, str(response.json()))


class PreviewTests(TermsTestCase):
    def preview(self, **changes):
        data = {k: v for k, v in {**TERMS, **changes}.items() if v is not None}
        return self.api(self.owner).post("/api/v1/contracts/calculate/", data, format="json")

    def test_sums_and_dates_are_those_of_the_contract(self):
        answer = self.preview().json()
        self.assertEqual(
            answer,
            {
                "principal_amount": "10000.00",
                "total_amount": "11166.67",
                "monthly_amount": "1595.24",
                "annual_percent": "20.00",
                "first_due_date": "2026-11-30",
                "last_due_date": "2027-05-31",
                "last_amount": "1595.23",
                "overdue_count": 1,
            },
        )
        # The same as what is made from the same terms
        self.assertEqual(self.patch(TERMS).status_code, 200)
        schedule = self.schedule()
        self.assertEqual(schedule[0], (1, date(2026, 11, 30), Decimal("1595.24")))
        self.assertEqual(schedule[-1], (7, date(2027, 5, 31), Decimal("1595.23")))
        self.assertEqual(sum(amount for _, _, amount in schedule), Decimal("11166.67"))

    def test_without_dates_there_is_no_schedule(self):
        for missing in ({"start_date": None}, {"payment_day": None}):
            answer = self.preview(**missing).json()
            self.assertEqual(answer["monthly_amount"], "1595.24")
            self.assertNotIn("first_due_date", answer)

    def test_mistakes(self):
        for changes, text in (
            ({"initial_payment": "12000.00"}, "narxidan kam"),
            ({"start_date": "0026-10-20"}, "yilini tekshiring"),
            ({"start_date": "2028-01-01"}, "yilini tekshiring"),
            ({"payment_day": 32}, "payment_day"),
            ({"months_count": 0}, "months_count"),
        ):
            with self.subTest(changes):
                self.assert_refused(self.preview(**changes), text)


class UpdateContractTests(TermsTestCase):
    def test_terms_and_schedule_are_replaced(self):
        kept = list(self.contract.payments.order_by("month_number").values_list("pk", flat=True))
        code = self.contract.contract_code
        response = self.patch(TERMS)
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        self.assertEqual({k: data[k] for k in TERMS}, TERMS)
        self.assertEqual(
            (data["principal_amount"], data["total_amount"], data["monthly_amount"]),
            ("10000.00", "11166.67", "1595.24"),
        )
        self.assertEqual(len(data["payments"]), 7)
        self.assertEqual([p["id"] for p in data["payments"][:3]], kept)
        # 28 February: the day is held within a short month
        self.assertEqual(
            [str(due) for _, due, _ in self.schedule()][:4],
            ["2026-11-30", "2026-12-31", "2027-01-31", "2027-02-28"],
        )
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.contract_code, code)
        self.assertEqual(self.contract.car.status, Car.Status.RENTED)

    def test_one_field_changes_only_what_depends_on_it(self):
        self.patch(TERMS)
        before = self.schedule()
        self.assertEqual(self.patch({"payment_day": 10}).status_code, 200)
        self.assertEqual(
            [(m, d.day, a) for m, d, a in self.schedule()], [(m, 10, a) for m, _, a in before]
        )
        self.assertEqual(self.patch({"months_count": 2}).status_code, 200)
        self.assertEqual([m for m, _, _ in self.schedule()], [1, 2])

    def test_same_terms_change_nothing(self):
        self.patch(TERMS)
        Payment.objects.filter(contract=self.contract, month_number=1).update(
            is_postponed=True, comment="[1 oyga surildi]", due_date=date(2026, 12, 31)
        )
        self.assertEqual(self.patch(TERMS).status_code, 200)
        self.assertEqual(self.schedule()[0][1], date(2026, 12, 31))

    def test_postponement_and_promise_end_with_the_old_dates(self):
        self.promise(self.first, SOON)
        self.second.comment = "Qo'shnisi kafil"
        self.second.save()
        postpone_contract_payments_service(owner=self.owner, payment=self.first)
        self.promise(self.second, SOON)
        Payment.objects.update(notified_7days_before=True)
        self.assertEqual(self.patch({"start_date": "2026-10-20"}).status_code, 200)
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual(
            (self.first.due_date, self.first.is_postponed, self.first.comment),
            (date(2026, 11, 5), False, ""),
        )
        self.assertEqual(
            (self.second.comment, self.second.promised_date), ("Qo'shnisi kafil", SOON)
        )
        self.assertFalse(Payment.objects.filter(notified_7days_before=True).exists())
        self.assertEqual(self.patch({"start_date": "2026-12-20"}).status_code, 200)
        self.assertEqual(self.promises()[:2], [None, None])  # nothing is overdue any more

    def test_refused_once_a_payment_is_in(self):
        self.record("1.00")
        self.assert_refused(self.patch(TERMS), "oylik to'lov qabul qilingan")
        self.assert_refused(self.delete(), "oylik to'lov qabul qilingan")
        self.assertEqual(len(self.schedule()), 3)

        cancel_payment_service(
            owner=self.owner, contract=self.contract, payment_id=PaymentEntry.objects.get().pk
        )
        self.assertEqual(self.patch(TERMS).status_code, 200)
        self.assertEqual(PaymentEntry.objects.count(), 2)  # the cancelled one is still told

    def test_month_with_a_record_is_not_dropped(self):
        self.record("300.00")
        cancel_payment_service(
            owner=self.owner,
            contract=self.contract,
            payment_id=max(PaymentEntry.objects.values_list("pk", flat=True)),
        )
        self.assert_refused(self.patch({"months_count": 2}), "3-oy bo'yicha")
        self.contract.refresh_from_db()
        self.assertEqual((self.contract.months_count, len(self.schedule())), (12, 3))
        self.assertEqual(self.patch({"months_count": 3}).status_code, 200)

    def test_closed_contract_and_bad_terms(self):
        for data in (
            {"initial_payment": "10000.00"},
            {"annual_percent": None},
            {"months_count": "x"},
            {"start_date": "1999-01-01"},
        ):
            with self.subTest(data):
                self.assertEqual(self.patch(data).status_code, 400)
        close_contract_service(owner=self.owner, contract=self.contract)
        self.assert_refused(self.patch(TERMS), "yopilgan")
        self.assert_refused(self.delete(), "yopilgan")
        self.assertEqual(self.schedule()[0], (1, date(2026, 11, 5), Decimal("100.00")))

    def test_home_page_changes_at_once(self):
        api = self.api(self.owner)
        self.assertEqual(api.get("/api/v1/dashboard/").json()["total_overdue_usd"], "200.00")
        self.patch({**TERMS, "start_date": "2026-12-20"})
        self.assertEqual(api.get("/api/v1/dashboard/").json()["total_overdue_usd"], "0.00")
        self.delete()
        self.assertEqual(api.get("/api/v1/dashboard/").json()["active_contracts_count"], 0)


class DeleteContractTests(TermsTestCase):
    def test_car_is_free_and_the_renter_stays(self):
        self.assertEqual(self.delete().status_code, 204)
        self.assertFalse(Contract.objects.exists())
        self.assertFalse(Payment.objects.exists())
        self.contract.car.refresh_from_db()
        self.assertEqual(self.contract.car.status, Car.Status.AVAILABLE)
        self.assertTrue(Driver.objects.filter(pk=self.contract.driver_id).exists())
        self.assertEqual(self.delete().status_code, 404)

    def test_initial_payment_leaves_the_month(self):
        Contract.objects.update(start_date=date(2026, 12, 2), initial_payment=Decimal("500.00"))
        self.assertEqual(self.dashboard()["this_month_received_usd"], "500.00")
        self.delete()
        self.assertEqual(self.dashboard()["this_month_received_usd"], "0.00")

    def test_refused_after_an_online_order(self):
        """A record of the payment system is never removed, not even of an unpaid order."""
        self.online_order("40.00")
        self.assert_refused(self.delete(), "onlayn to'lov boshlangan")
        self.assertTrue(Transaction.objects.exists())
        self.contract.car.refresh_from_db()
        self.assertEqual(self.contract.car.status, Car.Status.RENTED)
        # Its terms can be corrected, if the month of the order stays
        self.assertEqual(self.patch({"months_count": 1}).status_code, 200)

    def test_only_the_owner(self):
        stranger = self.make_owner("stranger", 700199)
        renter = self.contract.driver.user
        for user, status in ((stranger, 404), (renter, 403)):
            self.assertEqual(self.patch(TERMS, user=user).status_code, status)
            self.assertEqual(self.delete(user=user).status_code, status)
        User.objects.filter(pk=self.owner.pk).update(is_frozen=True)
        self.owner.refresh_from_db()
        self.assertEqual(self.patch(TERMS).status_code, 403)
        self.assertEqual(self.delete().status_code, 403)
        self.assertEqual(self.api(self.owner).get(self.url).status_code, 200)
        for service in (update_contract_service, delete_contract_service):
            with self.assertRaises(ValidationError):
                service(owner=stranger, contract=self.contract)
        self.assertEqual(len(self.schedule()), 3)

    def test_the_place_in_the_free_plan_is_free_again(self):
        owner = self.make_owner("free", 700300, cars_limit=1)
        contract = self.make_contract(owner, "Cobalt", [(SOON, "100.00")])
        for _ in range(2):
            self.make_contract(owner, "Gentra", [(SOON, "100.00")])
        self.assertFalse(owner.check_can_create_contract()[0])
        delete_contract_service(owner=owner, contract=contract)
        self.assertTrue(owner.check_can_create_contract()[0])


class PaidWhileRemovedTests(FleetMixin, TransactionTestCase):
    def test_money_is_never_lost_with_the_contract(self):
        """A payment and a removal at the same moment: whoever is first refuses the other."""
        cache.clear()
        owner = self.make_owner()
        contract = self.make_contract(
            owner, "Cobalt", [(timezone.localdate(), "100.00")], start=date(2026, 1, 1)
        )
        payment = contract.payments.get()
        barrier = threading.Barrier(2, timeout=10)
        done = []

        def run(name, action):
            try:
                barrier.wait()
                action()
                done.append(name)
            except (ValidationError, Payment.DoesNotExist):
                pass
            finally:
                connections.close_all()

        def pay():
            record_payment_service(
                owner=owner, payment=Payment.objects.get(pk=payment.pk), amount=Decimal(100)
            )

        def remove():
            delete_contract_service(owner=owner, contract=Contract.objects.get(pk=contract.pk))

        threads = [
            threading.Thread(target=run, args=args) for args in (("pay", pay), ("remove", remove))
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertEqual(len(done), 1)
        self.assertEqual(Contract.objects.exists(), done == ["pay"])
        self.assertEqual(PaymentEntry.objects.count(), 1 if done == ["pay"] else 0)
