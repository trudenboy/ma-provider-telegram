"""Tests for ``provider/setup_flow.py``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from music_assistant.constants import CONF_PROVIDERS
from music_assistant.models.setup_flow import StepExpiredError
from provider.bot_api import TelegramAPIError
from provider.constants import (
    CONF_ALLOWED_USER_IDS,
    CONF_BOT_TOKEN,
    CONF_CONNECTION_MODE,
    CONF_MINIAPP_URL,
    CONF_REMOTE_MINIAPP_URL,
    CONNECTION_MODE_AUTO,
    CONNECTION_MODE_REMOTE_ACCESS,
    DEFAULT_HOSTED_MINIAPP_URL,
    PROVIDER_DIR,
    PROVIDER_DOMAIN,
    SETUP_PAIR_VIA_TELEGRAM,
)
from provider.setup_flow import (
    BOTFATHER_URL,
    SETUP_DOCKER_IP_ALERT,
    SETUP_PAIRING_TIMEOUT_ALERT,
    SETUP_REMOTE_ACCESS_HINT,
    SETUP_REMOTE_MINIAPP_URL_ALERT,
    SETUP_TOKEN_CONFIGURED_HINT,
    USERINFOBOT_URL,
    run_setup,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable

    from music_assistant_models.config_entries import ConfigEntry


def _make_session(
    mock_mass: MagicMock,
    answers_sequence: list[dict[str, Any]],
    *,
    instance_id: str | None = None,
    expire_pairing: bool = False,
) -> MagicMock:
    session = MagicMock()
    session.mass = mock_mass
    mock_mass.config.decrypt_string.side_effect = lambda val: val.removeprefix("enc:")
    session.context = MagicMock(domain="telegram", instance_id=instance_id)
    recorded_forms: list[tuple[list[ConfigEntry], str, dict[str, str] | None]] = []
    recorded_external: list[dict[str, Any]] = []
    session.recorded_forms = recorded_forms
    session.recorded_external = recorded_external
    session.pairing_code_holder = [""]

    async def _fake_form(
        entries: list[ConfigEntry],
        step_id: str = "user",
        errors: dict[str, str] | None = None,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        recorded_forms.append((entries, step_id, errors))
        return answers_sequence.pop(0)

    async def _fake_external_until(
        awaitable: Awaitable[Any],
        url: str,
        step_id: str = "auth",
        **kwargs: Any,
    ) -> Any:
        recorded_external.append({"url": url, "step_id": step_id, **kwargs})
        if "?start=" in url:
            session.pairing_code_holder[0] = url.split("?start=", maxsplit=1)[1]
        if expire_pairing:
            close = getattr(awaitable, "close", None)
            if callable(close):
                close()
            raise StepExpiredError
        return await awaitable

    session.form = _fake_form
    session.external_until = _fake_external_until
    session.finish = AsyncMock(return_value={"instance_id": "telegram_1"})
    return session


async def test_run_setup_one_click_pairing_happy_path(mock_mass: MagicMock) -> None:
    """``run_setup`` validates token, pairs user in 1 click via ``/start pair_*``, and finishes."""
    session = _make_session(
        mock_mass,
        [
            {
                CONF_BOT_TOKEN: " 123:VALID ",
                SETUP_PAIR_VIA_TELEGRAM: True,
            },
            {
                CONF_CONNECTION_MODE: CONNECTION_MODE_AUTO,
                CONF_MINIAPP_URL: "https://ma.example.com/telegram/app",
                CONF_ALLOWED_USER_IDS: "314223208",
            },
        ],
    )

    async def _fake_get_updates(**kwargs: Any) -> list[dict[str, Any]]:
        if kwargs.get("timeout") == 0:
            return [{"update_id": 10, "message": {"text": "old"}}]
        return [
            {
                "update_id": 11,
                "message": {
                    "from": {"id": 314223208},
                    "chat": {"id": 314223208},
                    "text": f"/start {session.pairing_code_holder[0]}",
                },
            }
        ]

    send_mock = AsyncMock(return_value={"message_id": 1})
    with (
        patch(
            "provider.setup_flow.TelegramBotClient.get_me",
            new=AsyncMock(return_value={"username": "ma_bot"}),
        ),
        patch("provider.setup_flow.TelegramBotClient.get_updates", side_effect=_fake_get_updates),
        patch("provider.setup_flow.TelegramBotClient.send_message", new=send_mock),
    ):
        await run_setup(session)

    assert [step_id for _, step_id, _ in session.recorded_forms] == ["credentials", "connection"]
    assert len(session.recorded_external) == 1
    assert session.recorded_external[0]["url"].startswith("https://t.me/ma_bot?start=pair_")
    cred_entries = session.recorded_forms[0][0]
    bot_token_entry = next(entry for entry in cred_entries if entry.key == CONF_BOT_TOKEN)
    assert bot_token_entry.help_link == BOTFATHER_URL
    # Paired user ID is pre-filled as default on the connection step.
    conn_entries = session.recorded_forms[1][0]
    allowed_entry = next(entry for entry in conn_entries if entry.key == CONF_ALLOWED_USER_IDS)
    assert allowed_entry.default_value == "314223208"
    assert allowed_entry.help_link == USERINFOBOT_URL
    send_mock.assert_awaited_once()
    session.finish.assert_awaited_once_with(
        {CONF_BOT_TOKEN: "123:VALID"},
        options={
            CONF_ALLOWED_USER_IDS: "314223208",
            CONF_CONNECTION_MODE: CONNECTION_MODE_AUTO,
            CONF_MINIAPP_URL: "https://ma.example.com/telegram/app",
            CONF_REMOTE_MINIAPP_URL: "",
        },
    )


async def test_run_setup_pairing_timeout_falls_back_to_manual(mock_mass: MagicMock) -> None:
    """Timeout during 1-click pairing surfaces helpful alerts and manual allowlist input."""
    mock_mass.streams = MagicMock(publish_ip="172.21.0.2")
    session = _make_session(
        mock_mass,
        [
            {
                CONF_BOT_TOKEN: "123:VALID",
                SETUP_PAIR_VIA_TELEGRAM: True,
            },
            {
                CONF_CONNECTION_MODE: CONNECTION_MODE_REMOTE_ACCESS,
                CONF_MINIAPP_URL: "",
                CONF_ALLOWED_USER_IDS: "alice",
            },
            {
                CONF_CONNECTION_MODE: CONNECTION_MODE_REMOTE_ACCESS,
                CONF_MINIAPP_URL: "",
                CONF_ALLOWED_USER_IDS: "42, 100",
                CONF_REMOTE_MINIAPP_URL: "https://example.org/app/",
            },
        ],
        expire_pairing=True,
    )

    with patch(
        "provider.setup_flow.TelegramBotClient.get_me",
        new=AsyncMock(return_value={"username": "ma_bot"}),
    ):
        await run_setup(session)

    assert [step_id for _, step_id, _ in session.recorded_forms] == [
        "credentials",
        "connection",
        "connection",
    ]
    conn_keys = [entry.key for entry in session.recorded_forms[1][0]]
    assert SETUP_PAIRING_TIMEOUT_ALERT in conn_keys
    assert SETUP_REMOTE_ACCESS_HINT in conn_keys
    assert SETUP_DOCKER_IP_ALERT in conn_keys
    docker_alert = next(
        entry for entry in session.recorded_forms[1][0] if entry.key == SETUP_DOCKER_IP_ALERT
    )
    assert docker_alert.translation_params == ["172.21.0.2"]
    assert session.recorded_forms[2][2] is not None
    assert CONF_ALLOWED_USER_IDS in session.recorded_forms[2][2]
    session.finish.assert_awaited_once_with(
        {CONF_BOT_TOKEN: "123:VALID"},
        options={
            CONF_ALLOWED_USER_IDS: "42, 100",
            CONF_CONNECTION_MODE: CONNECTION_MODE_REMOTE_ACCESS,
            CONF_MINIAPP_URL: "",
            CONF_REMOTE_MINIAPP_URL: "https://example.org/app/",
        },
    )


async def test_run_setup_reconfigure_and_validation(mock_mass: MagicMock) -> None:
    """Reconfigure preserves stored token, rejects invalid tokens, and blocks HA Ingress URLs."""
    mock_mass.config.get.side_effect = lambda key: (
        {
            "values": {CONF_ALLOWED_USER_IDS: "42", CONF_CONNECTION_MODE: CONNECTION_MODE_AUTO},
            "setup_data": {CONF_BOT_TOKEN: "enc:123:EXISTING"},
        }
        if key == f"{CONF_PROVIDERS}/telegram_1"
        else {}
    )
    session = _make_session(
        mock_mass,
        [
            {CONF_BOT_TOKEN: "123:BAD", SETUP_PAIR_VIA_TELEGRAM: False},
            {CONF_BOT_TOKEN: "", SETUP_PAIR_VIA_TELEGRAM: False},
            {
                CONF_CONNECTION_MODE: CONNECTION_MODE_AUTO,
                CONF_MINIAPP_URL: "https://ha.example.com/api/hassio_ingress/xyz/app",
                CONF_ALLOWED_USER_IDS: "42",
            },
            {
                CONF_CONNECTION_MODE: CONNECTION_MODE_AUTO,
                CONF_MINIAPP_URL: "",
                CONF_ALLOWED_USER_IDS: "42",
            },
        ],
        instance_id="telegram_1",
    )

    get_me_mock = AsyncMock(
        side_effect=[
            TelegramAPIError("getMe", 401, "Unauthorized"),
            {"username": "ma_bot"},
        ]
    )
    with patch("provider.setup_flow.TelegramBotClient.get_me", new=get_me_mock):
        await run_setup(session)

    assert session.recorded_external == []
    cred_keys = [entry.key for entry in session.recorded_forms[0][0]]
    assert SETUP_TOKEN_CONFIGURED_HINT in cred_keys
    assert session.recorded_forms[1][2] is not None
    assert "Unauthorized" in session.recorded_forms[1][2][CONF_BOT_TOKEN]
    assert session.recorded_forms[3][2] is not None
    assert CONF_MINIAPP_URL in session.recorded_forms[3][2]
    session.finish.assert_awaited_once_with(
        {CONF_BOT_TOKEN: "123:EXISTING"},
        options={
            CONF_ALLOWED_USER_IDS: "42",
            CONF_CONNECTION_MODE: CONNECTION_MODE_AUTO,
            CONF_MINIAPP_URL: "",
            CONF_REMOTE_MINIAPP_URL: "",
        },
    )


async def test_run_setup_loads_provider_strings(mock_mass: MagicMock) -> None:
    """``run_setup`` eagerly registers ``strings.json`` and translations with MA."""
    mock_mass.translations = MagicMock()
    mock_mass.translations.load_provider_strings = AsyncMock()
    session = _make_session(
        mock_mass,
        [
            {CONF_BOT_TOKEN: "123:VALID", SETUP_PAIR_VIA_TELEGRAM: False},
            {
                CONF_CONNECTION_MODE: CONNECTION_MODE_AUTO,
                CONF_MINIAPP_URL: "",
                CONF_ALLOWED_USER_IDS: "42",
            },
        ],
    )

    with patch(
        "provider.setup_flow.TelegramBotClient.get_me",
        new=AsyncMock(return_value={"username": "ma_bot"}),
    ):
        await run_setup(session)

    mock_mass.translations.load_provider_strings.assert_awaited_once_with(
        PROVIDER_DOMAIN, str(PROVIDER_DIR)
    )


async def test_run_setup_validates_custom_host_without_prefilling_in_auto_mode(
    mock_mass: MagicMock,
) -> None:
    """Auto mode offers an empty host field and validates a custom HTTPS URL."""
    mock_mass.webserver.external_url = None
    mock_mass.webserver.remote_access = MagicMock(remote_id="MA-9876-ZYXW", is_connected=True)
    session = _make_session(
        mock_mass,
        [
            {CONF_BOT_TOKEN: "123:VALID", SETUP_PAIR_VIA_TELEGRAM: False},
            {
                CONF_CONNECTION_MODE: CONNECTION_MODE_AUTO,
                CONF_MINIAPP_URL: "",
                CONF_REMOTE_MINIAPP_URL: "http://insecure.local/app/",
                CONF_ALLOWED_USER_IDS: "42",
            },
            {
                CONF_CONNECTION_MODE: CONNECTION_MODE_AUTO,
                CONF_MINIAPP_URL: "",
                CONF_REMOTE_MINIAPP_URL: "https://selfhosted.example.com/tg-app/",
                CONF_ALLOWED_USER_IDS: "42",
            },
        ],
    )

    with patch(
        "provider.setup_flow.TelegramBotClient.get_me",
        new=AsyncMock(return_value={"username": "ma_bot"}),
    ):
        await run_setup(session)

    conn_entries, _, errors = session.recorded_forms[1]
    assert errors is None
    assert any(entry.key == SETUP_REMOTE_MINIAPP_URL_ALERT for entry in conn_entries)
    remote_entry = next(entry for entry in conn_entries if entry.key == CONF_REMOTE_MINIAPP_URL)
    assert remote_entry.default_value == ""
    assert session.recorded_forms[2][2] is not None
    assert CONF_REMOTE_MINIAPP_URL in session.recorded_forms[2][2]
    session.finish.assert_awaited_once_with(
        {CONF_BOT_TOKEN: "123:VALID"},
        options={
            CONF_ALLOWED_USER_IDS: "42",
            CONF_CONNECTION_MODE: CONNECTION_MODE_AUTO,
            CONF_MINIAPP_URL: "",
            CONF_REMOTE_MINIAPP_URL: "https://selfhosted.example.com/tg-app/",
        },
    )


async def test_remote_access_requires_explicit_consent(mock_mass: MagicMock) -> None:
    """Only an affirmative switch may select the project host on the connection form."""
    mock_mass.webserver.remote_access = MagicMock(remote_id="MA-9876-ZYXW", is_connected=True)
    remote = {CONF_CONNECTION_MODE: CONNECTION_MODE_REMOTE_ACCESS, CONF_ALLOWED_USER_IDS: "42"}
    session = _make_session(
        mock_mass,
        [
            {CONF_BOT_TOKEN: "123:VALID", SETUP_PAIR_VIA_TELEGRAM: False},
            remote,
            {
                **remote,
                CONF_REMOTE_MINIAPP_URL: "https://TRUDENBOY.github.io/ma-provider-telegram/app",
            },
            {**remote, "setup_use_hosted_miniapp": False},
            {**remote, "setup_use_hosted_miniapp": True},
        ],
    )
    with patch("provider.setup_flow.TelegramBotClient.get_me", return_value={"username": "ma_bot"}):
        await run_setup(session)

    assert len(session.recorded_forms) == 5
    for entries, _, _ in session.recorded_forms[1:]:
        defaults = {entry.key: entry.default_value for entry in entries}
        assert defaults[CONF_REMOTE_MINIAPP_URL] == ""
        assert defaults["setup_use_hosted_miniapp"] is False
    for _, _, errors in session.recorded_forms[2:]:
        assert CONF_REMOTE_MINIAPP_URL in errors
    options = session.finish.await_args.kwargs["options"]
    assert options[CONF_REMOTE_MINIAPP_URL] == DEFAULT_HOSTED_MINIAPP_URL
    assert "setup_use_hosted_miniapp" not in options


@pytest.mark.parametrize(
    ("saved", "submitted", "consent", "expected"),
    [
        (DEFAULT_HOSTED_MINIAPP_URL, "", False, ""),
        ("", "", True, DEFAULT_HOSTED_MINIAPP_URL),
        ("", "", "false", ""),
        ("https://me.example/app/", "https://me.example/app/", True, "https://me.example/app/"),
    ],
)
async def test_auto_host_choice(
    mock_mass: MagicMock, saved: str, submitted: str, consent: bool | str, expected: str
) -> None:
    """Reconfiguration preserves custom hosts and never infers consent from prior setup."""
    mock_mass.config.get.return_value = {"values": {CONF_REMOTE_MINIAPP_URL: saved}}
    mock_mass.webserver.remote_access = MagicMock(remote_id="MA-9876-ZYXW", is_connected=True)
    session = _make_session(
        mock_mass,
        [
            {CONF_BOT_TOKEN: "123:VALID", SETUP_PAIR_VIA_TELEGRAM: False},
            {
                CONF_CONNECTION_MODE: CONNECTION_MODE_AUTO,
                CONF_REMOTE_MINIAPP_URL: submitted,
                "setup_use_hosted_miniapp": consent,
                CONF_ALLOWED_USER_IDS: "42",
            },
        ],
        instance_id="telegram_1",
    )
    with patch("provider.setup_flow.TelegramBotClient.get_me", return_value={"username": "ma_bot"}):
        await run_setup(session)
    defaults = {entry.key: entry.default_value for entry in session.recorded_forms[1][0]}
    assert defaults[CONF_REMOTE_MINIAPP_URL] == submitted
    assert defaults["setup_use_hosted_miniapp"] is False
    assert session.finish.await_args.kwargs["options"][CONF_REMOTE_MINIAPP_URL] == expected


@pytest.mark.parametrize("mode", ["direct_https", "bot_only"])
async def test_other_modes_ignore_hosted_consent(mock_mass: MagicMock, mode: str) -> None:
    """Changing modes cannot carry a checked switch into a saved remote URL."""
    session = _make_session(
        mock_mass,
        [
            {CONF_BOT_TOKEN: "123:VALID", SETUP_PAIR_VIA_TELEGRAM: False},
            {
                CONF_CONNECTION_MODE: mode,
                "setup_use_hosted_miniapp": True,
                CONF_MINIAPP_URL: "https://ma.example.org/telegram/app",
                CONF_ALLOWED_USER_IDS: "42",
            },
        ],
    )
    with patch("provider.setup_flow.TelegramBotClient.get_me", return_value={"username": "ma_bot"}):
        await run_setup(session)
    assert session.finish.await_args.kwargs["options"][CONF_REMOTE_MINIAPP_URL] == ""


@pytest.mark.parametrize("url", ["https://", "https://[broken", "https://me.example/app/#fragment"])
async def test_malformed_remote_host_never_selects_fallback(mock_mass: MagicMock, url: str) -> None:
    """Invalid user input must be corrected before setup can select any host."""
    session = _make_session(
        mock_mass,
        [
            {CONF_BOT_TOKEN: "123:VALID", SETUP_PAIR_VIA_TELEGRAM: False},
            {
                CONF_REMOTE_MINIAPP_URL: url,
                "setup_use_hosted_miniapp": True,
                CONF_ALLOWED_USER_IDS: "42",
            },
            {CONF_REMOTE_MINIAPP_URL: "", CONF_ALLOWED_USER_IDS: "42"},
        ],
    )
    with patch("provider.setup_flow.TelegramBotClient.get_me", return_value={"username": "ma_bot"}):
        await run_setup(session)
    assert session.finish.await_args.kwargs["options"][CONF_REMOTE_MINIAPP_URL] == ""
    assert CONF_REMOTE_MINIAPP_URL in session.recorded_forms[2][2]
