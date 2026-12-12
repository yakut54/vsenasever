"""Базовые примитивы inline-клавиатур MAX: кнопки, пейлоад, вложение."""
from __future__ import annotations

from typing import Any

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
