"""ИНН организации: запрос, валидация, автозаполнение компании и маршрутизация."""
from __future__ import annotations

from typing import Any

import db
import inn_lookup
import keyboards
import states
import texts
from events import Event


class InnMixin:
    @staticmethod
    def _needs_inn(data: dict[str, Any]) -> bool:
        return (
            data.get("payer") == keyboards.ORG_PAYER
            and not data.get("inn")
            and not data.get("inn_skipped")
        )

    async def _ask_inn(self, user_id: int, conv: dict[str, Any]) -> None:
        conv["state"] = states.INPUT_INN
        await self._send(user_id, conv, texts.INN_PROMPT, keyboards.inn())

    async def _after_phone(self, event: Event, conv: dict[str, Any]) -> None:
        """После телефона: подтягиваем ИНН повторного клиента, дальше — ИНН или сводка."""
        data = conv["data"]
        if not data.get("inn") and not data.get("inn_skipped"):
            profile = await db.get_profile(self.pool, event.user_id) or {}
            inn = profile.get("inn")
            if inn:
                data["inn"] = inn
                data["company_name"] = profile.get("company_name")
                data["company_status"] = profile.get("company_status")
        if self._needs_inn(data):
            await self._ask_inn(event.user_id, conv)
            return
        await self._review(event.user_id, conv)

    async def _inn_input(self, event: Event, conv: dict[str, Any]) -> None:
        if event.has_unsupported and not event.text and not event.images:
            await self._send(event.user_id, conv, texts.UNSUPPORTED, keyboards.inn())
            return
        inn = "".join(event.text.split())
        if not inn_lookup.is_valid_inn(inn):
            await self._send(event.user_id, conv, texts.INN_INVALID, keyboards.inn())
            return
        data = conv["data"]
        data["inn"] = inn
        data.pop("inn_skipped", None)
        name, status = await inn_lookup.lookup_company(inn, self.settings.dadata_api_key)
        data["company_name"] = name or None
        data["company_status"] = status or None
        await db.save_profile(
            self.pool,
            event.user_id,
            inn=inn,
            company_name=name,
            company_status=status,
        )
        await self._after_inn(event, conv)

    async def _inn_skip(self, event: Event, conv: dict[str, Any], action: str) -> None:
        if action != "skip":
            return await self._answer(event, conv, notify=texts.STALE)
        data = conv["data"]
        data["inn_skipped"] = True
        data.pop("inn", None)
        data.pop("company_name", None)
        data.pop("company_status", None)
        await self._answer(event, conv, text=texts.INN_SKIPPED, rows=[])
        await self._after_inn(event, conv)

    async def _after_inn(self, event: Event, conv: dict[str, Any]) -> None:
        """Возврат: на сводку (если правили из REVIEW) или дальше по маршруту."""
        back = conv["data"].pop("inn_back", None)
        if back == "review":
            return await self._review(event.user_id, conv)
        await self._after_phone(event, conv)
