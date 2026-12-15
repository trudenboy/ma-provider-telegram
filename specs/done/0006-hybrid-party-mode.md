---
id: "0006"
title: "Hybrid Party Mode integrating Music Assistant party plugin and Mini App guest UI"
size: L
status: done
priority: P1
effort_minutes: 35
feature_id:
---

## Problem Statement

The Telegram provider currently creates its own standalone `telegram_party_guest` session without reusing Music Assistant's built-in `party` plugin join code, offers no `Open Web Party Mode` link for guests who prefer the browser UI, and provides no guest-specific party controls (add-to-queue, boost/upvote, skip, rate-limit tokens, or listen-in) inside the Telegram Mini App.

## Solution Summary

1. Integrate `PartySessionManager` with Music Assistant's `party` plugin (`MA_PARTY_GUEST_USERNAME = "party_guest"` and async `get_party_url`) when active, reusing its join code and `web_party_url`, while preserving `telegram_party_guest` as a zero-config fallback when the `party` plugin is not enabled.
2. Expose both **Join Party Mini App** (`web_app`) and **Open Web Party Mode** (`url`) buttons in Telegram bot `/party` and guest `/start party_<code>` messages, as well as the Connect page Party Mode card.
3. Build a native Party Guest UI inside the Telegram Mini App powered by MA `party/*` WS commands (`party/config`, `party/player`, `party/add_to_queue`, `party/boost_queue_item`, `party/skip`, `party/listen_in`, `party/stop_listen_in`) with client-side rate-limit token tracking, guest/boost queue badges, and restricted admin controls.

## Acceptance Criteria

1. When MA's `party` provider is active and exposes a valid async `get_party_url`, `create_party_session()` and `get_party_status()` reuse its join code and `web_party_url` and set `ma_party_active = True`.
2. When MA's `party` provider is absent, `PartySessionManager` falls back seamlessly to `telegram_party_guest` (`PARTY_GUEST_USERNAME`) and derives `web_party_url` safely when possible.
3. `is_party_code_valid()` validates join codes against both `party_guest` and `telegram_party_guest`, and `revoke_party_session()` revokes active guest access across both accounts without double-revoking mocks.
4. Bot `/party` and `/start party_<code>` welcome messages retain the Mini App `web_app` button on row 0 and add an **Open Web Party Mode** URL button on row 1 whenever `web_party_url` uses HTTPS; the Connect page Party Mode card displays an `Open Web Party` link when available.
5. In the Mini App, authenticated guest sessions probe `party/config` and `party/player`, render `#partyBanner` with party title, live rate-limit token counts, and Skip button, let guests add/boost tracks and boost queue items, and integrate `party/listen_in` / `party/stop_listen_in` with Sendspin playback.
6. All existing `tests/test_party_mode.py` tests continue to pass without modification.

## Sequence Diagram

```mermaid
sequenceDiagram
    participant Host as Host (Telegram / Connect)
    participant TG as PartySessionManager
    participant MA as MA Party Plugin / Auth
    participant Guest as Guest (Mini App / Web)

    Host->>TG: /party or POST /telegram/api/party/start
    TG->>MA: get_provider("party").get_party_url()
    alt MA party plugin active
        MA-->>TG: https://host/party?join=CODE
    else Fallback standalone guest
        TG->>MA: get_or_create_guest_user("telegram_party_guest")
        MA-->>TG: code = CODE
    end
    TG-->>Host: telegram_start_url, join_url, web_party_url
    Host->>Guest: Share bot deep link or join buttons
    Guest->>TG: /start party_CODE
    TG-->>Guest: Row 0: Join Party Mini App (web_app) + Row 1: Open Web Party Mode (url)
    Guest->>MA: WS auth (join code) -> party/config + party/player
    MA-->>Guest: Guest limits, badges, active party player
    Guest->>MA: party/add_to_queue / party/boost_queue_item / party/skip
```

## Data Model

- **`PartySessionStatus` dict (backend `provider/party.py`):**
  - `active: bool`
  - `code: str`
  - `expires_in_hours: int` (on creation)
  - `telegram_start_url: str`
  - `join_url: str` (Mini App URL with `?join=<code>`)
  - `web_party_url: str` (MA Web Party URL with `?join=<code>`)
  - `ma_party_active: bool`
- **`PartyTokenBucket` (Mini App JS `provider/miniapp/app.js`):**
  - `remaining: number`
  - `limit: number`
  - `refillMinutes: number`
  - `lastRefillMs: number`

## Test Plan

- `tests/test_party_hybrid.py`: URL join code extraction, MA `party` plugin reuse in `create_party_session` / `get_party_status`, `telegram_party_guest` fallback + safe `build_join_url` handling, dual-user `is_party_code_valid` and `revoke_party_session`, dual inline buttons in `chat.py`, `btnOpenWebParty` in `connect_page.py`.
- `tests/js/miniapp.test.mjs`: unit tests for `createPartyTokenBucket` and `consumePartyToken` (consumption, exhaustion, time-based refill capped at limit).
