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

- **Auto (recommended):** Uses Direct HTTPS when a valid external HTTPS URL is set, automatically falls back to **Zero-Config Remote Access** when MA Remote Access is active and you have selected a host, or stays in **Bot Only** mode.
- **Zero-Config Remote Access:** Uses MA 2.11 WebRTC (`#rid=MA-XXXX-XXXX`) with no domain or port forwarding needed.
- **Direct HTTPS:** Uses your reverse proxy, Cloudflare Tunnel, or Tailscale Funnel URL.
- **Bot Only:** Chat commands and inline keyboards only.

Click **Save** to start the bot.

For Remote Access, enter your own Mini App HTTPS URL or leave the field blank and enable “I agree to load the Mini App from trudenboy.github.io”. The switch starts off.

## Step 5: Control Music Assistant from Telegram

Open your bot chat in Telegram and try:

- **Menu Button** (bottom-left of chat input) — launches the Mini App remote (when Direct HTTPS or Remote Access is active); tap the **Listen Here** headphone icon in the topbar to stream Sendspin audio directly in the open Mini App window.
- `/now` — shows the currently playing track with inline Play/Pause, Previous/Next, and Volume buttons.
- `/widget` — sends a Bot API 10.4 live Now Playing HTML Widget that updates automatically on playback changes (falling back cleanly to `/now` on unsupported clients).
- `/players` — switches the active speaker or group directly inside chat.
- `/search <query>` — finds tracks and starts or queues playback.

## Step 6: Invite Family Members or Party Guests

- **Household users (permanent access):** Open **Telegram Connect** in Music Assistant's sidebar or send `/invite` to the bot from an already authorized account, share the single-use 10-minute link (`https://t.me/<bot>?start=invite_...`), and once they tap **Start**, their numeric ID is added to `allowed_user_ids`.
- **Party Mode guests (temporary scoped access):** Enable **Enable Party Mode** in provider settings, then run `/party` (or click **Start Party Code** on **Telegram Connect**) to share a `t.me/<bot>?start=party_<code>` link. Guests receive a `GUEST` Mini App session without being added to `allowed_user_ids`; run `/party stop` anytime to revoke access.

See [Configuration & Modes](/ma-provider-telegram/configuration/) for advanced settings, or [Troubleshooting](/ma-provider-telegram/known-issues/) if speakers in Docker do not receive audio.
