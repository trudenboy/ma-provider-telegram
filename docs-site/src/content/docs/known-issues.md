---
title: Troubleshooting & Known Issues
description: Common setup issues, Docker LAN audio streaming, Telegram Desktop WebView behavior, Home Assistant Ingress, and cache tips.
---

## No Audio on LAN Speakers When Running MA in Docker

**Symptoms:** Track selection and play/pause work in the Mini App or `/now`, and the speaker wakes up, but no audio plays out of hardware speakers (such as smart speakers or DLNA/Chromecast devices on your LAN).

**Cause:** Inside bridge-networked Docker containers, Music Assistant's streamserver can default its `publish_ip` to the internal Docker bridge address (for example `172.21.0.2`), which hardware speakers on your local network cannot reach.

**Fix:**
1. Open [Telegram Connect](/ma-provider-telegram/features/telegram-connect/) inside Music Assistant and click **Run Diagnostics**. If a Docker bridge IP is detected, diagnostics highlights the issue.
2. In Music Assistant's streamserver settings (or `.ma-data/settings.json` for local Docker dev under `core.streams.values.publish_ip`), set `publish_ip` to your Docker host's LAN IP address (for example `192.168.10.x`), then restart Music Assistant.

---

## Blank Screen with Loading Spinner in Telegram Desktop (Linux)

**Symptoms:** The Mini App opens and works on your phone in the same network or in a standard web browser, but Telegram Desktop on Linux shows an empty sheet with an infinite loading indicator.

**Cause:** Embedded WebView engines in some Telegram Desktop Linux builds fail to render certain proxied HTTPS/WebSocket Mini App pages.

**Fix:**
- Open the Mini App from mobile Telegram (iOS/Android), OR
- Use the built-in [Bot & Chat Controls](/ma-provider-telegram/features/bot-commands/) (`/now`, `/players`, `/search`) directly in Telegram Desktop chat — they require no WebView at all.

---

## Home Assistant Ingress URL Rejected or Fails in Telegram

**Symptoms:** Setting a Home Assistant Ingress URL (`/api/hassio_ingress/...`) as the Mini App URL shows a validation error, or the Mini App fails to authenticate inside Telegram.

**Cause:** Home Assistant Ingress endpoints require Home Assistant session cookies that do not exist inside Telegram's WebView sandbox. The provider explicitly excludes `/api/hassio_ingress/` URLs in `is_direct_https_url()`.

**Fix:** Set **Connection mode** to **Auto** (`auto`) or **Zero-Config Remote Access** (`remote_access`) and enable **Remote Access** in Music Assistant 2.11+ (**Settings → Remote Access**), or expose Music Assistant over a direct HTTPS reverse proxy / tunnel.

---

## Outdated Mini App Interface Behind Nginx or Reverse Proxy

**Symptoms:** After updating the provider, the Mini App opens with old UI behavior or missing controls until browser cache is cleared.

**Cause:** Aggressive reverse-proxy caching on static HTML/CSS/JS paths.

**Fix:** Since `v0.2.0`, both Music Assistant's built-in webserver and the GitHub Pages bundle append SHA-256 `?v=<hash>` query strings to `app.css`, `webrtc.js`, `sendspin.js`, and `app.js`. Make sure your reverse proxy does not force long `Cache-Control` TTLs on `/telegram/app` (HTML) itself, then reopen the Mini App.

---

## 1-Click Pairing Timed Out After 2 Minutes

**Symptoms:** Setup shows `"One-click pairing timed out"` on the final step.

**Cause:** You did not tap **Start** in Telegram within the 120-second pairing window.

**Fix:** You do not need to restart setup:
- Open [@userinfobot](https://t.me/userinfobot) in Telegram, copy your numeric ID, and paste it into **Allowed Telegram user IDs**, **or**
- Leave it empty for now, finish saving, open [Telegram Connect](/ma-provider-telegram/features/telegram-connect/), and generate a 10-minute invite link to tap from Telegram.

---

## Bot Ignores All Messages and Button Presses

**Symptoms:** The bot is online, `/start` or `/now` receives no reply.

**Cause:** By design, `allowed_user_ids` is **fail-closed**. If the allowlist is empty or does not contain your numeric Telegram user ID, all updates and `callback_query` presses are dropped.

**Fix:** Add your numeric ID on **Settings → Plugins → Telegram** or issue a 1-click invite from **Telegram Connect**.

---

## Background Mobile Playback Limits in WebView

**Symptoms:** Remote control of Music Assistant speakers works anytime, but browser audio inside mobile WebView pauses when Telegram moves to the background or the phone screen locks.

**Cause:** iOS `WKWebView` and Android WebView suspend `AudioContext` and background WebRTC channels when the app is not in the foreground and do not bridge `MediaSession` to lock-screen controls.

**Fix:** Control playback on Music Assistant speakers directly (screen state has no effect), or use the in-app **Listen Here** Sendspin toggle while the Mini App stays open in the foreground. Per Music Assistant's Usage Policy, downloadable `sendAudio` track exports are not provided.
