"""Общие текстовые утилиты: обрезка, предупреждения, лимиты."""
from __future__ import annotations

from datetime import timedelta, timezone

from limits import MAX_ITEMS, MAX_STORED_PHOTOS

IRKUTSK = timezone(timedelta(hours=8))
MAX_TEXT = 4000
MAX_PHOTOS = 12
CARD_ITEMS_LIMIT = 1800


def clip(text: str, limit: int = MAX_TEXT) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def rejected_note(rejected: list[str]) -> str:
    shown = ", ".join(f"«{clip(line, 40)}»" for line in rejected[:3])
    more = f" и ещё {len(rejected) - 3}" if len(rejected) > 3 else ""
    return (
        f"Не разобрал как позиции: {shown}{more}.\n"
        "Напишите название детали — например, «Форсунка 4M51, 4 шт»."
    )


def limits_note(dropped_items: int = 0, dropped_photos: int = 0) -> str:
    """Честное предупреждение, если ввод не поместился в лимиты заявки."""
    parts = []
    if dropped_items:
        parts.append(
            f"{dropped_items} поз. не вошли — в заявке максимум {MAX_ITEMS} позиций"
        )
    if dropped_photos:
        parts.append(f"{dropped_photos} фото не вошли — максимум {MAX_STORED_PHOTOS}")
    if not parts:
        return ""
    return f"⚠️ {'; '.join(parts)}. Остальное пришлите менеджеру."


def clear_confirm(items: int, photos: int) -> str:
    what = []
    if items:
        what.append(f"{items} поз.")
    if photos:
        what.append(f"{photos} фото")
    return f"Удалить весь список ({', '.join(what)})? Фото тоже будут удалены."
