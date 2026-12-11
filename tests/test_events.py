import hashlib
import hmac
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bot"))

import config  # noqa: E402
import events  # noqa: E402

TOKEN = "test-token"
VCF = "BEGIN:VCARD\r\nVERSION:3.0\r\nTEL;TYPE=cell:79990001122\r\nFN:Ivan\r\nEND:VCARD\r\n"


def message_update(text="", attachments=None, chat_type="dialog", sender=None, mid="mid.1"):
    return {
        "update_type": "message_created",
        "message": {
            "sender": sender or {"user_id": 5, "first_name": "Иван", "last_name": "Петров"},
            "recipient": {"chat_type": chat_type, "chat_id": 1, "user_id": 99},
            "body": {"mid": mid, "text": text, "attachments": attachments},
        },
    }


class PhoneTests(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(events.normalize_phone("8 (999) 000-11-22"), "+79990001122")
        self.assertEqual(events.normalize_phone("+7 999 000 11 22"), "+79990001122")
        self.assertEqual(events.normalize_phone("9990001122"), "+79990001122")
        self.assertEqual(events.normalize_phone("+375291234567"), "+375291234567")

    def test_rejects_garbage(self):
        for raw in ("", "привет", "123", "12345678901234567890", "+7"):
            self.assertIsNone(events.normalize_phone(raw), raw)

    def test_vcf(self):
        self.assertEqual(events.phone_from_vcf(VCF), "+79990001122")
        self.assertEqual(events.phone_from_vcf(VCF.replace("\r\n", "\\r\\n")), "+79990001122")
        self.assertIsNone(events.phone_from_vcf(None))
        self.assertIsNone(events.phone_from_vcf("BEGIN:VCARD\r\nEND:VCARD\r\n"))


class ContactHashTests(unittest.TestCase):
    def test_hash(self):
        good = hmac.new(TOKEN.encode(), VCF.encode(), hashlib.sha256).hexdigest()
        self.assertTrue(events.contact_hash_matches(VCF, good, TOKEN))
        self.assertTrue(events.contact_hash_matches(VCF, good.upper(), TOKEN))
        self.assertFalse(events.contact_hash_matches(VCF, "0" * 64, TOKEN))
        self.assertFalse(events.contact_hash_matches(VCF, None, TOKEN))
        self.assertFalse(events.contact_hash_matches(None, good, TOKEN))


class ParseTests(unittest.TestCase):
    def test_text_message(self):
        ev = events.parse_update(message_update("Форсунка 4M51, 10 шт"), TOKEN)
        self.assertEqual((ev.kind, ev.user_id, ev.name), ("message", 5, "Иван Петров"))
        self.assertEqual(ev.text, "Форсунка 4M51, 10 шт")

    def test_start_command(self):
        self.assertEqual(events.parse_update(message_update("/start"), TOKEN).kind, "start")
        self.assertEqual(events.parse_update(message_update(" /START "), TOKEN).kind, "start")

    def test_images_and_unsupported(self):
        atts = [
            {"type": "image", "payload": {"token": "t1", "url": "u1"}},
            {"type": "image", "payload": {"token": "t2"}},
            {"type": "image", "payload": {}},
            {"type": "video", "payload": {"token": "v"}},
        ]
        ev = events.parse_update(message_update("", atts), TOKEN)
        self.assertEqual([i.token for i in ev.images], ["t1", "t2"])
        self.assertTrue(ev.has_unsupported)

    def test_keyboard_attachment_is_not_unsupported(self):
        atts = [{"type": "inline_keyboard", "payload": {}}]
        self.assertFalse(events.parse_update(message_update("x", atts), TOKEN).has_unsupported)

    def test_contact(self):
        digest = hmac.new(TOKEN.encode(), VCF.encode(), hashlib.sha256).hexdigest()
        atts = [{"type": "contact", "payload": {"vcf_info": VCF, "hash": digest}}]
        ev = events.parse_update(message_update("", atts), TOKEN)
        self.assertEqual(ev.contact, events.Contact("+79990001122", True))

    def test_ignores_bots_and_groups(self):
        self.assertIsNone(events.parse_update(
            message_update("hi", sender={"user_id": 1, "is_bot": True}), TOKEN))
        self.assertIsNone(events.parse_update(message_update("hi", chat_type="chat"), TOKEN))
        self.assertIsNone(events.parse_update({"update_type": "message_created"}, TOKEN))
        self.assertIsNone(events.parse_update({"update_type": "dialog_muted"}, TOKEN))

    def test_bot_started(self):
        ev = events.parse_update(
            {"update_type": "bot_started", "user": {"user_id": 7, "first_name": "Ольга"}}, TOKEN)
        self.assertEqual((ev.kind, ev.user_id, ev.name), ("start", 7, "Ольга"))

    def test_callback(self):
        ev = events.parse_update({
            "update_type": "message_callback",
            "callback": {
                "callback_id": "cb1",
                "payload": "term",
                "user": {"user_id": 3, "name": "Аня"},
            },
            "message": {"body": {"mid": "mid.9"}},
        }, TOKEN)
        self.assertEqual((ev.kind, ev.callback_id, ev.payload, ev.message_mid),
                         ("callback", "cb1", "term", "mid.9"))
        self.assertIsNone(events.parse_update(
            {"update_type": "message_callback", "callback": {"user": {"user_id": 3}}}, TOKEN))


class EventIdTests(unittest.TestCase):
    def test_stable_and_distinct(self):
        a = message_update("x", mid="mid.1")
        self.assertEqual(events.event_id(a), events.event_id(message_update("y", mid="mid.1")))
        self.assertNotEqual(events.event_id(a), events.event_id(message_update("x", mid="mid.2")))
        self.assertEqual(events.event_id({"callback": {"callback_id": "c"}}), "cb:c")


class ConfigTests(unittest.TestCase):
    BASE = {
        "DATABASE_URL": "postgresql://u:p@pg/db",
        "MAX_BOT_TOKEN": "tok",
        "MAX_WEBHOOK_SECRET": "abc-123-secret",
    }

    def test_defaults(self):
        s = config.load(self.BASE)
        self.assertEqual(
            (s.webhook_path, s.delivery_irkutsk_rub, s.api_retries), ("/webhook", 500, 3)
        )
        self.assertIsNone(s.manager_channel_id)
        self.assertTrue(s.max_api_base.endswith("/"))

    def test_channel_id_negative_ok(self):
        loaded = config.load({**self.BASE, "MANAGER_CHANNEL_ID": "-100500"})
        self.assertEqual(loaded.manager_channel_id, -100500)

    def test_errors(self):
        for bad in (
            {"MAX_WEBHOOK_SECRET": "bad_secret"},
            {"MAX_WEBHOOK_SECRET": "abc"},
            {"MANAGER_CHANNEL_ID": "abc"},
            {"API_RETRIES": "-1"},
            {"LOG_LEVEL": "LOUD"},
            {"MAX_BOT_TOKEN": " "},
        ):
            with self.assertRaises(RuntimeError, msg=str(bad)):
                config.load({**self.BASE, **bad})


if __name__ == "__main__":
    unittest.main()
