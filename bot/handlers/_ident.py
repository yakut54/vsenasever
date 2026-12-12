"""Идентификатор машины: выбор способа, ввод значения, отказ."""
from __future__ import annotations

from typing import Any

import keyboards
import states
import texts
from events import Event
from limits import MAX_IDENT_LEN

from .validation import _looks_like_part


class IdentMixin:
    async def _ask_ident(self, event: Event, conv: dict[str, Any]) -> None:
        conv["state"] = states.IDENT_KIND
        await self._send(event.user_id, conv, texts.IDENT_PROMPT, keyboards.ident_kind())

    async def _ident(
        self, event: Event, conv: dict[str, Any], action: str, value: str
    ) -> None:
        data = conv["data"]
        if action == "skip":
            data.pop("ident_kind", None)
            data.pop("ident_value", None)
            await self._answer(event, conv, text=texts.IDENT_SKIPPED, rows=[])
            return await self._after_ident(event, conv)

        label = keyboards.option_label(keyboards.IDENT_OPTIONS, value)
        if label is None:
            return await self._answer(event, conv, notify=texts.STALE)

        data["ident_kind"] = label
        await self._answer(event, conv, text=f"Идентификатор: {label}", rows=[])
        conv["state"] = states.IDENT_VALUE
        prompt = texts.IDENT_VALUE_PROMPTS.get(value, texts.IDENT_PROMPT)
        await self._send(event.user_id, conv, prompt, keyboards.ident_ask(data))

    async def _ident_value(self, event: Event, conv: dict[str, Any]) -> None:
        data = conv["data"]
        text = " ".join(event.text.split())
        absorb = self._absorb(event, conv, include_text=False)
        if text and text.lower().strip(" .!") in texts.IDENT_SKIP_WORDS:
            data.pop("ident_value", None)
            data.pop("ident_kind", None)
            return await self._after_ident(event, conv)
        if text and not _looks_like_part(text, self.settings.junk_words):
            await self._send(
                event.user_id, conv, texts.IDENT_INVALID, keyboards.ident_ask(data)
            )
            return
        if text:
            data["ident_value"] = texts.clip(text, MAX_IDENT_LEN)
            data.setdefault("ident_kind", "VIN / номер кузова")
            return await self._after_ident(event, conv)
        if absorb.used:
            # Фото сохранили в заявку, но номер с него не читаем — честно просим текст.
            await self._send(
                event.user_id,
                conv,
                texts.IDENT_PHOTO_UNREAD,
                keyboards.ident_ask(data),
            )
            return
        if absorb.limited:
            await self._send(
                event.user_id,
                conv,
                self._limit_note(absorb),
                keyboards.ident_ask(data),
            )
            return
        await self._send(
            event.user_id, conv, texts.UNSUPPORTED, keyboards.ident_ask(data)
        )

    async def _ident_skip(self, event: Event, conv: dict[str, Any], action: str) -> None:
        """Отказ от идентификатора кнопкой «Пропустить»/«Убрать»."""
        if action != "skip":
            return await self._answer(event, conv, notify=texts.STALE)
        conv["data"].pop("ident_value", None)
        conv["data"].pop("ident_kind", None)
        await self._answer(event, conv, text=texts.IDENT_SKIPPED, rows=[])
        return await self._after_ident(event, conv)

    async def _after_ident(self, event: Event, conv: dict[str, Any]) -> None:
        """Возвращает на шаг, откуда пришли за идентификатором."""
        data = conv["data"]
        back = data.pop("ident_back", None)
        if back == "params":
            conv["state"] = states.PARAMS
            await self._send(
                event.user_id,
                conv,
                texts.params_screen(data),
                keyboards.params(data),
            )
            return
        if back == "review":
            return await self._review(event.user_id, conv)
        conv["state"] = states.PARTS
        await self._send(event.user_id, conv, texts.PARTS_PROMPT, keyboards.parts())
