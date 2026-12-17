---
title: Dev Environment
description: Setting up the Python, Node.js, and Music Assistant development environment for ma-provider-telegram.
---

## Requirements

- **Python 3.14+**
- **[uv](https://docs.astral.sh/uv/)** — `curl -LsSf https://astral.sh/uv/install.sh | sh`
- **Node.js 22+** — for Mini App JS unit tests (`node --test tests/js/miniapp.test.mjs`) and building the Starlight docs (`docs-site/`)
- **Docker** (optional) — for running a full local MA 2.11 instance (see [Local Docker](/ma-provider-telegram/dev-docker/))

## Initial Setup

```bash
./scripts/setup.sh
```

Re-run `./scripts/setup.sh` after `git pull` so pinned `music-assistant` model dependencies stay current.

For working on documentation locally:

```bash
cd docs-site
npm ci
npm run dev
```

## Repository Structure

| Path | Responsibility |
| --- | --- |
| `provider/manifest.json` | Plugin manifest, `"page"` registration (`Telegram Connect`), metadata |
| `provider/provider.py` | `TelegramProvider` lifecycle, long polling, webserver routes (`/telegram/app`, `/auth`, `/party/join`, `/health`), diagnostics |
| `provider/chat.py` | `TelegramChatHandler` slash-command and inline `callback_query` dispatcher |
| `provider/party.py` | `PartySessionManager` backed by `music_assistant.helpers.guest_access` |
| `provider/widgets.py` | Bot API 10.4 Now Playing HTML Widget template, `widget_query` handler, and debounced MA event subscriber |
| `provider/setup_flow.py` | Guided 3-step `setup_flow` with 1-click pairing and connection mode resolution |
| `provider/connect_page.py` | Built-in **Telegram Connect** page HTML/JS and diagnostic/invite/party API endpoints |
| `provider/auth_bridge.py` | Telegram `initData` HMAC-SHA256 & Party Mode `join_code` validation and MA JWT management |
| `provider/bot_api.py` | Thin `aiohttp` Bot API wrapper (`getMe`, `getUpdates`, `sendMessage`, `editMessageText`, `sendWidget`, `editMessageWidgetData`, `answerWidgetQuery`, `answerCallbackQuery`, `setMyCommands`, `setChatMenuButton`) |
| `provider/config.py` | De-literalized `ConfigEntry` definitions (keys/options backed by `strings.json`) |
| `provider/constants.py` | Shared constants, connection mode helpers, HA Ingress filtering, `ensure_provider_strings_loaded()` |
| `provider/strings.json` & `provider/translations/ru_RU.json` | Localized UI labels, setup guides, error messages, and alerts |
| `provider/miniapp/` | Frontend Mini App assets (`index.html`, `app.css`, `app.js`, `transport.js`, `webrtc.js`, `sendspin.js`) |
| `specs/done/` | Completed specifications, including Mini App hosting consent (0007). |
| `docs-site/` | Starlight documentation + `scripts/copy-miniapp.mjs` static bundle exporter |
| `tests/` | Python tests, Mini App scenarios in `tests/js/` and repository checks in `tests/standalone/`. |

## Branch & PR Lifecycle

- Default & integration branch: **`dev`**
- Feature branches: `feature/<description>`, `fix/<description>`, `chore/<description>`, `docs/<description>`
- Open pull requests targeting `dev` using Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `test:`).

## Release Process

1. Include the changelog entry in the change PR targeting `dev`. The maintainer updates `VERSION` separately.
2. After the checks pass, Pipeline publishes the tag and release.
3. The provider’s catalog CI tests nightly compatibility. Initial admission also requires [registry review](https://github.com/music-assistant/community-catalog/issues/185).

## Shared Multi-Provider Workspace

To develop multiple Music Assistant providers simultaneously against one local `music-assistant/server` checkout:

```bash
# From ma-provider-tools:
python3 scripts/dev-workspace.py init --dir ~/ma-workspace --all
python3 scripts/dev-workspace.py add telegram
./scripts/setup.sh --workspace ~/ma-workspace
python3 scripts/dev-workspace.py run --dir ~/ma-workspace
```

## How the Mini App connects

With Direct HTTPS, MA serves `/telegram/app` and its assets from the installed release. The API uses WebSocket at `/ws` and audio uses `/sendspin`.

With Remote Access, the chosen host serves the initial page. Its JavaScript reads `#rid` and `mount`, establishes WebRTC and opens the `ma-api`, `http_proxy` and `sendspin` channels. The HTTP channel becomes available only after the page loads. Running `node docs-site/scripts/copy-miniapp.mjs` recreates `docs-site/dist/app/`, references Telegram’s SDK and adds content hashes to asset URLs for cache invalidation.

For regular sign-in, `/telegram/auth` checks the signature and freshness of `initData`. Guest codes go to `/telegram/party/join`. For WebRTC requests these routes accept the `X-Telegram-Init-Data` and `X-Telegram-Join-Code` headers. Keep their values out of logs and bug reports.
