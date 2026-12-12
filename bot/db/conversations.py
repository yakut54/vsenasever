"""Состояние диалога (таблица conversations)."""
from __future__ import annotations

import json
from typing import Any

import asyncpg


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


async def purge_stale_conversations(pool: asyncpg.Pool, ttl_hours: int) -> int:
    result = await pool.execute(
        "DELETE FROM conversations WHERE updated_at < now() - make_interval(hours => $1)",
        ttl_hours,
    )
    return int(result.rsplit(" ", 1)[-1])
