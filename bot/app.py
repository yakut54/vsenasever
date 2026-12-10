"""MAX-бот: приём вебхуков и исходящие вызовы Bot API.

Правила:
  * токен бота передаётся ТОЛЬКО в заголовке Authorization;
  * TLS проверяется по системному хранилищу (в образ добавлены CA Минцифры РФ),
    verify=False не используется нигде;
  * входящий вебхук принимается только с верным заголовком
    X-Max-Bot-Api-Secret, иначе 403.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import os
from contextlib import asynccontextmanager

import asyncpg
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

DATABASE_URL = os.environ["DATABASE_URL"]
MAX_BOT_TOKEN = os.environ["MAX_BOT_TOKEN"]
WEBHOOK_SECRET = os.environ["MAX_WEBHOOK_SECRET"]
WEBHOOK_PATH = os.environ.get("MAX_WEBHOOK_PATH", "/webhook")
MAX_API_BASE = os.environ.get("MAX_API_BASE", "https://platform-api2.max.ru/")
CA_BUNDLE = os.environ.get("SSL_CERT_FILE", "/etc/ssl/certs/ca-certificates.crt")
ECHO_ENABLED = os.environ.get("ECHO_ENABLED", "false").lower() in {"1", "true", "yes"}

DDL = """
CREATE TABLE IF NOT EXISTS bot_users (
    user_id    BIGINT PRIMARY KEY,
    name       TEXT,
    username   TEXT,
    first_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS updates (
    id          BIGSERIAL PRIMARY KEY,
    update_id   TEXT NOT NULL UNIQUE,
    update_type TEXT NOT NULL,
    payload     JSONB NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

pool: asyncpg.Pool | None = None


def max_client() -> httpx.AsyncClient:
    """Клиент Bot API: HTTPS с проверкой сертификата, токен только в заголовке."""
    return httpx.AsyncClient(
        base_url=MAX_API_BASE,
        headers={"Authorization": MAX_BOT_TOKEN},
        verify=CA_BUNDLE,
        timeout=httpx.Timeout(10.0, connect=5.0),
    )


@asynccontextmanager
async def lifespan(_: FastAPI):
    global pool
    pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=5)
    async with pool.acquire() as conn:
        await conn.execute(DDL)
    yield
    await pool.close()


app = FastAPI(title="max-bot", lifespan=lifespan)


@app.get("/health")
async def health() -> dict:
    assert pool is not None
    async with pool.acquire() as conn:
        await conn.fetchval("SELECT 1")
    return {"status": "ok"}


@app.post(WEBHOOK_PATH)
async def webhook(request: Request):
    provided = request.headers.get("X-Max-Bot-Api-Secret", "")
    if not hmac.compare_digest(provided, WEBHOOK_SECRET):
        return JSONResponse({"ok": False, "error": "bad secret"}, status_code=403)

    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"ok": False, "error": "invalid json"}, status_code=400)

    # MAX присылает один Update, но допускаем и пачку {"updates": [...]}
    updates = body.get("updates") if isinstance(body, dict) else None
    if not isinstance(updates, list):
        updates = [body]

    for update in updates:
        if isinstance(update, dict):
            await _store(update)

    return {"ok": True}


def _event_id(update: dict) -> str:
    """У MAX нет update_id: ключ дедупа — mid сообщения либо составной ключ события."""
    message = update.get("message") or {}
    if message.get("mid"):
        return f"mid:{message['mid']}"
    user = update.get("user") or {}
    return "evt:{}:{}:{}:{}".format(
        update.get("update_type"),
        update.get("timestamp"),
        update.get("chat_id"),
        user.get("user_id"),
    )


async def _store(update: dict) -> None:
    update_type = str(update.get("update_type") or "unknown")
    assert pool is not None
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO updates (update_id, update_type, payload)
            VALUES ($1, $2, $3::jsonb)
            ON CONFLICT (update_id) DO NOTHING
            """,
            _event_id(update),
            update_type,
            json.dumps(update, ensure_ascii=False, default=str),
        )

    if update_type == "message_created":
        # Отвечаем MAX сразу (200), обработку делаем после ответа.
        asyncio.create_task(_handle_message(update))
    elif update_type == "bot_started":
        asyncio.create_task(_save_user(update.get("user") or {}))


async def _save_user(sender: dict) -> None:
    user_id = sender.get("user_id")
    if not user_id or sender.get("is_bot"):
        return
    name = " ".join(
        part for part in (sender.get("first_name"), sender.get("last_name")) if part
    ).strip() or sender.get("name") or "друг"
    assert pool is not None
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO bot_users (user_id, name, username)
            VALUES ($1, $2, $3)
            ON CONFLICT (user_id) DO UPDATE
               SET name = EXCLUDED.name,
                   username = EXCLUDED.username,
                   last_seen = now()
            """,
            int(user_id),
            name,
            sender.get("username"),
        )


async def _handle_message(update: dict) -> None:
    try:
        message = update.get("message") or {}
        sender = message.get("sender") or {}
        recipient = message.get("recipient") or {}

        if sender.get("is_bot"):
            return

        user_id = sender.get("user_id")
        name = " ".join(
            part for part in (sender.get("first_name"), sender.get("last_name")) if part
        ).strip() or sender.get("name") or "друг"
        chat_id = recipient.get("chat_id")
        chat_type = recipient.get("chat_type")

        if user_id:
            await _save_user(sender)

        if ECHO_ENABLED and (user_id or chat_id):
            # Максимум: в диалоге отвечаем на user_id, в чате/канале — на chat_id.
            if chat_type == "dialog" or not chat_id:
                params = {"user_id": user_id}
            else:
                params = {"chat_id": chat_id}

            async with max_client() as client:
                response = await client.post(
                    "messages",
                    params=params,
                    json={"text": f"Привет, {name}!"},
                )
            if response.status_code >= 400:
                print(f"MAX API {response.status_code}: {response.text[:500]}", flush=True)
    except (httpx.HTTPError, asyncpg.PostgresError) as exc:
        # Сбой ответа не должен ломать приём вебхуков.
        print(f"handle_message failed: {exc!r}", flush=True)
