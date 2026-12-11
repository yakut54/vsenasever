"""Клиент MAX Bot API: таймауты, ретраи, лимиты скорости.

Токен передаётся только в заголовке Authorization, TLS проверяется по
системному хранилищу (в образе установлены CA Минцифры), verify=False нет.
"""
from __future__ import annotations

import asyncio
import logging
import random
import ssl
from typing import Any

import httpx

from config import Settings

log = logging.getLogger("max_api")

# MAX: не более 2 сообщений/ответов в секунду на один диалог или чат.
_MIN_INTERVAL_SEC = 0.5
_MAX_BACKOFF_SEC = 8.0
_THROTTLE_PRUNE_SIZE = 2000


class MaxApiError(Exception):
    def __init__(self, status: int, code: str, message: str, retry_after: float | None = None):
        super().__init__(f"MAX API {status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after

    @property
    def retryable(self) -> bool:
        return (
            self.status == 0  # сетевая ошибка или таймаут
            or self.status == 429
            or self.status >= 500
            or self.code == "attachment.not.ready"
        )


class MaxClient:
    def __init__(self, settings: Settings):
        self._retries = settings.api_retries
        context = ssl.create_default_context(cafile=settings.ca_bundle)
        self._client = httpx.AsyncClient(
            base_url=settings.max_api_base,
            headers={"Authorization": settings.max_bot_token},
            verify=context,
            timeout=httpx.Timeout(settings.api_timeout_sec, connect=5.0),
        )
        self._next_at: dict[str, float] = {}

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _throttle(self, key: str) -> None:
        loop = asyncio.get_running_loop()
        now = loop.time()
        ready = self._next_at.get(key, 0.0)
        self._next_at[key] = max(now, ready) + _MIN_INTERVAL_SEC
        if len(self._next_at) > _THROTTLE_PRUNE_SIZE:
            self._next_at = {k: v for k, v in self._next_at.items() if v > now}
        if ready > now:
            await asyncio.sleep(ready - now)

    @staticmethod
    def _to_error(response: httpx.Response) -> MaxApiError | None:
        try:
            body = response.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            body = {}
        # Часть методов отвечает 200 с "success": false.
        failed = response.status_code >= 400 or body.get("success") is False
        if not failed:
            return None
        retry_after: float | None = None
        raw = response.headers.get("Retry-After")
        if raw:
            try:
                retry_after = float(raw)
            except ValueError:
                retry_after = None
        return MaxApiError(
            response.status_code,
            str(body.get("code") or "unknown"),
            str(body.get("message") or response.text[:300]),
            retry_after,
        )

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        throttle_key: str | None = None,
    ) -> dict[str, Any]:
        delay = 0.5
        for attempt in range(self._retries + 1):
            if throttle_key:
                await self._throttle(throttle_key)
            error: MaxApiError | None
            try:
                response = await self._client.request(method, path, params=params, json=json)
            except httpx.TransportError as exc:
                error = MaxApiError(0, "transport", repr(exc))
            else:
                error = self._to_error(response)
                if error is None:
                    body = response.json() if response.content else {}
                    return body if isinstance(body, dict) else {}

            if attempt >= self._retries or not error.retryable:
                raise error
            wait = error.retry_after or delay
            wait = min(wait, _MAX_BACKOFF_SEC) + random.uniform(0, 0.25)
            log.warning("%s %s: %s; повтор %d/%d через %.1f c",
                        method, path, error, attempt + 1, self._retries, wait)
            await asyncio.sleep(wait)
            delay = min(delay * 2, _MAX_BACKOFF_SEC)
        raise AssertionError("unreachable")

    @staticmethod
    def _message_body(
        text: str | None, attachments: list[dict[str, Any]] | None, fmt: str | None
    ) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if text is not None:
            body["text"] = text
        if attachments is not None:
            body["attachments"] = attachments
        if fmt:
            body["format"] = fmt
        return body

    async def get_me(self) -> dict[str, Any]:
        return await self._request("GET", "me")

    async def send_message(
        self,
        *,
        user_id: int | None = None,
        chat_id: int | None = None,
        text: str | None = None,
        attachments: list[dict[str, Any]] | None = None,
        fmt: str | None = None,
    ) -> str | None:
        """Отправляет сообщение. В диалог — по user_id, в чат или канал — по chat_id."""
        if (user_id is None) == (chat_id is None):
            raise ValueError("нужен ровно один из user_id / chat_id")
        params = {"user_id": user_id} if user_id is not None else {"chat_id": chat_id}
        data = await self._request(
            "POST",
            "messages",
            params=params,
            json=self._message_body(text, attachments, fmt),
            throttle_key=f"u{user_id}" if user_id is not None else f"c{chat_id}",
        )
        return ((data.get("message") or {}).get("body") or {}).get("mid")

    async def edit_message(
        self,
        mid: str,
        *,
        text: str | None = None,
        attachments: list[dict[str, Any]] | None = None,
        fmt: str | None = None,
    ) -> None:
        await self._request(
            "PUT",
            "messages",
            params={"message_id": mid},
            json=self._message_body(text, attachments, fmt),
            throttle_key=f"m{mid}",
        )

    async def answer_callback(
        self,
        callback_id: str,
        *,
        text: str | None = None,
        attachments: list[dict[str, Any]] | None = None,
        fmt: str | None = None,
        notification: str | None = None,
    ) -> None:
        """Ответ на нажатие кнопки: обновить исходное сообщение и/или показать уведомление."""
        body: dict[str, Any] = {}
        if text is not None or attachments is not None:
            body["message"] = self._message_body(text, attachments, fmt)
        if notification:
            body["notification"] = notification
        await self._request(
            "POST", "answers", params={"callback_id": callback_id}, json=body
        )
