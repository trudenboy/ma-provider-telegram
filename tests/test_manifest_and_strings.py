"""Tests for ``provider/manifest.json``, ``provider/config.py``, and ``provider/strings.json``."""

from __future__ import annotations

import json
from pathlib import Path

from music_assistant_models.enums import ProviderType
from music_assistant_models.provider import ProviderManifest

from provider import config as _config
from provider.config import build_config_entries

PROVIDER_DIR = Path(_config.__file__).resolve().parent
COMMON_CATEGORIES = {"server", "debug", "generic", "advanced"}


def test_manifest_parses_cleanly() -> None:
    """``manifest.json`` parses into ``ProviderManifest`` with empty requirements."""
    raw = (PROVIDER_DIR / "manifest.json").read_text(encoding="utf-8")
    manifest = ProviderManifest.from_json(raw)
    assert manifest.type is ProviderType.PLUGIN
    assert manifest.domain == "telegram"
    assert manifest.requirements == []
    assert manifest.multi_instance is False
    assert manifest.has_setup_flow is True


def test_strings_json_covers_all_config_entries_and_categories() -> None:
    """Every config entry and setup flow step is documented in ``strings.json``."""
    data = json.loads((PROVIDER_DIR / "strings.json").read_text(encoding="utf-8"))
    categories = data["config_categories"]
    config_entries = data["config_entries"]
    setup_flow = data["setup_flow"]

    for key, value in categories.items():
        assert isinstance(value, str), f"invalid category type for {key!r}"
        assert value.strip(), f"empty category label for {key!r}"

    assert setup_flow["credentials"]["title"]
    assert setup_flow["credentials"]["description"]
    assert setup_flow["pairing"]["title"]
    assert setup_flow["pairing"]["description"]
    assert setup_flow["connection"]["title"]
    assert setup_flow["connection"]["description"]
    assert config_entries["bot_token"]["label"]
    assert config_entries["bot_token"]["description"]
    assert config_entries["pair_via_telegram"]["label"]
    assert config_entries["pair_via_telegram"]["description"]
    for setup_key in (
        "setup_token_configured_hint",
        "setup_pairing_timeout_alert",
        "setup_remote_access_hint",
        "setup_remote_miniapp_url_alert",
        "setup_docker_ip_alert",
    ):
        assert config_entries[setup_key]["label"]

    ru_data = json.loads((PROVIDER_DIR / "translations" / "ru_RU.json").read_text(encoding="utf-8"))
    assert set(ru_data["config_categories"]) == set(categories)
    assert set(ru_data["config_entries"]) == set(config_entries)
    assert set(ru_data["setup_flow"]) == set(setup_flow)
    for key, val in config_entries.items():
        assert ru_data["config_entries"][key].get("label"), f"missing ru_RU label for {key!r}"
        if "options" in val:
            assert set(ru_data["config_entries"][key].get("options", {})) == set(val["options"])

    entries = build_config_entries()
    assert entries

    for entry in entries:
        assert entry.label is None, f"inline label on {entry.key!r}"
        assert entry.description is None, f"inline description on {entry.key!r}"
        assert entry.category in COMMON_CATEGORIES or entry.category in categories

        key = entry.translation_key or entry.key
        assert key in config_entries, f"missing strings.json entry for {key!r}"
        assert config_entries[key].get("label")
        assert config_entries[key].get("description")
        if entry.options:
            opt_labels = config_entries[key].get("options", {})
            for opt in entry.options:
                assert str(opt.value) in opt_labels, f"missing option {opt.value!r} for {key!r}"
