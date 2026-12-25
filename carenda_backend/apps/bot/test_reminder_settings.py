"""When the bot reminds of payments: each arendator's own choice, kept by the hourly run."""

from contextlib import nullcontext
from datetime import date, timedelta
from unittest import mock

from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError
from asgiref.sync import async_to_sync
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.bot.services import (
    preview_contract_reminder,
    send_arendator_overdue_notifications,
    send_ijarachi_payment_notifications,
    send_manual_reminder,
    send_scheduled_reminders,
)
from apps.fleet.models import Payment
from apps.fleet.test_home import FleetMixin, at, time_out
from apps.users.models import User, UserSetting

DUE = date(2026, 12, 20)


def days(count: int) -> date:
    return DUE + timedelta(days=count)


class ReminderMixin(FleetMixin):
    def setUp(self):
        cache.clear()
        self.owner = self.make_owner()
        self.bot = mock.MagicMock()
        self.bot.send_message = mock.AsyncMock()
        self.enterContext(mock.patch("apps.bot.services.asyncio.sleep", mock.AsyncMock()))

    def choose(self, owner=None, **fields):
        """The arendator's settings; nothing has been sent today yet."""
        UserSetting.objects.update_or_create(
            owner=owner or self.owner, defaults={"reminders_done_on": None, **fields}
        )

    def renter_id(self, contract) -> int:
        return contract.driver.user.telegram_id

    def sent(self) -> list[tuple[int, str]]:
        """(chat, text) of the messages since the last look."""
        messages = [
            (call.kwargs["chat_id"], call.kwargs["text"])
            for call in self.bot.send_message.call_args_list
        ]
        self.bot.send_message.reset_mock()
        return messages

    def chats(self) -> list[int]:
        return [chat for chat, _ in self.sent()]

    def remind_renters(self, day: date) -> int:
        """Sends the renters' reminders of the day; returns how many."""
        count = async_to_sync(send_ijarachi_payment_notifications)(self.bot, today=day)
        self.assertEqual(count, len(self.sent()))
        return count

    def hourly_run(self, day: date, hour: int) -> int:
        with at(day, hour):
            return async_to_sync(send_scheduled_reminders)(self.bot)


class RenterReminderRuleTests(ReminderMixin, TestCase):
    """Which days a renter is reminded on."""

    def days_reminded(self, first: int, last: int) -> list[int]:
        return [n for n in range(first, last + 1) if self.remind_renters(days(n))]

    def test_defaults_are_the_order_from_before_the_settings(self):
        self.make_contract(self.owner, "Cobalt", [(DUE, "100")])
        self.assertFalse(UserSetting.objects.filter(owner=self.owner).exists())
        self.assertEqual(self.days_reminded(-10, 4), [-7, 0, 1, 2, 3, 4])

    def test_days_before_the_due_date(self):
        self.make_contract(self.owner, "Cobalt", [(DUE, "100")])
        self.choose(reminder_days_before=3)
        self.assertEqual(self.days_reminded(-10, -4), [])
        async_to_sync(send_ijarachi_payment_notifications)(self.bot, today=days(-3))
        [(_, text)] = self.sent()
        self.assertIn("to'lov sanasiga 3 kun qoldi", text)
        self.assertEqual(self.days_reminded(-3, -1), [])

    def test_each_kind_can_be_switched_off(self):
        self.make_contract(self.owner, "Cobalt", [(DUE, "100")])
        self.choose(reminder_days_before=0)
        self.assertEqual(self.days_reminded(-10, 1), [0, 1])
        Payment.objects.update(last_notified_date=None)
        self.choose(reminder_days_before=0, reminder_on_due_day=False)
        self.assertEqual(self.days_reminded(-10, 2), [1, 2])
        Payment.objects.update(last_notified_date=None)
        self.choose(reminder_days_before=0, reminder_on_due_day=False, reminder_overdue_every=0)
        self.assertEqual(self.days_reminded(-10, 10), [])

    def test_late_payment_every_few_days(self):
        self.make_contract(self.owner, "Cobalt", [(DUE, "100")])
        self.choose(reminder_overdue_every=3)
        self.assertEqual(self.days_reminded(0, 10), [0, 1, 4, 7, 10])
        Payment.objects.update(last_notified_date=None)
        self.choose(reminder_overdue_every=7)
        self.assertEqual(self.days_reminded(1, 16), [1, 8, 15])

    def test_a_missed_day_is_made_up_for(self):
        self.make_contract(self.owner, "Cobalt", [(DUE, "100")])
        self.choose(reminder_overdue_every=7)
        self.assertEqual(self.days_reminded(1, 1), [1])
        # The bot was off on days 8 and 9; the next one is counted from the day it was sent
        self.assertEqual(self.days_reminded(10, 20), [10, 17])

    def test_several_late_months_come_on_one_day(self):
        self.make_contract(self.owner, "Cobalt", [(DUE, "100"), (days(31), "100")])
        self.choose(reminder_overdue_every=7, reminder_on_due_day=False, reminder_days_before=0)
        counts = {n: self.remind_renters(days(n)) for n in range(1, 47)}
        # On day 32 the second month has just become late: both are named, though the first one
        # was told only three days ago. From then on they stay together.
        self.assertEqual(
            {n: count for n, count in counts.items() if count},
            {1: 1, 8: 1, 15: 1, 22: 1, 29: 1, 32: 2, 39: 2, 46: 2},
        )

    def test_a_reminder_by_hand_counts_too(self):
        contract = self.make_contract(self.owner, "Cobalt", [(DUE, "100")])
        self.choose(reminder_overdue_every=3)
        self.assertEqual(self.days_reminded(1, 2), [1])
        with at(days(3)), mock.patch("apps.bot.services.Bot") as bot_class:
            bot_class.return_value.send_message = mock.AsyncMock()
            bot_class.return_value.session.close = mock.AsyncMock()
            send_manual_reminder(contract, preview_contract_reminder(contract)["text"])
        self.assertEqual(self.days_reminded(3, 9), [6, 9])

    def test_every_arendator_has_their_own_rule(self):
        other = self.make_owner("other", 700101)
        self.make_contract(self.owner, "Cobalt", [(DUE, "100")])
        theirs = self.make_contract(other, "Gentra", [(DUE, "100")])
        self.choose(reminder_on_due_day=False)
        self.choose(other)
        async_to_sync(send_ijarachi_payment_notifications)(self.bot, today=DUE)
        self.assertEqual(self.chats(), [self.renter_id(theirs)])

    def test_late_payments_are_marked_even_when_nobody_is_reminded(self):
        self.make_contract(self.owner, "Cobalt", [(DUE, "100")])
        self.choose(reminder_overdue_every=0)
        self.assertEqual(self.remind_renters(days(1)), 0)
        self.assertEqual(Payment.objects.get().status, Payment.Status.OVERDUE)

    def test_own_list_can_be_switched_off(self):
        other = self.make_owner("other", 700101)
        for owner in (self.owner, other):
            self.make_contract(owner, "Cobalt", [(DUE, "100")])
        self.choose(daily_summary=False)
        async_to_sync(send_arendator_overdue_notifications)(self.bot, today=days(1))
        self.assertEqual(self.chats(), [other.telegram_id])


class HourlyRunTests(ReminderMixin, TestCase):
    """What both schedulers do every hour."""

    def setUp(self):
        super().setUp()
        self.contract = self.make_contract(self.owner, "Cobalt", [(DUE, "100")])
        self.both = [self.owner.telegram_id, self.renter_id(self.contract)]

    def test_everybody_at_the_hour_they_have_chosen(self):
        evening = self.make_owner("evening", 700101)
        theirs = self.make_contract(evening, "Gentra", [(DUE, "100")])
        self.choose()
        self.choose(evening, reminder_hour=18)
        got = {hour: self.chats() for hour in range(24) if self.hourly_run(days(1), hour)}
        self.assertEqual(got, {9: self.both, 18: [evening.telegram_id, self.renter_id(theirs)]})
        # And again the next day
        got = {hour: self.chats() for hour in range(24) if self.hourly_run(days(2), hour)}
        self.assertEqual(sorted(got), [9, 18])

    def test_missed_hours_are_made_up_for_but_not_at_night(self):
        self.choose()
        for hour in (0, 6, 22, 23):
            self.assertEqual(self.hourly_run(days(1), hour), 0)
        self.assertEqual(self.hourly_run(days(1), 21), 2)

    def test_a_contract_entered_later_waits_for_tomorrow(self):
        self.choose()
        self.assertEqual(self.hourly_run(days(1), 9), 2)
        self.sent()
        new = self.make_contract(self.owner, "Gentra", [(days(-40), "100")])
        self.assertEqual(self.hourly_run(days(1), 14), 0)
        self.assertEqual(self.hourly_run(days(2), 9), 3)
        self.assertIn(self.renter_id(new), self.chats())

    def test_so_does_it_for_an_arendator_without_contracts_until_now(self):
        empty = self.make_owner("empty", 700101)
        self.choose(empty)
        self.hourly_run(days(1), 9)
        self.make_contract(empty, "Gentra", [(days(-40), "100")])
        self.sent()
        self.assertEqual(self.hourly_run(days(1), 10), 0)
        self.hourly_run(days(2), 9)
        self.assertIn(empty.telegram_id, self.chats())

    def test_an_arendator_who_joined_today_is_left_until_tomorrow(self):
        with at(days(1), 12):
            UserSetting.objects.create(owner=self.owner)
        self.assertEqual(self.hourly_run(days(1), 13), 0)
        self.assertEqual(self.hourly_run(days(2), 9), 2)

    def test_an_account_without_settings_is_reminded_from_the_next_day(self):
        self.assertEqual(self.hourly_run(days(1), 9), 0)
        self.assertEqual(self.hourly_run(days(2), 9), 2)

    def test_a_new_hour_on_the_same_day(self):
        self.choose()
        self.assertEqual(self.hourly_run(days(1), 9), 2)
        UserSetting.objects.update(reminder_hour=18)
        self.assertEqual(self.hourly_run(days(1), 18), 0)
        # Moved to an earlier hour before the old one has come: not lost, only late
        self.assertEqual(self.hourly_run(days(2), 12), 0)
        UserSetting.objects.update(reminder_hour=9)
        self.assertEqual(self.hourly_run(days(2), 13), 2)

    def test_no_answer_from_telegram_is_tried_again_in_an_hour(self):
        self.choose()

        async def renter_unreachable(chat_id, **kwargs):
            if chat_id != self.owner.telegram_id:
                raise TelegramNetworkError(method=mock.MagicMock(), message="timeout")

        self.bot.send_message.side_effect = renter_unreachable
        with self.assertLogs("apps.bot.services", level="ERROR"):
            self.assertEqual(self.hourly_run(days(1), 9), 1)
        self.sent()
        self.bot.send_message.side_effect = None
        self.assertEqual(self.hourly_run(days(1), 10), 1)
        self.assertEqual(self.chats(), [self.renter_id(self.contract)])
        self.assertEqual(self.hourly_run(days(1), 11), 0)

    def test_a_message_that_may_have_arrived_is_tried_only_once_more(self):
        """Telegram took it and did not answer in time: not the same message every hour."""
        self.choose()
        self.bot.send_message.side_effect = time_out
        tried = []
        for hour in (9, 10, 11, 12):
            with self.assertLogs("apps.bot.services") if hour < 11 else nullcontext():
                self.assertEqual(self.hourly_run(days(1), hour), 0)
            tried.append(self.chats())
        self.assertEqual(tried, [self.both, self.both, [], []])
        # The next day is a new one
        self.bot.send_message.side_effect = None
        self.assertEqual(self.hourly_run(days(2), 9), 2)

    def test_a_renter_who_blocked_the_bot_is_not_tried_again_that_day(self):
        self.choose(daily_summary=False)
        self.bot.send_message.side_effect = TelegramForbiddenError(
            method=mock.MagicMock(), message="Forbidden: bot was blocked by the user"
        )
        with self.assertLogs("apps.bot.services", level="ERROR"):
            self.assertEqual(self.hourly_run(days(1), 9), 0)
        self.sent()
        self.assertEqual(self.hourly_run(days(1), 10), 0)
        self.assertEqual(self.sent(), [])
        # It was not delivered, so a reminder by hand is still possible
        self.assertIsNone(Payment.objects.get().last_notified_date)

    def test_two_runs_at_once_send_everything_once(self):
        self.choose()

        async def the_other_run(**kwargs):
            self.bot.send_message.side_effect = None
            await send_scheduled_reminders(self.bot)

        self.bot.send_message.side_effect = the_other_run
        self.hourly_run(days(1), 9)
        self.assertEqual(self.chats(), self.both)
        self.assertEqual(self.hourly_run(days(1), 10), 0)

    def test_what_another_run_took_but_could_not_send_is_not_forgotten(self):
        self.choose(daily_summary=False)
        second = self.make_contract(self.owner, "Gentra", [(DUE, "100")]).payments.get()

        async def taken_meanwhile(**kwargs):
            await Payment.objects.filter(pk=second.pk).aupdate(last_notified_date=days(1))

        self.bot.send_message.side_effect = taken_meanwhile
        self.assertEqual(self.hourly_run(days(1), 9), 1)
        self.bot.send_message.side_effect = None
        # Telegram has not answered the other run, so it gave the message back
        Payment.objects.filter(pk=second.pk).update(last_notified_date=None)
        self.assertEqual(self.hourly_run(days(1), 10), 1)
        self.assertEqual(self.hourly_run(days(1), 11), 0)

    def test_one_part_failing_does_not_stop_the_other(self):
        self.choose()
        with (
            mock.patch(
                "apps.bot.services.build_overdue_summary_text", side_effect=RuntimeError("broken")
            ),
            self.assertLogs("apps.bot.services", level="ERROR"),
        ):
            self.assertEqual(self.hourly_run(days(1), 9), 1)
        self.assertEqual(self.chats(), [self.renter_id(self.contract)])
        self.assertEqual(self.hourly_run(days(1), 10), 1)
        self.assertEqual(self.chats(), [self.owner.telegram_id])

    def test_frozen_account_gets_nothing(self):
        self.choose()
        User.objects.filter(pk=self.owner.pk).update(is_frozen=True)
        self.assertEqual(self.hourly_run(days(1), 9), 0)


class ReminderSettingsAPITests(ReminderMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse("user-me")
        self.defaults = {
            "hour": 9,
            "days_before": 7,
            "on_due_day": True,
            "overdue_every": 1,
            "daily_summary": True,
        }

    def test_read_and_change_one_at_a_time(self):
        api = self.api(self.owner)
        self.assertEqual(api.get(self.url).json()["reminders"], self.defaults)
        answer = api.patch(self.url, {"reminders": {"hour": 18}}, format="json")
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.json()["reminders"], {**self.defaults, "hour": 18})
        answer = api.patch(
            self.url,
            {"reminders": {"days_before": 0, "overdue_every": 7, "daily_summary": False}},
            format="json",
        )
        expected = {
            "hour": 18,
            "days_before": 0,
            "on_due_day": True,
            "overdue_every": 7,
            "daily_summary": False,
        }
        self.assertEqual(answer.json()["reminders"], expected)
        saved = UserSetting.objects.get(owner=self.owner)
        self.assertEqual((saved.reminder_hour, saved.reminder_overdue_every), (18, 7))
        self.assertEqual(str(saved.default_annual_percent), "20.00")

    def test_together_with_the_other_settings(self):
        answer = self.api(self.owner).patch(
            self.url,
            {"default_annual_percent": "25", "reminders": {"on_due_day": False}},
            format="json",
        )
        self.assertEqual(answer.json()["default_annual_percent"], "25.00")
        self.assertIs(answer.json()["reminders"]["on_due_day"], False)

    def test_refuses_what_cannot_be_chosen(self):
        api = self.api(self.owner)
        for wrong in (
            {"hour": 6},
            {"hour": 22},
            {"hour": "tush"},
            {"days_before": 2},
            {"overdue_every": 2},
            {"on_due_day": "balki"},
        ):
            with self.subTest(wrong):
                answer = api.patch(self.url, {"reminders": wrong}, format="json")
                self.assertEqual(answer.status_code, 400)
        self.assertEqual(api.get(self.url).json()["reminders"], self.defaults)

    def test_a_renter_neither_sees_nor_changes_them(self):
        contract = self.make_contract(self.owner, "Cobalt", [(DUE, "100")])
        renter = contract.driver.user
        renter.linked_arendator = self.owner
        renter.save()
        api = self.api(renter)
        self.assertIsNone(api.get(self.url).json()["reminders"])
        answer = api.patch(self.url, {"reminders": {"hour": 18}}, format="json")
        self.assertEqual(answer.status_code, 403)
        self.assertFalse(UserSetting.objects.filter(reminder_hour=18).exists())
