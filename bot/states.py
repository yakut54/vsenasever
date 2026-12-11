"""Состояния диалога. Хранятся в PostgreSQL (таблица conversations)."""
from __future__ import annotations

IDLE = "idle"               # приветствие отправлено / готов начать
PARTS = "parts"             # ждём список запчастей (текст или фото)
TECH_TYPE = "tech_type"     # выбор типа техники
BRAND = "brand"             # выбор марки
IDENT_KIND = "ident_kind"   # выбор способа идентификации
IDENT_VALUE = "ident_value" # ввод VIN / кузова / серийного / модели и года
PARAMS = "params"           # экран параметров КП
CITY = "city"               # город доставки
PHONE = "phone"             # телефон
CONFIRM = "confirm"         # подтверждение сохранённого профиля

# Шаги, чей текущий экран несёт inline-клавиатуру. Сообщение пользователя
# снимает её: старые кнопки не должны оставаться активными в истории чата.
# PARTS сюда не входит: там тот же экран перерисовывается на месте.
KEYBOARD_STEPS = {IDLE, TECH_TYPE, BRAND, IDENT_KIND, PARAMS, CONFIRM, PHONE}
