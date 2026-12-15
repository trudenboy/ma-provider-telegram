"""Tests for Party Mode guest access, join code exchange, and Connect page controls."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from music_assistant_models.auth import User, UserRole

from provider import setup as provider_setup
from provider.auth_bridge import TelegramAuthError, exchange_join_code_for_token
from provider.constants import (
    CONF_ALLOWED_USER_IDS,
    CONF_BOT_TOKEN,
    CONF_CONNECTION_MODE,
    CONF_ENABLE_PARTY_MODE,
    CONF_MINIAPP_URL,
    CONNECTION_MODE_DIRECT_HTTPS,
    HEADER_TELEGRAM_JOIN_CODE,
    PARTY_GUEST_USERNAME,
)

from .conftest import FakeWebserver, build_aiohttp_app, make_manifest, make_provider_config


async def _fake_get_updates(**_kwargs: Any) -> list[dict[str, Any]]:
    await asyncio.sleep(0.05)
    return []


def _configure_party_auth(mock_mass: MagicMock, *, active_code: str | None = "PARTY88") -> User:
    guest_user = User(
        user_id="guest_1",
        username=PARTY_GUEST_USERNAME,
        role=UserRole.GUEST,
        display_name="Telegram Party Guest",
        enabled=True,
    )
    auth = MagicMock()
    mock_mass.webserver.auth = auth
    auth.get_user_by_username = AsyncMock(return_value=guest_user)
    auth.create_user = AsyncMock(return_value=guest_user)
    auth.get_active_join_code = AsyncMock(return_value=active_code)
    auth.generate_join_code = AsyncMock(
        return_value=(active_code or "NEWCODE1", datetime.now(UTC) + timedelta(hours=8))
    )
    auth.get_join_code_expiry = AsyncMock(
        side_effect=lambda code, _user=None: (
            datetime.now(UTC) + timedelta(hours=8) if code == (active_code or "NEWCODE1") else None
        )
    )
    auth.revoke_join_codes = AsyncMock(return_value=1)
    auth.revoke_tokens_for_user = AsyncMock(return_value=2)
    auth.unlink_provider = AsyncMock(return_value=True)
    auth.exchange_join_code = AsyncMock(
        side_effect=lambda code: (
            {
                "success": True,
                "access_token": "guest_jwt_token",
                "user": {
                    "user_id": "guest_1",
                    "username": PARTY_GUEST_USERNAME,
                    "role": "guest",
                },
            }
            if code == (active_code or "NEWCODE1")
            else MagicMock(error="Invalid or expired join code")
        )
    )
    return guest_user


async def test_exchange_join_code_for_token(mock_mass: MagicMock) -> None:
    """``exchange_join_code_for_token`` exchanges valid codes and rejects empty/bad codes."""
    _configure_party_auth(mock_mass, active_code="JOIN123")

    res = await exchange_join_code_for_token(mock_mass, join_code="JOIN123")
    assert res["token"] == "guest_jwt_token"
    assert res["role"] == "guest"
    assert res["username"] == PARTY_GUEST_USERNAME

    with pytest.raises(TelegramAuthError) as empty_err:
        await exchange_join_code_for_token(mock_mass, join_code="   ")
    assert empty_err.value.status == 400

    with pytest.raises(TelegramAuthError) as bad_err:
        await exchange_join_code_for_token(mock_mass, join_code="WRONG")
    assert bad_err.value.status == 401


async def test_party_mode_disabled_is_fail_closed(
    mock_mass: MagicMock,
    fake_webserver: FakeWebserver,
    aiohttp_client: Any,
) -> None:
    """When ``enable_party_mode`` is false, HTTP join returns 403 and chat rejects party deep links."""
    _configure_party_auth(mock_mass, active_code="PARTY88")
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_ENABLE_PARTY_MODE: False,
            }
        ),
    )

    send_mock = AsyncMock(return_value={"message_id": 1})
    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "party_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=_fake_get_updates),
        patch("provider.provider.TelegramBotClient.send_message", new=send_mock),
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
            client = await aiohttp_client(build_aiohttp_app(fake_webserver))
            resp = await client.post("/telegram/party/join", json={"code": "PARTY88"})
            assert resp.status == 403

            # Authorized host asking /party gets disabled notice
            await provider._handle_update(
                {
                    "update_id": 1,
                    "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/party"},
                }
            )
            assert "disabled" in send_mock.await_args.args[1].lower()  # type: ignore[union-attr]

            # Unauthorized user trying /start party_PARTY88 is ignored
            send_mock.reset_mock()
            await provider._handle_update(
                {
                    "update_id": 2,
                    "message": {
                        "from": {"id": 999},
                        "chat": {"id": 999},
                        "text": "/start party_PARTY88",
                    },
                }
            )
            send_mock.assert_not_awaited()
        finally:
            await provider.unload()


async def test_party_mode_chat_http_and_connect_page(
    mock_mass: MagicMock,
    fake_webserver: FakeWebserver,
    aiohttp_client: Any,
) -> None:
    """Host creates/revokes party codes; guests launch Mini App and exchange codes for JWT."""
    _configure_party_auth(mock_mass, active_code="PARTY88")
    mock_mass.webserver.external_url = "https://ma.example.com"
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_ENABLE_PARTY_MODE: True,
                CONF_CONNECTION_MODE: CONNECTION_MODE_DIRECT_HTTPS,
                CONF_MINIAPP_URL: "https://ma.example.com/telegram/app",
            }
        ),
    )

    send_mock = AsyncMock(return_value={"message_id": 1})
    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "party_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=_fake_get_updates),
        patch("provider.provider.TelegramBotClient.send_message", new=send_mock),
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
            # Host starts party via /party
            await provider._handle_update(
                {
                    "update_id": 1,
                    "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/party"},
                }
            )
            assert send_mock.await_args is not None
            assert "PARTY88" in send_mock.await_args.args[1]
            assert "start=party_PARTY88" in send_mock.await_args.args[1]

            # Guest (not in allowed_user_ids) taps t.me/party_bot?start=party_PARTY88
            send_mock.reset_mock()
            await provider._handle_update(
                {
                    "update_id": 2,
                    "message": {
                        "from": {"id": 555},
                        "chat": {"id": 555},
                        "text": "/start party_PARTY88",
                    },
                }
            )
            assert 555 not in provider._allowed_user_ids
            assert send_mock.await_args is not None
            guest_url = send_mock.await_args.kwargs["reply_markup"]["inline_keyboard"][0][0][
                "web_app"
            ]["url"]
            assert guest_url == "https://ma.example.com/telegram/app#join=PARTY88"

            # HTTP POST /telegram/party/join works via header (WebRTC http_proxy) and JSON body
            client = await aiohttp_client(build_aiohttp_app(fake_webserver))
            hdr_resp = await client.post(
                "/telegram/party/join",
                headers={HEADER_TELEGRAM_JOIN_CODE: "PARTY88"},
            )
            assert hdr_resp.status == 200
            assert (await hdr_resp.json())["token"] == "guest_jwt_token"

            json_resp = await client.post("/telegram/party/join", json={"code": "PARTY88"})
            assert json_resp.status == 200
            assert (await json_resp.json())["role"] == "guest"

            bad_resp = await client.post("/telegram/party/join", json={"code": "BAD"})
            assert bad_resp.status == 401

            # Connect page API start + revoke
            async def _page_handler(request: web.Request) -> web.StreamResponse:
                resp: web.StreamResponse = await provider.handle_page_request(
                    request, request.match_info["tail"]
                )
                return resp

            page_app = web.Application()
            page_app.router.add_route("*", "/{tail:.*}", _page_handler)
            async with TestClient(TestServer(page_app)) as page_client:
                start_res = await (await page_client.post("/api/party/start", json={})).json()
                assert start_res["code"] == "PARTY88"
                revoke_res = await (await page_client.post("/api/party/revoke", json={})).json()
                assert revoke_res["codes_revoked"] == 1
                assert revoke_res["tokens_revoked"] == 2

            # Host stops party via /party stop
            await provider._handle_update(
                {
                    "update_id": 3,
                    "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/party stop"},
                }
            )
            assert "revoked" in send_mock.await_args.args[1].lower()
        finally:
            await provider.unload()
