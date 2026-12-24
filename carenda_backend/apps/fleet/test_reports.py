"""The month report and the sheet of received payments in Excel."""

import io
from datetime import date, datetime
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.fleet.excel import generate_tenant_excel_report
from apps.fleet.models import Payment, PaymentEntry
from apps.fleet.reports import get_month_report
from apps.fleet.test_home import TODAY, HomeTestCase, at
from apps.users.models import User


def local(*args) -> datetime:
    return timezone.make_aware(datetime(*args))


class ReportTestCase(HomeTestCase):
    def receive(self, contract, amount, moment, month=1, comment=""):
        """One entry, with the installment's paid_amount kept equal to its entries."""
        payment = contract.payments.get(month_number=month)
        payment.paid_amount += Decimal(amount)
        payment.save()
        PaymentEntry.objects.create(
            payment=payment, amount=Decimal(amount), received_at=moment, comment=comment
        )

    def contract(self, name, **extra):
        rows = [(date(2026, month, 5), "900.00") for month in (10, 11, 12)]
        return self.make_contract(self.owner, name, rows, **extra)

    def report(self, month=TODAY, today=TODAY):
        with at(today):
            return get_month_report(self.owner, month)

    def get(self, user=None, **params):
        client = self.api(user or self.owner)
        with at(TODAY):
            return client.get(reverse("fleet-report-monthly"), params)


class MonthReportTests(ReportTestCase):
    def test_sums_cars_and_equality_with_the_home_page(self):
        cobalt = self.contract("Cobalt", initial="500.00", start=date(2026, 12, 2))
        gentra = self.contract("Gentra")
        nexia = self.contract("Nexia")
        self.contract("Jim turgan")
        self.receive(cobalt, "200.00", local(2026, 12, 3, 9))
        self.receive(cobalt, "76.11", local(2026, 12, 20, 9))
        self.receive(gentra, "900.00", local(2026, 12, 4, 9))
        self.receive(nexia, "776.11", local(2026, 12, 4, 9))

        response = self.get()

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(
            (data["month"], data["first_month"], data["last_month"]),
            ("2026-12", "2026-09", "2026-12"),
        )
        self.assertEqual(data["received_usd"], "2452.22")
        self.assertEqual(data["received_installments_usd"], "1952.22")
        self.assertEqual(data["received_initial_usd"], "500.00")
        self.assertEqual(data["received_usd"], self.dashboard()["this_month_received_usd"])
        self.assertEqual(
            [(c["car_name"], c["received_usd"]) for c in data["cars"]],
            [("Gentra", "900.00"), ("Cobalt", "776.11"), ("Nexia", "776.11")],
        )
        self.assertEqual(
            data["cars"][1],
            {
                "car_id": cobalt.car_id,
                "car_name": "Cobalt",
                "plate_number": cobalt.car.plate_number,
                "installments_usd": "276.11",
                "initial_usd": "500.00",
                "received_usd": "776.11",
            },
        )

    def test_another_arendators_money_is_not_counted(self):
        other = self.make_owner(name="other", telegram_id=700200, phone="+998907776655")
        foreign = self.make_contract(
            other, "Begona", [(date(2026, 12, 5), "900.00")], initial="300.00", start=TODAY
        )
        self.receive(foreign, "900.00", local(2026, 12, 6, 9))

        data = self.get().json()

        self.assertEqual(data["received_usd"], "0.00")
        self.assertEqual(data["cars"], [])
        self.assertEqual(data["first_month"], "2026-12")

    def test_only_an_arendator_may_ask(self):
        renter = User.objects.create_user(
            username="renter",
            role=User.RoleChoices.IJARACHI,
            telegram_id=700300,
            is_registered=True,
            is_onboarded=True,
        )

        self.assertEqual(self.get(user=renter).status_code, 403)
        self.assertIn(APIClient().get(reverse("fleet-report-monthly")).status_code, (401, 403))

    def test_a_month_begins_at_midnight_in_tashkent(self):
        cobalt = self.contract("Cobalt")
        # 30 November in UTC
        self.receive(cobalt, "100.00", local(2026, 12, 1, 0, 30))
        self.receive(cobalt, "7.00", local(2026, 11, 30, 23, 59))

        self.assertEqual(self.report()["received_usd"], "100.00")
        self.assertEqual(self.report(date(2026, 11, 1))["received_usd"], "7.00")

    def test_a_past_month_the_first_one_and_one_before_it(self):
        cobalt = self.contract("Cobalt", initial="400.00", start=date(2026, 9, 15))
        self.receive(cobalt, "150.00", local(2026, 10, 8, 9))

        october = self.get(month="2026-10").json()
        september = self.get(month="2026-09").json()
        before = self.get(month="2026-08")

        self.assertEqual(october["received_usd"], "150.00")
        self.assertEqual(october["last_month"], "2026-12")
        self.assertEqual(september["first_month"], "2026-09")
        self.assertEqual(september["received_initial_usd"], "400.00")
        self.assertEqual(before.status_code, 200)
        self.assertEqual((before.json()["received_usd"], before.json()["cars"]), ("0.00", []))
        self.assertEqual(self.get(month="0001-01").status_code, 200)

    def test_an_initial_payment_waits_for_the_start_day(self):
        self.contract("Ertaga", initial="400.00", start=date(2026, 12, 25))

        self.assertEqual(self.report()["received_usd"], "0.00")
        self.assertEqual(self.report(today=date(2026, 12, 25))["received_usd"], "400.00")

    def test_a_correction_counts_as_it_is(self):
        cobalt = self.contract("Cobalt")
        self.receive(cobalt, "300.00", local(2026, 11, 3, 9))
        self.receive(cobalt, "-100.00", local(2026, 12, 3, 9))

        data = self.report()

        self.assertEqual(data["received_usd"], "-100.00")
        self.assertEqual(data["cars"][0]["received_usd"], "-100.00")

    def test_future_month_and_bad_format(self):
        for value in ("2027-01", "2026-13", "2026-00", "2026-1", "dekabr", "", "2026-12-01"):
            with self.subTest(value=value):
                response = self.get(month=value)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {"detail": "Oy noto'g'ri ko'rsatilgan."})

    def test_number_of_queries_does_not_grow_with_cars(self):
        for number in range(6):
            car = self.contract(f"Mashina {number}", initial="10.00", start=date(2026, 12, 1))
            self.receive(car, "100.00", local(2026, 12, 3, 9))
            with at(TODAY), self.assertNumQueries(4):
                self.assertEqual(len(get_month_report(self.owner, TODAY)["cars"]), number + 1)


class ExcelHistoryTests(ReportTestCase):
    def sheet(self):
        with at(TODAY):
            content = generate_tenant_excel_report(self.owner)
        return load_workbook(io.BytesIO(content))["To'lovlar tarixi"]

    def test_one_row_per_payment_newest_first_with_the_total(self):
        cobalt = self.contract("Cobalt", initial="500.00", start=date(2026, 11, 10))
        self.receive(cobalt, "900.00", local(2026, 12, 3, 9), month=1, comment="=1+1")
        self.receive(cobalt, "100.00", local(2026, 12, 3, 9), month=2, comment="=1+1")
        self.receive(cobalt, "50.00", local(2026, 10, 1, 0, 30), month=2)
        closed = self.contract("Yopilgan", is_active=False)
        self.receive(closed, "25.00", local(2026, 12, 9, 9))
        closed.payments.update(status=Payment.Status.CANCELLED)

        sheet = self.sheet()

        rows = [[cell.value for cell in row] for row in sheet.iter_rows()]
        self.assertEqual(
            rows[0],
            ["Sana", "Mashina", "Davlat raqami", "Ijarachi", "Oylar", "Summa ($)", "Izoh"],
        )
        self.assertEqual(
            [(r[0].date(), r[1], r[4], r[5], r[6]) for r in rows[1:-1]],
            [
                (date(2026, 12, 9), "Yopilgan", "1-oy", 25, "—"),
                (date(2026, 12, 3), "Cobalt", "1-oy, 2-oy", 1000, "=1+1"),
                (date(2026, 11, 10), "Cobalt", "Boshlang'ich to'lov", 500, "—"),
                (date(2026, 10, 1), "Cobalt", "2-oy", 50, "—"),
            ],
        )
        self.assertEqual(sheet["A2"].number_format, "DD.MM.YYYY")
        self.assertEqual(sheet["G3"].data_type, "s")
        self.assertEqual(rows[-1][0], "JAMI")
        self.assertEqual(sheet.cell(sheet.max_row, 6).data_type, "n")
        self.assertEqual(f"{rows[-1][5]:.2f}", self.dashboard()["total_collected_usd"])

    def test_nothing_received_yet(self):
        rows = [[cell.value for cell in row] for row in self.sheet().iter_rows()]

        self.assertEqual((len(rows), rows[1][0], rows[1][5]), (2, "JAMI", 0))
