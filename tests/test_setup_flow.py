"""Tests for ``provider/setup_flow.py``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock, patch

from provider.bot_api import TelegramAPIError
from provider.constants import CONF_ALLOWED_USER_IDS, CONF_BOT_TOKEN, CONF_MINIAPP_URL
from provider.setup_flow import run_setup

if TYPE_CHECKING:
    from music_assistant_models.config_entries import ConfigEntry


def _make_session(
    mock_mass: MagicMock,
    answers_sequence: list[dict[str, Any]],
    *,
    instance_id: str | None = None,
) -> MagicMock:
    session = MagicMock()
    session.mass = mock_mass
    session.context = MagicMock(domain="telegram", instance_id=instance_id)
    recorded_forms: list[tuple[list[ConfigEntry], str, dict[str, str] | None]] = []
    session.recorded_forms = recorded_forms

    async def _fake_form(
        entries: list[ConfigEntry],
        step_id: str = "user",
        errors: dict[str, str] | None = None,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        recorded_forms.append((entries, step_id, errors))
        return answers_sequence.pop(0)

    session.form = _fake_form
    session.finish = AsyncMock(return_value={"instance_id": "telegram_1"})
    return session


async def test_run_setup_happy_path(mock_mass: MagicMock) -> None:
    """``run_setup`` validates bot token via ``get_me`` and finishes with options."""
    session = _make_session(
        mock_mass,
        [
            {
                CONF_BOT_TOKEN: " 123:VALID ",
                CONF_ALLOWED_USER_IDS: " 42, 100 ",
                CONF_MINIAPP_URL: "https://ma.example.com/telegram/app",
            }
        ],
    )

    with patch(
        "provider.setup_flow.TelegramBotClient.get_me",
        new=AsyncMock(return_value={"username": "ma_bot"}),
    ):
        await run_setup(session)

    assert len(session.recorded_forms) == 1
    assert session.recorded_forms[0][1] == "credentials"
    assert session.recorded_forms[0][2] is None
    session.finish.assert_awaited_once_with(
        {CONF_BOT_TOKEN: "123:VALID"},
        options={
            CONF_ALLOWED_USER_IDS: "42, 100",
            CONF_MINIAPP_URL: "https://ma.example.com/telegram/app",
        },
    )


async def test_run_setup_loops_on_invalid_allowlist(mock_mass: MagicMock) -> None:
    """Malformed ``allowed_user_ids`` returns form error and re-prompts."""
    session = _make_session(
        mock_mass,
        [
            {
                CONF_BOT_TOKEN: "123:VALID",
                CONF_ALLOWED_USER_IDS: "alice",
                CONF_MINIAPP_URL: "",
            },
            {
                CONF_BOT_TOKEN: "123:VALID",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_MINIAPP_URL: "",
            },
        ],
    )

    with patch(
        "provider.setup_flow.TelegramBotClient.get_me",
        new=AsyncMock(return_value={"username": "ma_bot"}),
    ):
        await run_setup(session)

    assert len(session.recorded_forms) == 2
    second_errors = session.recorded_forms[1][2]
    assert second_errors is not None
    assert CONF_ALLOWED_USER_IDS in second_errors
    session.finish.assert_awaited_once()


async def test_run_setup_loops_on_invalid_token(mock_mass: MagicMock) -> None:
    """Failed ``get_me`` verification returns field error on ``bot_token``."""
    session = _make_session(
        mock_mass,
        [
            {
                CONF_BOT_TOKEN: "123:BAD",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_MINIAPP_URL: "",
            },
            {
                CONF_BOT_TOKEN: "123:GOOD",
                CONF_ALLOWED_USER_IDS: "42",
                CONF_MINIAPP_URL: "",
            },
        ],
    )

    get_me_mock = AsyncMock(
        side_effect=[
            TelegramAPIError("getMe", 401, "Unauthorized"),
            {"username": "ma_bot"},
        ]
    )
    with patch("provider.setup_flow.TelegramBotClient.get_me", new=get_me_mock):
        await run_setup(session)

    assert len(session.recorded_forms) == 2
    second_errors = session.recorded_forms[1][2]
    assert second_errors is not None
    assert "Unauthorized" in second_errors[CONF_BOT_TOKEN]
    session.finish.assert_awaited_once_with(
        {CONF_BOT_TOKEN: "123:GOOD"},
        options={CONF_ALLOWED_USER_IDS: "42", CONF_MINIAPP_URL: ""},
    )
