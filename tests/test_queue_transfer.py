"""Tests for queue transfer in Telegram bot chat, inline callbacks, and HTML widgets."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from music_assistant_models.enums import PlaybackState
from music_assistant_models.errors import MusicAssistantError

from provider import setup as provider_setup
from provider.constants import CONF_ALLOWED_USER_IDS, CONF_BOT_TOKEN, CONF_ENABLE_WIDGETS

from .conftest import make_manifest, make_provider_config


async def _fake_get_updates(**_kwargs: Any) -> list[dict[str, Any]]:
    await asyncio.sleep(0.05)
    return []


def _configure_transfer_mass(mock_mass: MagicMock) -> None:
    living = MagicMock()
    living.player_id = "pl_living"
    living.display_name = "Living Room"
    living.name = "Living Room"
    living.available = True
    living.playback_state = PlaybackState.PLAYING
    living.volume_level = 45
    living.current_media = MagicMock(title="Time", artist="Pink Floyd")

    kitchen = MagicMock()
    kitchen.player_id = "pl_kitchen"
    kitchen.display_name = "Kitchen"
    kitchen.name = "Kitchen"
    kitchen.available = True
    kitchen.playback_state = PlaybackState.IDLE
    kitchen.volume_level = 30
    kitchen.current_media = None

    offline = MagicMock()
    offline.player_id = "pl_off"
    offline.display_name = "Garage"
    offline.name = "Garage"
    offline.available = False
    offline.playback_state = PlaybackState.IDLE

    mock_mass.players.all_players.return_value = [living, kitchen, offline]
    mock_mass.player_queues = MagicMock()
    mock_mass.player_queues.transfer_queue = AsyncMock()


async def test_bot_transfer_command_and_callbacks(mock_mass: MagicMock) -> None:
    """``/transfer``, ``xfer_menu``, ``xfer:<id>``, and widget ``ctl:transfer`` move queues."""
    _configure_transfer_mass(mock_mass)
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

    send_mock = AsyncMock(return_value={"message_id": 10})
    edit_mock = AsyncMock(return_value=True)
    answer_cb_mock = AsyncMock(return_value=True)
    answer_wq_mock = AsyncMock(return_value=True)

    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "xfer_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=_fake_get_updates),
        patch("provider.provider.TelegramBotClient.send_message", new=send_mock),
        patch("provider.provider.TelegramBotClient.edit_message_text", new=edit_mock),
        patch("provider.provider.TelegramBotClient.answer_callback_query", new=answer_cb_mock),
        patch("provider.provider.TelegramBotClient.answer_widget_query", new=answer_wq_mock),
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
            # Unauthorized /transfer is ignored
            await provider._handle_update(
                {
                    "update_id": 1,
                    "message": {"from": {"id": 999}, "chat": {"id": 999}, "text": "/transfer"},
                }
            )
            send_mock.assert_not_awaited()

            # /transfer lists only available target players excluding source (Living Room)
            await provider._handle_update(
                {
                    "update_id": 2,
                    "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/transfer"},
                }
            )
            assert send_mock.await_args is not None
            kb = send_mock.await_args.kwargs["reply_markup"]["inline_keyboard"]
            assert kb == [[{"text": "⇄ Kitchen", "callback_data": "xfer:0"}]]

            # /transfer Kitchen transfers directly and switches active player
            await provider._handle_update(
                {
                    "update_id": 3,
                    "message": {
                        "from": {"id": 42},
                        "chat": {"id": 42},
                        "text": "/transfer kitchen",
                    },
                }
            )
            mock_mass.player_queues.transfer_queue.assert_awaited_once_with(
                "pl_living", "pl_kitchen", auto_play=None
            )
            assert provider.chat_session.resolve_chat_player(provider, 42).player_id == "pl_kitchen"

            # Callback xfer_menu opens picker (excluding current Kitchen -> shows Living Room)
            send_mock.reset_mock()
            await provider._handle_update(
                {
                    "update_id": 4,
                    "callback_query": {
                        "id": "cb_menu",
                        "from": {"id": 42},
                        "data": "xfer_menu",
                        "message": {"chat": {"id": 42}, "message_id": 10},
                    },
                }
            )
            assert send_mock.await_args is not None
            kb2 = send_mock.await_args.kwargs["reply_markup"]["inline_keyboard"]
            assert kb2 == [[{"text": "⇄ Living Room", "callback_data": "xfer:0"}]]

            # Callback xfer:0 executes transfer and edits message
            mock_mass.player_queues.transfer_queue.reset_mock()
            await provider._handle_update(
                {
                    "update_id": 5,
                    "callback_query": {
                        "id": "cb_do",
                        "from": {"id": 42},
                        "data": "xfer:0",
                        "message": {"chat": {"id": 42}, "message_id": 10},
                    },
                }
            )
            mock_mass.player_queues.transfer_queue.assert_awaited_once_with(
                "pl_kitchen", "pl_living", auto_play=None
            )
            edit_mock.assert_awaited()
            assert answer_cb_mock.await_args is not None
            assert "Living Room" in answer_cb_mock.await_args.kwargs["text"]

            # Widget ctl:transfer opens target picker in chat and acknowledges widget query
            send_mock.reset_mock()
            await provider._handle_update(
                {
                    "update_id": 6,
                    "widget_query": {
                        "id": "wq_xfer",
                        "from": {"id": 42},
                        "data": "ctl:transfer",
                        "message": {"chat": {"id": 42}, "message_id": 22},
                    },
                }
            )
            send_mock.assert_awaited_once()
            answer_wq_mock.assert_awaited_once_with("wq_xfer", text="Select target player")

            # MusicAssistantError is caught and returned cleanly
            mock_mass.player_queues.transfer_queue.side_effect = MusicAssistantError(
                "Cannot transfer"
            )
            await provider._handle_update(
                {
                    "update_id": 7,
                    "callback_query": {
                        "id": "cb_err",
                        "from": {"id": 42},
                        "data": "xfer:pl_kitchen",
                        "message": {"chat": {"id": 42}, "message_id": 10},
                    },
                }
            )
            assert answer_cb_mock.await_args is not None
            assert "Error: Cannot transfer" in answer_cb_mock.await_args.kwargs["text"]
        finally:
            await provider.unload()


async def test_offline_player_rejected_on_resolve_and_transfer(mock_mass: MagicMock) -> None:
    """Offline players (including Sendspin) are skipped on resolution and rejected on transfer."""
    _configure_transfer_mass(mock_mass)
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config({CONF_BOT_TOKEN: "123:ABC", CONF_ALLOWED_USER_IDS: "42"}),
    )
    answer_cb_mock = AsyncMock(return_value=True)
    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "xfer_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=_fake_get_updates),
        patch("provider.provider.TelegramBotClient.answer_callback_query", new=answer_cb_mock),
        patch("provider.provider.TelegramBotClient.set_my_commands", new=AsyncMock()),
        patch("provider.provider.TelegramBotClient.set_chat_menu_button", new=AsyncMock()),
    ):
        await provider.handle_async_init()
        try:
            offline = mock_mass.players.all_players.return_value[2]
            provider.chat_session._record(42).player_id = offline.player_id
            resolved = provider.chat_session.resolve_chat_player(provider, 42)
            assert resolved is not None
            assert resolved.player_id == "pl_living"

            await provider._handle_update(
                {
                    "update_id": 8,
                    "callback_query": {
                        "id": "cb_offline",
                        "from": {"id": 42},
                        "data": f"xfer:{offline.player_id}",
                        "message": {"chat": {"id": 42}, "message_id": 10},
                    },
                }
            )
            mock_mass.player_queues.transfer_queue.assert_not_awaited()
            assert answer_cb_mock.await_args is not None
            assert "offline" in answer_cb_mock.await_args.kwargs["text"].lower()
        finally:
            await provider.unload()
