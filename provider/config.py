"""Configuration entries for the Telegram plugin provider."""

from __future__ import annotations

from music_assistant_models.config_entries import ConfigEntry, ConfigValueOption
from music_assistant_models.enums import ConfigEntryType

from .constants import (
    CONF_ALLOWED_USER_IDS,
    CONF_CONNECTION_MODE,
    CONF_ENABLE_PARTY_MODE,
    CONF_ENABLE_SENDSPIN,
    CONF_ENABLE_WIDGETS,
    CONF_MINIAPP_URL,
    CONF_MOUNT_PATH,
    CONF_POLL_TIMEOUT,
    CONF_REMOTE_MINIAPP_URL,
    CONNECTION_MODE_AUTO,
    CONNECTION_MODES,
    DEFAULT_MOUNT_PATH,
    DEFAULT_POLL_TIMEOUT,
    MAX_POLL_TIMEOUT,
    MIN_POLL_TIMEOUT,
)


def build_config_entries() -> tuple[ConfigEntry, ...]:
    """Return de-literalized configuration entries for the Telegram provider."""
    return (
        ConfigEntry(
            key=CONF_ALLOWED_USER_IDS,
            type=ConfigEntryType.STRING,
            label=None,
            description=None,
            default_value="",
            required=False,
            category="bot",
        ),
        ConfigEntry(
            key=CONF_CONNECTION_MODE,
            type=ConfigEntryType.STRING,
            label=None,
            description=None,
            default_value=CONNECTION_MODE_AUTO,
            options=[ConfigValueOption(value=mode) for mode in CONNECTION_MODES],
            required=False,
            category="miniapp",
        ),
        ConfigEntry(
            key=CONF_MINIAPP_URL,
            type=ConfigEntryType.STRING,
            label=None,
            description=None,
            default_value="",
            required=False,
            category="miniapp",
        ),
        ConfigEntry(
            key=CONF_REMOTE_MINIAPP_URL,
            type=ConfigEntryType.STRING,
            label=None,
            description=None,
            default_value="",
            required=False,
            category="miniapp",
        ),
        ConfigEntry(
            key=CONF_MOUNT_PATH,
            type=ConfigEntryType.STRING,
            label=None,
            description=None,
            default_value=DEFAULT_MOUNT_PATH,
            required=False,
            advanced=True,
            category="miniapp",
        ),
        ConfigEntry(
            key=CONF_ENABLE_WIDGETS,
            type=ConfigEntryType.BOOLEAN,
            label=None,
            description=None,
            default_value=False,
            required=False,
            advanced=True,
            category="advanced",
        ),
        ConfigEntry(
            key=CONF_ENABLE_PARTY_MODE,
            type=ConfigEntryType.BOOLEAN,
            label=None,
            description=None,
            default_value=False,
            required=False,
            category="features",
        ),
        ConfigEntry(
            key=CONF_ENABLE_SENDSPIN,
            type=ConfigEntryType.BOOLEAN,
            label=None,
            description=None,
            default_value=True,
            required=False,
            category="features",
        ),
        ConfigEntry(
            key=CONF_POLL_TIMEOUT,
            type=ConfigEntryType.INTEGER,
            label=None,
            description=None,
            default_value=DEFAULT_POLL_TIMEOUT,
            range=(MIN_POLL_TIMEOUT, MAX_POLL_TIMEOUT),
            required=False,
            advanced=True,
            category="bot",
        ),
    )
