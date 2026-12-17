---
title: Control playback in chat
description: Choose a player, search for tracks, move the queue and invite listeners.
---

Send `/players` and tap a speaker. Then send `/search jazz` and choose **▶** to start a track or **+** to queue it. Use `/now` to pause or adjust the volume. This works even in Bot Only mode.

| Command | What happens |
| --- | --- |
| `/start` | Shows the welcome message and the Mini App button when available. |
| `/status` | Shows the bot, connection mode and player count. |
| `/players` | Selects the speaker you control. The current one has a check mark. |
| `/now` | Shows playback controls, volume, transfer and refresh. |
| `/transfer Kitchen` | Moves the current queue to Kitchen. Send `/transfer` to pick a player. |
| `/search jazz` | Finds tracks in MA. |
| `/widget` | Shows a live card when enabled in Advanced. Falls back to a chat card if Telegram rejects the widget. |
| `/invite` | Creates a single-use link for ongoing access. It expires in ten minutes. |
| `/party` | Creates or shows a guest link when Party Mode is enabled. |
| `/party stop` | Ends guest access. |

Share invitations privately. [Manage users and guests](/ma-provider-telegram/features/telegram-connect/) or [diagnose a silent bot](/ma-provider-telegram/known-issues/).
