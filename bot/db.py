"""PostgreSQL: схема (создаётся при старте, без Alembic) и запросы."""
from __future__ import annotations

import json
from typing import Any

import asyncpg

DDL = """
CREATE TABLE IF NOT EXISTS bot_users (
    user_id    BIGINT PRIMARY KEY,
    name       TEXT,
    username   TEXT,
    phone      TEXT,
    city       TEXT,
    payer_type TEXT,
    consent_at TIMESTAMPTZ,
    first_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen  TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE bot_users ADD COLUMN IF NOT EXISTS phone TEXT;
ALTER TABLE bot_users ADD COLUMN IF NOT EXISTS city TEXT;
ALTER TABLE bot_users ADD COLUMN IF NOT EXISTS payer_type TEXT;
ALTER TABLE bot_users ADD COLUMN IF NOT EXISTS consent_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS updates (
    id           BIGSERIAL PRIMARY KEY,
    update_id    TEXT NOT NULL UNIQUE,
    update_type  TEXT NOT NULL,
    payload      JSONB NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at TIMESTAMPTZ,
    error        TEXT
);
ALTER TABLE updates ADD COLUMN IF NOT EXISTS processed_at TIMESTAMPTZ;
ALTER TABLE updates ADD COLUMN IF NOT EXISTS error TEXT;
CREATE INDEX IF NOT EXISTS updates_created_at_idx ON updates (created_at);

CREATE TABLE IF NOT EXISTS conversations (
    user_id    BIGINT PRIMARY KEY,
    state      TEXT NOT NULL,
    data       JSONB NOT NULL DEFAULT '{}'::jsonb,
    screen_mid TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS chats (
    chat_id    BIGINT PRIMARY KEY,
    is_channel BOOLEAN NOT NULL DEFAULT FALSE,
    added_by   BIGINT,
    added_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

REQUEUE_WINDOW_MINUTES = 15


async def connect(database_url: str) -> asyncpg.Pool:
    return await asyncpg.create_pool(
        database_url, min_size=1, max_size=5, command_timeout=30
    )


async def init(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn:
        await conn.execute(DDL)


async def store_update(
    pool: asyncpg.Pool, event_key: str, update_type: str, update: dict[str, Any]
) -> bool:
    """True, если событие новое. Повторная доставка того же события возвращает False."""
    row = await pool.fetchval(
        """
        INSERT INTO updates (update_id, update_type, payload)
        VALUES ($1, $2, $3::jsonb)
        ON CONFLICT (update_id) DO NOTHING
        RETURNING id
        """,
        event_key,
        update_type,
        json.dumps(update, ensure_ascii=False, default=str),
    )
    return row is not None


async def mark_processed(pool: asyncpg.Pool, event_key: str, error: str | None = None) -> None:
    await pool.execute(
        "UPDATE updates SET processed_at = now(), error = $2 WHERE update_id = $1",
        event_key,
        error[:2000] if error else None,
    )


async def unprocessed_updates(pool: asyncpg.Pool) -> list[tuple[str, dict[str, Any]]]:
    """События, принятые, но не обработанные из-за остановки процесса (свежие, по порядку)."""
    rows = await pool.fetch(
        """
        SELECT update_id, payload FROM updates
        WHERE processed_at IS NULL
          AND created_at > now() - make_interval(mins => $1)
        ORDER BY id
        """,
        REQUEUE_WINDOW_MINUTES,
    )
    return [(r["update_id"], json.loads(r["payload"])) for r in rows]


async def upsert_user(
    pool: asyncpg.Pool, user_id: int, name: str, username: str | None
) -> None:
    await pool.execute(
        """
        INSERT INTO bot_users (user_id, name, username)
        VALUES ($1, $2, $3)
        ON CONFLICT (user_id) DO UPDATE
           SET name = EXCLUDED.name,
               username = EXCLUDED.username,
               last_seen = now()
        """,
        user_id,
        name,
        username,
    )


async def save_chat(
    pool: asyncpg.Pool, chat_id: int, is_channel: bool, added_by: int | None
) -> None:
    await pool.execute(
        """
        INSERT INTO chats (chat_id, is_channel, added_by)
        VALUES ($1, $2, $3)
        ON CONFLICT (chat_id) DO UPDATE
           SET is_channel = EXCLUDED.is_channel, added_by = EXCLUDED.added_by
        """,
        chat_id,
        is_channel,
        added_by,
    )


async def delete_chat(pool: asyncpg.Pool, chat_id: int) -> None:
    await pool.execute("DELETE FROM chats WHERE chat_id = $1", chat_id)


async def purge_old_updates(pool: asyncpg.Pool, retention_days: int) -> int:
    result = await pool.execute(
        "DELETE FROM updates WHERE created_at < now() - make_interval(days => $1)",
        retention_days,
    )
    return int(result.rsplit(" ", 1)[-1])


async def purge_stale_conversations(pool: asyncpg.Pool, ttl_hours: int) -> int:
    result = await pool.execute(
        "DELETE FROM conversations WHERE updated_at < now() - make_interval(hours => $1)",
        ttl_hours,
    )
    return int(result.rsplit(" ", 1)[-1])
