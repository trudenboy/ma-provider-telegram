"""Constants and pure normalization helpers for the Telegram plugin provider."""

from __future__ import annotations

import inspect
import ipaddress
import re
from pathlib import Path
from typing import Any

# Provider identity & path
PROVIDER_DOMAIN = "telegram"
PROVIDER_DIR = Path(__file__).resolve().parent

# Configuration entry keys
CONF_BOT_TOKEN = "bot_token"  # noqa: S105
CONF_ALLOWED_USER_IDS = "allowed_user_ids"
CONF_CONNECTION_MODE = "connection_mode"
CONF_MINIAPP_URL = "miniapp_url"
CONF_REMOTE_MINIAPP_URL = "remote_miniapp_url"
CONF_MOUNT_PATH = "mount_path"
CONF_ENABLE_WIDGETS = "enable_widgets"
CONF_ENABLE_PARTY_MODE = "enable_party_mode"
CONF_ENABLE_SENDSPIN = "enable_sendspin"
CONF_POLL_TIMEOUT = "poll_timeout"

# Connection modes & setup flow constants
CONNECTION_MODE_AUTO = "auto"
CONNECTION_MODE_REMOTE_ACCESS = "remote_access"
CONNECTION_MODE_DIRECT_HTTPS = "direct_https"
CONNECTION_MODE_BOT_ONLY = "bot_only"
CONNECTION_MODES: tuple[str, ...] = (
    CONNECTION_MODE_AUTO,
    CONNECTION_MODE_REMOTE_ACCESS,
    CONNECTION_MODE_DIRECT_HTTPS,
    CONNECTION_MODE_BOT_ONLY,
)
DEFAULT_HOSTED_MINIAPP_URL = "https://trudenboy.github.io/ma-provider-telegram/app/"
HEADER_TELEGRAM_INIT_DATA = "X-Telegram-Init-Data"
HEADER_TELEGRAM_JOIN_CODE = "X-Telegram-Join-Code"
PAIRING_START_PREFIX = "pair_"
PAIRING_TIMEOUT_SECONDS = 120.0
INVITE_START_PREFIX = "invite_"
INVITE_TTL_SECONDS = 600.0
PARTY_START_PREFIX = "party_"
MINIAPP_USERNAME = "telegram_miniapp"
MINIAPP_DISPLAY_NAME = "Telegram Mini App"
MA_PARTY_GUEST_USERNAME = "party_guest"
PARTY_GUEST_USERNAME = "telegram_party_guest"
PARTY_GUEST_DISPLAY_NAME = "Telegram Party Guest"
DEFAULT_PARTY_EXPIRY_HOURS = 8
WIDGET_MAX_HTML_BYTES = 32768
WIDGET_DEBOUNCE_SECONDS = 0.75
SETUP_PAIR_VIA_TELEGRAM = "pair_via_telegram"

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


def merge_allowed_user_ids(existing_raw: str, new_user_id: int) -> str:
    """
    Add a positive Telegram user ID to an existing allowlist string.

    Returns a sorted comma-separated string of unique positive numeric IDs.
    """
    if new_user_id <= 0:
        msg = f"Telegram user ID must be positive: {new_user_id!r}"
        raise ValueError(msg)
    existing = set(parse_allowed_user_ids(existing_raw))
    existing.add(new_user_id)
    return ", ".join(str(uid) for uid in sorted(existing))


def remove_allowed_user_id(existing_raw: str, user_id: int) -> str:
    """Remove ``user_id`` from an allowlist string and return normalized CSV."""
    existing = set(parse_allowed_user_ids(existing_raw))
    existing.discard(user_id)
    return ", ".join(str(uid) for uid in sorted(existing))


def diagnose_publish_ip(publish_ip: str | None) -> tuple[bool, str]:
    """Check whether MA streamserver ``publish_ip`` looks reachable by LAN players."""
    cleaned = (publish_ip or "").strip()
    if not cleaned:
        return (False, "Streamserver publish_ip is not set.")
    try:
        addr = ipaddress.ip_address(cleaned)
    except ValueError:
        return (False, f"Streamserver publish_ip ({cleaned}) is not a valid IP address.")
    if addr.is_loopback or addr.is_unspecified:
        return (
            False,
            f"Streamserver publish_ip ({cleaned}) is loopback/unspecified; LAN speakers cannot stream audio.",
        )
    if addr.version == 4 and addr in ipaddress.ip_network("172.16.0.0/12"):
        return (
            False,
            f"Streamserver publish_ip ({cleaned}) looks like a Docker bridge address; set your host LAN IP in Settings -> System -> Network.",
        )
    return (True, f"Streamserver publish_ip ({cleaned}) looks reachable on LAN.")


async def ensure_provider_strings_loaded(mass: Any) -> None:
    """Ensure ``strings.json`` and ``translations/*.json`` are loaded for this provider."""
    translations = getattr(mass, "translations", None)
    loader = getattr(translations, "load_provider_strings", None)
    if inspect.iscoroutinefunction(loader):
        await loader(PROVIDER_DOMAIN, str(PROVIDER_DIR))


def is_direct_https_url(url: str) -> bool:
    """Return True if ``url`` is an HTTPS URL usable directly in Telegram WebView."""
    cleaned = url.strip()
    return cleaned.startswith("https://") and "/api/hassio_ingress/" not in cleaned


def resolve_miniapp_url(
    *,
    connection_mode: str,
    explicit_url: str,
    external_url: str | None,
    mount_path: str,
    remote_id: str | None,
    remote_connected: bool,
    hosted_app_url: str = "",
) -> tuple[str, str]:
    """
    Resolve the effective ``(connection_mode, miniapp_url)`` pair from config and runtime state.

    Supports ``auto``, ``remote_access``, ``direct_https``, and ``bot_only`` modes,
    requiring an explicit HTTPS host opt-in for ``remote_access`` and excluding
    Home Assistant Ingress paths that cannot open inside Telegram WebView.
    """
    mode = connection_mode if connection_mode in CONNECTION_MODES else CONNECTION_MODE_AUTO
    clean_explicit = explicit_url.strip()
    clean_hosted = hosted_app_url.strip()
    clean_external = (external_url or "").strip().rstrip("/")
    clean_mount = normalize_mount_path(mount_path)
    clean_remote = (remote_id or "").strip()

    remote_url = (
        f"{clean_hosted.rstrip('/')}/#rid={clean_remote}&mount={clean_mount}"
        if clean_remote and is_direct_https_url(clean_hosted)
        else ""
    )
    direct_url = (
        clean_explicit
        if is_direct_https_url(clean_explicit)
        else (f"{clean_external}{clean_mount}/app" if is_direct_https_url(clean_external) else "")
    )

    if mode == CONNECTION_MODE_BOT_ONLY:
        return (CONNECTION_MODE_BOT_ONLY, "")
    if mode == CONNECTION_MODE_DIRECT_HTTPS:
        return (CONNECTION_MODE_DIRECT_HTTPS, direct_url)
    if mode == CONNECTION_MODE_REMOTE_ACCESS:
        return (CONNECTION_MODE_REMOTE_ACCESS, remote_url)

    # Auto mode: prefer explicit/external direct HTTPS, then live Remote Access, else bot-only.
    if direct_url:
        return (CONNECTION_MODE_DIRECT_HTTPS, direct_url)
    if remote_url and remote_connected:
        return (CONNECTION_MODE_REMOTE_ACCESS, remote_url)
    return (CONNECTION_MODE_BOT_ONLY, "")
