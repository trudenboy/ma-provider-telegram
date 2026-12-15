---
title: Telegram Connect Page
description: Built-in Music Assistant sidebar page for status, self-diagnostics, 1-click invites, and allowlist management.
---

Music Assistant exposes a native **Telegram Connect** page inside the sidebar (`provider/manifest.json` `"page"`, implemented in `provider/connect_page.py`, requiring `providers.read` scope).

Open it anytime from Music Assistant to inspect health, invite users, or update bot menus without restarting the server.

## Capabilities

### 1. Live Status Overview

Displays current runtime state returned by `GET <mount_path>/connect/api/status`:

- Bot username (`@your_bot`) and active polling status
- Resolved connection mode (`direct_https`, `remote_access`, or `bot_only`)
- Effective Mini App URL (if active) and Music Assistant Remote Access (`Remote ID` + connection state)
- Registered route mount path and count of authorized users

### 2. Self-Diagnostics

Clicking **Run Diagnostics** (`GET <mount_path>/connect/api/diagnostics`) checks common configuration issues automatically:

- **Bot Token & Telegram API reachability** (`getMe` check)
- **Allowed User IDs allowlist** (warns if empty / fail-closed)
- **Mini App transport readiness** (checks `Direct HTTPS` URL format and excludes HA Ingress, or verifies live `Remote Access` WebRTC availability)
- **LAN Audio `publish_ip` check:** Inspects Music Assistant's streamserver `publish_ip`. If the server advertises a Docker bridge address (`172.16.0.0/12`, such as `172.21.0.2`) or loopback (`127.x.x.x`), it warns you to set `publish_ip` to your host machine's LAN IP so hardware speakers receive audio streams.

### 3. 1-Click User Invites & Allowlist Management

- **Create Invite Link (`POST .../api/invite`):** Issues a single-use cryptographic code valid for **10 minutes** (`https://t.me/<bot>?start=invite_...`). When the recipient opens the link and taps **Start**, their numeric Telegram ID is persisted into `allowed_user_ids` automatically.
- **Remove User (`POST .../api/users/remove`):** Immediately revokes access for a selected numeric Telegram user ID from `allowed_user_ids` and invalidates any cached Mini App session.

### 4. Party Mode (Guest Access)

- **Start Party Code (`POST .../api/party/start`):** When `enable_party_mode` is enabled, reuses Music Assistant's active `party` plugin join code when available (otherwise generates a dedicated guest join code) and displays both Telegram (`t.me/<bot>?start=party_<code>`) and **Open Web Party** share links.
- **Revoke Guests (`POST .../api/party/revoke`):** Immediately invalidates all active party join codes and disconnects guest sessions.

### 5. Bot Menu & Command Sync

- **Sync Bot Menu & Commands (`POST .../api/sync-bot`):** Re-pushes `setMyCommands` and `setChatMenuButton` to Telegram immediately — useful right after enabling MA Remote Access or changing your External URL.
