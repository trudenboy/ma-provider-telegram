---
title: Troubleshooting
description: Check pairing, missing buttons, audio and network settings.
---

Start in [Telegram Connect](/ma-provider-telegram/features/telegram-connect/). Click **Refresh**, then **Run Self-Check**. Match the bot username and connection mode to the chat you are testing.

## Telegram is missing in MA

Check [catalog availability](https://github.com/music-assistant/community-catalog/issues/185). On DEV SERVER, verify the repository options in [Quick start](/ma-provider-telegram/quick-start/), turn off safe mode and check the startup log for the provider checkout.

## Pairing expired or the bot is silent

The pairing link lasts two minutes. Enter your numeric Telegram ID manually or create a ten-minute invite in Telegram Connect. An empty list blocks normal commands. If **Polling** is inactive, check the token, access to `api.telegram.org` and whether another server is using the bot.

## No menu button or a blank window

- Send `/status`. In Bot Only, chat commands still work. Check [connection settings](/ma-provider-telegram/configuration/) and click **Sync Bot Menu** after making changes.
- For Direct HTTPS, test the address from the same phone. Check the certificate, reverse proxy and WebSocket support. Avoid Home Assistant Ingress.
- For Remote Access, confirm MA is connected and a static host was selected. A cached direct page or an old self-hosted build can show outdated controls. Reopen the Mini App and check the deployed files.
- If only Telegram Desktop on Linux fails, try mobile Telegram or [chat controls](/ma-provider-telegram/features/bot-commands/).

## A speaker is silent

Try the same track on that speaker from MA. If both fail in Docker, check the advertised stream address. A Docker bridge address may be unreachable from your speakers. Set the stream server’s publish IP to the host’s reachable LAN address and retry.

## Phone audio stops on lock

Enable **Keep audio in background** in the player picker. This is experimental. The OS can suspend Telegram even with the switch on. Reopen the app and tap **Listen Here** to reconnect, or transfer the queue to a speaker.
