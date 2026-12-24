import io
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.fleet.excel import generate_single_contract_excel_report, generate_tenant_excel_report
from apps.fleet.models import Driver
from apps.fleet.services import create_contract_service
from apps.users.models import SubscriptionRequest, SubscriptionSettings, User
from apps.users.test_helpers import approve_driver

EVIL = '=HYPERLINK("http://evil.example","Ochish")'


def _owner():
    return User.objects.create_user(
        username="hard_owner",
        role=User.RoleChoices.ARENDATOR,
        telegram_id=9101,
        phone="+998900000009",
        is_onboarded=True,
        is_registered=True,
        cars_limit=10,
        expires_at=timezone.now() + timedelta(days=30),
        full_name="<b>Egasi</b>",
    )


class ExcelFormulaInjectionTests(TestCase):
    def test_user_text_starting_with_equals_stays_text(self):
        owner = _owner()
        driver = Driver.objects.create(owner=owner, full_name=EVIL, phone="+998901112233")
        approve_driver(driver)
        contract = create_contract_service(
            owner=owner,
            car_name=EVIL,
            plate_number="01A001AA",
            driver=driver,
            car_price=Decimal(1000),
            initial_payment=Decimal(0),
            months_count=10,
            payment_day=5,
            start_date=timezone.localdate(),
            annual_percent=Decimal(0),
        )
        for data in (
            generate_single_contract_excel_report(contract),
            generate_tenant_excel_report(owner),
        ):
            wb = load_workbook(io.BytesIO(data))
            cells = [c for ws in wb.worksheets for row in ws.iter_rows() for c in row]
            self.assertFalse([c.coordinate for c in cells if c.data_type == "f"])
            self.assertTrue(any(c.value and EVIL in str(c.value) for c in cells))


@override_settings(SUPERADMIN_TELEGRAM_IDS=[999000222])
class QrUploadAndMediaTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="hard_admin",
            telegram_id=999000222,
            role=User.RoleChoices.SUPERADMIN,
            phone="+998900000010",
            is_onboarded=True,
        )
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def tearDown(self):
        s = SubscriptionSettings.get_settings()
        if s.paynet_qr_image:
            s.paynet_qr_image.delete(save=False)

    def _upload(self, name, content):
        f = SimpleUploadedFile(name, content, content_type="image/png")
        return self.api.patch(
            "/api/v1/superadmin/settings/", {"paynet_qr_image": f}, format="multipart"
        )

    def test_renamed_non_image_is_rejected(self):
        res = self._upload("qr.png", b"<html><script>alert(1)</script></html>")
        self.assertEqual(res.status_code, 400, res.content)

    def test_oversized_image_is_rejected(self):
        res = self._upload("qr.png", b"\x89PNG\r\n\x1a\n" + b"0" * (2 * 1024 * 1024))
        self.assertEqual(res.status_code, 400, res.content)

    def test_real_png_is_accepted_and_served(self):
        res = self._upload("qr.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64)
        self.assertEqual(res.status_code, 200, res.content)
        url = SubscriptionSettings.get_settings().paynet_qr_image.url
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_media_outside_payment_qr_is_not_served(self):
        self.assertEqual(self.client.get("/media/../config/settings.py").status_code, 404)
        self.assertEqual(self.client.get("/media/other/secret.txt").status_code, 404)


class BotHtmlEscapingTests(TestCase):
    @override_settings(TELEGRAM_BOT_TOKEN="123:test", SUPERADMIN_TELEGRAM_IDS=[999000333])
    def test_subscription_alert_escapes_user_text(self):
        from apps.users.views import notify_admins_of_subscription_request

        owner = _owner()
        req = SubscriptionRequest.objects.create(
            user=owner, amount=100, note='<a href="http://evil.example">bos</a>'
        )
        sent = []

        class FakeBot:
            def __init__(self, token):
                self.session = mock.AsyncMock()

            async def send_message(self, **kw):
                sent.append(kw["text"])

        with mock.patch("aiogram.Bot", FakeBot):
            notify_admins_of_subscription_request(req)

        self.assertEqual(len(sent), 1)
        self.assertNotIn("<a href", sent[0])
        self.assertIn("&lt;a href", sent[0])
        self.assertIn("&lt;b&gt;Egasi&lt;/b&gt;", sent[0])


class EffectivePaymentStatusTests(TestCase):
    def test_backdated_contract_shows_overdue_before_daily_job(self):
        owner = _owner()
        driver = Driver.objects.create(owner=owner, full_name="Vali", phone="+998945550004")
        approve_driver(driver)
        contract = create_contract_service(
            owner=owner,
            car_name="Nexia",
            plate_number="01A333QA",
            driver=driver,
            car_price=Decimal(7000),
            initial_payment=Decimal(1000),
            months_count=12,
            payment_day=10,
            start_date=timezone.localdate() - timedelta(days=130),
            annual_percent=Decimal(20),
        )
        api = APIClient()
        api.force_authenticate(owner)
        res = api.get(f"/api/v1/contracts/{contract.id}/")
        self.assertEqual(res.status_code, 200, res.content)
        today = timezone.localdate().isoformat()
        for p in res.json()["payments"]:
            expected = "overdue" if p["due_date"] < today else "pending"
            self.assertEqual(p["status"], expected, p)
