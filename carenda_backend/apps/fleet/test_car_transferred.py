"""A car that is paid in full and has become the renter's own."""

import io
import threading
from datetime import date
from decimal import Decimal

import openpyxl
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connections
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.fleet.excel import generate_tenant_excel_report
from apps.fleet.models import Car, Contract, Payment, PaymentEntry
from apps.fleet.services import (
    CAR_IS_TRANSFERRED,
    close_contract_service,
    create_contract_service,
    set_car_transferred_service,
)
from apps.fleet.test_home import TODAY, FleetMixin, HomeTestCase, at
from apps.users.models import User


class TransferTestCase(HomeTestCase):
    """«Cobalt» is paid in full, «Gentra» owes its last month."""

    def setUp(self):
        super().setUp()
        self.enterContext(at(TODAY))
        paid = {"paid_amount": Decimal("100.00"), "status": Payment.Status.PAID}
        self.paid = self.make_contract(
            self.owner,
            "Cobalt",
            [(date(2026, 11, 5), "100.00", paid), (date(2026, 12, 5), "100.00", paid)],
        )
        self.owing = self.make_contract(
            self.owner,
            "Gentra",
            [(date(2026, 11, 5), "100.00", paid), (date(2026, 12, 5), "100.00")],
        )
        self.arendator = self.api(self.owner)

    def close(self, contract, **data):
        url = reverse("fleet-contract-close", args=[contract.pk])
        return self.arendator.post(url, data, format="json")

    def mark(self, contract, transferred=True, client=None):
        url = reverse("fleet-contract-transfer", args=[contract.pk])
        return (client or self.arendator).post(url, {"transferred": transferred}, format="json")

    def state(self, contract) -> tuple:
        contract.refresh_from_db()
        contract.car.refresh_from_db()
        return contract.is_active, contract.transferred_on, contract.car.status

    def rent_again(self, contract, **car):
        """A new contract for the car of `contract`, with its renter."""
        return create_contract_service(
            owner=self.owner,
            driver=contract.driver,
            car_price=Decimal("5000.00"),
            initial_payment=Decimal("0.00"),
            months_count=5,
            payment_day=5,
            start_date=TODAY,
            annual_percent=Decimal("0.00"),
            **car,
        )


class FinishingTests(TransferTestCase):
    def test_the_car_goes_to_the_renter(self):
        answer = self.close(self.paid, close_note="Rahmat", car_transferred=True)
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.json()["transferred_on"], "2026-12-24")
        self.assertEqual(self.state(self.paid), (False, TODAY, Car.Status.TRANSFERRED))
        self.assertEqual(self.paid.close_note, "Rahmat")

    def test_the_car_stays_unless_told_otherwise(self):
        for contract, data in ((self.paid, {"car_transferred": False}), (self.owing, {})):
            with self.subTest(contract.car.name):
                answer = self.close(contract, **data)
                self.assertIsNone(answer.json()["transferred_on"])
                self.assertEqual(self.state(contract), (False, None, Car.Status.AVAILABLE))

    def test_not_before_everything_is_paid(self):
        answer = self.close(self.owing, car_transferred=True)
        self.assertEqual(answer.status_code, 400)
        self.assertIn("to'liq to'lanmagan", answer.json()["detail"])
        self.assertEqual(self.state(self.owing), (True, None, Car.Status.RENTED))
        self.assertFalse(self.owing.payments.filter(status=Payment.Status.CANCELLED).exists())


class MarkingLaterTests(TransferTestCase):
    def test_mark_and_take_back(self):
        self.close(self.paid)
        detail = reverse("fleet-contract-detail", args=[self.paid.pk])
        self.assertIs(self.arendator.get(detail).json()["can_transfer_car"], True)

        for _ in range(2):  # a double tap changes nothing
            answer = self.mark(self.paid)
            self.assertEqual(answer.status_code, 200)
            self.assertEqual(answer.json()["transferred_on"], "2026-12-24")
            self.assertIs(answer.json()["can_transfer_car"], False)
        self.assertEqual(self.state(self.paid), (False, TODAY, Car.Status.TRANSFERRED))

        for _ in range(2):
            answer = self.mark(self.paid, False)
            self.assertIsNone(answer.json()["transferred_on"])
            self.assertIs(answer.json()["can_transfer_car"], True)
        self.assertEqual(self.state(self.paid), (False, None, Car.Status.AVAILABLE))

    def test_the_day_of_the_mark_stays_when_repeated(self):
        self.close(self.paid, car_transferred=True)
        with at(date(2026, 12, 30)):
            self.assertEqual(self.mark(self.paid).json()["transferred_on"], "2026-12-24")

    def test_a_car_in_repair_can_be_marked(self):
        self.close(self.paid)
        Car.objects.filter(pk=self.paid.car_id).update(status=Car.Status.MAINTENANCE)
        self.assertEqual(self.mark(self.paid).status_code, 200)

    def test_refused(self):
        self.assertIn("yakunlang", self.mark(self.paid).json()["detail"])  # still running
        self.close(self.owing)  # with a cancelled debt
        self.assertIn("to'liq to'langan", self.mark(self.owing).json()["detail"])
        self.close(self.paid)
        again = self.rent_again(self.paid, car=self.paid.car)
        self.assertIn("yana ijaraga", self.mark(self.paid).json()["detail"])
        self.assertEqual(self.state(again), (True, None, Car.Status.RENTED))
        close_contract_service(owner=self.owner, contract=again)
        self.assertEqual(self.mark(self.paid).status_code, 400)
        detail = reverse("fleet-contract-detail", args=[self.paid.pk])
        self.assertIs(self.arendator.get(detail).json()["can_transfer_car"], False)

    def test_only_the_last_of_two_contracts_of_one_day(self):
        self.close(self.paid)
        paid = {"paid_amount": Decimal("100.00"), "status": Payment.Status.PAID}
        last = self.make_contract(self.owner, "Nexia", [(date(2026, 12, 5), "100.00", paid)])
        last.car = self.paid.car
        last.start_date = self.paid.start_date
        last.save()
        self.close(last)
        self.assertEqual(self.mark(self.paid).status_code, 400)
        self.assertEqual(self.mark(last).status_code, 200)

    def test_the_answer_must_be_said(self):
        self.close(self.paid)
        url = reverse("fleet-contract-transfer", args=[self.paid.pk])
        self.assertEqual(self.arendator.post(url, {}, format="json").status_code, 400)

    def test_only_the_arendator_of_the_contract(self):
        self.close(self.paid)
        stranger = self.make_owner("stranger", 700101)
        self.assertEqual(self.mark(self.paid, client=self.api(stranger)).status_code, 404)
        renter = self.paid.driver.user
        self.assertEqual(self.mark(self.paid, client=self.api(renter)).status_code, 403)
        with self.assertRaises(ValidationError):
            set_car_transferred_service(owner=stranger, contract=self.paid, transferred=True)
        self.assertEqual(self.state(self.paid), (False, None, Car.Status.AVAILABLE))


class OutOfTheFleetTests(TransferTestCase):
    """What the arendator sees of a car that is no longer theirs."""

    def setUp(self):
        super().setUp()
        self.close(self.paid, car_transferred=True)
        cache.clear()

    def test_not_among_the_cars_but_in_the_history(self):
        cars = self.arendator.get(reverse("fleet-cars-list-create")).json()
        self.assertEqual([car["name"] for car in cars], ["Gentra"])
        numbers = self.dashboard()
        self.assertEqual((numbers["total_cars"], numbers["available_cars"]), (1, 0))
        self.assertEqual(numbers["completed_contracts_count"], 1)
        self.assertEqual(numbers["total_collected_usd"], "300.00")
        [closed] = self.arendator.get("/api/v1/contracts/?is_active=false").json()
        self.assertEqual((closed["car_name"], closed["transferred_on"]), ("Cobalt", "2026-12-24"))
        drivers = self.arendator.get(reverse("fleet-drivers-list-create")).json()
        marks = {
            d["contracts"][0]["car_name"]: d["contracts"][0]["transferred_on"] for d in drivers
        }
        self.assertEqual(marks, {"Cobalt": "2026-12-24", "Gentra": None})
        sheet = openpyxl.load_workbook(
            io.BytesIO(generate_tenant_excel_report(self.owner))
        ).worksheets[0]
        rows = {row[0]: row[2] for row in sheet.iter_rows(min_row=2, values_only=True)}
        self.assertEqual((rows["Cobalt"], rows["Gentra"]), ("Ijarachiga o'tgan", "Ijarada"))

    def test_its_income_stays_in_the_month_report(self):
        entry = PaymentEntry.objects.create(
            payment=self.paid.payments.first(),
            amount=Decimal("100.00"),
            received_at=timezone.now(),
        )
        month = f"{timezone.localdate(entry.received_at):%Y-%m}"
        report = self.arendator.get(f"/api/v1/reports/monthly/?month={month}").json()
        self.assertEqual([car["car_name"] for car in report["cars"]], ["Cobalt"])

    def test_it_is_not_deleted_with_its_history(self):
        url = reverse("fleet-car-detail", args=[self.paid.car_id])
        self.assertEqual(self.arendator.delete(url).status_code, 400)
        self.assertEqual(self.state(self.paid), (False, TODAY, Car.Status.TRANSFERRED))

    def test_does_not_take_a_place_in_the_plan(self):
        self.owner.cars_limit = 2
        self.owner.save(update_fields=["cars_limit"])
        cache.clear()
        me = self.arendator.get(reverse("user-me")).json()
        self.assertEqual((me["cars_count"], me["can_add_car"]), (1, True))
        contract = self.rent_again(self.owing, car_name="Nexia", plate_number="01 A 555 AA")
        self.assertEqual(contract.car.status, Car.Status.RENTED)
        with self.assertRaisesMessage(ValidationError, "limiti to'lgan"):
            self.rent_again(self.owing, car_name="Damas", plate_number="01 A 556 AA")
        boss = self.make_owner("boss", 700102, role=User.RoleChoices.SUPERADMIN, is_superuser=True)
        page = self.api(boss).get(reverse("superadmin-arendators")).json()
        self.assertEqual(page["kpi"]["total_cars"], 2)
        self.assertEqual([a["cars_count"] for a in page["arendators"]], [2])

    def test_cannot_be_rented_until_the_mark_is_taken_back(self):
        car = self.paid.car
        car.refresh_from_db()
        typed = {"car_name": "Cobalt", "plate_number": car.plate_number}
        for how in ({"car": car}, typed):
            with self.subTest(how), self.assertRaisesMessage(ValidationError, CAR_IS_TRANSFERRED):
                self.rent_again(self.paid, **how)
        self.assertEqual(self.state(self.paid), (False, TODAY, Car.Status.TRANSFERRED))
        self.mark(self.paid, False)
        self.assertEqual(self.rent_again(self.paid, **typed).car_id, car.pk)

    def test_the_plate_is_not_free_and_the_answer_tells_why(self):
        car = self.paid.car
        car.plate_number = "01 A 777 AA"
        car.save(update_fields=["plate_number"])
        answer = self.arendator.post(
            reverse("fleet-cars-list-create"),
            {"name": "Cobalt", "plate_number": "01 A 777 AA"},
            format="json",
        )
        self.assertEqual(answer.status_code, 400)
        self.assertIn("Belgini olib tashlash", str(answer.json()))

    def test_the_status_is_not_changed_past_the_contract(self):
        free = Car.objects.create(owner=self.owner, name="Nexia", plate_number="01 A 555 AA")
        for car, status in ((self.paid.car, "available"), (free, "transferred")):
            with self.subTest(car.name):
                url = reverse("fleet-car-detail", args=[car.pk])
                answer = self.arendator.patch(url, {"status": status}, format="json")
                self.assertEqual(answer.status_code, 400)
        self.assertEqual(self.state(self.paid), (False, TODAY, Car.Status.TRANSFERRED))

    def test_the_renter_sees_it(self):
        page = self.api(self.paid.driver.user).get("/api/v1/client/dashboard/").json()
        [contract] = page["contracts"]
        self.assertEqual(
            (contract["is_active"], contract["transferred_on"]), (False, "2026-12-24")
        )
        page = self.api(self.owing.driver.user).get("/api/v1/client/dashboard/").json()
        self.assertIsNone(page["contracts"][0]["transferred_on"])


class RentedMeanwhileTests(FleetMixin, TransactionTestCase):
    def test_a_car_is_never_both_rented_and_given_away(self):
        """The mark and a new contract at the same moment: whoever is first refuses the other."""
        cache.clear()
        owner = self.make_owner()
        paid = {"paid_amount": Decimal("100.00"), "status": Payment.Status.PAID}
        old = self.make_contract(owner, "Cobalt", [(date(2026, 1, 5), "100.00", paid)])
        close_contract_service(owner=owner, contract=old)
        barrier = threading.Barrier(2, timeout=10)
        done = []

        def run(name, action, argument):
            try:
                barrier.wait()
                action(argument)
                done.append(name)
            except ValidationError:
                pass
            finally:
                connections.close_all()

        def mark(contract):
            set_car_transferred_service(owner=owner, contract=contract, transferred=True)

        def rent(car):
            create_contract_service(
                owner=owner,
                driver=old.driver,
                car=car,
                car_price=Decimal("5000.00"),
                initial_payment=Decimal("0.00"),
                months_count=5,
                payment_day=5,
                start_date=timezone.localdate(),
                annual_percent=Decimal("0.00"),
            )

        # Both have read their rows before the other one has started
        jobs = (
            ("mark", mark, Contract.objects.get(pk=old.pk)),
            ("rent", rent, Car.objects.get(pk=old.car_id)),
        )
        threads = [threading.Thread(target=run, args=job) for job in jobs]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertEqual(len(done), 1)
        old.refresh_from_db()
        car = Car.objects.get()
        self.assertEqual(
            (old.transferred_on is not None, car.status, Contract.objects.count()),
            (True, "transferred", 1) if done == ["mark"] else (False, "rented", 2),
        )
