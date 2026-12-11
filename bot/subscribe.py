"""Подписка на вебхуки MAX (идемпотентна: повторный запуск обновляет подписку).

Запуск на сервере:
    docker compose exec bot python subscribe.py

Секрет вебхука берётся из .env и передаётся в параметре secret.
"""
import asyncio
import os
import ssl
import sys

import httpx

MAX_BOT_TOKEN = os.environ["MAX_BOT_TOKEN"]
MAX_API_BASE = os.environ.get("MAX_API_BASE", "https://platform-api2.max.ru/")
MAX_WEBHOOK_SECRET = os.environ["MAX_WEBHOOK_SECRET"]
PUBLIC_BASE_URL = os.environ["PUBLIC_BASE_URL"].rstrip("/")
WEBHOOK_PATH = os.environ.get("MAX_WEBHOOK_PATH", "/webhook")
CA_BUNDLE = os.environ.get("SSL_CERT_FILE", "/etc/ssl/certs/ca-certificates.crt")

UPDATE_TYPES = [
    "bot_started",
    "message_created",
    "message_callback",
    "bot_added",
    "bot_removed",
]


async def main() -> int:
    payload = {
        "url": PUBLIC_BASE_URL + WEBHOOK_PATH,
        "secret": MAX_WEBHOOK_SECRET,
        "update_types": UPDATE_TYPES,
    }

    async with httpx.AsyncClient(
        base_url=MAX_API_BASE,
        headers={"Authorization": MAX_BOT_TOKEN},
        verify=ssl.create_default_context(cafile=CA_BUNDLE),
        timeout=httpx.Timeout(20.0, connect=10.0),
    ) as client:
        print(f"POST {MAX_API_BASE}subscriptions {payload['url']}", flush=True)
        response = await client.post("subscriptions", json=payload)
        print(f"HTTP {response.status_code}: {response.text[:1000]}", flush=True)
        ok = response.status_code == 200 and response.json().get("success") is not False
        if not ok:
            return 1

        current = await client.get("subscriptions")
        print(f"Активные подписки: {current.text[:1000]}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
