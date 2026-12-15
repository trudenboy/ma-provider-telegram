# `ma-provider-telegram` Architectural Specification (Variant C)

- **Status:** Stable (`v1.0.0` — Phases 1–4 implemented)
- **Target Platform:** Music Assistant `2.11+` (`PluginProvider`, `API_SCHEMA_VERSION = 99`) & Telegram Bot API `8.0`–`10.5`
- **Repository:** `trudenboy/ma-provider-telegram` (`community_catalog: true`)

---

## 1. Purpose & Product Positioning

`ma-provider-telegram` is a **Variant C** integration: a Music Assistant `PluginProvider` paired with a Telegram Mini App (TMA) frontend.

### Primary Use Cases (First-Class)
1. **Zero-install Remote Control inside Telegram:** Browse library, manage queues, control playback/volume, and switch/group MA speakers without opening a browser or installing a native companion app.
2. **Live Chat Control via Bot API 10.4 HTML Widgets:** Self-contained Now Playing widget inside chat messages (`sendWidget` / `editMessageWidgetData` / `answerWidgetQuery`).
3. **Party Mode Onboarding:** Issue scoped, short-lived MA guest `join_codes` to family or party guests via deep link / QR (`t.me/<bot>/app?startapp=...` or `showScanQrPopup`) and Bot API 10.0 Guest Mode (`@bot` in group chats).
4. **Foreground In-App Listening:** Stream audio to the active Mini App window via MA's Sendspin protocol (`sendspin` over WebRTC or `wss://<host>/sendspin`).

### Explicit Non-Goal (Platform Constraint)
* Replacing a native mobile music player for **background / lock-screen streaming on iOS/Android** inside the TMA WebView. Mobile OSes suspend `AudioContext` and WebRTC data channels when Telegram is backgrounded or locked, and Telegram WebView does not bridge `navigator.mediaSession` to OS lock-screen/Bluetooth controls.
* Exporting or sending downloadable audio files (`sendAudio`) from music providers — per Music Assistant's Usage Policy, the provider never writes or exports decoded provider audio as downloadable files; in-app listening uses foreground-only Sendspin streaming.

---

## 2. System Architecture

```text
┌───────────────────────────────────────────────────────────────────────────┐
│                         Music Assistant 2.11 Server                       │
│                                                                           │
│  ┌──────────────────────┐   self.mass.http_session   ┌─────────────────┐  │
│  │ TelegramProvider     │◄──────────────────────────►│ Telegram Bot    │  │
│  │ (PluginProvider)     │   HTTPS long-polling       │ API (10.5)      │  │
│  │  • polling loop      │   sendMessage / sendWidget └────────┬────────┘  │
│  │  • allowlist guard   │   editMessageWidgetData             │           │
│  │  • initData HMAC     │                                     │           │
│  │  • dynamic routes    │   register_dynamic_route            │           │
│  │    (/telegram/*)     │◄───┐                                │           │
│  └──────────┬───────────┘    │                                │           │
│             │                │                                ▼           │
│  ┌──────────▼───────────┐    │                     ┌───────────────────┐  │
│  │ MA Core Controllers  │    │                     │ Telegram Client   │  │
│  │ • players / queues   │    │                     │ • Chat Bot        │  │
│  │ • auth / join_codes  │    │                     │ • HTML Widget     │  │
│  │ • sendspin / streams │    │                     │   (QuickJS, 32KB) │  │
│  └──────────┬───────────┘    │                     │ • Mini App WebView│  │
│             │                │                     └─────────┬─────────┘  │
│  ┌──────────▼───────────┐    │                               │            │
│  │ Webserver & WebRTC   │    │  Transport B: Direct HTTPS    │            │
│  │ • /ws, /sendspin     │◄───┼───────────────────────────────┤            │
│  │ • /imageproxy        │    │  (wss://, https://)           │            │
│  │ • WebRTCGateway      │◄───┼───────────────────────────────┘            │
│  │   (ma-api, sendspin, │    │  Transport A: WebRTC DataChannels          │
│  │    http_proxy)       │    │  via wss://signaling.music-assistant.io/ws │
│  └──────────────────────┘    └────────────────────────────────────────────┘
```

---

## 3. Core Design Decisions

### 3.1. Zero External Bot SDK Dependency (`MA001` & `MA006` Compliance)
* Instead of pulling heavy third-party bot frameworks (which lag behind Bot API 10.4 `sendWidget` / `WidgetQuery` and create dependency conflicts or separate `ClientSession` pools), `provider/bot_api.py` implements a minimal async `TelegramBotClient` directly on top of **`self.mass.http_session`** (`aiohttp.ClientSession`).
* `provider/manifest.json` keeps `"requirements": []` in Phase 1, guaranteeing frictionless installation in the MA Community Catalog and strict compliance with `MA001` and `MA006`.

### 3.2. Dual-Transport Mini App Strategy
* **Origin Constraint (Bot API 10.2):** Telegram blocks `Telegram.WebApp` calls from origins that do not match the fixed HTTPS Mini App URL registered with `@BotFather`. Therefore, the Mini App SPA must always be served from a single fixed HTTPS origin (hosted static SPA or HTTPS reverse proxy on `/telegram/app`).
* **Transport A — MA 2.11 WebRTC Remote Access (Zero-Config):**
  * Uses MA's `WebRTCGateway` (`Remote ID` `MA-XXXX-XXXX` via `wss://signaling.music-assistant.io/ws`).
  * Multiplexes `ma-api` (JSON-RPC + `__chunk__` reassembly > 64 KiB), `sendspin`, and `http_proxy` (binary album art/assets without base64 bloat, `API_SCHEMA_VERSION >= 49`).
  * Caveat: Basic mode uses public STUN (`home-assistant.io`, `google`, `cloudflare`) and may fail under symmetric NAT / strict CGNAT without HA Cloud TURN.
* **Transport B — Direct HTTPS/WSS (Low-Latency / Reverse-Proxy Users):**
  * Connects directly to `wss://<host>/ws`, `wss://<host>/sendspin` (first auth frame `{"type": "auth", "token": ..., "client_id": ...}`), and `https://<host>/imageproxy`.
  * Eliminates ICE negotiation delays and iOS `WKWebView` WebRTC cold-start issues when the user already has a reverse proxy / tunnel.

### 3.3. Security Model
1. **Bot Token Storage:** Stored via `ConfigEntryType.SECURE_STRING` in MA config.
2. **Fail-Closed Bot Access:** `allowed_user_ids` defaults to empty (`""`). When empty, `_is_user_allowed()` returns `False` for every incoming update so an unconfigured bot never exposes a home MA instance.
3. **Telegram WebApp `initData` Validation:** `validate_webapp_init_data()` verifies the `WebAppData` HMAC-SHA256 signature and rejects stale `auth_date` timestamps (`> 86400s` by default).
4. **Client Credential Storage (Bot API 9.0):** Mini App stores MA JWTs and `Remote ID` in `Telegram.WebApp.SecureStorage` (iOS Keychain / Android Keystore) and UI/Sendspin `client_id` in `DeviceStorage`.
5. **MA RBAC & Guest Onboarding:** Uses MA 2.11 `join_codes` (`AuthenticationManager.generate_join_code`) and `guest_access` for Party Mode so guests receive time-bounded `GUEST`-scoped JWTs without sharing admin passwords.

### 3.4. Telegram Platform Integration Details
* **Viewport & Gestures (Bot API 8.0):** Call `ready()`, `expand()`, `disableVerticalSwipes()`, and `requestFullscreen()` (capability-checked); respect `--tg-safe-area-inset-*` and `--tg-content-safe-area-inset-*`.
* **Lifecycle Recovery:** Handle `activated` / `deactivated` events when minimized into Telegram's Mini App Bar to re-sync player/queue state and restore WebSocket/WebRTC connections.
* **HTML Widgets (Bot API 10.4):** Keep widget HTML payloads compact (`<= 32 KiB` raw, `<= 4 KiB` zlib), self-contained (inline CSS/JS, QuickJS sandbox, no network), and driven exclusively via `editMessageWidgetData` + `widget_query` callbacks.

---

## 4. Phased Implementation Roadmap

### Phase 1 — Foundation & Bot Scaffold (`v0.1.0`)
* `ma-provider-tools` registry integration (`community_catalog: true`, Python `3.14`).
* `TelegramProvider` (`PluginProvider`) lifecycle (`handle_async_init`, `unload`, `get_config_entries` + de-literalized `strings.json`).
* `TelegramBotClient` (long-polling `getUpdates`, `getMe`, `sendMessage`, Bot API 10.4 `sendWidget` / `editMessageWidgetData` / `answerWidgetQuery`) + `validate_webapp_init_data`.
* Fail-closed `allowed_user_ids` enforcement and `/start`, `/status` baseline commands.
* Dynamic webserver endpoints (`/telegram/health`, `/telegram/app`) serving the Mini App shell (`provider/miniapp/index.html`).

### Phase 2 — Mini App Remote Control, Onboarding & Dual Transport (`v0.2.0`)
* Implement `ma-api` WebSocket + WebRTC (`Remote ID` + binary `http_proxy`) transport client in Mini App.
* Implement 1-click Telegram pairing (`setup_flow.py`), `initData` HMAC-SHA256 auth bridge (`auth_bridge.py`), `SecureStorage` token caching, and `http_proxy` / `/imageproxy` artwork loader.
* Add players list, active queue management, library search/browse, playback/volume/grouping controls, and the **Telegram Connect** management page (`connect_page.py`).

### Phase 3 — In-App Sendspin Audio & Lifecycle Hardening (`v1.0.0`)
* Integrate lightweight browser Sendspin v1 player (`sendspin.js` over `sendspin` DataChannel / `wss://<host>/sendspin`) with explicit user-gesture unlock and foreground status indicator (`enable_sendspin`).
* Handle `activated` / `deactivated` and `visibilitychange` state resync and `AudioContext` recovery on iOS `WKWebView` and Android WebView.

### Phase 4 — Bot API 10.4 HTML Widgets & Party Mode (`v1.0.0`)
* Build compact Now Playing HTML Widget template (`widgets.py`) + debounced event-driven state publisher (`editMessageWidgetData`) + `widget_query` action dispatcher (`enable_widgets`).
* Integrate MA `join_codes` / `guest_access` flow (`party.py`) for Party Mode (`enable_party_mode`) with scoped `GUEST` JWTs via `/party` and `/start party_<code>`.
