---
title: Roadmap
description: Features shipping in v0.2.0 and planned milestones in SPEC.md (HTML Widgets, Party Mode, and Sendspin audio).
---

This page separates capabilities **available today in `v0.2.0`** from planned milestones defined in [`SPEC.md`](https://github.com/trudenboy/ma-provider-telegram/blob/dev/SPEC.md).

## Shipped in v0.2.0

- Long-polling Telegram Bot (`self.mass.http_session`, fail-closed `allowed_user_ids`)
- Guided 3-step `setup_flow` with 1-click Telegram pairing and `ru_RU` localization
- 4 connection modes (`Auto`, `Zero-Config Remote Access`, `Direct HTTPS`, `Bot Only`) with Home Assistant Ingress filtering
- Automatic `setMyCommands` and `setChatMenuButton` sync on startup
- Telegram Mini App remote control (Now Playing, Queue, Search & Recently Played, Player Picker, persistent mini-player bar, `X-Telegram-Init-Data` auth, `SecureStorage`, SHA-256 asset cache busting)
- Dual transport: Direct HTTPS/WSS and Zero-Config WebRTC (`ma-api` + `http_proxy` DataChannels via GitHub Pages)
- Built-in **Telegram Connect** management page inside Music Assistant with diagnostics (including Docker `publish_ip` check), 1-click 10-minute invite links, and user removal
- Chat-only playback controls (`/now`, `/players`, `/search`, `/invite`, `/status`, and inline keyboards)

## Planned Milestones

Configuration toggles for these upcoming features already exist as preview settings in `provider/config.py` so existing configurations remain forward-compatible:

### 1. Live Now Playing HTML Widgets (Bot API 10.4)
- **Preview setting:** `enable_widgets` (`true` by default)
- **Goal:** Use Telegram Bot API 10.4 `sendWidget`, `editMessageWidgetData`, and `WidgetQuery` to render interactive self-contained HTML cards inside chat bubbles with live track progress updates.

### 2. Party Mode & Guest Access
- **Preview setting:** `enable_party_mode` (`false` by default)
- **Goal:** Integrate Music Assistant 2.11 `join_codes` and Telegram Guest Mode so party guests can queue tracks safely with scoped temporary permissions.

### 3. In-App Sendspin & Background `sendAudio`
- **Preview setting:** `enable_send_audio` (`false` by default)
- **Goal:** Stream audio directly inside the foreground Mini App via MA's **Sendspin** protocol (WebRTC/WSS), plus optional native `sendAudio` messages in Telegram chat for lock-screen mobile listening where WebView suspends `AudioContext`.
