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

**Telegram** plugin provider for [Music Assistant](https://github.com/music-assistant/server) (2.11+): long-polling Telegram bot, Mini App remote & player shell, live Now Playing HTML Widgets (Bot API 10.4), Party Mode via MA `join_codes`, and a foreground-first audio strategy (Sendspin over WebRTC/WSS + native `sendAudio` fallback).

## Architecture Overview (Variant C)

This provider combines a server-side `PluginProvider` inside Music Assistant with a Telegram Mini App frontend:

- **Zero-webhook Telegram Bot (Long Polling):** Runs inside Music Assistant using `self.mass.http_session` against the Telegram Bot API — no inbound port forwarding, public IP, or external bot backend required.
- **Dual-transport Mini App:**
  - **Zero-config Remote Access:** Connects through MA 2.11's built-in `WebRTCGateway` (`Remote ID` `MA-XXXX-XXXX`, multiplexing `ma-api`, `sendspin`, and binary `http_proxy` DataChannels).
  - **Direct HTTPS/WSS:** Connects directly to `wss://<host>/ws`, `wss://<host>/sendspin`, and `https://<host>/imageproxy` when MA is exposed via reverse proxy or tunnel.
- **Bot API 8.0–10.5 Integration:**
  - `requestFullscreen()`, `disableVerticalSwipes()`, `safeAreaInset` / `contentSafeAreaInset`, and `SecureStorage` (MA JWT + Remote ID).
  - Bot API 10.4 HTML Widgets (`sendWidget` / `editMessageWidgetData`) for a live Now Playing mini-remote inside chat messages.
  - Party Mode guest onboarding via MA `join_codes` and Bot API 10.0 Guest Mode.
- **Audio Strategy & WebView Constraints:**
  - **Remote control** for all MA speakers/groups works reliably regardless of screen state.
  - **In-app listening (Sendspin)** works while the Mini App is active in the foreground. Mobile OSes (`iOS WKWebView` / Android WebView) suspend `AudioContext` and WebRTC data channels when Telegram is backgrounded or the screen is locked and do not expose a native `MediaSession` bridge.
  - **Background mobile listening fallback:** Optional native `sendAudio` delivery to chat uses Telegram's built-in background audio player with lock-screen controls.

See [SPEC.md](SPEC.md) for the complete architecture and roadmap.

## Quick Start

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy the Bot Token.
2. Enable **Telegram** in **Music Assistant → Settings → Plugin Providers**.
3. Enter your **Bot Token** and add at least one numeric Telegram user ID to **Allowed Telegram user IDs** (fail-closed by default: unauthorized users are ignored).
4. Start the bot with `/start` or `/status` in Telegram.

## Development

```bash
./scripts/setup.sh
.venv/bin/pytest -q
.venv/bin/ruff check provider tests
.venv/bin/mypy provider tests
.venv/bin/codespell
.venv/bin/python scripts/check_upstream_rules.py
.venv/bin/python scripts/check_method_order.py
```
