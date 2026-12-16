"""Exchange verified Telegram Mini App initData for a Music Assistant JWT."""

from __future__ import annotations

import inspect
import json
import logging
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from music_assistant_models.auth import UserRole
from music_assistant_models.errors import InvalidDataError

from music_assistant.controllers.webserver.helpers.auth_middleware import (
    get_current_user as _ma_get_current_user,
)
from music_assistant.controllers.webserver.helpers.auth_middleware import (
    set_current_user as _ma_set_current_user,
)

from .bot_api import validate_webapp_init_data
from .constants import MINIAPP_DISPLAY_NAME, MINIAPP_USERNAME

if TYPE_CHECKING:
    from collections.abc import Iterator

    from music_assistant_models.auth import User

    from music_assistant.mass import MusicAssistant

LOGGER = logging.getLogger(__name__)


class TelegramAuthError(Exception):
    """Raised when Telegram Mini App authentication fails with an HTTP status code."""

    def __init__(self, status: int, message: str) -> None:
        """Initialize the authentication error."""
        self.status = status
        self.message = message
        super().__init__(message)


async def exchange_init_data_for_token(
    mass: MusicAssistant,
    *,
    init_data: str,
    bot_token: str,
    allowed_user_ids: frozenset[int],
) -> dict[str, Any]:
    """
    Validate Telegram WebApp ``initData`` and mint a non-admin Music Assistant JWT.

    Enforces ``allowed_user_ids`` fail-closed before resolving the dedicated
    ``telegram_miniapp`` account (``UserRole.USER``), revoking stale tokens for
    that Telegram user ID, and issuing a fresh short-lived JWT.
    """
    try:
        fields = validate_webapp_init_data(init_data, bot_token)
    except ValueError as err:
        raise TelegramAuthError(401, str(err)) from err

    tg_user_id = _extract_telegram_user_id(fields)
    if not allowed_user_ids or tg_user_id not in allowed_user_ids:
        raise TelegramAuthError(403, "Telegram user is not authorized")

    target_user = await _get_or_create_miniapp_user(mass)
    token_name = f"Telegram Mini App ({tg_user_id})"
    await _revoke_prior_tokens(mass, target_user, token_name)
    await _revoke_legacy_admin_tokens(mass, token_name)
    token = await mass.webserver.auth.create_token(
        target_user,
        name=token_name,
        is_long_lived=False,
    )
    return {
        "token": token,
        "username": target_user.username,
        "display_name": target_user.display_name or target_user.username,
        "telegram_user_id": tg_user_id,
        "role": target_user.role.value
        if isinstance(target_user.role, UserRole)
        else str(target_user.role),
        "ws_path": "/ws",
        "sendspin_path": "/sendspin",
    }


async def exchange_join_code_for_token(
    mass: MusicAssistant,
    *,
    join_code: str,
) -> dict[str, Any]:
    """Exchange a Party Mode ``join_code`` for a scoped Music Assistant ``GUEST`` JWT."""
    cleaned = join_code.strip()
    if not cleaned:
        raise TelegramAuthError(400, "join code is required")

    result = await mass.webserver.auth.exchange_join_code(cleaned)
    if not isinstance(result, dict) or not result.get("success") or not result.get("access_token"):
        err_msg = (
            result.get("error") if isinstance(result, dict) else getattr(result, "error", None)
        ) or "Invalid or expired join code"
        raise TelegramAuthError(401, str(err_msg))

    raw_user = result.get("user")
    user_info: dict[str, Any] = raw_user if isinstance(raw_user, dict) else {}
    return {
        "token": str(result["access_token"]),
        "username": str(user_info.get("username") or "guest"),
        "display_name": "Party Guest",
        "role": str(user_info.get("role") or UserRole.GUEST.value),
        "ws_path": "/ws",
        "sendspin_path": "/sendspin",
    }


async def ensure_miniapp_user_provisioned(mass: MusicAssistant) -> User | None:
    """
    Ensure the dedicated non-admin ``telegram_miniapp`` account exists in Music Assistant.

    :param mass: Active Music Assistant instance.
    :return: Existing or newly created ``User``, or ``None`` if auth is unavailable or failed.
    """
    webserver = getattr(mass, "webserver", None)
    auth = getattr(webserver, "auth", None)
    if (
        auth is None
        or not callable(getattr(auth, "get_user_by_username", None))
        or not callable(getattr(auth, "create_user", None))
    ):
        return None

    existing: User | None = await auth.get_user_by_username(
        MINIAPP_USERNAME,
        include_disabled=True,
    )
    if existing is not None:
        if existing.role == UserRole.ADMIN:
            LOGGER.warning(
                "Account '%s' has ADMIN role; Mini App sign-in will remain blocked "
                "until its role is changed to USER",
                MINIAPP_USERNAME,
            )
        return existing

    try:
        created = await _create_miniapp_user(auth)
    except (InvalidDataError, RuntimeError, ValueError) as err:
        LOGGER.warning("Failed to provision Telegram Mini App user '%s': %s", MINIAPP_USERNAME, err)
        return None
    LOGGER.info(
        "Provisioned non-admin Music Assistant user '%s' for Telegram Mini App",
        MINIAPP_USERNAME,
    )
    return created


def _extract_telegram_user_id(fields: dict[str, str]) -> int:
    """Parse the numeric Telegram user ID from validated ``initData`` fields."""
    raw_user = fields.get("user")
    if not raw_user:
        raise TelegramAuthError(400, "Missing Telegram user in initData")
    try:
        user_obj = json.loads(raw_user)
    except ValueError as err:
        raise TelegramAuthError(400, "Invalid Telegram user JSON in initData") from err
    if not isinstance(user_obj, dict):
        raise TelegramAuthError(400, "Missing Telegram user in initData")
    user_id = user_obj.get("id")
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise TelegramAuthError(400, "Missing Telegram user in initData")
    return user_id


async def _create_miniapp_user(auth: Any) -> User:
    """Create the dedicated non-admin Mini App account with ``USER`` role."""
    created: User = await auth.create_user(
        username=MINIAPP_USERNAME,
        role=UserRole.USER,
        display_name=MINIAPP_DISPLAY_NAME,
    )
    return created


async def _get_or_create_miniapp_user(mass: MusicAssistant) -> User:
    """Resolve the dedicated non-admin Mini App account, creating it with ``USER`` role if absent."""
    auth = mass.webserver.auth
    user: User | None = await auth.get_user_by_username(MINIAPP_USERNAME, include_disabled=True)
    if user is not None:
        if user.role == UserRole.ADMIN:
            raise TelegramAuthError(
                403,
                "Telegram Mini App account cannot have administrator privileges",
            )
        if not user.enabled:
            raise TelegramAuthError(403, "Telegram Mini App account is disabled")
        return user

    try:
        return await _create_miniapp_user(auth)
    except (InvalidDataError, RuntimeError, ValueError) as err:
        raise TelegramAuthError(
            503,
            f"Unable to provision Telegram Mini App user: {err}",
        ) from err


async def _revoke_legacy_admin_tokens(mass: MusicAssistant, token_name: str) -> None:
    """Best-effort revocation of legacy Mini App tokens previously minted for ADMIN users."""
    try:
        list_users_fn = getattr(mass.webserver.auth, "list_users", None)
        if list_users_fn is None:
            return
        maybe_users = list_users_fn()
        users = await maybe_users if inspect.isawaitable(maybe_users) else maybe_users
        if not isinstance(users, list):
            return
        for user in users:
            if getattr(user, "enabled", False) and getattr(user, "role", None) == UserRole.ADMIN:
                await _revoke_prior_tokens(mass, user, token_name)
    except (InvalidDataError, KeyError, RuntimeError, ValueError, TypeError, AttributeError) as err:
        LOGGER.debug("Skipping legacy admin token cleanup for %s: %s", token_name, err)


@contextmanager
def _as_user(user: User) -> Iterator[None]:
    """Temporarily set the task-local current user for sanctioned auth calls."""
    prev = _ma_get_current_user()
    _ma_set_current_user(user)
    try:
        yield
    finally:
        _ma_set_current_user(prev)


async def _revoke_prior_tokens(
    mass: MusicAssistant,
    user: User,
    token_name: str,
) -> None:
    """Best-effort cleanup of prior Mini App tokens for the same Telegram user."""
    try:
        with _as_user(user):
            existing = await mass.webserver.auth.get_user_tokens()
            for tok in existing:
                if tok.name == token_name:
                    await mass.webserver.auth.revoke_token(tok.token_id)
    except (InvalidDataError, KeyError, RuntimeError, ValueError) as err:
        LOGGER.warning("Failed to revoke prior Mini App token for %s: %s", token_name, err)
