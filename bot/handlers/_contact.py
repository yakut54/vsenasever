"""Город доставки и телефон клиента."""
from __future__ import annotations

import logging
import re
from typing import Any

import db
import keyboards
import texts
from events import Event
from phone import normalize_phone

log = logging.getLogger("bot")

CITY_RE = re.compile(r"^[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z\-\s.]{1,59}$")


class ContactMixin:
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
