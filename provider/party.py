"""Party Mode guest access module backed by Music Assistant ``guest_access`` and ``party``."""

from __future__ import annotations

import inspect
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, quote, urlparse

from music_assistant_models.enums import MediaType, QueueOption
from music_assistant_models.errors import InvalidDataError, MusicAssistantError

from music_assistant.helpers import guest_access

from .constants import (
    DEFAULT_PARTY_EXPIRY_HOURS,
    MA_PARTY_GUEST_USERNAME,
    PARTY_GUEST_DISPLAY_NAME,
    PARTY_GUEST_USERNAME,
    PARTY_START_PREFIX,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from music_assistant.mass import MusicAssistant

_DIRECT_FALLBACK_HOSTS = frozenset({"app.music-assistant.io", "localhost", "127.0.0.1"})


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


def extract_join_code_from_url(url: str) -> str:
    """Extract the ``join`` parameter from a URL query string or fragment."""
    if not url:
        return ""
    parsed = urlparse(url)
    for raw_params in (parsed.query, parsed.fragment):
        if not raw_params:
            continue
        values = parse_qs(raw_params, keep_blank_values=False).get("join")
        if values:
            return values[0].strip()
    return ""


class PartyAccess:
    """Own Party Mode join codes, status inspection, Web Party links, and guest queue policies."""

    def __init__(
        self,
        mass: MusicAssistant,
        *,
        get_bot_username: Callable[[], str | None],
        get_miniapp_url: Callable[[], str],
        is_enabled: Callable[[], bool],
    ) -> None:
        """Bind Party Mode operations to the Music Assistant instance and provider config hooks."""
        self._mass = mass
        self._get_bot_username = get_bot_username
        self._get_miniapp_url = get_miniapp_url
        self._is_enabled = is_enabled

    async def create_session(
        self,
        *,
        expiry_hours: int = DEFAULT_PARTY_EXPIRY_HOURS,
    ) -> dict[str, Any]:
        """Reuse MA party plugin session when active, else create a Telegram guest join code."""
        if not self._is_enabled():
            raise InvalidDataError("Party Mode is disabled")
        ma_party_url = await self._mint_ma_party_url()
        if ma_party_url:
            ma_code = extract_join_code_from_url(ma_party_url)
            return self._build_session_dict(
                code=ma_code,
                ma_party_active=True,
                candidate_web_url=ma_party_url,
                expires_in_hours=expiry_hours,
            )

        guest_user = await guest_access.get_or_create_guest_user(
            self._mass,
            PARTY_GUEST_USERNAME,
            PARTY_GUEST_DISPLAY_NAME,
        )
        code = await guest_access.get_or_create_join_code(
            self._mass,
            guest_user,
            expires_in_hours=expiry_hours,
            max_uses=0,
            device_name="Telegram Party Guest",
        )
        return self._build_session_dict(
            code=code,
            ma_party_active=False,
            expires_in_hours=expiry_hours,
        )

    async def get_status(self) -> dict[str, Any]:
        """Return active party code and links strictly read-only without minting new codes."""
        if not self._is_enabled():
            return self._inactive_status()

        ma_status = await self._read_ma_party_status()
        if ma_status is not None:
            return ma_status

        auth = self._mass.webserver.auth
        guest_user = await auth.get_user_by_username(PARTY_GUEST_USERNAME, include_disabled=False)
        if guest_user is None:
            return self._inactive_status()
        code = await auth.get_active_join_code(guest_user)
        if not isinstance(code, str) or not code:
            return self._inactive_status()
        return self._build_session_dict(code=code, ma_party_active=False)

    async def is_code_valid(self, code: str) -> bool:
        """Return True when Party Mode is enabled and ``code`` is an active guest join code."""
        if not self._is_enabled():
            return False
        clean_code = code.strip()
        if not clean_code:
            return False
        auth = self._mass.webserver.auth
        for username in (MA_PARTY_GUEST_USERNAME, PARTY_GUEST_USERNAME):
            try:
                guest_user = await auth.get_user_by_username(username, include_disabled=False)
            except InvalidDataError:
                continue
            if guest_user is None:
                continue
            expiry = await auth.get_join_code_expiry(clean_code, guest_user)
            if expiry is not None:
                return True
        return False

    async def revoke_session(self) -> dict[str, int]:
        """Revoke all active party join codes and guest access tokens for both guest accounts."""
        codes_revoked, tokens_revoked = await guest_access.revoke_guest_access(
            self._mass, PARTY_GUEST_USERNAME
        )
        try:
            ma_user = await self._mass.webserver.auth.get_user_by_username(
                MA_PARTY_GUEST_USERNAME, include_disabled=True
            )
        except InvalidDataError:
            ma_user = None
        if ma_user is not None and getattr(ma_user, "username", None) == MA_PARTY_GUEST_USERNAME:
            ma_codes, ma_tokens = await guest_access.revoke_guest_access(
                self._mass, MA_PARTY_GUEST_USERNAME
            )
            codes_revoked += ma_codes
            tokens_revoked += ma_tokens
        return {
            "codes_revoked": codes_revoked,
            "tokens_revoked": tokens_revoked,
        }

    def resolve_web_party_url(self, code: str, candidate_url: str = "") -> str:
        """Build the Web Party join URL, preferring Direct HTTPS when MA returns LAN/Remote."""
        candidate = candidate_url or self._safe_build_web_party_url(code)
        direct_origin = self._extract_direct_origin(self._get_miniapp_url())
        if direct_origin:
            if not candidate:
                return f"{direct_origin}/?join={quote(code, safe='')}"
            parsed = urlparse(candidate)
            candidate_host = (parsed.hostname or "").lower()
            if parsed.scheme != "https" or candidate_host in _DIRECT_FALLBACK_HOSTS:
                return f"{direct_origin}/?join={quote(code, safe='')}"
        return candidate

    async def add_to_queue(
        self,
        queue_id: str,
        uri: str,
        boost: bool = False,
    ) -> dict[str, Any]:
        """Allow scoped Telegram Party guests to request or boost a single track or radio item."""
        await self._ensure_active()
        target_queue_id = await self._resolve_target_queue_id(queue_id)
        await self._ensure_track_or_radio(uri)
        option = QueueOption.NEXT if boost else QueueOption.ADD
        await self._mass.player_queues.play_media(
            queue_id=target_queue_id,
            media=uri,
            option=option,
        )
        return {"success": True, "queue_id": target_queue_id, "boost": boost}

    async def boost_queue_item(
        self,
        queue_id: str,
        queue_item_id: str,
    ) -> dict[str, Any]:
        """Allow scoped Telegram Party guests to move an upcoming queue item to play next."""
        await self._ensure_active()
        target_queue_id = await self._resolve_target_queue_id(queue_id)
        result = self._mass.player_queues.move_item(target_queue_id, queue_item_id, pos_shift=0)
        if inspect.isawaitable(result):
            await result
        return {
            "success": True,
            "queue_id": target_queue_id,
            "queue_item_id": queue_item_id,
        }

    def _build_session_dict(
        self,
        *,
        code: str,
        ma_party_active: bool,
        candidate_web_url: str = "",
        expires_in_hours: int | None = None,
    ) -> dict[str, Any]:
        """Assemble the canonical Party session status payload."""
        bot_username = self._get_bot_username()
        miniapp_url = self._get_miniapp_url()
        payload: dict[str, Any] = {
            "active": True,
            "code": code,
            "telegram_start_url": (
                f"https://t.me/{bot_username}?start={PARTY_START_PREFIX}{code}"
                if bot_username
                else ""
            ),
            "join_url": append_join_code_to_url(miniapp_url, code) if miniapp_url else "",
            "web_party_url": self.resolve_web_party_url(code, candidate_web_url),
            "ma_party_active": ma_party_active,
        }
        if expires_in_hours is not None:
            payload["expires_in_hours"] = expires_in_hours
        return payload

    def _inactive_status(self) -> dict[str, Any]:
        """Return the empty inactive Party status dictionary."""
        return {
            "active": False,
            "code": "",
            "telegram_start_url": "",
            "join_url": "",
            "web_party_url": "",
            "ma_party_active": False,
        }

    def _get_ma_party_provider(self) -> Any | None:
        """Return MA's built-in ``party`` plugin instance if loaded."""
        get_provider = getattr(self._mass, "get_provider", None)
        if not callable(get_provider):
            return None
        return get_provider("party")

    async def _read_ma_party_status(self) -> dict[str, Any] | None:
        """Inspect MA ``party`` plugin guest state read-only without creating new codes."""
        party_provider = self._get_ma_party_provider()
        if party_provider is None:
            return None
        cfg = getattr(party_provider, "config", None)
        cfg_getter = getattr(cfg, "get_value", None)
        if not callable(cfg_getter) or cfg_getter("enable_guest_access", False) is not True:
            return None
        ma_user = await self._mass.webserver.auth.get_user_by_username(
            MA_PARTY_GUEST_USERNAME, include_disabled=False
        )
        if ma_user is None:
            return None
        ma_code = await self._mass.webserver.auth.get_active_join_code(ma_user)
        if not isinstance(ma_code, str) or not ma_code:
            return None
        return self._build_session_dict(code=ma_code, ma_party_active=True)

    async def _mint_ma_party_url(self) -> str:
        """Call MA ``party`` plugin ``get_party_url`` only during explicit session creation."""
        party_provider = self._get_ma_party_provider()
        if party_provider is None:
            return ""
        get_party_url = getattr(party_provider, "get_party_url", None)
        if not inspect.iscoroutinefunction(get_party_url):
            return ""
        try:
            url = await get_party_url()
        except MusicAssistantError:
            return ""
        if not isinstance(url, str):
            return ""
        return url.strip() if extract_join_code_from_url(url) else ""

    async def _ensure_active(self) -> None:
        """Fail closed unless Party Mode is enabled and an active guest join code exists."""
        if not self._is_enabled():
            raise InvalidDataError("Party Mode is disabled")
        status = await self.get_status()
        if not status.get("active"):
            raise InvalidDataError("Party Mode session is not active")

    async def _resolve_target_queue_id(self, requested_queue_id: str) -> str:
        """Use MA ``party`` plugin player when active, otherwise require non-empty queue ID."""
        party_provider = self._get_ma_party_provider()
        if party_provider is not None:
            get_player = getattr(party_provider, "get_party_player", None)
            if inspect.iscoroutinefunction(get_player):
                party_queue_id = await get_player()
                if isinstance(party_queue_id, str) and party_queue_id:
                    return party_queue_id
        clean_id = requested_queue_id.strip()
        if not clean_id:
            raise InvalidDataError("Target queue_id is required")
        return clean_id

    async def _ensure_track_or_radio(self, uri: str) -> None:
        """Reject non-track/radio URIs so guests cannot replace playback with full albums."""
        music = getattr(self._mass, "music", None)
        getter = getattr(music, "get_item_by_uri", None)
        if not inspect.iscoroutinefunction(getter):
            return
        item = await getter(uri)
        if item is None:
            raise InvalidDataError(f"Unknown media item: {uri}")
        media_type = getattr(item, "media_type", None)
        if isinstance(media_type, MediaType) and media_type not in (
            MediaType.TRACK,
            MediaType.RADIO,
        ):
            raise InvalidDataError("Only tracks and radio stations can be requested in Party Mode")

    def _safe_build_web_party_url(self, code: str) -> str:
        """Build a Music Assistant web join URL without failing when remote access is absent."""
        try:
            return str(guest_access.build_join_url(self._mass, code) or "")
        except AttributeError, TypeError, ValueError:
            return ""

    def _extract_direct_origin(self, miniapp_url: str) -> str:
        """Return ``scheme://netloc`` when ``miniapp_url`` points directly to an MA HTTPS host."""
        clean = miniapp_url.strip()
        if not clean:
            return ""
        parsed = urlparse(clean)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not parsed.netloc or not host:
            return ""
        if host == "github.io" or host.endswith(".github.io") or "rid=" in parsed.fragment:
            return ""
        return f"{parsed.scheme}://{parsed.netloc}"


PartySessionManager = PartyAccess
