"""Обработка нажатий кнопок: маршрутизация по шагу и действию."""
from __future__ import annotations

from typing import Any

import keyboards
import states
import texts
from events import Event


class CallbacksMixin:
    async def _on_callback(self, event: Event, conv: dict[str, Any]) -> None:
        step, action, value = keyboards.parse_payload(event.payload)
        if event.message_mid and conv["screen_mid"] and event.message_mid != conv["screen_mid"]:
            return await self._answer(event, conv, notify=texts.STALE)
        if not self._step_matches(step, conv["state"]):
            return await self._answer(event, conv, notify=texts.STALE)

        if step == "start" and action == "quick":
            return await self._quick(event, conv)
        if step == "start" and action == "tech":
            return await self._pick_tech(event, conv)
        if step == "tech":
            return await self._tech(event, conv, action, value)
        if step == "brand":
            return await self._brand(event, conv, action, value)
        if step == "ident":
            return await self._ident(event, conv, action, value)
        if step == "identv":
            return await self._ident_skip(event, conv, action)
        if step == "parts":
            return await self._parts(event, conv, action)
        if step == "params":
            return await self._params(event, conv, action)
        if step == "pick":
            return await self._param_pick(event, conv, action, value)
        if step == "inn":
            return await self._inn_skip(event, conv, action)
        if step == "review":
            return await self._review_action(event, conv, action)
        return await self._answer(event, conv, notify=texts.STALE)

    @staticmethod
    def _step_matches(step: str, state: str) -> bool:
        return {
            "start": states.IDLE,
            "tech": states.TECH_TYPE,
            "brand": states.BRAND,
            "ident": states.IDENT_KIND,
            "identv": states.IDENT_VALUE,
            "parts": states.PARTS,
            "params": states.PARAMS,
            "pick": states.PARAM_PICK,
            "inn": states.INPUT_INN,
            "review": states.REVIEW,
        }.get(step) == state
