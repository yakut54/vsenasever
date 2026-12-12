"""Экран проверки заявки и действия на нём."""
from __future__ import annotations

from typing import Any

import keyboards
import states
import texts
from events import Event


class ReviewMixin:
    async def _review_message(self, event: Event, conv: dict[str, Any]) -> None:
        """На сводке текст и фото дополняют заявку, а не теряются."""
        if event.has_unsupported and not event.text and not event.images:
            await self._send(
                event.user_id, conv, texts.UNSUPPORTED, keyboards.review(conv["data"])
            )
            return
        absorb = self._absorb(event, conv)
        if not absorb.used and not absorb.rejected and not absorb.limited:
            await self._send(
                event.user_id, conv, texts.NUDGE, keyboards.review(conv["data"])
            )
            return
        await self._send(
            event.user_id,
            conv,
            texts.review_screen(
                conv["data"], absorb.rejected, note=self._limit_note(absorb)
            ),
            keyboards.review(conv["data"]),
        )

    async def _review(self, user_id: int, conv: dict[str, Any]) -> None:
        """Единый экран проверки заявки перед отправкой в канал."""
        conv["state"] = states.REVIEW
        await self._send(
            user_id,
            conv,
            texts.review_screen(conv["data"]),
            keyboards.review(conv["data"]),
        )

    async def _review_action(
        self, event: Event, conv: dict[str, Any], action: str
    ) -> None:
        if action == "send":
            await self._answer(event, conv, rows=[])
            return await self._finalize(event, conv)
        if action == "back":
            # Возврат к параметрам: оттуда «Далее» снова приведёт на сводку.
            conv["state"] = states.PARAMS
            conv["data"].pop("param_pick", None)
            await self._answer(event, conv, rows=[])
            return await self._send(
                event.user_id,
                conv,
                texts.params_screen(conv["data"]),
                keyboards.params(conv["data"]),
            )
        if action == "parts":
            conv["state"] = states.PARTS
            data = conv["data"]
            await self._answer(event, conv, rows=[])
            return await self._send(
                event.user_id,
                conv,
                texts.parts_screen(data["items"], len(data["images"])),
                keyboards.parts(),
            )
        if action == "ident":
            conv["data"]["ident_back"] = "review"
            await self._answer(event, conv, rows=[])
            return await self._ask_ident(event, conv)
        if action == "inn":
            conv["data"]["inn_back"] = "review"
            await self._answer(event, conv, rows=[])
            return await self._ask_inn(event.user_id, conv)
        if action == "city":
            conv["state"] = states.CITY
            await self._answer(event, conv, rows=[])
            return await self._send(event.user_id, conv, texts.CITY_PROMPT, None)
        if action == "phone":
            await self._answer(event, conv, rows=[])
            return await self._ask_phone(event.user_id, conv)
        return await self._answer(event, conv, notify=texts.STALE)
