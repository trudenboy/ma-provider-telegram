"""Interactive setup flow for configuring the Telegram plugin provider."""

from __future__ import annotations

import asyncio
import contextlib
import secrets
from typing import TYPE_CHECKING, Any

import aiohttp
from music_assistant_models.config_entries import ConfigEntry, ConfigValueOption
from music_assistant_models.enums import ConfigEntryType
from yarl import URL

from music_assistant.constants import CONF_PROVIDERS
from music_assistant.models.setup_flow import SetupFlowError, StepExpiredError

from .bot_api import TelegramAPIError, TelegramBotClient
from .constants import (
    CONF_ALLOWED_USER_IDS,
    CONF_BOT_TOKEN,
    CONF_CONNECTION_MODE,
    CONF_MINIAPP_URL,
    CONF_MOUNT_PATH,
    CONF_REMOTE_MINIAPP_URL,
    CONNECTION_MODE_AUTO,
    CONNECTION_MODE_BOT_ONLY,
    CONNECTION_MODE_DIRECT_HTTPS,
    CONNECTION_MODE_REMOTE_ACCESS,
    CONNECTION_MODES,
    DEFAULT_HOSTED_MINIAPP_URL,
    DEFAULT_MOUNT_PATH,
    PAIRING_START_PREFIX,
    PAIRING_TIMEOUT_SECONDS,
    SETUP_PAIR_VIA_TELEGRAM,
    diagnose_publish_ip,
    ensure_provider_strings_loaded,
    is_direct_https_url,
    merge_allowed_user_ids,
    normalize_mount_path,
    parse_allowed_user_ids,
)

if TYPE_CHECKING:
    from music_assistant.mass import MusicAssistant
    from music_assistant.models.setup_flow import SetupSession

SETUP_TOKEN_CONFIGURED_HINT = "setup_token_configured_hint"  # noqa: S105
SETUP_PAIRING_TIMEOUT_ALERT = "setup_pairing_timeout_alert"
SETUP_REMOTE_ACCESS_HINT = "setup_remote_access_hint"
SETUP_REMOTE_MINIAPP_URL_ALERT = "setup_remote_miniapp_url_alert"
PROJECT_HOST = URL(DEFAULT_HOSTED_MINIAPP_URL).host
SETUP_USE_HOSTED_MINIAPP = "setup_use_hosted_miniapp"
SETUP_DOCKER_IP_ALERT = "setup_docker_ip_alert"

BOTFATHER_URL = "https://t.me/BotFather"
USERINFOBOT_URL = "https://t.me/userinfobot"
DOCS_CONFIG_URL = "https://trudenboy.github.io/ma-provider-telegram/configuration/"
DOCS_MINIAPP_URL = "https://trudenboy.github.io/ma-provider-telegram/features/mini-app/"


async def run_setup(session: SetupSession) -> None:
    """Collect bot credentials, optionally pair in 1 click, and configure connection mode."""
    await ensure_provider_strings_loaded(session.mass)
    (
        existing_allowed,
        existing_mode,
        existing_miniapp,
        existing_remote_miniapp,
        existing_mount,
        existing_encrypted_token,
        has_saved_miniapp,
    ) = _load_existing_state(session)
    has_existing_token = bool(existing_encrypted_token)

    bot_token, bot_username, client, pair_via_telegram = await _step_credentials(
        session,
        has_existing_token=has_existing_token,
        existing_encrypted_token=existing_encrypted_token,
        default_pair=not bool(existing_allowed),
    )

    pairing_timed_out = False
    if pair_via_telegram and bot_username:
        pairing_code = f"{PAIRING_START_PREFIX}{secrets.token_hex(8)}"
        deep_link = f"https://t.me/{bot_username}?start={pairing_code}"
        try:
            paired_user_id = await session.external_until(
                _wait_for_pairing(client, pairing_code),
                url=deep_link,
                step_id="pairing",
                expires_in=PAIRING_TIMEOUT_SECONDS,
                translation_params=[f"@{bot_username}"],
                copy_text=deep_link,
            )
            existing_allowed = merge_allowed_user_ids(existing_allowed, paired_user_id)
        except StepExpiredError:
            pairing_timed_out = True

    final_allowed, final_mode, final_miniapp, final_remote_miniapp = await _step_connection(
        session,
        existing_allowed=existing_allowed,
        existing_mode=existing_mode,
        existing_miniapp=existing_miniapp,
        existing_remote_miniapp=existing_remote_miniapp,
        has_saved_miniapp=has_saved_miniapp,
        existing_mount=existing_mount,
        pairing_timed_out=pairing_timed_out,
    )

    await session.finish(
        {CONF_BOT_TOKEN: bot_token},
        options={
            CONF_ALLOWED_USER_IDS: final_allowed,
            CONF_CONNECTION_MODE: final_mode,
            CONF_MINIAPP_URL: final_miniapp,
            CONF_REMOTE_MINIAPP_URL: final_remote_miniapp,
        },
    )


async def _step_credentials(
    session: SetupSession,
    *,
    has_existing_token: bool,
    existing_encrypted_token: str | None,
    default_pair: bool,
) -> tuple[str, str, TelegramBotClient, bool]:
    """Prompt for Bot Token and 1-click pairing option, verifying via ``getMe``."""
    errors: dict[str, str] | None = None
    pair_choice = default_pair

    while True:
        entries: list[ConfigEntry] = []
        if has_existing_token:
            entries.append(
                ConfigEntry(
                    key=SETUP_TOKEN_CONFIGURED_HINT,
                    type=ConfigEntryType.LABEL,
                    label=None,
                    description=None,
                    required=False,
                    category="bot",
                )
            )
        entries.extend(
            [
                ConfigEntry(
                    key=CONF_BOT_TOKEN,
                    type=ConfigEntryType.SECURE_STRING,
                    label=None,
                    description=None,
                    help_link=BOTFATHER_URL,
                    required=not has_existing_token,
                    category="bot",
                ),
                ConfigEntry(
                    key=SETUP_PAIR_VIA_TELEGRAM,
                    type=ConfigEntryType.BOOLEAN,
                    label=None,
                    description=None,
                    default_value=pair_choice,
                    required=False,
                    category="bot",
                ),
            ]
        )

        answers = await session.form(
            entries,
            step_id="credentials",
            errors=errors,
            last_step=False,
        )

        raw_token = answers.get(CONF_BOT_TOKEN)
        submitted_token = raw_token.strip() if isinstance(raw_token, str) else ""
        if SETUP_PAIR_VIA_TELEGRAM in answers:
            pair_choice = bool(answers[SETUP_PAIR_VIA_TELEGRAM])

        if submitted_token:
            bot_token = submitted_token
        elif isinstance(existing_encrypted_token, str) and existing_encrypted_token:
            bot_token = session.mass.config.decrypt_string(existing_encrypted_token)
        else:
            errors = {CONF_BOT_TOKEN: "Telegram Bot Token is required"}
            continue

        client = TelegramBotClient(session.mass.http_session, bot_token)
        try:
            profile = await client.get_me()
        except (TelegramAPIError, aiohttp.ClientError, TimeoutError) as err:
            errors = {CONF_BOT_TOKEN: f"Failed to verify Telegram bot token: {err}"}
            continue

        bot_username = str(profile.get("username") or "").strip()
        return bot_token, bot_username, client, pair_choice


async def _step_connection(
    session: SetupSession,
    *,
    existing_allowed: str,
    existing_mode: str,
    existing_miniapp: str,
    existing_remote_miniapp: str,
    has_saved_miniapp: bool,
    existing_mount: str,
    pairing_timed_out: bool,
) -> tuple[str, str, str, str]:
    """Show auto-detected endpoint summary, editable Mini App URLs, and contextual alerts."""
    errors: dict[str, str | SetupFlowError] | None = None
    mode = existing_mode
    allowed_ids = existing_allowed
    (
        summary,
        detected_mode,
        detected_direct_url,
        publish_ip,
        publish_ip_ok,
    ) = _detect_connection_state(
        session.mass,
        mount_path=existing_mount,
        explicit_url=existing_miniapp,
    )
    miniapp_url = (
        existing_miniapp if has_saved_miniapp else (existing_miniapp or detected_direct_url)
    )
    remote_miniapp_url = (
        "" if _https_host(existing_remote_miniapp) == PROJECT_HOST else existing_remote_miniapp
    )

    while True:
        entries = _build_connection_entries(
            mode=mode,
            miniapp_url=miniapp_url,
            remote_miniapp_url=remote_miniapp_url,
            allowed_ids=allowed_ids,
            detected_mode=detected_mode,
            pairing_timed_out=pairing_timed_out,
            publish_ip=publish_ip,
            publish_ip_ok=publish_ip_ok,
        )
        answers = await session.form(
            entries,
            step_id="connection",
            errors=errors,
            last_step=True,
            translation_params=[summary],
        )

        raw_mode = answers.get(CONF_CONNECTION_MODE)
        if isinstance(raw_mode, str) and raw_mode in CONNECTION_MODES:
            mode = raw_mode
        raw_miniapp = answers.get(CONF_MINIAPP_URL)
        miniapp_url = raw_miniapp.strip() if isinstance(raw_miniapp, str) else ""
        raw_remote = answers.get(CONF_REMOTE_MINIAPP_URL)
        remote_miniapp_url = raw_remote.strip() if isinstance(raw_remote, str) else ""
        raw_allowed = answers.get(CONF_ALLOWED_USER_IDS)
        allowed_ids = raw_allowed.strip() if isinstance(raw_allowed, str) else ""

        try:
            parse_allowed_user_ids(allowed_ids)
        except ValueError as err:
            errors = {CONF_ALLOWED_USER_IDS: str(err)}
            continue

        if miniapp_url and _https_host(miniapp_url) in (None, PROJECT_HOST):
            errors = {
                CONF_MINIAPP_URL: (
                    "Use the direct HTTPS URL of your MA server without Home Assistant Ingress."
                )
            }
            continue

        remote_host = _https_host(remote_miniapp_url)
        if remote_miniapp_url and (
            not remote_host or "#" in remote_miniapp_url or "?" in remote_miniapp_url
        ):
            errors = {
                CONF_REMOTE_MINIAPP_URL: SetupFlowError(
                    "Enter an HTTPS address without Ingress, query parameters or a fragment.",
                    translation_key="invalid_remote_host",
                    translation_owner="provider.telegram",
                )
            }
            continue

        project_host = remote_host == PROJECT_HOST
        if project_host:
            remote_miniapp_url = ""
        if not remote_miniapp_url and mode in (CONNECTION_MODE_AUTO, CONNECTION_MODE_REMOTE_ACCESS):
            if answers.get(SETUP_USE_HOSTED_MINIAPP) is True:
                remote_miniapp_url = DEFAULT_HOSTED_MINIAPP_URL
            elif mode == CONNECTION_MODE_REMOTE_ACCESS or project_host:
                errors = {
                    CONF_REMOTE_MINIAPP_URL: SetupFlowError(
                        "Enter your own HTTPS URL or agree to use GitHub Pages.",
                        translation_key="remote_host_required",
                        translation_owner="provider.telegram",
                    )
                }
                continue

        return allowed_ids, mode, miniapp_url, remote_miniapp_url


def _https_host(url: str) -> str | None:
    """Return a normalized host for a usable HTTPS address."""
    if not is_direct_https_url(url) or "\\" in url or any(c.isspace() for c in url):
        return None
    try:
        parsed = URL(url)
        if parsed.user is not None or not parsed.host:
            return None
        return parsed.host.rstrip(".")
    except ValueError:
        return None


def _build_connection_entries(
    *,
    mode: str,
    miniapp_url: str,
    remote_miniapp_url: str,
    allowed_ids: str,
    detected_mode: str,
    pairing_timed_out: bool,
    publish_ip: str | None,
    publish_ip_ok: bool,
) -> list[ConfigEntry]:
    """Assemble contextual alert banners and connection inputs cleanly without literals."""
    entries: list[ConfigEntry] = []
    if pairing_timed_out and not allowed_ids:
        entries.append(
            ConfigEntry(
                key=SETUP_PAIRING_TIMEOUT_ALERT,
                type=ConfigEntryType.ALERT,
                label=None,
                description=None,
                help_link=USERINFOBOT_URL,
                required=False,
                category="bot",
            )
        )
    if detected_mode == CONNECTION_MODE_BOT_ONLY:
        entries.append(
            ConfigEntry(
                key=SETUP_REMOTE_ACCESS_HINT,
                type=ConfigEntryType.ALERT,
                label=None,
                description=None,
                help_link=DOCS_CONFIG_URL,
                required=False,
                category="miniapp",
            )
        )
    if CONNECTION_MODE_REMOTE_ACCESS in {detected_mode, mode}:
        entries.append(
            ConfigEntry(
                key=SETUP_REMOTE_MINIAPP_URL_ALERT,
                type=ConfigEntryType.ALERT,
                label=None,
                description=None,
                help_link=DOCS_MINIAPP_URL,
                required=False,
                category="miniapp",
            )
        )
    if publish_ip and not publish_ip_ok:
        entries.append(
            ConfigEntry(
                key=SETUP_DOCKER_IP_ALERT,
                type=ConfigEntryType.ALERT,
                label=None,
                description=None,
                translation_params=[publish_ip],
                required=False,
                category="miniapp",
            )
        )

    entries.extend(
        [
            ConfigEntry(
                key=CONF_CONNECTION_MODE,
                type=ConfigEntryType.STRING,
                label=None,
                description=None,
                default_value=mode,
                options=[ConfigValueOption(value=opt) for opt in CONNECTION_MODES],
                help_link=DOCS_CONFIG_URL,
                required=False,
                category="miniapp",
            ),
            ConfigEntry(
                key=CONF_MINIAPP_URL,
                type=ConfigEntryType.STRING,
                label=None,
                description=None,
                default_value=miniapp_url,
                help_link=DOCS_MINIAPP_URL,
                required=False,
                category="miniapp",
            ),
            ConfigEntry(
                key=CONF_REMOTE_MINIAPP_URL,
                type=ConfigEntryType.STRING,
                label=None,
                description=None,
                default_value=remote_miniapp_url,
                help_link=DOCS_MINIAPP_URL,
                required=False,
                category="miniapp",
            ),
            ConfigEntry(
                key=SETUP_USE_HOSTED_MINIAPP,
                type=ConfigEntryType.BOOLEAN,
                label=None,
                description=None,
                default_value=False,
                help_link=DOCS_MINIAPP_URL,
                required=False,
                category="miniapp",
            ),
            ConfigEntry(
                key=CONF_ALLOWED_USER_IDS,
                type=ConfigEntryType.STRING,
                label=None,
                description=None,
                default_value=allowed_ids,
                help_link=USERINFOBOT_URL,
                required=False,
                category="bot",
            ),
        ]
    )
    return entries


async def _wait_for_pairing(client: TelegramBotClient, pairing_code: str) -> int:
    """Poll ``getUpdates`` for ``/start <pairing_code>`` and return the sender's user ID."""
    offset: int | None = None
    with contextlib.suppress(TelegramAPIError, aiohttp.ClientError, TimeoutError):
        backlog = await client.get_updates(timeout=0, allowed_updates=("message",))
        for item in backlog:
            update_id = item.get("update_id")
            if isinstance(update_id, int):
                offset = update_id + 1

    while True:
        try:
            updates = await client.get_updates(
                offset=offset,
                timeout=10,
                allowed_updates=("message",),
            )
        except asyncio.CancelledError:
            raise
        except TelegramAPIError, aiohttp.ClientError, TimeoutError:
            await asyncio.sleep(2.0)
            continue

        for update in updates:
            update_id = update.get("update_id")
            if isinstance(update_id, int):
                offset = update_id + 1

            message = update.get("message")
            if not isinstance(message, dict):
                continue
            sender = message.get("from")
            sender_id = sender.get("id") if isinstance(sender, dict) else None
            if not isinstance(sender_id, int) or sender_id <= 0:
                continue

            parts = str(message.get("text") or "").strip().split(maxsplit=1)
            cmd = parts[0].split("@", maxsplit=1)[0].lower() if parts else ""
            arg = parts[1].strip() if len(parts) > 1 else ""
            if cmd == "/start" and arg == pairing_code:
                chat = message.get("chat")
                chat_id = chat.get("id") if isinstance(chat, dict) else None
                if isinstance(chat_id, int):
                    with contextlib.suppress(TelegramAPIError, aiohttp.ClientError, TimeoutError):
                        await client.send_message(
                            chat_id,
                            "Paired with Music Assistant! Return to Music Assistant to finish setup.",
                        )
                return sender_id


def _detect_connection_state(
    mass: MusicAssistant,
    *,
    mount_path: str,
    explicit_url: str,
) -> tuple[str, str, str, str | None, bool]:
    """Inspect MA URLs, Remote Access, and LAN streamserver IP for the setup UI."""
    webserver = getattr(mass, "webserver", None)
    raw_external = getattr(webserver, "external_url", None)
    external_url = raw_external if isinstance(raw_external, str) else None
    remote_access = getattr(webserver, "remote_access", None)
    raw_remote_id = getattr(remote_access, "remote_id", None)
    remote_id = raw_remote_id if isinstance(raw_remote_id, str) else None
    raw_connected = getattr(remote_access, "is_connected", False)
    remote_connected = raw_connected if isinstance(raw_connected, bool) else False

    streams = getattr(mass, "streams", None)
    raw_publish_ip = getattr(streams, "publish_ip", None)
    publish_ip = (
        raw_publish_ip.strip()
        if isinstance(raw_publish_ip, str) and raw_publish_ip.strip()
        else None
    )
    publish_ip_ok = diagnose_publish_ip(publish_ip)[0] if publish_ip else True

    clean_explicit = explicit_url.strip()
    clean_external = (external_url or "").strip().rstrip("/")
    clean_mount = normalize_mount_path(mount_path)
    if is_direct_https_url(clean_explicit):
        return (
            f"Direct HTTPS ({clean_explicit})",
            CONNECTION_MODE_DIRECT_HTTPS,
            clean_explicit,
            publish_ip,
            publish_ip_ok,
        )
    if is_direct_https_url(clean_external):
        direct_url = f"{clean_external}{clean_mount}/app"
        return (
            f"Direct HTTPS ({direct_url})",
            CONNECTION_MODE_DIRECT_HTTPS,
            direct_url,
            publish_ip,
            publish_ip_ok,
        )
    if remote_id and remote_connected:
        return (
            "Remote Access (WebRTC)",
            CONNECTION_MODE_REMOTE_ACCESS,
            "",
            publish_ip,
            publish_ip_ok,
        )

    if remote_id and not remote_connected:
        summary = "Bot-only (enable Remote Access in MA Network settings for zero-config Mini App)"
    else:
        summary = "Bot-only (no external HTTPS URL or active Remote Access detected)"
    return summary, CONNECTION_MODE_BOT_ONLY, "", publish_ip, publish_ip_ok


def _load_existing_state(
    session: SetupSession,
) -> tuple[str, str, str, str, str, str | None, bool]:
    """Load stored values when reconfiguring an existing provider instance."""
    instance_id = session.context.instance_id
    if not instance_id:
        return "", CONNECTION_MODE_AUTO, "", "", DEFAULT_MOUNT_PATH, None, False

    raw_conf: Any = session.mass.config.get(f"{CONF_PROVIDERS}/{instance_id}")
    if not isinstance(raw_conf, dict):
        return "", CONNECTION_MODE_AUTO, "", "", DEFAULT_MOUNT_PATH, None, False

    values = raw_conf.get("values")
    setup_data = raw_conf.get("setup_data")
    allowed = ""
    mode = CONNECTION_MODE_AUTO
    miniapp = ""
    remote_miniapp = ""
    mount = DEFAULT_MOUNT_PATH
    has_saved_miniapp = False
    if isinstance(values, dict):
        raw_allowed = values.get(CONF_ALLOWED_USER_IDS)
        if isinstance(raw_allowed, str):
            allowed = raw_allowed
        raw_mode = values.get(CONF_CONNECTION_MODE)
        if isinstance(raw_mode, str) and raw_mode in CONNECTION_MODES:
            mode = raw_mode
        if CONF_MINIAPP_URL in values:
            has_saved_miniapp = True
            raw_miniapp = values.get(CONF_MINIAPP_URL)
            if isinstance(raw_miniapp, str):
                miniapp = raw_miniapp
        if CONF_REMOTE_MINIAPP_URL in values:
            raw_remote = values.get(CONF_REMOTE_MINIAPP_URL)
            if isinstance(raw_remote, str):
                remote_miniapp = raw_remote
        raw_mount = values.get(CONF_MOUNT_PATH)
        if isinstance(raw_mount, str) and raw_mount.strip():
            mount = raw_mount

    encrypted_token: str | None = None
    if isinstance(setup_data, dict):
        raw_token = setup_data.get(CONF_BOT_TOKEN)
        if isinstance(raw_token, str) and raw_token:
            encrypted_token = raw_token

    return (
        allowed,
        mode,
        miniapp,
        remote_miniapp,
        mount,
        encrypted_token,
        has_saved_miniapp,
    )
