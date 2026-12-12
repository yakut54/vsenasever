"""Отправка сообщений и ответов в MAX: сообщение, правка, снятие клавиатуры."""
from __future__ import annotations

import logging
from typing import Any

import keyboards
from events import Event
from max_api import MaxApiError

log = logging.getLogger("bot")


class TransportMixin:
    async def _send(
        self,
        user_id: int,
        conv: dict[str, Any],
        text: str,
        rows: list[list[dict[str, Any]]] | None,
    ) -> None:
        # Сохраняем изменения до сетевого вызова: если MAX недоступен, принятые
        # позиции и фото не пропадут, а останутся в черновике в БД.
        await self._save(user_id, conv)
        mid = await self.client.send_message(
            user_id=user_id, text=text, attachments=keyboards.attachment(rows)
        )
        conv["screen_mid"] = mid
        await self._save(user_id, conv)

    async def _edit(
        self,
        user_id: int,
        conv: dict[str, Any],
        text: str,
        rows: list[list[dict[str, Any]]] | None,
    ) -> None:
        mid = conv.get("screen_mid")
        if not mid:
            return await self._send(user_id, conv, text, rows)
        try:
            await self.client.edit_message(
                mid, text=text, attachments=keyboards.attachment(rows)
            )
        except MaxApiError as exc:
            log.warning("экран не обновлён (%s), отправляю новым сообщением", exc)
            return await self._send(user_id, conv, text, rows)
        await self._save(user_id, conv)

    async def _drop_keyboard(self, conv: dict[str, Any]) -> None:
        """Убирает inline-клавиатуру с прошлого экрана бота (сообщение остаётся)."""
        mid = conv.get("screen_mid")
        if not mid:
            return
        try:
            await self.client.edit_message(mid, attachments=[])
        except MaxApiError as exc:
            log.debug("клавиатура с %s не снята: %s", mid, exc)

    async def _answer(
        self,
        event: Event,
        conv: dict[str, Any],
        *,
        text: str | None = None,
        rows: list[list[dict[str, Any]]] | None = None,
        notify: str | None = None,
    ) -> None:
        """Обновляет сообщение с нажатой кнопкой (rows=[] убирает клавиатуру)."""
        attachments: list[dict[str, Any]] | None = None
        if rows is not None:
            attachments = [] if not rows else keyboards.attachment(rows)
        try:
            await self.client.answer_callback(
                event.callback_id or "",
                text=text,
                attachments=attachments,
                notification=notify,
            )
        except MaxApiError as exc:
            log.warning("ответ на нажатие не отправлен: %s", exc)
        # Данные шага меняются до отрисовки: сохраняем, иначе следующее событие
        # прочитает из БД старое состояние.
        await self._save(event.user_id, conv)
