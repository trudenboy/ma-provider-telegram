"""Tests for Bot API 10.4 Now Playing HTML Widgets and event-driven updates."""

from __future__ import annotations

import asyncio
import json
import zlib
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from music_assistant_models.enums import EventType, PlaybackState

from provider import setup as provider_setup
from provider.bot_api import TelegramAPIError
from provider.constants import (
    CONF_ALLOWED_USER_IDS,
    CONF_BOT_TOKEN,
    CONF_ENABLE_WIDGETS,
    WIDGET_MAX_HTML_BYTES,
)
from provider.widgets import NOW_PLAYING_WIDGET_HTML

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
        provider._widget_manager._debounce_seconds = 0.02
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

            # Deleted/blocked widget (400/403) is evicted cleanly
            speaker.volume_level = 75
            edit_widget_mock.side_effect = TelegramAPIError(
                "editMessageWidgetData", 400, "Message to edit not found"
            )
            callbacks[0](MagicMock(event=EventType.PLAYER_UPDATED, object_id="pl_w1"))
            await asyncio.sleep(0.05)
            assert 42 not in provider._widget_manager._active_widgets
        finally:
            await provider.unload()
            assert callbacks == []
