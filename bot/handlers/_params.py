"""Параметры предложения и переход к городу/телефону."""
from __future__ import annotations

from typing import Any

import db
import keyboards
import states
import texts
from events import Event


class ParamsMixin:
    async def _params(
        self, event: Event, conv: dict[str, Any], action: str
    ) -> None:
        data = conv["data"]
        if action == "next":
            await self._answer(event, conv, text=texts.params_locked(data), rows=[])
            return await self._after_params(event, conv)
        if action == "ident":
            # В быстрой заявке тоже даём выбрать способ: VIN / кузов / серийный / модель-год.
            data["ident_back"] = "params"
            await self._answer(event, conv, rows=[])
            return await self._ask_ident(event, conv)
        if action not in keyboards.DEFAULTS:
            return await self._answer(event, conv, notify=texts.STALE)

        data[action] = keyboards.cycle(action, data.get(action) or keyboards.DEFAULTS[action])
        await self._answer(
            event, conv, text=texts.params_screen(data), rows=keyboards.params(data)
        )

    async def _after_params(self, event: Event, conv: dict[str, Any]) -> None:
        data = conv["data"]
        await db.save_profile(self.pool, event.user_id, payer_type=data.get("payer"))
        profile = await db.get_profile(self.pool, event.user_id) or {}
        city = data.get("city") or profile.get("city")
        phone = data.get("phone") or profile.get("phone")
        if city:
            data["city"] = city
        if phone:
            data["phone"] = phone

        if not city:
            conv["state"] = states.CITY
            await self._send(event.user_id, conv, texts.CITY_PROMPT, None)
            return
        if not phone:
            await self._ask_phone(event.user_id, conv)
            return
        await self._review(event.user_id, conv)

    async def _ask_phone(self, user_id: int, conv: dict[str, Any]) -> None:
        conv["state"] = states.PHONE
        await self._send(user_id, conv, texts.PHONE_PROMPT, keyboards.phone())
