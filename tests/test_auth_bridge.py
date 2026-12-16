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
from music_assistant_models.errors import InvalidDataError

from provider.auth_bridge import (
    TelegramAuthError,
    ensure_miniapp_user_provisioned,
    exchange_init_data_for_token,
)
from provider.constants import MINIAPP_DISPLAY_NAME, MINIAPP_USERNAME

if TYPE_CHECKING:
    from .conftest import FakeWebserver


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


async def test_exchange_init_data_creates_non_admin_user_and_revokes_legacy_admin(
    fake_webserver: FakeWebserver,
) -> None:
    """First exchange provisions ``telegram_miniapp`` (``USER`` role) and revokes legacy admin JWT."""
    bot_token = "123456:BOT_SECRET"
    init_data = _sign_init_data(42, bot_token)

    admin = _make_user("u_admin", "admin", UserRole.ADMIN)
    miniapp_user = _make_user("u_tg_app", MINIAPP_USERNAME, UserRole.USER)
    legacy_admin_tok = AuthToken(
        token_id="tok_admin_old",
        user_id="u_admin",
        token_hash="",
        name="Telegram Mini App (42)",
    )
    unrelated_tok = AuthToken(
        token_id="tok_other",
        user_id="u_admin",
        token_hash="",
        name="Desktop Browser",
    )

    mass = MagicMock()
    mass.webserver = fake_webserver
    mass.webserver.auth = MagicMock()
    mass.webserver.auth.get_user_by_username = AsyncMock(return_value=None)
    mass.webserver.auth.create_user = AsyncMock(return_value=miniapp_user)
    mass.webserver.auth.list_users = AsyncMock(return_value=[admin, miniapp_user])
    mass.webserver.auth.get_user_tokens = AsyncMock(
        side_effect=[[], [legacy_admin_tok, unrelated_tok]]
    )
    mass.webserver.auth.revoke_token = AsyncMock()
    mass.webserver.auth.create_token = AsyncMock(return_value="jwt_user_token")

    result = await exchange_init_data_for_token(
        mass,
        init_data=init_data,
        bot_token=bot_token,
        allowed_user_ids=frozenset({42}),
    )

    assert result["token"] == "jwt_user_token"
    assert result["username"] == MINIAPP_USERNAME
    assert result["role"] == UserRole.USER.value
    assert result["telegram_user_id"] == 42
    assert result["ws_path"] == "/ws"
    mass.webserver.auth.create_user.assert_awaited_once_with(
        username=MINIAPP_USERNAME,
        role=UserRole.USER,
        display_name=MINIAPP_DISPLAY_NAME,
    )
    mass.webserver.auth.revoke_token.assert_awaited_once_with("tok_admin_old")
    mass.webserver.auth.create_token.assert_awaited_once_with(
        miniapp_user,
        name="Telegram Mini App (42)",
        is_long_lived=False,
    )


async def test_exchange_init_data_reuses_existing_user_and_revokes_stale(
    fake_webserver: FakeWebserver,
) -> None:
    """Subsequent exchanges reuse ``telegram_miniapp`` and revoke prior Mini App tokens."""
    bot_token = "123456:BOT_SECRET"
    init_data = _sign_init_data(42, bot_token)

    miniapp_user = _make_user("u_tg_app", MINIAPP_USERNAME, UserRole.USER)
    stale = AuthToken(
        token_id="tok_old",
        user_id="u_tg_app",
        token_hash="",
        name="Telegram Mini App (42)",
    )

    mass = MagicMock()
    mass.webserver = fake_webserver
    mass.webserver.auth = MagicMock()
    mass.webserver.auth.get_user_by_username = AsyncMock(return_value=miniapp_user)
    mass.webserver.auth.create_user = AsyncMock()
    mass.webserver.auth.list_users = AsyncMock(return_value=[miniapp_user])
    mass.webserver.auth.get_user_tokens = AsyncMock(return_value=[stale])
    mass.webserver.auth.revoke_token = AsyncMock()
    mass.webserver.auth.create_token = AsyncMock(return_value="jwt_new_token")

    result = await exchange_init_data_for_token(
        mass,
        init_data=init_data,
        bot_token=bot_token,
        allowed_user_ids=frozenset({42}),
    )

    assert result["token"] == "jwt_new_token"
    assert result["role"] == UserRole.USER.value
    mass.webserver.auth.create_user.assert_not_awaited()
    mass.webserver.auth.revoke_token.assert_awaited_once_with("tok_old")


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


async def test_exchange_init_data_rejects_disabled_or_admin_miniapp_user(
    mock_mass: MagicMock,
) -> None:
    """Disabled or elevated ADMIN ``telegram_miniapp`` accounts are blocked with HTTP 403."""
    bot_token = "123456:BOT_SECRET"
    init_data = _sign_init_data(42, bot_token)

    mock_mass.webserver.auth = MagicMock()
    mock_mass.webserver.auth.get_user_by_username = AsyncMock(
        return_value=_make_user("u_1", MINIAPP_USERNAME, UserRole.USER, enabled=False)
    )
    with pytest.raises(TelegramAuthError) as disabled_exc:
        await exchange_init_data_for_token(
            mock_mass,
            init_data=init_data,
            bot_token=bot_token,
            allowed_user_ids=frozenset({42}),
        )
    assert disabled_exc.value.status == 403

    mock_mass.webserver.auth.get_user_by_username = AsyncMock(
        return_value=_make_user("u_1", MINIAPP_USERNAME, UserRole.ADMIN, enabled=True)
    )
    with pytest.raises(TelegramAuthError) as admin_exc:
        await exchange_init_data_for_token(
            mock_mass,
            init_data=init_data,
            bot_token=bot_token,
            allowed_user_ids=frozenset({42}),
        )
    assert admin_exc.value.status == 403


async def test_ensure_miniapp_user_provisioned_creates_when_missing(
    fake_webserver: FakeWebserver,
) -> None:
    """``ensure_miniapp_user_provisioned`` creates ``telegram_miniapp`` with ``USER`` role."""
    created_user = _make_user("u_tg_app", MINIAPP_USERNAME, UserRole.USER)
    mass = MagicMock()
    mass.webserver = fake_webserver
    mass.webserver.auth = MagicMock()
    mass.webserver.auth.get_user_by_username = AsyncMock(return_value=None)
    mass.webserver.auth.create_user = AsyncMock(return_value=created_user)

    result = await ensure_miniapp_user_provisioned(mass)

    assert result == created_user
    mass.webserver.auth.get_user_by_username.assert_awaited_once_with(
        MINIAPP_USERNAME,
        include_disabled=True,
    )
    mass.webserver.auth.create_user.assert_awaited_once_with(
        username=MINIAPP_USERNAME,
        role=UserRole.USER,
        display_name=MINIAPP_DISPLAY_NAME,
    )


async def test_ensure_miniapp_user_provisioned_preserves_disabled_or_admin_user(
    fake_webserver: FakeWebserver,
) -> None:
    """Existing disabled or elevated accounts are returned without recreating or raising."""
    disabled_user = _make_user("u_tg_app", MINIAPP_USERNAME, UserRole.USER, enabled=False)
    admin_user = _make_user("u_tg_app", MINIAPP_USERNAME, UserRole.ADMIN, enabled=True)
    mass = MagicMock()
    mass.webserver = fake_webserver
    mass.webserver.auth = MagicMock()
    mass.webserver.auth.get_user_by_username = AsyncMock(side_effect=[disabled_user, admin_user])
    mass.webserver.auth.create_user = AsyncMock()

    assert await ensure_miniapp_user_provisioned(mass) == disabled_user
    assert await ensure_miniapp_user_provisioned(mass) == admin_user
    mass.webserver.auth.create_user.assert_not_awaited()


async def test_ensure_miniapp_user_provisioned_handles_create_error(
    fake_webserver: FakeWebserver,
) -> None:
    """Provisioning errors are caught and return ``None`` instead of failing init."""
    mass = MagicMock()
    mass.webserver = fake_webserver
    mass.webserver.auth = MagicMock()
    mass.webserver.auth.get_user_by_username = AsyncMock(return_value=None)
    mass.webserver.auth.create_user = AsyncMock(side_effect=InvalidDataError("cannot create user"))

    result = await ensure_miniapp_user_provisioned(mass)

    assert result is None
