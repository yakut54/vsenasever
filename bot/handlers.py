"""Логика диалога: приветствие → техника → список → параметры → город/контакт → заявка.

Состояние живёт в БД (таблица conversations), поэтому перезапуск контейнера
не ломает диалог. Кнопки несут только «шаг + действие»: актуальность шага
проверяется по screen_mid, значение берётся из данных диалога.
"""
from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any, NamedTuple

import asyncpg

import db
import keyboards
import states
import texts
from config import Settings
from events import Event, normalize_phone
from limits import (
    MAX_IDENT_LEN,
    MAX_ITEM_LEN,
    MAX_ITEMS,
    MAX_PHOTOS_IN_CARD,
    MAX_STORED_PHOTOS,
)
from max_api import MaxApiError, MaxClient

log = logging.getLogger("bot")

CITY_RE = re.compile(r"^[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z\-\s.]{1,59}$")
WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё]+")


class Absorb(NamedTuple):
    """Что приняли из сообщения и что не поместилось в лимиты заявки."""

    used: bool
    rejected: list[str]
    dropped_items: int = 0
    dropped_photos: int = 0

    @property
    def limited(self) -> bool:
        return bool(self.dropped_items or self.dropped_photos)



def _is_junk(line: str, junk_words: frozenset[str]) -> bool:
    """Строка состоит только из приветствий, служебных слов или мата."""
    words = [w.lower().replace("ё", "е") for w in WORD_RE.findall(line)]
    if not words:
        return False
    return all(
        any(w == junk or (len(junk) >= 4 and w.startswith(junk)) for junk in junk_words)
        for w in words
    )


def _looks_like_part(line: str, junk_words: frozenset[str]) -> bool:
    """Отсекаем «+», «!», эмодзи и бред вроде «тест»; номер детали из цифр пропускаем."""
    if len(line) < 3:
        return False
    if not WORD_RE.search(line):
        digits = line.replace(" ", "")
        return len(digits) >= 3 and digits.isdigit()
    return not _is_junk(line, junk_words)


class Bot:
    def __init__(self, settings: Settings, pool: asyncpg.Pool, client: MaxClient):
        self.settings = settings
        self.pool = pool
        self.client = client

    # --- вход --------------------------------------------------------------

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

    # --- сообщения ---------------------------------------------------------

    async def _on_message(self, event: Event, conv: dict[str, Any]) -> None:
        state = conv["state"]
        if state not in states.KNOWN_STATES:
            # Черновик от старой версии сценария: начинаем с чистого листа.
            log.warning("неизвестное состояние %r у %s — начинаю заново", state,
                        event.user_id)
            return await self._start(event)

        # Любое сообщение пользователя (текст, фото, контакт) закрывает прошлый
        # экран: снимаем с него inline-клавиатуру, чтобы кнопки не висели
        # активными в истории чата. В PARTS экран перерисовывается на месте,
        # там клавиатура остаётся на том же сообщении.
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
        return None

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
        """Пополняем список и показываем его заново под последним сообщением.

        Клавиатуру прошлого экрана уже снял _on_message; новый экран с кнопками
        уходит вниз, чтобы «Далее» всегда было под последним ответом клиента.
        """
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
        """На экране параметров текст и фото дополняют список, а не сбивают шаг.

        Старый экран остаётся в истории без кнопок, актуальный экран уходит вниз
        новым сообщением: пользователь видит свежий ответ бота.
        """
        absorb = self._absorb(event, conv)
        if not absorb.used and not absorb.rejected and not absorb.limited:
            # Клавиатуру прошлого экрана уже сняли: возвращаем её вместе с экраном,
            # иначе пользователь останется без кнопок.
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

    async def _review_message(self, event: Event, conv: dict[str, Any]) -> None:
        """На сводке текст и фото дополняют заявку, а не теряются.

        Клиент может прислать номер детали или фото машины перед отправкой:
        позиции и снимки попадают в черновик, сводка приходит заново.
        """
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
            data.setdefault("ident_kind", "Идентификатор")
            return await self._after_ident(event, conv)
        if absorb.used:
            # Фото сохранили в заявку, но VIN с него не читаем — честно просим текст.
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
        """Отказ от идентификатора кнопкой «Пропустить»/«Убрать VIN»."""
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

    async def _city(self, event: Event, conv: dict[str, Any]) -> None:
        if event.has_unsupported and not event.text and not event.images:
            await self._send(event.user_id, conv, texts.UNSUPPORTED, None)
            return
        city = " ".join(event.text.split())
        if not CITY_RE.match(city):
            await self._send(event.user_id, conv, texts.CITY_INVALID, None)
            return
        conv["data"]["city"] = city
        await db.save_profile(self.pool, event.user_id, city=city)
        profile = await db.get_profile(self.pool, event.user_id) or {}
        phone = conv["data"].get("phone") or profile.get("phone")
        if phone:
            # Телефон уже знаем — не гоняем клиента по второму кругу.
            conv["data"]["phone"] = phone
            return await self._review(event.user_id, conv)
        await self._ask_phone(event.user_id, conv)

    async def _phone(self, event: Event, conv: dict[str, Any]) -> None:
        if event.has_unsupported and event.contact is None and not event.text:
            await self._send(event.user_id, conv, texts.UNSUPPORTED, keyboards.phone())
            return
        phone = None
        verified = False
        if event.contact is not None:
            phone = event.contact.phone
            verified = event.contact.verified
        elif event.text:
            phone = normalize_phone(event.text)
        if not phone:
            await self._send(event.user_id, conv, texts.PHONE_INVALID, keyboards.phone())
            return

        conv["data"]["phone"] = phone
        await db.save_profile(self.pool, event.user_id, phone=phone, consent=True)
        if not verified:
            log.info("телефон введён вручную (без подтверждения MAX) у %s", event.user_id)
        await self._review(event.user_id, conv)

    # --- кнопки ------------------------------------------------------------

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
            "review": states.REVIEW,
        }.get(step) == state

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
            await self._answer(event, conv, text="Идентификатор: пропущен", rows=[])
            return await self._ask_parts(event, conv)

        label = keyboards.option_label(keyboards.IDENT_OPTIONS, value)
        if label is None:
            return await self._answer(event, conv, notify=texts.STALE)

        data["ident_kind"] = label
        await self._answer(event, conv, text=f"Идентификатор: {label}", rows=[])
        conv["state"] = states.IDENT_VALUE
        prompt = texts.IDENT_VALUE_PROMPTS.get(value, texts.IDENT_PROMPT)
        await self._send(event.user_id, conv, prompt, keyboards.ident_ask(data))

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
            # Блокируем пустую заявку, но отвечаем видимо, а не только тостом:
            # перерисовываем экран списка с подсказкой, кнопки остаются рабочими.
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

    async def _params(
        self, event: Event, conv: dict[str, Any], action: str
    ) -> None:
        data = conv["data"]
        if action == "next":
            await self._answer(event, conv, text=texts.params_locked(data), rows=[])
            return await self._after_params(event, conv)
        if action == "ident":
            data["ident_back"] = "params"
            conv["state"] = states.IDENT_VALUE
            await self._answer(event, conv, rows=[])
            return await self._send(
                event.user_id, conv, texts.IDENT_ASK, keyboards.ident_ask(data)
            )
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
            conv["state"] = states.IDENT_VALUE
            await self._answer(event, conv, rows=[])
            return await self._send(
                event.user_id, conv, texts.IDENT_ASK, keyboards.ident_ask(conv["data"])
            )
        if action == "city":
            conv["state"] = states.CITY
            await self._answer(event, conv, rows=[])
            return await self._send(event.user_id, conv, texts.CITY_PROMPT, None)
        if action == "phone":
            await self._answer(event, conv, rows=[])
            return await self._ask_phone(event.user_id, conv)
        return await self._answer(event, conv, notify=texts.STALE)

    # --- финал -------------------------------------------------------------

    async def _finalize(self, event: Event, conv: dict[str, Any]) -> None:
        data = conv["data"]
        profile = await db.get_profile(self.pool, event.user_id) or {}
        order = {
            "user_id": event.user_id,
            "name": event.name,
            "phone": data.get("phone") or profile.get("phone"),
            "city": data.get("city") or profile.get("city"),
            "payer_type": data.get("payer"),
            "tech_type": data.get("tech_type") or None,
            "brand": data.get("brand"),
            "ident_kind": data.get("ident_kind"),
            "ident_value": data.get("ident_value"),
            "items": "\n".join(data.get("items") or []),
            "term": data.get("term"),
            "quality": data.get("quality"),
            "images": (data.get("images") or [])[:MAX_STORED_PHOTOS],
        }
        number = await db.create_order(self.pool, order)
        order["id"] = number
        order["created_at"] = datetime.now(UTC)

        delivered = await self._deliver(order)
        await self._send(
            event.user_id,
            conv,
            texts.order_accepted(number, self.settings.delivery_irkutsk_rub),
            keyboards.after_order(),
        )
        # Кнопки «Новая заявка» висят на сообщении о приёме: запоминаем его,
        # чтобы нажатие сработало, даже если ниже уйдёт ещё сообщение об ошибке.
        start_mid = conv["screen_mid"]
        if not delivered:
            await self._send(
                event.user_id, conv, texts.CARD_DELIVERY_ERROR.format(number=number), None
            )
        await db.save_profile(
            self.pool,
            event.user_id,
            city=order["city"],
            phone=order["phone"],
            payer_type=order["payer_type"],
            consent=True,
        )
        # Черновик заявки удаляем, но оставляем пустое состояние IDLE с id экрана
        # финала: клиент может сразу начать новую заявку кнопкой или текстом.
        await db.reset_conversation(self.pool, event.user_id)
        blank = self._blank_conv()
        blank["screen_mid"] = start_mid
        await self._save(event.user_id, blank)
        log.info("заявка №%s создана (доставка в канал: %s)", number, delivered)

    async def _deliver(self, order: dict[str, Any]) -> bool:
        channel = self.settings.manager_channel_id
        if channel is None:
            log.warning("MANAGER_CHANNEL_ID не задан: заявка №%s сохранена без отправки",
                        order["id"])
            return False
        tokens = (order.get("images") or [])[:MAX_PHOTOS_IN_CARD]
        attachments = [{"type": "image", "payload": {"token": t}} for t in tokens]
        card = texts.order_card(order)
        try:
            mid = await self.client.send_message(
                chat_id=channel, text=card, attachments=attachments or None
            )
        except MaxApiError as exc:
            # Отказ на уровне запроса (4xx, кроме 429): сеть и 5xx лечим повтором,
            # а фото в карточке — необязательны, карточка важнее вложений.
            client_error = exc.status != 0 and exc.status != 429 and exc.status < 500
            if not attachments or not client_error:
                await db.mark_order_error(self.pool, int(order["id"]), repr(exc))
                log.error("заявка №%s не доставлена в канал: %s", order["id"], exc)
                return False
            # Токен фото клиента не принят в канале: карточка важнее вложений.
            log.error(
                "заявка №%s: фото не прикрепились (%s), отправляю карточку без фото",
                order["id"], exc,
            )
            try:
                mid = await self.client.send_message(
                    chat_id=channel,
                    text=card + f"\n\n📷 Фото в диалоге с клиентом: {len(tokens)}",
                    attachments=None,
                )
            except Exception as retry_exc:
                await db.mark_order_error(self.pool, int(order["id"]), repr(retry_exc))
                log.error("заявка №%s не доставлена в канал: %s", order["id"], retry_exc)
                return False
        except Exception as exc:  # заявка уже в БД: доставим повтором, клиент не пострадает
            await db.mark_order_error(self.pool, int(order["id"]), repr(exc))
            log.error("заявка №%s не доставлена в канал: %s", order["id"], exc)
            return False
        await db.mark_order_delivered(self.pool, int(order["id"]), channel, mid)
        log.info("заявка №%s отправлена в канал %s", order["id"], channel)
        return True

    async def retry_pending_orders(self, limit: int = 20, max_age_days: int = 3) -> int:
        """Повторная отправка заявок, не дошедших до канала в момент создания."""
        delivered = 0
        for order in await db.pending_orders(self.pool, limit, max_age_days):
            try:
                if await self._deliver(order):
                    delivered += 1
            except Exception:
                log.exception("повторная отправка заявки №%s не удалась", order.get("id"))
        if delivered:
            log.info("повторно доставлено заявок: %d", delivered)
        return delivered

    # --- служебное ---------------------------------------------------------

    async def _start(self, event: Event) -> None:
        await db.reset_conversation(self.pool, event.user_id)
        conv = self._blank_conv()
        await self._send(event.user_id, conv, texts.greeting(self.settings.delivery_irkutsk_rub),
                         keyboards.greeting())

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
