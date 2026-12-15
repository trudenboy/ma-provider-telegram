"""Telegram PluginProvider implementation for Music Assistant."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

import aiohttp
from aiohttp import web
from music_assistant_models.errors import SetupFailedError

from music_assistant.models.plugin import PluginProvider

from .bot_api import TelegramAPIError, TelegramBotClient
from .config import build_config_entries
from .constants import (
    CONF_ALLOWED_USER_IDS,
    CONF_BOT_TOKEN,
    CONF_MINIAPP_URL,
    CONF_MOUNT_PATH,
    CONF_POLL_TIMEOUT,
    DEFAULT_MOUNT_PATH,
    DEFAULT_POLL_TIMEOUT,
    normalize_mount_path,
    parse_allowed_user_ids,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from music_assistant_models.config_entries import ConfigEntry

LOGGER = logging.getLogger(__name__)
MINIAPP_INDEX_PATH = Path(__file__).resolve().parent / "miniapp" / "index.html"


class TelegramProvider(PluginProvider):  # type: ignore[misc, unused-ignore]
    """Music Assistant plugin provider running a Telegram bot and Mini App shell."""

    _bot_client: TelegramBotClient | None = None
    _bot_username: str | None = None
    _poll_task: asyncio.Task[None] | None = None
    _unregister_routes: Callable[[], None] | None = None
    _allowed_user_ids: frozenset[int] = frozenset()
    _mount_path: str = DEFAULT_MOUNT_PATH
    _miniapp_html: str = ""

    async def get_config_entries(self) -> tuple[ConfigEntry, ...]:
        """Return Config entries to configure this provider."""
        return build_config_entries()

    async def handle_async_init(self) -> None:
        """Validate configuration, verify bot credentials, mount routes, and start polling."""
        raw_token = self.get_config_value(CONF_BOT_TOKEN)
        bot_token = raw_token.strip() if isinstance(raw_token, str) else ""
        if not bot_token:
            raise SetupFailedError("Telegram Bot Token is required")

        raw_allowed = self.get_config_value(CONF_ALLOWED_USER_IDS, "")
        try:
            self._allowed_user_ids = parse_allowed_user_ids(
                raw_allowed if isinstance(raw_allowed, str) else ""
            )
        except ValueError as err:
            raise SetupFailedError(str(err)) from err

        if not self._allowed_user_ids:
            LOGGER.warning(
                "Telegram allowed_user_ids is empty; bot will ignore all incoming updates (fail-closed)"
            )

        raw_mount = self.get_config_value(CONF_MOUNT_PATH, DEFAULT_MOUNT_PATH)
        self._mount_path = normalize_mount_path(
            raw_mount if isinstance(raw_mount, str) else DEFAULT_MOUNT_PATH
        )

        self._bot_client = TelegramBotClient(self.mass.http_session, bot_token)
        try:
            bot_profile = await self._bot_client.get_me()
        except (TelegramAPIError, aiohttp.ClientError, TimeoutError) as err:
            self._bot_client = None
            raise SetupFailedError(f"Failed to verify Telegram bot token: {err}") from err

        username = bot_profile.get("username")
        self._bot_username = str(username) if username else None

        self._miniapp_html = await asyncio.to_thread(MINIAPP_INDEX_PATH.read_text, encoding="utf-8")
        self._unregister_routes = self.mass.webserver.register_dynamic_route(
            f"{self._mount_path}/*",
            self._handle_http_request,
            method="GET",
        )
        self._poll_task = self.mass.create_task(self._run_polling_loop())
        LOGGER.info(
            "Telegram provider initialized (bot=@%s, mount=%s, allowlist_size=%s)",
            self._bot_username or "unknown",
            self._mount_path,
            len(self._allowed_user_ids),
        )

    async def unload(self, is_removed: bool = False) -> None:
        """Stop the polling task and unregister webserver routes."""
        if self._poll_task is not None:
            self._poll_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._poll_task
            self._poll_task = None

        if self._unregister_routes is not None:
            self._unregister_routes()
            self._unregister_routes = None

        self._bot_client = None
        self._bot_username = None

    def _is_user_allowed(self, user_id: int | None) -> bool:
        """Check whether a Telegram user ID is authorized (fail-closed)."""
        if user_id is None or not self._allowed_user_ids:
            return False
        return user_id in self._allowed_user_ids

    async def _handle_http_request(self, request: web.Request) -> web.StreamResponse:
        """Serve the Mini App shell and health check under the mounted prefix."""
        rel_path = request.path.removeprefix(self._mount_path).rstrip("/")
        if rel_path == "/health":
            return web.json_response(
                {
                    "status": "ok",
                    "domain": self.domain,
                    "bot_username": self._bot_username,
                    "mount_path": self._mount_path,
                    "allowlist_configured": bool(self._allowed_user_ids),
                }
            )
        if rel_path in ("", "/app"):
            return web.Response(text=self._miniapp_html, content_type="text/html")
        return web.Response(status=404, text="Not found")

    async def _run_polling_loop(self) -> None:
        """Run long-polling against Telegram getUpdates until cancelled."""
        offset: int | None = None
        raw_timeout = self.get_config_value(CONF_POLL_TIMEOUT, DEFAULT_POLL_TIMEOUT)
        poll_timeout = raw_timeout if isinstance(raw_timeout, int) else DEFAULT_POLL_TIMEOUT

        while not self.unloading and self._bot_client is not None:
            try:
                updates = await self._bot_client.get_updates(
                    offset=offset,
                    timeout=poll_timeout,
                    allowed_updates=("message", "widget_query"),
                )
            except asyncio.CancelledError:
                raise
            except (TelegramAPIError, aiohttp.ClientError, TimeoutError) as err:
                LOGGER.warning("Telegram polling error: %s", err)
                await asyncio.sleep(5.0)
                continue

            for update in updates:
                update_id = update.get("update_id")
                if isinstance(update_id, int):
                    offset = update_id + 1
                try:
                    await self._handle_update(update)
                except asyncio.CancelledError:
                    raise
                except (TelegramAPIError, aiohttp.ClientError, TimeoutError, ValueError) as err:
                    LOGGER.warning("Failed to handle Telegram update %s: %s", update_id, err)

    async def _handle_update(self, update: dict[str, Any]) -> None:
        """Process a single Telegram update with fail-closed user authorization."""
        if self._bot_client is None:
            return

        message = update.get("message")
        if not isinstance(message, dict):
            return

        sender = message.get("from")
        sender_id = sender.get("id") if isinstance(sender, dict) else None
        if not isinstance(sender_id, int) or not self._is_user_allowed(sender_id):
            LOGGER.debug("Ignoring Telegram update from unauthorized user %s", sender_id)
            return

        chat = message.get("chat")
        chat_id = chat.get("id") if isinstance(chat, dict) else None
        if not isinstance(chat_id, int):
            return

        text = str(message.get("text") or "").strip()
        command = text.split(maxsplit=1)[0].split("@", maxsplit=1)[0].lower() if text else ""

        if command == "/start":
            miniapp_url = str(self.get_config_value(CONF_MINIAPP_URL, "") or "").strip()
            reply_markup: dict[str, Any] | None = None
            if miniapp_url.startswith("https://"):
                reply_markup = {
                    "inline_keyboard": [
                        [
                            {
                                "text": "Open Music Assistant",
                                "web_app": {"url": miniapp_url},
                            }
                        ]
                    ]
                }
            await self._bot_client.send_message(
                chat_id,
                "Music Assistant Telegram bridge is active. Use /status for player summary.",
                reply_markup=reply_markup,
            )
        elif command == "/status":
            players = self.mass.players.all_players()
            await self._bot_client.send_message(
                chat_id,
                f"Connected to Music Assistant (@{self._bot_username or 'bot'}). Players: {len(players)}.",
            )
