"""Telegram chat commands, inline keyboards, and live Now Playing session manager."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import aiohttp
from music_assistant_models.enums import EventType, MediaType, PlaybackState, QueueOption
from music_assistant_models.errors import MusicAssistantError

from .bot_api import TelegramAPIError
from .constants import INVITE_START_PREFIX, PARTY_START_PREFIX, WIDGET_DEBOUNCE_SECONDS
from .party import append_join_code_to_url

if TYPE_CHECKING:
    from collections.abc import Callable

    from .provider import TelegramProvider

LOGGER = logging.getLogger(__name__)
MAX_TRACKED_WIDGETS = 50

# Compact, zero-network HTML widget for Telegram Bot API 10.4 QuickJS sandbox.
NOW_PLAYING_WIDGET_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
*{box-sizing:border-box;font-family:system-ui,sans-serif}
body{margin:0;padding:10px;background:var(--tg-theme-secondary-bg-color,#1e293b);color:var(--tg-theme-text-color,#f8fafc)}
.card{display:grid;gap:8px;border-radius:12px}
.top{display:flex;justify-content:space-between;font-size:12px;color:var(--tg-theme-hint-color,#94a3b8)}
.title{font-size:15px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.artist{font-size:13px;color:var(--tg-theme-hint-color,#94a3b8);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bar{height:4px;border-radius:4px;background:rgba(148,163,184,.25);overflow:hidden}
.fill{height:100%;width:0%;background:var(--tg-theme-button-color,#229ed9)}
.row{display:grid;grid-template-columns:repeat(7,1fr);gap:5px}
button{border:0;border-radius:8px;padding:7px 0;background:rgba(148,163,184,.18);color:inherit;font-size:13px;cursor:pointer}
</style></head><body><div class="card">
<div class="top"><span id="pl">Player</span><span id="st">idle</span></div>
<div class="title" id="ti">Nothing playing</div>
<div class="artist" id="ar">Music Assistant</div>
<div class="bar"><div class="fill" id="fl"></div></div>
<div class="row">
<button onclick="act('ctl:prev')">&#9198;</button>
<button onclick="act('ctl:play_pause')">&#9199;</button>
<button onclick="act('ctl:next')">&#9197;</button>
<button onclick="act('ctl:vol_down')">&#128265;</button>
<button onclick="act('ctl:vol_up')">&#128266;</button>
<button onclick="act('ctl:refresh')">&#128260;</button>
<button onclick="act('ctl:transfer')">&#8644;</button>
</div></div><script>
function render(raw){try{var d=typeof raw==="string"?JSON.parse(raw):(raw||{});
document.getElementById("pl").textContent=d.player||"Player";
var vol=typeof d.volume==="number"?(" · "+d.volume+"%"):"";
document.getElementById("st").textContent=(d.state||"idle")+vol;
document.getElementById("ti").textContent=d.title||"Nothing playing";
document.getElementById("ar").textContent=d.artist||"Music Assistant";
var p=d.duration>0?Math.min(100,Math.max(0,Math.round((d.elapsed||0)*100/d.duration))):0;
document.getElementById("fl").style.width=p+"%";}catch(_){}}
function act(c){try{if(window.TelegramWidget&&typeof window.TelegramWidget.request==="function"){window.TelegramWidget.request(c);}
else if(typeof sendWidgetQuery==="function"){sendWidgetQuery(c);}
else if(window.TelegramWidget&&typeof window.TelegramWidget.sendQuery==="function"){window.TelegramWidget.sendQuery(c);}}catch(_){}}
(function(){var w=window.TelegramWidget;if(!w)return;function sync(){render(w.chatData!==undefined?w.chatData:w.data);}
if(typeof w.onEvent==="function"){w.onEvent("chatDataChanged",sync);}
else{w.onData=render;}
if(w.chatData!==undefined||w.data!==undefined)sync();})();
</script></body></html>"""


@dataclass(frozen=True)
class PlayerSnapshot:
    """Normalized state snapshot of a Music Assistant player and its active queue."""

    player_id: str
    name: str
    state: str
    title: str
    artist: str
    volume: int | None
    elapsed: int
    duration: int


def extract_player_snapshot(
    mass: Any | None,
    player_id: str | None = None,
    *,
    player: Any | None = None,
) -> PlayerSnapshot | None:
    """
    Extract normalized playback and active queue metadata for a player.

    :param mass: Music Assistant server instance, or ``None`` when only player metadata is needed.
    :param player_id: Optional player identifier when ``player`` is not supplied.
    :param player: Optional pre-resolved player object.
    """
    target = player
    if target is None and player_id and mass is not None:
        candidate = mass.players.get_player(player_id)
        if candidate is not None and isinstance(getattr(candidate, "player_id", None), str):
            target = candidate
        else:
            for item in mass.players.all_players():
                if getattr(item, "player_id", None) == player_id:
                    target = item
                    break
    if target is None:
        return None

    pid = str(getattr(target, "player_id", "") or "")
    player_name = str(getattr(target, "display_name", None) or getattr(target, "name", None) or pid)
    raw_state = getattr(target, "playback_state", None)
    state_str = (
        raw_state.value if isinstance(raw_state, PlaybackState) else str(raw_state or "idle")
    )
    media = getattr(target, "current_media", None)
    title = str(getattr(media, "title", None) or getattr(media, "name", None) or "Nothing playing")
    artist = str(getattr(media, "artist", None) or "")
    vol = getattr(target, "volume_level", None)
    volume = round(vol) if isinstance(vol, (int, float)) else None

    queue = None
    if mass is not None:
        get_active_queue = getattr(mass.players, "get_active_queue", None)
        if callable(get_active_queue):
            candidate_q = get_active_queue(target)
            if candidate_q is not None and isinstance(getattr(candidate_q, "queue_id", None), str):
                queue = candidate_q
        if queue is None and hasattr(mass, "player_queues"):
            queue_id = getattr(target, "active_source", None) or pid
            if queue_id:
                queue = mass.player_queues.get(queue_id)

    elapsed = 0
    duration = 0
    if queue is not None:
        raw_elapsed = getattr(queue, "corrected_elapsed_time", None)
        if not isinstance(raw_elapsed, (int, float)):
            raw_elapsed = getattr(queue, "elapsed_time", None)
        if isinstance(raw_elapsed, (int, float)):
            elapsed = max(0, round(raw_elapsed))
        current_item = getattr(queue, "current_item", None)
        raw_duration = getattr(current_item, "duration", None) if current_item is not None else None
        if isinstance(raw_duration, (int, float)) and raw_duration > 0:
            duration = max(0, round(raw_duration))

    return PlayerSnapshot(
        player_id=pid,
        name=player_name,
        state=state_str,
        title=title,
        artist=artist,
        volume=volume,
        elapsed=elapsed,
        duration=duration,
    )


def _is_player_available(player: Any) -> bool:
    """Return ``True`` when a player is both available and enabled."""
    return bool(getattr(player, "available", True)) and bool(getattr(player, "enabled", True))


def _format_mmss(seconds: int) -> str:
    """Format non-negative seconds as ``M:SS``."""
    mins, secs = divmod(max(0, seconds), 60)
    return f"{mins}:{secs:02d}"


@dataclass
class _ActiveWidget:
    """Tracked Telegram chat message displaying a live Now Playing widget or card."""

    chat_id: int
    message_id: int
    player_id: str
    last_payload: str
    is_live_message: bool = False


@dataclass
class _ChatRecord:
    """Consolidated per-chat state spanning player selection, pickers, search, and live cards."""

    player_id: str = ""
    search_results: list[dict[str, str]] = field(default_factory=list)
    player_picker_ids: list[str] = field(default_factory=list)
    active_widget: _ActiveWidget | None = None


class ChatSession:
    """Manage Telegram chat commands, inline pickers, per-chat player state, and live widgets."""

    def __init__(self, debounce_seconds: float = WIDGET_DEBOUNCE_SECONDS) -> None:
        """
        Initialize per-chat state and live-widget refresh controls.

        :param debounce_seconds: Coalescing interval for MA player/queue event updates.
        """
        self._chats: dict[int, _ChatRecord] = {}
        self._debounce_seconds = debounce_seconds
        self._debounce_tasks: dict[int, asyncio.Task[None]] = {}
        self._unsubscribe: Callable[[], None] | None = None
        self._provider: TelegramProvider | None = None

    def start(self, provider: TelegramProvider) -> None:
        """
        Subscribe to Music Assistant player and queue events for live widget refreshes.

        :param provider: Active Telegram provider instance.
        """
        self.stop()
        self._provider = provider
        subscribe = getattr(provider.mass, "subscribe", None)
        if callable(subscribe):
            self._unsubscribe = subscribe(
                self._on_mass_event,
                (EventType.PLAYER_UPDATED, EventType.QUEUE_UPDATED),
            )

    def stop(self) -> None:
        """Cancel pending debounced widget refreshes and unsubscribe from MA events."""
        if self._unsubscribe is not None:
            with contextlib.suppress(RuntimeError, ValueError):
                self._unsubscribe()
            self._unsubscribe = None
        for task in list(self._debounce_tasks.values()):
            task.cancel()
        self._debounce_tasks.clear()
        self._provider = None

    def reset(self) -> None:
        """Stop background refreshes and clear all per-chat state."""
        self.stop()
        self._chats.clear()

    def is_live_message(self, chat_id: int, message_id: Any) -> bool:
        """
        Return ``True`` when ``message_id`` in ``chat_id`` is a tracked auto-updating card.

        :param chat_id: Telegram chat identifier.
        :param message_id: Message identifier from a callback query.
        """
        if not isinstance(message_id, int):
            return False
        record = self._chats.get(chat_id)
        widget = record.active_widget if record is not None else None
        return bool(
            widget is not None and widget.is_live_message and widget.message_id == message_id
        )

    def has_active_widget(self, chat_id: int) -> bool:
        """
        Return ``True`` when ``chat_id`` currently tracks a live widget or fallback card.

        :param chat_id: Telegram chat identifier.
        """
        record = self._chats.get(chat_id)
        return bool(record is not None and record.active_widget is not None)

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
            if await provider.party.is_code_valid(party_code):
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
            elif data == "xfer_menu" and isinstance(chat_id, int):
                await self.send_transfer_picker(provider, chat_id)
                ack_text = "Select target player"
            elif data.startswith("xfer:") and isinstance(chat_id, int):
                ack_text = await self._handle_transfer_callback(
                    provider, chat_id, message_id, data[5:]
                )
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

    async def send_transfer_picker(self, provider: TelegramProvider, chat_id: int) -> None:
        """Send inline keyboard listing available target players for queue transfer."""
        bot_client = provider.bot_client
        if bot_client is None:
            return
        source = self.resolve_chat_player(provider, chat_id)
        if source is None:
            await bot_client.send_message(chat_id, "No Music Assistant players available.")
            return
        targets = [
            p
            for p in provider.mass.players.all_players()
            if _is_player_available(p) and p.player_id != source.player_id
        ][:12]
        if not targets:
            await bot_client.send_message(chat_id, "No other players available for transfer.")
            return
        record = self._record(chat_id)
        record.player_picker_ids = [str(player.player_id) for player in targets]
        rows = []
        for idx, player in enumerate(targets):
            name = str(
                getattr(player, "display_name", None)
                or getattr(player, "name", None)
                or player.player_id
            )
            rows.append([{"text": f"⇄ {name}", "callback_data": f"xfer:{idx}"}])
        source_name = str(
            getattr(source, "display_name", None)
            or getattr(source, "name", None)
            or source.player_id
        )
        await bot_client.send_message(
            chat_id,
            f"Transfer queue from {source_name} to:",
            reply_markup={"inline_keyboard": rows},
        )

    def resolve_chat_player(self, provider: TelegramProvider, chat_id: int) -> Any | None:
        """Return the chat's selected online player, or fall back to playing/first available."""
        players = list(provider.mass.players.all_players())
        if not players:
            return None
        online = [p for p in players if _is_player_available(p)]
        pool = online if online else players
        record = self._chats.get(chat_id)
        chosen_id = record.player_id if record is not None else ""
        if chosen_id:
            for player in pool:
                if player.player_id == chosen_id:
                    return player
        for player in pool:
            if getattr(player, "playback_state", None) == PlaybackState.PLAYING:
                return player
        return pool[0]

    def format_now_playing(self, player: Any | None) -> str:
        """Render a concise plain-text Now Playing summary for Telegram chat."""
        snap = extract_player_snapshot(None, player=player)
        if snap is None:
            return "No active player."
        vol_part = f" · Vol {snap.volume}%" if snap.volume is not None else ""
        track_line = f"{snap.title} — {snap.artist}" if snap.artist else snap.title
        return f"🔊 {snap.name} ({snap.state}{vol_part})\n🎵 {track_line}"

    def build_widget_data(self, provider: TelegramProvider, player: Any | None) -> str:
        """Serialize compact JSON state payload for ``sendWidget`` / ``editMessageWidgetData``."""
        snap = extract_player_snapshot(provider.mass, player=player) if player is not None else None
        if snap is None:
            return json.dumps(
                {
                    "player": "No player",
                    "state": "idle",
                    "title": "Nothing playing",
                    "artist": "Music Assistant",
                    "volume": 0,
                    "elapsed": 0,
                    "duration": 0,
                },
                separators=(",", ":"),
            )
        return json.dumps(
            {
                "player": snap.name,
                "state": snap.state,
                "title": snap.title,
                "artist": snap.artist,
                "volume": snap.volume if snap.volume is not None else 0,
                "elapsed": snap.elapsed,
                "duration": snap.duration,
            },
            separators=(",", ":"),
        )

    def format_live_card(self, provider: TelegramProvider, player: Any | None) -> str:
        """Render a visually distinct auto-updating Live Widget card with progress bar."""
        snap = extract_player_snapshot(provider.mass, player=player) if player is not None else None
        if snap is None:
            return "🎛 Live Widget\nNo Music Assistant players available."

        state_icon = {"playing": "▶️", "paused": "⏸️"}.get(snap.state, "⏹️")
        vol_str = f" · 🔊 {snap.volume}%" if snap.volume is not None else ""
        track_line = f"🎵 {snap.title} — {snap.artist}" if snap.artist else f"🎵 {snap.title}"
        lines = [
            f"🎛 Live Widget · {snap.name}",
            track_line,
            f"{state_icon} {snap.state}{vol_str}",
        ]
        if snap.duration > 0:
            duration = max(1, snap.duration)
            elapsed = max(0, min(duration, snap.elapsed))
            slots = 10
            pos = min(slots - 1, int(elapsed * slots / duration))
            bar = "▬" * pos + "🔘" + "▬" * (slots - pos - 1)
            lines.append(f"{_format_mmss(elapsed)} {bar} {_format_mmss(duration)}")
        return "\n".join(lines)

    async def send_now_playing_widget(self, provider: TelegramProvider, chat_id: int) -> None:
        """Send a Bot API 10.4 HTML Widget or fall back to an auto-updating live card."""
        bot_client = provider.bot_client
        if bot_client is None:
            return
        player = self.resolve_chat_player(provider, chat_id)
        if player is None:
            await bot_client.send_message(chat_id, "No Music Assistant players available.")
            return

        payload = self.build_widget_data(provider, player)
        try:
            sent = await bot_client.send_widget(chat_id, NOW_PLAYING_WIDGET_HTML, data=payload)
        except TelegramAPIError as err:
            LOGGER.warning("Telegram sendWidget failed (%s); using live auto-updating card", err)
            card_text = self.format_live_card(provider, player)
            sent_msg = await bot_client.send_message(
                chat_id,
                card_text,
                reply_markup=self.build_now_playing_keyboard(player),
            )
            msg_id = sent_msg.get("message_id") if isinstance(sent_msg, dict) else None
            if isinstance(msg_id, int):
                self._track_widget(
                    _ActiveWidget(
                        chat_id=chat_id,
                        message_id=msg_id,
                        player_id=str(player.player_id),
                        last_payload=card_text,
                        is_live_message=True,
                    )
                )
            return

        msg_id = sent.get("message_id") if isinstance(sent, dict) else None
        if isinstance(msg_id, int):
            self._track_widget(
                _ActiveWidget(
                    chat_id=chat_id,
                    message_id=msg_id,
                    player_id=str(player.player_id),
                    last_payload=payload,
                    is_live_message=False,
                )
            )

    async def handle_widget_query(
        self, provider: TelegramProvider, widget_query: dict[str, Any]
    ) -> None:
        """Authorize and dispatch interactive ``widget_query`` callbacks."""
        bot_client = provider.bot_client
        if bot_client is None:
            return

        query_id = widget_query.get("id")
        sender = widget_query.get("from")
        sender_id = sender.get("id") if isinstance(sender, dict) else None
        if not isinstance(sender_id, int) or not provider.is_user_allowed(sender_id):
            LOGGER.debug("Ignoring widget_query from unauthorized user %s", sender_id)
            return

        message = widget_query.get("message")
        chat = message.get("chat") if isinstance(message, dict) else None
        chat_id = chat.get("id") if isinstance(chat, dict) else None
        message_id = message.get("message_id") if isinstance(message, dict) else None
        data = str(widget_query.get("data") or "")
        ack_text = "OK"

        try:
            if data == "ctl:transfer" and isinstance(chat_id, int):
                await self.send_transfer_picker(provider, chat_id)
                ack_text = "Select target player"
            elif data.startswith("ctl:") and isinstance(chat_id, int):
                player = self._resolve_widget_player(provider, chat_id)
                if player is None:
                    ack_text = "No player available"
                else:
                    ack_text = await self.run_player_control(provider, player.player_id, data[4:])
                    if isinstance(message_id, int) and not self.has_active_widget(chat_id):
                        self._track_widget(
                            _ActiveWidget(
                                chat_id=chat_id,
                                message_id=message_id,
                                player_id=str(player.player_id),
                                last_payload="",
                            )
                        )
                    await self.refresh_chat_widget(provider, chat_id)
        except MusicAssistantError as err:
            ack_text = f"Error: {err}"
        finally:
            if isinstance(query_id, str) and query_id:
                with contextlib.suppress(TelegramAPIError, aiohttp.ClientError, TimeoutError):
                    await bot_client.answer_widget_query(query_id, text=ack_text[:180])

    async def refresh_chat_widget(self, provider: TelegramProvider, chat_id: int) -> None:
        """Push updated widget data or fallback live-card text when state changed."""
        bot_client = provider.bot_client
        record = self._chats.get(chat_id)
        widget = record.active_widget if record is not None else None
        if bot_client is None or record is None or widget is None:
            return
        player = self._resolve_widget_player(provider, chat_id)
        try:
            if widget.is_live_message:
                live_text = self.format_live_card(provider, player)
                if live_text == widget.last_payload:
                    return
                await bot_client.edit_message_text(
                    chat_id,
                    widget.message_id,
                    live_text,
                    reply_markup=self.build_now_playing_keyboard(player),
                )
                widget.last_payload = live_text
                return

            payload = self.build_widget_data(provider, player)
            if payload == widget.last_payload:
                return
            await bot_client.edit_message_widget_data(chat_id, widget.message_id, payload)
            widget.last_payload = payload
        except TelegramAPIError as err:
            if "not modified" not in str(err).lower():
                LOGGER.debug("Stopping widget updates for chat %s: %s", chat_id, err)
                record.active_widget = None
        except (aiohttp.ClientError, TimeoutError) as err:
            LOGGER.debug("Transient error refreshing widget for chat %s: %s", chat_id, err)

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
                    {"text": "⇄", "callback_data": "xfer_menu"},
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
        elif command == "/transfer":
            await self._handle_transfer_command(provider, chat_id, arg)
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
        self, provider: TelegramProvider, chat_id: int, message_id: Any, player_ref: str
    ) -> str:
        """Select a target player from inline ``pl:`` buttons."""
        player_id = self._resolve_picker_player_id(chat_id, player_ref)
        if player_id is None:
            return "Player list expired. Send /players again."
        await self._select_chat_player(provider, chat_id, player_id)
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
            is_live = self.is_live_message(chat_id, message_id)
            text = (
                self.format_live_card(provider, refreshed)
                if is_live
                else self.format_now_playing(refreshed)
            )
            with contextlib.suppress(TelegramAPIError):
                await provider.bot_client.edit_message_text(
                    chat_id,
                    message_id,
                    text,
                    reply_markup=self.build_now_playing_keyboard(refreshed),
                )
        return ack_text

    async def _handle_media_callback(
        self, provider: TelegramProvider, chat_id: int, data: str
    ) -> str:
        """Start or enqueue a track from cached ``/search`` results."""
        is_add = data.startswith("add:")
        raw_idx = data[4:] if is_add else data[5:]
        record = self._chats.get(chat_id)
        cached = record.search_results if record is not None else []
        player = self.resolve_chat_player(provider, chat_id)
        if not raw_idx.isdigit() or int(raw_idx) >= len(cached) or player is None:
            return "Search expired or no player selected"
        if not _is_player_available(player):
            return "Selected player is offline. Choose another via /players."
        track = cached[int(raw_idx)]
        option = QueueOption.ADD if is_add else QueueOption.PLAY
        await provider.mass.player_queues.play_media(
            queue_id=player.player_id,
            media=track["uri"],
            option=option,
        )
        return f"Queued: {track['name']}" if is_add else f"Playing: {track['name']}"

    async def _handle_transfer_command(
        self, provider: TelegramProvider, chat_id: int, query: str
    ) -> None:
        """Transfer queue directly when ``query`` matches one player, else open picker."""
        bot_client = provider.bot_client
        if bot_client is None:
            return
        cleaned = query.strip().lower()
        if not cleaned:
            await self.send_transfer_picker(provider, chat_id)
            return
        source = self.resolve_chat_player(provider, chat_id)
        if source is None:
            await bot_client.send_message(chat_id, "No Music Assistant players available.")
            return
        candidates = [
            p
            for p in provider.mass.players.all_players()
            if _is_player_available(p)
            and p.player_id != source.player_id
            and (
                cleaned == p.player_id.lower()
                or cleaned in str(getattr(p, "display_name", "") or "").lower()
                or cleaned in str(getattr(p, "name", "") or "").lower()
            )
        ]
        if len(candidates) != 1:
            await self.send_transfer_picker(provider, chat_id)
            return
        target = candidates[0]
        try:
            msg = await self._execute_queue_transfer(provider, chat_id, source.player_id, target)
        except MusicAssistantError as err:
            await bot_client.send_message(chat_id, f"Transfer failed: {err}")
            return
        await bot_client.send_message(chat_id, msg)

    async def _handle_transfer_callback(
        self, provider: TelegramProvider, chat_id: int, message_id: Any, target_ref: str
    ) -> str:
        """Execute queue transfer from inline ``xfer:`` buttons and refresh chat card."""
        target_id = self._resolve_picker_player_id(chat_id, target_ref)
        if target_id is None:
            return "Transfer picker expired. Run /transfer again."
        source = self.resolve_chat_player(provider, chat_id)
        if source is None:
            return "No active player"
        if source.player_id == target_id:
            return "Already on this player"
        targets = [
            p
            for p in provider.mass.players.all_players()
            if getattr(p, "player_id", None) == target_id
        ]
        target = targets[0] if targets else None
        if target is not None and not _is_player_available(target):
            return "Target player is offline"
        ack_text = await self._execute_queue_transfer(
            provider, chat_id, source.player_id, target or target_id
        )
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

    async def _execute_queue_transfer(
        self, provider: TelegramProvider, chat_id: int, source_id: str, target: Any
    ) -> str:
        """Call ``mass.player_queues.transfer_queue`` and switch the chat's active player."""
        target_id = str(getattr(target, "player_id", None) or target)
        target_name = str(
            getattr(target, "display_name", None) or getattr(target, "name", None) or target_id
        )
        await provider.mass.player_queues.transfer_queue(source_id, target_id, auto_play=None)
        await self._select_chat_player(provider, chat_id, target_id)
        return f"Transferred to {target_name}"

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
            try:
                res = await provider.party.revoke_session()
            except MusicAssistantError as err:
                await bot_client.send_message(chat_id, f"Party Mode revoke failed: {err}")
                return
            await bot_client.send_message(
                chat_id,
                f"Party Mode revoked ({res['codes_revoked']} code(s), {res['tokens_revoked']} session(s)).",
            )
            return

        try:
            session = await provider.party.create_session()
        except MusicAssistantError as err:
            await bot_client.send_message(chat_id, f"Party Mode unavailable: {err}")
            return
        lines = [
            f"Party Mode active (valid {session['expires_in_hours']}h).",
            f"Join code: {session['code']}",
        ]
        if session.get("telegram_start_url"):
            lines.append(f"Telegram guest link: {session['telegram_start_url']}")
        web_party_url = str(session.get("web_party_url") or "")
        if web_party_url:
            lines.append(f"Web Party: {web_party_url}")
        join_url = str(session.get("join_url") or "")
        reply_markup = self._build_party_keyboard(
            miniapp_join_url=join_url,
            miniapp_label="Open Guest Mini App",
            web_party_url=web_party_url,
        )
        await bot_client.send_message(chat_id, "\n".join(lines), reply_markup=reply_markup)

    async def _send_party_guest_welcome(
        self, provider: TelegramProvider, chat_id: int, party_code: str
    ) -> None:
        """Send scoped Party Mode guest Mini App launch button without adding to allowlist."""
        bot_client = provider.bot_client
        if bot_client is None:
            return
        _, miniapp_url = provider.resolve_effective_miniapp()
        guest_url = (
            append_join_code_to_url(miniapp_url, party_code)
            if miniapp_url.startswith("https://")
            else ""
        )
        web_party_url = provider.party.resolve_web_party_url(party_code)
        reply_markup = self._build_party_keyboard(
            miniapp_join_url=guest_url,
            miniapp_label="Join Party Mini App",
            web_party_url=web_party_url,
        )
        welcome_text = (
            f"Welcome to the Party! Tap below to open Music Assistant as a guest (code: {party_code})."
            if reply_markup
            else f"Welcome to the Party! Use guest code: {party_code}"
        )
        await bot_client.send_message(chat_id, welcome_text, reply_markup=reply_markup)

    def _build_party_keyboard(
        self,
        *,
        miniapp_join_url: str,
        miniapp_label: str,
        web_party_url: str,
    ) -> dict[str, Any] | None:
        """Build inline keyboard rows for Mini App WebApp and optional Web Party Mode links."""
        rows: list[list[dict[str, Any]]] = []
        if miniapp_join_url.startswith("https://"):
            rows.append([{"text": miniapp_label, "web_app": {"url": miniapp_join_url}}])
        if web_party_url.startswith("https://"):
            rows.append([{"text": "Open Web Party Mode", "url": web_party_url}])
        return {"inline_keyboard": rows} if rows else None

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
        await self.send_now_playing_widget(provider, chat_id)

    async def _send_players_list(self, provider: TelegramProvider, chat_id: int) -> None:
        """Send inline keyboard listing available Music Assistant players."""
        bot_client = provider.bot_client
        if bot_client is None:
            return
        players = [p for p in provider.mass.players.all_players() if _is_player_available(p)][:12]
        if not players:
            await bot_client.send_message(chat_id, "No Music Assistant players available.")
            return
        record = self._record(chat_id)
        record.player_picker_ids = [str(player.player_id) for player in players]
        selected = record.player_id
        rows = []
        for idx, player in enumerate(players):
            name = str(
                getattr(player, "display_name", None)
                or getattr(player, "name", None)
                or player.player_id
            )
            prefix = "✓ " if player.player_id == selected else ""
            rows.append([{"text": f"{prefix}{name}", "callback_data": f"pl:{idx}"}])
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
        self._record(chat_id).search_results = cached
        await bot_client.send_message(
            chat_id,
            "\n".join(lines),
            reply_markup={"inline_keyboard": buttons},
        )

    def _record(self, chat_id: int) -> _ChatRecord:
        """Return or initialize the per-chat state record."""
        record = self._chats.get(chat_id)
        if record is None:
            record = _ChatRecord()
            self._chats[chat_id] = record
        return record

    def _resolve_picker_player_id(self, chat_id: int, raw_ref: str) -> str | None:
        """Resolve an inline ``pl:``/``xfer:`` token (index or legacy ID) to a player ID."""
        if not raw_ref:
            return None
        if raw_ref.isdigit():
            record = self._chats.get(chat_id)
            if record is None:
                return None
            idx = int(raw_ref)
            return (
                record.player_picker_ids[idx] if 0 <= idx < len(record.player_picker_ids) else None
            )
        return raw_ref

    async def _select_chat_player(
        self, provider: TelegramProvider, chat_id: int, player_id: str
    ) -> None:
        """Update a chat's active player and keep any tracked live widget synchronized."""
        record = self._record(chat_id)
        record.player_id = player_id
        if record.active_widget is not None:
            record.active_widget.player_id = player_id
            await self.refresh_chat_widget(provider, chat_id)

    def _track_widget(self, widget: _ActiveWidget) -> None:
        """Register or replace the tracked widget for ``widget.chat_id``."""
        record = self._record(widget.chat_id)
        record.active_widget = widget
        tracked_chats = [cid for cid, rec in self._chats.items() if rec.active_widget is not None]
        while len(tracked_chats) > MAX_TRACKED_WIDGETS:
            oldest_chat = tracked_chats.pop(0)
            if oldest_chat != widget.chat_id:
                self._chats[oldest_chat].active_widget = None

    def _on_mass_event(self, event: Any) -> None:
        """Schedule debounced widget refreshes when a tracked player/queue changes."""
        provider = self._provider
        if provider is None:
            return
        object_id = str(getattr(event, "object_id", "") or "")
        for chat_id, record in list(self._chats.items()):
            widget = record.active_widget
            if widget is None:
                continue
            if not object_id or object_id == widget.player_id:
                self._schedule_refresh(provider, chat_id)

    def _schedule_refresh(self, provider: TelegramProvider, chat_id: int) -> None:
        """Debounce rapid player/queue update events per chat."""
        existing = self._debounce_tasks.pop(chat_id, None)
        if existing is not None and not existing.done():
            existing.cancel()
        self._debounce_tasks[chat_id] = provider.mass.create_task(
            self._debounced_refresh(provider, chat_id)
        )

    async def _debounced_refresh(self, provider: TelegramProvider, chat_id: int) -> None:
        """Wait briefly to coalesce bursty player/queue events before editing widgets."""
        try:
            await asyncio.sleep(self._debounce_seconds)
            await self.refresh_chat_widget(provider, chat_id)
        finally:
            current = asyncio.current_task()
            if self._debounce_tasks.get(chat_id) is current:
                self._debounce_tasks.pop(chat_id, None)

    def _resolve_widget_player(self, provider: TelegramProvider, chat_id: int) -> Any | None:
        """Resolve the tracked widget player, or fall back to chat/active player."""
        record = self._chats.get(chat_id)
        widget = record.active_widget if record is not None else None
        if widget is not None:
            snap = extract_player_snapshot(provider.mass, player_id=widget.player_id)
            if snap is not None:
                player = provider.mass.players.get_player(snap.player_id)
                if player is not None and isinstance(getattr(player, "player_id", None), str):
                    return player
                for candidate in provider.mass.players.all_players():
                    if getattr(candidate, "player_id", None) == snap.player_id:
                        return candidate
        return self.resolve_chat_player(provider, chat_id)


TelegramChatHandler = ChatSession
