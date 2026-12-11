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

CREATE TABLE IF NOT EXISTS orders (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL,
    name            TEXT,
    username        TEXT,
    phone           TEXT,
    city            TEXT,
    payer_type      TEXT,
    tech_type       TEXT,
    brand           TEXT,
    ident_kind      TEXT,
    ident_value     TEXT,
    items           TEXT,
    images          JSONB NOT NULL DEFAULT '[]'::jsonb,
    term            TEXT,
    quality         TEXT,
    status          TEXT NOT NULL DEFAULT 'new',
    manager_chat_id BIGINT,
    manager_mid     TEXT,
    delivery_error  TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    delivered_at    TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS orders_created_at_idx ON orders (created_at);
CREATE INDEX IF NOT EXISTS orders_pending_idx ON orders (created_at) WHERE manager_mid IS NULL;
"""

REQUEUE_WINDOW_MINUTES = 15


async def connect(database_url: str) -> asyncpg.Pool:
    return await asyncpg.create_pool(
        database_url, min_size=1, max_size=5, command_timeout=30
    )


async def init(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn:
        await conn.execute(DDL)


# --- события ---------------------------------------------------------------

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


# --- пользователи, чаты ----------------------------------------------------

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


async def get_profile(pool: asyncpg.Pool, user_id: int) -> dict[str, Any] | None:
    row = await pool.fetchrow(
        "SELECT phone, city, payer_type, consent_at FROM bot_users WHERE user_id = $1",
        user_id,
    )
    return dict(row) if row else None


async def save_profile(
    pool: asyncpg.Pool,
    user_id: int,
    *,
    phone: str | None = None,
    city: str | None = None,
    payer_type: str | None = None,
    consent: bool = False,
) -> None:
    await pool.execute(
        """
        INSERT INTO bot_users (user_id, phone, city, payer_type, consent_at)
        VALUES ($1, $2, $3, $4, CASE WHEN $5 THEN now() ELSE NULL END)
        ON CONFLICT (user_id) DO UPDATE
           SET phone = COALESCE(EXCLUDED.phone, bot_users.phone),
               city = COALESCE(EXCLUDED.city, bot_users.city),
               payer_type = COALESCE(EXCLUDED.payer_type, bot_users.payer_type),
               consent_at = CASE
                   WHEN $5 THEN COALESCE(bot_users.consent_at, now())
                   ELSE bot_users.consent_at
               END
        """,
        user_id,
        phone,
        city,
        payer_type,
        consent,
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


# --- состояние диалога -----------------------------------------------------

async def get_conversation(pool: asyncpg.Pool, user_id: int) -> dict[str, Any] | None:
    row = await pool.fetchrow(
        "SELECT state, data, screen_mid FROM conversations WHERE user_id = $1", user_id
    )
    if row is None:
        return None
    return {
        "state": row["state"],
        "data": json.loads(row["data"]) if isinstance(row["data"], str) else dict(row["data"]),
        "screen_mid": row["screen_mid"],
    }


async def save_conversation(
    pool: asyncpg.Pool,
    user_id: int,
    state: str,
    data: dict[str, Any],
    screen_mid: str | None,
) -> None:
    await pool.execute(
        """
        INSERT INTO conversations (user_id, state, data, screen_mid)
        VALUES ($1, $2, $3::jsonb, $4)
        ON CONFLICT (user_id) DO UPDATE
           SET state = EXCLUDED.state,
               data = EXCLUDED.data,
               screen_mid = EXCLUDED.screen_mid,
               updated_at = now()
        """,
        user_id,
        state,
        json.dumps(data, ensure_ascii=False),
        screen_mid,
    )


async def reset_conversation(pool: asyncpg.Pool, user_id: int) -> None:
    await pool.execute("DELETE FROM conversations WHERE user_id = $1", user_id)


# --- заявки ----------------------------------------------------------------

_ORDER_FIELDS = (
    "user_id",
    "name",
    "username",
    "phone",
    "city",
    "payer_type",
    "tech_type",
    "brand",
    "ident_kind",
    "ident_value",
    "items",
    "term",
    "quality",
)


async def create_order(pool: asyncpg.Pool, order: dict[str, Any]) -> int:
    values = [order.get(field) for field in _ORDER_FIELDS]
    return await pool.fetchval(
        """
        INSERT INTO orders (
            user_id, name, username, phone, city, payer_type,
            tech_type, brand, ident_kind, ident_value, items, term, quality, images
        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14::jsonb)
        RETURNING id
        """,
        *values,
        json.dumps(order.get("images") or [], ensure_ascii=False),
    )


async def mark_order_delivered(
    pool: asyncpg.Pool, order_id: int, chat_id: int, mid: str | None
) -> None:
    await pool.execute(
        """
        UPDATE orders
           SET status = 'sent', manager_chat_id = $2, manager_mid = $3,
               delivered_at = now(), delivery_error = NULL
         WHERE id = $1
        """,
        order_id,
        chat_id,
        mid,
    )


async def mark_order_error(pool: asyncpg.Pool, order_id: int, error: str) -> None:
    await pool.execute(
        "UPDATE orders SET delivery_error = $2 WHERE id = $1", order_id, error[:2000]
    )


async def pending_orders(
    pool: asyncpg.Pool, limit: int, max_age_days: int
) -> list[dict[str, Any]]:
    """Заявки, которые не дошли до канала (сбой MAX API в момент отправки)."""
    rows = await pool.fetch(
        """
        SELECT * FROM orders
        WHERE manager_mid IS NULL
          AND created_at > now() - make_interval(days => $2)
          AND COALESCE(status, 'new') <> 'cancelled'
        ORDER BY id
        LIMIT $1
        """,
        limit,
        max_age_days,
    )
    return [dict(row) for row in rows]


# --- обслуживание ----------------------------------------------------------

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
