"""The journal of superadmin actions: from the panel, the bot's buttons and Django admin."""

import tempfile
from datetime import timedelta
from unittest import mock

from asgiref.sync import async_to_sync
from django.core.files.uploadedfile import SimpleUploadedFile
from django.forms import MultiWidget
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bot.handlers import handle_sub_approve_callback, handle_sub_reject_callback
from apps.users.admin import UserAdmin
from apps.users.journal import ACCOUNT_FIELDS, SETTINGS_FIELDS, Actor, record_action
from apps.users.models import SubscriptionRequest, SubscriptionSettings, SuperadminAction, User
from apps.users.serializers import SubscriptionSettingsUpdateSerializer
from apps.users.services import grant_arendator_subscription


@override_settings(TELEGRAM_BOT_TOKEN="123456:TEST")
class JournalTestCase(TestCase):
    def setUp(self):
        sender = mock.patch("aiogram.Bot.send_message", new_callable=mock.AsyncMock)
        self.send_message = sender.start()
        self.addCleanup(sender.stop)
        self.boss = User.objects.create_superuser(
            username="boss", password="pass", full_name="Bosh admin", telegram_id=900001
        )
        self.arendator = User.objects.create_user(
            username="karim",
            full_name="Karim Aliyev",
            phone="+998 90 123 45 67",
            telegram_id=900002,
            role=User.RoleChoices.ARENDATOR,
            is_onboarded=True,
            trial_ends_at=timezone.now() + timedelta(days=5),
            expires_at=timezone.now() + timedelta(days=5),
        )
        self.request = SubscriptionRequest.objects.create(user=self.arendator, amount=150_000)
        self.api = APIClient()
        self.api.force_authenticate(self.boss)

    def journal(self, *fields) -> list:
        """The lines in the order they were written."""
        rows = SuperadminAction.objects.order_by("id")
        return list(rows.values_list(*fields, flat=len(fields) == 1))

    def until(self) -> str:
        self.arendator.refresh_from_db()
        return timezone.localtime(self.arendator.expires_at).strftime("%d.%m.%Y")

    def review(self, decision, **data):
        url = f"/api/v1/superadmin/requests/{self.request.pk}/{decision}/"
        return self.api.post(url, data, format="json").status_code


class PanelTests(JournalTestCase):
    def on_account(self, action, **data):
        url = f"/api/v1/superadmin/arendators/{self.arendator.pk}/{action}/"
        self.assertEqual(self.api.post(url, data, format="json").status_code, 200)

    def test_an_approved_request(self):
        self.assertEqual([self.review("approve"), self.review("approve")], [200, 400])
        [line] = SuperadminAction.objects.all()
        self.assertEqual(
            (line.kind, line.actor, line.actor_name, line.place, line.target, line.target_name),
            ("request_approved", self.boss, "Bosh admin", "panel", self.arendator, "Karim Aliyev"),
        )
        self.assertEqual(line.details, f"150 000 so'm\n30 kun qo'shildi, {self.until()} gacha")
        self.send_message.assert_awaited_once()

    def test_a_refused_request(self):
        self.assertEqual(self.review("reject", reason=" Chek topilmadi "), 200)
        self.assertEqual(self.review("reject"), 400)
        self.assertEqual(
            self.journal("kind", "details"),
            [("request_rejected", "150 000 so'm\nSabab: Chek topilmadi")],
        )

    def test_a_plan_given_by_hand(self):
        User.objects.filter(pk=self.arendator.pk).update(is_frozen=True)
        self.on_account("grant-subscription", days=90)
        details = (
            f"90 kun qo'shildi, {self.until()} gacha\n"
            "Muzlatilgan hisob qayta ochildi\n"
            "Kutilayotgan to'lov so'rovi yopildi"
        )
        self.assertEqual(self.journal("kind", "details"), [("plan_granted", details)])

    def test_freezing_and_opening_once_each(self):
        for frozen in (True, True, False, False):
            self.on_account("toggle-freeze", frozen=frozen)
            self.arendator.refresh_from_db()
            self.assertIs(self.arendator.is_frozen, frozen)
        self.assertEqual(
            self.journal("kind", "target_name"),
            [("frozen", "Karim Aliyev"), ("unfrozen", "Karim Aliyev")],
        )

    def test_only_changed_settings_from_both_addresses(self):
        settings = SubscriptionSettings.get_settings()
        settings.standart_price, settings.card_number = 150_000, "8600 1111 2222 3333"
        settings.paynet_url = None
        settings.save()
        as_before = {"free_max_contracts": settings.free_max_contracts, "paynet_url": ""}
        for name, change in (
            ("superadmin-settings", {"standart_price": 200_000}),
            ("subscription-payment-settings", {"card_number": "8600 1111 2222 4444"}),
        ):
            for _ in range(2):  # the second time nothing changes
                answer = self.api.patch(reverse(name), as_before | change, format="json")
                self.assertEqual(answer.status_code, 200)
                self.assertLessEqual(change.items(), answer.json().items())
        self.assertEqual(
            self.journal("kind", "details"),
            [
                ("settings_changed", "Standart tarif narxi, so'm: 150 000 → 200 000"),
                ("settings_changed", "Karta raqami: •••• 3333 → •••• 4444"),
            ],
        )

    def test_the_qr_code_and_a_long_link(self):
        png = SimpleUploadedFile("qr.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20)
        url = reverse("superadmin-settings")
        link = "https://app.paynet.uz/?m=" + "7" * 60 + "&last=12345"
        with tempfile.TemporaryDirectory() as folder, self.settings(MEDIA_ROOT=folder):
            self.api.patch(url, {"paynet_qr_image": png, "paynet_url": link}, format="multipart")
            self.api.patch(url, {"paynet_qr_image": None}, format="json")
        first, second = self.journal("details")
        self.assertIn(f"Paynet havolasi: — → {link[:40]}…{link[-15:]}\n", first)
        self.assertIn("Paynet QR kodi: yangilandi", first)
        self.assertEqual(second, "Paynet QR kodi: olib tashlandi")

    def test_reminders_to_everybody(self):
        answer = self.api.post(reverse("superadmin-trigger-notifications")).json()
        counts = (answer["arendator_alerts_sent"], answer["ijarachi_alerts_sent"])
        self.assertEqual(
            self.journal("kind", "target_name", "details"),
            [("reminders_sent", "", "Arendatorlarga {} ta, ijarachilarga {} ta".format(*counts))],
        )

    def test_no_change_without_a_line(self):
        self.api.raise_request_exception = False
        with mock.patch.object(SuperadminAction.objects, "create", side_effect=RuntimeError):
            self.assertEqual([self.review("approve"), self.review("reject")], [500, 500])
            url = f"/api/v1/superadmin/arendators/{self.arendator.pk}/toggle-freeze/"
            self.assertEqual(self.api.post(url, {"frozen": True}, format="json").status_code, 500)
        self.request.refresh_from_db()
        self.arendator.refresh_from_db()
        self.assertEqual(self.request.status, SubscriptionRequest.Status.PENDING)
        self.assertEqual((self.arendator.plan, self.arendator.is_frozen), ("free", False))
        self.send_message.assert_not_awaited()

    def test_a_paid_subscription_is_nobodys_action(self):
        grant_arendator_subscription(self.arendator)
        self.assertEqual(self.journal("id"), [])


class BotTests(JournalTestCase):
    def press(self, handler, action, admin_id, username="boss_tg"):
        callback = mock.AsyncMock()
        callback.from_user.id = admin_id
        callback.from_user.username = username
        callback.data = f"{action}:{self.request.pk}"
        callback.message.text = "Yangi obuna so'rovi"
        async_to_sync(handler)(callback)

    def test_by_an_admin_with_an_account(self):
        self.press(handle_sub_approve_callback, "sub_approve", self.boss.telegram_id)
        self.press(handle_sub_reject_callback, "sub_reject", self.boss.telegram_id)
        self.assertEqual(
            self.journal("kind", "actor", "actor_name", "place"),
            [("request_approved", self.boss.pk, "Bosh admin", "bot")],
        )

    @override_settings(SUPERADMIN_TELEGRAM_IDS=[900009, 900010])
    def test_by_an_admin_without_an_account(self):
        self.press(handle_sub_reject_callback, "sub_reject", 900009)
        SubscriptionRequest.objects.update(status=SubscriptionRequest.Status.PENDING)
        self.press(handle_sub_approve_callback, "sub_approve", 900010, username=None)
        self.assertEqual(
            self.journal("kind", "actor", "actor_name"),
            [
                ("request_rejected", None, "@boss_tg"),
                ("request_approved", None, "Telegram ID 900010"),
            ],
        )

    def test_nobody_else(self):
        for stranger in (self.arendator.telegram_id, 900011):
            self.press(handle_sub_approve_callback, "sub_approve", stranger)
        self.assertEqual(self.journal("id"), [])


class DjangoAdminTests(JournalTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.boss)

    def page(self, name, *args):
        return reverse(f"admin:users_{name}", args=args)

    def submit(self, url, **changes):
        """Sends the form of the page as it is, with `changes`."""
        data = {}
        for field in self.client.get(url).context["adminform"].form:
            value, widget = field.value(), field.field.widget
            if isinstance(widget, MultiWidget):
                parts = zip(widget.widgets, widget.decompress(value), strict=True)
                for i, (part, raw) in enumerate(parts):
                    data[f"{field.name}_{i}"] = part.format_value(raw) or ""
            elif value not in (None, False):
                data[field.name] = value
        answer = self.client.post(url, {k: v for k, v in {**data, **changes}.items() if v != ""})
        self.assertEqual(answer.status_code, 302, answer.context and answer.context["errors"])

    def test_requests_decided_in_the_list(self):
        for action, kind in (
            ("approve_requests", "request_approved"),
            ("reject_requests", "request_rejected"),
        ):
            SubscriptionRequest.objects.update(status=SubscriptionRequest.Status.PENDING)
            data = {"action": action, "_selected_action": [self.request.pk]}
            for _ in range(2):
                self.client.post(self.page("subscriptionrequest_changelist"), data)
            self.assertEqual(
                self.journal("kind", "actor_name", "place")[-1], (kind, "Bosh admin", "admin")
            )
        self.assertEqual(len(self.journal("id")), 2)

    def test_a_changed_account(self):
        url = self.page("user_change", self.arendator.pk)
        self.submit(url)  # saved as it was
        self.assertEqual(self.journal("id"), [])
        self.submit(url, full_name="Karim Valiyev", cars_limit=10, plan="standard", is_staff="on")
        [line] = self.journal("kind", "target_name", "details")
        self.assertEqual(line[:2], ("account_changed", "Karim Valiyev"))
        self.assertEqual(
            line[2].split("\n"),
            [
                "Ism: Karim Aliyev → Karim Valiyev",
                "Tarif: Free → Standart",
                "Mashina limiti: 3 → 10",
                "Django admin huquqi: yo'q → ha",
            ],
        )

    def test_freezing_with_the_checkbox(self):
        url = self.page("user_change", self.arendator.pk)
        self.submit(url, is_frozen="on")
        self.submit(url, is_frozen="")
        self.assertEqual(self.journal("kind", "details"), [("frozen", ""), ("unfrozen", "")])

    def test_a_new_password(self):
        url = reverse("admin:auth_user_password_change", args=[self.arendator.pk])
        data = {"password1": "Yangi-parol-2026", "password2": "boshqa", "usable_password": "true"}
        self.client.post(url, data)  # does not match
        self.assertEqual(self.journal("id"), [])
        self.client.post(url, data | {"password2": data["password1"]})
        self.arendator.refresh_from_db()
        self.assertTrue(self.arendator.check_password("Yangi-parol-2026"))
        self.assertEqual(
            self.journal("kind", "details"), [("account_changed", "Parol: almashtirildi")]
        )

    def test_an_added_account(self):
        password = {"password1": "Yangi-parol-2026", "password2": "Yangi-parol-2026"}
        self.client.post(self.page("user_add"), {"username": "yordamchi", **password})
        self.assertEqual(self.journal("kind", "target_name"), [("account_added", "yordamchi")])

    def test_deleted_accounts(self):
        other = User.objects.create_user(username="salim", role=User.RoleChoices.IJARACHI)
        self.client.post(self.page("user_delete", self.arendator.pk), {"post": "yes"})
        data = {"action": "delete_selected", "_selected_action": [other.pk], "post": "yes"}
        self.client.post(self.page("user_changelist"), data)
        self.assertEqual(list(User.objects.all()), [self.boss])
        self.assertEqual(
            self.journal("kind", "target_name", "details"),
            [
                ("account_deleted", "Karim Aliyev", "Arendator, +998 90 123 45 67"),
                ("account_deleted", "salim", "Ijarachi (Mijoz)"),
            ],
        )

    def test_the_settings(self):
        url = self.page("subscriptionsettings_change", SubscriptionSettings.get_settings().pk)
        self.submit(url, card_holder="KARIM ALIYEV")
        self.submit(url)
        self.assertEqual(
            self.journal("kind", "place", "details"),
            [("settings_changed", "admin", "Karta egasi: — → KARIM ALIYEV")],
        )

    def test_the_journal_itself_is_only_read(self):
        record_action(Actor.of(self.boss, "panel"), "frozen", self.arendator)
        [pk] = self.journal("id")
        self.assertContains(self.client.get(self.page("superadminaction_changelist")), "Karim")
        change = self.page("superadminaction_change", pk)
        self.assertEqual(self.client.get(change).status_code, 200)
        for url in (change, self.page("superadminaction_add")):
            self.assertEqual(self.client.post(url, {"details": "x"}).status_code, 403)
        delete = self.page("superadminaction_delete", pk)
        self.assertEqual(self.client.post(delete, {"post": "yes"}).status_code, 403)
        self.assertEqual(self.journal("details"), [""])

    def test_every_field_that_can_be_changed_is_known_to_the_journal(self):
        shown = {field for _, group in UserAdmin.fieldsets for field in group["fields"]}
        elsewhere = {"is_frozen", "groups", "user_permissions", "last_login"}
        self.assertEqual(shown - elsewhere, set(ACCOUNT_FIELDS))
        written = set(SubscriptionSettingsUpdateSerializer.Meta.fields) - {"standard_plan_price"}
        self.assertEqual(written, set(SETTINGS_FIELDS))


class ListTests(JournalTestCase):
    def page(self, client=None, **params):
        return (client or self.api).get(reverse("superadmin-actions"), params)

    def test_newest_first_in_pages(self):
        by = Actor.of(self.boss, SuperadminAction.Place.PANEL)
        for day in range(65):
            record_action(by, SuperadminAction.Kind.PLAN_GRANTED, self.arendator, str(day))
        shown, before = [], {}
        for size, more in ((30, True), (30, True), (5, False)):
            page = self.page(**before).json()
            self.assertEqual((len(page["actions"]), page["has_more"]), (size, more))
            shown += [int(action["details"]) for action in page["actions"]]
            before = {"before": page["actions"][-1]["id"]}
        self.assertEqual(shown, list(range(64, -1, -1)))
        self.assertEqual(self.page(**before).json(), {"actions": [], "has_more": False})

    def test_what_a_line_says(self):
        self.review("reject", reason="Chek topilmadi")
        [action] = self.page().json()["actions"]
        self.assertTrue(action.pop("created_at").endswith("+05:00"))
        action.pop("id")
        self.assertEqual(
            action,
            {
                "kind": "request_rejected",
                "title": "To'lov so'rovi rad etildi",
                "actor_name": "Bosh admin",
                "target_name": "Karim Aliyev",
                "details": "150 000 so'm\nSabab: Chek topilmadi",
                "place": "Panel",
            },
        )

    def test_the_names_outlive_the_accounts(self):
        self.review("reject")
        self.arendator.delete()
        helper = User.objects.create_superuser(username="helper", password="pass")
        self.boss.delete()
        self.api.force_authenticate(helper)
        [action] = self.page().json()["actions"]
        self.assertEqual(
            (action["actor_name"], action["target_name"]), ("Bosh admin", "Karim Aliyev")
        )

    def test_a_strange_page_number(self):
        self.review("reject")
        for before, count in (("abc", 1), ("-5", 1), ("", 1), ("0", 0), ("9" * 40, 1)):
            with self.subTest(before):
                answer = self.page(before=before)
                self.assertEqual((answer.status_code, len(answer.json()["actions"])), (200, count))

    def test_only_for_a_superadmin(self):
        arendator = APIClient()
        arendator.force_authenticate(self.arendator)
        self.assertEqual(self.page(arendator).status_code, 403)
        self.assertIn(self.page(APIClient()).status_code, (401, 403))
