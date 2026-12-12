"""Финал: создание заявки, доставка карточки в канал, повтор неотправленных."""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import db
import keyboards
import texts
from events import Event
from limits import MAX_PHOTOS_IN_CARD, MAX_STORED_PHOTOS
from max_api import MaxApiError

log = logging.getLogger("bot")


class FinalizeMixin:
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
            "inn": data.get("inn"),
            "company_name": data.get("company_name"),
            "company_status": data.get("company_status"),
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
                chat_id=channel, text=card, attachments=attachments or None, fmt="html"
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
                    fmt="html",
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
