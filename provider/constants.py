"""Constants and pure normalization helpers for the Telegram plugin provider."""

from __future__ import annotations

import re

# Configuration entry keys
CONF_BOT_TOKEN = "bot_token"  # noqa: S105
CONF_ALLOWED_USER_IDS = "allowed_user_ids"
CONF_MINIAPP_URL = "miniapp_url"
CONF_MOUNT_PATH = "mount_path"
CONF_ENABLE_WIDGETS = "enable_widgets"
CONF_ENABLE_PARTY_MODE = "enable_party_mode"
CONF_ENABLE_SEND_AUDIO = "enable_send_audio"
CONF_POLL_TIMEOUT = "poll_timeout"

# Runtime defaults
DEFAULT_MOUNT_PATH = "/telegram"
DEFAULT_POLL_TIMEOUT = 30
MIN_POLL_TIMEOUT = 5
MAX_POLL_TIMEOUT = 50
TELEGRAM_API_BASE = "https://api.telegram.org"
DEFAULT_INIT_DATA_MAX_AGE_SECONDS = 86400


def normalize_mount_path(path: str) -> str:
    """
    Normalize a webserver mount path prefix.

    Ensures a leading slash, collapses repeated slashes, and strips any trailing
    slash (falling back to ``DEFAULT_MOUNT_PATH`` when empty).
    """
    cleaned = re.sub(r"/+", "/", path.strip())
    if not cleaned or cleaned == "/":
        return DEFAULT_MOUNT_PATH
    if not cleaned.startswith("/"):
        cleaned = f"/{cleaned}"
    return cleaned.rstrip("/") or DEFAULT_MOUNT_PATH


def parse_allowed_user_ids(raw: str) -> frozenset[int]:
    """
    Parse comma- or whitespace-separated Telegram numeric user IDs.

    Raises ``ValueError`` if any token is not a positive integer. An empty or
    whitespace-only string returns an empty ``frozenset`` (fail-closed).
    """
    stripped = raw.strip()
    if not stripped:
        return frozenset()
    tokens = [token for token in re.split(r"[\s,]+", stripped) if token]
    user_ids: set[int] = set()
    for token in tokens:
        if not token.isdigit():
            msg = f"Invalid Telegram user ID: {token!r}"
            raise ValueError(msg)
        user_id = int(token)
        if user_id <= 0:
            msg = f"Telegram user ID must be positive: {token!r}"
            raise ValueError(msg)
        user_ids.add(user_id)
    return frozenset(user_ids)
