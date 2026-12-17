---
title: Choose a connection
description: Connection modes, external services and settings for Telegram.
---

## Which mode fits your network?

| Mode | When to choose it |
| --- | --- |
| **Auto** | Try Direct HTTPS first, then connected Remote Access with a selected host. Otherwise use chat only. |
| **Direct HTTPS** | Your phone can reach MA at an address such as `https://music.example.org/telegram/app`. MA serves the interface. |
| **Remote Access** | You have an MA Remote ID and want to connect over WebRTC without forwarding ports. Choose a static HTTPS host below. |
| **Bot Only** | You only want chat controls. MA needs outbound access to Telegram. |

Home Assistant Ingress links require a Home Assistant browser session and cannot be used for the Mini App. With a reverse proxy, forward the app paths and allow WebSocket upgrades for `/ws` and `/sendspin`.

## Who hosts the Mini App?

Telegram loads an HTTPS page before the page can connect to MA over WebRTC. In setup, choose one of the following for Remote Access.

- **Your own host.** [Publish the static files](/ma-provider-telegram/features/mini-app/#self-hosting-the-mini-app) and enter the directory URL without a query or fragment. This URL takes priority.
- **Project site.** Leave the remote URL blank and turn on **I agree to load the Mini App from trudenboy.github.io**. Setup saves the project URL. Reopening setup requires fresh consent. Updating alone leaves existing settings unchanged.

:::caution[Choose a host you trust]
The page can read Telegram `initData`, the Remote ID and the MA user token. The Remote ID is in a URL fragment, so the initial HTTP request omits it. JavaScript on the page can still read it and may change between releases.
:::

## Accounts and network access

The provider verifies Telegram sign-in data and checks the allowed IDs. Regular Mini App users share the **Telegram Mini App** account with the MA `USER` role. In **Settings → Users** restrict its players or disable it. Disabled or administrator accounts cannot sign in through this exchange. Party guests receive separate limited access.

The bot polls `api.telegram.org`. The Mini App uses Telegram’s SDK from `telegram.org`. Remote Access loads the selected host and uses `signaling.music-assistant.io` and STUN servers from Google and Cloudflare to establish WebRTC.

## Settings

| Key | Default | Purpose |
| --- | --- | --- |
| `bot_token` | — | Encrypted BotFather token. |
| `allowed_user_ids` | — | Numeric IDs separated by commas or spaces. Empty blocks regular commands. |
| `connection_mode` | `auto` | Select a mode above. |
| `miniapp_url` | — | Direct URL. Setup can use the MA external HTTPS URL. |
| `remote_miniapp_url` | — | Selected static host for WebRTC. |
| `mount_path` | `/telegram` | Route prefix on MA. |
| `enable_sendspin` | `true` | Allow Listen Here on this device. |
| `enable_party_mode` | `false` | Allow guest codes. |
| `enable_widgets` | `false` | Enable experimental /widget under Advanced. |
| `poll_timeout` | `30` | Telegram polling timeout in seconds (5–50). |
