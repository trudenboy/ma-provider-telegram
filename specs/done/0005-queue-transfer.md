---
id: "0005"
title: "Queue transfer between Music Assistant players in bot and Mini App"
size: M
status: done
priority: P1
effort_minutes: 20
feature_id:
---

## Problem Statement

Users listening on one Music Assistant speaker (or on their phone via Sendspin) cannot move the active playback queue to another speaker from either the Telegram bot or the Telegram Mini App without opening the main Music Assistant web UI.

## Solution Summary

Expose Music Assistant's `player_queues/transfer` capability across both interfaces: add `/transfer` and a `⇄` button on `/now` and `/widget` in the Telegram bot, plus a `⇄` transfer action in the Mini App's Player Picker and a **Transfer** button on the Queue tab.

## Acceptance Criteria

1. Sending `/transfer` in chat (or pressing `⇄` on `/now` / `/widget`) lists available target players excluding the active source player.
2. Sending `/transfer <name>` with a unique player match (or tapping a target in the picker) calls `mass.player_queues.transfer_queue(source_id, target_id, auto_play=None)`, switches the chat's active player to `target_id`, and confirms the transfer.
3. Unauthorized users attempting `/transfer`, `xfer_menu`, `xfer:<id>`, or `ctl:transfer` are silently dropped (fail-closed), and `MusicAssistantError` failures are caught and reported cleanly.
4. The Mini App exposes a **Transfer** button on the Queue tab and a `⇄` action button on non-active available players in the Player Picker that sends `player_queues/transfer` and switches to the target player.
5. `NOW_PLAYING_WIDGET_HTML` remains `<= 32768` bytes raw and `<= 4096` bytes zlib-compressed after adding the `⇄` control button.

## Test Plan

- Python unit tests in `tests/test_queue_transfer.py` covering `/transfer`, `/transfer <query>`, `xfer_menu`, `xfer:<id>`, `ctl:transfer` widget callback, fail-closed auth, and `MusicAssistantError` handling.
- JS unit tests in `tests/js/miniapp.test.mjs` verifying `getTransferablePlayers(players, sourcePlayerId)`.

## Sequence Diagram

```mermaid
sequenceDiagram
    participant User
    participant UI as Bot Chat / Mini App
    participant MA as MA PlayerQueueController
    User->>UI: /transfer (or ⇄ button)
    UI-->>User: Available target players (excluding source)
    User->>UI: Pick target player
    UI->>MA: transfer_queue(source_id, target_id, auto_play=None)
    MA-->>UI: Queue transferred
    UI->>User: Switch active player & confirm
```
