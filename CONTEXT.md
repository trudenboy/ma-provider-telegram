# Contributor & Agent Context (`ma-provider-telegram`)

This file summarizes project-specific architecture and rules for `ma-provider-telegram`. See [AGENTS.md](AGENTS.md) for the full ecosystem and Music Assistant upstream standards.

## Provider Shape

- **Type:** `PluginProvider` (`provider_type: plugin_provider` in `ma-provider-tools`)
- **Domain:** `telegram`
- **Catalog:** Music Assistant Community Catalog (`community_catalog: true`, `tier: community`, `stage: stable`)
- **Python:** `3.14`
- **Runtime dependencies:** None (`manifest.json` `"requirements": []`); Telegram Bot API calls use `self.mass.http_session` (`aiohttp`).

## Repository Layout

- `provider/__init__.py` — `SUPPORTED_FEATURES` and `setup()` entry point
- `provider/provider.py` — `TelegramProvider(PluginProvider)` lifecycle, HTTP routes, long-polling loop, diagnostics, and user onboarding
- `provider/setup_flow.py` — 3-step MA 2.11 setup flow (`credentials`, `pairing`, `connection`) with 1-click Telegram pairing
- `provider/bot_api.py` — `TelegramBotClient` and `validate_webapp_init_data` (`WebAppData` HMAC-SHA256)
- `provider/auth_bridge.py` — exchanges verified Telegram `initData` or Party Mode `join_code` for MA JWTs
- `provider/chat.py` — unified `ChatSession` (with `PlayerSnapshot` and `extract_player_snapshot`), slash-commands (`/start`, `/now`, `/players`, `/transfer`, `/search`, `/status`, `/invite`, `/party`, `/widget`), compact indexed inline pickers, and Bot API 10.4 Now Playing live widgets / cards
- `provider/party.py` — `PartyAccess` session & rate-limit manager backed by `music_assistant.helpers.guest_access`
- `provider/connect_page.py` — Admin-only (`config.providers.write`) **Telegram Connect** provider page UI & API (`handle_page_request`)
- `provider/config.py` — de-literalized `ConfigEntry` definitions (`label=None`, `description=None`)
- `provider/constants.py` — config keys, defaults, `normalize_mount_path`, `parse_allowed_user_ids`, `resolve_miniapp_url`, `diagnose_publish_ip`
- `provider/strings.json` & `provider/translations/ru_RU.json` — canonical UI labels, descriptions, setup guides, and Russian localization
- `provider/miniapp/` — Telegram Mini App ES-module SPA (`index.html`, `assets.json`, `app.css`, `transport.js`, `webrtc.js`, solo foreground `sendspin.js`, `app.js`)
- `docs-site/` — Astro/Starlight documentation (EN + RU) + `scripts/copy-miniapp.mjs` static Mini App bundle for GitHub Pages
- `tests/` — Python unit tests using rewrite-safe `from provider.<module> import ...` imports, plus `tests/js/miniapp.test.mjs` (`node --test`)
- `SPEC.md` — full Variant C architectural specification and 4-phase roadmap

## Non-Negotiable Engineering Rules

1. **Upstream Rules (`scripts/check_upstream_rules.py`):**
   - `MA001`: Reuse `self.mass.http_session`; never instantiate `aiohttp.ClientSession()` inside `provider/`.
   - `MA002`: Never swallow `Exception`/`BaseException` silently.
   - `MA003`: Use `%s` logger arguments, never f-strings in `LOGGER.*`.
   - `MA004`: Always store task handles or use `self.mass.create_task(...)`.
   - `MA005`: Never touch `mass.music.database`.
   - `MA006`: Keep every `manifest.json` requirement pinned with `==`.
2. **Method Ordering (`scripts/check_method_order.py`):** All public methods must precede all `_private` methods in every class.
3. **No Blocking IO in Async Code:** Load files (e.g. `miniapp/index.html`) via `await asyncio.to_thread(...)`.
4. **Fail-Closed Auth:** Keep `allowed_user_ids` fail-closed (empty list denies all Telegram updates unless consuming a valid single-use `invite_` or enabled Party Mode `party_` deep link).
5. **De-literalized Config:** Never put inline `label=` or `description=` on static `ConfigEntry` items; define all text in `provider/strings.json` and mirror every key in `provider/translations/ru_RU.json`.
6. **Rewrite-Safe Tests:** Always import `from provider.<submodule> import ...` (never `import provider` or unaliased `import provider.x`).
7. **Usage Policy:** Never add audio download/export/archive features (use foreground Sendspin streaming instead of `sendAudio`).
