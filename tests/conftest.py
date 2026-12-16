"""Shared pytest fixtures for the Telegram plugin provider."""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest
from aiohttp import web
from music_assistant_models.config_entries import ConfigEntry, ProviderConfig
from music_assistant_models.enums import ConfigEntryType, ProviderType
from music_assistant_models.provider import ProviderManifest

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine


class FakeWebserver:
    """Minimal stand-in for ``mass.webserver`` capturing dynamic route registrations."""

    def __init__(self, base_url: str = "http://localhost:8095") -> None:
        """Initialize the fake webserver with an empty route list."""
        self.base_url = base_url
        self.external_url: str | None = None
        self.remote_access: Any = None
        self.auth: Any = None
        self.routes: list[tuple[str, Any, str]] = []

    def register_dynamic_route(
        self,
        path: str,
        handler: Callable[[web.Request], Coroutine[Any, Any, web.Response | web.StreamResponse]],
        method: str = "*",
    ) -> Callable[[], None]:
        """Record a dynamic route and return an unregister callback."""
        self.routes.append((path, handler, method))

        def _unregister() -> None:
            with contextlib.suppress(ValueError):
                self.routes.remove((path, handler, method))

        return _unregister


def build_aiohttp_app(fake_ws: FakeWebserver) -> web.Application:
    """Translate registered dynamic routes into an ``aiohttp.web.Application``."""
    app = web.Application()
    registered: set[tuple[str, str]] = set()
    for path, handler, method in fake_ws.routes:
        if path.endswith("/*"):
            stem = path[:-2]
            for route_path in (stem, f"{stem}/{{tail:.*}}"):
                if (method, route_path) not in registered:
                    app.router.add_route(method, route_path, handler)
                    registered.add((method, route_path))
        elif (method, path) not in registered:
            app.router.add_route(method, path, handler)
            registered.add((method, path))
    return app


def make_provider_config(values: dict[str, Any] | None = None) -> ProviderConfig:
    """Build a ``ProviderConfig`` instance populated with test string/bool/int entries."""
    entries: dict[str, ConfigEntry] = {}
    for key, val in (values or {}).items():
        if isinstance(val, bool):
            entry_type = ConfigEntryType.BOOLEAN
        elif isinstance(val, int):
            entry_type = ConfigEntryType.INTEGER
        else:
            entry_type = ConfigEntryType.STRING
        entries[key] = ConfigEntry(key=key, type=entry_type, label=key, value=val)
    return ProviderConfig(
        type=ProviderType.PLUGIN,
        domain="telegram",
        instance_id="telegram_test",
        name="Telegram",
        values=entries,
    )


def make_manifest() -> ProviderManifest:
    """Build a ``ProviderManifest`` matching ``provider/manifest.json``."""
    return ProviderManifest(
        type=ProviderType.PLUGIN,
        domain="telegram",
        name="Telegram",
        description="Telegram bot and Mini App plugin for Music Assistant.",
        codeowners=["@trudenboy"],
    )


@pytest.fixture
def fake_webserver() -> FakeWebserver:
    """Provide a fresh ``FakeWebserver`` instance."""
    return FakeWebserver()


@pytest.fixture
def mock_mass(fake_webserver: FakeWebserver) -> MagicMock:
    """Provide a lightweight mock ``MusicAssistant`` server double."""
    mass = MagicMock()
    mass.webserver = fake_webserver
    mass.cache = MagicMock()
    mass.config.get.return_value = {}
    mass.config.get_raw_provider_config_value.return_value = None
    mass.http_session = MagicMock()
    mass.players = MagicMock()
    mass.players.all_players.return_value = []
    mass.players.get_player = lambda pid, _raise_unavailable=False: next(
        (p for p in mass.players.all_players() if getattr(p, "player_id", None) == pid),
        None,
    )
    mass.players.get_active_queue = lambda player: mass.player_queues.get(
        getattr(player, "active_source", None) or getattr(player, "player_id", "")
    )
    mass.create_task = lambda coro: asyncio.create_task(coro)
    return mass
