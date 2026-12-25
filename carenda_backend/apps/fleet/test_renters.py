"""The arendator's renters and cars: corrected, removed, and connection requests answered."""

from datetime import date
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext

from apps.fleet.models import Car, Driver
from apps.fleet.services import close_contract_service, unlink_driver_telegram_service
from apps.fleet.test_home import HomeTestCase
from apps.users.models import ArendatorTenant, User

PHONE = "+998901234567"


class RentersTestCase(HomeTestCase):
    def setUp(self):
        super().setUp()
        self.stranger = self.make_owner("stranger", 700199)
        self.client_api = self.api(self.owner)

    def make_renter(self, telegram_id=555, phone=PHONE, **extra):
        return User.objects.create(
            username=f"r{telegram_id}",
            telegram_id=telegram_id,
            full_name="Sardor Karimov",
            phone=phone,
            telegram_phone=phone,
            role=User.RoleChoices.IJARACHI,
            is_registered=True,
            is_onboarded=True,
            **extra,
        )

    def connect(self, renter, owner=None, status=ArendatorTenant.Status.APPROVED):
        return ArendatorTenant.objects.create(
            arendator=owner or self.owner, tenant=renter, status=status
        )

    def make_driver(self, owner=None, **fields):
        return Driver.objects.create(
            owner=owner or self.owner, **{"full_name": "Sardor", "phone": PHONE, **fields}
        )

    def patch(self, driver, data, user=None):
        return self.api(user or self.owner).patch(
            f"/api/v1/drivers/{driver.pk}/", data, format="json"
        )

    def delete(self, driver, user=None):
        return self.api(user or self.owner).delete(f"/api/v1/drivers/{driver.pk}/")

    def drivers(self):
        return {d["id"]: d for d in self.client_api.get("/api/v1/drivers/").json()}


class DriverListTests(RentersTestCase):
    def test_link_and_contracts_of_each_renter(self):
        contract = self.make_contract(self.owner, "Cobalt", [(date(2026, 12, 5), "100.00")])
        typed = self.make_driver(full_name="Botsiz")
        row = self.drivers()[contract.driver_id]
        self.assertTrue(row["telegram_linked"])
        self.assertEqual(
            row["contracts"],
            [
                {
                    "id": contract.pk,
                    "is_active": True,
                    "transferred_on": None,
                    "car_id": contract.car_id,
                    "car_name": "Cobalt",
                    "plate_number": contract.car.plate_number,
                }
            ],
        )
        self.assertEqual(
            (self.drivers()[typed.pk]["telegram_linked"], self.drivers()[typed.pk]["contracts"]),
            (False, []),
        )
        close_contract_service(owner=self.owner, contract=contract)
        self.assertFalse(self.drivers()[contract.driver_id]["contracts"][0]["is_active"])

    def test_query_count_does_not_grow_with_renters(self):
        self.make_contract(self.owner, "Cobalt", [(date(2026, 12, 5), "100.00")])
        with CaptureQueriesContext(connection) as few:
            self.drivers()
        for name in ("Gentra", "Nexia", "Spark"):
            self.make_contract(self.owner, name, [(date(2026, 12, 5), "100.00")])
        with CaptureQueriesContext(connection) as many:
            self.assertEqual(len(self.drivers()), 4)
        self.assertEqual(len(many), len(few))


class EditDriverTests(RentersTestCase):
    def test_name_and_phones(self):
        driver = self.make_driver()
        response = self.patch(
            driver,
            {
                "full_name": " Sardor Aliyev ",
                "phone": "+998 (93) 111-22-33",
                "secondary_phone": "",
            },
        )
        self.assertEqual(response.status_code, 200, response.content)
        driver.refresh_from_db()
        self.assertEqual((driver.full_name, driver.phone), ("Sardor Aliyev", "+998931112233"))

        for wrong in ({"full_name": "  "}, {"phone": "123"}, {"phone": ""}):
            with self.subTest(wrong):
                self.assertEqual(self.patch(driver, wrong).status_code, 400)
        self.assertEqual(
            self.patch(driver, {"full_name": "X"}, user=self.stranger).status_code, 404
        )

    def test_corrected_phone_links_the_connected_renter(self):
        renter = self.make_renter()
        self.connect(renter)
        driver = self.make_driver(phone="+998901234566")
        self.assertFalse(self.patch(driver, {"full_name": "Sardor"}).json()["telegram_linked"])

        response = self.patch(driver, {"phone": PHONE})
        self.assertTrue(response.json()["telegram_linked"])
        self.assertTrue(response.json()["is_approved"])
        driver.refresh_from_db()
        self.assertEqual(driver.user, renter)

    def test_nobody_else_is_linked_by_a_phone(self):
        driver = self.make_driver(phone="+998901234566")
        renter = self.make_renter()
        self.connect(renter, owner=self.stranger)  # connected to somebody else only
        link = self.connect(renter, status=ArendatorTenant.Status.REJECTED)
        for status in (ArendatorTenant.Status.REJECTED, ArendatorTenant.Status.PENDING):
            with self.subTest(status):
                ArendatorTenant.objects.filter(pk=link.pk).update(status=status)
                self.assertFalse(self.patch(driver, {"phone": PHONE}).json()["telegram_linked"])

        # A phone typed in the Mini App proves nothing
        unverified = self.make_renter(556, "+998935556677")
        User.objects.filter(pk=unverified.pk).update(telegram_phone="")
        self.connect(unverified)
        response = self.patch(driver, {"phone": "+998935556677"})
        self.assertFalse(response.json()["telegram_linked"])

    def test_linked_account_is_never_replaced(self):
        first, second = self.make_renter(), self.make_renter(556, "+998935556677")
        self.connect(first)
        self.connect(second)
        driver = self.make_driver(user=first)
        self.patch(driver, {"phone": "+998935556677"})
        driver.refresh_from_db()
        self.assertEqual(driver.user, first)


class DeleteDriverTests(RentersTestCase):
    def test_only_one_without_contract_and_telegram(self):
        contract = self.make_contract(self.owner, "Cobalt", [(date(2026, 12, 5), "100.00")])
        driver = contract.driver
        response = self.delete(driver)
        self.assertEqual(response.status_code, 400)
        self.assertIn("Telegramdan uzing", response.json()["detail"])

        unlink_driver_telegram_service(owner=self.owner, driver=driver)
        self.assertIn("Shartnomasi bor", self.delete(driver).json()["detail"])
        close_contract_service(owner=self.owner, contract=contract)
        self.assertEqual(self.delete(driver).status_code, 400)  # the closed contract names them
        self.assertTrue(Driver.objects.filter(pk=driver.pk).exists())

        typed = self.make_driver()
        self.assertEqual(self.delete(typed, user=self.stranger).status_code, 404)
        self.assertEqual(self.delete(typed).status_code, 204)
        self.assertFalse(Driver.objects.filter(pk=typed.pk).exists())


class EditCarTests(RentersTestCase):
    def setUp(self):
        super().setUp()
        self.contract = self.make_contract(self.owner, "Cobalt", [(date(2026, 12, 5), "1.00")])
        self.free = Car.objects.create(owner=self.owner, name="Gentra", plate_number="01 B 222 BB")

    def patch_car(self, car, data, user=None):
        return self.api(user or self.owner).patch(f"/api/v1/cars/{car.pk}/", data, format="json")

    def test_details(self):
        data = {
            "name": "Cobalt LTZ",
            "plate_number": "01 c 333 cc",
            "year": 2022,
            "notes": "Oq",
        }
        response = self.patch_car(self.contract.car, data)
        self.assertEqual(response.status_code, 200, response.content)
        self.contract.car.refresh_from_db()
        car = self.contract.car
        self.assertEqual(
            (car.name, car.plate_number, car.year, car.notes, car.status),
            ("Cobalt LTZ", "01 C 333 CC", 2022, "Oq", Car.Status.RENTED),
        )
        self.assertEqual(self.patch_car(car, {"year": None}).json()["year"], None)
        self.assertEqual(self.patch_car(car, {"name": "X"}, user=self.stranger).status_code, 404)

    def test_plate_of_another_car(self):
        response = self.patch_car(self.contract.car, {"plate_number": "01 B 222 BB"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("ro'yxatda bor", str(response.json()))
        # Its own plate, or one that another arendator has, is fine
        self.assertEqual(self.patch_car(self.free, {"plate_number": "01B222BB"}).status_code, 200)
        Car.objects.create(owner=self.stranger, name="Spark", plate_number="01 D 444 DD")
        self.assertEqual(
            self.patch_car(self.free, {"plate_number": "01 D 444 DD"}).status_code, 200
        )

        self.assertEqual(
            self.client_api.post(
                "/api/v1/cars/", {"name": "Yana", "plate_number": "01 D 444 DD"}, format="json"
            ).status_code,
            400,
        )

    def test_status_follows_the_contract(self):
        for status in (Car.Status.AVAILABLE, Car.Status.MAINTENANCE):
            self.assertEqual(
                self.patch_car(self.contract.car, {"status": status}).status_code, 400
            )
        self.assertEqual(self.patch_car(self.free, {"status": Car.Status.RENTED}).status_code, 400)
        for status in (Car.Status.MAINTENANCE, Car.Status.AVAILABLE):
            self.assertEqual(
                self.patch_car(self.free, {"status": status}).json()["status"], status
            )


@override_settings(TELEGRAM_BOT_TOKEN="123456:TEST")
class ConnectionRequestTests(RentersTestCase):
    def setUp(self):
        super().setUp()
        self.renter = self.make_renter()
        self.link = self.connect(self.renter, status=ArendatorTenant.Status.PENDING)

    def requests(self, user=None):
        return self.api(user or self.owner).get("/api/v1/invite/requests/")

    def decide(self, approve, user=None):
        with (
            mock.patch("aiogram.Bot.send_message", new_callable=mock.AsyncMock) as self.send,
            self.captureOnCommitCallbacks(execute=True),
        ):
            return self.api(user or self.owner).post(
                f"/api/v1/invite/requests/{self.link.pk}/", {"approve": approve}, format="json"
            )

    def test_only_own_requests_are_listed(self):
        self.assertEqual(
            self.requests().json(),
            [{"id": self.link.pk, "name": "Sardor Karimov", "phone": PHONE}],
        )
        self.assertEqual(self.requests(self.stranger).json(), [])
        self.assertEqual(self.requests(self.renter).status_code, 403)

    def test_approval_connects_and_tells_the_renter(self):
        self.assertEqual(self.decide(True).json(), {"status": "approved"})
        self.assertEqual(self.requests().json(), [])
        self.assertTrue(Driver.objects.filter(owner=self.owner, user=self.renter).exists())
        self.assertEqual(self.send.await_args.args[0], self.renter.telegram_id)
        self.assertIn("tasdiqladi", self.send.await_args.args[1])

    def test_refusal(self):
        self.assertEqual(self.decide(False).json(), {"status": "rejected"})
        self.assertFalse(Driver.objects.filter(owner=self.owner, user=self.renter).exists())
        self.assertIn("rad etdi", self.send.await_args.args[1])

    def test_the_first_answer_stays(self):
        self.decide(False)
        response = self.decide(True)
        self.assertEqual(response.status_code, 409)
        self.assertIn("Rad etildi", response.json()["detail"])
        self.send.assert_not_awaited()
        self.link.refresh_from_db()
        self.assertEqual(self.link.status, ArendatorTenant.Status.REJECTED)

    def test_somebody_elses_request_and_bad_answers(self):
        self.assertEqual(self.decide(True, user=self.stranger).status_code, 404)
        self.assertEqual(self.decide(True, user=self.renter).status_code, 403)
        for answer in (None, "true", 1, []):
            with self.subTest(answer):
                self.assertEqual(self.decide(answer).status_code, 400)
        self.link.refresh_from_db()
        self.assertEqual(self.link.status, ArendatorTenant.Status.PENDING)

    def test_account_without_telegram_sees_nobody(self):
        """No Telegram ID must not match the arendators who have none either."""
        User.objects.filter(pk=self.owner.pk).update(telegram_id=None)
        cache.clear()
        self.stranger.telegram_id = None
        self.stranger.save()
        self.assertEqual(self.requests(self.stranger).json(), [])
        self.assertEqual(self.decide(True, user=self.stranger).status_code, 404)
