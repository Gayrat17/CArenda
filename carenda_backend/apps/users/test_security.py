import hashlib
import hmac
import json
import urllib.parse
from datetime import UTC, date, timedelta
from decimal import Decimal

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.bot.services import (
    collect_ijarachi_payment_notifications,
    format_ijarachi_payment_notification,
)
from apps.fleet.models import Car, Contract, Driver, Payment
from apps.fleet.services import create_contract_service
from apps.users.models import User


def make_tg_init_data(
    user_dict: dict, bot_token: str | None = None, auth_date: int | None = None
) -> str:
    if bot_token is None:
        bot_token = getattr(settings, "TELEGRAM_BOT_TOKEN", "dev_bot_token_123456")
    user_json = json.dumps(user_dict, separators=(",", ":"))
    if auth_date is None:
        auth_date = int(timezone.now().timestamp())
    params = [
        ("auth_date", str(auth_date)),
        ("query_id", "AAG_test_query_id"),
        ("user", user_json),
    ]
    params.sort(key=lambda x: x[0])
    data_check_string = "\n".join(f"{k}={v}" for k, v in params)
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    hash_value = hmac.new(
        secret_key, data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return (
        f"auth_date={auth_date}&hash={hash_value}&query_id=AAG_test_query_id"
        f"&user={urllib.parse.quote(user_json)}"
    )


@override_settings(SUPERADMIN_TELEGRAM_IDS=[999000111])
class SecurityRBACAndPermissionsTests(TestCase):
    def setUp(self):
        self.superadmin = User.objects.create_user(
            username="super_test",
            telegram_id=999000111,
            role=User.RoleChoices.ARENDATOR,
            is_superuser=True,
            is_staff=True,
            is_onboarded=True,
            phone="+998901110001",
        )
        self.arendator = User.objects.create_user(
            username="arendator_test",
            telegram_id=888000222,
            role=User.RoleChoices.ARENDATOR,
            is_onboarded=True,
            phone="+998902220002",
        )
        self.ijarachi = User.objects.create_user(
            username="ijarachi_test",
            telegram_id=777000333,
            role=User.RoleChoices.IJARACHI,
            is_onboarded=True,
            phone="+998903330003",
        )

        self.client_super = APIClient()
        self.client_super.force_authenticate(user=self.superadmin)

        self.client_aren = APIClient()
        self.client_aren.force_authenticate(user=self.arendator)

        self.client_ijarachi = APIClient()
        self.client_ijarachi.force_authenticate(user=self.ijarachi)

    def test_ijarachi_calling_arendator_endpoints_returns_403(self):
        # Ijarachi cannot access Arendator dashboard
        res = self.client_ijarachi.get("/api/v1/dashboard/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        # Ijarachi cannot access or create Contracts
        res = self.client_ijarachi.get("/api/v1/contracts/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        res = self.client_ijarachi.post("/api/v1/contracts/", {})
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        # Ijarachi cannot access or create Cars
        res = self.client_ijarachi.get("/api/v1/cars/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        res = self.client_ijarachi.post("/api/v1/cars/", {})
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_ijarachi_calling_superadmin_endpoints_returns_403(self):
        res = self.client_ijarachi.get("/api/v1/superadmin/arendators/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        res = self.client_ijarachi.post("/api/v1/superadmin/trigger-notifications/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_arendator_calling_superadmin_endpoints_returns_403(self):
        res = self.client_aren.get("/api/v1/superadmin/arendators/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        res = self.client_aren.post("/api/v1/superadmin/trigger-notifications/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        res = self.client_aren.get("/api/v1/superadmin/settings/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        res = self.client_aren.post(
            f"/api/v1/superadmin/arendators/{self.arendator.id}/toggle-monitoring/"
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_superadmin_can_trigger_notifications(self):
        res = self.client_super.post("/api/v1/superadmin/trigger-notifications/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("arendator_alerts_sent", res.data)
        self.assertIn("ijarachi_alerts_sent", res.data)

    def test_superadmin_can_toggle_monitoring(self):
        self.assertTrue(self.arendator.can_monitor_renters)
        res = self.client_super.post(
            f"/api/v1/superadmin/arendators/{self.arendator.id}/toggle-monitoring/"
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.arendator.refresh_from_db()
        self.assertFalse(self.arendator.can_monitor_renters)


class SecurityIDORProtectionTests(TestCase):
    def setUp(self):
        self.aren_a = User.objects.create_user(
            username="tenant_a",
            telegram_id=111111,
            role=User.RoleChoices.ARENDATOR,
            is_onboarded=True,
            phone="+998901111111",
        )
        self.aren_b = User.objects.create_user(
            username="tenant_b",
            telegram_id=222222,
            role=User.RoleChoices.ARENDATOR,
            is_onboarded=True,
            phone="+998902222222",
        )

        self.car_b = Car.objects.create(
            owner=self.aren_b,
            name="Cobalt B",
            plate_number="01 B 002 BB",
            default_price=Decimal("8000.00"),
        )
        self.driver_b = Driver.objects.create(
            owner=self.aren_b,
            full_name="Driver B",
            phone="998909998877",
        )
        self.contract_b = Contract.objects.create(
            owner=self.aren_b,
            car=self.car_b,
            driver=self.driver_b,
            car_price=Decimal("8000.00"),
            months_count=12,
            annual_percent=Decimal("20.00"),
            payment_day=10,
            start_date=date(2026, 1, 1),
        )
        self.payment_b = Payment.objects.create(
            contract=self.contract_b,
            month_number=1,
            due_date=date(2026, 2, 10),
            expected_amount=Decimal("500.00"),
        )

        self.client_a = APIClient()
        self.client_a.force_authenticate(user=self.aren_a)

    def test_cross_tenant_idor_contract_read_modify_returns_404(self):
        # Arendator A trying to read Contract B
        res = self.client_a.get(f"/api/v1/contracts/{self.contract_b.id}/")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

        # Arendator A trying to close Contract B
        res = self.client_a.post(
            f"/api/v1/contracts/{self.contract_b.id}/close/", {"close_note": "Hacked"}
        )
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_cross_tenant_idor_payment_pay_and_postpone_returns_404(self):
        # Arendator A trying to record payment on Payment B
        res = self.client_a.post(
            f"/api/v1/payments/{self.payment_b.id}/pay/", {"amount": "500.00"}
        )
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

        # Arendator A trying to postpone Payment B
        res = self.client_a.post(
            f"/api/v1/payments/{self.payment_b.id}/postpone/", {"comment": "Postponed"}
        )
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_cross_tenant_idor_car_and_driver_returns_404(self):
        # Arendator A trying to delete Car B
        res = self.client_a.delete(f"/api/v1/cars/{self.car_b.id}/")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

        # Arendator A trying to modify Driver B
        res = self.client_a.patch(
            f"/api/v1/drivers/{self.driver_b.id}/", {"full_name": "Hacked Driver"}
        )
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)


class SecurityMassAssignmentAndTamperingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="regular_user",
            telegram_id=333333333,
            role=User.RoleChoices.ARENDATOR,
            is_superuser=False,
            is_staff=False,
            is_frozen=False,
            is_onboarded=True,
            phone="+998903333333",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_mass_assignment_privilege_escalation_blocked(self):
        # Attempt to escalate role and permissions via PATCH /api/v1/me/
        malicious_payload = {
            "role": "superadmin",
            "is_superuser": True,
            "is_staff": True,
            "is_frozen": True,
            "telegram_id": 999999999,
        }
        res = self.client.patch("/api/v1/me/", malicious_payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        self.user.refresh_from_db()
        self.assertEqual(self.user.role, User.RoleChoices.ARENDATOR)
        self.assertFalse(self.user.is_superuser)
        self.assertFalse(self.user.is_staff)
        self.assertFalse(self.user.is_frozen)
        self.assertEqual(self.user.telegram_id, 333333333)


class SecurityTelegramInitDataReplayTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_expired_auth_date_rejected_replay_attack_401(self):
        # auth_date 2 hours in the past (> 3600s max age)
        old_auth_date = int(timezone.now().timestamp()) - 7200
        expired_init_data = make_tg_init_data(
            {"id": 444444444, "first_name": "Replay", "username": "replay_user"},
            auth_date=old_auth_date,
        )

        res = self.client.post(
            "/api/v1/auth/telegram/", {"initData": expired_init_data}, format="json"
        )
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("expired", res.json().get("detail", "").lower())

    def test_tampered_signature_rejected_401(self):
        valid_init_data = make_tg_init_data(
            {"id": 444444444, "first_name": "Legit", "username": "legit_user"}
        )
        # Tamper query string
        tampered = valid_init_data + "&extra_tamper=1"
        res = self.client.post("/api/v1/auth/telegram/", {"initData": tampered}, format="json")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)


class SecurityNotificationSchedulerRulesTests(TestCase):
    def setUp(self):
        self.today = date(2026, 11, 13)
        self.owner = User.objects.create_user(
            username="owner_notif",
            telegram_id=123123123,
            role=User.RoleChoices.ARENDATOR,
            is_onboarded=True,
            phone="+998901112233",
        )
        self.client_user = User.objects.create_user(
            username="client_notif",
            telegram_id=456456456,
            role=User.RoleChoices.IJARACHI,
            is_onboarded=True,
            phone="+998909990011",
            phone_number="+998909990011",
        )
        self.car = Car.objects.create(
            owner=self.owner,
            name="Spark",
            plate_number="01 S 777 SS",
            default_price=Decimal("6000.00"),
        )
        self.driver = Driver.objects.create(
            owner=self.owner,
            user=self.client_user,
            full_name="Alisher Ijarachi",
            phone="998909990011",
        )
        self.contract = Contract.objects.create(
            owner=self.owner,
            car=self.car,
            driver=self.driver,
            car_price=Decimal("6000.00"),
            months_count=12,
            annual_percent=Decimal("20.00"),
            payment_day=13,
            start_date=date(2026, 1, 1),
            is_active=True,
        )

    def test_exact_notification_rules_and_deduplication(self):
        # 1. 7-Days Before (due_date = today + 7) -> Eligible
        p_7days = Payment.objects.create(
            contract=self.contract,
            month_number=1,
            due_date=self.today + timedelta(days=7),
            expected_amount=Decimal("300.00"),
            paid_amount=Decimal("0.00"),
            status=Payment.Status.PENDING,
        )

        # 2. Due Today (due_date = today) -> Eligible
        p_today = Payment.objects.create(
            contract=self.contract,
            month_number=2,
            due_date=self.today,
            expected_amount=Decimal("300.00"),
            paid_amount=Decimal("0.00"),
            status=Payment.Status.PENDING,
        )

        # 3. Overdue (due_date = today - 3 days) -> Eligible
        p_overdue = Payment.objects.create(
            contract=self.contract,
            month_number=3,
            due_date=self.today - timedelta(days=3),
            expected_amount=Decimal("300.00"),
            paid_amount=Decimal("0.00"),
            status=Payment.Status.OVERDUE,
        )

        # 4. Paid installment (due_date = today, paid_amount >= expected_amount)
        #    -> MUST NEVER NOTIFY
        p_paid = Payment.objects.create(
            contract=self.contract,
            month_number=4,
            due_date=self.today,
            expected_amount=Decimal("300.00"),
            paid_amount=Decimal("300.00"),
            status=Payment.Status.PAID,
        )

        # 5. Already notified today -> MUST NOT NOTIFY
        p_dedup = Payment.objects.create(
            contract=self.contract,
            month_number=5,
            due_date=self.today,
            expected_amount=Decimal("300.00"),
            paid_amount=Decimal("0.00"),
            status=Payment.Status.PENDING,
            last_notified_date=self.today,
        )

        notifs = collect_ijarachi_payment_notifications(today=self.today)
        notif_payment_ids = [n["payment_id"] for n in notifs]

        self.assertIn(p_7days.id, notif_payment_ids)
        self.assertIn(p_today.id, notif_payment_ids)
        self.assertIn(p_overdue.id, notif_payment_ids)
        self.assertNotIn(p_paid.id, notif_payment_ids, "Paid installment must NEVER be notified")
        self.assertNotIn(
            p_dedup.id,
            notif_payment_ids,
            "Already notified today installment must be deduplicated",
        )

        # Verify formatting
        fmt_7 = format_ijarachi_payment_notification(p_7days, self.today)
        self.assertEqual(fmt_7[0], "7days")
        self.assertIn("7 kun qoldi", fmt_7[1])

        fmt_today = format_ijarachi_payment_notification(p_today, self.today)
        self.assertEqual(fmt_today[0], "today")
        self.assertIn("bugun", fmt_today[1].lower())

        fmt_overdue = format_ijarachi_payment_notification(p_overdue, self.today)
        self.assertEqual(fmt_overdue[0], "overdue")
        self.assertIn("3 kunga kechikmoqda", fmt_overdue[1])


class SecurityRenterPhoneClaimTests(TestCase):
    """A phone typed in the web onboarding form is unverified and must never link a driver."""

    def setUp(self):
        self.arendator = User.objects.create_user(
            username="aren_phone_claim",
            telegram_id=888111000,
            role=User.RoleChoices.ARENDATOR,
            is_onboarded=True,
            phone="+998901112233",
            tenant_code="AR-PHN01",
            expires_at=timezone.now() + timedelta(days=30),
        )
        self.victim_driver = Driver.objects.create(
            owner=self.arendator, full_name="Victim Driver", phone="+998935554433"
        )
        car = Car.objects.create(owner=self.arendator, name="Cobalt", plate_number="01A111AA")
        self.contract = Contract.objects.create(
            owner=self.arendator,
            car=car,
            driver=self.victim_driver,
            car_price=Decimal("10000.00"),
            initial_payment=Decimal("0.00"),
            annual_percent=Decimal("0.00"),
            months_count=10,
            payment_day=5,
            principal_amount=Decimal("10000.00"),
            total_amount=Decimal("10000.00"),
            monthly_amount=Decimal("1000.00"),
            start_date=date.today(),
            is_active=True,
        )
        self.attacker = User.objects.create_user(username="attacker", telegram_id=666000111)
        self.client = APIClient()
        self.client.force_authenticate(user=self.attacker)

    def test_typed_phone_with_arendator_code_does_not_expose_victim_contract(self):
        res = self.client.post(
            "/api/v1/auth/complete-onboarding/",
            {"role": "ijarachi", "invite_code": "AR-PHN01", "phone_number": "+998935554433"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)

        self.attacker.refresh_from_db()
        self.client.force_authenticate(user=self.attacker)
        res = self.client.get("/api/v1/client/dashboard/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.json()["contracts"], [])
        self.victim_driver.refresh_from_db()
        self.assertIsNone(self.victim_driver.user_id)


class SubscriptionApprovalRaceTests(TestCase):
    def test_stale_request_object_cannot_grant_twice(self):
        from apps.users.models import SubscriptionRequest
        from apps.users.services import process_subscription_approval

        user = User.objects.create_user(
            username="race_aren",
            telegram_id=555000111,
            role=User.RoleChoices.ARENDATOR,
            phone="+998901234500",
        )
        req = SubscriptionRequest.objects.create(user=user, amount=100000)
        # Two handlers loaded the same pending request before either saved it.
        first = SubscriptionRequest.objects.get(pk=req.pk)
        second = SubscriptionRequest.objects.get(pk=req.pk)

        self.assertTrue(process_subscription_approval(first, "A"))
        user.refresh_from_db()
        expires_after_first = user.subscription_expires_at or user.expires_at

        self.assertFalse(process_subscription_approval(second, "B"))
        user.refresh_from_db()
        self.assertEqual(user.subscription_expires_at or user.expires_at, expires_after_first)


class RenterScheduleDateFormatTests(TestCase):
    def test_paid_at_is_iso_in_local_time(self):
        from apps.fleet.views import get_user_schedule_data

        aren = User.objects.create_user(
            username="aren_dates",
            telegram_id=880555001,
            role=User.RoleChoices.ARENDATOR,
            phone="+998901230001",
        )
        renter = User.objects.create_user(
            username="renter_dates",
            telegram_id=880555002,
            role=User.RoleChoices.IJARACHI,
            phone="+998901230002",
        )
        driver = Driver.objects.create(
            owner=aren, full_name="R", phone="+998901230002", user=renter
        )
        car = Car.objects.create(owner=aren, name="Nexia", plate_number="01D555DD")
        contract = Contract.objects.create(
            owner=aren,
            car=car,
            driver=driver,
            car_price=Decimal("1000.00"),
            initial_payment=Decimal("0.00"),
            annual_percent=Decimal("0.00"),
            months_count=1,
            payment_day=1,
            principal_amount=Decimal("1000.00"),
            total_amount=Decimal("1000.00"),
            monthly_amount=Decimal("1000.00"),
            start_date=date.today(),
            is_active=True,
        )
        # 22:30 UTC is already the next day in Tashkent (UTC+5)
        from datetime import datetime

        paid_at = datetime(2026, 12, 9, 22, 30, tzinfo=UTC)
        Payment.objects.create(
            contract=contract,
            month_number=1,
            due_date=date.today(),
            expected_amount=Decimal("1000.00"),
            paid_amount=Decimal("1000.00"),
            status=Payment.Status.PAID,
            paid_at=paid_at,
        )
        data = get_user_schedule_data(renter)
        value = data[0]["payments"][0]["paid_at"]
        self.assertTrue(value.startswith("2026-12-10T03:30"), value)


class InviteCodeHardeningTests(TestCase):
    """Second contracts can be linked; code checks need a Telegram account."""

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        exp = timezone.now() + timedelta(days=30)
        self.owner = User.objects.create_user(
            username="code_owner",
            role=User.RoleChoices.ARENDATOR,
            telegram_id=8101,
            expires_at=exp,
            cars_limit=10,
            full_name="Kod Egasi",
            phone="+998900000001",
            is_onboarded=True,
            is_registered=True,
        )
        self.other_owner = User.objects.create_user(
            username="code_owner2",
            role=User.RoleChoices.ARENDATOR,
            telegram_id=8102,
            expires_at=exp,
            cars_limit=10,
        )

    def _contract(self, owner, plate, phone="+998901112233"):
        driver = Driver.objects.create(owner=owner, full_name="Ali Valiyev", phone=phone)
        return create_contract_service(
            owner=owner,
            car_name="Cobalt",
            plate_number=plate,
            driver=driver,
            car_price=Decimal(1000),
            initial_payment=Decimal(0),
            months_count=10,
            payment_day=5,
            start_date=timezone.localdate(),
            annual_percent=Decimal(0),
        )

    def _renter_with(self, contract, tg=8201):
        renter = User.objects.create_user(username=f"renter{tg}", telegram_id=tg)
        api = APIClient()
        api.force_authenticate(renter)
        res = api.post(
            "/api/v1/auth/complete-onboarding/",
            {
                "role": "ijarachi",
                "phone_number": "+998901112233",
                "invite_code": contract.invite_code,
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)
        renter.refresh_from_db()
        api.force_authenticate(renter)
        return renter, api

    def _plates(self, api):
        res = api.get("/api/v1/client/dashboard/")
        return sorted(c["plate_number"] for c in res.json()["contracts"])

    def test_bot_code_links_contract_at_another_arendator(self):
        from types import SimpleNamespace

        from apps.bot.handlers import match_and_register_user_driver

        renter, api = self._renter_with(self._contract(self.owner, "01A111AA"))
        second = self._contract(self.other_owner, "01B222BB")
        user, _ = match_and_register_user_driver.func(
            SimpleNamespace(id=renter.telegram_id, first_name="Ali", last_name="", username=None),
            "+998901112233",
            self.other_owner.id,
            target_contract_id=second.id,
            invite_code=second.invite_code,
        )
        self.assertEqual(user.pk, renter.pk)
        self.assertEqual(self._plates(api), ["01A111AA", "01B222BB"])

    def test_new_contract_for_same_phone_reaches_linked_renter(self):
        _renter, api = self._renter_with(self._contract(self.owner, "01A111AA"))
        owner_api = APIClient()
        owner_api.force_authenticate(self.owner)
        res = owner_api.post(
            "/api/v1/contracts/",
            {
                "car_name": "Nexia",
                "plate_number": "01C333CC",
                "driver_full_name": "Ali Valiyev",
                "driver_phone": "+998 90 111 22 33",
                "car_price": "800",
                "initial_payment": "0",
                "annual_percent": "0",
                "months_count": 8,
                "payment_day": 5,
                "start_date": str(timezone.localdate()),
            },
            format="json",
        )
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(self._plates(api), ["01A111AA", "01C333CC"])

    def test_verify_code_needs_telegram_account(self):
        contract = self._contract(self.owner, "01A111AA")
        res = APIClient().post("/api/v1/auth/verify-code/", {"code": contract.invite_code})
        self.assertIn(res.status_code, (401, 403))

    def test_verify_code_hides_details_and_counts_failures(self):
        contract = self._contract(self.owner, "01A111AA")
        api = APIClient()
        api.force_authenticate(User.objects.create_user(username="prober", telegram_id=8301))

        ok = api.post("/api/v1/auth/verify-code/", {"code": contract.invite_code}).json()
        self.assertTrue(ok["valid"])
        self.assertNotIn("driver_name", ok)

        from apps.users.throttling import CODE_FAILURE_LIMIT, register_code_failure

        for _ in range(CODE_FAILURE_LIMIT):
            register_code_failure(8301)
        res = api.post("/api/v1/auth/verify-code/", {"code": contract.invite_code})
        self.assertEqual(res.status_code, 429)

    def test_verify_code_rejects_contract_taken_by_another_account(self):
        contract = self._contract(self.owner, "01A111AA")
        self._renter_with(contract)
        api = APIClient()
        api.force_authenticate(User.objects.create_user(username="late", telegram_id=8302))
        res = api.post("/api/v1/auth/verify-code/", {"code": contract.invite_code})
        self.assertEqual(res.status_code, 400)
        self.assertNotIn("car_name", res.json())

    def test_new_arendator_gets_six_char_code(self):
        self.assertRegex(self.owner.tenant_code, r"^AR-[A-Z0-9]{6}$")
