"""MAX-бот приёма заявок на запчасти: HTTP-вход (вебхук) и жизненный цикл.

Правила:
  * токен бота передаётся ТОЛЬКО в заголовке Authorization;
  * TLS проверяется по системному хранилищу (в образ добавлены CA Минцифры),
    verify=False не используется нигде;
  * вебхук принимается только с верным X-Max-Bot-Api-Secret, иначе 403;
  * на вебхук отвечаем 200 сразу после записи события в БД, обработка идёт фоном.
"""
from __future__ import annotations

import asyncio
import hmac
import logging
from contextlib import asynccontextmanager, suppress
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

import config
import db
from dispatcher import Dispatcher
from events import event_id
from handlers import Bot
from max_api import MaxClient

settings = config.load()
logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("app")

MAINTENANCE_INTERVAL_SEC = 3600


async def _maintenance(bot: Bot, pool, cfg: config.Settings) -> None:
    while True:
        await asyncio.sleep(MAINTENANCE_INTERVAL_SEC)
        try:
            updates = await db.purge_old_updates(pool, cfg.updates_retention_days)
            drafts = await db.purge_stale_conversations(pool, cfg.draft_ttl_hours)
            log.info("очистка: updates=%d, черновиков=%d", updates, drafts)
        except Exception:
            log.exception("очистка не удалась")
        try:
            await bot.retry_pending_orders()
        except Exception:
            log.exception("повторная доставка заявок не удалась")


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = await db.connect(settings.database_url)
    await db.init(pool)
    client = MaxClient(settings)
    bot = Bot(settings, pool, client)
    dispatcher = Dispatcher(pool, settings.max_bot_token, bot.handle)
    app.state.pool = pool
    app.state.dispatcher = dispatcher

    requeued = await dispatcher.requeue_unprocessed()
    if requeued:
        log.warning("подобрано необработанных событий после рестарта: %d", requeued)
    if settings.manager_channel_id is None:
        log.warning("MANAGER_CHANNEL_ID не задан: заявки некуда отправлять")
    maintenance = asyncio.create_task(_maintenance(bot, pool, settings), name="maintenance")

    try:
        yield
    finally:
        maintenance.cancel()
        with suppress(asyncio.CancelledError):
            await maintenance
        await dispatcher.drain()
        await client.aclose()
        await pool.close()


app = FastAPI(title="max-bot", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
async def health(request: Request):
    try:
        await request.app.state.pool.fetchval("SELECT 1")
    except Exception:
        log.exception("health: база недоступна")
        return JSONResponse({"status": "db_unavailable"}, status_code=503)
    return {"status": "ok"}


def _secret_ok(provided: str) -> bool:
    return hmac.compare_digest(provided.encode(), settings.webhook_secret.encode())


@app.post(settings.webhook_path)
async def webhook(request: Request):
    if not _secret_ok(request.headers.get("X-Max-Bot-Api-Secret", "")):
        return JSONResponse({"ok": False, "error": "bad secret"}, status_code=403)

    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"ok": False, "error": "invalid json"}, status_code=400)

    # MAX присылает один Update, но допускаем и пачку {"updates": [...]}
    updates: Any = body.get("updates") if isinstance(body, dict) else None
    if not isinstance(updates, list):
        updates = [body]

    pool = request.app.state.pool
    dispatcher: Dispatcher = request.app.state.dispatcher
    for update in updates:
        if not isinstance(update, dict):
            continue
        key = event_id(update)
        # Ошибка БД здесь -> 500 -> MAX повторит доставку (до 10 раз).
        is_new = await db.store_update(
            pool, key, str(update.get("update_type") or "unknown"), update
        )
        if is_new:
            dispatcher.submit(key, update)
    return {"ok": True}
