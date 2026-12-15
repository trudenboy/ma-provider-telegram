---
title: Mini App Player & Remote
description: Dual-transport Telegram Mini App architecture, storage, and WebView audio constraints
---

## Overview

The Telegram Mini App provides a mobile-first Music Assistant remote control and foreground Sendspin player inside Telegram (Bot API 8.0–10.5).

## Dual Transport

| Mode | When to use | Channels / Endpoints |
| --- | --- | --- |
| **WebRTC Remote Access** | Home MA behind NAT without port forwarding | `wss://signaling.music-assistant.io/ws` → DataChannels `ma-api`, `sendspin`, `http_proxy` |
| **Direct HTTPS / WSS** | Reverse proxy, Cloudflare Tunnel, or Tailscale | `wss://<host>/ws`, `wss://<host>/sendspin`, `https://<host>/imageproxy` |

## Telegram Mini Apps Platform Integration

- **Fullscreen & Safe Areas (Bot API 8.0):** Uses `requestFullscreen()`, `disableVerticalSwipes()`, `safeAreaInset`, and `contentSafeAreaInset` so sliders and scrolling queues never accidentally collapse the Mini App sheet.
- **Lifecycle Sync:** Listens to `activated` / `deactivated` events to reconnect sockets and resynchronize queue progress when returning from the Mini App Bar.
- **Credential Storage (Bot API 9.0):** Stores MA JWT tokens and `Remote ID` in `Telegram.WebApp.SecureStorage` (backed by iOS Keychain / Android Keystore), with `DeviceStorage` for stable Sendspin `client_id` and UI preferences.
- **Verification:** Mini App `initData` is signed with HMAC-SHA256 using `WebAppData` + bot token and validated server-side via `validate_webapp_init_data()`.

## Audio Playback Limitations in WebView

- **Remote control for MA speakers:** Works reliably regardless of phone screen state.
- **In-app Sendspin playback:** Works while the Mini App is visible in the foreground. Both iOS `WKWebView` and Android WebView throttle or suspend `AudioContext` and WebRTC data channels when Telegram moves to the background or the screen locks, and Telegram WebView does not bridge `navigator.mediaSession` to OS lock-screen controls.
- **Background mobile fallback:** Use the bot's optional native `sendAudio` mode when you need lock-screen playback on the phone itself.
