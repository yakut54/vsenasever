"""Нормализация телефонов и проверка контакта MAX (переиспользуемые утилиты)."""
from __future__ import annotations

import hashlib
import hmac
import re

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
