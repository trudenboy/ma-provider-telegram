"""Tests for hybrid Party Mode integrating MA's party plugin with Telegram."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from provider.chat import TelegramChatHandler
from provider.connect_page import CONNECT_PAGE_HTML
from provider.constants import MA_PARTY_GUEST_USERNAME, PARTY_GUEST_USERNAME
from provider.party import PartyAccess, extract_join_code_from_url


def _make_user(username: str) -> SimpleNamespace:
    return SimpleNamespace(user_id=f"user_{username}", username=username)


def _configure_auth(
    *,
    users: dict[str, SimpleNamespace],
    active_codes: dict[str, str],
    valid_codes: dict[tuple[str, str], datetime],
    revoke_result: tuple[int, int] = (1, 1),
) -> MagicMock:
    auth = MagicMock()

    async def get_user_by_username(
        username: str,
        include_disabled: bool = False,  # noqa: ARG001
    ) -> SimpleNamespace | None:
        return users.get(username)

    async def get_active_join_code(user: SimpleNamespace) -> str | None:
        return active_codes.get(user.username)

    async def get_join_code_expiry(code: str, user: SimpleNamespace) -> datetime | None:
        return valid_codes.get((code, user.username))

    auth.get_user_by_username = AsyncMock(side_effect=get_user_by_username)
    auth.get_active_join_code = AsyncMock(side_effect=get_active_join_code)
    auth.get_join_code_expiry = AsyncMock(side_effect=get_join_code_expiry)
    auth.unlink_provider = AsyncMock(return_value=True)
    auth.revoke_result = revoke_result
    return auth


def test_extract_join_code_from_url() -> None:
    """extract_join_code_from_url extracts join codes from query strings cleanly."""
    assert extract_join_code_from_url("https://ma.example.com/party?join=ABC123") == "ABC123"
    assert extract_join_code_from_url("http://localhost:8095/?foo=1&join=XYZ789#view") == "XYZ789"
    assert extract_join_code_from_url("https://ma.example.com/party") == ""
    assert extract_join_code_from_url("") == ""


@pytest.mark.asyncio
async def test_create_party_session_reuses_ma_party_plugin() -> None:
    """When MA party plugin is active, create_session reuses its join code and URL."""
    mass = MagicMock()
    party_plugin = SimpleNamespace(
        get_party_url=AsyncMock(return_value="https://ma.example.com/party?join=MA9999")
    )
    mass.get_provider = MagicMock(
        side_effect=lambda name: party_plugin if name == "party" else None
    )
    party = PartyAccess(
        mass,
        get_bot_username=lambda: "my_ma_bot",
        get_miniapp_url=lambda: "https://tg.example.com/miniapp",
        is_enabled=lambda: True,
    )

    result = await party.create_session()

    assert result["active"] is True
    assert result["ma_party_active"] is True
    assert result["code"] == "MA9999"
    assert result["web_party_url"] == "https://ma.example.com/party?join=MA9999"
    assert result["join_url"] == "https://tg.example.com/miniapp#join=MA9999"
    assert result["telegram_start_url"] == "https://t.me/my_ma_bot?start=party_MA9999"


@pytest.mark.asyncio
async def test_get_party_status_is_strictly_readonly_and_reads_ma_party_guest() -> None:
    """get_status never calls get_party_url() and reads active party_guest join codes."""
    ma_user = _make_user(MA_PARTY_GUEST_USERNAME)
    auth = _configure_auth(
        users={MA_PARTY_GUEST_USERNAME: ma_user},
        active_codes={MA_PARTY_GUEST_USERNAME: "LIVE42"},
        valid_codes={},
    )
    mass = MagicMock()
    party_plugin = SimpleNamespace(
        config=SimpleNamespace(get_value=lambda key, _default=False: key == "enable_guest_access"),
        get_party_url=AsyncMock(return_value="https://ma.example.com/party?join=SHOULD_NOT_MINT"),
    )
    mass.get_provider = MagicMock(
        side_effect=lambda name: party_plugin if name == "party" else None
    )
    mass.webserver = SimpleNamespace(
        auth=auth,
        external_url="https://ma.example.com",
        remote_access=None,
        base_url="http://localhost:8095",
    )
    party = PartyAccess(
        mass,
        get_bot_username=lambda: "my_ma_bot",
        get_miniapp_url=lambda: "https://tg.example.com/miniapp",
        is_enabled=lambda: True,
    )

    status = await party.get_status()

    party_plugin.get_party_url.assert_not_awaited()
    assert status["active"] is True
    assert status["ma_party_active"] is True
    assert status["code"] == "LIVE42"
    assert status["web_party_url"] == "https://ma.example.com/?join=LIVE42"
    assert status["join_url"] == "https://tg.example.com/miniapp#join=LIVE42"
    assert status["telegram_start_url"] == "https://t.me/my_ma_bot?start=party_LIVE42"


@pytest.mark.asyncio
async def test_get_party_status_fallback_builds_web_party_url_safely() -> None:
    """Fallback to telegram_party_guest works even when remote_access is None."""
    tg_user = _make_user(PARTY_GUEST_USERNAME)
    auth = _configure_auth(
        users={PARTY_GUEST_USERNAME: tg_user},
        active_codes={PARTY_GUEST_USERNAME: "TG1234"},
        valid_codes={},
    )
    mass = MagicMock()
    mass.get_provider = MagicMock(return_value=None)
    mass.webserver = SimpleNamespace(
        auth=auth,
        external_url="https://ma.example.com",
        remote_access=None,
        base_url="http://localhost:8095",
    )
    miniapp_url = "https://tg.example.com/miniapp"
    party = PartyAccess(
        mass,
        get_bot_username=lambda: "my_ma_bot",
        get_miniapp_url=lambda: miniapp_url,
        is_enabled=lambda: True,
    )

    status = await party.get_status()

    assert status["active"] is True
    assert status["ma_party_active"] is False
    assert status["code"] == "TG1234"
    assert status["join_url"] == "https://tg.example.com/miniapp#join=TG1234"
    assert status["web_party_url"] == "https://ma.example.com/?join=TG1234"

    mass.webserver.external_url = None
    no_ext_status = await party.get_status()
    assert no_ext_status["web_party_url"] == "https://tg.example.com/?join=TG1234"

    miniapp_url = ""
    bot_only_status = await party.get_status()
    assert bot_only_status["web_party_url"] == ""


@pytest.mark.asyncio
async def test_is_party_code_valid_checks_both_ma_and_telegram_guests() -> None:
    """is_code_valid accepts active codes for either party_guest or telegram_party_guest."""
    ma_user = _make_user(MA_PARTY_GUEST_USERNAME)
    future = datetime.now(UTC) + timedelta(hours=2)
    auth = _configure_auth(
        users={MA_PARTY_GUEST_USERNAME: ma_user},
        active_codes={},
        valid_codes={("PARTY9", MA_PARTY_GUEST_USERNAME): future},
    )
    mass = MagicMock()
    mass.webserver = SimpleNamespace(auth=auth)
    party = PartyAccess(
        mass,
        get_bot_username=lambda: None,
        get_miniapp_url=lambda: "",
        is_enabled=lambda: True,
    )

    assert await party.is_code_valid("PARTY9") is True
    assert await party.is_code_valid("WRONG") is False


@pytest.mark.asyncio
async def test_revoke_party_session_revokes_both_guests_when_present() -> None:
    """revoke_session revokes both telegram_party_guest and party_guest when present."""
    tg_user = _make_user(PARTY_GUEST_USERNAME)
    ma_user = _make_user(MA_PARTY_GUEST_USERNAME)
    auth = _configure_auth(
        users={PARTY_GUEST_USERNAME: tg_user, MA_PARTY_GUEST_USERNAME: ma_user},
        active_codes={},
        valid_codes={},
    )
    mass = MagicMock()
    mass.webserver = SimpleNamespace(auth=auth)
    party = PartyAccess(
        mass,
        get_bot_username=lambda: None,
        get_miniapp_url=lambda: "",
        is_enabled=lambda: True,
    )

    with patch(
        "provider.party.guest_access.revoke_guest_access",
        new=AsyncMock(side_effect=[(1, 2), (1, 1)]),
    ) as mock_revoke:
        result = await party.revoke_session()

    assert result == {"codes_revoked": 2, "tokens_revoked": 3}
    assert mock_revoke.await_count == 2


@pytest.mark.asyncio
async def test_chat_party_messages_include_web_party_button_when_https() -> None:
    """Both /party and /start party_<code> add Open Web Party Mode row when web_party_url is HTTPS."""
    bot_client = MagicMock()
    bot_client.send_message = AsyncMock()
    provider = MagicMock()
    provider.bot_client = bot_client
    provider.resolve_effective_miniapp = MagicMock(
        return_value=("miniapp", "https://tg.example.com/miniapp")
    )
    provider.party.create_session = AsyncMock(
        return_value={
            "active": True,
            "code": "MA9999",
            "expires_in_hours": 8,
            "telegram_start_url": "https://t.me/bot?start=party_MA9999",
            "join_url": "https://tg.example.com/miniapp#join=MA9999",
            "web_party_url": "https://ma.example.com/party?join=MA9999",
            "ma_party_active": True,
        }
    )
    provider.party.resolve_web_party_url = MagicMock(
        return_value="https://ma.example.com/party?join=MA9999"
    )

    chat = TelegramChatHandler()
    await chat._handle_party_command(provider, 1001, "")
    keyboard = bot_client.send_message.await_args.kwargs["reply_markup"]["inline_keyboard"]
    assert keyboard[0][0]["web_app"]["url"] == "https://tg.example.com/miniapp#join=MA9999"
    assert keyboard[1][0]["text"] == "Open Web Party Mode"
    assert keyboard[1][0]["url"] == "https://ma.example.com/party?join=MA9999"

    bot_client.send_message.reset_mock()
    await chat._send_party_guest_welcome(provider, 2002, "MA9999")
    welcome_kbd = bot_client.send_message.await_args.kwargs["reply_markup"]["inline_keyboard"]
    assert welcome_kbd[0][0]["web_app"]["url"] == "https://tg.example.com/miniapp#join=MA9999"
    assert welcome_kbd[1][0]["text"] == "Open Web Party Mode"
    assert welcome_kbd[1][0]["url"] == "https://ma.example.com/party?join=MA9999"


def test_connect_page_renders_web_party_button() -> None:
    """Connect page HTML exposes Open Web Party button wired to party.web_party_url."""
    assert "btnOpenWebParty" in CONNECT_PAGE_HTML
    assert "web_party_url" in CONNECT_PAGE_HTML
