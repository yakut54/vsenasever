"""Фоновая обработка событий: ответ MAX сразу, работа после.

* ссылки на задачи хранятся, поэтому сборщик мусора их не убьёт;
* события одного пользователя идут строго по очереди (блокировка на user_id);
* число одновременных обработчиков ограничено (пул БД маленький);
* результат (успех или ошибка) пишется в updates, необработанные события
  после перезапуска процесса подбираются заново.
"""
from __future__ import annotations

import asyncio
import logging
import weakref
from collections.abc import Awaitable, Callable
from typing import Any

import asyncpg

import db
from events import Event, parse_update

log = logging.getLogger("dispatcher")

Handler = Callable[[dict[str, Any], Event | None], Awaitable[None]]


class Dispatcher:
    def __init__(self, pool: asyncpg.Pool, bot_token: str, handler: Handler, concurrency: int = 20):
        self._pool = pool
        self._bot_token = bot_token
        self._handler = handler
        self._tasks: set[asyncio.Task] = set()
        self._locks: weakref.WeakValueDictionary[int, asyncio.Lock] = weakref.WeakValueDictionary()
        self._slots = asyncio.Semaphore(concurrency)

    def submit(self, key: str, update: dict[str, Any]) -> None:
        task = asyncio.create_task(self._run(key, update), name=f"update:{key}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _lock_for(self, user_id: int) -> asyncio.Lock:
        lock = self._locks.get(user_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[user_id] = lock
        return lock

    async def _run(self, key: str, update: dict[str, Any]) -> None:
        error: str | None = None
        try:
            event = parse_update(update, self._bot_token)
            if event is None:
                async with self._slots:
                    await self._handler(update, None)
            else:
                # Сначала очередь пользователя, потом общий слот: ожидающие события
                # одного клиента не занимают слоты других.
                async with self._lock_for(event.user_id), self._slots:
                    await self._handler(update, event)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # обработчик не должен ронять процесс
            error = repr(exc)
            log.exception("обработка события %s не удалась", key)
        try:
            await db.mark_processed(self._pool, key, error)
        except Exception:
            log.exception("не удалось отметить событие %s обработанным", key)

    async def requeue_unprocessed(self) -> int:
        pending = await db.unprocessed_updates(self._pool)
        for key, update in pending:
            self.submit(key, update)
        return len(pending)

    async def drain(self, timeout: float = 20.0) -> None:
        if not self._tasks:
            return
        _, pending = await asyncio.wait(set(self._tasks), timeout=timeout)
        for task in pending:
            task.cancel()
