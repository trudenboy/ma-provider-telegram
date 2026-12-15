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
| `provider/miniapp/` | Frontend Mini App assets (`index.html`, `app.css`, `app.js`, `webrtc.js`, `sendspin.js`) |
| `specs/done/` | Completed feature specifications (`0001` Party Mode, `0002` HTML Widgets, `0003` In-App Sendspin) |
| `docs-site/` | Starlight documentation + `scripts/copy-miniapp.mjs` static bundle exporter |
| `tests/` | Python & JS tests (`test_manifest_and_strings`, `test_setup_flow`, `test_bot_api`, `test_auth_bridge`, `test_provider_lifecycle`, `test_connect_page_and_chat`, `test_provider_coverage`, `test_party_mode`, `test_widgets`, `test_sendspin_config`, `tests/js/miniapp.test.mjs`, `tests/standalone/test_miniapp_js.py`) |

## Branch & PR Lifecycle

- Default & integration branch: **`dev`**
- Feature branches: `feature/<description>`, `fix/<description>`, `chore/<description>`, `docs/<description>`
- Open pull requests targeting `dev` using Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `test:`).

## Release Process

1. Maintainer updates `VERSION` and `CHANGELOG.md` on `dev` (do **not** create the git tag manually).
2. The GitHub Actions **Pipeline** workflow validates gates (`pytest`, `ruff`, `mypy`, upstream rules) and automatically creates the `vX.Y.Z` tag and GitHub Release.
3. The **Community catalog** workflow validates manifest/container compatibility, after which the registry picks up the new GitHub Release automatically.

## Shared Multi-Provider Workspace

To develop multiple Music Assistant providers simultaneously against one local `music-assistant/server` checkout:

```bash
# From ma-provider-tools:
python3 scripts/dev-workspace.py init --dir ~/ma-workspace --all
python3 scripts/dev-workspace.py add telegram
./scripts/setup.sh --workspace ~/ma-workspace
python3 scripts/dev-workspace.py run --dir ~/ma-workspace
```
