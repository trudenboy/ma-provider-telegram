"""Bot API 10.4 Now Playing HTML Widget template and event-driven update manager."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import aiohttp
from music_assistant_models.enums import EventType, PlaybackState
from music_assistant_models.errors import MusicAssistantError

from .bot_api import TelegramAPIError
from .constants import WIDGET_DEBOUNCE_SECONDS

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
.row{display:grid;grid-template-columns:repeat(6,1fr);gap:6px}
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
</div></div><script>
function render(raw){try{var d=typeof raw==="string"?JSON.parse(raw):(raw||{});
document.getElementById("pl").textContent=d.player||"Player";
var vol=typeof d.volume==="number"?(" · "+d.volume+"%"):"";
document.getElementById("st").textContent=(d.state||"idle")+vol;
document.getElementById("ti").textContent=d.title||"Nothing playing";
document.getElementById("ar").textContent=d.artist||"Music Assistant";
var p=d.duration>0?Math.min(100,Math.max(0,Math.round((d.elapsed||0)*100/d.duration))):0;
document.getElementById("fl").style.width=p+"%";}catch(_){}}
function act(c){try{if(typeof sendWidgetQuery==="function"){sendWidgetQuery(c);}
else if(window.TelegramWidget&&typeof window.TelegramWidget.sendQuery==="function"){window.TelegramWidget.sendQuery(c);}}catch(_){}}
if(window.TelegramWidget){window.TelegramWidget.onData=render;if(window.TelegramWidget.data)render(window.TelegramWidget.data);}
</script></body></html>"""


@dataclass
class ActiveWidget:
    """Tracked Telegram chat message displaying a live Now Playing HTML Widget."""

    chat_id: int
    message_id: int
    player_id: str
    last_payload: str


class NowPlayingWidgetManager:
    """Manage Bot API 10.4 HTML Widgets and debounced MA event-driven refreshes."""

    def __init__(self, debounce_seconds: float = WIDGET_DEBOUNCE_SECONDS) -> None:
        """Initialize widget tracking state and event subscription handle."""
        self._debounce_seconds = debounce_seconds
        self._active_widgets: dict[int, ActiveWidget] = {}
        self._debounce_tasks: dict[int, asyncio.Task[None]] = {}
        self._unsubscribe: Callable[[], None] | None = None
        self._provider: TelegramProvider | None = None

    def start(self, provider: TelegramProvider) -> None:
        """Subscribe to MA player and queue events for live widget updates."""
        self.stop()
        self._provider = provider
        subscribe = getattr(provider.mass, "subscribe", None)
        if callable(subscribe):
            self._unsubscribe = subscribe(
                self._on_mass_event,
                (EventType.PLAYER_UPDATED, EventType.QUEUE_UPDATED),
            )

    def stop(self) -> None:
        """Unsubscribe from MA events, cancel pending debounce tasks, and clear state."""
        if self._unsubscribe is not None:
            with contextlib.suppress(RuntimeError, ValueError):
                self._unsubscribe()
            self._unsubscribe = None
        for task in self._debounce_tasks.values():
            task.cancel()
        self._debounce_tasks.clear()
        self._active_widgets.clear()
        self._provider = None

    def build_widget_data(self, provider: TelegramProvider, player: Any | None) -> str:
        """Serialize compact JSON state payload for ``sendWidget`` / ``editMessageWidgetData``."""
        if player is None:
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

        player_name = str(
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
        volume = round(vol) if isinstance(vol, (int, float)) else 0

        queue = self._resolve_queue(provider, player.player_id)
        raw_elapsed = getattr(queue, "elapsed_time", None) if queue is not None else None
        elapsed = round(raw_elapsed) if isinstance(raw_elapsed, (int, float)) else 0
        current_item = getattr(queue, "current_item", None) if queue is not None else None
        raw_duration = getattr(current_item, "duration", None) if current_item is not None else None
        duration = round(raw_duration) if isinstance(raw_duration, (int, float)) else 0

        return json.dumps(
            {
                "player": player_name,
                "state": state_str,
                "title": title,
                "artist": artist,
                "volume": volume,
                "elapsed": max(0, elapsed),
                "duration": max(0, duration),
            },
            separators=(",", ":"),
        )

    async def send_now_playing_widget(self, provider: TelegramProvider, chat_id: int) -> bool:
        """Send an HTML Now Playing widget; return False if Telegram rejects widgets."""
        bot_client = provider.bot_client
        if bot_client is None:
            return False
        player = provider.chat_handler.resolve_chat_player(provider, chat_id)
        if player is None:
            await bot_client.send_message(chat_id, "No Music Assistant players available.")
            return True

        payload = self.build_widget_data(provider, player)
        try:
            sent = await bot_client.send_widget(chat_id, NOW_PLAYING_WIDGET_HTML, data=payload)
        except TelegramAPIError as err:
            LOGGER.warning("Telegram sendWidget failed (%s); falling back to /now", err)
            return False

        message_id = sent.get("message_id")
        if isinstance(message_id, int):
            self._track_widget(
                ActiveWidget(
                    chat_id=chat_id,
                    message_id=message_id,
                    player_id=str(player.player_id),
                    last_payload=payload,
                )
            )
        return True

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
            if data.startswith("ctl:") and isinstance(chat_id, int):
                player = self._resolve_widget_player(provider, chat_id)
                if player is None:
                    ack_text = "No player available"
                else:
                    ack_text = await provider.chat_handler.run_player_control(
                        provider, player.player_id, data[4:]
                    )
                    if isinstance(message_id, int) and chat_id not in self._active_widgets:
                        self._track_widget(
                            ActiveWidget(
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
        """Push updated JSON state to a tracked chat widget if its payload changed."""
        widget = self._active_widgets.get(chat_id)
        bot_client = provider.bot_client
        if widget is None or bot_client is None:
            return
        player = self._find_player_by_id(provider, widget.player_id)
        if player is None:
            player = provider.chat_handler.resolve_chat_player(provider, chat_id)
        payload = self.build_widget_data(provider, player)
        if payload == widget.last_payload:
            return
        try:
            await bot_client.edit_message_widget_data(chat_id, widget.message_id, payload)
            widget.last_payload = payload
        except TelegramAPIError as err:
            if err.error_code in (400, 403):
                self._active_widgets.pop(chat_id, None)
            else:
                LOGGER.debug("Failed to refresh widget in chat %s: %s", chat_id, err)

    def _track_widget(self, widget: ActiveWidget) -> None:
        """Insert or update a tracked chat widget while bounding memory usage."""
        self._active_widgets.pop(widget.chat_id, None)
        if len(self._active_widgets) >= MAX_TRACKED_WIDGETS:
            oldest_chat = next(iter(self._active_widgets))
            self._active_widgets.pop(oldest_chat, None)
        self._active_widgets[widget.chat_id] = widget

    def _on_mass_event(self, event: Any) -> None:
        """Schedule debounced refreshes for chats tracking the updated player/queue."""
        provider = self._provider
        if provider is None or provider.unloading:
            return
        object_id = str(getattr(event, "object_id", "") or "")
        for chat_id, widget in list(self._active_widgets.items()):
            if not object_id or widget.player_id == object_id:
                self._schedule_refresh(provider, chat_id)

    def _schedule_refresh(self, provider: TelegramProvider, chat_id: int) -> None:
        """Cancel any prior pending debounce task for ``chat_id`` and start a fresh one."""
        prior = self._debounce_tasks.pop(chat_id, None)
        if prior is not None:
            prior.cancel()
        task = provider.mass.create_task(self._debounced_refresh(provider, chat_id))
        self._debounce_tasks[chat_id] = task

    async def _debounced_refresh(self, provider: TelegramProvider, chat_id: int) -> None:
        """Wait for the debounce window, then push updated widget state."""
        try:
            await asyncio.sleep(self._debounce_seconds)
            await self.refresh_chat_widget(provider, chat_id)
        finally:
            current = asyncio.current_task()
            if current is not None and self._debounce_tasks.get(chat_id) is current:
                self._debounce_tasks.pop(chat_id, None)

    def _resolve_widget_player(self, provider: TelegramProvider, chat_id: int) -> Any | None:
        """Resolve the player associated with a chat's active widget."""
        widget = self._active_widgets.get(chat_id)
        if widget is not None:
            matched = self._find_player_by_id(provider, widget.player_id)
            if matched is not None:
                return matched
        return provider.chat_handler.resolve_chat_player(provider, chat_id)

    def _find_player_by_id(self, provider: TelegramProvider, player_id: str) -> Any | None:
        """Look up a player by ID on ``provider.mass.players``."""
        for player in provider.mass.players.all_players():
            if getattr(player, "player_id", None) == player_id:
                return player
        return None

    def _resolve_queue(self, provider: TelegramProvider, player_id: str) -> Any | None:
        """Best-effort lookup of the player's queue for elapsed/duration progress."""
        queues = getattr(provider.mass, "player_queues", None)
        getter = getattr(queues, "get", None)
        if callable(getter):
            return getter(player_id)
        return None
