---
title: Bot & Chat Controls
description: Zero-webhook long-polling bot, slash commands, interactive inline keyboards, and fail-closed allowlist security.
---

Control Music Assistant directly inside your Telegram chat — ideal for quick actions, desktop clients without Mini App WebView support, or **Bot Only** mode.

## Long Polling & Fail-Closed Allowlist

- Uses `self.mass.http_session` to poll `https://api.telegram.org/bot<token>/getUpdates` (`poll_timeout` 5–50 seconds).
- Requires **zero inbound ports**, no webhook endpoint, and no TLS reverse proxy.
- **Fail-closed security:** Every incoming message and inline keyboard `callback_query` checks the sender's numeric Telegram user ID against `allowed_user_ids`. If the list is empty or the user is not listed, updates are silently ignored.

## Available Bot Commands

On startup, the provider registers these commands automatically via `setMyCommands`:

| Command | Description |
| --- | --- |
| `/start` | Welcomes authorized users, displays available commands, and includes an **Open Music Assistant** WebApp button when an HTTPS or Remote Access Mini App URL is resolved. Also processes pairing (`pair_...`), 1-click invite (`invite_...`), and Party Mode (`party_...`) deep links. |
| `/now` | Posts an interactive **Now Playing** card showing the active player, track, artist, playback state, and inline control buttons (`⏮`, `⏯`, `⏭`, `🔉`, `🔊`, `⇄`, `🔄`). |
| `/widget` | *(Experimental, disabled by default under Advanced)* Sends a live auto-updating Now Playing widget/card synced with player events. |
| `/players` | Lists Music Assistant players with inline buttons to select the active target speaker (`✓` highlights the current selection). |
| `/transfer [name]` | Transfers the active queue to another player (transfers immediately when `name` matches one player, or opens an inline player picker). |
| `/search <query>` | Searches tracks in Music Assistant and replies with inline buttons to play immediately (`▶`) or enqueue (`+`). |
| `/invite` | Generates a single-use 10-minute deep link (`https://t.me/<bot>?start=invite_...`) so you can authorize another user directly from chat. |
| `/party` | Starts or displays an active Party Mode guest join code (reusing Music Assistant's built-in `party` plugin when active), `t.me/<bot>?start=party_...` link, and **Open Web Party Mode** URL button; `/party stop` revokes all guest sessions. |
| `/status` | Reports bot username, resolved connection mode (`direct_https`, `remote_access`, or `bot_only`), and total player count. |

## Inline Keyboard & HTML Widget Actions

Pressing buttons on `/now`, `/players`, `/search`, or `/widget` messages triggers `callback_query` or `widget_query` updates:

- **Transport, Volume & Transfer (`/now`, `/widget`):** Play/Pause, Previous, Next, Volume −10%, Volume +10%, Queue Transfer (`⇄`), and Refresh (`🔄`, editing the card in place via `editMessageText`).
- **Player Selection (`/players`):** Switches the active chat target player cleanly and updates the checkmark in place.
- **Track Search (`/search`):** Starts playback (`PLAY_NOW`) or adds to the queue (`ADD`) on the selected target player.

:::tip
If `/now` says no player is selected or active yet, send `/players` first and tap your preferred speaker or sync group.
:::
