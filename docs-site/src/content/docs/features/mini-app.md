---
title: Mini App Player & Remote
description: Dual-transport Telegram Mini App architecture, storage, and WebView audio constraints
---

## Overview

The Telegram Mini App provides a mobile-first Music Assistant remote control (`Now Playing`, `Queue`, `Search` & `Recently Played`, `Player Picker`, and persistent mini-player bar) inside Telegram (Bot API 8.0–10.5).

## Dual Transport

| Mode | When to use | Channels / Endpoints |
| --- | --- | --- |
| **WebRTC Remote Access** | Home MA behind NAT, Docker LAN, or HAOS without HTTPS reverse proxy | Hosted on GitHub Pages (`#rid=MA-XXXX-XXXX`), signaling via `wss://signaling.music-assistant.io/ws` → DataChannels `ma-api` (JSON-RPC) + `http_proxy` (artwork & `X-Telegram-Init-Data` auth) |
| **Direct HTTPS / WSS** | Reverse proxy, Cloudflare Tunnel, or Tailscale Funnel | Served directly from `/telegram/app` with `wss://<host>/ws`, `POST /telegram/auth`, and `/imageproxy/...` |

## Telegram Mini Apps Platform Integration

- **Fullscreen & Safe Areas (Bot API 8.0):** Uses `requestFullscreen()`, `disableVerticalSwipes()`, `safeAreaInset`, and `contentSafeAreaInset` so sliders and scrolling queues never accidentally collapse the Mini App sheet.
- **Lifecycle Sync:** Listens to `activated` events to reconnect sockets/WebRTC channels and resynchronize queue progress when returning from the Mini App Bar.
- **Credential Storage (Bot API 9.0):** Stores MA JWT tokens and `Remote ID` in `Telegram.WebApp.SecureStorage` (with `localStorage` fallback).
- **Verification & Cache Busting:** Mini App `initData` is signed with HMAC-SHA256 using `WebAppData` + bot token and validated server-side via `validate_webapp_init_data()`, and CSS/JS assets use SHA-256 `?v=<hash>` URLs so reverse proxies and WebViews never load stale bundles.

## Audio Playback Limitations in WebView

- **Remote control for MA speakers:** Works reliably regardless of phone screen state.
- **In-app Sendspin playback:** Intended for foreground Mini App listening. Both iOS `WKWebView` and Android WebView throttle or suspend `AudioContext` and WebRTC data channels when Telegram moves to the background or the screen locks, and Telegram WebView does not bridge `navigator.mediaSession` to OS lock-screen controls.
- **Background mobile fallback:** Use the bot's optional native `sendAudio` mode when you need lock-screen playback on the phone itself.
