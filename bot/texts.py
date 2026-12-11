"""Все тексты бота и карточка заявки для канала менеджеров.

Тексты правятся здесь, логика их не знает (правило «конфигурация отдельно от кода»).
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from typing import Any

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

QUICK_PROMPT = """Напишите, что нужно, в свободной форме — можно списком или фото.

Например: «Форсунка 4M51, 4 шт.» или «Стойка амортизатора передняя, левая».

Отправляйте по одному сообщению или несколько подряд — я всё соберу."""

TECH_PROMPT = "Какая техника? Выберите вариант кнопкой ниже."

BRAND_PROMPT = "Уточните марку — или пропустите этот шаг."

IDENT_PROMPT = "Как уточним деталь? Выберите способ ниже."

IDENT_VALUE_PROMPTS = {
    "vin": "Пришлите VIN — текстом или фото шильдика. VIN — 17 символов, латиница и цифры.",
    "body": "Пришлите номер кузова — текстом или фото документа.",
    "serial": "Пришлите серийный номер техники — текстом или фото шильдика.",
    "none": "Напишите модель и год выпуска, например: «Howo 2019» или «Toyota Camry 2015».",
}

PARTS_PROMPT = """Теперь список запчастей: текстом или фото.

Можно несколько сообщений подряд — накладная, скриншот из каталога, фото детали.
Когда закончите, нажмите «Далее»."""

CITY_PROMPT = "В какой город доставлять? Напишите название города."

PHONE_PROMPT = """Оставьте номер телефона, чтобы менеджер мог связаться: кнопкой ниже или текстом.

Отправляя номер, вы соглашаетесь на обработку данных для расчёта заявки."""

PHONE_INVALID = "Не получилось разобрать номер. Пример: +7 999 000-11-22 или 8 999 000 11 22."

CITY_INVALID = "Похоже, это не название города. Напишите город текстом, например: Иркутск."

CARD_DELIVERY_ERROR = (
    "Заявка сохранена, но канал менеджеров недоступен. "
    "Мы отправим её повторно автоматически. Номер заявки: №{number}."
)

STALE = "Этот шаг уже пройден — продолжайте с последнего сообщения бота."

UNSUPPORTED = "Видео и файлы не принимаю. Пришлите текст или фото."

NUDGE = "На этом шаге нужен ответ кнопкой — выберите вариант ниже."

NOTHING_TO_SEND = "Список пока пустой: напишите хотя бы одну позицию или пришлите фото."

TERM_NOTE = "Чем короче срок, тем выше цена: срочно — до x2, долгое ожидание дешевле."


def clip(text: str, limit: int = MAX_TEXT) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def parts_screen(items: list[str], photos: int) -> str:
    lines = [f"• {clip(i, 120)}" for i in items[:20]]
    if len(items) > 20:
        lines.append(f"…и ещё {len(items) - 20}")
    body = "\n".join(lines) if lines else "пока пусто"
    return clip(
        f"Список запчастей ({len(items)} поз., фото: {photos}):\n\n{body}\n\n"
        "Пришлите ещё текстом или фото — или нажмите «Далее»."
    )


def params_screen(data: dict[str, Any]) -> str:
    items = data.get("items") or []
    return clip(
        "Параметры предложения — нажмите кнопку, чтобы изменить:\n\n"
        f"⏱ Срок: {data.get('term')}\n"
        f"🎯 Качество: {data.get('quality')}\n"
        f"💳 Плательщик: {data.get('payer')}\n\n"
        f"{TERM_NOTE}\n\n"
        f"Запчасти: {len(items)} поз., фото: {len(data.get('images') or [])}"
    )


def parts_locked(items: int, photos: int) -> str:
    return f"Список принят: {items} поз., фото: {photos}."


def params_locked(data: dict[str, Any]) -> str:
    return clip(
        "Параметры приняты:\n\n"
        f"⏱ Срок: {data.get('term')}\n"
        f"🎯 Качество: {data.get('quality')}\n"
        f"💳 Плательщик: {data.get('payer')}"
    )


def summary(data: dict[str, Any]) -> str:
    ident = data.get("ident_value")
    tech = " · ".join(x for x in (data.get("tech_type"), data.get("brand")) if x)
    lines = [
        "Проверьте заявку перед отправкой:",
        "",
        f"Техника: {tech or 'не указана'}",
    ]
    if ident:
        lines.append(f"{data.get('ident_kind') or 'Идентификатор'}: {clip(ident, 120)}")
    lines += [
        f"Запчасти: {len(data.get('items') or [])} поз., фото: {len(data.get('images') or [])}",
        f"Срок: {data.get('term')}",
        f"Качество: {data.get('quality')}",
        f"Плательщик: {data.get('payer')}",
    ]
    return clip("\n".join(lines))


def confirm_profile(city: str, phone: str) -> str:
    return clip(
        "Ваши данные сохранены:\n\n"
        f"🏙 Город: {city}\n"
        f"📱 Телефон: {phone}\n\n"
        "Если всё верно, отправляйте заявку.\n\n"
        "Отправляя номер, вы соглашаетесь на обработку данных для расчёта заявки."
    )


def order_accepted(number: int, delivery_rub: int) -> str:
    return clip(
        f"✅ Заявка №{number} принята.\n\n"
        "Менеджер проверит наличие и сроки и пришлёт коммерческое предложение в этот чат. "
        "Обычно это занимает несколько часов в рабочее время.\n\n"
        "Доставка:\n"
        f"• по Иркутску до транспортной компании — {delivery_rub} ₽\n"
        "• межгород — по тарифам ТК, оплачивает получатель\n"
        "• из Китая — 40–60 дней\n\n"
        "Нужно что-то уточнить — просто ответьте на это сообщение."
    )


def _fmt_time(value: Any) -> str:
    if not isinstance(value, datetime):
        return "—"
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(IRKUTSK).strftime("%d.%m.%Y %H:%M")


def order_card(order: dict[str, Any]) -> str:
    username = order.get("username")
    contact = f"@{username}" if username else "без @username"
    tech = " · ".join(x for x in (order.get("tech_type"), order.get("brand")) if x) or "не указана"
    images = order.get("images") or []

    lines = [
        f"🆕 Заявка №{order['id']}",
        "",
        f"👤 {order.get('name') or 'без имени'} ({contact}, user_id {order.get('user_id')})",
        f"📱 {order.get('phone') or 'телефон не указан'}",
        f"🏙 {order.get('city') or 'город не указан'}",
        f"💳 Плательщик: {order.get('payer_type') or '—'}",
        "",
        f"🚚 Техника: {tech}",
    ]
    if order.get("ident_value"):
        lines.append(
            f"🔖 {order.get('ident_kind') or 'Идентификатор'}: {clip(order['ident_value'], 200)}"
        )
    lines += [
        "",
        f"⏱ Срок: {order.get('term') or '—'}",
        f"🎯 Качество: {order.get('quality') or '—'}",
        "",
        "🛠 Запчасти:",
        clip(order.get("items") or "—", CARD_ITEMS_LIMIT),
    ]
    if images:
        lines.append(f"\n📷 Фото: {len(images)}")
    lines.append(f"\n🕒 {_fmt_time(order.get('created_at'))} (Иркутск)")
    return clip("\n".join(lines))
