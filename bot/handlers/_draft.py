"""Сбор списка запчастей: приветствие-в-список, пополнение, экран списка."""
from __future__ import annotations

from typing import Any

import keyboards
import states
import texts
from events import Event


class DraftMixin:
    async def _from_idle(self, event: Event, conv: dict[str, Any]) -> None:
        """Первый текст или фото после приветствия: показываем список, а не параметры.

        Так клиент сразу видит, что бот записал, и может очистить список одним
        нажатием — вместо того чтобы случайно отправить «тест» или приветствие.
        """
        conv["data"] = self._blank_data()
        absorb = self._absorb(event, conv)
        if not absorb.used and not absorb.rejected and not absorb.limited:
            # На приветствии клавиатура уже снята: возвращаем её, иначе шаг мёртв.
            await self._send(
                event.user_id, conv, texts.UNSUPPORTED, keyboards.greeting()
            )
            return
        conv["state"] = states.PARTS
        data = conv["data"]
        note = self._limit_note(absorb)
        if absorb.used:
            text = texts.parts_screen(
                data["items"], len(data["images"]), absorb.rejected, note=note
            )
        else:
            text = f"{texts.rejected_note(absorb.rejected)}\n\n{texts.PARTS_PROMPT}"
            if note:
                text += f"\n\n{note}"
        await self._send(event.user_id, conv, text, keyboards.parts())

    async def _collect_parts(self, event: Event, conv: dict[str, Any]) -> None:
        """Пополняем список и показываем его заново под последним сообщением."""
        absorb = self._absorb(event, conv)
        data = conv["data"]
        if not absorb.used and not absorb.rejected and not absorb.limited:
            # Видео/файл: кнопки прошлого экрана уже сняты, возвращаем их списку.
            await self._send(event.user_id, conv, texts.UNSUPPORTED, keyboards.parts())
            return
        await self._send(
            event.user_id,
            conv,
            texts.parts_screen(
                data["items"],
                len(data["images"]),
                absorb.rejected,
                note=self._limit_note(absorb),
            ),
            keyboards.parts(),
        )

    async def _append_parts(self, event: Event, conv: dict[str, Any]) -> None:
        """На экране параметров текст и фото дополняют список, а не сбивают шаг."""
        absorb = self._absorb(event, conv)
        if not absorb.used and not absorb.rejected and not absorb.limited:
            await self._send(
                event.user_id,
                conv,
                f"{texts.UNSUPPORTED}\n\n{texts.params_screen(conv['data'])}",
                keyboards.params(conv["data"]),
            )
            return
        await self._send(
            event.user_id,
            conv,
            texts.params_screen(
                conv["data"], absorb.rejected, note=self._limit_note(absorb)
            ),
            keyboards.params(conv["data"]),
        )

    async def _ask_parts(self, event: Event, conv: dict[str, Any]) -> None:
        conv["state"] = states.PARTS
        await self._send(event.user_id, conv, texts.PARTS_PROMPT, keyboards.parts())

    async def _parts(self, event: Event, conv: dict[str, Any], action: str) -> None:
        data = conv["data"]
        if action == "clear":
            if not data["items"] and not data["images"]:
                return await self._answer(
                    event, conv, text=texts.parts_screen([], 0), rows=keyboards.parts()
                )
            # Список стирается вместе с фото — спрашиваем подтверждение.
            return await self._answer(
                event,
                conv,
                text=texts.clear_confirm(len(data["items"]), len(data["images"])),
                rows=keyboards.clear_confirm(),
            )
        if action == "clear_yes":
            data["items"] = []
            data["images"] = []
            return await self._answer(
                event, conv, text=texts.parts_screen([], 0), rows=keyboards.parts()
            )
        if action == "clear_no":
            return await self._answer(
                event,
                conv,
                text=texts.parts_screen(data["items"], len(data["images"])),
                rows=keyboards.parts(),
            )
        if action != "next":
            return await self._answer(event, conv, notify=texts.STALE)
        if not data["items"] and not data["images"]:
            # Блокируем пустую заявку, но отвечаем видимо, а не только тостом.
            return await self._answer(
                event,
                conv,
                text=f"{texts.parts_screen([], 0)}\n\n{texts.NOTHING_TO_SEND}",
                rows=keyboards.parts(),
            )

        conv["state"] = states.PARAMS
        self._init_params(data)
        await self._answer(
            event, conv, text=texts.parts_locked(len(data["items"]), len(data["images"])), rows=[]
        )
        await self._send(
            event.user_id, conv, texts.params_screen(data), keyboards.params(data)
        )
