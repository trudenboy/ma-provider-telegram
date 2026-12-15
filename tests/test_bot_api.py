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
from provider.constants import normalize_mount_path, parse_allowed_user_ids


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

    with pytest.raises(TelegramAPIError, match="Bad Request"):
        await bot.send_message(42, "fail")  # type: ignore[unreachable]
