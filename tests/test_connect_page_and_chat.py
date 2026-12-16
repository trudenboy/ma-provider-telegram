"""Tests for Stage C: ``Telegram Connect`` provider page, 1-click invites, and chat controls."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
from aiohttp import web
from aiohttp.test_utils import make_mocked_request
from music_assistant_models.enums import MediaType, PlaybackState, QueueOption

from provider import setup as provider_setup
from provider.constants import (
    CONF_ALLOWED_USER_IDS,
    CONF_BOT_TOKEN,
    CONF_CONNECTION_MODE,
    CONF_MINIAPP_URL,
    CONF_REMOTE_MINIAPP_URL,
    CONNECTION_MODE_AUTO,
    CONNECTION_MODE_DIRECT_HTTPS,
    CONNECTION_MODE_REMOTE_ACCESS,
    DEFAULT_HOSTED_MINIAPP_URL,
    diagnose_publish_ip,
    remove_allowed_user_id,
)

from .conftest import make_manifest, make_provider_config

if TYPE_CHECKING:
    from collections.abc import Iterator


async def _fake_get_updates(**_kwargs: Any) -> list[dict[str, Any]]:
    await asyncio.sleep(0.05)
    return []


def _configure_chat_mass(mock_mass: MagicMock) -> None:
    mock_mass.webserver.external_url = None
    mock_mass.webserver.remote_access = MagicMock(remote_id="MA-ABCD-1234", is_connected=True)
    mock_mass.streams = MagicMock(publish_ip="192.168.10.229")

    speaker = MagicMock()
    speaker.player_id = "pl_1"
    speaker.display_name = "Living Room"
    speaker.name = "Living Room"
    speaker.available = True
    speaker.playback_state = PlaybackState.PLAYING
    speaker.volume_level = 45
    speaker.current_media = MagicMock(title="Fuel", artist="Metallica")

    mock_mass.players.all_players.return_value = [speaker]
    mock_mass.players.cmd_play_pause = AsyncMock()
    mock_mass.players.cmd_next_track = AsyncMock()
    mock_mass.players.cmd_previous_track = AsyncMock()
    mock_mass.players.cmd_volume_up = AsyncMock()
    mock_mass.players.cmd_volume_down = AsyncMock()
    mock_mass.player_queues = MagicMock()
    mock_mass.player_queues.play_media = AsyncMock()
    track = MagicMock(uri="ym://track/1", name="Fuel", artists=[MagicMock(name="Metallica")])
    mock_mass.music = MagicMock()
    mock_mass.music.search = AsyncMock(return_value=MagicMock(tracks=[track]))


@contextmanager
def _patch_bot_io() -> Iterator[tuple[AsyncMock, AsyncMock, AsyncMock]]:
    send_mock = AsyncMock(return_value={"message_id": 10})
    edit_mock = AsyncMock(return_value=True)
    answer_cb_mock = AsyncMock(return_value=True)
    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "ma_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=_fake_get_updates),
        patch("provider.provider.TelegramBotClient.send_message", new=send_mock),
        patch("provider.provider.TelegramBotClient.edit_message_text", new=edit_mock),
        patch("provider.provider.TelegramBotClient.answer_callback_query", new=answer_cb_mock),
        patch(
            "provider.provider.TelegramBotClient.set_my_commands", new=AsyncMock(return_value=True)
        ),
        patch(
            "provider.provider.TelegramBotClient.set_chat_menu_button",
            new=AsyncMock(return_value=True),
        ),
    ):
        yield send_mock, edit_mock, answer_cb_mock


def test_diagnose_publish_ip_and_remove_user() -> None:
    """``diagnose_publish_ip`` flags Docker/loopback IPs and ``remove_allowed_user_id`` strips IDs."""
    assert diagnose_publish_ip(None)[0] is False
    assert diagnose_publish_ip("127.0.0.1")[0] is False
    ok_docker, msg_docker = diagnose_publish_ip("172.21.0.2")
    assert ok_docker is False
    assert "Docker" in msg_docker
    assert diagnose_publish_ip("192.168.10.229")[0] is True

    assert remove_allowed_user_id("10, 42, 99", 42) == "10, 99"
    assert remove_allowed_user_id("42", 42) == ""


async def test_connect_page_routes_diagnostics_and_invites(mock_mass: MagicMock) -> None:
    """``handle_page_request`` serves HTML, status, diagnostics, invite creation, and removal."""
    mock_mass.webserver.external_url = "https://ma.example.com"
    mock_mass.webserver.remote_access = MagicMock(remote_id="MA-1234-ABCD", is_connected=True)
    mock_mass.streams = MagicMock(publish_ip="172.21.0.2")

    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "42, 100",
                CONF_CONNECTION_MODE: CONNECTION_MODE_DIRECT_HTTPS,
                CONF_MINIAPP_URL: "https://ma.example.com/telegram/app",
            }
        ),
    )

    head_resp = MagicMock(status=200)
    head_ctx = MagicMock()
    head_ctx.__aenter__ = AsyncMock(return_value=head_resp)
    head_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_mass.http_session.head = MagicMock(return_value=head_ctx)

    async def _page_handler(request: web.Request) -> web.StreamResponse:
        resp: web.StreamResponse = await provider.handle_page_request(
            request, request.match_info["tail"]
        )
        return resp

    with _patch_bot_io():
        await provider.handle_async_init()
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", _page_handler)

        async with aiohttp.test_utils.TestClient(aiohttp.test_utils.TestServer(app)) as client:
            html_resp = await client.get("/")
            assert html_resp.status == 200
            assert "Telegram Connect" in await html_resp.text()

            status = await (await client.get("/api/status")).json()
            assert status["bot_username"] == "ma_bot"
            assert status["allowed_user_ids"] == [42, 100]

            diag = await (await client.post("/api/diagnostics", json={})).json()
            assert diag["ok"] is False
            stream_check = next(c for c in diag["checks"] if c["id"] == "streamserver")
            assert stream_check["status"] == "warn"
            assert "Docker" in stream_check["message"]

            inv = await (await client.post("/api/invite", json={})).json()
            assert inv["invite_url"].startswith("https://t.me/ma_bot?start=invite_")

            rem = await (await client.post("/api/users/remove", json={"user_id": 100})).json()
            assert rem["allowed_user_ids"] == [42]

            assert (await (await client.post("/api/sync-bot", json={})).json())["ok"] is True
            assert (await client.get("/api/invite")).status == 405
            assert (await client.get("/unknown")).status == 404

        req = make_mocked_request("GET", "/api/status")
        assert (await provider.handle_page_request(req, "api/status")).status == 200
        await provider.unload()


async def test_invite_onboarding_single_use(mock_mass: MagicMock) -> None:
    """Single-use ``invite_`` codes onboard one new user and reject replay attempts."""
    _configure_chat_mass(mock_mass)
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_CONNECTION_MODE: CONNECTION_MODE_AUTO,
                CONF_MINIAPP_URL: "",
                CONF_REMOTE_MINIAPP_URL: DEFAULT_HOSTED_MINIAPP_URL,
            }
        ),
    )

    with _patch_bot_io() as (send_mock, _, _):
        await provider.handle_async_init()
        invite_url, _ = provider.create_invite_link()
        invite_code = invite_url.split("?start=")[1]

        await provider._handle_update(
            {
                "update_id": 1,
                "message": {
                    "from": {"id": 777},
                    "chat": {"id": 777},
                    "text": f"/start {invite_code}",
                },
            }
        )
        assert 777 in provider._allowed_user_ids
        assert send_mock.await_args is not None
        assert send_mock.await_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["web_app"][
            "url"
        ].startswith("https://trudenboy.github.io/ma-provider-telegram/app/#rid=MA-ABCD-1234")

        await provider._handle_update(
            {
                "update_id": 2,
                "message": {
                    "from": {"id": 888},
                    "chat": {"id": 888},
                    "text": f"/start {invite_code}",
                },
            }
        )
        assert 888 not in provider._allowed_user_ids
        assert provider.get_status_snapshot()["connection_mode"] == CONNECTION_MODE_REMOTE_ACCESS
        await provider.unload()


async def test_chat_commands_and_callbacks(mock_mass: MagicMock) -> None:
    """Chat commands ``/players``, ``/now``, ``/search`` and inline callbacks control playback."""
    _configure_chat_mass(mock_mass)
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "777",
                CONF_CONNECTION_MODE: CONNECTION_MODE_AUTO,
                CONF_MINIAPP_URL: "",
            }
        ),
    )

    with _patch_bot_io() as (send_mock, _, answer_cb_mock):
        await provider.handle_async_init()

        await provider._handle_update(
            {
                "update_id": 1,
                "message": {"from": {"id": 777}, "chat": {"id": 777}, "text": "/players"},
            }
        )
        assert send_mock.await_args is not None
        assert (
            send_mock.await_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
            == "pl:0"
        )

        await provider._handle_update(
            {"update_id": 2, "message": {"from": {"id": 777}, "chat": {"id": 777}, "text": "/now"}}
        )
        assert "Fuel — Metallica" in send_mock.await_args.args[1]

        await provider._handle_update(
            {
                "update_id": 3,
                "message": {"from": {"id": 777}, "chat": {"id": 777}, "text": "/search Fuel"},
            }
        )
        mock_mass.music.search.assert_awaited_once_with(
            "Fuel", media_types=[MediaType.TRACK], limit=5
        )

        await provider._handle_update(
            {
                "update_id": 4,
                "callback_query": {
                    "id": "cb_ctl",
                    "from": {"id": 777},
                    "data": "ctl:play_pause",
                    "message": {"chat": {"id": 777}, "message_id": 10},
                },
            }
        )
        mock_mass.players.cmd_play_pause.assert_awaited_once_with("pl_1")
        answer_cb_mock.assert_awaited()

        await provider._handle_update(
            {
                "update_id": 5,
                "callback_query": {
                    "id": "cb_play",
                    "from": {"id": 777},
                    "data": "play:0",
                    "message": {"chat": {"id": 777}, "message_id": 11},
                },
            }
        )
        mock_mass.player_queues.play_media.assert_awaited_once_with(
            queue_id="pl_1", media="ym://track/1", option=QueueOption.PLAY
        )
        await provider.unload()
