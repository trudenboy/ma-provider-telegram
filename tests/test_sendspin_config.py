"""Tests for ``enable_sendspin`` config propagation and ``/telegram/sendspin.js`` asset."""

from __future__ import annotations

import asyncio
import re
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from provider import setup as provider_setup
from provider.constants import (
    CONF_ALLOWED_USER_IDS,
    CONF_BOT_TOKEN,
    CONF_ENABLE_SENDSPIN,
    CONF_MOUNT_PATH,
)

from .conftest import FakeWebserver, build_aiohttp_app, make_manifest, make_provider_config


async def _fake_get_updates(**_kwargs: Any) -> list[dict[str, Any]]:
    await asyncio.sleep(0.05)
    return []


async def test_sendspin_flag_and_asset_route(
    mock_mass: MagicMock,
    fake_webserver: FakeWebserver,
    aiohttp_client: Any,
) -> None:
    """``enable_sendspin`` propagates to health, status, HTML meta, and ``sendspin.js`` route."""
    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_MOUNT_PATH: "/telegram",
                CONF_ENABLE_SENDSPIN: False,
            }
        ),
    )

    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "sp_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=_fake_get_updates),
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
            assert provider.get_status_snapshot()["sendspin_enabled"] is False
            client = await aiohttp_client(build_aiohttp_app(fake_webserver))

            health = await (await client.get("/telegram/health")).json()
            assert health["sendspin_enabled"] is False

            html = await (await client.get("/telegram/app")).text()
            assert '<meta name="ma-sendspin-enabled" content="false"' in html
            assert re.search(r'<script\s+type="module"\s+src="\./app\.js\?v=[0-9a-f]{10}"', html)

            app_js = await (await client.get("/telegram/app.js")).text()
            assert re.search(r"\./sendspin\.js\?v=[0-9a-f]{10}", app_js)

            js_resp = await client.get("/telegram/sendspin.js")
            assert js_resp.status == 200
            assert "application/javascript" in js_resp.headers["Content-Type"]
            assert "MaSendspinPlayer" in await js_resp.text()
        finally:
            await provider.unload()
