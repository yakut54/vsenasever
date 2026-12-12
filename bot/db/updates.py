"""Журнал событий: дедупликация, пометка обработки, повтор и чистка."""
from __future__ import annotations

import json
from typing import Any

import asyncpg

REQUEUE_WINDOW_MINUTES = 15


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


async def purge_old_updates(pool: asyncpg.Pool, retention_days: int) -> int:
    result = await pool.execute(
        "DELETE FROM updates WHERE created_at < now() - make_interval(days => $1)",
        retention_days,
    )
    return int(result.rsplit(" ", 1)[-1])
