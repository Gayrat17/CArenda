"""Invite links end to end: raw Telegram updates go through the real router and database."""

from datetime import date
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import (
    AnswerCallbackQuery,
    EditMessageMedia,
    EditMessageText,
    SendMessage,
    SendPhoto,
)
from asgiref.sync import async_to_sync
from django.test import TestCase

from apps.bot.handlers import RegistrationStates, router
from apps.fleet.models import Car, Contract, Driver
from apps.fleet.services import unlink_driver_telegram_service
from apps.users.models import ArendatorTenant, User

Status = ArendatorTenant.Status
RENTER_ID = 8001

# A router can have only one parent, so every test here shares this dispatcher.
dispatcher = Dispatcher()
dispatcher.include_router(router)


class FakeTelegram(BaseSession):
    """Records Bot API calls instead of sending them, and refuses the ones it is told to."""

    def __init__(self):
        super().__init__()
        self.calls = []
        self.refused_methods = ()
        self.blocked_by = set()

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, self.refused_methods) or (
            getattr(method, "chat_id", None) in self.blocked_by
        ):
            raise TelegramForbiddenError(method=method, message="Forbidden")

    async def stream_content(self, *args, **kwargs):
        yield b""

    async def close(self):
        pass


class InviteTestCase(TestCase):
    def setUp(self):
        dispatcher.storage.storage.clear()
        self.telegram = FakeTelegram()
        self.bot = Bot(token="42:TEST", session=self.telegram)
        self.arendator = self.make_user(7001, "Salim Arendator", User.RoleChoices.ARENDATOR)

    def make_user(self, telegram_id, name, role=User.RoleChoices.IJARACHI, **extra):
        """Someone registered in the bot; telegram_phone="" is one who typed it in the app."""
        phone = f"+99890{telegram_id:07d}"
        fields = {
            "username": f"user_{telegram_id}",
            "phone": phone,
            "telegram_phone": phone,
            "is_registered": True,
            "is_onboarded": True,
            **extra,
        }
        return User.objects.create(telegram_id=telegram_id, full_name=name, role=role, **fields)

    # --- what a person does in Telegram ---

    def feed(self, telegram_id, name, **content):
        sender = {"id": telegram_id, "is_bot": False, "first_name": name}
        chat = {"id": telegram_id, "type": "private"}
        if "data" in content:
            message = {"message_id": 50, "date": content.pop("date"), "chat": chat, "text": "x"}
            update = {
                "callback_query": {
                    "id": "1",
                    "chat_instance": "1",
                    "from": sender,
                    "message": message,
                    **content,
                }
            }
        else:
            update = {
                "message": {
                    "message_id": 1,
                    "date": 1_700_000_000,
                    "chat": chat,
                    "from": sender,
                    **content,
                }
            }
        self.telegram.calls.clear()
        async_to_sync(dispatcher.feed_raw_update)(self.bot, {"update_id": 1, **update})

    def send_text(self, who, text):
        self.feed(*self.identity(who), text=text)

    def open_link(self, who, arendator=None):
        """Opens the invite link exactly as it was given to the arendator."""
        (arendator or self.arendator).refresh_from_db()
        link = (arendator or self.arendator).invite_link
        self.send_text(who, "/start " + parse_qs(urlparse(link).query)["start"][0])

    def share_contact(self, who, phone, owner_id=None):
        telegram_id, name = self.identity(who)
        contact = {
            "phone_number": phone,
            "first_name": name,
            "user_id": owner_id or telegram_id,
        }
        self.feed(telegram_id, name, contact=contact)

    def press(self, who, data, date=1_700_000_000):
        self.feed(*self.identity(who), data=data, date=date)

    @staticmethod
    def identity(who):
        return (who.telegram_id, who.full_name) if isinstance(who, User) else who

    # --- what the bot did ---

    def calls(self, *methods, to=None):
        return [
            c
            for c in self.telegram.calls
            if isinstance(c, methods) and (to is None or c.chat_id == to.telegram_id)
        ]

    def replies(self):
        return "\n".join(c.text for c in self.calls(SendMessage, EditMessageText))

    def alert(self):
        """Text of the popup shown to whoever pressed the button."""
        (answer,) = self.calls(AnswerCallbackQuery)
        return answer.text

    @staticmethod
    def buttons(call):
        rows = call.reply_markup.inline_keyboard if call.reply_markup else []
        return {b.text: b for row in rows for b in row}

    def state_of(self, telegram_id):
        context = dispatcher.fsm.get_context(self.bot, telegram_id, telegram_id)
        return async_to_sync(context.get_state)()

    def make_request(self, tenant, arendator=None):
        """A request waiting for an answer: from someone the arendator had refused before."""
        return ArendatorTenant.objects.create(
            arendator=arendator or self.arendator, tenant=tenant, status=Status.PENDING
        )

    def make_contract(self, driver):
        car = Car.objects.create(owner=self.arendator, name="Cobalt", plate_number="01A111AA")
        return Contract.objects.create(
            owner=self.arendator,
            car=car,
            driver=driver,
            car_price=Decimal(1000),
            annual_percent=Decimal(0),
            principal_amount=Decimal(1000),
            total_amount=Decimal(1000),
            monthly_amount=Decimal(100),
            months_count=10,
            payment_day=5,
            start_date=date(2026, 12, 1),
        )


class ArendatorInviteTests(InviteTestCase):
    def test_only_arendators_get_the_invite_menu(self):
        self.send_text(self.arendator, "/start")
        menu = self.calls(SendMessage)[-1]
        self.assertEqual(self.buttons(menu)["🤝 Ijarachi taklif qilish"].callback_data, "inv_menu")
        self.assertFalse([b for b in self.buttons(menu) if "Kutilayotgan" in b])

        self.make_request(self.make_user(RENTER_ID, "Ali"))
        self.send_text(self.arendator, "/start")
        menu = self.calls(SendMessage)[-1]
        self.assertIn("📥 Kutilayotgan so'rovlar (1)", self.buttons(menu))

        renter = User.objects.get(telegram_id=RENTER_ID)
        self.send_text(renter, "/start")
        for message in self.calls(SendMessage):
            keyboard = getattr(message.reply_markup, "inline_keyboard", None) or []
            self.assertNotIn("inv_menu", [b.callback_data for row in keyboard for b in row])
        for data in ("inv_menu", "inv_share"):
            self.press(renter, data)
            self.assertIn("faqat arendatorlar", self.alert())
            self.assertFalse(self.calls(SendPhoto, SendMessage))

    def test_invite_has_the_link_a_qr_code_and_ways_to_share_it(self):
        self.press(self.arendator, "inv_menu")

        link = f"https://t.me/C_arenda_bot?start=a_{self.arendator.invite_code}"
        (invite,) = self.calls(SendPhoto, to=self.arendator)
        self.assertIn(link, invite.caption)
        self.assertTrue(invite.photo.data.startswith(b"\x89PNG"))
        buttons = self.buttons(invite)
        self.assertEqual(buttons["📋 Nusxalash"].copy_text.text, link)
        self.assertEqual(buttons["📤 Ulashish"].callback_data, "inv_share")
        self.assertIn("🔄 Havolani yangilash", buttons)

    def test_share_gives_a_message_to_pass_on_to_the_renter(self):
        self.press(self.arendator, "inv_share")

        (invitation,) = self.calls(SendMessage, to=self.arendator)
        self.assertIn("Salim Arendator", invitation.text)
        self.assertIn(self.arendator.invite_link, invitation.text)
        # The arendator's own buttons (refresh, requests) are not for the renter.
        (button,) = self.buttons(invitation).values()
        self.assertEqual(button.url, self.arendator.invite_link)
        self.assertIsNone(button.callback_data)
        self.assertIn("ijarachingizga yuboring", self.alert())

    def test_link_is_still_sent_when_the_qr_photo_fails(self):
        self.telegram.refused_methods = SendPhoto
        with self.assertLogs("apps.bot.handlers", "WARNING"):
            self.press(self.arendator, "inv_menu")
        (invite,) = self.calls(SendMessage, to=self.arendator)
        self.assertIn(self.arendator.invite_link, invite.text)
        self.assertIn("📤 Ulashish", self.buttons(invite))

    def test_arendator_typing_ijarachi_gets_the_invite(self):
        self.send_text(self.arendator, "Ijarachi taklif qilish")
        (invite,) = self.calls(SendPhoto, to=self.arendator)
        self.assertIn(self.arendator.invite_link, invite.caption)

    def test_refresh_replaces_the_link_and_keeps_renters(self):
        approved = self.make_request(self.make_user(RENTER_ID, "Ali"))
        ArendatorTenant.objects.filter(pk=approved.pk).update(status=Status.APPROVED)
        waiting = self.make_request(self.make_user(8002, "Vali"))
        old_code = self.arendator.invite_code

        self.press(self.arendator, f"inv_new:{old_code}")

        self.arendator.refresh_from_db()
        self.assertNotEqual(self.arendator.invite_code, old_code)
        self.assertRegex(self.arendator.invite_code, r"^[A-Za-z0-9]{10,}$")
        (edited,) = self.calls(EditMessageMedia)
        self.assertIn(self.arendator.invite_link, edited.media.caption)
        self.assertNotIn(old_code, edited.media.caption)

        self.send_text((8003, "Yangi"), f"/start a_{old_code}")
        self.assertIn("noto'g'ri yoki eskirgan", self.replies())
        self.open_link((8003, "Yangi"))
        self.assertIn("Salim Arendator", self.replies())
        approved.refresh_from_db()
        waiting.refresh_from_db()
        self.assertEqual((approved.status, waiting.status), (Status.APPROVED, Status.PENDING))

    def test_refresh_pressed_twice_keeps_the_new_link(self):
        old_code = self.arendator.invite_code
        self.press(self.arendator, f"inv_new:{old_code}")
        new_code = User.objects.get(pk=self.arendator.pk).invite_code
        self.press(self.arendator, f"inv_new:{old_code}")
        self.assertIn("allaqachon yangilangan", self.alert())
        self.assertEqual(User.objects.get(pk=self.arendator.pk).invite_code, new_code)

    def test_nobody_else_can_refresh_a_link(self):
        code = self.arendator.invite_code
        other = self.make_user(7002, "Boshqa", User.RoleChoices.ARENDATOR)
        for presser in (other, self.make_user(RENTER_ID, "Ali"), (999, "Begona")):
            self.press(presser, f"inv_new:{code}")
            self.assertEqual(User.objects.get(pk=self.arendator.pk).invite_code, code)

    def test_pending_list_has_only_own_requests(self):
        other = self.make_user(7002, "Boshqa", User.RoleChoices.ARENDATOR)
        own = [self.make_request(self.make_user(8100 + i, f"Ijarachi {i}")) for i in range(11)]
        foreign = self.make_request(self.make_user(8200, "Birovniki"), other)

        self.press(self.arendator, "inv_pending")
        messages = self.calls(SendMessage)
        self.assertEqual({m.chat_id for m in messages}, {self.arendator.telegram_id})
        self.assertEqual(len(messages), 11)  # 10 requests and "1 more"
        self.assertIn("Yana 1 ta", messages[-1].text)
        self.assertEqual(
            [self.buttons(m)["✅ Tasdiqlash"].callback_data for m in messages[:10]],
            [f"inv_ok:{link.pk}" for link in own[:10]],
        )

        self.press(other, "inv_pending")
        (message,) = self.calls(SendMessage)
        self.assertEqual(
            self.buttons(message)["❌ Rad etish"].callback_data, f"inv_no:{foreign.pk}"
        )

        self.press(User.objects.get(telegram_id=8200), "inv_pending")
        self.assertIn("so'rovlar yo'q", self.alert())


class RenterConnectsTests(InviteTestCase):
    """Opening the link is the whole connection: no request, no approval."""

    def assert_connected(self, renter, arendator=None):
        arendator = arendator or self.arendator
        link = ArendatorTenant.objects.get(arendator=arendator, tenant=renter)
        self.assertEqual(link.status, Status.APPROVED)
        renter.refresh_from_db()
        driver = Driver.objects.get(owner=arendator, user=renter)
        self.assertEqual(driver.full_name, renter.full_name)
        self.assertTrue(driver.has_phone(renter.telegram_phone))
        return link

    def test_new_renter_registers_without_losing_the_code(self):
        newcomer = (RENTER_ID, "Ali <b>Valiyev</b>")
        self.open_link(newcomer)
        self.assertIn("Salim Arendator", self.replies())
        (prompt,) = self.calls(SendMessage)
        self.assertTrue(prompt.reply_markup.keyboard[0][0].request_contact)

        for text in ("998901112233", "arendator", "ijarachi", "/start"):  # none of these helps
            self.send_text(newcomer, text)
            self.assertIn("Telefon raqamni yuborish", self.replies(), text)
            self.assertEqual(
                self.state_of(RENTER_ID), RegistrationStates.waiting_for_renter_phone.state, text
            )
        self.assertFalse(User.objects.filter(telegram_id=RENTER_ID).exists())

        self.share_contact(newcomer, "998901112233")
        renter = User.objects.get(telegram_id=RENTER_ID)
        self.assertEqual(renter.role, User.RoleChoices.IJARACHI)
        self.assertTrue(renter.is_registered and renter.is_onboarded)
        self.assertEqual(renter.phone, "+998901112233")
        self.assertIsNone(renter.invite_code)
        self.assertIsNone(self.state_of(RENTER_ID))
        self.assertEqual(renter.linked_arendator, self.arendator)
        self.assertIsNone(renter.parent_owner)  # it would delete them with the arendator
        link = self.assert_connected(renter)

        self.assertIn("Salim Arendator</b> bilan bog'landingiz", self.replies())
        (notice,) = self.calls(SendMessage, to=self.arendator)
        self.assertIn("Yangi ijarachi bog'landi", notice.text)
        self.assertIn("Ali &lt;b&gt;Valiyev", notice.text)
        self.assertIn("+998901112233", notice.text)
        buttons = self.buttons(notice)
        self.assertEqual(
            buttons["❌ Bog'lanishni bekor qilish"].callback_data, f"inv_cut:{link.pk}"
        )
        self.assertNotIn("✅ Tasdiqlash", buttons)

    def test_registered_renter_only_opens_the_link(self):
        renter = self.make_user(RENTER_ID, "Ali")
        self.open_link(renter)
        self.assert_connected(renter)
        (answer,) = self.calls(SendMessage, to=renter)
        self.assertIn("bog'landingiz", answer.text)
        self.assertEqual(len(self.calls(SendMessage, to=self.arendator)), 1)

        self.open_link(renter)  # opened again: nothing new, and the arendator is not told twice
        self.assertIn("allaqachon bog'langansiz", self.replies())
        self.assertFalse(self.calls(SendMessage, to=self.arendator))
        (again,) = self.calls(SendMessage, to=renter)
        for reply in (answer, again):  # the link is also how they find their way into the app
            url = self.buttons(reply)["📱 To'lov jadvalimni ko'rish"].web_app.url
            self.assertTrue(url.endswith("/client"), url)
        self.assert_connected(renter)

    def test_someone_elses_contact_is_refused(self):
        self.open_link((RENTER_ID, "Ali"))
        self.share_contact((RENTER_ID, "Ali"), "998901112233", owner_id=555)
        self.assertIn("o'zingizning telefon raqamingizni", self.replies())
        self.assertFalse(User.objects.filter(telegram_id=RENTER_ID).exists())

    def test_cancel_leaves_the_invite(self):
        self.open_link((RENTER_ID, "Ali"))
        self.send_text((RENTER_ID, "Ali"), "❌ Bekor qilish")
        self.assertIsNone(self.state_of(RENTER_ID))
        self.send_text((RENTER_ID, "Ali"), "/start")
        self.assertEqual(
            self.state_of(RENTER_ID), RegistrationStates.waiting_for_owner_phone.state
        )

    def test_link_replaced_while_registering(self):
        self.open_link((RENTER_ID, "Ali"))
        self.press(self.arendator, f"inv_new:{self.arendator.invite_code}")
        self.share_contact((RENTER_ID, "Ali"), "998901112233")
        self.assertIn("noto'g'ri yoki eskirgan", self.replies())
        self.assertEqual(User.objects.get(telegram_id=RENTER_ID).role, User.RoleChoices.IJARACHI)
        self.assertFalse(ArendatorTenant.objects.exists())

    def test_wrong_codes_link_nobody(self):
        renter = self.make_user(RENTER_ID, "Ali")
        hidden = self.make_user(7003, "Bloklangan", User.RoleChoices.ARENDATOR, is_active=False)
        for code in (
            "",
            "AAAAAAAAAAAAAAAA",
            self.arendator.invite_code.swapcase(),  # codes are case-sensitive
            self.arendator.invite_code[:-1],
            "abc123",  # a too short code is not an invite
            str(self.arendator.pk),
            str(self.arendator.telegram_id),
            hidden.invite_code,
        ):
            self.send_text(renter, f"/start a_{code}")
            self.assertIn("noto'g'ri yoki eskirgan", self.replies(), code)
        self.assertFalse(ArendatorTenant.objects.exists())

    def test_wrong_link_does_not_interrupt_a_registration(self):
        self.open_link((RENTER_ID, "Ali"))
        self.send_text((RENTER_ID, "Ali"), "/start a_AAAAAAAAAAAAAAAA")
        self.share_contact((RENTER_ID, "Ali"), "998901112233")
        self.assertIn("Salim Arendator", self.replies())

    def test_own_link_does_not_link(self):
        self.open_link(self.arendator)
        self.assertIn("o'z taklif havolangiz", self.replies())
        self.assertFalse(ArendatorTenant.objects.exists())

    def test_refused_renter_needs_an_approval(self):
        renter = self.make_user(RENTER_ID, "Ali")
        link = self.make_request(renter)
        self.press(self.arendator, f"inv_no:{link.pk}")

        self.open_link(renter)
        self.assertIn("unga so'rov yuborildi", self.replies())
        (request,) = self.calls(SendMessage, to=self.arendator)
        self.assertEqual(
            {text: b.callback_data for text, b in self.buttons(request).items()},
            {"✅ Tasdiqlash": f"inv_ok:{link.pk}", "❌ Rad etish": f"inv_no:{link.pk}"},
        )

        self.open_link(renter)  # the link does not help, however often it is opened
        self.assertIn("hali ko'rib chiqmagan", self.replies())
        self.assertFalse(self.calls(SendMessage, to=self.arendator))
        self.assertEqual(ArendatorTenant.objects.get().status, Status.PENDING)
        self.assertFalse(Driver.objects.exists())

        self.press(self.arendator, f"inv_ok:{link.pk}")
        self.assert_connected(renter)

    def test_connection_is_saved_when_the_arendator_blocked_the_bot(self):
        self.telegram.blocked_by = {self.arendator.telegram_id}
        renter = self.make_user(RENTER_ID, "Ali")
        with self.assertLogs("apps.bot.handlers", "WARNING"):
            self.open_link(renter)
        self.assertIn("bog'landingiz", self.replies())
        self.assert_connected(renter)

    def test_typed_phone_must_be_confirmed_to_claim_an_existing_contract(self):
        driver = Driver.objects.create(
            owner=self.arendator, full_name="Ali", phone="+998 90 000 80 01"
        )
        contract = self.make_contract(driver)
        renter = self.make_user(RENTER_ID, "Ali", telegram_phone="")

        self.open_link(renter)
        self.assertEqual(
            self.state_of(RENTER_ID), RegistrationStates.waiting_for_renter_phone.state
        )
        driver.refresh_from_db()
        self.assertIsNone(driver.user)
        self.assertFalse(ArendatorTenant.objects.exists())

        self.share_contact(renter, renter.phone)
        self.assert_connected(renter)
        self.assertEqual(Driver.objects.get(owner=self.arendator, user=renter), driver)
        contract.refresh_from_db()
        self.assertEqual(contract.driver, driver)

    def test_arendator_sees_the_number_telegram_confirmed(self):
        someone_elses = "+998901234567"
        renter = self.make_user(RENTER_ID, "Ali", phone=someone_elses, telegram_phone="")
        self.open_link(renter)
        self.assertIn("telefon raqamingizni yuboring", self.replies())
        self.send_text(renter, "❌ Bekor qilish")
        self.share_contact(renter, "998907770011")
        User.objects.filter(pk=renter.pk).update(phone=someone_elses)  # typed once more
        self.open_link(renter)

        (notice,) = self.calls(SendMessage, to=self.arendator)
        self.assertIn("+998907770011", notice.text)
        self.assertNotIn(someone_elses, notice.text)
        self.assertEqual(Driver.objects.get().phone, "+998907770011")

    def test_unlinked_renter_needs_a_new_approval(self):
        renter = self.make_user(RENTER_ID, "Ali")
        driver = Driver.objects.create(
            owner=self.arendator, full_name="Ali", phone=renter.phone, user=renter
        )
        self.make_contract(driver)
        unlink_driver_telegram_service(owner=self.arendator, driver=driver)

        self.share_contact(renter, renter.phone)  # linked it by phone alone the first time
        self.assertIsNone(Driver.objects.get().user)
        self.open_link(renter)
        self.assertIsNone(Driver.objects.get().user)
        self.share_contact(renter, renter.phone)  # asking is not enough either
        self.assertIsNone(Driver.objects.get().user)

        self.press(self.arendator, f"inv_ok:{ArendatorTenant.objects.get().pk}")
        self.assertEqual(Driver.objects.get().user, renter)  # the record with the contract

    def test_rejected_renter_does_not_get_a_driver_by_phone(self):
        renter = self.make_user(RENTER_ID, "Ali")
        self.press(self.arendator, f"inv_no:{self.make_request(renter).pk}")
        own = Driver.objects.create(owner=self.arendator, full_name="Ali", phone=renter.phone)
        other = self.make_user(7002, "Boshqa", User.RoleChoices.ARENDATOR)
        elsewhere = Driver.objects.create(owner=other, full_name="Ali", phone=renter.phone)
        self.share_contact(renter, renter.phone)
        own.refresh_from_db()
        elsewhere.refresh_from_db()
        self.assertEqual((own.user, elsewhere.user), (None, renter))

    def test_one_renter_with_two_arendators(self):
        other = self.make_user(7002, "Karim Arendator", User.RoleChoices.ARENDATOR)
        renter = self.make_user(RENTER_ID, "Ali")
        for arendator in (self.arendator, other):
            self.open_link(renter, arendator)
            self.assert_connected(renter, arendator)

        self.assertEqual(
            set(ArendatorTenant.objects.values_list("arendator", "status")),
            {(self.arendator.pk, Status.APPROVED), (other.pk, Status.APPROVED)},
        )
        self.assertEqual(
            set(Driver.objects.filter(user=renter).values_list("owner", flat=True)),
            {self.arendator.pk, other.pk},
        )
        renter.refresh_from_db()
        self.assertEqual(renter.linked_arendator, self.arendator)

    def test_arendator_renting_elsewhere_keeps_their_role(self):
        tenant = self.make_user(7002, "Karim Arendator", User.RoleChoices.ARENDATOR)
        code = tenant.invite_code
        self.open_link(tenant)
        self.assert_connected(tenant)
        tenant.refresh_from_db()
        self.assertEqual(tenant.role, User.RoleChoices.ARENDATOR)
        self.assertEqual(tenant.invite_code, code)
        self.assertIsNone(tenant.linked_arendator)


class CancelConnectionTests(InviteTestCase):
    def setUp(self):
        super().setUp()
        self.renter = self.make_user(RENTER_ID, "Begona Odam")
        self.open_link(self.renter)
        self.link = ArendatorTenant.objects.get()

    def test_arendator_undoes_a_connection(self):
        self.press(self.arendator, f"inv_cut:{self.link.pk}")

        self.link.refresh_from_db()
        self.renter.refresh_from_db()
        self.assertEqual(self.link.status, Status.REJECTED)
        self.assertIsNone(self.renter.linked_arendator)
        self.assertFalse(Driver.objects.filter(user=self.renter).exists())
        (edited,) = self.calls(EditMessageText, to=self.arendator)
        self.assertIn("bekor qilindi", edited.text)
        self.assertFalse(self.buttons(edited))
        (notice,) = self.calls(SendMessage)
        self.assertEqual(notice.chat_id, RENTER_ID)
        self.assertIn("bekor qildi", notice.text)

        self.press(self.arendator, f"inv_cut:{self.link.pk}")  # pressed twice
        self.assertFalse(self.calls(SendMessage))
        self.open_link(self.renter)  # still has the link
        self.link.refresh_from_db()
        self.assertEqual(self.link.status, Status.PENDING)

    def test_nobody_else_can_undo_it(self):
        other = self.make_user(7002, "Boshqa", User.RoleChoices.ARENDATOR)
        for presser in (other, self.renter, (999, "Begona")):
            self.press(presser, f"inv_cut:{self.link.pk}")
            self.assertIn("sizga tegishli emas", self.alert())
            self.assertEqual(len(self.telegram.calls), 1)  # nothing about it leaks
        for link_id in (self.link.pk + 1, 10**30, "", "abc", "-1"):
            self.press(self.arendator, f"inv_cut:{link_id}")
            self.assertIn("topilmadi", self.alert())
        self.link.refresh_from_db()
        self.assertEqual(self.link.status, Status.APPROVED)

    def test_old_button_does_not_cut_a_renter_with_a_contract(self):
        driver = Driver.objects.get(user=self.renter)
        self.make_contract(driver)
        self.press(self.arendator, f"inv_cut:{self.link.pk}")
        self.assertIn("shartnoma bor", self.alert())
        self.assertEqual(len(self.telegram.calls), 1)
        self.link.refresh_from_db()
        driver.refresh_from_db()
        self.assertEqual((self.link.status, driver.user), (Status.APPROVED, self.renter))


class DecisionTests(InviteTestCase):
    def setUp(self):
        super().setUp()
        self.renter = self.make_user(RENTER_ID, "Ali <b>Valiyev</b>")
        self.link = self.make_request(self.renter)

    def status(self):
        return ArendatorTenant.objects.get(pk=self.link.pk).status

    def test_approve(self):
        self.press(self.arendator, f"inv_ok:{self.link.pk}")

        self.assertEqual(self.status(), Status.APPROVED)
        driver = Driver.objects.get(owner=self.arendator)
        self.assertEqual(
            (driver.user, driver.full_name, driver.phone),
            (self.renter, self.renter.full_name, self.renter.phone),
        )
        self.renter.refresh_from_db()
        self.assertEqual(self.renter.linked_arendator, self.arendator)
        self.assertIsNone(self.renter.parent_owner)  # it would delete them with the arendator
        (edited,) = self.calls(EditMessageText)
        self.assertEqual(edited.chat_id, self.arendator.telegram_id)
        self.assertIn("Tasdiqlandi", edited.text)
        self.assertIn("Ali &lt;b&gt;Valiyev", edited.text)
        self.assertNotIn("✅ Tasdiqlash", self.buttons(edited))
        (notice,) = self.calls(SendMessage)
        self.assertEqual(notice.chat_id, RENTER_ID)
        self.assertIn("so'rovingizni tasdiqladi", notice.text)

    def test_approval_uses_the_records_added_while_waiting(self):
        own = {"owner": self.arendator, "full_name": "Ali"}
        first = Driver.objects.create(**own, phone="90 000-80-01", notes="Pasport olindi")
        second = Driver.objects.create(
            **own, phone="+998901112233", secondary_phone=self.renter.phone
        )
        Driver.objects.create(**own, phone="+998901112244")  # another person
        other = self.make_user(7002, "Boshqa", User.RoleChoices.ARENDATOR)
        Driver.objects.create(owner=other, full_name="Ali", phone=self.renter.phone)

        self.press(self.arendator, f"inv_ok:{self.link.pk}")
        self.assertEqual(set(Driver.objects.filter(user=self.renter)), {first, second})
        self.assertEqual(Driver.objects.count(), 4)

    def test_reject(self):
        self.press(self.arendator, f"inv_no:{self.link.pk}")
        self.assertEqual(self.status(), Status.REJECTED)
        self.assertFalse(Driver.objects.exists())
        (notice,) = self.calls(SendMessage)
        self.assertEqual(notice.chat_id, RENTER_ID)
        self.assertIn("rad etdi", notice.text)

    def test_second_press_changes_nothing(self):
        for first, status in (("inv_ok", Status.APPROVED), ("inv_no", Status.REJECTED)):
            ArendatorTenant.objects.update(status=Status.PENDING)
            Driver.objects.all().delete()
            self.press(self.arendator, f"{first}:{self.link.pk}")
            drivers = Driver.objects.count()
            for second in ("inv_ok", "inv_no"):
                self.press(self.arendator, f"{second}:{self.link.pk}")
                self.assertEqual(self.status(), status)
                self.assertEqual(Driver.objects.count(), drivers)
                self.assertIn("allaqachon javob berilgan", self.alert())
                self.assertFalse(self.calls(SendMessage))  # the renter is not told again

    def test_only_the_arendator_of_the_request_decides(self):
        other = self.make_user(7002, "Boshqa", User.RoleChoices.ARENDATOR)
        for presser in (other, self.renter, (999, "Begona")):
            for action in ("inv_ok", "inv_no"):
                self.press(presser, f"{action}:{self.link.pk}")
                self.assertIn("sizga tegishli emas", self.alert())
                self.assertEqual(self.status(), Status.PENDING)
                self.assertEqual(len(self.telegram.calls), 1)  # nothing about it leaks

    def test_unknown_or_malformed_ids(self):
        for link_id in (self.link.pk + 1, 10**30, "", "abc", "-1", "1 OR 1=1"):
            self.press(self.arendator, f"inv_ok:{link_id}")
            self.assertIn("topilmadi", self.alert())
        self.assertEqual(self.status(), Status.PENDING)

    def test_button_under_an_old_message_works(self):
        # Telegram sends old messages without content, as InaccessibleMessage (date 0).
        self.press(self.arendator, f"inv_ok:{self.link.pk}", date=0)
        self.assertEqual(self.status(), Status.APPROVED)
        self.assertEqual(len(self.calls(EditMessageText)), 1)

    def test_decision_is_kept_when_the_renter_blocked_the_bot(self):
        self.telegram.blocked_by = {RENTER_ID}
        with self.assertLogs("apps.bot.handlers", "WARNING"):
            self.press(self.arendator, f"inv_ok:{self.link.pk}")
        self.assertEqual(self.status(), Status.APPROVED)


class PlainStartTests(InviteTestCase):
    def test_plain_start_still_registers_an_arendator(self):
        for command in ("/start", "/start salom"):
            newcomer = (9100 + len(command), "Yangi Arendator")
            self.send_text(newcomer, command)
            self.assertEqual(
                self.state_of(newcomer[0]), RegistrationStates.waiting_for_owner_phone.state
            )
            self.share_contact(newcomer, "998901234567")
            user = User.objects.get(telegram_id=newcomer[0])
            self.assertEqual(user.role, User.RoleChoices.ARENDATOR)
            self.assertIn("🤝 Ijarachi taklif qilish", self.buttons(self.calls(SendMessage)[-1]))
        self.assertFalse(ArendatorTenant.objects.exists())

    def test_new_user_typing_ijarachi_registers_as_a_renter(self):
        newcomer = (RENTER_ID, "Ali")
        self.send_text(newcomer, "Men ijarachiman")
        self.assertIn("taklif havolasini", self.replies())
        self.share_contact(newcomer, "998901112233")
        renter = User.objects.get(telegram_id=RENTER_ID)
        self.assertEqual(renter.role, User.RoleChoices.IJARACHI)
        self.assertTrue(renter.is_onboarded)
        self.assertIn("hali hisobingizga ulanmagan", self.replies())

    def test_start_tells_a_waiting_renter_whose_answer_is_expected(self):
        renter = self.make_user(RENTER_ID, "Ali")
        self.make_request(renter)
        self.send_text(renter, "/start")
        self.assertIn("so'rovingiz yuborilgan: <b>Salim Arendator</b>", self.replies())
        self.assertNotIn("ulanmagan", self.replies())

    def test_start_tells_an_unlinked_renter_how_to_connect_again(self):
        renter = self.make_user(RENTER_ID, "Ali")
        self.send_text(renter, "/start")
        self.assertIn("ulanmagan", self.replies())
        self.assertNotIn("rad etilgan yoki uzilgan", self.replies())

        driver = Driver.objects.create(
            owner=self.arendator, full_name="Ali", phone=renter.phone, user=renter
        )
        unlink_driver_telegram_service(owner=self.arendator, driver=driver)
        self.send_text(renter, "/start")
        self.assertIn("rad etilgan yoki uzilgan: Salim Arendator", self.replies())

    def test_renter_writing_about_their_arendator_stays_a_renter(self):
        renter = self.make_user(RENTER_ID, "Ali")
        for text in ("Arendatorim havola bermadi", "arendator", "🚗 Men Arendatorman"):
            self.send_text(renter, text)
            self.assertNotIn("Arendator sifatida", self.replies(), text)
            self.share_contact(renter, renter.phone)
            renter.refresh_from_db()
            self.assertEqual((renter.role, renter.invite_code), ("ijarachi", None), text)

    def test_contact_button_left_from_start_keeps_the_role_chosen_in_the_app(self):
        newcomer = (RENTER_ID, "Ali")
        self.send_text(newcomer, "/start")  # shows the contact button
        renter = self.make_user(RENTER_ID, "Ali", telegram_phone="")  # registers in the app
        driver = Driver.objects.create(owner=self.arendator, full_name="Ali", phone=renter.phone)
        self.share_contact(renter, renter.phone)
        renter.refresh_from_db()
        driver.refresh_from_db()
        self.assertEqual((renter.role, renter.telegram_phone), ("ijarachi", renter.phone))
        self.assertEqual(driver.user, renter)
        self.assertIsNone(self.state_of(RENTER_ID))

    def test_new_user_typing_arendator_still_registers_as_one(self):
        newcomer = (RENTER_ID, "Ali")
        self.send_text(newcomer, "arendator")
        self.assertIn("Arendator sifatida", self.replies())
        self.share_contact(newcomer, "998901112233")
        self.assertEqual(User.objects.get(telegram_id=RENTER_ID).role, User.RoleChoices.ARENDATOR)
