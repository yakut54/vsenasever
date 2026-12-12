"""Inline-клавиатуры MAX и значения переключателей.

Пейлоад кнопки: "<шаг>|<действие>" или "<шаг>|<действие>:<значение>".
Состояние берётся из БД, пейлоад нужен только чтобы понять, что нажали.
"""
from __future__ import annotations

from typing import Any

TECH_OPTIONS: list[tuple[str, str]] = [
    ("truck", "Грузовые"),
    ("special", "Спецтехника"),
    ("car", "Легковые"),
]

BRAND_OPTIONS: dict[str, list[tuple[str, str]]] = {
    "truck": [
        ("howo", "Howo"),
        ("sitrak", "Sitrak"),
        ("man", "MAN"),
        ("volvo", "Volvo"),
        ("kamaz", "КАМАЗ"),
        ("maz", "МАЗ"),
        ("ural", "Урал"),
        ("other", "Другая"),
    ],
    "special": [
        ("hitachi", "Hitachi"),
        ("komatsu", "Komatsu"),
        ("other", "Другая"),
    ],
    "car": [],
}

IDENT_OPTIONS: list[tuple[str, str]] = [
    ("vin", "VIN"),
    ("body", "Номер кузова"),
    ("serial", "Серийный номер"),
    ("none", "Модель и год"),
]

# Значения переключателей: клик переводит на следующий вариант по кругу.
TERMS: list[str] = ["До 7 дней", "7–14 дней", "14–30 дней", "Из Китая (40–60)"]
QUALITIES: list[str] = ["Оригинал / аналог", "Только оригинал", "Аналог"]
PAYERS: list[str] = ["Физлицо", "Организация (безнал)"]
TECH_TYPES: list[str] = ["", "Грузовые", "Спецтехника", "Легковые"]

DEFAULTS = {
    "tech_type": TECH_TYPES[0],
    "term": TERMS[0],
    "quality": QUALITIES[0],
    "payer": PAYERS[0],
}

# Подписи параметров на циклических кнопках: показываем текущее значение.
PARAM_LABELS = {
    "tech_type": "🚚 Техника",
    "term": "⏱ Срок",
    "quality": "🎯 Качество",
    "payer": "💳 Плательщик",
}

CALLBACK, CONTACT = "callback", "request_contact"


def _button(text: str, action: str | None = None, value: str = "") -> dict[str, Any]:
    if action is None:
        return {"type": CONTACT, "text": text}
    payload = action if not value else f"{action}:{value}"
    return {"type": CALLBACK, "text": text, "payload": payload}


def payload(step: str, action: str, value: str = "") -> str:
    return f"{step}|{action}" + (f":{value}" if value else "")


def parse_payload(raw: str) -> tuple[str, str, str]:
    """('<шаг>', '<действие>', '<значение>'); пустые поля, если формат не наш."""
    step, _, rest = (raw or "").partition("|")
    action, _, value = rest.partition(":")
    return step.strip(), action.strip(), value.strip()


def attachment(rows: list[list[dict[str, Any]]] | None) -> list[dict[str, Any]] | None:
    if rows is None:
        return None
    return [{"type": "inline_keyboard", "payload": {"buttons": rows}}]


def _step_button(step: str, action: str, text: str, value: str = "") -> dict[str, Any]:
    return {"type": CALLBACK, "text": text, "payload": payload(step, action, value)}


# --- экраны ----------------------------------------------------------------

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


def review(current: dict[str, Any] | None = None) -> list[list[dict[str, Any]]]:
    # «Отправить» — последняя: сначала редактирование, финальное действие внизу.
    return [
        [_step_button("review", "parts", "✏️ Изменить список")],
        [_step_button("review", "ident", _ident_caption(current))],
        [_step_button("review", "city", "🏙 Город")],
        [_step_button("review", "phone", "📱 Телефон")],
        [_step_button("review", "send", "✅ Отправить заявку")],
    ]


def phone() -> list[list[dict[str, Any]]]:
    return [[_button("📱 Отправить мой номер")]]


# --- переключатели ---------------------------------------------------------

_CYCLES = {
    "tech_type": TECH_TYPES,
    "term": TERMS,
    "quality": QUALITIES,
    "payer": PAYERS,
}


def cycle(name: str, current: str) -> str:
    values = _CYCLES[name]
    try:
        return values[(values.index(current) + 1) % len(values)]
    except ValueError:
        return values[0]


def option_label(values: list[tuple[str, str]], key: str) -> str | None:
    return next((label for k, label in values if k == key), None)
