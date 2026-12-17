---
title: Install and pair the bot
description: From a fresh DEV SERVER installation to your first working playback command.
---

## 1. Load the provider

If **Telegram** is already available under **Settings → Plugin Providers**, skip to step 2. While [catalog admission](https://github.com/music-assistant/community-catalog/issues/185) is pending, use the [Music Assistant DEV SERVER add-on](https://github.com/music-assistant/home-assistant-addon/tree/main/music_assistant_dev) on a test instance. These options select the integration fork and pin the provider to a release.

```yaml
server_repo: "trudenboy/ma-server@integration/dev"
provider_repo: "trudenboy/ma-provider-telegram@v1.2.1"
safe_mode: false
```

Save and restart the add-on. The server branch can change on restart. Omit `server_repo` to keep the default server. For local development see [Docker](/ma-provider-telegram/dev-docker/).

## 2. Create a dedicated bot

Send `/newbot` to [@BotFather](https://t.me/BotFather) and choose a name and username. Copy the token into **Bot Token** when adding **Telegram** in MA. Keep it private. MA sets up commands and the menu automatically. Running two pollers with the same token can interrupt pairing.

## 3. Pair your Telegram account

Keep **Pair my Telegram account in 1 click** enabled. Open the link from the wizard, tap **Start** within two minutes and return to MA. Check that your numeric ID appears in the allowed users field. If the link expired, enter your ID manually or generate an invitation later in [Telegram Connect](/ma-provider-telegram/features/telegram-connect/).

## 4. Choose a connection

Select **Auto**. If your phone can reach MA over HTTPS, confirm the direct URL. For Remote Access, enter your own static URL or explicitly accept GitHub Pages after reading the [hosting details](/ma-provider-telegram/configuration/). You can leave both blank and use the bot.

## 5. Check playback

Send `/status` to verify the mode, then `/players` to choose a speaker. Send `/search jazz`, play a result and check `/now`. When the Mini App is configured, open it from the bot menu. [Troubleshoot a missing button or a silent speaker](/ma-provider-telegram/known-issues/).
