---
title: Roadmap
description: Capabilities shipped in v0.2.0 and v1.0.0 plus architectural boundaries from SPEC.md.
---

This page tracks features shipped in `v0.2.0` and `v1.0.0`, alongside platform boundaries defined in [`SPEC.md`](https://github.com/trudenboy/ma-provider-telegram/blob/dev/SPEC.md).

## Shipped in v1.0.0

- **Bot API 10.4 Live Now Playing HTML Widgets (`enable_widgets`):** `/widget` sends a compact self-contained HTML card (`<= 32 KiB`) with debounced event-driven updates via `editMessageWidgetData`, `widget_query` action handling, and automatic `/now` fallback on older clients.
- **Party Mode & Guest Access (`enable_party_mode`):** `/party`, `/party stop`, `t.me/<bot>?start=party_<code>` guest deep links, `POST <mount_path>/party/join` (Direct HTTPS & WebRTC), and **Telegram Connect** Party Mode controls backed by Music Assistant `guest_access`.
- **In-App Sendspin Foreground Audio (`enable_sendspin`):** **Listen Here** toggle in the Mini App topbar (`sendspin.js` over `/sendspin` WSS or WebRTC `sendspin` DataChannel) with explicit user-gesture `AudioContext` unlock, `DeviceStorage` client IDs, and `activated` / `deactivated` / `visibilitychange` lifecycle recovery.

## Shipped in v0.2.0

- Long-polling Telegram Bot (`self.mass.http_session`, fail-closed `allowed_user_ids`)
- Guided 3-step `setup_flow` with 1-click Telegram pairing and `ru_RU` localization
- 4 connection modes (`Auto`, `Zero-Config Remote Access`, `Direct HTTPS`, `Bot Only`) with Home Assistant Ingress filtering
- Automatic `setMyCommands` and `setChatMenuButton` sync on startup
- Telegram Mini App remote control (Now Playing, Queue, Search & Recently Played, Player Picker, persistent mini-player bar, `X-Telegram-Init-Data` auth, `SecureStorage`, SHA-256 asset cache busting)
- Dual transport: Direct HTTPS/WSS and Zero-Config WebRTC (`ma-api` + `http_proxy` DataChannels via GitHub Pages)
- Built-in **Telegram Connect** management page inside Music Assistant with diagnostics (including Docker `publish_ip` check), 1-click 10-minute invite links, and user removal
- Chat-only playback controls (`/now`, `/players`, `/search`, `/invite`, `/status`, and inline keyboards)

## Explicit Platform & Policy Boundaries

- **Background mobile WebView streaming:** iOS `WKWebView` and Android WebView suspend `AudioContext` and WebRTC data channels when Telegram is backgrounded or locked; in-app Sendspin audio is foreground-only.
- **No `sendAudio` file export:** Per Music Assistant's Usage Policy, the provider never writes or exports decoded provider audio as downloadable files.
