"""Regression tests for v1.1.0 live-testing bug fixes."""

from __future__ import annotations

import asyncio
import json
import zlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web
from music_assistant_models.auth import Scope, UserRole
from music_assistant_models.enums import EventType, MediaType, PlaybackState, QueueOption
from music_assistant_models.errors import InvalidDataError

from provider import constants as provider_constants
from provider import setup as provider_setup
from provider.bot_api import TelegramAPIError, TelegramBotClient
from provider.chat import NOW_PLAYING_WIDGET_HTML
from provider.config import build_config_entries
from provider.connect_page import handle_connect_page_request
from provider.constants import (
    CONF_ALLOWED_USER_IDS,
    CONF_BOT_TOKEN,
    CONF_ENABLE_PARTY_MODE,
    CONF_ENABLE_WIDGETS,
    MA_PARTY_GUEST_USERNAME,
    PARTY_GUEST_USERNAME,
    WIDGET_MAX_HTML_BYTES,
)
from provider.party import PartyAccess

from .conftest import make_manifest, make_provider_config

PROVIDER_DIR = Path(provider_constants.__file__).resolve().parent


@pytest.mark.asyncio
async def test_bot_api_widget_uses_top_level_html_and_chat_data(aiohttp_client: Any) -> None:
    """``sendWidget`` and ``editMessageWidgetData`` use Bot API 10.4 top-level fields."""
    captured: list[tuple[str, dict[str, Any]]] = []

    async def handle_bot(request: web.Request) -> web.Response:
        method = request.match_info["method"]
        body = await request.json()
        captured.append((method, body))
        if method == "sendWidget":
            return web.json_response({"ok": True, "result": {"message_id": 101}})
        if method == "editMessageWidgetData":
            return web.json_response({"ok": True, "result": True})
        return web.json_response({"ok": False, "description": "Unexpected"}, status=400)

    app = web.Application()
    app.router.add_post("/bot{token}/{method}", handle_bot)
    client_session = await aiohttp_client(app)

    bot = TelegramBotClient(
        client_session.session, "SECRET", api_base=str(client_session.make_url(""))
    )
    widget = await bot.send_widget(42, "<div>hi</div>", data='{"state":"playing"}')
    assert widget["message_id"] == 101
    assert await bot.edit_message_widget_data(42, 101, '{"state":"paused"}') is True

    assert captured[0][0] == "sendWidget"
    send_body = captured[0][1]
    assert "widget" not in send_body
    assert send_body["chat_id"] == 42
    assert send_body["html"] == "<div>hi</div>"
    assert send_body["allow_queries"] is True
    assert send_body["chat_data"] == '{"state":"playing"}'

    assert captured[1][0] == "editMessageWidgetData"
    edit_body = captured[1][1]
    assert edit_body == {
        "chat_id": 42,
        "message_id": 101,
        "chat_data": '{"state":"paused"}',
    }


def test_widget_html_uses_bot_api_10_4_telegram_widget_api() -> None:
    """Widget HTML subscribes to ``chatDataChanged`` and invokes ``TelegramWidget.request``."""
    raw_bytes = NOW_PLAYING_WIDGET_HTML.encode("utf-8")
    compressed = zlib.compress(raw_bytes, level=9)
    assert len(raw_bytes) <= WIDGET_MAX_HTML_BYTES
    assert len(compressed) <= 4096
    assert "TelegramWidget.request" in NOW_PLAYING_WIDGET_HTML
    assert "chatDataChanged" in NOW_PLAYING_WIDGET_HTML
    assert "chatData" in NOW_PLAYING_WIDGET_HTML


@pytest.mark.asyncio
async def test_party_url_prefers_direct_https_origin_over_remote_access_url() -> None:
    """Direct HTTPS Mini App domain overrides ``app.music-assistant.io`` and LAN HTTP URLs."""
    ma_user = SimpleNamespace(user_id="u_ma", username=MA_PARTY_GUEST_USERNAME)
    auth = MagicMock()
    auth.get_user_by_username = AsyncMock(return_value=ma_user)
    auth.get_active_join_code = AsyncMock(return_value="MA9999")
    mass = MagicMock()
    party_plugin = SimpleNamespace(
        config=SimpleNamespace(get_value=lambda key, _default=False: key == "enable_guest_access"),
        get_party_url=AsyncMock(
            return_value="https://app.music-assistant.io/?remote_id=MA-TEST-1234&join=MA9999"
        ),
    )
    mass.get_provider = MagicMock(
        side_effect=lambda name: party_plugin if name == "party" else None
    )
    mass.webserver = SimpleNamespace(
        auth=auth,
        external_url=None,
        remote_access=SimpleNamespace(is_enabled=True, remote_id="MA-TEST-1234"),
        base_url="http://192.168.10.5:8095",
    )

    miniapp_url = "https://ma-dev.nevskiy.su/telegram/app"
    party = PartyAccess(
        mass,
        get_bot_username=lambda: "my_home_ma_bot",
        get_miniapp_url=lambda: miniapp_url,
        is_enabled=lambda: True,
    )

    direct_session = await party.create_session()
    assert direct_session["web_party_url"] == "https://ma-dev.nevskiy.su/?join=MA9999"
    assert direct_session["join_url"] == "https://ma-dev.nevskiy.su/telegram/app#join=MA9999"

    direct_status = await party.get_status()
    assert direct_status["web_party_url"] == "https://ma-dev.nevskiy.su/?join=MA9999"

    # Non-HTTPS LAN IP is also overridden by Direct HTTPS origin
    assert (
        party.resolve_web_party_url("LAN88", "http://192.168.10.5:8095/?join=LAN88")
        == "https://ma-dev.nevskiy.su/?join=LAN88"
    )

    miniapp_url = "https://trudenboy.github.io/ma-provider-telegram/app/#rid=MA-TEST-1234"
    remote_status = await party.get_status()
    assert (
        remote_status["web_party_url"]
        == "https://app.music-assistant.io/?remote_id=MA-TEST-1234&join=MA9999"
    )


@pytest.mark.asyncio
async def test_party_fallback_prefers_direct_https_origin_over_remote_access_url() -> None:
    """Standalone ``telegram_party_guest`` also prefers Direct HTTPS origin over Remote Access."""
    tg_user = SimpleNamespace(user_id="user_tg_guest", username=PARTY_GUEST_USERNAME)
    auth = MagicMock()
    auth.get_user_by_username = AsyncMock(return_value=tg_user)
    auth.get_active_join_code = AsyncMock(return_value="TG7777")

    mass = MagicMock()
    mass.get_provider = MagicMock(return_value=None)
    mass.webserver = SimpleNamespace(
        auth=auth,
        external_url=None,
        remote_access=SimpleNamespace(is_enabled=True, remote_id="MA-TEST-1234"),
        base_url="http://localhost:8095",
    )

    miniapp_url = "https://ma-dev.nevskiy.su/telegram/app"
    party = PartyAccess(
        mass,
        get_bot_username=lambda: "my_home_ma_bot",
        get_miniapp_url=lambda: miniapp_url,
        is_enabled=lambda: True,
    )

    direct_status = await party.get_status()
    assert direct_status["web_party_url"] == "https://ma-dev.nevskiy.su/?join=TG7777"

    miniapp_url = "https://trudenboy.github.io/ma-provider-telegram/app/#rid=MA-TEST-1234"
    remote_status = await party.get_status()
    assert (
        remote_status["web_party_url"]
        == "https://app.music-assistant.io/?remote_id=MA-TEST-1234&join=TG7777"
    )


@pytest.mark.asyncio
async def test_scoped_telegram_party_api_commands(mock_mass: MagicMock) -> None:
    """``telegram/party/*`` API commands enforce ``QUEUES_READ``, track-only, and active session."""
    unreg_mocks = [MagicMock(), MagicMock()]
    registrations: list[tuple[str, Any, Scope]] = []

    def _register_api(name: str, handler: Any, required_scope: Any = None) -> Any:
        registrations.append((name, handler, required_scope))
        return unreg_mocks[len(registrations) - 1]

    mock_mass.register_api_command = MagicMock(side_effect=_register_api)
    mock_mass.player_queues = MagicMock()
    mock_mass.player_queues.play_media = AsyncMock()
    mock_mass.player_queues.move_item = MagicMock()
    mock_mass.music = MagicMock()
    mock_mass.music.get_item_by_uri = AsyncMock(
        side_effect=lambda uri: SimpleNamespace(
            media_type=MediaType.ALBUM if "album" in uri else MediaType.TRACK
        )
    )

    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_ENABLE_PARTY_MODE: True,
            }
        ),
    )

    async def _idle_updates(**_kwargs: Any) -> list[dict[str, Any]]:
        await asyncio.sleep(0.05)
        return []

    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "party_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=_idle_updates),
        patch("provider.provider.TelegramBotClient.set_my_commands", new=AsyncMock()),
        patch("provider.provider.TelegramBotClient.set_chat_menu_button", new=AsyncMock()),
    ):
        await provider.handle_async_init()
        try:
            assert [(n, s) for n, _, s in registrations] == [
                ("telegram/party/add_to_queue", Scope.QUEUES_READ),
                ("telegram/party/boost_queue_item", Scope.QUEUES_READ),
            ]
            with patch.object(
                provider.party,
                "get_status",
                new=AsyncMock(return_value={"active": True, "code": "P123"}),
            ):
                res_add = await provider.party.add_to_queue("q1", "track://1", boost=False)
                assert res_add == {"success": True, "queue_id": "q1", "boost": False}
                mock_mass.player_queues.play_media.assert_awaited_once_with(
                    queue_id="q1", media="track://1", option=QueueOption.ADD
                )

                mock_mass.player_queues.play_media.reset_mock()
                res_boost_add = await provider.party.add_to_queue("q1", "track://2", boost=True)
                assert res_boost_add == {"success": True, "queue_id": "q1", "boost": True}
                mock_mass.player_queues.play_media.assert_awaited_once_with(
                    queue_id="q1", media="track://2", option=QueueOption.NEXT
                )

                with pytest.raises(InvalidDataError, match="Only tracks and radio"):
                    await provider.party.add_to_queue("q1", "album://1", boost=False)

                res_boost = await provider.party.boost_queue_item("q1", "qi_9")
                assert res_boost == {"success": True, "queue_id": "q1", "queue_item_id": "qi_9"}
                mock_mass.player_queues.move_item.assert_called_once_with("q1", "qi_9", pos_shift=0)

            with (
                patch.object(
                    provider.party,
                    "get_status",
                    new=AsyncMock(return_value={"active": False, "code": ""}),
                ),
                pytest.raises(InvalidDataError),
            ):
                await provider.party.add_to_queue("q1", "track://3")
        finally:
            await provider.unload()
            for u in unreg_mocks:
                u.assert_called_once()


@pytest.mark.asyncio
async def test_connect_page_requires_admin_scope_and_blocks_guest_users() -> None:
    """``manifest.json`` requires ``config.providers.write`` and Connect rejects non-admin roles."""
    manifest = json.loads((PROVIDER_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["page"]["scope"] == "config.providers.write"

    fake_provider = MagicMock()
    req = MagicMock()
    req.method = "POST"
    with patch(
        "provider.connect_page.get_current_user",
        return_value=SimpleNamespace(user_id="g1", role=UserRole.GUEST),
    ):
        resp = await handle_connect_page_request(fake_provider, req, "api/invite")
        assert resp.status == 403
        fake_provider.create_invite_link.assert_not_called()

    with patch(
        "provider.connect_page.get_current_user",
        return_value=SimpleNamespace(user_id="u1", role=UserRole.USER),
    ):
        resp_user = await handle_connect_page_request(fake_provider, req, "api/status")
        assert resp_user.status == 403


@pytest.mark.asyncio
async def test_widget_fallback_sends_and_updates_distinct_live_card(mock_mass: MagicMock) -> None:
    """When Telegram rejects ``sendWidget``, ``/widget`` sends a live auto-updating card."""
    callbacks: list[Any] = []

    def _subscribe(cb: Any, *_args: Any, **_kwargs: Any) -> Any:
        callbacks.append(cb)
        return lambda: callbacks.remove(cb) if cb in callbacks else None

    mock_mass.subscribe = _subscribe
    speaker = MagicMock(
        player_id="pl_w2",
        display_name="Studio",
        name="Studio",
        available=True,
        playback_state=PlaybackState.PLAYING,
        volume_level=45,
        current_media=MagicMock(title="Hysteria", artist="Muse"),
    )
    mock_mass.players.all_players.return_value = [speaker]
    queue = MagicMock(queue_id="pl_w2", elapsed_time=60, current_item=MagicMock(duration=180))
    mock_mass.player_queues = MagicMock(get=MagicMock(return_value=queue))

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

    send_msg_mock = AsyncMock(return_value={"message_id": 505})
    edit_msg_mock = AsyncMock(return_value=True)
    send_widget_mock = AsyncMock(
        side_effect=TelegramAPIError(
            "sendWidget", 400, "Bad Request: INPUT_MEDIA_WIDGET_NOT_ALLOWED"
        )
    )

    async def _idle_updates(**_kwargs: Any) -> list[dict[str, Any]]:
        await asyncio.sleep(0.05)
        return []

    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "w_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=_idle_updates),
        patch("provider.provider.TelegramBotClient.send_message", new=send_msg_mock),
        patch("provider.provider.TelegramBotClient.edit_message_text", new=edit_msg_mock),
        patch("provider.provider.TelegramBotClient.send_widget", new=send_widget_mock),
        patch("provider.provider.TelegramBotClient.set_my_commands", new=AsyncMock()),
        patch("provider.provider.TelegramBotClient.set_chat_menu_button", new=AsyncMock()),
    ):
        await provider.handle_async_init()
        provider.chat_session._debounce_seconds = 0.02
        try:
            await provider._handle_update(
                {
                    "update_id": 1,
                    "message": {"from": {"id": 42}, "chat": {"id": 42}, "text": "/widget"},
                }
            )
            send_msg_mock.assert_awaited_once()
            assert send_msg_mock.await_args is not None
            card_text = send_msg_mock.await_args.args[1]
            assert "Live Widget" in card_text
            assert "Hysteria — Muse" in card_text
            assert "🔘" in card_text
            assert provider.chat_session.is_live_message(42, 505) is True

            speaker.volume_level = 80
            speaker.current_media = MagicMock(title="Starlight", artist="Muse")
            callbacks[0](MagicMock(event=EventType.PLAYER_UPDATED, object_id="pl_w2"))
            await asyncio.sleep(0.05)

            edit_msg_mock.assert_awaited_once()
            assert edit_msg_mock.await_args is not None
            updated_text = edit_msg_mock.await_args.args[2]
            assert "Starlight — Muse" in updated_text
            assert "80%" in updated_text
        finally:
            await provider.unload()


@pytest.mark.asyncio
async def test_widgets_disabled_by_default_in_advanced_and_marked_experimental(
    mock_mass: MagicMock,
) -> None:
    """``enable_widgets`` defaults to False in ``advanced``, marked experimental, and omits /widget."""
    entries = {entry.key: entry for entry in build_config_entries()}
    widget_entry = entries[CONF_ENABLE_WIDGETS]
    assert widget_entry.default_value is False
    assert widget_entry.advanced is True
    assert widget_entry.category == "advanced"

    provider_dir = PROVIDER_DIR
    en_entry = json.loads((provider_dir / "strings.json").read_text(encoding="utf-8"))[
        "config_entries"
    ][CONF_ENABLE_WIDGETS]
    ru_entry = json.loads(
        (provider_dir / "translations" / "ru_RU.json").read_text(encoding="utf-8")
    )["config_entries"][CONF_ENABLE_WIDGETS]
    assert "experimental" in en_entry["label"].lower()
    assert "experimental" in en_entry["description"].lower()
    assert "эксперимент" in ru_entry["label"].lower()
    assert "эксперимент" in ru_entry["description"].lower()

    provider = await provider_setup(
        mock_mass,
        make_manifest(),
        make_provider_config(
            {
                CONF_BOT_TOKEN: "123:ABC",
                CONF_ALLOWED_USER_IDS: "42",
            }
        ),
    )

    async def _idle_updates(**_kwargs: Any) -> list[dict[str, Any]]:
        await asyncio.sleep(0.05)
        return []

    set_cmds_mock = AsyncMock(return_value=True)
    with (
        patch(
            "provider.provider.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "exp_bot"}),
        ),
        patch("provider.provider.TelegramBotClient.get_updates", side_effect=_idle_updates),
        patch("provider.provider.TelegramBotClient.set_my_commands", new=set_cmds_mock),
        patch("provider.provider.TelegramBotClient.set_chat_menu_button", new=AsyncMock()),
    ):
        await provider.handle_async_init()
        try:
            assert provider.is_widgets_enabled() is False
            cmds = [c["command"] for c in set_cmds_mock.await_args.args[0]]  # type: ignore[union-attr]
            assert "widget" not in cmds
            assert "transfer" in cmds

            set_cmds_mock.reset_mock()
            widget_entry.value = True
            provider.config.values[CONF_ENABLE_WIDGETS] = widget_entry
            await provider.sync_bot_profile()
            cmds_enabled = [c["command"] for c in set_cmds_mock.await_args.args[0]]  # type: ignore[union-attr]
            assert "widget" in cmds_enabled
        finally:
            await provider.unload()
