import json
import os
import sys
import unittest
from unittest import mock

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bot"))

import max_api  # noqa: E402
from config import Settings  # noqa: E402


def make_client(handler, retries=2):
    settings = Settings(
        database_url="x", max_bot_token="tok", webhook_secret="secret", webhook_path="/webhook",
        max_api_base="https://example.test/", ca_bundle="", api_timeout_sec=5, api_retries=retries,
        manager_channel_id=None, delivery_irkutsk_rub=500, draft_ttl_hours=24,
        updates_retention_days=30, log_level="INFO",
    )
    with mock.patch("ssl.create_default_context"):
        client = max_api.MaxClient(settings)
    client._client = httpx.AsyncClient(
        base_url=settings.max_api_base,
        headers={"Authorization": "tok"},
        transport=httpx.MockTransport(handler),
    )
    return client


class MaxClientTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        patcher = mock.patch("max_api.asyncio.sleep", new=mock.AsyncMock())
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)

    async def test_send_returns_mid_and_uses_header_not_query(self):
        seen = []

        def handler(request):
            seen.append(request)
            return httpx.Response(200, json={"message": {"body": {"mid": "mid.42"}}})

        client = make_client(handler)
        mid = await client.send_message(user_id=5, text="hi")
        self.assertEqual(mid, "mid.42")
        self.assertEqual(seen[0].url.params["user_id"], "5")
        self.assertEqual(seen[0].headers["Authorization"], "tok")
        self.assertNotIn("access_token", str(seen[0].url))

    async def test_retries_5xx_then_succeeds(self):
        calls = []

        def handler(request):
            calls.append(1)
            if len(calls) < 3:
                return httpx.Response(503, text="down")
            return httpx.Response(200, json={"message": {"body": {"mid": "m"}}})

        self.assertEqual(await make_client(handler).send_message(chat_id=1, text="x"), "m")
        self.assertEqual(len(calls), 3)

    async def test_gives_up_after_retries(self):
        calls = []

        def handler(request):
            calls.append(1)
            return httpx.Response(500, text="boom")

        with self.assertRaises(max_api.MaxApiError):
            await make_client(handler, retries=2).send_message(chat_id=1, text="x")
        self.assertEqual(len(calls), 3)

    async def test_no_retry_on_client_error(self):
        calls = []

        def handler(request):
            calls.append(1)
            return httpx.Response(403, json={"code": "chat.denied", "message": "no"})

        with self.assertRaises(max_api.MaxApiError) as ctx:
            await make_client(handler).send_message(chat_id=1, text="x")
        self.assertEqual((len(calls), ctx.exception.code), (1, "chat.denied"))

    async def test_success_false_in_200_is_error(self):
        def handler(request):
            return httpx.Response(200, json={"success": False, "code": "not.found", "message": "m"})

        with self.assertRaises(max_api.MaxApiError) as ctx:
            await make_client(handler).edit_message("mid.1", text="x")
        self.assertEqual(ctx.exception.code, "not.found")

    async def test_attachment_not_ready_is_retried(self):
        calls = []

        def handler(request):
            calls.append(1)
            if len(calls) == 1:
                return httpx.Response(400, json={"code": "attachment.not.ready", "message": "wait"})
            return httpx.Response(200, json={"message": {"body": {"mid": "m"}}})

        await make_client(handler).send_message(chat_id=1, text="x")
        self.assertEqual(len(calls), 2)

    async def test_transport_error_retried(self):
        calls = []

        def handler(request):
            calls.append(1)
            if len(calls) == 1:
                raise httpx.ConnectTimeout("t")
            return httpx.Response(200, json={})

        await make_client(handler).get_me()
        self.assertEqual(len(calls), 2)

    async def test_answer_callback_body(self):
        seen = []

        def handler(request):
            seen.append(request)
            return httpx.Response(200, json={"success": True})

        await make_client(handler).answer_callback("cb", text="t", notification="n")
        self.assertEqual(seen[0].url.params["callback_id"], "cb")
        self.assertEqual(
            json.loads(seen[0].content), {"message": {"text": "t"}, "notification": "n"}
        )

    async def test_send_needs_exactly_one_target(self):
        client = make_client(lambda r: httpx.Response(200, json={}))
        with self.assertRaises(ValueError):
            await client.send_message(text="x")
        with self.assertRaises(ValueError):
            await client.send_message(user_id=1, chat_id=2, text="x")


if __name__ == "__main__":
    unittest.main()
