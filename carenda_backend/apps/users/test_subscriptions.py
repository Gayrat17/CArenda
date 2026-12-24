"""Payment requests for a subscription and what the superadmin does with them."""

from datetime import datetime, timedelta
from unittest import mock

from asgiref.sync import async_to_sync
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bot.handlers import handle_sub_approve_callback, handle_sub_reject_callback
from apps.users.models import SubscriptionRequest, User


@override_settings(TELEGRAM_BOT_TOKEN="123456:TEST")
class SubscriptionReviewTests(TestCase):
    def setUp(self):
        sender = mock.patch("aiogram.Bot.send_message", new_callable=mock.AsyncMock)
        self.send_message = sender.start()
        self.addCleanup(sender.stop)
        self.superadmin = User.objects.create_superuser(
            username="boss", password="pass", telegram_id=900001, is_onboarded=True
        )
        self.arendator = self.make_arendator("karim", 900002, phone="+998 90 123 45 67")
        self.other = self.make_arendator("salim", 900003, phone="+998 91 765 43 21")
        self.request = self.make_request(self.arendator)
        self.api = APIClient()
        self.api.force_authenticate(self.superadmin)

    def make_arendator(self, name, telegram_id, **extra):
        return User.objects.create_user(
            username=name,
            full_name=name.title(),
            telegram_id=telegram_id,
            role=User.RoleChoices.ARENDATOR,
            is_onboarded=True,
            trial_ends_at=timezone.now() + timedelta(days=5),
            expires_at=timezone.now() + timedelta(days=5),
            **extra,
        )

    def make_request(self, user, **extra):
        return SubscriptionRequest.objects.create(user=user, amount=150_000, **extra)

    def grant(self, days=90):
        return self.api.post(
            f"/api/v1/superadmin/arendators/{self.arendator.pk}/grant-subscription/",
            {"days": days},
            format="json",
        )

    def review(self, decision, **data):
        return self.api.post(
            f"/api/v1/superadmin/requests/{self.request.pk}/{decision}/", data, format="json"
        )

    def expiry(self):
        self.arendator.refresh_from_db()
        return self.arendator.subscription_expires_at

    def last_text(self):
        return self.send_message.await_args.kwargs["text"]


class ManualGrantTests(SubscriptionReviewTests):
    def test_closes_the_waiting_request_so_it_cannot_add_days_again(self):
        response = self.grant(days=90)

        self.assertEqual(response.status_code, 200)
        self.assertIn("so'rov", response.json()["detail"])
        self.assertIsNone(response.json()["arendator"]["pending_request"])
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, SubscriptionRequest.Status.APPROVED)
        self.assertIsNotNone(self.request.reviewed_at)
        self.assertIn("90 kun", self.request.admin_note)

        granted_until = self.expiry()
        self.assertEqual(self.review("approve").status_code, 400)
        self.assertEqual(self.expiry(), granted_until)

    def test_leaves_other_requests_alone(self):
        rejected = self.make_request(self.arendator, status=SubscriptionRequest.Status.REJECTED)
        foreign = self.make_request(self.other)

        self.grant()

        rejected.refresh_from_db()
        foreign.refresh_from_db()
        self.assertEqual(rejected.status, SubscriptionRequest.Status.REJECTED)
        self.assertEqual(foreign.status, SubscriptionRequest.Status.PENDING)

    def test_works_without_a_request(self):
        self.request.delete()
        response = self.grant(days=30)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("so'rov", response.json()["detail"])
        self.assertGreater(self.expiry(), timezone.now() + timedelta(days=30))


class DecisionTests(SubscriptionReviewTests):
    def test_reason_of_a_refusal_reaches_the_arendator(self):
        self.assertEqual(self.review("reject", reason="Chek <topilmadi>").status_code, 200)
        self.assertEqual(self.send_message.await_args.kwargs["chat_id"], 900002)
        self.assertIn("Sabab: <b>Chek &lt;topilmadi&gt;</b>", self.last_text())
        self.request.refresh_from_db()
        self.assertIn("Chek <topilmadi>", self.request.admin_note)

    def test_refusal_without_a_reason_names_none(self):
        self.assertEqual(self.review("reject").status_code, 200)
        self.assertNotIn("Sabab", self.last_text())

    def test_long_reason_fits_into_the_note(self):
        self.assertEqual(self.review("reject", reason="sabab " * 100).status_code, 200)
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, SubscriptionRequest.Status.REJECTED)
        self.assertLessEqual(len(self.request.admin_note), 255)

    def test_a_decision_lost_to_another_admin_is_not_reported_as_done(self):
        """Somebody else decides after this admin's page has read the request."""
        for decision in ("approve", "reject"):
            with self.subTest(decision):
                self.request.status = SubscriptionRequest.Status.PENDING
                self.request.save(update_fields=["status"])
                stale = SubscriptionRequest.objects.select_related("user").get(pk=self.request.pk)
                SubscriptionRequest.objects.filter(pk=self.request.pk).update(
                    status=SubscriptionRequest.Status.REJECTED
                )
                with mock.patch("apps.users.views.get_object_or_404", return_value=stale):
                    response = self.review(decision)
                self.assertEqual(response.status_code, 400)
                self.assertIn("allaqachon", response.json()["detail"])
                self.assertIn("Rad etildi", response.json()["detail"])
        self.assertIsNone(self.expiry())


class ArendatorListTests(SubscriptionReviewTests):
    def arendators(self, **params):
        response = self.api.get("/api/v1/superadmin/arendators/", params)
        return {a["username"]: a for a in response.json()["arendators"]}

    def test_shows_the_waiting_request(self):
        self.make_request(self.other, status=SubscriptionRequest.Status.APPROVED)
        rows = self.arendators()
        self.assertEqual(rows["karim"]["pending_request"]["id"], self.request.pk)
        self.assertEqual(rows["karim"]["pending_request"]["amount"], 150_000)
        self.assertTrue(rows["karim"]["pending_request"]["created_at"])
        self.assertIsNone(rows["salim"]["pending_request"])

    def test_query_count_does_not_grow_with_arendators(self):
        with CaptureQueriesContext(connection) as before:
            self.arendators()
        for n in range(3):
            self.make_request(self.make_arendator(f"yangi{n}", 900100 + n))
        with self.assertNumQueries(len(before)):
            self.arendators()

    def test_search_finds_a_phone_however_it_is_typed(self):
        for typed in ("901234567", "90 123 45 67", "+998901234567", "1234567", "Karim"):
            with self.subTest(typed):
                self.assertEqual(list(self.arendators(search=typed)), ["karim"])
        self.assertEqual(self.arendators(search="karim 5"), {})


class FreezeTests(SubscriptionReviewTests):
    def freeze(self, **data):
        return self.api.post(
            f"/api/v1/superadmin/arendators/{self.arendator.pk}/toggle-freeze/",
            data,
            format="json",
        ).json()["arendator"]["is_frozen"]

    def test_a_repeated_request_does_not_undo_the_first(self):
        """The answer may be lost on the way, and then the admin presses the button again."""
        self.assertTrue(self.freeze(frozen=True))
        self.assertTrue(self.freeze(frozen=True))
        self.assertFalse(self.freeze(frozen=False))
        self.assertFalse(self.freeze(frozen=False))
        self.assertTrue(self.freeze())

    def test_a_blocked_arendator_is_told_the_real_reason(self):
        """Only an admin freezes an account, so «renew the subscription» would be no help."""
        arendator_api = APIClient()
        arendator_api.force_authenticate(self.arendator)

        def refusal():
            answer = arendator_api.post("/api/v1/cars/", {"name": "Spark"}, format="json")
            self.assertEqual(answer.status_code, 403)
            return answer.json()["detail"]

        User.objects.filter(pk=self.arendator.pk).update(is_frozen=True)
        self.arendator.refresh_from_db()
        self.assertIn("muzlatilgan", refusal())
        self.assertIn("administrator", refusal())

        User.objects.filter(pk=self.arendator.pk).update(
            is_frozen=False,
            trial_ends_at=timezone.now() - timedelta(days=1),
            expires_at=timezone.now() - timedelta(days=1),
        )
        self.arendator.refresh_from_db()
        self.assertIn("muddatingiz tugagan", refusal())
        self.assertNotIn("muzlatilgan", refusal())

    def test_admin_cannot_freeze_themselves(self):
        url = f"/api/v1/superadmin/arendators/{self.superadmin.pk}/toggle-freeze/"
        for data in ({"frozen": True}, {}):
            self.assertEqual(self.api.post(url, data, format="json").status_code, 400)


class BotButtonTests(SubscriptionReviewTests):
    """The same decision, taken with the buttons under the bot's message."""

    TEXT = "Yangi obuna so'rovi\nIzoh: <a href='https://evil'>chek</a>"

    def press(self, handler, action, admin_id=900001):
        callback = mock.AsyncMock()
        callback.from_user.id = admin_id
        callback.from_user.username = "boss"
        callback.data = f"{action}:{self.request.pk}"
        callback.message.text = self.TEXT
        async_to_sync(handler)(callback)
        return callback

    def test_the_second_admin_learns_that_it_is_decided(self):
        first = self.press(handle_sub_reject_callback, "sub_reject")
        edited = first.message.edit_text.await_args.args[0]
        self.assertIn("Rad etildi", edited)
        self.assertNotIn("<a href", edited)  # the note was written by the arendator

        second = self.press(handle_sub_approve_callback, "sub_approve")
        self.assertIn("allaqachon", second.answer.await_args.args[0])
        self.assertIn("Rad etildi", second.answer.await_args.args[0])
        second.message.edit_text.assert_not_awaited()
        self.assertIsNone(self.expiry())

    def test_only_an_admin_can_decide(self):
        self.press(handle_sub_approve_callback, "sub_approve", admin_id=900002)
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, SubscriptionRequest.Status.PENDING)


class RequestAdminTests(SubscriptionReviewTests):
    """Editing the status by hand looked like an approval but gave no subscription."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.superadmin)

    def test_a_request_cannot_be_edited_or_added_by_hand(self):
        url = reverse("admin:users_subscriptionrequest_change", args=[self.request.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {"status": "approved", "amount": 1, "user": self.other.pk})
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, SubscriptionRequest.Status.PENDING)
        self.assertEqual(self.request.amount, 150_000)
        add = reverse("admin:users_subscriptionrequest_add")
        self.assertEqual(self.client.get(add).status_code, 403)

    def test_the_approve_action_still_grants_the_subscription(self):
        self.client.post(
            reverse("admin:users_subscriptionrequest_changelist"),
            {"action": "approve_requests", "_selected_action": [self.request.pk]},
        )
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, SubscriptionRequest.Status.APPROVED)
        self.assertGreater(self.expiry(), timezone.now() + timedelta(days=30))


class IncomeTests(SubscriptionReviewTests):
    """Money from subscriptions and the list of decided requests."""

    NOW = datetime(2026, 12, 24, 12)

    def decided(self, moment, status=SubscriptionRequest.Status.APPROVED, amount=150_000):
        return SubscriptionRequest.objects.create(
            user=self.arendator,
            amount=amount,
            status=status,
            reviewed_at=timezone.make_aware(moment) if moment else None,
        )

    def income(self):
        with mock.patch("django.utils.timezone.now", return_value=timezone.make_aware(self.NOW)):
            response = self.api.get(reverse("superadmin-income"))
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_by_month_in_tashkent_with_an_empty_month_between(self):
        self.decided(datetime(2026, 12, 1, 0, 30))  # still November in UTC
        self.decided(datetime(2026, 12, 20), amount=300_000)
        self.decided(datetime(2026, 10, 5))
        self.decided(datetime(2026, 11, 5), status=SubscriptionRequest.Status.REJECTED)

        self.assertEqual(
            self.income(),
            {
                "total": 600_000,
                "count": 3,
                "months": [
                    {"month": "2026-12", "amount": 450_000, "count": 2},
                    {"month": "2026-11", "amount": 0, "count": 0},
                    {"month": "2026-10", "amount": 150_000, "count": 1},
                ],
            },
        )

    def test_nothing_yet_is_an_empty_current_month(self):
        self.assertEqual(
            self.income(),
            {"total": 0, "count": 0, "months": [{"month": "2026-12", "amount": 0, "count": 0}]},
        )

    def test_twelve_months_at_most_while_the_total_is_for_all_time(self):
        self.decided(datetime(2024, 3, 5))

        data = self.income()

        self.assertEqual((data["total"], data["count"]), (150_000, 1))
        self.assertEqual(len(data["months"]), 12)
        self.assertEqual(data["months"][-1]["month"], "2026-01")

    def test_without_a_review_time_the_request_time_counts(self):
        SubscriptionRequest.objects.filter(pk=self.decided(None).pk).update(
            created_at=timezone.make_aware(datetime(2026, 11, 15))
        )

        self.assertEqual(
            self.income()["months"][1], {"month": "2026-11", "amount": 150_000, "count": 1}
        )

    def test_only_for_a_superadmin(self):
        self.api.force_authenticate(self.arendator)

        self.assertEqual(self.api.get(reverse("superadmin-income")).status_code, 403)
        self.assertIn(APIClient().get(reverse("superadmin-income")).status_code, (401, 403))

    def test_reviewed_lists_decided_requests_newest_decision_first(self):
        old = self.decided(datetime(2026, 10, 1))
        new = self.decided(datetime(2026, 12, 1), status=SubscriptionRequest.Status.REJECTED)

        def ids(state):
            response = self.api.get(reverse("superadmin-requests"), {"status": state})
            return [row["id"] for row in response.json()]

        self.assertEqual(ids("reviewed"), [new.id, old.id])
        self.assertEqual(ids("pending"), [self.request.id])
        self.assertEqual(ids("approved"), [old.id])

    def test_reviewed_stops_at_a_hundred(self):
        SubscriptionRequest.objects.bulk_create(
            SubscriptionRequest(user=self.arendator, status="approved", reviewed_at=timezone.now())
            for _ in range(101)
        )

        response = self.api.get(reverse("superadmin-requests"), {"status": "reviewed"})

        self.assertEqual(len(response.json()), 100)
