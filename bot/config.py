"""Настройки бота из переменных окружения (.env). Секреты в коде не хранятся."""
from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass

_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
_SECRET_RE = re.compile(r"[A-Za-z0-9-]{5,256}")

# Слова, из которых не может состоять позиция заявки: приветствия, служебные
# ответы, мат. Слова короче 4 символов сравниваются целиком, длиннее — по началу
# слова (корни), поэтому «говн» ловит и «говно», и «говна».
# Переопределяется переменной окружения JUNK_WORDS (через запятую).
DEFAULT_JUNK_WORDS = frozenset(
    {
        # приветствия и служебные ответы
        "здравствуйте", "здравствуй", "привет", "приветик", "прив", "хай",
        "hello", "hi", "добрый", "день", "вечер", "утро", "ночи",
        "да", "нет", "ок", "окей", "ага", "угу", "ну", "это", "этот",
        "мне", "вы", "ты", "не", "на", "по", "в", "и", "а", "но",
        "пожалуйста", "спасибо",
        # «проверяю бота», разговорные ответы
        "тест", "тестирую", "тестирование", "проверка", "проверяю",
        "чекаю", "бот", "ехали", "поехали", "го", "давай", "покажи",
        "смотри", "вот", "нужно", "надо",
        # команды-обманки: заявку ими не изменить, бот попросит название детали
        "изменить", "поменять", "отменить", "добавить",
        # мат и грубости
        "хуй", "хуя", "хую", "хуе", "хуйн", "нахуй", "нахер", "хер", "херн",
        "пизд", "бля", "блят", "бляд", "еба", "ебу", "ебал", "ебан", "ебат",
        "ебуч", "сучк", "говн", "гавн", "дерьм", "залуп", "пидор", "пидар",
        "гандон", "мудак", "мудил", "жоп", "пошел", "пошла", "пошли", "иди",
    }
)


def _words(raw: str) -> frozenset[str]:
    items = (item.strip().lower().replace("ё", "е") for item in raw.split(","))
    return frozenset(item for item in items if item)


@dataclass(frozen=True)
class Settings:
    database_url: str
    max_bot_token: str
    webhook_secret: str
    webhook_path: str
    max_api_base: str
    ca_bundle: str
    api_timeout_sec: int
    api_retries: int
    manager_channel_id: int | None
    delivery_irkutsk_rub: int
    draft_ttl_hours: int
    updates_retention_days: int
    log_level: str
    dadata_api_key: str = ""
    junk_words: frozenset[str] = DEFAULT_JUNK_WORDS


def _required(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Не задана обязательная переменная окружения {name}")
    return value


def _integer(env: Mapping[str, str], name: str, default: int, minimum: int) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise RuntimeError(f"{name} должен быть целым числом, получено: {raw!r}") from None
    if value < minimum:
        raise RuntimeError(f"{name} должен быть не меньше {minimum}, получено: {value}")
    return value


def _optional_integer(env: Mapping[str, str], name: str) -> int | None:
    raw = env.get(name, "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        raise RuntimeError(f"{name} должен быть целым числом, получено: {raw!r}") from None


def load(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env

    log_level = (env.get("LOG_LEVEL", "").strip() or "INFO").upper()
    if log_level not in _LOG_LEVELS:
        raise RuntimeError(f"LOG_LEVEL должен быть одним из {sorted(_LOG_LEVELS)}")

    base = env.get("MAX_API_BASE", "").strip() or "https://platform-api2.max.ru/"
    if not base.endswith("/"):
        base += "/"

    webhook_secret = _required(env, "MAX_WEBHOOK_SECRET")
    if not _SECRET_RE.fullmatch(webhook_secret):
        raise RuntimeError(
            "MAX_WEBHOOK_SECRET: допустимы только A-Z, a-z, 0-9 и дефис, длина 5-256 "
            "(требование MAX). Пример: openssl rand -hex 24"
        )

    return Settings(
        database_url=_required(env, "DATABASE_URL"),
        max_bot_token=_required(env, "MAX_BOT_TOKEN"),
        webhook_secret=webhook_secret,
        webhook_path=env.get("MAX_WEBHOOK_PATH", "").strip() or "/webhook",
        max_api_base=base,
        ca_bundle=env.get("SSL_CERT_FILE", "").strip() or "/etc/ssl/certs/ca-certificates.crt",
        api_timeout_sec=_integer(env, "API_TIMEOUT_SEC", 10, 1),
        api_retries=_integer(env, "API_RETRIES", 3, 0),
        manager_channel_id=_optional_integer(env, "MANAGER_CHANNEL_ID"),
        delivery_irkutsk_rub=_integer(env, "DELIVERY_IRKUTSK_RUB", 500, 0),
        draft_ttl_hours=_integer(env, "DRAFT_TTL_HOURS", 24, 1),
        updates_retention_days=_integer(env, "UPDATES_RETENTION_DAYS", 30, 1),
        log_level=log_level,
        dadata_api_key=env.get("DADATA_API_KEY", "").strip(),
        junk_words=_words(env.get("JUNK_WORDS", "")) or DEFAULT_JUNK_WORDS,
    )
