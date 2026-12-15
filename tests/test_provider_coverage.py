"""Additional coverage tests for provider polling, diagnostics, chat controls, and connect page."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from music_assistant_models.enums import MediaType, PlaybackState, QueueOption
from music_assistant_models.errors import MusicAssistantError

from provider import setup as provider_setup
from provider.bot_api import TelegramAPIError
from provider.constants import (
    CONF_ALLOWED_USER_IDS,
    CONF_BOT_TOKEN,
    CONF_CONNECTION_MODE,
    CONF_MINIAPP_URL,
    CONNECTION_MODE_BOT_ONLY,
    CONNECTION_MODE_DIRECT_HTTPS,
    CONNECTION_MODE_REMOTE_ACCESS,
)

from .conftest import make_manifest, make_provider_config


def _setup_mock_players_and_music(mock_mass: MagicMock) -> None:
    player_idle = MagicMock()
    player_idle.player_id = "pl_idle"
    player_idle.display_name = "Kitchen"
    player_idle.name = "Kitchen"
    player_idle.available = True
    player_idle.playback_state = PlaybackState.IDLE
    player_idle.volume_level = 20
    player_idle.current_media = None

    player_active = MagicMock()
    player_active.player_id = "pl_active"
    player_active.display_name = "Studio"
    player_active.name = "Studio"
    player_active.available = True
    player_active.playback_state = PlaybackState.PLAYING
    player_active.volume_level = 60
    player_active.current_media = MagicMock(title="Orion", artist="Metallica")

    mock_mass.players.all_players.return_value = [player_idle, player_active]
    mock_mass.players.cmd_play_pause = AsyncMock()
    mock_mass.players.cmd_next_track = AsyncMock()
    mock_mass.players.cmd_previous_track = AsyncMock()
    mock_mass.players.cmd_volume_up = AsyncMock()
    mock_mass.players.cmd_volume_down = AsyncMock()
    mock_mass.player_queues = MagicMock()
    mock_mass.player_queues.play_media = AsyncMock()
    track = MagicMock(uri="lib://track/9", name="Orion", artists=[MagicMock(name="Metallica")])
    mock_mass.music = MagicMock()
    mock_mass.music.search = AsyncMock(return_value=MagicMock(tracks=[track]))


async def test_diagnostics_modes_and_probe_branches(mock_mass: MagicMock) -> None:
    """``run_diagnostics`` covers remote_access, bot_only, and direct HTTPS error branches."""
    mock_mass.webserver.external_url = None
    mock_mass.webserver.remote_access = MagicMock(remote_id="MA-1111-2222", is_connected=False)
    mock_mass.streams = MagicMock(publish_ip="192.168.1.50")

    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "",
                CONF_CONNECTION_MODE: CONNECTION_MODE_REMOTE_ACCESS,
                CONF_MINIAPP_URL: "",
            }
        ),
    )

    async def fake_get_updates(**_kwargs: Any) -> list[dict[str, Any]]:
        await asyncio.sleep(0.05)
        return []

    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "diag_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=fake_get_updates),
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
            diag_remote_off = await provider.run_diagnostics()
            assert diag_remote_off["ok"] is False
            assert any(
                c["id"] == "miniapp" and c["status"] == "warn" for c in diag_remote_off["checks"]
            )

            # Direct HTTPS probes: HTTP 500 & ClientError
            provider.config.values[CONF_CONNECTION_MODE].value = CONNECTION_MODE_DIRECT_HTTPS
            provider.config.values[CONF_MINIAPP_URL].value = "https://ma.example.com/telegram/app"

            bad_resp = MagicMock(status=503)
            bad_ctx = MagicMock()
            bad_ctx.__aenter__ = AsyncMock(return_value=bad_resp)
            bad_ctx.__aexit__ = AsyncMock(return_value=False)
            mock_mass.http_session.head = MagicMock(return_value=bad_ctx)
            diag_503 = await provider.run_diagnostics()
            assert any(
                c["id"] == "miniapp" and "HTTP 503" in c["message"] for c in diag_503["checks"]
            )

            mock_mass.http_session.head.side_effect = aiohttp.ClientError("tls failed")
            diag_err = await provider.run_diagnostics()
            assert any(
                c["id"] == "miniapp" and "Could not reach" in c["message"]
                for c in diag_err["checks"]
            )

            # Bot-only mode
            provider.config.values[CONF_CONNECTION_MODE].value = CONNECTION_MODE_BOT_ONLY
            diag_bot_only = await provider.run_diagnostics()
            assert any(
                c["id"] == "miniapp" and "bot-only" in c["message"] for c in diag_bot_only["checks"]
            )
        finally:
            await provider.unload()


async def test_polling_loop_recovery_and_chat_edge_cases(mock_mass: MagicMock) -> None:
    """Polling loop survives API errors and chat handlers cover all control/search actions."""
    _setup_mock_players_and_music(mock_mass)
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_CONNECTION_MODE: CONNECTION_MODE_BOT_ONLY,
            }
        ),
    )

    poll_calls = 0
    processed_event = asyncio.Event()
    orig_sleep = asyncio.sleep

    async def fast_sleep(_delay: float) -> None:
        await orig_sleep(0)

    async def flaky_get_updates(**_kwargs: Any) -> list[dict[str, Any]]:
        nonlocal poll_calls
        poll_calls += 1
        if poll_calls == 1:
            raise TelegramAPIError("getUpdates", 502, "Bad Gateway")
        if poll_calls == 2:
            return [
                {
                    "update_id": 100,
                    "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/invite"},
                },
                {
                    "update_id": 101,
                    "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/search"},
                },
            ]
        processed_event.set()
        await orig_sleep(0.05)
        return []

    send_mock = AsyncMock(return_value={"message_id": 10})
    edit_mock = AsyncMock(return_value=True)
    answer_mock = AsyncMock(return_value=True)

    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "loop_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=flaky_get_updates),
        patch("provider.provider.TelegramBotClient.send_message", new=send_mock),
        patch("provider.provider.TelegramBotClient.edit_message_text", new=edit_mock),
        patch("provider.provider.TelegramBotClient.answer_callback_query", new=answer_mock),
        patch(
            "provider.provider.TelegramBotClient.set_my_commands", new=AsyncMock(return_value=True)
        ),
        patch(
            "provider.provider.TelegramBotClient.set_chat_menu_button",
            new=AsyncMock(return_value=True),
        ),
        patch("provider.provider.asyncio.sleep", side_effect=fast_sleep),
    ):
        await provider.handle_async_init()
        try:
            await asyncio.wait_for(processed_event.wait(), timeout=2.0)

            # /invite and empty /search usage message were processed by the polling loop
            sent_texts = [call.args[1] for call in send_mock.await_args_list]
            assert any("https://t.me/loop_bot?start=invite_" in text for text in sent_texts)
            assert any("Usage: /search" in text for text in sent_texts)

            # Unauthorized callback is ignored
            await provider._handle_update(
                {
                    "update_id": 102,
                    "callback_query": {
                        "id": "unauth",
                        "from": {"id": 999},
                        "data": "ctl:next",
                        "message": {"chat": {"id": 999}, "message_id": 1},
                    },
                }
            )
            mock_mass.players.cmd_next_track.assert_not_awaited()

            # Select player and exercise all ctl actions
            await provider._handle_update(
                {
                    "update_id": 103,
                    "callback_query": {
                        "id": "sel",
                        "from": {"id": 42},
                        "data": "pl:pl_idle",
                        "message": {"chat": {"id": 42}, "message_id": 10},
                    },
                }
            )
            for action in ("prev", "next", "vol_down", "vol_up", "refresh"):
                await provider._handle_update(
                    {
                        "update_id": 104,
                        "callback_query": {
                            "id": f"cb_{action}",
                            "from": {"id": 42},
                            "data": f"ctl:{action}",
                            "message": {"chat": {"id": 42}, "message_id": 10},
                        },
                    }
                )
            mock_mass.players.cmd_previous_track.assert_awaited_once_with("pl_idle")
            mock_mass.players.cmd_next_track.assert_awaited_once_with("pl_idle")
            mock_mass.players.cmd_volume_down.assert_awaited_once_with("pl_idle")
            mock_mass.players.cmd_volume_up.assert_awaited_once_with("pl_idle")

            # Expired search cache returns graceful acknowledgement
            await provider._handle_update(
                {
                    "update_id": 105,
                    "callback_query": {
                        "id": "cb_expired",
                        "from": {"id": 42},
                        "data": "add:0",
                        "message": {"chat": {"id": 42}, "message_id": 10},
                    },
                }
            )
            assert answer_mock.await_args is not None
            assert "Search expired" in answer_mock.await_args.kwargs["text"]

            # Search + add:0 + MusicAssistantError handling
            await provider._handle_update(
                {
                    "update_id": 106,
                    "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/search Orion"},
                }
            )
            mock_mass.music.search.assert_awaited_with(
                "Orion", media_types=[MediaType.TRACK], limit=5
            )

            await provider._handle_update(
                {
                    "update_id": 107,
                    "callback_query": {
                        "id": "cb_add",
                        "from": {"id": 42},
                        "data": "add:0",
                        "message": {"chat": {"id": 42}, "message_id": 11},
                    },
                }
            )
            mock_mass.player_queues.play_media.assert_awaited_once_with(
                queue_id="pl_idle", media="lib://track/9", option=QueueOption.ADD
            )

            mock_mass.players.cmd_next_track.side_effect = MusicAssistantError("Player offline")
            await provider._handle_update(
                {
                    "update_id": 108,
                    "callback_query": {
                        "id": "cb_err",
                        "from": {"id": 42},
                        "data": "ctl:next",
                        "message": {"chat": {"id": 42}, "message_id": 10},
                    },
                }
            )
            assert answer_mock.await_args is not None
            assert "Error: Player offline" in answer_mock.await_args.kwargs["text"]
        finally:
            await provider.unload()


async def test_connect_page_error_and_method_guards(mock_mass: MagicMock) -> None:
    """``handle_page_request`` validates HTTP methods, JSON bodies, and bot readiness."""
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config({CONF_BOT_TOKEN: "123:ABC", CONF_ALLOWED_USER_IDS: "42"}),
    )

    async def _page_handler(request: web.Request) -> web.StreamResponse:
        resp: web.StreamResponse = await provider.handle_page_request(
            request, request.match_info["tail"]
        )
        return resp

    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", _page_handler)
    async with TestClient(TestServer(app)) as client:
        assert (await client.post("/index.html")).status == 405
        assert (await client.post("/api/status")).status == 405
        assert (await client.post("/api/invite", json={})).status == 400
        assert (await client.post("/api/users/remove", data="bad-json")).status == 400
        assert (await client.post("/api/users/remove", json={"user_id": True})).status == 400
        assert (await client.post("/api/users/remove", json={"user_id": 0})).status == 400
