---
id: "0004"
title: "Sendspin Mini App device identification and custom naming"
size: M
status: done
priority: P1
effort_minutes: 15
feature_id:
---

## Problem Statement

When multiple users or multiple devices open the Telegram Mini App with in-app Sendspin audio enabled, every device registers in Music Assistant with the identical name `"Telegram Mini App"`. Users cannot tell which phone, desktop, or browser instance belongs to whom in the player list.

## Solution Summary

Generate descriptive default Sendspin player names from Telegram user profile, client platform, and a short `client_id` suffix (for example `Telegram · Mikhail (iOS · #a1b2)` or `Telegram · Guest (Android · #9f03)`), pin the current device's player to the top of the Mini App Player Picker with a `This device` badge, and allow users to save a custom device name in `DeviceStorage`.

## Acceptance Criteria

1. `formatPlatformLabel` maps Telegram WebApp platforms (`ios`, `android`, `macos`, `tdesktop`, `web`/`weba`/`webk`) into human-readable labels and falls back to `"Browser"`.
2. `buildDefaultDeviceName` produces distinct names incorporating Telegram user `first_name` / `@username` (or `"Guest"` when in guest mode), platform label, and the 4-character short ID suffix from `client_id`.
3. `resolveDeviceName` returns the user's trimmed custom device name (capped at 48 characters) when set, and falls back to `buildDefaultDeviceName` when blank.
4. The Mini App Player Picker displays a **"This Device Name"** editor backed by `DeviceStorage` (`localStorage` fallback), restarts active Sendspin playback cleanly on rename so Music Assistant receives an updated `client/hello`, and highlights the current device's Sendspin player with a `This device` badge at the top of the player list.
5. Existing Sendspin handshake, PCM decoding, and foreground lifecycle behavior remain unbroken.

## Test Plan

- JS unit tests in `tests/js/miniapp.test.mjs` testing `formatPlatformLabel`, `buildDefaultDeviceName` (Telegram user, username-only, guest, standard browser), `resolveDeviceName`, and `MaSendspinPlayer.setDeviceName`.

## Sequence Diagram

```mermaid
sequenceDiagram
    participant User
    participant App as Mini App (app.js / sendspin.js)
    participant Storage as Telegram DeviceStorage
    participant MA as MA Sendspin Server
    App->>Storage: deviceGet(clientId, customDeviceName)
    App->>App: resolveDeviceName(customName, tgUser, platform, clientId)
    User->>App: Tap "Listen Here" (or rename device & Save)
    App->>Storage: deviceSet(customDeviceName)
    App->>MA: client/hello { name: "Telegram · Mikhail (iOS · #a1b2)" }
    MA-->>App: players_updated (player visible with distinct name)
    App->>User: Pin local player with "This device" badge
```
