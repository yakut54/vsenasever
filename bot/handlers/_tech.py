"""Подбор по технике: быстрая заявка, тип, марка."""
from __future__ import annotations

from typing import Any

import keyboards
import states
import texts
from events import Event


class TechMixin:
    async def _quick(self, event: Event, conv: dict[str, Any]) -> None:
        conv["data"] = self._blank_data()
        conv["state"] = states.PARTS
        await self._answer(event, conv, rows=[])
        await self._send(event.user_id, conv, texts.QUICK_PROMPT, keyboards.parts())

    async def _pick_tech(self, event: Event, conv: dict[str, Any]) -> None:
        conv["state"] = states.TECH_TYPE
        await self._answer(event, conv, rows=[])
        await self._send(event.user_id, conv, texts.TECH_PROMPT, keyboards.tech_type())

    async def _tech(
        self, event: Event, conv: dict[str, Any], action: str, value: str
    ) -> None:
        data = conv["data"]
        if action == "skip":
            data["tech_type"] = ""
            data.pop("tech_key", None)
            data.pop("brand", None)
            await self._answer(event, conv, text="Тип техники: не указан", rows=[])
            return await self._ask_ident(event, conv)

        label = keyboards.option_label(keyboards.TECH_OPTIONS, value)
        if label is None:
            return await self._answer(event, conv, notify=texts.STALE)

        data["tech_type"] = label
        data["tech_key"] = value
        data.pop("brand", None)
        await self._answer(event, conv, text=f"Тип техники: {label}", rows=[])
        if value == "car":
            # Для легковых марка не нужна: VIN и так всё скажет.
            return await self._ask_ident(event, conv)
        conv["state"] = states.BRAND
        await self._send(event.user_id, conv, texts.BRAND_PROMPT, keyboards.brand(value))

    async def _brand(
        self, event: Event, conv: dict[str, Any], action: str, value: str
    ) -> None:
        data = conv["data"]
        if action == "skip":
            data.pop("brand", None)
            await self._answer(event, conv, text="Марка: не указана", rows=[])
        else:
            options = keyboards.BRAND_OPTIONS.get(data.get("tech_key") or "", [])
            label = keyboards.option_label(options, value)
            if label is None:
                return await self._answer(event, conv, notify=texts.STALE)
            data["brand"] = label
            await self._answer(event, conv, text=f"Марка: {label}", rows=[])
        return await self._ask_ident(event, conv)
