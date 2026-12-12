"""Состояния диалога. Хранятся в PostgreSQL (таблица conversations)."""
from __future__ import annotations

IDLE = "idle"               # приветствие отправлено / готов начать
PARTS = "parts"             # ждём список запчастей (текст или фото)
TECH_TYPE = "tech_type"     # выбор типа техники
BRAND = "brand"             # выбор марки
IDENT_KIND = "ident_kind"   # выбор способа идентификации
IDENT_VALUE = "ident_value" # ввод VIN / кузова / серийного / модели и года
PARAMS = "params"           # экран параметров КП
PARAM_PICK = "param_pick"   # пикер одного параметра (техника/срок/качество/плательщик)
CITY = "city"               # город доставки
PHONE = "phone"             # телефон
INPUT_INN = "input_inn"     # ввод ИНН организации (для безнала)
REVIEW = "review"           # проверка всей заявки перед отправкой

KNOWN_STATES = {
    IDLE, PARTS, TECH_TYPE, BRAND, IDENT_KIND, IDENT_VALUE, PARAMS, PARAM_PICK,
    CITY, PHONE, INPUT_INN, REVIEW,
}

# Шаги, чей текущий экран несёт inline-клавиатуру. Сообщение пользователя
# снимает её: старые кнопки не должны оставаться активными в истории чата.
# Актуальный экран с кнопками всегда уходит вниз, под последний ответ клиента.
KEYBOARD_STEPS = {
    IDLE, PARTS, TECH_TYPE, BRAND, IDENT_KIND, IDENT_VALUE, PARAMS, PARAM_PICK,
    PHONE, INPUT_INN, REVIEW,
}
