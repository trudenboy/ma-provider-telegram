"""Tests for ``provider/auth_bridge.py``."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlencode

import pytest
from music_assistant_models.auth import AuthToken, User, UserRole

from provider.auth_bridge import TelegramAuthError, exchange_init_data_for_token

if TYPE_CHECKING:
    from tests.conftest import FakeWebserver


def _sign_init_data(user_id: int, bot_token: str, *, auth_date: int | None = None) -> str:
    ts = str(int(time.time()) if auth_date is None else auth_date)
    fields = {
        "auth_date": ts,
        "query_id": "AAE_TEST",
        "user": json.dumps({"id": user_id, "first_name": "Test"}),
    }
    data_check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    sig = hmac.new(secret, data_check.encode("utf-8"), hashlib.sha256).hexdigest()
    return urlencode({**fields, "hash": sig})


def _make_user(
    user_id: str,
    username: str,
    role: UserRole,
    *,
    enabled: bool = True,
) -> User:
    return User(
        user_id=user_id,
        username=username,
        role=role,
        enabled=enabled,
        display_name=username.title(),
    )


async def test_exchange_init_data_mints_token_and_revokes_stale(
    fake_webserver: FakeWebserver,
) -> None:
    """Valid initData revokes prior Mini App tokens for that user and mints a fresh JWT."""
    bot_token = "123456:BOT_SECRET"
    init_data = _sign_init_data(42, bot_token)

    guest = _make_user("u_guest", "guest", UserRole.GUEST)
    admin = _make_user("u_admin", "admin", UserRole.ADMIN)
    stale = AuthToken(
        token_id="tok_old",
        user_id="u_admin",
        token_hash="",
        name="Telegram Mini App (42)",
    )
    other = AuthToken(
        token_id="tok_other",
        user_id="u_admin",
        token_hash="",
        name="Desktop Browser",
    )

    mass = MagicMock()
    mass.webserver = fake_webserver
    mass.webserver.auth = MagicMock()
    mass.webserver.auth.list_users = AsyncMock(return_value=[guest, admin])
    mass.webserver.auth.get_user_tokens = AsyncMock(return_value=[stale, other])
    mass.webserver.auth.revoke_token = AsyncMock()
    mass.webserver.auth.create_token = AsyncMock(return_value="jwt_new_token")

    result = await exchange_init_data_for_token(
        mass,
        init_data=init_data,
        bot_token=bot_token,
        allowed_user_ids=frozenset({42}),
    )

    assert result["token"] == "jwt_new_token"
    assert result["username"] == "admin"
    assert result["telegram_user_id"] == 42
    assert result["ws_path"] == "/ws"
    mass.webserver.auth.revoke_token.assert_awaited_once_with("tok_old")
    mass.webserver.auth.create_token.assert_awaited_once_with(
        admin,
        name="Telegram Mini App (42)",
        is_long_lived=False,
    )


async def test_exchange_init_data_rejects_unauthorized_user(mock_mass: MagicMock) -> None:
    """Allowlist is enforced fail-closed with HTTP 403."""
    bot_token = "123456:BOT_SECRET"
    init_data = _sign_init_data(999, bot_token)

    with pytest.raises(TelegramAuthError) as exc_info:
        await exchange_init_data_for_token(
            mock_mass,
            init_data=init_data,
            bot_token=bot_token,
            allowed_user_ids=frozenset({42}),
        )
    assert exc_info.value.status == 403


async def test_exchange_init_data_rejects_bad_signature(mock_mass: MagicMock) -> None:
    """Tampered or mismatched initData fails with HTTP 401."""
    init_data = _sign_init_data(42, "123456:OTHER_SECRET")

    with pytest.raises(TelegramAuthError) as exc_info:
        await exchange_init_data_for_token(
            mock_mass,
            init_data=init_data,
            bot_token="123456:BOT_SECRET",
            allowed_user_ids=frozenset({42}),
        )
    assert exc_info.value.status == 401


async def test_exchange_init_data_rejects_missing_user(mock_mass: MagicMock) -> None:
    """Signed initData without a user JSON payload fails with HTTP 400."""
    bot_token = "123456:BOT_SECRET"
    fields = {"auth_date": str(int(time.time())), "query_id": "AAE"}
    data_check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    sig = hmac.new(secret, data_check.encode("utf-8"), hashlib.sha256).hexdigest()
    init_data = urlencode({**fields, "hash": sig})

    with pytest.raises(TelegramAuthError) as exc_info:
        await exchange_init_data_for_token(
            mock_mass,
            init_data=init_data,
            bot_token=bot_token,
            allowed_user_ids=frozenset({42}),
        )
    assert exc_info.value.status == 400


async def test_exchange_init_data_requires_enabled_ma_user(mock_mass: MagicMock) -> None:
    """Missing enabled ADMIN/USER account fails with HTTP 503."""
    bot_token = "123456:BOT_SECRET"
    init_data = _sign_init_data(42, bot_token)
    disabled_admin = _make_user("u_1", "admin", UserRole.ADMIN, enabled=False)
    mock_mass.webserver.auth = MagicMock()
    mock_mass.webserver.auth.list_users = AsyncMock(return_value=[disabled_admin])

    with pytest.raises(TelegramAuthError) as exc_info:
        await exchange_init_data_for_token(
            mock_mass,
            init_data=init_data,
            bot_token=bot_token,
            allowed_user_ids=frozenset({42}),
        )
    assert exc_info.value.status == 503
