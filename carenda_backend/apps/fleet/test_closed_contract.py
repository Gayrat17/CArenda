"""A closed contract owes nothing, and what the renter and the Excel files say about it."""

import io
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

import openpyxl
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone

from apps.fleet.excel import generate_single_contract_excel_report, generate_tenant_excel_report
from apps.fleet.models import Payment
from apps.fleet.services import close_contract_service, record_payment_service
from apps.fleet.test_home import TODAY, HomeTestCase, at


class ClosedContractTestCase(HomeTestCase):
    """November is paid, 40 of 100 is paid for December (overdue), January is ahead."""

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
        self.renter = self.contract.driver.user
        self.renter.is_onboarded = True
        self.renter.save(update_fields=["is_onboarded"])
        record_payment_service(
            owner=self.owner, payment=self.contract.payments.first(), amount=Decimal("140.00")
        )

    def close(self):
        self.contract = close_contract_service(
            owner=self.owner, contract=self.contract, close_note="Mashina qaytarildi"
        )

    def renter_page(self):
        cache.clear()
        return self.api(self.renter).get("/api/v1/client/dashboard/").json()


class RenterPageTests(ClosedContractTestCase):
    def test_running_contract_still_shows_the_debt(self):
        [contract] = self.renter_page()["contracts"]
        self.assertTrue(contract["is_active"])
        self.assertIsNone(contract["closed_at"])
        self.assertEqual(contract["remaining_total_usd"], "160.00")
        december = contract["payments"][1]
        self.assertEqual(
            (december["status"], december["remaining_amount"], december["days_overdue"]),
            ("overdue", "60.00", 19),
        )

    def test_closed_contract_owes_nothing(self):
        self.close()
        page = self.renter_page()
        [contract] = page["contracts"]

        self.assertFalse(contract["is_active"])
        self.assertTrue(contract["closed_at"].startswith("2026-12-24T10:00:00"))
        self.assertEqual(contract["remaining_total_usd"], "0.00")
        self.assertEqual(contract["paid_total_usd"], "140.00")
        self.assertIsNone(contract["next_due_date"])
        self.assertEqual(page["summary"]["total_remaining_usd"], "0.00")
        self.assertEqual(
            [
                (p["status"], p["paid_amount"], p["remaining_amount"], p["days_overdue"])
                for p in contract["payments"]
            ],
            [
                ("paid", "100.00", "0.00", 0),
                ("cancelled", "40.00", "0.00", 0),
                ("cancelled", "0.00", "0.00", 0),
            ],
        )

    def test_next_payment_is_the_overdue_one(self):
        """The summary skipped overdue months and named January as the next payment."""
        payment = self.renter_page()["summary"]["next_payment"]
        self.assertEqual(payment["due_date"], "2026-12-05")
        self.assertEqual(payment["amount"], "60.00")
        self.assertTrue(payment["is_overdue"])


class ExcelTests(ClosedContractTestCase):
    def sheet(self, content, name):
        return openpyxl.load_workbook(io.BytesIO(content))[name]

    def rows(self, content, name):
        header, *rows = self.sheet(content, name).iter_rows(values_only=True)
        return [dict(zip(header, row, strict=True)) for row in rows]

    def test_rate_is_a_real_percentage(self):
        self.contract.annual_percent = Decimal("20.00")
        self.contract.save()
        sheet = self.sheet(generate_tenant_excel_report(self.owner), "Mashinalar va Shartnomalar")
        [cell] = [c for c in sheet[2] if sheet.cell(1, c.column).value == "Yillik %"]
        self.assertEqual((cell.value, cell.number_format), (0.2, "0.00%"))

    def test_dates_are_real_dates(self):
        content = generate_tenant_excel_report(self.owner)
        [car] = self.rows(content, "Mashinalar va Shartnomalar")
        self.assertEqual(car["Boshlangan sana"], datetime(2026, 9, 1))
        first = self.rows(content, "To'lovlar Jadvali")[0]
        self.assertEqual(first["To'lov sanasi"], datetime(2026, 11, 5))

        sheet = self.sheet(
            generate_single_contract_excel_report(self.contract), "Shartnoma va To'lovlar"
        )
        self.assertTrue(sheet["B5"].value.startswith("01.09.2026 |"))
        self.assertEqual(sheet["B15"].value, datetime(2026, 11, 5))
        self.assertEqual(sheet["B15"].number_format, "DD.MM.YYYY")
        self.assertEqual(sheet["G15"].value, "24.12.2026 10:00")

    def test_closed_contract_has_no_debt_in_the_files(self):
        self.close()
        rows = self.rows(generate_tenant_excel_report(self.owner), "To'lovlar Jadvali")
        self.assertEqual([r["Qolgan qarz ($)"] for r in rows], [0, 0, 0])

        sheet = self.sheet(
            generate_single_contract_excel_report(self.contract), "Shartnoma va To'lovlar"
        )
        self.assertEqual([sheet.cell(r, 5).value for r in range(15, 19)], [0, 0, 0, 0])

    @override_settings(TELEGRAM_BOT_TOKEN="123456:TEST")
    def test_answer_says_whether_the_bot_really_sent_the_file(self):
        renter_url = f"/api/v1/client/contracts/{self.contract.pk}/export/excel/"
        owner_urls = [
            "/api/v1/export/excel/",
            f"/api/v1/contracts/{self.contract.pk}/export/excel/",
        ]
        for user, url in [(self.renter, renter_url), *((self.owner, u) for u in owner_urls)]:
            with self.subTest(url):
                sender = mock.patch("aiogram.Bot.send_document", new_callable=mock.AsyncMock)
                with sender as send_document:
                    response = self.api(user).get(url, {"send_to_bot": 1})
                    self.assertEqual(response["X-Sent-To-Bot"], "1")
                    self.assertNotIn("2026-", send_document.await_args.kwargs["caption"])
                    send_document.side_effect = RuntimeError("bot was blocked")
                    response = self.api(user).get(url, {"send_to_bot": 1})
                    self.assertEqual(response.status_code, 200)
                    self.assertNotIn("X-Sent-To-Bot", response)


class RemainingAmountTests(ClosedContractTestCase):
    def test_only_a_cancelled_installment_is_owed_nothing(self):
        payment = Payment(expected_amount=Decimal("100.00"), paid_amount=Decimal("40.00"))
        for status in Payment.Status.values:
            with self.subTest(status):
                payment.status = status
                expected = "0.00" if status == Payment.Status.CANCELLED else "60.00"
                self.assertEqual(payment.remaining_amount, Decimal(expected))

    def test_closing_keeps_the_money_already_received(self):
        self.close()
        self.assertEqual(self.contract.closed_at, timezone.now())
        self.assertEqual(sum(p.paid_amount for p in self.contract.payments.all()), Decimal(140))


class FrozenAccountTests(ClosedContractTestCase):
    def test_frozen_account_reads_but_changes_nothing(self):
        self.owner.is_frozen = True
        self.owner.save(update_fields=["is_frozen"])
        api = self.api(self.owner)
        contract, car = f"contracts/{self.contract.pk}/", f"cars/{self.contract.car_id}/"
        month = self.contract.payments.get(month_number=2)

        for method, path in (
            ("patch", car),
            ("delete", car),
            ("patch", f"drivers/{self.contract.driver_id}/"),
            ("patch", contract),
            ("delete", contract),
            ("post", f"{contract}close/"),
            ("post", f"{contract}cancel-payment/"),
            ("post", f"payments/{month.pk}/pay/"),
            ("post", f"payments/{month.pk}/postpone/"),
        ):
            with self.subTest(f"{method} {path}"):
                cache.clear()  # the limit of requests per minute
                response = getattr(api, method)(f"/api/v1/{path}", {}, format="json")
                self.assertEqual(response.status_code, 403)
                self.assertIn("administrator bilan bog'laning", response.json()["detail"])
        for path in (car, contract):
            self.assertEqual(api.get(f"/api/v1/{path}").status_code, 200)
        self.contract.refresh_from_db()
        self.assertTrue(self.contract.is_active)
