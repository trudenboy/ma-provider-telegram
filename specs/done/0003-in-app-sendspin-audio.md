---
id: "0003"
title: "In-app Sendspin audio and Mini App lifecycle hardening"
size: L
status: done
priority: P1
effort_minutes: 25
feature_id:
---

## Problem Statement

Users opening the Telegram Mini App can control remote Music Assistant speakers, but cannot listen to audio directly inside the Mini App window even when `enable_sendspin` is enabled. Additionally, when Telegram backgrounds/minimizes and later reactivates the Mini App (`deactivated` / `activated` / `visibilitychange`), the elapsed timer keeps ticking blindly and audio/transport connections are not cleanly coordinated.

## Solution Summary

Add a zero-dependency Web Audio Sendspin v1 browser player (`sendspin.js`) supporting both Direct WSS (`/sendspin`) and MA Remote Access WebRTC (`sendspin` DataChannel), gated by `enable_sendspin` (exposed in `/telegram/health`, status snapshot, and injected `<meta name="ma-sendspin-enabled">` in `/telegram/app`). Expose a **Listen Here** toggle with a foreground-only status indicator in the Mini App topbar, and harden `activated` / `deactivated` / `visibilitychange` lifecycle recovery.

## Acceptance Criteria

1. `enable_sendspin` (`True` by default) is exposed in `get_status_snapshot()`, `GET /telegram/health` (`sendspin_enabled`), and `<meta name="ma-sendspin-enabled">` in `/telegram/app` HTML, and `GET /telegram/sendspin.js` serves the Sendspin player script with SHA-256 `?v=<hash>` cache busting in both MA and `docs-site/dist/app/`.
2. `MaWebRtcTransport` supports opening an ordered binary `"sendspin"` DataChannel (`openSendspinChannel`, `sendSendspin`, `closeSendspinChannel`).
3. `MaSendspinPlayer` stores a stable `ma-tg-<hex>` `client_id` in `DeviceStorage` (fallback `localStorage`), authenticates (`auth` -> `auth_ok` -> `client/hello` on Direct WSS; `client/hello` directly on WebRTC `"sendspin"` DataChannel), negotiates `player@v1` PCM (`48000`/`44100` Hz stereo 16-bit), reports `client/state` (`available: true`), syncs clocks via `client/time` / `server/time`, decodes 9-byte big-endian binary `AUDIO_CHUNK` frames (`type === 4`) into `AudioBuffer` nodes via `GainNode`, and handles `server/command` (`volume`, `mute`) and `stream/start` / `stream/clear` / `stream/end`.
4. Enabling **Listen Here** unlocks `AudioContext` inside the user click gesture and displays a clear foreground-only indicator; disabling it tears down the audio context and socket/channel cleanly.
5. `deactivated` / `visibilitychange` (`hidden`) pauses the elapsed ticker and suspends active Sendspin audio cleanly; `activated` / `visibilitychange` (`visible`) reconnects dropped transports, refreshes MA state, and attempts `AudioContext` resume (prompting 1-tap resume if WebView requires a fresh user gesture).

## Test Plan

- Python tests in `tests/test_sendspin_config.py` verifying `enable_sendspin` propagation in `/telegram/health`, `get_status_snapshot()`, `/telegram/app` HTML `<meta>` tag, and `/telegram/sendspin.js` route.
- JS unit tests in `tests/js/miniapp.test.mjs` verifying `MaSendspinHelpers`: 9-byte binary header parsing, 16-bit LE stereo PCM -> `Float32Array` decoding, clock offset calculation, `client/hello` / `client/state` schemas, `server/command` volume/mute handling, and `stream/start` / `stream/end` transitions.
- `docs-site` build verification confirming `docs-site/dist/app/sendspin.js` is copied and hashed in `docs-site/dist/app/index.html`.

## Sequence Diagram

```mermaid
sequenceDiagram
    participant User
    participant App as Mini App (app.js / sendspin.js)
    participant Transport as WSS / WebRTC sendspin channel
    participant MA as MA Sendspin Server
    User->>App: Tap "Listen Here" (unlock AudioContext)
    App->>Transport: Connect (/sendspin or DataChannel "sendspin")
    App->>Transport: {"type":"auth","token":...,"client_id":"ma-tg-..."}
    Transport->>MA: Bridge / authenticate + whitelist player_id
    App->>MA: client/hello (player@v1 PCM 48kHz/44.1kHz)
    MA-->>App: server/hello
    App->>MA: client/state (available: true)
    loop Every 5s
        App->>MA: client/time
        MA-->>App: server/time
    end
    MA-->>App: stream/start + binary AUDIO_CHUNK frames (type=4)
    App->>User: Schedule PCM AudioBuffer via GainNode
```

## Data Model

- **Sendspin Binary Audio Frame (9-byte header + PCM payload):**
  - Byte `0`: `uint8` `messageType` (`4` = `AUDIO_CHUNK`)
  - Bytes `1..8`: `int64` big-endian `timestampUs`
  - Bytes `9..N`: interleaved signed 16-bit LE (or 24-bit LE) PCM frames
- **HTML Config Meta Tag (injected into `/telegram/app`):**
  - `<meta name="ma-sendspin-enabled" content="true|false" />`
- **Health JSON Field (`GET /telegram/health`):**
  - New boolean field: `"sendspin_enabled": bool`
