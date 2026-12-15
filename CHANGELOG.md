# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-12-15

### Added
- Initial repository scaffold registered in `ma-provider-tools` (`telegram`, `plugin_provider`, `community_catalog`).
- Architectural specification ([SPEC.md](SPEC.md)) and contributor context ([CONTEXT.md](CONTEXT.md)) for Music Assistant 2.11 + Telegram Bot API 8.0–10.5.
- `TelegramProvider` (`PluginProvider`) with encrypted MA 2.11 `setup_flow` (`provider/setup_flow.py`), long-polling bot commands (`/start`, `/status`) via `self.mass.http_session`, fail-closed `allowed_user_ids` guard, and dynamic webserver routes (`/telegram/health`, `/telegram/app`, `/telegram/auth`, `/telegram/app.css`, `/telegram/app.js`, `/telegram/telegram-web-app.js`).
- Telegram Bot API client (`provider/bot_api.py`), `WebApp` `initData` HMAC-SHA256 validator, and auth bridge (`provider/auth_bridge.py`) issuing short-lived MA JWTs via `POST /telegram/auth` while revoking stale per-user Mini App tokens.
- Self-hosted `/telegram/telegram-web-app.js` proxy with fallback shim, `HEAD`/`GET` support, and automatic SHA-256 `?v=<hash>` cache busting for CSS/JS assets.
- Phase 2 Telegram Mini App remote control UI (`provider/miniapp/{index.html,app.css,app.js}`): Now Playing, Queue, Search & Recently Played, Player Picker, persistent Mini-Player bar, tactile press/loading feedback, `SecureStorage` token caching, and `/auth/login` browser fallback.
- De-literalized configuration schema (`provider/config.py`, `provider/strings.json`) and unit test suite covering manifest/strings parity, setup flow, Bot API, `initData` auth bridge, HTTP routes, and provider lifecycle.
