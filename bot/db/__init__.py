"""Слой БД: подключается как `import db`, всё публичное переэкспортировано здесь."""
from .conversations import (
    get_conversation,
    purge_stale_conversations,
    reset_conversation,
    save_conversation,
)
from .orders import (
    create_order,
    mark_order_delivered,
    mark_order_error,
    pending_orders,
)
from .schema import connect, init
from .updates import mark_processed, purge_old_updates, store_update, unprocessed_updates
from .users import delete_chat, get_profile, save_chat, save_profile, upsert_user

__all__ = [
    "connect",
    "init",
    "store_update",
    "mark_processed",
    "unprocessed_updates",
    "upsert_user",
    "get_profile",
    "save_profile",
    "save_chat",
    "delete_chat",
    "get_conversation",
    "save_conversation",
    "reset_conversation",
    "purge_stale_conversations",
    "create_order",
    "mark_order_delivered",
    "mark_order_error",
    "pending_orders",
    "purge_old_updates",
]
