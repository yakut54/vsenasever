"""Все тексты бота и карточка заявки для канала менеджеров.

Тексты правятся здесь, логика их не знает (правило «конфигурация отдельно от кода»).
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from html import escape
from typing import Any

from limits import MAX_ITEMS, MAX_STORED_PHOTOS

IRKUTSK = timezone(timedelta(hours=8))
MAX_TEXT = 4000
MAX_PHOTOS = 12
CARD_ITEMS_LIMIT = 1800

GREETING = """Здравствуйте! Я бот по подбору автозапчастей.

Работаем с грузовыми, спецтехникой и легковыми: Европа, Япония, Китай, Россия.
По американским маркам подбор ограничен — уточнит менеджер.

Что важно знать:
• Подбор по VIN, номеру кузова или серийному номеру техники
• Склад в Иркутске: отгрузка в течение недели, до ТК по городу — {delivery} ₽,
  дальше по тарифам транспортной компании
• Поставка из регионов России и напрямую из Китая: дешевле, срок 40–60 дней
• Цена зависит от срока: срочно — до x2, долгое ожидание дешевле
• Оригинал или аналог — на ваш выбор

Соберу заявку и передам менеджеру: он проверит наличие, назовёт цену и сроки.

Начнём?"""


def greeting(delivery_rub: int) -> str:
    return GREETING.format(delivery=delivery_rub)

QUICK_PROMPT = """Напишите, что нужно, — по одной позиции в строке.

Минимум — название детали. Если знаете, добавьте номер и количество:
• Форсунка 4M51, 4 шт.
• Стойка амортизатора передняя, левая

Фото накладной, шильдика или самой детали тоже подойдёт — можно несколько
сообщений подряд. Когда закончите, нажмите «Далее»."""

TECH_PROMPT = "Какая техника? Выберите вариант кнопкой ниже."

BRAND_PROMPT = "Уточните марку — или пропустите этот шаг."

IDENT_PROMPT = (
    "Укажите машину, чтобы менеджер подобрал деталь точнее. Это необязательно.\n\n"
    "VIN — 17 символов из документов или с шильдика.\n"
    "Номер кузова — для кузовных деталей.\n"
    "Серийный номер — для спецтехники.\n"
    "Модель и год — например, «Howo 2019».\n\n"
    "Не знаете — нажмите «Пропустить»."
)

IDENT_VALUE_PROMPTS = {
    "vin": "Пришлите VIN — текстом или фото шильдика. VIN — 17 символов, латиница и цифры.",
    "body": "Пришлите номер кузова — текстом или фото документа.",
    "serial": "Пришлите серийный номер техники — текстом или фото шильдика.",
    "none": "Напишите модель и год выпуска, например: «Howo 2019» или «Toyota Camry 2015».",
}

IDENT_PHOTO_UNREAD = """Фото сохранил в заявку, но номер с фото не распознаю — пришлите его текстом.

Не знаете — нажмите «Пропустить»."""

IDENT_SKIPPED = "VIN / номер кузова: не указано"

IDENT_SKIP_WORDS = {"пропустить", "пропуск", "не знаю", "нет", "нету"}

PARTS_PROMPT = """Добавьте позиции — текстом или фото, по одной в строке.

Например: «Тормозные колодки WVA 29087, 1 компл.»
Подойдут накладная, скриншот каталога или фото детали — можно несколько
сообщений подряд. Когда закончите, нажмите «Далее»."""

CITY_PROMPT = "В какой город доставлять? Напишите название города."

PHONE_PROMPT = """Оставьте номер телефона, чтобы менеджер мог связаться: кнопкой ниже или текстом.

Отправляя номер, вы соглашаетесь на обработку данных для расчёта заявки."""

PHONE_INVALID = "Не получилось разобрать номер. Пример: +7 999 000-11-22 или 8 999 000 11 22."

CITY_INVALID = "Похоже, это не название города. Напишите город текстом, например: Иркутск."

IDENT_INVALID = (
    "Не похоже на идентификатор. Пришлите VIN, номер кузова или серийный номер — "
    "текстом или фото шильдика."
)

CARD_DELIVERY_ERROR = (
    "Заявка сохранена, но канал менеджеров недоступен. "
    "Мы отправим её повторно автоматически. Номер заявки: №{number}."
)

STALE = "Этот шаг уже пройден — продолжайте с последнего сообщения бота."

UNSUPPORTED = (
    "Голосовые, видео и файлы не принимаю. Напишите текстом или пришлите фото."
)

NUDGE = "На этом шаге нужен ответ кнопкой — выберите вариант ниже."

NOTHING_TO_SEND = "Список пока пустой: напишите хотя бы одну позицию или пришлите фото."

TERM_NOTE = "Чем короче срок, тем выше цена: срочно — до x2, долгое ожидание дешевле."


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


def _fmt_time(value: Any) -> str:
    if not isinstance(value, datetime):
        return "—"
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(IRKUTSK).strftime("%d.%m.%Y %H:%M")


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

    lines = [
        f"🆕 <b>Заявка №{order['id']}</b>",
        "",
        f"👤 {esc(order.get('name') or 'без имени')} · user_id {order.get('user_id')}",
        f"📱 {esc(order.get('phone') or 'телефон не указан')}",
        f"🏙 {esc(order.get('city') or 'город не указан')}",
        f"<b>💳 Плательщик:</b> {esc(order.get('payer_type') or '—')}",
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
        esc(clip(order.get("items") or "—", CARD_ITEMS_LIMIT)),
    ]
    if images:
        lines.append(f"\n<b>📷 Фото:</b> {len(images)}")
    lines.append(f"\n🕒 {_fmt_time(order.get('created_at'))} (Иркутск)")
    return clip("\n".join(lines))
