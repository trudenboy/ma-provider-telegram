---
id: "0002"
title: "Bot API 10.4 live Now Playing HTML Widgets"
size: M
status: done
priority: P1
effort_minutes: 20
feature_id:
---

## Problem Statement

While `/now` provides static text with inline keyboard buttons, it requires manual refresh presses to show track changes or playback progress, and `enable_widgets` in provider settings currently has no effect.

## Solution Summary

Implement a Bot API 10.4 Now Playing HTML Widget engine driven by Music Assistant player/queue events. When `enable_widgets` is enabled, `/widget` sends a compact self-contained HTML card (`<= 32 KiB` raw, `<= 4 KiB` zlib) via `sendWidget`, pushes debounced live track/state/volume updates via `editMessageWidgetData`, handles interactive `widget_query` button callbacks (`answerWidgetQuery`), and falls back gracefully to `/now` on Telegram clients that reject HTML Widgets.

## Acceptance Criteria

1. The Now Playing HTML widget payload is self-contained (zero external `http://` or `https://` requests), `<= 32768` bytes raw, and `<= 4096` bytes zlib-compressed.
2. When `enable_widgets` is `false`, `/widget` declines to send a widget and informs the user without calling `sendWidget`.
3. When `enable_widgets` is `true`, `/widget` sends the HTML widget via `sendWidget`; if Telegram returns `TelegramAPIError`, it falls back cleanly to the classic `/now` inline-keyboard message.
4. Incoming `widget_query` updates enforce fail-closed `allowed_user_ids` authorization, dispatch transport/volume commands, refresh widget state via `editMessageWidgetData`, and acknowledge via `answerWidgetQuery`.
5. Music Assistant `PLAYER_UPDATED` and `QUEUE_UPDATED` events trigger debounced `editMessageWidgetData` pushes only when serialized state changes, evict stale widgets on 400/403 API errors, and unsubscribe/cancel all tasks on provider `unload()`.

## Test Plan

- Unit tests in `tests/test_widgets.py` verifying HTML payload size/safety constraints, `/widget` enabled/disabled/fallback behavior, fail-closed `widget_query` handling, debounced event-driven updates with duplicate suppression, stale widget cleanup, and clean `unload()`.

## Sequence Diagram

```mermaid
sequenceDiagram
    participant User
    participant Bot as TelegramProvider / WidgetManager
    participant TG as Telegram Bot API
    participant MA as Music Assistant Core
    User->>Bot: /widget
    Bot->>TG: sendWidget(html, initial_data)
    TG-->>Bot: {message_id}
    MA-->>Bot: EventType.PLAYER_UPDATED
    Bot->>Bot: Debounce & diff payload
    Bot->>TG: editMessageWidgetData(chat_id, message_id, data)
    User->>TG: Tap widget button (ctl:play_pause)
    TG-->>Bot: update.widget_query
    Bot->>MA: players.cmd_play_pause(player_id)
    Bot->>TG: editMessageWidgetData + answerWidgetQuery
```
