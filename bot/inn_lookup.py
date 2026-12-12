"""Проверка контрагента по ИНН: валидация и опциональный запрос к DaData.

DaData используется только если задан DADATA_API_KEY. Любая ошибка, таймаут
или «не найдено» не блокирует заявку — возвращаем (None, None).
"""
from __future__ import annotations

import logging

import httpx

log = logging.getLogger("inn_lookup")

DADATA_URL = "https://suggestions.dadata.ru/suggestions/api/4_1/rs/findById/party"
TIMEOUT = 3.0


def is_valid_inn(inn: str) -> bool:
    """Проверяет формат (10 цифр — юрлицо, 12 — ИП) и контрольную сумму ИНН."""
    if not inn.isdigit() or len(inn) not in (10, 12):
        return False
    return _check_digits(inn)


def _check_digits(inn: str) -> bool:
    if len(inn) == 10:
        coeffs = [2, 4, 10, 3, 5, 9, 4, 6, 8]
        expected = int(inn[9])
        total = sum(int(d) * c for d, c in zip(inn[:9], coeffs, strict=False))
        return (total % 11) % 10 == expected

    coeffs_11 = [7, 2, 4, 10, 3, 5, 9, 4, 6, 8]
    coeffs_12 = [3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8]
    n11 = sum(int(d) * c for d, c in zip(inn[:10], coeffs_11, strict=False)) % 11 % 10
    n12 = sum(int(d) * c for d, c in zip(inn[:11], coeffs_12, strict=False)) % 11 % 10
    return n11 == int(inn[10]) and n12 == int(inn[11])


def inn_link(inn: str) -> str:
    """Ссылка на проверку контрагента в сервисе «За честный бизнес»."""
    base = "https://zachestnyibiznes.ru/company/ul/" if len(inn) == 10 else "https://zachestnyibiznes.ru/ip/"
    return base + inn


async def lookup_company(
    inn: str, api_key: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> tuple[str | None, str | None]:
    """Возвращает (краткое название, статус из ЕГРЮЛ/ЕГРИП).

    (None, None) — если ключа нет, компания не найдена или DaData недоступна.
    Параметр transport нужен только в тестах (httpx.MockTransport).
    """
    if not api_key:
        return None, None

    headers = {
        "Authorization": f"Token {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(TIMEOUT), transport=transport
        ) as client:
            response = await client.post(
                DADATA_URL, json={"query": inn}, headers=headers
            )
    except Exception as exc:
        log.warning("DaData недоступен для ИНН %s: %s", inn, exc)
        return None, None

    try:
        payload = response.json()
    except ValueError:
        return None, None
    suggestions = payload.get("suggestions") or []
    if not suggestions:
        return None, None

    data = suggestions[0].get("data") or {}
    name = data.get("name") or {}
    state = data.get("state") or {}
    return name.get("short_with_opf"), state.get("status")
