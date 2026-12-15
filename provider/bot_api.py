"""Minimal async Telegram Bot API client and WebApp initData validator."""

from __future__ import annotations

import hashlib
import hmac
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl

import aiohttp

from .constants import DEFAULT_INIT_DATA_MAX_AGE_SECONDS, DEFAULT_POLL_TIMEOUT, TELEGRAM_API_BASE

if TYPE_CHECKING:
    from collections.abc import Sequence


class TelegramAPIError(Exception):
    """Raised when the Telegram Bot API returns ``ok: false`` or invalid JSON."""

    def __init__(self, method: str, error_code: int | None, description: str) -> None:
        """Initialize API error details."""
        self.method = method
        self.error_code = error_code
        self.description = description
        code_part = f" ({error_code})" if error_code is not None else ""
        super().__init__(f"Telegram API {method} failed{code_part}: {description}")


def validate_webapp_init_data(
    init_data: str,
    bot_token: str,
    *,
    max_age_seconds: int = DEFAULT_INIT_DATA_MAX_AGE_SECONDS,
    now: float | None = None,
) -> dict[str, str]:
    """
    Verify Telegram Mini App ``initData`` using the ``WebAppData`` HMAC-SHA256 scheme.

    Returns the parsed key-value pairs (excluding ``hash``) when valid.
    Raises ``ValueError`` if ``hash`` or ``auth_date`` is missing, malformed,
    stale, or fails signature verification.
    """
    if not init_data or not bot_token:
        msg = "Both init_data and bot_token are required"
        raise ValueError(msg)

    parsed_pairs = parse_qsl(init_data, keep_blank_values=True)
    if not parsed_pairs:
        msg = "Empty init_data payload"
        raise ValueError(msg)

    fields: dict[str, str] = {}
    provided_hash: str | None = None
    for key, value in parsed_pairs:
        if key == "hash":
            provided_hash = value
        else:
            fields[key] = value

    if not provided_hash:
        msg = "Missing hash in init_data"
        raise ValueError(msg)

    raw_auth_date = fields.get("auth_date")
    if raw_auth_date is None or not raw_auth_date.isdigit():
        msg = "Missing or invalid auth_date in init_data"
        raise ValueError(msg)

    auth_ts = int(raw_auth_date)
    current_ts = time.time() if now is None else now
    if max_age_seconds >= 0 and (current_ts - auth_ts) > max_age_seconds:
        msg = "Expired init_data auth_date"
        raise ValueError(msg)

    data_check_string = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    computed_hash = hmac.new(
        secret_key,
        data_check_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(computed_hash, provided_hash.lower()):
        msg = "Invalid init_data HMAC signature"
        raise ValueError(msg)

    return fields


class TelegramBotClient:
    """Thin async Telegram Bot API client backed by a shared ``aiohttp.ClientSession``."""

    def __init__(
        self,
        http_session: aiohttp.ClientSession,
        bot_token: str,
        *,
        api_base: str = TELEGRAM_API_BASE,
    ) -> None:
        """Initialize the Bot API client with a shared HTTP session."""
        self._http_session = http_session
        self._base_url = f"{api_base.rstrip('/')}/bot{bot_token}"

    async def get_me(self) -> dict[str, Any]:
        """Call ``getMe`` and return the bot profile dictionary."""
        result = await self._request("getMe")
        if not isinstance(result, dict):
            raise TelegramAPIError("getMe", None, "Unexpected response type")
        return result

    async def get_updates(
        self,
        *,
        offset: int | None = None,
        timeout: int = DEFAULT_POLL_TIMEOUT,
        allowed_updates: Sequence[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Call ``getUpdates`` with long-polling and return raw update objects."""
        payload: dict[str, Any] = {"timeout": timeout}
        if offset is not None:
            payload["offset"] = offset
        if allowed_updates is not None:
            payload["allowed_updates"] = list(allowed_updates)
        result = await self._request(
            "getUpdates",
            payload,
            timeout_seconds=float(timeout + 15),
        )
        if not isinstance(result, list):
            raise TelegramAPIError("getUpdates", None, "Unexpected response type")
        return [item for item in result if isinstance(item, dict)]

    async def send_message(
        self,
        chat_id: int | str,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Send a text message to a chat."""
        payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        result = await self._request("sendMessage", payload)
        if not isinstance(result, dict):
            raise TelegramAPIError("sendMessage", None, "Unexpected response type")
        return result

    async def edit_message_text(
        self,
        chat_id: int | str,
        message_id: int,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any] | bool:
        """Edit text and optional inline keyboard of an existing message."""
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        result = await self._request("editMessageText", payload)
        if isinstance(result, bool):
            return result
        if isinstance(result, dict):
            return result
        return True

    async def send_widget(
        self,
        chat_id: int | str,
        html: str,
        *,
        data: str | None = None,
        allow_queries: bool = True,
    ) -> dict[str, Any]:
        """Send a Bot API 10.4 interactive HTML Widget message."""
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "html": html,
            "allow_queries": allow_queries,
        }
        if data is not None:
            payload["chat_data"] = data
        result = await self._request("sendWidget", payload)
        if not isinstance(result, dict):
            raise TelegramAPIError("sendWidget", None, "Unexpected response type")
        return result

    async def edit_message_widget_data(
        self,
        chat_id: int | str,
        message_id: int,
        data: str,
    ) -> bool:
        """Update live state data inside an existing Bot API 10.4 HTML Widget."""
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "chat_data": data,
        }
        result = await self._request("editMessageWidgetData", payload)
        return bool(result)

    async def answer_widget_query(
        self,
        widget_query_id: str,
        *,
        text: str | None = None,
    ) -> bool:
        """Acknowledge an interactive ``widget_query`` callback."""
        payload: dict[str, Any] = {"widget_query_id": widget_query_id}
        if text is not None:
            payload["text"] = text
        result = await self._request("answerWidgetQuery", payload)
        return bool(result)

    async def answer_callback_query(
        self,
        callback_query_id: str,
        *,
        text: str | None = None,
    ) -> bool:
        """Acknowledge an inline keyboard ``callback_query``."""
        payload: dict[str, Any] = {"callback_query_id": callback_query_id}
        if text is not None:
            payload["text"] = text
        result = await self._request("answerCallbackQuery", payload)
        return bool(result)

    async def set_my_commands(self, commands: Sequence[dict[str, str]]) -> bool:
        """Register the bot's slash command menu via ``setMyCommands``."""
        result = await self._request("setMyCommands", {"commands": list(commands)})
        return bool(result)

    async def set_chat_menu_button(
        self,
        *,
        menu_button: dict[str, Any],
        chat_id: int | None = None,
    ) -> bool:
        """Configure the chat Menu Button globally or for a single chat."""
        payload: dict[str, Any] = {"menu_button": menu_button}
        if chat_id is not None:
            payload["chat_id"] = chat_id
        result = await self._request("setChatMenuButton", payload)
        return bool(result)

    async def _request(
        self,
        method: str,
        payload: dict[str, Any] | None = None,
        *,
        timeout_seconds: float = 30.0,
    ) -> Any:
        url = f"{self._base_url}/{method}"
        timeout = aiohttp.ClientTimeout(total=timeout_seconds)
        async with self._http_session.post(
            url,
            json=payload if payload is not None else {},
            timeout=timeout,
        ) as response:
            try:
                body: Any = await response.json(content_type=None)
            except (ValueError, aiohttp.ContentTypeError) as err:
                raise TelegramAPIError(
                    method,
                    response.status,
                    f"Invalid JSON response (HTTP {response.status})",
                ) from err

        if not isinstance(body, dict) or not body.get("ok"):
            error_code = body.get("error_code") if isinstance(body, dict) else response.status
            description = (
                str(body.get("description", "Unknown error"))
                if isinstance(body, dict)
                else f"HTTP {response.status}"
            )
            raise TelegramAPIError(
                method,
                error_code if isinstance(error_code, int) else None,
                description,
            )
        return body.get("result")
