---
title: Releases and plans
description: Available features and proposed changes to Remote Access hosting.
---

## Available now

- **1.2.1** asks for explicit consent before selecting the project’s GitHub Pages site in setup. You can [host the Mini App yourself](/ma-provider-telegram/features/mini-app/#self-hosting-the-mini-app).
- **1.2.0** introduced a dedicated MA user and optional background playback on each device.
- **1.1 and earlier** introduced chat controls, queue transfer, guest requests, widgets and in-app audio.

[Full changelog](https://github.com/trudenboy/ma-provider-telegram/blob/dev/CHANGELOG.md) · [Catalog review](https://github.com/music-assistant/community-catalog/issues/185)

## Under investigation

Telegram needs an HTTPS page before it can establish WebRTC. Both proposals below are open questions, with no release date.

- [#13 — Minimal loader](https://github.com/trudenboy/ma-provider-telegram/issues/13). Fetch the interface from the installed provider over WebRTC. The first page would still need to be trusted.
- [#14 — MA-hosted entry point](https://github.com/trudenboy/ma-provider-telegram/issues/14). Explore an isolated launch page under MA governance. Hosting depends on agreement with the MA maintainers.
