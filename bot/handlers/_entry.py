"""Вход: маршрутизация событий и приветствие."""
from __future__ import annotations

import logging
from typing import Any

import db
import keyboards
import states
import texts
from events import Event

log = logging.getLogger("bot")


class EntryMixin:
    async def handle(self, update: dict[str, Any], event: Event | None) -> None:
        update_type = update.get("update_type")
        if update_type == "bot_added":
            return await self._on_bot_added(update)
        if update_type == "bot_removed":
            return await self._on_bot_removed(update)
        if event is None:
            log.debug("событие %s не обрабатывается", update_type)
            return

        await db.upsert_user(self.pool, event.user_id, event.name)
        if event.kind == "start":
            return await self._start(event)

        conv = await db.get_conversation(self.pool, event.user_id)
        if event.kind == "callback":
            if conv is None:
                await self._answer(event, self._blank_conv(), notify=texts.STALE)
                return await self._start(event)
            return await self._on_callback(event, conv)
        return await self._on_message(event, conv or self._blank_conv())

    async def _on_bot_added(self, update: dict[str, Any]) -> None:
        chat_id = update.get("chat_id")
        if not chat_id:
            return
        user = update.get("user") or {}
        await db.save_chat(
            self.pool,
            int(chat_id),
            bool(update.get("is_channel")),
            int(user["user_id"]) if user.get("user_id") else None,
        )
        log.warning(
            "бот добавлен в %s: chat_id=%s (это значение нужно в MANAGER_CHANNEL_ID)",
            "канал" if update.get("is_channel") else "чат",
            chat_id,
        )

    async def _on_bot_removed(self, update: dict[str, Any]) -> None:
        chat_id = update.get("chat_id")
        if chat_id:
            await db.delete_chat(self.pool, int(chat_id))
            log.info("бот удалён из чата %s", chat_id)

    async def _on_message(self, event: Event, conv: dict[str, Any]) -> None:
        state = conv["state"]
        if state not in states.KNOWN_STATES:
            # Черновик от старой версии сценария: начинаем с чистого листа.
            log.warning("неизвестное состояние %r у %s — начинаю заново", state,
                        event.user_id)
            return await self._start(event)

        # Любое сообщение пользователя (текст, фото, контакт) закрывает прошлый
        # экран: снимаем с него inline-клавиатуру, чтобы кнопки не висели
        # активными в истории чата.
        if state in states.KEYBOARD_STEPS:
            await self._drop_keyboard(conv)

        if state == states.IDLE:
            return await self._from_idle(event, conv)
        if state == states.PARTS:
            return await self._collect_parts(event, conv)
        if state == states.IDENT_VALUE:
            return await self._ident_value(event, conv)
        if state == states.PARAMS:
            return await self._append_parts(event, conv)
        if state == states.CITY:
            return await self._city(event, conv)
        if state == states.PHONE:
            return await self._phone(event, conv)
        if state == states.INPUT_INN:
            return await self._inn_input(event, conv)
        if state == states.REVIEW:
            return await self._review_message(event, conv)
        # TECH_TYPE, BRAND, IDENT_KIND — только кнопки: подсказываем
        # и отдаём тот же набор кнопок новым сообщением ниже.
        await self._send(event.user_id, conv, texts.NUDGE, self._nudge_rows(state, conv))

    @staticmethod
    def _nudge_rows(state: str, conv: dict[str, Any]) -> list[list[dict[str, Any]]] | None:
        """Клавиатура шага, ожидающего только нажатие кнопки."""
        if state == states.TECH_TYPE:
            return keyboards.tech_type()
        if state == states.BRAND:
            return keyboards.brand(conv["data"].get("tech_key") or "")
        if state == states.IDENT_KIND:
            return keyboards.ident_kind()
        if state == states.PARAM_PICK:
            name = conv["data"].get("param_pick") or ""
            return keyboards.param_picker(name, conv["data"].get(name) or "")
        return None

    async def _start(self, event: Event) -> None:
        await db.reset_conversation(self.pool, event.user_id)
        conv = self._blank_conv()
        await self._send(event.user_id, conv, texts.greeting(self.settings.delivery_irkutsk_rub),
                         keyboards.greeting())
