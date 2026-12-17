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

Control [Music Assistant](https://www.music-assistant.io/) from Telegram. Choose a speaker, search for a track and move the queue to another room. Chat commands work without opening a port. The optional **Mini App** also turns your phone into a player.

[Quick start](https://trudenboy.github.io/ma-provider-telegram/quick-start/) · [Руководство на русском](https://trudenboy.github.io/ma-provider-telegram/ru/quick-start/) · [Connection settings](https://trudenboy.github.io/ma-provider-telegram/configuration/)

<p align="center">
  <img src="docs-site/public/screenshots/miniapp-player.png" width="30%" alt="Player with playback and volume controls" />
  <img src="docs-site/public/screenshots/miniapp-queue.png" width="30%" alt="Queue with Transfer and guest requests" />
  <img src="docs-site/public/screenshots/miniapp-party.png" width="30%" alt="Guest view with song requests and party controls" />
</p>

## Install and pair

[Version 1.2.1](https://github.com/trudenboy/ma-provider-telegram/releases/tag/v1.2.1) passed the technical checks for MA 2.11, beta and nightly. [Catalog admission](https://github.com/music-assistant/community-catalog/issues/185) is awaiting manual review. Until Telegram appears in Marketplace, use the **Music Assistant DEV SERVER** add-on with the following options.

```yaml
server_repo: "trudenboy/ma-server@integration/dev"
provider_repo: "trudenboy/ma-provider-telegram@v1.2.1"
safe_mode: false
```

The server line selects the integration fork. Omit it to keep the add-on’s default server. For a local checkout, see [Docker development](https://trudenboy.github.io/ma-provider-telegram/dev-docker/).

1. Restart the add-on. Create a dedicated bot with `/newbot` in [@BotFather](https://t.me/BotFather).
2. In MA, add **Telegram** under **Settings → Plugin Providers**. Paste the token and keep one-click pairing enabled.
3. Open the pairing link, tap **Start** within two minutes and return to MA. Choose **Auto** to get started.
4. In the bot chat, send `/status`, select a speaker with `/players` and try `/now`.

## Choose how to connect

| Goal | Setup |
| --- | --- |
| Use chat commands only | Choose **Bot Only**. MA polls the Telegram Bot API. |
| Serve the Mini App from MA | Choose **Direct HTTPS** with an address such as `https://music.example.org/telegram/app` reachable from the phone. |
| Reach MA behind NAT | Enable **Remote Access** and enter [your own static app URL](https://trudenboy.github.io/ma-provider-telegram/features/mini-app/#self-hosting-the-mini-app) or explicitly opt in to GitHub Pages. |

**Auto** prefers Direct HTTPS, then connected Remote Access with a selected host, then chat only. The selected page can read Telegram sign-in data, the Remote ID and an MA user token. Only choose a host you trust. GitHub Pages code can change independently of the installed release.

## Share access

Use [Telegram Connect](https://trudenboy.github.io/ma-provider-telegram/features/telegram-connect/) to check connectivity and manage users. A single-use `/invite` link expires in ten minutes and grants ongoing access once redeemed. For temporary guests, enable **Party Mode**, share the link from `/party` and end the session with `/party stop`.

## Development

```bash
./scripts/setup.sh
.venv/bin/pytest -q
node --test tests/js/miniapp.test.mjs
.venv/bin/pre-commit run --all-files
```

[Development guide](https://trudenboy.github.io/ma-provider-telegram/development/) · [Testing](https://trudenboy.github.io/ma-provider-telegram/testing/) · [Roadmap](https://trudenboy.github.io/ma-provider-telegram/features/roadmap/)
