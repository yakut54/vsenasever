"""Сквозные тесты диалога на подставных БД и MAX API."""
import copy
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bot"))

import db  # noqa: E402
import handlers  # noqa: E402
import states  # noqa: E402
import texts  # noqa: E402
from config import Settings  # noqa: E402
from events import Contact, Event, Image  # noqa: E402
from max_api import MaxApiError  # noqa: E402

CHANNEL = -82258616640131


def make_settings(channel=CHANNEL):
    return Settings(
        database_url="x", max_bot_token="tok", webhook_secret="secret", webhook_path="/webhook",
        max_api_base="https://example.test/", ca_bundle="", api_timeout_sec=5, api_retries=1,
        manager_channel_id=channel, delivery_irkutsk_rub=500, draft_ttl_hours=24,
        updates_retention_days=30, log_level="INFO",
    )


class FakeClient:
    def __init__(self):
        self.sent: list[dict] = []
        self.edits: list[dict] = []
        self.answers: list[dict] = []
        self.fail_channel = False
        self.reject_photos = False
        self.fail_user = False
        self._n = 0

    async def send_message(self, *, user_id=None, chat_id=None, text=None, attachments=None,
                           fmt=None):
        if chat_id is not None and self.fail_channel:
            raise RuntimeError("channel down")
        if chat_id is not None and self.reject_photos and attachments:
            raise MaxApiError(400, "attachment.not.ready", "photo rejected")
        if user_id is not None and self.fail_user:
            raise MaxApiError(500, "server.error", "user down")
        self._n += 1
        mid = f"mid{self._n}"
        self.sent.append({
            "mid": mid, "user_id": user_id, "chat_id": chat_id,
            "text": text, "attachments": attachments, "fmt": fmt,
        })
        return mid

    async def edit_message(self, mid, *, text=None, attachments=None, fmt=None):
        self.edits.append({"mid": mid, "text": text, "attachments": attachments})

    async def answer_callback(self, callback_id, *, text=None, attachments=None, fmt=None,
                              notification=None):
        self.answers.append({
            "callback_id": callback_id, "text": text,
            "attachments": attachments, "notification": notification,
        })

    def last_user_text(self):
        return next(m["text"] for m in reversed(self.sent) if m["user_id"] is not None)


class FakeDB:
    def __init__(self):
        self.users: dict[int, dict] = {}
        self.convs: dict[int, dict] = {}
        self.orders: list[dict] = []
        self.next_id = 100

    async def upsert_user(self, pool, user_id, name):
        self.users.setdefault(user_id, {"phone": None, "city": None, "payer_type": None,
                                        "consent_at": None})
        self.users[user_id]["name"] = name

    async def get_profile(self, pool, user_id):
        return dict(self.users.get(user_id) or {}) or None

    async def save_profile(self, pool, user_id, *, phone=None, city=None, payer_type=None,
                           consent=False, inn=None, company_name=None, company_status=None):
        row = self.users.setdefault(user_id, {"phone": None, "city": None,
                                              "payer_type": None, "consent_at": None})
        for key, value in (("phone", phone), ("city", city), ("payer_type", payer_type),
                           ("inn", inn), ("company_name", company_name),
                           ("company_status", company_status)):
            if value is not None:
                row[key] = value
        if consent:
            row["consent_at"] = "yes"

    async def get_conversation(self, pool, user_id):
        row = self.convs.get(user_id)
        return copy.deepcopy(row) if row else None

    async def save_conversation(self, pool, user_id, state, data, screen_mid):
        self.convs[user_id] = copy.deepcopy(
            {"state": state, "data": data, "screen_mid": screen_mid}
        )

    async def reset_conversation(self, pool, user_id):
        self.convs.pop(user_id, None)

    async def create_order(self, pool, order):
        self.next_id += 1
        order = dict(order, id=self.next_id, status="new", manager_mid=None)
        self.orders.append(order)
        return self.next_id

    async def mark_order_delivered(self, pool, order_id, chat_id, mid):
        for order in self.orders:
            if order["id"] == order_id:
                order.update(status="sent", manager_chat_id=chat_id, manager_mid=mid)

    async def mark_order_error(self, pool, order_id, error):
        for order in self.orders:
            if order["id"] == order_id:
                order["delivery_error"] = error

    async def pending_orders(self, pool, limit, max_age_days):
        return [o for o in self.orders if o.get("manager_mid") is None][:limit]


PATCHED = ("upsert_user", "get_profile", "save_profile", "get_conversation",
           "save_conversation", "reset_conversation", "create_order",
           "mark_order_delivered", "mark_order_error", "pending_orders")


class FlowTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fake_db = FakeDB()
        self.fake_client = FakeClient()
        self.patchers = [
            mock.patch.object(db, name, getattr(self.fake_db, name)) for name in PATCHED
        ]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.bot = handlers.Bot(make_settings(), pool=None, client=self.fake_client)
        self.uid = 555

    # --- помощники -----------------------------------------------------

    def start(self):
        return Event("start", self.uid, "Иван Петров")

    def msg(self, text="", images=(), contact=None, unsupported=False):
        return Event("message", self.uid, "Иван Петров", text=text,
                     images=tuple(images), contact=contact,
                     has_unsupported=unsupported)

    async def click(self, payload):
        conv = self.fake_db.convs.get(self.uid) or {}
        event = Event("callback", self.uid, "Иван Петров", callback_id="cb",
                      payload=payload, message_mid=conv.get("screen_mid"))
        await self.bot.handle({"update_type": "message_callback"}, event)

    async def say(self, text="", images=(), contact=None, unsupported=False):
        await self.bot.handle({"update_type": "message_created"},
                              self.msg(text, images, contact, unsupported))

    async def run_to_params(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.IDLE)
        self.assertIn("автозапчаст", self.fake_client.last_user_text())

        await self.click("start|quick")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARTS)
        await self.say("Форсунка 4M51, 4 шт")
        await self.click("parts|next")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARAMS)

    async def run_to_review(self):
        await self.run_to_params()
        await self.click("params|next")
        await self.say("Иркутск")
        await self.say("+79990001122")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.REVIEW)

    async def run_to_org_inn(self):
        """Плательщик «Организация» → город → телефон → шаг ИНН."""
        await self.run_to_params()
        await self.click("params|payer")
        await self.click("pick|set:Организация (безнал)")
        await self.click("params|next")
        await self.say("Иркутск")
        await self.say("+79990001122")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.INPUT_INN)

    # --- сценарии ------------------------------------------------------

    async def test_quick_request_full_flow(self):
        await self.run_to_params()
        await self.click("params|term")
        await self.click("pick|set:7–14 дней")
        self.assertEqual(self.fake_db.convs[self.uid]["data"]["term"], "7–14 дней")

        await self.click("params|term")
        await self.click("pick|set:Из Китая (40–60)")
        self.assertEqual(self.fake_db.convs[self.uid]["data"]["term"], "Из Китая (40–60)")

        await self.click("params|quality")
        await self.click("pick|set:Только оригинал")
        self.assertEqual(self.fake_db.convs[self.uid]["data"]["quality"], "Только оригинал")

        await self.click("params|tech_type")
        await self.click("pick|set:Грузовые")
        self.assertEqual(self.fake_db.convs[self.uid]["data"]["tech_type"], "Грузовые")

        await self.click("params|next")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.CITY)
        await self.say("Иркутск")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PHONE)

        await self.say("+7 (999) 000-11-22")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.REVIEW)
        review = self.fake_client.last_user_text()
        self.assertIn("Проверьте заявку", review)
        self.assertIn("+79990001122", review)
        self.assertIn("Иркутск", review)

        await self.click("review|send")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.IDLE)
        accepted = next(m for m in reversed(self.fake_client.sent) if m["user_id"] is not None)
        self.assertEqual(conv["screen_mid"], accepted["mid"])
        self.assertIn("inline_keyboard", accepted["attachments"][0]["type"])

        order = self.fake_db.orders[0]
        self.assertEqual(order["city"], "Иркутск")
        self.assertEqual(order["phone"], "+79990001122")
        self.assertEqual(order["items"], "Форсунка 4M51, 4 шт")
        self.assertEqual(order["quality"], "Только оригинал")
        self.assertEqual(order["tech_type"], "Грузовые")
        self.assertEqual(order["status"], "sent")
        self.assertEqual(order["manager_chat_id"], CHANNEL)

        card = next(m for m in self.fake_client.sent if m["chat_id"] == CHANNEL)
        self.assertIn("Заявка №101", card["text"])
        self.assertIn("+79990001122", card["text"])
        self.assertIn("Иркутск", card["text"])
        self.assertIn("user_id 555", card["text"])
        self.assertNotIn("@", card["text"])
        self.assertIn("Форсунка 4M51", card["text"])
        self.assertIn("<b>🚚 Техника:</b> Грузовые", card["text"])
        self.assertEqual(card["fmt"], "html")

        self.assertIn(f"Заявка №{order['id']} принята", self.fake_client.last_user_text())
        self.assertIn("оформить ещё одну заявку", self.fake_client.last_user_text())
        self.assertIn("позвонит", self.fake_client.last_user_text())
        self.assertNotIn("в этот чат", self.fake_client.last_user_text())
        self.assertEqual(self.fake_db.users[self.uid]["consent_at"], "yes")

    async def test_direct_message_from_idle_shows_list(self):
        await self.bot.handle({"update_type": "message_created"}, self.msg("Стойка амортизатора"))
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.PARTS)
        self.assertEqual(conv["data"]["items"], ["Стойка амортизатора"])
        self.assertEqual(len(self.fake_client.sent), 1)
        self.assertIn("Список запчастей", self.fake_client.sent[0]["text"])

    async def test_insult_from_idle_is_not_a_part(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.say("пошёл на хуй")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.PARTS)
        self.assertEqual(conv["data"]["items"], [])
        self.assertIn("Не разобрал", self.fake_client.last_user_text())
        self.assertIn("по одной в строке", self.fake_client.last_user_text())

    async def test_greeting_mixed_with_part_keeps_part(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.say("привет\nФорсунка 4M51")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.PARTS)
        self.assertEqual(conv["data"]["items"], ["Форсунка 4M51"])
        self.assertIn("Не разобрал", self.fake_client.last_user_text())

    def test_junk_words_are_not_parts(self):
        junk = self.bot.settings.junk_words
        for line in ("привет", "тест", "ок", "гавно", "да", "пошёл на хуй",
                     "ехали", "поехали", "давай", "изменить", "отменить"):
            self.assertFalse(handlers._looks_like_part(line, junk), line)
        for line in ("Форсунка 4M51", "1234", "фильтр масляный", "колодки WVA 29087"):
            self.assertTrue(handlers._looks_like_part(line, junk), line)

    async def test_photo_on_review_is_added_to_order(self):
        await self.run_to_review()
        await self.say("", images=[Image("tok9")])
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.REVIEW)
        self.assertEqual(conv["data"]["images"], ["tok9"])
        review = self.fake_client.last_user_text()
        self.assertIn("Проверьте заявку", review)
        self.assertIn("Фото: 1", review)

        await self.click("review|send")
        order = self.fake_db.orders[0]
        self.assertEqual(order["images"], ["tok9"])
        card = next(m for m in self.fake_client.sent if m["chat_id"] == CHANNEL)
        self.assertEqual(card["attachments"][0]["payload"]["token"], "tok9")

    async def test_part_text_on_review_is_added(self):
        await self.run_to_review()
        await self.say("Тормозные колодки")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.REVIEW)
        self.assertEqual(conv["data"]["items"][-1], "Тормозные колодки")
        self.assertIn("Тормозные колодки", self.fake_client.last_user_text())
        self.assertIn("Проверьте заявку", self.fake_client.last_user_text())

    async def test_junk_on_review_stays_on_review(self):
        await self.run_to_review()
        items_before = list(self.fake_db.convs[self.uid]["data"]["items"])
        await self.say("тест")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.REVIEW)
        self.assertEqual(conv["data"]["items"], items_before)
        self.assertIn("Не разобрал", self.fake_client.last_user_text())

    async def test_tech_branch_with_photos(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.click("start|tech")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.TECH_TYPE)

        await self.click("tech|set:truck")
        self.assertEqual(self.fake_db.convs[self.uid]["data"]["tech_type"], "Грузовые")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.BRAND)

        await self.click("brand|set:howo")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.IDENT_KIND)

        await self.click("ident|set:vin")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.IDENT_VALUE)
        await self.say("LZZ5BLSB9KA123456")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARTS)

        await self.say("", images=[Image("tok1"), Image("tok2")])
        self.assertEqual(self.fake_db.convs[self.uid]["data"]["images"], ["tok1", "tok2"])
        await self.say("Тормозные колодки")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARTS)

        # Фото тоже дополняют список, если отправлены уже на экране параметров.
        await self.click("parts|next")
        await self.say("", images=[Image("tok3")])
        self.assertEqual(self.fake_db.convs[self.uid]["data"]["images"],
                         ["tok1", "tok2", "tok3"])
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARAMS)

        await self.click("params|next")
        await self.say("Усть-Кут")
        await self.say("89990001122")
        # VIN из ветки подбора виден на экране проверки до отправки.
        self.assertIn("VIN: LZZ5BLSB9KA123456", self.fake_client.last_user_text())
        await self.click("review|send")

        order = self.fake_db.orders[0]
        self.assertEqual(order["tech_type"], "Грузовые")
        self.assertEqual(order["brand"], "Howo")
        self.assertEqual(order["ident_kind"], "VIN")
        self.assertEqual(order["ident_value"], "LZZ5BLSB9KA123456")
        self.assertEqual(order["city"], "Усть-Кут")

        card = next(m for m in self.fake_client.sent if m["chat_id"] == CHANNEL)
        tokens = [a["payload"]["token"] for a in card["attachments"]]
        self.assertEqual(tokens, ["tok1", "tok2", "tok3"])
        self.assertIn("<b>🔖 VIN:</b> LZZ5BLSB9KA123456", card["text"])

    async def test_light_car_skips_brand(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.click("start|tech")
        await self.click("tech|set:car")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.IDENT_KIND)
        self.assertNotIn("brand", self.fake_db.convs[self.uid]["data"])

    async def test_skip_everything(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.click("start|tech")
        await self.click("tech|skip")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.IDENT_KIND)
        await self.click("ident|skip")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARTS)

    async def test_contact_button(self):
        await self.run_to_params()
        await self.click("params|next")
        await self.say("Иркутск")
        await self.say(contact=Contact("+79990001122", True))
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.REVIEW)
        await self.click("review|send")
        self.assertEqual(self.fake_db.orders[0]["phone"], "+79990001122")

    async def test_existing_profile_goes_to_review(self):
        self.fake_db.users[self.uid] = {"phone": "+79990001122", "city": "Иркутск",
                                        "payer_type": "Физлицо", "consent_at": "yes"}
        await self.run_to_params()
        await self.click("params|next")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.REVIEW)
        review = self.fake_client.last_user_text()
        self.assertIn("+79990001122", review)
        self.assertIn("Иркутск", review)
        await self.click("review|send")
        self.assertEqual(len(self.fake_db.orders), 1)
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.IDLE)

    async def test_review_city_asks_city(self):
        self.fake_db.users[self.uid] = {"phone": "+79990001122", "city": "Иркутск",
                                        "payer_type": None, "consent_at": None}
        await self.run_to_params()
        await self.click("params|next")
        await self.click("review|city")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.CITY)

    async def test_review_phone_asks_phone(self):
        await self.run_to_params()
        await self.click("params|next")
        await self.say("Иркутск")
        await self.say("+79990001122")
        await self.click("review|phone")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PHONE)
        buttons = self.fake_client.sent[-1]["attachments"][0]["payload"]["buttons"]
        self.assertEqual(buttons[0][0]["type"], "request_contact")

    async def test_param_picker_selects_tech(self):
        await self.run_to_params()
        await self.click("params|tech_type")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARAM_PICK)
        # Пикер: «Не указана» + три техники + «Назад».
        picker = self.fake_client.sent[-1]["attachments"][0]["payload"]["buttons"]
        self.assertEqual(
            [row[0]["text"] for row in picker],
            ["✓ Не указана", "Грузовые", "Спецтехника", "Легковые", "↩️ Назад"],
        )

        await self.click("pick|set:Грузовые")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.PARAMS)
        self.assertEqual(conv["data"]["tech_type"], "Грузовые")
        self.assertIn("Техника: Грузовые", self.fake_client.last_user_text())

    async def test_param_picker_back_keeps_value(self):
        await self.run_to_params()
        before = self.fake_db.convs[self.uid]["data"]["term"]
        await self.click("params|term")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARAM_PICK)
        await self.click("pick|back")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.PARAMS)
        self.assertEqual(conv["data"]["term"], before)

    async def test_param_picker_marks_current(self):
        await self.run_to_params()
        await self.click("params|tech_type")
        await self.click("pick|set:Грузовые")
        await self.click("params|tech_type")
        buttons = self.fake_client.sent[-1]["attachments"][0]["payload"]["buttons"]
        self.assertEqual(buttons[1][0]["text"], "✓ Грузовые")

    async def test_param_picker_can_clear_tech(self):
        await self.run_to_params()
        await self.click("params|tech_type")
        await self.click("pick|set:Грузовые")
        await self.click("params|tech_type")
        await self.click("pick|set:")
        self.assertEqual(self.fake_db.convs[self.uid]["data"]["tech_type"], "")

    async def test_org_payer_asks_inn(self):
        await self.run_to_org_inn()
        buttons = self.fake_client.sent[-1]["attachments"][0]["payload"]["buttons"]
        self.assertEqual(buttons[0][0]["text"], "⏭ Пропустить")

    async def test_inn_skip(self):
        await self.run_to_org_inn()
        await self.click("inn|skip")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.REVIEW)
        self.assertNotIn("inn", conv["data"])
        self.assertIn("Проверьте заявку", self.fake_client.last_user_text())

    async def test_inn_input_valid(self):
        await self.run_to_org_inn()
        await self.say("7707083893")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.REVIEW)
        self.assertEqual(conv["data"]["inn"], "7707083893")
        self.assertIn("7707083893", self.fake_client.last_user_text())

    async def test_inn_input_invalid_stays(self):
        await self.run_to_org_inn()
        await self.say("123")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.INPUT_INN)
        self.assertEqual(self.fake_client.last_user_text(), texts.INN_INVALID)

    async def test_inn_repeat_customer_skips_step(self):
        self.fake_db.users[self.uid] = {
            "phone": "+79990001122", "city": "Иркутск", "payer_type": "Физлицо",
            "consent_at": None, "inn": "7707083893", "company_name": "ООО Тест",
            "company_status": "ACTIVE",
        }
        await self.run_to_params()
        await self.click("params|payer")
        await self.click("pick|set:Организация (безнал)")
        await self.click("params|next")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.REVIEW)
        self.assertIn("7707083893", self.fake_client.last_user_text())

    async def test_review_has_inn_button(self):
        await self.run_to_org_inn()
        await self.say("7707083893")
        buttons = self.fake_client.sent[-1]["attachments"][0]["payload"]["buttons"]
        captions = [row[0]["text"] for row in buttons]
        self.assertTrue(any(t == "🏢 ИНН: 7707083893" for t in captions))

    async def test_inn_edit_from_review(self):
        await self.run_to_org_inn()
        await self.say("7707083893")
        await self.click("review|inn")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.INPUT_INN)
        await self.say("500100732259")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.REVIEW)
        self.assertEqual(conv["data"]["inn"], "500100732259")

    async def test_review_parts_returns_to_editor(self):
        await self.run_to_params()
        await self.click("params|next")
        await self.say("Иркутск")
        await self.say("+79990001122")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.REVIEW)
        await self.click("review|parts")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARTS)
        self.assertIn("Список запчастей", self.fake_client.last_user_text())

    async def test_review_back_returns_to_params(self):
        await self.run_to_review()
        await self.click("review|back")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARAMS)
        self.assertIn("Параметры предложения", self.fake_client.last_user_text())
        # Из параметров «Далее» снова возвращает на сводку, не теряя данные.
        await self.click("params|next")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.REVIEW)
        self.assertEqual(conv["data"]["city"], "Иркутск")
        self.assertEqual(conv["data"]["phone"], "+79990001122")

    async def test_invalid_inputs_keep_state(self):
        await self.run_to_params()
        await self.click("params|next")
        await self.say("123")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.CITY)
        await self.say("Иркутск")
        await self.say("не телефон")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PHONE)
        self.assertIn("Не получилось разобрать номер", self.fake_client.last_user_text())

    async def test_empty_parts_do_not_advance(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.click("start|quick")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARTS)
        await self.click("parts|next")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARTS)
        answer = self.fake_client.answers[-1]
        self.assertIn(texts.NOTHING_TO_SEND, answer["text"])
        self.assertEqual(answer["attachments"][0]["type"], "inline_keyboard")

    async def test_stale_button_ignored(self):
        await self.run_to_params()
        conv = self.fake_db.convs[self.uid]
        stale = Event("callback", self.uid, "Иван", callback_id="cb",
                      payload="parts|next", message_mid="mid-old")
        await self.bot.handle({"update_type": "message_callback"}, stale)
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARAMS)
        self.assertEqual(self.fake_client.answers[-1]["notification"], texts.STALE)
        self.assertEqual(conv["state"], states.PARAMS)

    async def test_text_on_button_step_nudges_with_new_keyboard(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.click("start|tech")
        old_mid = self.fake_db.convs[self.uid]["screen_mid"]
        await self.say("Грузовые")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.TECH_TYPE)
        # старый экран остался в истории без кнопок,
        # а рабочая клавиатура пришла новым сообщением ниже
        self.assertIn(
            {"mid": old_mid, "text": None, "attachments": []}, self.fake_client.edits
        )
        last = self.fake_client.sent[-1]
        self.assertEqual(last["text"], texts.NUDGE)
        self.assertEqual(last["attachments"][0]["payload"]["buttons"][0][0]["text"], "Грузовые")

    async def test_greeting_keyboard_removed_on_direct_message(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        greet_mid = self.fake_db.convs[self.uid]["screen_mid"]
        await self.say("Фильтр масляный")
        self.assertIn(
            {"mid": greet_mid, "text": None, "attachments": []}, self.fake_client.edits
        )
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARTS)
        self.assertIn("Список запчастей", self.fake_client.last_user_text())

    async def test_params_text_drops_old_keyboard_and_sends_screen_below(self):
        await self.run_to_params()
        old_mid = self.fake_db.convs[self.uid]["screen_mid"]
        sent_before = len(self.fake_client.sent)

        await self.say("Плюс масляный фильтр")

        self.assertIn(
            {"mid": old_mid, "text": None, "attachments": []}, self.fake_client.edits
        )
        self.assertEqual(len(self.fake_client.sent), sent_before + 1)
        last = self.fake_client.sent[-1]
        self.assertNotEqual(last["mid"], old_mid)
        self.assertIn("Параметры предложения", last["text"])
        self.assertIn("Срок: До 7 дней", last["text"])
        self.assertEqual(last["attachments"][0]["type"], "inline_keyboard")
        self.assertEqual(self.fake_db.convs[self.uid]["screen_mid"], last["mid"])
        self.assertIn("масляный фильтр", self.fake_db.convs[self.uid]["data"]["items"][-1])

    async def test_params_photo_also_moves_screen_below(self):
        await self.run_to_params()
        sent_before = len(self.fake_client.sent)
        await self.say("", images=[Image("tok9")])
        self.assertEqual(len(self.fake_client.sent), sent_before + 1)
        self.assertEqual(self.fake_db.convs[self.uid]["data"]["images"], ["tok9"])
        self.assertIn("фото: 1", self.fake_client.sent[-1]["text"])
        self.assertEqual(self.fake_client.sent[-1]["attachments"][0]["type"],
                         "inline_keyboard")

    async def test_unsupported_at_params_keeps_buttons(self):
        await self.run_to_params()
        await self.say()
        last = self.fake_client.sent[-1]
        self.assertTrue(last["text"].startswith(texts.UNSUPPORTED))
        self.assertIn("Параметры предложения", last["text"])
        self.assertEqual(last["attachments"][0]["type"], "inline_keyboard")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARAMS)

    async def test_unsupported_at_idle_keeps_greeting_buttons(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.say()
        last = self.fake_client.sent[-1]
        self.assertEqual(last["text"], texts.UNSUPPORTED)
        buttons = last["attachments"][0]["payload"]["buttons"]
        self.assertEqual(buttons[0][0]["text"], "⚡ Быстрая заявка")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.IDLE)

    async def test_params_screen_shows_current_value_after_pick(self):
        await self.run_to_params()
        await self.click("params|term")
        await self.click("pick|set:7–14 дней")
        buttons = self.fake_client.sent[-1]["attachments"][0]["payload"]["buttons"]
        self.assertEqual(buttons[0][0]["text"], "🚚 Техника: не указана")
        self.assertEqual(buttons[1][0]["text"], "🚙 VIN / номер кузова: не указано")
        self.assertEqual(buttons[2][0]["text"], "⏱ Срок: 7–14 дней")
        self.assertEqual(buttons[3][0]["text"], "🎯 Качество: Оригинал / аналог")
        self.assertEqual(buttons[4][0]["text"], "💳 Плательщик: Физлицо")

    async def test_ident_from_params_returns_to_params(self):
        await self.run_to_params()
        await self.click("params|ident")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.IDENT_KIND)
        self.assertEqual(self.fake_client.last_user_text(), texts.IDENT_PROMPT)

        await self.click("ident|set:vin")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.IDENT_VALUE)
        await self.say("LZZ5BLSB9KA123456")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.PARAMS)
        self.assertEqual(conv["data"]["ident_kind"], "VIN")
        self.assertEqual(conv["data"]["ident_value"], "LZZ5BLSB9KA123456")
        buttons = self.fake_client.sent[-1]["attachments"][0]["payload"]["buttons"]
        self.assertEqual(buttons[1][0]["text"], "🚙 VIN: LZZ5BLSB9KA123456")

    async def test_ident_can_be_skipped_from_params(self):
        await self.run_to_params()
        await self.click("params|ident")
        await self.click("ident|skip")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.PARAMS)
        self.assertNotIn("ident_value", conv["data"])
        self.assertNotIn("ident_kind", conv["data"])

    async def test_ident_from_review_returns_to_review(self):
        await self.run_to_review()
        await self.click("review|ident")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.IDENT_KIND)
        await self.click("ident|set:vin")
        await self.say("XTA21099K01234567")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.REVIEW)
        review = self.fake_client.last_user_text()
        self.assertIn("XTA21099K01234567", review)
        self.assertIn("VIN", review)

        await self.click("review|send")
        self.assertEqual(self.fake_db.orders[0]["ident_value"], "XTA21099K01234567")
        self.assertEqual(self.fake_db.orders[0]["ident_kind"], "VIN")

    async def test_contact_removes_phone_button_from_history(self):
        await self.run_to_params()
        await self.click("params|next")
        await self.say("Иркутск")
        phone_mid = self.fake_db.convs[self.uid]["screen_mid"]
        await self.say(contact=Contact("+79990001122", True))
        self.assertIn(
            {"mid": phone_mid, "text": None, "attachments": []}, self.fake_client.edits
        )
        await self.click("review|send")
        self.assertEqual(self.fake_db.orders[0]["phone"], "+79990001122")

    async def test_junk_line_is_not_a_part(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.click("start|quick")
        await self.say("+++")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARTS)
        self.assertEqual(self.fake_db.convs[self.uid]["data"]["items"], [])
        self.assertIn("Не разобрал", self.fake_client.last_user_text())

    async def test_junk_from_idle_starts_parts(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.say("+++")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARTS)
        self.assertEqual(self.fake_db.convs[self.uid]["data"]["items"], [])
        self.assertIn("Не разобрал", self.fake_client.last_user_text())
        self.assertIn("по одной в строке", self.fake_client.last_user_text())

    async def test_mixed_lines_keep_valid_part(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.click("start|quick")
        await self.say("+++\nФорсунка 4M51, 4 шт")
        self.assertEqual(self.fake_db.convs[self.uid]["data"]["items"],
                         ["Форсунка 4M51, 4 шт"])
        self.assertIn("Не разобрал", self.fake_client.last_user_text())

    async def test_parts_screen_moves_below_user_message(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.click("start|quick")
        old_mid = self.fake_db.convs[self.uid]["screen_mid"]
        sent_before = len(self.fake_client.sent)

        await self.say("", images=[Image("tok1")])

        self.assertIn(
            {"mid": old_mid, "text": None, "attachments": []}, self.fake_client.edits
        )
        self.assertEqual(len(self.fake_client.sent), sent_before + 1)
        last = self.fake_client.sent[-1]
        self.assertNotEqual(last["mid"], old_mid)
        self.assertIn("фото: 1", last["text"])
        self.assertEqual(last["attachments"][0]["type"], "inline_keyboard")
        self.assertEqual(self.fake_db.convs[self.uid]["screen_mid"], last["mid"])

    async def test_video_on_parts_returns_keyboard(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.click("start|quick")
        await self.say(unsupported=True)
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARTS)
        last = self.fake_client.sent[-1]
        self.assertIn("Голосовые", last["text"])
        self.assertEqual(last["attachments"][0]["type"], "inline_keyboard")

    async def test_ident_value_rejects_junk(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.click("start|tech")
        await self.click("tech|skip")
        await self.click("ident|set:vin")
        await self.say("++")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.IDENT_VALUE)
        self.assertEqual(self.fake_client.last_user_text(), texts.IDENT_INVALID)

    async def test_ident_skip_button_from_params(self):
        await self.run_to_params()
        await self.click("params|ident")
        await self.click("ident|set:vin")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.IDENT_VALUE)
        buttons = self.fake_client.sent[-1]["attachments"][0]["payload"]["buttons"]
        self.assertEqual(buttons[0][0]["text"], "⏭ Пропустить")

        await self.click("identv|skip")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.PARAMS)
        self.assertNotIn("ident_value", conv["data"])
        self.assertEqual(self.fake_client.answers[-1]["text"], texts.IDENT_SKIPPED)

    async def test_ident_skip_button_removes_existing(self):
        await self.run_to_params()
        await self.click("params|ident")
        await self.click("ident|set:vin")
        await self.say("LZZ5BLSB9KA123456")
        await self.click("params|ident")
        await self.click("ident|set:vin")
        buttons = self.fake_client.sent[-1]["attachments"][0]["payload"]["buttons"]
        self.assertEqual(buttons[0][0]["text"], "🗑 Убрать")

        await self.click("identv|skip")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.PARAMS)
        self.assertNotIn("ident_value", conv["data"])

    async def test_ident_skip_button_from_review(self):
        await self.run_to_review()
        await self.click("review|ident")
        await self.click("ident|set:vin")
        await self.click("identv|skip")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.REVIEW)
        self.assertNotIn("VIN", self.fake_client.last_user_text())

    async def test_ident_skip_button_in_tech_branch(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.click("start|tech")
        await self.click("tech|set:truck")
        await self.click("brand|skip")
        await self.click("ident|set:vin")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.IDENT_VALUE)
        await self.click("identv|skip")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARTS)
        self.assertNotIn("ident_value", self.fake_db.convs[self.uid]["data"])

    async def test_ident_invalid_keeps_skip_button(self):
        await self.run_to_params()
        await self.click("params|ident")
        await self.click("ident|set:vin")
        await self.say("++")
        last = self.fake_client.sent[-1]
        self.assertEqual(last["text"], texts.IDENT_INVALID)
        self.assertEqual(last["attachments"][0]["type"], "inline_keyboard")

    async def test_photo_on_ident_not_parsed(self):
        await self.run_to_params()
        await self.click("params|ident")
        await self.click("ident|set:vin")
        await self.say("", images=[Image("tokv")])
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.IDENT_VALUE)
        self.assertNotIn("ident_value", conv["data"])
        self.assertEqual(conv["data"]["images"], ["tokv"])
        self.assertEqual(self.fake_client.last_user_text(), texts.IDENT_PHOTO_UNREAD)

    async def test_ident_photo_caption_not_added_as_part(self):
        await self.run_to_params()
        await self.click("params|ident")
        await self.click("ident|set:vin")
        items_before = list(self.fake_db.convs[self.uid]["data"]["items"])
        await self.say("XTA21099K01234567", images=[Image("tokv")])
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.PARAMS)
        self.assertEqual(conv["data"]["ident_value"], "XTA21099K01234567")
        self.assertEqual(conv["data"]["items"], items_before)

    async def test_parts_limit_reported(self):
        await self.run_to_params()  # уже 1 позиция
        await self.say("\n".join(f"Деталь {i}" for i in range(60)))
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(len(conv["data"]["items"]), 50)
        self.assertIn("максимум 50", self.fake_client.last_user_text())
        self.assertEqual(conv["state"], states.PARAMS)

    async def test_photo_limit_reported(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.click("start|quick")
        await self.say("", images=[Image(f"tok{i}") for i in range(31)])
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(len(conv["data"]["images"]), 30)
        self.assertIn("максимум 30", self.fake_client.last_user_text())

    async def test_clear_requires_confirmation(self):
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.click("start|quick")
        await self.say("Форсунка 4M51", images=[Image("tok1")])
        await self.click("parts|clear")
        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["data"]["items"], ["Форсунка 4M51"])
        self.assertEqual(conv["data"]["images"], ["tok1"])
        self.assertIn("Удалить", self.fake_client.answers[-1]["text"])

        await self.click("parts|clear_no")
        self.assertEqual(conv["data"]["items"], ["Форсунка 4M51"])

        await self.click("parts|clear")
        await self.click("parts|clear_yes")
        self.assertEqual(self.fake_db.convs[self.uid]["data"]["items"], [])
        self.assertEqual(self.fake_db.convs[self.uid]["data"]["images"], [])

    async def test_voice_at_city_unsupported(self):
        await self.run_to_params()
        await self.click("params|next")
        await self.say(unsupported=True)
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.CITY)
        self.assertEqual(self.fake_client.last_user_text(), texts.UNSUPPORTED)

    async def test_voice_at_phone_unsupported(self):
        await self.run_to_params()
        await self.click("params|next")
        await self.say("Иркутск")
        await self.say(unsupported=True)
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PHONE)
        self.assertEqual(self.fake_client.last_user_text(), texts.UNSUPPORTED)

    async def test_draft_survives_send_failure(self):
        await self.run_to_params()
        self.bot.client.fail_user = True
        with self.assertRaises(MaxApiError):
            await self.say("Колодки WVA 29087")
        self.assertIn("Колодки WVA 29087", self.fake_db.convs[self.uid]["data"]["items"])

        self.bot.client.fail_user = False
        await self.say("Фильтр масляный")
        self.assertEqual(
            self.fake_db.convs[self.uid]["data"]["items"],
            ["Форсунка 4M51, 4 шт", "Колодки WVA 29087", "Фильтр масляный"],
        )

    async def test_channel_failure_keeps_order_pending(self):
        self.bot.client.fail_channel = True
        await self.run_to_params()
        await self.click("params|next")
        await self.say("Иркутск")
        await self.say("+79990001122")
        await self.click("review|send")
        self.assertEqual(len(self.fake_db.orders), 1)
        self.assertEqual(self.fake_db.orders[0]["status"], "new")
        self.assertTrue(self.fake_db.orders[0]["delivery_error"])
        self.assertIn("Номер заявки", self.fake_client.last_user_text())

        self.bot.client.fail_channel = False
        self.assertEqual(await self.bot.retry_pending_orders(), 1)
        self.assertEqual(len(await self.fake_db.pending_orders(None, 10, 3)), 0)

    async def test_photos_rejected_in_channel_card_still_delivered(self):
        self.bot.client.reject_photos = True
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        await self.click("start|quick")
        await self.say("", images=[Image("tok1")])
        await self.click("parts|next")
        await self.click("params|next")
        await self.say("Иркутск")
        await self.say("+79990001122")
        await self.click("review|send")

        order = self.fake_db.orders[0]
        self.assertEqual(order["status"], "sent")
        card = next(m for m in self.fake_client.sent if m["chat_id"] == CHANNEL)
        self.assertIsNone(card["attachments"])
        self.assertIn("Фото в диалоге с клиентом: 1", card["text"])

    async def test_start_resets_draft(self):
        await self.run_to_params()
        self.assertTrue(self.fake_db.convs[self.uid]["data"]["items"])
        await self.bot.handle({"update_type": "bot_started"}, self.start())
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.IDLE)
        self.assertEqual(self.fake_db.convs[self.uid]["data"], {})

    async def test_new_request_button_after_order(self):
        await self.run_to_params()
        await self.click("params|next")
        await self.say("Иркутск")
        await self.say("+79990001122")
        await self.click("review|send")

        conv = self.fake_db.convs[self.uid]
        self.assertEqual(conv["state"], states.IDLE)
        accepted = next(m for m in reversed(self.fake_client.sent) if m["user_id"] is not None)
        buttons = accepted["attachments"][0]["payload"]["buttons"]
        self.assertEqual(len(buttons), 1)
        self.assertEqual(buttons[0][0]["text"], "🆕 Новая заявка")

        await self.click("start|quick")
        self.assertEqual(self.fake_db.convs[self.uid]["state"], states.PARTS)
        self.assertEqual(self.fake_client.answers[-1]["attachments"], [])


class CardTests(unittest.TestCase):
    def test_card_fields_and_truncation(self):
        order = {
            "id": 7, "user_id": 1, "name": "Пётр",
            "phone": "+79990001122", "city": "Иркутск", "payer_type": "Организация (безнал)",
            "tech_type": "Спецтехника", "brand": "Komatsu", "ident_kind": "Серийный номер",
            "ident_value": "S123", "items": "x" * 5000, "images": ["a", "b"],
            "term": "14–30 дней", "quality": "Аналог", "created_at": None,
        }
        card = texts.order_card(order)
        self.assertLessEqual(len(card), texts.MAX_TEXT)
        self.assertIn("Заявка №7", card)
        self.assertIn("Пётр · user_id 1", card)
        self.assertNotIn("@", card)
        self.assertIn("Спецтехника · Komatsu", card)
        self.assertIn("<b>🔖 Серийный номер:</b> S123", card)
        self.assertIn("<b>📷 Фото:</b> 2", card)

    def test_card_without_tech(self):
        order = {"id": 1, "user_id": 5, "name": "Дмитрий", "tech_type": None,
                 "items": "тест", "images": []}
        card = texts.order_card(order)
        self.assertIn("<b>🚚 Техника:</b> не указана", card)
        self.assertNotIn("без @username", card)

    def test_card_escapes_user_input(self):
        order = {
            "id": 2, "user_id": 5, "name": "А<Б>", "phone": "+7999&",
            "city": "Город<X>", "payer_type": "Физлицо", "tech_type": None,
            "ident_kind": "VIN", "ident_value": "A&B<C>",
            "items": "деталь <важная> & другая", "images": [], "term": "До 7 дней",
            "quality": "Оригинал / аналог",
        }
        card = texts.order_card(order)
        self.assertIn("А&lt;Б&gt;", card)
        self.assertIn("Город&lt;X&gt;", card)
        self.assertIn("A&amp;B&lt;C&gt;", card)
        self.assertIn("деталь &lt;важная&gt; &amp; другая", card)
        self.assertNotIn("<Б>", card)
        self.assertNotIn("<X>", card)
        self.assertNotIn("<C>", card)

    def test_card_items_plain_and_textual_date(self):
        from datetime import UTC, datetime

        order = {
            "id": 3, "user_id": 5, "name": "Пётр",
            "items": "Форсунка 4M51\nЛевый бугель бруса 004903071А1001190 1 2080 2080",
            "images": [],
            "created_at": datetime(2026, 12, 12, 0, 36, tzinfo=UTC),
            "tech_type": None, "term": "До 7 дней", "quality": "Аналог",
            "payer_type": "Физлицо",
        }
        card = texts.order_card(order)
        # Позиции — обычным текстом: теги не отключают клиентскую подсветку
        # цифр в MAX, поэтому <code>/<b> только добавляли моношрифт.
        self.assertIn("Форсунка 4M51", card)
        self.assertIn("Левый бугель бруса 004903071А1001190 1 2080 2080", card)
        self.assertNotIn("<code>", card)
        # Дата — текстом, без <code> и без невидимых символов.
        self.assertIn("12 декабря 2026, 08:36 (Иркутск)", card)
        self.assertNotIn("\u200b", card)

    def test_card_org_inn(self):
        order = {
            "id": 9, "user_id": 1, "name": "Пётр", "phone": "+79990001122",
            "city": "Иркутск", "payer_type": "Организация (безнал)", "tech_type": "Грузовые",
            "inn": "7707083893", "company_name": "ООО «Ромашка»",
            "company_status": "ACTIVE", "items": "Форсунка", "images": [],
            "term": "До 7 дней", "quality": "Оригинал / аналог",
        }
        card = texts.order_card(order)
        self.assertIn("<code>7707083893</code>", card)
        self.assertIn("ООО «Ромашка»", card)
        self.assertIn("https://zachestnyibiznes.ru/company/ul/7707083893", card)
        self.assertNotIn("⚠️", card)

    def test_card_org_inn_warns_non_active(self):
        order = {
            "id": 10, "user_id": 1, "name": "Пётр", "payer_type": "Организация (безнал)",
            "inn": "500100732259", "company_name": "ИП Иванов",
            "company_status": "LIQUIDATING", "items": "Форсунка", "images": [],
            "tech_type": None, "term": "До 7 дней", "quality": "Аналог",
        }
        card = texts.order_card(order)
        self.assertIn("⚠️", card)
        self.assertIn("LIQUIDATING", card)
        self.assertIn("https://zachestnyibiznes.ru/ip/500100732259", card)

    def test_clip(self):
        self.assertEqual(texts.clip("abc", 3), "abc")
        self.assertEqual(texts.clip("abcd", 3), "ab…")

    def test_pick_options(self):
        import keyboards
        self.assertEqual(
            keyboards.pick_options("tech_type"),
            [
                ("", "Не указана"),
                ("Грузовые", "Грузовые"),
                ("Спецтехника", "Спецтехника"),
                ("Легковые", "Легковые"),
            ],
        )
        self.assertEqual(
            keyboards.pick_options("payer"),
            [("Физлицо", "Физлицо"), ("Организация (безнал)", "Организация (безнал)")],
        )

    def test_payload_roundtrip(self):
        import keyboards
        self.assertEqual(keyboards.parse_payload("tech|set:truck"), ("tech", "set", "truck"))
        self.assertEqual(keyboards.parse_payload("params|next"), ("params", "next", ""))
        self.assertEqual(keyboards.parse_payload("мусор"), ("мусор", "", ""))

    def test_params_buttons_show_current_values(self):
        import keyboards
        rows = keyboards.params(
            {"tech_type": "Грузовые", "term": "До 7 дней", "quality": "Аналог",
             "payer": "Организация (безнал)"}
        )
        self.assertEqual(
            [row[0]["text"] for row in rows[:5]],
            [
                "🚚 Техника: Грузовые",
                "🚙 VIN / номер кузова: не указано",
                "⏱ Срок: До 7 дней",
                "🎯 Качество: Аналог",
                "💳 Плательщик: Организация (безнал)",
            ],
        )
        self.assertEqual(rows[5][0]["payload"], "params|next")

    def test_params_buttons_fall_back_to_defaults(self):
        import keyboards
        rows = keyboards.params({})
        self.assertEqual(rows[0][0]["text"], "🚚 Техника: не указана")
        self.assertEqual(rows[1][0]["text"], "🚙 VIN / номер кузова: не указано")
        self.assertEqual(rows[2][0]["text"], f"⏱ Срок: {keyboards.DEFAULTS['term']}")
        self.assertEqual(rows[3][0]["text"], f"🎯 Качество: {keyboards.DEFAULTS['quality']}")
        self.assertEqual(rows[4][0]["text"], f"💳 Плательщик: {keyboards.DEFAULTS['payer']}")

    def test_review_screen_shows_key_fields(self):
        screen = texts.review_screen({
            "tech_type": "Легковые", "items": ["Фильтр масляный", "Колодки"],
            "images": ["a"], "term": "До 7 дней", "quality": "Аналог",
            "payer": "Физлицо", "city": "Иркутск", "phone": "+79990001122",
            "ident_kind": "VIN", "ident_value": "XTA21099K01234567",
        })
        for needle in ("Техника: Легковые", "VIN: XTA21099K01234567",
                       "Фильтр масляный", "Иркутск", "+79990001122"):
            self.assertIn(needle, screen)

    def test_review_screen_hides_empty_ident(self):
        screen = texts.review_screen({"items": ["Колодки"], "term": "До 7 дней",
                                      "quality": "Аналог", "payer": "Физлицо"})
        self.assertNotIn("Идентификатор", screen)

    def test_review_buttons_show_ident(self):
        import keyboards
        rows = keyboards.review({"ident_value": "XTA21099K01234567"})
        self.assertEqual(rows[1][0]["payload"], "review|ident")
        self.assertIn("XTA21099K01234567", rows[1][0]["text"])
        # Город и телефон — в одном ряду.
        self.assertEqual(
            [btn["payload"] for btn in rows[2]], ["review|city", "review|phone"]
        )
        # Финальный ряд: «Назад» и «Отправить», отправка — последней.
        self.assertEqual(rows[-1][0]["payload"], "review|back")
        self.assertEqual(rows[-1][1]["payload"], "review|send")

    def test_review_screen_flags_photo_without_text(self):
        screen = texts.review_screen({"items": [], "images": ["a"], "term": "До 7 дней",
                                      "quality": "Аналог", "payer": "Физлицо"})
        self.assertIn("текст не указан", screen)


if __name__ == "__main__":
    unittest.main()
