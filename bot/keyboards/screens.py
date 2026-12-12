"""Клавиатуры экранов: приветствие, техника, марки, идентификатор, список, параметры."""
from __future__ import annotations

from typing import Any

from .base import _button, _step_button
from .options import (
    BRAND_OPTIONS,
    DEFAULTS,
    IDENT_OPTIONS,
    ORG_PAYER,
    PARAM_LABELS,
    TECH_OPTIONS,
    pick_options,
)


def greeting() -> list[list[dict[str, Any]]]:
    return [
        [_step_button("start", "quick", "⚡ Быстрая заявка")],
        [_step_button("start", "tech", "🔍 Подбор по технике")],
    ]


def after_order() -> list[list[dict[str, Any]]]:
    # Одна кнопка: после заявки клиент хочет просто начать новую, а не выбирать
    # между «быстрой» и «подбором по технике» — это и вызывало путаницу.
    return [[_step_button("start", "quick", "🆕 Новая заявка")]]


def tech_type() -> list[list[dict[str, Any]]]:
    rows = [[_step_button("tech", "set", label, key)] for key, label in TECH_OPTIONS]
    rows.append([_step_button("tech", "skip", "Пропустить")])
    return rows


def brand(tech: str) -> list[list[dict[str, Any]]]:
    options = BRAND_OPTIONS.get(tech, [])
    rows: list[list[dict[str, Any]]] = []
    pair: list[dict[str, Any]] = []
    for key, label in options:
        pair.append(_step_button("brand", "set", label, key))
        if len(pair) == 2:
            rows.append(pair)
            pair = []
    if pair:
        rows.append(pair)
    rows.append([_step_button("brand", "skip", "Пропустить")])
    return rows


def ident_kind() -> list[list[dict[str, Any]]]:
    rows = [[_step_button("ident", "set", label, key)] for key, label in IDENT_OPTIONS]
    rows.append([_step_button("ident", "skip", "Пропустить")])
    return rows


def ident_ask(current: dict[str, Any] | None = None) -> list[list[dict[str, Any]]]:
    """Клавиатура ручного ввода идентификатора: отказ — кнопкой, а не словом."""
    has_value = bool((current or {}).get("ident_value"))
    label = "🗑 Убрать" if has_value else "⏭ Пропустить"
    return [[_step_button("identv", "skip", label)]]


def parts() -> list[list[dict[str, Any]]]:
    return [
        [_step_button("parts", "next", "✅ Далее")],
        [_step_button("parts", "clear", "✏️ Очистить список")],
    ]


def clear_confirm() -> list[list[dict[str, Any]]]:
    return [
        [_step_button("parts", "clear_yes", "🗑 Да, удалить всё")],
        [_step_button("parts", "clear_no", "↩️ Оставить")],
    ]


def _ident_caption(current: dict[str, Any] | None) -> str:
    data = current or {}
    kind = data.get("ident_kind") or "VIN / номер кузова"
    value = data.get("ident_value")
    if not value:
        return f"🚙 {kind}: не указано"
    short = value if len(value) <= 22 else value[:21] + "…"
    return f"🚙 {kind}: {short}"


def _inn_caption(data: dict[str, Any] | None) -> str:
    return f"🏢 ИНН: {(data or {}).get('inn') or 'не указан'}"


def params(current: dict[str, str]) -> list[list[dict[str, Any]]]:
    rows: list[list[dict[str, Any]]] = []
    for name, label in PARAM_LABELS.items():
        value = current.get(name) or DEFAULTS[name] or "не указана"
        rows.append([_step_button("params", name, f"{label}: {value}")])
        if name == "tech_type":
            # VIN/кузов необязателен: быстрый вход не должен тормозить заявку.
            rows.append([_step_button("params", "ident", _ident_caption(current))])
    rows.append([_step_button("params", "next", "✅ Далее (город и контакт)")])
    return rows


def param_picker(name: str, current: str) -> list[list[dict[str, Any]]]:
    """Пикер одного параметра: все варианты разом + «Назад», текущий помечен."""
    rows = []
    for value, label in pick_options(name):
        mark = "✓ " if value == current else ""
        rows.append([_step_button("pick", "set", mark + label, value)])
    rows.append([_step_button("pick", "back", "↩️ Назад")])
    return rows


def review(current: dict[str, Any] | None = None) -> list[list[dict[str, Any]]]:
    # «Отправить» — последняя: сначала редактирование, финальное действие внизу.
    data = current or {}
    rows = [
        [_step_button("review", "parts", "✏️ Изменить список")],
        [_step_button("review", "ident", _ident_caption(data))],
        [
            _step_button("review", "city", "🏙 Город"),
            _step_button("review", "phone", "📱 Телефон"),
        ],
    ]
    if data.get("payer") == ORG_PAYER:
        rows.append([_step_button("review", "inn", _inn_caption(data))])
    # Шаг назад — к параметрам; отправка остаётся последней кнопкой справа.
    rows.append([
        _step_button("review", "back", "↩️ Назад"),
        _step_button("review", "send", "✅ Отправить"),
    ])
    return rows


def phone() -> list[list[dict[str, Any]]]:
    return [[_button("📱 Отправить мой номер")]]


def inn() -> list[list[dict[str, Any]]]:
    return [[_step_button("inn", "skip", "⏭ Пропустить")]]
