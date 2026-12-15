---
title: Mini App Remote
description: Dual-transport Telegram Mini App UI, WebRTC Remote Access vs Direct HTTPS, initData HMAC authentication, and WebView behavior.
---

The Telegram Mini App provides a mobile-first Music Assistant remote inside Telegram (`provider/miniapp/{index.html,app.css,app.js,webrtc.js,sendspin.js}`).

## Interface Overview

- **Player Picker & Queue Transfer:** Select any Music Assistant speaker or sync group, identify your phone cleanly with a pinned **This device** badge and persistent custom device rename (`Telegram · <Name> (<Platform> · #<id>)`), or transfer the active queue (`⇄`) to another available speaker.
- **Listen Here (In-App Sendspin):** Toggle foreground audio playback directly inside the Mini App window (`sendspin.js`, controlled by `enable_sendspin`), including Party Mode listen-in synchronization when active.
- **Now Playing:** Album artwork, track/artist metadata, play/pause toggle, previous/next skip, seek bar, volume slider, and tactile press/loading feedback.
- **Queue:** Inspect upcoming tracks, see **Guest** / **Boosted** badges in Party Mode, boost tracks, jump playback, or tap **Transfer** to move the queue to another speaker.
- **Search & Recently Played:** Search your Music Assistant library and trigger tracks immediately (or request/boost tracks as a Party guest with live rate-limit token tracking).
- **Persistent Mini-Player Bar:** Quick transport controls visible across tabs.

## Dual Transport Architecture

| Transport | Used When | How Requests & Artwork Flow |
| --- | --- | --- |
| **WebRTC Remote Access** (`webrtc.js`) | Mode is `remote_access`, or `auto` with active MA Remote Access (`#rid=MA-XXXX-XXXX`) | Static app opens from `https://trudenboy.github.io/ma-provider-telegram/app/#rid=...&mount=/telegram`. Signaling goes through `wss://signaling.music-assistant.io/ws`; JSON-RPC API commands use the `ma-api` DataChannel (with `__chunk__` base64 framing), and auth/artwork requests use the binary `http_proxy` DataChannel (with `apiChannel` hex fallback). |
| **Direct HTTPS / WSS** | Mode is `direct_https`, or `auto` with External URL / custom HTTPS URL | Served directly from your MA webserver at `<mount_path>/app`, using `wss://<host>/ws`, `POST <mount_path>/auth`, and `/imageproxy/...` for artwork. |

## Authentication & Security

1. Telegram passes signed `Telegram.WebApp.initData` to the Mini App.
2. The Mini App sends `initData` in the **`X-Telegram-Init-Data`** HTTP header to `POST <mount_path>/auth` (avoiding empty HTTP body limitations inside MA's `WebRTCGateway._handle_http_proxy_request`).
3. `provider/auth_bridge.py` verifies the HMAC-SHA256 signature using `"WebAppData"` and your `bot_token`, checks `auth_date` freshness, enforces `allowed_user_ids` (fail-closed), revokes older tokens for that Telegram user, and mints a short-lived Music Assistant JWT (`ma-tg-<user_id>`).
4. **Party Mode Guest Join & Controls:** Guests arriving with `#join=<code>`, `?join=<code>`, or `start_param=party_<code>` (or entering a join code in the sign-in overlay) exchange the code via `POST <mount_path>/party/join` (`X-Telegram-Join-Code` header) for a scoped `GUEST` JWT without being added to `allowed_user_ids`. When Music Assistant's built-in `party` plugin is active, the Mini App automatically enables a guest Party Mode interface with Add / Boost / Skip controls, **Guest** and **Boosted** queue badges, live rate-limit token counts, and Sendspin listen-in support.
5. The Mini App caches the JWT and `Remote ID` in `Telegram.WebApp.SecureStorage` (Bot API 9.0) with `localStorage` fallback, and persists the Sendspin `client_id` in `DeviceStorage`. When opened in a standard browser outside Telegram, users can fall back to MA `/auth/login`.

## Telegram Platform Details & Caching

- **Fullscreen & Safe Areas (Bot API 8.0+):** Calls `requestFullscreen()`, `disableVerticalSwipes()`, and respects `safeAreaInset` / `contentSafeAreaInset` so sliders do not collapse the sheet.
- **Lifecycle Resync & Audio Recovery:** Subscribes to Telegram `activated` / `deactivated` and `visibilitychange` events to pause background timers/audio cleanly, reconnect dropped WebSocket/WebRTC transports, refresh state, and prompt to resume `AudioContext` when needed.
- **Asset Cache Busting:** Both the MA webserver (`provider/provider.py`) and the GitHub Pages build (`docs-site/scripts/copy-miniapp.mjs`) inject SHA-256 `?v=<10-hex>` query hashes into `app.css`, `webrtc.js`, `sendspin.js`, and `app.js` references so proxies and WebViews always load the latest bundle.
- **Self-Hosted SDK Proxy:** In Direct HTTPS mode, `<mount_path>/telegram-web-app.js` proxies and caches `https://telegram.org/js/telegram-web-app.js` with an offline shim fallback if Telegram's CDN is unreachable.

## WebView & Client Constraints

- **Remote control for MA speakers:** Works reliably regardless of whether your phone screen is on or locked — audio plays on your MA speakers.
- **Telegram Desktop on Linux:** Some Linux desktop Telegram builds render WebViews inside embedded browsers that stall on certain TLS/proxy configurations. If the Mini App shows a blank loading indicator on desktop Linux, use mobile Telegram, open the URL in a desktop browser, or control playback directly with [Bot & Chat Controls](/ma-provider-telegram/features/bot-commands/).
- **In-app mobile audio (foreground only):** The **Listen Here** Sendspin button streams PCM audio while the Mini App is open in the foreground. Both iOS `WKWebView` and Android WebView suspend `AudioContext` and background WebRTC channels when Telegram moves to the background or the screen locks; per Music Assistant's Usage Policy, downloadable `sendAudio` file export is intentionally not implemented.
