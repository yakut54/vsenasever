"""Настройки: стоп-слова для списка запчастей."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bot"))

import config  # noqa: E402

BASE = {
    "DATABASE_URL": "postgresql://u:p@localhost/db",
    "MAX_BOT_TOKEN": "token",
    "MAX_WEBHOOK_SECRET": "abc-123-secret",
}


class JunkWordsTest(unittest.TestCase):
    def test_default_list_used_without_env(self):
        settings = config.load(dict(BASE))
        self.assertIn("тест", settings.junk_words)
        self.assertIn("привет", settings.junk_words)

    def test_env_overrides_list(self):
        settings = config.load(dict(BASE, JUNK_WORDS="Привет, Здравствуйте, ёлка"))
        self.assertEqual(
            settings.junk_words, frozenset({"привет", "здравствуйте", "елка"})
        )

    def test_empty_env_falls_back_to_defaults(self):
        settings = config.load(dict(BASE, JUNK_WORDS=" , "))
        self.assertEqual(settings.junk_words, config.DEFAULT_JUNK_WORDS)


if __name__ == "__main__":
    unittest.main()
