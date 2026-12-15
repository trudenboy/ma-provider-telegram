---
title: Bot, HTML Widgets & Party Mode
description: Long-polling bot, Bot API 10.4 HTML Widgets, Party Mode join codes, and sendAudio fallback
---

## Zero-Webhook Long Polling

The plugin polls Telegram directly from inside Music Assistant using `self.mass.http_session` against `https://api.telegram.org/bot<token>/getUpdates`. No webhook URL, TLS certificate, or external bot server is required.

All incoming updates are gated **fail-closed** against `allowed_user_ids`: if the allowlist is empty or a sender's numeric Telegram user ID is absent, the update is ignored.

## Live Now Playing HTML Widgets (Bot API 10.4)

Bot API 10.4 introduced `sendWidget`, `editMessageWidgetData`, and `WidgetQuery` — compact self-contained HTML documents (<= 32 KiB raw / <= 4 KiB zlib) rendered inside chat bubbles in a sandboxed QuickJS runtime without network access.

- **Use case:** Pin or keep a live Now Playing mini-remote inside a chat showing track metadata, playback state, Play/Pause, Next, volume, and a button to launch the full Mini App.
- **State updates:** Music Assistant pushes state updates to the widget via `editMessageWidgetData`, while button taps arrive through `widget_query` updates and are acknowledged with `answerWidgetQuery`.

## Party Mode & Guest Access

Combining Music Assistant 2.11's `join_codes` (`AuthenticationManager.generate_join_code` / `guest_access`) with Telegram Bot API 10.0 Guest Mode lets group chat participants search and queue tracks on a party speaker without full admin credentials.

## Native `sendAudio` Fallback

Because Telegram Mini App WebViews cannot guarantee uninterrupted background playback with the screen locked, the optional `sendAudio` feature lets authorized users request a track as a native Telegram audio message, played by Telegram's own background media player with full lock-screen and headset controls.
