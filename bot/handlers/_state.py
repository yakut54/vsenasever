"""Состояние диалога и впитывание позиций/фото в черновик."""
from __future__ import annotations

import logging
from typing import Any

import db
import keyboards
import states
import texts
from events import Event
from limits import MAX_ITEM_LEN, MAX_ITEMS, MAX_STORED_PHOTOS

from .validation import Absorb, _looks_like_part

log = logging.getLogger("bot")


class StateMixin:
    async def _save(self, user_id: int, conv: dict[str, Any]) -> None:
        await db.save_conversation(
            self.pool, user_id, conv["state"], conv["data"], conv.get("screen_mid")
        )

    @staticmethod
    def _blank_conv() -> dict[str, Any]:
        return {"state": states.IDLE, "data": {}, "screen_mid": None}

    @staticmethod
    def _blank_data() -> dict[str, Any]:
        data: dict[str, Any] = {"items": [], "images": []}
        data.update(keyboards.DEFAULTS)
        return data

    @staticmethod
    def _init_params(data: dict[str, Any]) -> None:
        for name, default in keyboards.DEFAULTS.items():
            data.setdefault(name, default)

    @staticmethod
    def _limit_note(absorb: Absorb) -> str:
        if not absorb.limited:
            return ""
        return texts.limits_note(absorb.dropped_items, absorb.dropped_photos)

    def _absorb(
        self, event: Event, conv: dict[str, Any], *, include_text: bool = True
    ) -> Absorb:
        """Добавляет позиции и фото. Возвращает, что приняли и что не влезло."""
        data = conv["data"]
        data.setdefault("items", [])
        data.setdefault("images", [])
        used = False
        rejected: list[str] = []
        dropped_items = 0
        dropped_photos = 0
        if include_text and event.text:
            for raw in event.text.splitlines():
                line = " ".join(raw.strip(" -•–—\t").split())
                if not line:
                    continue
                if not _looks_like_part(line, self.settings.junk_words):
                    rejected.append(texts.clip(line, 60))
                    continue
                if len(data["items"]) >= MAX_ITEMS:
                    dropped_items += 1
                    continue
                data["items"].append(texts.clip(line, MAX_ITEM_LEN))
                used = True
        for image in event.images:
            if len(data["images"]) >= MAX_STORED_PHOTOS:
                dropped_photos += 1
                continue
            data["images"].append(image.token)
            used = True
        if dropped_items:
            log.info("лимит позиций (%d) у %s: %d не вошли", MAX_ITEMS, event.user_id,
                     dropped_items)
        if dropped_photos:
            log.info("лимит фото (%d) у %s: %d не вошли", MAX_STORED_PHOTOS,
                     event.user_id, dropped_photos)
        return Absorb(used, rejected, dropped_items, dropped_photos)
