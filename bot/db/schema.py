"""Схема PostgreSQL (создаётся при старте, без Alembic) и подключение к БД."""
from __future__ import annotations

import asyncpg

DDL = """
CREATE TABLE IF NOT EXISTS bot_users (
    user_id    BIGINT PRIMARY KEY,
    name       TEXT,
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
ALTER TABLE bot_users ADD COLUMN IF NOT EXISTS inn TEXT;
ALTER TABLE bot_users ADD COLUMN IF NOT EXISTS company_name TEXT;
ALTER TABLE bot_users ADD COLUMN IF NOT EXISTS company_status TEXT;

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
ALTER TABLE orders ADD COLUMN IF NOT EXISTS inn TEXT;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS company_name TEXT;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS company_status TEXT;
"""


async def connect(database_url: str) -> asyncpg.Pool:
    return await asyncpg.create_pool(
        database_url, min_size=1, max_size=5, command_timeout=30
    )


async def init(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn:
        await conn.execute(DDL)
