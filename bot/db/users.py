"""Пользователи и чаты/каналы бота."""
from __future__ import annotations

from typing import Any

import asyncpg


async def upsert_user(pool: asyncpg.Pool, user_id: int, name: str) -> None:
    await pool.execute(
        """
        INSERT INTO bot_users (user_id, name)
        VALUES ($1, $2)
        ON CONFLICT (user_id) DO UPDATE
           SET name = EXCLUDED.name,
               last_seen = now()
        """,
        user_id,
        name,
    )


async def get_profile(pool: asyncpg.Pool, user_id: int) -> dict[str, Any] | None:
    row = await pool.fetchrow(
        "SELECT phone, city, payer_type, consent_at, inn, company_name, company_status "
        "FROM bot_users WHERE user_id = $1",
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
    inn: str | None = None,
    company_name: str | None = None,
    company_status: str | None = None,
) -> None:
    await pool.execute(
        """
        INSERT INTO bot_users (
            user_id, phone, city, payer_type, consent_at, inn, company_name, company_status
        )
        VALUES ($1, $2, $3, $4, CASE WHEN $5 THEN now() ELSE NULL END, $6, $7, $8)
        ON CONFLICT (user_id) DO UPDATE
           SET phone = COALESCE(EXCLUDED.phone, bot_users.phone),
               city = COALESCE(EXCLUDED.city, bot_users.city),
               payer_type = COALESCE(EXCLUDED.payer_type, bot_users.payer_type),
               consent_at = CASE
                   WHEN $5 THEN COALESCE(bot_users.consent_at, now())
                   ELSE bot_users.consent_at
               END,
               inn = COALESCE(EXCLUDED.inn, bot_users.inn),
               company_name = COALESCE(EXCLUDED.company_name, bot_users.company_name),
               company_status = COALESCE(EXCLUDED.company_status, bot_users.company_status)
        """,
        user_id,
        phone,
        city,
        payer_type,
        consent,
        inn,
        company_name,
        company_status,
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
