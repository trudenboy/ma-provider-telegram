---
title: Configuration & Modes
description: Connection modes, Home Assistant Ingress behavior, complete provider settings reference, and external service disclosures.
---

## Connection Modes

The **Connection mode** setting (`connection_mode`, default `auto`) controls how Telegram launches the Mini App remote:

1. **Auto (`auto`)** — evaluates available transports in order:
   1. Valid explicit **Mini App HTTPS URL** or valid Music Assistant **External URL** (`https://...`, excluding Home Assistant Ingress) → uses **Direct HTTPS**.
   2. Otherwise, if MA 2.11 **Remote Access** is connected and has a `Remote ID` (`MA-XXXX-XXXX`) → uses **Zero-Config Remote Access**.
   3. Otherwise → falls back cleanly to **Bot Only** mode without failing startup.
2. **Zero-Config Remote Access (`remote_access`)** — points the Telegram Menu Button and `/start` button to `https://trudenboy.github.io/ma-provider-telegram/app/#rid=<Remote ID>&mount=<mount_path>`. Ideal behind CGNAT, Docker LANs, or Home Assistant OS without exposing HTTPS ports.
3. **Direct HTTPS (`direct_https`)** — points to your explicit **Mini App HTTPS URL** or `<External URL><mount_path>/app`. Best when you already run Nginx, Caddy, Traefik, Cloudflare Tunnel, or Tailscale Funnel.
4. **Bot Only (`bot_only`)** — disables the Mini App Menu Button and runs chat commands and inline keyboards only.

:::caution
**Home Assistant OS / HA Ingress:** Telegram WebView cannot open Home Assistant Ingress URLs (`/api/hassio_ingress/...`) because they require Home Assistant authentication cookies. `is_direct_https_url()` automatically rejects Ingress paths — leave **Connection mode** on `Auto` or choose `Zero-Config Remote Access`, or expose Music Assistant over a direct HTTPS URL.
:::

## Provider Settings

The table below matches `provider/config.py` and the guided setup flow (`provider/setup_flow.py`):

| Setting (`key`) | Category | Default | Description |
| --- | --- | --- | --- |
| **Bot Token** (`bot_token`) | Setup data | — | Secret HTTP API token from [@BotFather](https://t.me/BotFather), stored encrypted in MA `setup_data`. |
| **Allowed Telegram user IDs** (`allowed_user_ids`) | Bot | `""` | Comma- or whitespace-separated numeric Telegram user IDs. **Fail-closed:** empty denies everyone. |
| **Long-polling timeout (s)** (`poll_timeout`) | Bot (Advanced) | `30` | Timeout in seconds (`5`–`50`) for Telegram `getUpdates` long polling. |
| **Connection mode** (`connection_mode`) | Mini App | `auto` | One of `auto`, `remote_access`, `direct_https`, or `bot_only`. |
| **Mini App HTTPS URL (optional)** (`miniapp_url`) | Mini App | `""` | Custom `https://...` URL pointing to `/telegram/app` (must not be a Home Assistant Ingress path). Leave empty for `Auto` or `Remote Access`. |
| **Webserver mount path** (`mount_path`) | Mini App (Advanced) | `/telegram` | Route prefix registered on Music Assistant's internal webserver (`/telegram/app`, `/telegram/auth`, `/telegram/health`, etc.). |
| **Enable Now Playing HTML Widgets (Experimental)** (`enable_widgets`) | Advanced | `false` | Experimental: enables `/widget` for Bot API 10.4 HTML Widgets (falls back to an auto-updating live chat card when rejected by Telegram). |
| **Enable Party Mode** (`enable_party_mode`) | Features | `false` | Enables `/party`, guest join codes, and `t.me/<bot>?start=party_<code>` scoped `GUEST` sessions via `/telegram/party/join`. |
| **Enable in-app Sendspin audio** (`enable_sendspin`) | Features | `true` | Enables foreground-only **Listen Here** audio streaming inside the Mini App via Music Assistant's Sendspin protocol. |

## Startup Menu & Command Sync

When the provider initializes (and whenever you click **Sync Bot Menu & Commands** in [Telegram Connect](/ma-provider-telegram/features/telegram-connect/)), it calls:

- `setMyCommands` with `/start`, `/now`, `/players`, `/transfer`, `/search`, `/invite`, `/party`, `/status` (plus `/widget` when enabled).
- `setChatMenuButton` with a `web_app` launch button when a valid HTTPS or Remote Access Mini App URL is resolved, or `default` in `Bot Only` mode.

## Network & External Services

This provider never sends user data to third-party analytics or external backends. It contacts only:

- **`https://api.telegram.org`** — Telegram Bot API for long polling (`getUpdates`), messages, inline keyboards, commands, and Menu Button updates.
- **`https://telegram.org/js/telegram-web-app.js`** — official Telegram WebApp JS SDK, optionally cached in memory on `/telegram/telegram-web-app.js` and served only to the Mini App browser (never executed server-side).
- **`https://trudenboy.github.io/ma-provider-telegram/app/`** — optional static Mini App frontend used in **Zero-Config Remote Access** mode; the `#rid=<Remote ID>` hash fragment remains client-side in the browser and is never transmitted to GitHub Pages.
- **`wss://signaling.music-assistant.io/ws`** — official Music Assistant Remote Access WebRTC signaling server, contacted by the Mini App browser during WebRTC peer negotiation.
