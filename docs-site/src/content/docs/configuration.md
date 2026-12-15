---
title: Configuration
description: How to set up the Telegram plugin provider and Mini App in Music Assistant
---

## Prerequisites

1. Create a Telegram bot via [@BotFather](https://t.me/BotFather) (`/newbot`) and copy its **Bot Token**.
2. Find your numeric Telegram User ID (e.g. via `@userinfobot` or `@RawDataBot`).
3. Choose how the Mini App will connect to Music Assistant:
   - **Zero-config Remote Access:** Enable Remote Access in Music Assistant 2.11+ (**Settings → Remote Access**) and note your `Remote ID` (`MA-XXXX-XXXX`).
   - **Direct HTTPS:** Expose Music Assistant over HTTPS (reverse proxy, Cloudflare Tunnel, or Tailscale Funnel) for `wss://<host>/ws` and `wss://<host>/sendspin`.

## Provider Settings

| Setting | Category | Default | Description |
| --- | --- | --- | --- |
| **Bot Token** | Bot | — | Secret token from `@BotFather` (`SECURE_STRING`). |
| **Allowed Telegram user IDs** | Bot | `""` | Comma- or whitespace-separated list of numeric Telegram user IDs. **Fail-closed:** if empty, all bot updates are ignored. |
| **Long-polling timeout (s)** | Bot (Advanced) | `30` | Timeout in seconds for Telegram `getUpdates` long polling (`5`–`50`). |
| **Mini App HTTPS URL** | Mini App | `""` | Fixed HTTPS origin registered in `@BotFather` (required by Telegram Bot API 10.2 origin checks). Leave empty until the Mini App SPA is hosted over HTTPS or exposed via your tunnel. |
| **Webserver mount path** | Mini App (Advanced) | `/telegram` | Path prefix mounted on Music Assistant's webserver (`http://<ma-host>:8095/telegram/...`). |
| **Enable Now Playing HTML Widgets** | Features | `true` | Send and update interactive Bot API 10.4 HTML Widgets in chat. |
| **Enable Party Mode** | Features | `false` | Allow issuing short-lived MA guest `join_codes` for group/party sessions. |
| **Enable sendAudio fallback** | Features | `false` | Allow sending requested tracks as native Telegram audio messages for background/lock-screen listening. |

## BotFather Origin Rule (Bot API 10.2+)

Starting with Telegram Bot API 10.2, `Telegram.WebApp` blocks API calls if the loaded page origin differs from the Mini App URL configured in `@BotFather`. Always host or reverse-proxy the Mini App at a single fixed HTTPS origin and connect to Music Assistant over WebRTC (`Remote ID`) or direct `wss://` rather than redirecting the WebView to a local LAN IP.
