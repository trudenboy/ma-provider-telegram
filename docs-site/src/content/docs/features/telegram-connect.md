---
title: Telegram Connect
description: Check connectivity, sync the bot menu and manage ongoing or guest access.
---

Open **Telegram Connect** in the MA sidebar with an administrator account. The page requires `config.providers.write`. The example below shows a direct connection even though Remote Access is also available.

<div style="display:grid;grid-template-columns:repeat(1,minmax(0,1fr));gap:0.8rem;align-items:start">
<a href="/ma-provider-telegram/screenshots/telegram-connect.png" style="margin:0"><img src="/ma-provider-telegram/screenshots/telegram-connect.png" alt="Telegram Connect showing connection status, self-check, users and guest controls with example data" loading="lazy" width="1720" height="2160" style="width:100%;height:auto;border-radius:12px" /></a>
</div>

## Check the connection

1. Click **Refresh** and verify the bot username, **Polling** and **Connection Mode**. In Auto, this shows the mode MA actually selected.
2. Click **Run Self-Check** to test the Bot API, allowed users, Mini App connection and advertised stream address. Verify playback from the phone separately.
3. After changing the URL, click **Sync Bot Menu** and reopen the chat. Share diagnostics only after hiding IDs, URLs, IP addresses and codes.

## Give the right access

- **Household member.** Choose **Create 10-min Invite Link**. The recipient taps **Start** once. Only the link expires after ten minutes. The user stays on the list until you click **Remove**.
- **Party guest.** Enable Party Mode in the provider settings and click **Start Party Code**. Share the guest link privately. The provider can reuse a running MA Party session. **Revoke Guests** ends guest access, so coordinate with the host first.

For player restrictions, open **Settings → Users → Telegram Mini App**. This shared account governs regular Mini App sessions. Manage chat access separately using the Telegram ID list.
