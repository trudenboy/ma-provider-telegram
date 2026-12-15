---
id: "0001"
title: "Party Mode guest access via join codes"
size: M
status: done
priority: P1
effort_minutes: 20
feature_id:
---

## Problem Statement

Today, controlling Music Assistant via Telegram requires adding every person to `allowed_user_ids` (which grants full admin-equivalent control) or sharing Music Assistant credentials manually. Hosts have no way to invite friends at a party to queue tracks temporarily through Telegram with scoped guest permissions and one-click revocation.

## Solution Summary

Wire the `enable_party_mode` setting to Music Assistant's built-in guest-access and `join_code` authentication system. Hosts can start or revoke a Party Mode session from Telegram (`/party`, `/party stop`) or the **Telegram Connect** page, share a deep link (`t.me/<bot>?start=party_<code>`) or Mini App URL with guests, and let guests authenticate over Direct HTTPS or WebRTC (`POST /telegram/party/join`) into a scoped `GUEST` session without modifying `allowed_user_ids`.

## Acceptance Criteria

1. When `enable_party_mode` is `false`, `POST /telegram/party/join` returns HTTP 403, `/party` informs the host that Party Mode is disabled, and `/start party_<code>` from unauthorized Telegram users is ignored (fail-closed).
2. When `enable_party_mode` is `true`, `/party` (or `POST api/party/start` on Telegram Connect) creates or reuses a `GUEST`-role Music Assistant user and an active multi-use join code with bounded expiration.
3. `POST <mount_path>/party/join` accepts a join code via either JSON body `{"code": "..."}` or header `X-Telegram-Join-Code` (supporting WebRTC `http_proxy`) and returns a scoped `GUEST` access token, rejecting missing or invalid codes with HTTP 400/401.
4. Any Telegram user sending `/start party_<valid_code>` while Party Mode is enabled receives a Mini App WebApp button preloaded with the join code, without being added to `allowed_user_ids`.
5. `/party stop` (or `/party revoke`) and `POST api/party/revoke` revoke all active party join codes and guest tokens immediately.
6. The Mini App parses `join` from `#rid=...&mount=...&join=...`, `?join=...`, or Telegram `start_param=party_...`, exchanges it at `/party/join`, and displays a guest indicator in the header.

## Test Plan

- Unit tests in `tests/test_party_mode.py` verifying disabled fail-closed behavior, guest user + join code creation, `/party` and `/start party_<code>` chat flows, `POST /telegram/party/join` (JSON & header), Connect page `api/party/start` & `api/party/revoke`, and revocation.
- JS unit tests in `tests/js/miniapp.test.mjs` verifying `parseHashConfig` extraction of `join` from hash, query string, and `start_param`.
- Manual verification against a live Music Assistant 2.11 instance with guest access enabled.

## Sequence Diagram

```mermaid
sequenceDiagram
    participant Host
    participant Bot as Telegram Bot / Connect Page
    participant MA as MA Guest Access & Auth
    participant Guest as Guest Mini App
    Host->>Bot: /party (or Create Party Code)
    Bot->>MA: get_or_create_guest_user + get_or_create_join_code
    MA-->>Bot: join_code
    Bot-->>Host: t.me/<bot>?start=party_<code> + Mini App URL
    Host->>Guest: Shares link / QR
    Guest->>Bot: /start party_<code>
    Bot->>MA: get_join_code_expiry(code)
    Bot-->>Guest: WebApp button (#join=<code>)
    Guest->>Bot: POST /telegram/party/join (X-Telegram-Join-Code)
    Bot->>MA: exchange_join_code(code)
    MA-->>Bot: GUEST JWT
    Bot-->>Guest: {token, role: "guest"}
    Host->>Bot: /party stop
    Bot->>MA: revoke_guest_access
```
