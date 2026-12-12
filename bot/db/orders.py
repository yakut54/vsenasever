"""Заявки: создание, отметки доставки и повтор неотправленных."""
from __future__ import annotations

import json
from typing import Any

import asyncpg

_ORDER_FIELDS = (
    "user_id",
    "name",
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
    "inn",
    "company_name",
    "company_status",
)


async def create_order(pool: asyncpg.Pool, order: dict[str, Any]) -> int:
    values = [order.get(field) for field in _ORDER_FIELDS]
    return await pool.fetchval(
        """
        INSERT INTO orders (
            user_id, name, phone, city, payer_type,
            tech_type, brand, ident_kind, ident_value, items, term, quality,
            inn, company_name, company_status, images
        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16::jsonb)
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
