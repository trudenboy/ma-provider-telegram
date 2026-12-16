"""Tests for ``TelegramProvider`` lifecycle, HTTP routes, and fail-closed updates."""

from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
from music_assistant_models.auth import User, UserRole
from music_assistant_models.errors import SetupFailedError

from provider import setup as provider_setup
from provider.auth_bridge import TelegramAuthError
from provider.bot_api import TelegramAPIError
from provider.constants import (
    CONF_ALLOWED_USER_IDS,
    CONF_BOT_TOKEN,
    CONF_CONNECTION_MODE,
    CONF_MINIAPP_URL,
    CONF_MOUNT_PATH,
    CONF_REMOTE_MINIAPP_URL,
    CONNECTION_MODE_AUTO,
    DEFAULT_HOSTED_MINIAPP_URL,
    HEADER_TELEGRAM_INIT_DATA,
    MINIAPP_DISPLAY_NAME,
    MINIAPP_USERNAME,
)

from .conftest import build_aiohttp_app, make_manifest, make_provider_config

if TYPE_CHECKING:
    from .conftest import FakeWebserver


async def test_setup_fails_without_token(mock_mass: MagicMock) -> None:
    """``handle_async_init`` raises ``SetupFailedError`` when bot token is empty."""
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config({CONF_BOT_TOKEN: ""}),
    )
    with pytest.raises(SetupFailedError, match="Bot Token is required"):
        await provider.handle_async_init()


async def test_setup_fails_on_invalid_allowlist(mock_mass: MagicMock) -> None:
    """``handle_async_init`` rejects malformed ``allowed_user_ids``."""
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config({CONF_BOT_TOKEN: "123:ABC", CONF_ALLOWED_USER_IDS: "not_a_number"}),
    )
    with pytest.raises(SetupFailedError, match="Invalid Telegram user ID"):
        await provider.handle_async_init()


async def test_setup_fails_when_get_me_errors(mock_mass: MagicMock) -> None:
    """``handle_async_init`` translates ``TelegramAPIError`` into ``SetupFailedError``."""
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config({CONF_BOT_TOKEN: "123:BAD"}),
    )
    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(side_effect=TelegramAPIError("getMe", 401, "Unauthorized")),
        ),
        pytest.raises(SetupFailedError, match="Unauthorized"),
    ):
        await provider.handle_async_init()


async def test_lifecycle_routes_and_fail_closed_updates(
    mock_mass: MagicMock,
    fake_webserver: FakeWebserver,
    aiohttp_client: Any,
) -> None:
    """Provider serves health/Mini App routes, enforces allowlist, and cleans up on unload."""
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_MOUNT_PATH: "/telegram",
                CONF_MINIAPP_URL: "https://ma.example.com/telegram/app",
            }
        ),
    )

    send_mock = AsyncMock(return_value={"message_id": 1})

    async def fake_get_updates(**_kwargs: Any) -> list[dict[str, Any]]:
        await asyncio.sleep(0.05)
        return []

    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "ma_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=fake_get_updates),
        patch("provider.provider.TelegramBotClient.send_message", new=send_mock),
        patch(
            "provider.provider.TelegramBotClient.set_my_commands",
            new=AsyncMock(return_value=True),
        ) as set_cmds_mock,
        patch(
            "provider.provider.TelegramBotClient.set_chat_menu_button",
            new=AsyncMock(return_value=True),
        ) as set_menu_mock,
    ):
        await provider.handle_async_init()
        assert len(fake_webserver.routes) == 1
        set_cmds_mock.assert_awaited_once()
        set_menu_mock.assert_awaited_once_with(
            menu_button={
                "type": "web_app",
                "text": "Music Assistant",
                "web_app": {"url": "https://ma.example.com/telegram/app"},
            }
        )

        client = await aiohttp_client(build_aiohttp_app(fake_webserver))
        health_resp = await client.get("/telegram/health")
        assert health_resp.status == 200
        health = await health_resp.json()
        assert health["status"] == "ok"
        assert health["bot_username"] == "ma_bot"
        assert health["allowlist_configured"] is True
        assert health["connection_mode"] == "direct_https"
        assert health["miniapp_configured"] is True

        app_resp = await client.get("/telegram/app")
        assert app_resp.status == 200
        assert app_resp.headers.get("Cache-Control") == "no-store"
        html = await app_resp.text()
        assert "./telegram-web-app.js" in html
        assert re.search(r"\./app\.css\?v=[0-9a-f]{10}", html)
        assert re.search(
            r'<script\s+type="module"\s+src="\./app\.js\?v=[0-9a-f]{10}"',
            html,
        )

        for redirect_path in ("/telegram", "/telegram/", "/telegram/app/"):
            redir_resp = await client.get(redirect_path, allow_redirects=False)
            assert redir_resp.status == 302
            assert redir_resp.headers["Location"] == "/telegram/app"

        missing_resp = await client.get("/telegram/unknown")
        assert missing_resp.status == 404

        # Unauthorized user is ignored (fail-closed)
        await provider._handle_update(
            {
                "update_id": 1,
                "message": {"from": {"id": 999}, "chat": {"id": 999}, "text": "/start"},
            }
        )
        send_mock.assert_not_awaited()

        # Authorized user gets /start with WebApp button and /status summary
        await provider._handle_update(
            {"update_id": 2, "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/start"}}
        )
        assert send_mock.await_count == 1
        assert send_mock.await_args is not None
        assert send_mock.await_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["web_app"][
            "url"
        ] == ("https://ma.example.com/telegram/app")

        await provider._handle_update(
            {"update_id": 3, "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/status"}}
        )
        assert send_mock.await_count == 2
        assert "Players: 0" in send_mock.await_args.args[1]

        await provider.unload()
        assert fake_webserver.routes == []


async def test_miniapp_sdk_proxy_and_methods(
    mock_mass: MagicMock,
    fake_webserver: FakeWebserver,
    aiohttp_client: Any,
) -> None:
    """Provider supports HEAD, rejects non-GET/HEAD, and proxies/shims telegram-web-app.js."""
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config({CONF_BOT_TOKEN: "123:ABC", CONF_MOUNT_PATH: "/telegram"}),
    )

    async def fake_get_updates(**_kwargs: Any) -> list[dict[str, Any]]:
        await asyncio.sleep(0.05)
        return []

    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "ma_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=fake_get_updates),
    ):
        await provider.handle_async_init()
        client = await aiohttp_client(build_aiohttp_app(fake_webserver))

        assert (await client.head("/telegram/app")).status == 200
        assert (await client.post("/telegram/health")).status == 405

        mock_mass.http_session.get.side_effect = aiohttp.ClientError("cdn unreachable")
        shim_resp = await client.get("/telegram/telegram-web-app.js")
        assert shim_resp.status == 200
        assert "application/javascript" in shim_resp.headers["Content-Type"]
        assert "web_app_ready" in await shim_resp.text()

        cdn_resp = MagicMock()
        cdn_resp.status = 200
        cdn_resp.text = AsyncMock(return_value="window.Telegram={WebApp:{version:'9.0'}};")
        cdn_ctx = MagicMock()
        cdn_ctx.__aenter__ = AsyncMock(return_value=cdn_resp)
        cdn_ctx.__aexit__ = AsyncMock(return_value=False)
        mock_mass.http_session.get.side_effect = None
        mock_mass.http_session.get.return_value = cdn_ctx

        sdk_resp = await client.get("/telegram/telegram-web-app.js")
        assert sdk_resp.status == 200
        assert "9.0" in await sdk_resp.text()

        await provider.unload()


async def test_miniapp_static_assets_and_auth_route(
    mock_mass: MagicMock,
    fake_webserver: FakeWebserver,
    aiohttp_client: Any,
) -> None:
    """Provider serves app.css/app.js and handles POST /telegram/auth."""
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_MOUNT_PATH: "/telegram",
            }
        ),
    )

    async def fake_get_updates(**_kwargs: Any) -> list[dict[str, Any]]:
        await asyncio.sleep(0.05)
        return []

    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "ma_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=fake_get_updates),
    ):
        await provider.handle_async_init()
        client = await aiohttp_client(build_aiohttp_app(fake_webserver))

        css_resp = await client.get("/telegram/app.css")
        assert css_resp.status == 200
        assert "text/css" in css_resp.headers["Content-Type"]
        assert css_resp.headers.get("Cache-Control") == "no-store"

        nested_css_resp = await client.get("/telegram/app/app.css")
        assert nested_css_resp.status == 200
        assert "text/css" in nested_css_resp.headers["Content-Type"]

        js_resp = await client.get("/telegram/app.js")
        assert js_resp.status == 200
        assert "application/javascript" in js_resp.headers["Content-Type"]
        assert js_resp.headers.get("Cache-Control") == "no-store"
        js_body = await js_resp.text()
        assert re.search(r"\./transport\.js\?v=[0-9a-f]{10}", js_body)
        assert re.search(r"\./sendspin\.js\?v=[0-9a-f]{10}", js_body)

        transport_resp = await client.get("/telegram/transport.js")
        assert transport_resp.status == 200
        assert "application/javascript" in transport_resp.headers["Content-Type"]
        assert re.search(r"\./webrtc\.js\?v=[0-9a-f]{10}", await transport_resp.text())

        webrtc_resp = await client.get("/telegram/webrtc.js")
        assert webrtc_resp.status == 200
        assert "application/javascript" in webrtc_resp.headers["Content-Type"]
        assert webrtc_resp.headers.get("Cache-Control") == "no-store"

        assert (await client.get("/telegram/auth")).status == 405
        assert (await client.post("/telegram/auth", data="not json")).status == 400
        assert (await client.post("/telegram/auth", json={})).status == 400

        with patch(
            "provider.provider.exchange_init_data_for_token",
            new=AsyncMock(return_value={"token": "jwt_ok", "username": "admin"}),
        ):
            ok_resp = await client.post("/telegram/auth", json={"init_data": "signed_payload"})
            assert ok_resp.status == 200
            assert (await ok_resp.json())["token"] == "jwt_ok"

            header_resp = await client.post(
                "/telegram/auth",
                headers={HEADER_TELEGRAM_INIT_DATA: "signed_via_header"},
            )
            assert header_resp.status == 200
            assert (await header_resp.json())["token"] == "jwt_ok"

        with patch(
            "provider.provider.exchange_init_data_for_token",
            new=AsyncMock(side_effect=TelegramAuthError(403, "Telegram user is not authorized")),
        ):
            denied_resp = await client.post("/telegram/auth", json={"init_data": "signed_payload"})
            assert denied_resp.status == 403
            assert "not authorized" in (await denied_resp.json())["error"]

        await provider.unload()


async def test_auto_mode_requires_explicit_remote_url_and_uses_opt_in(
    mock_mass: MagicMock,
    fake_webserver: FakeWebserver,
) -> None:
    """``auto`` mode avoids external GitHub Pages without opt-in and uses WebRTC once confirmed."""
    fake_webserver.external_url = None
    fake_webserver.remote_access = MagicMock(remote_id="MA-9876-ZYXW", is_connected=True)
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_CONNECTION_MODE: CONNECTION_MODE_AUTO,
                CONF_MINIAPP_URL: "",
                CONF_REMOTE_MINIAPP_URL: "",
            }
        ),
    )
    send_mock = AsyncMock(return_value={"message_id": 1})

    async def fake_get_updates(**_kwargs: Any) -> list[dict[str, Any]]:
        await asyncio.sleep(0.05)
        return []

    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "ma_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=fake_get_updates),
        patch("provider.provider.TelegramBotClient.send_message", new=send_mock),
        patch(
            "provider.provider.TelegramBotClient.set_my_commands",
            new=AsyncMock(return_value=True),
        ),
        patch(
            "provider.provider.TelegramBotClient.set_chat_menu_button",
            new=AsyncMock(return_value=True),
        ) as set_menu_mock,
    ):
        await provider.handle_async_init()
        set_menu_mock.assert_awaited_once_with(menu_button={"type": "commands"})

        # After user explicitly sets remote_miniapp_url, auto mode uses WebRTC Remote Access.
        provider.config.values[CONF_REMOTE_MINIAPP_URL].value = DEFAULT_HOSTED_MINIAPP_URL
        set_menu_mock.reset_mock()
        await provider.sync_bot_profile()
        set_menu_mock.assert_awaited_once_with(
            menu_button={
                "type": "web_app",
                "text": "Music Assistant",
                "web_app": {
                    "url": "https://trudenboy.github.io/ma-provider-telegram/app/#rid=MA-9876-ZYXW&mount=/telegram"
                },
            }
        )
        await provider._handle_update(
            {"update_id": 1, "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/start"}}
        )
        assert send_mock.await_args is not None
        assert (
            send_mock.await_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"]
            == "https://trudenboy.github.io/ma-provider-telegram/app/#rid=MA-9876-ZYXW&mount=/telegram"
        )
        await provider.unload()


async def test_handle_async_init_provisions_miniapp_user(
    mock_mass: MagicMock,
    fake_webserver: FakeWebserver,
) -> None:
    """``handle_async_init`` proactively provisions ``telegram_miniapp`` via ``webserver.auth``."""
    miniapp_user = User(
        user_id="u_tg_app",
        username=MINIAPP_USERNAME,
        role=UserRole.USER,
        enabled=True,
        display_name=MINIAPP_DISPLAY_NAME,
    )
    fake_webserver.auth = MagicMock()
    fake_webserver.auth.get_user_by_username = AsyncMock(return_value=None)
    fake_webserver.auth.create_user = AsyncMock(return_value=miniapp_user)

    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config({CONF_BOT_TOKEN: "123:ABC", CONF_ALLOWED_USER_IDS: "42"}),
    )

    async def fake_get_updates(**_kwargs: Any) -> list[dict[str, Any]]:
        await asyncio.sleep(0.05)
        return []

    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "ma_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=fake_get_updates),
        patch(
            "provider.provider.TelegramBotClient.set_my_commands",
            new=AsyncMock(return_value=True),
        ),
        patch(
            "provider.provider.TelegramBotClient.set_chat_menu_button",
            new=AsyncMock(return_value=True),
        ),
    ):
        await provider.handle_async_init()
        fake_webserver.auth.get_user_by_username.assert_awaited_once_with(
            MINIAPP_USERNAME,
            include_disabled=True,
        )
        fake_webserver.auth.create_user.assert_awaited_once_with(
            username=MINIAPP_USERNAME,
            role=UserRole.USER,
            display_name=MINIAPP_DISPLAY_NAME,
        )
        await provider.unload()
