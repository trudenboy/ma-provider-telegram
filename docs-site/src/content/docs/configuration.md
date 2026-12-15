---
title: Configuration
description: How to set up the Telegram plugin provider and Mini App in Music Assistant
---

## Prerequisites

1. Create a Telegram bot via [@BotFather](https://t.me/BotFather) (`/newbot`) and copy its **Bot Token**.
2. Choose how the Mini App will connect to Music Assistant (the setup wizard detects this automatically in `Auto` mode):
   - **Zero-Config Remote Access (recommended behind NAT / Home Assistant OS):** Enable Remote Access in Music Assistant 2.11+ (**Settings → Remote Access**). The Mini App opens from `https://trudenboy.github.io/ma-provider-telegram/app/#rid=MA-XXXX-XXXX` over MA's built-in WebRTC gateway — no domain, SSL certificate, or port forwarding required.
   - **Direct HTTPS (Reverse Proxy / Cloudflare Tunnel / Tailscale Funnel):** Set **External URL** in Music Assistant or specify a custom **Mini App HTTPS URL**.

> [!NOTE]
> **Home Assistant OS / HA Ingress:** Telegram WebView cannot open Home Assistant Ingress URLs directly because they require Home Assistant session cookies. Leave **Connection mode** on `Auto` (or select `Zero-Config Remote Access`) so Music Assistant automatically routes the Mini App through WebRTC instead of Ingress.

## 1-Click Setup Flow & User Invites

1. Add **Telegram** in **Music Assistant → Settings → Plugin Providers** and paste your **Bot Token**.
2. Keep **Pair my Telegram account in 1 click** enabled, open the generated `https://t.me/<bot>?start=pair_...` link, and press **Start** — Music Assistant automatically captures your numeric Telegram User ID without needing `@userinfobot`.
3. Confirm the auto-detected **Connection mode** and allowlist.
4. On startup, the plugin automatically calls `setMyCommands` and `setChatMenuButton` so the blue Mini App launch button appears directly inside your Telegram chat without manual `@BotFather` `/newapp` setup.
5. Open **Telegram Connect** from Music Assistant's sidebar (**Settings / Providers → Telegram Connect**) anytime to run self-diagnostics (including LAN `publish_ip` checks) or generate single-use 10-minute invite links for family members.

## Provider Settings

| Setting | Category | Default | Description |
| --- | --- | --- | --- |
| **Bot Token** | Bot | — | Secret token from `@BotFather` (`SECURE_STRING`, stored in `setup_data`). |
| **Allowed Telegram user IDs** | Bot | `""` | Comma- or whitespace-separated list of numeric Telegram user IDs. **Fail-closed:** if empty, all bot updates are ignored. |
| **Long-polling timeout (s)** | Bot (Advanced) | `30` | Timeout in seconds for Telegram `getUpdates` long polling (`5`–`50`). |
| **Connection mode** | Mini App | `auto` | `auto`, `remote_access` (WebRTC), `direct_https`, or `bot_only`. |
| **Mini App HTTPS URL (optional)** | Mini App | `""` | Optional custom HTTPS URL pointing to `/telegram/app`. Leave blank in `Auto` or `Remote Access` modes. |
| **Webserver mount path** | Mini App (Advanced) | `/telegram` | Path prefix mounted on Music Assistant's webserver (`/telegram/...`). |
| **Enable Now Playing HTML Widgets** | Features | `true` | Send and update interactive Bot API 10.4 HTML Widgets in chat. |
| **Enable Party Mode** | Features | `false` | Allow issuing short-lived MA guest `join_codes` for group/party sessions. |
| **Enable sendAudio fallback** | Features | `false` | Allow sending requested tracks as native Telegram audio messages for background/lock-screen listening. |
