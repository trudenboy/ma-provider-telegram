"""Telegram chat slash-command and inline-keyboard callback dispatcher."""

from __future__ import annotations

import contextlib
import logging
from typing import TYPE_CHECKING, Any

import aiohttp
from music_assistant_models.enums import MediaType, PlaybackState, QueueOption
from music_assistant_models.errors import MusicAssistantError

from .bot_api import TelegramAPIError
from .constants import INVITE_START_PREFIX, PARTY_START_PREFIX
from .party import append_join_code_to_url

if TYPE_CHECKING:
    from .provider import TelegramProvider

LOGGER = logging.getLogger(__name__)


class TelegramChatHandler:
    """Handle Telegram chat commands, inline keyboards, and per-chat player selection."""

    def __init__(self) -> None:
        """Initialize empty per-chat state caches."""
        self._chat_players: dict[int, str] = {}
        self._chat_search_cache: dict[int, list[dict[str, str]]] = {}

    def reset(self) -> None:
        """Clear per-chat player selections and search caches."""
        self._chat_players.clear()
        self._chat_search_cache.clear()

    async def handle_message(self, provider: TelegramProvider, message: dict[str, Any]) -> None:
        """Authorize and dispatch an incoming Telegram chat message."""
        if provider.bot_client is None:
            return

        sender = message.get("from")
        sender_id = sender.get("id") if isinstance(sender, dict) else None
        chat = message.get("chat")
        chat_id = chat.get("id") if isinstance(chat, dict) else None
        if not isinstance(sender_id, int) or not isinstance(chat_id, int):
            return

        text = str(message.get("text") or "").strip()
        parts = text.split(maxsplit=1) if text else []
        command = parts[0].split("@", maxsplit=1)[0].lower() if parts else ""
        arg = parts[1].strip() if len(parts) > 1 else ""

        if command == "/start" and arg.startswith(INVITE_START_PREFIX):
            if provider.consume_invite_if_valid(arg, sender_id):
                await self._send_start_message(provider, chat_id, welcomed=True)
                return
            if not provider.is_user_allowed(sender_id):
                LOGGER.debug("Ignoring expired/invalid invite from user %s", sender_id)
                return

        if command == "/start" and arg.startswith(PARTY_START_PREFIX):
            party_code = arg.removeprefix(PARTY_START_PREFIX).strip()
            if await provider.is_party_code_valid(party_code):
                await self._send_party_guest_welcome(provider, chat_id, party_code)
                return
            if not provider.is_user_allowed(sender_id):
                LOGGER.debug("Ignoring invalid/disabled party code from user %s", sender_id)
                return

        if not provider.is_user_allowed(sender_id):
            LOGGER.debug("Ignoring Telegram update from unauthorized user %s", sender_id)
            return

        await self._handle_chat_command(provider, chat_id, command, arg)

    async def handle_callback_query(
        self, provider: TelegramProvider, callback_query: dict[str, Any]
    ) -> None:
        """Handle inline keyboard actions for player selection, transport, and search."""
        bot_client = provider.bot_client
        if bot_client is None:
            return
        query_id = callback_query.get("id")
        sender = callback_query.get("from")
        sender_id = sender.get("id") if isinstance(sender, dict) else None
        if not isinstance(sender_id, int) or not provider.is_user_allowed(sender_id):
            LOGGER.debug("Ignoring callback_query from unauthorized user %s", sender_id)
            return

        message = callback_query.get("message")
        chat = message.get("chat") if isinstance(message, dict) else None
        chat_id = chat.get("id") if isinstance(chat, dict) else None
        message_id = message.get("message_id") if isinstance(message, dict) else None
        data = str(callback_query.get("data") or "")
        ack_text = "OK"

        try:
            if data.startswith("pl:") and isinstance(chat_id, int):
                ack_text = await self._handle_player_select_callback(
                    provider, chat_id, message_id, data[3:]
                )
            elif data.startswith("ctl:") and isinstance(chat_id, int):
                ack_text = await self._handle_control_callback(
                    provider, chat_id, message_id, data[4:]
                )
            elif data.startswith(("play:", "add:")) and isinstance(chat_id, int):
                ack_text = await self._handle_media_callback(provider, chat_id, data)
        except MusicAssistantError as err:
            ack_text = f"Error: {err}"
        finally:
            if isinstance(query_id, str) and query_id:
                with contextlib.suppress(TelegramAPIError, aiohttp.ClientError, TimeoutError):
                    await bot_client.answer_callback_query(query_id, text=ack_text[:180])

    async def run_player_control(
        self, provider: TelegramProvider, player_id: str, action: str
    ) -> str:
        """Dispatch a transport or volume command on ``provider.mass.players``."""
        if action == "prev":
            await provider.mass.players.cmd_previous_track(player_id)
            return "Previous track"
        if action == "play_pause":
            await provider.mass.players.cmd_play_pause(player_id)
            return "Toggled play/pause"
        if action == "next":
            await provider.mass.players.cmd_next_track(player_id)
            return "Next track"
        if action == "vol_down":
            await provider.mass.players.cmd_volume_down(player_id)
            return "Volume down"
        if action == "vol_up":
            await provider.mass.players.cmd_volume_up(player_id)
            return "Volume up"
        return "Refreshed"

    async def send_now_playing(self, provider: TelegramProvider, chat_id: int) -> None:
        """Send Now Playing summary with inline transport and volume buttons."""
        bot_client = provider.bot_client
        if bot_client is None:
            return
        player = self.resolve_chat_player(provider, chat_id)
        if player is None:
            await bot_client.send_message(chat_id, "No Music Assistant players available.")
            return
        await bot_client.send_message(
            chat_id,
            self.format_now_playing(player),
            reply_markup=self.build_now_playing_keyboard(player),
        )

    def resolve_chat_player(self, provider: TelegramProvider, chat_id: int) -> Any | None:
        """Return the chat's selected player, or fall back to playing/first available."""
        players = list(provider.mass.players.all_players())
        if not players:
            return None
        chosen_id = self._chat_players.get(chat_id)
        if chosen_id:
            for player in players:
                if player.player_id == chosen_id:
                    return player
        for player in players:
            if getattr(player, "playback_state", None) == PlaybackState.PLAYING:
                return player
        return players[0]

    def format_now_playing(self, player: Any | None) -> str:
        """Render a concise plain-text Now Playing summary for Telegram chat."""
        if player is None:
            return "No active player."
        name = str(
            getattr(player, "display_name", None)
            or getattr(player, "name", None)
            or player.player_id
        )
        raw_state = getattr(player, "playback_state", None)
        state_str = (
            raw_state.value if isinstance(raw_state, PlaybackState) else str(raw_state or "idle")
        )
        media = getattr(player, "current_media", None)
        title = str(
            getattr(media, "title", None) or getattr(media, "name", None) or "Nothing playing"
        )
        artist = str(getattr(media, "artist", None) or "")
        vol = getattr(player, "volume_level", None)
        vol_part = f" · Vol {round(vol)}%" if isinstance(vol, (int, float)) else ""
        track_line = f"{title} — {artist}" if artist else title
        return f"🔊 {name} ({state_str}{vol_part})\n🎵 {track_line}"

    def build_now_playing_keyboard(self, player: Any | None) -> dict[str, Any] | None:
        """Build inline control buttons for ``/now`` messages."""
        if player is None:
            return None
        return {
            "inline_keyboard": [
                [
                    {"text": "⏮", "callback_data": "ctl:prev"},
                    {"text": "⏯", "callback_data": "ctl:play_pause"},
                    {"text": "⏭", "callback_data": "ctl:next"},
                ],
                [
                    {"text": "🔉", "callback_data": "ctl:vol_down"},
                    {"text": "🔊", "callback_data": "ctl:vol_up"},
                    {"text": "🔄", "callback_data": "ctl:refresh"},
                ],
            ]
        }

    async def _handle_chat_command(
        self, provider: TelegramProvider, chat_id: int, command: str, arg: str
    ) -> None:
        """Execute an authorized slash command from a Telegram chat."""
        bot_client = provider.bot_client
        if bot_client is None:
            return
        if command == "/start":
            await self._send_start_message(provider, chat_id, welcomed=False)
        elif command == "/status":
            players = provider.mass.players.all_players()
            mode, _ = provider.resolve_effective_miniapp()
            await bot_client.send_message(
                chat_id,
                f"Connected to Music Assistant (@{provider.bot_username or 'bot'}). Mode: {mode}. Players: {len(players)}.",
            )
        elif command == "/now":
            await self.send_now_playing(provider, chat_id)
        elif command == "/widget":
            await self._handle_widget_command(provider, chat_id)
        elif command == "/players":
            await self._send_players_list(provider, chat_id)
        elif command == "/search":
            await self._send_search_results(provider, chat_id, arg)
        elif command == "/invite":
            try:
                invite_url, ttl = provider.create_invite_link()
            except ValueError as err:
                await bot_client.send_message(chat_id, str(err))
                return
            await bot_client.send_message(
                chat_id,
                f"Single-use invite link (valid {ttl // 60} min):\n{invite_url}",
            )
        elif command == "/party":
            await self._handle_party_command(provider, chat_id, arg)

    async def _handle_player_select_callback(
        self, provider: TelegramProvider, chat_id: int, message_id: Any, player_id: str
    ) -> str:
        """Select a target player from inline ``pl:`` buttons."""
        self._chat_players[chat_id] = player_id
        player = self.resolve_chat_player(provider, chat_id)
        pname = getattr(player, "display_name", None) or getattr(player, "name", None) or player_id
        if provider.bot_client is not None and isinstance(message_id, int):
            await provider.bot_client.edit_message_text(
                chat_id,
                message_id,
                self.format_now_playing(player),
                reply_markup=self.build_now_playing_keyboard(player),
            )
        return f"Selected {pname}"

    async def _handle_control_callback(
        self, provider: TelegramProvider, chat_id: int, message_id: Any, action: str
    ) -> str:
        """Execute a ``ctl:`` transport/volume button and refresh the ``/now`` message."""
        player = self.resolve_chat_player(provider, chat_id)
        if player is None:
            return "No player available"
        ack_text = await self.run_player_control(provider, player.player_id, action)
        refreshed = self.resolve_chat_player(provider, chat_id)
        if (
            provider.bot_client is not None
            and isinstance(message_id, int)
            and refreshed is not None
        ):
            with contextlib.suppress(TelegramAPIError):
                await provider.bot_client.edit_message_text(
                    chat_id,
                    message_id,
                    self.format_now_playing(refreshed),
                    reply_markup=self.build_now_playing_keyboard(refreshed),
                )
        return ack_text

    async def _handle_media_callback(
        self, provider: TelegramProvider, chat_id: int, data: str
    ) -> str:
        """Start or enqueue a track from cached ``/search`` results."""
        is_add = data.startswith("add:")
        raw_idx = data[4:] if is_add else data[5:]
        cached = self._chat_search_cache.get(chat_id, [])
        player = self.resolve_chat_player(provider, chat_id)
        if not raw_idx.isdigit() or int(raw_idx) >= len(cached) or player is None:
            return "Search expired or no player selected"
        track = cached[int(raw_idx)]
        option = QueueOption.ADD if is_add else QueueOption.PLAY
        await provider.mass.player_queues.play_media(
            queue_id=player.player_id,
            media=track["uri"],
            option=option,
        )
        return f"Queued: {track['name']}" if is_add else f"Playing: {track['name']}"

    async def _send_start_message(
        self, provider: TelegramProvider, chat_id: int, *, welcomed: bool
    ) -> None:
        """Send welcome message with Mini App WebApp button when HTTPS is configured."""
        bot_client = provider.bot_client
        if bot_client is None:
            return
        _, miniapp_url = provider.resolve_effective_miniapp()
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
        text = (
            "Paired with Music Assistant! Use /now, /players, /search, or /status."
            if welcomed
            else "Music Assistant Telegram bridge is active. Use /status, /now, /players, or /search."
        )
        await bot_client.send_message(chat_id, text, reply_markup=reply_markup)

    async def _handle_party_command(
        self, provider: TelegramProvider, chat_id: int, arg: str
    ) -> None:
        """Create, inspect, or revoke a Party Mode guest session."""
        bot_client = provider.bot_client
        if bot_client is None:
            return
        if not provider.is_party_mode_enabled():
            await bot_client.send_message(
                chat_id,
                "Party Mode is disabled. Enable it in Music Assistant -> Settings -> Plugins -> Telegram.",
            )
            return

        subcmd = arg.strip().lower()
        if subcmd in ("stop", "revoke", "off"):
            res = await provider.revoke_party_session()
            await bot_client.send_message(
                chat_id,
                f"Party Mode revoked ({res['codes_revoked']} code(s), {res['tokens_revoked']} session(s)).",
            )
            return

        session = await provider.create_party_session()
        lines = [
            f"Party Mode active (valid {session['expires_in_hours']}h).",
            f"Join code: {session['code']}",
        ]
        if session.get("telegram_start_url"):
            lines.append(f"Telegram guest link: {session['telegram_start_url']}")
        reply_markup: dict[str, Any] | None = None
        join_url = str(session.get("join_url") or "")
        if join_url.startswith("https://"):
            reply_markup = {
                "inline_keyboard": [[{"text": "Open Guest Mini App", "web_app": {"url": join_url}}]]
            }
        await bot_client.send_message(chat_id, "\n".join(lines), reply_markup=reply_markup)

    async def _send_party_guest_welcome(
        self, provider: TelegramProvider, chat_id: int, party_code: str
    ) -> None:
        """Send scoped Party Mode guest Mini App launch button without adding to allowlist."""
        bot_client = provider.bot_client
        if bot_client is None:
            return
        _, miniapp_url = provider.resolve_effective_miniapp()
        reply_markup: dict[str, Any] | None = None
        if miniapp_url.startswith("https://"):
            guest_url = append_join_code_to_url(miniapp_url, party_code)
            reply_markup = {
                "inline_keyboard": [
                    [{"text": "Join Party Mini App", "web_app": {"url": guest_url}}]
                ]
            }
        await bot_client.send_message(
            chat_id,
            f"Welcome to the Party! Tap below to open Music Assistant as a guest (code: {party_code}).",
            reply_markup=reply_markup,
        )

    async def _handle_widget_command(self, provider: TelegramProvider, chat_id: int) -> None:
        """Send a Bot API 10.4 Now Playing HTML Widget, falling back to ``/now``."""
        bot_client = provider.bot_client
        if bot_client is None:
            return
        if not provider.is_widgets_enabled():
            await bot_client.send_message(
                chat_id,
                "Now Playing HTML Widgets are disabled. Enable them in Settings -> Plugins -> Telegram, or use /now.",
            )
            return
        sent = await provider.widget_manager.send_now_playing_widget(provider, chat_id)
        if not sent:
            await self.send_now_playing(provider, chat_id)

    async def _send_players_list(self, provider: TelegramProvider, chat_id: int) -> None:
        """Send inline keyboard listing available Music Assistant players."""
        bot_client = provider.bot_client
        if bot_client is None:
            return
        players = [p for p in provider.mass.players.all_players() if getattr(p, "available", True)]
        if not players:
            await bot_client.send_message(chat_id, "No Music Assistant players available.")
            return
        selected = self._chat_players.get(chat_id)
        rows = []
        for player in players[:12]:
            name = str(
                getattr(player, "display_name", None)
                or getattr(player, "name", None)
                or player.player_id
            )
            prefix = "✓ " if player.player_id == selected else ""
            rows.append([{"text": f"{prefix}{name}", "callback_data": f"pl:{player.player_id}"}])
        await bot_client.send_message(
            chat_id,
            "Select target player:",
            reply_markup={"inline_keyboard": rows},
        )

    async def _send_search_results(
        self, provider: TelegramProvider, chat_id: int, query: str
    ) -> None:
        """Search tracks in MA and present inline Play / Queue buttons."""
        bot_client = provider.bot_client
        if bot_client is None:
            return
        if not query:
            await bot_client.send_message(chat_id, "Usage: /search <track or artist>")
            return
        try:
            results = await provider.mass.music.search(
                query, media_types=[MediaType.TRACK], limit=5
            )
        except MusicAssistantError as err:
            await bot_client.send_message(chat_id, f"Search failed: {err}")
            return
        tracks = list(getattr(results, "tracks", []) or [])[:5]
        if not tracks:
            await bot_client.send_message(chat_id, f"No tracks found for: {query}")
            return

        cached: list[dict[str, str]] = []
        lines: list[str] = [f"Results for '{query}':"]
        buttons: list[list[dict[str, str]]] = []
        for idx, track in enumerate(tracks):
            uri = str(getattr(track, "uri", "") or "")
            name = str(getattr(track, "name", "Untitled") or "Untitled")
            artists = ", ".join(
                str(getattr(a, "name", ""))
                for a in (getattr(track, "artists", None) or [])
                if getattr(a, "name", None)
            )
            cached.append({"uri": uri, "name": name, "artist": artists})
            label = f"{idx + 1}. {name}" + (f" — {artists}" if artists else "")
            lines.append(label)
            buttons.append(
                [
                    {"text": f"▶ {idx + 1}", "callback_data": f"play:{idx}"},
                    {"text": f"+ {idx + 1}", "callback_data": f"add:{idx}"},
                ]
            )
        self._chat_search_cache[chat_id] = cached
        await bot_client.send_message(
            chat_id,
            "\n".join(lines),
            reply_markup={"inline_keyboard": buttons},
        )
