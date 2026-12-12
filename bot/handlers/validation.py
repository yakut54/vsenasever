"""Проверка строк списка: отсев мусора и структура результата впитывания."""
from __future__ import annotations

import re
from typing import NamedTuple

WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё]+")


class Absorb(NamedTuple):
    """Что приняли из сообщения и что не поместилось в лимиты заявки."""

    used: bool
    rejected: list[str]
    dropped_items: int = 0
    dropped_photos: int = 0

    @property
    def limited(self) -> bool:
        return bool(self.dropped_items or self.dropped_photos)


def _is_junk(line: str, junk_words: frozenset[str]) -> bool:
    """Строка состоит только из приветствий, служебных слов или мата."""
    words = [w.lower().replace("ё", "е") for w in WORD_RE.findall(line)]
    if not words:
        return False
    return all(
        any(w == junk or (len(junk) >= 4 and w.startswith(junk)) for junk in junk_words)
        for w in words
    )


def _looks_like_part(line: str, junk_words: frozenset[str]) -> bool:
    """Отсекаем «+», «!», эмодзи и бред вроде «тест»; номер детали из цифр пропускаем."""
    if len(line) < 3:
        return False
    if not WORD_RE.search(line):
        digits = line.replace(" ", "")
        return len(digits) >= 3 and digits.isdigit()
    return not _is_junk(line, junk_words)
