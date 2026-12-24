"""Invite codes, arendator-renter links, the contract rule that depends on them, and the data
migration that introduced them."""

from decimal import Decimal
from unittest import mock

import segno
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.types import PreparedInlineMessage
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.fleet.models import Contract, Driver
from apps.fleet.services import create_contract_service, unlink_driver_telegram_service
from apps.users.models import ArendatorTenant, User
from apps.users.services import (
    check_invite,
    connect_by_invite,
    decide_tenant_request,
    refresh_invite_code,
)
from apps.users.test_helpers import approve_driver

Status = ArendatorTenant.Status
RANDOM_CODE = r"^[A-Za-z0-9]{10,}$"


def make_user(telegram_id, role=User.RoleChoices.IJARACHI, **extra):
    phone = f"+99890{telegram_id:07d}"
    fields = {
        "username": f"user_{telegram_id}",
        "full_name": f"User {telegram_id}",
        "phone": phone,
        "telegram_phone": phone,
        "is_registered": True,
        "is_onboarded": True,
        **extra,
    }
    return User.objects.create(telegram_id=telegram_id, role=role, **fields)


def make_arendator(telegram_id, **extra):
    return make_user(telegram_id, User.RoleChoices.ARENDATOR, **extra)


def api_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


class InviteCodeTests(TestCase):
    def test_every_arendator_gets_a_random_code(self):
        first, second = make_arendator(7001), make_arendator(7002)
        for arendator in (first, second):
            self.assertRegex(arendator.invite_code, RANDOM_CODE)
            self.assertNotIn(str(arendator.telegram_id), arendator.invite_code)
        self.assertNotEqual(first.invite_code, second.invite_code)

    def test_code_follows_the_role_even_with_update_fields(self):
        user = make_arendator(7001)
        user.role = User.RoleChoices.IJARACHI
        user.save(update_fields=["role"])
        self.assertIsNone(User.objects.get(pk=user.pk).invite_code)

        user.role = User.RoleChoices.ARENDATOR
        user.save(update_fields=["role"])
        self.assertRegex(User.objects.get(pk=user.pk).invite_code, RANDOM_CODE)

    def test_saving_an_arendator_does_not_change_the_link(self):
        arendator = make_arendator(7001)
        code = arendator.invite_code
        arendator.full_name = "Yangi ism"
        arendator.save()
        self.assertEqual(User.objects.get(pk=arendator.pk).invite_code, code)

    @override_settings(TELEGRAM_BOT_USERNAME="boshqa_bot")
    def test_me_gives_the_link_to_the_arendator_only(self):
        arendator, renter = make_arendator(7001), make_user(8001)
        me = api_for(arendator).get("/api/v1/me/").json()
        self.assertEqual(
            me["invite_link"], f"https://t.me/boshqa_bot?start=a_{arendator.invite_code}"
        )
        self.assertNotIn("invite_code", me)
        self.assertIsNone(api_for(renter).get("/api/v1/me/").json()["invite_link"])

    def test_choosing_the_same_role_again_keeps_the_link(self):
        arendator = make_arendator(7001)
        code = arendator.invite_code
        self.assertEqual(api_for(arendator).post("/api/v1/auth/switch-role/").status_code, 200)
        self.assertEqual(check_invite(code, None)[0], "invalid")  # not while they are choosing

        arendator = User.objects.get(pk=arendator.pk)
        res = api_for(arendator).post(
            "/api/v1/auth/complete-onboarding/",
            {"role": "arendator", "phone_number": "+998901112233"},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(check_invite(code, None), ("phone_needed", arendator))

    def test_manual_code_endpoints_are_gone(self):
        client = api_for(make_user(8001))
        for path in ("verify-code", "verify-invite-code"):
            res = client.post(f"/api/v1/auth/{path}/", {"code": "12345678"}, format="json")
            self.assertEqual(res.status_code, 404, path)


class InviteShareTests(TestCase):
    """The Mini App shares an invitation that the bot has stored at Telegram."""

    URL = "/api/v1/invite/share/"

    def test_arendator_gets_own_invitation(self):
        arendator = make_arendator(7001, full_name="Salim & O'g'illari")
        make_arendator(7002)
        stored = PreparedInlineMessage(id="prepared-1", expiration_date=1_800_000_000)
        with mock.patch.object(AiohttpSession, "make_request", return_value=stored) as telegram:
            response = api_for(arendator).post(self.URL)

        self.assertEqual(response.json(), {"prepared_message_id": "prepared-1"})
        (_, method), _ = telegram.await_args
        self.assertEqual(method.user_id, arendator.telegram_id)
        self.assertTrue(method.allow_user_chats)
        content = method.result.input_message_content
        self.assertEqual(content.parse_mode, "HTML")
        self.assertIn("<b>Salim &amp; O&#x27;g&#x27;illari</b>", content.message_text)
        self.assertIn(arendator.invite_link, content.message_text)
        ((button,),) = method.result.reply_markup.inline_keyboard
        self.assertEqual(button.url, arendator.invite_link)

    def test_only_an_onboarded_arendator_has_one(self):
        switching_role = make_arendator(7001, is_registered=False, is_onboarded=False)
        outsiders = [make_user(8001), switching_role]
        with mock.patch.object(AiohttpSession, "make_request") as telegram:
            for outsider in outsiders:
                self.assertEqual(api_for(outsider).post(self.URL).status_code, 403)
            self.assertIn(APIClient().post(self.URL).status_code, (401, 403))
        telegram.assert_not_called()

    def test_failure_is_reported_so_that_the_app_can_share_the_plain_link(self):
        # Telegram is unreachable in tests (OfflineTelegramTestRunner).
        with self.assertLogs("apps.users.views", "WARNING"):
            response = api_for(make_arendator(7001)).post(self.URL)
        self.assertEqual(response.status_code, 503)


class InviteQrTests(TestCase):
    """The Mini App shows the invite link as a QR code."""

    URL = "/api/v1/invite/qr/"

    @staticmethod
    def expected_qr(link):
        qr = segno.make(link, error="m", micro=False)
        return qr.svg_data_uri(scale=8, border=4, light="#fff")

    def test_arendator_gets_own_current_link_and_its_code(self):
        arendator, other = make_arendator(7001), make_arendator(7002)
        data = api_for(arendator).get(self.URL).json()

        self.assertEqual(data["invite_link"], arendator.invite_link)
        self.assertTrue(data["qr"].startswith("data:image/svg+xml"), data["qr"][:40])
        self.assertEqual(data["qr"], self.expected_qr(arendator.invite_link))
        self.assertNotEqual(data["qr"], self.expected_qr(other.invite_link))

    def test_refreshed_link_replaces_the_old_one(self):
        arendator = make_arendator(7001)
        old = api_for(arendator).get(self.URL).json()
        arendator = refresh_invite_code(arendator.telegram_id, arendator.invite_code)
        new = api_for(arendator).get(self.URL).json()

        self.assertNotEqual(new["invite_link"], old["invite_link"])
        self.assertEqual(new["invite_link"], arendator.invite_link)
        self.assertEqual(new["qr"], self.expected_qr(arendator.invite_link))
        self.assertNotEqual(new["qr"], old["qr"])

    def test_only_an_onboarded_arendator_has_one(self):
        switching_role = make_arendator(7001, is_registered=False, is_onboarded=False)
        for outsider in (make_user(8001), switching_role):
            self.assertEqual(api_for(outsider).get(self.URL).status_code, 403)
        self.assertIn(APIClient().get(self.URL).status_code, (401, 403))


class ArendatorTenantTests(TestCase):
    def setUp(self):
        self.arendator, self.tenant = make_arendator(7001), make_user(8001)

    def test_database_refuses_duplicates_and_self_links(self):
        ArendatorTenant.objects.create(arendator=self.arendator, tenant=self.tenant)
        for tenant in (self.tenant, self.arendator):
            with self.assertRaises(IntegrityError), transaction.atomic():
                ArendatorTenant.objects.create(arendator=self.arendator, tenant=tenant)

    def test_nobody_connects_to_themselves(self):
        with self.assertRaises(ValidationError):
            connect_by_invite(arendator=self.arendator, tenant=self.arendator)

    def test_opening_the_link_twice_connects_once(self):
        first = connect_by_invite(arendator=self.arendator, tenant=self.tenant)
        second = connect_by_invite(arendator=self.arendator, tenant=self.tenant)
        link = ArendatorTenant.objects.get()
        self.assertEqual((first, second), ((link, True), (link, False)))
        self.assertEqual(link.status, Status.APPROVED)
        self.assertEqual(Driver.objects.get().user, self.tenant)

    def test_connection_needs_a_phone_confirmed_by_telegram(self):
        typed = make_user(8002, telegram_phone="")
        code = self.arendator.invite_code
        self.assertEqual(check_invite(code, typed), ("phone_needed", self.arendator))
        with self.assertRaises(ValidationError):
            connect_by_invite(arendator=self.arendator, tenant=typed)
        self.assertFalse(ArendatorTenant.objects.exists())
        self.assertEqual(check_invite(code, self.tenant), ("can_connect", self.arendator))

    def test_decision_needs_the_telegram_id_of_the_arendator(self):
        link = ArendatorTenant.objects.create(arendator=self.arendator, tenant=self.tenant)
        other = make_arendator(7002)
        for telegram_id in (other.telegram_id, self.tenant.telegram_id, 0):
            result = decide_tenant_request(link_id=link.pk, telegram_id=telegram_id, approve=True)
            self.assertEqual(result, (None, False))
        link.refresh_from_db()
        self.assertEqual(link.status, Status.PENDING)

    def test_refresh_keeps_links(self):
        link, _ = connect_by_invite(arendator=self.arendator, tenant=self.tenant)
        old_code = self.arendator.invite_code
        self.assertIsNone(refresh_invite_code(self.tenant.telegram_id, old_code))
        refreshed = refresh_invite_code(self.arendator.telegram_id, old_code)
        self.assertNotEqual(refreshed.invite_code, old_code)
        self.assertEqual(check_invite(old_code, self.tenant), ("invalid", None))
        self.assertEqual(
            check_invite(refreshed.invite_code, self.tenant), ("approved", self.arendator)
        )
        self.assertTrue(ArendatorTenant.objects.filter(pk=link.pk).exists())


class ContractNeedsApprovedRenterTests(TestCase):
    def setUp(self):
        self.arendator = make_arendator(7001)
        self.other = make_arendator(7002)
        self.renter = make_user(8001)
        self.driver = Driver.objects.create(
            owner=self.arendator, full_name="Ali", phone=self.renter.phone, user=self.renter
        )
        self.api = api_for(self.arendator)

    def create(self, driver):
        return create_contract_service(
            owner=self.arendator,
            car_name="Cobalt",
            plate_number="01A111AA",
            driver=driver,
            car_price=Decimal(1000),
            initial_payment=Decimal(0),
            months_count=10,
            payment_day=5,
            start_date=timezone.localdate(),
            annual_percent=Decimal(0),
        )

    def post(self, **driver):
        return self.api.post(
            "/api/v1/contracts/",
            {
                "car_name": "Cobalt",
                "plate_number": "01A111AA",
                "car_price": "1000",
                "initial_payment": "0",
                "annual_percent": "0",
                "months_count": 10,
                "payment_day": 5,
                "start_date": str(timezone.localdate()),
                **driver,
            },
            format="json",
        )

    def assert_refused(self, driver):
        with self.assertRaisesMessage(ValidationError, "bog'langan ijarachi"):
            self.create(driver)
        self.assertFalse(Contract.objects.exists())

    def test_only_an_approved_link_allows_a_contract(self):
        self.assert_refused(self.driver)  # no request at all
        link = ArendatorTenant.objects.create(arendator=self.arendator, tenant=self.renter)
        self.assert_refused(self.driver)
        ArendatorTenant.objects.filter(pk=link.pk).update(status=Status.REJECTED)
        self.assert_refused(self.driver)
        ArendatorTenant.objects.filter(pk=link.pk).update(status=Status.APPROVED)
        self.assertEqual(self.create(self.driver).driver, self.driver)

    def test_driver_without_telegram_is_refused(self):
        self.assert_refused(
            Driver.objects.create(owner=self.arendator, full_name="Vali", phone="+998901112233")
        )

    def test_approval_of_another_arendator_does_not_count(self):
        ArendatorTenant.objects.create(
            arendator=self.other, tenant=self.renter, status=Status.APPROVED
        )
        self.assert_refused(self.driver)

    def test_foreign_driver_is_refused_even_when_approved_there(self):
        foreign = approve_driver(
            Driver.objects.create(owner=self.other, full_name="Vali", phone="+998901112233")
        )
        with self.assertRaisesMessage(ValidationError, "sizga tegishli emas"):
            self.create(foreign)
        self.assertEqual(self.post(driver_id=foreign.pk).status_code, 404)

    def test_refused_contract_leaves_no_driver_behind(self):
        res = self.post(driver_full_name="Yangi", driver_phone="+998907654321")
        self.assertEqual(res.status_code, 400, res.content)
        self.assertIn("bog'langan ijarachi", res.json()["detail"])
        self.assertEqual(Driver.objects.count(), 1)

        res = self.post(driver_id=self.driver.pk, driver_secondary_phone="+998907654321")
        self.assertEqual(res.status_code, 400, res.content)
        self.driver.refresh_from_db()
        self.assertEqual(self.driver.secondary_phone, "")

    def test_driver_list_marks_approved_ones(self):
        approve_driver(self.driver)
        Driver.objects.create(owner=self.arendator, full_name="Vali", phone="+998901112233")
        Driver.objects.create(owner=self.other, full_name="Begona", phone="+998901112244")
        with self.assertNumQueries(3):  # the renters, their contracts, the approved links
            drivers = self.api.get("/api/v1/drivers/").json()
        self.assertEqual(
            {d["full_name"]: d["is_approved"] for d in drivers}, {"Ali": True, "Vali": False}
        )
        detail = self.api.get(f"/api/v1/drivers/{self.driver.pk}/").json()
        self.assertTrue(detail["is_approved"])

    def test_unlinking_telegram_cancels_the_approval(self):
        approve_driver(self.driver)
        second = Driver.objects.create(
            owner=self.arendator, full_name="Ali", phone="+998901112233", user=self.renter
        )
        unlink_driver_telegram_service(owner=self.arendator, driver=second)
        self.assertTrue(ArendatorTenant.is_approved(self.arendator.pk, self.renter.pk))

        unlink_driver_telegram_service(owner=self.arendator, driver=self.driver)
        self.assertEqual(ArendatorTenant.objects.get().status, Status.REJECTED)
        self.renter.refresh_from_db()
        link, changed = connect_by_invite(arendator=self.arendator, tenant=self.renter)
        self.assertEqual((link.status, changed), (Status.PENDING, True))
        self.assertFalse(Driver.objects.filter(user=self.renter).exists())

    def test_same_ending_of_a_foreign_number_is_another_person(self):
        approve_driver(self.driver)
        typed = {"driver_full_name": "Ali", "driver_phone": "+998901234567"}
        for phone, status_code in (("+7 990 123-45-67", 400), ("90 123-45-67", 201)):
            Driver.objects.filter(pk=self.driver.pk).update(phone=phone)
            res = self.post(**typed)
            self.assertEqual(res.status_code, status_code, res.content)
        self.assertEqual(Contract.objects.get().driver.user, self.renter)

    def test_unlinked_renter_can_open_their_dashboard(self):
        res = api_for(make_user(8002)).get("/api/v1/client/dashboard/")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["contracts"], [])
        self.assertEqual(res.json()["connected_arendators"], [])

    def test_renter_sees_whom_they_are_connected_to(self):
        """Before there is a contract the page must not send them for an invite link again."""
        others = {status: make_arendator(7100 + i) for i, status in enumerate(Status.values)}
        for status, arendator in others.items():
            ArendatorTenant.objects.create(arendator=arendator, tenant=self.renter, status=status)
        stranger = make_user(8003)
        connect_by_invite(arendator=self.arendator, tenant=stranger)

        for renter, arendator in (
            (self.renter, others[Status.APPROVED]),
            (stranger, self.arendator),
        ):
            data = api_for(renter).get("/api/v1/client/dashboard/").json()
            self.assertEqual(data["contracts"], [])
            self.assertEqual(data["connected_arendators"], [arendator.full_name])


class InviteMigrationTests(TransactionTestCase):
    before = [("users", "0015_two_plans_only"), ("fleet", "0011_driver_user_many")]
    after = [("users", "0016_arendator_invites"), ("fleet", "0011_driver_user_many")]

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return MigrationExecutor(connection).loader.project_state(targets).apps

    def setUp(self):
        latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
        self.addCleanup(self.migrate, latest)

    def test_existing_data_is_kept_and_linked(self):
        apps = self.migrate(self.before)
        OldUser, OldDriver = apps.get_model("users", "User"), apps.get_model("fleet", "Driver")

        def user(telegram_id, role, code=None):
            return OldUser.objects.create(
                username=f"old_{telegram_id}",
                telegram_id=telegram_id,
                role=role,
                invite_code=code,
            )

        first = user(1, "arendator", "11111111")
        second = user(2, "arendator", "22222222")
        renter = user(3, "ijarachi")
        for owner, person, name in (
            (first, renter, "Ali"),
            (first, renter, "Ali, ikkinchi yozuv"),
            (second, renter, "Ali"),
            (first, None, "Ulanmagan"),
            (first, first, "O'zi"),
        ):
            OldDriver.objects.create(owner=owner, user=person, full_name=name, phone="+998")

        apps = self.migrate(self.after)
        NewUser = apps.get_model("users", "User")
        arendators = NewUser.objects.filter(role="arendator").order_by("telegram_id")
        codes = [a.invite_code for a in arendators]
        for code in codes:
            self.assertRegex(code, RANDOM_CODE)
        self.assertEqual(len(set(codes)), 2)
        self.assertIsNone(NewUser.objects.get(telegram_id=3).invite_code)
        self.assertEqual(NewUser.objects.count(), 3)
        self.assertEqual(apps.get_model("fleet", "Driver").objects.count(), 5)
        links = apps.get_model("users", "ArendatorTenant").objects
        self.assertEqual(
            set(links.values_list("arendator", "tenant", "status")),
            {(first.pk, renter.pk, "approved"), (second.pk, renter.pk, "approved")},
        )

        apps = self.migrate(self.before)
        self.assertEqual(apps.get_model("users", "User").objects.count(), 3)
