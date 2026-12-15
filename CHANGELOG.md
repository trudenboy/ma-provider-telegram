# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-12-15

### Added
- Initial repository scaffold registered in `ma-provider-tools` (`telegram`, `plugin_provider`, `community_catalog`).
- Architectural specification ([SPEC.md](SPEC.md)) and contributor context ([CONTEXT.md](CONTEXT.md)) for Music Assistant 2.11 + Telegram Bot API 8.0–10.5.
- `TelegramProvider` (`PluginProvider`) skeleton with long-polling bot loop via `self.mass.http_session`, fail-closed `allowed_user_ids` guard, dynamic webserver routes (`/telegram/health`, `/telegram/app`), and `Bot API` client + `WebApp` `initData` HMAC-SHA256 validator.
- De-literalized configuration schema (`provider/config.py`, `provider/strings.json`) covering bot token, allowlist, Mini App URL, mount path, and feature toggles (HTML Widgets, Party Mode, `sendAudio` fallback).
- Self-contained Telegram Mini App HTML/JS shell (`provider/miniapp/index.html`) supporting fullscreen, safe-area insets, vertical swipe lock, and dual-transport selector (`WebRTC Remote ID` vs `Direct HTTPS`).
- Unit tests for manifest/strings parity, `initData` HMAC verification, `TelegramBotClient`, HTTP endpoints, allowlist enforcement, and provider lifecycle.
