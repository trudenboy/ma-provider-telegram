"""Telegram PluginProvider implementation for Music Assistant."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import secrets
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import aiohttp
from aiohttp import web
from music_assistant_models.errors import MusicAssistantError, SetupFailedError

from music_assistant.models.plugin import PluginProvider

from .auth_bridge import (
    TelegramAuthError,
    exchange_init_data_for_token,
    exchange_join_code_for_token,
)
from .bot_api import TelegramAPIError, TelegramBotClient
from .chat import TelegramChatHandler
from .config import build_config_entries
from .connect_page import handle_connect_page_request
from .constants import (
    CONF_ALLOWED_USER_IDS,
    CONF_BOT_TOKEN,
    CONF_CONNECTION_MODE,
    CONF_ENABLE_PARTY_MODE,
    CONF_ENABLE_SENDSPIN,
    CONF_ENABLE_WIDGETS,
    CONF_MINIAPP_URL,
    CONF_MOUNT_PATH,
    CONF_POLL_TIMEOUT,
    CONNECTION_MODE_AUTO,
    CONNECTION_MODE_DIRECT_HTTPS,
    CONNECTION_MODE_REMOTE_ACCESS,
    DEFAULT_MOUNT_PATH,
    DEFAULT_POLL_TIMEOUT,
    HEADER_TELEGRAM_INIT_DATA,
    HEADER_TELEGRAM_JOIN_CODE,
    INVITE_START_PREFIX,
    INVITE_TTL_SECONDS,
    diagnose_publish_ip,
    ensure_provider_strings_loaded,
    merge_allowed_user_ids,
    normalize_mount_path,
    parse_allowed_user_ids,
    remove_allowed_user_id,
    resolve_miniapp_url,
)
from .party import PartySessionManager
from .widgets import NowPlayingWidgetManager

if TYPE_CHECKING:
    from collections.abc import Callable

    from music_assistant_models.config_entries import ConfigEntry

LOGGER = logging.getLogger(__name__)
MINIAPP_DIR = Path(__file__).resolve().parent / "miniapp"
MINIAPP_INDEX_PATH = MINIAPP_DIR / "index.html"
MINIAPP_ASSETS: dict[str, tuple[str, str]] = {
    "/app.css": ("app.css", "text/css"),
    "/webrtc.js": ("webrtc.js", "application/javascript"),
    "/sendspin.js": ("sendspin.js", "application/javascript"),
    "/app.js": ("app.js", "application/javascript"),
}
TELEGRAM_WEBAPP_JS_URL = "https://telegram.org/js/telegram-web-app.js"
FALLBACK_WEBAPP_JS_SHIM = """(function () {
  if (window.Telegram && window.Telegram.WebApp) return;
  function postReady() {
    try {
      if (window.TelegramWebviewProxy && typeof window.TelegramWebviewProxy.postEvent === "function") {
        window.TelegramWebviewProxy.postEvent("web_app_ready", "");
      }
    } catch (_) {}
    try {
      if (window.parent && window.parent !== window) {
        window.parent.postMessage(JSON.stringify({ eventType: "web_app_ready", eventData: null }), "*");
      }
    } catch (_) {}
  }
  window.Telegram = window.Telegram || {};
  window.Telegram.WebApp = {
    version: "shim",
    platform: "unknown",
    initData: "",
    ready: postReady,
    expand: function () {},
    disableVerticalSwipes: function () {},
  };
  postReady();
})();
"""


class TelegramProvider(PluginProvider):  # type: ignore[misc, unused-ignore]
    """Music Assistant plugin provider running a Telegram bot and Mini App shell."""

    _bot_client: TelegramBotClient | None = None
    _bot_token: str = ""
    _bot_username: str | None = None
    _poll_task: asyncio.Task[None] | None = None
    _unregister_routes: Callable[[], None] | None = None
    _allowed_user_ids: frozenset[int] = frozenset()
    _mount_path: str = DEFAULT_MOUNT_PATH
    _miniapp_html: str = ""
    _miniapp_assets: dict[str, tuple[str, str]] | None = None
    _telegram_js: str | None = None
    _pending_invites: dict[str, float]
    _chat_handler: TelegramChatHandler
    _party_manager: PartySessionManager
    _widget_manager: NowPlayingWidgetManager

    @property
    def bot_client(self) -> TelegramBotClient | None:
        """Return the active ``TelegramBotClient`` instance if initialized."""
        return self._bot_client

    @property
    def bot_username(self) -> str | None:
        """Return the verified Telegram bot username without leading ``@``."""
        return self._bot_username

    @property
    def chat_handler(self) -> TelegramChatHandler:
        """Return the active chat command and callback handler."""
        return self._chat_handler

    @property
    def widget_manager(self) -> NowPlayingWidgetManager:
        """Return the active Bot API 10.4 Now Playing widget manager."""
        return self._widget_manager

    async def get_config_entries(self) -> tuple[ConfigEntry, ...]:
        """Return Config entries to configure this provider."""
        await ensure_provider_strings_loaded(self.mass)
        return build_config_entries()

    async def handle_async_init(self) -> None:
        """Validate configuration, verify bot credentials, mount routes, and start polling."""
        await ensure_provider_strings_loaded(self.mass)
        raw_token = self.get_setup_value(CONF_BOT_TOKEN)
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

        self._bot_token = bot_token
        self._bot_client = TelegramBotClient(self.mass.http_session, bot_token)
        try:
            bot_profile = await self._bot_client.get_me()
        except (TelegramAPIError, aiohttp.ClientError, TimeoutError) as err:
            self._bot_client = None
            self._bot_token = ""
            raise SetupFailedError(f"Failed to verify Telegram bot token: {err}") from err

        username = bot_profile.get("username")
        self._bot_username = str(username) if username else None

        miniapp_html = await asyncio.to_thread(MINIAPP_INDEX_PATH.read_text, encoding="utf-8")
        loaded_assets: dict[str, tuple[str, str]] = {}
        for route_suffix, (filename, content_type) in MINIAPP_ASSETS.items():
            asset_text = await asyncio.to_thread(
                (MINIAPP_DIR / filename).read_text,
                encoding="utf-8",
            )
            loaded_assets[route_suffix] = (asset_text, content_type)
            asset_hash = hashlib.sha256(asset_text.encode("utf-8")).hexdigest()[:10]
            miniapp_html = miniapp_html.replace(f"./{filename}", f"./{filename}?v={asset_hash}")
        sendspin_flag = "true" if self.is_sendspin_enabled() else "false"
        miniapp_html = miniapp_html.replace(
            '<meta name="ma-sendspin-enabled" content="true" />',
            f'<meta name="ma-sendspin-enabled" content="{sendspin_flag}" />',
        )
        self._miniapp_html = miniapp_html
        self._miniapp_assets = loaded_assets
        self._unregister_routes = self.mass.webserver.register_dynamic_route(
            f"{self._mount_path}/*",
            self._handle_http_request,
            method="*",
        )
        self._pending_invites = {}
        self._chat_handler = TelegramChatHandler()
        self._party_manager = PartySessionManager()
        self._widget_manager = NowPlayingWidgetManager()
        if self.is_widgets_enabled():
            self._widget_manager.start(self)
        self._poll_task = self.mass.create_task(self._run_polling_loop())
        await self.sync_bot_profile()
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
        self._bot_token = ""
        self._bot_username = None
        self._miniapp_assets = None
        self._telegram_js = None
        self._pending_invites = {}
        if hasattr(self, "_chat_handler"):
            self._chat_handler.reset()
        if hasattr(self, "_widget_manager"):
            self._widget_manager.stop()

    async def handle_page_request(self, request: web.Request, path: str) -> web.StreamResponse:
        """Serve the ``Telegram Connect`` provider page UI and management API."""
        return await handle_connect_page_request(self, request, path)

    def get_status_snapshot(self) -> dict[str, Any]:
        """Return non-secret connection and allowlist state for the provider page."""
        resolved_mode, resolved_url = self._resolve_effective_miniapp()
        remote_id, remote_connected = self._get_remote_access_info()
        streams = getattr(self.mass, "streams", None)
        raw_publish_ip = getattr(streams, "publish_ip", None)
        publish_ip = raw_publish_ip if isinstance(raw_publish_ip, str) else None
        return {
            "bot_username": self._bot_username,
            "polling_active": self._poll_task is not None and not self._poll_task.done(),
            "connection_mode": resolved_mode,
            "miniapp_url": resolved_url,
            "mount_path": self._mount_path,
            "allowed_user_ids": sorted(self._allowed_user_ids),
            "remote_id": remote_id,
            "remote_connected": remote_connected,
            "publish_ip": publish_ip,
            "party_mode_enabled": self.is_party_mode_enabled(),
            "widgets_enabled": self.is_widgets_enabled(),
            "sendspin_enabled": self.is_sendspin_enabled(),
        }

    def create_invite_link(self) -> tuple[str, int]:
        """Generate a single-use 10-minute Telegram deep link to onboard a user."""
        if not self._bot_username:
            msg = "Bot username is unavailable; verify bot connection first"
            raise ValueError(msg)
        self._prune_expired_invites()
        code = f"{INVITE_START_PREFIX}{secrets.token_hex(8)}"
        self._pending_invites[code] = time.monotonic() + INVITE_TTL_SECONDS
        return (f"https://t.me/{self._bot_username}?start={code}", int(INVITE_TTL_SECONDS))

    def remove_allowed_user(self, user_id: int) -> list[int]:
        """Revoke access for a Telegram user ID and persist the updated allowlist."""
        current_csv = self._allowed_user_ids_csv()
        updated_csv = remove_allowed_user_id(current_csv, user_id)
        self._allowed_user_ids = parse_allowed_user_ids(updated_csv)
        self._persist_allowed_user_ids(updated_csv)
        return sorted(self._allowed_user_ids)

    async def sync_bot_profile(self) -> bool:
        """Auto-register Telegram slash commands and Menu Button (best-effort)."""
        if self._bot_client is None:
            return False
        commands = [
            {"command": "start", "description": "Open Music Assistant"},
            {"command": "now", "description": "Now playing & inline controls"},
            {"command": "widget", "description": "Live Now Playing HTML widget"},
            {"command": "players", "description": "Select active player"},
            {"command": "search", "description": "Search and play music"},
            {"command": "status", "description": "Show bridge status"},
            {"command": "invite", "description": "Create 1-click user invite link"},
            {"command": "party", "description": "Manage Party Mode guest access"},
        ]
        _, miniapp_url = self._resolve_effective_miniapp()
        menu_button: dict[str, Any] = (
            {
                "type": "web_app",
                "text": "Music Assistant",
                "web_app": {"url": miniapp_url},
            }
            if miniapp_url.startswith("https://")
            else {"type": "commands"}
        )
        try:
            await self._bot_client.set_my_commands(commands)
            await self._bot_client.set_chat_menu_button(menu_button=menu_button)
        except (TelegramAPIError, aiohttp.ClientError, TimeoutError) as err:
            LOGGER.warning("Failed to sync Telegram bot commands/menu button: %s", err)
            return False
        return True

    async def run_diagnostics(self) -> dict[str, Any]:
        """Run live self-checks for Bot API, allowlist, Mini App endpoint, and LAN audio."""
        checks: list[dict[str, str]] = []
        if self._bot_client is None:
            checks.append({"id": "bot", "status": "error", "message": "Bot client is not loaded."})
        else:
            try:
                profile = await self._bot_client.get_me()
                uname = profile.get("username") or self._bot_username or "unknown"
                checks.append(
                    {"id": "bot", "status": "ok", "message": f"Bot API reachable (@{uname})."}
                )
            except (TelegramAPIError, aiohttp.ClientError, TimeoutError) as err:
                checks.append({"id": "bot", "status": "error", "message": f"Bot API error: {err}"})

        if self._allowed_user_ids:
            checks.append(
                {
                    "id": "allowlist",
                    "status": "ok",
                    "message": f"{len(self._allowed_user_ids)} Telegram user(s) authorized.",
                }
            )
        else:
            checks.append(
                {
                    "id": "allowlist",
                    "status": "warn",
                    "message": "No Telegram users authorized yet (fail-closed).",
                }
            )

        mode, miniapp_url = self._resolve_effective_miniapp()
        remote_id, remote_connected = self._get_remote_access_info()
        if mode == CONNECTION_MODE_DIRECT_HTTPS:
            checks.append(await self._probe_direct_https(miniapp_url))
        elif mode == CONNECTION_MODE_REMOTE_ACCESS:
            checks.append(
                {
                    "id": "miniapp",
                    "status": "ok" if remote_connected and remote_id else "warn",
                    "message": (
                        f"Zero-Config WebRTC active (Remote ID {remote_id})."
                        if remote_connected and remote_id
                        else "Remote Access WebRTC gateway is not connected yet."
                    ),
                }
            )
        else:
            checks.append(
                {
                    "id": "miniapp",
                    "status": "warn",
                    "message": "Running in bot-only mode (enable Remote Access or set an HTTPS URL for Mini App).",
                }
            )

        streams = getattr(self.mass, "streams", None)
        raw_publish_ip = getattr(streams, "publish_ip", None)
        publish_ip = raw_publish_ip if isinstance(raw_publish_ip, str) else None
        ip_ok, ip_msg = diagnose_publish_ip(publish_ip)
        checks.append(
            {
                "id": "streamserver",
                "status": "ok" if ip_ok else "warn",
                "message": ip_msg,
            }
        )
        all_ok = all(item["status"] == "ok" for item in checks)
        return {"ok": all_ok, "checks": checks}

    def is_user_allowed(self, user_id: int | None) -> bool:
        """Check whether a Telegram user ID is authorized (fail-closed)."""
        if user_id is None or not self._allowed_user_ids:
            return False
        return user_id in self._allowed_user_ids

    def consume_invite_if_valid(self, code: str, user_id: int) -> bool:
        """Consume a valid single-use invite code and persist the new user ID."""
        self._prune_expired_invites()
        expires_at = self._pending_invites.pop(code, None)
        if expires_at is None or user_id <= 0:
            return False
        updated_csv = merge_allowed_user_ids(self._allowed_user_ids_csv(), user_id)
        self._allowed_user_ids = parse_allowed_user_ids(updated_csv)
        self._persist_allowed_user_ids(updated_csv)
        return True

    def resolve_effective_miniapp(self) -> tuple[str, str]:
        """Resolve effective ``(connection_mode, miniapp_url)`` from config and MA webserver."""
        return self._resolve_effective_miniapp()

    def is_party_mode_enabled(self) -> bool:
        """Return whether Party Mode guest access is enabled in provider config."""
        return bool(self.get_config_value(CONF_ENABLE_PARTY_MODE, False))

    def is_widgets_enabled(self) -> bool:
        """Return whether Bot API 10.4 HTML Widgets are enabled in provider config."""
        return bool(self.get_config_value(CONF_ENABLE_WIDGETS, True))

    def is_sendspin_enabled(self) -> bool:
        """Return whether in-app foreground Sendspin streaming is enabled."""
        return bool(self.get_config_value(CONF_ENABLE_SENDSPIN, True))

    async def create_party_session(self) -> dict[str, Any]:
        """Create or retrieve an active Party Mode join code and guest links."""
        if not hasattr(self, "_party_manager"):
            self._party_manager = PartySessionManager()
        _, miniapp_url = self._resolve_effective_miniapp()
        return await self._party_manager.create_party_session(
            self.mass,
            bot_username=self._bot_username,
            miniapp_url=miniapp_url,
        )

    async def get_party_status(self) -> dict[str, Any]:
        """Return current Party Mode session status and links."""
        if not hasattr(self, "_party_manager"):
            self._party_manager = PartySessionManager()
        _, miniapp_url = self._resolve_effective_miniapp()
        return await self._party_manager.get_party_status(
            self.mass,
            bot_username=self._bot_username,
            miniapp_url=miniapp_url,
        )

    async def is_party_code_valid(self, code: str) -> bool:
        """Return True if Party Mode is enabled and ``code`` is an active guest join code."""
        if not self.is_party_mode_enabled():
            return False
        if not hasattr(self, "_party_manager"):
            self._party_manager = PartySessionManager()
        return await self._party_manager.is_party_code_valid(self.mass, code)

    async def revoke_party_session(self) -> dict[str, int]:
        """Revoke active Party Mode join codes and guest access tokens."""
        if not hasattr(self, "_party_manager"):
            self._party_manager = PartySessionManager()
        return await self._party_manager.revoke_party_session(self.mass)

    def _is_user_allowed(self, user_id: int | None) -> bool:
        """Check whether a Telegram user ID is authorized (fail-closed)."""
        return self.is_user_allowed(user_id)

    async def _handle_http_request(self, request: web.Request) -> web.StreamResponse:
        """Serve the Mini App shell, auth bridge, WebApp SDK script, and health check."""
        rel_path = request.path.removeprefix(self._mount_path).rstrip("/")
        if rel_path == "/auth":
            if request.method != "POST":
                return web.Response(
                    status=405,
                    text="Method Not Allowed",
                    headers={"Allow": "POST"},
                )
            return await self._handle_auth_request(request)
        if rel_path == "/party/join":
            if request.method != "POST":
                return web.Response(
                    status=405,
                    text="Method Not Allowed",
                    headers={"Allow": "POST"},
                )
            return await self._handle_party_join_request(request)

        if request.method not in ("GET", "HEAD"):
            return web.Response(
                status=405,
                text="Method Not Allowed",
                headers={"Allow": "GET, HEAD"},
            )

        LOGGER.info(
            "Telegram HTTP %s %s (ua=%s)",
            request.method,
            request.path,
            request.headers.get("User-Agent", "")[:80],
        )

        if rel_path == "/health":
            resolved_mode, resolved_url = self._resolve_effective_miniapp()
            return web.json_response(
                {
                    "status": "ok",
                    "domain": self.domain,
                    "bot_username": self._bot_username,
                    "mount_path": self._mount_path,
                    "allowlist_configured": bool(self._allowed_user_ids),
                    "connection_mode": resolved_mode,
                    "miniapp_configured": bool(resolved_url),
                    "party_mode_enabled": self.is_party_mode_enabled(),
                    "widgets_enabled": self.is_widgets_enabled(),
                    "sendspin_enabled": self.is_sendspin_enabled(),
                }
            )
        if rel_path == "/telegram-web-app.js":
            js_text = await self._get_telegram_webapp_js()
            return web.Response(
                text=js_text,
                content_type="application/javascript",
                headers={"Cache-Control": "public, max-age=3600"},
            )
        if self._miniapp_assets and rel_path in self._miniapp_assets:
            asset_text, content_type = self._miniapp_assets[rel_path]
            return web.Response(
                text=asset_text,
                content_type=content_type,
                headers={"Cache-Control": "no-store"},
            )
        if rel_path in ("", "/app"):
            return web.Response(
                text=self._miniapp_html,
                content_type="text/html",
                headers={"Cache-Control": "no-store"},
            )
        return web.Response(status=404, text="Not found")

    async def _handle_auth_request(self, request: web.Request) -> web.StreamResponse:
        """Exchange Telegram WebApp ``initData`` for a Music Assistant JWT."""
        header_init_data = request.headers.get(HEADER_TELEGRAM_INIT_DATA, "").strip()
        if header_init_data:
            init_data: Any = header_init_data
        else:
            try:
                body: Any = await request.json()
            except ValueError, aiohttp.ContentTypeError:
                return web.json_response(
                    {"error": "Invalid JSON body"},
                    status=400,
                    headers={"Cache-Control": "no-store"},
                )

            init_data = body.get("init_data") if isinstance(body, dict) else None

        if not isinstance(init_data, str) or not init_data.strip():
            return web.json_response(
                {"error": "init_data is required"},
                status=400,
                headers={"Cache-Control": "no-store"},
            )

        try:
            payload = await exchange_init_data_for_token(
                self.mass,
                init_data=init_data,
                bot_token=self._bot_token,
                allowed_user_ids=self._allowed_user_ids,
            )
        except TelegramAuthError as err:
            return web.json_response(
                {"error": err.message},
                status=err.status,
                headers={"Cache-Control": "no-store"},
            )
        return web.json_response(payload, headers={"Cache-Control": "no-store"})

    async def _handle_party_join_request(self, request: web.Request) -> web.StreamResponse:
        """Exchange a Party Mode ``join_code`` for a scoped ``GUEST`` Music Assistant JWT."""
        if not self.is_party_mode_enabled():
            return web.json_response(
                {"error": "Party Mode is disabled"},
                status=403,
                headers={"Cache-Control": "no-store"},
            )
        header_code = request.headers.get(HEADER_TELEGRAM_JOIN_CODE, "").strip()
        if header_code:
            join_code: Any = header_code
        else:
            try:
                body: Any = await request.json()
            except ValueError, aiohttp.ContentTypeError:
                return web.json_response(
                    {"error": "Invalid JSON body"},
                    status=400,
                    headers={"Cache-Control": "no-store"},
                )
            join_code = body.get("code") if isinstance(body, dict) else None

        if not isinstance(join_code, str) or not join_code.strip():
            return web.json_response(
                {"error": "join code is required"},
                status=400,
                headers={"Cache-Control": "no-store"},
            )

        try:
            payload = await exchange_join_code_for_token(self.mass, join_code=join_code)
        except TelegramAuthError as err:
            return web.json_response(
                {"error": err.message},
                status=err.status,
                headers={"Cache-Control": "no-store"},
            )
        return web.json_response(payload, headers={"Cache-Control": "no-store"})

    async def _get_telegram_webapp_js(self) -> str:
        """Return cached ``telegram-web-app.js`` from Telegram CDN or fallback shim."""
        if self._telegram_js is not None:
            return self._telegram_js

        timeout = aiohttp.ClientTimeout(total=10)
        try:
            async with self.mass.http_session.get(
                TELEGRAM_WEBAPP_JS_URL,
                timeout=timeout,
            ) as response:
                if response.status != 200:
                    LOGGER.warning(
                        "Failed to fetch telegram-web-app.js (HTTP %s); using fallback shim",
                        response.status,
                    )
                    return FALLBACK_WEBAPP_JS_SHIM
                script_text = str(await response.text())
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            LOGGER.warning(
                "Failed to fetch telegram-web-app.js (%s); using fallback shim",
                err,
            )
            return FALLBACK_WEBAPP_JS_SHIM

        if not script_text.strip():
            LOGGER.warning("Fetched empty telegram-web-app.js; using fallback shim")
            return FALLBACK_WEBAPP_JS_SHIM

        self._telegram_js = script_text
        return script_text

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
                    allowed_updates=("message", "callback_query", "widget_query"),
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
                except (
                    TelegramAPIError,
                    aiohttp.ClientError,
                    TimeoutError,
                    ValueError,
                    MusicAssistantError,
                ) as err:
                    LOGGER.warning("Failed to handle Telegram update %s: %s", update_id, err)

    async def _handle_update(self, update: dict[str, Any]) -> None:
        """Process a single Telegram update with fail-closed user authorization."""
        if self._bot_client is None:
            return

        callback_query = update.get("callback_query")
        if isinstance(callback_query, dict):
            await self._chat_handler.handle_callback_query(self, callback_query)
            return

        widget_query = update.get("widget_query")
        if isinstance(widget_query, dict):
            await self._widget_manager.handle_widget_query(self, widget_query)
            return

        message = update.get("message")
        if isinstance(message, dict):
            await self._chat_handler.handle_message(self, message)

    def _prune_expired_invites(self) -> None:
        """Remove expired 1-click invite codes from memory."""
        now = time.monotonic()
        expired = [code for code, exp in self._pending_invites.items() if exp <= now]
        for code in expired:
            del self._pending_invites[code]

    def _allowed_user_ids_csv(self) -> str:
        """Serialize current authorized user IDs as normalized CSV."""
        return ", ".join(str(uid) for uid in sorted(self._allowed_user_ids))

    def _persist_allowed_user_ids(self, updated_csv: str) -> None:
        """Best-effort persistence of ``allowed_user_ids`` back to MA provider config."""
        config = getattr(self.mass, "config", None)
        setter = getattr(config, "set_raw_provider_config_value", None)
        if callable(setter):
            setter(self.instance_id, CONF_ALLOWED_USER_IDS, updated_csv)

    def _get_remote_access_info(self) -> tuple[str | None, bool]:
        """Return ``(remote_id, is_connected)`` from MA's webserver Remote Access manager."""
        webserver = getattr(self.mass, "webserver", None)
        remote_access = getattr(webserver, "remote_access", None)
        raw_remote_id = getattr(remote_access, "remote_id", None)
        remote_id = raw_remote_id if isinstance(raw_remote_id, str) else None
        raw_connected = getattr(remote_access, "is_connected", False)
        remote_connected = raw_connected if isinstance(raw_connected, bool) else False
        return remote_id, remote_connected

    def _resolve_effective_miniapp(self) -> tuple[str, str]:
        """Resolve effective ``(connection_mode, miniapp_url)`` from config and MA webserver."""
        raw_mode = self.get_config_value(CONF_CONNECTION_MODE, CONNECTION_MODE_AUTO)
        connection_mode = raw_mode if isinstance(raw_mode, str) else CONNECTION_MODE_AUTO
        raw_url = self.get_config_value(CONF_MINIAPP_URL, "")
        explicit_url = raw_url if isinstance(raw_url, str) else ""

        webserver = getattr(self.mass, "webserver", None)
        raw_external = getattr(webserver, "external_url", None)
        external_url = raw_external if isinstance(raw_external, str) else None
        remote_id, remote_connected = self._get_remote_access_info()

        return resolve_miniapp_url(
            connection_mode=connection_mode,
            explicit_url=explicit_url,
            external_url=external_url,
            mount_path=self._mount_path,
            remote_id=remote_id,
            remote_connected=remote_connected,
        )

    async def _probe_direct_https(self, miniapp_url: str) -> dict[str, str]:
        """Probe external Mini App HTTPS reachability via ``self.mass.http_session``."""
        if not miniapp_url.startswith("https://"):
            return {
                "id": "miniapp",
                "status": "error",
                "message": "Direct HTTPS URL is missing or does not start with https://.",
            }
        timeout = aiohttp.ClientTimeout(total=6)
        try:
            async with self.mass.http_session.head(miniapp_url, timeout=timeout) as resp:
                if resp.status < 400:
                    return {
                        "id": "miniapp",
                        "status": "ok",
                        "message": f"Mini App HTTPS endpoint reachable ({miniapp_url}, HTTP {resp.status}).",
                    }
                return {
                    "id": "miniapp",
                    "status": "warn",
                    "message": f"Mini App endpoint returned HTTP {resp.status} ({miniapp_url}).",
                }
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            return {
                "id": "miniapp",
                "status": "warn",
                "message": f"Could not reach {miniapp_url} from MA container ({err}).",
            }
