"""Разбор входящих обновлений MAX в простую нормализованную модель.

Остальной код не знает про структуру JSON MAX: только про Event.
"""
from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass

START_COMMAND = "/start"


@dataclass(frozen=True)
class Image:
    token: str
    url: str | None = None


@dataclass(frozen=True)
class Contact:
    phone: str | None
    verified: bool


@dataclass(frozen=True)
class Event:
    kind: str  # start | message | callback
    user_id: int
    name: str
    username: str | None
    text: str = ""
    images: tuple[Image, ...] = ()
    contact: Contact | None = None
    has_unsupported: bool = False
    callback_id: str | None = None
    payload: str = ""
    message_mid: str | None = None


def event_id(update: dict) -> str:
    """У MAX нет update_id: ключ дедупликации строим из стабильных полей события."""
    callback = update.get("callback") or {}
    if callback.get("callback_id"):
        return f"cb:{callback['callback_id']}"
    message = update.get("message") or {}
    body = message.get("body") or {}
    mid = body.get("mid") or message.get("mid")
    if mid:
        return f"mid:{mid}"
    user = update.get("user") or {}
    return "evt:{}:{}:{}:{}".format(
        update.get("update_type"),
        update.get("timestamp"),
        update.get("chat_id"),
        user.get("user_id"),
    )


def display_name(user: dict) -> str:
    full = " ".join(p for p in (user.get("first_name"), user.get("last_name")) if p).strip()
    return full or user.get("name") or "друг"


_TEL_RE = re.compile(r"^TEL[^:\r\n]*:(.+)$", re.IGNORECASE | re.MULTILINE)


def normalize_phone(raw: str) -> str | None:
    """+7XXXXXXXXXX для российских номеров, иначе +<цифры>. None, если это не номер."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 11 and digits[0] in "78":
        return "+7" + digits[1:]
    if len(digits) == 10 and digits[0] == "9":
        return "+7" + digits
    if 10 <= len(digits) <= 15 and (raw or "").strip().startswith("+"):
        return "+" + digits
    return None


def phone_from_vcf(vcf: str | None) -> str | None:
    if not vcf:
        return None
    match = _TEL_RE.search(vcf.replace("\\r\\n", "\n").replace("\\n", "\n"))
    return normalize_phone(match.group(1).strip()) if match else None


def contact_hash_matches(vcf: str | None, provided: str | None, bot_token: str) -> bool:
    """HMAC-SHA256(токен бота, vcf_info) подтверждает, что это номер самого пользователя.

    Документация не уточняет вариант переноса строк, поэтому пробуем оба.
    """
    if not vcf or not provided:
        return False
    for candidate in (vcf, vcf.replace("\r\n", "\n")):
        digest = hmac.new(bot_token.encode(), candidate.encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(digest, provided.lower()):
            return True
    return False


def _parse_attachments(
    attachments: list | None, bot_token: str
) -> tuple[tuple[Image, ...], Contact | None, bool]:
    images: list[Image] = []
    contact: Contact | None = None
    unsupported = False
    for item in attachments or []:
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        payload = item.get("payload") or {}
        if kind == "image" and payload.get("token"):
            images.append(Image(token=str(payload["token"]), url=payload.get("url")))
        elif kind == "contact":
            vcf = payload.get("vcf_info")
            contact = Contact(
                phone=phone_from_vcf(vcf),
                verified=contact_hash_matches(vcf, payload.get("hash"), bot_token),
            )
        elif kind not in {"inline_keyboard", "share", None}:
            unsupported = True
    return tuple(images), contact, unsupported


def parse_update(update: dict, bot_token: str) -> Event | None:
    """Возвращает Event для событий, которые обрабатывает бот, иначе None."""
    update_type = update.get("update_type")

    if update_type == "bot_started":
        user = update.get("user") or {}
        if not user.get("user_id") or user.get("is_bot"):
            return None
        return Event("start", int(user["user_id"]), display_name(user), user.get("username"))

    if update_type == "message_callback":
        callback = update.get("callback") or {}
        user = callback.get("user") or {}
        if not user.get("user_id") or not callback.get("callback_id") or user.get("is_bot"):
            return None
        message = update.get("message") or {}
        return Event(
            "callback",
            int(user["user_id"]),
            display_name(user),
            user.get("username"),
            callback_id=str(callback["callback_id"]),
            payload=str(callback.get("payload") or ""),
            message_mid=(message.get("body") or {}).get("mid"),
        )

    if update_type == "message_created":
        message = update.get("message") or {}
        sender = message.get("sender") or {}
        recipient = message.get("recipient") or {}
        if not sender.get("user_id") or sender.get("is_bot"):
            return None
        if recipient.get("chat_type") != "dialog":
            return None
        body = message.get("body") or {}
        text = (body.get("text") or "").strip()
        images, contact, unsupported = _parse_attachments(body.get("attachments"), bot_token)
        kind = "start" if text.lower() == START_COMMAND else "message"
        return Event(
            kind,
            int(sender["user_id"]),
            display_name(sender),
            sender.get("username"),
            text=text,
            images=images,
            contact=contact,
            has_unsupported=unsupported,
            message_mid=body.get("mid"),
        )

    return None
