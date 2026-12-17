# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.2.1] - 2026-12-17

### Changed
- Remote Access setup now explains what the hosted Mini App can read. Enter your own HTTPS address or explicitly agree to use the project’s GitHub Pages site. The switch starts off each time you run setup. Updating alone leaves existing settings unchanged.

### Fixed
- Setup rejects incomplete Remote Access addresses and URLs with query parameters or fragments that would interfere with the connection.

## [1.2.0] - 2026-12-16

### Added
- Proactive provisioning of the dedicated non-admin `Telegram Mini App` (`USER` role) Music Assistant account on provider startup so administrators can configure player access filters or disable Mini App access in one click from **Settings → Users**.
- Optional per-device **Keep audio in background** Sendspin toggle (in the active Sendspin banner and Player Picker sheet, disabled by default) with recovery from OS audio interruptions.
- Media Session API integration for in-app Sendspin playback with track metadata, artwork, playback position, and lock-screen / media-key controls on supporting browsers.

### Changed
- Made the Remote Access Mini App HTTPS host (`CONF_REMOTE_MINIAPP_URL`) an explicit opt-in setting and updated the guided setup flow in **Auto** mode to pre-fill, explain, and allow editing or clearing the resolved Mini App URLs before saving.

### Security
- Lowered Mini App authentication tokens from administrator accounts to a dedicated non-admin `USER` account, automatically revoking legacy administrator Mini App tokens on re-authentication and rejecting disabled or administrator-elevated Mini App accounts.

## [1.1.0] - 2026-12-16

### Added
- Device-specific Mini App Sendspin player naming (`Telegram · <Name> (<Platform> · #<id>)`), persistent custom device renaming in the Player Picker, and a **This device** badge pinning the active client to the top.
- Queue transfer between Music Assistant players in both the Telegram bot (`/transfer`, plus inline `⇄` transfer controls on `/now` and `/widget`) and the Mini App (**Transfer** button on the Queue tab and `⇄` action buttons in the Player Picker).
- Native Party Mode guest experience inside the Telegram Mini App with live **Party Mode** banner, remaining Add / Boost / Skip rate-limit token counts, track request/boost/skip actions, **Guest** and **Boosted** queue badges, and Sendspin listen-in synchronization.

### Changed
- Integrated Telegram Party Mode with Music Assistant's built-in `party` plugin to reuse its active guest join code when enabled (falling back cleanly to the dedicated Telegram guest account), and added **Open Web Party Mode** links across bot `/party` replies, guest welcome messages, and the **Telegram Connect** page.
- Moved `CONF_ENABLE_WIDGETS` (`/widget`) under **Advanced** settings, disabled it by default, and marked it experimental (using an auto-updating live chat card fallback when Telegram rejects Bot API 10.4 `sendWidget`).
- Converted Mini App scripts into native ES modules loaded via a shared asset manifest, separated `Direct` WebSocket and `WebRTC` transport/storage handling from UI code, and simplified in-app Sendspin audio playback to reliable solo foreground playout.
- Consolidated Telegram chat commands, inline pickers, queue transfer actions, and live Now Playing widgets under a single per-chat session handler, and restricted the **Telegram Connect** admin page to users with provider-configuration permissions.

### Fixed
- Updated Bot API 10.4 `/widget` requests (`sendWidget` and `editMessageWidgetData`) and inline widget script handlers to use top-level `html`, `allow_queries`, and `chat_data` fields so `/widget` renders and updates cleanly on supporting clients.
- Prevented Party Mode guest sessions from overwriting saved Mini App credentials and automatically re-authenticated stale tokens with Telegram `initData` instead of prompting allowed users for a password or Party ID.
- Derived Direct HTTPS Web Party links from the configured Direct HTTPS server origin instead of `app.music-assistant.io` when Music Assistant Remote Access is also active.
- Fixed Direct WebSocket re-login after expired credentials, prevented unwanted reconnect loops during manual login or missing `Remote ID`, kept access tokens out of `localStorage` when Telegram `SecureStorage` is active, and normalized `/telegram`, `/telegram/`, and `/telegram/app/` HTTP routing.
- Switched `/players` and `/transfer` buttons to compact indexed callbacks so long player IDs fit Telegram's 64-byte limit, kept live Now Playing widgets synchronized when switching or transferring players, and enforced track/radio-only targets on Telegram Party guest add/boost requests.
- Flushed active Web Audio buffers cleanly on Sendspin `stream/clear` and `stream/end`, reported background unavailability to Music Assistant, emitted `client/goodbye` on stop, and unlocked `AudioContext` synchronously when tapping **Listen Here**.
- Blocked selecting or transferring queues to offline/disabled players (including disconnected Mini App Sendspin players) across the Mini App and Telegram bot, and visually marked offline players with an **Offline** badge and dimmed row state.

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
