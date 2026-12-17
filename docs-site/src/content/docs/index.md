---
title: Telegram Provider for Music Assistant
description: Control Music Assistant from Telegram via a long-polling bot, Bot API 10.4 HTML Widgets, Party Mode, and a Mini App remote with in-app Sendspin audio.
---

<img src="https://raw.githubusercontent.com/trudenboy/ma-provider-telegram/dev/provider/icon.svg" alt="Telegram" style="width: 72px; float: right; margin: 0 0 1rem 1.5rem;" />

> Control Music Assistant 2.11+ from Telegram via a zero-webhook bot, interactive chat controls, Bot API 10.4 live HTML Widgets, Party Mode guest access, and a dual-transport Mini App remote with in-app Sendspin audio.

[![CI](https://github.com/trudenboy/ma-provider-telegram/actions/workflows/test.yml/badge.svg)](https://github.com/trudenboy/ma-provider-telegram/actions/workflows/test.yml)
[![Release](https://img.shields.io/github/v/release/trudenboy/ma-provider-telegram?display_name=tag)](https://github.com/trudenboy/ma-provider-telegram/releases/latest)
[![License](https://img.shields.io/github/license/trudenboy/ma-provider-telegram)](https://github.com/trudenboy/ma-provider-telegram/blob/dev/LICENSE)
[![Music Assistant](https://img.shields.io/badge/Music%20Assistant-provider-9070B8?logo=python&logoColor=white)](https://www.music-assistant.io/)
[![Stars](https://img.shields.io/github/stars/trudenboy/ma-provider-telegram?style=flat&logo=github)](https://github.com/trudenboy/ma-provider-telegram/stargazers)

<div class="topic-pills"> <code>music-assistant</code> <code>home-assistant</code> <code>python</code> <code>plugin-provider</code> <code>telegram</code> <code>telegram-bot</code> <code>telegram-mini-app</code> <code>webrtc</code> <code>smart-home</code> <code>remote-control</code></div>

Created and maintained by [TrudenBoy](https://github.com/TrudenBoy). Also available in [Русский](/ma-provider-telegram/ru/).

**Related providers:** [Web Kiosk](https://github.com/trudenboy/ma-provider-web-kiosk) · [FastMCP Server](https://github.com/trudenboy/ma-provider-mcp)

## What's Included in v1.0.0

- **Zero-webhook long polling:** Runs inside Music Assistant using `self.mass.http_session` against `api.telegram.org` — no public IP, webhook port, or external backend needed.
- **1-click Telegram pairing & guided setup:** Encrypted `Bot Token` storage, deep-link pairing (`t.me/<bot>?start=pair_...`) with 2-minute fallback, English and Russian (`ru_RU`) translations, and automatic `setMyCommands` + Menu Button sync.
- **Mini App remote & foreground Sendspin audio:** Now Playing, Queue, Search & Recently Played, Player Picker, persistent mini-player bar, **Listen Here** in-app Sendspin streaming, `activated`/`deactivated` lifecycle recovery, `SecureStorage` JWT caching, and `X-Telegram-Init-Data` HMAC-SHA256 validation.
- **Zero-Config Remote Access & Direct HTTPS:** Works either over Music Assistant 2.11 WebRTC (`#rid=MA-XXXX-XXXX` hosted on GitHub Pages) or directly through your HTTPS reverse proxy.
- **Built-in Telegram Connect page:** Native sidebar page inside Music Assistant with live status, self-diagnostics (including Docker bridge `publish_ip` checks), 1-click 10-minute invite links, Party Mode guest controls, and user allowlist management.
- **Interactive chat controls, HTML Widgets & Party Mode:** `/start`, `/status`, `/now` (inline transport & volume keyboard), `/widget` (Bot API 10.4 live Now Playing HTML Widget with `/now` fallback), `/players`, `/search <query>`, `/invite`, and `/party` (scoped `GUEST` access via `t.me/<bot>?start=party_<code>`) — fail-closed by default.

## Connection Modes at a Glance

| Mode | Best For | Mini App Transport | External Setup |
| --- | --- | --- | --- |
| **Auto** (`auto`) | Most installations | Direct HTTPS if configured, else WebRTC with a selected host, else Bot Only | Automatic detection |
| **Zero-Config Remote Access** (`remote_access`) | Home Assistant OS, Docker, CGNAT / home LAN without reverse proxy | Self-hosted bundle or GitHub Pages with consent (`#rid=MA-XXXX-XXXX`) over MA WebRTC DataChannels | Enable MA Remote Access |
| **Direct HTTPS** (`direct_https`) | Existing reverse proxy, Cloudflare Tunnel, or Tailscale Funnel | Served from `/telegram/app` with `wss://<host>/ws` and `/imageproxy` | HTTPS External URL |
| **Bot Only** (`bot_only`) | Chat commands only or restrictive desktop clients | Disabled (Menu Button & WebApp buttons cleared) | Bot Token only |

## Installation via Community Catalog

The provider targets Music Assistant 2.11+ and is packaged for the [Music Assistant Community Catalog](https://github.com/music-assistant/community-catalog).

1. Sign in to Music Assistant as an administrator and open **Settings → Marketplace**.
2. Enable the community catalog: click **Enable** on the card at the bottom of the **Discover** tab, or **Enable the community catalog** in the ⋮ menu, and confirm the prompt.
3. Open the **Plugins** tab, locate **Telegram** (marked **Community**), and click **Add** (or go to **Settings → Plugins → Add**).
4. Complete the 3-step guided setup flow.

:::note
If you later update Music Assistant, providers configured from the Community Catalog keep their settings across upgrades automatically.
:::

## Next Steps

- Follow the [Quick Start](/ma-provider-telegram/quick-start/) guide to create your bot and connect in 1 click.
- Review [Configuration & Modes](/ma-provider-telegram/configuration/) for every setting and external host disclosure.
- Explore [Mini App Remote](/ma-provider-telegram/features/mini-app/), [Bot & Chat Controls](/ma-provider-telegram/features/bot-commands/), and [Telegram Connect](/ma-provider-telegram/features/telegram-connect/).
