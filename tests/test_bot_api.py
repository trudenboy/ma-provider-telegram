"""Tests for Telegram Bot API client, initData HMAC validation, and helpers."""

from __future__ import annotations

import hashlib
import hmac
from typing import Any
from urllib.parse import urlencode

import pytest
from aiohttp import web

from provider.bot_api import (
    TelegramAPIError,
    TelegramBotClient,
    validate_webapp_init_data,
)
from provider.constants import (
    CONNECTION_MODE_BOT_ONLY,
    CONNECTION_MODE_DIRECT_HTTPS,
    CONNECTION_MODE_REMOTE_ACCESS,
    is_direct_https_url,
    merge_allowed_user_ids,
    normalize_mount_path,
    parse_allowed_user_ids,
    resolve_miniapp_url,
)


def _sign_init_data(fields: dict[str, str], bot_token: str) -> str:
    data_check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    sig = hmac.new(secret, data_check.encode("utf-8"), hashlib.sha256).hexdigest()
    return urlencode({**fields, "hash": sig})


def test_normalize_mount_path() -> None:
    """Mount paths are normalized with a single leading slash and no trailing slash."""
    assert normalize_mount_path("") == "/telegram"
    assert normalize_mount_path("/") == "/telegram"
    assert normalize_mount_path("tg//app/") == "/tg/app"
    assert normalize_mount_path("/custom/") == "/custom"


def test_parse_allowed_user_ids() -> None:
    """Allowlist parser accepts comma/whitespace separation and rejects bad tokens."""
    assert parse_allowed_user_ids("") == frozenset()
    assert parse_allowed_user_ids("123, 456\n789") == frozenset({123, 456, 789})
    with pytest.raises(ValueError, match="Invalid Telegram user ID"):
        parse_allowed_user_ids("123, alice")
    with pytest.raises(ValueError, match="positive"):
        parse_allowed_user_ids("0")


def test_merge_allowed_user_ids_and_direct_url_helpers() -> None:
    """``merge_allowed_user_ids`` and URL/mode resolution behave deterministically."""
    assert merge_allowed_user_ids("", 42) == "42"
    assert merge_allowed_user_ids("100, 42", 7) == "7, 42, 100"
    with pytest.raises(ValueError, match="positive"):
        merge_allowed_user_ids("", 0)

    assert is_direct_https_url("https://ma.example.com/telegram/app") is True
    assert is_direct_https_url("http://192.168.1.10:8095/telegram/app") is False
    assert is_direct_https_url("https://ha.example.com/api/hassio_ingress/abc/app") is False

    assert resolve_miniapp_url(
        connection_mode="auto",
        explicit_url="",
        external_url="https://ma.example.com",
        mount_path="/telegram",
        remote_id="MA-1234-ABCD",
        remote_connected=True,
    ) == (CONNECTION_MODE_DIRECT_HTTPS, "https://ma.example.com/telegram/app")

    assert resolve_miniapp_url(
        connection_mode="auto",
        explicit_url="",
        external_url="https://ha.example.com/api/hassio_ingress/xyz",
        mount_path="/telegram",
        remote_id="MA-1234-ABCD",
        remote_connected=True,
    ) == (CONNECTION_MODE_BOT_ONLY, "")

    assert resolve_miniapp_url(
        connection_mode="auto",
        explicit_url="",
        external_url="https://ha.example.com/api/hassio_ingress/xyz",
        mount_path="/telegram",
        remote_id="MA-1234-ABCD",
        remote_connected=True,
        hosted_app_url="https://custom.example.com/app/",
    ) == (
        CONNECTION_MODE_REMOTE_ACCESS,
        "https://custom.example.com/app/#rid=MA-1234-ABCD&mount=/telegram",
    )

    assert resolve_miniapp_url(
        connection_mode="auto",
        explicit_url="",
        external_url=None,
        mount_path="/telegram",
        remote_id="MA-1234-ABCD",
        remote_connected=False,
    ) == (CONNECTION_MODE_BOT_ONLY, "")

    assert resolve_miniapp_url(
        connection_mode=CONNECTION_MODE_BOT_ONLY,
        explicit_url="https://ma.example.com/telegram/app",
        external_url="https://ma.example.com",
        mount_path="/telegram",
        remote_id="MA-1234-ABCD",
        remote_connected=True,
    ) == (CONNECTION_MODE_BOT_ONLY, "")


def test_validate_webapp_init_data_valid_and_failures() -> None:
    """``validate_webapp_init_data`` verifies signature and rejects tampering/expiry."""
    token = "123456:TEST_TOKEN"
    fields = {"auth_date": "1000", "query_id": "AAE", "user": '{"id":42}'}
    signed = _sign_init_data(fields, token)

    parsed = validate_webapp_init_data(signed, token, max_age_seconds=60, now=1030)
    assert parsed == fields

    with pytest.raises(ValueError, match="Invalid init_data HMAC signature"):
        validate_webapp_init_data(signed, "wrong:token", max_age_seconds=60, now=1030)

    with pytest.raises(ValueError, match="Expired init_data auth_date"):
        validate_webapp_init_data(signed, token, max_age_seconds=60, now=1100)

    with pytest.raises(ValueError, match="Missing hash"):
        validate_webapp_init_data("auth_date=1000", token, now=1010)


async def test_telegram_bot_client_calls_and_errors(aiohttp_client: Any) -> None:
    """``TelegramBotClient`` calls Bot API methods and surfaces ``TelegramAPIError``."""
    recorded: list[tuple[str, dict[str, Any]]] = []

    async def handle_bot(request: web.Request) -> web.Response:
        method = request.match_info["method"]
        payload = await request.json()
        recorded.append((method, payload))
        if method == "getMe":
            return web.json_response({"ok": True, "result": {"id": 1, "username": "ma_test_bot"}})
        if method == "getUpdates":
            return web.json_response({"ok": True, "result": [{"update_id": 10}]})
        if method == "sendMessage":
            if payload.get("text") == "fail":
                return web.json_response(
                    {"ok": False, "error_code": 400, "description": "Bad Request"},
                    status=400,
                )
            return web.json_response({"ok": True, "result": {"message_id": 99}})
        if method == "sendWidget":
            return web.json_response({"ok": True, "result": {"message_id": 100}})
        if method == "editMessageWidgetData":
            return web.json_response({"ok": True, "result": True})
        if method == "answerWidgetQuery":
            return web.json_response({"ok": True, "result": True})
        if method in {"answerCallbackQuery", "setMyCommands", "setChatMenuButton"}:
            return web.json_response({"ok": True, "result": True})
        return web.json_response(
            {"ok": False, "error_code": 400, "description": "Bad Request"},
            status=400,
        )

    app = web.Application()
    app.router.add_post("/bot{token}/{method}", handle_bot)
    client_session = await aiohttp_client(app)

    bot = TelegramBotClient(
        client_session.session, "SECRET", api_base=str(client_session.make_url(""))
    )
    me = await bot.get_me()
    assert me["username"] == "ma_test_bot"

    updates = await bot.get_updates(offset=5, timeout=10, allowed_updates=("message",))
    assert updates == [{"update_id": 10}]

    msg = await bot.send_message(42, "hello")
    assert msg["message_id"] == 99

    widget = await bot.send_widget(42, "<b>np</b>", data='{"state":"playing"}')
    assert widget["message_id"] == 100

    assert await bot.edit_message_widget_data(42, 100, '{"state":"paused"}') is True
    assert await bot.answer_widget_query("wq1", text="Paused") is True
    assert await bot.answer_callback_query("cb1", text="OK") is True
    assert await bot.set_my_commands([{"command": "start", "description": "Open"}]) is True
    assert (
        await bot.set_chat_menu_button(
            menu_button={
                "type": "web_app",
                "text": "Music Assistant",
                "web_app": {"url": "https://ma.example.com/telegram/app"},
            }
        )
        is True
    )

    with pytest.raises(TelegramAPIError, match="Bad Request"):
        await bot.send_message(42, "fail")


def test_validate_webapp_init_data_edge_cases() -> None:
    """``validate_webapp_init_data`` rejects empty inputs, bad encoding, and non-numeric auth_date."""
    with pytest.raises(ValueError, match="required"):
        validate_webapp_init_data("", "token")
    with pytest.raises(ValueError, match="Empty init_data"):
        validate_webapp_init_data("&&&", "token")
    with pytest.raises(ValueError, match="Missing or invalid auth_date"):
        validate_webapp_init_data("hash=abc&auth_date=not_int", "token")


async def test_telegram_bot_client_edge_responses(aiohttp_client: Any) -> None:
    """``TelegramBotClient`` handles ``edit_message_text``, ``chat_id`` menus, and bad JSON."""

    async def handle_bot(request: web.Request) -> web.Response:
        method = request.match_info["method"]
        payload = await request.json()
        if method == "editMessageText":
            if payload.get("text") == "dict":
                return web.json_response({"ok": True, "result": {"message_id": 55}})
            if payload.get("text") == "scalar":
                return web.json_response({"ok": True, "result": "ok"})
            return web.json_response({"ok": True, "result": True})
        if method == "setChatMenuButton":
            assert payload.get("chat_id") == 42
            return web.json_response({"ok": True, "result": True})
        if method == "getMe":
            return web.json_response({"ok": True, "result": ["not-a-dict"]})
        if method == "getUpdates":
            return web.json_response({"ok": True, "result": {"not": "list"}})
        if method == "sendMessage":
            return web.json_response({"ok": True, "result": "bad"})
        if method == "sendWidget":
            return web.json_response({"ok": True, "result": 123})
        return web.Response(text="<html>not json</html>", status=502, content_type="text/html")

    app = web.Application()
    app.router.add_post("/bot{token}/{method}", handle_bot)
    client_session = await aiohttp_client(app)
    bot = TelegramBotClient(
        client_session.session, "SECRET", api_base=str(client_session.make_url(""))
    )

    assert await bot.edit_message_text(42, 55, "bool", reply_markup={"inline_keyboard": []}) is True
    assert await bot.edit_message_text(42, 55, "dict") == {"message_id": 55}
    assert await bot.edit_message_text(42, 55, "scalar") is True
    assert await bot.set_chat_menu_button(menu_button={"type": "commands"}, chat_id=42) is True

    with pytest.raises(TelegramAPIError, match="Unexpected response type"):
        await bot.get_me()
    with pytest.raises(TelegramAPIError, match="Unexpected response type"):
        await bot.get_updates()
    with pytest.raises(TelegramAPIError, match="Unexpected response type"):
        await bot.send_message(42, "hello")
    with pytest.raises(TelegramAPIError, match="Unexpected response type"):
        await bot.send_widget(42, "<b>hi</b>")
    with pytest.raises(TelegramAPIError, match="Invalid JSON response"):
        await bot.answer_callback_query("cb_bad")
