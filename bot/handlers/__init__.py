"""Сценарий бота: подключается как `import handlers` или `from handlers import Bot`."""
from .base import Bot
from .validation import Absorb, _is_junk, _looks_like_part

__all__ = ["Bot", "Absorb", "_is_junk", "_looks_like_part"]
