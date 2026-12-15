"""Party Mode guest session management backed by Music Assistant ``guest_access``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from music_assistant_models.errors import InvalidDataError

from music_assistant.helpers import guest_access

from .constants import (
    DEFAULT_PARTY_EXPIRY_HOURS,
    PARTY_GUEST_DISPLAY_NAME,
    PARTY_GUEST_USERNAME,
    PARTY_START_PREFIX,
)

if TYPE_CHECKING:
    from music_assistant.mass import MusicAssistant


def append_join_code_to_url(miniapp_url: str, join_code: str) -> str:
    """Append ``join=<code>`` to a Mini App URL fragment cleanly."""
    clean_url = miniapp_url.strip()
    clean_code = join_code.strip()
    if not clean_url or not clean_code:
        return clean_url
    encoded = quote(clean_code, safe="")
    if "#" in clean_url:
        return f"{clean_url}&join={encoded}"
    return f"{clean_url}#join={encoded}"


class PartySessionManager:
    """Create, inspect, and revoke scoped Music Assistant guest sessions for Telegram."""

    async def create_party_session(
        self,
        mass: MusicAssistant,
        *,
        bot_username: str | None,
        miniapp_url: str,
        expiry_hours: int = DEFAULT_PARTY_EXPIRY_HOURS,
    ) -> dict[str, Any]:
        """Ensure the Telegram party guest account exists and return an active join code."""
        guest_user = await guest_access.get_or_create_guest_user(
            mass,
            PARTY_GUEST_USERNAME,
            PARTY_GUEST_DISPLAY_NAME,
        )
        code = await guest_access.get_or_create_join_code(
            mass,
            guest_user,
            expires_in_hours=expiry_hours,
            max_uses=0,
            device_name="Telegram Party Guest",
        )
        telegram_start_url = (
            f"https://t.me/{bot_username}?start={PARTY_START_PREFIX}{code}" if bot_username else ""
        )
        join_url = append_join_code_to_url(miniapp_url, code) if miniapp_url else ""
        return {
            "active": True,
            "code": code,
            "expires_in_hours": expiry_hours,
            "telegram_start_url": telegram_start_url,
            "join_url": join_url,
        }

    async def get_party_status(
        self,
        mass: MusicAssistant,
        *,
        bot_username: str | None,
        miniapp_url: str,
    ) -> dict[str, Any]:
        """Return active party code and shareable links if a guest session is active."""
        auth = mass.webserver.auth
        guest_user = await auth.get_user_by_username(PARTY_GUEST_USERNAME, include_disabled=False)
        if guest_user is None:
            return {"active": False, "code": "", "telegram_start_url": "", "join_url": ""}
        code = await auth.get_active_join_code(guest_user)
        if not code:
            return {"active": False, "code": "", "telegram_start_url": "", "join_url": ""}
        return {
            "active": True,
            "code": code,
            "telegram_start_url": (
                f"https://t.me/{bot_username}?start={PARTY_START_PREFIX}{code}"
                if bot_username
                else ""
            ),
            "join_url": append_join_code_to_url(miniapp_url, code) if miniapp_url else "",
        }

    async def is_party_code_valid(self, mass: MusicAssistant, code: str) -> bool:
        """Verify whether ``code`` corresponds to an active, unexpired party guest join code."""
        clean_code = code.strip()
        if not clean_code:
            return False
        auth = mass.webserver.auth
        try:
            guest_user = await auth.get_user_by_username(
                PARTY_GUEST_USERNAME, include_disabled=False
            )
        except InvalidDataError:
            return False
        if guest_user is None:
            return False
        expiry = await auth.get_join_code_expiry(clean_code, guest_user)
        return expiry is not None

    async def revoke_party_session(self, mass: MusicAssistant) -> dict[str, int]:
        """Revoke all active party join codes and guest access tokens."""
        codes_revoked, tokens_revoked = await guest_access.revoke_guest_access(
            mass, PARTY_GUEST_USERNAME
        )
        return {
            "codes_revoked": codes_revoked,
            "tokens_revoked": tokens_revoked,
        }
