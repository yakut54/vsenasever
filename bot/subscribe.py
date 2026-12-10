"""Подписка на вебхуки MAX.

Запуск на сервере:
    docker compose exec bot python subscribe.py

Секрет вебхука берётся из .env и передаётся в параметре secret.
"""
import asyncio
import os

import httpx

MAX_BOT_TOKEN = os.environ["MAX_BOT_TOKEN"]
MAX_API_BASE = os.environ.get("MAX_API_BASE", "https://platform-api2.max.ru/")
MAX_WEBHOOK_SECRET = os.environ["MAX_WEBHOOK_SECRET"]
PUBLIC_BASE_URL = os.environ["PUBLIC_BASE_URL"].rstrip("/")
WEBHOOK_PATH = os.environ.get("MAX_WEBHOOK_PATH", "/webhook")
CA_BUNDLE = os.environ.get("SSL_CERT_FILE", "/etc/ssl/certs/ca-certificates.crt")


async def main() -> None:
    payload = {
        "url": PUBLIC_BASE_URL + WEBHOOK_PATH,
        "secret": MAX_WEBHOOK_SECRET,
        "update_types": ["message_created", "bot_started", "message_callback"],
    }

    async with httpx.AsyncClient(
        base_url=MAX_API_BASE,
        headers={"Authorization": MAX_BOT_TOKEN},
        verify=CA_BUNDLE,
        timeout=httpx.Timeout(20.0, connect=10.0),
    ) as client:
        print(f"POST {MAX_API_BASE}subscriptions {payload['url']}", flush=True)
        response = await client.post("subscriptions", json=payload)
        print(f"HTTP {response.status_code}: {response.text[:1000]}", flush=True)
        response.raise_for_status()


if __name__ == "__main__":
    asyncio.run(main())
