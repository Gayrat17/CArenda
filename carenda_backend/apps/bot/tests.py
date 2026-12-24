from unittest.mock import AsyncMock, MagicMock

from django.test import TestCase, TransactionTestCase

from apps.bot.handlers import (
    RegistrationStates,
    get_client_miniapp_inline_keyboard,
    get_contact_request_keyboard,
    get_main_reply_keyboard,
    get_miniapp_inline_keyboard,
    get_role_selection_keyboard,
    handle_choose_owner,
    handle_choose_user,
    handle_contact,
    handle_owner_contact,
    handle_start,
    handle_subscription_info,
)
from apps.fleet.models import Driver
from apps.users.models import User, UserSetting
from apps.users.test_helpers import approve_driver


class MockFSMContext:
    def __init__(self):
        self.current_state = None
        self.data = {}

    async def clear(self):
        self.current_state = None
        self.data = {}

    async def set_state(self, state):
        self.current_state = state.state if hasattr(state, "state") else state

    async def get_state(self):
        return self.current_state

    async def update_data(self, **kwargs):
        self.data.update(kwargs)

    async def get_data(self):
        return self.data.copy()


class BotDualOnboardingTests(TestCase):
    def setUp(self):
        self.tg_user_mock = MagicMock()
        self.tg_user_mock.id = 111222333
        self.tg_user_mock.first_name = "Jamshid"
        self.tg_user_mock.last_name = "Karimov"
        self.tg_user_mock.username = "jamshid_tg"
        self.tg_user_mock.full_name = "Jamshid Karimov"

    async def test_start_unregistered_user_prompts_phone_contact_only(self):
        message = MagicMock()
        message.from_user = self.tg_user_mock
        message.answer = AsyncMock()
        state = MockFSMContext()

        await handle_start(message, state)

        # Should prompt only for phone contact with single button
        message.answer.assert_called_once()
        args, kwargs = message.answer.call_args
        self.assertIn("telefon raqamingizni tasdiqlang", args[0].lower())
        self.assertEqual(await state.get_state(), RegistrationStates.waiting_for_owner_phone.state)
        reply_markup = kwargs.get("reply_markup")
        self.assertIsNotNone(reply_markup)
        buttons = [b.text for row in reply_markup.keyboard for b in row]
        self.assertEqual(buttons, ["📱 Telefon raqamni yuborish"])
        self.assertTrue(reply_markup.one_time_keyboard)
        self.assertTrue(reply_markup.resize_keyboard)

    async def test_start_registered_owner_greets_and_cleans_reply_kb(self):
        user = await User.objects.acreate(
            username="owner_user",
            telegram_id=111222333,
            full_name="Jamshid Karimov",
            phone="+998901234567",
            role=User.RoleChoices.ARENDATOR,
            is_registered=True,
        )
        await UserSetting.objects.acreate(owner=user)

        message = MagicMock()
        message.from_user = self.tg_user_mock
        message.answer = AsyncMock()
        state = MockFSMContext()

        await handle_start(message, state)

        # First call removes any leftover reply keyboard
        self.assertGreaterEqual(message.answer.call_count, 2)
        clean_call_kwargs = message.answer.call_args_list[0][1]
        from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardRemove

        self.assertIsInstance(clean_call_kwargs.get("reply_markup"), ReplyKeyboardRemove)

        # Second call is welcome banner with Inline WebApp keyboard
        welcome_args = message.answer.call_args_list[1][0]
        welcome_kwargs = message.answer.call_args_list[1][1]
        self.assertIn("Carenda tizimiga xush kelibsiz!\n\nQuyidagi tugma", welcome_args[0])
        self.assertNotIn("🆔", welcome_args[0])
        self.assertIsInstance(welcome_kwargs.get("reply_markup"), InlineKeyboardMarkup)

    async def test_subscription_info_lists_role_and_plan(self):
        user = await User.objects.acreate(
            username="owner_user",
            telegram_id=111222333,
            full_name="Jamshid Karimov",
            phone="+998901234567",
            role=User.RoleChoices.ARENDATOR,
            is_registered=True,
        )
        message = MagicMock()
        message.from_user = self.tg_user_mock
        message.answer = AsyncMock()

        await handle_subscription_info(message)

        text = message.answer.call_args_list[0][0][0]
        self.assertIn(f"🛡 Rol: <b>{user.get_role_display()}</b>\n📦 Tarif:", text)
        self.assertNotIn("🆔", text)

    async def test_start_registered_user_driver_greets_with_schedule_miniapp(self):
        owner = await User.objects.acreate(
            username="owner_user",
            full_name="Owner Bek",
            role=User.RoleChoices.ARENDATOR,
        )
        await User.objects.acreate(
            username="driver_user",
            telegram_id=111222333,
            full_name="Haydovchi Bobur",
            phone="+998909876543",
            role=User.RoleChoices.USER,
            parent_owner=owner,
            is_registered=True,
        )

        message = MagicMock()
        message.from_user = self.tg_user_mock
        message.answer = AsyncMock()
        state = MockFSMContext()

        await handle_start(message, state)

        self.assertGreaterEqual(message.answer.call_count, 2)
        from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardRemove

        self.assertIsInstance(
            message.answer.call_args_list[0][1].get("reply_markup"), ReplyKeyboardRemove
        )
        self.assertIsInstance(
            message.answer.call_args_list[1][1].get("reply_markup"), InlineKeyboardMarkup
        )

    async def test_owner_onboarding_flow(self):
        state = MockFSMContext()

        # Step 1: User clicks "Men Arendatorman"
        message_role = MagicMock()
        message_role.from_user = self.tg_user_mock
        message_role.answer = AsyncMock()
        await handle_choose_owner(message_role, state)
        self.assertEqual(
            await state.get_state(),
            RegistrationStates.waiting_for_owner_phone.state,
        )

        # Step 2: User shares contact
        contact_mock = MagicMock()
        contact_mock.user_id = (
            self.tg_user_mock.id
        )  # the share-phone button sends the sender's own id
        contact_mock.phone_number = "998901234567"
        message_contact = MagicMock()
        message_contact.from_user = self.tg_user_mock
        message_contact.contact = contact_mock
        message_contact.answer = AsyncMock()

        await handle_owner_contact(message_contact, state)

        # Check DB
        user = await User.objects.aget(telegram_id=111222333)
        self.assertEqual(user.phone, "+998901234567")
        self.assertEqual(user.role, User.RoleChoices.ARENDATOR)
        self.assertTrue(user.is_registered)
        self.assertIsNotNone(user.invite_code)

        # UserSetting created
        setting_exists = await UserSetting.objects.filter(owner=user).aexists()
        self.assertTrue(setting_exists)

        # State cleared
        self.assertIsNone(await state.get_state())

        # ReplyKeyboard removed and inline WebApp sent
        self.assertGreaterEqual(message_contact.answer.call_count, 2)
        from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardRemove

        self.assertIsInstance(
            message_contact.answer.call_args_list[0][1].get("reply_markup"), ReplyKeyboardRemove
        )
        self.assertIsInstance(
            message_contact.answer.call_args_list[1][1].get("reply_markup"), InlineKeyboardMarkup
        )

    async def test_choose_user_explains_invite_link_and_waits_for_renter_phone(self):
        state = MockFSMContext()
        await state.set_state(RegistrationStates.waiting_for_owner_phone)
        await state.update_data(leftover="x")

        message = MagicMock()
        message.from_user = self.tg_user_mock
        message.answer = AsyncMock()
        await handle_choose_user(message, state)

        # The contact of a new user will register them as a renter, not as an arendator.
        self.assertEqual(
            await state.get_state(), RegistrationStates.waiting_for_renter_phone.state
        )
        self.assertEqual(await state.get_data(), {})
        message.answer.assert_called_once()
        args, kwargs = message.answer.call_args
        self.assertIn("havola", args[0])
        buttons = [b for row in kwargs["reply_markup"].keyboard for b in row]
        self.assertEqual(
            [b.text for b in buttons], ["📱 Telefon raqamni yuborish", "❌ Bekor qilish"]
        )
        self.assertTrue(buttons[0].request_contact)

    async def test_renter_contact_links_driver_with_matching_phone(self):
        owner = await User.objects.acreate(
            username="owner_salim",
            full_name="Salim Arendator",
            phone="+998901112233",
            role=User.RoleChoices.ARENDATOR,
            is_registered=True,
        )
        driver = await Driver.objects.acreate(
            owner=owner,
            full_name="Anvar Haydovchi",
            phone="+998 (90) 555-44-33",
            passport_info="AC1122334",
        )
        await User.objects.acreate(
            username="renter_anvar",
            telegram_id=self.tg_user_mock.id,
            role=User.RoleChoices.IJARACHI,
            is_registered=True,
            is_onboarded=True,
        )

        contact_mock = MagicMock()
        contact_mock.user_id = (
            self.tg_user_mock.id
        )  # the share-phone button sends the sender's own id
        contact_mock.phone_number = "998905554433"  # normalized match
        message = MagicMock()
        message.from_user = self.tg_user_mock
        message.contact = contact_mock
        message.answer = AsyncMock()

        await handle_contact(message, MockFSMContext())

        driver_user = await User.objects.aget(telegram_id=self.tg_user_mock.id)
        self.assertEqual(driver_user.role, User.RoleChoices.IJARACHI)
        self.assertEqual(driver_user.parent_owner_id, owner.id)
        self.assertTrue(driver_user.is_registered)

        await driver.arefresh_from_db()
        self.assertEqual(driver.user_id, driver_user.id)

        self.assertEqual(message.answer.call_count, 2)
        self.assertIn("qabul qilindi", message.answer.call_args_list[0][0][0])
        keyboard = message.answer.call_args_list[1][1]["reply_markup"]
        self.assertTrue(keyboard.inline_keyboard[0][0].web_app.url.endswith("/client"))

    async def test_contact_with_unmatched_phone_links_no_driver(self):
        owner = await User.objects.acreate(
            username="owner_aziz",
            full_name="Aziz Arendator",
            role=User.RoleChoices.ARENDATOR,
            is_registered=True,
        )
        driver = await Driver.objects.acreate(
            owner=owner,
            full_name="Boshqa Haydovchi",
            phone="+998901112233",
        )

        contact_mock = MagicMock()
        contact_mock.user_id = (
            self.tg_user_mock.id
        )  # the share-phone button sends the sender's own id
        contact_mock.phone_number = "998979999999"  # Does not match driver
        message = MagicMock()
        message.from_user = self.tg_user_mock
        message.contact = contact_mock
        message.answer = AsyncMock()

        await handle_contact(message, MockFSMContext())

        await driver.arefresh_from_db()
        self.assertIsNone(driver.user_id)
        user = await User.objects.aget(telegram_id=self.tg_user_mock.id)
        self.assertIsNone(user.parent_owner_id)
        self.assertIsNone(user.linked_arendator_id)

    async def test_general_contact_saves_phone_and_clears_reply_keyboard(self):
        user = await User.objects.acreate(
            telegram_id=self.tg_user_mock.id,
            username="onboarded_test_user",
            full_name="Test User",
            is_onboarded=True,
            is_registered=True,
        )
        state = MockFSMContext()
        contact_mock = MagicMock()
        contact_mock.phone_number = "+998907778899"
        contact_mock.user_id = self.tg_user_mock.id

        message = MagicMock()
        message.from_user = self.tg_user_mock
        message.contact = contact_mock
        message.answer = AsyncMock()

        await handle_contact(message, state)

        # Phone should be saved in DB
        await user.arefresh_from_db()
        self.assertEqual(user.phone, "+998907778899")

        # ReplyKeyboardRemove must be sent to destroy bottom keyboard
        self.assertEqual(message.answer.call_count, 2)
        from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardRemove

        self.assertIsInstance(
            message.answer.call_args_list[0][1].get("reply_markup"), ReplyKeyboardRemove
        )
        self.assertIn("qabul qilindi", message.answer.call_args_list[0][0][0])

        # Inline WebApp button must be sent
        self.assertIsInstance(
            message.answer.call_args_list[1][1].get("reply_markup"), InlineKeyboardMarkup
        )

    def test_keyboards_structure(self):
        role_kb = get_role_selection_keyboard()
        self.assertEqual(len(role_kb.keyboard[0]), 2)

        contact_kb = get_contact_request_keyboard()
        self.assertTrue(contact_kb.keyboard[0][0].request_contact)

        main_kb = get_main_reply_keyboard()
        self.assertEqual(len(main_kb.keyboard), 2)

        miniapp_kb = get_miniapp_inline_keyboard()
        self.assertIn("Carenda", miniapp_kb.inline_keyboard[0][0].text)

        client_miniapp_kb = get_client_miniapp_inline_keyboard()
        self.assertIn(
            "To'lov jadvalimni ko'rish",
            client_miniapp_kb.inline_keyboard[0][0].text,
        )
        self.assertTrue(client_miniapp_kb.inline_keyboard[0][0].web_app.url.endswith("/client"))

    async def test_fallback_text_does_not_treat_text_as_a_code(self):
        from apps.bot.handlers import handle_fallback_text

        state = MockFSMContext()
        message = MagicMock()
        message.from_user = self.tg_user_mock
        message.text = "CR-ABC123"
        message.answer = AsyncMock()

        # Unregistered sender: any text leads to the same phone prompt as /start
        await handle_fallback_text(message, state)

        self.assertEqual(await state.get_state(), RegistrationStates.waiting_for_owner_phone.state)
        message.answer.assert_called_once()
        self.assertIn("telefon raqamingizni tasdiqlang", message.answer.call_args[0][0].lower())

        # Sending someone else's contact card is rejected
        bad_contact = MagicMock()
        bad_contact.user_id = 999999999  # Different user
        bad_contact.phone_number = "998901239988"
        msg_bad_contact = MagicMock()
        msg_bad_contact.from_user = self.tg_user_mock
        msg_bad_contact.contact = bad_contact
        msg_bad_contact.answer = AsyncMock()
        await handle_contact(msg_bad_contact, state)
        self.assertIn("o'zingizning telefon raqamingizni", msg_bad_contact.answer.call_args[0][0])
        self.assertFalse(await User.objects.filter(telegram_id=self.tg_user_mock.id).aexists())

    async def test_fallback_text_offers_registered_renter_the_client_miniapp(self):
        from apps.bot.handlers import handle_fallback_text

        await User.objects.acreate(
            username="renter_fallback",
            telegram_id=self.tg_user_mock.id,
            phone="+998901239988",
            role=User.RoleChoices.IJARACHI,
            is_registered=True,
            is_onboarded=True,
        )
        message = MagicMock()
        message.from_user = self.tg_user_mock
        message.text = "CR-ABC123"
        message.answer = AsyncMock()

        await handle_fallback_text(message, MockFSMContext())

        message.answer.assert_called_once()
        keyboard = message.answer.call_args[1]["reply_markup"]
        self.assertTrue(keyboard.inline_keyboard[0][0].web_app.url.endswith("/client"))

    async def test_contact_without_user_id_cannot_claim_a_driver(self):
        """A contact card with no user_id (owner hides their number, or isn't on Telegram)
        carries an unverified phone: it must not link the matching driver to the sender."""
        from apps.bot.handlers import handle_general_contact, is_own_contact

        owner = await User.objects.acreate(
            username="victim_owner",
            telegram_id=555000111,
            role=User.RoleChoices.ARENDATOR,
            is_onboarded=True,
            is_registered=True,
            phone="+998900000001",
        )
        driver = await Driver.objects.acreate(
            owner=owner, full_name="Victim Driver", phone="+998907770011"
        )

        for user_id in (None, 999999999):
            contact = MagicMock(spec=["phone_number", "user_id"])
            contact.phone_number = "998907770011"
            contact.user_id = user_id
            msg = MagicMock()
            msg.from_user = self.tg_user_mock
            msg.contact = contact
            msg.answer = AsyncMock()
            self.assertFalse(is_own_contact(msg))

            await handle_general_contact(msg, MockFSMContext())

            self.assertIn("o'zingizning telefon raqamingizni", msg.answer.call_args[0][0])
            await driver.arefresh_from_db()
            self.assertIsNone(driver.user_id)
        self.assertFalse(await User.objects.filter(telegram_id=self.tg_user_mock.id).aexists())

    async def test_general_contact_does_not_bypass_unfinished_webapp_onboarding(self):
        from apps.bot.handlers import handle_general_contact

        # Simulates a user created via Mini App initData who has NOT finished /login onboarding yet
        user = await User.objects.acreate(
            username="pending_webapp_user",
            telegram_id=111222333,
            role=User.RoleChoices.ARENDATOR,
            is_onboarded=False,
            is_registered=False,
        )

        state = MockFSMContext()
        contact_mock = MagicMock()
        contact_mock.user_id = self.tg_user_mock.id
        contact_mock.phone_number = "998915119590"
        msg = MagicMock()
        msg.from_user = self.tg_user_mock
        msg.contact = contact_mock
        msg.answer = AsyncMock()

        await handle_general_contact(msg, state)

        refreshed = await User.objects.aget(id=user.id)
        self.assertEqual(refreshed.phone, "+998915119590")
        self.assertFalse(refreshed.is_onboarded)
        self.assertFalse(refreshed.is_registered)
        self.assertIn("Mini App ilovasiga qaytib", msg.answer.call_args[0][0])

    async def test_admin_command_access_control(self):
        from django.test import override_settings

        from apps.bot.handlers import handle_admin_command

        msg_unauth = MagicMock()
        msg_unauth.from_user = self.tg_user_mock
        msg_unauth.answer = AsyncMock()
        with override_settings(SUPERADMIN_TELEGRAM_IDS=[999888777], ADMIN_TELEGRAM_ID=None):
            await handle_admin_command(msg_unauth)
        self.assertIn("huquqi mavjud emas", msg_unauth.answer.call_args[0][0])

        msg_admin = MagicMock()
        msg_admin.from_user = self.tg_user_mock
        msg_admin.answer = AsyncMock()
        with override_settings(SUPERADMIN_TELEGRAM_IDS=[self.tg_user_mock.id]):
            await handle_admin_command(msg_admin)
        kb = msg_admin.answer.call_args[1]["reply_markup"]
        self.assertIn("Superadmin Panel", kb.inline_keyboard[0][0].text)
        self.assertTrue(kb.inline_keyboard[0][0].web_app.url.endswith("/superadmin"))
        super_user = await User.objects.aget(telegram_id=self.tg_user_mock.id)
        self.assertTrue(super_user.is_superuser)
        self.assertTrue(super_user.is_staff)


class IjarachiPaymentNotificationTests(TestCase):
    def setUp(self):
        from datetime import date
        from decimal import Decimal

        from apps.fleet.models import Car
        from apps.fleet.services import create_contract_service

        self.today = date(2026, 4, 10)
        self.owner = User.objects.create_user(
            username="owner_notif",
            telegram_id=1001001,
            full_name="Sardor Arendator",
            phone="+998901112233",
            role=User.RoleChoices.ARENDATOR,
            is_registered=True,
            is_onboarded=True,
            is_frozen=False,
        )
        self.client_user = User.objects.create_user(
            username="client_notif",
            telegram_id=555666777,
            full_name="Dilshod Mijoz",
            phone="+998909998877",
            role=User.RoleChoices.IJARACHI,
            is_registered=True,
            is_onboarded=True,
        )
        self.driver = Driver.objects.create(
            owner=self.owner,
            user=self.client_user,
            full_name="Dilshod Mijoz",
            phone="+998909998877",
        )
        approve_driver(self.driver)
        self.car = Car.objects.create(
            owner=self.owner,
            name="Chevrolet Cobalt",
            plate_number="01 A 777 AA",
            status=Car.Status.AVAILABLE,
        )
        self.contract = create_contract_service(
            owner=self.owner,
            car=self.car,
            driver=self.driver,
            car_price=Decimal("10000.00"),
            initial_payment=Decimal("0.00"),
            annual_percent=Decimal("0.00"),
            months_count=2,
            payment_day=10,
            start_date=date(2026, 3, 10),
        )
        self.p1, self.p2 = list(self.contract.payments.order_by("month_number"))
        self.p1.due_date = date(2026, 4, 17)
        self.p1.expected_amount = Decimal("500.00")
        self.p1.paid_amount = Decimal("0.00")
        self.p1.save()

        self.p2.due_date = date(2026, 5, 17)
        self.p2.expected_amount = Decimal("500.00")
        self.p2.paid_amount = Decimal("0.00")
        self.p2.save()

    async def test_7_days_before_sends_once_and_silent_on_days_6_to_1(self):
        from datetime import timedelta
        from decimal import Decimal

        from apps.bot.services import send_ijarachi_payment_notifications

        await self.p1.arefresh_from_db()
        self.p1.paid_amount = Decimal("100.00")
        await self.p1.asave(update_fields=["paid_amount"])

        bot = MagicMock()
        bot.send_message = AsyncMock()

        # Exactly 7 days before 2026-04-17 is 2026-04-10
        sent = await send_ijarachi_payment_notifications(bot, today=self.today)
        self.assertEqual(sent, 1)
        bot.send_message.assert_called_once()
        kwargs = bot.send_message.call_args.kwargs
        self.assertEqual(kwargs["chat_id"], 555666777)
        self.assertIn("🔔 Eslatma!", kwargs["text"])
        self.assertIn("Chevrolet Cobalt (01 A 777 AA)", kwargs["text"])
        self.assertIn("7 kun qoldi", kwargs["text"])
        self.assertIn("2026-04-17", kwargs["text"])
        self.assertIn("$400.00", kwargs["text"])
        self.assertIn("Sardor Arendator (+998901112233)", kwargs["text"])
        btn = kwargs["reply_markup"].inline_keyboard[0][0]
        self.assertEqual(btn.text, "🚗 Shartnomani ko'rish (Mini App)")
        self.assertTrue(btn.web_app.url.endswith("/client"))

        await self.p1.arefresh_from_db()
        self.assertEqual(self.p1.last_notified_date, self.today)
        self.assertTrue(self.p1.notified_7days_before)

        # Days 6..1 before due date must stay silent
        bot.send_message.reset_mock()
        for offset in range(1, 7):
            sent_later = await send_ijarachi_payment_notifications(
                bot, today=self.today + timedelta(days=offset)
            )
            self.assertEqual(sent_later, 0)
        bot.send_message.assert_not_called()

    async def test_due_date_today_and_same_day_deduplication(self):
        from datetime import date

        from apps.bot.services import send_ijarachi_payment_notifications

        bot = MagicMock()
        bot.send_message = AsyncMock()
        due_day = date(2026, 4, 17)

        first = await send_ijarachi_payment_notifications(bot, today=due_day)
        self.assertEqual(first, 1)
        text = bot.send_message.call_args.kwargs["text"]
        self.assertIn("📅 Bugun to'lov kuni!", text)
        self.assertIn("$500.00", text)
        self.assertIn("Sardor Arendator (+998901112233)", text)
        btn = bot.send_message.call_args.kwargs["reply_markup"].inline_keyboard[0][0]
        self.assertTrue(btn.web_app.url.endswith("/client"))

        # Running again on the exact same day is deduplicated via last_notified_date
        bot.send_message.reset_mock()
        second = await send_ijarachi_payment_notifications(bot, today=due_day)
        self.assertEqual(second, 0)
        bot.send_message.assert_not_called()

    async def test_overdue_marks_status_sends_daily_and_stops_when_paid(self):
        from datetime import date
        from decimal import Decimal

        from asgiref.sync import sync_to_async

        from apps.bot.services import send_ijarachi_payment_notifications
        from apps.fleet.models import Payment
        from apps.fleet.services import record_payment_service

        bot = MagicMock()
        bot.send_message = AsyncMock()

        day_1_late = date(2026, 4, 18)
        day_2_late = date(2026, 4, 19)
        day_3_after_pay = date(2026, 4, 20)

        self.assertEqual(await send_ijarachi_payment_notifications(bot, today=day_1_late), 1)
        text_1 = bot.send_message.call_args.kwargs["text"]
        self.assertIn("⚠️ To'lov muddati o'tib ketdi!", text_1)
        self.assertIn("1 kunga kechikmoqda", text_1)
        self.assertIn("2026-04-17", text_1)
        self.assertIn("$500.00", text_1)

        await self.p1.arefresh_from_db()
        self.assertEqual(self.p1.status, Payment.Status.OVERDUE)
        self.assertEqual(self.p1.last_notified_date, day_1_late)

        # Duplicate call same day -> 0 notifications
        bot.send_message.reset_mock()
        self.assertEqual(await send_ijarachi_payment_notifications(bot, today=day_1_late), 0)

        # Next day -> 1 overdue notification with 2 kunga kechikmoqda
        self.assertEqual(await send_ijarachi_payment_notifications(bot, today=day_2_late), 1)
        text_2 = bot.send_message.call_args.kwargs["text"]
        self.assertIn("2 kunga kechikmoqda", text_2)

        # Record full payment -> status PAID -> notifications stop immediately
        await sync_to_async(record_payment_service)(
            owner=self.owner,
            payment=self.p1,
            amount=Decimal("500.00"),
            comment="To'liq yopildi",
        )
        await self.p1.arefresh_from_db()
        self.assertEqual(self.p1.status, Payment.Status.PAID)

        bot.send_message.reset_mock()
        self.assertEqual(await send_ijarachi_payment_notifications(bot, today=day_3_after_pay), 0)
        bot.send_message.assert_not_called()

    async def test_postpone_clears_overdue_and_stops_notifications(self):
        from datetime import date
        from unittest.mock import patch

        from asgiref.sync import sync_to_async

        from apps.bot.services import send_ijarachi_payment_notifications
        from apps.fleet.models import Payment
        from apps.fleet.services import postpone_contract_payments_service

        bot = MagicMock()
        bot.send_message = AsyncMock()

        day_late = date(2026, 4, 19)
        self.assertEqual(await send_ijarachi_payment_notifications(bot, today=day_late), 1)
        await self.p1.arefresh_from_db()
        self.assertEqual(self.p1.status, Payment.Status.OVERDUE)

        with patch("apps.fleet.services.timezone.localdate", return_value=day_late):
            await sync_to_async(postpone_contract_payments_service)(
                owner=self.owner,
                payment=self.p1,
                comment="Kelishildi",
            )
        await self.p1.arefresh_from_db()
        self.assertEqual(self.p1.due_date, date(2026, 5, 10))
        self.assertEqual(self.p1.status, Payment.Status.PENDING)

        # No overdue alert on following day
        bot.send_message.reset_mock()
        self.assertEqual(
            await send_ijarachi_payment_notifications(bot, today=date(2026, 4, 20)), 0
        )
        bot.send_message.assert_not_called()

        # Re-qualifies cleanly for 7-days-before alert on 2026-05-03
        self.assertEqual(await send_ijarachi_payment_notifications(bot, today=date(2026, 5, 3)), 1)
        self.assertIn("7 kun qoldi", bot.send_message.call_args.kwargs["text"])

    async def test_excludes_frozen_owner_closed_contract_paid_and_unonboarded(self):
        from datetime import date
        from decimal import Decimal

        from apps.bot.services import send_ijarachi_payment_notifications
        from apps.fleet.models import Payment

        bot = MagicMock()
        bot.send_message = AsyncMock()
        due_day = date(2026, 4, 17)

        # Frozen Arendator -> 0 alerts
        self.owner.is_frozen = True
        await self.owner.asave(update_fields=["is_frozen"])
        self.assertEqual(await send_ijarachi_payment_notifications(bot, today=due_day), 0)
        self.owner.is_frozen = False
        await self.owner.asave(update_fields=["is_frozen"])

        # Closed contract -> 0 alerts
        self.contract.is_active = False
        await self.contract.asave(update_fields=["is_active"])
        self.assertEqual(await send_ijarachi_payment_notifications(bot, today=due_day), 0)
        self.contract.is_active = True
        await self.contract.asave(update_fields=["is_active"])

        # Un-onboarded Ijarachi -> 0 alerts
        self.client_user.is_onboarded = False
        self.client_user.is_registered = False
        await self.client_user.asave(update_fields=["is_onboarded", "is_registered"])
        self.assertEqual(await send_ijarachi_payment_notifications(bot, today=due_day), 0)

        # Missing phone -> 0 alerts
        self.client_user.is_onboarded = True
        self.client_user.is_registered = True
        self.client_user.phone = ""
        self.client_user.phone_number = ""
        await self.client_user.asave(
            update_fields=["is_onboarded", "is_registered", "phone", "phone_number"]
        )
        self.assertEqual(await send_ijarachi_payment_notifications(bot, today=due_day), 0)
        self.client_user.phone = "+998909998877"
        self.client_user.phone_number = "+998909998877"
        await self.client_user.asave(update_fields=["phone", "phone_number"])

        # paid_amount >= expected_amount -> 0 alerts even if status somehow not updated
        self.p1.paid_amount = Decimal("500.00")
        await self.p1.asave(update_fields=["paid_amount"])
        self.assertEqual(await send_ijarachi_payment_notifications(bot, today=due_day), 0)

        # status == PAID -> 0 alerts
        self.p1.paid_amount = Decimal("0.00")
        self.p1.status = Payment.Status.PAID
        await self.p1.asave(update_fields=["paid_amount", "status"])
        self.assertEqual(await send_ijarachi_payment_notifications(bot, today=due_day), 0)


class IjarachiCeleryTaskTests(TransactionTestCase):
    def test_celery_beat_schedule_and_send_payment_notifications_task(self):
        from datetime import date
        from decimal import Decimal
        from unittest.mock import patch

        from django.conf import settings
        from django.test import override_settings

        from apps.bot.tasks import send_payment_notifications
        from apps.fleet.models import Car
        from apps.fleet.services import create_contract_service

        self.assertEqual(settings.TIME_ZONE, "Asia/Tashkent")
        self.assertEqual(settings.CELERY_TIMEZONE, "Asia/Tashkent")
        self.assertIn("send_payment_notifications_morning", settings.CELERY_BEAT_SCHEDULE)
        entry = settings.CELERY_BEAT_SCHEDULE["send_payment_notifications_morning"]
        self.assertEqual(entry["task"], "apps.bot.tasks.send_payment_notifications")
        self.assertEqual(entry["schedule"].hour, {9})
        self.assertEqual(entry["schedule"].minute, {0})

        today = date(2026, 4, 10)
        owner = User.objects.create_user(
            username="owner_celery",
            telegram_id=2002002,
            full_name="Sardor Arendator",
            phone="+998901112233",
            role=User.RoleChoices.ARENDATOR,
            is_registered=True,
            is_onboarded=True,
            is_frozen=False,
        )
        client_user = User.objects.create_user(
            username="client_celery",
            telegram_id=666777888,
            full_name="Dilshod Mijoz",
            phone="+998909998877",
            role=User.RoleChoices.IJARACHI,
            is_registered=True,
            is_onboarded=True,
        )
        driver = Driver.objects.create(
            owner=owner,
            user=client_user,
            full_name="Dilshod Mijoz",
            phone="+998909998877",
        )
        car = Car.objects.create(
            owner=owner,
            name="Chevrolet Cobalt",
            plate_number="01 B 777 BB",
            status=Car.Status.AVAILABLE,
        )
        approve_driver(driver)
        contract = create_contract_service(
            owner=owner,
            car=car,
            driver=driver,
            car_price=Decimal("5000.00"),
            initial_payment=Decimal("0.00"),
            annual_percent=Decimal("0.00"),
            months_count=1,
            payment_day=17,
            start_date=date(2026, 3, 17),
        )
        payment = contract.payments.get()
        payment.due_date = date(2026, 4, 17)
        payment.expected_amount = Decimal("500.00")
        payment.save(update_fields=["due_date", "expected_amount"])

        with (
            override_settings(TELEGRAM_BOT_TOKEN="123456:TEST_TOKEN"),
            patch("apps.bot.tasks.Bot") as mock_bot_cls,
            patch("apps.bot.services.timezone.localdate", return_value=today),
        ):
            bot_inst = mock_bot_cls.return_value
            bot_inst.send_message = AsyncMock()
            bot_inst.session = MagicMock()
            bot_inst.session.close = AsyncMock()

            result = send_payment_notifications()
            self.assertEqual(result, 1)
            bot_inst.send_message.assert_called_once()


class ArendatorOverdueAlertDedupTests(TestCase):
    def setUp(self):
        from datetime import timedelta

        from django.utils import timezone

        IjarachiPaymentNotificationTests.setUp(self)
        self.p1.due_date = timezone.localdate() - timedelta(days=3)
        self.p1.save(update_fields=["due_date"])

    async def test_second_scheduler_run_same_day_does_not_resend(self):
        from apps.bot.services import send_arendator_overdue_notifications

        bot = MagicMock()
        bot.send_message = AsyncMock()

        self.assertEqual(await send_arendator_overdue_notifications(bot), 1)
        self.assertEqual(await send_arendator_overdue_notifications(bot), 0)
        bot.send_message.assert_called_once()
        self.assertEqual(bot.send_message.call_args.kwargs["chat_id"], 1001001)

    async def test_failed_send_is_released_for_retry(self):
        from apps.bot.services import send_arendator_overdue_notifications

        failing_bot = MagicMock()
        failing_bot.send_message = AsyncMock(side_effect=RuntimeError("network down"))
        self.assertEqual(await send_arendator_overdue_notifications(failing_bot), 0)

        bot = MagicMock()
        bot.send_message = AsyncMock()
        self.assertEqual(await send_arendator_overdue_notifications(bot), 1)


class RunbotDailySchedulerTests(TestCase):
    def _schedule(self, hour):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        from apscheduler.schedulers.asyncio import AsyncIOScheduler

        from apps.bot.management.commands.runbot import schedule_daily_alerts

        scheduler = AsyncIOScheduler(timezone="Asia/Tashkent")
        now = datetime(2026, 12, 10, hour, 30, tzinfo=ZoneInfo("Asia/Tashkent"))
        schedule_daily_alerts(scheduler, MagicMock(), now=now)
        return {job.id: job for job in scheduler.get_jobs()}

    def test_daily_job_runs_at_0900_tashkent_with_misfire_grace(self):
        jobs = self._schedule(hour=7)
        job = jobs["daily_overdue_alerts"]
        fields = {f.name: str(f) for f in job.trigger.fields}
        self.assertEqual((fields["hour"], fields["minute"]), ("9", "0"))
        self.assertEqual(str(job.trigger.timezone), "Asia/Tashkent")
        self.assertGreaterEqual(job.misfire_grace_time, 3600)
        self.assertTrue(job.coalesce)
        self.assertEqual(job.max_instances, 1)

    def test_no_catchup_before_0900(self):
        self.assertNotIn("daily_overdue_alerts_catchup", self._schedule(hour=8))

    def test_catchup_run_when_started_after_0900(self):
        jobs = self._schedule(hour=11)
        self.assertIn("daily_overdue_alerts_catchup", jobs)
        self.assertGreaterEqual(jobs["daily_overdue_alerts_catchup"].misfire_grace_time, 3600)


class DailyOverdueNotificationsIsolationTests(TestCase):
    async def test_ijarachi_part_runs_when_arendator_part_fails(self):
        from unittest.mock import patch

        from apps.bot.services import send_daily_overdue_notifications

        with (
            patch(
                "apps.bot.services.send_arendator_overdue_notifications",
                AsyncMock(side_effect=RuntimeError("db down")),
            ),
            patch(
                "apps.bot.services.send_ijarachi_payment_notifications",
                AsyncMock(return_value=2),
            ) as ijarachi,
            self.assertLogs("apps.bot.services", level="ERROR"),
        ):
            self.assertEqual(await send_daily_overdue_notifications(MagicMock()), 2)
        ijarachi.assert_awaited_once()


class RenterRelinkViaBotTests(TestCase):
    def setUp(self):
        self.tg = MagicMock()
        self.tg.id = 444555666
        self.tg.first_name = "Ali"
        self.tg.last_name = ""
        self.tg.username = "ali_tg"
        self.tg.full_name = "Ali"

    def _message(self, contact_phone=None):
        message = MagicMock()
        message.from_user = self.tg
        message.answer = AsyncMock()
        message.answer_photo = AsyncMock()
        if contact_phone:
            message.contact = MagicMock(phone_number=contact_phone, user_id=self.tg.id)
        return message

    async def test_start_offers_phone_button_to_renter_without_contract(self):
        await User.objects.acreate(
            username="renter_nolink",
            telegram_id=self.tg.id,
            phone="+998901110000",
            role=User.RoleChoices.IJARACHI,
            is_registered=True,
            is_onboarded=True,
        )
        message = self._message()
        await handle_start(message, MockFSMContext())

        last_kwargs = message.answer.call_args_list[-1][1]
        buttons = [b.text for row in last_kwargs["reply_markup"].keyboard for b in row]
        self.assertEqual(buttons, ["📱 Telefon raqamni yuborish"])

    async def test_start_does_not_nag_linked_renter(self):
        owner = await User.objects.acreate(username="own_l", role=User.RoleChoices.ARENDATOR)
        renter = await User.objects.acreate(
            username="renter_linked",
            telegram_id=self.tg.id,
            phone="+998901110000",
            role=User.RoleChoices.IJARACHI,
            parent_owner=owner,
            is_registered=True,
            is_onboarded=True,
        )
        await Driver.objects.acreate(
            owner=owner, full_name="Ali", phone="+998901110000", user=renter
        )
        message = self._message()
        await handle_start(message, MockFSMContext())
        for call in message.answer.call_args_list:
            self.assertNotIn("hali hisobingizga ulanmagan", call[0][0] if call[0] else "")

    async def test_shared_phone_keeps_arendator_role(self):
        other = await User.objects.acreate(username="other_ar", role=User.RoleChoices.ARENDATOR)
        me = await User.objects.acreate(
            username="me_ar",
            telegram_id=self.tg.id,
            phone="+998901110000",
            role=User.RoleChoices.ARENDATOR,
            is_registered=True,
            is_onboarded=True,
        )
        driver = await Driver.objects.acreate(owner=other, full_name="Men", phone="+998901110000")
        await handle_contact(self._message("+998901110000"), MockFSMContext())

        await me.arefresh_from_db()
        await driver.arefresh_from_db()
        self.assertEqual(me.role, User.RoleChoices.ARENDATOR)
        self.assertIsNone(me.parent_owner_id)
        self.assertEqual(driver.user_id, me.id)
