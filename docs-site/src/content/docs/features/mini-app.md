---
title: Play music in the Mini App
description: Switch players, listen on this device, join a party or host the app yourself.
---

Open the bot menu or send `/start` and tap **Open Music Assistant**. If the button is missing, check the mode with `/status`. [Bot Only](/ma-provider-telegram/configuration/) keeps the controls in chat.

## Move playback to another room

Tap the player name to choose which speaker to control. To move the **current queue**, open **Queue → Transfer** and choose an online destination. Use **Search** to play a result or add it to the queue.

<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.8rem;align-items:start">
<a href="/ma-provider-telegram/screenshots/miniapp-player.png" style="margin:0"><img src="/ma-provider-telegram/screenshots/miniapp-player.png" alt="Player with progress, playback and volume controls" loading="lazy" width="780" height="1688" style="width:100%;height:auto;border-radius:12px" /></a>
<a href="/ma-provider-telegram/screenshots/miniapp-queue.png" style="margin:0"><img src="/ma-provider-telegram/screenshots/miniapp-queue.png" alt="Queue with five tracks, Transfer and Clear" loading="lazy" width="780" height="1688" style="width:100%;height:auto;border-radius:12px" /></a>
</div>

## Listen on this device

Tap the headphones (**Listen Here**) to connect this phone as a Sendspin player. Open the player list to rename it. To move an existing session to your phone, wait for **This device** to come online and transfer the queue.

**Keep audio in background** is experimental and off by default on each device. Toggle it in the player list or tap **BG: Off** in the banner. Telegram or the OS may still suspend audio when the screen locks. Playback on a separate speaker can continue after closing the Mini App.

<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.8rem;align-items:start">
<a href="/ma-provider-telegram/screenshots/miniapp-players.png" style="margin:0"><img src="/ma-provider-telegram/screenshots/miniapp-players.png" alt="Select Player with the background audio switch" loading="lazy" width="780" height="1688" style="width:100%;height:auto;border-radius:12px" /></a>
<a href="/ma-provider-telegram/screenshots/miniapp-party.png" style="margin:0"><img src="/ma-provider-telegram/screenshots/miniapp-party.png" alt="Guest view with remaining requests and skip allowance" loading="lazy" width="780" height="1688" style="width:100%;height:auto;border-radius:12px" /></a>
</div>

*Player selection and a guest session with example limits. Tap either image for detail.*

## Join a party

Open the host’s party link. A guest code grants a limited MA session without adding your Telegram ID to the regular user list. With MA’s Party plugin active, use **Request a Song**, check **Party Queue** and watch the remaining allowances for requests, boosts and skips. [Manage invitations](/ma-provider-telegram/features/telegram-connect/).

## Self-hosting the Mini App

1. From the repository root of your chosen release, run `node docs-site/scripts/copy-miniapp.mjs`. This prepares the static files and points the Telegram SDK script at Telegram.
2. Publish the contents of `docs-site/dist/app/` on your HTTPS server. Verify that the directory URL, for example `https://music.example.org/app/`, serves `index.html`.
3. Enable MA Remote Access. Enter the directory URL without a query or fragment in setup. Leave GitHub Pages consent off. MA adds the Remote ID automatically.

To use the project site instead, leave the URL blank and explicitly agree to load the app from `trudenboy.github.io`. Its code can change independently of the provider release and can read Telegram initData, your Remote ID and your MA USER token. Reopening setup requires fresh consent. Without a selected host, Auto uses Direct HTTPS when available or keeps only bot commands.
