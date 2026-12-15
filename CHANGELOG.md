# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.0] - 2026-12-15

### Added
- Party Mode guest access (`CONF_ENABLE_PARTY_MODE`) with `/party` and `/party stop` bot commands, `t.me/<bot>?start=party_<code>` guest deep links, scoped `GUEST` token exchange on `/telegram/party/join`, Mini App join-code login and Guest badge, and **Telegram Connect** Party Mode management controls.
- Bot API 10.4 live Now Playing HTML Widgets (`CONF_ENABLE_WIDGETS`) via `/widget` with event-driven `editMessageWidgetData` updates, interactive `widget_query` transport/volume controls, and automatic fallback to `/now` on unsupported clients.
- In-app foreground Sendspin audio streaming (`CONF_ENABLE_SENDSPIN`) via a **Listen Here** toggle in the Mini App topbar over both Direct WSS and WebRTC `sendspin` DataChannels, with persistent `DeviceStorage` client IDs and `activated`/`deactivated` lifecycle recovery.

### Changed
- Updated the GitHub Pages documentation workflow to also rebuild and publish the static Mini App bundle whenever Mini App assets change.
- Replaced the unimplemented `enable_send_audio` preview toggle with `enable_sendspin` (enabled by default) in alignment with Music Assistant's Usage Policy.

## [0.2.0] - 2026-12-15

### Added
- 1-click Telegram account pairing during setup ([provider/setup_flow.py](provider/setup_flow.py)) via deep link (`t.me/<bot>?start=pair_...`) with 2-minute timeout fallback and step-by-step setup guides linking to `@BotFather` and `@userinfobot`.
- Connection mode selector (`auto`, `remote_access`, `direct_https`, `bot_only`) with Home Assistant Ingress URL exclusion and automatic Bot Menu Button / command list synchronization on startup (`setMyCommands`, `setChatMenuButton`).
- Zero-Config Remote Access Mini App transport ([provider/miniapp/webrtc.js](provider/miniapp/webrtc.js)) over MA 2.11 WebRTC (`ma-api` + binary `http_proxy` DataChannels), header-based `X-Telegram-Init-Data` auth on `POST /telegram/auth`, bounded `Blob URL` artwork caching, and automated GitHub Pages static Mini App publishing (`https://trudenboy.github.io/ma-provider-telegram/app/`).
- Built-in **Telegram Connect** provider page inside Music Assistant ([provider/connect_page.py](provider/connect_page.py), manifest `"page"`) with live status, diagnostics (including Docker bridge `publish_ip` warning), 1-click single-use 10-minute invite links, allowed-user management, and manual bot menu sync.
- Chat-only playback controls (`/now` with interactive inline transport/volume keyboard, `/players`, `/search <query>`, `/invite`, and `callback_query` handling).
- Full Russian localization ([provider/translations/ru_RU.json](provider/translations/ru_RU.json)) and updated documentation (`configuration`, `mini-app`, `bot-and-widgets`).

### Fixed
- Load provider `strings.json` and translations explicitly on setup flow and provider initialization (`ensure_provider_strings_loaded`) so UI labels, descriptions, and localized strings render reliably in both community and local development installations.
- Updated [provider/manifest.json](provider/manifest.json) description and [README.md](README.md) to accurately reflect `v0.2.0` features and external hosts for Community Catalog admission.

## [0.1.0] - 2026-12-15

### Added
- Initial repository scaffold registered in `ma-provider-tools` (`telegram`, `plugin_provider`, `community_catalog`).
- Architectural specification ([SPEC.md](SPEC.md)) and contributor context ([CONTEXT.md](CONTEXT.md)) for Music Assistant 2.11 + Telegram Bot API 8.0–10.5.
- `TelegramProvider` (`PluginProvider`) with encrypted MA 2.11 `setup_flow` (`provider/setup_flow.py`), long-polling bot commands (`/start`, `/status`) via `self.mass.http_session`, fail-closed `allowed_user_ids` guard, and dynamic webserver routes (`/telegram/health`, `/telegram/app`, `/telegram/auth`, `/telegram/app.css`, `/telegram/app.js`, `/telegram/telegram-web-app.js`).
- Telegram Bot API client (`provider/bot_api.py`), `WebApp` `initData` HMAC-SHA256 validator, and auth bridge (`provider/auth_bridge.py`) issuing short-lived MA JWTs via `POST /telegram/auth` while revoking stale per-user Mini App tokens.
- Self-hosted `/telegram/telegram-web-app.js` proxy with fallback shim, `HEAD`/`GET` support, and automatic SHA-256 `?v=<hash>` cache busting for CSS/JS assets.
- Phase 2 Telegram Mini App remote control UI (`provider/miniapp/{index.html,app.css,app.js}`): Now Playing, Queue, Search & Recently Played, Player Picker, persistent Mini-Player bar, tactile press/loading feedback, `SecureStorage` token caching, and `/auth/login` browser fallback.
- De-literalized configuration schema (`provider/config.py`, `provider/strings.json`) and unit test suite covering manifest/strings parity, setup flow, Bot API, `initData` auth bridge, HTTP routes, and provider lifecycle.
