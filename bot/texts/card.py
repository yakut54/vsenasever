"""Карточка заявки для канала менеджеров и финальное сообщение клиенту."""
from __future__ import annotations

import re
from datetime import UTC, datetime
from html import escape
from typing import Any

from inn_lookup import inn_link
from keyboards import ORG_PAYER

from .common import CARD_ITEMS_LIMIT, IRKUTSK, clip


def order_accepted(number: int, delivery_rub: int) -> str:
    return clip(
        f"✅ Заявка №{number} принята.\n\n"
        "Менеджер проверит наличие и сроки и позвонит по указанному номеру. "
        "Обычно это занимает несколько часов в рабочее время.\n\n"
        "Доставка:\n"
        f"• по Иркутску до транспортной компании — {delivery_rub} ₽\n"
        "• межгород — по тарифам ТК, оплачивает получатель\n"
        "• из Китая — 40–60 дней\n\n"
        "Чтобы оформить ещё одну заявку, нажмите «🆕 Новая заявка» ниже "
        "или просто напишите, что нужно."
    )


_MONTHS_GEN = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]


def _fmt_time(value: Any) -> str:
    if not isinstance(value, datetime):
        return "—"
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    local = value.astimezone(IRKUTSK)
    return f"{local.day} {_MONTHS_GEN[local.month - 1]} {local.year}, {local:%H:%M}"


_CODE_RUN = re.compile(r"\S*\d{7,}\S*")


def _code_digit_runs(line: str) -> str:
    """Цифровые куски артикула (7+ цифр подряд) — в <code>, чтобы MAX не
    распознавал их как номер телефона. Имя и количество остаются обычным текстом."""
    return _CODE_RUN.sub(lambda m: f"<code>{m.group(0)}</code>", line)


def order_card(order: dict[str, Any]) -> str:
    """Карточка заявки для канала. Ключи — жирным (HTML), значения — как есть.

    Пользовательский ввод экранируется: <, >, & в имени/городе/артикулах
    не должны ломать разметку и отправку.
    """

    def esc(value: Any) -> str:
        return escape(str(value or ""), quote=True)

    tech_parts = [x for x in (order.get("tech_type"), order.get("brand")) if x]
    tech = " · ".join(tech_parts) or "не указана"
    images = order.get("images") or []
    items = clip(order.get("items") or "—", CARD_ITEMS_LIMIT)
    # Цифровые куски артикула — в <code> (иначе MAX подсвечивает их как телефон),
    # имя и количество позиции — обычным шрифтом.
    item_lines = "\n".join(_code_digit_runs(esc(line)) for line in items.splitlines())

    lines = [
        f"🆕 <b>Заявка №{order['id']}</b>",
        "",
        f"👤 {esc(order.get('name') or 'без имени')} · user_id {order.get('user_id')}",
        f"📱 {esc(order.get('phone') or 'телефон не указан')}",
        f"🏙 {esc(order.get('city') or 'город не указан')}",
        f"<b>💳 Плательщик:</b> {esc(order.get('payer_type') or '—')}",
    ]
    inn = order.get("inn")
    if order.get("payer_type") == ORG_PAYER and inn:
        lines.append(f"🏢 <b>ИНН:</b> <code>{esc(inn)}</code>")
        if order.get("company_name"):
            lines.append(f"🏢 <b>Компания:</b> {esc(order['company_name'])}")
        status = order.get("company_status")
        if status and status != "ACTIVE":
            lines.append(f"⚠️ <b>Статус:</b> {esc(status)}")
        lines.append(f"🔗 {esc(inn_link(inn))}")
    lines += [
        "",
        f"<b>🚚 Техника:</b> {esc(tech)}",
    ]
    if order.get("ident_value"):
        kind = order.get("ident_kind") or "VIN / номер кузова"
        lines.append(f"<b>🔖 {esc(kind)}:</b> {esc(clip(order['ident_value'], 200))}")
    lines += [
        "",
        f"<b>⏱ Срок:</b> {esc(order.get('term') or '—')}",
        f"<b>🎯 Качество:</b> {esc(order.get('quality') or '—')}",
        "",
        "<b>🛠 Запчасти:</b>",
        item_lines,
    ]
    if images:
        lines.append(f"\n<b>📷 Фото:</b> {len(images)}")
    lines.append(f"\n🕒 {_fmt_time(order.get('created_at'))} (Иркутск)")
    return clip("\n".join(lines))
