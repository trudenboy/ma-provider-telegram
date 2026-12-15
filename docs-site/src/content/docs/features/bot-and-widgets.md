---
title: Bot, Telegram Connect & Widgets
description: Long-polling bot commands, inline playback controls, 1-click user invites, and Telegram Connect diagnostics
---

## Zero-Webhook Long Polling & Chat Controls

The plugin polls Telegram directly from inside Music Assistant using `self.mass.http_session` against `https://api.telegram.org/bot<token>/getUpdates`. No webhook URL, TLS certificate, or external bot server is required.

All incoming updates and `callback_query` button presses are gated **fail-closed** against `allowed_user_ids`.

### Chat-Only Commands (No Mini App Required)

If you use Telegram Desktop on Linux or prefer quick chat controls without opening a WebApp:

- `/start` — Displays the **Open Music Assistant** WebApp button (when an HTTPS URL is resolved) and available commands.
- `/now` — Shows the active player track summary with inline transport & volume buttons (`⏮`, `⏯`, `⏭`, `🔉`, `🔊`, `🔄`).
- `/players` — Switch target MA player directly inside chat.
- `/search <query>` — Search tracks in Music Assistant and start or enqueue them with inline buttons (`▶` / `+`).
- `/invite` — Create a single-use 10-minute deep link (`https://t.me/<bot>?start=invite_...`) to onboard another family member without looking up numeric IDs.
- `/status` — Show connection mode (`direct_https`, `remote_access`, or `bot_only`) and player count.

## Built-in `Telegram Connect` Page

Music Assistant's sidebar exposes **Telegram Connect** (`provider/manifest.json` `"page"`), providing:

- Live connection overview (`bot_username`, polling state, connection mode, Mini App URL, Remote Access status).
- **Self-Diagnostics:** Probes Bot API reachability, allowlist health, Mini App HTTPS availability / WebRTC connection, and checks MA's streamserver `publish_ip` (warning if a Docker `172.16.0.0/12` or loopback IP would block LAN speakers from receiving audio).
- **1-Click Invite Generator & User Management:** Create 10-minute onboarding links and revoke authorized Telegram IDs.

## Live Now Playing HTML Widgets (Bot API 10.4) & Party Mode

Bot API 10.4 introduced `sendWidget`, `editMessageWidgetData`, and `WidgetQuery` — compact self-contained HTML documents rendered inside chat bubbles in a sandboxed QuickJS runtime. Combined with MA 2.11 `join_codes` and optional native `sendAudio` messages, these power the upcoming interactive widget and Party Mode milestones.
