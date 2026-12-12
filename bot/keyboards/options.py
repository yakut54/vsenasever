"""Справочники и переключатели: техника, марки, способы, параметры."""
from __future__ import annotations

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
ORG_PAYER = "Организация (безнал)"
PAYERS: list[str] = ["Физлицо", ORG_PAYER]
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

_CYCLES = {
    "tech_type": TECH_TYPES,
    "term": TERMS,
    "quality": QUALITIES,
    "payer": PAYERS,
}


def pick_options(name: str) -> list[tuple[str, str]]:
    """Варианты (значение, подпись) для пикера параметра; '' = «не указана» у техники."""
    values = _CYCLES[name]
    pairs = [(value, value) for value in values]
    if name == "tech_type":
        pairs[0] = ("", "Не указана")
    return pairs


def option_label(values: list[tuple[str, str]], key: str) -> str | None:
    return next((label for k, label in values if k == key), None)
