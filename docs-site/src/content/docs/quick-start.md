---
title: Quick Start
description: Step-by-step walkthrough to create a Telegram bot, pair your account in 1 click, and start controlling Music Assistant.
---

Set up the Telegram provider in a few minutes using the built-in 3-step setup flow.

## Step 1: Create a Telegram Bot

1. Open [@BotFather](https://t.me/BotFather) in Telegram and send `/newbot`.
2. Choose a display name (for example `Home Music`) and a unique username ending in `bot` (for example `my_home_ma_bot`).
3. Copy the HTTP API **Bot Token** returned by `@BotFather` (formatted like `123456789:ABC...`).

:::tip
You do **not** need to run `/newapp` or configure WebApp URLs in `@BotFather` manually. Music Assistant registers bot commands and your Telegram Menu Button automatically on startup.
:::

## Step 2: Add the Provider in Music Assistant

1. Open Music Assistant and go to **Settings → Plugins → Add → Telegram** (or **Settings → Marketplace → Plugins → Telegram**).
2. Paste your **Bot Token**.
3. Leave **Pair my Telegram account in 1 click** enabled so you do not have to look up numeric Telegram user IDs manually.
4. Click **Next**.

## Step 3: Pair Your Account in 1 Click

1. The wizard opens a temporary one-time verification link (`https://t.me/<bot>?start=pair_...`).
2. Click the button to open your bot in Telegram (or copy the link to your phone) and press **Start**.
3. Return to Music Assistant — the setup flow captures your numeric Telegram ID automatically and advances to the final step.

:::note
If you do not press **Start** within 2 minutes, pairing times out safely. You can either paste your numeric ID from [@userinfobot](https://t.me/userinfobot) on the final step or finish setup and generate an invite link later on the [Telegram Connect](/ma-provider-telegram/features/telegram-connect/) page.
:::

## Step 4: Confirm Connection Mode

Choose how the Mini App connects to Music Assistant:

- **Auto (recommended):** Uses Direct HTTPS when a valid external HTTPS URL is set, automatically falls back to **Zero-Config Remote Access** when MA Remote Access is active, or stays in **Bot Only** mode.
- **Zero-Config Remote Access:** Uses MA 2.11 WebRTC (`#rid=MA-XXXX-XXXX`) with no domain or port forwarding needed.
- **Direct HTTPS:** Uses your reverse proxy, Cloudflare Tunnel, or Tailscale Funnel URL.
- **Bot Only:** Chat commands and inline keyboards only.

Click **Save** to start the bot.

## Step 5: Control Music Assistant from Telegram

Open your bot chat in Telegram and try:

- **Menu Button** (bottom-left of chat input) — launches the Mini App remote (when Direct HTTPS or Remote Access is active).
- `/now` — shows the currently playing track with inline Play/Pause, Previous/Next, and Volume buttons.
- `/players` — switches the active speaker or group directly inside chat.
- `/search <query>` — finds tracks and starts or queues playback.

## Step 6: Invite Family Members

Want to grant access to another person without asking for their numeric Telegram ID?

1. Open **Telegram Connect** in Music Assistant's sidebar, or send `/invite` to the bot from an already authorized account.
2. Share the generated single-use 10-minute link (`https://t.me/<bot>?start=invite_...`).
3. Once they open the link and press **Start**, their numeric ID is added to the allowlist automatically.

See [Configuration & Modes](/ma-provider-telegram/configuration/) for advanced settings, or [Troubleshooting](/ma-provider-telegram/known-issues/) if speakers in Docker do not receive audio.
