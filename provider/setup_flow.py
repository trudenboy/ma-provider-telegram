"""Interactive setup flow for configuring the Telegram plugin provider."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import aiohttp
from music_assistant_models.config_entries import ConfigEntry
from music_assistant_models.enums import ConfigEntryType

from music_assistant.constants import CONF_PROVIDERS

from .bot_api import TelegramAPIError, TelegramBotClient
from .constants import (
    CONF_ALLOWED_USER_IDS,
    CONF_BOT_TOKEN,
    CONF_MINIAPP_URL,
    parse_allowed_user_ids,
)

if TYPE_CHECKING:
    from music_assistant.models.setup_flow import SetupSession


async def run_setup(session: SetupSession) -> None:
    """Collect, validate, and verify Telegram bot credentials and access settings."""
    existing_allowed, existing_miniapp, existing_encrypted_token = _load_existing_state(session)
    has_existing_token = bool(existing_encrypted_token)
    errors: dict[str, str] | None = None

    while True:
        entries = _build_setup_entries(
            has_existing_token=has_existing_token,
            existing_allowed=existing_allowed,
            existing_miniapp=existing_miniapp,
        )
        answers = await session.form(
            entries,
            step_id="credentials",
            errors=errors,
            last_step=True,
        )

        raw_token = answers.get(CONF_BOT_TOKEN)
        submitted_token = raw_token.strip() if isinstance(raw_token, str) else ""
        raw_allowed = answers.get(CONF_ALLOWED_USER_IDS)
        existing_allowed = raw_allowed.strip() if isinstance(raw_allowed, str) else ""
        raw_miniapp = answers.get(CONF_MINIAPP_URL)
        existing_miniapp = raw_miniapp.strip() if isinstance(raw_miniapp, str) else ""

        try:
            parse_allowed_user_ids(existing_allowed)
        except ValueError as err:
            errors = {CONF_ALLOWED_USER_IDS: str(err)}
            continue

        if submitted_token:
            bot_token = submitted_token
        elif isinstance(existing_encrypted_token, str) and existing_encrypted_token:
            bot_token = session.mass.config.decrypt_string(existing_encrypted_token)
        else:
            errors = {CONF_BOT_TOKEN: "Telegram Bot Token is required"}
            continue

        client = TelegramBotClient(session.mass.http_session, bot_token)
        try:
            await client.get_me()
        except (TelegramAPIError, aiohttp.ClientError, TimeoutError) as err:
            errors = {CONF_BOT_TOKEN: f"Failed to verify Telegram bot token: {err}"}
            continue

        await session.finish(
            {CONF_BOT_TOKEN: bot_token},
            options={
                CONF_ALLOWED_USER_IDS: existing_allowed,
                CONF_MINIAPP_URL: existing_miniapp,
            },
        )
        return


def _load_existing_state(session: SetupSession) -> tuple[str, str, str | None]:
    """Load stored values when reconfiguring an existing provider instance."""
    instance_id = session.context.instance_id
    if not instance_id:
        return "", "", None

    raw_conf: Any = session.mass.config.get(f"{CONF_PROVIDERS}/{instance_id}")
    if not isinstance(raw_conf, dict):
        return "", "", None

    values = raw_conf.get("values")
    setup_data = raw_conf.get("setup_data")
    allowed = ""
    miniapp = ""
    if isinstance(values, dict):
        raw_allowed = values.get(CONF_ALLOWED_USER_IDS)
        if isinstance(raw_allowed, str):
            allowed = raw_allowed
        raw_miniapp = values.get(CONF_MINIAPP_URL)
        if isinstance(raw_miniapp, str):
            miniapp = raw_miniapp

    encrypted_token: str | None = None
    if isinstance(setup_data, dict):
        raw_token = setup_data.get(CONF_BOT_TOKEN)
        if isinstance(raw_token, str) and raw_token:
            encrypted_token = raw_token

    return allowed, miniapp, encrypted_token


def _build_setup_entries(
    *,
    has_existing_token: bool,
    existing_allowed: str,
    existing_miniapp: str,
) -> list[ConfigEntry]:
    """Build de-literalized form entries for the Telegram setup step."""
    return [
        ConfigEntry(
            key=CONF_BOT_TOKEN,
            type=ConfigEntryType.SECURE_STRING,
            label=None,
            description=None,
            required=not has_existing_token,
            category="bot",
        ),
        ConfigEntry(
            key=CONF_ALLOWED_USER_IDS,
            type=ConfigEntryType.STRING,
            label=None,
            description=None,
            default_value=existing_allowed,
            required=False,
            category="bot",
        ),
        ConfigEntry(
            key=CONF_MINIAPP_URL,
            type=ConfigEntryType.STRING,
            label=None,
            description=None,
            default_value=existing_miniapp,
            required=False,
            category="miniapp",
        ),
    ]
