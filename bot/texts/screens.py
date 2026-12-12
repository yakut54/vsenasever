"""Экраны диалога: список, параметры, сводка заявки."""
from __future__ import annotations

from typing import Any

from .common import clip, rejected_note
from .prompts import TERM_NOTE


def parts_screen(
    items: list[str],
    photos: int,
    rejected: list[str] | None = None,
    note: str = "",
) -> str:
    lines = [f"• {clip(i, 120)}" for i in items[:20]]
    if len(items) > 20:
        lines.append(f"…и ещё {len(items) - 20}")
    body = "\n".join(lines) if lines else "пока пусто"
    text = (
        f"Список запчастей ({len(items)} поз., фото: {photos}):\n\n{body}\n\n"
        "Пришлите ещё текстом или фото — или нажмите «Далее»."
    )
    if rejected:
        text += f"\n\n{rejected_note(rejected)}"
    if note:
        text += f"\n\n{note}"
    return clip(text)


def params_screen(
    data: dict[str, Any], rejected: list[str] | None = None, note: str = ""
) -> str:
    items = data.get("items") or []
    text = (
        "Параметры предложения — нажмите кнопку, чтобы изменить:\n\n"
        f"🚚 Техника: {data.get('tech_type') or 'не указана'}\n"
        f"⏱ Срок: {data.get('term')}\n"
        f"🎯 Качество: {data.get('quality')}\n"
        f"💳 Плательщик: {data.get('payer')}\n\n"
        f"{TERM_NOTE}\n\n"
        f"Запчасти: {len(items)} поз., фото: {len(data.get('images') or [])}"
    )
    if rejected:
        text += f"\n\n{rejected_note(rejected)}"
    if note:
        text += f"\n\n{note}"
    return clip(text)


def parts_locked(items: int, photos: int) -> str:
    return f"Список принят: {items} поз., фото: {photos}."


def params_locked(data: dict[str, Any]) -> str:
    return clip(
        "Параметры приняты:\n\n"
        f"🚚 Техника: {data.get('tech_type') or 'не указана'}\n"
        f"⏱ Срок: {data.get('term')}\n"
        f"🎯 Качество: {data.get('quality')}\n"
        f"💳 Плательщик: {data.get('payer')}"
    )


def review_screen(
    data: dict[str, Any], rejected: list[str] | None = None, note: str = ""
) -> str:
    items = data.get("items") or []
    photos = len(data.get("images") or [])
    preview = [f"• {clip(i, 100)}" for i in items[:5]]
    if len(items) > 5:
        preview.append(f"…и ещё {len(items) - 5}")
    if not preview:
        preview.append(
            "• текст не указан — менеджер посмотрит фото" if photos else "• пока пусто"
        )
    lines = [
        "Проверьте заявку перед отправкой:",
        "",
        f"🚚 Техника: {data.get('tech_type') or 'не указана'}",
    ]
    if data.get("ident_value"):
        kind = data.get("ident_kind") or "VIN / номер кузова"
        lines.append(f"🔖 {kind}: {clip(data['ident_value'], 120)}")
    lines += [
        "🛠 Запчасти:",
        *preview,
    ]
    if photos:
        lines.append(f"📷 Фото: {photos}")
    lines += [
        "",
        f"⏱ Срок: {data.get('term')}",
        f"🎯 Качество: {data.get('quality')}",
        f"💳 Плательщик: {data.get('payer')}",
    ]
    if data.get("inn"):
        lines.append(f"🏢 ИНН: {data['inn']}")
        if data.get("company_name"):
            lines.append(f"🏢 Компания: {data['company_name']}")
    lines += [
        f"🏙 Город: {data.get('city') or '—'}",
        f"📱 Телефон: {data.get('phone') or '—'}",
        "",
        "Если всё верно — отправляйте: менеджер проверит наличие, "
        "назовёт цену и сроки.",
    ]
    text = "\n".join(lines)
    if rejected:
        text += f"\n\n{rejected_note(rejected)}"
    if note:
        text += f"\n\n{note}"
    return clip(text)
