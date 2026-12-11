"""Бизнес-логика бота. Этап 1: фундамент (регистрация клиентов, учёт чатов и каналов)."""
from __future__ import annotations

import logging
from typing import Any

import asyncpg

import db
from config import Settings
from events import Event
from max_api import MaxClient

log = logging.getLogger("bot")


class Bot:
    def __init__(self, settings: Settings, pool: asyncpg.Pool, client: MaxClient):
        self.settings = settings
        self.pool = pool
        self.client = client

    async def handle(self, update: dict[str, Any], event: Event | None) -> None:
        update_type = update.get("update_type")

        if update_type == "bot_added":
            await self._on_bot_added(update)
            return
        if update_type == "bot_removed":
            chat_id = update.get("chat_id")
            if chat_id:
                await db.delete_chat(self.pool, int(chat_id))
                log.info("бот удалён из чата %s", chat_id)
            return

        if event is None:
            log.debug("событие %s не обрабатывается", update_type)
            return

        await db.upsert_user(self.pool, event.user_id, event.name, event.username)
        log.info("событие %s от пользователя %s", event.kind, event.user_id)

    async def _on_bot_added(self, update: dict[str, Any]) -> None:
        chat_id = update.get("chat_id")
        if not chat_id:
            return
        user = update.get("user") or {}
        await db.save_chat(
            self.pool,
            int(chat_id),
            bool(update.get("is_channel")),
            int(user["user_id"]) if user.get("user_id") else None,
        )
        # Это значение нужно положить в MANAGER_CHANNEL_ID (.env)
        log.warning(
            "бот добавлен в %s: chat_id=%s",
            "канал" if update.get("is_channel") else "чат",
            chat_id,
        )
