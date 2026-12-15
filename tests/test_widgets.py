"""Tests for Bot API 10.4 Now Playing HTML Widgets and event-driven updates."""

from __future__ import annotations

import asyncio
import json
import zlib
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
from music_assistant_models.enums import EventType, PlaybackState

from provider import setup as provider_setup
from provider.bot_api import TelegramAPIError
from provider.chat import NOW_PLAYING_WIDGET_HTML, extract_player_snapshot
from provider.constants import (
    CONF_ALLOWED_USER_IDS,
    CONF_BOT_TOKEN,
    CONF_ENABLE_WIDGETS,
    WIDGET_MAX_HTML_BYTES,
)

from .conftest import make_manifest, make_provider_config


async def _fake_get_updates(**_kwargs: Any) -> list[dict[str, Any]]:
    await asyncio.sleep(0.05)
    return []


def _configure_widget_mass(mock_mass: MagicMock) -> tuple[MagicMock, list[Any]]:
    callbacks: list[Any] = []

    def _subscribe(cb: Any, *_args: Any, **_kwargs: Any) -> Any:
        callbacks.append(cb)

        def _unsub() -> None:
            if cb in callbacks:
                callbacks.remove(cb)

        return _unsub

    mock_mass.subscribe = _subscribe

    speaker = MagicMock()
    speaker.player_id = "pl_w1"
    speaker.display_name = "Living Room"
    speaker.name = "Living Room"
    speaker.available = True
    speaker.playback_state = PlaybackState.PLAYING
    speaker.volume_level = 55
    speaker.current_media = MagicMock(title="Hysteria", artist="Muse")
    mock_mass.players.all_players.return_value = [speaker]
    mock_mass.players.cmd_play_pause = AsyncMock()
    mock_mass.players.cmd_next_track = AsyncMock()
    mock_mass.players.cmd_previous_track = AsyncMock()
    mock_mass.players.cmd_volume_up = AsyncMock()
    mock_mass.players.cmd_volume_down = AsyncMock()

    queue = MagicMock()
    queue.queue_id = "pl_w1"
    queue.elapsed_time = 42
    queue.current_item = MagicMock(duration=227)
    mock_mass.player_queues = MagicMock()
    mock_mass.player_queues.get = MagicMock(return_value=queue)
    return speaker, callbacks


def test_widget_html_template_constraints() -> None:
    """Widget HTML is <= 32 KiB raw, <= 4 KiB zlib, and has zero external URLs."""
    raw_bytes = NOW_PLAYING_WIDGET_HTML.encode("utf-8")
    compressed = zlib.compress(raw_bytes, level=9)
    assert len(raw_bytes) <= WIDGET_MAX_HTML_BYTES
    assert len(compressed) <= 4096
    assert "http://" not in NOW_PLAYING_WIDGET_HTML
    assert "https://" not in NOW_PLAYING_WIDGET_HTML
    assert "ctl:play_pause" in NOW_PLAYING_WIDGET_HTML


async def test_widget_disabled_and_fallback_behavior(mock_mass: MagicMock) -> None:
    """``/widget`` respects ``enable_widgets`` and falls back to ``/now`` on API error."""
    _configure_widget_mass(mock_mass)
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_ENABLE_WIDGETS: False,
            }
        ),
    )

    send_msg_mock = AsyncMock(return_value={"message_id": 10})
    send_widget_mock = AsyncMock(return_value={"message_id": 20})
    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "w_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=_fake_get_updates),
        patch("provider.provider.TelegramBotClient.send_message", new=send_msg_mock),
        patch("provider.provider.TelegramBotClient.send_widget", new=send_widget_mock),
        patch(
            "provider.provider.TelegramBotClient.set_my_commands", new=AsyncMock(return_value=True)
        ),
        patch(
            "provider.provider.TelegramBotClient.set_chat_menu_button",
            new=AsyncMock(return_value=True),
        ),
    ):
        await provider.handle_async_init()
        try:
            await provider._handle_update(
                {
                    "update_id": 1,
                    "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/widget"},
                }
            )
            send_widget_mock.assert_not_awaited()
            assert "disabled" in send_msg_mock.await_args.args[1].lower()  # type: ignore[union-attr]

            # Enable widgets, simulate TelegramAPIError -> fallback to classic /now
            provider.config.values[CONF_ENABLE_WIDGETS].value = True
            send_widget_mock.side_effect = TelegramAPIError("sendWidget", 400, "Unsupported widget")
            send_msg_mock.reset_mock()
            await provider._handle_update(
                {
                    "update_id": 2,
                    "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/widget"},
                }
            )
            send_widget_mock.assert_awaited_once()
            assert send_msg_mock.await_args is not None
            assert "Hysteria — Muse" in send_msg_mock.await_args.args[1]
        finally:
            await provider.unload()


async def test_widget_lifecycle_query_and_event_updates(mock_mass: MagicMock) -> None:
    """Widget handles ``widget_query``, debounced event updates, deduplication, and unload."""
    speaker, callbacks = _configure_widget_mass(mock_mass)
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_ENABLE_WIDGETS: True,
            }
        ),
    )

    send_widget_mock = AsyncMock(return_value={"message_id": 77})
    edit_widget_mock = AsyncMock(return_value=True)
    answer_widget_mock = AsyncMock(return_value=True)

    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "w_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=_fake_get_updates),
        patch("provider.provider.TelegramBotClient.send_widget", new=send_widget_mock),
        patch("provider.provider.TelegramBotClient.edit_message_widget_data", new=edit_widget_mock),
        patch("provider.provider.TelegramBotClient.answer_widget_query", new=answer_widget_mock),
        patch(
            "provider.provider.TelegramBotClient.set_my_commands", new=AsyncMock(return_value=True)
        ),
        patch(
            "provider.provider.TelegramBotClient.set_chat_menu_button",
            new=AsyncMock(return_value=True),
        ),
    ):
        await provider.handle_async_init()
        provider.chat_session._debounce_seconds = 0.02
        try:
            assert len(callbacks) == 1

            # Send widget
            await provider._handle_update(
                {
                    "update_id": 1,
                    "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/widget"},
                }
            )
            send_widget_mock.assert_awaited_once()
            assert send_widget_mock.await_args is not None
            initial_data = json.loads(send_widget_mock.await_args.kwargs["data"])
            assert initial_data["title"] == "Hysteria"
            assert initial_data["artist"] == "Muse"

            # Unauthorized widget_query is dropped
            await provider._handle_update(
                {
                    "update_id": 2,
                    "widget_query": {
                        "id": "wq_unauth",
                        "from": {"id": 999},
                        "data": "ctl:next",
                        "message": {"chat": {"id": 42}, "message_id": 77},
                    },
                }
            )
            mock_mass.players.cmd_next_track.assert_not_awaited()
            answer_widget_mock.assert_not_awaited()

            # Authorized widget_query executes command and pushes updated widget data
            speaker.current_media = MagicMock(title="Starlight", artist="Muse")
            await provider._handle_update(
                {
                    "update_id": 3,
                    "widget_query": {
                        "id": "wq_1",
                        "from": {"id": 42},
                        "data": "ctl:next",
                        "message": {"chat": {"id": 42}, "message_id": 77},
                    },
                }
            )
            mock_mass.players.cmd_next_track.assert_awaited_once_with("pl_w1")
            answer_widget_mock.assert_awaited_once_with("wq_1", text="Next track")
            assert edit_widget_mock.await_count == 1

            # Duplicate MA event without state change does NOT trigger editMessageWidgetData
            callbacks[0](MagicMock(event=EventType.PLAYER_UPDATED, object_id="pl_w1"))
            await asyncio.sleep(0.05)
            assert edit_widget_mock.await_count == 1

            # State change triggers debounced editMessageWidgetData
            speaker.volume_level = 70
            callbacks[0](MagicMock(event=EventType.PLAYER_UPDATED, object_id="pl_w1"))
            await asyncio.sleep(0.05)
            assert edit_widget_mock.await_count == 2
            assert edit_widget_mock.await_args is not None
            pushed = json.loads(edit_widget_mock.await_args.args[2])
            assert pushed["volume"] == 70

            # Transient ClientError keeps widget tracked
            speaker.volume_level = 72
            edit_widget_mock.side_effect = aiohttp.ClientError("network blip")
            callbacks[0](MagicMock(event=EventType.PLAYER_UPDATED, object_id="pl_w1"))
            await asyncio.sleep(0.05)
            assert provider.chat_session.has_active_widget(42) is True

            # Deleted/blocked widget (400/403) is evicted cleanly
            speaker.volume_level = 75
            edit_widget_mock.side_effect = TelegramAPIError(
                "editMessageWidgetData", 400, "Message to edit not found"
            )
            callbacks[0](MagicMock(event=EventType.PLAYER_UPDATED, object_id="pl_w1"))
            await asyncio.sleep(0.05)
            assert provider.chat_session.has_active_widget(42) is False
        finally:
            await provider.unload()
            assert callbacks == []


def test_extract_player_snapshot_reads_active_queue_and_corrected_elapsed(
    mock_mass: MagicMock,
) -> None:
    """``extract_player_snapshot`` reads ``get_active_queue`` and ``corrected_elapsed_time``."""
    p1 = MagicMock(
        player_id="pl_snap",
        display_name="Study",
        name="Study",
        active_source="q_snap",
        playback_state=PlaybackState.PLAYING,
        volume_level=45,
        current_media=MagicMock(title="Time", artist="Pink Floyd"),
    )
    mock_mass.players.all_players.return_value = [p1]
    q1 = MagicMock(queue_id="q_snap", corrected_elapsed_time=83.4, elapsed_time=10.0)
    q1.current_item = MagicMock(duration=413)
    mock_mass.player_queues = MagicMock(get=MagicMock(return_value=q1))

    snap = extract_player_snapshot(mock_mass, player_id="pl_snap")
    assert snap is not None
    assert snap.elapsed == 83
    assert snap.duration == 413


async def test_long_player_ids_picker_and_active_widget_sync(mock_mass: MagicMock) -> None:
    """Long player IDs fit compact callback indices and sync live widget player selection."""
    long_id_1 = "media_player." + "living_room_sonos_" * 4
    long_id_2 = "media_player." + "kitchen_arc_speaker_" * 4
    assert len(f"xfer:{long_id_2}".encode()) > 64

    p1 = MagicMock(
        player_id=long_id_1,
        display_name="Living Sonos",
        name="Living Sonos",
        available=True,
        active_source="q_long_1",
        playback_state=PlaybackState.PLAYING,
        volume_level=45,
        current_media=MagicMock(title="Time", artist="Pink Floyd"),
    )
    p2 = MagicMock(
        player_id=long_id_2,
        display_name="Kitchen Arc",
        name="Kitchen Arc",
        available=True,
        active_source="q_long_2",
        playback_state=PlaybackState.PAUSED,
        volume_level=30,
        current_media=MagicMock(title="Money", artist="Pink Floyd"),
    )
    mock_mass.players.all_players.return_value = [p1, p2]
    mock_mass.player_queues = MagicMock(
        transfer_queue=AsyncMock(), get=MagicMock(return_value=None)
    )

    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_ENABLE_WIDGETS: True,
            }
        ),
    )

    send_msg_mock = AsyncMock(return_value={"message_id": 88})
    edit_msg_mock = AsyncMock(return_value=True)
    send_widget_mock = AsyncMock(side_effect=TelegramAPIError("sendWidget", 400, "Unsupported"))
    answer_cb_mock = AsyncMock(return_value=True)

    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "w_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=_fake_get_updates),
        patch("provider.provider.TelegramBotClient.send_message", new=send_msg_mock),
        patch("provider.provider.TelegramBotClient.edit_message_text", new=edit_msg_mock),
        patch("provider.provider.TelegramBotClient.send_widget", new=send_widget_mock),
        patch("provider.provider.TelegramBotClient.answer_callback_query", new=answer_cb_mock),
        patch("provider.provider.TelegramBotClient.set_my_commands", new=AsyncMock()),
        patch("provider.provider.TelegramBotClient.set_chat_menu_button", new=AsyncMock()),
    ):
        await provider.handle_async_init()
        try:
            # Start live fallback card on p1
            await provider._handle_update(
                {
                    "update_id": 1,
                    "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/widget"},
                }
            )
            assert provider.chat_session.is_live_message(42, 88) is True

            # /players builds compact <=64B callback_data and switching syncs tracked live card
            send_msg_mock.reset_mock()
            await provider._handle_update(
                {
                    "update_id": 2,
                    "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/players"},
                }
            )
            assert send_msg_mock.await_args is not None
            kb = send_msg_mock.await_args.kwargs["reply_markup"]["inline_keyboard"]
            assert kb[1][0]["callback_data"] == "pl:1"
            assert len(kb[1][0]["callback_data"].encode()) <= 64

            edit_msg_mock.reset_mock()
            await provider._handle_update(
                {
                    "update_id": 3,
                    "callback_query": {
                        "id": "cb_p2",
                        "from": {"id": 42},
                        "data": "pl:1",
                        "message": {"chat": {"id": 42}, "message_id": 99},
                    },
                }
            )
            assert provider.chat_session.resolve_chat_player(provider, 42).player_id == long_id_2
            assert any(
                c.args[1] == 88 and "Kitchen Arc" in c.args[2]
                for c in edit_msg_mock.await_args_list
            )

            send_msg_mock.reset_mock()
            await provider._handle_update(
                {
                    "update_id": 4,
                    "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/transfer"},
                }
            )
            assert send_msg_mock.await_args is not None
            xfer_kb = send_msg_mock.await_args.kwargs["reply_markup"]["inline_keyboard"]
            assert xfer_kb[0][0]["callback_data"] == "xfer:0"
            assert len(xfer_kb[0][0]["callback_data"].encode()) <= 64

            edit_msg_mock.reset_mock()
            await provider._handle_update(
                {
                    "update_id": 5,
                    "callback_query": {
                        "id": "cb_x1",
                        "from": {"id": 42},
                        "data": "xfer:0",
                        "message": {"chat": {"id": 42}, "message_id": 100},
                    },
                }
            )
            assert provider.chat_session.resolve_chat_player(provider, 42).player_id == long_id_1
            assert any(
                c.args[1] == 88 and "Living Sonos" in c.args[2]
                for c in edit_msg_mock.await_args_list
            )
        finally:
            await provider.unload()
