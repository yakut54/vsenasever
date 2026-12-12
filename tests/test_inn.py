"""Тесты ИНН: контрольная сумма 10/12 цифр и запрос к DaData (успех, таймаут, пусто)."""
import os
import sys
import unittest

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bot"))

import inn_lookup  # noqa: E402


class InnValidationTests(unittest.TestCase):
    def test_valid_10_digits(self):
        self.assertTrue(inn_lookup.is_valid_inn("7707083893"))

    def test_valid_12_digits(self):
        self.assertTrue(inn_lookup.is_valid_inn("500100732259"))

    def test_invalid_checksum(self):
        self.assertFalse(inn_lookup.is_valid_inn("7707083894"))
        self.assertFalse(inn_lookup.is_valid_inn("500100732250"))

    def test_invalid_length(self):
        self.assertFalse(inn_lookup.is_valid_inn("123"))
        self.assertFalse(inn_lookup.is_valid_inn("12345678901"))

    def test_non_digits(self):
        self.assertFalse(inn_lookup.is_valid_inn("770708389A"))

    def test_link(self):
        self.assertEqual(
            inn_lookup.inn_link("7707083893"),
            "https://zachestnyibiznes.ru/company/ul/7707083893",
        )
        self.assertEqual(
            inn_lookup.inn_link("500100732259"),
            "https://zachestnyibiznes.ru/ip/500100732259",
        )


class InnLookupTests(unittest.IsolatedAsyncioTestCase):
    def _transport(self, payload=None, exc=None):
        def handler(request):
            if exc is not None:
                raise exc
            return httpx.Response(200, json=payload or {})
        return httpx.MockTransport(handler)

    async def test_success(self):
        payload = {
            "suggestions": [
                {
                    "data": {
                        "name": {"short_with_opf": "ООО «Ромашка»"},
                        "state": {"status": "ACTIVE"},
                    }
                }
            ]
        }
        name, status = await inn_lookup.lookup_company(
            "7707083893", "key", transport=self._transport(payload)
        )
        self.assertEqual(name, "ООО «Ромашка»")
        self.assertEqual(status, "ACTIVE")

    async def test_not_found(self):
        name, status = await inn_lookup.lookup_company(
            "7707083893", "key", transport=self._transport({"suggestions": []})
        )
        self.assertIsNone(name)
        self.assertIsNone(status)

    async def test_no_key(self):
        name, status = await inn_lookup.lookup_company("7707083893", "")
        self.assertIsNone(name)
        self.assertIsNone(status)

    async def test_timeout(self):
        name, status = await inn_lookup.lookup_company(
            "7707083893", "key", transport=self._transport(exc=httpx.ReadTimeout("t"))
        )
        self.assertIsNone(name)
        self.assertIsNone(status)


if __name__ == "__main__":
    unittest.main()
