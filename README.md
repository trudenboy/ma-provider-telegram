# Telegram for Music Assistant


<!-- >>> ma-provider-tools sync (readme header) — DO NOT EDIT >>> -->
[![CI](https://github.com/trudenboy/ma-provider-telegram/actions/workflows/test.yml/badge.svg)](https://github.com/trudenboy/ma-provider-telegram/actions/workflows/test.yml)
[![Release](https://img.shields.io/github/v/release/trudenboy/ma-provider-telegram?display_name=tag)](https://github.com/trudenboy/ma-provider-telegram/releases/latest)
[![License](https://img.shields.io/github/license/trudenboy/ma-provider-telegram)](LICENSE)
[![Music Assistant](https://img.shields.io/badge/Music%20Assistant-9070B8?logo=python&logoColor=white)](https://www.music-assistant.io/)[![stable](https://img.shields.io/endpoint?url=https%3A%2F%2Ftrudenboy.github.io%2Fma-provider-tools%2Fbadges%2Ftelegram-stable.json)](https://github.com/music-assistant/server/releases/latest)[![beta](https://img.shields.io/endpoint?url=https%3A%2F%2Ftrudenboy.github.io%2Fma-provider-tools%2Fbadges%2Ftelegram-beta.json)](https://github.com/music-assistant/server/releases?q=prerelease)
[![Stars](https://img.shields.io/github/stars/trudenboy/ma-provider-telegram?style=flat&logo=github)](https://github.com/trudenboy/ma-provider-telegram/stargazers)

**📖 [Documentation](https://trudenboy.github.io/ma-provider-telegram/)** · **🔄 [Changelog](CHANGELOG.md)** · **🐛 [Issues](https://github.com/trudenboy/ma-provider-telegram/issues)** · **💬 [Discussions](https://github.com/trudenboy/ma-provider-telegram/discussions)**

**Related providers:** [Web Kiosk](https://github.com/trudenboy/ma-provider-web-kiosk) · [FastMCP Server](https://github.com/trudenboy/ma-provider-mcp)
<!-- <<< ma-provider-tools sync (readme header) <<< -->

> **Documentation:** [English](https://trudenboy.github.io/ma-provider-telegram/) · [Русский](https://trudenboy.github.io/ma-provider-telegram/ru/)

**Telegram** plugin provider for [Music Assistant](https://github.com/music-assistant/server) (2.11+): control Music Assistant from Telegram via a long-polling bot, interactive chat controls, and a Mini App remote (Direct HTTPS or MA Remote Access WebRTC), with 1-click pairing and a built-in **Telegram Connect** page.

## Features

- **Zero-webhook Telegram Bot (Long Polling):** Runs inside Music Assistant using `self.mass.http_session` against the Telegram Bot API — no inbound port forwarding, public IP, or external bot backend required.
- **1-Click Onboarding & Guided Setup Flow:**
  - Step-by-step setup flow inside Music Assistant with clickable links to [@BotFather](https://t.me/BotFather) and [@userinfobot](https://t.me/userinfobot), encrypted credential storage, and full English & Russian (`ru_RU`) translations.
  - 1-click Telegram account pairing via deep link (`t.me/<bot>?start=pair_...`) with 2-minute timeout fallback, plus automatic Bot Menu Button and command synchronization (`setMyCommands`, `setChatMenuButton`).
- **4 Connection Modes (`Auto`, `Zero-Config Remote Access`, `Direct HTTPS`, `Bot Only`):**
  - **Zero-Config Remote Access:** Connects the Mini App over MA 2.11's built-in WebRTC gateway (`#rid=<Remote ID>`) using `ma-api` and binary `http_proxy` DataChannels, with a self-hosted frontend or the project’s GitHub Pages site after explicit consent.
  - **Direct HTTPS:** Connects directly to `wss://<host>/ws` and `/telegram/app` when Music Assistant is exposed via your own reverse proxy or tunnel (Home Assistant Ingress paths are excluded).
  - **Bot Only:** Full chat-only operation with zero Mini App or WebRTC requirements.
- **Mini App Remote Control:** Now Playing, Queue with guest/boost badges and queue transfer (`⇄`), Search & Recently Played, Player Picker with pinned **This device** badge and custom Sendspin device rename, persistent Mini-Player bar, tactile press/loading feedback, `SecureStorage` token caching, `X-Telegram-Init-Data` HMAC-SHA256 authentication, foreground in-app Sendspin playback (**Listen Here**), native Party Mode guest controls, and `activated`/`deactivated` lifecycle recovery.
- **Built-in Telegram Connect Page:** Native provider page (`Telegram Connect`) inside Music Assistant showing live status, diagnostics (including Docker bridge `publish_ip` check), 1-click single-use 10-minute invite links, hybrid Party Mode guest code & Web Party controls, allowed-user management, and manual bot menu sync.
- **Interactive Chat Controls & Bot API 10.4 HTML Widgets:** `/start`, `/status`, `/now` (with inline transport, volume & `⇄` transfer keyboard), `/widget` (live event-driven HTML widget with `/now` fallback), `/players`, `/transfer [name]`, `/search <query>`, `/invite`, `/party` (with Mini App & Web Party links), and `callback_query` / `widget_query` handling — fail-closed by default via `allowed_user_ids`.

> **Architecture & Roadmap:** Full design details and platform boundaries are tracked in [SPEC.md](SPEC.md).

## Quick Start

1. Open [@BotFather](https://t.me/BotFather) in Telegram, run `/newbot`, and copy the HTTP API **Bot Token**.
2. In Music Assistant, open **Settings → Plugin Providers → Add → Telegram**.
3. Paste the **Bot Token**, keep **Pair my Telegram account in 1 click** enabled, open the generated link in Telegram, and press **Start**.
4. Choose your connection mode. For Remote Access, enter [your own static HTTPS URL](docs-site/src/content/docs/features/mini-app.md#self-hosting-the-mini-app) or leave it blank and explicitly agree to use the project’s GitHub Pages site. In Auto, skipping both choices leaves Direct HTTPS or chat commands available.
5. Open your bot in Telegram and send `/start`, `/now`, `/players`, or tap the **Menu Button** to launch the Mini App.

## Network & External Services

This provider contacts only the following hosts:

- `https://api.telegram.org` — Telegram Bot API (long polling, messages, inline keyboards, bot commands, and Menu Button configuration).
- `https://telegram.org/js/telegram-web-app.js` — official Telegram WebApp JS SDK, optionally cached in memory and served to the Mini App browser on `/telegram/telegram-web-app.js` (never executed server-side).
- `https://trudenboy.github.io/ma-provider-telegram/app/` — optional static Mini App frontend for **Zero-Config Remote Access** mode; the `#rid=<Remote ID>` fragment stays client-side in the browser and is never sent to GitHub Pages.
- `wss://signaling.music-assistant.io/ws` — official Music Assistant Remote Access WebRTC signaling server (used browser-side by the Mini App in Remote Access mode).

## Development

```bash
./scripts/setup.sh
.venv/bin/pytest -q
node --test tests/js/miniapp.test.mjs
.venv/bin/ruff check provider tests
.venv/bin/mypy provider tests
.venv/bin/codespell provider tests specs docs-site/src README.md SPEC.md CONTEXT.md CLAUDE.local.md CHANGELOG.md
.venv/bin/python scripts/check_upstream_rules.py
.venv/bin/python scripts/check_method_order.py
```
