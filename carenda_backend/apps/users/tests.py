import hashlib
import hmac
import json
import urllib.parse
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.fleet.models import Car
from apps.users.models import SubscriptionSettings, User, UserSetting
from apps.users.serializers import UserMeSerializer


def make_tg_init_data(
    user_dict: dict,
    bot_token: str = getattr(settings, "TELEGRAM_BOT_TOKEN", "dev_bot_token_123456"),
    auth_date: int | None = None,
) -> str:
    from django.utils import timezone

    if auth_date is None:
        auth_date = int(timezone.now().timestamp())
    user_json = json.dumps(user_dict, separators=(",", ":"))
    params = [
        ("auth_date", str(auth_date)),
        ("query_id", "AAG_test_query_id"),
        ("user", user_json),
    ]
    params.sort(key=lambda x: x[0])
    data_check_string = "\n".join(f"{k}={v}" for k, v in params)

    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    hash_val = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

    return (
        f"auth_date={auth_date}&hash={hash_val}&query_id=AAG_test_query_id"
        f"&user={urllib.parse.quote(user_json)}"
    )


class UserModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="arendator1",
            email="arendator1@carenda.uz",
            password="securepassword123",
            full_name="Alisher Navoiy",
            phone="+998901234567",
            telegram_id=123456789,
            role=User.RoleChoices.ARENDATOR,
            plan=User.Plan.FREE,
            cars_limit=2,
            expires_at=timezone.now() + timedelta(days=14),
        )

    def test_user_creation_and_str(self):
        self.assertIn("Alisher Navoiy", str(self.user))
        self.assertEqual(self.user.telegram_id, 123456789)
        self.assertEqual(self.user.role, User.RoleChoices.ARENDATOR)
        self.assertEqual(self.user.plan, "free")
        self.assertEqual(self.user.cars_limit, 2)
        self.assertTrue(self.user.is_owner)
        self.assertTrue(self.user.is_arendator)
        self.assertFalse(self.user.is_user)
        self.assertFalse(self.user.is_superadmin)

    def test_subscription_active_property(self):
        self.assertTrue(self.user.is_subscription_active)

        self.user.is_active = False
        self.assertFalse(self.user.is_subscription_active)
        self.user.is_active = True

        self.user.expires_at = timezone.now() - timedelta(days=1)
        self.assertFalse(self.user.is_subscription_active)

        self.user.expires_at = None
        self.assertFalse(self.user.is_subscription_active)

    def test_can_add_car_property(self):
        self.assertTrue(self.user.can_add_car)

        Car.objects.create(
            owner=self.user,
            name="Chevrolet Cobalt",
            plate_number="01A111AA",
        )
        self.assertEqual(self.user.cars.count(), 1)
        self.assertTrue(self.user.can_add_car)

        Car.objects.create(
            owner=self.user,
            name="Chevrolet Gentra",
            plate_number="01B222BB",
        )
        self.assertEqual(self.user.cars.count(), 2)
        self.assertFalse(self.user.can_add_car)

        self.user.cars_limit = 5
        self.user.expires_at = timezone.now() - timedelta(days=1)
        self.assertFalse(self.user.can_add_car)

    def test_owner_tenant_code_auto_generation(self):
        self.assertIsNotNone(self.user.tenant_code)
        self.assertTrue(self.user.tenant_code.startswith("AR-"))
        self.assertRegex(self.user.tenant_code, r"^AR-[A-Z0-9]{6}$")

    def test_user_driver_role_properties(self):
        user_driver = User.objects.create_user(
            username="driver_user",
            full_name="Haydovchi Bobur",
            role=User.RoleChoices.USER,
            parent_owner=self.user,
            phone="+998901112233",
            is_registered=True,
        )
        self.assertTrue(user_driver.is_user)
        self.assertFalse(user_driver.is_owner)
        self.assertEqual(user_driver.tenant_owner, self.user)
        self.assertTrue(user_driver.is_registered)


class UserSettingModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="arendator2",
            email="arendator2@carenda.uz",
            password="securepassword123",
        )

    def test_user_setting_creation(self):
        setting = UserSetting.objects.create(
            owner=self.user,
            default_annual_percent=Decimal("24.00"),
        )
        self.assertEqual(setting.owner, self.user)
        self.assertEqual(setting.default_annual_percent, Decimal("24.00"))
        self.assertIn("Settings for", str(setting))


class TelegramAuthenticationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_real_telegram_hmac_auth_auto_registration(self):
        init_data = make_tg_init_data(
            {"id": 777888999, "first_name": "Sardor", "username": "sardor_tg"}
        )
        response = self.client.get("/api/v1/me/", HTTP_AUTHORIZATION=f"tma {init_data}")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["telegram_id"], 777888999)
        self.assertEqual(data["full_name"], "Sardor")
        self.assertEqual(data["role"], "arendator")
        self.assertEqual(data["plan"], "free")

        # Verify User and UserSetting created in DB
        user = User.objects.get(telegram_id=777888999)
        self.assertEqual(user.role, User.RoleChoices.ARENDATOR)
        self.assertTrue(UserSetting.objects.filter(owner=user).exists())

    def test_real_telegram_hmac_auth_preserves_existing_user_role(self):
        owner = User.objects.create_user(
            username="big_arendator",
            role=User.RoleChoices.ARENDATOR,
        )
        User.objects.create_user(
            username="user_nodir",
            telegram_id=666777888,
            full_name="Nodir Haydovchi",
            role=User.RoleChoices.USER,
            parent_owner=owner,
        )

        init_data = make_tg_init_data(
            {"id": 666777888, "first_name": "Nodir", "username": "user_nodir"}
        )
        response = self.client.get("/api/v1/me/", HTTP_AUTHORIZATION=f"tma {init_data}")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["role"], "user")
        self.assertEqual(data["parent_owner"], owner.id)

    def test_real_telegram_hmac_auth_tampered_signature_fails(self):
        init_data = make_tg_init_data({"id": 555666777, "first_name": "Fake"})
        tampered = init_data.replace("hash=", "hash=deadbeef")
        response = self.client.get("/api/v1/me/", HTTP_AUTHORIZATION=f"tma {tampered}")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    @override_settings(DEBUG=True, DEV_AUTH_ENABLED=True)
    def test_dev_fallback_auth(self):
        response = self.client.get("/api/v1/me/", HTTP_AUTHORIZATION="tma dev")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["telegram_id"], 999999999)
        self.assertEqual(data["username"], "demo_arendator")
        self.assertEqual(data["role"], "arendator")
        self.assertEqual(data["cars_limit"], 10)

    @override_settings(DEBUG=True, DEV_AUTH_ENABLED=True, SUPERADMIN_TELEGRAM_IDS=[424242])
    def test_dev_header_cannot_impersonate_superadmin(self):
        response = self.client.get("/api/v1/me/", HTTP_X_DEV_TELEGRAM_ID="424242")
        self.assertIn(
            response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)
        )

    @override_settings(DEBUG=True, DEV_AUTH_ENABLED=True)
    def test_dev_header_cannot_impersonate_real_user(self):
        User.objects.create_user(username="real_owner", telegram_id=5550001)
        response = self.client.get("/api/v1/me/", HTTP_X_DEV_TELEGRAM_ID="5550001")
        self.assertIn(
            response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)
        )

    @override_settings(DEBUG=True, DEV_AUTH_ENABLED=True)
    def test_dev_auth_refused_through_cloudflare_tunnel(self):
        response = self.client.get(
            "/api/v1/me/", HTTP_AUTHORIZATION="tma dev", HTTP_CF_CONNECTING_IP="203.0.113.5"
        )
        self.assertIn(
            response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)
        )

    @override_settings(DEBUG=True, DEV_AUTH_ENABLED=False)
    def test_dev_auth_can_be_switched_off(self):
        response = self.client.get("/api/v1/me/", HTTP_AUTHORIZATION="tma dev")
        self.assertIn(
            response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)
        )


class UserMeAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(
            username="me_user",
            full_name="Baxrom Aliyev",
            phone="+998901110022",
            telegram_id=888111222,
            role=User.RoleChoices.ARENDATOR,
            cars_limit=5,
            expires_at=timezone.now() + timedelta(days=30),
        )
        UserSetting.objects.create(
            owner=self.owner,
            default_annual_percent=Decimal("20.00"),
        )

    def test_get_me(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.get("/api/v1/me/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["full_name"], "Baxrom Aliyev")
        self.assertEqual(data["username"], "me_user")
        self.assertEqual(data["telegram_id"], 888111222)
        self.assertEqual(data["role"], "arendator")
        self.assertEqual(data["default_annual_percent"], "20.00")
        self.assertEqual(data["cars_count"], 0)

    def test_patch_me_owner_can_update_annual_percent(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.patch(
            "/api/v1/me/",
            {
                "full_name": "Baxrom G'. Aliyev",
                "phone": "+998909998877",
                "default_annual_percent": "25.00",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["full_name"], "Baxrom G'. Aliyev")
        # Phone must remain unchanged (read-only for security)
        self.assertEqual(data["phone"], "+998901110022")
        self.assertEqual(data["default_annual_percent"], "25.00")

        self.owner.refresh_from_db()
        self.assertEqual(self.owner.full_name, "Baxrom G'. Aliyev")
        self.assertEqual(self.owner.phone, "+998901110022")
        self.assertEqual(self.owner.settings.default_annual_percent, Decimal("25.00"))

    def test_patch_me_user_driver_forbidden_from_updating_annual_percent(self):
        driver_user = User.objects.create_user(
            username="driver_dilshod",
            role=User.RoleChoices.USER,
            parent_owner=self.owner,
        )
        self.client.force_authenticate(user=driver_user)

        # Attempt to modify default_annual_percent as user driver
        response = self.client.patch(
            "/api/v1/me/",
            {"default_annual_percent": "35.00"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("error", response.json())

        # But user driver CAN update their own name (phone remains protected)
        response_ok = self.client.patch(
            "/api/v1/me/",
            {"full_name": "Dilshod Haydovchi", "phone": "+998931112233"},
            format="json",
        )
        self.assertEqual(response_ok.status_code, status.HTTP_200_OK)
        driver_user.refresh_from_db()
        self.assertEqual(driver_user.full_name, "Dilshod Haydovchi")
        self.assertEqual(driver_user.phone, "")


class SubscriptionFlowTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="owner_sub_test",
            role=User.RoleChoices.ARENDATOR,
            plan=User.Plan.FREE,
            cars_limit=2,
            full_name="Test Arendator",
            phone="+998901234567",
            telegram_id=99887711,
            expires_at=timezone.now() + timedelta(days=5),
        )
        self.superadmin = User.objects.create_user(
            username="superadmin_test",
            role=User.RoleChoices.SUPERADMIN,
            is_superuser=True,
            is_staff=True,
            full_name="Super Admin",
            telegram_id=88776655,
        )
        self.client_owner = APIClient()
        self.client_owner.force_authenticate(user=self.owner)

        self.client_super = APIClient()
        self.client_super.force_authenticate(user=self.superadmin)

    def test_payment_settings_get(self):
        res = self.client_owner.get("/api/v1/subscriptions/payment-settings/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertIn("standard_plan_price", data)
        self.assertNotIn("pro_plan_price", data)
        self.assertIn("card_number", data)

    def test_payment_settings_patch_restricted_to_superadmin(self):
        # Regular owner should be forbidden
        res = self.client_owner.patch(
            "/api/v1/subscriptions/payment-settings/",
            {"standard_plan_price": 130000},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        # Superadmin succeeds
        res_ok = self.client_super.patch(
            "/api/v1/subscriptions/payment-settings/",
            {
                "standard_plan_price": 150000,
                "paynet_url": "https://paynet.uz/p2p/test",
                "card_number": "8600123412341234",
                "card_holder": "ALISHER N.",
            },
            format="json",
        )
        self.assertEqual(res_ok.status_code, status.HTTP_200_OK)
        data = res_ok.json()
        self.assertEqual(data["standard_plan_price"], 150000)
        self.assertEqual(data["paynet_url"], "https://paynet.uz/p2p/test")
        self.assertEqual(data["card_number"], "8600123412341234")

    def test_create_subscription_request_and_duplicate_prevention(self):
        # 1. Create first pending request
        res = self.client_owner.post(
            "/api/v1/subscriptions/request/",
            {"plan_type": "pro", "amount": 1, "note": "To'lov qilindi"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.json()
        # Only Standart can be bought, always at the configured price
        self.assertEqual(data["plan_type"], "standard")
        self.assertEqual(data["amount"], SubscriptionSettings.get_settings().standart_price)
        self.assertEqual(data["status"], "pending")

        # 2. Second request while first is pending must fail with 400
        res_dup = self.client_owner.post(
            "/api/v1/subscriptions/request/",
            {"plan_type": "pro"},
            format="json",
        )
        self.assertEqual(res_dup.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("allaqachon ko'rib chiqilayotgan", res_dup.json()["detail"])

    def test_subscription_approval_service(self):
        from apps.users.models import SubscriptionRequest
        from apps.users.services import process_subscription_approval

        sub_req = SubscriptionRequest.objects.create(
            user=self.owner,
            plan_type="standard",
            amount=250000,
            status=SubscriptionRequest.Status.PENDING,
        )
        old_expiry = self.owner.expires_at

        # Process approval
        success = process_subscription_approval(sub_req, reviewer_label="@admin")
        self.assertTrue(success)

        sub_req.refresh_from_db()
        self.assertEqual(sub_req.status, SubscriptionRequest.Status.APPROVED)

        self.owner.refresh_from_db()
        self.assertEqual(self.owner.plan, "standard")
        self.assertEqual(self.owner.cars_limit, 9999)
        self.assertGreater(self.owner.expires_at, old_expiry)
        # Should be roughly 30 days added
        diff_days = (self.owner.expires_at - old_expiry).days
        self.assertEqual(diff_days, 30)

    def test_subscription_rejection_service(self):
        from apps.users.models import SubscriptionRequest
        from apps.users.services import process_subscription_rejection

        sub_req = SubscriptionRequest.objects.create(
            user=self.owner,
            plan_type="standard",
            amount=120000,
            status=SubscriptionRequest.Status.PENDING,
        )

        success = process_subscription_rejection(
            sub_req, reviewer_label="@admin", reason="Chek topilmadi"
        )
        self.assertTrue(success)

        sub_req.refresh_from_db()
        self.assertEqual(sub_req.status, SubscriptionRequest.Status.REJECTED)
        self.assertIn("Rad etdi", sub_req.admin_note)

    def test_two_tier_free_limits_and_403_contract_creation(self):
        from apps.fleet.models import Car, Driver

        # Newly registered owner defaults to Free tier with 60 days duration and limit 3
        new_user = User.objects.create_user(
            username="new_free_owner",
            role=User.RoleChoices.ARENDATOR,
        )
        self.assertEqual(new_user.plan, "free")
        self.assertIsNotNone(new_user.trial_ends_at)
        self.assertEqual(new_user.cars_limit, 3)

        self.owner.plan = "free"
        self.owner.cars_limit = 3
        self.owner.save()

        driver = Driver.objects.create(
            owner=self.owner,
            full_name="Haydovchi Sinov",
            phone="+998901234567",
        )

        # Create 3 contracts (allowed)
        for i in range(1, 4):
            car = Car.objects.create(
                owner=self.owner,
                name=f"Mashina {i}",
                plate_number=f"01A00{i}AA",
                status=Car.Status.AVAILABLE,
            )
            res = self.client_owner.post(
                "/api/v1/contracts/",
                {
                    "car_id": car.id,
                    "driver_id": driver.id,
                    "car_price": "10000.00",
                    "initial_payment": "1000.00",
                    "months_count": 12,
                    "payment_day": 5,
                    "start_date": "2026-03-01",
                },
                format="json",
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # 4th contract must be blocked with 403 Forbidden
        car4 = Car.objects.create(
            owner=self.owner,
            name="Mashina 4",
            plate_number="01A004AA",
            status=Car.Status.AVAILABLE,
        )
        res4 = self.client_owner.post(
            "/api/v1/contracts/",
            {
                "car_id": car4.id,
                "driver_id": driver.id,
                "car_price": "10000.00",
                "initial_payment": "1000.00",
                "months_count": 12,
                "payment_day": 5,
                "start_date": "2026-03-01",
            },
            format="json",
        )
        self.assertEqual(res4.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(res4.json().get("code"), "subscription_limit_reached")
        self.assertIn("Free tarif limiti tugadi", res4.json().get("detail", ""))

    def test_account_freezing_blocks_contract_creation(self):
        self.owner.is_frozen = True
        self.owner.save()

        res = self.client_owner.post(
            "/api/v1/contracts/",
            {
                "car_name": "Spark",
                "plate_number": "01F777FF",
                "driver_full_name": "Test Driver",
                "driver_phone": "+998901112233",
                "car_price": "10000.00",
                "months_count": 12,
                "payment_day": 5,
                "start_date": "2026-03-01",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("muzlatilgan", res.json().get("detail", ""))

    def test_subscription_settings_and_status_endpoints(self):
        # GET /api/subscriptions/settings/
        res_settings = self.client_owner.get("/api/v1/subscriptions/settings/")
        self.assertEqual(res_settings.status_code, status.HTTP_200_OK)
        s_data = res_settings.json()
        self.assertIn("standart_price", s_data)
        self.assertIn("free_max_contracts", s_data)
        self.assertEqual(s_data["free_max_contracts"], 3)

        # GET /api/subscriptions/status/
        res_status = self.client_owner.get("/api/v1/subscriptions/status/")
        self.assertEqual(res_status.status_code, status.HTTP_200_OK)
        stat_data = res_status.json()
        self.assertEqual(stat_data["plan"], "free")
        self.assertIn("remaining_days", stat_data)
        self.assertIn("active_contracts_count", stat_data)


class AuthOnboardingRBACFlowTests(TestCase):
    def setUp(self):
        from apps.fleet.models import Car, Contract, Driver

        self.arendator = User.objects.create_user(
            username="test_arendator_rbac",
            full_name="Arendator Aka",
            phone="+998901112233",
            phone_number="+998901112233",
            role=User.RoleChoices.ARENDATOR,
            is_registered=True,
            is_onboarded=True,
        )
        self.car = Car.objects.create(
            owner=self.arendator,
            name="Chevrolet Cobalt",
            plate_number="01A999AA",
            default_price=Decimal("12000.00"),
        )
        self.driver = Driver.objects.create(
            owner=self.arendator,
            full_name="Haydovchi Botir",
            phone="+998912223344",
        )
        self.contract = Contract.objects.create(
            owner=self.arendator,
            car=self.car,
            driver=self.driver,
            car_price=Decimal("12000.00"),
            initial_payment=Decimal("2000.00"),
            annual_percent=Decimal("20.00"),
            months_count=12,
            payment_day=15,
            start_date="2026-03-01",
        )
        self.raw_user = User.objects.create_user(
            username="tg_newbie_123",
            telegram_id=987654321,
            is_registered=False,
            is_onboarded=False,
        )
        self.client_raw = APIClient()
        self.client_raw.force_authenticate(user=self.raw_user)

        self.client_arendator = APIClient()
        self.client_arendator.force_authenticate(user=self.arendator)

    def test_verify_code_invalid_returns_exact_uzbek_message(self):
        res = self.client_raw.post(
            "/api/v1/auth/verify-code/",
            {"code": "INVALID_XYZ"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        data = res.json()
        self.assertFalse(data.get("valid"))
        self.assertEqual(
            data.get("detail"),
            "Kiritilgan maxsus kod xato! Iltimos, arendatoringizdan to'g'ri kodni so'rang.",
        )

    def test_verify_code_with_contract_and_arendator_codes(self):
        # 1. Verify contract invite code
        res_contract = self.client_raw.post(
            "/api/v1/auth/verify-code/",
            {"code": self.contract.invite_code},
            format="json",
        )
        self.assertEqual(res_contract.status_code, status.HTTP_200_OK)
        c_data = res_contract.json()
        self.assertTrue(c_data["valid"])
        self.assertEqual(c_data["type"], "contract")
        self.assertEqual(c_data["car_name"], "Chevrolet Cobalt")
        self.assertEqual(c_data["plate_number"], "01A999AA")

        # 2. Verify Arendator tenant/invite code
        res_arendator = self.client_raw.post(
            "/api/v1/auth/verify-code/",
            {"code": self.arendator.tenant_code},
            format="json",
        )
        self.assertEqual(res_arendator.status_code, status.HTTP_200_OK)
        a_data = res_arendator.json()
        self.assertTrue(a_data["valid"])
        self.assertEqual(a_data["type"], "arendator")
        self.assertEqual(a_data["arendator_name"], "Arendator Aka")

    def test_complete_onboarding_arendator(self):
        res = self.client_raw.post(
            "/api/v1/auth/complete-onboarding/",
            {
                "role": "arendator",
                "phone_number": "+998909876543",
                "full_name": "Yangi Arendator",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertEqual(data["role"], "arendator")
        self.assertTrue(data["is_onboarded"])
        self.assertIn("987 65 43", data["phone_number"])

        self.raw_user.refresh_from_db()
        self.assertTrue(self.raw_user.is_onboarded)
        self.assertEqual(self.raw_user.role, User.RoleChoices.ARENDATOR)
        self.assertTrue(bool(self.raw_user.tenant_code))

    def test_complete_onboarding_ijarachi_links_contract_and_driver(self):
        res = self.client_raw.post(
            "/api/v1/auth/complete-onboarding/",
            {
                "role": "ijarachi",
                "phone_number": "+998912223344",
                "invite_code": self.contract.invite_code,
                "full_name": "Haydovchi Botirjon",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertEqual(data["role"], "ijarachi")
        self.assertTrue(data["is_onboarded"])

        self.raw_user.refresh_from_db()
        self.assertEqual(self.raw_user.role, User.RoleChoices.IJARACHI)
        self.assertEqual(self.raw_user.linked_arendator, self.arendator)

        # Check driver linked
        self.driver.refresh_from_db()
        self.assertEqual(self.driver.user, self.raw_user)

    def _onboard_ijarachi(self, client, code, **extra):
        payload = {"role": "ijarachi", "phone_number": "+998935556677", "invite_code": code}
        payload.update(extra)
        return client.post("/api/v1/auth/complete-onboarding/", payload, format="json")

    def _new_raw_client(self, telegram_id):
        user = User.objects.create_user(
            username=f"raw_{telegram_id}",
            telegram_id=telegram_id,
            is_registered=False,
            is_onboarded=False,
        )
        client = APIClient()
        client.force_authenticate(user=user)
        return user, client

    def test_contract_code_cannot_take_over_already_linked_driver(self):
        self.assertEqual(
            self._onboard_ijarachi(self.client_raw, self.contract.invite_code).status_code, 200
        )

        attacker, attacker_client = self._new_raw_client(111222333)
        res = self._onboard_ijarachi(attacker_client, self.contract.invite_code)

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("boshqa Telegram akkauntga", res.json()["detail"])
        self.driver.refresh_from_db()
        self.assertEqual(self.driver.user, self.raw_user)
        attacker.refresh_from_db()
        self.assertFalse(attacker.is_onboarded)

    def test_arendator_code_does_not_link_driver_by_typed_name_or_phone(self):
        res = self._onboard_ijarachi(
            self.client_raw,
            self.arendator.tenant_code,
            phone_number="+998912223344",
            full_name="Haydovchi Botir",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.driver.refresh_from_db()
        self.assertIsNone(self.driver.user)

    def test_invite_code_guessing_is_locked_after_repeated_failures(self):
        from django.core.cache import cache

        from apps.users.throttling import CODE_FAILURE_LIMIT

        self.addCleanup(cache.clear)
        for _ in range(CODE_FAILURE_LIMIT):
            self.assertEqual(self._onboard_ijarachi(self.client_raw, "CRWRONG1").status_code, 400)

        res = self._onboard_ijarachi(self.client_raw, self.contract.invite_code)
        self.assertEqual(res.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.driver.refresh_from_db()
        self.assertIsNone(self.driver.user)

    def test_new_codes_are_longer(self):
        from apps.fleet.models import generate_contract_invite_code
        from apps.users.models import generate_unique_tenant_code

        self.assertRegex(generate_contract_invite_code(), r"^CR[A-Z0-9]{6}$")
        self.assertRegex(generate_unique_tenant_code(), r"^AR-[A-Z0-9]{6}$")

    def test_strict_rbac_ijarachi_cannot_access_arendator_endpoints(self):
        # Onboard as Ijarachi
        self.client_raw.post(
            "/api/v1/auth/complete-onboarding/",
            {
                "role": "ijarachi",
                "phone_number": "+998912223344",
                "invite_code": self.contract.invite_code,
            },
            format="json",
        )

        # 1. Accessing Arendator Dashboard must return 403 Forbidden
        res_dash = self.client_raw.get("/api/v1/dashboard/")
        self.assertEqual(res_dash.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Accessing Contracts CRUD must return 403 Forbidden
        res_contracts = self.client_raw.get("/api/v1/contracts/")
        self.assertEqual(res_contracts.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Accessing Client Portal /api/client/my-contracts/ must return 200 OK
        res_client = self.client_raw.get("/api/v1/client/my-contracts/")
        self.assertEqual(res_client.status_code, status.HTTP_200_OK)
        client_data = res_client.json()
        self.assertEqual(len(client_data), 1)
        self.assertEqual(client_data[0]["car_name"], "Chevrolet Cobalt")

        # 4. Arendator accessing /api/client/my-contracts/ must return 403 Forbidden
        res_arendator_client = self.client_arendator.get("/api/v1/client/my-contracts/")
        self.assertEqual(res_arendator_client.status_code, status.HTTP_403_FORBIDDEN)

    def test_client_dashboard_and_excel_export(self):
        # Onboard as Ijarachi
        self.client_raw.post(
            "/api/v1/auth/complete-onboarding/",
            {
                "role": "ijarachi",
                "phone_number": "+998912223344",
                "invite_code": self.contract.invite_code,
            },
            format="json",
        )

        # GET /api/v1/client/dashboard/
        res_dash = self.client_raw.get("/api/v1/client/dashboard/")
        self.assertEqual(res_dash.status_code, status.HTTP_200_OK)
        data = res_dash.json()
        self.assertIn("client", data)
        self.assertIn("contracts", data)
        self.assertIn("summary", data)
        self.assertEqual(len(data["contracts"]), 1)
        self.assertEqual(data["contracts"][0]["car_name"], "Chevrolet Cobalt")

        # Arendator calling /api/v1/client/dashboard/ must return 403 Forbidden
        res_aren_dash = self.client_arendator.get("/api/v1/client/dashboard/")
        self.assertEqual(res_aren_dash.status_code, status.HTTP_403_FORBIDDEN)

        # Client exporting their contract excel
        res_excel = self.client_raw.get(
            f"/api/v1/client/contracts/{self.contract.id}/export/excel/"
        )
        self.assertEqual(res_excel.status_code, status.HTTP_200_OK)
        self.assertEqual(
            res_excel.get("Content-Type"),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def test_telegram_auth_duplicate_username_collision_safe(self):

        # Existing user already holds username="XushboqovG"
        User.objects.create_user(
            username="XushboqovG",
            telegram_id=13187025601,
            role=User.RoleChoices.ARENDATOR,
        )

        # New Telegram user with different telegram_id=1318702560 ALSO has username="XushboqovG"
        init_data = make_tg_init_data(
            {
                "id": 1318702560,
                "first_name": "G'AYRATJON",
                "last_name": "",
                "username": "XushboqovG",
            }
        )

        client = APIClient()
        res = client.get(
            "/api/v1/bootstrap/",
            HTTP_AUTHORIZATION=f"tma {init_data}",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        new_user = User.objects.get(telegram_id=1318702560)
        self.assertNotEqual(new_user.username, "XushboqovG")
        self.assertEqual(new_user.username, "XushboqovG_1318702560")


@override_settings(SUPERADMIN_TELEGRAM_IDS=[777000111])
class SuperadminDashboardAPITests(TestCase):
    def setUp(self):
        from datetime import timedelta

        from django.utils import timezone

        self.now = timezone.now()
        self.superadmin_tg_id = 777000111
        self.superadmin = User.objects.create_user(
            username="super_owner",
            full_name="Platform Superadmin",
            telegram_id=self.superadmin_tg_id,
            phone="+998901000001",
            role=User.RoleChoices.ARENDATOR,
            is_superuser=True,
            is_staff=True,
            is_onboarded=True,
        )
        self.free_arendator = User.objects.create_user(
            username="free_lessor",
            full_name="Free Lessor",
            telegram_id=777000222,
            phone="+998902220001",
            role=User.RoleChoices.ARENDATOR,
            plan=User.Plan.FREE,
            trial_ends_at=self.now + timedelta(days=30),
            expires_at=self.now + timedelta(days=30),
            is_onboarded=True,
        )
        self.expired_arendator = User.objects.create_user(
            username="expired_lessor",
            full_name="Expired Lessor",
            telegram_id=777000333,
            phone="+998903330001",
            role=User.RoleChoices.ARENDATOR,
            plan=User.Plan.FREE,
            trial_ends_at=self.now - timedelta(days=5),
            expires_at=self.now - timedelta(days=5),
            is_onboarded=True,
        )
        self.ijarachi = User.objects.create_user(
            username="ijarachi_client",
            full_name="Client User",
            telegram_id=777000444,
            phone="+998904440001",
            role=User.RoleChoices.IJARACHI,
            linked_arendator=self.free_arendator,
            is_onboarded=True,
        )

        self.client_super = APIClient()
        self.client_super.force_authenticate(user=self.superadmin)
        self.client_free = APIClient()
        self.client_free.force_authenticate(user=self.free_arendator)
        self.client_ijarachi = APIClient()
        self.client_ijarachi.force_authenticate(user=self.ijarachi)

    def test_superadmin_permissions_strict_403_for_others(self):
        for api_client in (self.client_free, self.client_ijarachi):
            self.assertEqual(api_client.get("/api/v1/superadmin/arendators/").status_code, 403)
            self.assertEqual(api_client.get("/api/v1/superadmin/settings/").status_code, 403)
            self.assertEqual(api_client.get("/api/v1/superadmin/requests/").status_code, 403)
            self.assertEqual(
                api_client.post(
                    f"/api/v1/superadmin/arendators/{self.free_arendator.id}/toggle-freeze/"
                ).status_code,
                403,
            )

        self.assertEqual(self.client_super.get("/api/v1/superadmin/arendators/").status_code, 200)
        self.assertEqual(self.client_super.get("/api/v1/superadmin/settings/").status_code, 200)

    def test_superadmin_auto_recognition_via_env_and_auth_telegram(self):
        from django.test import override_settings

        new_super_tg_id = 555666777
        init_data = make_tg_init_data(
            {
                "id": new_super_tg_id,
                "first_name": "Boss",
                "last_name": "Admin",
                "username": "boss_carenda",
            }
        )

        anon = APIClient()
        with override_settings(SUPERADMIN_TELEGRAM_IDS=[new_super_tg_id]):
            res = anon.post(
                "/api/v1/auth/telegram/",
                {"initData": init_data},
                HTTP_AUTHORIZATION=f"tma {init_data}",
                format="json",
            )
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertTrue(data["is_superuser"])
            self.assertTrue(data["is_superadmin"])
            db_u = User.objects.get(telegram_id=new_super_tg_id)
            self.assertTrue(db_u.is_superuser)
            self.assertTrue(db_u.is_staff)

    def test_kpi_filters_toggle_freeze_and_grant_subscription(self):
        res = self.client_super.get("/api/v1/superadmin/arendators/").json()
        self.assertEqual(res["kpi"]["total"], 3)
        self.assertEqual(res["kpi"]["expired"], 1)

        # Filter expired only
        res_exp = self.client_super.get("/api/v1/superadmin/arendators/?filter=expired").json()
        self.assertEqual(len(res_exp["arendators"]), 1)
        self.assertEqual(res_exp["arendators"][0]["id"], self.expired_arendator.id)

        # Freeze free_arendator
        res_freeze = self.client_super.post(
            f"/api/v1/superadmin/arendators/{self.free_arendator.id}/toggle-freeze/"
        )
        self.assertEqual(res_freeze.status_code, 200)
        self.free_arendator.refresh_from_db()
        self.assertTrue(self.free_arendator.is_frozen)

        # Frozen arendator is blocked from creating cars or contracts (403)
        res_create_car = self.client_free.post(
            "/api/v1/cars/",
            {"name": "Blocked Car", "plate_number": "01Z001ZZ"},
            format="json",
        )
        self.assertEqual(res_create_car.status_code, 403)

        # Grant Standart (+30 days) unfreezes and enables unlimited access
        res_grant = self.client_super.post(
            f"/api/v1/superadmin/arendators/{self.free_arendator.id}/grant-subscription/",
            {"days": 30},
            format="json",
        )
        self.assertEqual(res_grant.status_code, 200)
        self.free_arendator.refresh_from_db()
        self.assertFalse(self.free_arendator.is_frozen)
        self.assertEqual(self.free_arendator.plan, User.Plan.STANDARD)
        self.assertTrue(self.free_arendator.is_subscription_active)

    def test_superadmin_settings_and_requests_approve_reject(self):
        from apps.users.models import SubscriptionRequest

        # Update pricing & Paynet settings
        res_patch = self.client_super.patch(
            "/api/v1/superadmin/settings/",
            {
                "standart_price": 220000,
                "free_duration_days": 45,
                "free_max_contracts": 5,
                "card_number": "8600 1111 2222 3333",
                "card_holder": "GAYRATJON X",
            },
            format="json",
        )
        self.assertEqual(res_patch.status_code, 200)
        self.assertEqual(res_patch.json()["standart_price"], 220000)

        # Arendator subscription status reflects new dynamic price immediately
        res_status = self.client_free.get("/api/v1/subscriptions/status/").json()
        self.assertEqual(res_status["standart_price"], 220000)

        # Pending request approve/reject
        sub_req = SubscriptionRequest.objects.create(
            user=self.expired_arendator,
            plan_type=SubscriptionRequest.PlanType.STANDARD,
            amount=220000,
            note="Paynet test check",
        )
        list_res = self.client_super.get("/api/v1/superadmin/requests/?status=pending").json()
        self.assertEqual(len(list_res), 1)
        self.assertEqual(list_res[0]["id"], sub_req.id)

        app_res = self.client_super.post(f"/api/v1/superadmin/requests/{sub_req.id}/approve/")
        self.assertEqual(app_res.status_code, 200)
        self.expired_arendator.refresh_from_db()
        self.assertEqual(self.expired_arendator.plan, User.Plan.STANDARD)
        self.assertTrue(self.expired_arendator.is_subscription_active)

    def test_changed_free_limit_reaches_existing_free_users(self):
        free, paid = self.free_arendator, self.expired_arendator
        User.objects.filter(pk=free.pk).update(plan=User.Plan.FREE, cars_limit=3)
        User.objects.filter(pk=paid.pk).update(plan=User.Plan.STANDARD, cars_limit=3)
        custom = User.objects.create_user(
            username="custom_limit", password="pass", plan=User.Plan.FREE, cars_limit=1
        )

        res = self.client_super.patch(
            "/api/v1/superadmin/settings/", {"free_max_contracts": 5}, format="json"
        )
        self.assertEqual(res.status_code, 200)

        for user in (free, paid, custom):
            user.refresh_from_db()
        self.assertEqual(free.cars_limit, 5)
        self.assertEqual(paid.cars_limit, 3)
        self.assertEqual(custom.cars_limit, 1)
        self.assertEqual(UserMeSerializer(free).data["free_max_contracts"], 5)

    def test_auth_logout_endpoint(self):
        # Anonymous logout call
        anon = APIClient()
        res_anon = anon.post("/api/v1/auth/logout/")
        self.assertEqual(res_anon.status_code, 200)
        self.assertTrue(res_anon.json()["success"])

        # Authenticated user logout call
        res_auth = self.client_free.post("/api/v1/auth/logout/")
        self.assertEqual(res_auth.status_code, 200)
        self.assertTrue(res_auth.json()["success"])

    def test_auth_switch_role_endpoint(self):
        # Ijarachi switches role
        self.assertTrue(self.ijarachi.is_onboarded)
        self.assertEqual(self.ijarachi.role, User.RoleChoices.IJARACHI)

        res = self.client_ijarachi.post("/api/v1/auth/switch-role/")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["success"])

        self.ijarachi.refresh_from_db()
        self.assertFalse(self.ijarachi.is_onboarded)
        self.assertFalse(self.ijarachi.is_registered)
        self.assertIsNone(self.ijarachi.linked_arendator)


class SecureDefaultsTests(TestCase):
    @override_settings(DEBUG=False, DEV_AUTH_ENABLED=True)
    def test_dev_login_refused_without_debug(self):
        # Even with the flag left on, an unsigned dev login never works outside DEBUG.
        res = APIClient().get("/api/v1/me/", HTTP_AUTHORIZATION="tma dev")
        self.assertIn(res.status_code, (401, 403))

    def test_qr_image_url_is_same_origin(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.users.models import SubscriptionSettings
        from apps.users.serializers import SubscriptionSettingsSerializer

        s = SubscriptionSettings.get_settings()
        s.paynet_qr_image = SimpleUploadedFile("qr.png", b"\x89PNG\r\n\x1a\n", "image/png")
        s.save()
        try:
            url = SubscriptionSettingsSerializer(s).data["paynet_qr_image"]
            self.assertTrue(url.startswith("/media/"), url)
        finally:
            s.paynet_qr_image.delete(save=False)
